"""OPC UA ↔ MQTT forwarding (docs/spec.md §2 "gateway 전달 규칙", "장애·재시작", D-20).

Everything here runs on one asyncio loop. MQTT goes through `Mqtt` (paho in main.py, a fake in
tests); paho's network thread only hands messages over via `post()`.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Protocol

from asyncua import Client

from .opcua import Session
from .payloads import (
    SEQ_INDEX,
    connection_payload,
    dispatch_text,
    event_message,
    parse_cmd,
    parse_units,
    status_payload,
    telemetry_payload,
    unit_payload,
)
from .state import BridgeState, units_lost
from .topics import connection_topic, equipment_topic

log = logging.getLogger("gateway")

SIMULATOR_CLIENT = "simulator"  # sys/connection/simulator is published by the gateway (spec §2)
PUBLISH_INTERVAL_MS = 200
PUBACK_TIMEOUT_S = 5.0
WATCH_INTERVAL_S = 1.0  # how often a live session is checked (BootId read)


class Mqtt(Protocol):
    def publish(self, topic: str, payload: str, qos: int, retain: bool = False) -> Any: ...

    def is_connected(self) -> bool: ...

    async def wait_published(self, handles: list, timeout: float) -> int:
        """How many of `handles`, from the first, the broker acknowledged within timeout."""
        ...


class SessionLost(Exception):
    pass


class _SubHandler:
    """asyncua subscription callbacks → work for the bridge (no I/O here)."""

    def __init__(self, bridge: "Bridge", seq_nodes: dict, unit_seq_node):
        self.bridge = bridge
        self.seq_nodes = seq_nodes  # NodeId → equipment code
        self.unit_seq_node = unit_seq_node

    def datachange_notification(self, node, val, data) -> None:
        if node.nodeid == self.unit_seq_node.nodeid:
            self.bridge.units_wanted.set()
            return
        code = self.seq_nodes.get(node.nodeid)
        if code is not None:
            self.bridge.changed.put_nowait(code)

    def status_change_notification(self, status) -> None:
        log.warning("OPC UA subscription status changed: %s", status)


class Bridge:
    def __init__(self, mqtt: Mqtt, opcua_url: str, reconnect_s: float = 1.0):
        self.mqtt = mqtt
        self.opcua_url = opcua_url
        self.reconnect_s = reconnect_s
        self.state = BridgeState()
        self.session: Session | None = None
        self.dispatch: str | None = None  # last dispatch received, original text
        self.simulator_online = False
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.changed: asyncio.Queue = asyncio.Queue()  # equipment codes whose Seq changed
        self.units_wanted = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None

    # ----- from the paho thread -----

    def post(self, item: tuple) -> None:
        """Thread-safe: queue ("mqtt_connected",), ("cmd", bytes) or ("dispatch", bytes)."""
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self.inbox.put_nowait, item)

    # ----- main loop -----

    async def run(self, stop: asyncio.Event) -> None:
        self._loop = asyncio.get_running_loop()
        tasks = [
            asyncio.create_task(self._inbox_loop()),
            asyncio.create_task(self._unit_loop()),
            asyncio.create_task(self._telemetry_loop()),
            asyncio.create_task(self._opcua_loop(stop)),
        ]
        try:
            await stop.wait()
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _opcua_loop(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await self._run_session(stop)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # any connect/read failure ends the session; retry below
                log.warning("OPC UA session ended: %s", e or type(e).__name__)
            finally:
                self.session = None
                self._set_simulator_online(False)
            try:
                await asyncio.wait_for(stop.wait(), self.reconnect_s)
            except asyncio.TimeoutError:
                pass

    async def _run_session(self, stop: asyncio.Event) -> None:
        async with Client(self.opcua_url, timeout=4) as client:
            session = await Session.open(client)
            if self.state.on_session(session.boot_id):
                log.info("simulator boot %s: seq, status and unit position reset", session.boot_id)
            log.info("OPC UA session open: %s, %d machines", self.opcua_url, len(session.machines))
            self.session = session
            if self.dispatch is not None:
                await self._apply_dispatch(session, self.dispatch)
            self._set_simulator_online(True)

            seq_nodes = {session.seq_node(code).nodeid: code for code in session.machines}
            handler = _SubHandler(self, seq_nodes, session.unit_seq_node)
            sub = await client.create_subscription(PUBLISH_INTERVAL_MS, handler)
            nodes = [session.seq_node(code) for code in session.machines] + [session.unit_seq_node]
            await sub.subscribe_data_change(nodes, sampling_interval=0)
            self.units_wanted.set()

            while not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), WATCH_INTERVAL_S)
                except asyncio.TimeoutError:
                    pass
                boot = await session.read_boot_id()  # raises when the connection is gone
                if boot != session.boot_id:
                    raise SessionLost(f"BootId changed to {boot}")

    def _set_simulator_online(self, online: bool) -> None:
        if online == self.simulator_online:
            return
        self.simulator_online = online
        log.info("simulator %s", "online" if online else "offline")
        self._publish_connection()

    def _publish_connection(self) -> None:
        if self.mqtt.is_connected():
            payload = connection_payload(
                SIMULATOR_CLIENT, self.simulator_online, datetime.now(timezone.utc), self.state.boot_id
            )
            self.mqtt.publish(connection_topic(SIMULATOR_CLIENT), payload, qos=1, retain=True)

    # ----- telemetry and status: OPC UA → MQTT -----

    async def _telemetry_loop(self) -> None:
        while True:
            code = await self.changed.get()
            session = self.session
            if session is None or code not in session.machines:
                continue
            try:
                values = await session.read_machine(code)
            except Exception as e:  # the session loop notices the lost connection
                log.debug("read %s failed: %s", code, e)
                continue
            try:
                self.forward_telemetry(session, code, values)
            except Exception:  # one bad value must not stop forwarding for good
                log.exception("telemetry of %s not forwarded", code)

    def forward_telemetry(self, session: Session, code: str, values: list) -> None:
        seq = values[SEQ_INDEX]
        if not self.state.accept_telemetry(code, seq):
            # already forwarded (duplicate notification, or read a later tick earlier),
            # or seq 0: no tick yet since the simulator started (values still Null)
            return
        payload = telemetry_payload(code, values)
        if not self.mqtt.is_connected():
            return  # telemetry while MQTT is down is dropped (QoS 0, spec §2)
        process = session.machines[code].process
        self.mqtt.publish(equipment_topic(process, code, "telemetry"), json.dumps(payload), qos=0)
        status = status_payload(payload)
        if self.state.status_changed(status):
            self.mqtt.publish(equipment_topic(process, code, "status"), json.dumps(status), qos=1, retain=True)

    # ----- unit: OPC UA → MQTT, at least once -----

    async def _unit_loop(self) -> None:
        while True:
            await self.units_wanted.wait()
            self.units_wanted.clear()
            try:
                complete = await self.pump_units()
            except Exception as e:
                log.warning("unit forwarding stopped: %s", e)
                complete = False
            if not complete and self.session is not None:
                # retry later even if no new unit arrives (e.g. PUBACK timed out)
                asyncio.get_running_loop().call_later(self.reconnect_s, self.units_wanted.set)

    async def pump_units(self) -> bool:
        """Fetch and publish launch and unit events until the simulator has nothing after `acked`.
        Returns False if it had to stop early (no session, MQTT down or unacknowledged).
        Both kinds share unit_seq, so a unit's launch always goes out before its unit event."""
        while True:
            session = self.session
            if session is None or not self.mqtt.is_connected():
                return session is None  # no session: the next session open triggers a fetch
            boot, after = self.state.boot_id, self.state.acked
            events = parse_units(await session.fetch_units(after))
            if not events:
                return True
            lost = units_lost(after, events)
            if lost:
                log.warning("%d unit events were lost (pushed out of the simulator buffer)", lost)
            handles, sent = [], []  # sent: the event of each handle
            for e in events:
                message = event_message(e)
                machine = session.machines.get(e.get("equipment"))
                if message is None or machine is None:
                    # cannot be routed; skipped (and acked with the rest) so it does not block the others
                    log.warning("event unit_seq %s skipped: kind %r, equipment %r", e["unit_seq"], e.get("kind"), e.get("equipment"))
                    continue
                topic = equipment_topic(machine.process, e["equipment"], message)
                handles.append(self.mqtt.publish(topic, json.dumps(unit_payload(e), ensure_ascii=False), qos=1))
                sent.append(e)
            done = await self.mqtt.wait_published(handles, PUBACK_TIMEOUT_S) if handles else 0
            if done < len(handles):
                if done:
                    self.state.ack(boot, sent[done - 1]["unit_seq"])
                return False
            self.state.ack(boot, events[-1]["unit_seq"])

    # ----- cmd, dispatch, MQTT reconnect: MQTT → OPC UA -----

    async def _inbox_loop(self) -> None:
        while True:
            item = await self.inbox.get()
            try:
                await self.handle(item)
            except Exception as e:
                log.warning("%s failed: %s", item[0], e)

    async def handle(self, item: tuple) -> None:
        kind = item[0]
        if kind == "mqtt_connected":
            # A restarted broker lost retained connection/status messages: publish them again.
            self._publish_connection()
            self.state.clear_status()
            self.units_wanted.set()
        elif kind == "cmd":
            await self._forward_cmd(item[1])
        elif kind == "dispatch":
            text = dispatch_text(item[1])
            if text is None:
                log.warning("dispatch ignored (not a dispatch payload): %r", item[1][:200])
                return
            self.dispatch = text  # remembered; passed again on every new session
            if self.session is not None:
                await self._apply_dispatch(self.session, text)

    async def _forward_cmd(self, payload: bytes) -> None:
        parsed = parse_cmd(payload)
        if isinstance(parsed, str):
            log.warning("cmd ignored: %s (%r)", parsed, payload[:200])
            return
        code, method = parsed
        session = self.session
        if session is None:
            # not kept for later: a late fault injection must not fire after the fact (spec §2)
            log.warning("cmd %s %s dropped: no OPC UA session", method, code)
            return
        if code not in session.machines:
            log.warning("cmd ignored: unknown equipment %s", code)
            return
        await session.call(code, method)
        log.info("cmd %s -> %s", method, code)

    async def _apply_dispatch(self, session: Session, text: str) -> None:
        log.info("ApplyDispatch: %s", await session.apply_dispatch(text))
