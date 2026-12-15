# token 사용 기록과 최적화 playbook

AI(Claude Code, Codex)를 쓰면서 token을 어디에 쓰는지 측정하고, 같은 낭비를 반복하지 않도록 규칙으로 만드는 문서.

## 1. 기록표

session이 끝나면 `python scripts/token_report.py --last` 결과에 "작업"과 "교훈"을 붙여 한 줄 추가한다.

| 날짜 | session | 작업 | 요청 | 도구 | cache 읽기 | 출력 | 평균 context | 최대 context | API 환산 | 교훈 |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-08 | ff232ef6 | 기획·조사·1주차 구현·문서 | 74 | 154 | 12,047.9k | 93.4k | 166.4k | 293.6k | $6.40 | upload PDF와 조사 결과가 처음부터 깔려 최소 context가 약 8만. 기획과 구현을 한 session에서 해서 평균이 커짐 |
| 2026-12-08 | 25073ce2 | ingest review 4차·협업 규칙·hook·문서 PR, 이어서 Codex 위임·infographic·규칙 PR (#1~#17, 같은 session 누적) | 458 | 697 | 85,183.3k | 395.0k | 189.0k | 361.9k | $33.26 | 한 session을 너무 길게 이어가 평균 context가 14.6만→18.9만으로 커짐. session 정리 뒤에는 `/clear`로 새로 시작해야 함 (정리 후에도 같은 session에서 계속 작업함) |
| 2026-12-08 | 78b60a30 | LLM wiki 검토·조사(web 검색)·session 기록 | 13 | 11 | 702.9k | 11.6k | 56.8k | 67.7k | $0.66 | 검토만 하는 짧은 session을 따로 열어 평균 context가 작음. 조사 결과는 session 기록에 남겨 다음 session이 다시 검색하지 않게 함 |
| 2026-12-08 | ad329084 | 설계 점검(Codex 위임)·개념 설명·UNS·line 흐름·작업지시 하달 설계 (#19, #20) | 50 | 90 | 5,061.5k | 60.8k | 103.6k | 157.6k | $3.17 | `/clear` 후 새 session으로 시작해 평균 context가 앞 session(18.9만)의 절반 수준. Codex 점검은 background 위임이라 본 session context를 거의 쓰지 않음 |
| 2026-12-08 | d2b6f5f8 | module별 사람용 설명서(simulator·ingest·db README)와 갱신 규칙 (#22), session 정리 | 23 | 62 | 1,650.9k | 19.7k | 74.5k | 91.4k | $1.22 | 문서 작성 전에 대상 module code(simulator 4개, ingest 7개, schema)만 읽음. session 정리 요청 전 기준 수치 |
| 2026-12-08 | b36c0e62 | 방법론 평가·SDD/DDD/TDD/BDD 설명·process 조정(#24)·판정 표기 변경, session 정리 | 38 | 37 | 3,406.6k | 40.2k | 92.9k | 119.3k | $2.46 | 평가에 필요한 file만 골라 읽고(roadmap·ai-log·decisions 제목·git 통계) 저장소 전체 탐색은 안 함. 설명형 질문이 많아 도구 호출보다 출력 비중이 큼. session 정리 요청 전 기준 수치 |
| 2026-12-08 | 6a35e5e0 | README·overview 중복 판단, md 문서 중복 분석, overview 통합·진행 상황 관리 규칙·spool 정정(#26), session 정리 | 37 | 67 | 3,341.8k | 33.3k | 92.8k | 128.9k | $2.06 | 전체 md 분석에서 지난 기록(sessions·tasks·reviews·ai-log)을 빼고 살아 있는 문서 11개는 제목·필요한 절만 읽음. session 정리 요청 전 기준 수치 |
| 2026-12-08 | 59482341 | briefing·CI(#28)·branch protection 안내·UNS 구현(#29)·Docker 확인·D-19(#30), session 정리 | 105 | 125 | 14,764.0k | 95.5k | 142.4k | 218.7k | $6.35 | 구현·Docker 확인·review 대기를 한 session에서 해 평균 context가 14.2만으로 커짐. OPC UA 설계는 이 session에서 하지 않고 정리 후 새 session에서 하기로 함. session 정리 요청 전 기준 수치 |
| 2026-12-08 | 9f5a9871 | OPC UA·gateway 설계(#31), 설계 설명, Codex 지적 반영, 사람 결정 3가지·공부 문서, session 정리 | 24 | 41 | 2,669.1k | 53.6k | 115.8k | 145.4k | $2.48 | 시작 시 spec·decisions·roadmap·simulator code 일부만 읽음. 설계 문서만 바꿔 도구 호출이 적음. session 정리 요청 전 기준 수치 |
| 2026-12-09 | c7d62cf6 | OPC UA·gateway 구현(#33), Codex review 감시 규칙·skill(#34), AGENTS.md 절차를 skill 3개로 분리(#35), session 정리(#36), revert PR 정리·local gateway 확인·OPC UA 도구 안내, 추가 정리 | 160 | 285 | 32,962.3k | 164.6k | 207.8k | 322.3k | $12.11 | 구현·Docker 확인·review 왕복을 한 session에서 해 평균 context가 커짐. review 감시는 background shell이라 기다리는 동안 token을 쓰지 않음. 낭비는 감시 판정 bug로 헛깨어난 것과 PR #34 review 3회 왕복 → 올리기 전 자체 점검 추가 |
| 2026-12-09 | 37f4e86a | briefing, 통합 시연 DB 확인(고장·alarm·복구), roadmap 1주차 완료(#39), session 정리 | 23 | 31 | 1,381.0k | 9.8k | 62.1k | 72.7k | $0.85 | 확인을 DB 조회 몇 번으로 끝내 작은 session으로 마침. 2주차 설계는 새 session에서 시작. session 정리 요청 전 기준 수치 |
| 2026-12-10 | 542c0f59 | 2주차 설계 점검 위임·정리(#41·#42), 결정 D-21~D-24(#43), MES 설계(#44), warm 재시작 일정(#45), session 정리 | 87 | 124 | 11,746.4k | 102.3k | 138.2k | 218.3k | $6.59 | 설계 문서 PR 5개와 Codex review 왕복(#44에서 지적 4번)으로 context가 커져 중간에 대화 요약이 한 번 일어남. review 감시는 background. 낭비는 #44 지적 6건 중 재시작·늦은 event 같은 장애 경우를 처음에 덜 따진 것 → 설계 PR도 올리기 전 장애 표로 자체 점검. session 정리 요청 전 기준 수치 |
| 2026-12-11 | d6235f39 | 차 1대 단위 투입 simulator·gateway 구현(#47), 사람이 읽는 글 기준(#48), 도메인 질문 답변, session 정리 | 85 | 143 | 12,869.4k | 76.1k | 155.6k | 220.4k | $6.93 | 구현 PR 1개에 Docker 확인까지 한 session에서 끝냄. #47은 Codex 지적 없이 한 번에 통과(올리기 전 자체 점검 효과). 낭비: 보고를 짧게 써서 사람이 이해하지 못해 다시 설명함 → 사람이 읽는 글 기준을 AGENTS.md에 넣음(#48). session 정리 요청 전 기준 수치 |
| 2026-12-12 | ebd44cce | mes-api PR 나누기 안, Codex 구독(Free·Plus) 조사, mes-api PR 1 구현(#50), session 정리 | 53 | 80 | 5,529.4k | 63.4k | 106.5k | 150.8k | $3.31 | 구현 PR 1개(Docker 확인 포함)가 Codex 지적 없이 한 번에 통과. 올리기 전 자체 점검에서 schema 원칙과 FK가 어긋난 곳을 미리 고침. 낭비: Docker Desktop이 꺼져 있어 wrapper 생성이 한 번 실패 → Docker가 필요한 작업 전에 `docker info`로 먼저 확인. session 정리 요청 전 기준 수치 |
| 2026-12-14 | c1894155 | mes-api PR 2 상태 계산 구현(#52), D-27 설계 PR 분리(#53), Codex 발견 기록 방식 질문 답변, session 정리 | 43 | 70 | 5,304.9k | 67.2k | 126.5k | 162.8k | $3.49 | Docker 없이 도는 순수 계산 PR이라 test가 빨랐다. 낭비: spec 빈칸을 구현 PR 안에서 정했다가 Codex 지적으로 설계 PR을 따로 열고 branch를 다시 맞춤(rebase 뒤 force push가 막혀 merge 방식으로 다시 함) → spec 빈칸을 찾으면 구현 전에 설계 PR을 먼저 연다. session 정리 요청 전 기준 수치 |
| 2026-12-14 | c209cd4c | mes-api PR 3 MQTT 처리·API 구현(#57), 설계 PR 2개(#55 D-28, #56 D-29), JPA·JdbcClient 질문 답변, session 정리 | 119 | 180 | 24,400.5k | 213.1k | 208.3k | 360.4k | $12.23 | 낭비: `JdbcClient`로 구현과 Docker 확인까지 끝낸 뒤 DB 접근 방식이 JPA로 바뀌어 구현과 Docker 확인을 다시 함 → library 선택처럼 되돌리기 비싼 결정은 설계 PR에서 사람이 고를 수 있게 대안별 장단(나중 화면 포함)을 먼저 펼친다. Docker의 DB 중지 시간을 짧게 잡아 한 번 더 돌림. session 정리 요청 전 기준 수치 |
| 2026-12-15 | f5a8396c | simulator warm 재시작 설계 PR(#58 D-30), PR 본문 그림 규칙(#59), 상태 file·기동 ID·transaction 질문 답변, session 정리 | 51 | 79 | 6,887.3k | 55.8k | 138.1k | 178.0k | $3.74 | 저장 시점처럼 결과를 좌우하는 선택은 설계 문서를 쓰기 전에 사람에게 한 번 물어 되돌림이 없었다. 낭비: Codex 지적 1건(작업 시간 저장 누락)으로 review를 한 번 더 돌림 → 저장 항목은 class field 목록과 대조한다. 기록 날짜는 session 시작일(12-15) 기준. session 정리 요청 전 기준 수치 |
| 2026-12-16 | 04c47248 | simulator warm 재시작 구현(#60, Docker 확인 7가지, Codex 지적 1건·CI 실패 조치), session 정리 | 67 | 112 | 8,848.8k | 74.1k | 134.6k | 195.4k | $4.61 | 설계가 끝난 상태라 구현·Docker 확인을 한 session에서 끝냄. Docker 확인에서 설계가 놓친 telemetry 손실을 찾아 같은 PR에서 고침. 낭비: test를 module folder 안에서만 돌려 CI에서 test file 이름 충돌로 한 번 실패, Git Bash 경로 변환으로 API 호출 한 번 실패 → test는 root에서, container 경로 인자는 `MSYS_NO_PATHCONV=1`. session 정리 요청 전 기준 수치 |
| 2026-12-16 | 2154440f | 수직 slice 설계 PR(#61 D-31)과 Codex 작업 memo, Vite·Vitest·nginx·CORS 설명과 study 문서(#62), session 정리 | 35 | 60 | 3,467.6k | 36.6k | 102.2k | 130.8k | $2.29 | 설계 문서 PR이 Codex 지적 없이 한 번에 통과(올리기 전 장애 표·경계값 자체 점검). 구현은 merge 뒤로 미뤄 되돌림이 없었다. 낭비: "wiki"가 어느 folder인지 몰라 찾아봄 → `docs/study/`로 기억(memory). session 정리 요청 전 기준 수치 |

- API 환산 금액은 구독 요금과 별개로 **session끼리 비교하는 지표**다.
- Codex session은 `/status`로 본 숫자를 같은 표에 적는다(도구 열에 "Codex").

## 2. token이 쓰이는 구조 (요약)

- AI는 요청할 때마다 **대화 전체를 처음부터 다시 보낸다.** 사용자가 질문할 때만이 아니라 AI가 file을 읽거나 명령을 실행할 때마다 요청이 하나씩 생긴다.
- cache 읽기: 직전 요청 때 보낸 앞부분 전체(system 설정, 규칙 file, 첨부 자료, 지난 대화). 원래 가격의 약 0.1배지만 요청 수 × 대화 길이만큼 쌓인다.
- cache 쓰기: 직전 요청 이후 새로 붙은 부분(AI 답변, 도구 결과, 새 질문). 원래 가격보다 비싸다(5분 보관 1.25배, 1시간 보관 2배).
- 따라서 비용 ≈ **요청 수 × 평균 context**. 둘 중 하나를 줄이면 된다.

## 3. 볼 지표 4개

| 지표 | 계산 | 낮추는 방법 |
|---|---|---|
| 평균 context | report의 "평균 context" | session을 작업 단위로 나누기, 큰 자료는 요약본만 |
| commit당 요청 수 | 요청 ÷ session commit 수 | 요청을 구체적으로, 할 일을 묶어서 |
| cache 읽기 ÷ 출력 | report 두 열의 비 | 긴 대화를 끊기 (이 비가 크면 "읽기만 많이 하고 만든 건 적다") |
| session당 API 환산 | report 마지막 열 | 위 세 가지의 결과 |

## 4. 상황별 playbook

| 상황 | 행동 | 근거 |
|---|---|---|
| 작업 주제가 바뀜 | session 요약을 남기고 `/clear` | 이전 대화가 매 요청마다 다시 읽힘 |
| 큰 자료(PDF·긴 문서)를 줘야 함 | 한 번 요약해 `docs/`에 저장 → 새 session은 요약만 참조 | 첨부는 session이 끝날 때까지 매 요청에 포함됨 |
| 긴 작업을 이어가야 함 | milestone 직후 `/compact` (구현 도중엔 피함) | 요약으로 context 축소, 도중에 하면 맥락 손실 |
| 무엇이 context를 차지하는지 모름 | `/context`로 확인 | 측정 후 줄이기 |
| 넓은 조사·탐색 | 범위·file을 좁혀서 요청, 결과는 문서로 | 탐색 결과가 대화에 계속 남음 |
| 명령 출력이 김 | `-q`, `--tb=short`, `\| head -c 4000` | 출력 전체가 context에 쌓임 |
| 도구 호출이 잦음 | 할 일을 한 요청에 묶어 설명 | 도구 호출 1회 = 전체 context 재전송 1회 |
| 단순 작업(문서 수정·format·이름 바꾸기) | `/model`로 가벼운 model, 노력 수준 낮춤 | 같은 context라도 단가가 낮음 |
| 규칙 file이 길어짐 | AGENTS.md는 짧게, 상세는 link | 매 요청마다 포함됨 |

## 5. 개선 loop

1. session 종료 → `python scripts/token_report.py --last` → 기록표에 한 줄 + 교훈 한 줄
2. 지난 기록과 비교 → 지표가 나빠졌으면 원인을 교훈에 적기
3. **같은 낭비가 두 번 나오면** playbook에 행을 추가하거나 `AGENTS.md` token 절약 규칙으로 올리기
4. 매주 일요일: 지표 4개의 추세를 보고 이번 주에 바꿀 습관 하나 정하기

## 참고
- Claude Code: `/cost`, `/usage`(현재 session), `/context`(차지 항목)
- `ccusage`(community 도구, `npx ccusage`): 같은 local 기록을 일별·model별로 집계
- team 단위 monitoring: Claude Code OpenTelemetry (`CLAUDE_CODE_ENABLE_TELEMETRY=1`)
