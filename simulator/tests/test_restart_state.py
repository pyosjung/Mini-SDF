"""Warm restart state file (docs/spec.md §1 "simulator 재시작과 상태 보존", D-30 확인 방법)."""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

from simulator import state
from simulator.config import LINE, Settings, buffer_capacities
from simulator.equipment import IdleReason, Status
from simulator.main import build_line, start_line
from simulator.orders import Dispatch, PlannedUnit
from simulator.state import StateError, StateStore, restore, snapshot
from simulator.units import UnitBuffer

NOW = datetime(2026, 12, 16, 9, 0, 0, tzinfo=timezone.utc)
SPEED = 10.0
CAPS = buffer_capacities(LINE)


def fresh(free_run=True):
    line = build_line(Settings(free_run=free_run, speed=SPEED), NOW)
    return line, UnitBuffer(1000)


def tick(line, units, i, dt=10.0):
    """One tick as main.run does it: step, then the events go into the unit buffer."""
    telemetry, events = line.step(dt, NOW + timedelta(seconds=i))
    for e in events:
        units.append(e)
    return telemetry, events


def through_json(line, units, free_run=True, capacity=1000):
    """Save and restore as the state file would (JSON text in between)."""
    data = json.loads(json.dumps(snapshot(line, units, SPEED)))
    return restore(data, LINE, CAPS, SPEED, free_run, capacity)


def dispatch(line, n):
    units = [PlannedUnit(f"U{i:09d}", 1 + i // 20, "SONATA") for i in range(1, n + 1)]
    assert line.orders.apply(Dispatch(line.boot_id, units))


# ----- restored line == line that never stopped -----


def test_restored_line_continues_exactly_like_the_original():
    """DOWN machine, BLOCKED machine holding a finished unit, full buffers, a machine degrading
    mid-unit, MES units and random draws: the same ticks give the same telemetry and events."""
    line, units = fresh(free_run=False)
    dispatch(line, 60)
    line.by_code["ASSY-03"].inject_fault()
    for i in range(260):
        tick(line, units, i)
    line.by_code["BODY-02"].inject_fault()  # degrades while working on its unit
    for i in range(260, 270):
        tick(line, units, i)

    assert line.by_code["ASSY-03"].status == Status.DOWN
    blocked = line.by_code["ASSY-02"]
    assert blocked.idle_reason == IdleReason.BLOCKED and blocked.unit is not None and blocked.finished
    assert any(len(b) == cap for b, cap in zip(line.buffers, CAPS) if cap > 1)  # a full 5-unit buffer
    body2 = line.by_code["BODY-02"]
    assert body2.degradation > 0 and body2.unit is not None and 0 < body2._progress < 1

    copy, copy_units = through_json(line, units, free_run=False)
    assert copy.boot_id == line.boot_id and copy.wip() == line.wip() and copy.released == line.released

    for i in range(270, 600):
        if i == 300:
            for ln in (line, copy):
                ln.by_code["ASSY-03"].repair()
                ln.by_code["BODY-02"].repair()
        assert tick(copy, copy_units, i) == tick(line, units, i)
    assert copy_units.last_seq == units.last_seq
    assert copy_units.fetch(0, 10_000) == units.fetch(0, 10_000)


def test_cycle_time_of_unit_worked_on_while_degrading_survives_restore():
    """cycle_time_s is computed from the time spent on the unit, which a progress fraction alone
    cannot give back once degradation changed mid-unit (Codex review PR #58)."""
    line, units = fresh()
    m = line.by_code["BODY-01"]
    m.inject_fault()
    i = 0
    while not (m.unit is not None and 0.3 < m._progress < 0.7 and m.degradation > 0):
        tick(line, units, i, dt=2.0)
        i += 1
    copy, copy_units = through_json(line, units)
    c = copy.by_code["BODY-01"]
    assert c._elapsed_unit_s == m._elapsed_unit_s
    before = m.good_total + m.ng_total
    while m.good_total + m.ng_total == before:
        tick(line, units, i, dt=2.0)
        tick(copy, copy_units, i, dt=2.0)
        i += 1
    assert c.last_cycle_s == m.last_cycle_s


def unit_event(n, result="GOOD"):
    return {"kind": "unit", "ts": "2026-12-16T09:00:00.000+00:00", "unit_id": f"U{n:09d}", "work_order_id": 1,
            "vehicle_model": "AVANTE", "equipment": "ASSY-03", "result": result}


def test_full_unit_buffer_is_restored_with_its_numbers():
    line, _ = fresh()
    units = UnitBuffer(3)
    for n in range(5):
        units.append(unit_event(n))
    _, copy = through_json(line, units, capacity=3)
    assert copy.last_seq == 5
    assert [e["unit_seq"] for e in copy.fetch(0)] == [3, 4, 5]
    assert copy.append(unit_event(5)) == 6


def test_launched_units_are_not_launched_again_after_restore():
    line, units = fresh(free_run=False)
    dispatch(line, 3)
    tick(line, units, 0)
    assert line.orders.launched("U000000001")
    copy, _ = through_json(line, units, free_run=False)
    assert copy.orders.launched("U000000001")
    assert copy.orders.next_release().unit_id == "U000000002"


def test_settings_other_than_speed_come_from_the_new_environment():
    line, units = fresh(free_run=True)
    copy, _ = through_json(line, units, free_run=False, capacity=50)
    assert copy.orders.free_run is False
    assert copy.boot_id == line.boot_id  # warm restart keeps the boot


# ----- unusable state → StateError -----


def good_data():
    """Has launch events (MES units) and, after 60 ticks, unit events."""
    line, units = fresh(free_run=False)
    dispatch(line, 10)
    for i in range(60):
        tick(line, units, i)
    data = json.loads(json.dumps(snapshot(line, units, SPEED)))
    kinds = [e["kind"] for e in data["units"]["events"]]
    assert kinds[0] == "launch" and "unit" in kinds
    return data


def unit_events(d):
    return [e for e in d["units"]["events"] if e["kind"] == "unit"]


def broken(mutate):
    data = good_data()
    mutate(data)
    return data


BAD = {
    "missing machines": lambda d: d.pop("machines"),
    "missing seq": lambda d: d["machines"][0].pop("seq"),
    "format version": lambda d: d.update(version=2),
    "machine order": lambda d: d["line"]["machines"].reverse(),
    "buffer capacity": lambda d: d["line"]["capacities"].__setitem__(2, 6),
    "SIM_SPEED": lambda d: d.update(speed=5),
    "bool as int": lambda d: d["machines"][0].update(good_total=True),
    "string as number": lambda d: d["machines"][0].update(degradation="0.1"),
    "unknown status": lambda d: d["machines"][0].update(status="BROKEN"),
    "unit_seq gap": lambda d: d["units"].update(last_seq=d["units"]["last_seq"] + 1),
    "rng state": lambda d: d["machines"][0].update(rng=[3, [1, 2], None]),
    "empty boot_id": lambda d: d.update(boot_id=""),
    "too many in buffer": lambda d: d["buffers"].__setitem__(0, [{"unit_id": "A", "work_order_id": None, "vehicle_model": None}] * 2),
    "finished without unit": lambda d: d["machines"][7].update(unit=None, finished=True),
    # Events the gateway could not route would be skipped and acknowledged, i.e. lost (Codex review PR #60)
    "event without kind": lambda d: d["units"]["events"][0].pop("kind"),
    "event unknown kind": lambda d: d["units"]["events"][0].update(kind="other"),
    "event without equipment": lambda d: unit_events(d)[0].pop("equipment"),
    "event equipment not on line": lambda d: unit_events(d)[0].update(equipment="ASSY-09"),
    "unit event without result": lambda d: unit_events(d)[0].pop("result"),
    "unit event bad result": lambda d: unit_events(d)[0].update(result="OK"),
    "launch event without boot_id": lambda d: d["units"]["events"][0].pop("boot_id"),
    "event without unit_id": lambda d: d["units"]["events"][0].pop("unit_id"),
    "event work_order_id as string": lambda d: d["units"]["events"][0].update(work_order_id="1"),
}


@pytest.mark.parametrize("mutate", BAD.values(), ids=BAD.keys())
def test_unusable_state_is_refused(mutate):
    with pytest.raises(StateError):
        restore(broken(mutate), LINE, CAPS, SPEED, False, 1000)


def test_not_an_object_is_refused():
    with pytest.raises(StateError):
        restore([1, 2], LINE, CAPS, SPEED, False, 1000)


# ----- file I/O -----


def settings_for(path, speed=SPEED):
    return Settings(state_file=str(path), speed=speed, free_run=False)


def test_no_file_is_a_cold_start(tmp_path):
    assert state.load(str(tmp_path / "state.json"), settings_for(tmp_path / "state.json")) is None
    assert state.load("", Settings(state_file="")) is None


@pytest.mark.parametrize(
    "text",
    ["{not json", json.dumps(broken(BAD["missing seq"])), json.dumps(broken(BAD["SIM_SPEED"])), "\udcff"],
    ids=["broken JSON", "missing value", "other SIM_SPEED", "not UTF-8"],
)
def test_unusable_file_is_set_aside_and_cold_start(tmp_path, text):
    path = tmp_path / "state.json"
    path.write_bytes(text.encode("utf-8", "surrogateescape"))
    old_broken = tmp_path / "state.json.broken"
    old_broken.write_text("previous broken file")

    assert state.load(str(path), settings_for(path)) is None
    assert not path.exists()
    assert old_broken.read_bytes() == text.encode("utf-8", "surrogateescape")  # replaced


def test_store_save_then_start_line_is_a_warm_restart(tmp_path):
    path = tmp_path / "state.json"
    settings = settings_for(path)
    line, units, warm = start_line(settings, NOW)
    assert not warm
    dispatch(line, 5)
    for i in range(20):
        tick(line, units, i)
    assert StateStore(str(path), SPEED, line, units).save()
    assert not (tmp_path / "state.json.tmp").exists()

    later = NOW + timedelta(hours=1)
    line2, units2, warm2 = start_line(settings, later)
    assert warm2 and line2.boot_id == line.boot_id != build_line(settings, later).boot_id
    assert line2.wip() == line.wip() and units2.last_seq == units.last_seq


def test_cold_start_when_file_is_broken_makes_a_new_boot(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{")
    later = NOW + timedelta(hours=1)
    line, units, warm = start_line(settings_for(path), later)
    assert not warm and line.boot_id == "20261216100000" and line.wip() == 0 and units.last_seq == 0


def test_empty_path_saves_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    line, units = fresh()
    assert StateStore("", SPEED, line, units).save()
    assert list(tmp_path.iterdir()) == []


def test_failed_save_removes_the_file_and_recovers(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    line, units = fresh()
    store = StateStore(str(path), SPEED, line, units)
    assert store.save() and path.exists()

    def disk_full(p, text):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(state, "write_atomic", disk_full)
    assert not store.save()
    assert not path.exists() and store.failing  # next start: cold start, MES puts the line back

    monkeypatch.undo()
    assert store.save() and path.exists() and not store.failing


def test_failed_save_and_failed_remove_keep_running(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    line, units = fresh()
    store = StateStore(str(path), SPEED, line, units)

    def fail(*args):
        raise OSError(13, "Permission denied")

    monkeypatch.setattr(state, "write_atomic", fail)
    monkeypatch.setattr(state, "discard", fail)
    assert store.save() is False  # logged, no exception: production goes on


def test_write_atomic_replaces_whole_file_and_ignores_left_over_temp(tmp_path):
    path = tmp_path / "state.json"
    (tmp_path / "state.json.tmp").write_text("half written by a crash")
    state.write_atomic(str(path), '{"a": 1}')
    state.write_atomic(str(path), '{"a": 2}')
    assert json.loads(path.read_text()) == {"a": 2}
    assert not (tmp_path / "state.json.tmp").exists()


def test_discard_removes_state_and_temp(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{}")
    (tmp_path / "state.json.tmp").write_text("x")
    assert state.discard(str(path))
    assert list(tmp_path.iterdir()) == []
    assert not state.discard(str(path))


def test_discard_command(tmp_path, monkeypatch, capsys):
    path = tmp_path / "state.json"
    path.write_text("{}")
    monkeypatch.setattr(state, "Settings", lambda: Settings(state_file=str(path)))
    monkeypatch.setattr(sys, "argv", ["simulator.state", "discard"])
    state.main()
    assert not path.exists() and "cold start" in capsys.readouterr().out


def test_state_file_size_is_small(tmp_path):
    """Full unit buffer (1000 events) and a busy line stay well under 1 MB (spec: about 0.3 MB)."""
    line, _ = fresh()
    units = UnitBuffer(1000)
    for n in range(1000):
        units.append(unit_event(n))
    path = tmp_path / "state.json"
    StateStore(str(path), SPEED, line, units).save()
    assert os.path.getsize(path) < 1_000_000
