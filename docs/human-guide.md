# 사람(프로젝트 주인) 역할 가이드

이 프로젝트에서 내가 맡는 일과 직접 관여해야 하는 때를 정리한 체크리스트.
규칙의 원본은 `AGENTS.md`다. 역할이 바뀌면 AI가 이 파일도 함께 고친다.

## 내 역할 한 줄 요약
**결정하고, 확인하고, 머지한다.** 코드 작성·기록·PR별 Docker 테스트는 AI가 하고, 최종 판단과 주차 끝 통합 시연은 내가 한다 (D-19).
그 밖에 계정·토큰 관리와 Codex에 작업 시작시키기도 내가 한다. 세 담당의 역할표는 `AGENTS.md` 협업 > 역할에 있다.

## 내가 관여해야 하는 때

| 언제 | 내가 할 일 | 참고 |
|---|---|---|
| AI가 선택지를 물어볼 때 | 고른다. 모르면 "추천과 이유"를 물어본다 | 결정은 `docs/decisions.md`에 기록됨 |
| `decisions.md`에 '검토 중'·'제안'이 생겼을 때 | 근거를 확인하고 확정할지 정한다 | 내가 정한 것만 '확정'이 된다 |
| 작업의 위험도를 나눌 때 | AI 판정(`[고위험 번호]`/`[저위험]`)이 이상하면 바꾼다. 고위험 PR은 머지 전에 더 꼼꼼히 본다 | `AGENTS.md` 체크리스트 |
| Codex에 저위험 작업을 맡길 때 | 작업 메모 PR을 머지하고 "Codex에 넘겨 줘"라고 한다 (Claude가 codex-plugin-cc로 위임). 직접 하려면 Codex 웹에서 메모 경로를 넘긴다 | `AGENTS.md` 협업 > Codex 위임 |
| Codex 설계 점검 결과가 나왔을 때 | `docs/reviews/`에서 "사람 결정 필요" 항목을 보고 정한다. 점검을 원하면 언제든 "설계 점검해 줘" | `AGENTS.md` 협업 > 설계 검증 |
| Claude가 "머지 가능"이라고 알릴 때 | 아래 "머지 전 체크리스트"를 하고 머지한다 | 머지는 나만 한다 |
| PR 본문에 'Docker 확인' 절이 있을 때 | AI가 붙인 실제 출력이 기대 결과와 같은지 훑어본다. 직접 실행하지 않아도 된다 | D-19 |
| 화면이 있는 PR (대시보드 등) | 직접 띄워 보고 읽히는지 판단한다 | D-19 |
| 주차가 끝날 때 | 통합 시연 1회: 직접 `docker compose up`하고 시연 흐름 1~2개(고장 → 알람 → 실적 등)를 해 본다 | roadmap "Docker 통합 검증", `docs/study/docker-test.md` |
| 머지 후 내 환경에서 할 일이 PR 본문에 있을 때 | 예: 스키마 변경 → `docker compose down -v` (내 DB 데이터가 지워짐) | |
| 토큰·비밀번호·권한이 필요할 때 | 내가 GitHub 설정이나 `.env`에 직접 넣는다 | 채팅에 붙여 넣지 않는다 |
| 세션이 끝날 때 | AI가 쓴 세션 요약(`docs/sessions/`)을 훑어보고 틀린 곳을 말한다 | 다음 세션은 이 요약으로 이어간다 |

## 머지 전 체크리스트
- [ ] Codex(또는 Claude) 리뷰가 **최신 커밋** 기준으로 지적 없음
- [ ] PR 본문의 단위 테스트·ruff 결과가 통과로 적혀 있음
- [ ] 'Docker 확인' 절이 있으면 실제 출력이 기대 결과와 같음 (AI가 실행, D-19). 화면이 있는 PR은 직접 봤음
- [ ] 커밋 메시지가 무엇을 했는지 알아볼 수 있음
- [ ] CI 검사(pytest·ruff)가 초록 (D-16, CI PR 머지 이후)
- [ ] 머지 방식: **Create a merge commit** 또는 **Rebase and merge** (Squash 금지)

## AI가 하지 않는 것 (하려고 하면 막는다)
- main에 직접 커밋, PR 머지
- 토큰·비밀번호를 채팅으로 받기, 코드에 하드코딩
- 개인 이메일 노출 (커밋은 GitHub noreply 주소)
- 요청하지 않은 추가 작업 (필요하면 먼저 물어본다)

## 계정·보안 (내가 관리)
| 항목 | 현재 상태 | 바꿀 때 |
|---|---|---|
| 저장소 | `pyosjung/Mini-SDF`, Public | |
| gh 토큰 | fine-grained, Mini-SDF만, Contents·Pull requests 읽기/쓰기 | CI PR(1주차, D-16) 전에 Workflows 권한 추가 (`.github/workflows/` 파일 push에 필요) |
| main 보호 규칙 | 삭제·force push 금지, PR 필수, Squash 끔 | |
| 비밀 값 | `.env`(로컬, 커밋 안 함), GitHub Secrets(CI) | |

## 세션 루틴
- **시작**: Claude Code를 켜면 열린 PR의 Codex 리뷰 상태가 자동으로 확인된다 (PR #3 머지 후). Claude가 첫 답변에서 알려 준다.
- **작업 중**: 결정이 필요하면 AI가 묻는다. 이해 안 되는 설명은 바로 되묻는다. (되물어서 AI 오류를 잡은 사례가 `docs/ai-log.md`에 있다)
- **끝**: "세션 정리해 줘"라고 하면 세션 요약·토큰 기록을 남긴다.

## 지금 내가 할 일 (2026-12-08 OPC UA 설계 세션 종료 기준)
- [ ] 세션 정리 PR #32(`docs/session-2026-12-08-ci-uns`)는 열어 둔다. 이어지는 세션의 정리도 이 PR에 커밋으로 쌓이고, 마지막 세션 정리 때 확인하고 머지
- [ ] 내 환경에서 `docker compose down -v` → `docker compose up --build -d` (PR #29 스키마 변경, 기존 DB 데이터 지워짐. 아직 안 했으면)
- [ ] 새 세션을 열고 (`/clear`) "OPC UA 구현 PR 만들어 줘" → Codex 리뷰가 최신 커밋에 달리면 머지
- [ ] `docs/study/opcua-gateway.md` 읽어 보기 (OPC UA 구조, unit·cmd·dispatch, 기동 대기 10초, handshake를 고른 이유). 이해 안 되는 곳은 물어보기
- [ ] 1주차 끝(12-14) 통합 시연 1회 (D-19): 직접 띄워 고장 → 알람 → 실적 흐름을 해 보고, roadmap 일정표 '실제 완료'를 함께 확인. OPC UA 구현이 머지됐으면 UaExpert로 설비 노드도 열어 보기
- [ ] 모듈 설명서 읽어 보기: `simulator/README.md`(라인 흐름·작업지시 절이 새로 생김) → `ingest/README.md` → `db/README.md`. 이해 안 되는 곳은 물어보기
- [ ] PR #29 본문의 "spec에 적지 않은 세부" 3가지가 생각과 맞는지 (`good_total` 세는 시점, 작업지시 차 먼저 투입, `work_order` 라인 단위 전환은 2주차)
- [ ] 새 README를 GitHub 첫 화면에서 훑어보기 (overview를 합친 결과, 그림 6장)
- [ ] 설계 점검 남은 결정 (`docs/reviews/2026-12-08-design-audit.md`)
  - #6 D-3 확정 전까지 진동 알람 문구를 '임시 기준'으로 바꿀지 (추천: 바꾼다)
  - #10 OEE를 MVP에 단순 계산으로 넣을지 (추천: 넣는다)
  - #4 위키는 4주차 brain 작업 안에서 최소 용어집만 할지 (추천. overview 삭제로 사람용 용어 사전도 없어졌으니 이때 함께)
- [ ] D-3 진동 알람 기준 7.1/11.2 mm/s: ISO 10816 원문을 확인하고 확정 여부 결정 (지금 '검토 중')

## 공부 자료
- `docs/study/docker-test.md` — Docker 작동 테스트 과정과 개념
- `docs/study/opcua-gateway.md` — OPC UA 연결과 gateway 설계를 쉽게 풀어 쓴 것
- `docs/ai-log.md` — AI가 틀렸던 점과 어떻게 잡았는지 (면접 근거)
- `docs/decisions.md` — 왜 이렇게 만들었는지
