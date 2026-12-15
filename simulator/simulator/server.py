"""OPC UA server of the line (docs/spec.md §2 "OPC UA 연결과 gateway", D-20).

Address space: Objects/Plant1/{LineController, Body/Line1/BODY-01, ...}. Variables are read-only;
only methods change the simulator. Tick writes and method calls run on one asyncio loop, so the
Line needs no lock.

Warm restart (docs/spec.md §1 "simulator 재시작과 상태 보존"): `save` is called after the tick's
events go into the unit buffer and before any variable is written, and after every method that
changes the line before its result goes back. So whatever a client has seen is already on file.
"""

import json
import logging
from collections.abc import Callable
from datetime import datetime

from asyncua import Server, ua
from asyncua.common.methods import uamethod
from asyncua.common.node import Node

from .commands import handle_command, handle_dispatch
from .config import EquipmentSpec
from .line import Line
from .units import UnitBuffer

log = logging.getLogger("simulator.opcua")

NAMESPACE_URI = "urn:msdf:plant1"
LINE_FOLDER = "Line1"
CONTROLLER = "LineController"

V = ua.VariantType
# Equipment variables: (BrowseName, telemetry field, type). Every field can be written as null
# except Ts, Seq and Process (docs/spec.md §2 주소 공간).
VARIABLES: list[tuple[str, str, ua.VariantType]] = [
    ("Ts", "ts", V.DateTime),
    ("Seq", "seq", V.Int64),
    ("Process", "process", V.String),
    ("Status", "status", V.String),
    ("IdleReason", "idle_reason", V.String),
    ("WorkOrderId", "work_order_id", V.Int64),
    ("CycleTimeS", "cycle_time_s", V.Double),
    ("VibrationMmS", "vibration_mm_s", V.Double),
    ("CurrentA", "current_a", V.Double),
    ("TemperatureC", "temperature_c", V.Double),
    ("GoodTotal", "good_total", V.Int64),
    ("NgTotal", "ng_total", V.Int64),
]


def area_name(process: str) -> str:
    """Area object name: BODY → Body (same level as the UNS {area})."""
    return process.capitalize()


def variant(value: object, vtype: ua.VariantType) -> ua.Variant:
    """None → OPC UA Null (empty Variant); numbers are coerced to the declared type."""
    if value is None:
        return ua.Variant(None, V.Null)
    if vtype == V.Double:
        value = float(value)  # a whole number like 52 must still go out as Double
    return ua.Variant(value, vtype)


def machine_values(telemetry: dict, now: datetime) -> list[tuple[str, ua.Variant]]:
    """Telemetry payload → (variable name, value) in VARIABLES order. Ts is the tick time itself."""
    return [
        (name, variant(now if field == "ts" else telemetry[field], vtype)) for name, field, vtype in VARIABLES
    ]


def node_id(name: str, ns: int) -> ua.NodeId:
    return ua.NodeId(name, ns)


class LineServer:
    """Owns the asyncua Server for one Line. Use `await LineServer.create(...)`, then `async with`."""

    def __init__(
        self,
        server: Server,
        ns: int,
        line: Line,
        units: UnitBuffer,
        boot_id: str,
        save: Callable[[], object] | None = None,
    ):
        self.server = server
        self.ns = ns
        self.line = line
        self.units = units
        self.boot_id = boot_id
        self.save = save or (lambda: None)

    @classmethod
    async def create(
        cls,
        endpoint: str,
        line: Line,
        specs: list[EquipmentSpec],
        units: UnitBuffer,
        boot_id: str,
        save: Callable[[], object] | None = None,
    ) -> "LineServer":
        server = Server()
        await server.init()
        server.set_endpoint(endpoint)
        server.set_server_name("Mini-SDF line simulator")
        server.set_security_policy([ua.SecurityPolicyType.NoSecurity])
        ns = await server.register_namespace(NAMESPACE_URI)
        # asyncua refuses to write Null over a typed value. Nullable fields are part of the contract
        # and clients cannot write (all variables are read-only), so the check is off for this server.
        server.iserver.aspace._is_expected_variant_type = lambda *args: True
        self = cls(server, ns, line, units, boot_id, save)
        await self._build(specs)
        return self

    async def __aenter__(self) -> "LineServer":
        await self.server.start()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.server.stop()

    # ----- address space -----

    async def _build(self, specs: list[EquipmentSpec]) -> None:
        ns = self.ns
        plant = await self.server.nodes.objects.add_object(node_id("Plant1", ns), self._qn("Plant1"))
        ctl = await plant.add_object(node_id(CONTROLLER, ns), self._qn(CONTROLLER))
        await self._var(ctl, f"{CONTROLLER}.BootId", "BootId", ua.Variant(self.boot_id, V.String), V.String)
        await self._var(ctl, f"{CONTROLLER}.UnitSeq", "UnitSeq", ua.Variant(self.units.last_seq, V.Int64), V.Int64)
        await ctl.add_method(
            node_id(f"{CONTROLLER}.ApplyDispatch", ns),
            self._qn("ApplyDispatch"),
            uamethod(self._apply_dispatch),
            [_arg("Payload", V.String, "dispatch payload (docs/spec.md §2), as received")],
            [_arg("Result", V.String, "what the simulator did with it")],
        )
        await ctl.add_method(
            node_id(f"{CONTROLLER}.FetchUnits", ns),
            self._qn("FetchUnits"),
            uamethod(self._fetch_units),
            [_arg("After", V.Int64, "last unit_seq the caller has")],
            [_arg("Units", V.String, "JSON array of launch/unit payloads with unit_seq and kind, oldest first, max 100")],
        )

        lines: dict[str, Node] = {}
        for spec in specs:
            area = area_name(spec.process)
            if area not in lines:
                area_node = await plant.add_object(node_id(area, ns), self._qn(area))
                lines[area] = await area_node.add_object(
                    node_id(f"{area}.{LINE_FOLDER}", ns), self._qn(LINE_FOLDER)
                )
            obj = await lines[area].add_object(node_id(spec.code, ns), self._qn(spec.code))
            await obj.write_attribute(
                ua.AttributeIds.Description, ua.DataValue(ua.Variant(ua.LocalizedText(spec.name), V.LocalizedText))
            )
            m = self.line.by_code[spec.code]  # after a warm restart: the saved numbers, else 0
            initial_values = {"seq": m.seq, "process": spec.process, "good_total": m.good_total, "ng_total": m.ng_total}
            for name, field, vtype in VARIABLES:
                initial = initial_values.get(field)
                await self._var(obj, f"{spec.code}.{name}", name, variant(initial, vtype), vtype)
            code = spec.code
            await obj.add_method(node_id(f"{code}.InjectFault", ns), self._qn("InjectFault"), self._cmd(code, "fault"))
            await obj.add_method(node_id(f"{code}.Repair", ns), self._qn("Repair"), self._cmd(code, "repair"))

    def _qn(self, name: str) -> ua.QualifiedName:
        """BrowseNames live in our namespace (a bare string would put them in namespace 0)."""
        return ua.QualifiedName(name, self.ns)

    async def _var(self, parent: Node, nid: str, name: str, value: ua.Variant, vtype: ua.VariantType) -> Node:
        node = await parent.add_variable(node_id(nid, self.ns), self._qn(name), value, datatype=ua.NodeId(vtype.value))
        return node  # read-only: asyncua variables are not writable unless set_writable() is called

    # ----- methods -----

    # All callbacks are `async def`: asyncua runs plain functions in a thread pool, which would let a
    # method touch the Line or the unit buffer while a tick is writing them (Codex review, PR #33).

    def _cmd(self, code: str, command: str):
        @uamethod
        async def call(parent):
            result = handle_command(self.line, {"command": command, "equipment": code})
            self.save()
            log.info(result)

        return call

    async def _apply_dispatch(self, parent, payload: str) -> str:
        result = handle_dispatch(self.line, payload.encode("utf-8"))
        self.save()
        log.info(result)
        return result

    async def _fetch_units(self, parent, after: int) -> str:
        return json.dumps(self.units.fetch(after), ensure_ascii=False)

    # ----- tick -----

    async def publish_tick(self, now: datetime, telemetry: list[dict], events: list[dict]) -> None:
        """Write one tick. Nothing in here really suspends (asyncua's in-process writes complete
        without waiting), so a client Read never sees values from two different ticks.

        The state is saved before the first write (docs/spec.md §1): a crash after the save loses
        only this tick's telemetry; its events are in the saved unit buffer."""
        for event in events:
            self.units.append(event)
        self.save()
        stamp = now
        for t in telemetry:
            for name, value in machine_values(t, now):
                await self._write(f"{t['equipment']}.{name}", value, stamp)
        if events:
            await self._write(f"{CONTROLLER}.UnitSeq", ua.Variant(self.units.last_seq, V.Int64), stamp)

    async def _write(self, nid: str, value: ua.Variant, stamp: datetime) -> None:
        dv = ua.DataValue(value, SourceTimestamp=stamp, ServerTimestamp=stamp)
        await self.server.write_attribute_value(node_id(nid, self.ns), dv)


def _arg(name: str, vtype: ua.VariantType, description: str) -> ua.Argument:
    arg = ua.Argument()
    arg.Name = name
    arg.DataType = ua.NodeId(vtype.value)
    arg.ValueRank = -1
    arg.Description = ua.LocalizedText(description)
    return arg
