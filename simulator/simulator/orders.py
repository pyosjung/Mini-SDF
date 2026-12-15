"""Launch sequence fed by the retained dispatch message (docs/spec.md §2 dispatch, D-21). Pure logic, no I/O.

MES sends the units to launch next, in order. The simulator launches the first one it has not
launched yet in this boot, and only from a list made for this boot (boot handshake).
"""

from dataclasses import dataclass

# unit_ids remembered as launched in this boot (docs/spec.md §1 "투입 기억"). MES has not reflected
# at most about one dispatch list (MES_SEQUENCE_WINDOW, 20) of launches, so 1000 is plenty.
LAUNCH_MEMORY = 1000


@dataclass(frozen=True)
class PlannedUnit:
    unit_id: str
    work_order_id: int
    vehicle_model: str


@dataclass(frozen=True)
class Dispatch:
    boot_id: str | None  # simulator boot the list was made for (None: MES has not seen one yet)
    units: list[PlannedUnit]


@dataclass(frozen=True)
class Release:
    """What the first machine launches next. unit_id None = free-run unit (SIM_FREE_RUN): the
    line makes its id and no launch event is sent."""

    unit_id: str | None
    work_order_id: int | None
    vehicle_model: str | None


FREE_RUN = Release(None, None, None)


def parse_dispatch(data: object) -> Dispatch | None:
    """Validate a dispatch payload. Returns None if invalid.

    One bad unit rejects the whole message: dispatch is a full state, so applying half of it
    would silently cancel the rest."""
    if not isinstance(data, dict) or not isinstance(data.get("units"), list):
        return None
    boot = data.get("boot_id")
    if boot is not None and not isinstance(boot, str):
        return None
    units: list[PlannedUnit] = []
    seen: set[str] = set()
    for u in data["units"]:
        if not isinstance(u, dict):
            return None
        uid, wo, model = (u.get(k) for k in ("unit_id", "work_order_id", "vehicle_model"))
        if not _text(uid) or not _is_int(wo) or not _text(model) or uid in seen:
            return None
        seen.add(uid)
        units.append(PlannedUnit(uid, wo, model))
    return Dispatch(boot, units)


def _text(v: object) -> bool:
    return isinstance(v, str) and bool(v)


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


class OrderQueue:
    """Launch queue of the first machine for one simulator boot.

    - The latest dispatch replaces the list (units missing from it are cancelled).
    - A list made for another boot (old retained message, or the one the gateway remembered) is
      not used: nothing is launched from it until MES sends one with this boot's id.
    - the last LAUNCH_MEMORY unit_ids launched in this boot are remembered, so an old list sent again (redelivery, MQTT
      reconnect, MES not caught up yet) never launches the same unit twice.
    - Free-run units (SIM_FREE_RUN) go when there is nothing to launch, whatever the boot.
    """

    def __init__(self, free_run: bool, boot_id: str):
        self.free_run = free_run
        self.boot_id = boot_id
        self._units: list[PlannedUnit] = []
        self._launched: dict[str, None] = {}  # insertion order = launch order, oldest first

    @classmethod
    def restore(
        cls, free_run: bool, boot_id: str, units: list[PlannedUnit], launched: list[str]
    ) -> "OrderQueue":
        """Queue as saved for a warm restart (state.py). `launched` oldest first."""
        q = cls(free_run, boot_id)
        q._units = list(units)
        for unit_id in launched:
            q._remember(unit_id)
        return q

    @property
    def units(self) -> list[PlannedUnit]:
        """The list in use (empty until MES sends one for this boot)."""
        return list(self._units)

    def launched_ids(self) -> list[str]:
        """Remembered launches, oldest first."""
        return list(self._launched)

    def apply(self, dispatch: Dispatch) -> bool:
        """Take the latest dispatch. Returns False if it was made for another boot (not used)."""
        if dispatch.boot_id != self.boot_id:
            self._units = []
            return False
        self._units = list(dispatch.units)
        return True

    def next_release(self) -> Release | None:
        """Take one unit to launch, or None (NO_ORDER)."""
        for u in self._units:
            if u.unit_id not in self._launched:
                self._remember(u.unit_id)
                return Release(u.unit_id, u.work_order_id, u.vehicle_model)
        return FREE_RUN if self.free_run else None

    def waiting(self) -> int:
        """Units in the current list not launched yet."""
        return sum(u.unit_id not in self._launched for u in self._units)

    def launched(self, unit_id: str) -> bool:
        return unit_id in self._launched

    def _remember(self, unit_id: str) -> None:
        self._launched[unit_id] = None
        if len(self._launched) > LAUNCH_MEMORY:
            del self._launched[next(iter(self._launched))]
