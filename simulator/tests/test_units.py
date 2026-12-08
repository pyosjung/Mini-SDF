import pytest

from simulator.units import FETCH_LIMIT, UnitBuffer


def ev(n):
    return {"unit_id": f"B-{n}", "result": "GOOD"}


def test_append_numbers_events_from_one():
    buf = UnitBuffer(10)
    assert buf.last_seq == 0
    assert buf.append(ev(1)) == 1
    assert buf.append(ev(2)) == 2
    assert buf.last_seq == 2
    assert [e["unit_seq"] for e in buf.fetch(0)] == [1, 2]
    assert buf.fetch(0)[0]["unit_id"] == "B-1"


def test_fetch_after_returns_only_newer_oldest_first():
    buf = UnitBuffer(10)
    for n in range(1, 6):
        buf.append(ev(n))
    assert [e["unit_seq"] for e in buf.fetch(3)] == [4, 5]
    assert buf.fetch(5) == []  # caller has everything
    assert buf.fetch(99) == []  # ahead of the buffer (e.g. stale position): nothing
    assert UnitBuffer(3).fetch(0) == []  # empty


def test_fetch_limit_100():
    buf = UnitBuffer(1000)
    for n in range(1, 251):
        buf.append(ev(n))
    first = buf.fetch(0)
    assert len(first) == FETCH_LIMIT == 100
    assert first[-1]["unit_seq"] == 100
    assert [e["unit_seq"] for e in buf.fetch(200)][:1] == [201]
    assert len(buf.fetch(200)) == 50


def test_pushed_out_events_show_as_gap():
    """Capacity boundary: the oldest events drop out; fetch starts at the oldest kept one."""
    buf = UnitBuffer(3)
    for n in range(1, 6):
        buf.append(ev(n))
    got = buf.fetch(0)
    assert [e["unit_seq"] for e in got] == [3, 4, 5]  # 1 and 2 were lost; gateway sees After+1 < 3
    assert [e["unit_seq"] for e in buf.fetch(2)] == [3, 4, 5]
    assert [e["unit_seq"] for e in buf.fetch(3)] == [4, 5]


def test_capacity_must_be_positive():
    with pytest.raises(ValueError):
        UnitBuffer(0)


def test_appended_event_is_copied():
    buf = UnitBuffer(2)
    e = ev(1)
    buf.append(e)
    assert "unit_seq" not in e
