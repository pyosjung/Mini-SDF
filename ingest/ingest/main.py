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
from .delivery import deliver
from .rules import RuleEngine
from .sequence import SeqTracker
from .spool import Spool

log = logging.getLogger("ingest")

TELEMETRY_TOPIC = "factory/+/+/telemetry"
ALARM_TOPIC = "factory/alarms"
CLIENT_ID = "ingest"
CONNECTION_TOPIC = f"{CONNECTION_PREFIX}{CLIENT_ID}"
REQUIRED_FIELDS = ("ts", "equipment", "status")


def parse(payload: bytes):
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or any(k not in data for k in REQUIRED_FIELDS):
        return None
    return data


def connect_db(dsn: str, stop: Event) -> psycopg.Connection:
    """Block until the DB accepts a connection (startup only)."""
    while not stop.is_set():
        try:
            return psycopg.connect(dsn)
        except psycopg.OperationalError as e:
            log.warning("DB not ready (%s); retrying in 2s", e)
            stop.wait(2)
    raise SystemExit(0)


def try_connect(dsn: str) -> psycopg.Connection | None:
    """One reconnect attempt, so the main loop keeps spooling while the DB is down."""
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
    inbox: queue.Queue[dict] = queue.Queue(maxsize=100_000)
    seq = SeqTracker()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    client.will_set(CONNECTION_TOPIC, connection_payload(CLIENT_ID, False, utcnow()), qos=1, retain=True)

    def on_connect(client, userdata, flags, reason_code, properties):
        log.info("connected to MQTT (%s)", reason_code)
        client.subscribe(TELEMETRY_TOPIC, qos=0)
        client.subscribe(f"{CONNECTION_PREFIX}+", qos=1)
        client.publish(CONNECTION_TOPIC, connection_payload(CLIENT_ID, True, utcnow()), qos=1, retain=True)

    def on_connection(client, userdata, msg):
        status = parse_connection(msg.payload)
        if status is None:
            log.warning("invalid connection payload on %s", msg.topic)
            return
        name, online = status
        (log.info if online else log.warning)("client %s %s", name, "ONLINE" if online else "OFFLINE")

    def on_message(client, userdata, msg):
        data = parse(msg.payload)
        if data is None:
            log.warning("dropping invalid payload on %s", msg.topic)
            return
        try:
            inbox.put_nowait(data)
        except queue.Full:
            log.error("ingest queue full; dropping telemetry")

    client.on_connect = on_connect
    client.on_message = on_message
    client.message_callback_add(f"{CONNECTION_PREFIX}+", on_connection)
    client.connect_async(os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "1883")))
    client.loop_start()

    conn: psycopg.Connection | None = connect_db(dsn, stop)
    engine = RuleEngine()
    pending = len(spool.files())
    log.info("ingest running (%d spooled batches to replay)", pending)

    while not stop.is_set():
        stop.wait(flush_s)
        batch = []
        while True:
            try:
                batch.append(inbox.get_nowait())
            except queue.Empty:
                break
        for p in batch:
            gap = seq.check(p["equipment"], p.get("seq"))
            if gap:
                log.warning(
                    "seq gap %s: missing %d..%d (%d)", gap.equipment, gap.first_missing, gap.last_missing, gap.count
                )
        now = time.monotonic()
        alarms = [a for p in batch for a in engine.evaluate(p, now)]
        if not batch and not spool.oldest():
            continue

        if conn is None or conn.closed or conn.broken:
            conn = try_connect(dsn)
        writer = (lambda t, a, c=conn: write_batch(c, t, a)) if conn is not None else None
        r = deliver(writer, spool, batch, alarms, errors=(psycopg.Error,), is_retryable=is_retryable)

        if r.replayed_rows or r.replayed_alarms:
            log.info("replayed %d rows, %d alarms from spool (alarms not published)", r.replayed_rows, r.replayed_alarms)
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
        if r.error is not None and conn is not None and (conn.closed or conn.broken):
            conn = None
        if r.written:
            for a in alarms:
                log.info("ALARM %s %s %s value=%s", a.level, a.equipment, a.rule, a.value)
                client.publish(ALARM_TOPIC, json.dumps(a.to_payload(), ensure_ascii=False), qos=1)

    info = client.publish(CONNECTION_TOPIC, connection_payload(CLIENT_ID, False, utcnow()), qos=1, retain=True)
    try:
        info.wait_for_publish(timeout=2)
    except (RuntimeError, ValueError):
        log.warning("could not publish offline status before exit")
    client.disconnect()
    client.loop_stop()
    if conn is not None:
        conn.close()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


if __name__ == "__main__":
    main()
