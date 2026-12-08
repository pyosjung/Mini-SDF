"""Runtime settings (environment variables with defaults)."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    mqtt_host: str = os.getenv("MQTT_HOST", "localhost")
    mqtt_port: int = int(os.getenv("MQTT_PORT", "1883"))
    opcua_url: str = os.getenv("OPCUA_URL", "opc.tcp://localhost:4840/msdf/")
    # Fixed retry interval for the OPC UA session (one local server: no backoff, docs/spec.md §2).
    reconnect_s: float = float(os.getenv("GATEWAY_RECONNECT_S", "1.0"))
