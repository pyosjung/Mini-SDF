"""열린 PR과 Codex 리뷰 상태 요약 (SessionStart hook용).

    python scripts/pr_status.py          # 사람이 읽는 요약
    python scripts/pr_status.py --hook   # Claude Code SessionStart hook JSON

gh가 없거나 로그인돼 있지 않거나 네트워크가 안 되면 아무것도 출력하지 않고 0으로 끝난다
(세션 시작을 막지 않기 위해).
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

CODEX_LOGIN = "chatgpt-codex-connector[bot]"
STATE_RE = re.compile(r"codex-review-state:v1 (\{.*?\}) -->", re.DOTALL)
GH_FALLBACK = Path(r"C:\Program Files\GitHub CLI\gh.exe")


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
            what = f"최신 커밋 {short}에 Codex 지적 없음 → 머지 판단 가능"
        elif self.state == "findings":
            what = f"최신 커밋 {short}에 Codex 미해결 지적 있음 → 수정 필요"
        elif self.reviewed:
            what = f"최신 커밋 {short}은 아직 Codex 리뷰 전 (마지막 리뷰: {self.reviewed[:7]}) → `@codex review` 요청 필요"
        else:
            what = "Codex 리뷰 기록 없음 → `@codex review` 요청 필요"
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


def gh_path() -> str | None:
    found = shutil.which("gh")
    if found:
        return found
    return str(GH_FALLBACK) if GH_FALLBACK.exists() else None


def gh_json(gh: str, *args: str):
    out = subprocess.run([gh, *args], capture_output=True, text=True, encoding="utf-8", timeout=20, check=True)
    return json.loads(out.stdout)


def collect(gh: str) -> list[PrStatus]:
    repo = gh_json(gh, "repo", "view", "--json", "nameWithOwner")["nameWithOwner"]
    prs = gh_json(gh, "pr", "list", "--state", "open", "--json", "number,title,headRefOid")
    result = []
    for pr in prs:
        comments = gh_json(gh, "api", f"repos/{repo}/issues/{pr['number']}/comments", "--paginate")
        result.append(classify(pr["number"], pr["title"], pr["headRefOid"], comments))
    return result


def hook_output(statuses: list[PrStatus]) -> dict:
    lines = "\n".join(s.line() for s in statuses)
    context = (
        "[세션 시작 PR 점검]\n"
        f"{lines}\n"
        "사용자의 첫 메시지에 답할 때 이 상태를 먼저 짧게 알린다. 처리는 AGENTS.md 협업 > 검증의 리뷰 흐름을 따른다: "
        "Claude PR의 Codex 지적은 같은 브랜치에서 고치고 pytest·ruff 통과 후 push, ai-log 기록, PR 본문 커밋 표 갱신, "
        "`@codex review` 재요청. 최신 커밋에 지적이 없으면 머지 가능 여부와 근거만 알린다. 머지는 하지 않는다."
    )
    return {
        "systemMessage": f"열린 PR {len(statuses)}개 점검됨",
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hook", action="store_true", help="Claude Code SessionStart hook JSON으로 출력")
    args = parser.parse_args()

    gh = gh_path()
    if gh is None:
        return 0
    try:
        statuses = collect(gh)
    except (subprocess.SubprocessError, OSError, json.JSONDecodeError, KeyError):
        return 0
    if not statuses:
        return 0
    sys.stdout.reconfigure(encoding="utf-8")
    if args.hook:
        print(json.dumps(hook_output(statuses), ensure_ascii=False))
    else:
        print("\n".join(s.line() for s in statuses))
    return 0


if __name__ == "__main__":
    sys.exit(main())
