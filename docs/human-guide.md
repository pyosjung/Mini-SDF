# 사람(project 주인) 역할 guide

이 project에서 내가 맡는 일과 직접 관여해야 하는 때를 정리한 checklist.
규칙의 원본은 `AGENTS.md`다. 역할이 바뀌면 AI가 이 file도 함께 고친다.

## 내 역할 한 줄 요약
**결정하고, 확인하고, merge한다.** code 작성·기록·PR별 Docker test는 AI가 하고, 최종 판단과 주차 끝 통합 시연은 내가 한다 (D-19).
그 밖에 계정·token 관리와 Codex에 작업 시작시키기도 내가 한다. 세 담당의 역할표는 `AGENTS.md` 협업 > 역할에 있다.

## 내가 관여해야 하는 때

| 언제 | 내가 할 일 | 참고 |
|---|---|---|
| AI가 선택지를 물어볼 때 | 고른다. 모르면 "추천과 이유"를 물어본다 | 결정은 `docs/decisions.md`에 기록됨 |
| `decisions.md`에 '검토 중'·'제안'이 생겼을 때 | 근거를 확인하고 확정할지 정한다 | 내가 정한 것만 '확정'이 된다 |
| 작업의 위험도를 나눌 때 | AI 판정(`[고위험 번호]`/`[저위험]`)이 이상하면 바꾼다. 고위험 PR은 merge 전에 더 꼼꼼히 본다 | `AGENTS.md` checklist |
| Codex에 저위험 작업을 맡길 때 | 작업 memo PR을 merge하고 "Codex에 넘겨 줘"라고 한다 (Claude가 codex-plugin-cc로 위임). 직접 하려면 Codex web에서 memo 경로를 넘긴다 | `AGENTS.md` 협업 > Codex 위임 |
| Codex 설계 점검 결과가 나왔을 때 | `docs/reviews/`에서 "사람 결정 필요" 항목을 보고 정한다. 점검을 원하면 언제든 "설계 점검해 줘" | `AGENTS.md` 협업 > 설계 검증 |
| Claude가 "merge 가능"이라고 알릴 때 | 아래 "merge 전 checklist"를 하고 merge한다 | merge는 나만 한다 |
| PR 본문에 'Docker 확인' 절이 있을 때 | AI가 붙인 실제 출력이 기대 결과와 같은지 훑어본다. 직접 실행하지 않아도 된다 | D-19 |
| 화면이 있는 PR (dashboard 등) | 직접 띄워 보고 읽히는지 판단한다 | D-19 |
| 주차가 끝날 때 | 통합 시연 1회: 직접 `docker compose up`하고 시연 흐름 1~2개(고장 → alarm → 실적 등)를 해 본다 | roadmap "Docker 통합 검증", `docs/study/docker-test.md` |
| merge 후 내 환경에서 할 일이 PR 본문에 있을 때 | 예: schema 변경 → `docker compose down -v` (내 DB data가 지워짐) | |
| token·비밀번호·권한이 필요할 때 | 내가 GitHub 설정이나 `.env`에 직접 넣는다 | chat에 붙여 넣지 않는다 |
| session이 끝날 때 | AI가 쓴 session 요약(`docs/sessions/`)을 훑어보고 틀린 곳을 말한다 | 다음 session은 이 요약으로 이어간다 |

## merge 전 checklist
- [ ] Codex(또는 Claude) review가 **최신 commit** 기준으로 지적 없음
- [ ] PR 본문의 단위 test·ruff 결과가 통과로 적혀 있음
- [ ] 'Docker 확인' 절이 있으면 실제 출력이 기대 결과와 같음 (AI가 실행, D-19). 화면이 있는 PR은 직접 봤음
- [ ] commit message가 무엇을 했는지 알아볼 수 있음
- [ ] CI 검사(pytest·ruff)가 초록 (D-16, CI PR merge 이후)
- [ ] merge 방식: **Create a merge commit** 또는 **Rebase and merge** (Squash 금지)

## AI가 하지 않는 것 (하려고 하면 막는다)
- main에 직접 commit, PR merge
- token·비밀번호를 chat으로 받기, code에 hardcoding
- 개인 email 노출 (commit은 GitHub noreply 주소)
- 요청하지 않은 추가 작업 (필요하면 먼저 물어본다)

## 계정·보안 (내가 관리)
| 항목 | 현재 상태 | 바꿀 때 |
|---|---|---|
| 저장소 | `pyosjung/Mini-SDF`, Public | |
| gh token | fine-grained, Mini-SDF만, Contents·Pull requests 읽기/쓰기 | CI PR(1주차, D-16) 전에 Workflows 권한 추가 (`.github/workflows/` file push에 필요) |
| main 보호 규칙 | 삭제·force push 금지, PR 필수, Squash 끔 | |
| 비밀 값 | `.env`(local, commit 안 함), GitHub Secrets(CI) | |

## session 루틴
- **시작**: Claude Code를 켜면 열린 PR의 Codex review 상태가 자동으로 확인된다 (PR #3 merge 후). Claude가 첫 답변에서 알려 준다.
- **작업 중**: 결정이 필요하면 AI가 묻는다. 이해 안 되는 설명은 바로 되묻는다. (되물어서 AI 오류를 잡은 사례가 `docs/ai-log.md`에 있다)
- **끝**: "session 정리해 줘"라고 하면 session 요약·token 기록을 남긴다.

## 지금 내가 할 일 (2026-12-16 기준)
- [ ] Codex에 mes-api 조회 API 넘기기 (설계 PR #61 merge됨): "docs/tasks/codex-mes-equipment-api.md 작업 memo대로 작업하고 PR을 열어 줘". Claude에게 "Codex에 넘겨 줘"라고 해도 된다
- [ ] PR #62(study 문서): Codex 지적 없음, CI 통과 → merge
- [ ] `docs/study/dashboard-web.md` 읽어 보기: dashboard가 mes-api를 nginx proxy로 부르는 이유(CORS가 필요 없음), `VITE_` 환경변수가 build할 때 정해지는 이유를 설명할 수 있으면 된다
- [ ] dashboard 설계 읽어 보기: `docs/spec.md` §7. 설비 card의 상태 표시 우선순위("연결 끊김"이 고장보다 먼저인 이유)와, mes-api가 멈췄을 때와 simulator가 멈췄을 때 화면이 어떻게 다르게 보이는지
- [ ] GitHub에서 원격 branch `feat/mes-api-mqtt` 지우기 (JPA로 바꾸기 전 version, PR 없음, 쓰지 않음)
- [ ] mes-api DB 접근 규칙 읽어 보기: `mes-api/README.md`의 DB 절. 어떤 table을 JPA로, 어떤 조회를 SQL로 하는지와 섞을 때 주의할 점을 설명할 수 있으면 된다
- [ ] 작업지시를 하달해야 차가 투입된다 (PR #57부터 compose `SIM_FREE_RUN=false`): `POST /api/plans` → `POST /api/work-orders` → `/release`, 예시는 `mes-api/README.md` "사용 예". MES 없이 data를 만들려면 `.env`에 `SIM_FREE_RUN=true`
- [ ] PR #60(simulator warm 재시작) merge 뒤 local에서 `docker compose up --build -d` 한 번. 새 volume `simulator-state`가 생기고 처음 한 번은 cold start, 그 뒤 재시작부터 warm 재시작이다. DB 초기화는 필요 없다. `docker compose logs simulator`의 첫 줄이 `warm restart (boot …)`인지 `cold start (boot …)`인지로 구분된다
- [ ] simulator warm 재시작 읽어 보기: `simulator/README.md`의 "재시작과 상태 보존" 절. 왜 tick마다 OPC UA에 쓰기 **전에** 저장하는지(오래된 상태로 복원하면 MES의 차가 끝나지 않음), warm 재시작에서 기동 ID가 그대로인 이유, 종료 전 1초를 기다리는 이유(gateway가 아직 읽지 않은 마지막 tick)를 설명할 수 있으면 된다
- [ ] 일부러 cold start하는 법 (필요할 때): `docker compose stop simulator` → `docker compose run --rm --no-deps simulator python -m simulator.state discard` → `docker compose start simulator`. `docker compose down -v`도 DB와 함께 상태 file을 지운다
- [ ] session 정리 PR(2026-12-14·15·16 세 번째 session까지, #54): Claude가 "merge하셔도 됩니다"라고 하면 merge. merge된 PR page의 **Revert button은 누르지 않는다** (PR #37)
- [ ] PR #50(MES table) merge 뒤 local DB 초기화를 아직 안 했다면: `docker compose down -v` → `docker compose up --build`. 그 뒤 browser에서 `http://localhost:8080/actuator/health`가 `"status":"UP"`인지 본다. 지금까지 쌓인 telemetry·실적 data는 지워진다
- [ ] mes-api Spring Boot version 정하기 (급하지 않음): spec이 "Spring Boot 3"이라 3.x 마지막 version(3.5.16)을 썼다. 최신은 4.x다. 그대로 둘지, 4.x로 올리고 spec을 고칠지
- 참고: Codex의 GitHub PR review(`@codex review`)는 ChatGPT Plus 이상에서만 된다. 구독이 끊기면 Claude PR을 merge할 기준(다른 AI의 review)을 채울 수 없다
- [ ] 차 1대 단위 투입이 어떻게 동작하는지 읽어 보기: `simulator/README.md`의 "투입 순서" 절. 기동 ID(`boot_id`)를 맞춰야 투입하는 이유(재시작 뒤 완성된 차를 다시 만들지 않기 위해)를 설명할 수 있으면 된다. 다음 mes-api가 이 반대편을 만든다
- [ ] MES 설계 읽어 보기: `docs/spec.md` §6 (차 상태 전이, 재시작 때 재공 되돌리기, 비가동, OEE). 다음 구현이 이대로 만들어진다
- [ ] mes-api 상태 계산 읽어 보기: `mes-api/README.md`의 "상태 계산" 절. 투입 보고 없이 실적만 온 차, 취소와 투입이 엇갈린 차, simulator 재시작 때 line 안에 있던 차가 각각 어떻게 처리되는지 설명할 수 있으면 된다
- 참고: OPC UA node는 화면 도구 없이 명령으로 볼 수 있다: `docker compose exec gateway uals -u opc.tcp://simulator:4840/msdf/ -n "ns=2;s=Plant1" -d 3`, 값 하나는 `uaread … -n "ns=2;s=ASSY-02.VibrationMmS"` (UaExpert는 login 문제로 생략, Node-RED는 확장 track)
- [ ] PR #33 본문의 "spec에 적지 않은 세부" 5가지가 생각과 맞는지 (asyncua 2.1.0, Null 쓰기 검사 끄기, 영역 NodeId, 깨진 dispatch는 기억 안 함, seq 0은 안 보냄)
- [ ] module 설명서 읽어 보기: `simulator/README.md` → `gateway/README.md` → `ingest/README.md` → `db/README.md`
- [ ] `docs/study/opcua-gateway.md` 읽어 보기. 이해 안 되는 곳은 물어보기
- [ ] 진동 기준 원문 확인 (D-24): KS B ISO 20816-3(또는 10816-3)의 Group 2(15~300 kW) 강성·유연 기초 경계값 표. 2차 출처끼리 숫자가 다르다. 3주차 PHM 설계 전까지

## 공부 자료
- `docs/study/docker-test.md` — Docker 작동 test 과정과 개념
- `docs/study/opcua-gateway.md` — OPC UA 연결과 gateway 설계를 쉽게 풀어 쓴 것
- `docs/ai-log.md` — AI가 틀렸던 점과 어떻게 잡았는지 (면접 근거)
- `docs/decisions.md` — 왜 이렇게 만들었는지
