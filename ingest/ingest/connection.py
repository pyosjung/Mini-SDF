"""Connection status messages (docs/spec.md connection payload). Pure functions, no I/O."""

import json
from datetime import datetime

from .topics import CONNECTION_PREFIX

__all__ = ["CONNECTION_PREFIX", "connection_payload", "parse_connection"]


def connection_payload(client_id: str, online: bool, now: datetime) -> str:
    return json.dumps({"client": client_id, "online": online, "ts": now.isoformat(timespec="milliseconds")})


def parse_connection(payload: bytes) -> tuple[str, bool] | None:
    """Return (client, online) or None if the message is not a valid connection payload."""
    try:
        data = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("client"), str) or not isinstance(data.get("online"), bool):
        return None
    return data["client"], data["online"]
