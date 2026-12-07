"""Per-equipment message sequence check (docs/spec.md §3 seq 누락 감지). Pure logic, no I/O."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Gap:
    equipment: str
    first_missing: int
    last_missing: int

    @property
    def count(self) -> int:
        return self.last_missing - self.first_missing + 1


class SeqTracker:
    def __init__(self) -> None:
        self._last: dict[str, int] = {}

    def check(self, equipment: str, seq) -> Gap | None:
        """Record seq and return the gap since the previous message, if any."""
        if not isinstance(seq, int) or isinstance(seq, bool):
            return None  # old payload format without seq
        last = self._last.get(equipment)
        self._last[equipment] = seq
        if last is None or seq <= last:
            return None  # first message, or the publisher restarted: start over
        if seq > last + 1:
            return Gap(equipment, last + 1, seq - 1)
        return None
