"""Line state file for warm restart (docs/spec.md §1 "simulator 재시작과 상태 보존", D-26, D-30).

snapshot() and restore() are pure: line state ↔ JSON-ready dict, with every check on reading.
write_atomic(), load(), discard() and StateStore do the file I/O.

python -m simulator.state discard   # with the simulator stopped: next start is a cold start
"""

import argparse
import json
import logging
import os
import random
import time
from dataclasses import asdict

from .config import LINE, EquipmentSpec, Settings, buffer_capacities
from .equipment import Equipment, IdleReason, Status, Unit
from .line import Line
from .orders import OrderQueue, PlannedUnit
from .units import UnitBuffer

log = logging.getLogger("simulator.state")

FORMAT_VERSION = 1
STATS_EVERY = 600  # saves between two save-time log lines (10 min at a 1 s tick)


class StateError(ValueError):
    """The saved state cannot be used: broken, or made for another format, line or SIM_SPEED."""


# ----- line → dict -----


def snapshot(line: Line, units: UnitBuffer, speed: float) -> dict:
    return {
        "version": FORMAT_VERSION,
        "boot_id": line.boot_id,
        "line": {"machines": [m.spec.code for m in line.machines], "capacities": list(line.capacities)},
        "speed": speed,
        "released": line.released,
        "machines": [_machine(m) for m in line.machines],
        "buffers": [[asdict(u) for u in b] for b in line.buffers],
        "orders": {
            "units": [asdict(u) for u in line.orders.units],
            "launched": line.orders.launched_ids(),
        },
        "units": {"last_seq": units.last_seq, "events": units.events()},
    }


def _machine(m: Equipment) -> dict:
    version, internal, gauss_next = m.rng.getstate()
    return {
        "status": m.status.value,
        "idle_reason": m.idle_reason.value if m.idle_reason else None,
        "degradation": m.degradation,
        "fault_active": m.fault_active,
        "temperature_c": m.temperature_c,
        "good_total": m.good_total,
        "ng_total": m.ng_total,
        "last_cycle_s": m.last_cycle_s,
        "seq": m.seq,
        "unit": asdict(m.unit) if m.unit else None,
        "finished": m.finished,
        "defective": m.defective,
        "progress": m._progress,
        "elapsed_unit_s": m._elapsed_unit_s,
        "rng": [version, list(internal), gauss_next],
    }


# ----- dict → line -----


def restore(
    data: object,
    specs: list[EquipmentSpec],
    capacities: list[int],
    speed: float,
    free_run: bool,
    unit_capacity: int,
) -> tuple[Line, UnitBuffer]:
    """Rebuild the line and unit buffer. Raises StateError if anything is missing, of the wrong
    type, or made for another format version, line layout or SIM_SPEED."""
    try:
        return _restore(data, specs, capacities, speed, free_run, unit_capacity)
    except StateError:
        raise
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as e:
        raise StateError(f"bad value: {e!r}") from e


def _restore(data, specs, capacities, speed, free_run, unit_capacity) -> tuple[Line, UnitBuffer]:
    if not isinstance(data, dict):
        raise StateError("not a JSON object")
    version = _int(data, "version")
    if version != FORMAT_VERSION:
        raise StateError(f"format version {version}, expected {FORMAT_VERSION}")
    layout = _dict(data, "line")
    codes = [s.code for s in specs]
    if layout.get("machines") != codes or layout.get("capacities") != list(capacities):
        raise StateError(f"line layout {layout} differs from {codes} {capacities}")
    saved_speed = _num(data, "speed")
    if saved_speed != speed:
        raise StateError(f"SIM_SPEED {saved_speed} differs from {speed}")
    boot = _str(data, "boot_id")

    orders = _dict(data, "orders")
    planned = [PlannedUnit(_str(u, "unit_id"), _int(u, "work_order_id"), _str(u, "vehicle_model")) for u in _list(orders, "units")]
    launched = _list(orders, "launched")
    if not all(isinstance(x, str) for x in launched):
        raise StateError("orders.launched must be unit_id strings")
    queue = OrderQueue.restore(free_run, boot, planned, launched)

    line = Line(specs, capacities, queue, boot_id=boot, seed=0)
    line.released = _int(data, "released")
    machines = _list(data, "machines")
    if len(machines) != len(line.machines):
        raise StateError("machine count differs")
    for m, saved in zip(line.machines, machines):
        _restore_machine(m, saved)

    buffers = _list(data, "buffers")
    if len(buffers) != len(capacities):
        raise StateError("buffer count differs")
    for buf, cap, saved in zip(line.buffers, capacities, buffers):
        if not isinstance(saved, list) or len(saved) > cap:
            raise StateError(f"buffer holds more than {cap} units")
        buf.extend(_unit(u) for u in saved)

    return line, _restore_units(_dict(data, "units"), unit_capacity, set(codes))


def _restore_machine(m: Equipment, d: object) -> None:
    m.status = Status(_str(d, "status"))
    reason = _opt(d, "idle_reason", str)
    m.idle_reason = IdleReason(reason) if reason is not None else None
    m.degradation = _num(d, "degradation")
    m.fault_active = _bool(d, "fault_active")
    m.temperature_c = _num(d, "temperature_c")
    m.good_total = _int(d, "good_total")
    m.ng_total = _int(d, "ng_total")
    m.last_cycle_s = _opt_num(d, "last_cycle_s")
    m.seq = _int(d, "seq")
    unit = _opt(d, "unit", dict)
    m.unit = _unit(unit) if unit is not None else None
    m.finished = _bool(d, "finished")
    m.defective = _bool(d, "defective")
    if m.unit is None and (m.finished or m.defective):
        raise StateError(f"{m.spec.code}: finished or defective without a unit")
    m._progress = _num(d, "progress")
    m._elapsed_unit_s = _num(d, "elapsed_unit_s")
    version, internal, gauss_next = _list(d, "rng")
    m.rng = random.Random()
    m.rng.setstate((version, tuple(internal), gauss_next))


def _unit(d: object) -> Unit:
    return Unit(_str(d, "unit_id"), _opt(d, "work_order_id", int), _opt(d, "vehicle_model", str))


def _restore_units(d: dict, capacity: int, codes: set[str]) -> UnitBuffer:
    last_seq = _int(d, "last_seq")
    events = _list(d, "events")
    if last_seq < 0:
        raise StateError("units: bad last_seq")
    for e in events:
        _check_event(e, codes)
    seqs = [_int(e, "unit_seq") for e in events]
    # Numbered without gaps and ending at UnitSeq (UnitBuffer.fetch relies on it).
    if seqs and seqs != list(range(last_seq - len(seqs) + 1, last_seq + 1)):
        raise StateError("units: unit_seq not consecutive up to last_seq")
    return UnitBuffer.restore(capacity, last_seq, events)


def _check_event(e: object, codes: set[str]) -> None:
    """A launch or unit payload (docs/spec.md §2) the gateway can route. The gateway skips and
    acknowledges an event it cannot route, so a broken one restored here would be lost for good
    (Codex review PR #60): refuse the whole file instead."""
    kind = _str(e, "kind")
    _str(e, "ts")
    _str(e, "unit_id")
    _opt(e, "work_order_id", int)
    _opt(e, "vehicle_model", str)
    if _str(e, "equipment") not in codes:
        raise StateError(f"event equipment {e['equipment']!r} is not on the line")
    if kind == "launch":
        _str(e, "boot_id")
    elif kind == "unit":
        if _str(e, "result") not in ("GOOD", "NG"):
            raise StateError(f"event result {e['result']!r}")
    else:
        raise StateError(f"event kind {kind!r}")


# Typed reads: a missing key or a value of the wrong type makes the whole file unusable.


def _value(d: object, key: str) -> object:
    if not isinstance(d, dict) or key not in d:
        raise StateError(f"missing {key}")
    return d[key]


def _typed(d: object, key: str, kind: type) -> object:
    v = _value(d, key)
    if isinstance(v, bool) and kind is not bool:  # bool is an int subclass in Python
        raise StateError(f"{key}: expected {kind.__name__}")
    if not isinstance(v, kind):
        raise StateError(f"{key}: expected {kind.__name__}")
    return v


def _opt(d: object, key: str, kind: type):
    return None if _value(d, key) is None else _typed(d, key, kind)


def _int(d: object, key: str) -> int:
    return _typed(d, key, int)  # type: ignore[return-value]


def _str(d: object, key: str) -> str:
    v = _typed(d, key, str)
    if not v:
        raise StateError(f"{key}: empty")
    return v  # type: ignore[return-value]


def _bool(d: object, key: str) -> bool:
    return _typed(d, key, bool)  # type: ignore[return-value]


def _dict(d: object, key: str) -> dict:
    return _typed(d, key, dict)  # type: ignore[return-value]


def _list(d: object, key: str) -> list:
    return _typed(d, key, list)  # type: ignore[return-value]


def _num(d: object, key: str) -> float:
    v = _value(d, key)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise StateError(f"{key}: expected a number")
    return float(v)


def _opt_num(d: object, key: str) -> float | None:
    return None if _value(d, key) is None else _num(d, key)


# ----- file I/O -----


def write_atomic(path: str, text: str) -> None:
    """Write via `<path>.tmp` + fsync + os.replace: a crash leaves the previous file whole."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    if os.name == "posix":  # make the rename itself durable
        fd = os.open(os.path.dirname(os.path.abspath(path)), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def load(path: str, settings: Settings) -> tuple[Line, UnitBuffer] | None:
    """Saved line for a warm restart, or None for a cold start (no file, or an unusable one,
    which is kept as `<path>.broken`)."""
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return restore(data, LINE, buffer_capacities(LINE), settings.speed, settings.free_run, settings.unit_buffer)
    except (OSError, ValueError) as e:  # JSON, UTF-8 and StateError are all ValueError
        log.warning("state file %s not used, cold start: %s", path, e)
        try:
            os.replace(path, path + ".broken")
        except OSError as e2:
            log.error("could not set aside %s: %s", path, e2)
        return None


def discard(path: str) -> bool:
    """Remove the state file (and a left-over temp file). True if the state file was there."""
    found = False
    for p in (path, path + ".tmp"):
        try:
            os.remove(p)
            found = found or p == path
        except FileNotFoundError:
            pass
    return found


class StateStore:
    """Saves the line after every tick and method call (LineServer calls save()).

    A failed save removes the file, so the next start is a cold start and MES puts the line
    back in order, instead of a warm start from a state older than what the outside has seen."""

    def __init__(self, path: str, speed: float, line: Line, units: UnitBuffer):
        self.path = path
        self.speed = speed
        self.line = line
        self.units = units
        self.failing = False
        self._count = 0
        self._total_s = 0.0
        self._max_s = 0.0

    def save(self) -> bool:
        if not self.path:
            return True
        start = time.perf_counter()
        try:
            text = json.dumps(snapshot(self.line, self.units, self.speed), ensure_ascii=False, separators=(",", ":"))
            write_atomic(self.path, text)
        except (OSError, ValueError, TypeError) as e:
            if not self.failing:  # once per failure streak, not every tick
                log.error("state save failed, removing %s (next start is a cold start): %s", self.path, e)
            self.failing = True
            try:
                discard(self.path)
            except OSError as e2:
                log.error("could not remove %s either: %s", self.path, e2)
            return False
        if self.failing:
            log.info("state save works again: %s", self.path)
            self.failing = False
        self._record(time.perf_counter() - start, len(text))
        return True

    def _record(self, seconds: float, size: int) -> None:
        self._count += 1
        self._total_s += seconds
        self._max_s = max(self._max_s, seconds)
        if self._count % STATS_EVERY == 0:
            log.info(
                "state saves: %d, avg %.1f ms, max %.1f ms, %d bytes",
                self._count,
                1000 * self._total_s / self._count,
                1000 * self._max_s,
                size,
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Line state file of the simulator (warm restart)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("discard", help="remove the state file; stop the simulator first")
    parser.parse_args()
    path = Settings().state_file
    if not path:
        raise SystemExit("SIM_STATE_FILE is not set: there is no state file")
    if discard(path):
        print(f"removed {path}: the next start is a cold start (new boot_id, empty line)")
    else:
        print(f"no state file at {path}: the next start is a cold start anyway")


if __name__ == "__main__":
    main()
