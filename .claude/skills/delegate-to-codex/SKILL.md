---
name: delegate-to-codex
description: 사람이 "Codex에 넘겨 줘"라고 할 때(작업 memo 구현, Codex PR의 review 지적 수정, 설계 점검 위임) codex-plugin-cc(`/codex:rescue`)로 Codex에 일을 맡기고, 결과를 가져와 push·PR까지 하는 절차. Windows에서 겪은 문제와 대처 포함.
---

# Codex에 일 맡기기 (codex-plugin-cc)

규칙은 `AGENTS.md` 협업 > Codex 위임·맥락 전달이 원본이다. 이 file은 그 절차다.
web(chatgpt.com/codex)에서 사람이 직접 맡겨도 된다.

## 절차
1. **넘길 것**: `docs/tasks/` 작업 memo 경로(main에 merge된 것), 또는 Codex PR의 review 지적. review 지적도 Claude가 고치지 않고 Codex에 넘긴다.
2. **Codex는 이 저장소의 `.git`에 쓸 수 없다.** 지시문에 다음을 적는다:
   - 임시 folder에 `git clone`해서 branch를 만들고 commit한다
   - clone에 `user.name pyosjung`, `user.email 98838602+pyosjung@users.noreply.github.com`을 설정한다
   - commit 끝에 `Co-Authored-By: Codex`를 붙인다
   - push·PR·merge는 하지 않는다
3. **Codex는 background로 돌린다** (`/codex:rescue`, `codex:codex-rescue`). 실패하면 원인을 사람에게 알린다.
4. **Claude가 가져온다**: `git fetch <clone 경로> <branch>:<branch>`.
   push 전에 작성자 email이 noreply 주소인지 확인한다(공개 저장소). 아니면 내용은 그대로 두고 `git commit --amend --no-edit --reset-author`로 작성자만 바꾸고 PR 본문에 적는다.
5. **Claude가 push하고 PR을 연다** (본문에 "구현: Codex"). review는 Claude가 PR 댓글로 하고, merge는 사람이 한다 (AGENTS.md 검증 > review 흐름의 Codex 구현 PR).
6. 작업 memo 첫 줄 아래에 결과 PR 번호를 적는다 (memo는 지우지 않는다).

## 주의 (Windows, 2026-12-08 PR #13에서 겪음)
- **진행 확인은 `/codex:status`를 반복하지 않는다.** 상태 확인과 같은 시각에 실행 중이던 Codex 작업이 중단된 일이 있었다. 대신 Codex 작업 folder의 commit(`git -C <clone> log`)이나 작업 log file, Codex 대화 기록(`~/.codex/sessions/`)을 본다.
- 작업이 중단돼도 plugin 기록은 '실행 중'으로 남을 수 있다. 오래 진행이 없으면 Codex 대화 기록에서 `turn_aborted`를 확인한다. 이때 `--resume`은 "이전 작업이 실행 중"이라며 실패하므로 남은 단계만 적어 `--fresh`로 다시 맡긴다.
- 작업 취소(`codex-companion.mjs cancel`)는 PowerShell에서 실행한다. Git Bash는 `taskkill /PID`의 `/PID`를 경로로 바꿔 실패한다.
- Codex가 그림 확인용으로 띄운 Edge가 비정상 종료되면 "msedge.exe 응용 program 오류" 창이 뜬다. 사람에게 [확인]으로 닫아 달라고 하고, Codex가 계속 진행하는지 확인한다.
- Codex가 이 folder에서 직접 일하는 동안 Claude가 file을 바꿔야 하면 git worktree로 옮겨 작업한다.
- model 등 Codex 설정(`~/.codex/config.toml`)은 사람이 정한다.
