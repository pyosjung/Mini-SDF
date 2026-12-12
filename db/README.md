# db — database 표

> SQL을 읽지 않고 어떤 표가 있는지 보기 위한 설명서다 (사람용). 기준은 [docs/spec.md](../docs/spec.md)와 [init/001_schema.sql](init/001_schema.sql).

DB는 TimescaleDB(시계열 기능을 더한 PostgreSQL)다. `init/` 안의 SQL은 **DB container를 처음 만들 때 한 번만** 실행된다. 표를 바꾼 뒤에는 `docker compose down -v`로 DB를 지우고 다시 띄워야 반영된다 (data도 지워진다).

## 표
| 묶음 | 표 | 무엇 | 누가 쓰나 | 지금 |
|---|---|---|---|---|
| 기준정보 | `process` | 공정 3개 (차체 → 도장 → 의장) | 처음에 채워 둠 | 사용 중 |
| 기준정보 | `equipment` | 설비 8대. [simulator/README.md](../simulator/README.md)의 설비 표와 같아야 함 | 처음에 채워 둠 | 사용 중 |
| 시계열 | `telemetry` | 설비가 1초마다 보낸 값 (상태·대기 이유·지금 차의 작업지시·진동·전류·온도·누적 수량) | ingest | 사용 중 |
| event | `alarm` | 규칙을 넘어 생긴 alarm. 확인 여부(`acknowledged`) 포함 | ingest | 사용 중 |
| 실적 | `production_unit` | 차 1대가 line을 떠난 기록 1행 (차 ID·작업지시·차종·떠난 설비·결과 `GOOD`/`NG`) | ingest | 사용 중 |
| MES | `production_plan` | 생산계획 (날짜·차종·수량) | mes-api | 표만 있음 |
| MES | `work_order` | 작업지시 (line 단위, 수량 = 투입 대수). 상태 `PLANNED`(생성) → `RELEASED`(하달) → `IN_PROGRESS`(첫 투입) → `DONE`(모두 끝남), 또는 `CANCELLED`(취소) | mes-api | 표만 있음 |
| MES | `vehicle_unit` | 차 1대 = 1행. 차 ID(`U` + 투입 순서 번호 9자리), 작업지시, 상태 `QUEUED`(투입 대기) → `LAUNCHED`(line 안) → `GOOD`/`NG`(끝), 또는 `CANCELLED`. 투입한 simulator 기동 ID(`launched_boot_id`), 재투입 횟수 | mes-api | 표만 있음 |
| MES | `defect` | 불량 차 1대 = 1행. 불량 사유 code는 처음에 `UNCLASSIFIED`(미분류)이고 운영자가 고친다 | mes-api | 표만 있음 |
| MES | `downtime` | 비가동 1번(설비가 `DOWN`에 들어가서 나올 때까지) = 1행. 시작·끝·그때의 작업지시·정지 사유(처음에 `BREAKDOWN_UNCLASSIFIED`)·끝을 추정했는지 | mes-api | 표만 있음 |
| MES | `line_state` | mes-api가 마지막으로 처리한 simulator 기동 ID (`line1` 1행). mes-api가 재시작해도 이어 쓴다 | mes-api | 표만 있음 |
| MES | `loss_reason` | 정지·손실 사유 code 10개와 분류(계획 정지·고장·setup·대기·속도·불량·초기 수율) | 처음에 채워 둠 | 표만 있음 |
| MES | `shift` | 근무조: 주간 06:00–15:00, 야간 15:00–24:00 (한국 시각) | 처음에 채워 둠 | 표만 있음 |
| MES | `shift_break` | 매일 반복되는 휴식: 주간 12:00–13:00, 야간 18:00–19:00 | 처음에 채워 둠 | 표만 있음 |
| MES | `planned_stop` | 날짜가 정해진 계획 정지 (예방정비 등). 설비가 비어 있으면 line 전체 | mes-api | 표만 있음 |

## 알아 둘 점
- `telemetry`는 설비+시각이 같은 줄을 두 번 넣을 수 없다. ingest가 맡겨 둔 data를 다시 넣어도 중복이 생기지 않는 이유다. `alarm`도 설비+규칙+시각으로 같다. `production_unit`은 차 ID(`unit_id`)가 같은 줄을 두 번 넣을 수 없다.
- 작업지시별 실적의 원본은 mes-api의 `vehicle_unit`이다. `production_unit`은 ingest가 받은 event를 그대로 남긴 기록이라, 두 쪽의 `GOOD`·`NG` 수를 비교하면 어느 쪽이 event를 놓쳤는지 알 수 있다. 작업지시 없이 돈 차는 `production_unit.work_order_id`가 비어 있다.
- `telemetry.work_order_id`, `production_unit.work_order_id`, `downtime.work_order_id`는 `work_order` 표와 연결(FK)하지 않는다. 작업지시 없이 돈 차나 MES 밖의 번호도 받기 위해서다.
- `telemetry.idle_reason`은 `STARVED`(앞이 비어 기다림) / `BLOCKED`(뒤가 꽉 차 기다림) / `NO_ORDER`(투입할 작업지시 없음) 중 하나이고, IDLE이 아니면 비어 있다.
- 시각은 모두 UTC로 저장한다 (`TIMESTAMPTZ`).
- 설비마다 끝나지 않은 비가동(`downtime.ended_at`이 비어 있는 행)은 하나만 둘 수 있다. 연결이 끊겼다 다시 붙어서 같은 `DOWN`이 또 와도 비가동이 두 건으로 나뉘지 않게 하기 위해서다.
- mes-api는 MQTT message 하나를 처리하다 DB 오류가 나면 같은 message를 다시 받는다. 그래서 MQTT로 받은 시각에는 순서(끝 ≥ 시작) 검사를 두지 않는다. 그런 검사에 걸리면 그 message가 영원히 처리되지 않아 뒤의 message까지 막히기 때문이다. 시각이 어긋난 값은 mes-api code가 판단한다. 설비 code는 `equipment` 표에 있는 값만 받도록(FK) 두고, 모르는 설비 code는 mes-api가 DB에 넣기 전에 걸러 낸다.
- 근무조 끝 `24:00`은 그날 자정이다. Java에서 이 값을 시각 type(`LocalTime`)으로 읽으면 23:59:59.999999999가 되므로, OEE를 계산할 때(3주차) 주의한다.
