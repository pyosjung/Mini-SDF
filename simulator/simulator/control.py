"""Operator CLI (docs/spec.md §2 cmd, dispatch).

python -m simulator.control fault ASSY-02
python -m simulator.control repair ASSY-02
python -m simulator.control dispatch 17 AVANTE 100   # add a work order at the end of the queue
python -m simulator.control dispatch --clear         # empty the queue
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from threading import Event

import paho.mqtt.client as mqtt
from paho.mqtt import publish

from .config import LINE, Settings
from .orders import Order, append_order, dispatch_payload, parse_dispatch
from .topics import DISPATCH_TOPIC, equipment_topic

RETAINED_WAIT_S = 2.0


def cmd_topic(equipment: str) -> str | None:
    """cmd topic of a machine, found from its code. None if the code is unknown."""
    spec = next((s for s in LINE if s.code == equipment), None)
    return equipment_topic(spec.process, spec.code, "cmd") if spec else None


def read_dispatch(settings: Settings) -> list[Order]:
    """Current retained dispatch list (empty if none arrives within RETAINED_WAIT_S)."""
    got = Event()
    received: list[bytes] = []

    def on_message(client, userdata, msg):
        received.append(msg.payload)  # parse outside the network thread
        got.set()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = lambda c, *_: c.subscribe(DISPATCH_TOPIC, qos=1)
    client.on_message = on_message
    client.connect(settings.mqtt_host, settings.mqtt_port)
    client.loop_start()
    got.wait(RETAINED_WAIT_S)
    client.loop_stop()
    client.disconnect()
    return current_orders(received[0] if received else None)


def current_orders(payload: bytes | None) -> list[Order]:
    """Orders in the retained dispatch. Raises ValueError if it is invalid (appending to it
    would publish a list that silently drops the existing orders)."""
    if not payload:
        return []
    try:
        orders = parse_dispatch(json.loads(payload))
    except (json.JSONDecodeError, UnicodeDecodeError):
        orders = None
    if orders is None:
        raise ValueError("current dispatch message is invalid; run `dispatch --clear` first")
    return orders


def main() -> None:
    parser = argparse.ArgumentParser(description="Send commands to the line simulator")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("fault", "repair"):
        p = sub.add_parser(name)
        p.add_argument("equipment", help="equipment code, e.g. ASSY-02")
    d = sub.add_parser("dispatch", help="publish the work order release queue")
    d.add_argument("work_order_id", type=int, nargs="?")
    d.add_argument("vehicle_model", nargs="?")
    d.add_argument("quantity", type=int, nargs="?")
    d.add_argument("--clear", action="store_true", help="publish an empty queue")
    args = parser.parse_args()
    settings = Settings()

    if args.command in ("fault", "repair"):
        topic = cmd_topic(args.equipment)
        if topic is None:
            sys.exit(f"unknown equipment: {args.equipment}")
        body = json.dumps({"command": args.command, "equipment": args.equipment})
        publish.single(topic, body, qos=1, hostname=settings.mqtt_host, port=settings.mqtt_port)
        print(f"sent {args.command} -> {args.equipment}")
        return

    if args.clear:
        orders: list[Order] = []
    else:
        if None in (args.work_order_id, args.vehicle_model, args.quantity):
            parser.error("dispatch needs WORK_ORDER_ID VEHICLE_MODEL QUANTITY, or --clear")
        try:
            orders = append_order(read_dispatch(settings), args.work_order_id, args.vehicle_model, args.quantity)
        except ValueError as e:
            sys.exit(str(e))
    payload = dispatch_payload(orders, datetime.now(timezone.utc).isoformat(timespec="milliseconds"))
    publish.single(
        DISPATCH_TOPIC, json.dumps(payload), qos=1, retain=True, hostname=settings.mqtt_host, port=settings.mqtt_port
    )
    print("dispatch: " + (", ".join(f"#{o.work_order_id} {o.vehicle_model} x{o.remaining}" for o in orders) or "empty"))


if __name__ == "__main__":
    main()
