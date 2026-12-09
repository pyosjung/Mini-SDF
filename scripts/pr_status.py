"""session 시작 briefing: 진행 상황·다음 할 일 + 열린 PR과 Codex review 상태 (SessionStart hook용).

    python scripts/pr_status.py          # 사람이 읽는 요약
    python scripts/pr_status.py --hook   # Claude Code SessionStart hook JSON

briefing은 저장소 file(최근 session 요약, roadmap 일정표, human-guide)에서 읽는다.
PR 상태는 gh로 읽고, gh가 없거나 login돼 있지 않거나 network가 안 되면 생략한다.
어떤 경우에도 0으로 끝난다 (session 시작을 막지 않기 위해).
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODEX_LOGIN = "chatgpt-codex-connector[bot]"
STATE_RE = re.compile(r"codex-review-state:v1 (\{.*?\}) -->", re.DOTALL)
GH_FALLBACK = Path(r"C:\Program Files\GitHub CLI\gh.exe")


# ---------- PR 상태 ----------

@dataclass
class PrStatus:
    number: int
    title: str
    head: str
    state: str  # "clean" | "findings" | "pending"
    reviewed: str | None  # commit the latest Codex review looked at

    def line(self) -> str:
        short = self.head[:7]
        if self.state == "clean":
            what = f"최신 commit {short}에 Codex 지적 없음 → merge 판단 가능"
        elif self.state == "findings":
            what = f"최신 commit {short}에 Codex 미해결 지적 있음 → 수정 필요"
        elif self.reviewed:
            what = f"최신 commit {short}은 아직 Codex review 전 (마지막 review: {self.reviewed[:7]}) → `@codex review` 요청 필요"
        else:
            what = "Codex review 기록 없음 → `@codex review` 요청 필요"
        return f"- PR #{self.number} {self.title}: {what}"


def codex_state(comments: list[dict]) -> dict | None:
    """The newest Codex summary state ({"commit_sha", "has_unresolved_findings", ...})."""
    for c in reversed(comments):
        if (c.get("user") or {}).get("login") != CODEX_LOGIN:
            continue
        m = STATE_RE.search(c.get("body") or "")
        if m:
            try:
                return json.loads(m.group(1)).get("code_review")
            except json.JSONDecodeError:
                return None
    return None


def classify(number: int, title: str, head: str, comments: list[dict]) -> PrStatus:
    state = codex_state(comments)
    reviewed = state.get("commit_sha") if state else None
    if not state or reviewed != head or state.get("status") != "completed":
        return PrStatus(number, title, head, "pending", reviewed)
    return PrStatus(number, title, head, "findings" if state.get("has_unresolved_findings") else "clean", reviewed)


def parse_pages(text: str) -> list:
    """`gh api --paginate` output: one JSON array per page, printed back to back."""
    decoder = json.JSONDecoder()
    items: list = []
    text = text.strip()
    i = 0
    while i < len(text):
        page, i = decoder.raw_decode(text, i)
        items.extend(page if isinstance(page, list) else [page])
        while i < len(text) and text[i].isspace():
            i += 1
    return items


def gh_path() -> str | None:
    found = shutil.which("gh")
    if found:
        return found
    return str(GH_FALLBACK) if GH_FALLBACK.exists() else None


def gh_text(gh: str, *args: str) -> str:
    out = subprocess.run([gh, *args], capture_output=True, text=True, encoding="utf-8", timeout=20, check=True)
    return out.stdout


def collect(gh: str) -> list[PrStatus]:
    repo = json.loads(gh_text(gh, "repo", "view", "--json", "nameWithOwner"))["nameWithOwner"]
    prs = json.loads(gh_text(gh, "pr", "list", "--state", "open", "--json", "number,title,headRefOid"))
    result = []
    for pr in prs:
        comments = parse_pages(gh_text(gh, "api", f"repos/{repo}/issues/{pr['number']}/comments", "--paginate"))
        result.append(classify(pr["number"], pr["title"], pr["headRefOid"], comments))
    return result


def pr_statuses() -> list[PrStatus] | None:
    """None when PR state could not be read (no gh, offline, ...)."""
    gh = gh_path()
    if gh is None:
        return None
    try:
        return collect(gh)
    except (subprocess.SubprocessError, OSError, json.JSONDecodeError, KeyError):
        return None


# ---------- 진행 상황 briefing (저장소 file) ----------

def section_items(text: str, title: str) -> list[str]:
    """Bullet items under a `## title` heading or a `- **title**` bullet."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        head = line.lstrip()
        is_heading = head.startswith("#")
        # 제목 줄만 인정: `## title...` 또는 `- **title**...` (본문에 title이 언급된 줄은 제외)
        if is_heading:
            if title not in head.lstrip("#").strip()[: len(title) + 2]:
                continue
        elif not head.startswith(f"- **{title}"):
            continue
        base = len(line) - len(head)
        items: list[str] = []
        for nxt in lines[i + 1:]:
            s = nxt.strip()
            if not s:
                if items:
                    break
                continue
            indent = len(nxt) - len(nxt.lstrip())
            if s.startswith("#") or (not is_heading and indent <= base):
                break
            if s.startswith("- "):
                items.append(s[2:])
        return items
    return []


def open_todos(items: list[str]) -> list[str]:
    """Drop checked `[x]` items and strip the `[ ]` box."""
    out = []
    for it in items:
        if it.lower().startswith("[x]"):
            continue
        out.append(it.removeprefix("[ ] "))
    return out


def roadmap_pending(text: str) -> list[str]:
    """Rows of the 4주 일정 table whose 상태 is not 완료 (optional 4th column: 계획 완료)."""
    rows = []
    in_schedule = False
    for line in text.splitlines():
        if line.startswith("## "):
            in_schedule = "일정" in line
            continue
        if not in_schedule or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0] in ("주차", "") or set(cells[0]) <= set("-: "):
            continue
        week, work, status = cells[:3]
        due = cells[3] if len(cells) > 3 else ""
        if status != "완료":
            extra = ", ".join(x for x in (status, f"계획 {due}" if due else "") if x)
            rows.append(f"{week} {work}" + (f" ({extra})" if extra else ""))
    return rows


def git_added_time(path: Path) -> float | None:
    """Commit time (epoch) when the file first entered git history; None if untracked."""
    try:
        out = subprocess.run(
            ["git", "log", "--diff-filter=A", "--format=%ct", "--", path.name],
            cwd=path.parent, capture_output=True, text=True, timeout=10, check=True,
        ).stdout.split()
    except (subprocess.SubprocessError, OSError):
        return None
    return float(out[-1]) if out else None


def latest_session(sessions_dir: Path, added_time=git_added_time) -> Path | None:
    """Newest session summary: by date prefix, then by when it was added to git.

    Same-day files can't be ordered by name (Korean topics sort unpredictably).
    Untracked files (just written, not committed yet) count as newest.
    """
    files = list(sessions_dir.glob("*.md"))
    if not files:
        return None

    def key(f: Path):
        t = added_time(f)
        return (f.name[:10], float("inf") if t is None else t)

    return max(files, key=key)


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def briefing(root: Path) -> list[str]:
    lines = []
    session = latest_session(root / "docs" / "sessions")
    if session:
        steps = section_items(read(session), "다음 할 일")
        lines.append(f"- 최근 session 요약: docs/sessions/{session.name}")
        lines += [f"  - 다음 할 일: {s}" for s in steps]
    pending = roadmap_pending(read(root / "docs" / "roadmap.md"))
    if pending:
        lines.append("- roadmap 남은 일정:")
        lines += [f"  - {p}" for p in pending[:3]]
    todos = open_todos(section_items(read(root / "docs" / "human-guide.md"), "지금 내가 할 일"))
    if todos:
        lines.append("- 사람이 할 일 (human-guide):")
        lines += [f"  - {t}" for t in todos]
    return lines


# ---------- 출력 ----------

def report(brief: list[str], statuses: list[PrStatus] | None) -> str:
    parts = []
    if brief:
        parts.append("[진행 상황]\n" + "\n".join(brief))
    if statuses is None:
        parts.append("[열린 PR]\n- 확인 실패 (gh 없음·login·network) → 필요하면 직접 확인")
    elif statuses:
        parts.append("[열린 PR]\n" + "\n".join(s.line() for s in statuses))
    else:
        parts.append("[열린 PR]\n- 없음")
    return "\n".join(parts)


def hook_output(brief: list[str], statuses: list[PrStatus] | None) -> dict:
    context = (
        "[session 시작 briefing]\n"
        f"{report(brief, statuses)}\n"
        "사용자의 첫 message에 답할 때 먼저 3~6줄로 briefing한다: 지금까지 진행 상황, 열린 PR 상태, 오늘 할 일 후보와 추천 1개. "
        "위 내용은 file 기준이라 낡았을 수 있으니 git log·PR 상태로 이미 끝난 항목은 빼고 말한다. "
        "사용자가 이미 구체적인 작업을 요청했으면 briefing은 한두 줄로 줄이고 그 작업을 한다. "
        "PR 처리는 AGENTS.md 협업 > 검증의 review 흐름을 따른다: Claude PR의 Codex 지적은 같은 branch에서 고치고 "
        "pytest·ruff 통과 후 push, PR 본문 commit 표 갱신, `@codex review` 재요청 (ai-log는 session 정리 때 모아 기록). "
        "최신 commit에 지적이 없으면 merge 가능 여부와 근거만 알린다. merge는 하지 않는다."
    )
    n = "?" if statuses is None else str(len(statuses))
    return {
        "systemMessage": f"session briefing 준비됨 (열린 PR {n}개)",
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hook", action="store_true", help="Claude Code SessionStart hook JSON으로 출력")
    args = parser.parse_args()

    brief = briefing(ROOT)
    statuses = pr_statuses()
    if not brief and not statuses:
        return 0
    sys.stdout.reconfigure(encoding="utf-8")
    if args.hook:
        print(json.dumps(hook_output(brief, statuses), ensure_ascii=False))
    else:
        print(report(brief, statuses))
    return 0


if __name__ == "__main__":
    sys.exit(main())
