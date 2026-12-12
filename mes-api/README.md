# mes-api — MES (작업지시·투입 순서·실적·비가동)

> code를 읽지 않고 mes-api가 무엇을 하는지 이해하기 위한 설명서다 (사람용).
> 정확한 계약은 [docs/spec.md](../docs/spec.md) §4(DB table)·§6(MES)이 기준이다. 이 문서는 **지금 code가 실제로 하는 일**을 적는다.

## 한 줄 요약
생산 계획과 작업지시를 받아 차 1대마다 ID를 붙이고, 그 차들을 어떤 순서로 line에 넣을지 simulator에 알려 주며, 투입·완성·불량·고장 정지를 기록하는 MES(제조 실행 system)다. Java 21과 Spring Boot 3으로 만든다.

## 지금 되는 것
mes-api는 4개 PR로 나눠 만든다. 지금은 첫 번째 PR까지 들어 있다.

| 단계 | 내용 | 상태 |
|---|---|---|
| 1 | DB table과 기본 data, 앱 뼈대(DB 연결, 상태 확인 주소), compose·CI 연결 | 됨 |
| 2 | 차 상태와 작업지시 상태가 event마다 어떻게 바뀌는지 계산하는 부분 (DB·MQTT 없이 단위 test) | 아직 |
| 3 | MQTT로 투입·완성·설비 상태를 받아 DB에 반영하고 투입 순서를 보내는 부분, 작업지시 생성·하달·취소 API. 이때 simulator가 MES 지시 없이 차를 넣는 설정(`SIM_FREE_RUN`)을 끈다 | 아직 |
| 4 | 조회 API(작업지시 실적, 불량, 비가동, 실적 대조)와 API 계약 file | 아직 |

그래서 지금 mes-api는 켜지면 DB에 연결하고, 상태 확인 주소에 응답하는 것만 한다. MQTT에는 아직 붙지 않으므로 line 동작에 영향을 주지 않는다.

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

지금 있는 test:
- `HealthTest`: 앱이 DB에 붙어 뜨고 `/actuator/health`가 `UP`, 그 안의 `db`도 `UP`인지
- `SchemaTest`: 기본 data(근무조 시각, 근무조마다 휴식 1시간, 손실 분류 7가지, `line1` 행)와 제약(작업지시·차 상태 값, 투입 순서 번호 중복 금지, 불량은 차 1대에 1행, 설비마다 열린 비가동은 하나, MQTT로 받는 시각에는 순서 검사가 없음 등)

## file 지도
| file | 하는 일 |
|---|---|
| `build.gradle`, `settings.gradle` | Gradle 설정 (Spring Boot 3.5, Java 21) |
| `gradlew`, `gradle/wrapper/` | 이 PC에 Gradle이 없어도 정해진 version을 받아 돌리는 script |
| `Dockerfile` | 2단계 build: JDK image에서 jar를 만들고 JRE image에서 실행한다 |
| `src/main/resources/application.yml` | 설정 (환경변수와 기본값) |
| `src/main/java/com/minisdf/mes/MesApiApplication.java` | 앱 시작점 |
| `src/test/java/com/minisdf/mes/DbTestSupport.java` | DB test 공통: TimescaleDB container를 띄우고 `db/init`을 적용 |
| `src/test/java/com/minisdf/mes/HealthTest.java`, `SchemaTest.java` | 위 test |
