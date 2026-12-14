# mes-api — MES (작업지시·투입 순서·실적·비가동)

> code를 읽지 않고 mes-api가 무엇을 하는지 이해하기 위한 설명서다 (사람용).
> 정확한 계약은 [docs/spec.md](../docs/spec.md) §4(DB table)·§6(MES)이 기준이다. 이 문서는 **지금 code가 실제로 하는 일**을 적는다.

## 한 줄 요약
생산 계획과 작업지시를 받아 차 1대마다 ID를 붙이고, 그 차들을 어떤 순서로 line에 넣을지 simulator에 알려 주며, 투입·완성·불량·고장 정지를 기록하는 MES(제조 실행 system)다. Java 21과 Spring Boot 3으로 만든다. DB는 JPA(Hibernate)와 SQL(`JdbcClient`)을 나눠 쓴다(아래 "DB").

## 지금 되는 것
mes-api는 4개 PR로 나눠 만든다. 지금은 세 번째 PR까지 들어 있다.

| 단계 | 내용 | 상태 |
|---|---|---|
| 1 | DB table과 기본 data, 앱 뼈대(DB 연결, 상태 확인 주소), compose·CI 연결 | 됨 |
| 2 | 차 상태와 작업지시 상태가 event마다 어떻게 바뀌는지 계산하는 부분 (DB·MQTT 없이 단위 test) | 됨 |
| 3 | MQTT로 투입·완성·설비 상태를 받아 DB에 반영하고 투입 순서를 보내는 부분, 작업지시 생성·하달·취소 API. 이때 simulator가 MES 지시 없이 차를 넣는 설정(`SIM_FREE_RUN`)을 끈다 | 됨 |
| 4 | 조회 API(작업지시 실적, 불량, 비가동, 실적 대조)와 API 계약 file | 아직 |

그래서 지금 mes-api는 line을 실제로 움직인다. compose에서 simulator는 MES가 보낸 투입 순서(dispatch)대로만 차를 넣는다(`SIM_FREE_RUN=false`). 작업지시를 API로 만들고 하달하기 전에는 line에 차가 들어가지 않는다. 작업지시 조회와 실적 집계 API는 아직 없어서, 결과는 DB(`vehicle_unit`, `work_order`, `defect`, `downtime`)에서 본다.

## 사용 예
작업지시를 만들고 하달하면 차가 투입되기 시작한다. 시각은 모두 UTC다.
```
curl -X POST localhost:8080/api/plans -H 'Content-Type: application/json' \
     -d '{"plan_date":"2026-12-14","vehicle_model":"AVANTE","quantity":10}'
→ 201 {"id":1,"plan_date":"2026-12-14","vehicle_model":"AVANTE","quantity":10,"created_at":"..."}
curl -X POST localhost:8080/api/work-orders -H 'Content-Type: application/json' -d '{"plan_id":1,"quantity":10}'
→ 201 {"id":1,"plan_id":1,"vehicle_model":"AVANTE","quantity":10,"status":"PLANNED",...}
curl -X POST localhost:8080/api/work-orders/1/release     → 200 {"status":"RELEASED",...}
curl -X POST localhost:8080/api/work-orders/1/cancel      → 200 {"status":"CANCELLED",...}
```
- 하달은 `PLANNED`인 작업지시만, 취소는 끝 상태(`DONE`, `CANCELLED`)가 아닌 작업지시만 된다. 아니면 409.
- 없는 계획·작업지시는 404, body 값이 틀리면(수량 0, 날짜 형식 오류, 빈 차종) 400.
- 오류 응답은 Problem Details 형식(`{"title","status","detail",...}`, `Content-Type: application/problem+json`)이다.
- 작업지시 수량이 계획 수량보다 많아도 받는다. 계획 대비 실적은 조회 API에서 본다.

## 상태 계산 (`domain` package)
event 하나를 받았을 때 차·작업지시·비가동이 어떻게 바뀌는지를 정하는 부분이다.
- 차(`VehicleUnit`)와 작업지시(`WorkOrder`)는 JPA entity다. 상태 전이는 entity의 method(`release`, `cancel`, 차의 투입·완료·되돌리기)가 자기 field를 바꾸는 방식이다.
- 여러 entity에 걸친 처리(투입 보고, 완성·불량, simulator 재시작)는 `ProductionRules`가 entity를 받아 그 method를 부른다. 돌려주는 것은 "새로 넣을 불량 행, 투입 순서(dispatch)를 다시 보내야 하는지, 새로 기억할 simulator 기동 ID, 경고 문구"다.
- 이 package는 DB와 MQTT를 모른다. service가 DB에서 entity를 읽어 넘긴다. 바뀐 entity는 transaction이 끝날 때 Hibernate가 바뀐 field를 찾아 UPDATE한다(dirty checking). 투입 순서 발행은 commit 뒤에 한다.
- 그래서 test는 entity 객체를 직접 만들어 DB 없이 돈다.

차 상태는 `QUEUED`(투입 대기) → `LAUNCHED`(line 안) → `GOOD`/`NG`(끝)으로 가고, 작업지시를 취소하면 투입 대기 차만 `CANCELLED`가 된다. 작업지시는 `PLANNED`(생성) → `RELEASED`(하달) → `IN_PROGRESS`(첫 투입 또는 첫 실적) → `DONE`(모든 차가 끝남)으로 간다. `DONE`·`CANCELLED`는 끝 상태라 늦게 온 event가 작업지시 상태를 바꾸지 않는다.

| 받은 것 | 계산 |
|---|---|
| 작업지시 하달 | 수량만큼 차를 만든다. 차 ID는 `U` + 전역 투입 순서 번호 9자리(예 `U000000153`)이고, 번호는 지금까지의 마지막 번호 다음부터 붙인다. 9자리를 넘으면 하달을 거절한다. `PLANNED`가 아닌 작업지시는 거절한다(API에서 409) |
| 작업지시 취소 | 투입 대기 차만 `CANCELLED`로 바꾼다. line 안의 차는 끝까지 가고 실적도 남는다. 끝 상태의 작업지시는 거절한다 |
| 투입 보고(launch) | 차를 `LAUNCHED`로 바꾸고 투입 시각과 simulator 기동 ID(`boot_id`, simulator가 켜진 시각으로 만든 ID)를 적는다. 작업지시가 `RELEASED`면 `IN_PROGRESS`로 바꾼다. 취소와 엇갈려 이미 `CANCELLED`가 된 차도 실제로 투입됐으므로 `LAUNCHED`로 적는다. 같은 보고가 다시 오거나 이미 끝난 차면 바꾸지 않는다 |
| 완성·불량(unit) | 차를 `GOOD`/`NG`로 끝내고, `NG`면 불량 행 1개(사유 미분류)를 만든다. 차가 떠난 설비 code가 `equipment` table에 없으면 설비를 비워 두고 불량 행은 만들지 않는다(불량 행은 설비 없이 만들 수 없다). 작업지시의 차가 모두 끝나면 `DONE`. 투입 보고를 놓친 차의 실적도 받는다. 이미 끝난 차의 실적이 다시 오면 무시하고 경고를 남긴다(불량 행이 두 번 생기지 않는다) |
| simulator 연결(online) | 기동 ID가 지난번과 같으면(gateway 재연결) 아무것도 바꾸지 않고 투입 순서만 다시 보낸다. 새 기동이면 옛 기동에서 line 안에 있던 차를 정리한다. ingest가 저장한 실적(`production_unit`)이 있는 차는 그 실적으로 끝내고, 없는 차는 투입 대기로 되돌려 재투입 횟수(`relaunch_count`)를 1 올린다. 취소된 작업지시의 차는 되돌리지 않고 `CANCELLED`로 둔다 |
| MES가 만들지 않은 차 ID | 무시한다 (`SIM_FREE_RUN`으로 작업지시 없이 돈 차) |

투입 순서 목록은 투입 대기 차 중 재투입 차(`relaunch_count`가 1 이상)를 먼저, 그다음 투입 순서 번호 순으로 앞에서 정해진 대수(기본 20대)까지 담는다.

비가동은 설비 상태 message로 계산한다. `DOWN`을 받으면 그 설비의 구간을 연다(시작 시각과 그때 설비에 있던 차의 작업지시를 적는다). 이미 열려 있으면 그대로 둔다(재연결로 다시 온 `DOWN`이 고장 1번을 여러 구간으로 나누지 않게). 열린 구간이 없는데 온 `DOWN`의 시각이 그 설비에서 마지막으로 닫힌 구간의 끝보다 이르거나 같으면 열지 않고 경고를 남긴다. mes-api가 다시 연결할 때 broker가 옛 기동의 마지막 상태(`DOWN`)를 다시 보내는 경우가 있는데, 이것으로 이미 닫은 고장을 다시 열지 않기 위해서다. `DOWN`이 아닌 상태를 받으면 그 시각으로 닫는다. simulator가 새 기동으로 연결되면 재시작으로 고장도 사라지므로, 열린 구간을 모두 연결 시각으로 닫고 "끝을 추정함"으로 표시한다. 시각 순서(끝 ≥ 시작)는 검사하지 않는다. 검사에 걸린 message는 다시 받아도 계속 실패해서 뒤의 message를 막기 때문이다.

## MQTT 처리
mes-api는 broker에 client ID `mes-api`로 붙는다. 꺼져 있던 동안의 message를 broker가 보관했다가 넘겨주도록 persistent session(`cleanSession=false`)을 쓴다.

| 방향 | topic | 하는 일 |
|---|---|---|
| 받기 | `msdf/plant1/body/line1/BODY-01/launch` | 투입 보고 → 차를 `LAUNCHED`로 |
| 받기 | `msdf/plant1/+/line1/+/unit` | 완성·불량 → 차를 `GOOD`/`NG`로, 불량 행 |
| 받기 | `msdf/plant1/+/line1/+/status` | 설비 상태 → 비가동 구간 열기·닫기 |
| 받기 | `msdf/plant1/sys/connection/simulator` | simulator 연결(online) → 새 기동이면 재공 정리, 기동 ID 기억 |
| 보내기 | `msdf/plant1/mes/dispatch` | 투입 순서 (retained). 투입 대기 차 앞 20대와 기동 ID |
| 보내기 | `msdf/plant1/sys/connection/mes-api` | mes-api 연결 상태 (retained). 비정상으로 끊기면 broker가 `online: false`를 대신 보낸다(LWT) |

처리 순서와 transaction:
- message는 Paho(MQTT library)가 넘겨주는 thread 하나에서 받은 순서대로 처리한다. message 1개 = DB transaction 1개다.
- 처리가 끝나야 broker에 "받았다"(ack)를 보낸다. 그래서 처리 도중 mes-api가 죽어도 그 message는 다시 온다. 같은 message를 두 번 처리해도 결과가 같다(위 상태 계산 표).
- 차·작업지시를 바꾸는 처리와 하달·취소 API는 시작할 때 `line_state`의 `line1` 행을 잠근다. 그래서 둘이 동시에 와도 한쪽이 끝난 뒤 다른 쪽이 계산한다. 예를 들어 취소와 그 작업지시 차의 투입 보고가 동시에 와도 한쪽 결과가 사라지지 않고, 하달 두 건이 동시에 와도 차 번호가 겹치지 않는다.

투입 순서(dispatch) 발행:
- 처리 thread는 DB commit이 끝난 뒤 "다시 보내야 함" 표시만 한다. 별도 발행 thread(`dispatch-publisher`)가 표시를 보면 그때의 DB 목록을 읽어 보낸다.
- 표시가 여러 번 쌓였으면 한 번만 보낸다. 투입 순서는 "지금 넣을 차 목록"이라는 상태라서 마지막 목록만 뜻이 있다. 그래서 log의 `dispatch published` 줄 수는 처리한 message 수보다 적을 수 있다.
- 따로 두는 이유: Paho가 message를 넘겨주는 thread에서 발행하고 완료를 기다리면, 밀린 message가 많을 때 Paho의 수신이 멈춰 발행 완료 응답도 받지 못하고 멈춘다.
- MQTT에 연결될 때마다(처음과 재연결) 한 번 보낸다. broker가 재시작해 retained 목록이 사라져도 다시 채운다.

## 장애 처리
| 상황 | mes-api 동작 | 결과 |
|---|---|---|
| broker가 아직 안 떴음 (기동 순서) | 1초부터 늘려 최대 10초 간격으로 연결을 다시 시도한다 | 연결되면 정상 동작 |
| MQTT 끊김 | Paho가 자동으로 다시 연결한다. 연결되면 다시 구독하고, `online`을 보내고, 투입 순서를 다시 보낸다 | 끊긴 동안 온 message는 broker가 보관했다가 넘긴다 (broker 재시작 시는 사라짐) |
| DB 장애 | 처리하던 message에서 예외가 나면 ack하지 않고 MQTT 연결을 끊는다. 다시 연결하면 broker가 ack 안 된 message를 그 message부터 순서대로 다시 보낸다. Paho는 끊을 때 처리 대기열의 뒤쪽 message도 버리므로 순서가 바뀌지 않는다 | DB가 돌아오면 잃은 것 없이 이어서 처리한다. DB 연결은 최대 30초 기다리므로, 그보다 짧은 장애는 끊김 없이 기다렸다 처리된다 |
| 잘못된 payload (JSON 아님, 필수 field 없음, 모르는 상태 값, timezone 없는 시각) | 경고 log(`bad payload ... ignored`)를 남기고 ack한다 | 다시 받아도 같으므로 버린다. 뒤의 message가 막히지 않는다 |
| `equipment` table에 없는 설비 code | 설비 상태는 무시하고, 완성·불량은 설비 없이 반영한다 (경고 log) | 그 차의 NG는 불량 행이 없다 |
| mes-api 재시작 | 정상 종료면 `online: false`를 보내고 끊는다. 다시 켜지면 보관된 message를 차례로 처리하고 투입 순서를 다시 보낸다 | 잃지 않는다. simulator는 그동안 이미 받은 목록의 차만 넣는다 |
| simulator 재시작 | 새 기동 ID의 online을 받으면 line 안에 있던 차를 실적으로 끝내거나 투입 대기로 되돌리고, 열린 비가동을 닫고, 새 기동 ID로 투입 순서를 보낸다 | 사라진 차는 같은 차 ID로 다시 투입된다 |

한계: code 결함으로 매번 실패하는 message가 있으면 다시 받기를 반복하며 뒤의 message를 막는다. log에 `processing ... failed` 줄이 같은 topic으로 반복되면 이 경우다.

## 상태 확인
`GET /actuator/health`가 앱 상태와 DB 연결 상태를 돌려준다. DB에 연결되지 않으면 `db`가 `DOWN`이고 전체 상태도 `DOWN`이 된다.

```
docker compose exec mes-api curl -s localhost:8080/actuator/health
{"status":"UP","components":{"db":{"status":"UP"}, ...}}
```

## DB
mes-api가 쓰는 table(작업지시, 차 1대, 불량, 비가동, 근무조 등)은 [db/README.md](../db/README.md)에 설명이 있다. table을 만드는 SQL은 저장소의 `db/init/`에 있고 DB container를 처음 만들 때 실행된다. mes-api가 직접 table을 만들거나 바꾸지 않는다. Hibernate는 기동할 때 entity와 table이 맞는지만 검사하고(`ddl-auto: validate`), 맞지 않으면 앱이 뜨지 않는다.

DB 접근은 두 가지로 나눠 쓴다 (D-29).

| 방식 | 쓰는 곳 | 이유 |
|---|---|---|
| JPA (Spring Data JPA, Hibernate) | mes-api가 쓰는 table 6개(계획, 작업지시, 차, 불량, 비가동, `line_state`)의 모든 쓰기와 단건 조회. 상태 전이 같은 핵심 업무 logic | 상태를 바꾸는 code가 entity method에 모이고, 저장 SQL을 따로 쓰지 않는다 |
| SQL (`JdbcClient`, `store/SqlQueries`) | 다른 module이 쓰는 table 읽기(ingest의 `production_unit`, 기준정보 `equipment`), 앞으로 집계 조회(작업지시 실적, 불량·비가동 조회, 실적 대조, OEE)와 대량 처리 | 상태별 대수 세기, 기간 집계, 두 table 대조, TimescaleDB 함수는 SQL이 직접적이다 |

주의할 점:
- 같은 transaction 안에서 JPA로 바꾼 MES table을 SQL로 다시 읽지 않는다. Hibernate는 바뀐 값을 commit 직전에 몰아서 DB에 쓰므로, 그 전에 SQL로 읽으면 바뀌기 전 값이 보인다. 지금 둘이 섞이는 곳은 simulator 재시작 처리에서 ingest의 `production_unit`을 읽는 것뿐이고, 이 table은 JPA가 바꾸지 않는다.
- JPA는 INSERT할 때 모든 column 값을 넣으므로 DB 기본값(불량 사유 `UNCLASSIFIED`, 비가동 사유 `BREAKDOWN_UNCLASSIFIED`, 차 상태 `QUEUED` 등)이 쓰이지 않는다. 그래서 entity 초기값을 DB 기본값과 같게 두고, 같은지 `EntityMappingTest`로 확인한다. 생성 시각(`created_at`)도 DB의 `now()` 대신 mes-api 시계로 넣는다.
- 하달로 만든 차는 작업지시를 통해 함께 저장된다(작업지시 → 차 `cascade PERSIST`).

## 설정 (환경변수)
| 이름 | 기본값 | 뜻 |
|---|---|---|
| `MES_DB_URL` | `jdbc:postgresql://localhost:5432/sdf` | DB 주소. compose에서는 `db` container를 가리킨다 |
| `POSTGRES_USER` | `sdf` | DB 사용자 |
| `POSTGRES_PASSWORD` | 없음 | DB 비밀번호. `.env`에서 받는다 |
| `MES_HTTP_PORT` | `8080` | API port. compose는 이 PC에서만(`127.0.0.1:8080`) 열어 둔다 |
| `MQTT_HOST`, `MQTT_PORT` | `localhost`, `1883` | broker 주소. compose에서는 `mqtt` container |
| `MES_MQTT_ENABLED` | `true` | `false`면 MQTT에 붙지 않는다 (DB만 쓰는 test용) |
| `MES_MQTT_MAX_RECONNECT_S` | `10` | MQTT 재연결 간격 상한(초) |
| `MES_SEQUENCE_WINDOW` | `20` | 투입 순서 목록에 담는 투입 대기 차 수 |

## test
`mes-api` folder에서 `./gradlew test`를 돌린다 (Windows는 `gradlew.bat test`). Docker가 켜져 있어야 한다.
DB가 필요한 test는 Testcontainers(test 중에 Docker container를 띄우는 library)로 compose와 같은 TimescaleDB image를 띄우고, 저장소의 `db/init/*.sql`을 그대로 적용한 뒤 돈다. 그래서 schema를 고치면 이 test가 바로 그 schema로 확인한다.
JDK 21이 없는 PC에서도 Gradle이 JDK 21을 받아 와서 돌린다.

지금 있는 test (`domain` test는 Docker 없이 돈다: `./gradlew test --tests 'com.minisdf.mes.domain.*'`):
- `HealthTest`: 앱이 DB에 붙어 뜨고 `/actuator/health`가 `UP`, 그 안의 `db`도 `UP`인지
- `ReleaseAndCancelTest`: 하달로 만든 차 ID와 번호(첫 번호 1, 9자리 끝 `U999999999`까지 되고 넘으면 거절), 상태가 맞지 않는 하달·취소 거절, 취소 때 투입 대기 차만 바뀌는지
- `LaunchAndUnitTest`: 투입·완성·불량의 상태 변화와 작업지시 완료, 중복 event, 투입 보고를 놓친 실적, 취소와 투입이 엇갈린 경우, 설비 상태가 투입 보고보다 먼저 온 경우
- `SimulatorOnlineTest`: 같은 기동·새 기동의 재공 정리(실적이 있는 차와 없는 차), 재투입 횟수, 취소된 작업지시의 차, 되돌린 차의 옛 실적이 늦게 온 경우
- `DispatchPlannerTest`: 투입 순서(재투입 먼저), 20대 경계(19·20·21대), 재투입 차가 뒤쪽 차를 목록 밖으로 미는 경우
- `DowntimeRulesTest`: 비가동 열기·유지·닫기, 재시작 때 추정으로 닫기, 끝이 시작보다 이른 시각도 닫는지, 오래된 `DOWN`(마지막으로 닫힌 끝보다 이름·같음은 무시, 늦음은 열기)
- `PayloadsTest`, `TopicsTest`: spec 예시 payload 읽기, 잘못된 payload 거절(JSON 아님, field 없음, timezone 없는 시각, 모르는 값), 투입 순서·연결 상태 payload 형식, topic 구분
- `MessageHandlerTest`: topic별 처리, 잘못된 payload는 넘기고 DB 오류는 던지는지
- `DispatchPublisherTest`: 표시 없으면 안 보냄, 여러 표시는 한 번, 발행·DB 읽기 실패 때 표시 유지, 보내는 사이 새 표시가 오면 다시 보냄
- `ProductionServiceTest` (DB): 하달 번호, 동시 하달 6건이 번호를 겹치지 않는지, 투입·완성·불량 저장과 작업지시 완료 시각, 중복·모르는 차, 모르는 설비의 NG, 취소, simulator 재시작 복구와 비가동 닫기, 투입 순서 목록 20대, 비가동 열기·닫기와 오래된 `DOWN`, 투입 순서 다시 보내기 표시가 commit 뒤에만 가는지
- `WorkOrderApiTest` (DB): 생성·하달·취소 응답 형식(snake_case, UTC), 400·404·409 Problem Details
- `MqttFlowTest` (DB + Mosquitto container): 실제 broker로 투입·완성 처리와 투입 순서 발행, 잘못된 payload 뒤의 message 처리, 처리 실패 뒤 다시 연결해 같은 message를 순서대로 다시 받는지
- `EntityMappingTest` (DB): entity와 실제 schema가 맞는지(`ddl-auto: validate`로 뜸), 하달한 차가 작업지시를 통해 저장되는지, entity 초기값과 DB 기본값(차 상태·재투입 수, 불량 사유·수량, 비가동 사유·추정 여부)이 같은지, 시각이 UTC로 저장되는지
- `SchemaTest`: 기본 data(근무조 시각, 근무조마다 휴식 1시간, 손실 분류 7가지, `line1` 행)와 제약(작업지시·차 상태 값, 투입 순서 번호 중복 금지, 불량은 차 1대에 1행, 설비마다 열린 비가동은 하나, MQTT로 받는 시각에는 순서 검사가 없음 등)

## file 지도
| file | 하는 일 |
|---|---|
| `build.gradle`, `settings.gradle` | Gradle 설정 (Spring Boot 3.5, Java 21, Spring Data JPA, Paho) |
| `gradlew`, `gradle/wrapper/` | 이 PC에 Gradle이 없어도 정해진 version을 받아 돌리는 script |
| `Dockerfile` | 2단계 build: JDK image에서 jar를 만들고 JRE image에서 실행한다 |
| `src/main/resources/application.yml` | 설정 (환경변수와 기본값) |
| `src/main/java/com/minisdf/mes/MesApiApplication.java` | 앱 시작점 |
| `src/main/java/com/minisdf/mes/domain/` | entity와 상태 계산: `WorkOrder`·`VehicleUnit`(상태 전이 method), `ProductionPlan`, `Defect`, `Downtime`, `LineState`, `ProductionRules`(투입·실적·simulator 연결), `DispatchPlanner`(투입 순서 목록), `DowntimeRules`(비가동 판단), `Outcome`(처리 결과) |
| `src/main/java/com/minisdf/mes/mqtt/` | MQTT: `MqttConnector`(연결·구독·ack·재연결), `MessageHandler`(topic별 처리), `Payloads`(payload 읽기·만들기), `DispatchPublisher`(투입 순서 발행 thread), `Topics` |
| `src/main/java/com/minisdf/mes/service/` | `ProductionService`(event·API 1개 = transaction 1개, entity를 읽어 상태 계산에 넘김), `DispatchQuery`(지금 보낼 투입 순서), API 응답 record |
| `src/main/java/com/minisdf/mes/store/` | JPA repository(entity별), `LineStateRepository.lockLine1`(행 잠금), `SqlQueries`(SQL, `JdbcClient`) |
| `src/main/java/com/minisdf/mes/api/` | REST API (계획·작업지시 생성, 하달·취소)와 오류 응답 |
| `src/main/java/com/minisdf/mes/config/` | 설정(`msdf.*`)과 시계 |
| `src/test/java/com/minisdf/mes/domain/` | 상태 계산 test (DB 없이) |
| `src/test/java/com/minisdf/mes/mqtt/`, `service/`, `api/` | 위 test |
| `src/test/java/com/minisdf/mes/DbTestSupport.java` | DB test 공통: TimescaleDB container를 띄우고 `db/init`을 적용, MQTT는 끔, commit한 test data 지우기 |
| `src/test/java/com/minisdf/mes/HealthTest.java`, `SchemaTest.java`, `EntityMappingTest.java` | 위 test |
