"""Recent unit events kept for the gateway (docs/spec.md §2 "unit 전달"). Pure logic, no I/O."""

from collections import deque

FETCH_LIMIT = 100  # events per FetchUnits call


class UnitBuffer:
    """Numbered unit events (unit_seq 1, 2, ... per simulator boot), the last `capacity` kept.

    The gateway asks for everything after the last one the broker acknowledged. Events pushed out
    of the buffer before the gateway fetched them are lost; the gateway sees the gap in unit_seq."""

    def __init__(self, capacity: int):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._events: deque[dict] = deque(maxlen=capacity)
        self.last_seq = 0  # UnitSeq: number of the newest event (0 = none yet)

    @classmethod
    def restore(cls, capacity: int, last_seq: int, events: list[dict]) -> "UnitBuffer":
        """Buffer as saved for a warm restart (state.py). Keeps the newest `capacity` events."""
        buf = cls(capacity)
        buf.last_seq = last_seq
        buf._events.extend(events)
        return buf

    def events(self) -> list[dict]:
        """All kept events, oldest first."""
        return list(self._events)

    def append(self, event: dict) -> int:
        self.last_seq += 1
        self._events.append({**event, "unit_seq": self.last_seq})
        return self.last_seq

    def fetch(self, after: int, limit: int = FETCH_LIMIT) -> list[dict]:
        """Events with unit_seq > after, oldest first, at most `limit`."""
        if not self._events or after >= self.last_seq:
            return []
        oldest = self._events[0]["unit_seq"]
        start = max(0, after + 1 - oldest)
        return [self._events[i] for i in range(start, min(len(self._events), start + limit))]
