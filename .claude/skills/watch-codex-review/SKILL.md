---
name: watch-codex-review
description: Claude 구현 PR에 `@codex review`를 단 뒤(PR을 열었거나 push한 직후) Codex 리뷰가 최신 커밋에 끝날 때까지 백그라운드로 지켜보고, 지적이 있으면 고치고, 없으면 사람에게 머지하라고 알린다. AGENTS.md 협업 > 검증 > 리뷰 흐름의 절차.
---

# Codex 리뷰 감시 (Claude 구현 PR)

규칙은 `AGENTS.md` 협업 > 검증 > 리뷰 흐름이 원본이다. 이 파일은 그 절차와 명령이다.

## 1. 리뷰 요청 직후 감시를 건다
`gh pr comment <PR> --body "@codex review"` 다음에 바로, Bash `run_in_background: true`로 실행한다 (1분 간격, 최대 1시간).

```bash
PR=33
for i in $(seq 1 60); do
  # 매번 다시 읽는다: 감시 중에 push되면 새 커밋의 리뷰를 기다려야 한다
  HEAD=$(gh pr view $PR --json headRefOid --jq .headRefOid)
  # --paginate: 댓글이 많아 요약 댓글이 2페이지 이후에 있어도 찾는다
  st=$(gh api --paginate "repos/{owner}/{repo}/issues/$PR/comments" \
        --jq '.[] | select(.user.login=="chatgpt-codex-connector[bot]") | .body' \
      | grep -o 'codex-review-state:v1 {[^>]*}' | tail -1 | grep -o '"code_review":{[^}]*}')
  echo "$st" | grep -q "\"commit_sha\":\"$HEAD\"" && echo "$st" | grep -q '"status":"completed"' && break
  sleep 60
done
echo "HEAD=$HEAD $st"; gh pr checks $PR
```
알리기 직전에 `gh pr view $PR --json headRefOid`를 한 번 더 보고, 출력의 `HEAD`와 다르면(그사이 push) 감시를 다시 건다.

## 2. 완료 판정 (틀리기 쉬운 곳)
- Codex는 PR에 **요약 댓글 하나**를 두고 매번 고친다. 그 안의 `codex-review-state:v1 {...}`가 원본이다.
- 완료 = `code_review.commit_sha`가 **PR 최신 커밋**이고 `status`가 `completed`.
  커밋 번호만 맞고 `status`가 `running`이면 아직 검토 중이다 (PR #33에서 이것을 완료로 잘못 봤다).
- 지적이 없으면 새 PR 리뷰가 달리지 않는다. 요약 댓글에 "Didn't find any major issues"와 PR에 👍 반응만 남는다. "리뷰가 안 달렸다"로 오해하지 않는다.
- `gh --jq`의 정규식에 `\{` 같은 이스케이프를 쓰면 jq가 거부하고, `2>/dev/null`로 숨기면 조용히 헛돈다. 위처럼 `grep -o`로 꺼낸다.

## 3. 끝났을 때
- `has_any_findings: false`, CI 모두 pass → 사람에게 **"PR #n 머지하셔도 됩니다"**와 근거(리뷰한 커밋, 지적 없음, CI 결과), 머지 방식("Create a merge commit"), 머지 후 할 일을 알린다.
- 지적이 있으면 인라인 댓글을 읽는다:
  `gh api --paginate "repos/{owner}/{repo}/pulls/$PR/comments" --jq '.[] | select(.commit_id=="'$HEAD'") | {path, line, body}'`
  → 같은 브랜치에서 고침 → pytest·ruff → push → PR 본문 커밋 표·"Codex 리뷰 조치" 갱신 → `@codex review` → 1번부터 다시.
- CI가 아직 pending이면 `gh pr checks $PR --watch`로 마저 기다린 뒤 알린다.
- 1시간이 지나도 완료되지 않으면 그 사실을 사람에게 알리고 `@codex review`를 한 번 더 단다.
