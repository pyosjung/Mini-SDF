"""Line simulator: publishes UNS telemetry/status/unit messages and listens for cmd and dispatch."""

import json
import logging
import signal
import time
from datetime import datetime, timezone
from threading import Event, Lock

import paho.mqtt.client as mqtt

from .config import LINE, Settings, buffer_capacities
from .line import Line
from .orders import OrderQueue, parse_dispatch
from .topics import CMD_FILTER, DISPATCH_TOPIC, connection_topic, equipment_topic

log = logging.getLogger("simulator")

CLIENT_ID = "simulator"
CONNECTION_TOPIC = connection_topic(CLIENT_ID)


def connection_payload(client_id: str, online: bool, now: datetime) -> str:
    """Connection status message (docs/spec.md connection payload)."""
    return json.dumps({"client": client_id, "online": online, "ts": now.isoformat(timespec="milliseconds")})


def boot_id(now: datetime) -> str:
    """Startup time YYYYMMDDHHMMSS (UTC): prefix of unit_id, so ids never repeat across restarts."""
    return now.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")


def build_line(settings: Settings, now: datetime) -> Line:
    return Line(
        LINE,
        buffer_capacities(LINE),
        OrderQueue(free_run=settings.free_run),
        boot_id=boot_id(now),
        seed=settings.seed,
    )


def handle_command(line: Line, payload: dict) -> str:
    """Apply a cmd message; returns a human-readable result."""
    command = payload.get("command")
    code = payload.get("equipment")
    machine = line.by_code.get(code)
    if machine is None:
        return f"unknown equipment: {code}"
    if command == "fault":
        machine.inject_fault()
        return f"fault injected into {code}"
    if command == "repair":
        machine.repair()
        return f"{code} repaired"
    return f"unknown command: {command}"


def handle_dispatch(line: Line, payload: bytes) -> str:
    """Apply a dispatch message (the full release queue); returns a human-readable result."""
    try:
        data = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        data = None
    orders = parse_dispatch(data)
    if orders is None:
        return "invalid dispatch payload ignored"
    line.orders.apply(orders)
    phase = "queued until startup grace ends" if not line.orders.started else "applied"
    return f"dispatch {phase}: " + (", ".join(f"#{o.work_order_id}x{o.remaining}" for o in orders) or "empty")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    settings = Settings()
    line = build_line(settings, datetime.now(timezone.utc))
    process_of = {s.code: s.process for s in LINE}
    lock = Lock()
    stop = Event()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    # The broker publishes this for us if the connection drops without a clean disconnect.
    client.will_set(
        CONNECTION_TOPIC, connection_payload(CLIENT_ID, False, datetime.now(timezone.utc)), qos=1, retain=True
    )

    def on_connect(client, userdata, flags, reason_code, properties):
        log.info("connected to MQTT (%s)", reason_code)
        client.subscribe([(CMD_FILTER, 1), (DISPATCH_TOPIC, 1)])
        client.publish(
            CONNECTION_TOPIC, connection_payload(CLIENT_ID, True, datetime.now(timezone.utc)), qos=1, retain=True
        )

    def on_cmd(client, userdata, msg):
        try:
            payload = json.loads(msg.payload)
        except (json.JSONDecodeError, UnicodeDecodeError):
            log.warning("invalid cmd payload: %r", msg.payload)
            return
        if not isinstance(payload, dict):
            log.warning("invalid cmd payload: %r", msg.payload)
            return
        with lock:
            log.info(handle_command(line, payload))

    def on_dispatch(client, userdata, msg):
        with lock:
            log.info(handle_dispatch(line, msg.payload))

    client.message_callback_add(CMD_FILTER, on_cmd)
    client.message_callback_add(DISPATCH_TOPIC, on_dispatch)
    client.on_connect = on_connect
    client.connect_async(settings.mqtt_host, settings.mqtt_port)
    client.loop_start()

    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    last_status: dict[str, tuple] = {}
    dt = settings.tick_s * settings.speed
    started_at = time.monotonic()
    log.info(
        "simulating %d machines, tick=%.1fs, speed=x%.0f, free_run=%s, dispatch grace %.0fs",
        len(line.machines),
        settings.tick_s,
        settings.speed,
        settings.free_run,
        settings.dispatch_grace_s,
    )
    while not stop.is_set():
        now = datetime.now(timezone.utc)
        with lock:
            if not line.orders.started and time.monotonic() - started_at >= settings.dispatch_grace_s:
                line.orders.start()
                log.info("startup grace over: releasing units")
            telemetry, units = line.step(dt, now)
            statuses = [m.status_payload(now) for m in line.machines]
        for p in telemetry:
            client.publish(equipment_topic(p["process"], p["equipment"], "telemetry"), json.dumps(p), qos=0)
        for s in statuses:
            key = (s["status"], s["idle_reason"])
            if last_status.get(s["equipment"]) != key:
                topic = equipment_topic(process_of[s["equipment"]], s["equipment"], "status")
                client.publish(topic, json.dumps(s), qos=1, retain=True)
                last_status[s["equipment"]] = key
        for u in units:
            topic = equipment_topic(process_of[u["equipment"]], u["equipment"], "unit")
            client.publish(topic, json.dumps(u), qos=1)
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
