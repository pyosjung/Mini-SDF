"""Line simulator: publishes telemetry for every machine and listens for control commands."""

import json
import logging
import random
import signal
from datetime import datetime, timezone
from threading import Event, Lock

import paho.mqtt.client as mqtt

from .config import LINE, Settings
from .equipment import Equipment

log = logging.getLogger("simulator")

CONTROL_TOPIC = "factory/control"
CLIENT_ID = "simulator"
CONNECTION_TOPIC = f"factory/connection/{CLIENT_ID}"


def connection_payload(client_id: str, online: bool, now: datetime) -> str:
    """Connection status message (docs/spec.md connection payload)."""
    return json.dumps({"client": client_id, "online": online, "ts": now.isoformat(timespec="milliseconds")})


def build_line(seed: int) -> dict:
    rng = random.Random(seed)
    return {spec.code: Equipment(spec=spec, rng=random.Random(rng.random())) for spec in LINE}


def handle_command(line: dict, payload: dict) -> str:
    """Apply a control command; returns a human-readable result."""
    command = payload.get("command")
    code = payload.get("equipment")
    machine = line.get(code)
    if machine is None:
        return f"unknown equipment: {code}"
    if command == "fault":
        machine.inject_fault()
        return f"fault injected into {code}"
    if command == "repair":
        machine.repair()
        return f"{code} repaired"
    return f"unknown command: {command}"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    settings = Settings()
    line = build_line(settings.seed)
    lock = Lock()
    stop = Event()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    # The broker publishes this for us if the connection drops without a clean disconnect.
    client.will_set(
        CONNECTION_TOPIC, connection_payload(CLIENT_ID, False, datetime.now(timezone.utc)), qos=1, retain=True
    )

    def on_connect(client, userdata, flags, reason_code, properties):
        log.info("connected to MQTT (%s)", reason_code)
        client.subscribe(CONTROL_TOPIC, qos=1)
        client.publish(
            CONNECTION_TOPIC, connection_payload(CLIENT_ID, True, datetime.now(timezone.utc)), qos=1, retain=True
        )

    def on_message(client, userdata, msg):
        try:
            payload = json.loads(msg.payload)
        except json.JSONDecodeError:
            log.warning("invalid control payload: %r", msg.payload)
            return
        with lock:
            log.info(handle_command(line, payload))

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(settings.mqtt_host, settings.mqtt_port)
    client.loop_start()

    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    last_status = {}
    dt = settings.tick_s * settings.speed
    log.info("simulating %d machines, tick=%.1fs, speed=x%.0f", len(line), settings.tick_s, settings.speed)
    while not stop.is_set():
        now = datetime.now(timezone.utc)
        with lock:
            payloads = [m.step(dt, now) for m in line.values()]
        for p in payloads:
            base = f"factory/{p['process']}/{p['equipment']}"
            client.publish(f"{base}/telemetry", json.dumps(p), qos=0)
            if last_status.get(p["equipment"]) != p["status"]:
                client.publish(
                    f"{base}/status",
                    json.dumps({"ts": p["ts"], "equipment": p["equipment"], "status": p["status"]}),
                    qos=1,
                    retain=True,
                )
                last_status[p["equipment"]] = p["status"]
        stop.wait(settings.tick_s)

    info = client.publish(
        CONNECTION_TOPIC, connection_payload(CLIENT_ID, False, datetime.now(timezone.utc)), qos=1, retain=True
    )
    try:
        info.wait_for_publish(timeout=2)
    except (RuntimeError, ValueError):
        log.warning("could not publish offline status before exit")
    client.disconnect()
    client.loop_stop()


if __name__ == "__main__":
    main()
