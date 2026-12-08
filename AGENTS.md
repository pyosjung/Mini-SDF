# Mini-SDF — AI 에이전트 작업 규칙

> 이 파일이 Claude Code와 Codex 공통 규칙의 유일한 원본이다. `CLAUDE.md`는 이 파일을 불러오기만 한다.

## 프로젝트
가상 자동차 조립라인 데이터를 수집해 MES·대시보드·예지보전·자연어 질의까지 연결하는 미니 스마트팩토리.
명세는 `docs/spec.md`가 유일한 기준이다. 토픽·payload·테이블을 바꾸면 spec.md를 먼저 수정한다.

## 구조
- `simulator/` 라인 시뮬레이터 (OPC UA 서버)
- `gateway/` OPC UA ↔ MQTT 전달
- `ingest/` MQTT 구독 → TimescaleDB 저장, Rule 알람
- `db/init/` DB 스키마 (컨테이너 최초 기동 시 실행)
- `mes-api/`, `dashboard/`, `phm/`, `brain/` 이후 추가. 일정은 `docs/roadmap.md`

## 규칙
- Python 3.10 호환 코드 (로컬 3.10, 컨테이너 3.12). `StrEnum`, `tomllib` 등 3.11+ 전용 기능 금지.
- 각 Python 모듈은 독립 패키지: `<module>/requirements.txt`, `<module>/tests/`.
- `mes-api/`는 Java 21 + Spring Boot 3 (Gradle). 테스트는 `./gradlew test`.
- 계산 로직(물리 모델, Rule 판정 등)은 I/O(MQTT·DB)와 분리해 순수 함수/클래스로 두고 단위 테스트한다.
- 테스트는 구현과 같은 PR에서 쓴다 (TDD·BDD는 쓰지 않음). 순수 계산 로직은 경계값을, spec의 수치·동작 기준은 기준마다 테스트를 하나 이상 둔다 (D-18).
- 설정은 환경변수로 받고 기본값을 둔다. 비밀번호를 코드에 하드코딩하지 않는다(`.env`, `.env.example`).
- 시간은 항상 UTC `datetime` (timezone-aware).
- 커밋 전 확인: `python -m pytest` 와 `ruff check .` 통과. PR에서는 CI(`.github/workflows/ci.yml`)가 같은 검사를 돌린다 (D-16). 검사 도구 버전은 `requirements-dev.txt`.
- 코드가 있는 모듈 폴더에는 사람용 설명서 `<module>/README.md`를 둔다 (코드를 읽지 않고 동작을 이해하는 용도: 하는 일, 숫자·기준, 장애 처리, 설정, 파일 지도).
  동작·토픽·설정·기준값을 바꾸는 PR은 같은 PR에서 이 README도 고친다. 새 모듈을 만들 때 함께 만든다.

## 토큰 절약
- 시작 시 `docs/roadmap.md`의 일정표, `docs/sessions/`의 가장 최근 파일의 '다음 할 일', `docs/spec.md`, 작업할 모듈 폴더만 읽는다. 저장소 전체 탐색 금지.
- 모듈 `README.md`는 사람용이다. AI는 코드를 읽고, README는 고칠 때만 연다.
- `.venv/`, `node_modules/`, `dist/`, lock 파일, 로그는 읽지 않는다. 큰 파일은 검색하거나 필요한 줄만 읽는다.
- 명령 출력은 짧게: `pytest -q --tb=short`, `ruff check --output-format concise`, 그 외 긴 출력은 `2>&1 | head -c 4000`.
- 응답은 바뀐 점과 확인 결과만. 작성한 코드를 다시 출력하지 않는다.
- 기능 1개가 끝나면 커밋하고 `docs/spec.md` 모듈 상태표를 갱신한다 (다음 세션이 대화 기록 없이 이어가도록).

## 협업

### 역할
| 담당 | 하는 일 |
|---|---|
| 사람 | 기획·설계 최종 결정, PR 머지(커밋 메시지 확인), 주차 끝 통합 시연·화면 확인 (D-19) |
| Claude Code | 사람과 기획·설계 정리(spec.md, decisions.md), 고위험 구현, Codex PR 리뷰, PR별 Docker 작동 테스트, ai-log·세션 요약 |
| Codex | 저위험 구현, Claude PR 리뷰(검증), 테스트 보강 제안 |

사람이 관여할 때와 머지 전 체크리스트는 `docs/human-guide.md`에 있다. 역할이 바뀌면 함께 고친다.

### 위험도 판정 체크리스트
아래 중 하나라도 "예"면 **고위험(Claude)**, 모두 "아니오"면 **저위험(Codex)**. 애매하면 고위험으로 본다.
위험도는 난이도가 아니라 "spec만 보고 기계적으로 구현할 수 있는가, 판단이 필요한가"이며, 리뷰·테스트를 얼마나 꼼꼼히 할지의 기준도 된다.
1. spec.md나 decisions.md에 없는 결정(토픽·필드·테이블·라이브러리·알고리즘)이 필요한가?
2. 두 개 이상의 모듈(폴더)을 고치는가?
3. 장애·재시도·동시성·트랜잭션 처리가 들어가는가?
4. DB 스키마나 MQTT payload를 바꾸는가?
5. 보안·가드레일(권한, SQL 실행 제한 등)이 들어가는가?

- 판정은 Claude가 작업 메모와 PR 제목에 해당 번호와 함께 `[고위험 2,3,4]` / `[저위험]`으로 표시한다. 사람이 바꿀 수 있다.
  - 번호를 보면 설계 PR이 먼저 필요한지(1·4·5번, D-17) 알 수 있다.
- 로드맵 남은 작업의 배정 초안은 `docs/roadmap.md` "작업 배정"에 있다.
- 판정이 틀렸던 경우(저위험으로 넘겼는데 설계 결정이 필요했던 경우 등)는 ai-log에 남기고 이 체크리스트를 고친다.

### 검증
- 구현한 AI가 아닌 다른 AI가 리뷰한다. Claude 구현은 Codex가, Codex 구현은 Claude가 리뷰한다 (자기 검증 금지). 머지 판단은 이 '다른 AI 리뷰'를 기준으로 한다.
- 리뷰는 PR 댓글로만 남기고 직접 고치지 않는다. 수정은 구현한 쪽이 한다 (누가 쓰고 누가 잡았는지 구분).
  - 리뷰 결과의 ai-log 기록도 리뷰 중인 PR 브랜치에 커밋하지 않는다. 세션 정리 때 모아서 기록한다 (기록 절).
- 리뷰 기준은 아래 "Code Review Rules"를 따른다.
- 단위 테스트·ruff는 구현한 AI가 돌리고 결과를 PR 본문에 적는다.
- Docker 작동 테스트도 구현한 AI가 한다 (D-19). 동작이 바뀌는 PR은 본문에 **'Docker 확인' 절**을 둔다.
  - 기대 결과를 실행 **전에** 적고, 실행한 명령과 실제 출력(핵심 줄)을 붙인다.
  - 사람의 데이터·포트를 건드리지 않도록 별도 compose 프로젝트에서, 호스트 포트를 열지 않는 override(`docker-compose.prtest.yml`)와 함께 돌린다. 확인은 `exec`로 컨테이너 안에서 한다.
    `docker compose -p msdf-prtest -f docker-compose.yml -f docker-compose.prtest.yml up --build -d` → 확인 → 같은 옵션으로 `down -v`.
  - Codex 구현 PR에서 Codex가 Docker를 돌리지 못했으면 Claude가 리뷰할 때 돌리고 결과를 PR 댓글로 남긴다.
  - 사람은 주차 끝 통합 시연(시연 흐름 1~2개)과 화면이 있는 PR만 직접 본다. 머지 후 사람의 환경에서 할 일(DB 볼륨 초기화 등)이 있으면 PR 본문에 따로 적는다.
- 리뷰 흐름
  - Claude 구현 PR: PR을 열면 **바로 PR 댓글 `@codex review`를 단다** (자동 리뷰가 실행되지 않는 경우가 있어 기다리지 않는다). push로 커밋이 늘 때마다 다시 단다.
    Codex 리뷰가 최신 커밋에 달리기 전에는 사람에게 "머지 가능"이라고 하지 않는다.
    Claude가 리뷰 댓글을 읽고 같은 브랜치에서 고친 뒤 사람이 머지한다.
    리뷰 확인을 사람에게 맡기지 않는다: `@codex review`를 달면 Claude가 백그라운드로 최신 커밋의 리뷰 완료를 지켜보고, 지적이 없고 CI가 통과하면 사람에게 머지하라고 알린다 (절차: `.claude/skills/watch-codex-review/SKILL.md`).
  - Codex 구현 PR: Claude가 리뷰한다. 사람이 "PR #n 리뷰해 줘"라고 요청하거나, Claude가 세션 시작 시 열린 PR을 확인한다.
    추가 점검으로 `@codex review`도 단다. 이 Codex 리뷰는 자기 검증이라 Claude 리뷰를 대신하지 못하지만, 지적이 나오면 똑같이 Codex가 고친다 (PR #13에서 Claude가 놓친 그림 겹침을 잡음).

### 설계 검증 (Codex)
- 체크리스트 **1번(새 결정)·4번(스키마·payload)·5번(보안·가드레일)** 중 하나라도 해당하면 구현 전에 **설계 PR**(spec.md·decisions.md 등 문서 변경만)을 먼저 열고 Codex 리뷰를 받는다. 머지된 뒤 같은 설계로 구현 PR을 연다 (D-17).
- 2번(여러 모듈)·3번(장애·동시성)만 해당하면 설계 PR 없이, 구현 PR 본문에 **'설계' 절**(바꾸는 구조, 장애·예외 처리)을 쓰고 코드와 함께 리뷰받는다.
- **기획·설계 전체 점검**: 주차가 바뀐 뒤 첫 세션(세션 시작 브리핑에서 Claude가 먼저 제안), 큰 기획 변경(MVP 범위·기술 스택·대상 직무) 직후, 사람이 요청할 때 Claude가 Codex에 읽기 전용 점검을 맡기고 결과를 `docs/reviews/`에 정리한다. 결정은 사람이 한다 (절차: `.claude/skills/design-audit/SKILL.md`).

### 맥락 전달 (Codex는 설계 대화를 보지 못한다)
- 설계 결과는 반드시 spec.md·decisions.md·PR 본문에 남긴다. 대화에만 있는 결정은 없는 것으로 본다.
- Codex에 맡길 작업은 Claude가 작업 메모(목표, 관련 spec 절, 완료 기준)로 넘긴다.
  - 작업 메모는 `docs/tasks/codex-<주제>.md`에 두고, main에 머지된 뒤 사람이 Codex에 넘긴다 ("docs/tasks/… 작업 메모대로 작업하고 PR을 열어 줘").
  - 메모는 작업이 끝나도 지우지 않는다. 메모 첫 줄 아래에 결과 PR 번호를 적는다 (무엇을 어떻게 맡겼는지 남기기 위해).

### Codex 위임 (codex-plugin-cc)
- 사람이 "Codex에 넘겨 줘"라고 하면 Claude가 `/codex:rescue`로 Codex에 일을 맡긴다 (작업 메모, Codex PR의 리뷰 지적). 웹(chatgpt.com/codex)에서 사람이 직접 맡겨도 된다.
- Codex는 임시 clone에 커밋만 한다. 가져오기·push·PR은 Claude가, 머지는 사람이 한다. 리뷰 지적도 Claude가 고치지 않고 Codex에 넘긴다.
- 절차와 Windows 주의사항: `.claude/skills/delegate-to-codex/SKILL.md`. Codex 설정(`~/.codex/config.toml`)은 사람이 정한다.

### 브랜치·머지
- main에 직접 커밋하지 않는다. 작업 단위(모듈 1개 또는 기능 1개)마다 main에서 `feat/<module>-<기능>` 또는 `docs/<주제>` 브랜치를 만든다.
- AI가 push하고 PR을 만든다. 머지는 사람만 한다. 커밋 메시지가 보존되도록 "Create a merge commit" 또는 "Rebase and merge"로 머지한다.

### 기록
- AI가 틀렸던 점, 사람이 직접 고친 점은 Claude가 `docs/ai-log.md`에 기록한다. 도구 열에 Claude Code / Codex를 구분한다.
- 교차 리뷰에서 나온 지적과 조치도 ai-log에 기록한다 (도구 열은 문제를 만든 쪽).
- **ai-log는 PR마다 고치지 않고 세션 정리 때 한 번에 기록한다** (여러 PR이 끝에 행을 붙이면 충돌, PR #13). 작업 중에는 지적·조치를 PR 댓글과 PR 본문에만 남긴다 (이것이 기록의 원본).
- **세션 정리 PR은 하루 한 번으로 묶는다** (그날의 `docs/session-YYYY-MM-DD-…` 브랜치 하나, PR은 그날 마지막 세션에서). 다음 작업이 기다리는 규칙·표기 변경은 즉시 PR을 연다.
- 설계 결정은 AI가 대화를 바탕으로 `docs/decisions.md`에 기록하고 사람이 검토한다. 사람이 내린 결정만 '확정'으로 쓰고, 근거가 확인되지 않은 것은 '검토 중'으로 둔다. AI 제안은 '검토한 대안'이나 '제안'으로 구분한다.
- 세션 종료 시 세션 요약(`docs/sessions/`), ai-log, human-guide '지금 내가 할 일', token-log를 갱신한다 (절차: `.claude/skills/session-wrapup/SKILL.md`).
- **진행 상황은 문서마다 맡은 단위만 적는다** (같은 사실을 두 곳에 쓰면 어긋난다).
  | 문서 | 적는 것 | 갱신 |
  |---|---|---|
  | `docs/spec.md` §5 모듈 상태표 | 모듈별로 구현된 것·설계만 된 것 (진행 상황의 원본) | 기능 1개가 끝날 때 |
  | `docs/roadmap.md` 일정표 | 주차 단위 상태(`완료`/`진행 중`/빈칸), 계획·실제 완료일 | 주차가 바뀔 때 |
  | `docs/human-guide.md` '지금 내가 할 일' | 사람이 할 행동만 | 세션 종료 시 |
  | `docs/sessions/` '다음 할 일' | AI가 다음에 할 작업 | 세션 종료 시 |
  | `README.md` | 기획·설계·구현된 내용 소개. 진행 상태·주차는 적지 않고 spec §5 링크만 | 소개할 기능이 바뀔 때 |

## Code Review Rules
> Codex GitHub 코드 리뷰가 이 절을 리뷰 지침으로 읽는다. Claude가 Codex PR을 리뷰할 때도 같은 기준을 쓴다.

- `docs/spec.md`와 다른 토픽·payload·테이블·필드가 있으면 지적한다 (spec을 먼저 고쳤는지 확인).
- 새 로직에 단위 테스트가 없으면 지적한다.
- 테스트가 쉬운 경우만 확인하고 경계값·장애 상황이나 spec의 기준값을 확인하지 않으면 지적한다 (D-18).
- 구현 PR 본문에 '설계' 절이 있으면 장애·예외 상황(끊김, 재시작, 중복, 순서, 용량)을 다뤘는지 본다 (D-17).
- 동작이 바뀌는 PR에 'Docker 확인' 절이 없거나, 기대 결과가 spec 기준을 덮지 않거나, 실제 출력이 기대 결과와 다르면 지적한다 (D-19).
- payload·API가 정해진 계약(spec.md, JSON Schema, OpenAPI)과 다르면 지적한다.
- 모듈의 동작·토픽·설정·기준값이 바뀌었는데 그 모듈의 `README.md`가 그대로면 지적한다.
- 계산 로직이 I/O(MQTT·DB·파일)와 섞여 있으면 지적한다.
- `docs/decisions.md`의 확정된 결정과 어긋나면 해당 D-번호를 들어 지적한다.
- Python 3.10에서 동작하지 않는 문법·라이브러리(`StrEnum`, `tomllib` 등), 하드코딩된 비밀번호, timezone 없는 `datetime`을 지적한다.
- 리뷰 댓글(제목·본문)은 한국어로 작성한다. 코드·파일명·식별자는 원문 그대로 둔다.
- 리뷰어는 댓글만 남기고 리뷰 중인 PR에 직접 커밋하지 않는다 (예외 없음. ai-log는 세션 정리 때 별도 PR로 기록).
- 근거(파일·줄·재현 상황)를 댓글에 적는다. 근거 없는 추측은 낮은 심각도로 표시한다.
- 설계 문서(`docs/spec.md`, `docs/decisions.md`, `docs/roadmap.md`)가 바뀐 PR은 추가로 본다:
  - 결정의 근거와 검토한 대안이 적혀 있는가, 근거가 확인되지 않았는데 '확정'으로 쓰지 않았는가
  - 다른 결정·spec·roadmap과 충돌하지 않는가 (D-번호를 들어 지적)
  - 장애·예외 상황(끊김, 재시작, 중복, 순서, 용량)을 다뤘는가
  - 남은 일정 안에 할 수 있는 범위인가

## 실행
```
cp .env.example .env
docker compose up --build
docker compose exec simulator python -m simulator.control fault ASSY-02
```
