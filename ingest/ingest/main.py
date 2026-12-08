"""MQTT → TimescaleDB ingest with rule alarms.

The MQTT callback thread only parses and queues; the main thread evaluates rules
and writes to the DB in batches, so a slow DB never blocks the MQTT client.
"""

import json
import logging
import os
import queue
import signal
import time
from datetime import datetime, timezone
from threading import Event

import paho.mqtt.client as mqtt
import psycopg

from .connection import CONNECTION_PREFIX, connection_payload, parse_connection
from .db import write_batch
from .delivery import flush
from .rules import RuleEngine
from .sequence import SeqTracker
from .spool import Spool
from .topics import TELEMETRY_FILTER, UNIT_FILTER, equipment_topic, parse_telemetry, parse_unit

log = logging.getLogger("ingest")

CLIENT_ID = "ingest"
CONNECTION_TOPIC = f"{CONNECTION_PREFIX}{CLIENT_ID}"


def try_connect(dsn: str) -> psycopg.Connection | None:
    """One connect attempt (startup and reconnect), so the loop keeps spooling while the DB is down."""
    try:
        return psycopg.connect(dsn, connect_timeout=2)
    except psycopg.OperationalError as e:
        log.warning("DB reconnect failed: %s", e)
        return None


def is_retryable(e: Exception) -> bool:
    """Connection problems pass; bad data (constraint, type errors) would fail forever."""
    return isinstance(e, (psycopg.OperationalError, psycopg.InterfaceError))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    dsn = os.environ["DATABASE_URL"]
    flush_s = float(os.getenv("INGEST_FLUSH_S", "1.0"))
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    spool = Spool(
        os.getenv("INGEST_SPOOL_DIR", "spool"),
        max_bytes=int(float(os.getenv("INGEST_SPOOL_MAX_MB", "500")) * 1024 * 1024),
    )
    # (kind, payload): kind is "telemetry" or "unit"; both share one queue so a batch keeps arrival order.
    inbox: queue.Queue[tuple[str, dict]] = queue.Queue(maxsize=100_000)
    area_of: dict[str, str] = {}  # equipment → process, learned from telemetry (alarm topic)
    seq = SeqTracker()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    client.will_set(CONNECTION_TOPIC, connection_payload(CLIENT_ID, False, utcnow()), qos=1, retain=True)

    def on_connect(client, userdata, flags, reason_code, properties):
        log.info("connected to MQTT (%s)", reason_code)
        client.subscribe([(TELEMETRY_FILTER, 0), (UNIT_FILTER, 1), (f"{CONNECTION_PREFIX}+", 1)])
        client.publish(CONNECTION_TOPIC, connection_payload(CLIENT_ID, True, utcnow()), qos=1, retain=True)

    def on_connection(client, userdata, msg):
        status = parse_connection(msg.payload)
        if status is None:
            log.warning("invalid connection payload on %s", msg.topic)
            return
        name, online = status
        (log.info if online else log.warning)("client %s %s", name, "ONLINE" if online else "OFFLINE")

    def enqueue(kind: str, parser):
        def on_message(client, userdata, msg):
            data = parser(msg.payload)
            if data is None:
                log.warning("dropping invalid %s payload on %s", kind, msg.topic)
                return
            try:
                inbox.put_nowait((kind, data))
            except queue.Full:
                log.error("ingest queue full; dropping %s", kind)

        return on_message

    client.on_connect = on_connect
    client.message_callback_add(TELEMETRY_FILTER, enqueue("telemetry", parse_telemetry))
    client.message_callback_add(UNIT_FILTER, enqueue("unit", parse_unit))
    client.message_callback_add(f"{CONNECTION_PREFIX}+", on_connection)
    client.connect_async(os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "1883")))
    client.loop_start()

    # No blocking wait for the DB: if it is down at startup, the loop spools and retries.
    conn: psycopg.Connection | None = try_connect(dsn)
    engine = RuleEngine()
    pending = len(spool.files())
    log.info("ingest running (%d spooled batches to replay)", pending)

    while not stop.is_set():
        stop.wait(flush_s)
        batch, units = [], []
        while True:
            try:
                kind, data = inbox.get_nowait()
            except queue.Empty:
                break
            (batch if kind == "telemetry" else units).append(data)
        for p in batch:
            if isinstance(p.get("process"), str):
                area_of[p["equipment"]] = p["process"]
            gap = seq.check(p["equipment"], p.get("seq"))
            if gap:
                log.warning(
                    "seq gap %s: missing %d..%d (%d)", gap.equipment, gap.first_missing, gap.last_missing, gap.count
                )
        now = time.monotonic()
        alarms = [a for p in batch for a in engine.evaluate(p, now)]
        # No early "spool empty?" check: deliver lists the spool once, and an empty
        # batch with an empty spool returns right away.

        conn, r = flush(
            conn,
            connect=lambda: try_connect(dsn),
            write_with=lambda c: lambda rows, alarm_rows, unit_rows: write_batch(c, rows, alarm_rows, unit_rows),
            spool=spool,
            telemetry=batch,
            alarms=alarms,
            errors=(psycopg.Error,),
            is_retryable=is_retryable,
            units=units,
        )

        if r.replayed_rows or r.replayed_alarms or r.replayed_units:
            log.info(
                "replayed %d rows, %d alarms, %d units from spool (alarms not published)",
                r.replayed_rows,
                r.replayed_alarms,
                r.replayed_units,
            )
        if r.bad_lines:
            log.warning("skipped %d unreadable spool lines", r.bad_lines)
        for path in r.quarantined:
            log.error("batch cannot be written, kept as %s: %s", path.name, r.error)
        if r.spooled_rows:
            log.error("DB write failed, spooled %d rows: %s", r.spooled_rows, r.error or "spool not empty")
        for path in r.dropped_files:
            log.error("spool over limit, dropped %s", path.name)
        if r.lost_rows:
            log.error("spool write failed, lost %d rows: %s", r.lost_rows, r.spool_error)
        if r.written:
            for a in alarms:
                log.info("ALARM %s %s %s value=%s", a.level, a.equipment, a.rule, a.value)
                topic = equipment_topic(alarm_process(area_of, a.equipment), a.equipment, "alarm")
                client.publish(topic, json.dumps(a.to_payload(), ensure_ascii=False), qos=1)

    info = client.publish(CONNECTION_TOPIC, connection_payload(CLIENT_ID, False, utcnow()), qos=1, retain=True)
    try:
        info.wait_for_publish(timeout=2)
    except (RuntimeError, ValueError):
        log.warning("could not publish offline status before exit")
    client.disconnect()
    client.loop_stop()
    if conn is not None:
        conn.close()


def alarm_process(area_of: dict[str, str], equipment: str) -> str:
    """Process of the machine, for the alarm topic. Alarms come from telemetry of the same batch,
    so it is normally known; without a `process` field fall back to the code prefix (ASSY-02 → ASSY)."""
    return area_of.get(equipment) or equipment.split("-")[0]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


if __name__ == "__main__":
    main()
