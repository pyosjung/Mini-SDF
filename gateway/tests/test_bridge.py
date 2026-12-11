"""Bridge against an in-process OPC UA server (fake_simulator) and a fake MQTT client.

Covers the forwarding rules and failure handling of docs/spec.md §2 "gateway 전달 규칙", "장애·재시작"."""

import asyncio
import json
import logging
import socket

from fake_simulator import FakeSimulator

from gateway.bridge import Bridge

TELEMETRY = "msdf/plant1/assy/line1/ASSY-03/telemetry"
STATUS = "msdf/plant1/assy/line1/ASSY-03/status"
UNIT = "msdf/plant1/assy/line1/ASSY-03/unit"
SIM_CONNECTION = "msdf/plant1/sys/connection/simulator"
LAUNCH = "msdf/plant1/body/line1/BODY-01/launch"
DISPATCH = b'{"ts": "x", "boot_id": "B1", "units": [{"unit_id": "U000000001", "work_order_id": 17, "vehicle_model": "AVANTE"}]}'


class FakeMqtt:
    def __init__(self):
        self.connected = True
        self.messages: list[tuple[str, dict, int, bool]] = []
        self.ack_limit: int | None = None  # next wait acknowledges only this many; None: all

    def publish(self, topic, payload, qos, retain=False):
        self.messages.append((topic, json.loads(payload), qos, retain))
        return len(self.messages)

    def is_connected(self):
        return self.connected

    async def wait_published(self, handles, timeout):
        if self.ack_limit is None:
            return len(handles)
        n, self.ack_limit = min(len(handles), self.ack_limit), None
        return n

    def on(self, topic):
        return [m for m in self.messages if m[0] == topic]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def eventually(cond, timeout=8.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not cond():
        assert asyncio.get_running_loop().time() < deadline, "condition not met in time"
        await asyncio.sleep(0.05)


def run(scenario, boot_id="B1", start_server=True):
    async def main():
        url = f"opc.tcp://127.0.0.1:{free_port()}/msdf/"
        sim = FakeSimulator(url, boot_id)
        if start_server:
            await sim.start()
        mqtt = FakeMqtt()
        bridge = Bridge(mqtt, url, reconnect_s=0.2)
        stop = asyncio.Event()
        task = asyncio.create_task(bridge.run(stop))
        try:
            await scenario(sim, mqtt, bridge)
        finally:
            stop.set()
            await task
            await sim.stop()

    asyncio.run(main())


def test_telemetry_status_and_simulator_connection():
    async def scenario(sim, mqtt, bridge):
        await eventually(lambda: mqtt.on(SIM_CONNECTION))
        topic, payload, qos, retain = mqtt.on(SIM_CONNECTION)[-1]
        assert payload["client"] == "simulator" and payload["online"] is True and qos == 1 and retain
        assert payload["boot_id"] == "B1"  # MES learns of simulator restarts from it (spec §6)

        await sim.tick("ASSY-03", Status="IDLE", IdleReason="STARVED")
        await eventually(lambda: mqtt.on(TELEMETRY))
        _, t, qos, retain = mqtt.on(TELEMETRY)[0]
        assert (qos, retain) == (0, False)
        assert t["seq"] == 1 and t["equipment"] == "ASSY-03" and t["process"] == "ASSY"
        assert t["ts"] == "2026-12-08T09:00:01.000+00:00"
        assert t["idle_reason"] == "STARVED" and t["work_order_id"] is None and t["cycle_time_s"] is None
        assert mqtt.on(STATUS)[0][1:] == (
            {"ts": t["ts"], "equipment": "ASSY-03", "status": "IDLE", "idle_reason": "STARVED", "work_order_id": None},
            1, True,
        )

        await sim.tick("ASSY-03", Status="IDLE", IdleReason="STARVED")  # same status: telemetry only
        await eventually(lambda: len(mqtt.on(TELEMETRY)) == 2)
        await sim.tick("ASSY-03", Status="RUN", IdleReason=None)
        await eventually(lambda: len(mqtt.on(STATUS)) == 2)
        assert mqtt.on(STATUS)[-1][1]["idle_reason"] is None
        assert [m[1]["seq"] for m in mqtt.on(TELEMETRY)] == [1, 2, 3]  # each seq once

        # MQTT reconnect (e.g. broker restart): connection and every status are published again
        connections = len(mqtt.on(SIM_CONNECTION))
        await bridge.handle(("mqtt_connected",))
        assert len(mqtt.on(SIM_CONNECTION)) == connections + 1
        await sim.tick("ASSY-03", Status="RUN", IdleReason=None)
        await eventually(lambda: len(mqtt.on(STATUS)) == 3)

        # MQTT down: telemetry is dropped, not queued
        mqtt.connected = False
        await sim.tick("ASSY-03")
        await asyncio.sleep(0.6)
        mqtt.connected = True
        await sim.tick("ASSY-03")
        await eventually(lambda: mqtt.on(TELEMETRY)[-1][1]["seq"] == 6)
        assert 5 not in [m[1]["seq"] for m in mqtt.on(TELEMETRY)]

    run(scenario)


def test_cmd_forwarding_and_drop_without_session():
    async def scenario(sim, mqtt, bridge):
        # no OPC UA session yet: dropped, never run later
        await bridge.handle(("cmd", b'{"command": "fault", "equipment": "ASSY-03"}'))
        await sim.start()
        await eventually(lambda: bridge.session is not None)
        await asyncio.sleep(0.3)
        assert sim.calls == []

        await bridge.handle(("cmd", b'{"command": "fault", "equipment": "ASSY-03"}'))
        await bridge.handle(("cmd", b'{"command": "repair", "equipment": "ASSY-03"}'))
        await bridge.handle(("cmd", b'{"command": "fault", "equipment": "NOPE-01"}'))  # unknown: log only
        await bridge.handle(("cmd", b'{"command": "explode", "equipment": "ASSY-03"}'))
        assert sim.calls == [("ASSY-03", "InjectFault"), ("ASSY-03", "Repair")]  # in order

    run(scenario, start_server=False)


def test_dispatch_is_remembered_and_passed_on_every_session():
    async def scenario(sim, mqtt, bridge):
        await bridge.handle(("dispatch", DISPATCH))  # before the session: remembered
        await bridge.handle(("dispatch", b""))  # retained delete / broken: does not replace it
        await sim.start()
        await eventually(lambda: sim.dispatches == [DISPATCH.decode()])

        old_format = b'{"ts": "y", "orders": []}'  # before D-21: not a dispatch any more
        await bridge.handle(("dispatch", old_format))
        assert bridge.dispatch == DISPATCH.decode()

        empty = b'{"ts": "y", "boot_id": "B1", "units": []}'
        await bridge.handle(("dispatch", empty))  # with a session: passed at once
        assert sim.dispatches[-1] == empty.decode()
        assert bridge.dispatch == empty.decode()  # an empty units list is what clears it

    run(scenario, start_server=False)


def test_units_forwarded_at_least_once_and_acked_only_after_puback(caplog):
    async def scenario(sim, mqtt, bridge):
        await eventually(lambda: bridge.session is not None)
        mqtt.ack_limit = 2  # the broker acknowledges only two
        await sim.add_units(3)
        await eventually(lambda: bridge.state.acked == 3)  # retried after reconnect_s
        published = [m[1]["unit_id"] for m in mqtt.on(UNIT)]
        assert published == ["B1-1", "B1-2", "B1-3", "B1-3"]  # the unacknowledged one again
        _, payload, qos, retain = mqtt.on(UNIT)[0]
        assert "unit_seq" not in payload and "kind" not in payload and payload["result"] == "GOOD"
        assert (qos, retain) == (1, False)

        # MQTT down: nothing is fetched or acknowledged; after reconnect it is sent
        mqtt.connected = False
        await sim.add_units(1)
        await asyncio.sleep(0.6)
        assert bridge.state.acked == 3 and len(mqtt.on(UNIT)) == 4
        mqtt.connected = True
        await bridge.handle(("mqtt_connected",))
        await eventually(lambda: bridge.state.acked == 4)

        # events pushed out of the simulator buffer before fetching: counted as lost
        with caplog.at_level(logging.WARNING, logger="gateway"):
            mqtt.connected = False
            await sim.add_units(3, keep_from=7)  # 5 and 6 are gone
            mqtt.connected = True
            await bridge.handle(("mqtt_connected",))
            await eventually(lambda: bridge.state.acked == 7)
        assert "2 unit events were lost" in caplog.text

    run(scenario)


def test_simulator_restart_resets_positions_and_reapplies_dispatch():
    async def scenario(sim, mqtt, bridge):
        await bridge.handle(("dispatch", DISPATCH))
        await eventually(lambda: bridge.session is not None)
        for n in range(1, 4):
            await sim.tick("ASSY-03")
            await eventually(lambda: mqtt.on(TELEMETRY) and mqtt.on(TELEMETRY)[-1][1]["seq"] == n)
        await sim.add_units(2)
        await eventually(lambda: bridge.state.acked == 2)

        await sim.stop()  # simulator restarts
        await eventually(lambda: mqtt.on(SIM_CONNECTION)[-1][1]["online"] is False)
        assert bridge.session is None
        await bridge.handle(("cmd", b'{"command": "fault", "equipment": "ASSY-03"}'))  # dropped while down

        restarted = FakeSimulator(sim.url, "B2")
        await restarted.start()
        try:
            await eventually(lambda: mqtt.on(SIM_CONNECTION)[-1][1]["online"] is True)
            assert mqtt.on(SIM_CONNECTION)[-1][1]["boot_id"] == "B2"
            assert restarted.dispatches == [DISPATCH.decode()]  # remembered dispatch passed before online
            assert bridge.state.boot_id == "B2" and bridge.state.acked == 0
            await restarted.tick("ASSY-03")  # seq 1 again
            await eventually(lambda: mqtt.on(TELEMETRY)[-1][1]["seq"] == 1)
            await restarted.add_units(1)
            await eventually(lambda: mqtt.on(UNIT)[-1][1]["unit_id"] == "B2-1")
            assert restarted.calls == []
        finally:
            await restarted.stop()

    run(scenario)


def test_launch_and_unit_go_to_their_topics_in_unit_seq_order(caplog):
    launch = {"kind": "launch", "ts": "t", "unit_id": "U000000001", "work_order_id": 17,
              "vehicle_model": "AVANTE", "equipment": "BODY-01", "boot_id": "B1"}
    unit = {"kind": "unit", "ts": "t", "unit_id": "U000000001", "work_order_id": 17,
            "vehicle_model": "AVANTE", "equipment": "ASSY-03", "result": "GOOD"}

    async def scenario(sim, mqtt, bridge):
        await eventually(lambda: bridge.session is not None)
        with caplog.at_level(logging.WARNING, logger="gateway"):
            await sim.add_events(launch, {**unit, "kind": "scrap"}, {**unit, "equipment": "NOPE-01"}, unit)
            await eventually(lambda: bridge.state.acked == 4)
        assert [m[0] for m in mqtt.messages if m[0] in (LAUNCH, UNIT)] == [LAUNCH, UNIT]  # launch first
        assert mqtt.on(LAUNCH)[0][1:] == ({k: v for k, v in launch.items() if k != "kind"}, 1, False)
        assert "unit_seq 2 skipped" in caplog.text and "unit_seq 3 skipped" in caplog.text

    run(scenario)


def test_unroutable_batch_is_acked_without_publishing():
    async def scenario(sim, mqtt, bridge):
        await eventually(lambda: bridge.session is not None)
        await sim.add_events({"kind": "scrap", "equipment": "ASSY-03"})
        await eventually(lambda: bridge.state.acked == 1)
        assert mqtt.on(UNIT) == [] and mqtt.on(LAUNCH) == []

    run(scenario)
