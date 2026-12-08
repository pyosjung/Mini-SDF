"""UNS topics and incoming message checks (docs/spec.md §2)."""

import json

import pytest
from ingest.connection import CONNECTION_PREFIX
from ingest.main import CONNECTION_TOPIC, alarm_process
from ingest.topics import TELEMETRY_FILTER, UNIT_FILTER, equipment_topic, parse_unit

UNIT = {
    "ts": "2026-12-08T09:00:00.000+00:00",
    "unit_id": "20261208090000-153",
    "work_order_id": 17,
    "vehicle_model": "AVANTE",
    "equipment": "PAINT-02",
    "result": "NG",
}


def test_subscription_filters():
    assert TELEMETRY_FILTER == "msdf/plant1/+/line1/+/telemetry"
    assert UNIT_FILTER == "msdf/plant1/+/line1/+/unit"
    assert CONNECTION_PREFIX == "msdf/plant1/sys/connection/"
    assert CONNECTION_TOPIC == "msdf/plant1/sys/connection/ingest"


def test_alarm_topic_per_equipment():
    assert equipment_topic("ASSY", "ASSY-02", "alarm") == "msdf/plant1/assy/line1/ASSY-02/alarm"


def test_alarm_process_from_telemetry_or_code_prefix():
    assert alarm_process({"ASSY-02": "ASSY"}, "ASSY-02") == "ASSY"
    assert alarm_process({}, "PAINT-01") == "PAINT"


def test_parse_unit_accepts_spec_payload():
    assert parse_unit(json.dumps(UNIT).encode()) == UNIT


def test_parse_unit_accepts_free_run_unit_without_work_order():
    free = {**UNIT, "work_order_id": None, "vehicle_model": None, "result": "GOOD"}
    assert parse_unit(json.dumps(free).encode()) == free


@pytest.mark.parametrize(
    "change",
    [
        {"unit_id": None},
        {"ts": None},
        {"equipment": None},
        {"result": "MAYBE"},
        {"unit_id": 153},
        {"work_order_id": "17"},
        {"work_order_id": True},
    ],
)
def test_parse_unit_rejects_bad_fields(change):
    assert parse_unit(json.dumps({**UNIT, **change}).encode()) is None


def test_parse_unit_rejects_non_object():
    assert parse_unit(b"not json") is None
    assert parse_unit(b"[1]") is None
    assert parse_unit(b"\xff") is None
