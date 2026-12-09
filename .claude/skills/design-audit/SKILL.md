---
name: design-audit
description: 기획·설계 전체 점검을 Codex에 맡길 때(주차가 바뀐 뒤 첫 session, MVP 범위·기술 stack·대상 직무 같은 큰 기획 변경 직후, 사람이 요청할 때) 점검 memo를 갱신해 넘기고, 결과를 동의/반론/사람 결정 필요로 정리하는 절차.
---

# 기획·설계 전체 점검 (Codex 읽기 전용)

언제 하는지는 `AGENTS.md` 협업 > 설계 검증이 원본이다. 이 file은 그 순서다.

1. **제안**: 주차가 바뀐 뒤 첫 session이면 session 시작 briefing에서 Claude가 먼저 점검을 제안한다. 사람이 동의하면 진행한다.
2. **memo 갱신**: `docs/tasks/codex-design-audit.md`를 이번 점검에 맞게 고친다 (한 번 쓰고 끝나는 memo가 아니라 점검할 때마다 다시 쓴다). 점검 범위, 읽을 문서, 지난 점검 이후 바뀐 것, 결과 형식을 적는다. 읽기 전용임을 분명히 한다 (Codex는 file을 고치지 않는다).
3. **위임**: memo가 main에 merge된 뒤 `delegate-to-codex` skill 절차로 맡긴다 (점검은 commit이 없으므로 clone·push 단계는 빼고 결과 보고만 받는다).
4. **정리**: Codex의 지적마다 Claude가 **동의 / 반론(근거) / 사람 결정 필요**로 나눠 `docs/reviews/YYYY-MM-DD-design-audit.md`에 남긴다. 결정은 사람이 한다. memo의 "점검 기록" 표에 날짜·계기·결과 문서를 한 줄 추가한다.
5. **후속**: 사람 결정이 필요한 항목은 `docs/human-guide.md` '지금 내가 할 일'에 올리고, 결정이 나면 `docs/decisions.md`·spec을 고치는 PR을 연다.
