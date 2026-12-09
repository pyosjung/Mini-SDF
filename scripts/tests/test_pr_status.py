import json

from pr_status import (
    CODEX_LOGIN,
    briefing,
    classify,
    hook_output,
    latest_session,
    open_todos,
    parse_pages,
    roadmap_pending,
    section_items,
)

HEAD = "a" * 40
OLD = "b" * 40


def summary(sha, unresolved, status="completed", login=CODEX_LOGIN):
    state = {"code_review": {"commit_sha": sha, "has_unresolved_findings": unresolved, "status": status}}
    body = f"<!-- codex-review-state:v1 {json.dumps(state)} -->\nCodex Review Summary"
    return {"user": {"login": login}, "body": body}


def test_clean_when_latest_review_is_on_head_without_findings():
    assert classify(1, "t", HEAD, [summary(HEAD, False)]).state == "clean"


def test_findings_on_head():
    assert classify(1, "t", HEAD, [summary(HEAD, True)]).state == "findings"


def test_pending_when_review_is_on_older_commit():
    s = classify(1, "t", HEAD, [summary(OLD, False)])
    assert s.state == "pending" and s.reviewed == OLD


def test_pending_while_review_running_or_missing():
    assert classify(1, "t", HEAD, [summary(HEAD, None, status="running")]).state == "pending"
    assert classify(1, "t", HEAD, []).state == "pending"


def test_ignores_other_users_and_uses_newest_summary():
    comments = [summary(HEAD, True), summary(HEAD, False, login="someone"), summary(HEAD, False)]
    assert classify(1, "t", HEAD, comments).state == "clean"


def test_hook_output_shape():
    out = hook_output(["- 최근 session 요약: x.md"], [classify(1, "t", HEAD, [summary(HEAD, False)])])
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "PR #1" in ctx and "x.md" in ctx


def test_hook_output_when_pr_state_unknown():
    ctx = hook_output([], None)["hookSpecificOutput"]["additionalContext"]
    assert "확인 실패" in ctx


def test_parse_pages_joins_paginated_arrays():
    # gh api --paginate prints one JSON array per page back to back (Codex PR #3 review)
    text = '[{"id": 1}, {"id": 2}]\n[{"id": 3}]\n'
    assert [c["id"] for c in parse_pages(text)] == [1, 2, 3]
    assert parse_pages("") == []


SESSION = """# s
- **AI가 한 것**
  - hook이 최근 session의 다음 할 일을 읽음
- **결과**: x
- **다음 할 일**
  - A 하기
  - B 하기
- **기타**
  - 무시
"""

GUIDE = """## 지금 내가 할 일 (2026-12-08 기준)
- [ ] PR merge
- [x] 끝난 일

## 공부 자료
- 무시
"""

ROADMAP = """## 4주 일정

| 주차 | 내용 | 상태 |
|---|---|---|
| 1주 | simulator | 완료 |
| 1주 | UNS 전환 | 남음 |
| 2주 | MES API | |

## 작업 배정
| 작업 | 판정 | 담당 |
|---|---|---|
| X | 단순 | Codex |
"""


def test_section_items_ignores_lines_that_only_mention_title():
    # 본문에 "다음 할 일"이 먼저 언급돼도 제목 줄의 항목을 읽는다
    assert section_items(SESSION, "다음 할 일") == ["A 하기", "B 하기"]


def test_section_items_bullet_and_heading_forms():
    assert section_items(SESSION, "다음 할 일") == ["A 하기", "B 하기"]
    assert open_todos(section_items(GUIDE, "지금 내가 할 일")) == ["PR merge"]
    assert section_items(SESSION, "없는 제목") == []


def test_roadmap_pending_only_schedule_rows_not_done():
    assert roadmap_pending(ROADMAP) == ["1주 UNS 전환 (남음)", "2주 MES API"]


def test_roadmap_pending_with_plan_date_columns():
    text = (
        "## 4주 일정\n\n| 주차 | 내용 | 상태 | 계획 완료 | 실제 완료 |\n|---|---|---|---|---|\n"
        "| 1주 | simulator | 완료 | 12-08 | 12-08 |\n| 1주 | UNS 전환 | 남음 | 12-14 | |\n"
        "| 2주 | MES API | | 12-21 | |\n| 3주 | dashboard | | | |\n"
    )
    assert roadmap_pending(text) == [
        "1주 UNS 전환 (남음, 계획 12-14)",
        "2주 MES API (계획 12-21)",
        "3주 dashboard",
    ]


def test_briefing_reads_latest_session(tmp_path):
    sessions = tmp_path / "docs" / "sessions"
    sessions.mkdir(parents=True)
    (sessions / "2026-12-01-a.md").write_text("- **다음 할 일**\n  - 옛날 일\n", encoding="utf-8")
    (sessions / "2026-12-08-b.md").write_text(SESSION, encoding="utf-8")
    (tmp_path / "docs" / "roadmap.md").write_text(ROADMAP, encoding="utf-8")
    lines = briefing(tmp_path)
    assert "2026-12-08-b.md" in lines[0]
    assert any("A 하기" in s for s in lines) and not any("옛날 일" in s for s in lines)
    assert any("UNS 전환" in s for s in lines)


def test_latest_session_orders_same_day_by_added_time(tmp_path):
    # 이름순이면 "협업"이 "llm"보다 뒤라 오래된 file이 뽑히던 문제
    for name in ("2026-12-07-z.md", "2026-12-08-협업.md", "2026-12-08-llm.md"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    added = {"2026-12-07-z.md": 300.0, "2026-12-08-협업.md": 100.0, "2026-12-08-llm.md": 200.0}
    assert latest_session(tmp_path, lambda f: added[f.name]).name == "2026-12-08-llm.md"


def test_latest_session_prefers_uncommitted_file(tmp_path):
    for name in ("2026-12-08-a.md", "2026-12-08-b.md"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    added = {"2026-12-08-a.md": None, "2026-12-08-b.md": 500.0}
    assert latest_session(tmp_path, lambda f: added[f.name]).name == "2026-12-08-a.md"
