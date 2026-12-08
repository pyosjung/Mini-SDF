from ingest.topics import parse_telemetry as parse
from ingest.rules import RuleEngine


def t(**kw):
    base = {
        "ts": "2026-12-08T00:00:00+00:00",
        "equipment": "ASSY-02",
        "status": "RUN",
        "vibration_mm_s": 2.0,
        "temperature_c": 36.0,
    }
    base.update(kw)
    return base


def names(alarms):
    return sorted(a.rule for a in alarms)


def test_healthy_telemetry_raises_nothing():
    assert RuleEngine().evaluate(t(), now=0) == []


def test_vibration_levels():
    assert names(RuleEngine().evaluate(t(vibration_mm_s=8.0), 0)) == ["vibration_warn"]
    assert names(RuleEngine().evaluate(t(vibration_mm_s=12.0), 0)) == ["vibration_critical", "vibration_warn"]


def test_down_status_and_null_fields():
    alarms = RuleEngine().evaluate(t(status="DOWN", vibration_mm_s=None), 0)
    assert names(alarms) == ["equipment_down"]
    assert alarms[0].value is None and alarms[0].level == "CRITICAL"


def test_cooldown_per_equipment_and_rule():
    e = RuleEngine(cooldown_s=60)
    assert len(e.evaluate(t(vibration_mm_s=8.0), now=0)) == 1
    assert e.evaluate(t(vibration_mm_s=8.0), now=30) == []
    # different equipment is independent
    assert len(e.evaluate(t(equipment="BODY-01", vibration_mm_s=8.0), now=30)) == 1
    assert len(e.evaluate(t(vibration_mm_s=8.0), now=61)) == 1


def test_parse_rejects_bad_payloads():
    assert parse(b"not json") is None
    assert parse(b"[1, 2]") is None
    assert parse(b'{"equipment": "X"}') is None
    assert parse(b'{"ts": "x", "equipment": "X", "status": "RUN"}')["equipment"] == "X"
