from datetime import datetime, timezone

from ingest.connection import connection_payload, parse_connection
from ingest.sequence import Gap, SeqTracker


def test_consecutive_seq_has_no_gap():
    s = SeqTracker()
    assert [s.check("ASSY-02", n) for n in (1, 2, 3)] == [None, None, None]


def test_gap_is_reported():
    s = SeqTracker()
    s.check("ASSY-02", 56)
    gap = s.check("ASSY-02", 60)
    assert gap == Gap("ASSY-02", 57, 59) and gap.count == 3


def test_restart_resets_baseline():
    s = SeqTracker()
    s.check("ASSY-02", 500)
    assert s.check("ASSY-02", 1) is None
    assert s.check("ASSY-02", 2) is None


def test_equipment_tracked_separately():
    s = SeqTracker()
    s.check("ASSY-01", 10)
    assert s.check("ASSY-02", 1) is None
    assert s.check("ASSY-01", 11) is None


def test_missing_seq_is_ignored():
    s = SeqTracker()
    assert s.check("ASSY-02", None) is None
    assert s.check("ASSY-02", True) is None


def test_connection_payload_roundtrip():
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    assert parse_connection(connection_payload("ingest", True, now).encode()) == ("ingest", True)
    assert parse_connection(b'{"client": "x"}') is None
    assert parse_connection(b"not json") is None
