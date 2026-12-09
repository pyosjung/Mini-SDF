# 2026-12-08 ingest 신뢰성 review 마무리와 AI 협업 자동화

> AI 초안. 사용자가 확인하고 고칠 것.

- **도구**: Claude Code (+ Codex: GitHub PR review, codex-plugin-cc 위임)
- **내가 요청한 것**
  - 저장소를 Public `pyosjung/Mini-SDF`로 새로 만든 뒤 push·PR 재생성, fine-grained token과 main branch 보호 규칙 설정 방법
  - Codex review 반영, review를 한국어로 받기, review 내용 기록, review를 계속 지켜보다 merge 가능할 때만 알려 주기
  - Docker 작동 test 방법, terminal로 실행하는 이유, 과정을 공부용으로 기록
  - 내 역할을 확인할 수 있는 문서, 매일 시작할 때 진행 상황 briefing
  - 다른 사람도 이해할 수 있는 project 설명서와 그림 (그림은 Codex가)
  - Codex를 Claude가 직접 부리는 방법 (VS Code, Codex web, codex-plugin-cc, herdr 비교)
- **AI가 한 것**
  - PR #1(ingest 수집 신뢰성): Codex review 4차례 대응(지적 5건 수정·ai-log 기록) → 4차 지적 없음
  - review 규칙: Codex review 한국어, reviewer 직접 commit 금지(ai-log 기록만 예외), 교차 review 지적도 ai-log에 기록
  - PR #2 `docs/study/docker-test.md`: Docker 개념, Desktop vs terminal, terminal 3개 이유, 단계별 확인 설계
  - PR #3 session 시작 hook(`scripts/pr_status.py`): 최근 session의 다음 할 일·roadmap 남은 일정·사람 할 일·열린 PR의 Codex review 상태를 briefing. Codex 지적(P2, 여러 page 응답 parsing) 수정. roadmap 4주차에 Codex review 대응 자동화 memo
  - PR #4 `docs/human-guide.md`: 사람 역할·관여 시점·merge 전 checklist
  - PR #5 `docs/overview.md`(처음 보는 사람용 설명서) + Codex 작업 memo `docs/tasks/codex-overview-diagrams.md`, AGENTS.md에 작업 memo 위치 규칙
  - codex-plugin-cc로 Codex에 그림 작업 위임 → PR #6 생성, Claude review 댓글(P2 그림 4 축 이름, P3 그림 1 dashboard 연결)
- **내가 결정·수정한 것**
  - Codex 자동 review 켜기, main 보호 규칙(PR 필수, force push·삭제 금지, Squash 끔) 설정
  - review는 한국어로, Claude는 Codex PR에 ai-log 기록 commit만 허용
  - Codex review 대응 자동화(GitHub Actions)는 4주차 CI 때, 그 전에는 session 시작 hook으로 대신
  - Docker 작동 test 후 PR #1~#5 merge
  - Codex 작업 memo는 `docs/tasks/`에 둔다
  - Codex 위임은 herdr가 아니라 codex-plugin-cc로. `~/.codex/config.toml` 기본 model을 `gpt-6.2-sol`로 변경
- **결과**: merge `58af66e`(#1), `45c6ee2`(#2), `bfcdbdb`(#3), `e375c2b`(#4), `b2c56d0`(#5). 열린 PR #6(Codex 그림), 이 session 기록 PR
- **token**: 요청 314건, 평균 context 약 14.6만, API 환산 $22.00 (→ `docs/token-log.md`)
- **배운 점 (Codex 위임)**
  - Codex 실행 환경은 `.git`에 쓸 수 없어 임시 복사본에 commit한다 → Claude가 `git fetch <임시 folder> branch`로 가져와 push
  - 임시 복사본에는 저장소 git 설정이 없어 개인 email이 작성자로 들어간다 → push 전에 `git commit --amend --reset-author`로 noreply 주소로 바꾼다
  - Codex는 이 PC의 같은 folder를 쓰므로, 동시에 일하려면 Claude가 worktree로 옮긴다
- **다음 할 일**
  - PR #6: Codex가 review 지적 2건 수정 → 사람이 GitHub 미리보기에서 그림 rendering(특히 그림 4) 확인 후 merge
  - PR #6 merge 후 Claude가 overview 본문 2곳 수정 (LWT는 MQTT client 단위, "약 3분"은 `SIM_SPEED=10` 기준)
  - AGENTS.md에 codex-plugin-cc 위임 절차를 넣을지 결정 (위 '배운 점' 내용)
  - D-3 진동 alarm 기준: ISO 10816 원문 확인 후 확정 여부 결정
  - 1주차 남은 작업 시작: UNS topic 전환 [복잡] — 시작할 때 topic 형식을 함께 정함. 이어서 OPC UA server + gateway
