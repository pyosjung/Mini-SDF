"""TimescaleDB writes."""

from collections.abc import Iterable

import psycopg

from .rules import Alarm

TELEMETRY_COLUMNS = (
    "ts",
    "equipment_code",
    "status",
    "cycle_time_s",
    "vibration_mm_s",
    "current_a",
    "temperature_c",
    "good_total",
    "ng_total",
)


def telemetry_row(p: dict) -> tuple:
    return (
        p["ts"],
        p["equipment"],
        p["status"],
        p.get("cycle_time_s"),
        p.get("vibration_mm_s"),
        p.get("current_a"),
        p.get("temperature_c"),
        p.get("good_total"),
        p.get("ng_total"),
    )


def write_batch(conn: psycopg.Connection, telemetry: list[dict], alarms: Iterable[Alarm]) -> None:
    """Write one batch in a single transaction. Rows already stored (same unique key) are skipped,
    so replaying a spooled batch never creates duplicates."""
    cols = ", ".join(TELEMETRY_COLUMNS)
    with conn.transaction(), conn.cursor() as cur:
        if telemetry:
            # COPY cannot skip conflicts, so load into a temp table first.
            cur.execute("CREATE TEMP TABLE telemetry_in (LIKE telemetry) ON COMMIT DROP")
            with cur.copy(f"COPY telemetry_in ({cols}) FROM STDIN") as copy:
                for p in telemetry:
                    copy.write_row(telemetry_row(p))
            cur.execute(f"INSERT INTO telemetry ({cols}) SELECT {cols} FROM telemetry_in ON CONFLICT DO NOTHING")
            # ON COMMIT DROP only fires at the outermost commit; drop now so a second
            # call inside the same outer transaction (savepoint) can create it again.
            cur.execute("DROP TABLE telemetry_in")
        cur.executemany(
            "INSERT INTO alarm (ts, equipment_code, level, rule, message, value) "
            "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            [(a.ts, a.equipment, a.level, a.rule, a.message, a.value) for a in alarms],
        )
