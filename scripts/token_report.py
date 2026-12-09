"""Claude Code session별 token 사용량 report.

Claude Code가 local에 저장하는 대화 기록(jsonl)에서 usage 숫자만 읽어 markdown 표로 출력한다.
대화 내용(prompt·답변 text)은 출력하지 않는다.

    python scripts/token_report.py          # 이 project의 모든 session
    python scripts/token_report.py --last   # 가장 최근 session만
    python scripts/token_report.py --dir <jsonl folder>
"""

import argparse
import json
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# USD per 1M tokens: (input, output, cache read). Cache writes = input x 1.25 (5m TTL) or x 2 (1h TTL).
# 출처: Claude API 가격표 (2026-11 기준). 구독 사용자에게는 직접 청구되지 않으므로 비교용 지표로만 쓴다.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-fable-5-2": (8.00, 40.00, 0.20),
}
DEFAULT_MODEL = "claude-opus-5-5"


@dataclass
class SessionStats:
    session: str
    date: str = ""
    requests: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    cache_write: int = 0
    cache_read: int = 0
    output_tokens: int = 0
    max_context: int = 0
    cost_usd: float = 0.0
    models: set = field(default_factory=set)

    @property
    def avg_context(self) -> int:
        total = self.input_tokens + self.cache_write + self.cache_read
        return total // self.requests if self.requests else 0


def _price(model: str) -> tuple:
    for prefix, price in PRICES.items():
        if model and model.startswith(prefix):
            return price
    return PRICES[DEFAULT_MODEL]


def _cost(usage: dict, model: str) -> float:
    inp, out, read = _price(model)
    detail = usage.get("cache_creation") or {}
    write_1h = detail.get("ephemeral_1h_input_tokens", 0)
    write_5m = usage.get("cache_creation_input_tokens", 0) - write_1h
    return (
        usage.get("input_tokens", 0) * inp
        + write_5m * inp * 1.25
        + write_1h * inp * 2
        + usage.get("cache_read_input_tokens", 0) * read
        + usage.get("output_tokens", 0) * out
    ) / 1_000_000


def _local_date(ts: str) -> str:
    """UTC timestamp from the transcript -> local calendar date."""
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().date().isoformat()
    except ValueError:
        return ts[:10]


def summarize(session: str, lines: Iterable[str]) -> SessionStats:
    """Aggregate one session. A response can span several jsonl lines, so usage is
    deduplicated by message id while tool_use blocks are counted per line."""
    stats = SessionStats(session=session)
    usage_by_id: dict = {}
    for line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not stats.date and isinstance(entry.get("timestamp"), str):
            stats.date = _local_date(entry["timestamp"])
        msg = entry.get("message")
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            continue
        content = msg.get("content")
        if isinstance(content, list):
            stats.tool_calls += sum(1 for c in content if isinstance(c, dict) and c.get("type") == "tool_use")
        if msg.get("id") and isinstance(msg.get("usage"), dict):
            usage_by_id[msg["id"]] = (msg["usage"], msg.get("model", ""))

    for usage, model in usage_by_id.values():
        stats.requests += 1
        stats.models.add(model)
        stats.input_tokens += usage.get("input_tokens", 0)
        stats.cache_write += usage.get("cache_creation_input_tokens", 0)
        stats.cache_read += usage.get("cache_read_input_tokens", 0)
        stats.output_tokens += usage.get("output_tokens", 0)
        context = (
            usage.get("input_tokens", 0)
            + usage.get("cache_creation_input_tokens", 0)
            + usage.get("cache_read_input_tokens", 0)
        )
        stats.max_context = max(stats.max_context, context)
        stats.cost_usd += _cost(usage, model)
    return stats


def default_dir(repo_root: Path) -> Path:
    """Claude Code stores transcripts in ~/.claude/projects/<path with non-alphanumerics as '-'>."""
    projects = Path.home() / ".claude" / "projects"
    encoded = re.sub(r"[^A-Za-z0-9]", "-", str(repo_root)).lower()
    for d in projects.glob("*"):
        if d.is_dir() and d.name.lower() == encoded:
            return d
    raise SystemExit(f"transcript folder not found under {projects} for {repo_root}")


def to_markdown(rows: list) -> str:
    def k(n: int) -> str:
        return f"{n / 1000:,.1f}k"

    out = [
        "| 날짜 | session | 요청 | 도구 | cache쓰기 | cache 읽기 | 출력 | 평균 context | 최대 context | API 환산 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in rows:
        out.append(
            f"| {s.date} | {s.session[:8]} | {s.requests} | {s.tool_calls} | {k(s.cache_write)} | "
            f"{k(s.cache_read)} | {k(s.output_tokens)} | {k(s.avg_context)} | {k(s.max_context)} | "
            f"${s.cost_usd:.2f} |"
        )
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dir", type=Path, help="jsonl folder (default: this project's Claude Code folder)")
    parser.add_argument("--last", action="store_true", help="only the most recently modified session")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Korean headers on Windows consoles

    folder = args.dir or default_dir(Path(__file__).resolve().parent.parent)
    files = sorted(folder.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
    if args.last:
        files = files[-1:]
    rows = []
    for f in files:
        with f.open(encoding="utf-8") as fh:
            stats = summarize(f.stem, fh)
        if stats.requests:
            rows.append(stats)
    print(to_markdown(rows))


if __name__ == "__main__":
    main()
