from datetime import datetime, timedelta, timezone

from ingest.delivery import deliver, flush
from ingest.spool import Spool, encode_batch

T0 = datetime(2026, 12, 8, tzinfo=timezone.utc)


class DownError(Exception):
    """Stands in for a connection error (retryable)."""


class BadDataError(Exception):
    """Stands in for a constraint violation (never succeeds)."""


def row(seq):
    return {"ts": f"2026-12-08T00:00:{seq:02d}+00:00", "equipment": "ASSY-02", "status": "RUN", "seq": seq}


class FakeDB:
    def __init__(self, fail_with=None):
        self.rows = []
        self.units = []
        self.fail_with = fail_with

    def write(self, telemetry, alarms, units):
        if self.fail_with:
            raise self.fail_with
        self.rows += [p["seq"] for p in telemetry]
        self.units += [u["unit_id"] for u in units]


def run(db, spool, batch, write=True):
    return deliver(
        db.write if write else None,
        spool,
        batch,
        [],
        errors=(DownError, BadDataError),
        is_retryable=lambda e: isinstance(e, DownError),
    )


def test_healthy_db_writes_directly(tmp_path):
    db, spool = FakeDB(), Spool(tmp_path, 10_000)
    r = run(db, spool, [row(1)])
    assert r.written and db.rows == [1] and spool.oldest() is None


def test_db_down_spools_then_replays_in_order(tmp_path):
    db, spool = FakeDB(fail_with=DownError()), Spool(tmp_path, 10_000)
    r = run(db, spool, [row(1)])
    assert not r.written and r.spooled_rows == 1
    run(db, spool, [row(2)])
    assert len(spool.files()) == 2

    db.fail_with = None
    r = run(db, spool, [row(3)])
    assert db.rows == [1, 2, 3]
    assert r.replayed_rows == 2 and r.written
    assert spool.oldest() is None


def test_no_connection_spools_without_writing(tmp_path):
    db, spool = FakeDB(), Spool(tmp_path, 10_000)
    r = run(db, spool, [row(1)], write=False)
    assert r.spooled_rows == 1 and db.rows == []


def test_new_batch_waits_behind_spool_when_replay_fails(tmp_path):
    spool = Spool(tmp_path, 10_000)
    spool.put(encode_batch([row(1)], []), now=T0)
    db = FakeDB(fail_with=DownError())
    r = run(db, spool, [row(2)])
    assert not r.written and len(spool.files()) == 2


def test_bad_spooled_batch_is_quarantined_and_does_not_block(tmp_path):
    spool = Spool(tmp_path, 10_000)
    spool.put(encode_batch([row(1)], []), now=T0)
    spool.put(encode_batch([row(2)], []), now=T0 + timedelta(seconds=1))

    calls = []

    def write(telemetry, alarms, units):
        calls.append(telemetry[0]["seq"])
        if telemetry[0]["seq"] == 1:
            raise BadDataError()

    r = deliver(write, spool, [row(3)], [], errors=(BadDataError,), is_retryable=lambda e: False)
    assert calls == [1, 2, 3]
    assert len(r.quarantined) == 1 and r.written
    assert spool.oldest() is None


def test_bad_new_batch_is_kept_as_failed_file(tmp_path):
    db, spool = FakeDB(fail_with=BadDataError()), Spool(tmp_path, 10_000)
    r = run(db, spool, [row(1)])
    assert not r.written and r.spooled_rows == 0
    assert r.quarantined[0].name.endswith(".failed")
    assert spool.oldest() is None


def test_empty_batch_only_replays(tmp_path):
    db, spool = FakeDB(), Spool(tmp_path, 10_000)
    spool.put(encode_batch([row(1)], []), now=T0)
    r = run(db, spool, [])
    assert r.replayed_rows == 1 and not r.written and db.rows == [1]


class FullDiskSpool(Spool):
    def put(self, text, now=None, failed=False):
        raise OSError(28, "No space left on device")


def test_full_disk_loses_batch_but_does_not_raise(tmp_path):
    db, spool = FakeDB(fail_with=DownError()), FullDiskSpool(tmp_path, 10_000)
    r = run(db, spool, [row(1), row(2)])
    assert r.lost_rows == 2 and r.spooled_rows == 0
    assert isinstance(r.spool_error, OSError)

class CountingSpool(Spool):
    def __init__(self, *args):
        super().__init__(*args)
        self.listings = 0

    def files(self):
        self.listings += 1
        return super().files()


def test_spool_is_listed_once_per_call(tmp_path):
    spool = CountingSpool(tmp_path, 100_000)
    for i in range(5):
        spool.put(encode_batch([row(i)], []), now=T0 + timedelta(seconds=i))
    spool.listings = 0
    db = FakeDB()
    r = run(db, spool, [row(9)])
    assert spool.listings == 1
    assert db.rows == [0, 1, 2, 3, 4, 9] and r.written


def test_backlog_over_max_replay_keeps_new_batch_behind(tmp_path):
    spool = Spool(tmp_path, 100_000)
    past = datetime(2000, 1, 1, tzinfo=timezone.utc)  # older than the real clock used for the new batch
    for i in range(3):
        spool.put(encode_batch([row(i)], []), now=past + timedelta(seconds=i))
    db = FakeDB()
    r = deliver(db.write, spool, [row(9)], [], errors=(DownError,), is_retryable=lambda e: True, max_replay=2)
    assert db.rows == [0, 1] and not r.written and r.spooled_rows == 1
    r = deliver(db.write, spool, [], [], errors=(DownError,), is_retryable=lambda e: True, max_replay=2)
    assert db.rows == [0, 1, 2, 9] and spool.oldest() is None

class FakeConn:
    def __init__(self, db):
        self.db = db
        self.closed = False
        self.broken = False


class Network:
    """Stands in for psycopg.connect + write_batch: `up` decides whether the DB answers."""

    def __init__(self):
        self.up = False
        self.db = FakeDB()
        self.connects = 0

    def connect(self):
        self.connects += 1
        return FakeConn(self.db) if self.up else None

    def write_with(self, conn):
        def write(telemetry, alarms, units):
            if not self.up:
                conn.broken = True
                raise DownError()
            self.db.write(telemetry, alarms, units)

        return write


def step(net, conn, spool, batch):
    return flush(conn, net.connect, net.write_with, spool, batch, [], errors=(DownError,), is_retryable=lambda e: True)


def test_startup_with_db_down_spools_then_replays_after_recovery(tmp_path):
    net, spool = Network(), Spool(tmp_path, 100_000)
    conn, r = step(net, None, spool, [row(1)])  # DB down at startup
    assert conn is None and r.spooled_rows == 1 and net.db.rows == []
    conn, r = step(net, conn, spool, [row(2)])  # still down: one attempt per step, keeps spooling
    assert conn is None and net.connects == 2 and len(spool.files()) == 2

    net.up = True
    conn, r = step(net, conn, spool, [row(3)])
    assert conn is not None and net.db.rows == [1, 2, 3] and r.written
    assert spool.oldest() is None


def test_connection_breaking_mid_run_is_dropped_and_reconnected(tmp_path):
    net, spool = Network(), Spool(tmp_path, 100_000)
    net.up = True
    conn, _ = step(net, None, spool, [row(1)])
    assert net.connects == 1

    net.up = False  # DB goes away: the write fails and marks the connection broken
    conn, r = step(net, conn, spool, [row(2)])
    assert conn is None and r.spooled_rows == 1

    net.up = True
    conn, r = step(net, conn, spool, [row(3)])
    assert net.connects == 2  # reconnected once
    assert net.db.rows == [1, 2, 3] and r.replayed_rows == 1 and r.written


def test_healthy_connection_is_reused(tmp_path):
    net, spool = Network(), Spool(tmp_path, 100_000)
    net.up = True
    conn, _ = step(net, None, spool, [row(1)])
    again, _ = step(net, conn, spool, [row(2)])
    assert again is conn and net.connects == 1


# ----- unit events (docs/spec.md §2 unit payload) -----


def unit(n, result="GOOD"):
    return {"ts": f"2026-12-08T00:00:{n:02d}+00:00", "unit_id": f"B-{n}", "work_order_id": 17,
            "vehicle_model": "AVANTE", "equipment": "ASSY-03", "result": result}


def deliver_units(db, spool, units, telemetry=(), write=True):
    return deliver(db.write if write else None, spool, list(telemetry), [], errors=(DownError,),
                   is_retryable=lambda e: True, units=units)


def test_units_alone_are_written(tmp_path):
    db, spool = FakeDB(), Spool(tmp_path, 10_000)
    r = deliver_units(db, spool, [unit(1)])
    assert r.written and db.units == ["B-1"]


def test_units_are_spooled_and_replayed_with_their_batch(tmp_path):
    db, spool = FakeDB(fail_with=DownError()), Spool(tmp_path, 10_000)
    r = deliver_units(db, spool, [unit(1), unit(2, "NG")], telemetry=[row(1)])
    assert r.spooled_rows == 3 and db.units == []
    db.fail_with = None
    r = deliver_units(db, spool, [unit(3)])
    assert db.units == ["B-1", "B-2", "B-3"] and db.rows == [1]
    assert r.replayed_units == 2 and r.written


def test_old_spool_file_without_units_still_replays(tmp_path):
    spool = Spool(tmp_path, 10_000)
    spool.put(encode_batch([row(1)], []), now=T0)  # written before unit events existed
    db = FakeDB()
    r = deliver_units(db, spool, [])
    assert db.rows == [1] and r.replayed_units == 0
