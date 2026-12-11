import json
from datetime import datetime, timedelta, timezone

import pytest

from gateway.payloads import (
    VARIABLES,
    connection_payload,
    dispatch_text,
    event_message,
    format_ts,
    parse_cmd,
    parse_units,
    status_payload,
    telemetry_payload,
    unit_payload,
)

TS = datetime(2026, 12, 8, 9, 0, 0, 123000, tzinfo=timezone.utc)


def values(**over):
    base = {
        "ts": TS, "seq": 7, "process": "ASSY", "status": "IDLE", "idle_reason": "STARVED",
        "work_order_id": None, "cycle_time_s": None, "vibration_mm_s": 2.61, "current_a": 12.4,
        "temperature_c": 36.2, "good_total": 120, "ng_total": 2,
    }
    base.update(over)
    return [base[field] for _, field in VARIABLES]


def test_variables_follow_spec_table():
    assert [name for name, _ in VARIABLES] == [
        "Ts", "Seq", "Process", "Status", "IdleReason", "WorkOrderId", "CycleTimeS",
        "VibrationMmS", "CurrentA", "TemperatureC", "GoodTotal", "NgTotal",
    ]


def test_telemetry_payload_has_spec_fields_in_order():
    p = telemetry_payload("ASSY-02", values())
    assert list(p) == [
        "ts", "seq", "equipment", "process", "status", "idle_reason", "work_order_id", "cycle_time_s",
        "vibration_mm_s", "current_a", "temperature_c", "good_total", "ng_total",
    ]
    assert p["ts"] == "2026-12-08T09:00:00.123+00:00"
    assert p["equipment"] == "ASSY-02" and p["seq"] == 7
    assert p["work_order_id"] is None and p["cycle_time_s"] is None  # OPC UA Null → JSON null
    assert json.loads(json.dumps(p))["work_order_id"] is None


def test_telemetry_payload_rejects_wrong_value_count():
    with pytest.raises(ValueError):
        telemetry_payload("ASSY-02", values()[:-1])


def test_format_ts_naive_is_utc_and_other_zones_converted():
    assert format_ts(datetime(2026, 12, 8, 9, 0, 0)) == "2026-12-08T09:00:00.000+00:00"
    kst = timezone(timedelta(hours=9))
    assert format_ts(datetime(2026, 12, 8, 18, 0, 0, tzinfo=kst)) == "2026-12-08T09:00:00.000+00:00"


def test_status_payload_from_telemetry():
    p = telemetry_payload("ASSY-02", values(work_order_id=17))
    assert status_payload(p) == {
        "ts": "2026-12-08T09:00:00.123+00:00", "equipment": "ASSY-02", "status": "IDLE", "idle_reason": "STARVED",
        "work_order_id": 17,
    }


def test_connection_payload():
    assert json.loads(connection_payload("gateway", True, TS)) == {
        "client": "gateway", "online": True, "ts": "2026-12-08T09:00:00.123+00:00",
    }


def test_connection_payload_boot_id_only_when_online():
    assert json.loads(connection_payload("simulator", True, TS, "20261210090000"))["boot_id"] == "20261210090000"
    assert "boot_id" not in json.loads(connection_payload("simulator", False, TS, "20261210090000"))
    assert "boot_id" not in json.loads(connection_payload("simulator", True, TS, None))


@pytest.mark.parametrize(
    "payload, expected",
    [
        (b'{"command": "fault", "equipment": "ASSY-02"}', ("ASSY-02", "InjectFault")),
        (b'{"command": "repair", "equipment": "ASSY-02"}', ("ASSY-02", "Repair")),
        (b'{"command": "explode", "equipment": "ASSY-02"}', "unknown command: explode"),
        (b'{"command": "fault"}', "cmd without equipment"),
        (b'{"command": "fault", "equipment": ""}', "cmd without equipment"),
        (b"not json", "invalid cmd payload"),
        (b"[1]", "invalid cmd payload"),
        (b"\xff", "invalid cmd payload"),
    ],
)
def test_parse_cmd(payload, expected):
    assert parse_cmd(payload) == expected


def test_dispatch_text_keeps_original_and_rejects_non_dispatch():
    raw = '{"ts": "x", "boot_id": null, "units": []}'
    assert dispatch_text(raw.encode()) == raw  # empty units is valid: it clears the queue
    assert dispatch_text(b"") is None  # retained delete
    assert dispatch_text(b"not json") is None
    assert dispatch_text(b'{"units": "x"}') is None
    assert dispatch_text(b'{"ts": "x", "orders": []}') is None  # format before D-21
    assert dispatch_text(b"[]") is None


def test_parse_units_and_unit_payload():
    raw = json.dumps([{"unit_id": "B-1", "result": "GOOD", "unit_seq": 1, "kind": "unit"}])
    events = parse_units(raw)
    assert unit_payload(events[0]) == {"unit_id": "B-1", "result": "GOOD"}
    assert parse_units("[]") == []
    for bad in ('{"a": 1}', '[{"unit_id": "B-1"}]', '[{"unit_seq": true}]'):
        with pytest.raises(ValueError):
            parse_units(bad)


@pytest.mark.parametrize(
    "kind, expected", [("unit", "unit"), ("launch", "launch"), ("scrap", None), (None, None)]
)
def test_event_message_by_kind(kind, expected):
    assert event_message({"kind": kind, "unit_seq": 1}) == expected
