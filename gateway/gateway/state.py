"""What the gateway remembers between messages (docs/spec.md §2 gateway 전달 규칙). Pure logic, no I/O."""


class BridgeState:
    """Per simulator boot: last forwarded seq and status per machine, and the unit position.

    - telemetry: forward only a seq larger than the last forwarded one (no duplicates after
      reconnects or repeated notifications).
    - status: forward when (status, idle_reason) differs from the last forwarded one.
    - unit: `acked` = last unit_seq the broker acknowledged (QoS 1 PUBACK). Fetch resumes after it.
    A new BootId (simulator restarted) resets all three: seq starts at 1 and unit_seq at 1 again.
    """

    def __init__(self) -> None:
        self.boot_id: str | None = None
        self.acked = 0
        self._seq: dict[str, int] = {}
        self._status: dict[str, tuple] = {}

    def on_session(self, boot_id: str) -> bool:
        """An OPC UA session opened. Returns True if this is a different simulator boot."""
        if boot_id == self.boot_id:
            return False
        self.boot_id = boot_id
        self.acked = 0
        self._seq.clear()
        self._status.clear()
        return True

    def accept_telemetry(self, equipment: str, seq: int) -> bool:
        """True if this seq is new for the machine (and remember it)."""
        if seq <= self._seq.get(equipment, 0):
            return False
        self._seq[equipment] = seq
        return True

    def status_changed(self, status: dict) -> bool:
        """True if (status, idle_reason) differs from the last forwarded one (and remember it)."""
        key = (status["status"], status["idle_reason"])
        if self._status.get(status["equipment"]) == key:
            return False
        self._status[status["equipment"]] = key
        return True

    def clear_status(self) -> None:
        """Forget forwarded statuses so the next telemetry re-publishes every machine's status
        (after an MQTT reconnect: a restarted broker has lost the retained ones)."""
        self._status.clear()

    def ack(self, boot_id: str | None, unit_seq: int) -> None:
        """The broker acknowledged the event unit_seq of boot boot_id. Ignored if the simulator
        restarted meanwhile (that position belongs to the old boot)."""
        if boot_id == self.boot_id and unit_seq > self.acked:
            self.acked = unit_seq


def units_lost(after: int, events: list[dict]) -> int:
    """Events between `after` and the first returned one that fell out of the simulator buffer."""
    if not events:
        return 0
    return max(0, events[0]["unit_seq"] - after - 1)
