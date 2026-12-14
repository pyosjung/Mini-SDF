# mes-api — MES (작업지시·투입 순서·실적·비가동)

> code를 읽지 않고 mes-api가 무엇을 하는지 이해하기 위한 설명서다 (사람용).
> 정확한 계약은 [docs/spec.md](../docs/spec.md) §4(DB table)·§6(MES)이 기준이다. 이 문서는 **지금 code가 실제로 하는 일**을 적는다.

## 한 줄 요약
생산 계획과 작업지시를 받아 차 1대마다 ID를 붙이고, 그 차들을 어떤 순서로 line에 넣을지 simulator에 알려 주며, 투입·완성·불량·고장 정지를 기록하는 MES(제조 실행 system)다. Java 21과 Spring Boot 3으로 만든다.

## 지금 되는 것
mes-api는 4개 PR로 나눠 만든다. 지금은 두 번째 PR까지 들어 있다.

| 단계 | 내용 | 상태 |
|---|---|---|
| 1 | DB table과 기본 data, 앱 뼈대(DB 연결, 상태 확인 주소), compose·CI 연결 | 됨 |
| 2 | 차 상태와 작업지시 상태가 event마다 어떻게 바뀌는지 계산하는 부분 (DB·MQTT 없이 단위 test) | 됨 |
| 3 | MQTT로 투입·완성·설비 상태를 받아 DB에 반영하고 투입 순서를 보내는 부분, 작업지시 생성·하달·취소 API. 이때 simulator가 MES 지시 없이 차를 넣는 설정(`SIM_FREE_RUN`)을 끈다 | 아직 |
| 4 | 조회 API(작업지시 실적, 불량, 비가동, 실적 대조)와 API 계약 file | 아직 |

그래서 지금 mes-api는 켜지면 DB에 연결하고, 상태 확인 주소에 응답하는 것만 한다. 아래 "상태 계산"은 code와 test만 있고 아직 아무 곳에서도 부르지 않는다. MQTT에는 아직 붙지 않으므로 line 동작에 영향을 주지 않는다.

## 상태 계산 (`domain` package)
event 하나를 받았을 때 차·작업지시·비가동이 어떻게 바뀌어야 하는지를 계산만 하는 부분이다. DB에서 읽어 온 값을 넘기면 "바뀐 차, 바뀐 작업지시, 새로 넣을 불량 행, 투입 순서(dispatch)를 다시 보내야 하는지, 새로 기억할 simulator 기동 ID, 경고 문구"를 돌려준다. 저장과 MQTT 발행은 세 번째 PR의 MQTT 처리 부분이 한 transaction 안에서 한다.

차 상태는 `QUEUED`(투입 대기) → `LAUNCHED`(line 안) → `GOOD`/`NG`(끝)으로 가고, 작업지시를 취소하면 투입 대기 차만 `CANCELLED`가 된다. 작업지시는 `PLANNED`(생성) → `RELEASED`(하달) → `IN_PROGRESS`(첫 투입 또는 첫 실적) → `DONE`(모든 차가 끝남)으로 간다. `DONE`·`CANCELLED`는 끝 상태라 늦게 온 event가 작업지시 상태를 바꾸지 않는다.

| 받은 것 | 계산 |
|---|---|
| 작업지시 하달 | 수량만큼 차를 만든다. 차 ID는 `U` + 전역 투입 순서 번호 9자리(예 `U000000153`)이고, 번호는 지금까지의 마지막 번호 다음부터 붙인다. 9자리를 넘으면 하달을 거절한다. `PLANNED`가 아닌 작업지시는 거절한다(API에서 409) |
| 작업지시 취소 | 투입 대기 차만 `CANCELLED`로 바꾼다. line 안의 차는 끝까지 가고 실적도 남는다. 끝 상태의 작업지시는 거절한다 |
| 투입 보고(launch) | 차를 `LAUNCHED`로 바꾸고 투입 시각과 simulator 기동 ID(`boot_id`, simulator가 켜진 시각으로 만든 ID)를 적는다. 작업지시가 `RELEASED`면 `IN_PROGRESS`로 바꾼다. 취소와 엇갈려 이미 `CANCELLED`가 된 차도 실제로 투입됐으므로 `LAUNCHED`로 적는다. 같은 보고가 다시 오거나 이미 끝난 차면 바꾸지 않는다 |
| 완성·불량(unit) | 차를 `GOOD`/`NG`로 끝내고, `NG`면 불량 행 1개(사유 미분류)를 만든다. 작업지시의 차가 모두 끝나면 `DONE`. 투입 보고를 놓친 차의 실적도 받는다. 이미 끝난 차의 실적이 다시 오면 무시하고 경고를 남긴다(불량 행이 두 번 생기지 않는다) |
| simulator 연결(online) | 기동 ID가 지난번과 같으면(gateway 재연결) 아무것도 바꾸지 않고 투입 순서만 다시 보낸다. 새 기동이면 옛 기동에서 line 안에 있던 차를 정리한다. ingest가 저장한 실적(`production_unit`)이 있는 차는 그 실적으로 끝내고, 없는 차는 투입 대기로 되돌려 재투입 횟수(`relaunch_count`)를 1 올린다. 취소된 작업지시의 차는 되돌리지 않고 `CANCELLED`로 둔다 |
| MES가 만들지 않은 차 ID | 무시한다 (`SIM_FREE_RUN`으로 작업지시 없이 돈 차) |

투입 순서 목록은 투입 대기 차 중 재투입 차(`relaunch_count`가 1 이상)를 먼저, 그다음 투입 순서 번호 순으로 앞에서 정해진 대수(기본 20대)까지 담는다.

비가동은 설비 상태 message로 계산한다. `DOWN`을 받으면 그 설비의 구간을 연다(시작 시각과 그때 설비에 있던 차의 작업지시를 적는다). 이미 열려 있으면 그대로 둔다(재연결로 다시 온 `DOWN`이 고장 1번을 여러 구간으로 나누지 않게). `DOWN`이 아닌 상태를 받으면 그 시각으로 닫는다. simulator가 새 기동으로 연결되면 재시작으로 고장도 사라지므로, 열린 구간을 모두 연결 시각으로 닫고 "끝을 추정함"으로 표시한다. 시각 순서(끝 ≥ 시작)는 검사하지 않는다. 검사에 걸린 message는 다시 받아도 계속 실패해서 뒤의 message를 막기 때문이다.

## 상태 확인
`GET /actuator/health`가 앱 상태와 DB 연결 상태를 돌려준다. DB에 연결되지 않으면 `db`가 `DOWN`이고 전체 상태도 `DOWN`이 된다.

```
docker compose exec mes-api curl -s localhost:8080/actuator/health
{"status":"UP","components":{"db":{"status":"UP"}, ...}}
```

## DB
mes-api가 쓰는 table(작업지시, 차 1대, 불량, 비가동, 근무조 등)은 [db/README.md](../db/README.md)에 설명이 있다. table을 만드는 SQL은 저장소의 `db/init/`에 있고 DB container를 처음 만들 때 실행된다. mes-api가 직접 table을 만들거나 바꾸지 않는다.

## 설정 (환경변수)
| 이름 | 기본값 | 뜻 |
|---|---|---|
| `MES_DB_URL` | `jdbc:postgresql://localhost:5432/sdf` | DB 주소. compose에서는 `db` container를 가리킨다 |
| `POSTGRES_USER` | `sdf` | DB 사용자 |
| `POSTGRES_PASSWORD` | 없음 | DB 비밀번호. `.env`에서 받는다 |
| `MES_HTTP_PORT` | `8080` | API port. compose는 이 PC에서만(`127.0.0.1:8080`) 열어 둔다 |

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
- `DowntimeRulesTest`: 비가동 열기·유지·닫기, 재시작 때 추정으로 닫기, 끝이 시작보다 이른 시각도 닫는지
- `SchemaTest`: 기본 data(근무조 시각, 근무조마다 휴식 1시간, 손실 분류 7가지, `line1` 행)와 제약(작업지시·차 상태 값, 투입 순서 번호 중복 금지, 불량은 차 1대에 1행, 설비마다 열린 비가동은 하나, MQTT로 받는 시각에는 순서 검사가 없음 등)

## file 지도
| file | 하는 일 |
|---|---|
| `build.gradle`, `settings.gradle` | Gradle 설정 (Spring Boot 3.5, Java 21) |
| `gradlew`, `gradle/wrapper/` | 이 PC에 Gradle이 없어도 정해진 version을 받아 돌리는 script |
| `Dockerfile` | 2단계 build: JDK image에서 jar를 만들고 JRE image에서 실행한다 |
| `src/main/resources/application.yml` | 설정 (환경변수와 기본값) |
| `src/main/java/com/minisdf/mes/MesApiApplication.java` | 앱 시작점 |
| `src/main/java/com/minisdf/mes/domain/` | 상태 계산: `ProductionRules`(하달·취소·투입·실적·simulator 연결), `DispatchPlanner`(투입 순서 목록), `DowntimeRules`(비가동), `ProductionView`(계산에 넘기는 차·작업지시 묶음), `Outcome`(계산 결과) |
| `src/test/java/com/minisdf/mes/domain/` | 상태 계산 test (DB 없이) |
| `src/test/java/com/minisdf/mes/DbTestSupport.java` | DB test 공통: TimescaleDB container를 띄우고 `db/init`을 적용 |
| `src/test/java/com/minisdf/mes/HealthTest.java`, `SchemaTest.java` | 위 test |
