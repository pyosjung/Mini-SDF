"""Threshold rule engine (docs/spec.md §3). Pure logic, no I/O."""

import operator
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

OPS: dict[str, Callable[[Any, Any], bool]] = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "==": operator.eq,
}


@dataclass(frozen=True)
class Rule:
    name: str
    field: str
    op: str
    threshold: Any
    level: str  # WARN | CRITICAL
    message: str

    def matches(self, telemetry: dict) -> bool:
        value = telemetry.get(self.field)
        if value is None:
            return False
        return OPS[self.op](value, self.threshold)


@dataclass(frozen=True)
class Alarm:
    ts: str
    equipment: str
    level: str
    rule: str
    message: str
    value: Any

    def to_payload(self) -> dict:
        return {
            "ts": self.ts,
            "equipment": self.equipment,
            "level": self.level,
            "rule": self.rule,
            "message": self.message,
            "value": self.value,
        }


DEFAULT_RULES: list[Rule] = [
    Rule("vibration_warn", "vibration_mm_s", ">", 7.1, "WARN", "진동 경고 (ISO 10816 Zone C)"),
    Rule("vibration_critical", "vibration_mm_s", ">", 11.2, "CRITICAL", "진동 위험 (ISO 10816 Zone D)"),
    Rule("temperature_warn", "temperature_c", ">", 70, "WARN", "설비 온도 과열"),
    Rule("equipment_down", "status", "==", "DOWN", "CRITICAL", "설비 정지"),
]


class RuleEngine:
    def __init__(self, rules: list[Rule] | None = None, cooldown_s: float = 60.0):
        self.rules = rules if rules is not None else DEFAULT_RULES
        self.cooldown_s = cooldown_s
        self._last_fired: dict[tuple[str, str], float] = {}

    def evaluate(self, telemetry: dict, now: float) -> list[Alarm]:
        """Return alarms raised by this telemetry. `now` is a monotonic timestamp in seconds."""
        alarms = []
        equipment = telemetry["equipment"]
        for rule in self.rules:
            if not rule.matches(telemetry):
                continue
            key = (equipment, rule.name)
            last = self._last_fired.get(key)
            if last is not None and now - last < self.cooldown_s:
                continue
            self._last_fired[key] = now
            value = telemetry.get(rule.field)
            alarms.append(
                Alarm(
                    ts=telemetry["ts"],
                    equipment=equipment,
                    level=rule.level,
                    rule=rule.name,
                    message=rule.message,
                    value=value if isinstance(value, (int, float)) else None,
                )
            )
        return alarms
