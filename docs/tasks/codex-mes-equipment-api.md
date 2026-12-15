# 작업 memo: mes-api `GET /api/equipment` + OpenAPI 계약 file [저위험] — 담당 Codex

> 결과: (PR 번호는 작업이 끝나면 적는다)

> Claude가 작성한 Codex 작업 memo (AGENTS.md 협업 > 맥락 전달). 설계 대화를 못 본 상태에서도 이 memo만으로 작업할 수 있어야 한다.

## 목표
dashboard 첫 화면("line 현황", spec §7)이 2초마다 부를 설비 현재 상태 API를 mes-api에 만든다.
spec §6에서 "조회 API PR에서 넣는다"고 미뤄 둔 springdoc과 OpenAPI 계약 file·계약 test도 이 PR에서 넣는다.

## 저위험 판정 근거
응답 형식·기준값·SQL 방식이 spec §6 "설비 현재 상태"(D-31)에 정해져 있다. `mes-api/`만 고친다 (compose 환경변수 1줄 제외). schema·MQTT payload·보안 변경 없음, 읽기 전용이라 동시성·transaction 문제 없음.

## 읽을 것
- `docs/spec.md` §6 "REST API"(특히 "설비 현재 상태 `GET /api/equipment`"), §2 telemetry payload(field 뜻), §4 `telemetry`·`equipment` table, §6 "MQTT 연결"의 DB 접근(D-29)
- `docs/decisions.md` D-29, D-31
- `mes-api/` code: `store/SqlQueries.java`(JdbcClient 사용 예), `api/` controller·`ApiExceptionHandler`, `config/MesProperties.java`·`AppConfig.java`(`Clock` bean), `src/test/.../api/WorkOrderApiTest.java`·`DbTestSupport.java`(API test 방식)

## 할 일
1. `GET /api/equipment` — 응답 형식은 spec 예시 그대로 (`as_of`, `stale_after_s`, `equipment[]`, 설비마다 `code`·`name`·`process`·`process_name`·`nominal_cycle_s`·`stale`·`current`).
   - SQL 1개 (`JdbcClient`, `SqlQueries` 또는 새 조회 class): `equipment` JOIN `process`, `LEFT JOIN LATERAL`로 설비별 `telemetry` 마지막 1행 (`ORDER BY ts DESC LIMIT 1`). 정렬 `process.seq`, `equipment.code`.
   - `as_of`는 `Clock` bean에서 한 번 읽어 모든 설비에 같은 값으로 쓴다.
   - `stale` 판정은 I/O와 나눈 순수 함수로 둔다 (`current`가 없으면 true, `as_of − ts > stale_after_s`이면 true, 같으면 false).
2. 설정 `MES_EQUIPMENT_STALE_S` (기본 10, 1 미만이면 기동 실패) → `MesProperties`·`application.yml`, `docker-compose.yml` mes-api environment에 `${MES_EQUIPMENT_STALE_S:-10}`.
3. DB 오류(`DataAccessException`)는 503 Problem Details (`ApiExceptionHandler`).
4. springdoc(`springdoc-openapi-starter-webmvc-ui`, Spring Boot 3.5와 맞는 version)을 넣고, `/v3/api-docs` 결과를 `docs/api/openapi.json`에 저장한다. 계약 test: 실행 중 `/v3/api-docs`와 저장된 file이 같은지 비교 (다르면 실패하고 다시 만드는 방법을 실패 message에 적는다). 기존 4개 endpoint(`POST /api/plans`, `POST /api/work-orders`, `release`, `cancel`)도 포함된다. field 이름은 snake_case로 나와야 한다.
5. `mes-api/README.md`에 이 API(하는 일, `stale` 기준, 설정, 오류)와 계약 file 갱신 방법을 적는다. `docs/spec.md` §5 mes-api 행의 "남은 것"을 갱신한다.

## 완료 기준 (test)
- 순수 함수: `current` 없음 → stale, 정확히 10초 → false, 10초 + 1ms → true, 미래 시각 `ts`(시계 차) → false.
- API test (`DbTestSupport`, 실제 DB):
  - telemetry가 없으면 8대 모두 나오고 `current: null`, `stale: true`, 순서는 BODY-01, BODY-02, …, ASSY-03 (seed의 line 순서).
  - 한 설비에 telemetry 여러 행을 넣으면 `ts`가 가장 큰 행이 나온다 (`status`·`idle_reason`·`work_order_id`·계측값 field 모두 확인).
  - 고정 `Clock`으로 `as_of`를 정해 한 설비는 10초 전(→ `stale: false`), 다른 설비는 11초 전(→ `true`).
  - JSON field 이름이 spec 예시와 같다 (snake_case, `stale_after_s` 값이 설정값).
  - DB 오류 → 503, `application/problem+json`.
- 계약 test 통과, `./gradlew test` 통과.

## Docker 확인 (PR 본문 'Docker 확인' 절, 기대 결과를 먼저 적는다)
- `docker compose -p msdf-prtest -f docker-compose.yml -f docker-compose.prtest.yml up --build -d`
- 계획·작업지시 생성·하달(`mes-api/README.md` "사용 예") 뒤 20초 기다리고 container 안에서 `GET /api/equipment` → 8대 모두 `stale: false`, 차가 있는 설비는 `work_order_id`가 하달한 작업지시.
- `docker compose ... stop simulator` → 15초 뒤 → 8대 모두 `stale: true`. `start simulator` 뒤 다시 false.
- `docker compose ... stop db` → 503 Problem Details. `start db` 뒤 다시 200.
- 응답 시간 (10회 평균).
- 끝나면 같은 option으로 `down -v`. Docker를 돌릴 수 없으면 PR 본문에 그렇게 적는다 (Claude가 review 때 돌린다).
