# Mini-SDF — AI 기반 미니 소프트웨어 정의 공장

![Mini-SDF 개념 일러스트: 자동차 조립라인의 데이터가 관제 화면과 AI로 모이는 모습](docs/images/hero.png)

*생성형 AI로 만든 개념 이미지*

가상 자동차 조립라인(차체·도장·의장)의 설비 데이터를 MQTT로 수집하고, MES·실시간 대시보드·예지보전 AI·
자연어 질의 에이전트까지 연결하는 개인 프로젝트입니다.

## 산업 솔루션 구성과의 대응

| 일반적인 스마트팩토리 구성 | 이 프로젝트 모듈 | 기술 | 상태 |
|---|---|---|---|
| IoT 플랫폼 (설비 연결, Rule 알람) | `simulator`, `gateway`, `ingest` | Python, OPC UA, MQTT(UNS) | 1주차 일부 완료 |
| MES (계획·지시·실적·품질) | `mes-api` | Java Spring Boot | 2주차 |
| 공장 BI (실시간 모니터링, 알람) | `dashboard` | React + TS | 3주차 |
| 설비 예지보전 (CMS/PHM) | `phm` | Python, scikit-learn | 3주차 |
| AI Agent (자연어 → SQL) | `brain` | Python, LLM tool use | 4주차 |

전체 기획과 일정: [docs/roadmap.md](docs/roadmap.md)

## 아키텍처

```
현재(1주차):
[Line Simulator] --MQTT--> [Mosquitto] --> [Ingest + Rule Engine] --> [PostgreSQL/TimescaleDB]
  8개 설비, 1초 주기                              │ 알람 → factory/alarms
  고장 주입(진동 상승 → 정지)

목표(MVP):
[가상 설비(OPC UA 서버)] --OPC UA--> [gateway] --MQTT(UNS, ISA-95 토픽)--> [ingest] --> [DB]
                                         [mes-api(Spring)] [dashboard] [phm] [brain]
```

```mermaid
flowchart LR
    simulator["가상 설비<br/>simulator"] -->|MQTT| broker["MQTT 브로커<br/>Mosquitto"]
    broker --> ingest["수집 · Rule 알람<br/>ingest"]
    ingest --> db[("TimescaleDB")]
    ingest -->|알람 발행| alarms["factory/alarms"]

    opc["가상 설비의 OPC UA 서버<br/>(예정)"] -.->|OPC UA| gateway["gateway"]
    gateway -.->|MQTT · UNS| broker
    db -.- mes["생산관리<br/>mes-api"]
    db -.- phm["이상 탐지<br/>phm"]
    db -.- brain["자연어 질의<br/>brain"]
    alarms -.-> dashboard["실시간 상황판<br/>dashboard"]
    db -.- dashboard

    classDef planned fill:#eaeef2,stroke:#6e7781,color:#24292f,stroke-dasharray:5 3
    class opc,gateway,mes,phm,brain,dashboard planned
```

## 실행

```bash
cp .env.example .env          # POSTGRES_PASSWORD 변경
docker compose up --build

# 고장 주입: 약 3분 동안 진동이 오르다가 설비 정지
docker compose exec simulator python -m simulator.control fault ASSY-02
docker compose exec simulator python -m simulator.control repair ASSY-02

# 데이터 확인
docker compose exec db psql -U sdf -d sdf -c "SELECT equipment_code, count(*) FROM telemetry GROUP BY 1;"
docker compose exec db psql -U sdf -d sdf -c "SELECT ts, equipment_code, level, rule, value FROM alarm ORDER BY ts DESC LIMIT 10;"
```

## 테스트

```bash
pip install -r simulator/requirements.txt -r ingest/requirements.txt pytest ruff
python -m pytest
ruff check .
```

## 문서
- [docs/overview.md](docs/overview.md) — 처음 보는 사람을 위한 그림 설명서
- [docs/roadmap.md](docs/roadmap.md) — 확정 기획: 대상 직무, 기술 스택, MVP 범위, 일정, 확장 트랙
- [docs/spec.md](docs/spec.md) — 토픽, payload, Rule, 스키마 (모든 모듈의 공통 계약)
- [docs/decisions.md](docs/decisions.md) — 설계 결정과 이유 (사람이 직접 작성)
- [docs/ai-log.md](docs/ai-log.md) — AI가 틀린 점과 검증 방법
- [docs/sessions/](docs/sessions/) — AI와의 대화별 요약 (AI 초안 → 사람 확인)
- [docs/token-log.md](docs/token-log.md) — 세션별 토큰 사용 기록과 최적화 플레이북 (`python scripts/token_report.py`)
- [CLAUDE.md](CLAUDE.md) / [AGENTS.md](AGENTS.md) — AI 에이전트 작업 규칙
