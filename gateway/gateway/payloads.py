"""OPC UA values ↔ MQTT payloads (docs/spec.md §2). Pure functions, no I/O."""

import json
from datetime import datetime, timezone

# Equipment variables in read order: (BrowseName, telemetry field) — spec §2 주소 공간 table.
VARIABLES: list[tuple[str, str]] = [
    ("Ts", "ts"),
    ("Seq", "seq"),
    ("Process", "process"),
    ("Status", "status"),
    ("IdleReason", "idle_reason"),
    ("WorkOrderId", "work_order_id"),
    ("CycleTimeS", "cycle_time_s"),
    ("VibrationMmS", "vibration_mm_s"),
    ("CurrentA", "current_a"),
    ("TemperatureC", "temperature_c"),
    ("GoodTotal", "good_total"),
    ("NgTotal", "ng_total"),
]

SEQ_INDEX = 1  # position of Seq in VARIABLES

# cmd "command" → equipment method
METHODS = {"fault": "InjectFault", "repair": "Repair"}


def format_ts(value: datetime) -> str:
    """UTC ISO 8601 with milliseconds and +00:00 (same format the simulator used to publish).
    OPC UA DateTime is UTC; a naive value from the library is taken as UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def telemetry_payload(equipment: str, values: list) -> dict:
    """Values read in VARIABLES order → telemetry payload. Values are passed on unchanged
    (OPC UA Null → None → JSON null); only Ts becomes a string."""
    if len(values) != len(VARIABLES):
        raise ValueError(f"expected {len(VARIABLES)} values, got {len(values)}")
    by_field = {field: v for (_, field), v in zip(VARIABLES, values)}
    by_field["ts"] = format_ts(by_field["ts"])
    payload = {"ts": by_field["ts"], "seq": by_field["seq"], "equipment": equipment}
    payload.update({field: by_field[field] for _, field in VARIABLES if field not in payload})
    return payload


def status_payload(telemetry: dict) -> dict:
    """status payload taken from a telemetry payload (ts is the telemetry's ts)."""
    return {k: telemetry[k] for k in ("ts", "equipment", "status", "idle_reason", "work_order_id")}


def connection_payload(client_id: str, online: bool, now: datetime, boot_id: str | None = None) -> str:
    """Connection status message (docs/spec.md connection payload). boot_id goes only into the
    simulator's online message (MES learns of a simulator restart from it, spec §6)."""
    payload: dict = {"client": client_id, "online": online, "ts": format_ts(now)}
    if online and boot_id is not None:
        payload["boot_id"] = boot_id
    return json.dumps(payload)


def parse_cmd(payload: bytes) -> tuple[str, str] | str:
    """cmd payload → (equipment, method name), or a reason string if it cannot be forwarded."""
    try:
        data = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return "invalid cmd payload"
    if not isinstance(data, dict):
        return "invalid cmd payload"
    equipment, command = data.get("equipment"), data.get("command")
    if not isinstance(equipment, str) or not equipment:
        return "cmd without equipment"
    if command not in METHODS:
        return f"unknown command: {command}"
    return equipment, METHODS[command]


def dispatch_text(payload: bytes) -> str | None:
    """The dispatch payload as text, if it looks like one (a JSON object with a `units` list).

    The gateway passes the original text on and the simulator validates the orders; this only keeps
    an obviously broken message (or an empty retained-delete message) from replacing the
    remembered one."""
    try:
        text = payload.decode("utf-8")
        data = json.loads(text)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("units"), list):
        return None
    return text


# FetchUnits event kind → MQTT message name (spec §2 unit 전달)
EVENT_MESSAGES = {"unit": "unit", "launch": "launch"}


def parse_units(raw: str) -> list[dict]:
    """FetchUnits result → events (launch or unit payload + unit_seq + kind), oldest first."""
    data = json.loads(raw)
    if not isinstance(data, list) or not all(isinstance(e, dict) and _is_int(e.get("unit_seq")) for e in data):
        raise ValueError("FetchUnits returned an unexpected value")
    return data


def unit_payload(event: dict) -> dict:
    """The payload as published: the event without unit_seq and kind."""
    return {k: v for k, v in event.items() if k not in ("unit_seq", "kind")}


def event_message(event: dict) -> str | None:
    """MQTT message name for a FetchUnits event (`unit` / `launch`), None if the kind is unknown."""
    return EVENT_MESSAGES.get(event.get("kind"))


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)
