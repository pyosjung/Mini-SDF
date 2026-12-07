# Mini-SDF — AI 에이전트 작업 규칙

> 이 파일과 `AGENTS.md`는 내용이 같아야 한다. Claude Code는 CLAUDE.md, Codex는 AGENTS.md를 읽는다.
> 한쪽을 고치면 다른 쪽도 똑같이 고친다.

## 프로젝트
가상 자동차 조립라인 데이터를 수집해 MES·대시보드·예지보전·자연어 질의까지 연결하는 미니 스마트팩토리.
명세는 `docs/spec.md`가 유일한 기준이다. 토픽·payload·테이블을 바꾸면 spec.md를 먼저 수정한다.

## 구조
- `simulator/` 라인 시뮬레이터 (MQTT 발행)
- `ingest/` MQTT 구독 → TimescaleDB 저장, Rule 알람
- `db/init/` DB 스키마 (컨테이너 최초 기동 시 실행)
- `mes-api/`, `dashboard/`, `phm/`, `brain/` 이후 주차에 추가

## 규칙
- Python 3.10 호환 코드 (로컬 3.10, 컨테이너 3.12). `StrEnum`, `tomllib` 등 3.11+ 전용 기능 금지.
- 각 Python 모듈은 독립 패키지: `<module>/requirements.txt`, `<module>/tests/`.
- 계산 로직(물리 모델, Rule 판정 등)은 I/O(MQTT·DB)와 분리해 순수 함수/클래스로 두고 단위 테스트한다.
- 설정은 환경변수로 받고 기본값을 둔다. 비밀번호를 코드에 하드코딩하지 않는다(`.env`, `.env.example`).
- 시간은 항상 UTC `datetime` (timezone-aware).
- 커밋 전 확인: `python -m pytest <module>/tests` 와 `ruff check .` 통과.

## 협업
- 작업 단위 = 모듈 1개 또는 기능 1개. 브랜치 `feat/<module>-<기능>`.
- 다른 AI가 만든 PR은 spec.md 준수 여부, 테스트 유무, I/O 분리 여부를 기준으로 리뷰한다.
- AI가 틀렸던 점, 사람이 직접 고친 점은 `docs/ai-log.md`에 기록한다.

## 실행
```
cp .env.example .env
docker compose up --build
docker compose exec simulator python -m simulator.control fault ASSY-02
```
