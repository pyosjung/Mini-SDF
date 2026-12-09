---
name: session-wrapup
description: session을 끝낼 때(사람이 "session 정리해 줘"라고 하거나 하루 작업을 마칠 때) session 요약·ai-log·human-guide·token-log를 갱신하고, 하루 한 번 묶는 session 정리 PR에 올리는 절차.
---

# session 정리

원칙(무엇을 어디에 기록하는가)은 `AGENTS.md` 협업 > 기록이 원본이다. 이 file은 session 끝에 하는 순서다.

## 1. branch (하루 한 번 묶기)
- 그날의 session 정리 branch `docs/session-YYYY-MM-DD-…` 하나에 commit을 쌓는다. session 요약 file은 session마다 하나씩 둔다.
- 그날 정리 PR이 이미 열려 있고 merge 전이면 같은 branch에 commit을 더한다. 없으면 main에서 branch를 만든다.
- PR은 그날 마지막 session에서 연다. 사람은 그날 session이 끝났을 때 merge한다.
- 예외: 다음 작업이 기다리는 규칙·표기 변경은 즉시 PR을 연다. 같은 날 정리 commit이 있으면 함께 올린다.

## 2. ai-log (`docs/ai-log.md`)
PR마다 고치지 않고 여기서 한 번에 적는다 (여러 PR이 끝에 동시에 행을 붙이면 충돌한다, PR #13).
1. ai-log에 마지막으로 기록된 PR 번호를 찾는다.
2. 그 뒤에 merge되거나 닫힌 PR의 review 댓글·PR 본문의 "review 조치"와, 대화 중 발견(AI가 틀린 점, 사람이 직접 고친 점, 위험도 판정이 틀린 경우)을 훑는다.
3. 행을 추가한다. 도구 열은 문제를 만든 쪽(Claude Code / Codex), 작업 열에 "○○ review로 발견"과 PR 번호, 조치 열에 고친 commit.
- session이 갑자기 끝나 기록을 못 했으면 다음 session 정리 때 같은 방법으로 채운다.

## 3. session 요약 (`docs/sessions/YYYY-MM-DD-주제.md`)
항목: 요청, AI가 한 것, 사람의 결정, commit·PR, token, **다음 할 일**(AI가 다음에 할 작업. 다음 session은 대화 기록 없이 이것만 보고 이어간다). 대화 원본(jsonl)은 commit하지 않는다.

## 4. 그 밖의 문서
- `docs/human-guide.md` '지금 내가 할 일': 사람이 할 행동만. 끝난 항목은 뺀다.
- `docs/token-log.md`: `python scripts/token_report.py --last` 결과를 기록표에 한 줄 추가.
- 설계 결정이 있었으면 `docs/decisions.md` (사람이 내린 것만 '확정').
- 주차가 바뀌었으면 `docs/roadmap.md` 일정표, 기능이 끝났으면 `docs/spec.md` §5 (AGENTS.md 기록 절의 문서별 표).

## 5. 올리기
commit → push → (그날 마지막 session이면) PR → `watch-codex-review` skill 절차로 review 감시 → 사람에게 merge 안내.
