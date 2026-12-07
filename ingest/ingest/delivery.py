"""Decide where each batch goes: DB now, or the spool (docs/spec.md §3 수집 신뢰성).

No DB code here: the caller passes `write` (raises on failure) and tells which errors are
worth retrying, so the ordering rules can be unit-tested with a fake writer.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .rules import Alarm
from .spool import Spool, decode_batch, encode_batch

Writer = Callable[[list[dict], list[Alarm]], None]


@dataclass
class DeliveryResult:
    written: bool = False  # the new batch went straight to the DB (safe to publish its alarms)
    replayed_rows: int = 0
    replayed_alarms: int = 0
    spooled_rows: int = 0
    quarantined: list[Path] = field(default_factory=list)
    dropped_files: list[Path] = field(default_factory=list)
    bad_lines: int = 0
    error: Exception | None = None


def deliver(
    write: Writer | None,
    spool: Spool,
    telemetry: list[dict],
    alarms: list[Alarm],
    errors: tuple[type[Exception], ...],
    is_retryable: Callable[[Exception], bool],
    max_replay: int = 50,
) -> DeliveryResult:
    """Replay spooled batches oldest-first, then write or spool the new batch.

    `write=None` means there is no DB connection right now. Retryable errors stop the
    replay and send the new batch to the spool. Non-retryable errors (bad data) would fail
    forever, so that batch is quarantined as a .failed file instead of blocking the queue.
    """
    r = DeliveryResult()
    healthy = write is not None

    for _ in range(max_replay):
        if not healthy:
            break
        path = spool.oldest()
        if path is None:
            break
        t, a, bad = decode_batch(spool.read(path))
        r.bad_lines += bad
        try:
            write(t, a)
        except errors as e:
            r.error = e
            if is_retryable(e):
                healthy = False
                break
            r.quarantined.append(spool.quarantine(path))
            continue
        spool.remove(path)
        r.replayed_rows += len(t)
        r.replayed_alarms += len(a)

    if not telemetry and not alarms:
        return r

    text = encode_batch(telemetry, alarms)
    if healthy and spool.oldest() is None:
        try:
            write(telemetry, alarms)
            r.written = True
            return r
        except errors as e:
            r.error = e
            if not is_retryable(e):
                r.quarantined.append(spool.put(text, failed=True)[0])
                return r

    path, dropped = spool.put(text)
    r.spooled_rows = len(telemetry)
    r.dropped_files = dropped
    return r
