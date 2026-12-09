# 2026-12-08 Codex 위임(codex-plugin-cc)과 overview infographic

> AI 초안. 사용자가 확인하고 고칠 것. 같은 날 앞선 session: `2026-12-08-협업-자동화와-ingest-review.md`(PR #1~#7), `2026-12-08-llm-wiki-검토.md`(별도 session, PR #15)

- **도구**: Claude Code + Codex (codex-plugin-cc 위임, GitHub PR review)
- **내가 요청한 것**
  - Codex를 Claude가 직접 부리는 방법(VS Code, Codex web, codex-plugin-cc, herdr 비교)과 병렬 작업 가능 여부
  - overview 그림을 Codex가 그리기 → 생성형 AI 대표 image + 깔끔한 infographic
  - merge commit에 개인 email이 노출된 문제의 심각도와 대처
  - PR에 Codex review가 안 달리는 이유, Codex review를 한국어로
  - Codex가 기획·설계도 검증하게 하기 (다음 session부터 계속)
  - Codex 작업이 오래 걸리는 이유
- **AI가 한 것**
  - codex-plugin-cc 설치 안내(VS Code에서는 `/plugin` 불가 → terminal `claude plugin` 명령), Codex model 설정 문제 해결
  - Codex에 위임: PR #6 Mermaid 그림 7개 → review 지적 수정, PR #13 대표 image(생성형) + SVG 6개 → 그림 4 겹침 수정. Claude가 commit을 가져와 push·PR·review
  - 문서 PR: #8 위임 절차, #9 overview 본문 오류 수정, #10 infographic 작업 memo, #11 PR 열면 바로 `@codex review`, #12 설계 검증 절차(`docs/tasks/codex-design-audit.md`), #14 위임 주의사항, #16 Codex 구현 PR의 Codex review는 추가 점검, #17 ai-log는 session 정리 때 모아 기록
  - 이 session 기록 PR: session 시작 briefing이 같은 날 session 요약 중 오래된 것을 고르던 bug 수정(git에 추가된 시각 기준)
- **내가 결정·수정한 것**
  - Codex 위임은 codex-plugin-cc로 (herdr는 나중에 상태 보기용). `~/.codex/config.toml` model `gpt-6.2-sol`
  - Codex 작업 memo는 `docs/tasks/`
  - GitHub email 비공개 설정을 켬. 이미 노출된 merge commit 6개는 기록을 다시 쓰지 않고 그대로 둠
  - infographic은 B안: 대표 image만 생성형 AI(글자 없음), 설명 그림은 SVG
  - review: Codex 구현 PR도 Codex review를 추가 점검으로 받되 merge 판단은 Claude review 기준
  - ai-log는 PR마다가 아니라 session 정리 때 모아 기록
  - 기획·설계 점검은 다음 session에 시작, 이후 주차가 바뀔 때마다
- **결과**: merge #6, #8~#17 (#15는 별도 session). 이 session 기록 PR
- **token**: session 누적 요청 458건, 평균 context 약 18.9만, API 환산 $33.26 (→ `docs/token-log.md`, 앞 기록과 같은 session을 이어서 씀)
- **배운 점**
  - Codex 진행 확인은 `/codex:status` 대신 작업 folder commit·log로 (상태 확인 시각에 작업이 중단된 일이 있음)
  - Codex가 만든 SVG는 보는 사람 PC의 글꼴로 그려진다 → 글자 사이 여유를 두고, review도 최신 rendering으로
  - 열린 PR이 여러 개면 같은 file 끝에 행을 붙이는 기록(ai-log)이 충돌한다
- **다음 할 일**
  - 기획·설계 점검: "설계 점검해 줘" → Codex에 `docs/tasks/codex-design-audit.md` 위임. LLM wiki 추가 예정(`2026-12-08-llm-wiki-검토.md`)도 점검 범위에 넣음 → 결과를 `docs/reviews/`에 정리 → 사람이 결정
  - LLM wiki 설계 PR [복잡] → 구현 PR (`2026-12-08-llm-wiki-검토.md`의 다음 할 일 참고)
  - D-3 진동 alarm 기준: ISO 10816 확인 후 확정 여부 결정 (첫 wiki page로 남김)
  - 1주차 남은 작업: UNS topic 전환 [복잡] — 설계 PR 먼저, Codex 검증 후 구현. 이어서 OPC UA server + gateway
  - (선택) 그림 1 "MQTT" label 위치, 그림 4 가로 기준 1000 → 다음에 그림을 손볼 때
