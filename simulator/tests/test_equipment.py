import random
from datetime import datetime, timezone

from simulator.config import LINE
from simulator.equipment import FAULT_DURATION_S, Equipment, Status
from simulator.main import build_line, connection_payload, handle_command

NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


def make(code="ASSY-02", seed=1):
    spec = next(s for s in LINE if s.code == code)
    m = Equipment(spec=spec, rng=random.Random(seed))
    m.idle_probability_per_s = 0.0  # deterministic status for tests
    return m


def run(m, seconds, dt=10.0):
    out = []
    for _ in range(int(seconds / dt)):
        out.append(m.step(dt, NOW))
    return out


def test_healthy_machine_produces_at_nominal_rate():
    m = make()
    run(m, 52 * 100)
    total = m.good_total + m.ng_total
    assert 95 <= total <= 100
    assert m.status == Status.RUN


def test_payload_matches_spec_fields():
    p = make().step(1.0, NOW)
    assert set(p) == {
        "ts",
        "seq",
        "equipment",
        "process",
        "status",
        "cycle_time_s",
        "vibration_mm_s",
        "current_a",
        "temperature_c",
        "good_total",
        "ng_total",
    }
    assert p["equipment"] == "ASSY-02" and p["process"] == "ASSY"


def test_fault_raises_vibration_then_stops():
    m = make()
    healthy = sum(p["vibration_mm_s"] for p in run(m, 300)) / 30
    m.inject_fault()
    trace = run(m, FAULT_DURATION_S + 20)
    vib = [p["vibration_mm_s"] for p in trace]
    peak = max(vib)
    assert peak > 11.2 > healthy  # crosses the critical rule before failing
    assert m.status == Status.DOWN
    assert trace[-1]["vibration_mm_s"] < 0.5  # stopped machine is quiet


def test_every_machine_crosses_alarm_rules_before_failing():
    for spec in LINE:
        m = make(spec.code)
        m.inject_fault()
        run(m, FAULT_DURATION_S - 20)
        assert max(m.step(1.0, NOW)["vibration_mm_s"] for _ in range(10)) > 11.2, spec.code


def test_degradation_is_gradual_so_early_detection_is_possible():
    m = make()
    m.inject_fault()
    run(m, FAULT_DURATION_S * 0.4)
    # 40% of the way to failure: noticeably elevated but still below the 7.1 warning rule
    vib = [m.step(1.0, NOW)["vibration_mm_s"] for _ in range(50)]
    mean = sum(vib) / len(vib)
    assert m.spec.base_vibration * 1.4 < mean < 7.1


def test_repair_restores_machine():
    m = make()
    m.inject_fault()
    run(m, FAULT_DURATION_S + 20)
    m.repair()
    assert m.status == Status.RUN and m.degradation == 0.0
    before = m.good_total + m.ng_total
    run(m, 600)
    assert m.good_total + m.ng_total > before


def test_handle_command():
    line = build_line(seed=7)
    assert "injected" in handle_command(line, {"command": "fault", "equipment": "BODY-01"})
    assert line["BODY-01"].fault_active
    assert "unknown equipment" in handle_command(line, {"command": "fault", "equipment": "X"})
    assert "unknown command" in handle_command(line, {"command": "explode", "equipment": "BODY-01"})


def test_seq_increases_by_one_per_step():
    m = make()
    seqs = [p["seq"] for p in run(m, 50)]
    assert seqs == [1, 2, 3, 4, 5]


def test_connection_payload_format():
    import json

    assert json.loads(connection_payload("simulator", False, NOW)) == {
        "client": "simulator",
        "online": False,
        "ts": "2026-12-08T00:00:00.000+00:00",
    }
