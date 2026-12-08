"""UNS topics (docs/spec.md §2) and the CLI helpers that use them."""

import pytest
from simulator.control import cmd_topic, current_orders
from simulator.orders import Order
from simulator.topics import CMD_FILTER, DISPATCH_TOPIC, area, connection_topic, equipment_topic


@pytest.mark.parametrize("process, expected", [("BODY", "body"), ("PAINT", "paint"), ("ASSY", "assy")])
def test_area_is_lower_case_process(process, expected):
    assert area(process) == expected


def test_equipment_topics_follow_isa95_levels():
    assert equipment_topic("ASSY", "ASSY-02", "telemetry") == "msdf/plant1/assy/line1/ASSY-02/telemetry"
    assert equipment_topic("PAINT", "PAINT-02", "unit") == "msdf/plant1/paint/line1/PAINT-02/unit"


def test_non_equipment_topics():
    assert DISPATCH_TOPIC == "msdf/plant1/mes/dispatch"
    assert connection_topic("simulator") == "msdf/plant1/sys/connection/simulator"
    assert CMD_FILTER == "msdf/plant1/+/line1/+/cmd"


def test_cli_finds_cmd_topic_from_equipment_code():
    assert cmd_topic("BODY-01") == "msdf/plant1/body/line1/BODY-01/cmd"
    assert cmd_topic("NOPE-01") is None


def test_current_orders_from_retained_dispatch():
    assert current_orders(None) == []
    body = b'{"ts": "x", "orders": [{"work_order_id": 17, "vehicle_model": "A", "quantity": 3, "remaining": 2}]}'
    assert current_orders(body) == [Order(17, "A", 3, 2)]


def test_current_orders_refuses_invalid_retained_dispatch():
    with pytest.raises(ValueError):
        current_orders(b"garbage")
