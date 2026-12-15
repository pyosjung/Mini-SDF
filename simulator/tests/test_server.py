"""OPC UA server: address space, methods and one-tick-at-a-time values (docs/spec.md §2, D-20).

The server runs in this process on a free local port, so the test needs no Docker (runs in CI)."""

import asyncio
import json
import socket
import threading
from datetime import datetime, timedelta, timezone

import pytest
from asyncua import Client, ua

from simulator.config import LINE, Settings
from simulator.main import build_line
from simulator.server import NAMESPACE_URI, VARIABLES, LineServer, machine_values, variant
from simulator.units import UnitBuffer

NOW = datetime(2026, 12, 8, 9, 0, 0, tzinfo=timezone.utc)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def run_with_server(scenario, unit_buffer: int = 1000, free_run: bool = True, save=None, line=None, units=None):
    """Start a LineServer (a fresh line unless `line` is given) and run `scenario(server, client, ns)`."""

    async def main():
        url = f"opc.tcp://127.0.0.1:{free_port()}/msdf/"
        ln = line or build_line(Settings(free_run=free_run), NOW)
        buf = units or UnitBuffer(unit_buffer)
        server = await LineServer.create(url, ln, LINE, buf, ln.boot_id, save)
        async with server:
            async with Client(url) as client:
                ns = await client.get_namespace_index(NAMESPACE_URI)
                await scenario(server, client, ns)

    asyncio.run(main())


def machine(client, ns, code):
    return client.get_node(ua.NodeId(code, ns))


def var(client, ns, code, name):
    return client.get_node(ua.NodeId(f"{code}.{name}", ns))


async def read_machine(client, ns, code) -> dict:
    values = await client.read_values([var(client, ns, code, name) for name, _, _ in VARIABLES])
    return {field: v for (_, field, _), v in zip(VARIABLES, values)}


async def tick(server, dt=1.0, now=NOW):
    telemetry, events = server.line.step(dt, now)
    await server.publish_tick(now, telemetry, events)
    return telemetry, events


# ----- pure conversion -----


def test_machine_values_follow_the_variable_table():
    t = {
        "ts": "ignored",
        "seq": 3,
        "equipment": "ASSY-02",
        "process": "ASSY",
        "status": "IDLE",
        "idle_reason": None,
        "work_order_id": None,
        "cycle_time_s": 52,
        "vibration_mm_s": 2.5,
        "current_a": 12.0,
        "temperature_c": 36.0,
        "good_total": 4,
        "ng_total": 0,
    }
    values = dict(machine_values(t, NOW))
    assert list(values) == [name for name, _, _ in VARIABLES]
    assert values["Ts"] == ua.Variant(NOW, ua.VariantType.DateTime)  # tick time, not the string
    assert values["Seq"].VariantType == ua.VariantType.Int64
    assert values["IdleReason"].VariantType == ua.VariantType.Null
    assert values["WorkOrderId"].VariantType == ua.VariantType.Null
    assert values["CycleTimeS"] == ua.Variant(52.0, ua.VariantType.Double)  # int coerced to Double
    assert values["GoodTotal"] == ua.Variant(4, ua.VariantType.Int64)


def test_variant_none_is_null():
    assert variant(None, ua.VariantType.Int64).VariantType == ua.VariantType.Null


# ----- address space -----


def test_address_space_layout_and_initial_values():
    async def scenario(server, client, ns):
        plant = await client.nodes.objects.get_child(f"{ns}:Plant1")
        ctl = await plant.get_child(f"{ns}:LineController")
        assert await (await ctl.get_child(f"{ns}:BootId")).read_value() == server.line.boot_id
        assert await (await ctl.get_child(f"{ns}:UnitSeq")).read_value() == 0

        found = {}
        for area in ("Body", "Paint", "Assy"):
            line1 = await plant.get_child([f"{ns}:{area}", f"{ns}:Line1"])
            for obj in await line1.get_children():
                found[(await obj.read_browse_name()).Name] = area
        assert found == {s.code: s.process.capitalize() for s in LINE}

        assert (await machine(client, ns, "ASSY-02").read_description()).Text == "도어 장착 로봇"
        before = await read_machine(client, ns, "ASSY-02")
        assert before["seq"] == 0 and before["process"] == "ASSY"  # no tick yet
        assert before["status"] is None and before["cycle_time_s"] is None

    run_with_server(scenario)


def test_tick_values_match_telemetry_and_null_overwrites_value():
    async def scenario(server, client, ns):
        telemetry, _ = await tick(server)  # no dispatch yet, free run off: nothing to launch
        got = await read_machine(client, ns, "BODY-01")
        want = telemetry[0]
        assert got["seq"] == want["seq"] == 1
        assert got["status"] == "IDLE" and got["idle_reason"] == "NO_ORDER"
        assert utc(got["ts"]) == NOW
        for field in ("process", "work_order_id", "cycle_time_s", "vibration_mm_s", "current_a", "good_total"):
            assert got[field] == want[field], field

        await apply_dispatch(client, ns, dispatch(server.line.boot_id, ["U000000001"]))
        later = NOW + timedelta(seconds=1)
        await tick(server, now=later)
        got = await read_machine(client, ns, "BODY-01")
        assert got["status"] == "RUN"
        assert got["idle_reason"] is None  # string → Null
        dv = await var(client, ns, "BODY-01", "Seq").read_data_value()
        assert utc(dv.SourceTimestamp) == later  # SourceTimestamp is the tick's Ts

    run_with_server(scenario, free_run=False)


def test_variables_are_read_only():
    async def scenario(server, client, ns):
        with pytest.raises(ua.UaStatusCodeError):
            await var(client, ns, "ASSY-02", "Status").write_value("DOWN")

    run_with_server(scenario)


# ----- methods -----


def test_inject_fault_and_repair_methods():
    async def scenario(server, client, ns):
        obj = machine(client, ns, "ASSY-02")
        m = server.line.by_code["ASSY-02"]
        await obj.call_method(f"{ns}:InjectFault")
        assert m.fault_active
        await obj.call_method(f"{ns}:Repair")
        assert not m.fault_active and m.degradation == 0

    run_with_server(scenario)


def dispatch(boot, unit_ids):
    return json.dumps(
        {"ts": "x", "boot_id": boot,
         "units": [{"unit_id": u, "work_order_id": 17, "vehicle_model": "AVANTE"} for u in unit_ids]}
    )


async def apply_dispatch(client, ns, text):
    ctl = client.get_node(ua.NodeId("LineController", ns))
    return await ctl.call_method(f"{ns}:ApplyDispatch", ua.Variant(text, ua.VariantType.String))


def test_apply_dispatch_method():
    async def scenario(server, client, ns):
        old = await apply_dispatch(client, ns, dispatch("20261208080000", ["U000000001"]))
        assert "not used" in old and server.line.orders.waiting() == 0  # boot handshake
        result = await apply_dispatch(client, ns, dispatch(server.line.boot_id, ["U000000001", "U000000002"]))
        assert "applied: 2 units" in result and server.line.orders.waiting() == 2
        bad = await apply_dispatch(client, ns, "not json")
        assert "invalid" in bad and server.line.orders.waiting() == 2

    run_with_server(scenario, free_run=False)


def test_launch_and_unit_are_fetched_in_order_with_kind():
    async def scenario(server, client, ns):
        await apply_dispatch(client, ns, dispatch(server.line.boot_id, ["U000000001"]))
        ctl = client.get_node(ua.NodeId("LineController", ns))
        got = []
        for n in range(200):  # one unit through 8 machines at 50 s steps
            await tick(server, dt=50.0, now=NOW + timedelta(seconds=n))
            got = json.loads(await ctl.call_method(f"{ns}:FetchUnits", ua.Variant(0, ua.VariantType.Int64)))
            if any(e["kind"] == "unit" for e in got):
                break
        assert [(e["unit_seq"], e["kind"], e["unit_id"]) for e in got] == [
            (1, "launch", "U000000001"), (2, "unit", "U000000001")
        ]
        assert got[0]["boot_id"] == server.line.boot_id and got[0]["equipment"] == "BODY-01"

    run_with_server(scenario, free_run=False)


def test_fetch_units_and_unit_seq():
    async def scenario(server, client, ns):
        ctl = client.get_node(ua.NodeId("LineController", ns))
        events = [
            {"ts": "t", "unit_id": f"B-{n}", "work_order_id": None, "vehicle_model": None,
             "equipment": "ASSY-03", "result": "GOOD"}
            for n in range(1, 5)
        ]
        await server.publish_tick(NOW, [], events)
        assert await var(client, ns, "LineController", "UnitSeq").read_value() == 4

        async def fetch(after):
            raw = await ctl.call_method(f"{ns}:FetchUnits", ua.Variant(after, ua.VariantType.Int64))
            return json.loads(raw)

        got = await fetch(0)
        assert [e["unit_seq"] for e in got] == [2, 3, 4]  # buffer of 3: unit_seq 1 was pushed out
        assert got[0]["unit_id"] == "B-2" and got[0]["result"] == "GOOD"
        assert await fetch(4) == []

    run_with_server(scenario, unit_buffer=3)


def test_methods_run_on_the_tick_loop_thread(monkeypatch):
    """asyncua runs non-async callbacks in a thread pool; ours must run on the event loop thread,
    like the tick, so a method never sees the Line or the unit buffer half-updated (Codex review, PR #33)."""

    async def scenario(server, client, ns):
        loop_thread = threading.get_ident()
        seen = []
        m = server.line.by_code["ASSY-02"]
        for target, name in ((m, "inject_fault"), (m, "repair"), (server.units, "fetch"), (server.line.orders, "apply")):
            original = getattr(target, name)

            def recorder(*args, _original=original, _name=name, **kwargs):
                seen.append((_name, threading.get_ident()))
                return _original(*args, **kwargs)

            monkeypatch.setattr(target, name, recorder)
        ctl = client.get_node(ua.NodeId("LineController", ns))
        await machine(client, ns, "ASSY-02").call_method(f"{ns}:InjectFault")
        await machine(client, ns, "ASSY-02").call_method(f"{ns}:Repair")
        await ctl.call_method(f"{ns}:FetchUnits", ua.Variant(0, ua.VariantType.Int64))
        await ctl.call_method(f"{ns}:ApplyDispatch", ua.Variant('{"units": []}', ua.VariantType.String))
        assert sorted(n for n, _ in seen) == ["apply", "fetch", "inject_fault", "repair"]
        assert {t for _, t in seen} == {loop_thread}

    run_with_server(scenario)


def test_fetch_during_production_returns_consecutive_units():
    """Fetching while ticks add events: every batch is consecutive, so acking its last one loses nothing."""

    async def scenario(server, client, ns):
        ctl = client.get_node(ua.NodeId("LineController", ns))
        stop = asyncio.Event()

        async def producer():
            n = 0
            while not stop.is_set():
                n += 1
                event = {"ts": "t", "unit_id": f"B-{n}", "work_order_id": None, "vehicle_model": None,
                         "equipment": "ASSY-03", "result": "GOOD"}
                await server.publish_tick(NOW, [], [event])
                await asyncio.sleep(0)

        task = asyncio.create_task(producer())
        acked = 0
        try:
            for _ in range(100):
                got = json.loads(await ctl.call_method(f"{ns}:FetchUnits", ua.Variant(acked, ua.VariantType.Int64)))
                seqs = [e["unit_seq"] for e in got]
                assert seqs == list(range(acked + 1, acked + 1 + len(seqs))), seqs
                if seqs:
                    acked = seqs[-1]
        finally:
            stop.set()
            await task
        assert acked > 0

    run_with_server(scenario, unit_buffer=100000)


# ----- one tick at a time -----


def test_one_read_never_mixes_two_ticks():
    """spec: a tick's values change all at once, so a single Read returns one tick only."""

    async def scenario(server, client, ns):
        stop = asyncio.Event()

        async def ticker():
            n = 0
            while not stop.is_set():
                n += 1
                await tick(server, now=NOW + timedelta(seconds=n))
                await asyncio.sleep(0)  # let the client's requests in between ticks

        nodes = [var(client, ns, s.code, name) for s in LINE for name in ("Seq", "Ts")]
        task = asyncio.create_task(ticker())
        seen = set()
        try:
            for _ in range(200):
                values = await client.read_values(nodes)
                seqs, stamps = set(values[0::2]), {utc(v) for v in values[1::2]}
                assert len(seqs) == 1 and len(stamps) == 1, values
                seen |= seqs
        finally:
            stop.set()
            await task
        assert len(seen) > 10  # ticks really did advance during the reads

    run_with_server(scenario)


# ----- warm restart: save before anything is visible (docs/spec.md §1 "simulator 재시작과 상태 보존") -----


def test_tick_saves_after_events_are_buffered_and_before_any_write(monkeypatch):
    order = []

    async def scenario(server, client, ns):
        real_write = server._write

        async def write(nid, value, stamp):
            order.append("write")
            await real_write(nid, value, stamp)

        monkeypatch.setattr(server, "_write", write)
        seen = 0
        for i in range(80):  # free-run: units start finishing after about 45 ticks
            order.clear()
            telemetry, events = server.line.step(10.0, NOW + timedelta(seconds=i))
            before = server.units.last_seq
            await server.publish_tick(NOW + timedelta(seconds=i), telemetry, events)
            assert order[0] == ("save", before + len(events))  # events already in the saved buffer
            assert order.count(("save", before + len(events))) == 1 and order[1:] == ["write"] * (len(order) - 1)
            seen += len(events)
        assert seen > 0

    line = build_line(Settings(free_run=True), NOW)
    units = UnitBuffer(1000)

    def save():
        order.append(("save", units.last_seq))

    run_with_server(scenario, save=save, line=line, units=units)


def test_methods_save_before_returning():
    saves = []

    async def scenario(server, client, ns):
        ctl = client.get_node(ua.NodeId("LineController", ns))
        await machine(client, ns, "ASSY-02").call_method(f"{ns}:InjectFault")
        assert saves == [True] and server.line.by_code["ASSY-02"].fault_active
        await machine(client, ns, "ASSY-02").call_method(f"{ns}:Repair")
        assert len(saves) == 2
        payload = json.dumps({"boot_id": server.line.boot_id, "units": []})
        await ctl.call_method(f"{ns}:ApplyDispatch", payload)
        assert len(saves) == 3
        await ctl.call_method(f"{ns}:FetchUnits", 0)
        assert len(saves) == 3  # reading changes nothing

    run_with_server(scenario, save=lambda: saves.append(True))


def test_warm_restart_serves_the_saved_numbers_before_the_first_tick():
    line = build_line(Settings(free_run=True), NOW)
    units = UnitBuffer(1000)
    for i in range(80):
        _, events = line.step(10.0, NOW + timedelta(seconds=i))
        for e in events:
            units.append(e)
    assert units.last_seq > 0

    async def scenario(server, client, ns):
        assert await var(client, ns, "LineController", "UnitSeq").read_value() == units.last_seq
        m = line.by_code["ASSY-03"]
        values = await read_machine(client, ns, "ASSY-03")
        assert (values["seq"], values["good_total"], values["ng_total"]) == (m.seq, m.good_total, m.ng_total)

    run_with_server(scenario, line=line, units=units)
