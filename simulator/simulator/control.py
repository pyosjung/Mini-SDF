"""Operator CLI (docs/spec.md §2 cmd).

python -m simulator.control fault ASSY-02
python -m simulator.control repair ASSY-02

The launch sequence (dispatch) is sent by mes-api only (D-21, spec §2 dispatch).
"""

import argparse
import json
import sys

from paho.mqtt import publish

from .config import LINE, Settings
from .topics import equipment_topic


def cmd_topic(equipment: str) -> str | None:
    """cmd topic of a machine, found from its code. None if the code is unknown."""
    spec = next((s for s in LINE if s.code == equipment), None)
    return equipment_topic(spec.process, spec.code, "cmd") if spec else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Send commands to the line simulator")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("fault", "repair"):
        p = sub.add_parser(name)
        p.add_argument("equipment", help="equipment code, e.g. ASSY-02")
    args = parser.parse_args()
    settings = Settings()

    topic = cmd_topic(args.equipment)
    if topic is None:
        sys.exit(f"unknown equipment: {args.equipment}")
    body = json.dumps({"command": args.command, "equipment": args.equipment})
    publish.single(topic, body, qos=1, hostname=settings.mqtt_host, port=settings.mqtt_port)
    print(f"sent {args.command} -> {args.equipment}")


if __name__ == "__main__":
    main()
