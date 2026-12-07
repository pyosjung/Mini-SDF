# Mini-SDF — AI 기반 미니 소프트웨어 정의 공장

가상 자동차 조립라인(차체·도장·의장)의 설비 데이터를 MQTT로 수집하고, MES·실시간 대시보드·예지보전 AI·
자연어 질의 에이전트까지 연결하는 개인 프로젝트입니다.

## 산업 솔루션 구성과의 대응

| 일반적인 스마트팩토리 구성 | 이 프로젝트 모듈 | 상태 |
|---|---|---|
| IoT 플랫폼 (디바이스 연결, Rule 알람) | `simulator`, `ingest` | ✅ 1주차 |
| MES (계획·지시·실적·품질) | `mes-api` | 2주차 |
| 공장 BI (실시간 모니터링, PUSH) | `dashboard` | 2주차 |
| CMS/PHM (설비 예지보전) | `phm` | 3주차 |
| AI Agent (자연어 → SQL) | `brain` | 3주차 |

## 아키텍처

```
[Line Simulator] --MQTT--> [Mosquitto] --> [Ingest + Rule Engine] --> [PostgreSQL/TimescaleDB]
  8개 설비, 1초 주기                              │ 알람 → factory/alarms
  고장 주입(진동 상승 → 정지)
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
- [docs/spec.md](docs/spec.md) — 토픽, payload, Rule, 스키마 (모든 모듈의 공통 계약)
- [docs/decisions.md](docs/decisions.md) — 설계 결정과 이유 (사람이 직접 작성)
- [docs/ai-log.md](docs/ai-log.md) — AI가 틀린 점과 검증 방법
- [docs/sessions/](docs/sessions/) — AI와의 대화별 요약 (AI 초안 → 사람 확인)
- [CLAUDE.md](CLAUDE.md) / [AGENTS.md](AGENTS.md) — AI 에이전트 작업 규칙
