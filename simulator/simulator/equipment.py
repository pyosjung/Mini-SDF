"""Pure equipment model. No I/O: step() advances simulated time and returns a telemetry dict."""

import random
from dataclasses import dataclass, field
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


@dataclass
class Equipment:
    spec: EquipmentSpec
    rng: random.Random
    status: Status = Status.RUN
    degradation: float = 0.0  # 0 = healthy, 1 = failed
    fault_active: bool = False
    temperature_c: float = AMBIENT_C
    good_total: int = 0
    ng_total: int = 0
    last_cycle_s: float | None = None
    seq: int = 0  # last published message number (docs/spec.md telemetry.seq)
    _progress: float = 0.0  # fraction of current unit completed
    _elapsed_unit_s: float = 0.0
    _idle_left_s: float = 0.0
    idle_probability_per_s: float = field(default=0.0005)

    def inject_fault(self) -> None:
        if self.status != Status.DOWN:
            self.fault_active = True

    def repair(self) -> None:
        self.fault_active = False
        self.degradation = 0.0
        self.status = Status.RUN
        self._idle_left_s = 0.0

    def step(self, dt: float, now: datetime) -> dict:
        """Advance dt simulated seconds and return a telemetry payload (docs/spec.md)."""
        self._update_health(dt)
        self._update_idle(dt)
        if self.status == Status.RUN:
            self._produce(dt)
        self._update_temperature(dt)
        return self._telemetry(now)

    # ----- internals -----

    def _update_health(self, dt: float) -> None:
        if self.fault_active and self.status != Status.DOWN:
            self.degradation = min(1.0, self.degradation + dt / FAULT_DURATION_S)
            if self.degradation >= 1.0:
                self.status = Status.DOWN
                self.fault_active = False

    def _update_idle(self, dt: float) -> None:
        if self.status == Status.DOWN:
            return
        if self.status == Status.IDLE:
            self._idle_left_s -= dt
            if self._idle_left_s <= 0:
                self.status = Status.RUN
        elif self.rng.random() < self.idle_probability_per_s * dt:
            # Material shortage / upstream starvation
            self.status = Status.IDLE
            self._idle_left_s = self.rng.uniform(60, 300)

    def _produce(self, dt: float) -> None:
        # A degraded machine runs slower.
        cycle = self.spec.nominal_cycle_s * (1 + 0.3 * self.degradation)
        self._progress += dt / cycle
        self._elapsed_unit_s += dt
        while self._progress >= 1.0:
            self._progress -= 1.0
            self.last_cycle_s = round(self._elapsed_unit_s + self.rng.gauss(0, 0.5), 2)
            self._elapsed_unit_s = 0.0
            ng_rate = self.spec.ng_rate * (1 + 5 * self.degradation)
            if self.rng.random() < ng_rate:
                self.ng_total += 1
            else:
                self.good_total += 1

    def _update_temperature(self, dt: float) -> None:
        if self.status == Status.DOWN:
            target = AMBIENT_C
        else:
            target = AMBIENT_C + 3 + 45 * self.degradation**2
        # First-order lag toward target, time constant 120 s.
        alpha = min(1.0, dt / 120.0)
        self.temperature_c += (target - self.temperature_c) * alpha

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

    def _telemetry(self, now: datetime) -> dict:
        self.seq += 1
        return {
            "ts": now.isoformat(timespec="milliseconds"),
            "seq": self.seq,
            "equipment": self.spec.code,
            "process": self.spec.process,
            "status": self.status.value,
            "cycle_time_s": self.last_cycle_s,
            "vibration_mm_s": round(self._vibration(), 3),
            "current_a": round(self._current(), 2),
            "temperature_c": round(self.temperature_c, 2),
            "good_total": self.good_total,
            "ng_total": self.ng_total,
        }
