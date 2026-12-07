import json

from pr_status import CODEX_LOGIN, classify, hook_output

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
    out = hook_output([classify(1, "t", HEAD, [summary(HEAD, False)])])
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert "PR #1" in out["hookSpecificOutput"]["additionalContext"]
