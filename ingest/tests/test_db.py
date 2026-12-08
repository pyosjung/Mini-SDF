"""write_batch against a real TimescaleDB (db/init schema).

Skipped unless INGEST_TEST_DATABASE_URL is set, e.g. with `docker compose up db`:
  INGEST_TEST_DATABASE_URL=postgresql://sdf:<password>@localhost:5432/sdf python -m pytest -q
Every test runs inside a transaction that is rolled back, so the DB is left unchanged.
"""

import os

import psycopg
import pytest
from ingest.db import write_batch
from ingest.rules import Alarm

DSN = os.getenv("INGEST_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="INGEST_TEST_DATABASE_URL not set")

TS = "2000-01-01T00:00:0{}+00:00"  # far from real data


def row(n, equipment="ASSY-02"):
    return {"ts": TS.format(n), "equipment": equipment, "status": "RUN", "vibration_mm_s": 2.0, "seq": n}


def alarm(n, equipment="ASSY-02"):
    return Alarm(TS.format(n), equipment, "WARN", "vibration_warn", "진동 경고", 7.4)


@pytest.fixture
def conn():
    with psycopg.connect(DSN) as c, c.transaction(force_rollback=True):
        yield c


def count(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table} WHERE ts < '2000-01-02'").fetchone()[0]


def test_replaying_same_batch_does_not_duplicate(conn):
    write_batch(conn, [row(1), row(2)], [alarm(1)])
    write_batch(conn, [row(1), row(2)], [alarm(1)])  # spool replay of an already stored batch
    assert count(conn, "telemetry") == 2
    assert count(conn, "alarm") == 1


def test_consecutive_batches_reuse_temp_table(conn):
    write_batch(conn, [row(1)], [])
    write_batch(conn, [row(2)], [])
    assert count(conn, "telemetry") == 2


def test_failed_alarm_insert_rolls_back_telemetry(conn):
    # Unknown equipment violates the alarm foreign key: the whole batch must roll back.
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        write_batch(conn, [row(3)], [alarm(3, equipment="NO-SUCH")])
    assert count(conn, "telemetry") == 0


def unit(n, result="GOOD", work_order_id=17, equipment="ASSY-03"):
    return {"ts": TS.format(n), "unit_id": f"TEST-{n}", "work_order_id": work_order_id,
            "vehicle_model": "AVANTE" if work_order_id else None, "equipment": equipment, "result": result}


def test_telemetry_stores_idle_reason_and_work_order(conn):
    p = {**row(1), "status": "IDLE", "idle_reason": "BLOCKED", "work_order_id": 17}
    write_batch(conn, [p], [])
    got = conn.execute("SELECT idle_reason, work_order_id FROM telemetry WHERE ts < '2000-01-02'").fetchone()
    assert got == ("BLOCKED", 17)


def test_telemetry_without_new_fields_stores_nulls(conn):
    write_batch(conn, [row(1)], [])  # payload from before the UNS change
    got = conn.execute("SELECT idle_reason, work_order_id FROM telemetry WHERE ts < '2000-01-02'").fetchone()
    assert got == (None, None)


def test_unit_events_are_stored_once_per_unit_id(conn):
    write_batch(conn, [], [], [unit(1), unit(2, "NG", equipment="PAINT-02"), unit(3, work_order_id=None)])
    write_batch(conn, [], [], [unit(1)])  # QoS 1 redelivery / spool replay
    rows = conn.execute(
        "SELECT unit_id, work_order_id, equipment_code, result FROM production_unit "
        "WHERE unit_id LIKE 'TEST-%' ORDER BY unit_id"
    ).fetchall()
    assert rows == [("TEST-1", 17, "ASSY-03", "GOOD"), ("TEST-2", 17, "PAINT-02", "NG"), ("TEST-3", None, "ASSY-03", "GOOD")]


def test_work_order_result_count(conn):
    write_batch(conn, [], [], [unit(1), unit(2), unit(3, "NG", equipment="BODY-01")])
    got = conn.execute(
        "SELECT result, count(*) FROM production_unit WHERE work_order_id = 17 AND unit_id LIKE 'TEST-%' "
        "GROUP BY result ORDER BY result"
    ).fetchall()
    assert got == [("GOOD", 2), ("NG", 1)]


def test_invalid_unit_result_is_rejected(conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        write_batch(conn, [], [], [unit(1, result="MAYBE")])
