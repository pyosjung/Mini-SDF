# AI 협업 로그

AI(Claude Code, Codex)와 함께 작업하며 생긴 판단과 수정 기록. 면접에서 "AI를 어떻게 검증하며 썼는가"의 근거.

| 날짜 | 도구 | 작업 | AI 결과의 문제 / 내 판단 | 조치 |
|---|---|---|---|---|
| 2026-12-08 | Claude Code | 시뮬레이터 진동 모델 | 처음 모델은 `기준진동 × (1+4d²)`라서 기준 진동이 낮은 설비(ASSY-03, 1.4 mm/s)는 고장 직전에도 경고선 7.1을 넘지 않음 | 고장 직전 값(13 mm/s)을 향해 올라가는 식으로 변경, 모든 설비가 경고·위험 Rule을 넘는지 확인하는 테스트 추가 |
| 2026-12-08 | Claude Code | ingest 저장 로직 (1주차 코드) | DB 저장 실패 시 묶음을 그냥 버렸고, DB가 끊기면 재연결될 때까지 루프가 멈춰 그동안 데이터가 메모리에만 쌓임. MQTT 단점을 사용자가 질문하다 드러남 | spool 파일 보관, 루프마다 한 번만 재연결, 잘못된 묶음은 .failed로 격리. 단위 테스트로 확인 (D-7) |
| 2026-12-08 | Claude Code | 진동 알람 기준 7.1/11.2 | AI가 고른 값이 ISO 10816의 서로 다른 기계 등급 값을 섞었을 가능성. 근거를 설명하다 드러남, 표준 원문은 미확인 | D-3 '검토 중'으로 기록, 해당 작업 때 사람이 표준 확인 후 재검토 |
| 2026-12-08 | Claude Code | MQTT 선택 이유 설명 | "가볍다"를 우리 규모의 성능 이점처럼 설명. 사용자가 의미를 질문 | 설비 8대에서는 성능 차이가 크지 않고 현장 구조를 따른 선택이라고 정정, D-1에 반영 |
| 2026-12-08 | Claude Code | 작업 흐름 | 로드맵 변경을 PR 없이 main에 직접 커밋함 (push 전) | 로컬 main을 origin/main으로 되돌리고 커밋은 기능 브랜치 PR로 보냄. AGENTS.md에 main 직접 커밋 금지 추가 |
| 2026-12-08 | Claude Code | ingest DB 저장 (Codex 리뷰로 발견, [PR #1](https://github.com/pyosjung/Mini-SDF/pull/1) 1차 P1) | 실제 DB에 쓰는 `write_batch`(임시 테이블 + `ON CONFLICT`)에 테스트가 없음. 가짜 DB 테스트만으로는 중복 방지·롤백을 확인할 수 없음 | 실제 TimescaleDB로 재전송 중복 없음·연속 배치·FK 위반 시 전체 롤백을 확인하는 `test_db.py` 추가. 같은 트랜잭션에서 다시 부르면 임시 테이블이 남는 문제도 함께 수정 (2efdcd6) |
| 2026-12-08 | Claude Code | ingest spool 용량 (Codex 리뷰로 발견, PR #1 1차 P2) | 격리한 `.failed` 파일이 용량 제한에서 빠져 계속 쌓일 수 있고, 디스크가 가득 차 spool 쓰기가 실패하면 ingest가 죽음 | `.failed`도 제한에 포함해 먼저 삭제, spool 쓰기 실패는 `lost_rows`로 기록하고 계속 동작. 단위 테스트 추가 (2efdcd6) |
| 2026-12-08 | Claude Code | ingest 기동 (Codex 리뷰로 발견, PR #1 2차 P2) | 기동 시 DB가 꺼져 있으면 `connect_db`가 무한 대기해 데이터가 메모리 큐에만 쌓임. 그 사이 재시작하면 전부 유실 (D-7 위반) | 기동 때도 한 번만 연결을 시도하고 실패하면 spool에 보관하며 재연결. spec.md에 동작 명시 (e67ea01) |
| 2026-12-08 | Claude Code | ingest spool 재전송 (Codex 리뷰로 발견, PR #1 2차 P2) | 묶음마다 `spool.oldest()`로 폴더 전체를 다시 읽어, 파일 3만 개에서 50묶음 처리에 18.7초(Codex 재현). 1초 주기 루프가 멈춤 | 호출당 목록을 한 번만 읽고 앞에서부터 처리. 목록 1회·순서 유지 테스트 추가 (e67ea01) |
| 2026-12-08 | Claude Code | ingest DB 재연결 (Codex 리뷰로 발견, PR #1 3차 P1) | 기동 시 DB 미연결·연결 단절·복구를 판단하는 코드가 main 루프 안에 MQTT·DB 코드와 섞여 있어 테스트가 없음 (I/O 분리 규칙 위반) | 재연결·전달·끊긴 연결 버리기를 `delivery.flush()`로 분리하고, 가짜 연결로 세 경우를 테스트 (e37a4c1) |
| 2026-12-08 | Claude Code | 세션 시작 PR 상태 hook (Codex 리뷰로 발견, [PR #3](https://github.com/pyosjung/Mini-SDF/pull/3) P2) | `gh api --paginate`는 페이지마다 JSON 배열을 이어서 출력하는데 하나의 JSON으로 읽어, 댓글이 여러 페이지가 되면 파싱 오류로 PR 상태가 전부 사라짐 (예외를 조용히 삼키는 구조라 드러나지 않음) | 페이지별로 읽어 합치는 `parse_pages()`와 여러 페이지 응답 테스트 추가 (ba870bd) |
| 2026-12-08 | Claude Code | 프로젝트 설명서 `docs/overview.md` (Codex 그림 작업 중 발견, [PR #6](https://github.com/pyosjung/Mini-SDF/pull/6)) | LWT를 "설비가 끊기면"처럼 설비 단위로 설명함(실제는 MQTT 클라이언트 단위). 고장까지 "약 3분"이 기본 `SIM_SPEED=10` 기준이라는 조건을 빠뜨림 | 6절 LWT 행을 프로그램(simulator·ingest) 단위로 고치고 설비 고장은 `DOWN` 상태로 알린다고 구분, 5절에 `SIM_SPEED=10` 조건 추가 (7437581) |
| 2026-12-08 | Claude Code | 플러그인 설치 안내 | VS Code 확장 채팅창에서 `/plugin` 명령을 입력하라고 안내했으나 이 환경에서는 지원되지 않음 (사용자가 실행해 보고 발견) | 터미널의 `claude plugin marketplace add`·`claude plugin install` 명령으로 다시 안내 |
| 2026-12-08 | Codex | 그림 작업 커밋 (Claude가 push 전 발견, PR #6) | 실행 환경 제한으로 임시 복사본에 커밋하면서 저장소 git 설정이 빠져 작성자가 개인 이메일로 들어감. 공개 저장소라 push하면 노출됨 | push 전에 작성자만 noreply 주소로 바꿈(`--amend --reset-author`), 내용은 그대로. 위임 절차에 확인 단계로 추가 제안 |
| 2026-12-08 | Claude Code | 세션 시작 브리핑 hook (세션 요약을 쓰다 직접 실행해 보고 발견) | 요약 본문에 '다음 할 일'이라는 말이 먼저 나오면 그 줄을 제목으로 잡아 다음 할 일이 비어 나옴. 같은 날짜 세션 파일은 이름순이라 한글 주제에 따라 최신 파일이 뒤로 밀릴 수 있음 | 제목 줄만 인정하도록 고치고 회귀 테스트 추가 (aa494bb). 파일 이름순 문제는 이번 세션 파일 이름으로 피했고, 같은 날 세션이 늘면 번호 붙이기 검토 |
| 2026-12-08 | Claude Code | PR 리뷰 요청 (사용자가 PR #9에 리뷰가 없다고 질문해 발견) | PR을 열면 Codex가 자동 리뷰한다고 보고 확인하지 않음. 실제로는 #2부터 자동 리뷰가 실행되지 않았고, #7·#8은 Codex 리뷰 없이 머지됨 | #7·#8에 머지 후 `@codex review` 요청, #9·#10에 요청. AGENTS.md에 "PR을 열면 바로 `@codex review`를 단다, 최신 커밋 리뷰 전에는 머지 가능이라고 하지 않는다" 규칙 추가 |
| 2026-12-08 | Claude Code | Codex 위임 진행 확인 ([PR #13](https://github.com/pyosjung/Mini-SDF/pull/13), 사용자가 오래 걸리는 이유를 물어 발견) | `/codex:status`로 진행을 여러 번 확인했는데, 두 번째 확인과 같은 시각(22:02:15)에 Codex 작업이 `turn_aborted`로 중단됨. 플러그인 기록은 계속 '실행 중'이라 약 20분 동안 멈춘 줄 몰랐음 (인과는 시각 일치로 추정) | Codex 대화 기록으로 원인 확인 → 남은 단계만 `--fresh`로 다시 맡겨 완료. AGENTS.md Codex 위임 절에 "진행 확인은 커밋·로그로" 주의 추가 |
| 2026-12-08 | Claude Code | Codex 작업 취소·재개 (PR #13) | Git Bash에서 취소 명령이 `taskkill /PID`의 `/PID`를 경로로 바꿔 실패. 끊긴 작업이 '실행 중'으로 남아 `--resume`도 실패 | PowerShell로 확인·정리, 새 작업으로 재위임. AGENTS.md에 주의 추가 |
| 2026-12-08 | Codex | SVG 렌더링 확인 (PR #13, 사용자 화면에 오류 창이 떠 발견) | 그림 확인용으로 화면 없이 띄운 Edge가 비정상 종료돼 "msedge.exe 응용 프로그램 오류" 창이 사용자 화면에 뜸 | 창을 닫은 뒤 Codex가 계속 진행해 커밋 완료. AGENTS.md에 대처 방법 추가 |
| 2026-12-08 | Codex | 그림 4 SVG (Codex 리뷰로 발견, [PR #13](https://github.com/pyosjung/Mini-SDF/pull/13) P2) | 하단 설명 두 줄을 같은 높이에 두고 긴 설명을 오른쪽 정렬해, 글꼴이 넓어지면 앞 문구를 덮음. Claude 리뷰는 수정 전 렌더링 이미지와 이 PC의 Pretendard 글꼴로 봐서 놓침 | 설명을 다음 줄로 내리고 카드 높이를 늘림 (c011859, Codex). Claude가 수정본을 다시 렌더링해 확인 |
| 2026-12-08 | Claude Code | 저장소 이메일 비공개 (머지 커밋을 확인하다 발견) | 저장소를 다시 만들 때 커밋 이메일만 noreply로 맞추고, GitHub 웹에서 머지하면 계정 기본 이메일이 머지 커밋에 들어간다는 점을 안내하지 않음. 공개 main의 머지 커밋 6개(PR #1~#5, #7)에 개인 이메일이 노출됨 | 사람이 GitHub "Keep my email addresses private"를 켬(이후 머지는 noreply 확인). 기존 기록은 사람 결정으로 다시 쓰지 않음 |
| 2026-12-08 | Claude Code | 세션 시작 브리핑 hook (세션 정리 중 실행해 보고 발견) | 같은 날 세션 요약을 파일 이름순으로 골라, 한글 주제(`협업…`)가 나중 파일(`llm-…`)보다 뒤로 정렬돼 오래된 요약의 다음 할 일을 보여 줌. 앞서 "같은 날 세션이 늘면 검토"로 미뤄 둔 위험이 실제로 생김 | 날짜 다음에 git에 추가된 시각으로 고르도록 수정, 커밋 전 파일은 가장 최신으로 봄. 테스트 2개 추가 (이 세션 기록 PR) |
| 2026-12-08 | Claude Code | 시뮬레이터 설계(1주차) (Codex 설계 점검으로 발견, [PR #19](https://github.com/pyosjung/Mini-SDF/pull/19) #3) | 설비 8대가 서로 독립적으로 생산 수를 올려, 앞 공정이 고장 나도 뒤 공정과 완성 대수가 계속 늘어남. MES 작업지시별 실적의 원천도 없었음 | 사람이 "반드시 해결"로 판단 → 라인 흐름(D-13)·작업지시 하달(D-14) 설계 ([PR #20](https://github.com/pyosjung/Mini-SDF/pull/20)), 구현 예정 |
| 2026-12-08 | Claude Code | 설계 문서 일관성 (Codex 설계 점검으로 발견, [PR #19](https://github.com/pyosjung/Mini-SDF/pull/19) #7) | spec §3은 spool 용량 초과 시 "가장 오래된 파일부터" 버린다고 했지만 구현은 `.failed`를 먼저 지우고 방금 묶음은 남김. D-9는 Docker 확인을 마쳤는데 '예정'으로 남음. overview의 "최대 1초 유실"이 ingest 중단 중 QoS 0 유실을 빠뜨림 | 정정 PR 예정 (다음 할 일) |
| 2026-12-08 | Claude Code | 작업지시 하달 설계 (Codex 리뷰로 발견, [PR #20](https://github.com/pyosjung/Mini-SDF/pull/20) P2) | 재시작 직후 오래된 retained dispatch를 먼저 받으면 그 작업지시가 "이미 아는 것"이 되어 MES가 다시 보낸 최신 `remaining`을 무시. D-14에 적은 완화책이 작동하지 않음 | 기동 후 `SIM_DISPATCH_GRACE_S` 동안 투입을 미루고 마지막 dispatch 사용 (2d8d2f1) |
| 2026-12-08 | Claude Code | 실적 방식 설명 (대화 중 사람 질문으로 코드 확인하다 발견) | 실적 방식 A를 "검사 공정 카운트"로 설명했으나 시뮬레이터에 검사 공정이 없음. 코드를 읽기 전에 일반론으로 설명함 | 시뮬레이터 코드를 읽고 "마지막 설비 ASSY-03"으로 정정 |
| 2026-12-08 | Claude Code | 모듈 설명서 고장 시간표 ([PR #22](https://github.com/pyosjung/Mini-SDF/pull/22), 작성 중 자체 계산으로 발견) | 온도 70℃ 도달을 식만 보고 "약 2.5분"으로 어림함. 온도는 가상 120초 늦게 따라가서 실제는 약 2.7분 | `equipment.py` 식을 노이즈 없이 돌려 확인 후 정정(커밋 전). Codex 리뷰 지적 없음 |
| 2026-12-08 | Claude Code | 모듈 설명서 작업 마무리 답변 (사람이 지적) | 도구 작업 뒤 마무리 답변을 영어로 씀. 사람이 "대답을 한글로" 요청 | 한국어로 다시 답함. 항상 한국어로 답하도록 Claude 메모리에 기록 |
| 2026-12-08 | Claude Code | 방법론 평가 추천 (수직 슬라이스, 자체 재검토로 발견) | 2주차 초 수직 슬라이스에 "brain 질의 1개"까지 넣자고 했으나, brain은 LLM 제공자·키·가드레일 결정이 아직 없어 그 결정을 앞당기게 됨 | 다음 답변에서 정정, brain 얇은 질의는 3주차 끝으로 roadmap 반영 ([PR #24](https://github.com/pyosjung/Mini-SDF/pull/24), a4b4ad8) |
| 2026-12-08 | Claude Code | 테스트 방법론 추천 (사람 판단) | 순수 로직 TDD 선택 적용과 Given-When-Then 테스트 이름을 추천함. 사람이 "TDD는 국소적 결정 누적·토큰 증가" 문제를 들어 TDD·BDD를 쓰지 않기로 결정. "토큰 3~8배" 수치는 출처를 확인 못 해 근거에서 뺌 | D-18에 미채택과 이유 기록, 대신 경계값·spec 기준 테스트 의무와 리뷰 기준으로 보완 (PR #24, a4b4ad8) |
| 2026-12-08 | Claude Code | roadmap 일정표 열 추가 (PR #24, 커밋 전 자체 확인으로 발견) | 일정표를 5열로 바꾸면 세션 브리핑 `roadmap_pending`이 3열 행만 읽어 '남은 일정'이 비게 됨 | 3열 이상을 읽고 계획일을 붙이도록 수정, 5열 단위 테스트 추가 (a4b4ad8). 테스트 추가 중 heredoc 안 `\n`이 실제 줄바꿈으로 들어가 문법 오류 → pytest로 잡고 수정 |
| 2026-12-08 | Claude Code | 작업 판정 표기 (사람 질문으로 드러남) | 문서 PR 대부분이 `[단순]`인데 실제로는 모두 Claude가 작성해 표시(담당)와 실제가 어긋났고, D-17 이후 `[복잡]`만으로는 설계 PR 필요 여부가 안 보임 | 사람 결정으로 `[고위험 번호]`/`[저위험]` 표기로 변경 (ebd6f47) |
| 2026-12-08 | Claude Code | 문서 중복 (사람 질문 "README와 overview가 같은 기능 아닌가"로 드러남, PR #26) | 진행 상태가 README·overview·roadmap·spec 4곳에 따로 적혀 값이 서로 다름. PR #24에서 CI를 1주차로 당기며 overview 타임라인·human-guide의 Workflows 권한 시점(4주차)을 고치지 않음. README에 decisions.md를 "사람이 직접 작성"으로 잘못 적음 | overview를 README로 합쳐 삭제, 진행 상황을 문서별 담당 단위로만 적는 규칙을 AGENTS.md에 추가, 어긋난 곳 정정 (e71a8a1) |
| 2026-12-08 | Claude Code | spec §3 spool 한도 (Codex 설계 점검 #7로 발견, PR #26) | spec은 "가장 오래된 파일부터 버린다"인데 코드는 `.failed`를 먼저 지우고 방금 저장한 묶음은 남김. D-7·D-9 확인 방법이 Docker 확인 뒤에도 '(예정)' | spec·ingest README를 코드에 맞추고 D-7·D-9에 PR #1 작동 테스트 단계 기록 (e71a8a1) |
| 2026-12-08 | Claude Code | spec 유실 한계 문구 (PR #26, 커밋 전 코드 확인으로 발견) | "ingest가 꺼진 동안 QoS 0이라 못 받는다"로 썼으나 `unit`·connection은 QoS 1이어도 persistent session이 없어 못 받음 → 원인을 잘못 적을 뻔함 | 코드의 publish·subscribe QoS를 grep으로 확인하고 "persistent session 없음"으로 수정 (e71a8a1) |

| 2026-12-08 | Claude Code | UNS 구현 (PR #29, spec 경계값 테스트로 발견) | 1초 스텝으로 열화도·작업 진행률을 더하면 부동소수 합이 1.0에 못 미쳐, 고장 후 정확히 1800초에 DOWN이 되지 않고 10초 사이클이 10번째 스텝에 끝나지 않음 | 판정에 허용오차 1e-9를 두고 경계 테스트 2개 추가 (cb5f9b2) |
| 2026-12-08 | Claude Code | UNS 구현 (PR #29, 커밋 전 자체 확인으로 발견) | CLI `dispatch`가 retained 값을 MQTT 콜백 안에서 파싱하도록 짬. 파싱이 실패하면 콜백 스레드가 죽고 2초 대기 후 빈 목록으로 보여, 기존 작업지시를 지운 목록을 발행할 수 있었음 | 받은 바이트만 저장하고 밖에서 파싱. 잘못된 retained면 추가를 거절하도록 수정, 테스트 추가 (cb5f9b2) |
| 2026-12-08 | Claude Code | UNS 구현 (PR #29, 커밋 전 자체 확인으로 발견) | ingest 알람 토픽의 영역을 `area_of[설비]`로 바로 꺼내도록 짬. `process` 필드가 없는 telemetry가 오면 KeyError로 메인 루프가 멈출 수 있었음 | 설비 코드 앞부분으로 대신 정하는 `alarm_process`로 바꾸고 테스트 추가 (cb5f9b2) |
| 2026-12-08 | Claude Code | D-19 Docker 확인 절차 (Codex 리뷰로 발견, [PR #30](https://github.com/pyosjung/Mini-SDF/pull/30)) | 별도 compose 프로젝트(`-p msdf-prtest`)면 사람의 스택과 격리된다고 적었으나, `-p`는 이름만 바꾸고 호스트 포트(1883·9001·5432)는 그대로라 동시에 띄우면 충돌함 | 포트를 열지 않는 `docker-compose.prtest.yml`(`ports: !reset []`)을 추가하고 AGENTS.md·D-19 명령 수정 (8393ea1) |
| 2026-12-08 | Claude Code | PR #29 머지 확인 (자체 확인으로 발견) | 사람이 "머지했다"고 했으나 PR은 OPEN이었음 (머지 확인 단계 미완료로 보임) | `gh pr view`로 상태를 확인하고 사람에게 다시 머지를 요청. 머지 보고를 받으면 상태를 확인한다 |

## 작성 요령
- 프롬프트 원문보다 **무엇을 요청했고, 어디가 틀렸고, 어떻게 확인했는지**를 쓴다.
- "테스트로 잡았다", "명세와 비교해서 잡았다", "직접 실행해 보고 잡았다"처럼 검증 방법을 남긴다.
