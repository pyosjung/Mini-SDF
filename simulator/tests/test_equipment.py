"""Equipment signals and health (docs/spec.md §2 cmd, telemetry). Driven through a one-machine line,
which always has work (free run) and can always pass units on, so it never waits."""

import json
from datetime import datetime, timezone

from simulator.config import LINE
from simulator.equipment import FAULT_DURATION_S, Status
from simulator.line import Line
from simulator.main import connection_payload
from simulator.orders import OrderQueue

NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


def solo(code="ASSY-02", seed=1):
    spec = next(s for s in LINE if s.code == code)
    orders = OrderQueue(free_run=True)
    orders.start()
    line = Line([spec], [], orders, boot_id="B", seed=seed)
    return line, line.machines[0]


def run(line, seconds, dt=10.0):
    out = []
    for _ in range(int(seconds / dt)):
        out += line.step(dt, NOW)[0]
    return out


def test_healthy_machine_produces_at_nominal_rate():
    line, m = solo()
    trace = run(line, 52 * 100)
    total = m.good_total + m.ng_total
    assert 99 <= total <= 100  # leftover time carries into the next unit: no loss per cycle
    assert all(p["status"] == "RUN" for p in trace)  # no random IDLE (spec §1)


def test_payload_matches_spec_fields():
    line, _ = solo()
    p = run(line, 10)[0]
    assert set(p) == {
        "ts",
        "seq",
        "equipment",
        "process",
        "status",
        "idle_reason",
        "work_order_id",
        "cycle_time_s",
        "vibration_mm_s",
        "current_a",
        "temperature_c",
        "good_total",
        "ng_total",
    }
    assert p["equipment"] == "ASSY-02" and p["process"] == "ASSY"
    assert p["status"] == "RUN" and p["idle_reason"] is None
    assert p["cycle_time_s"] is None  # nothing finished yet


def test_cycle_time_is_close_to_nominal_when_healthy():
    line, m = solo()
    run(line, 52 * 3)
    assert abs(m.last_cycle_s - 52) < 2


def test_fault_raises_vibration_then_stops():
    line, m = solo()
    healthy = sum(p["vibration_mm_s"] for p in run(line, 300)) / 30
    m.inject_fault()
    trace = run(line, FAULT_DURATION_S + 20)
    peak = max(p["vibration_mm_s"] for p in trace)
    assert peak > 11.2 > healthy  # crosses the critical rule before failing
    assert m.status == Status.DOWN and trace[-1]["status"] == "DOWN"
    assert trace[-1]["vibration_mm_s"] < 0.5  # stopped machine is quiet


def test_down_after_fault_duration_not_before():
    line, m = solo()
    m.inject_fault()
    run(line, FAULT_DURATION_S - 10)
    assert m.status != Status.DOWN
    run(line, 10)
    assert m.status == Status.DOWN


def test_every_machine_crosses_alarm_rules_before_failing():
    for spec in LINE:
        line, m = solo(spec.code)
        m.inject_fault()
        run(line, FAULT_DURATION_S - 20)
        assert max(p["vibration_mm_s"] for p in run(line, 10, dt=1.0)) > 11.2, spec.code


def test_degradation_is_gradual_so_early_detection_is_possible():
    line, m = solo()
    m.inject_fault()
    run(line, FAULT_DURATION_S * 0.4)
    # 40% of the way to failure: noticeably elevated but still below the 7.1 warning rule
    vib = [p["vibration_mm_s"] for p in run(line, 50, dt=1.0)]
    mean = sum(vib) / len(vib)
    assert m.spec.base_vibration * 1.4 < mean < 7.1


def test_repair_restores_machine_and_resumes_production():
    line, m = solo()
    m.inject_fault()
    run(line, FAULT_DURATION_S + 20)
    m.repair()
    assert m.status == Status.RUN and m.degradation == 0.0
    before = m.good_total + m.ng_total
    run(line, 600)
    assert m.good_total + m.ng_total > before


def test_seq_increases_by_one_per_step():
    line, _ = solo()
    assert [p["seq"] for p in run(line, 50)] == [1, 2, 3, 4, 5]


def test_connection_payload_format():
    assert json.loads(connection_payload("simulator", False, NOW)) == {
        "client": "simulator",
        "online": False,
        "ts": "2026-12-08T00:00:00.000+00:00",
    }
