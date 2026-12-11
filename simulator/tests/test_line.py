"""Line flow (docs/spec.md §1 line 흐름, §2 launch·unit payload)."""

import json
import re
from datetime import datetime, timezone

import pytest
from simulator.config import BUFFER_BETWEEN_PROCESSES, BUFFER_SAME_PROCESS, LINE, EquipmentSpec, buffer_capacities
from simulator.equipment import Status
from simulator.line import Line
from simulator.commands import handle_command, handle_dispatch
from simulator.main import boot_id, build_line
from simulator.config import Settings
from simulator.orders import Dispatch, OrderQueue, PlannedUnit

NOW = datetime(2026, 12, 8, 9, 0, 0, tzinfo=timezone.utc)


def spec(code, process="P", cycle=10.0, ng_rate=0.0):
    return EquipmentSpec(code, process, code, cycle, 2.0, 10.0, ng_rate)


def units(n, wo=17, model="AVANTE"):
    return [PlannedUnit(f"U{i:09d}", wo, model) for i in range(1, n + 1)]


def make(specs, caps=None, free_run=True, orders=None, seed=1):
    q = OrderQueue(free_run=free_run, boot_id="B")
    if orders:
        assert q.apply(Dispatch("B", orders))
    caps = caps if caps is not None else [1] * (len(specs) - 1)
    return Line(specs, caps, q, boot_id="B", seed=seed)


def run_all(line, steps, dt=1.0):
    """launch and unit events, in order."""
    events = []
    for _ in range(steps):
        events += line.step(dt, NOW)[1]
    return events


def run(line, steps, dt=1.0):
    """unit events only (units leaving the line)."""
    return [e for e in run_all(line, steps, dt) if e["kind"] == "unit"]


def state(line, i):
    m = line.machines[i]
    return m.status.value, m.idle_reason.value if m.idle_reason else None


# ----- config -----


def test_buffer_capacity_is_1_inside_process_and_5_between():
    assert BUFFER_SAME_PROCESS == 1 and BUFFER_BETWEEN_PROCESSES == 5
    #       B1→B2 B2→B3 B3→P1 P1→P2 P2→A1 A1→A2 A2→A3
    assert buffer_capacities(LINE) == [1, 1, 5, 1, 5, 1, 1]


def test_line_needs_one_capacity_per_gap():
    with pytest.raises(ValueError):
        make([spec("A"), spec("B")], caps=[])


# ----- flow -----


def test_unit_passes_every_machine_in_order_and_leaves_good_from_last():
    line = make([spec("A"), spec("B"), spec("C")], orders=units(1), free_run=False)
    seen = []
    for _ in range(40):
        line.step(1.0, NOW)
        seen.append(next((m.spec.code for m in line.machines if m.unit), None))
        if line.released and not line.wip():
            break
    order = [c for i, c in enumerate(seen) if c and (i == 0 or seen[i - 1] != c)]
    assert order == ["A", "B", "C"]
    assert line.machines[2].good_total == 1


def test_good_event_payload_matches_spec():
    line = make([spec("A"), spec("B")], orders=units(1), free_run=False)
    events = run(line, 25)
    assert events == [
        {
            "kind": "unit",
            "ts": "2026-12-08T09:00:00.000+00:00",
            "unit_id": "U000000001",
            "work_order_id": 17,
            "vehicle_model": "AVANTE",
            "equipment": "B",
            "result": "GOOD",
        }
    ]


def test_throughput_is_set_by_slowest_machine():
    line = make([spec("A", cycle=10), spec("B", cycle=20), spec("C", cycle=10)])
    events = run(line, 2000)
    assert 95 <= len(events) <= 100  # one unit per 20 s


def test_leftover_time_carries_into_next_unit_with_large_step():
    line = make([spec("A", cycle=10)])
    events = run(line, 10, dt=25.0)  # 250 s with 25 s steps
    assert len(events) == 25


def test_units_are_conserved():
    line = make([spec("A", ng_rate=0.2), spec("B", ng_rate=0.2), spec("C", ng_rate=0.2)], seed=3)
    events = run(line, 3000)
    assert len(events) + line.wip() == line.released
    assert len({e["unit_id"] for e in events}) == len(events)  # one event per unit


# ----- idle reasons -----


def test_first_machine_no_order_without_work_orders_and_free_run_off():
    line = make([spec("A"), spec("B")], free_run=False)
    run(line, 1)
    assert state(line, 0) == ("IDLE", "NO_ORDER")
    assert state(line, 1) == ("IDLE", "STARVED")


def test_unit_finishes_exactly_at_cycle_time_with_small_steps():
    line = make([spec("A", cycle=10)])
    assert run(line, 9) == []
    assert len(run(line, 1)) == 1  # 10 × 1 s steps = one 10 s cycle, despite float sums


def test_free_run_releases_units_without_work_order():
    line = make([spec("A")], free_run=True)
    events = run(line, 25)
    assert events and all(e["work_order_id"] is None and e["vehicle_model"] is None for e in events)


def test_downstream_is_starved_behind_slow_machine():
    line = make([spec("A", cycle=30), spec("B", cycle=5)])
    statuses = []
    for _ in range(300):
        line.step(1.0, NOW)
        statuses.append(state(line, 1))
    assert ("IDLE", "STARVED") in statuses and ("RUN", None) in statuses


def test_upstream_is_blocked_when_buffer_full():
    line = make([spec("A", cycle=5), spec("B", cycle=30)], caps=[1])
    run(line, 60)
    assert state(line, 0) == ("IDLE", "BLOCKED")
    assert len(line.buffers[0]) == 1  # full at capacity
    assert line.machines[0].unit is not None and line.machines[0].finished  # holds the finished unit


def test_buffer_never_exceeds_capacity():
    line = make([spec("A", cycle=2), spec("B", cycle=30)], caps=[5])
    for _ in range(500):
        line.step(3.0, NOW)
        assert len(line.buffers[0]) <= 5


def test_idle_reason_is_null_unless_idle():
    line = make([spec("A", cycle=5), spec("B", cycle=30)])
    for _ in range(100):
        for p in line.step(1.0, NOW)[0]:
            assert (p["status"] == "IDLE") == (p["idle_reason"] is not None)


# ----- DOWN -----


def test_down_holds_unit_blocks_upstream_and_starves_downstream():
    line = make([spec("A"), spec("B"), spec("C")])
    run(line, 35)
    b = line.machines[1]
    b.inject_fault()
    b.degradation = 0.999
    run(line, 5)
    assert b.status == Status.DOWN and b.unit is not None
    run(line, 60)
    assert state(line, 0) == ("IDLE", "BLOCKED")
    assert state(line, 1) == ("DOWN", None)
    assert state(line, 2) == ("IDLE", "STARVED")


def test_repair_continues_remaining_work_on_held_unit():
    line = make([spec("A", cycle=100)], free_run=False, orders=units(1, wo=1, model="M"))
    m = line.machines[0]
    run(line, 40)  # 40 % done
    m.status = Status.DOWN  # stop with the unit inside
    held = m.unit
    run(line, 100)
    assert m.unit is held and run(line, 0) == []
    m.repair()
    events = run(line, 59)
    assert events == []
    events = run(line, 2)
    assert [e["unit_id"] for e in events] == [held.unit_id]
    assert 99 <= m.last_cycle_s <= 102  # work time only, not the time spent DOWN


# ----- NG -----


def test_ng_unit_leaves_at_judging_machine_and_does_not_go_further():
    line = make([spec("A", ng_rate=1.0), spec("B")], free_run=False, orders=units(1, wo=9, model="M"))
    events = run(line, 40)
    assert [(e["equipment"], e["result"]) for e in events] == [("A", "NG")]
    assert line.machines[0].ng_total == 1 and line.machines[0].good_total == 0
    assert line.machines[1].good_total == 0 and not line.buffers[0]


def test_counts_match_events():
    line = make([spec("A", ng_rate=0.1), spec("B", ng_rate=0.1)], seed=5)
    events = run(line, 2000)
    a, b = line.machines
    assert a.ng_total == sum(e["equipment"] == "A" and e["result"] == "NG" for e in events)
    assert b.good_total == sum(e["result"] == "GOOD" for e in events)


# ----- ids, wip -----


def test_unit_id_is_boot_id_and_release_number():
    assert boot_id(NOW) == "20261208090000"
    line = build_line(Settings(), NOW)  # SIM_FREE_RUN default true
    run(line, 1)
    assert line.machines[0].unit.unit_id == "20261208090000-1"
    assert all(re.fullmatch(r"\d{14}-\d+", e["unit_id"]) for e in run(line, 2000, dt=10.0))


def test_telemetry_work_order_id_is_unit_on_machine():
    line = make([spec("A", cycle=100)], free_run=False, orders=units(1, model="M"))
    tele, _ = line.step(1.0, NOW)
    assert tele[0]["work_order_id"] == 17
    tele, _ = line.step(100.0, NOW)
    assert tele[0]["work_order_id"] is None


def test_restart_loses_wip_and_ids_do_not_repeat():
    first = build_line(Settings(), NOW)
    second = build_line(Settings(), datetime(2026, 12, 8, 9, 5, 0, tzinfo=timezone.utc))
    assert first.boot_id != second.boot_id and second.wip() == 0


# ----- commands -----


def test_handle_command():
    line = build_line(Settings(), NOW)
    assert "injected" in handle_command(line, {"command": "fault", "equipment": "BODY-01"})
    assert line.by_code["BODY-01"].fault_active
    assert "repaired" in handle_command(line, {"command": "repair", "equipment": "BODY-01"})
    assert "unknown equipment" in handle_command(line, {"command": "fault", "equipment": "X"})
    assert "unknown command" in handle_command(line, {"command": "explode", "equipment": "BODY-01"})


def dispatch_body(boot, unit_ids, wo=17):
    return json.dumps(
        {"ts": "x", "boot_id": boot, "units": [{"unit_id": u, "work_order_id": wo, "vehicle_model": "A"} for u in unit_ids]}
    ).encode()


def test_handle_dispatch_applies_valid_and_ignores_invalid():
    line = build_line(Settings(free_run=False), NOW)
    assert "applied: 2 units" in handle_dispatch(line, dispatch_body(line.boot_id, ["U1", "U2"]))
    assert line.orders.waiting() == 2
    assert "invalid" in handle_dispatch(line, b"not json")
    assert "invalid" in handle_dispatch(line, b'{"units": [{"unit_id": "U3"}]}')
    assert line.orders.waiting() == 2  # an invalid message changes nothing


def test_handle_dispatch_for_another_boot_launches_nothing():
    line = build_line(Settings(free_run=False), NOW)
    result = handle_dispatch(line, dispatch_body("20261208080000", ["U1"]))
    assert "not used" in result and "waiting for MES" in result
    run(line, 3)
    assert state(line, 0) == ("IDLE", "NO_ORDER")


# ----- launch (spec §2 launch payload, D-21) -----


def test_launch_event_payload_matches_spec():
    line = make([spec("A"), spec("B")], orders=units(1), free_run=False)
    events = run_all(line, 1)
    assert events == [
        {
            "kind": "launch",
            "ts": "2026-12-08T09:00:00.000+00:00",
            "unit_id": "U000000001",
            "work_order_id": 17,
            "vehicle_model": "AVANTE",
            "equipment": "A",
            "boot_id": "B",
        }
    ]


def test_launch_comes_before_unit_event_of_same_unit_and_ids_are_mes_ids():
    line = make([spec("A"), spec("B")], orders=units(3), free_run=False)
    events = run_all(line, 200)
    ids = ["U000000001", "U000000002", "U000000003"]
    assert [e["unit_id"] for e in events if e["kind"] == "launch"] == ids  # dispatch order
    assert sorted(e["unit_id"] for e in events if e["kind"] == "unit") == ids
    for uid in ids:
        kinds = [e["kind"] for e in events if e["unit_id"] == uid]
        assert kinds == ["launch", "unit"]


def test_free_run_units_send_no_launch():
    line = make([spec("A")], free_run=True)
    events = run_all(line, 25)
    assert events and all(e["kind"] == "unit" for e in events)


def test_cancelled_unit_is_not_launched_but_unit_on_line_finishes():
    line = make([spec("A", cycle=10), spec("B", cycle=10)], orders=units(3), free_run=False)
    run_all(line, 1)  # U1 launched
    line.orders.apply(Dispatch("B", units(3)[2:]))  # U2 cancelled, U3 still wanted
    events = run_all(line, 100)
    assert [e["unit_id"] for e in events if e["kind"] == "launch"] == ["U000000003"]
    assert sorted(e["unit_id"] for e in events if e["kind"] == "unit") == ["U000000001", "U000000003"]


def test_old_list_sent_again_does_not_launch_twice():
    line = make([spec("A"), spec("B")], orders=units(2), free_run=False)
    events = run_all(line, 30)
    line.orders.apply(Dispatch("B", units(2)))  # MES has not processed the launches yet
    events += run_all(line, 100)
    launches = [e["unit_id"] for e in events if e["kind"] == "launch"]
    assert launches == ["U000000001", "U000000002"]
    assert state(line, 0) == ("IDLE", "NO_ORDER")
