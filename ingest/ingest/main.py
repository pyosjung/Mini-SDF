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
from threading import Event

import paho.mqtt.client as mqtt
import psycopg

from .db import write_batch
from .rules import RuleEngine

log = logging.getLogger("ingest")

TELEMETRY_TOPIC = "factory/+/+/telemetry"
ALARM_TOPIC = "factory/alarms"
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
    while not stop.is_set():
        try:
            return psycopg.connect(dsn)
        except psycopg.OperationalError as e:
            log.warning("DB not ready (%s); retrying in 2s", e)
            stop.wait(2)
    raise SystemExit(0)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    dsn = os.environ["DATABASE_URL"]
    flush_s = float(os.getenv("INGEST_FLUSH_S", "1.0"))
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    inbox: queue.Queue[dict] = queue.Queue(maxsize=100_000)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="ingest")

    def on_connect(client, userdata, flags, reason_code, properties):
        log.info("connected to MQTT (%s)", reason_code)
        client.subscribe(TELEMETRY_TOPIC, qos=0)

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
    client.connect_async(os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "1883")))
    client.loop_start()

    conn = connect_db(dsn, stop)
    engine = RuleEngine()
    log.info("ingest running")

    while not stop.is_set():
        stop.wait(flush_s)
        batch = []
        while True:
            try:
                batch.append(inbox.get_nowait())
            except queue.Empty:
                break
        if not batch:
            continue
        now = time.monotonic()
        alarms = [a for p in batch for a in engine.evaluate(p, now)]
        try:
            write_batch(conn, batch, alarms)
        except psycopg.Error as e:
            log.error("DB write failed, dropped %d rows: %s", len(batch), e)
            if conn.closed:
                conn = connect_db(dsn, stop)
            continue
        for a in alarms:
            log.info("ALARM %s %s %s value=%s", a.level, a.equipment, a.rule, a.value)
            client.publish(ALARM_TOPIC, json.dumps(a.to_payload(), ensure_ascii=False), qos=1)

    client.loop_stop()
    client.disconnect()
    conn.close()


if __name__ == "__main__":
    main()
