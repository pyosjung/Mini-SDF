"""Pure equipment model. No I/O.

One machine works on at most one unit (car). The line (line.py) decides which unit it gets and
where it goes; this class handles health, the work on the current unit and the sensor signals.
"""

import random
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from .config import EquipmentSpec

# Simulated seconds for an injected bearing fault to go from healthy to stopped.
FAULT_DURATION_S = 1800.0
FAILURE_VIBRATION = 13.0  # mm/s just before the machine stops
AMBIENT_C = 35.0


class Status(str, Enum):
    RUN = "RUN"
    IDLE = "IDLE"
    DOWN = "DOWN"


class IdleReason(str, Enum):
    STARVED = "STARVED"  # upstream buffer empty
    BLOCKED = "BLOCKED"  # finished unit cannot leave: downstream buffer full
    NO_ORDER = "NO_ORDER"  # first machine: no work order to release


@dataclass
class Unit:
    unit_id: str
    work_order_id: int | None
    vehicle_model: str | None


@dataclass
class Equipment:
    spec: EquipmentSpec
    rng: random.Random
    status: Status = Status.IDLE
    idle_reason: IdleReason | None = IdleReason.STARVED
    degradation: float = 0.0  # 0 = healthy, 1 = failed
    fault_active: bool = False
    temperature_c: float = AMBIENT_C
    good_total: int = 0
    ng_total: int = 0
    last_cycle_s: float | None = None
    seq: int = 0  # last published message number (docs/spec.md telemetry.seq)
    unit: Unit | None = None
    finished: bool = False  # work on `unit` is done; it waits to leave (BLOCKED if it cannot)
    defective: bool = False  # judgement of the finished unit
    _progress: float = 0.0  # fraction of the current unit completed
    _elapsed_unit_s: float = 0.0

    def inject_fault(self) -> None:
        if self.status != Status.DOWN:
            self.fault_active = True

    def repair(self) -> None:
        """Back to healthy. A unit held while DOWN stays and its remaining work continues."""
        self.fault_active = False
        self.degradation = 0.0
        if self.status == Status.DOWN:
            self.status = Status.RUN
            self.idle_reason = None

    def update_health(self, dt: float) -> None:
        if self.fault_active and self.status != Status.DOWN:
            self.degradation = min(1.0, self.degradation + dt / FAULT_DURATION_S)
            # Tolerance: summing many dt/FAULT_DURATION_S steps lands just below 1.0 in floating point.
            if self.degradation >= 1.0 - 1e-9:
                self.degradation = 1.0
                self.status = Status.DOWN
                self.idle_reason = None
                self.fault_active = False

    def load(self, unit: Unit) -> None:
        self.unit = unit
        self.finished = False
        self.defective = False
        self._progress = 0.0
        self._elapsed_unit_s = 0.0

    def work(self, dt: float) -> float:
        """Work up to dt seconds on the loaded unit. Returns the time left over after finishing it
        (0 if still working). On finishing, judges the unit (defect rate rises with degradation)."""
        if self.unit is None or self.finished:
            return dt
        # A degraded machine runs slower.
        cycle = self.spec.nominal_cycle_s * (1 + 0.3 * self.degradation)
        need = max(0.0, (1.0 - self._progress) * cycle)
        if dt < need - 1e-9:  # tolerance: summed fractions land just short of 1.0
            self._progress += dt / cycle
            self._elapsed_unit_s += dt
            return 0.0
        self._elapsed_unit_s += need
        self.last_cycle_s = round(self._elapsed_unit_s + self.rng.gauss(0, 0.5), 2)
        self.finished = True
        self.defective = self.rng.random() < self.spec.ng_rate * (1 + 5 * self.degradation)
        return max(0.0, dt - need)

    def unload(self) -> Unit:
        """Take the finished unit out (passed on as good, or removed as NG) and count it."""
        unit = self.unit
        assert unit is not None and self.finished
        if self.defective:
            self.ng_total += 1
        else:
            self.good_total += 1
        self.unit = None
        self.finished = False
        self.defective = False
        return unit

    def set_running(self) -> None:
        self.status = Status.RUN
        self.idle_reason = None

    def set_idle(self, reason: IdleReason) -> None:
        self.status = Status.IDLE
        self.idle_reason = reason

    def update_temperature(self, dt: float) -> None:
        if self.status == Status.DOWN:
            target = AMBIENT_C
        else:
            target = AMBIENT_C + 3 + 45 * self.degradation**2
        # First-order lag toward target, time constant 120 s.
        alpha = min(1.0, dt / 120.0)
        self.temperature_c += (target - self.temperature_c) * alpha

    def telemetry(self, now: datetime) -> dict:
        """Telemetry payload (docs/spec.md §2). Increments seq."""
        self.seq += 1
        return {
            "ts": now.isoformat(timespec="milliseconds"),
            "seq": self.seq,
            "equipment": self.spec.code,
            "process": self.spec.process,
            "status": self.status.value,
            "idle_reason": self.idle_reason.value if self.idle_reason else None,
            "work_order_id": self.unit.work_order_id if self.unit else None,
            "cycle_time_s": self.last_cycle_s,
            "vibration_mm_s": round(self._vibration(), 3),
            "current_a": round(self._current(), 2),
            "temperature_c": round(self.temperature_c, 2),
            "good_total": self.good_total,
            "ng_total": self.ng_total,
        }

    def status_payload(self, now: datetime) -> dict:
        return {
            "ts": now.isoformat(timespec="milliseconds"),
            "equipment": self.spec.code,
            "status": self.status.value,
            "idle_reason": self.idle_reason.value if self.idle_reason else None,
        }

    # ----- signals -----

    def _vibration(self) -> float:
        if self.status == Status.DOWN:
            return abs(self.rng.gauss(0.05, 0.02))
        base = self.spec.base_vibration * (0.4 if self.status == Status.IDLE else 1.0)
        # Quadratic rise toward FAILURE_VIBRATION: subtle at first, steep near failure
        # (typical bearing wear curve). Every machine crosses the 7.1 / 11.2 rules before stopping.
        level = base + (FAILURE_VIBRATION - base) * self.degradation**2
        return max(0.0, level + self.rng.gauss(0, 0.08 * base))

    def _current(self) -> float:
        if self.status == Status.DOWN:
            return abs(self.rng.gauss(0.3, 0.05))
        base = self.spec.base_current * (0.3 if self.status == Status.IDLE else 1.0)
        level = base * (1 + 0.35 * self.degradation)
        return max(0.0, level + self.rng.gauss(0, 0.03 * base))
