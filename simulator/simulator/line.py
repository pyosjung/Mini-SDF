"""Line flow (docs/spec.md §1 라인 흐름). Pure logic, no I/O.

Every unit passes all machines in LINE order. Between two machines sits a FIFO buffer.
A machine takes one unit from the buffer in front of it (the first machine releases one from the
work order queue), works on it for one cycle, then puts it into the buffer behind it.
"""

import random
from collections import deque
from datetime import datetime

from .config import EquipmentSpec
from .equipment import Equipment, IdleReason, Status, Unit
from .orders import OrderQueue


class Line:
    def __init__(
        self,
        specs: list[EquipmentSpec],
        capacities: list[int],
        orders: OrderQueue,
        boot_id: str,
        seed: int,
    ):
        if len(capacities) != len(specs) - 1:
            raise ValueError("need one buffer capacity between each pair of machines")
        rng = random.Random(seed)
        self.machines = [Equipment(spec=s, rng=random.Random(rng.random())) for s in specs]
        self.by_code = {m.spec.code: m for m in self.machines}
        self.capacities = capacities
        self.buffers: list[deque[Unit]] = [deque() for _ in capacities]
        self.orders = orders
        self.boot_id = boot_id
        self.released = 0  # n of the last unit_id

    def step(self, dt: float, now: datetime) -> tuple[list[dict], list[dict]]:
        """Advance dt simulated seconds. Returns (telemetry payloads in LINE order, unit events).

        Machines are processed last to first, so space freed downstream in this step can be
        used by the machine in front of it in the same step."""
        events: list[dict] = []
        for i in reversed(range(len(self.machines))):
            m = self.machines[i]
            m.update_health(dt)
            if m.status != Status.DOWN:
                self._advance(i, dt, now, events)
        for m in self.machines:
            m.update_temperature(dt)
        return [m.telemetry(now) for m in self.machines], events

    def wip(self) -> int:
        """Units on the line (in machines and buffers)."""
        return sum(m.unit is not None for m in self.machines) + sum(len(b) for b in self.buffers)

    # ----- internals -----

    def _advance(self, i: int, budget: float, now: datetime, events: list[dict]) -> None:
        m = self.machines[i]
        while True:
            if m.unit is None:
                unit = self._take(i)
                if unit is None:
                    m.set_idle(IdleReason.NO_ORDER if i == 0 else IdleReason.STARVED)
                    return
                m.load(unit)
            if not m.finished:
                budget = m.work(budget)
                if not m.finished:
                    m.set_running()
                    return
            if m.defective:
                unit = m.unload()
                events.append(self._event(unit, m, "NG", now))
                continue
            if not self._can_pass(i):
                m.set_idle(IdleReason.BLOCKED)
                return
            unit = m.unload()
            if i == len(self.machines) - 1:
                events.append(self._event(unit, m, "GOOD", now))
            else:
                self.buffers[i].append(unit)
            # Loop: take the next unit and spend the time left over (0 is fine: it is loaded and
            # shows RUN). Each pass hands over one unit or returns, so the loop always ends.

    def _take(self, i: int) -> Unit | None:
        if i > 0:
            buf = self.buffers[i - 1]
            return buf.popleft() if buf else None
        release = self.orders.next_release()
        if release is None:
            return None
        self.released += 1
        return Unit(f"{self.boot_id}-{self.released}", release.work_order_id, release.vehicle_model)

    def _can_pass(self, i: int) -> bool:
        if i == len(self.machines) - 1:
            return True  # leaves the line
        return len(self.buffers[i]) < self.capacities[i]

    @staticmethod
    def _event(unit: Unit, m: Equipment, result: str, now: datetime) -> dict:
        """unit payload (docs/spec.md §2): one per unit, when it leaves the line."""
        return {
            "ts": now.isoformat(timespec="milliseconds"),
            "unit_id": unit.unit_id,
            "work_order_id": unit.work_order_id,
            "vehicle_model": unit.vehicle_model,
            "equipment": m.spec.code,
            "result": result,
        }
