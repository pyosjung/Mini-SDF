# Mini-SDF — AI 에이전트 작업 규칙

> 이 파일이 Claude Code와 Codex 공통 규칙의 유일한 원본이다. `CLAUDE.md`는 이 파일을 불러오기만 한다.

## 프로젝트
가상 자동차 조립라인 데이터를 수집해 MES·대시보드·예지보전·자연어 질의까지 연결하는 미니 스마트팩토리.
명세는 `docs/spec.md`가 유일한 기준이다. 토픽·payload·테이블을 바꾸면 spec.md를 먼저 수정한다.

## 구조
- `simulator/` 라인 시뮬레이터 (MQTT 발행)
- `ingest/` MQTT 구독 → TimescaleDB 저장, Rule 알람
- `db/init/` DB 스키마 (컨테이너 최초 기동 시 실행)
- `gateway/`, `mes-api/`, `dashboard/`, `phm/`, `brain/` 이후 추가. 일정은 `docs/roadmap.md`

## 규칙
- Python 3.10 호환 코드 (로컬 3.10, 컨테이너 3.12). `StrEnum`, `tomllib` 등 3.11+ 전용 기능 금지.
- 각 Python 모듈은 독립 패키지: `<module>/requirements.txt`, `<module>/tests/`.
- `mes-api/`는 Java 21 + Spring Boot 3 (Gradle). 테스트는 `./gradlew test`.
- 계산 로직(물리 모델, Rule 판정 등)은 I/O(MQTT·DB)와 분리해 순수 함수/클래스로 두고 단위 테스트한다.
- 설정은 환경변수로 받고 기본값을 둔다. 비밀번호를 코드에 하드코딩하지 않는다(`.env`, `.env.example`).
- 시간은 항상 UTC `datetime` (timezone-aware).
- 커밋 전 확인: `python -m pytest` 와 `ruff check .` 통과.

## 토큰 절약
- 시작 시 `docs/roadmap.md`의 일정표, `docs/sessions/`의 가장 최근 파일의 '다음 할 일', `docs/spec.md`, 작업할 모듈 폴더만 읽는다. 저장소 전체 탐색 금지.
- `.venv/`, `node_modules/`, `dist/`, lock 파일, 로그는 읽지 않는다. 큰 파일은 검색하거나 필요한 줄만 읽는다.
- 명령 출력은 짧게: `pytest -q --tb=short`, `ruff check --output-format concise`, 그 외 긴 출력은 `2>&1 | head -c 4000`.
- 응답은 바뀐 점과 확인 결과만. 작성한 코드를 다시 출력하지 않는다.
- 기능 1개가 끝나면 커밋하고 `docs/spec.md` 모듈 상태표를 갱신한다 (다음 세션이 대화 기록 없이 이어가도록).

## 협업
- 작업 단위 = 모듈 1개 또는 기능 1개. 브랜치 `feat/<module>-<기능>`.
- 다른 AI가 만든 PR은 spec.md 준수 여부, 테스트 유무, I/O 분리 여부를 기준으로 리뷰한다.
- AI가 틀렸던 점, 사람이 직접 고친 점은 `docs/ai-log.md`에 기록한다.
- 설계 결정은 AI가 대화를 바탕으로 `docs/decisions.md`에 기록하고 사람이 검토한다. 사람이 내린 결정만 '확정'으로 쓰고, 근거가 확인되지 않은 것은 '검토 중'으로 둔다. AI 제안은 '검토한 대안'이나 '제안'으로 구분한다.
- 세션 종료 시 `docs/sessions/YYYY-MM-DD-주제.md`에 요약 초안을 남긴다(요청·AI가 한 것·사람의 결정·커밋·토큰·다음 할 일). 대화 원본(jsonl)은 커밋하지 않는다.
- 세션 종료 시 `python scripts/token_report.py --last` 결과를 `docs/token-log.md` 기록표에 한 줄 추가한다.

## 실행
```
cp .env.example .env
docker compose up --build
docker compose exec simulator python -m simulator.control fault ASSY-02
```
