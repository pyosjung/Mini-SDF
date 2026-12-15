"""Launch sequence and dispatch rules (docs/spec.md §2 dispatch payload, D-21)."""

import pytest
from simulator.orders import FREE_RUN, LAUNCH_MEMORY, Dispatch, OrderQueue, PlannedUnit, Release, parse_dispatch

BOOT = "20261210090000"
OLD_BOOT = "20261210080000"


def pu(n, wo=17, model="AVANTE"):
    return PlannedUnit(f"U{n:09d}", wo, model)


def rel(n, wo=17, model="AVANTE"):
    return Release(f"U{n:09d}", wo, model)


def take(q, n):
    return [q.next_release() for _ in range(n)]


def queue(free_run=False):
    return OrderQueue(free_run=free_run, boot_id=BOOT)


def raw(units, boot=BOOT):
    return {"ts": "x", "boot_id": boot, "units": units}


def u(n, wo=17, model="AVANTE"):
    return {"unit_id": f"U{n:09d}", "work_order_id": wo, "vehicle_model": model}


# ----- launch order -----


def test_launches_in_list_order_then_no_order():
    q = queue()
    q.apply(Dispatch(BOOT, [pu(1), pu(2, wo=18, model="SONATA")]))
    assert take(q, 3) == [rel(1), rel(2, wo=18, model="SONATA"), None]


def test_nothing_launched_before_any_dispatch():
    assert queue().next_release() is None


def test_same_list_sent_again_launches_nothing_twice():
    q = queue()
    q.apply(Dispatch(BOOT, [pu(1), pu(2)]))
    assert q.next_release() == rel(1)
    assert q.apply(Dispatch(BOOT, [pu(1), pu(2)]))  # MES has not processed the launch of U1 yet
    assert take(q, 2) == [rel(2), None]
    assert q.launched("U000000001") and q.launched("U000000002")


def test_newer_list_without_launched_unit_continues():
    q = queue()
    q.apply(Dispatch(BOOT, [pu(1), pu(2)]))
    q.next_release()
    q.apply(Dispatch(BOOT, [pu(2), pu(3)]))  # MES processed the launch of U1
    assert take(q, 3) == [rel(2), rel(3), None]


def test_unit_missing_from_latest_list_is_cancelled():
    q = queue()
    q.apply(Dispatch(BOOT, [pu(1), pu(2), pu(3)]))
    q.apply(Dispatch(BOOT, [pu(1), pu(3)]))
    assert take(q, 3) == [rel(1), rel(3), None]


def test_empty_list_clears_the_queue():
    q = queue()
    q.apply(Dispatch(BOOT, [pu(1)]))
    q.apply(Dispatch(BOOT, []))
    assert q.next_release() is None and q.waiting() == 0


def test_returned_wip_put_back_in_front_is_launched_first():
    # spec §6: MES puts units lost by a restart (relaunch_count > 0) before the rest
    q = queue()
    q.apply(Dispatch(BOOT, [pu(7), pu(1), pu(2)]))
    assert take(q, 3) == [rel(7), rel(1), rel(2)]


def test_waiting_counts_units_not_launched_yet():
    q = queue()
    q.apply(Dispatch(BOOT, [pu(1), pu(2), pu(3)]))
    q.next_release()
    assert q.waiting() == 2


# ----- boot handshake (spec §2 dispatch "재시작") -----


def test_list_for_another_boot_is_not_used():
    q = queue()
    assert not q.apply(Dispatch(OLD_BOOT, [pu(1)]))
    assert q.next_release() is None and q.waiting() == 0


def test_list_without_boot_is_not_used():
    q = queue()
    assert not q.apply(Dispatch(None, [pu(1)]))
    assert q.next_release() is None


def test_list_for_another_boot_replaces_a_valid_one():
    # dispatch is a state: the latest message wins, even when it cannot be used
    q = queue()
    q.apply(Dispatch(BOOT, [pu(1), pu(2)]))
    q.apply(Dispatch(OLD_BOOT, [pu(2)]))
    assert q.next_release() is None


def test_own_boot_after_old_boot_starts_launching():
    q = queue()
    q.apply(Dispatch(OLD_BOOT, [pu(1), pu(2)]))  # old retained / remembered by the gateway
    assert q.next_release() is None
    assert q.apply(Dispatch(BOOT, [pu(2)]))  # MES finished the old boot: U1 was completed
    assert take(q, 2) == [rel(2), None]


def test_free_run_ignores_boot_and_fills_gaps():
    q = queue(free_run=True)
    assert q.next_release() == FREE_RUN
    q.apply(Dispatch(OLD_BOOT, [pu(1)]))
    assert q.next_release() == FREE_RUN
    q.apply(Dispatch(BOOT, [pu(1)]))
    assert take(q, 2) == [rel(1), FREE_RUN]


# ----- payload validation -----


def test_parse_valid_dispatch():
    d = parse_dispatch(raw([u(1), u(2, wo=18, model="SONATA")]))
    assert d == Dispatch(BOOT, [pu(1), pu(2, wo=18, model="SONATA")])


def test_parse_null_boot_and_empty_units():
    assert parse_dispatch(raw([], boot=None)) == Dispatch(None, [])
    assert parse_dispatch({"units": []}) == Dispatch(None, [])  # boot_id missing = null


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        {"ts": "x"},  # no units
        {"units": {}},
        raw([u(1)], boot=20261210090000),  # boot_id must be a string
        raw(["U1"]),
        raw([{"work_order_id": 17, "vehicle_model": "A"}]),  # no unit_id
        raw([{**u(1), "unit_id": ""}]),
        raw([{**u(1), "unit_id": 1}]),
        raw([{**u(1), "work_order_id": "17"}]),
        raw([{**u(1), "work_order_id": True}]),
        raw([{**u(1), "work_order_id": None}]),  # MES units always have a work order
        raw([{**u(1), "vehicle_model": ""}]),
        raw([u(1), u(1)]),  # same unit twice
        {"ts": "x", "orders": []},  # old (before D-21) format
    ],
)
def test_parse_rejects_invalid_dispatch(data):
    assert parse_dispatch(data) is None


def test_one_bad_unit_rejects_whole_message():
    assert parse_dispatch(raw([u(1), {"unit_id": "U2"}])) is None


# ----- launch memory (docs/spec.md §1 "투입 기억") -----


def test_launch_memory_keeps_the_last_1000():
    q = queue()
    q.apply(Dispatch(BOOT, [pu(n) for n in range(1, LAUNCH_MEMORY + 2)]))
    take(q, LAUNCH_MEMORY)
    assert q.launched(pu(1).unit_id)  # the 1000th launch: still all remembered
    assert len(q.launched_ids()) == LAUNCH_MEMORY
    assert q.next_release() == rel(LAUNCH_MEMORY + 1)  # the 1001st pushes out the oldest
    assert not q.launched(pu(1).unit_id) and q.launched(pu(2).unit_id)
    assert len(q.launched_ids()) == LAUNCH_MEMORY


def test_restore_keeps_list_and_launch_order():
    q = OrderQueue.restore(False, BOOT, [pu(1), pu(2), pu(3)], [pu(1).unit_id])
    assert q.units == [pu(1), pu(2), pu(3)] and q.waiting() == 2
    assert take(q, 3) == [rel(2), rel(3), None]
    assert q.launched_ids() == [pu(1).unit_id, pu(2).unit_id, pu(3).unit_id]
