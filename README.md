# Mini-SDF — AI 기반 mini software 정의 공장

![Mini-SDF 개념 illustration: 자동차 조립 line의 data가 관제 화면과 AI로 모이는 모습](docs/images/hero.png)

*생성형 AI로 만든 개념 image*

가상 자동차 조립 line(차체·도장·의장)의 설비 data를 MQTT로 수집하고, MES·실시간 dashboard·예지보전 AI·
자연어 질의 agent까지 연결하는 개인 portfolio project입니다.
사람이 기획·결정하고, AI 두 개(Claude Code, Codex)가 역할을 나눠 구현하고 서로 검증합니다.

> 진행 상황은 [docs/spec.md §5 module 소유](docs/spec.md#5-module-소유), 주차별 일정은 [docs/roadmap.md](docs/roadmap.md)에 있습니다.

## 산업 solution 구성과의 대응

| 일반적인 smart factory 구성 | 이 project module | 기술 |
|---|---|---|
| IoT platform (설비 연결, Rule alarm) | `simulator`, `gateway`, `ingest` | Python, OPC UA, MQTT(UNS) |
| MES (계획·지시·실적·품질) | `mes-api` | Java Spring Boot |
| 공장 BI (실시간 monitoring, alarm) | `dashboard` | React + TS |
| 설비 예지보전 (CMS/PHM) | `phm` | Python, scikit-learn |
| AI Agent (자연어 → SQL) | `brain` | Python, LLM tool use |

기획(대상 직무, 기술 선택 이유, MVP 범위): [docs/roadmap.md](docs/roadmap.md)

## architecture

```
목표 구성 (MVP):
[가상 설비(OPC UA server)] --OPC UA--> [gateway] --MQTT(UNS, ISA-95 topic)--> [ingest + Rule alarm] --> [PostgreSQL/TimescaleDB]
                                         [mes-api(Spring)] [dashboard] [phm] [brain]
```

![전체 구성도. 구현된 MQTT 수집 경로와 예정된 module](docs/images/fig1-architecture.svg)

*실선은 구현된 부분, 회색 점선은 예정된 부분입니다.*

## 가상 공장
3개 공정, 8개 설비로 된 자동차 조립 line입니다. 차가 차체 → 도장 → 의장 순서로 흐르고,
각 설비는 1초마다 상태(가동·대기·고장), 진동, 전류, 온도, cycle time, 양품·불량 누적 수를 보냅니다.
자세히: [simulator/README.md](simulator/README.md)

![line 배치. 차체·도장·의장 공정과 설비 8대](docs/images/fig2-line.svg)

## data 흐름과 alarm
설비 message를 ingest가 받아 Rule로 alarm을 판정하고, 1초 동안 모은 data를 DB에 한 번에 저장합니다.
alarm은 DB에 저장하고 MQTT로도 알립니다. 자세히: [ingest/README.md](ingest/README.md), 표 구성: [db/README.md](db/README.md)

![data 흐름. 1초 주기 전송, Rule 판정, 묶음 저장과 MQTT alarm](docs/images/fig3-dataflow.svg)

## 고장 주입
`fault` 명령을 보내면 bearing이 닳는 상황을 흉내 내 진동이 오르고, 진동 기준을 넘으면 `WARN` → `CRITICAL` alarm이 난 뒤 설비가 멈춥니다.
PHM(예지보전)의 목표는 **경고 alarm보다 먼저** 이상을 알아채는 것입니다. 단계별 수치: [simulator/README.md](simulator/README.md)

![고장 timeline. 진동 상승, alarm 기준과 PHM 감지 목표 구간](docs/images/fig4-fault.svg)

## data를 잃지 않는 장치
DB가 멈추면 data를 file(spool)에 보관했다가 복구 후 오래된 것부터 다시 저장합니다. message 순번(seq)으로 누락을,
Last Will로 program 끊김을 감지합니다. 남은 한계와 동작: [ingest/README.md](ingest/README.md),
Docker로 장애를 일으켜 확인한 과정: [docs/study/docker-test.md](docs/study/docker-test.md)

![DB 장애 scenario. spool 보관과 복구 후 순서대로 저장](docs/images/fig5-spool.svg)

## AI와 함께 만드는 방식
- 만든 AI가 아닌 **다른 AI가 검토**합니다 (Claude Code 구현은 Codex가, Codex 구현은 Claude Code가).
- 모든 변경은 PR로 올리고 **사람만 merge**합니다. 사람은 Docker로 직접 작동을 확인합니다.
- AI가 틀렸던 점과 어떻게 잡았는지는 [docs/ai-log.md](docs/ai-log.md)에 남깁니다. 작업 규칙: [AGENTS.md](AGENTS.md)

![작업 흐름. AI 교차 review와 사람의 Docker test 및 merge](docs/images/fig7-workflow.svg)

## 실행

```bash
cp .env.example .env          # POSTGRES_PASSWORD 변경
docker compose up --build

# 고장 주입: 약 3분 동안 진동이 오르다가 설비 정지
docker compose exec simulator python -m simulator.control fault ASSY-02
docker compose exec simulator python -m simulator.control repair ASSY-02

# data 확인
docker compose exec db psql -U sdf -d sdf -c "SELECT equipment_code, count(*) FROM telemetry GROUP BY 1;"
docker compose exec db psql -U sdf -d sdf -c "SELECT ts, equipment_code, level, rule, value FROM alarm ORDER BY ts DESC LIMIT 10;"
```

## test

```bash
pip install -r simulator/requirements.txt -r gateway/requirements.txt -r ingest/requirements.txt pytest ruff
python -m pytest
ruff check .
```

## 문서
- module 설명서 (code를 읽지 않고 동작 이해): [simulator](simulator/README.md) · [gateway](gateway/README.md) · [ingest](ingest/README.md) · [db](db/README.md)
- [docs/roadmap.md](docs/roadmap.md) — 확정 기획: 대상 직무, 기술 stack, MVP 범위, 일정, 확장 track
- [docs/spec.md](docs/spec.md) — topic, payload, Rule, schema (모든 module의 공통 계약), module별 진행 상황
- [docs/decisions.md](docs/decisions.md) — 설계 결정과 이유 (AI가 대화를 바탕으로 쓰고 사람이 검토·확정)
- [docs/ai-log.md](docs/ai-log.md) — AI가 틀린 점과 검증 방법
- [docs/human-guide.md](docs/human-guide.md) — 사람(project 주인)의 역할과 할 일
- [docs/sessions/](docs/sessions/) — AI와의 대화별 요약 (AI 초안 → 사람 확인)
- [docs/token-log.md](docs/token-log.md) — session별 token 사용 기록과 최적화 playbook (`python scripts/token_report.py`)
- [CLAUDE.md](CLAUDE.md) / [AGENTS.md](AGENTS.md) — AI agent 작업 규칙
