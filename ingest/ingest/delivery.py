"""Decide where each batch goes: DB now, or the spool (docs/spec.md §3 수집 신뢰성).

No DB code here: the caller passes `write` (raises on failure) and tells which errors are
worth retrying, so the ordering rules can be unit-tested with a fake writer.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .rules import Alarm
from .spool import Spool, decode_batch, encode_batch

Writer = Callable[[list[dict], list[Alarm], list[dict]], None]  # (telemetry, alarms, units)


@dataclass
class DeliveryResult:
    written: bool = False  # the new batch went straight to the DB (safe to publish its alarms)
    replayed_rows: int = 0
    replayed_alarms: int = 0
    replayed_units: int = 0
    spooled_rows: int = 0  # telemetry rows + unit events
    quarantined: list[Path] = field(default_factory=list)
    dropped_files: list[Path] = field(default_factory=list)
    bad_lines: int = 0
    lost_rows: int = 0  # could not be written nor spooled (e.g. disk full)
    error: Exception | None = None
    spool_error: OSError | None = None


def deliver(
    write: Writer | None,
    spool: Spool,
    telemetry: list[dict],
    alarms: list[Alarm],
    errors: tuple[type[Exception], ...],
    is_retryable: Callable[[Exception], bool],
    max_replay: int = 50,
    units: list[dict] | None = None,
) -> DeliveryResult:
    """Replay spooled batches oldest-first, then write or spool the new batch.

    `write=None` means there is no DB connection right now. Retryable errors stop the
    replay and send the new batch to the spool. Non-retryable errors (bad data) would fail
    forever, so that batch is quarantined as a .failed file instead of blocking the queue.
    """
    units = units or []
    r = DeliveryResult()
    healthy = write is not None
    # List the spool once per call: re-listing per batch is O(n) each and stalls the loop
    # when a long outage left thousands of files.
    backlog = spool.files() if healthy else []
    done = 0

    for path in backlog[:max_replay]:
        t, a, u, bad = decode_batch(spool.read(path))
        r.bad_lines += bad
        try:
            write(t, a, u)
        except errors as e:
            r.error = e
            if is_retryable(e):
                healthy = False
                break
            r.quarantined.append(spool.quarantine(path))
            done += 1
            continue
        spool.remove(path)
        done += 1
        r.replayed_rows += len(t)
        r.replayed_alarms += len(a)
        r.replayed_units += len(u)

    if not telemetry and not alarms and not units:
        return r

    text = encode_batch(telemetry, alarms, units)
    rows = len(telemetry) + len(units)
    # Only this process writes the spool, so the listing above is still accurate:
    # write directly only when every listed batch was handled.
    if healthy and done == len(backlog):
        try:
            write(telemetry, alarms, units)
            r.written = True
            return r
        except errors as e:
            r.error = e
            if not is_retryable(e):
                _store(spool, text, rows, r, failed=True)
                return r

    _store(spool, text, rows, r, failed=False)
    return r


def usable(conn) -> bool:
    """A connection can be written to (psycopg: not closed and not broken)."""
    return conn is not None and not conn.closed and not conn.broken


def flush(
    conn,
    connect: Callable[[], object],
    write_with: Callable[[object], Writer],
    spool: Spool,
    telemetry: list[dict],
    alarms: list[Alarm],
    errors: tuple[type[Exception], ...],
    is_retryable: Callable[[Exception], bool],
    units: list[dict] | None = None,
):
    """One loop step: reconnect once if needed, deliver, and drop a connection that died.

    `connect` returns a connection or None (no blocking), `write_with(conn)` builds the
    writer. Returns (connection to keep, DeliveryResult). With no connection the batch goes
    to the spool, so startup with the DB down and a mid-run outage take the same path.
    """
    if not usable(conn):
        conn = connect()
    writer = write_with(conn) if conn is not None else None
    r = deliver(writer, spool, telemetry, alarms, errors=errors, is_retryable=is_retryable, units=units)
    if r.error is not None and conn is not None and not usable(conn):
        conn = None  # reconnect on the next step
    return conn, r


def _store(spool: Spool, text: str, rows: int, r: DeliveryResult, failed: bool) -> None:
    """Put a batch in the spool. A full disk must not stop ingestion, so OSError is
    recorded as lost rows instead of raised."""
    try:
        path, dropped = spool.put(text, failed=failed)
    except OSError as e:
        r.spool_error = e
        r.lost_rows += rows
        return
    r.dropped_files += dropped
    if failed:
        r.quarantined.append(path)
    else:
        r.spooled_rows = rows
