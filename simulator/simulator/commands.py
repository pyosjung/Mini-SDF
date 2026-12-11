"""cmd and dispatch handling on the line (docs/spec.md §2 cmd, dispatch). No I/O."""

import json

from .line import Line
from .orders import parse_dispatch


def handle_command(line: Line, payload: dict) -> str:
    """Apply a cmd message; returns a human-readable result."""
    command = payload.get("command")
    code = payload.get("equipment")
    machine = line.by_code.get(code)
    if machine is None:
        return f"unknown equipment: {code}"
    if command == "fault":
        machine.inject_fault()
        return f"fault injected into {code}"
    if command == "repair":
        machine.repair()
        return f"{code} repaired"
    return f"unknown command: {command}"


def handle_dispatch(line: Line, payload: bytes) -> str:
    """Apply a dispatch message (the full launch sequence); returns a human-readable result."""
    try:
        data = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        data = None
    dispatch = parse_dispatch(data)
    if dispatch is None:
        return "invalid dispatch payload ignored"
    if not line.orders.apply(dispatch):
        return f"dispatch for boot {dispatch.boot_id} not used (this boot is {line.boot_id}): waiting for MES"
    head = ", ".join(u.unit_id for u in dispatch.units[:3]) + (" ..." if len(dispatch.units) > 3 else "")
    return f"dispatch applied: {len(dispatch.units)} units ({line.orders.waiting()} not launched yet) {head}".rstrip()
