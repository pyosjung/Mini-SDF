# Mini-SDF roadmap (확정 기획)

## 목적
여러 회사의 smart factory 직무에 지원하기 위한 신입 portfolio project. 특정 회사 전용이 아니다.

- 대상 직무: MES/backend, 설비연동(OT), data/AI, digital twin
- 참고 자료: 국내 MES·smart factory 채용 공고 keyword, smart factory solution 업체의 제품 구성(IoT platform → MES → 공장 BI → 예지보전 → AI Agent)
- 조건: 4주 안에 MVP, 이후 직무별로 확장

## 기술 stack과 선택 이유

| 영역 | 선택 | 이유 |
|---|---|---|
| simulator·gateway·PHM·AI | Python | data·AI library, 빠른 구현 |
| MES API | Java 21 + Spring Boot 3 | MES·SI 공고에서 가장 많이 요구하는 server stack |
| 설비 통신 | OPC UA (asyncua) | 설비 연동 공고의 필수 keyword |
| messaging | MQTT, UNS 구조 | 설비 data hub의 업계 표준 pattern |
| DB | PostgreSQL + TimescaleDB | 기준정보(관계형)와 시계열을 한 DB에서 SQL로 |
| front | React + TypeScript | 실시간 dashboard |
| infra | Docker Compose, GitHub Actions | 한 번에 실행, CI/CD 우대사항 대응 |

세부 결정 이유는 `docs/decisions.md`(AI 작성, 사람 검토)에 기록한다.

## architecture

```
[가상 설비 (OPC UA server)] --OPC UA--> [gateway] --MQTT(UNS)--> [ingest + Rule alarm] --> [PostgreSQL/TimescaleDB]
                                                                                              │
              [mes-api (Spring Boot)] ── 계획·지시·실적·불량·비가동 ───────────────────────────┤
              [phm] ── 이상 탐지 → alarm ──────────────────────────────────────────────────────┤
              [brain] ── 자연어 → SQL(읽기 전용) → 답변 ───────────────────────────────────────┘
                                   │
                         [dashboard (React)] 실시간 상태·OEE·alarm
```

### UNS topic (ISA-95 계층: site / 영역 / line / 설비)
`msdf/plant1/{area}/line1/{equipment}/{telemetry|status|unit|cmd|alarm}`, 설비 밖 message는 `msdf/plant1/mes/...`, `msdf/plant1/sys/...`
예) `msdf/plant1/assy/line1/ASSY-02/telemetry`
확정 형식과 topic별 발행자·QoS·retain은 `docs/spec.md` §2 (D-15).

## MVP 범위 (7개)
1. line simulator (8개 설비, buffer가 있는 line 흐름, 작업지시 하달·대 단위 실적, 고장 주입)
2. OPC UA gateway + UNS topic
3. 수집·Rule alarm
4. Spring Boot MES API
5. 실시간 dashboard
6. PHM 이상 탐지 (Rule alarm보다 먼저 감지)
7. SD Brain-lite (자연어 질의, 평가 set·guardrail 포함)

## 4주 일정

| 주차 | 내용 | 상태 | 계획 완료 | 실제 완료 |
|---|---|---|---|---|
| 1주 | simulator·MQTT 수집·DB schema | 완료 | 12-08 | 12-08 |
| 1주 | CI(pytest·ruff, D-16), UNS topic 전환 + line 흐름·작업지시 하달(D-13~15), OPC UA server + gateway, Docker 통합 검증 | 완료 | 12-14 | 12-09 |
| 2주 | **MES 설계 PR 먼저** (API 계약, 차 1대 단위 투입 지시 D-21, 비가동·집계·상태 전이, OEE table D-23) → 차 1대 단위 투입 지시 구현 → simulator warm 재시작 (D-26, 밀리면 3주차) → **수직 slice**: mes-api 조회 endpoint 1개 + dashboard 화면 1개 → Spring Boot MES API (계획·지시·실적·불량·비가동) + test | 진행 중 | 12-21 | |
| 3주 | dashboard (실시간·alarm) + OEE 계산·화면과 simulator loss model (D-23), PHM 설계(회전 기계 설비 추가, D-24) + 이상 탐지, 주 끝에 brain 얇은 질의 1개 (자연어 → SQL → 답) | | 12-28 | |
| 4주 | SD Brain-lite 완성 + 평가 set, 시연 영상, README 정리 | | 01-04 | |

- 상태 열은 주차 단위로 `완료`/`진행 중`/빈칸만 쓴다. module별 세부 진행은 `docs/spec.md` §5가 원본이다.
- 계획 완료일은 초안이다 (사람이 조정). 주차가 끝나면 실제 완료일을 적고, 하루 넘게 밀리면 원인을 session 요약에 남긴다.
- 일정이 밀리면 D-22 순서로 미룬다: Codex review 대응 자동화 → simulator warm 재시작(3주차로) → wiki 확장(최소 용어집은 유지) → PHM 고도화(단순 기준선은 유지) → OEE.
- 수직 slice: module을 층별로 차례로 완성하면 통합 위험이 4주차에 몰린다. 얇아도 끝까지 이어지는 흐름을 먼저 만들고 깊이를 더한다. brain은 LLM 제공자·guardrail 결정이 필요해 3주차 끝으로 둔다.

- 4주차에 (CI는 1주차로 당겼고, 이것만 남음): Codex review 대응 자동화 — Codex가 PR에 review를 남기면 GitHub Actions(claude-code-action)가 Claude를 실행해 같은 branch에서 수정·push·`@codex review` 재요청.
  인증은 구독 token(`claude setup-token` → 저장소 Secret `CLAUDE_CODE_OAUTH_TOKEN`)을 먼저 시도하고, 인증 오류(claude-code-action issue #1281)가 나면 API key를 검토한다.
  PR당 수정 횟수 상한(예: 5회)을 두고 넘으면 멈춰 사람에게 알린다. merge는 사람만 한다. gh token의 Workflows 권한은 1주차 CI PR 때 추가한다.
  그 전까지는 session 시작 hook(`scripts/pr_status.py`)이 열린 PR의 Codex review 상태를 알려 준다.

## 작업 배정 (초안, 사람이 조정)
판정은 `AGENTS.md`의 위험도 판정 checklist 번호(1 새 결정, 2 여러 module, 3 장애·동시성, 4 schema·payload, 5 보안·guardrail)를 따른다.

| 작업 | 판정 | 담당 |
|---|---|---|
| UNS topic 전환 + line 흐름·작업지시 하달 (simulator·ingest·db) | 고위험 (2, 3, 4) | Claude |
| OPC UA server + gateway | 고위험 (1, 2, 3) | Claude |
| MES entity·CRUD API (계획·지시·실적·불량·비가동) | 저위험 (spec에 table이 있음) | Codex |
| MES 작업지시 하달: 차 1대 단위 투입 지시 (D-21, simulator·gateway·ingest·mes-api) | 고위험 (1, 2, 3, 4) | Claude |
| 작업지시 상태 전이·실적 집계 규칙 | 고위험 (1, 3) | Claude |
| dashboard 화면 component (기존 pattern) | 저위험 | Codex |
| dashboard 실시간 연결 (WebSocket/MQTT) | 고위험 (1, 2) | Claude |
| OEE 계산 + simulator loss model (D-23) | 고위험 (1, 2, 4) | Claude |
| PHM 이상 탐지 + 회전 기계 설비 추가 (D-24) | 고위험 (1, 2, 4) | Claude |
| simulator warm 재시작 (D-26, 설계 PR 먼저) | 고위험 (1, 3) | Claude |
| brain 자연어→SQL + guardrail | 고위험 (1, 5) | Claude |
| brain 평가 set 문항, README | 저위험 | Codex |
| CI 설정 (D-16, 1주차) | 저위험 | Claude (Codex review) |

MES API 목록·상태 전이·투입 순서는 spec.md §6(D-25)에 있다. 요청·응답 field의 세부는 구현 PR의 OpenAPI 계약 file(`docs/api/openapi.json`)로 정한다.

## 확장 track (MVP 후, 지원 직무에 맞춰 1~2개 선택)
- MES/backend: LOT·serial 추적, 작업지시 상태머신, SPC 관리도
- 설비연동(OT): Modbus TCP adapter, C# 설비 client, OPC UA 보안(인증서), Node-RED로 OPC UA 연동 흐름 만들기 (사람이 "나중에 해 볼 것"으로 정함, 2026-12-09)
- data/AI: Kafka streaming, 잔여수명(RUL) 예측, 고장보고서 RAG
- digital twin: SimPy line simulation(what-if), Three.js 3D 상태 view
- 공통: Kubernetes(kind) 배포, Prometheus/Grafana monitoring
- 공통(무손실 수집): QoS 1 + persistent session + manual ack — ingest가 죽어도 수신 queue data까지 보존 (현재는 spool로 DB 장애만 대비)
- 공통(고가용성): MQTT broker cluster(EMQX 등, Mosquitto는 cluster 미지원)로 이중화 — broker 1대 장애 시에도 수집 유지
- 개발 도구(AI 협업): herdr(terminal에서 여러 AI agent를 나란히 띄우고 상태 표시) — Codex가 local에서 단순 구현을 맡아 Claude와 동시에 작업할 때 도입 검토. git worktree로 작업 folder를 나누고, 상태 확인 용도로만 쓴다(agent끼리 직접 지시는 쓰지 않음, 설계 결정·merge는 사람). Windows는 일부 기능이 Linux·macOS와 다름
