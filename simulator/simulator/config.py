"""Line definition and runtime settings. Keep in sync with db/init/001_schema.sql."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class EquipmentSpec:
    code: str
    process: str
    name: str
    nominal_cycle_s: float
    base_vibration: float  # mm/s RMS when healthy
    base_current: float  # A when running
    ng_rate: float  # defect probability per unit when healthy


LINE = [
    EquipmentSpec("BODY-01", "BODY", "차체 용접로봇 #1", 50, 2.2, 14.0, 0.010),
    EquipmentSpec("BODY-02", "BODY", "차체 용접로봇 #2", 50, 2.3, 14.0, 0.010),
    EquipmentSpec("BODY-03", "BODY", "실러 도포 로봇", 45, 1.8, 9.0, 0.015),
    EquipmentSpec("PAINT-01", "PAINT", "도장 로봇 #1", 55, 1.6, 8.0, 0.020),
    EquipmentSpec("PAINT-02", "PAINT", "도장 로봇 #2", 55, 1.7, 8.0, 0.020),
    EquipmentSpec("ASSY-01", "ASSY", "체결 공구 스테이션", 48, 1.5, 6.0, 0.008),
    EquipmentSpec("ASSY-02", "ASSY", "도어 장착 로봇", 52, 2.5, 12.0, 0.012),
    EquipmentSpec("ASSY-03", "ASSY", "액 주입기", 40, 1.4, 5.0, 0.010),
]


# Buffer capacity (units) between two consecutive machines (docs/spec.md §1 라인 흐름).
BUFFER_SAME_PROCESS = 1
BUFFER_BETWEEN_PROCESSES = 5


def buffer_capacities(line: list[EquipmentSpec]) -> list[int]:
    """Capacity of the buffer after each machine except the last (len(line) - 1 entries)."""
    return [
        BUFFER_SAME_PROCESS if a.process == b.process else BUFFER_BETWEEN_PROCESSES for a, b in zip(line, line[1:])
    ]


def env_flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    # MQTT is used only by the operator CLI (control.py); the simulator itself is an OPC UA server.
    mqtt_host: str = os.getenv("MQTT_HOST", "localhost")
    mqtt_port: int = int(os.getenv("MQTT_PORT", "1883"))
    opcua_endpoint: str = os.getenv("SIM_OPCUA_ENDPOINT", "opc.tcp://0.0.0.0:4840/msdf/")
    # Unit events kept for the gateway's FetchUnits (docs/spec.md §2 unit 전달).
    unit_buffer: int = int(os.getenv("SIM_UNIT_BUFFER", "1000"))
    tick_s: float = float(os.getenv("SIM_TICK_S", "1.0"))
    # Simulated seconds per real second. 10 → a 50 s cycle completes every 5 real seconds.
    speed: float = float(os.getenv("SIM_SPEED", "10"))
    seed: int = int(os.getenv("SIM_SEED", "42"))
    # No work order to release: true → keep releasing units with work_order_id null, false → NO_ORDER.
    free_run: bool = env_flag("SIM_FREE_RUN", True)
    # Real seconds after startup during which nothing is released and the latest dispatch wins.
    # 10 s: gateway reconnect + forwarding the remembered dispatch + MES re-publish must fit (D-20).
    dispatch_grace_s: float = float(os.getenv("SIM_DISPATCH_GRACE_S", "10"))
