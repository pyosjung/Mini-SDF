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
`msdf/plant1/{area}/line1/{equipment}/{telemetry|status}`
예) `msdf/plant1/assy/line1/ASSY-02/telemetry`
확정 형식은 구현 시 `docs/spec.md`에 반영한다.

## MVP 범위 (7개)
1. 라인 시뮬레이터 (8개 설비, 고장 주입)
2. OPC UA 게이트웨이 + UNS 토픽
3. 수집·Rule 알람
4. Spring Boot MES API
5. 실시간 대시보드
6. PHM 이상 탐지 (Rule 알람보다 먼저 감지)
7. SD Brain-lite (자연어 질의, 평가셋·가드레일 포함)

## 4주 일정

| 주차 | 내용 | 상태 |
|---|---|---|
| 1주 | 시뮬레이터·MQTT 수집·DB 스키마 | 완료 |
| 1주 | UNS 토픽 전환, OPC UA 서버 + gateway, Docker 통합 검증 | 남음 |
| 2주 | Spring Boot MES API (계획·지시·실적·불량·비가동) + 테스트 | |
| 3주 | 대시보드 (실시간·알람) + PHM 이상 탐지 | |
| 4주 | SD Brain-lite + 평가셋, CI, 시연 영상, README 정리 | |

## 확장 트랙 (MVP 후, 지원 직무에 맞춰 1~2개 선택)
- MES/백엔드: LOT·시리얼 추적, 작업지시 상태머신, SPC 관리도
- 설비연동(OT): Modbus TCP 어댑터, C# 설비 클라이언트, OPC UA 보안(인증서)
- 데이터/AI: Kafka 스트리밍, 잔여수명(RUL) 예측, 고장보고서 RAG
- 디지털트윈: SimPy 라인 시뮬레이션(what-if), Three.js 3D 상태 뷰
- 공통: Kubernetes(kind) 배포, Prometheus/Grafana 모니터링
- 공통(무손실 수집): QoS 1 + persistent session + manual ack — ingest가 죽어도 수신 큐 데이터까지 보존 (현재는 spool로 DB 장애만 대비)
- 공통(고가용성): MQTT 브로커 클러스터(EMQX 등, Mosquitto는 클러스터 미지원)로 이중화 — 브로커 1대 장애 시에도 수집 유지
