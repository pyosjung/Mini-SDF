# 설계 결정 기록 (ADR)

AI가 대화를 바탕으로 쓰고 사람이 검토한다. 결정은 사람이 내린 것만 '확정'이고,
근거가 아직 확인되지 않았으면 '검토 중'이다. AI의 제안은 '검토한 대안'에 구분해 적는다.

## 형식

### D-번호 제목 (날짜) — 상태
- 상황: 왜 결정이 필요했나
- 결정: 무엇을 골랐나
- 검토한 대안: AI 제안 포함, 왜 버렸나
- 감수한 점: 이 결정의 단점
- 확인 방법: 맞는지 어떻게 확인했나 / 할 것인가

## 결정 목록

### D-1 messaging은 MQTT (2026-12-08) — 확정
- 상황: 설비 8대가 1초마다 보내는 계측값을 수집기에 넘길 통로가 필요했다. 3주차에는 PHM·dashboard도 같은 data를 받아야 한다.
- 결정: MQTT 발행/구독. 설비(발행)와 사용처(구독)가 broker만 알고 서로를 모르게 한다.
- 이유
  - 받는 쪽(ingest, phm, dashboard)을 늘려도 보내는 쪽 code를 바꾸지 않는다.
  - 발행 주체가 simulator에서 OPC UA gateway로 바뀌어도 ingest는 topic만 같으면 그대로다.
  - 한쪽을 재시작해도 다른 쪽이 멈추지 않는다.
  - header가 작고 연결을 한 번만 맺어 현장 기기에 맞고, smart factory 설비 data hub의 업계 표준 pattern이다.
    (우리 규모에서 성능 차이가 크게 드러나지는 않는다. 현장 구조를 따르기 위한 선택이다.)
- 검토한 대안
  - Kafka: 보관·재생이 강하지만 현장 기기용이 아니고 운영이 무겁다 → D-8
  - HTTP 직접 전송: 단순하지만 설비가 수집기 주소를 알아야 하고, 여러 곳에 동시에 보내기 어렵다.
- 감수한 점: broker가 단일 장애점이다(→ D-6). 받는 쪽이 처리했는지 보내는 쪽은 모른다. data를 쌓아 두지 않아 재생이 안 된다(→ D-7).
- 확인 방법: `mosquitto_sub -t 'factory/#' -v`로 흐름 확인, ingest를 재시작해도 simulator가 영향 없는지 확인 (Docker 통합 검증 때).

### D-2 DB는 PostgreSQL + TimescaleDB (2026-12-08) — 확정
- 상황: 시계열(sensor 값)과 기준정보·MES data(설비, 작업지시, 실적)를 함께 저장해야 했다.
- 결정: PostgreSQL에 TimescaleDB 확장. 시계열은 hypertable로 둔다.
- 이유: 한 DB에서 SQL JOIN으로 "작업지시가 돌던 시간대의 진동 평균" 같은 질의가 가능하다. 4주차 자연어 질의(brain)는 SQL 하나만 만들면 되고, Spring(JPA)과도 잘 맞는다.
- 검토한 대안
  - InfluxDB: 시계열 전용으로 빠르지만 MES용 DB가 하나 더 필요하고 질의 언어가 다르다.
  - 일반 PostgreSQL: data가 쌓이면 시간 범위 조회가 느려진다.
- 확인 방법: `time_bucket('1 minute', ts)` 분당 집계 질의 확인.

### D-3 진동 alarm 기준 7.1 / 11.2 mm/s (2026-12-08) — 검토 중 (D-24로 대체 예정)
- 2026-12-10: robot에는 ISO 기준을 쓰지 않고 회전 기계 설비를 추가하기로 했다 (D-24). 그 작업(3주차 PHM 설계) 때 이 값을 바꾼다.
- 상황: Rule alarm(WARN/CRITICAL)의 진동 기준이 필요했다.
- 현재 값: WARN > 7.1, CRITICAL > 11.2 (`ingest/ingest/rules.py`), ISO 10816 Zone C/D라고 표기함. AI가 고른 값이다.
- 문제: ISO 10816-1은 기계 등급마다 경계값이 다르다. AI의 기억으로는 Class III가 C 4.5 / D 11.2, Class IV가 C 7.1 / D 18이다.
  그렇다면 현재 값은 서로 다른 등급의 값을 섞은 것일 수 있다. 표준 원문은 확인하지 않았다.
- 할 일: 표준 표를 확인해 가상 설비를 어느 등급으로 볼지 정하고, 값을 바꾸면 spec.md → rules.py → simulator 순으로 고친 뒤 `docs/ai-log.md`에 기록한다.
- 같이 정할 것: 온도 기준 70°C도 근거가 적혀 있지 않다.

### D-4 MES API는 Java 21 + Spring Boot 3 (2026-12-08) — 확정
- 상황: 다른 module은 Python인데 MES만 언어를 달리할지 정해야 했다.
- 결정: Java 21 + Spring Boot 3 (Gradle).
- 이유: 국내 MES·SI 채용 공고에서 가장 많이 요구하는 stack이다. MES는 transaction·상태·권한이 중요한 업무 system이라 Spring 생태계(JPA, Validation, Security)가 맞다.
- 검토한 대안: FastAPI(Python) — 언어가 통일되고 빠르지만 MES 직무 공고와 덜 맞는다.
- 감수한 점: build 도구가 두 개(pip, Gradle)가 되고 container image도 늘어난다.

### D-5 OPC UA + UNS topic을 MVP에 포함 (2026-12-08) — 확정
- 상황: 처음 계획은 simulator가 MQTT로 바로 발행하는 구조였다.
- 결정: 설비(OPC UA server) → gateway(OPC UA client) → MQTT. topic은 ISA-95 계층 UNS(`msdf/plant1/{area}/line1/{equipment}/...`)로 바꾼다.
- 이유: 실제 설비(PLC)는 MQTT보다 OPC UA·Modbus로 통신한다. 설비 연동 공고의 필수 keyword다. PLC는 동시 접속 수가 적으므로 gateway 하나만 설비에 붙고, 나머지는 MQTT로 받는다.
- 검토한 대안
  - 확장 track으로 미루기: MVP는 빨라지지만 설비연동 직무 어필이 약해진다.
  - Modbus TCP: 단순하지만 data model이 없다 → 확장 track
- 확인 방법: UaExpert로 설비 node 탐색, UNS topic으로 data 수신 확인 (1주차 남은 작업).

### D-6 broker는 Mosquitto 유지, 표준 MQTT 기능만 사용 (2026-12-08) — 확정
- 상황: Mosquitto는 cluster를 지원하지 않아 broker가 단일 장애점이다. 처음부터 EMQX·HiveMQ를 쓸지 검토했다.
- 결정: MVP는 Mosquitto 1대로 둔다. 특정 broker 전용 기능은 쓰지 않는다. 이중화는 확장 track(broker cluster)으로 둔다.
- 이유: MQTT는 표준 protocol이라 client(paho) code는 그대로 두고 compose image·설정만 바꾸면 교체된다.
  확장성은 처음부터 큰 제품을 쓰는 것보다 바꾸기 쉬운 구조로 확보한다. 설비 8대에는 cluster broker가 과하다(memory 수 MB vs 수백 MB).
- 검토한 대안: EMQX / HiveMQ 처음부터 도입 — 무겁다. HiveMQ 무료판(CE)은 cluster를 지원하지 않고, EMQX는 version별 license 조건을 확인해야 한다.
- 감수한 점: MVP에서는 broker가 죽으면 수집 전체가 멈춘다.

### D-7 ingest data 보호는 spool file (2026-12-08) — 확정
- 상황: ingest가 DB 저장에 실패하면 묶음을 버렸고(QoS 0), memory buffer만으로는 ingest가 죽을 때 data가 사라진다.
- 결정: 방법 A. DB 저장 실패분을 disk의 JSON Lines spool file로 보관하고, 복구 후 오래된 순서로 다시 저장한다.
  telemetry `(equipment_code, ts)`, alarm `(equipment_code, rule, ts)` 고유 index + `ON CONFLICT DO NOTHING`으로 재저장 중복을 막는다.
- 세부 (구현하며 정한 것): 다시 넣어도 실패하는 잘못된 data 묶음은 `.failed`로 격리해 뒤를 막지 않는다. DB가 끊겨도 loop를 멈추지 않고 spool로 보낸다.
  spool에서 다시 저장한 alarm은 MQTT로 발행하지 않는다.
- 검토한 대안
  - 방법 B: QoS 1 + persistent session + manual ack. 수신 queue까지 보호되지만 simulator·Mosquitto 설정까지 바뀐다 → 확장 track(무손실 수집)
  - memory buffer만: ingest가 죽으면 사라진다.
- 감수한 점: ingest가 죽으면 수신 queue에 있던 최대 1초분은 사라진다. ingest가 꺼져 있는 동안 발행된 message도 persistent session이 없어 받지 못한다. schema가 바뀌어 local DB volume을 한 번 초기화해야 한다.
- 확인 방법: 단위 test(spool·delivery). Docker에서 DB 중지 → ingest 강제 종료 → 재기동 후 빈 시간대가 없는지 확인 — PR #1 작동 test 단계 3~5에서 확인함 (`docs/study/docker-test.md`).

### D-8 Kafka는 MVP에 넣지 않음 (2026-12-08) — 확정
- 상황: 재생이 되는 Kafka를 처음부터 쓰면 D-1의 약점이 없어지지 않나 검토했다.
- 결정: MVP에는 넣지 않는다. 필요해지면 MQTT 뒤에 bridge로 붙인다(전사 data stream).
- 이유: 둘 다 broker 방식이지만 역할이 다르다. 구간별로 OPC UA(설비↔gateway, 현장 통신) → MQTT/UNS(공장 안 hub) → Kafka(공장→본사, 보관·재생·대량 분석)를 맡는 것이 업계 구조다.
  Kafka는 현장 기기가 직접 붙기 어렵고, 계층형 topic wildcard(UNS)에 약하고, 운영이 무겁다. 우리 규모에서는 DB가 기록 역할을 한다.
- 확장: data/AI track의 Kafka streaming

### D-9 message 순번(seq)과 Last Will로 유실·끊김 감지 (2026-12-08) — 확정
- 상황: message가 빠져도, 설비 연결이 끊겨도 알 방법이 없었다.
- 결정: telemetry에 설비별 `seq`를 넣고 ingest가 누락 구간을 경고 log로 남긴다. simulator·ingest는 `factory/connection/{client_id}`에 online/offline을 retain으로 남기고, 비정상 종료 시 broker가 LWT로 offline을 발행한다.
- 세부: seq 누락은 DB column 없이 log로만 남긴다. seq가 작아지면 재시작으로 보고 기준을 다시 잡는다.
- 검토한 대안: seq를 DB column으로 저장 — 유실 통계를 질의할 수 있지만 지금은 log로 충분하다고 봤다.
- 확인 방법: 단위 test. Docker에서 simulator를 강제 종료하면 offline이 오는지 확인 — PR #1 작동 test 단계 6(LWT)·7(재시작 시 seq 기준 재설정)에서 확인함 (`docs/study/docker-test.md`).

### D-10 system monitoring program은 보류 (2026-12-08) — 확정
- 상황: system 문제를 쉽게 파악하는 program을 따로 만들지 검토했다.
- 결정: 지금 계획에는 넣지 않는다.
- 참고(AI 제안): 만든다면 처음부터 짓기보다 Prometheus/Grafana·Loki 같은 표준 도구를 쓰고, domain 점검(설비별 마지막 수신 시각, seq 누락, 연결 상태, spool 크기)만 dashboard "system 상태" tab으로 얹는 방식.

### D-11 AI 역할 분담: Claude는 설계·복잡 구현, Codex는 단순 구현·검증 (2026-12-08) — 확정
- 상황: AGENTS.md에는 Claude Code·Codex 공통 규칙과 교차 review만 있고, 누가 무엇을 맡는지는 없었다. 지금까지는 모든 작업을 Claude가 했다.
- 결정 (사용자 제안 + AI 보완)
  - 사람: 기획·설계 최종 결정, PR merge(commit message 확인), 작동 test
  - Claude Code: 사람과 기획·설계, 복잡한 구현, Codex PR review, 기록(ADR·ai-log·session 요약)
  - Codex: 단순 구현, Claude PR review
  - 보완 4가지 (AI 제안, 사용자 승인): ① 구현한 AI가 아닌 다른 AI가 review한다(자기 검증 금지) ② 단순/복잡 기준을 정하고 애매하면 복잡으로 본다
    ③ Codex는 설계 대화를 모르므로 결정은 문서와 작업 memo로 넘긴다 ④ reviewer는 댓글만 남기고 수정은 구현한 쪽이 한다
- 이유: 설계 맥락을 가진 쪽이 복잡한 구현까지 해서 의도가 빠지지 않게 하고, 검증은 다른 회사 model이 해서 같은 model의 사각지대를 줄인다. 단순 작업을 Codex에 넘겨 비용을 아낀다.
- 검토한 대안 (AI 조사·제안)
  - module별 분담(Claude: Python, Codex: Java·React): 충돌은 적지만 난이도와 무관하게 나뉘고, 설계 맥락이 Codex module에 안 넘어간다.
  - 구현/review 고정(한쪽은 구현만, 다른 쪽은 review만): 단순하지만 비용 분산이 안 된다.
  - 계획→비판 단계 상시 추가: 검증은 탄탄하지만 token·시간이 더 든다 → 큰 설계에서만 필요 시 사용
- 감수한 점: 설계가 Claude 한쪽에 몰린다. 새 module처럼 큰 설계는 필요하면 Codex에 계획 비판을 요청한다.
- 근거: 개발자 사례 조사(구현→교차 review, 난이도별 분배가 흔한 pattern, AGENTS.md를 공통 규칙으로 두고 공통 계약 file로 어긋남 방지). 대부분 개인 blog 사례라 통계는 아니다.
- 확인 방법: 2주차 MES API부터 적용하고, ai-log에 "누가 쓰고 누가 잡았나"를 쌓아 분담이 효과 있는지 본다.
- 표기 변경 (2026-12-08, 사람 결정): 판정 이름을 `단순/복잡`에서 `저위험/고위험`으로 바꾸고 PR 제목에 checklist 번호를 함께 적는다(`[고위험 2,3,4]`). 이유: 판정 기준이 난이도가 아니라 판단 필요·위험 요소(장애·schema·보안)이고, 번호가 있어야 D-17 설계 PR 필요 여부가 제목에서 보인다. 검토한 대안: 담당자 이름(`[Claude]`/`[Codex]`), `[판단]`/`[정형]`, `[설계]`/`[구현]`.
- review 자동화 (2026-12-08 추가): Codex cloud GitHub code review로 PR이 열리면 Codex가 자동 review한다. 지침은 AGENTS.md `## Code Review Rules`. 연결 설정은 사람이 Codex 계정에서 한 번 한다. 단순/복잡 판정은 AGENTS.md 5문항 checklist로 한다.

### D-12 brain MVP는 SQL + 용어집(glossary), graph DB는 확장 후보 (2026-12-08) — 확정
- 상황: brain(자연어 질의)의 지식원으로 LLM wiki, ontology 기반 graph DB 중 무엇을 쓸지 검토했다.
- 결정 (사람): MVP는 자연어 → SQL(TimescaleDB, 읽기 전용) + 용어집. graph DB는 공장 규모가 커져 관계 질의가 필요해지면 쓰는 MVP 이후 확장 후보로 둔다.
- 이유 (AI 분석, 사람 동의)
  - 이 공장은 line 1개·설비 8대로 관계가 작고 고정돼 있어 SQL JOIN 2~3번이면 된다. graph DB가 강한 곳(깊고 불규칙한 관계 탐색)이 아니다.
  - brain 질문은 대부분 시계열·집계(OEE, 불량률, 진동 추이)라 어차피 SQL이 주력이다.
  - D-2의 근거("brain은 SQL 하나만 만들면 된다")를 유지한다. graph DB를 넣으면 DB가 두 개가 되고 질의 경로·guardrail·평가 set도 두 벌이 된다.
  - 용어집·semantic layer가 text-to-SQL 정확도를 올린다는 근거가 있다 (arXiv 2604.25149, `docs/sessions/2026-12-08-llm-wiki-검토.md`).
- 검토한 대안
  - ontology 기반 graph DB(Neo4j 등): digital twin·knowledge graph 직무 어필은 크지만 4주차 1주 안에 두 질의 경로를 만들기 빠듯하다.
  - 정식 ontology(OWL/RDF): 이 규모에 과하다. 대신 ISA-95 계층(UNS topic)과 용어집이 가벼운 ontology 역할을 한다.
- 감수한 점: 여러 단계 관계 질의("이 고장이 영향을 준 작업지시와 하위 공정")는 SQL이 길어진다.
- 확장할 때: 용어집에 적은 개념·관계(line–설비–sensor–alarm–작업지시)를 graph schema로 옮긴다.
- 확인 방법: 4주차 brain 평가 set에서 용어집 없음/있음 정확도 비교.

### D-13 line 흐름 model: 차가 buffer를 거쳐 설비를 차례로 지난다 (2026-12-08) — 확정
- 상황: simulator의 설비 8대가 서로 독립적으로 생산 수를 올렸다. 앞 공정이 고장 나도 뒤 공정과 완성 대수가 계속 늘어나, MES 실적과 고장 시연이 현실과 맞지 않았다 (Codex 설계 점검 #3, `docs/reviews/2026-12-08-design-audit.md`).
- 결정 (사람): 공정 사이 buffer가 있는 line 흐름 model을 넣는다. 세부(buffer 용량, `idle_reason`, 불량 처리, 무작위 IDLE 삭제, `SIM_FREE_RUN`)는 AI 제안이며 설계 PR merge로 확정한다 (spec.md §1).
- 이유: "설비 고장 → 앞 설비 BLOCKED·뒤 설비 STARVED → line 실적 정체 → OEE 하락"이 data로 이어져야 dashboard·MES·PHM 시연이 현실적이다. 대기 이유가 생겨 비가동 분석(OEE 가용률·성능)의 근거가 된다.
- 검토한 대안
  - 설비 독립 유지 + 마지막 설비 count로 실적 집계(A): 앞 공정이 멈춰도 완성 대수가 늘어난다 → 사람이 "반드시 해결"로 판단해 버림.
  - SimPy 같은 이산 사건 simulation library: 정확하지만 지금 tick 구조를 다시 짜야 한다. 확장 track(digital twin what-if)에 이미 있다.
- 감수한 점: simulator 재시작 시 line 안 재공이 사라진다. 병목(PAINT 55초) 때문에 ASSY 설비는 매 cycle 잠깐씩 `STARVED`가 되어 status message가 늘어난다.
- 확인 방법: `Line` 단위 test(고장 시 BLOCKED/STARVED 전파, buffer 상한, 불량 이탈, 차 보존: 투입 = 완성 + 불량 + 재공). Docker에서 ASSY-02 고장 → 앞 설비 BLOCKED, ASSY-03 STARVED 확인.

### D-14 작업지시 하달과 대 단위 실적 event (2026-12-08) — 확정 (하달 형식은 D-21로 대체 예정)
- 상황: MES 작업지시별 실적의 원천이 없었다 (Codex 설계 점검 #3). 실적 화면에서 진척률·재공·불량 공정을 보여 주려면 차 1대가 어느 작업지시인지 알아야 한다.
- 결정 (사람): MES가 line에 작업지시를 내리고(dispatch), simulator는 차마다 작업지시를 달고 흐르며 telemetry에 `work_order_id`를 싣는다. 세부(dispatch를 retained 상태로 발행, `unit` event, `production_unit` table, line 단위 `work_order`)는 AI 제안이며 설계 PR merge로 확정한다 (spec.md §2, §4).
- 이유
  - 실제 MES가 설비에 작업지시를 내리고 설비가 실적을 올리는 구조다. MES·설비 연동 직무에서 가장 알아보기 쉬운 시연이다.
  - 재공(작업지시별 차가 어느 설비에 있나), 작업지시별 불량 공정 추적이 가능하다.
  - dispatch를 명령이 아니라 대기열 전체 상태(retained)로 보내 중복·재전송·재시작에 안전하다.
  - 실적은 설비 누적 count 차분이 아니라 차 1대당 event 1건으로 센다. 작업지시가 바뀌는 순간에도 정확하고, `unit_id` 고유 index로 중복을 막는다.
- 검토한 대안
  - (A) 마지막 설비 count 증가분을 그 시간 진행 중인 작업지시에 귀속: simulator 변경이 적지만 작업지시 경계에서 몇 대 오차, 재공·불량 공정 추적 불가.
  - (B) 실적을 API로 수동 입력: 설비 data와 MES가 연결되지 않는다. 수기 보정 API로는 2주차에 둘 수 있다.
  - dispatch를 명령(release/cancel) event로 보냄: 재시작 후 대기열을 다시 만들 수 없고 순서·중복 처리가 필요하다.
  - 작업지시별 실적을 telemetry `work_order_id`와 `good_total` 차분으로 계산: tick 사이에 작업지시가 바뀌면 나눌 수 없다.
- 감수한 점
  - telemetry payload·DB schema가 바뀐다 (DB volume 초기화 필요).
  - ingest가 꺼진 동안의 `unit` event는 빠진다 (D-7 한계). 설비 count 차분으로 빠진 수를 알 수 있다.
  - simulator 재시작 직후 retained `remaining`이 오래됐을 수 있다 → 기동 후 `SIM_DISPATCH_GRACE_S`(5초) 동안 투입을 미루고, 그동안 MES가 `online`을 보고 다시 발행한 최신 dispatch로 대기열을 바꾼다.
    MES가 그 안에 다시 발행하지 못하면 초과 투입될 수 있다 (Codex review로 보강, PR #20).
  - 검토한 대안 (재시작 보정): 투입 수를 재공·완료 시각으로 매번 다시 계산 — MES 집계 지연과 두 system의 시계 차이 때문에 경계에서 틀릴 수 있어, 기동 시 한 번만 최신 값으로 맞추는 쪽을 골랐다.
  - mes-api가 MQTT로 dispatch를 발행해야 한다. Spring에서 쓸 MQTT library는 2주차 MES 설계에서 정한다.
- 확인 방법: CLI로 작업지시 2건 하달 → 순서대로 투입되고 `production_unit`에 작업지시별 GOOD+NG = quantity. simulator 재시작 후 남은 수만 다시 투입되는지 확인. 단위 test: 기동 대기 중 오래된 dispatch → 최신 dispatch 순서로 받으면 최신 `remaining`만 투입.

### D-15 UNS topic 형식 (2026-12-08) — 확정
- 상황: D-5에서 UNS를 쓰기로 했지만 형식은 예시(`telemetry|status`)만 있었다. 제어·alarm·연결 topic의 새 주소가 비어 있었다 (Codex 설계 점검 #1).
- 결정 (사람: UNS 전환을 line 흐름·작업지시 하달과 묶어 한 번에 설계): `msdf/plant1/{area}/line1/{equipment}/{telemetry|status|unit|cmd|alarm}`, 설비 단위가 아닌 message는 `msdf/plant1/mes/...`, `msdf/plant1/sys/...`. 세부(topic별 발행자·구독자·QoS·retain, 영역 이름 규칙)는 AI 제안이며 설계 PR merge로 확정한다 (spec.md §2).
- 이유
  - 설비의 모든 message를 설비 경로 아래에 두면 "ASSY-02에 관한 모든 것"을 `msdf/plant1/assy/line1/ASSY-02/#` 하나로 구독할 수 있다 (UNS의 목적).
  - line 흐름·작업지시 하달도 topic·payload를 바꾸므로, 따로 하면 payload·DB를 두 번 바꾸고 Docker 검증도 두 번 해야 한다.
  - 영역은 공정과 같다. 자동차 공장은 차체·도장·의장이 실제로 별도 공장 건물(shop)이라 ISA-95의 area에 맞는다.
- 검토한 대안
  - 제어·alarm을 line 단위 한 topic(`.../line1/cmd`, `.../alarms`)에 모으기: 구독이 쉽지만 설비별 구독 원칙이 깨진다.
  - Sparkplug B 형식: 상태 관리·birth/death 인증서까지 표준화돼 있지만 protobuf encoding이라 학습·debugging 부담이 크다 → 확장 후보.
- 감수한 점: topic이 길어진다. 구 topic과 새 topic을 동시에 지원하지 않으므로 simulator·ingest를 함께 배포해야 한다.
- 확인 방법: `mosquitto_sub -t 'msdf/#' -v`로 7종 topic 확인, `msdf/plant1/assy/line1/ASSY-02/#` 구독으로 설비 하나의 모든 message 확인.

### D-16 CI를 1주차로 당긴다 (2026-12-08) — 확정
- 상황: CI는 4주차 일정에 있었다. 그때까지 "commit 전 pytest·ruff 통과"는 규칙일 뿐 강제되지 않고, AI review와 사람 merge에만 기대게 된다. Codex 구현을 Claude가 가져와 push하는 구조라 자동 검증이 없으면 위험이 더 크다.
- 결정 (사람, 방법론 평가 대화): PR마다 GitHub Actions로 `pytest`와 `ruff check`를 돌린다. `ingest/tests/test_db.py`는 TimescaleDB service container를 띄워 실제 DB로 돌린다. `./gradlew test`는 mes-api가 생기는 PR에서 추가한다. 통과해야 merge되게 하는 branch protection은 사람이 저장소 설정에서 켠다.
- 이유: 비용이 낮다(workflow file 1개). 이어지는 UNS 구현 PR부터 자동 검증을 받을 수 있다.
- 검토한 대안: 4주차 유지 — 그때까지의 PR이 검증 없이 merge된다.
- 감수한 점: PR마다 Actions 실행 시간이 든다 (공개 저장소는 무료).
- 확인 방법: CI PR에서 일부러 실패하는 commit 없이 초록 확인, 이후 PR에서 검사 결과가 merge button 위에 표시되는지 확인.

### D-17 설계 PR을 먼저 여는 기준을 좁힌다 (2026-12-08) — 확정
- 상황: [복잡] 작업은 모두 설계 PR → 구현 PR 두 단계였다. checklist 2번(두 module 이상)이 남은 작업 대부분에 해당해, 거의 모든 작업이 PR·review를 두 번 거쳤다. 첫날 PR 23개 중 제품 code PR은 1개였다.
- 결정 (사람): 누가 구현하나(Claude/Codex)는 기존 5문항 checklist 그대로 정한다. 설계 PR을 먼저 여는 것은 checklist 1번(새 결정), 4번(schema·payload), 5번(보안·guardrail)에 해당할 때만이다. 2번·3번만 해당하면 구현 PR 본문에 '설계' 절(장애·예외 처리 포함)을 쓰고 Codex가 code와 함께 review한다.
- 이유: 기록할 결정이 없는 작업까지 설계 PR을 열면 관문만 늘고 제품 진척이 늦어진다. 남은 일정 3주 반.
- 검토한 대안: 설계 PR 폐지 — schema·payload처럼 여러 module이 따르는 계약은 구현 전에 합의해야 다시 고치는 비용이 작다.
- 감수한 점: 장애 처리 설계를 code와 함께 review하므로 설계가 틀리면 code까지 다시 고친다. Code Review Rules에 '설계' 절 검토를 넣어 보완한다.
- 확인 방법: 2주차 끝에 PR 수 대비 기능 PR 비율, review에서 설계 문제로 되돌린 횟수를 session 기록에서 본다.

### D-18 test·설계 전략: test pyramid + 계약 test, TDD·BDD는 쓰지 않는다 (2026-12-08) — 확정
- 상황: 방법론 평가에서 SDD·DDD·TDD·BDD 적용 범위를 검토했다.
- 결정 (사람: TDD·BDD 미채택, 나머지 조합 / 세부 기준은 AI 제안)
  - test는 구현과 같은 PR에서 함께 쓴다. test를 먼저 쓰는 순서는 강제하지 않는다.
  - test pyramid: 순수 logic은 단위 test를 많이, DB·MQTT는 실제 container로 통합 test, E2E는 시연 흐름 1~2개.
  - 순수 계산 logic은 경계값(임계값 바로 위·아래, 빈 입력, 재시작)을 test한다.
  - spec.md의 수치 기준·동작 기준마다 그것을 확인하는 test를 하나 이상 둔다 (요구와 test의 연결).
  - 계약 test (제안): MQTT payload는 JSON Schema, mes-api는 OpenAPI로 형식을 고정하고 test에서 검사한다. 도입 시점은 해당 module 작업 때 정한다.
  - DDD는 mes-api에만 가볍게(작업지시 상태 전이 등 업무 규칙을 entity에), 용어는 ISA-95와 용어집(D-12)을 따른다.
- 이유
  - TDD가 주는 test하기 쉬운 구조는 "계산 logic과 I/O 분리" 규칙과 review 기준으로 이미 강제된다.
  - AI가 TDD를 하면 개별 test 통과에 맞춘 국소적 결정이 쌓이기 쉽고, 실행 반복으로 token이 늘어난다.
  - BDD의 핵심 가치(현업·개발·QA의 공통 문장)는 사람 1명 project에서 이점이 없고, spec.md가 그 역할을 한다. Gherkin 유지 비용만 남는다.
  - module 사이를 payload·table로만 이어 형식 불일치가 가장 흔한 결함이 된다 → 계약 test가 효과가 크다.
- 검토한 대안 (AI 제안): 전면 TDD, 순수 logic만 TDD, Cucumber·pytest-bdd BDD, Given-When-Then test 이름만 쓰기, 전면 DDD(모든 module에 Aggregate·Repository).
- 감수한 점: test를 나중에 쓰면 이미 짠 code에 맞춘 쉬운 경우만 확인하기 쉽다 → 경계값·spec 기준 test 의무와 review 기준으로 보완한다.
- 근거 (AI 조사, 수치 미확인 부분 있음): TDD 효과 연구는 엇갈린다 (Nagappan 외 2008: 결함 감소·개발 시간 증가, Fucci 외 2017: test 순서보다 잘게 꾸준히가 중요). "TDD 시 token 3~8배"는 출처를 확인하지 못했다.
- 확인 방법: review에서 "경계·장애 test 부족" 지적 횟수, module 간 형식 불일치 결함 수를 ai-log에서 본다.

### D-19 PR별 Docker 작동 test는 구현한 AI가 하고, 사람은 주차 끝 통합 시연과 화면만 본다 (2026-12-08) — 확정
- 상황: 사람의 역할에 "PR마다 Docker 작동 test"가 있었다. 명령을 치고 출력을 기대 결과와 비교하는 일이라 사람이 하면 merge가 사람의 시간에 묶인다(병목). PR #29에서 Claude가 별도 compose project로 같은 절차를 돌려 같은 결과(작업지시별 실적, 고장 전파, alarm topic)를 확인했다.
- 결정 (사람)
  - **PR별 Docker 작동 test는 구현한 AI가 한다.** 사람의 local data를 건드리지 않도록 별도 compose project(`-p msdf-prtest`, 끝나면 `down -v`)에서 돌린다. `-p`는 이름만 바꾸고 host port(1883·9001·5432)는 그대로라 사람의 stack과 충돌하므로, port를 열지 않는 override `docker-compose.prtest.yml`을 함께 쓰고 확인은 `exec`로 한다 (PR #30 Codex review로 보완).
  - PR 본문에 **'Docker 확인' 절**을 둔다. 기대 결과는 실행하기 **전에** 적고, 실행한 명령과 **실제 출력(핵심 줄)**을 함께 붙인다. review하는 AI가 기대 결과가 spec 기준을 덮는지 본다.
  - 사람이 직접 하는 것은 아래로 좁힌다.
    - 주차 끝 통합 시연 1회: 시연 흐름 1~2개 (D-18의 E2E). roadmap 일정표의 "Docker 통합 검증"이 이것이다.
    - 화면이 있는 PR(dashboard 등): 눈으로 보고 판단해야 하는 것
    - 사람의 환경에서 되돌릴 수 없는 조작(DB volume 삭제 등)을 할지 정하는 것
  - Codex 구현 PR도 같다. Codex가 Docker를 돌릴 수 없으면 Claude가 review할 때 돌리고 결과를 PR 댓글로 남긴다.
- 이유: 같은 명령을 사람이 한 번 더 치는 것은 새 정보를 주지 않는다. 사람이 더 잘하는 판단(의도한 모습인지, 화면이 읽히는지, 시연할 수 있는지)에 시간을 쓴다. portfolio라서 사람이 직접 띄우고 장애를 재현해 설명할 수 있어야 하는데, 주차 끝 시연이 그 연습이 된다.
- 검토한 대안
  - 사람이 모든 PR test (기존): merge가 사람 시간에 묶인다.
  - 고위험 PR만 사람이 test: 남은 작업 대부분이 checklist 3번(장애)·4번(schema·payload)에 걸려 거의 줄지 않는다.
  - CI에서 compose 통합 test 자동화: 효과는 크지만 지금은 시간이 든다. 시연 흐름이 굳은 뒤(3~4주차) 다시 검토한다.
- 감수한 점: 구현한 AI가 Docker 결과까지 확인하므로 자기 검증이 된다. 기대 결과를 실행 전에 적게 하고, 다른 AI가 review하며, 주차 끝 사람 시연으로 보완한다.
- 확인 방법: 주차 끝 시연에서 PR 단계에서 놓친 결함이 나오면 ai-log에 남기고, 2주차 끝에 이 방식을 유지할지 본다.

### D-20 OPC UA 주소 공간과 gateway 전달 규칙 (2026-12-08) — 확정
- 상황: D-5로 설비(OPC UA server) → gateway → MQTT 구조를 정했지만 library·node 구성·event 전달·재연결 처리가 비어 있었다. simulator가 MQTT를 직접 쓰던 일(telemetry·status·unit 발행, cmd·dispatch 수신, 연결 상태)을 OPC UA 너머로 옮겨야 한다.
- 결정 (사람, 2026-12-09: 아래 세 가지. 나머지 세부는 AI 제안이며 설계 PR merge로 확정): spec.md §2 "OPC UA 연결과 gateway"
  - 사람 결정 ① 실적(unit)은 OPC UA event가 아니라 handshake 방식(`UnitSeq` + `FetchUnits`)으로 전달한다.
  - 사람 결정 ② 기동 대기 `SIM_DISPATCH_GRACE_S` 기본값을 10초로 한다 (gateway 재연결·MES 재발행이 대기 안에 끝나도록).
  - 사람 결정 ③ OPC UA 보안(인증서)은 확장 track에서 한다. MVP는 익명 + `127.0.0.1:4840`.
  - library `asyncua` (server·client 모두 Python). 보안 없음(익명), 인증서는 확장 track.
  - 주소 공간은 UNS와 같은 ISA-95 모양(`Plant1/{Area}/Line1/{설비}`). 설비마다 telemetry field를 변수로 하나씩 두고, line 전체에 걸친 것은 `LineController`에 둔다. server 상태를 바꾸는 것은 method뿐이다.
  - telemetry: `Seq` 구독 → 설비 변수 Read 한 번. simulator가 한 tick의 값을 양보 없이 한꺼번에 써서 Read 결과가 같은 tick이 되게 한다.
  - unit: `UnitSeq` 구독 + `FetchUnits(After)` method로 가져오고, broker PUBACK을 받은 순번까지만 위치를 올린다. simulator는 최근 1000건을 buffer에 둔다. 중복은 ingest의 `unit_id` 고유 index가 막는다.
  - cmd는 method 호출(끊김 중에는 버림), dispatch는 마지막 원문을 기억해 session마다 다시 넘긴다.
  - `sys/connection/simulator`는 gateway가 OPC UA session 상태로 대신 발행한다. MES 재발행 조건은 이 topic의 `online: true` 그대로다.
  - 재연결 1초 간격 고정, `SIM_DISPATCH_GRACE_S` 기본값 5 → 10초.
- 이유
  - 변수를 field별로 두면 UaExpert에서 설비 계측값이 실제 PLC tag처럼 보인다 (D-5의 목적: 설비 연동 시연).
  - `FetchUnits`는 현장에서 PLC 실적을 상위 system이 읽고 확인하는 handshake 방식과 같은 구조다. 생산 실적처럼 잃으면 안 되는 data는 handshake가 흔하고, OPC UA event(Alarms & Conditions)는 주로 alarm 통보에 쓴다. 현장 조언대로 bit 대신 늘어나는 번호(`UnitSeq`)를 확인 신호로 쓴다 (AI 조사, vendor 문서·forum 기준이라 통계는 아님. 출처는 `docs/study/opcua-gateway.md` 7절). gateway가 잠깐 꺼져도 실적(대수)을 잃지 않는다. 실적은 MES 숫자와 바로 이어져 telemetry보다 손실 비용이 크다.
  - dispatch는 상태(retained)라 마지막 것만 다시 넘기면 되고, cmd는 명령이라 늦게 실행되면 위험하므로 쌓지 않는다.
  - 설비 목록을 browse로 얻어 기준정보 사본을 하나 더 만들지 않는다.
- 검토한 대안
  - library: python-opcua(asyncua의 이전 동기 version, 유지보수 중단), open62541(C, Python 바인딩 미성숙), node-opcua(다른 언어 추가), Eclipse Milo(Java).
  - telemetry를 JSON 문자열 변수 하나로: 원자적이지만 OPC UA data model을 쓰는 의미가 없다.
  - telemetry를 사용자 정의 구조체 type(ExtensionObject) 변수 하나로: 원자적이고 표준적이지만 server·client가 type 정의를 공유하고 UaExpert 해석까지 맞춰야 해 1주 안에 위험하다 → 확장 후보.
  - 모든 변수를 각각 구독: 알림이 tick 경계와 맞지 않아 field가 섞인 payload가 나올 수 있다.
  - 1초 주기 polling: 단순하지만 tick과 주기가 어긋나 빠지거나 겹친다. 구독(OPC UA의 기본 방식)을 보여 주는 의미도 없다.
  - OPC UA SetTriggering(trigger 항목이 다른 항목 보고를 일으킴): 이 용도에 맞지만 asyncua server 지원을 확인하지 못했다.
  - unit을 OPC UA event(사용자 정의 event type)로: 표준적이지만 gateway가 끊긴 동안의 event를 잃는다. event 이력 조회(HistoryRead)를 붙이면 보완되지만 event filter·이력 구현과 test가 늘어 1주 안에 위험하다 → 확장 후보.
  - gateway가 MQTT에 aiomqtt(asyncio)를 쓰기: 한 thread로 단순해지지만 새 library를 들인다. paho는 이미 쓰고 있어 callback만 asyncio queue로 넘긴다.
- 감수한 점
  - `FetchUnits`의 반환값이 JSON 문자열이라 OPC UA type 체계를 쓰지 않는다 (병렬 배열 여러 개보다 단순해서 골랐다).
  - Read 사이에 tick이 넘어가면 그 tick의 telemetry는 빠진다 (seq 누락 경고로 드러난다).
  - gateway가 1000건을 넘게 꺼져 있으면 unit을 잃는다. gateway가 꺼져 있는 동안 simulator 연결 상태는 마지막 값으로 남는다.
  - 기동 대기가 10초로 늘어 simulator 재시작 후 첫 투입이 늦어진다.
  - 보안 없는 OPC UA는 실제 현장 구성이 아니다. port를 `127.0.0.1`에만 연다.
- 확인 방법: 단위 test(payload 변환, seq 중복 판정, `acked`·`BootId`, unit buffer 경계: 비었을 때·100건 넘을 때·밀려난 순번), 같은 process asyncua server로 통합 test(Read 원자성, method 호출).
  Docker: UNS topic 7종이 그대로 나오는지, 생산 중 gateway 재시작 후 작업지시별 GOOD+NG = quantity인지(unit 손실 없음), simulator 재시작 후 seq가 1부터·dispatch 기동 대기 안에 최신 값이 도착하는지, UaExpert(또는 asyncua `uals`)로 주소 공간 탐색.

### D-21 작업지시 하달을 차 1대 단위 투입 지시로 바꾼다 (2026-12-10) — 확정 (세부는 설계 PR)
- 상황: 2주차 설계 점검 #2. D-14의 dispatch는 작업지시별 `remaining`(MES 기준 실적이 없는 대수)을 보내는데, simulator 재시작 직후 직전 실적이 DB에 늦게 들어가면 `remaining`이 실제보다 커서 초과 투입된다. 기동 대기 후에는 같은 작업지시의 정정을 무시하므로 바로잡을 수 없다.
- 결정 (사람): 실제 공장처럼 MES가 **차 1대 단위**로 투입을 지시한다. simulator는 지시받은 차만 투입한다. 이유: simulator와 MES 연동을 현업과 최대한 비슷하게 만든다.
- AI 제안 (세부는 D-25, spec §6): MES가 투입 순서 목록(대당 ID + 차종)을 만들어 하달하고, simulator는 목록의 다음 차를 투입한 뒤 그 ID를 투입했다고 보고한다. ID 하나는 한 번만 투입되므로 초과 투입이 원리상 없다. 재시작으로 line에서 사라진 차는 MES가 같은 ID로 다시 순서에 넣는다 (처음 memo는 새 ID였으나 D-25에서 같은 ID로 바꿈).
  - D-14의 dispatch 형식(`remaining`, retained 대기열, 기동 대기 `SIM_DISPATCH_GRACE_S`)과 `unit_id` 생성 주체가 바뀐다. simulator·gateway(OPC UA node·method)·ingest·MES·spec §1·§2·§4를 함께 고친다.
- 검토한 대안
  - (A) 초과 투입을 한계로 문서화하고 MES 화면에 초과 수량으로 표시: 변경 없음. 현업과 다르다.
  - (B) simulator가 이미 아는 작업지시도 더 작은 `remaining`(− line 안 재공)은 받아 줄이기: 변경이 작고 초과 투입이 거의 0이 되지만 여전히 대수 단위 하달이다.
- 감수한 점: 고위험(1, 2, 3, 4)이라 2주차 MES 작업 앞에 설계 PR과 여러 module 구현이 들어간다. 그만큼 MES CRUD·수직 slice가 늦어질 수 있다.
- 확인 방법: 설계 PR에서 정한다 (최소: 재시작 전후 작업지시별 투입 수 = 지시 수, DB 반영 지연·spool 재생 중 재시작해도 초과 투입 0).

### D-22 일정이 밀릴 때 미루는 순서 (2026-12-10) — 확정
- 상황: 2주차 설계 점검 #5. 남은 3주에 MES·dashboard·PHM·brain이 이어지는데 밀릴 때의 기준이 없었다.
- 결정 (사람): 시연 흐름(작업지시 → 투입 → 실적·불량·비가동 → 화면 → 자연어 질의)이 끝까지 도는 것을 지키고, 다음 순서로 미룬다.
  1. Codex review 대응 자동화 — 개발 도구라 결과물에 보이지 않는다. AI 협업은 ai-log·decisions로 보여 줄 수 있다.
  2. simulator warm 재시작 (2주차 → 3주차로, D-26) — 현실성을 높이지만 시연 흐름에 꼭 필요하지는 않다 (2026-12-10 추가).
  3. wiki 확장 (최소 용어집은 유지) — brain 첫 질의는 SQL + 용어집으로 된다 (D-12).
  4. PHM 고도화 (단순 기준선 model은 유지) — 기준선만으로 "Rule alarm보다 먼저 감지" 시연이 된다.
  5. OEE — MES 직무에서 가장 자주 묻는 지표라 끝까지 지킨다.
- 검토한 대안: 기능마다 반쯤 만들기 — 끝까지 이어지는 흐름이 없으면 시연이 안 된다 (roadmap 수직 slice 원칙).
- 감수한 점: 미룬 항목은 MVP 뒤 확장 track으로 간다.

### D-23 OEE는 ISO 22400-2 기준으로 정식 계산한다 (2026-12-10) — 확정 (세부는 설계 PR)
- 상황: 12-08 점검 #10, 2주차 점검 #6. roadmap 구성도에 OEE가 있지만 정의·일정이 없었다.
- 결정 (사람): 단순 계산(하루 전체 = 계획 시간)이 아니라 정식으로 한다. 근무 calendar, 계획 정지(휴식·예방정비) 제외, 정지 사유 code, 6대 loss(고장, setup·차종 교체, 소정지·대기, 속도 저하, 공정 불량, 초기 수율).
- 진행 (사람, 2026-12-10): table(근무 calendar·계획 정지·사유 code)은 2주차 MES 설계 PR에 넣고, 계산·화면과 simulator loss model(차종 교체, 속도 저하, 초기 수율)은 3주차 dashboard 작업에서 한다.
- 검토한 대안
  - 단순 계산: 기존 data(status, production_unit, 기준 cycle)만으로 된다. 현업 정의와 다르다.
  - 단순 계산 + 손실 분해(고장·대기 사유·불량): `idle_reason`이 있어 추가 비용이 적다. AI 추천이었다.
- 감수한 점: table·입력 화면·simulator model이 늘어 범위가 커진다. D-22에서 OEE는 마지막에 미루는 항목이다.

### D-24 진동 감시는 회전 기계에 ISO 20816-3, robot에는 정상값 대비 기준 (2026-12-10) — 방향 확정, 기준값 검토 중
- 상황: 2주차 설계 점검 #8, D-3. 설비 8대 중 6대가 robot이고 체결 공구·액 주입기가 1대씩이다. ISO 10816-3을 대체한 ISO 20816-3은 15 kW 이상 회전 기계(motor·pump·fan 등)용이라 robot에 그대로 쓸 수 없다. 현장에서 진동을 감시하는 대상도 주로 conveyor 구동부, 도장 booth 급배기 fan, pump, 압축기 같은 회전 기계다.
- 결정 (사람): simulator에 회전 기계 설비를 추가하거나 일부를 바꾸고(예: 도장 booth 급기 fan, 의장 conveyor 구동부), 그 설비에는 ISO 20816-3 경계값을 쓴다. robot은 설비별 정상값 대비 추세 기준을 쓴다. 어느 설비를 넣을지와 숫자는 3주차 PHM 설계에서 정한다 (PHM이 회전 기계 data로 하는 편이 현업에 맞다).
- 기준값: 2차 출처끼리 다르다 (Group 2 강성 기초: Fabrico 1.4/2.8/4.5 mm/s, Vibromera 1.12/2.8/7.1). 원문(KS B ISO 20816-3 또는 10816-3)을 확인할 때까지 '검토 중'이다.
- 검토한 대안
  - (가) 설비는 그대로 두고 "각 설비의 구동 전동기"를 잰다고 정의: 변경이 작다. robot 설비를 표준 대상처럼 쓰는 것이 현업과 다르다.
  - robot에 ISO 경계값을 그대로 쓰기 (현재 D-3): 적용 범위 밖이다.
- 감수한 점: 설비 기준정보·simulator·OPC UA node·DB 기준정보가 바뀐다 (spec §1 먼저). 그때까지 alarm 문구의 "ISO 10816 Zone C/D" 표기와 7.1/11.2는 그대로 남는다 (D-3).

### D-25 MES 설계: 투입 순서·차 상태·비가동·API (2026-12-10) — 확정 (설계 PR #44 merge로)
- 사람 확인 (2026-12-10, 추천대로): ① 작업지시 수량 = 투입 대수, NG 대체 투입 없음 ② 재시작으로 사라진 차는 같은 `unit_id`로 재투입 ③ MQTT library Paho Java ④ 근무조 seed DAY 06–15 / NIGHT 15–24 (Asia/Seoul), 휴식 각 1시간
- 사람 확인 (2026-12-13, PR #50): 휴식 시간대는 AI가 정한 DAY 12:00–13:00, NIGHT 18:00–19:00을 그대로 쓴다. 손실 사유 기본 code 10개도 PR #50 값대로 (spec §4)
- 상황: 2주차 설계 점검 #1·#3·#4와 D-21(차 1대 단위 투입 지시)·D-23(OEE table)의 세부가 필요했다. spec.md §6, §2 dispatch·launch, §4.
- 제안 (AI)
  - `unit_id`를 MES가 정한다 (`U` + 투입 순서 번호). MES table `vehicle_unit`이 차 1대의 상태(`QUEUED`→`LAUNCHED`→`GOOD`/`NG`)를 갖는다.
  - dispatch = 다음에 투입할 차 목록(앞 20대). simulator는 이번 기동에 투입한 `unit_id`를 기억해 중복 투입하지 않고, 투입하면 launch event를 낸다 (unit과 같은 `FetchUnits` handshake).
  - simulator 재시작은 `sys/connection/simulator` payload에 더한 `boot_id`로 안다. MES는 `boot_id`가 다른 `LAUNCHED` 차를 `QUEUED`로 되돌려 같은 `unit_id`로 다시 투입한다. dispatch에 `boot_id`를 실어, 새 기동은 자기 `boot_id`가 적힌 목록으로만 투입한다 (기동 handshake. mes-api가 멈춘 동안 옛 목록에 남은 완성 차를 다시 만들지 않기 위해, Codex review PR #44). 되돌리기 전에 ingest `production_unit`에 결과가 있는지 확인한다. 기동 대기(`SIM_DISPATCH_GRACE_S`)는 없앤다.
  - mes-api는 MQTT(Paho Java, persistent session, 수동 ack)로 launch·unit·status를 직접 받는다. DB(ingest)를 거치지 않으므로 DB 반영 지연이 투입 수에 영향을 주지 않는다 (점검 #2의 원인 제거).
  - 비가동 = status의 `DOWN` 진입~이탈 1구간 (재연결로 다시 온 `DOWN`은 구간을 유지). status payload에 `work_order_id`를 더한다.
  - OEE 시간은 실제 UTC 기준, 기준 cycle은 `SIM_SPEED`로 나눠 실제 시간으로 바꾼다. 반복 `equipment_down` alarm과 건수를 따로 본다.
  - 작업지시 수량 = 투입 대수. NG 대체 투입 없음. 불량은 NG 차 1대 = `defect` 1행, 사유는 운영자가 분류.
  - REST API 표(§6), 오류는 RFC 7807, OpenAPI 계약 file.
- 이유
  - ID 하나는 한 번만 투입되고, 재공 판단을 "옛 기동에 투입됐는데 끝나지 않은 차"로 정확히 할 수 있다. 같은 MQTT 연결의 발행 순서 덕분에 옛 기동 event를 새 `online`보다 먼저 받는다 (topic이 달라도 Mosquitto가 한 구독자에게 받은 순서대로 넘긴다는 전제. MQTT 표준은 같은 topic 안의 순서만 보장하므로 구현 PR의 Docker 확인으로 검증한다).
  - 실제 공장의 투입 순서 하달·투입 실적(AVI)·차 단위 추적과 같은 구조라 MES 직무 시연에 맞다.
- 검토한 대안
  - MES가 DB(`production_unit`)에서 실적을 읽기: ingest 배치·spool 지연만큼 틀린다 (점검 #2 원인).
  - 재시작으로 사라진 차에 새 `unit_id`를 주기: 현실에 더 가깝지만 옛 ID와 새 ID를 잇는 관계가 하나 더 생긴다. 같은 ID 재투입으로 단순화했다.
  - 기동 대기 유지: 시간으로 기다려도 mes-api가 멈춰 있으면 옛 목록으로 투입한다. `boot_id` handshake가 이 경우까지 막는다.
  - MQTT library: Spring Integration MQTT (Paho 위의 추상화, 수동 ack·순서 제어가 덜 직접적), HiveMQ MQTT Client (MQTT 5 지원, team에 덜 알려짐).
  - 비가동을 ingest가 기록: MES 업무 data를 수집 module이 쓰게 된다.
  - NG만큼 추가 투입: 계획 수량을 맞추지만 상태 전이·완료 판정이 복잡해진다 → 확장 track(수리 line).
- 감수한 점
  - simulator·gateway·mes-api와 payload(dispatch·status·connection, 새 launch)가 함께 바뀐다. DB volume 초기화가 필요하다.
  - broker 재시작 때 mes-api queue에 남은 message는 잃을 수 있다 (`persistence false`). `reconcile` API로 드러낸다.
  - 옛 기동 unit이 새 online보다 늦게 오면(정상 경로에서는 없음) 1대가 두 번 만들어질 수 있다.
  - simulator가 재시작할 때 mes-api가 멈춰 있으면, mes-api가 돌아올 때까지 line이 투입하지 않는다.
- 확인 방법 (구현 PR): 순수 class 단위 test(상태 표의 각 행, 중복·순서 바뀐 event, 재시작 되돌리기), Docker: 작업지시 10대 하달 → 생산 중 simulator 재시작 → `vehicle_unit` GOOD+NG = 10, 같은 `unit_id`의 unit event 1건, `reconcile` 일치. mes-api 재시작 중 생산이 이어져도 실적 일치. ASSY-02 고장·수리 → `downtime` 1행.

### D-26 simulator warm 재시작: 평소 재시작은 상태를 보존한다 (2026-12-10) — 확정 (세부는 D-30)
- 상황: 지금 simulator는 재시작하면 line 위 차(재공)·투입 기록이 memory와 함께 사라진다 (항상 cold start). 실제 PLC는 보존 memory(retentive memory)로 재시작 뒤에도 차 추적·counter를 유지하고, 차도 물리적으로 line에 남는다.
- 결정 (사람): 두 경우를 모두 simulation한다.
  - warm 재시작(평소): line 상태를 file에 저장했다가 복원해 이어서 생산한다. `boot_id`는 그대로라 gateway·MES는 바꾸지 않는다 (D-20 "OPC UA 연결만 끊김, BootId 같으면 이어서" 규칙과 D-25가 그대로 맞는다).
  - cold start(일부러: 상태 file 삭제 또는 option): 새 `boot_id`로 빈 line에서 시작하고 MES가 재공을 되돌려 다시 맞춘다 (D-25, spec §6).
  - 일정: 2주차, 차 1대 단위 투입 구현(D-21) 바로 다음. 밀리면 3주차 (D-22 2번).
- AI 제안 (설계 PR에서 확정): 저장할 상태(buffer·설비별 차와 남은 작업·열화·투입한 `unit_id`·받은 dispatch·unit buffer·`UnitSeq`·설비별 `seq`·누적 counter), 저장 주기, 쓰다 죽어도 깨지지 않는 저장(임시 file → 이름 바꾸기), 저장 뒤 일어난 일(저장 주기 사이의 투입·실적)의 처리.
- 이유: 현업과 같은 재시작 동작. 고칠 곳이 simulator뿐이다. 투입 구현 직후에 하면 저장할 상태를 한 번에 정할 수 있다.
- 검토한 대안: cold start만 유지 — 평소 재시작에도 재공이 사라져 현업과 다르다. warm 재시작만 — memory 초기화 뒤 MES 재동기화(실제로 필요한 기능)를 보여 줄 수 없다.
- 감수한 점: 저장 주기 사이에 죽으면 그 사이의 변화가 빠질 수 있다 (설계 PR에서 다룬다). 고위험(1, 3)이라 설계 PR을 먼저 연다.

### D-27 취소된 작업지시의 재공과 작업지시 완료 시각 (2026-12-14) — 확정 (설계 PR #53 merge로)
- 사람 확인 (2026-12-14): 설계 PR #53을 merge해 제안 1~3을 그대로 쓰기로 함
- 상황: mes-api 상태 계산(PR #52)을 만들다 spec §6이 정하지 않은 경우 두 가지를 찾았다. Codex review(PR #52)가 새 결정은 설계 PR로 먼저 나누라고 지적해(D-17) 이 PR로 분리했다.
- 제안 (AI)
  1. simulator가 새 기동으로 연결됐을 때, 실적이 없는 옛 기동 재공 중 **작업지시가 `CANCELLED`인 차는 `QUEUED`로 되돌리지 않고 `CANCELLED`로 둔다.**
  2. 되돌린 차의 투입 기록(`launched_at`, `launched_boot_id`)은 비운다. 다시 투입할 때 새 기동 ID로 적는다.
  3. 작업지시 `completed_at`은 끝 상태가 된 시각이다. `DONE`이면 그 작업지시 차들의 `completed_at` 중 가장 늦은 시각, `CANCELLED`면 취소한 시각.
- 이유
  1. spec 문구("결과가 없으면 `QUEUED`로 되돌린다")를 그대로 따르면 취소된 작업지시의 차가 투입 순서 목록에 다시 들어가 line에 투입된다. 취소는 "아직 투입하지 않은 차를 투입하지 않는다"는 뜻이므로, 재시작으로 사라진 차도 투입하지 않는 것이 맞다.
  2. 다음 재시작 때 "옛 기동에 투입됐는가"를 `launched_boot_id`로 판단하므로 옛 값이 남으면 안 된다. 되돌린 사이에는 line 밖에 있으므로 투입 시각도 비우는 것이 사실과 맞다.
  3. 재시작 때 놓친 실적을 여러 건 메우면 차를 투입 순서대로 처리하는데, 투입 순서와 완성 순서는 다를 수 있다 (뒤에 투입한 차가 앞 설비에서 먼저 NG로 빠짐). 마지막으로 처리한 차의 시각을 쓰면 작업지시가 실제보다 일찍 끝난 것으로 기록된다 (Codex review PR #52). 취소 시각도 남겨야 취소된 작업지시가 언제 끝났는지 조회할 수 있다.
- 검토한 대안
  1. 취소된 작업지시의 차도 되돌려 재투입: 취소 뒤에도 생산이 이어진다. 취소 직후 이미 line에 있던 차가 끝까지 가는 것(spec §6)과 달리, 사라진 차를 새로 만드는 것은 취소와 맞지 않는다.
  3. `CANCELLED`면 `completed_at`을 비움: 끝난 시각이 없어 기간별 조회에서 빠진다. 작업지시에 `cancelled_at` column 추가: schema 변경이 필요한데 얻는 것이 같다.
- 감수한 점: 취소된 작업지시는 재시작으로 사라진 차만큼 실적이 적다 (그 차는 `CANCELLED`로 집계된다).
- 확인 방법: PR #52 단위 test (취소된 작업지시의 재공, 투입 순서와 완성 순서가 다른 실적 복구).

### D-28 mes-api MQTT 처리의 세부: DB 접근, 동시 실행, dispatch 발행, 처리 실패 (2026-12-14) — 확정 (설계 PR #55 merge로). 1번(DB 접근)은 D-29로 바뀜
- 사람 확인 (2026-12-14): 설계 PR #55를 merge해 제안 2~7을 그대로 쓰기로 함. 1번은 merge 뒤 대화에서 바꿈 (D-29)
- 상황: mes-api의 MQTT 처리와 생성·하달·취소 API(mes-api 3번째 PR)를 만들기 전에 spec §6이 정하지 않은 것을 찾았다. 새 결정이므로 구현 전에 설계 PR로 나눈다 (D-17).
- 제안 (AI)
  1. **DB 접근은 Spring `JdbcClient`** (SQL 직접). JPA는 쓰지 않는다.
  2. **차·작업지시를 바꾸는 transaction은 `line_state`의 `line1` 행을 먼저 잠근다** (`SELECT … FOR UPDATE`). API 요청과 MQTT 처리가 한 번에 하나씩 돈다.
  3. **dispatch는 별도 발행 thread가 발행한다.** 처리 thread는 commit 뒤 "발행 필요"만 표시하고, 발행 thread가 그때 DB의 최신 목록을 읽어 보낸다. 여러 번 쌓인 표시는 한 번만 발행한다. 실패하면 1초 뒤 다시, MQTT에 연결될 때마다 한 번 발행한다.
  4. **처리 실패**: DB 오류는 callback에서 예외를 던져 Paho가 연결을 끊게 하고, 다시 연결했을 때 broker가 ack 안 된 message를 다시 보내게 한다 (재연결 간격 최대 10초). 다시 받아도 결과가 같은 잘못된 payload는 경고 log를 남기고 ack한다.
  5. **`equipment`에 없는 설비 code**: status는 무시, unit은 차의 실적은 반영하되 `completed_equipment`를 비우고 `defect` 행은 만들지 않는다.
  6. **오래된 `DOWN` status**: 열린 구간이 없을 때, 그 설비의 마지막으로 닫힌 구간 `ended_at`보다 이르거나 같은 `ts`의 `DOWN`은 구간을 열지 않는다.
  7. **생성·하달·취소 API의 형식**: spec §6 REST API 절. JSON은 snake_case, 오류는 400·404·409. OpenAPI 계약 file은 조회 API PR에서 springdoc과 함께 넣는다.
- 이유
  1. 상태 계산(`domain` package, PR #52)은 값을 바꾸면 새 객체를 만드는 불변 record다. JPA를 쓰면 같은 내용의 entity class를 따로 두고 옮겨 담아야 하고, JPA의 "바뀐 field 자동 저장"이 불변 record와 맞지 않는다. 한 transaction 안의 행 잠금(`FOR UPDATE`)·`ON CONFLICT`도 SQL로 바로 쓰는 것이 읽기 쉽다. 이미 test(`SchemaTest`)가 `JdbcClient`를 쓰고 있어 의존성이 늘지 않는다. 4주차 brain도 SQL을 만든다.
  2. 취소 API와 그 작업지시 차의 launch가 동시에 오면, 둘 다 취소 전 상태를 읽고 각자 저장해 한쪽 결과가 사라질 수 있다. 하달 두 건이 동시에 오면 둘 다 같은 "마지막 `seq_no`"를 읽어 같은 번호를 만든다 (고유 제약 위반). line이 1개이고 message가 분당 수십 건이라 전부 한 줄로 세워도 느려지지 않는다.
  3. Paho Java의 callback thread에서 발행하고 완료를 기다리면, 밀린 message가 많을 때(mes-api 재시작 직후) 수신 thread가 처리 대기열(10건)이 차서 멈추고 PUBACK을 읽지 못해 서로 기다리며 멈출 수 있다. 완료를 기다리지 않고 보내도 미완료 발행 수 상한(기본 10)에 걸려 실패한다. dispatch는 retained 상태라 중간 목록을 건너뛰어도 simulator가 받는 마지막 목록은 같다. 연결할 때마다 발행하면 broker 재시작으로 retained dispatch가 사라졌을 때 simulator online을 기다리지 않고 메운다.
  4. Paho는 callback이 예외를 던지면 연결을 끊고, 수동 ack 상태에서 ack하지 않은 QoS 1 message는 persistent session으로 다시 보내진다. spec §6 장애 표의 "DB 장애 → 연결을 끊고 다시 붙어 다시 받는다"를 따로 연결 관리 code 없이 그대로 얻는다. 잘못된 payload는 몇 번을 다시 받아도 실패하므로 다시 받으면 뒤의 message가 영원히 막힌다.
  5. `defect.equipment_code`는 비어 있을 수 없고 `equipment` FK가 있다 (§4). 설비가 8대로 고정이라 실제로는 생기기 어렵지만, 생겨도 차의 실적을 잃지 않는 쪽을 골랐다. 빠진 불량 행은 `production_unit`과의 대조(`reconcile`)로는 드러나지 않으므로 경고 log로 남긴다.
  6. MQTT 3.1.1은 구독할 때마다 retained message를 다시 보낸다. mes-api는 broker 재시작에 대비해 연결할 때마다 구독하므로, simulator 재시작으로 고장 구간을 닫은 직후 옛 기동의 retained `DOWN`이 오면 없는 고장 구간이 생긴다. 수리 뒤 새로 고장 나면 `ts`가 닫힌 시각보다 늦으므로 걸러지지 않는다.
  7. 작업지시 생성에는 계획이 필요해서 `POST /api/plans`도 이번에 만든다. snake_case는 MQTT payload·DB column과 이름을 맞추기 위해서다.
- 검토한 대안
  1. Spring Data JPA: 국내 MES·SI 채용 공고에 자주 나오는 기술이라 portfolio에는 유리하다. 대신 entity 중복과 변환 code가 생긴다. MyBatis: 국내 SI에서 많이 쓰지만 XML mapper가 늘고, 하는 일은 `JdbcClient`와 같다. Spring Data JDBC: 집계 단위가 정해진 저장소 방식이라 잠금 SQL을 섞기 어색하다.
  2. 작업지시 행만 잠금: 하달의 `seq_no` 경합은 막지 못하고, 여러 작업지시를 바꾸는 online 처리와 잠금 순서가 엇갈리면 deadlock이 생긴다. DB sequence로 `seq_no` 발급: 경합은 막지만 취소·launch 경합은 남는다. `SERIALIZABLE` + 재시도: 재시도 code가 MQTT 실패 처리와 섞인다.
  3. callback thread가 직접 발행 + Paho 대기열·미완료 상한을 크게: 밀린 message 수에 따라 여전히 멈출 수 있다.
  4. 처리 실패 시 같은 message를 그 자리에서 몇 번 재시도: DB가 오래 꺼져 있으면 결국 끊고 다시 받아야 하므로 code만 늘어난다.
  5. message 전체 무시: 차가 `LAUNCHED`로 남아 다음 simulator 재시작 때 `production_unit`이 없으면 다시 투입될 수 있다.
  6. 구독을 처음 한 번만: broker 재시작으로 session이 사라지면 아무것도 받지 못한다. MQTT 5의 retain handling(구독 때 retained 안 받기): broker·client를 MQTT 5로 바꿔야 한다.
- 감수한 점
  - JPA 사용 경험을 이 project로 보여 주지 못한다 (사람이 JPA를 원하면 바꾼다).
  - code 결함으로 매번 실패하는 message는 다시 받기를 반복하며 뒤를 막는다 (같은 오류 log 반복으로 드러난다).
  - 모르는 설비에서 나온 NG 차는 불량 집계에서 빠진다.
- 확인 방법: 구현 PR의 단위 test(잘못된 payload, 모르는 설비, 오래된 `DOWN`, 동시 하달)와 Docker 확인(mes-api 재시작 중 실적 일치, DB 중지 뒤 다시 받기).

### D-29 mes-api DB 접근: CRUD와 핵심 업무 logic은 JPA, 집계와 대량 처리는 JdbcClient (2026-12-14) — 방향 확정, 세부는 설계 PR로
- 결정 (사람, 2026-12-14): CRUD와 핵심 비즈니스 logic에는 JPA, 집계와 대량 처리를 위한 SQL에는 JDBC(`JdbcClient`)를 쓴다. D-28 1번("`JdbcClient`만")을 바꾼다.
- 상황: D-28 설계 PR #55 merge 뒤, 나중에 만들 MES 화면과 JPA를 쓰는 회사들의 방식을 두고 대화했다. 국내 MES·SI는 화면 CRUD에 JPA, 복잡한 집계·대량 처리에 SQL을 섞어 쓰는 경우가 많다.
- 이유 (사람 결정의 근거로 대화에서 나온 것)
  - JPA는 국내 MES·SI 채용 공고에서 자주 요구된다 (D-4에서 Spring을 고른 이유와 같음). 이 project로 JPA 사용 경험과 "어디에 JPA를 쓰고 어디에 SQL을 쓰는지" 나눈 판단을 함께 보여 줄 수 있다.
  - 집계(상태별 대수, 기간별 비가동, 실적 대조)와 TimescaleDB 시계열 조회는 JPA entity로 표현하기 어렵고 SQL이 직접적이다.
- 세부 (AI 제안, 이 설계 PR merge로 확정)
  1. **JPA로 두는 것**: mes-api가 쓰는 table 6개(`production_plan`, `work_order`, `vehicle_unit`, `defect`, `downtime`, `line_state`)의 entity와 Spring Data repository. 모든 쓰기는 JPA로 한다.
  2. **핵심 업무 logic은 entity의 method로 옮긴다**: 차의 `launch`·`finish`·`requeue`·`cancel`, 작업지시의 `release`·`cancel`·완료 판단을 entity가 자기 field를 바꾸는 method로 둔다. 저장은 Hibernate dirty checking이 한다. 지금의 불변 record와 "바뀐 것 목록"(`ProductionView`, `Outcome.changedUnits`)은 없앤다. 여러 entity에 걸친 규칙(simulator online 처리, 투입 순서 목록)은 entity를 받아 계산하는 class로 둔다. 둘 다 DB·MQTT를 모르므로, entity 객체를 직접 만들어 DB 없이 단위 test한다 (spec §6, AGENTS.md "계산 logic과 I/O 분리" 유지).
  3. **`JdbcClient`로 두는 것**: 집계 조회 API(조회 API PR), 다른 module이 쓰는 table 읽기(`production_unit`, `telemetry`, `equipment`), 앞으로 행을 한 번에 많이 바꾸는 처리.
  4. **섞을 때의 규칙**: 같은 transaction 안에서 JPA로 바꾼 MES table을 `JdbcClient`로 다시 읽지 않는다 (flush 전 변경이 안 보인다). transaction 관리자는 JPA의 것 하나를 쓰고, `JdbcClient`도 같은 DB 연결과 transaction에 참여한다.
  5. **schema 원본은 `db/init/` 그대로**: Hibernate `ddl-auto: validate`로 기동 때 entity와 schema가 맞는지만 검사한다. table을 만들거나 바꾸지 않는다.
  6. **`line_state` 잠금**(D-28 2번)은 JPA 비관적 잠금(`@Lock(PESSIMISTIC_WRITE)`, SQL로는 `SELECT … FOR UPDATE`)으로 한다.
  7. **DB 기본값이 있는 column**(`defect.defect_code`, `downtime.reason_code`·`end_estimated`, `vehicle_unit.status`·`relaunch_count`): JPA는 INSERT에 모든 column을 넣으므로 DB 기본값이 쓰이지 않는다. entity의 초기값을 DB 기본값과 같게 두고, 같은지 test로 확인한다.
- 검토한 대안
  - 불변 record는 그대로 두고 entity로 옮겨 담기 (지난 대화의 (가)): JPA의 dirty checking을 쓰지 못하고 변환 code만 는다. JPA를 쓰는 의미가 작다.
  - 전부 JPA (집계도 JPQL·QueryDSL): 상태별 대수·기간 집계·`FULL JOIN` 대조·TimescaleDB 함수는 결국 native SQL이 필요하다. QueryDSL은 library와 code 생성 단계가 늘어난다.
  - MyBatis로 SQL 쪽 담당: 국내 SI에서 많이 쓰지만 XML mapper가 늘고, 이 project의 집계 SQL 양에는 `JdbcClient`로 충분하다.
- 감수한 점
  - PR #52의 상태 계산 code와 test(60여 개)를 entity 방식으로 다시 쓴다. mes-api 3번째 PR이 그만큼 늦어진다.
  - Hibernate가 SQL을 만들고 실행 시점을 정하므로, "message 1개 = transaction 1개, 실패하면 다시 받기"(D-28 4번)가 지켜지는지 test로 확인해야 한다 (실행되는 SQL이 code에 보이지 않는다).
  - 같은 module에 DB 접근 방식이 두 가지라, 읽는 사람이 둘 다 알아야 한다. 위 1·3번 기준을 `mes-api/README.md`에 적는다.
- 확인 방법: 구현 PR에서 (1) entity method와 online 계산의 단위 test (기존 test의 경우를 모두 옮김), (2) `ddl-auto: validate`로 기동하는 DB test, (3) DB 기본값과 entity 초기값이 같은지 test, (4) PR #55 때와 같은 Docker 확인 (simulator 재시작, mes-api·DB 중지 뒤 실적 일치, 고장 1구간).

### D-30 simulator warm 재시작의 세부: 저장 시점·저장 내용·실패 처리 (2026-12-15) — 저장 시점은 확정(사람), 나머지는 제안 (설계 PR merge로 확정)
- 상황: D-26이 warm 재시작의 세부를 설계 PR로 미뤘다. simulator code를 읽어 보니 **언제 저장하느냐**가 결과를 좌우한다. 바깥(gateway를 거쳐 MES·ingest)이 이미 본 것보다 오래된 상태로 복원하면 세 가지가 깨진다.
  (1) 저장 뒤에 투입한 차가 복원한 line에는 없는데, MES는 그 차를 `LAUNCHED`로 두고 `boot_id`가 같아 되돌리지 않으므로 그 차가 영원히 끝나지 않는다.
  (2) `UnitSeq`가 gateway의 `acked`보다 작아져 gateway가 새 launch·unit event를 건너뛴다.
  (3) 설비 `seq`가 되돌아가 gateway가 한동안 telemetry를 발행하지 않는다.
  mes-api와 gateway는 `boot_id`가 같으면 연결만 끊겼던 것으로 보고 이어 가므로(mes-api는 dispatch만 다시 발행하고 비가동을 닫지 않는다, gateway는 `seq`·`acked`·status 기준을 유지한다) 고칠 곳은 simulator뿐이다.
- 결정 (사람, 2026-12-15): **tick마다 저장한다.** 정상 종료 때만 저장하는 방식(아래 대안)과 비교해 골랐다. 갑자기 죽어도 warm 재시작이 되는 것이 실제 PLC 보존 memory와 같기 때문이다.
- 제안 (AI, spec §1 "simulator 재시작과 상태 보존")
  1. **저장 순서**: tick 계산 → 상태 file 저장 → OPC UA 변수 쓰기. method(`ApplyDispatch`, `InjectFault`, `Repair`)는 상태를 바꾸면 결과를 돌려주기 전에 저장한다. 그래서 바깥이 본 것은 언제나 file에 이미 있다. 저장과 쓰기 사이에 죽으면 바깥이 못 본 tick 하나가 복원되는데, 그 tick의 event는 unit buffer에 있어 gateway가 가져가고 telemetry 1건만 빈다.
  2. **저장 내용**: `boot_id`, 설비별 상태(차·진행률·그 차에 들인 작업 시간·열화·counter·`seq`·난수 상태. 작업 시간은 cycle time 계산에 쓰이고 열화가 도중에 바뀌면 진행률로 역산할 수 없다, Codex review PR #58), buffer의 차, free-run 순번, 이 기동의 dispatch 목록과 투입 기억, `UnitSeq`와 unit buffer. 형식 version·설비 구성·`SIM_SPEED`도 넣어 읽을 때 비교한다. 형식은 JSON 1개.
  3. **깨지지 않게 쓰기**: 임시 file에 쓰고 `fsync` → `os.replace`, Linux에서는 folder도 `fsync`.
  4. **저장 실패**: 상태 file을 지워 다음 재시작을 cold start로 만든다(MES가 재공을 맞춘다). 생산은 계속하고 다음 tick에 다시 저장한다. 지우기도 실패하면 error log만 남기고 계속한다.
  5. **읽기 실패·불일치**: 깨진 file, 형식 version·설비 구성·`SIM_SPEED`가 다르면 cold start하고 file을 `.broken`으로 남긴다.
  6. **꺼져 있던 시간**: line은 멈춰 있던 것으로 본다. 켜진 뒤 첫 tick은 평소 길이만 진행한다. 고장 중이던 설비는 계속 `DOWN`이고 MES 비가동도 이어진다.
  7. **투입 기억을 최근 1000개로 묶는다**: 지금은 기동 동안 모두 기억해 커지기만 한다. warm 재시작으로 기동이 길어지면 저장 file이 계속 커진다. MES가 반영하지 않은 투입은 dispatch 목록 길이(`MES_SEQUENCE_WINDOW`, 기본 20) 정도를 넘지 않으므로 1000이면 충분하다.
  8. **cold start 방법과 설정**: 상태 file이 없으면 cold start. 일부러 할 때는 simulator를 멈추고 `python -m simulator.state discard`로 지운 뒤 켠다. `SIM_STATE_FILE` 기본값은 빈 값(저장 안 함), compose는 named volume `simulator-state`에 둔다. `docker compose down -v`는 DB와 함께 상태 file도 지우므로 둘이 어긋나지 않는다.
- 이유
  - 1번 순서가 위 세 문제를 원리상 없앤다. 주기 저장이나 종료 때 저장은 "바깥이 본 것 ≤ file"을 지킬 수 없거나(주기), 갑자기 죽을 때 warm 재시작을 포기한다(종료 때).
  - 4번: 오래된 file로 warm 재시작하면 위 세 문제가 생기지만, cold start는 이미 구현된 MES 재동기화(D-25)로 맞는다. 모르는 상태보다 빈 상태가 안전하다.
  - 5번의 `SIM_SPEED` 비교: 배속이 바뀌면 새 기동이 되어 OEE를 기동 단위로 나눠 계산할 수 있다 (spec §6 OEE).
  - 6번: 전원이 꺼진 실제 line도 멈춰 있다. 꺼진 시간만큼 한꺼번에 진행하면 그동안 나왔어야 할 event가 켜지는 순간 몰려 나온다.
  - 8번: DB만 지우고 상태 file이 남으면, 새 MES가 `U000000001`부터 다시 번호를 매기는데 simulator는 그 ID를 이미 투입한 것으로 기억해 투입하지 않는다. 같은 compose project의 volume이라 `down -v`가 둘을 함께 지운다.
- 검토한 대안
  - 정상 종료(SIGTERM) 때만 저장하고 시작할 때 읽은 뒤 지우기 (사람이 고르지 않음): 구현이 가장 작고, 갑자기 죽으면 file이 없어 cold start가 되므로 틀린 상태로 복원할 일이 없다. 갑자기 죽은 경우는 현업 PLC와 다르게 재공이 사라진다.
  - N초마다 저장: 저장 사이에 바깥으로 나간 투입·실적이 있으면 위 세 문제가 그대로 생긴다.
  - 변경 기록(journal)과 가끔 전체 저장: 쓰는 양이 작지만 복원 logic이 커진다. 상태가 약 0.3 MB라 필요 없다.
  - 저장 형식 pickle: Python version·class 이름이 바뀌면 읽지 못하고, 사람이 file을 열어 볼 수 없다. SQLite: 한 덩어리 상태를 통째로 바꾸는 데는 과하다.
  - 저장 실패 때 process 종료: 다시 뜰 때 오래된 file로 warm 재시작해 위 문제가 생긴다.
  - cold start를 환경변수(`SIM_START=cold`)로: container 설정에 남아 그 뒤의 모든 재시작이 cold start가 된다. MQTT `cmd`로 cold 재시작: gateway·cmd payload까지 바뀌어 여러 module 작업이 된다.
- 감수한 점
  - tick(실제 1초)마다 약 0.3 MB를 쓰고 `fsync`한다. 구현 PR에서 저장 시간을 재서 적는다 (기준: 평균 50 ms 이하).
  - 저장도 지우기도 실패하는 상태에서 재시작하면 오래된 상태로 복원될 수 있다.
  - `SIM_SPEED`를 바꾸면 재공이 사라진다 (cold start).
  - 투입 기억을 1000개로 묶었으므로 `MES_SEQUENCE_WINDOW`를 수백 대로 올리면 함께 올려야 한다.
- 구현에서 더한 세부 (AI 제안, [PR #60](https://github.com/pyosjung/Mini-SDF/pull/60) merge로 반영): 정상 종료(SIGTERM) 때 마지막 tick을 쓴 뒤 1초 기다렸다 OPC UA server를 닫는다. Docker 확인에서 gateway가 아직 읽지 않은 마지막 tick의 telemetry가 종료와 함께 사라져 ingest가 `seq` 누락 경고를 남기는 것을 찾았다 (cold start만 할 때는 `seq`가 1로 돌아가 보이지 않았다). SIGKILL에서는 막을 수 없어 spec §1에 한계로 적었다. 검토한 대안: 마지막 몇 tick의 telemetry를 unit buffer처럼 쌓아 두고 gateway가 가져가게 하기 — gateway·OPC UA 주소 공간까지 바뀌는 여러 module 작업이라 1~2건 손실에 비해 과하다.
- 확인 방법 (구현 PR)
  - 단위 test: 저장 → 복원한 line과 원래 line에 같은 tick을 주면 같은 telemetry·event가 나온다 (난수 상태 포함, 설비 고장 중·차를 든 채 `BLOCKED`·buffer가 찬 상태 포함). 열화가 진행되는 설비가 차를 작업하던 중에 저장 → 복원한 뒤 그 차가 끝날 때의 `cycle_time_s`가 원래 line과 같다. 깨진 JSON·필수 값 없음·형식 version·설비 구성·`SIM_SPEED` 불일치 → cold start와 `.broken`. 저장 실패 → file 삭제. tick에서 OPC UA 쓰기보다 저장이 먼저. 투입 기억 1000개 경계(1000번째는 기억, 1001번째에서 가장 오래된 것이 빠짐). unit buffer가 가득 찬 상태 복원.
  - Docker (`msdf-prtest`): (1) 10대 하달 → 생산 중 `docker compose restart simulator` → `boot_id` 그대로, 모든 차 `relaunch_count = 0`, 작업지시별 GOOD+NG = 10, ingest와 MES 실적 일치, gateway·ingest log에 seq 재시작·누락 경고 없음. (2) 생산 중 `docker compose kill simulator`(SIGKILL) 뒤 `start` → (1)과 같은 결과. (3) ASSY-02 고장으로 `DOWN` 중 재시작 → 켜진 뒤에도 `DOWN`, `downtime` 열린 1행 유지 → `repair` → 닫힌 1행, `end_estimated = false`. (4) 지우기 명령으로 cold start → 새 `boot_id`, 재공 `relaunch_count = 1`, GOOD+NG = 10. (5) 상태 file을 깨뜨리고 재시작 → cold start, `.broken` 남음. (6) tick 저장 시간 평균·최대.

### D-31 수직 slice: `GET /api/equipment` 형식과 dashboard "line 현황" 화면의 구성·갱신 방식 (2026-12-16) — 확정 (설계 PR #61 merge로)
- 상황: roadmap 2주차의 수직 slice(mes-api 조회 endpoint 1개 + dashboard 화면 1개)를 시작하려 했다. 기술 stack은 React + TypeScript로 정해져 있지만(roadmap), 다음이 정해지지 않았다.
  `GET /api/equipment`의 응답 field, "현재 상태"가 낡았는지 누가 어떻게 판단하는지, 화면이 mes-api를 어떻게 부르는지(다른 origin이면 CORS가 필요), 얼마나 자주 갱신하는지, 실패했을 때 화면이 어떻게 보이는지, Docker로 어떻게 띄우는지.
- 제안 (AI, spec §6 "설비 현재 상태", §7)
  1. **응답 형식**: `{as_of, stale_after_s, equipment: [...]}`. 설비마다 기준정보(code·이름·공정·기준 cycle)와 가장 최근 telemetry 1행(`current`, 없으면 `null`), 낡음 여부 `stale`. 순서는 line 순서.
  2. **낡음 판단은 mes-api가 한다**: `as_of − current.ts > MES_EQUIPMENT_STALE_S`(기본 10초)이면 `stale`. 경계값(정확히 10초)은 낡지 않음.
  3. **같은 origin**: dashboard container의 nginx가 정적 file을 내보내고 `/api/`를 mes-api로 넘긴다. host port 3000.
  4. **2초 polling**: 앞 요청이 끝난 뒤 2초 기다려 다음 요청, 요청당 5초 제한. 실패하면 마지막 화면을 흐리게 두고 위에 실패 띠.
  5. **build·test**: Vite, UI library 없음, Vitest로 순수 함수(상태 표시, 마지막 수신 표기, 연속 실패 수) 단위 test, CI에 typecheck·test 추가.
  6. **진동·온도의 경고 색은 넣지 않는다**: 기준은 ingest Rule(§3)에만 두고, 3주차 alarm 화면에서 `alarm` table로 보여 준다.
- 이유
  - 1·2번: 브라우저가 `now − ts`로 계산하면 사람 PC 시계가 server와 몇 초만 달라도 "연결 끊김"이 잘못 뜬다. server 시각(`as_of`)을 함께 주면 화면은 응답 안의 두 시각만 빼면 된다. 기준값을 응답에 넣어 화면과 server가 다른 숫자를 쓸 일이 없다.
  - 10초: telemetry는 1초마다 온다. gateway 재연결(1초)·ingest의 DB 일괄 저장 지연으로 몇 초는 늦을 수 있어 그보다 넉넉하고, 사람이 고장을 알아차려야 하는 시간보다는 짧다.
  - `status`를 "마지막 telemetry"에서 읽는 것은 spec §6 표에 이미 있던 기준이다. MES `downtime`은 고장 구간 기록이라 대기 이유·진동이 없다.
  - 3번: 실제 배포에서도 화면과 API를 한 주소 뒤에 두는 방식이 흔하다. CORS를 열면 mes-api에 허용 origin 설정이 생기고, port가 바뀔 때마다 고쳐야 한다.
  - 4번: 수직 slice의 목표는 "DB → API → 화면"이 끝까지 이어지는 것이다. 실시간 연결(WebSocket/MQTT)은 roadmap 작업 배정에서 따로 고위험(1, 2)으로 둔 3주차 작업이라 여기서 정하지 않는다. 설비 8행·SQL 1개라 2초 polling의 부하는 무시할 만하고, telemetry가 1초 주기라 화면 지연은 최대 약 3초다. 앞 요청이 끝난 뒤 기다리는 방식은 mes-api가 느릴 때 요청이 겹겹이 쌓이지 않는다.
  - 5번: 화면 1개에 UI library(MUI 등)를 넣으면 배울 것과 bundle만 커진다. 3주차 chart가 필요해지면 그때 고른다.
- 검토한 대안
  - mes-api에 CORS 허용 + dashboard를 별도 port의 정적 server로: 위 3번 이유로 고르지 않음.
  - Grafana로 화면 만들기: 빠르지만 roadmap의 목표 직무 기술(React)과 다르고, 3주차 MES 입력 화면(불량 분류·비가동 사유)을 만들 수 없다. Grafana는 확장 track의 monitoring 용도로 남긴다.
  - Next.js: server rendering이 필요 없다. 정적 file로 충분하다.
  - 지금 Server-Sent Events로 실시간: 3주차 실시간 설계와 겹친다. 그때 polling을 바꾸면 화면 component는 그대로 쓴다 (data를 받는 부분만 교체).
  - `stale`을 브라우저에서 계산: 위 1·2번 이유(시계 차이).
  - 응답을 설비 배열만으로: 기준 시각과 기준값을 넣을 곳이 없다.
- 감수한 점
  - polling이라 화면이 최대 약 3초 늦다. 3주차 실시간 연결로 줄인다.
  - `as_of`(mes-api 시계)와 `ts`(simulator 시계)는 같은 host의 container라 같다고 본다. 다른 machine에 나눠 띄우면 시계 차이만큼 틀린다.
  - `VITE_POLL_INTERVAL_MS`는 build할 때 정해져 바꾸려면 다시 build해야 한다.
- 작업 나누기 (제안)
  - mes-api `GET /api/equipment` + springdoc·OpenAPI 계약 file: 형식이 여기서 정해지고 한 module만 고치므로 저위험 → Codex (`docs/tasks/codex-mes-equipment-api.md`).
  - dashboard 새 module + compose·prtest·CI·AGENTS.md: 여러 곳을 고치고 새 module의 틀을 정하므로 고위험(2) → Claude. API PR이 merge된 뒤 Docker로 확인한다.
