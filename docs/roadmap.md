# Mini-SDF 로드맵 (확정 기획)

## 목적
여러 회사의 스마트팩토리 직무에 지원하기 위한 신입 포트폴리오 프로젝트. 특정 회사 전용이 아니다.

- 대상 직무: MES/백엔드, 설비연동(OT), 데이터/AI, 디지털트윈
- 참고 자료: 국내 MES·스마트팩토리 채용 공고 키워드, 스마트팩토리 솔루션 업체의 제품 구성(IoT 플랫폼 → MES → 공장 BI → 예지보전 → AI Agent)
- 조건: 4주 안에 MVP, 이후 직무별로 확장

## 기술 스택과 선택 이유

| 영역 | 선택 | 이유 |
|---|---|---|
| 시뮬레이터·게이트웨이·PHM·AI | Python | 데이터·AI 라이브러리, 빠른 구현 |
| MES API | Java 21 + Spring Boot 3 | MES·SI 공고에서 가장 많이 요구하는 서버 스택 |
| 설비 통신 | OPC UA (asyncua) | 설비 연동 공고의 필수 키워드 |
| 메시징 | MQTT, UNS 구조 | 설비 데이터 허브의 업계 표준 패턴 |
| DB | PostgreSQL + TimescaleDB | 기준정보(관계형)와 시계열을 한 DB에서 SQL로 |
| 프론트 | React + TypeScript | 실시간 대시보드 |
| 인프라 | Docker Compose, GitHub Actions | 한 번에 실행, CI/CD 우대사항 대응 |

세부 결정 이유는 `docs/decisions.md`(AI 작성, 사람 검토)에 기록한다.

## 아키텍처

```
[가상 설비 (OPC UA 서버)] --OPC UA--> [gateway] --MQTT(UNS)--> [ingest + Rule 알람] --> [PostgreSQL/TimescaleDB]
                                                                                              │
              [mes-api (Spring Boot)] ── 계획·지시·실적·불량·비가동 ───────────────────────────┤
              [phm] ── 이상 탐지 → 알람 ──────────────────────────────────────────────────────┤
              [brain] ── 자연어 → SQL(읽기 전용) → 답변 ───────────────────────────────────────┘
                                   │
                         [dashboard (React)] 실시간 상태·OEE·알람
```

### UNS 토픽 (ISA-95 계층: 사이트 / 영역 / 라인 / 설비)
`msdf/plant1/{area}/line1/{equipment}/{telemetry|status|unit|cmd|alarm}`, 설비 밖 메시지는 `msdf/plant1/mes/...`, `msdf/plant1/sys/...`
예) `msdf/plant1/assy/line1/ASSY-02/telemetry`
확정 형식과 토픽별 발행자·QoS·retain은 `docs/spec.md` §2 (D-15).

## MVP 범위 (7개)
1. 라인 시뮬레이터 (8개 설비, 버퍼가 있는 라인 흐름, 작업지시 하달·대 단위 실적, 고장 주입)
2. OPC UA 게이트웨이 + UNS 토픽
3. 수집·Rule 알람
4. Spring Boot MES API
5. 실시간 대시보드
6. PHM 이상 탐지 (Rule 알람보다 먼저 감지)
7. SD Brain-lite (자연어 질의, 평가셋·가드레일 포함)

## 4주 일정

| 주차 | 내용 | 상태 | 계획 완료 | 실제 완료 |
|---|---|---|---|---|
| 1주 | 시뮬레이터·MQTT 수집·DB 스키마 | 완료 | 12-08 | 12-08 |
| 1주 | CI(pytest·ruff, D-16), UNS 토픽 전환 + 라인 흐름·작업지시 하달(D-13~15), OPC UA 서버 + gateway, Docker 통합 검증 | 완료 | 12-14 | 12-09 |
| 2주 | **MES 설계 PR 먼저** (API 계약, 차 1대 단위 투입 지시 D-21, 비가동·집계·상태 전이, OEE 테이블 D-23) → 차 1대 단위 투입 지시 구현 → 시뮬레이터 웜 재시작 (D-26, 밀리면 3주차) → **수직 슬라이스**: mes-api 조회 엔드포인트 1개 + 대시보드 화면 1개 → Spring Boot MES API (계획·지시·실적·불량·비가동) + 테스트 | 진행 중 | 12-21 | |
| 3주 | 대시보드 (실시간·알람) + OEE 계산·화면과 시뮬레이터 로스 모델 (D-23), PHM 설계(회전 기계 설비 추가, D-24) + 이상 탐지, 주 끝에 brain 얇은 질의 1개 (자연어 → SQL → 답) | | 12-28 | |
| 4주 | SD Brain-lite 완성 + 평가셋, 시연 영상, README 정리 | | 01-04 | |

- 상태 열은 주차 단위로 `완료`/`진행 중`/빈칸만 쓴다. 모듈별 세부 진행은 `docs/spec.md` §5가 원본이다.
- 계획 완료일은 초안이다 (사람이 조정). 주차가 끝나면 실제 완료일을 적고, 하루 넘게 밀리면 원인을 세션 요약에 남긴다.
- 일정이 밀리면 D-22 순서로 미룬다: Codex 리뷰 대응 자동화 → 시뮬레이터 웜 재시작(3주차로) → 위키 확장(최소 용어집은 유지) → PHM 고도화(단순 기준선은 유지) → OEE.
- 수직 슬라이스: 모듈을 층별로 차례로 완성하면 통합 위험이 4주차에 몰린다. 얇아도 끝까지 이어지는 흐름을 먼저 만들고 깊이를 더한다. brain은 LLM 제공자·가드레일 결정이 필요해 3주차 끝으로 둔다.

- 4주차에 (CI는 1주차로 당겼고, 이것만 남음): Codex 리뷰 대응 자동화 — Codex가 PR에 리뷰를 남기면 GitHub Actions(claude-code-action)가 Claude를 실행해 같은 브랜치에서 수정·push·`@codex review` 재요청.
  인증은 구독 토큰(`claude setup-token` → 저장소 Secret `CLAUDE_CODE_OAUTH_TOKEN`)을 먼저 시도하고, 인증 오류(claude-code-action 이슈 #1281)가 나면 API 키를 검토한다.
  PR당 수정 횟수 상한(예: 5회)을 두고 넘으면 멈춰 사람에게 알린다. 머지는 사람만 한다. gh 토큰의 Workflows 권한은 1주차 CI PR 때 추가한다.
  그 전까지는 세션 시작 hook(`scripts/pr_status.py`)이 열린 PR의 Codex 리뷰 상태를 알려 준다.

## 작업 배정 (초안, 사람이 조정)
판정은 `AGENTS.md`의 위험도 판정 체크리스트 번호(1 새 결정, 2 여러 모듈, 3 장애·동시성, 4 스키마·payload, 5 보안·가드레일)를 따른다.

| 작업 | 판정 | 담당 |
|---|---|---|
| UNS 토픽 전환 + 라인 흐름·작업지시 하달 (simulator·ingest·db) | 고위험 (2, 3, 4) | Claude |
| OPC UA 서버 + gateway | 고위험 (1, 2, 3) | Claude |
| MES 엔티티·CRUD API (계획·지시·실적·불량·비가동) | 저위험 (spec에 테이블이 있음) | Codex |
| MES 작업지시 하달: 차 1대 단위 투입 지시 (D-21, simulator·gateway·ingest·mes-api) | 고위험 (1, 2, 3, 4) | Claude |
| 작업지시 상태 전이·실적 집계 규칙 | 고위험 (1, 3) | Claude |
| 대시보드 화면 컴포넌트 (기존 패턴) | 저위험 | Codex |
| 대시보드 실시간 연결 (WebSocket/MQTT) | 고위험 (1, 2) | Claude |
| OEE 계산 + 시뮬레이터 로스 모델 (D-23) | 고위험 (1, 2, 4) | Claude |
| PHM 이상 탐지 + 회전 기계 설비 추가 (D-24) | 고위험 (1, 2, 4) | Claude |
| 시뮬레이터 웜 재시작 (D-26, 설계 PR 먼저) | 고위험 (1, 3) | Claude |
| brain 자연어→SQL + 가드레일 | 고위험 (1, 5) | Claude |
| brain 평가셋 문항, README | 저위험 | Codex |
| CI 설정 (D-16, 1주차) | 저위험 | Claude (Codex 리뷰) |

MES API 목록·상태 전이·투입 순서는 spec.md §6(D-25)에 있다. 요청·응답 필드의 세부는 구현 PR의 OpenAPI 계약 파일(`docs/api/openapi.json`)로 정한다.

## 확장 트랙 (MVP 후, 지원 직무에 맞춰 1~2개 선택)
- MES/백엔드: LOT·시리얼 추적, 작업지시 상태머신, SPC 관리도
- 설비연동(OT): Modbus TCP 어댑터, C# 설비 클라이언트, OPC UA 보안(인증서), Node-RED로 OPC UA 연동 흐름 만들기 (사람이 "나중에 해 볼 것"으로 정함, 2026-12-09)
- 데이터/AI: Kafka 스트리밍, 잔여수명(RUL) 예측, 고장보고서 RAG
- 디지털트윈: SimPy 라인 시뮬레이션(what-if), Three.js 3D 상태 뷰
- 공통: Kubernetes(kind) 배포, Prometheus/Grafana 모니터링
- 공통(무손실 수집): QoS 1 + persistent session + manual ack — ingest가 죽어도 수신 큐 데이터까지 보존 (현재는 spool로 DB 장애만 대비)
- 공통(고가용성): MQTT 브로커 클러스터(EMQX 등, Mosquitto는 클러스터 미지원)로 이중화 — 브로커 1대 장애 시에도 수집 유지
- 개발 도구(AI 협업): herdr(터미널에서 여러 AI 에이전트를 나란히 띄우고 상태 표시) — Codex가 로컬에서 단순 구현을 맡아 Claude와 동시에 작업할 때 도입 검토. git worktree로 작업 폴더를 나누고, 상태 확인 용도로만 쓴다(에이전트끼리 직접 지시는 쓰지 않음, 설계 결정·머지는 사람). Windows는 일부 기능이 Linux·macOS와 다름
