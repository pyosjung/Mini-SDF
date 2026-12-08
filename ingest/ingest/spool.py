"""Disk spool for batches the DB rejected (docs/spec.md §3 수집 신뢰성).

encode_batch/decode_batch are pure; Spool only does file I/O. One batch = one .jsonl file,
written to a .tmp file first and renamed, so a crash never leaves a half-written batch.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .rules import Alarm

SUFFIX = ".jsonl"
FAILED_SUFFIX = ".failed"


def encode_batch(telemetry: list[dict], alarms: list[Alarm], units: list[dict] = ()) -> str:
    lines = [json.dumps({"kind": "telemetry", "data": p}, ensure_ascii=False) for p in telemetry]
    lines += [json.dumps({"kind": "alarm", "data": a.to_payload()}, ensure_ascii=False) for a in alarms]
    lines += [json.dumps({"kind": "unit", "data": u}, ensure_ascii=False) for u in units]
    return "".join(line + "\n" for line in lines)


def decode_batch(text: str) -> tuple[list[dict], list[Alarm], list[dict], int]:
    """Return (telemetry, alarms, units, bad_lines). Unreadable lines are skipped and counted.
    Files spooled before unit events existed have no unit lines and decode the same way."""
    telemetry: list[dict] = []
    alarms: list[Alarm] = []
    units: list[dict] = []
    bad = 0
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            if record["kind"] == "telemetry":
                telemetry.append(record["data"])
            elif record["kind"] == "alarm":
                alarms.append(Alarm(**record["data"]))
            elif record["kind"] == "unit" and isinstance(record["data"], dict):
                units.append(record["data"])
            else:
                bad += 1
        except (json.JSONDecodeError, KeyError, TypeError):
            bad += 1
    return telemetry, alarms, units, bad


class Spool:
    def __init__(self, directory: str | Path, max_bytes: int):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max_bytes
        self._counter = 0

    def files(self) -> list[Path]:
        """Spooled batches, oldest first (names start with a UTC timestamp)."""
        return sorted(self.dir.glob(f"*{SUFFIX}"))

    def oldest(self) -> Path | None:
        files = self.files()
        return files[0] if files else None

    def put(self, text: str, now: datetime | None = None, failed: bool = False) -> tuple[Path, list[Path]]:
        """Store one batch. Returns (its path, files dropped to stay under max_bytes).

        failed=True stores it as a .failed file: kept for inspection, never replayed."""
        now = now or datetime.now(timezone.utc)
        self._counter += 1
        name = f"{now.strftime('%Y%m%dT%H%M%S%fZ')}-{self._counter:06d}{SUFFIX}"
        if failed:
            name += FAILED_SUFFIX
        tmp = self.dir / (name + ".tmp")
        try:
            tmp.write_text(text, encoding="utf-8")
        except OSError:
            tmp.unlink(missing_ok=True)  # e.g. disk full: leave no partial file behind
            raise
        path = self.dir / name
        os.replace(tmp, path)
        return path, self._enforce_limit(keep=path)

    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def remove(self, path: Path) -> None:
        path.unlink(missing_ok=True)

    def quarantine(self, path: Path) -> Path:
        """Move a batch that can never be written out of the replay queue."""
        target = path.with_name(path.name + FAILED_SUFFIX)
        os.replace(path, target)
        return target

    def failed_files(self) -> list[Path]:
        """Quarantined batches, oldest first. Never replayed, but count toward max_bytes."""
        return sorted(self.dir.glob(f"*{SUFFIX}{FAILED_SUFFIX}"))

    def _enforce_limit(self, keep: Path) -> list[Path]:
        """Drop files until the spool fits max_bytes: quarantined batches first (they can
        never be written), then the oldest replayable ones. `keep` (the batch just stored)
        is never dropped, even if it alone exceeds the limit."""
        candidates = [f for f in self.failed_files() + self.files() if f != keep]
        total = sum(f.stat().st_size for f in candidates) + keep.stat().st_size
        dropped = []
        while total > self.max_bytes and candidates:
            victim = candidates.pop(0)
            total -= victim.stat().st_size
            self.remove(victim)
            dropped.append(victim)
        return dropped
