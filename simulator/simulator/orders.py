"""Work order queue fed by the retained dispatch message (docs/spec.md §2 dispatch). Pure logic, no I/O."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Order:
    work_order_id: int
    vehicle_model: str
    quantity: int
    remaining: int


@dataclass(frozen=True)
class Release:
    """What the first machine loads next. work_order_id None = free-run unit (SIM_FREE_RUN)."""

    work_order_id: int | None
    vehicle_model: str | None


def parse_dispatch(data: object) -> list[Order] | None:
    """Validate a dispatch payload. Returns the orders in release order, or None if invalid.

    One bad order rejects the whole message: dispatch is a full state, so applying half of it
    would silently cancel the rest."""
    if not isinstance(data, dict) or not isinstance(data.get("orders"), list):
        return None
    orders: list[Order] = []
    seen: set[int] = set()
    for o in data["orders"]:
        if not isinstance(o, dict):
            return None
        wo, model, qty, rem = (o.get(k) for k in ("work_order_id", "vehicle_model", "quantity", "remaining"))
        if not all(_is_int(v) for v in (wo, qty, rem)) or not isinstance(model, str) or not model:
            return None
        if qty <= 0 or not 0 <= rem <= qty or wo in seen:
            return None
        seen.add(wo)
        orders.append(Order(wo, model, qty, rem))
    return orders


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


class OrderQueue:
    """Release queue of the first machine.

    Before start() (startup grace) every dispatch replaces the previous one and nothing is
    released. start() takes `remaining` of the last dispatch. After that a work order seen for the
    first time adds its `remaining`; a known one keeps its own count, so units already on the line
    are never released twice. Orders missing from the latest dispatch are not released (cancelled).
    """

    def __init__(self, free_run: bool):
        self.free_run = free_run
        self.started = False
        self._pending: list[Order] = []  # last dispatch received during the grace period
        self._active: list[int] = []  # work order ids in release order (latest dispatch)
        self._left: dict[int, int] = {}  # units still to release, per known work order
        self._model: dict[int, str] = {}

    def apply(self, orders: list[Order]) -> None:
        if not self.started:
            self._pending = list(orders)
            return
        for o in orders:
            if o.work_order_id not in self._left:
                self._left[o.work_order_id] = o.remaining
            self._model[o.work_order_id] = o.vehicle_model
        self._active = [o.work_order_id for o in orders]

    def start(self) -> None:
        if self.started:
            return
        self.started = True
        self.apply(self._pending)
        self._pending = []

    def next_release(self) -> Release | None:
        """Take one unit to release, or None (NO_ORDER). Nothing is released before start()."""
        if not self.started:
            return None
        for wo in self._active:
            if self._left[wo] > 0:
                self._left[wo] -= 1
                return Release(wo, self._model[wo])
        if self.free_run:
            return Release(None, None)
        return None

    def left(self, work_order_id: int) -> int:
        """Units of a known work order still to release (0 if unknown)."""
        return self._left.get(work_order_id, 0)


def append_order(current: list[Order], work_order_id: int, vehicle_model: str, quantity: int) -> list[Order]:
    """CLI helper: add a new work order at the end of the dispatch list."""
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    if any(o.work_order_id == work_order_id for o in current):
        raise ValueError(f"work order {work_order_id} is already in the dispatch list")
    return [*current, Order(work_order_id, vehicle_model, quantity, quantity)]


def dispatch_payload(orders: list[Order], ts: str) -> dict:
    return {
        "ts": ts,
        "orders": [
            {
                "work_order_id": o.work_order_id,
                "vehicle_model": o.vehicle_model,
                "quantity": o.quantity,
                "remaining": o.remaining,
            }
            for o in orders
        ],
    }
