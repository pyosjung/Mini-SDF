# db — 데이터베이스 표

> SQL을 읽지 않고 어떤 표가 있는지 보기 위한 설명서다 (사람용). 기준은 [docs/spec.md](../docs/spec.md)와 [init/001_schema.sql](init/001_schema.sql).
>
> ⚠️ 다음 구현 PR(D-12~D-15)에서 `production_unit` 표와 일부 열이 추가된다. 그 PR에서 이 문서도 함께 고친다.

DB는 TimescaleDB(시계열 기능을 더한 PostgreSQL)다. `init/` 안의 SQL은 **DB 컨테이너를 처음 만들 때 한 번만** 실행된다. 표를 바꾼 뒤에는 `docker compose down -v`로 DB를 지우고 다시 띄워야 반영된다 (데이터도 지워진다).

## 표
| 묶음 | 표 | 무엇 | 누가 쓰나 | 지금 |
|---|---|---|---|---|
| 기준정보 | `process` | 공정 3개 (차체 → 도장 → 의장) | 처음에 채워 둠 | 사용 중 |
| 기준정보 | `equipment` | 설비 8대. [simulator/README.md](../simulator/README.md)의 설비 표와 같아야 함 | 처음에 채워 둠 | 사용 중 |
| 시계열 | `telemetry` | 설비가 1초마다 보낸 값 (상태·진동·전류·온도·누적 수량) | ingest | 사용 중 |
| 이벤트 | `alarm` | 규칙을 넘어 생긴 알람. 확인 여부(`acknowledged`) 포함 | ingest | 사용 중 |
| MES | `production_plan` | 생산계획 (날짜·차종·수량) | mes-api | 2주차 |
| MES | `work_order` | 작업지시 (계획 → 공정별 지시, 상태 PLANNED→RELEASED→IN_PROGRESS→DONE) | mes-api | 2주차 |
| MES | `defect` | 불량 기록 | mes-api | 2주차 |
| MES | `downtime` | 비가동 기록 (시작·끝·사유) | mes-api | 2주차 |

## 알아 둘 점
- `telemetry`는 설비+시각이 같은 줄을 두 번 넣을 수 없다. ingest가 맡겨 둔 데이터를 다시 넣어도 중복이 생기지 않는 이유다. `alarm`도 설비+규칙+시각으로 같다.
- 시각은 모두 UTC로 저장한다 (`TIMESTAMPTZ`).
