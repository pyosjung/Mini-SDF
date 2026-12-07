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
    with conn.transaction(), conn.cursor() as cur:
        if telemetry:
            with cur.copy(f"COPY telemetry ({', '.join(TELEMETRY_COLUMNS)}) FROM STDIN") as copy:
                for p in telemetry:
                    copy.write_row(telemetry_row(p))
        cur.executemany(
            "INSERT INTO alarm (ts, equipment_code, level, rule, message, value) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            [(a.ts, a.equipment, a.level, a.rule, a.message, a.value) for a in alarms],
        )
