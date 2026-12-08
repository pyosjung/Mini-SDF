"""Work order queue and dispatch rules (docs/spec.md §2 dispatch payload)."""

import pytest
from simulator.orders import Order, OrderQueue, Release, append_order, dispatch_payload, parse_dispatch


def o(wo, remaining, quantity=100, model="AVANTE"):
    return Order(wo, model, quantity, remaining)


def take(q, n):
    return [q.next_release() for _ in range(n)]


def started(free_run=False):
    q = OrderQueue(free_run=free_run)
    q.start()
    return q


def test_releases_in_dispatch_order_and_stops_at_remaining():
    q = started()
    q.apply([o(17, 2), o(18, 1, model="SONATA")])
    assert take(q, 4) == [Release(17, "AVANTE"), Release(17, "AVANTE"), Release(18, "SONATA"), None]


def test_new_order_uses_remaining_not_quantity():
    q = started()
    q.apply([o(17, 63)])
    assert q.left(17) == 63


def test_remaining_zero_releases_nothing():
    q = started()
    q.apply([o(17, 0)])
    assert q.next_release() is None


def test_known_order_ignores_remaining_in_later_dispatch():
    q = started()
    q.apply([o(17, 5)])
    take(q, 2)  # 2 units on the line, MES has no result yet: it still says remaining 5
    q.apply([o(17, 5)])
    assert q.left(17) == 3  # units on the line are not released twice


def test_same_dispatch_twice_gives_same_result():
    q = started()
    q.apply([o(17, 5), o(18, 3)])
    q.apply([o(17, 5), o(18, 3)])
    assert q.left(17) == 5 and q.left(18) == 3


def test_order_removed_from_dispatch_is_not_released():
    q = started()
    q.apply([o(17, 5), o(18, 3)])
    q.apply([o(18, 3)])  # 17 cancelled
    assert take(q, 4) == [Release(18, "AVANTE")] * 3 + [None]


def test_order_appended_later_is_released_after_earlier_ones():
    q = started()
    q.apply([o(17, 1)])
    q.apply([o(17, 1), o(18, 1)])
    assert take(q, 2) == [Release(17, "AVANTE"), Release(18, "AVANTE")]


def test_nothing_released_during_startup_grace():
    q = OrderQueue(free_run=True)
    q.apply([o(17, 5)])
    assert q.next_release() is None  # not even a free-run unit


def test_grace_uses_last_dispatch_only():
    # spec example: 100 ordered, 60 done; old retained says 100, MES re-publish says 40
    q = OrderQueue(free_run=False)
    q.apply([o(17, 100)])
    q.apply([o(17, 40)])
    q.start()
    assert q.left(17) == 40


def test_grace_dispatch_replaces_whole_list():
    q = OrderQueue(free_run=False)
    q.apply([o(17, 5), o(18, 5)])
    q.apply([o(18, 2)])
    q.start()
    assert q.left(17) == 0 and q.left(18) == 2


def test_known_rule_applies_after_grace():
    q = OrderQueue(free_run=False)
    q.apply([o(17, 40)])
    q.start()
    q.apply([o(17, 100)])  # stale value after start: ignored
    assert q.left(17) == 40


def test_free_run_releases_units_without_work_order():
    q = started(free_run=True)
    assert q.next_release() == Release(None, None)


def test_free_run_off_gives_no_order():
    assert started(free_run=False).next_release() is None


def test_free_run_comes_after_work_orders():
    q = started(free_run=True)
    q.apply([o(17, 1)])
    assert take(q, 2) == [Release(17, "AVANTE"), Release(None, None)]


def test_parse_dispatch_valid():
    data = {
        "ts": "2026-12-08T09:00:00.000+00:00",
        "orders": [{"work_order_id": 17, "vehicle_model": "AVANTE", "quantity": 100, "remaining": 63}],
    }
    assert parse_dispatch(data) == [o(17, 63)]
    assert parse_dispatch({"ts": "x", "orders": []}) == []


@pytest.mark.parametrize(
    "orders",
    [
        None,
        "x",
        [{"work_order_id": "17", "vehicle_model": "A", "quantity": 1, "remaining": 1}],
        [{"work_order_id": True, "vehicle_model": "A", "quantity": 1, "remaining": 1}],
        [{"work_order_id": 17, "vehicle_model": "", "quantity": 1, "remaining": 1}],
        [{"work_order_id": 17, "vehicle_model": "A", "quantity": 0, "remaining": 0}],
        [{"work_order_id": 17, "vehicle_model": "A", "quantity": 5, "remaining": 6}],
        [{"work_order_id": 17, "vehicle_model": "A", "quantity": 5, "remaining": -1}],
        [{"work_order_id": 17, "vehicle_model": "A", "quantity": 5}],
        [{"work_order_id": 17, "vehicle_model": "A", "quantity": 5, "remaining": 5}] * 2,  # duplicate id
        [{"work_order_id": 17, "vehicle_model": "A", "quantity": 5, "remaining": 5}, "bad"],
    ],
)
def test_parse_dispatch_rejects_invalid(orders):
    assert parse_dispatch({"orders": orders}) is None


def test_parse_dispatch_rejects_non_object():
    assert parse_dispatch([1]) is None and parse_dispatch(None) is None


def test_append_order_adds_at_end_with_full_remaining():
    assert append_order([o(17, 3)], 18, "SONATA", 50) == [o(17, 3), Order(18, "SONATA", 50, 50)]


def test_append_order_rejects_duplicate_and_non_positive():
    with pytest.raises(ValueError):
        append_order([o(17, 3)], 17, "AVANTE", 10)
    with pytest.raises(ValueError):
        append_order([], 18, "AVANTE", 0)


def test_dispatch_payload_round_trip():
    orders = [o(17, 63), Order(18, "SONATA", 50, 50)]
    assert parse_dispatch(dispatch_payload(orders, "2026-12-08T09:00:00.000+00:00")) == orders
