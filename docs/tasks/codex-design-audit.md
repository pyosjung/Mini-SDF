# 작업 memo: 기획·설계 점검 (반복 사용) — 담당 Codex, 읽기 전용

> Claude가 작성한 Codex 작업 memo. 한 번 쓰고 끝나는 memo가 아니라 **점검할 때마다 다시 쓴다** (AGENTS.md 협업 > 설계 검증).
> 실행할 때마다 아래 "점검 기록"에 날짜와 결과 문서를 한 줄 추가한다.

## 목표
사람과 Claude가 정한 기획·설계에 빈틈이나 모순이 없는지, 구현 전에 다른 AI(Codex)가 반대 입장에서 찾아낸다.
Codex는 설계 대화를 보지 못하므로 **문서만 보고** 판단한다. 문서만으로 이해되지 않는 결정이 있으면 그것도 지적한다.

## 읽을 문서
`docs/roadmap.md`, `docs/spec.md`, `docs/decisions.md`, `AGENTS.md`, `README.md`(옛 overview를 합침), 최근 `docs/sessions/` file 1개, 지난 점검 결과 `docs/reviews/` 최신 file.
code는 문서와 실제가 다른지 확인할 때만 필요한 부분을 읽는다.

## 이번 점검 (2026-12-09, 2주차 시작)
- **계기**: 주차가 바뀐 뒤 첫 session. 1주차(simulator·OPC UA gateway·ingest·DB·CI) 완료, 12-09 통합 시연.
- **지난 점검(12-08) 이후 바뀐 것**: D-13~D-15 UNS topic·line 흐름·작업지시 하달 구현, D-16~D-19 개발 process(CI, 설계 PR 기준, test 전략, PR별 Docker 확인), D-20 OPC UA 주소 공간과 gateway 구현, overview를 README로 합침.
- **지난 점검의 남은 결정**: #3(작업지시별 실적 원천), #4(wiki 범위), #6(D-3 임시 기준 문구), #10(OEE 범위). 이 항목들이 문서에 반영됐는지, 아직 비어 있어 2주차 작업을 막는지 본다.
- **중점**: 2주차 작업(roadmap: 수직 slice → MES API)을 시작하기 전에 정해야 할 것.
  - mes-api(Java Spring Boot)가 읽고 쓰는 table·endpoint가 spec에 충분히 정해져 있는가 (계획·지시·실적·불량·비가동)
  - 시연에서 비어 있던 `downtime` 기록과 `work_order_id` 연결을 MES가 맡을 때의 책임 경계 (ingest와 겹치는가)
  - simulator 재시작(`sys/connection/simulator` online) 때 MES의 dispatch 재발행 규칙과 gateway 동작이 맞물리는가 (중복·순서)
  - 정지 중 `equipment_down` alarm이 cooldown(60초)마다 쌓이는 동작이 dashboard·MES 비가동 기록과 어긋나지 않는가
  - 남은 3주(2주차 12-21, 3주차 12-28, 4주차 01-04) 안에 범위가 현실적인가

## 점검 질문
1. **범위·일정**: 4주 MVP 범위가 남은 일정 안에 현실적인가? 줄이거나 순서를 바꿔야 할 것은?
2. **portfolio 목적**: 대상 직무(MES/backend, 설비연동, data/AI, digital twin)에 비춰 빠졌거나 과한 것은?
3. **일관성**: spec·decisions·roadmap·overview가 서로 다른 말을 하는 곳은? (topic·field·table·숫자·상태)
4. **결정의 근거**: decisions.md에서 근거·검토한 대안이 빠진 결정, '검토 중'인 결정(D-3 등)의 위험은?
5. **장애·예외**: data 유실·중복·순서, 연결 끊김, 재시작, 시계 오차 등 다루지 않은 상황은?
6. **다음 작업 설계**: roadmap의 다음 고위험 작업(이번: 수직 slice, MES API)을 시작하기 전에 정해야 할 것은? (위 '이번 점검' 중점)

## 규칙
- **읽기 전용**: file을 고치거나 commit하지 않는다. 결과는 보고로만 낸다.
- 지적마다: 심각도(높음/중간/낮음), 근거(문서·절·줄), 왜 문제인지, 제안. 근거 없는 추측은 "낮음"으로 표시한다.
- 칭찬·요약은 짧게, 지적 위주로. 한국어로 쓴다.
- 최대 10건. 중요한 순서로.

## 결과 처리 (Claude)
1. Codex 보고를 지적마다 **동의 / 반론(이유) / 사람 결정 필요**로 분류해 `docs/reviews/YYYY-MM-DD-design-audit.md`에 정리한다 (Codex 원문 요지 + Claude 의견).
2. PR로 올리고 사람에게 결정이 필요한 항목을 알린다.
3. 사람이 정한 것은 decisions.md(새 결정 또는 '검토한 대안'), spec.md, roadmap.md에 반영한다 — 각각 별도 PR.
4. Claude 설계의 문제로 확인된 지적은 ai-log에 "Codex 설계 점검으로 발견"으로 기록한다.

## 점검 기록
| 날짜 | 계기 | 결과 문서 |
|---|---|---|
| 2026-12-08 | 1주차 중 첫 점검, LLM wiki 계획 포함 | [2026-12-08-design-audit.md](../reviews/2026-12-08-design-audit.md) (높음 3, 중간 7) |
| 2026-12-10 | 2주차 시작 (MES API·수직 slice 전) | [2026-12-10-design-audit.md](../reviews/2026-12-10-design-audit.md) (높음 4, 중간 4, 낮음 1) |
