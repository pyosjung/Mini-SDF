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
    """Apply a dispatch message (the full release queue); returns a human-readable result."""
    try:
        data = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        data = None
    orders = parse_dispatch(data)
    if orders is None:
        return "invalid dispatch payload ignored"
    line.orders.apply(orders)
    phase = "queued until startup grace ends" if not line.orders.started else "applied"
    return f"dispatch {phase}: " + (", ".join(f"#{o.work_order_id}x{o.remaining}" for o in orders) or "empty")
