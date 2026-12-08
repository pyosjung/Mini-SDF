from datetime import datetime, timedelta, timezone

from ingest.rules import Alarm
from ingest.spool import Spool, decode_batch, encode_batch

T0 = datetime(2026, 12, 8, tzinfo=timezone.utc)
ROW = {"ts": "2026-12-08T00:00:00+00:00", "equipment": "ASSY-02", "status": "RUN", "seq": 1}
ALARM = Alarm("2026-12-08T00:00:00+00:00", "ASSY-02", "WARN", "vibration_warn", "진동 경고", 7.4)


UNIT = {"ts": "2026-12-08T00:00:00+00:00", "unit_id": "B-1", "work_order_id": None,
        "vehicle_model": None, "equipment": "PAINT-02", "result": "NG"}


def test_encode_decode_roundtrip():
    t, a, u, bad = decode_batch(encode_batch([ROW], [ALARM], [UNIT]))
    assert t == [ROW] and a == [ALARM] and u == [UNIT] and bad == 0


def test_decode_without_units_gives_empty_list():
    t, a, u, bad = decode_batch(encode_batch([ROW], [ALARM]))
    assert u == [] and bad == 0


def test_decode_skips_broken_lines():
    text = encode_batch([ROW], []) + '{"kind": "telemetry", "da\n' + '{"kind": "other", "data": {}}\n'
    t, a, u, bad = decode_batch(text)
    assert t == [ROW] and a == [] and u == [] and bad == 2


def test_files_come_back_oldest_first(tmp_path):
    spool = Spool(tmp_path, max_bytes=10_000)
    second, _ = spool.put("b", now=T0 + timedelta(seconds=1))
    first, _ = spool.put("a", now=T0)
    assert spool.files() == [first, second]
    assert spool.read(spool.oldest()) == "a"
    spool.remove(first)
    assert spool.oldest() == second


def test_tmp_and_failed_files_are_not_replayed(tmp_path):
    spool = Spool(tmp_path, max_bytes=10_000)
    (tmp_path / "20261208T000000000000Z-000001.jsonl.tmp").write_text("half")
    spool.put("bad", now=T0, failed=True)
    assert spool.oldest() is None


def test_quarantine_moves_file_out_of_queue(tmp_path):
    spool = Spool(tmp_path, max_bytes=10_000)
    path, _ = spool.put("x", now=T0)
    moved = spool.quarantine(path)
    assert moved.name.endswith(".failed") and moved.exists()
    assert spool.oldest() is None


def test_over_limit_drops_oldest_but_keeps_newest(tmp_path):
    spool = Spool(tmp_path, max_bytes=25)
    old, _ = spool.put("a" * 10, now=T0)
    mid, _ = spool.put("b" * 10, now=T0 + timedelta(seconds=1))
    new, dropped = spool.put("c" * 10, now=T0 + timedelta(seconds=2))
    assert dropped == [old]
    assert spool.files() == [mid, new]


def test_failed_files_count_toward_limit_and_go_first(tmp_path):
    spool = Spool(tmp_path, max_bytes=25)
    bad, _ = spool.put("x" * 10, now=T0, failed=True)
    good, _ = spool.put("a" * 10, now=T0 + timedelta(seconds=1))
    new, dropped = spool.put("b" * 10, now=T0 + timedelta(seconds=2))
    assert dropped == [bad]  # quarantined batch dropped before replayable ones
    assert spool.files() == [good, new]


def test_repeated_failed_batches_stay_bounded(tmp_path):
    spool = Spool(tmp_path, max_bytes=25)
    for i in range(10):
        spool.put("x" * 10, now=T0 + timedelta(seconds=i), failed=True)
    assert sum(f.stat().st_size for f in spool.failed_files()) <= 25
