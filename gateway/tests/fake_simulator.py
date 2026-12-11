"""A small in-process OPC UA server shaped like the simulator's (docs/spec.md §2 주소 공간).

Only two machines; values are set by the test. Keeps gateway tests independent of the simulator
package and of Docker."""

import json
from datetime import datetime, timedelta, timezone

from asyncua import Server, ua
from asyncua.common.methods import uamethod

from gateway.opcua import NAMESPACE_URI

V = ua.VariantType
TYPES = {
    "Ts": V.DateTime, "Seq": V.Int64, "Process": V.String, "Status": V.String, "IdleReason": V.String,
    "WorkOrderId": V.Int64, "CycleTimeS": V.Double, "VibrationMmS": V.Double, "CurrentA": V.Double,
    "TemperatureC": V.Double, "GoodTotal": V.Int64, "NgTotal": V.Int64,
}
T0 = datetime(2026, 12, 8, 9, 0, 0, tzinfo=timezone.utc)
MACHINES = [("BODY-01", "BODY"), ("ASSY-03", "ASSY")]


def _variant(value, vtype):
    return ua.Variant(None, V.Null) if value is None else ua.Variant(value, vtype)


class FakeSimulator:
    def __init__(self, url: str, boot_id: str):
        self.url = url
        self.boot_id = boot_id
        self.calls: list[tuple[str, str]] = []  # (equipment, method)
        self.dispatches: list[str] = []
        self.units: list[dict] = []  # with unit_seq
        self.unit_seq = 0
        self.seq = {code: 0 for code, _ in MACHINES}
        self.server: Server | None = None

    async def start(self) -> None:
        s = Server()
        await s.init()
        s.set_endpoint(self.url)
        s.set_security_policy([ua.SecurityPolicyType.NoSecurity])
        self.ns = ns = await s.register_namespace(NAMESPACE_URI)
        s.iserver.aspace._is_expected_variant_type = lambda *a: True  # allow Null like the simulator
        q = lambda n: ua.QualifiedName(n, ns)  # noqa: E731
        plant = await s.nodes.objects.add_object(ua.NodeId("Plant1", ns), q("Plant1"))
        ctl = await plant.add_object(ua.NodeId("LineController", ns), q("LineController"))
        await ctl.add_variable(ua.NodeId("LineController.BootId", ns), q("BootId"), ua.Variant(self.boot_id, V.String))
        await ctl.add_variable(ua.NodeId("LineController.UnitSeq", ns), q("UnitSeq"), ua.Variant(0, V.Int64))
        await ctl.add_method(ua.NodeId("LineController.ApplyDispatch", ns), q("ApplyDispatch"),
                             uamethod(self._apply_dispatch), [V.String], [V.String])
        await ctl.add_method(ua.NodeId("LineController.FetchUnits", ns), q("FetchUnits"),
                             uamethod(self._fetch_units), [V.Int64], [V.String])
        for code, process in MACHINES:
            area = await plant.add_object(ua.NodeId(process.capitalize(), ns), q(process.capitalize()))
            line1 = await area.add_object(ua.NodeId(f"{process}.Line1", ns), q("Line1"))
            obj = await line1.add_object(ua.NodeId(code, ns), q(code))
            initial = {"Seq": 0, "Process": process, "GoodTotal": 0, "NgTotal": 0}
            for name, vtype in TYPES.items():
                await obj.add_variable(ua.NodeId(f"{code}.{name}", ns), q(name), _variant(initial.get(name), vtype),
                                       datatype=ua.NodeId(vtype.value))
            for method in ("InjectFault", "Repair"):
                await obj.add_method(ua.NodeId(f"{code}.{method}", ns), q(method), self._recorder(code, method))
        await s.start()
        self.server = s

    async def stop(self) -> None:
        if self.server is not None:
            await self.server.stop()
            self.server = None

    def _recorder(self, code, method):
        @uamethod
        async def call(parent):
            self.calls.append((code, method))

        return call

    async def _apply_dispatch(self, parent, text: str) -> str:
        self.dispatches.append(text)
        return "applied"

    async def _fetch_units(self, parent, after: int) -> str:
        return json.dumps([u for u in self.units if u["unit_seq"] > after][:100])

    async def _write(self, nid: str, variant: ua.Variant) -> None:
        await self.server.write_attribute_value(ua.NodeId(nid, self.ns), ua.DataValue(variant))

    async def tick(self, code: str, **values) -> int:
        """Write one tick of a machine (Seq last). Returns its seq."""
        self.seq[code] += 1
        seq = self.seq[code]
        row = {
            "Ts": T0 + timedelta(seconds=seq), "Status": "RUN", "IdleReason": None, "WorkOrderId": None,
            "CycleTimeS": None, "VibrationMmS": 2.0, "CurrentA": 10.0, "TemperatureC": 36.0,
            "GoodTotal": seq, "NgTotal": 0,
        }
        row.update(values)
        for name, value in row.items():
            await self._write(f"{code}.{name}", _variant(value, TYPES[name]))
        await self._write(f"{code}.Seq", ua.Variant(seq, V.Int64))
        return seq

    async def add_units(self, n: int, keep_from: int = 1) -> None:
        """n new unit events; events numbered below keep_from are 'pushed out of the buffer'."""
        for _ in range(n):
            self.unit_seq += 1
            self.units.append({
                "ts": "2026-12-08T09:00:00.000+00:00", "unit_id": f"{self.boot_id}-{self.unit_seq}",
                "work_order_id": 17, "vehicle_model": "AVANTE", "equipment": "ASSY-03", "result": "GOOD",
                "unit_seq": self.unit_seq, "kind": "unit",
            })
        await self._finish_units(keep_from)

    async def add_events(self, *events: dict) -> None:
        """Events as given (launch, unit or broken ones), numbered in order."""
        for e in events:
            self.unit_seq += 1
            self.units.append({**e, "unit_seq": self.unit_seq})
        await self._finish_units(1)

    async def _finish_units(self, keep_from: int) -> None:
        self.units = [u for u in self.units if u["unit_seq"] >= keep_from]
        await self._write("LineController.UnitSeq", ua.Variant(self.unit_seq, V.Int64))
