"""One OPC UA session with the simulator (docs/spec.md §2 주소 공간). I/O only, no forwarding rules."""

from dataclasses import dataclass

from asyncua import Client, ua
from asyncua.common.node import Node

from .payloads import SEQ_INDEX, VARIABLES

NAMESPACE_URI = "urn:msdf:plant1"


@dataclass
class Machine:
    code: str
    process: str
    variables: list[Node]  # VARIABLES order
    obj: Node


class Session:
    """Address space found on connect. Machines are discovered by browsing Plant1 for objects that
    have a Seq variable; the gateway keeps no equipment master data of its own."""

    def __init__(self, client: Client, ns: int, controller: Node, machines: dict[str, Machine]):
        self.client = client
        self.ns = ns
        self.controller = controller
        self.machines = machines
        self.boot_node: Node = controller
        self.unit_seq_node: Node = controller
        self.boot_id = ""

    @classmethod
    async def open(cls, client: Client) -> "Session":
        ns = await client.get_namespace_index(NAMESPACE_URI)
        q = lambda name: ua.QualifiedName(name, ns)  # noqa: E731
        plant = await client.nodes.objects.get_child(q("Plant1"))
        controller = await plant.get_child(q("LineController"))
        machines: dict[str, Machine] = {}
        await _discover(plant, ns, machines)
        if not machines:
            raise RuntimeError("no equipment found under Plant1")
        session = cls(client, ns, controller, machines)
        session.boot_node = await controller.get_child(q("BootId"))
        session.unit_seq_node = await controller.get_child(q("UnitSeq"))
        session.boot_id = await session.boot_node.read_value()
        return session

    def seq_node(self, code: str) -> Node:
        return self.machines[code].variables[SEQ_INDEX]

    async def read_machine(self, code: str) -> list:
        """All variables of one machine in one Read request (values of a single tick)."""
        return await self.client.read_values(self.machines[code].variables)

    async def read_boot_id(self) -> str:
        return await self.boot_node.read_value()

    async def call(self, code: str, method: str) -> None:
        await self.machines[code].obj.call_method(ua.QualifiedName(method, self.ns))

    async def apply_dispatch(self, text: str) -> str:
        return await self.controller.call_method(
            ua.QualifiedName("ApplyDispatch", self.ns), ua.Variant(text, ua.VariantType.String)
        )

    async def fetch_units(self, after: int) -> str:
        return await self.controller.call_method(
            ua.QualifiedName("FetchUnits", self.ns), ua.Variant(after, ua.VariantType.Int64)
        )


async def _discover(node: Node, ns: int, out: dict[str, Machine]) -> None:
    for child in await node.get_children(nodeclassmask=ua.NodeClass.Object):
        by_name = {}
        for var in await child.get_children(nodeclassmask=ua.NodeClass.Variable):
            qn = await var.read_browse_name()
            if qn.NamespaceIndex == ns:
                by_name[qn.Name] = var
        if "Seq" in by_name:
            code = (await child.read_browse_name()).Name
            missing = [name for name, _ in VARIABLES if name not in by_name]
            if missing:
                raise RuntimeError(f"{code} lacks variables {missing}")
            process = await by_name["Process"].read_value()
            out[code] = Machine(code, process, [by_name[name] for name, _ in VARIABLES], child)
        else:
            await _discover(child, ns, out)
