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


@dataclass(frozen=True)
class Settings:
    mqtt_host: str = os.getenv("MQTT_HOST", "localhost")
    mqtt_port: int = int(os.getenv("MQTT_PORT", "1883"))
    tick_s: float = float(os.getenv("SIM_TICK_S", "1.0"))
    # Simulated seconds per real second. 10 → a 50 s cycle completes every 5 real seconds.
    speed: float = float(os.getenv("SIM_SPEED", "10"))
    seed: int = int(os.getenv("SIM_SEED", "42"))
