"""UNS topics and incoming message checks (docs/spec.md §2). Pure functions, no I/O."""

import json

ROOT = "msdf/plant1"
LINE_ID = "line1"
TELEMETRY_FILTER = f"{ROOT}/+/{LINE_ID}/+/telemetry"
UNIT_FILTER = f"{ROOT}/+/{LINE_ID}/+/unit"
CONNECTION_PREFIX = f"{ROOT}/sys/connection/"

TELEMETRY_REQUIRED = ("ts", "equipment", "status")
UNIT_REQUIRED = ("ts", "unit_id", "equipment", "result")
UNIT_RESULTS = ("GOOD", "NG")


def equipment_topic(process: str, equipment: str, message: str) -> str:
    """msdf/plant1/{area}/line1/{equipment}/{message}; area = process code in lower case."""
    return f"{ROOT}/{process.lower()}/{LINE_ID}/{equipment}/{message}"


def _load(payload: bytes) -> dict | None:
    try:
        data = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def parse_telemetry(payload: bytes) -> dict | None:
    data = _load(payload)
    if data is None or any(k not in data for k in TELEMETRY_REQUIRED):
        return None
    return data


def parse_unit(payload: bytes) -> dict | None:
    """unit payload (one per unit leaving the line). None if a required field is missing or wrong."""
    data = _load(payload)
    if data is None or any(data.get(k) is None for k in UNIT_REQUIRED):
        return None
    if data["result"] not in UNIT_RESULTS or not isinstance(data["unit_id"], str):
        return None
    wo = data.get("work_order_id")
    if wo is not None and (not isinstance(wo, int) or isinstance(wo, bool)):
        return None
    return data
