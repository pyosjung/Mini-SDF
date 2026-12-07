"""CLI to send control commands.

python -m simulator.control fault ASSY-02
python -m simulator.control repair ASSY-02
"""

import argparse
import json

from paho.mqtt import publish

from .config import Settings
from .main import CONTROL_TOPIC


def main() -> None:
    parser = argparse.ArgumentParser(description="Send a control command to the line simulator")
    parser.add_argument("command", choices=["fault", "repair"])
    parser.add_argument("equipment", help="equipment code, e.g. ASSY-02")
    args = parser.parse_args()
    settings = Settings()
    publish.single(
        CONTROL_TOPIC,
        json.dumps({"command": args.command, "equipment": args.equipment}),
        qos=1,
        hostname=settings.mqtt_host,
        port=settings.mqtt_port,
    )
    print(f"sent {args.command} -> {args.equipment}")


if __name__ == "__main__":
    main()
