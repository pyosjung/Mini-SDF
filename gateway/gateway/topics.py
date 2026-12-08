"""UNS topic names (docs/spec.md §2). Pure functions, no I/O."""

ROOT = "msdf/plant1"
LINE_ID = "line1"
DISPATCH_TOPIC = f"{ROOT}/mes/dispatch"
CMD_FILTER = f"{ROOT}/+/{LINE_ID}/+/cmd"
CONNECTION_PREFIX = f"{ROOT}/sys/connection/"


def area(process: str) -> str:
    """ISA-95 area level: the process code in lower case (BODY → body)."""
    return process.lower()


def equipment_topic(process: str, equipment: str, message: str) -> str:
    """msdf/plant1/{area}/line1/{equipment}/{message}"""
    return f"{ROOT}/{area(process)}/{LINE_ID}/{equipment}/{message}"


def connection_topic(client_id: str) -> str:
    return f"{CONNECTION_PREFIX}{client_id}"
