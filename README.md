# Mini-SDF — AI 기반 미니 소프트웨어 정의 공장

![Mini-SDF 개념 일러스트: 자동차 조립라인의 데이터가 관제 화면과 AI로 모이는 모습](docs/images/hero.png)

*생성형 AI로 만든 개념 이미지*

가상 자동차 조립라인(차체·도장·의장)의 설비 데이터를 MQTT로 수집하고, MES·실시간 대시보드·예지보전 AI·
자연어 질의 에이전트까지 연결하는 개인 포트폴리오 프로젝트입니다.
사람이 기획·결정하고, AI 두 개(Claude Code, Codex)가 역할을 나눠 구현하고 서로 검증합니다.

> 진행 상황은 [docs/spec.md §5 모듈 소유](docs/spec.md#5-모듈-소유), 주차별 일정은 [docs/roadmap.md](docs/roadmap.md)에 있습니다.

## 산업 솔루션 구성과의 대응

| 일반적인 스마트팩토리 구성 | 이 프로젝트 모듈 | 기술 |
|---|---|---|
| IoT 플랫폼 (설비 연결, Rule 알람) | `simulator`, `gateway`, `ingest` | Python, OPC UA, MQTT(UNS) |
| MES (계획·지시·실적·품질) | `mes-api` | Java Spring Boot |
| 공장 BI (실시간 모니터링, 알람) | `dashboard` | React + TS |
| 설비 예지보전 (CMS/PHM) | `phm` | Python, scikit-learn |
| AI Agent (자연어 → SQL) | `brain` | Python, LLM tool use |

기획(대상 직무, 기술 선택 이유, MVP 범위): [docs/roadmap.md](docs/roadmap.md)

## 아키텍처

```
목표 구성 (MVP):
[가상 설비(OPC UA 서버)] --OPC UA--> [gateway] --MQTT(UNS, ISA-95 토픽)--> [ingest + Rule 알람] --> [PostgreSQL/TimescaleDB]
                                         [mes-api(Spring)] [dashboard] [phm] [brain]
```

![전체 구성도. 구현된 MQTT 수집 경로와 예정된 모듈](docs/images/fig1-architecture.svg)

*실선은 구현된 부분, 회색 점선은 예정된 부분입니다.*

## 가상 공장
3개 공정, 8개 설비로 된 자동차 조립라인입니다. 차가 차체 → 도장 → 의장 순서로 흐르고,
각 설비는 1초마다 상태(가동·대기·고장), 진동, 전류, 온도, 사이클타임, 양품·불량 누적 수를 보냅니다.
자세히: [simulator/README.md](simulator/README.md)

![라인 배치. 차체·도장·의장 공정과 설비 8대](docs/images/fig2-line.svg)

## 데이터 흐름과 알람
설비 메시지를 ingest가 받아 Rule로 알람을 판정하고, 1초 동안 모은 데이터를 DB에 한 번에 저장합니다.
알람은 DB에 저장하고 MQTT로도 알립니다. 자세히: [ingest/README.md](ingest/README.md), 표 구성: [db/README.md](db/README.md)

![데이터 흐름. 1초 주기 전송, Rule 판정, 묶음 저장과 MQTT 알람](docs/images/fig3-dataflow.svg)

## 고장 주입
`fault` 명령을 보내면 베어링이 닳는 상황을 흉내 내 진동이 오르고, 진동 기준을 넘으면 `WARN` → `CRITICAL` 알람이 난 뒤 설비가 멈춥니다.
PHM(예지보전)의 목표는 **경고 알람보다 먼저** 이상을 알아채는 것입니다. 단계별 수치: [simulator/README.md](simulator/README.md)

![고장 타임라인. 진동 상승, 알람 기준과 PHM 감지 목표 구간](docs/images/fig4-fault.svg)

## 데이터를 잃지 않는 장치
DB가 멈추면 데이터를 파일(spool)에 보관했다가 복구 후 오래된 것부터 다시 저장합니다. 메시지 순번(seq)으로 누락을,
Last Will로 프로그램 끊김을 감지합니다. 남은 한계와 동작: [ingest/README.md](ingest/README.md),
Docker로 장애를 일으켜 확인한 과정: [docs/study/docker-test.md](docs/study/docker-test.md)

![DB 장애 시나리오. spool 보관과 복구 후 순서대로 저장](docs/images/fig5-spool.svg)

## AI와 함께 만드는 방식
- 만든 AI가 아닌 **다른 AI가 검토**합니다 (Claude Code 구현은 Codex가, Codex 구현은 Claude Code가).
- 모든 변경은 PR로 올리고 **사람만 머지**합니다. 사람은 Docker로 직접 작동을 확인합니다.
- AI가 틀렸던 점과 어떻게 잡았는지는 [docs/ai-log.md](docs/ai-log.md)에 남깁니다. 작업 규칙: [AGENTS.md](AGENTS.md)

![작업 흐름. AI 교차 리뷰와 사람의 Docker 테스트 및 머지](docs/images/fig7-workflow.svg)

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
pip install -r simulator/requirements.txt -r gateway/requirements.txt -r ingest/requirements.txt pytest ruff
python -m pytest
ruff check .
```

## 문서
- 모듈 설명서 (코드를 읽지 않고 동작 이해): [simulator](simulator/README.md) · [gateway](gateway/README.md) · [ingest](ingest/README.md) · [db](db/README.md)
- [docs/roadmap.md](docs/roadmap.md) — 확정 기획: 대상 직무, 기술 스택, MVP 범위, 일정, 확장 트랙
- [docs/spec.md](docs/spec.md) — 토픽, payload, Rule, 스키마 (모든 모듈의 공통 계약), 모듈별 진행 상황
- [docs/decisions.md](docs/decisions.md) — 설계 결정과 이유 (AI가 대화를 바탕으로 쓰고 사람이 검토·확정)
- [docs/ai-log.md](docs/ai-log.md) — AI가 틀린 점과 검증 방법
- [docs/human-guide.md](docs/human-guide.md) — 사람(프로젝트 주인)의 역할과 할 일
- [docs/sessions/](docs/sessions/) — AI와의 대화별 요약 (AI 초안 → 사람 확인)
- [docs/token-log.md](docs/token-log.md) — 세션별 토큰 사용 기록과 최적화 플레이북 (`python scripts/token_report.py`)
- [CLAUDE.md](CLAUDE.md) / [AGENTS.md](AGENTS.md) — AI 에이전트 작업 규칙
