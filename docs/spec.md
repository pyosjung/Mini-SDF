# Mini-SDF 명세 (Single Source of Truth)

이 문서는 모든 모듈과 AI 에이전트(Claude Code, Codex)가 따르는 공통 계약이다.
여기에 없는 토픽·필드·테이블을 새로 만들 때는 **먼저 이 문서를 수정**하고 코드를 바꾼다.

## 1. 도메인

가상 자동차 공장의 3개 공정, 8개 설비.

| 공정 코드 | 공정명 | 설비 코드 | 설비명 | 기준 사이클(초) |
|---|---|---|---|---|
| BODY | 차체 | BODY-01 | 차체 용접로봇 #1 | 50 |
| BODY | 차체 | BODY-02 | 차체 용접로봇 #2 | 50 |
| BODY | 차체 | BODY-03 | 실러 도포 로봇 | 45 |
| PAINT | 도장 | PAINT-01 | 도장 로봇 #1 | 55 |
| PAINT | 도장 | PAINT-02 | 도장 로봇 #2 | 55 |
| ASSY | 의장 | ASSY-01 | 체결 공구 스테이션 | 48 |
| ASSY | 의장 | ASSY-02 | 도어 장착 로봇 | 52 |
| ASSY | 의장 | ASSY-03 | 액 주입기 | 40 |

설비 기준정보는 두 곳에 있다: `simulator/simulator/config.py`(시뮬레이션 파라미터)와
`db/init/001_schema.sql`(MES 기준정보 seed). **둘을 같이 수정해야 한다.**

설비 상태: `RUN`(가동) / `IDLE`(대기) / `DOWN`(고장 정지)

### 라인 흐름 (D-13)
차 1대(unit)가 위 표의 순서대로 8개 설비를 **모두 차례로** 거친다 (각 설비는 서로 다른 작업을 한다).

```
투입 → BODY-01 → [1] → BODY-02 → [1] → BODY-03 → [5] → PAINT-01 → [1] → PAINT-02 → [5] → ASSY-01 → [1] → ASSY-02 → [1] → ASSY-03 → 완성
                                                  ↑ 공정 사이 버퍼                     ↑
```
- `[n]`: 설비 사이 버퍼 용량(대). 같은 공정 안은 1, 공정 사이는 5 (`simulator/simulator/config.py`).
- 설비는 앞 버퍼에서 1대를 꺼내 사이클타임 동안 작업하고, 끝나면 뒤 버퍼에 넣는다. 첫 설비(BODY-01)는 작업지시 대기열에서 투입한다.
- 대기(`IDLE`)의 이유 `idle_reason`
  - `STARVED`: 앞 버퍼가 비어 작업할 차가 없음
  - `BLOCKED`: 작업을 끝냈는데 뒤 버퍼가 가득 차 내보내지 못함 (차를 들고 기다림)
  - `NO_ORDER`: 첫 설비가 투입할 작업지시가 없음
- 고장(`DOWN`): 작업 중인 차를 붙든 채 멈춘다. 그 결과 앞 설비는 `BLOCKED`, 뒤 설비는 `STARVED`로 이어진다. `repair` 후 남은 작업을 이어서 한다.
- 불량: 각 설비가 작업을 끝낼 때 불량률(열화되면 증가)로 판정한다. 불량인 차는 그 설비에서 라인 밖으로 빠지고 뒤로 가지 않는다.
- 차 ID `unit_id`: `{boot_id}-{n}` (`boot_id`는 시뮬레이터 기동 시각 `YYYYMMDDHHMMSS`, `n`은 투입 순번). 재시작해도 겹치지 않는다.
- 작업지시가 없을 때: `SIM_FREE_RUN=true`(기본값)이면 `work_order_id: null`인 차를 계속 투입한다 (MES 없이 시뮬레이터·PHM 데이터를 만들기 위해).
  `false`이면 `NO_ORDER`로 멈춘다. MES 연동(2주차) 후 compose에서 `false`로 바꾼다.
- 시뮬레이터 재시작: 라인 안의 차(재공)는 사라진다. 끝나지 않은 차는 실적 이벤트가 오지 않는다 (작업지시 하달의 `remaining`으로 다시 투입, 아래 dispatch 참고).
- 기존의 무작위 `IDLE`(자재 결품 흉내)은 없앤다. 대기는 흐름에서만 생긴다.
- 흐름 계산(버퍼·투입·차 이동)은 `Line` 클래스의 순수 계산으로 두고 MQTT·OPC UA와 분리해 단위 테스트한다.

## 2. MQTT 토픽 (UNS, D-15)

ISA-95 계층: `msdf`(기업) / `plant1`(사이트) / `{area}`(영역) / `line1`(라인) / `{equipment}`(설비) / `{메시지}`.
- `{area}`는 공정 코드의 소문자다: `BODY`→`body`, `PAINT`→`paint`, `ASSY`→`assy`. `{equipment}`는 설비 코드 그대로(대문자, 예 `ASSY-02`).
- 설비 단위가 아닌 메시지는 `msdf/plant1/mes/...`(MES 업무), `msdf/plant1/sys/...`(시스템)에 둔다. 설비 토픽과 깊이가 달라 와일드카드가 섞이지 않는다.
- payload의 `equipment` 필드가 원본이다. 받는 쪽은 토픽에서 설비를 뽑지 않고 payload를 쓴다 (토픽은 라우팅용).

| 토픽 | 발행자 (gateway 도입 전 → 지금) | 구독자 (gateway 도입 전 → 지금) | 주기 | QoS | retain | 설명 |
|---|---|---|---|---|---|---|
| `msdf/plant1/{area}/line1/{equipment}/telemetry` | simulator → gateway | ingest, (phm, dashboard) | 1초 | 0 | X | 설비 계측값 |
| `msdf/plant1/{area}/line1/{equipment}/status` | simulator → gateway | (dashboard) | 상태·대기 이유 변경 시 | 1 | O | 현재 상태 |
| `msdf/plant1/{area}/line1/{equipment}/unit` | simulator → gateway | ingest | 차가 라인을 떠날 때 | 1 | X | 대 단위 실적 이벤트 (완성·불량) |
| `msdf/plant1/{area}/line1/{equipment}/cmd` | 운영자 CLI | simulator → gateway | 이벤트 | 1 | X | 고장 주입·수리 명령 |
| `msdf/plant1/{area}/line1/{equipment}/alarm` | ingest | (dashboard) | 이벤트 | 1 | X | Rule 알람 |
| `msdf/plant1/mes/dispatch` | 운영자 CLI → mes-api(2주차) | simulator → gateway | 변경 시 | 1 | O | 작업지시 하달 (투입 대기열 전체) |
| `msdf/plant1/sys/connection/{client_id}` | 각 클라이언트 (끊김 시 브로커가 LWT로) | ingest, (dashboard) | 연결·종료 시 | 1 | O | 연결 상태 |

- 구독 와일드카드 예: 모든 계측 `msdf/plant1/+/line1/+/telemetry`, 모든 알람 `msdf/plant1/+/line1/+/alarm`.
- gateway 도입 후: OPC UA 서버(시뮬레이터)가 `ts`·`seq`·`unit_id`를 만들고 gateway는 값을 바꾸지 않고 전달한다. `cmd`·`dispatch`는 gateway가 받아 OPC UA로 설비에 쓴다.
  노드 구성·전달 규칙·재연결 처리는 아래 "OPC UA 연결과 gateway" 절 (D-20). payload 형식은 바뀌지 않는다.
- 구 토픽(`factory/...`)에서 바꿀 때: 브로커는 `persistence false`라 재시작하면 구 retained 메시지가 사라진다. 전환 검증 때 `docker compose restart mqtt`로 정리한다.
  구 토픽과 새 토픽을 동시에 발행하는 기간은 두지 않는다 (simulator·ingest를 한 PR에서 바꾼다).

### telemetry payload
```json
{
  "ts": "2026-12-08T09:00:00.000+00:00",
  "seq": 1234,
  "equipment": "ASSY-02",
  "process": "ASSY",
  "status": "IDLE",
  "idle_reason": "STARVED",
  "work_order_id": 17,
  "cycle_time_s": 52.3,
  "vibration_mm_s": 2.61,
  "current_a": 12.4,
  "temperature_c": 36.2,
  "good_total": 120,
  "ng_total": 2
}
```
- `seq`: 설비별 메시지 순번. 1부터 1씩 증가하고, 시뮬레이터가 재시작하면 1로 돌아간다.
- `idle_reason`: `status`가 `IDLE`일 때 `STARVED` / `BLOCKED` / `NO_ORDER`, 그 밖에는 null (§1 라인 흐름).
- `work_order_id`: 지금 설비에 있는 차의 작업지시 ID. 차가 없거나 작업지시 없이 투입된 차면 null. 재공(작업지시별로 어느 설비에 차가 있는지)을 이것으로 본다.
- `cycle_time_s`: 마지막으로 완료한 1대의 사이클타임(아직 없으면 null). 대기 시간은 포함하지 않는다.
- `good_total`, `ng_total`: 시뮬레이터 시작 이후 이 설비에서 양품으로 넘긴 수 / 불량으로 판정한 수의 누적 (구간 생산량은 차분으로 계산).
  작업지시별 실적은 이 값이 아니라 `unit` 이벤트로 센다.

### status payload
```json
{"ts": "...", "equipment": "ASSY-02", "status": "IDLE", "idle_reason": "BLOCKED"}
```

### unit payload (대 단위 실적 이벤트, D-14)
차 1대가 라인을 떠날 때 한 번 발행한다: 마지막 설비(ASSY-03)를 양품으로 나오면 `GOOD`, 어느 설비에서든 불량으로 빠지면 `NG`.
```json
{"ts": "...", "unit_id": "20261208090000-153", "work_order_id": 17, "vehicle_model": "AVANTE",
 "equipment": "PAINT-02", "result": "NG"}
```
- 발행 토픽의 `{equipment}`는 차가 떠난 설비(GOOD이면 ASSY-03, NG이면 불량 판정 설비)다.
- `unit_id`는 차마다 한 번만 나온다. ingest는 `unit_id` 고유 인덱스로 중복을 무시한다.
- 한계: QoS 1이어도 ingest가 꺼져 있는 동안의 이벤트는 받지 못한다 (D-7, persistent session 없음). 그때는 설비별 `good_total`·`ng_total` 차분과 비교해 빠진 수를 알 수 있다.

### cmd payload
```json
{"command": "fault", "equipment": "ASSY-02"}
{"command": "repair", "equipment": "ASSY-02"}
```
`fault`는 베어링 열화를 시작시킨다: 진동이 시뮬레이션 시간 1800초(`FAULT_DURATION_S`)에 걸쳐
약 13 mm/s까지 증가한 뒤 `DOWN`. 기본 `SIM_SPEED=10`이면 실제로는 약 3분이 걸린다.
`repair`는 설비를 정상 상태(`RUN`, 열화 0)로 되돌린다.
CLI는 그대로 `python -m simulator.control fault ASSY-02`이고, 설비 코드로 토픽을 찾는다.

### dispatch payload (작업지시 하달, D-14)
MES가 라인에 내린 투입 대기열 **전체**를 retained로 발행한다 (명령이 아니라 상태). 순서가 투입 순서다.
```json
{"ts": "...", "orders": [
  {"work_order_id": 17, "vehicle_model": "AVANTE", "quantity": 100, "remaining": 63},
  {"work_order_id": 18, "vehicle_model": "SONATA", "quantity": 50, "remaining": 50}
]}
```
- `remaining`: MES 기준 아직 실적(`unit` 이벤트)이 없는 대수 = `quantity` − (GOOD + NG).
- 시뮬레이터는 처음 보는 `work_order_id`면 `remaining`대를 투입 목록에 넣는다. 이미 아는 작업지시는 `remaining`을 무시하고 자기가 투입한 수를 따른다 (라인 안 재공을 두 번 투입하지 않기 위해).
  MQTT만 끊겼다 다시 붙어 retained를 다시 받는 경우도 프로세스가 살아 있으면 재공이 그대로이므로 같은 규칙을 따른다.
- 목록에서 빠진 작업지시는 더 투입하지 않는다 (취소·보류). 이미 라인 안에 있는 차는 끝까지 간다.
- 같은 내용을 여러 번 받아도 결과가 같다 (상태 발행이라 중복·재전송에 안전).
- **기동 대기 (프로세스 시작 직후)**: 시뮬레이터는 기동 후 `SIM_DISPATCH_GRACE_S`(기본 10초, 실제 시간. gateway 도입 전 5초) 동안 **투입하지 않고**,
  그동안 받은 dispatch 중 **마지막 것**으로 대기열을 만든다 (그 사이에 온 dispatch는 앞의 것을 통째로 바꾼다. "이미 아는 작업지시" 규칙은 대기가 끝난 뒤부터 적용).
  - 이유: 기동 직후 먼저 받는 retained dispatch는 오래됐을 수 있다. MES는 `sys/connection/simulator`(gateway 도입 후에는 gateway가 대신 발행, 아래 connection 절)의 `online: true`를 받으면 dispatch를 최신 값으로 다시 발행하므로,
    대기 중에 최신 값이 도착하면 그것이 오래된 값을 대신한다. 재공은 재시작으로 사라졌으므로 최신 `remaining`만큼 투입하면 정확하다.
  - 예: 100대 중 60대 실적, retained는 `remaining: 100`, MES 재발행은 `remaining: 40` → 대기가 끝나면 40대만 투입.
  - 한계: 대기 시간 안에 MES가 다시 발행하지 못하면(MES 정지 등) retained 값으로 투입해 초과 투입될 수 있다. 초과된 차도 실적에 들어가고 MES가 초과 수량으로 보여 준다.
  - `SIM_FREE_RUN`의 작업지시 없는 투입도 대기가 끝난 뒤 시작한다.
- 2주차 전까지는 CLI로 발행한다: `python -m simulator.control dispatch 17 AVANTE 100` (대기열 끝에 추가), `python -m simulator.control dispatch --clear`.

### alarm payload
```json
{"ts": "...", "equipment": "ASSY-02", "level": "WARN", "rule": "vibration_warn",
 "message": "진동 경고 (ISO 10816 Zone C)", "value": 7.4}
```

### connection payload
```json
{"client": "simulator", "online": true, "ts": "..."}
```
QoS 1, retain. 연결되면 클라이언트가 `online: true`를 발행하고, 정상 종료할 때 `online: false`를 발행한다.
비정상으로 끊기면 브로커가 미리 등록된 Last Will(`online: false`)을 대신 발행한다.
- LWT는 접속할 때 미리 맡겨 두므로 그 `ts`는 **접속 시각**이다 (끊긴 시각이 아님). 끊긴 시각은 받는 쪽(ingest)이 받은 시각으로 기록한다.
- gateway 도입 후 `sys/connection/simulator`는 simulator가 아니라 gateway가 발행한다 (simulator는 MQTT에 붙지 않는다). 뜻은 "gateway가 simulator OPC UA 서버에 연결돼 있는가"다. 아래 절 참고.

### OPC UA 연결과 gateway (D-20)
gateway 도입 후 simulator는 OPC UA 서버만 열고 MQTT에 붙지 않는다. gateway가 OPC UA 클라이언트이자 MQTT 클라이언트로 둘을 잇는다.
운영자 CLI(`python -m simulator.control`)는 지금처럼 MQTT로 `cmd`·`dispatch`를 발행하고, gateway가 받아 OPC UA로 전달한다.

```
simulator (OPC UA 서버) ◀──OPC UA──▶ gateway ◀──MQTT──▶ Mosquitto ◀──▶ ingest · 운영자 CLI · (mes-api, dashboard)
```

- 라이브러리: `asyncua` (서버·클라이언트 모두). 버전은 `requirements.txt`에서 고정한다 (2.1.0, Python 3.10 이상).
- 엔드포인트: `opc.tcp://simulator:4840/msdf/` (gateway 설정 `OPCUA_URL`). 보안 없음(SecurityPolicy None, 익명 접속).
  compose 내부망 + 호스트 `127.0.0.1:4840`(UaExpert 확인용). PR 확인용 override(`docker-compose.prtest.yml`)는 이 포트도 열지 않는다. 인증서 보안은 확장 트랙(설비연동).
- 네임스페이스 URI `urn:msdf:plant1`. 네임스페이스 번호는 고정하지 않고 연결할 때 URI로 찾는다.

#### 주소 공간
ISA-95 계층을 UNS 토픽과 같은 모양으로 둔다. 라인 전체에 걸친 것(투입 대기열, 실적 버퍼)은 라인 제어기 `LineController`에 둔다.
```
Objects
└─ Plant1
   ├─ LineController                    라인 제어기
   │   ├─ BootId      String            시뮬레이터 기동 ID (unit_id 앞부분과 같다)
   │   ├─ UnitSeq     Int64             마지막으로 생긴 unit 이벤트 순번 (기동마다 0부터)
   │   ├─ ApplyDispatch(Payload: String) → Result: String
   │   └─ FetchUnits(After: Int64) → Units: String
   ├─ Body/Line1/  BODY-01, BODY-02, BODY-03
   ├─ Paint/Line1/ PAINT-01, PAINT-02
   └─ Assy/Line1/  ASSY-01, ASSY-02, ASSY-03
```

설비 객체(예 `ASSY-02`)의 변수와 telemetry 필드:

| 변수 | OPC UA 타입 | telemetry 필드 |
|---|---|---|
| `Ts` | DateTime | `ts` |
| `Seq` | Int64 | `seq` |
| `Process` | String (고정) | `process` |
| `Status` | String | `status` |
| `IdleReason` | String 또는 null | `idle_reason` |
| `WorkOrderId` | Int64 또는 null | `work_order_id` |
| `CycleTimeS` | Double 또는 null | `cycle_time_s` |
| `VibrationMmS` | Double | `vibration_mm_s` |
| `CurrentA` | Double | `current_a` |
| `TemperatureC` | Double | `temperature_c` |
| `GoodTotal` | Int64 | `good_total` |
| `NgTotal` | Int64 | `ng_total` |

설비 객체의 메서드: `InjectFault()`, `Repair()` (`cmd`의 `fault`·`repair`).
- NodeId는 문자열: 설비 객체 `s=ASSY-02`, 변수 `s=ASSY-02.VibrationMmS`, 라인 제어기 `s=LineController.FetchUnits`. BrowseName은 위 이름 그대로, 설비 객체의 Description은 설비명(§1).
- `equipment` 필드는 설비 객체 이름(설비 코드)이다.
- null은 OPC UA의 Null 값(빈 Variant)으로 둔다. gateway는 JSON `null`로 바꾼다.
- 모든 변수는 읽기 전용이다. 서버 상태를 바꾸는 것은 메서드뿐이다.
- 값의 SourceTimestamp는 그 tick의 `Ts`다.
- **한 tick의 값은 한꺼번에 바뀐다**: simulator는 tick마다 8대의 변수를 쓰는 동안 다른 요청(Read·메서드) 처리에 양보하지 않는다(쓰기 사이에 `await`로 실제로 쉬지 않는다).
  그래서 gateway가 한 번의 Read로 읽은 값은 모두 같은 tick의 값이다. 구현 PR에서 테스트로 확인한다.
- 설비 목록: gateway는 연결할 때 `Plant1` 아래를 탐색(browse)해 `Seq` 변수를 가진 객체를 설비로 본다. gateway에는 설비 기준정보를 두지 않는다 (§1의 두 곳에 세 번째 곳을 만들지 않기 위해).
- simulator 안에서 tick 계산과 메서드 처리는 같은 asyncio 루프 한 스레드에서 돈다 (지금의 `Lock`이 필요 없다). `Line` 계산은 지금처럼 순수 계산으로 둔다.

#### gateway 전달 규칙
| MQTT 토픽 | 방향 | OPC UA 쪽 | 방식 |
|---|---|---|---|
| `telemetry` | OPC UA → MQTT | 설비 변수 | 각 설비 `Seq`를 구독(바뀔 때 알림) → 알림이 온 설비의 변수를 Read 한 번으로 읽어 payload를 만든다 |
| `status` | OPC UA → MQTT | `Status`·`IdleReason` | telemetry로 읽은 값에서 설비별 직전 발행값과 (`status`, `idle_reason`)이 다를 때 발행 (지금 simulator와 같은 규칙). `ts`는 그 telemetry의 `ts` |
| `unit` | OPC UA → MQTT | `UnitSeq` 구독 + `FetchUnits` | 아래 "unit 전달" |
| `cmd` | MQTT → OPC UA | `InjectFault()` / `Repair()` | 받은 순서대로 호출 |
| `dispatch` | MQTT → OPC UA | `ApplyDispatch(원문)` | 마지막 것만 기억해 호출 |
| `sys/connection/gateway` | gateway 자신 | - | gateway의 MQTT 연결 (LWT, 기존 connection 규칙) |
| `sys/connection/simulator` | gateway가 대신 | OPC UA 세션 | 세션이 열리면 `online: true`, 끊긴 것을 알거나 gateway가 정상 종료하면 `online: false`. MQTT에 다시 연결될 때마다 지금 세션 상태를 다시 발행한다 |

- telemetry
  - 구독 publishing interval 200 ms, `Seq`의 sampling interval 0(바뀔 때마다).
  - 설비별로 직전에 발행한 `seq`보다 큰 것만 발행한다 (재연결·중복 알림으로 같은 값을 두 번 보내지 않기 위해).
    Read 사이에 tick이 넘어가 알림보다 큰 `Seq`를 읽으면 읽은 값을 발행한다. 그래서 건너뛴 `seq`는 ingest의 seq 누락 경고로 드러난다.
  - `ts`는 `Ts`를 UTC ISO 8601 밀리초 `+00:00` 형식 문자열로 쓴다 (지금 simulator와 같은 형식). 나머지 값은 그대로 옮긴다.
  - QoS 0. MQTT가 끊겨 있는 동안의 telemetry는 버린다 (지금과 같다).
- unit 전달 (simulator가 살아 있는 동안은 잃지 않는다)
  - simulator는 unit 이벤트가 생길 때마다 `UnitSeq`를 1 올리고, 최근 `SIM_UNIT_BUFFER`(기본 1000)건을 메모리에 둔다 (속도 10배에서 약 1.5시간분).
  - `FetchUnits(After)`: 순번이 `After`보다 큰 이벤트를 오래된 순으로 최대 100건, JSON 배열 문자열로 돌려준다. 원소는 unit payload에 `unit_seq`를 더한 것이다.
    gateway는 `unit_seq`를 빼고 unit payload 그대로 발행한다 (QoS 1).
  - gateway는 브로커가 받았다고 확인(QoS 1 PUBACK)한 이벤트까지만 자기 위치 `acked`를 올리고, 빈 배열이 올 때까지 다시 부른다.
    부르는 때: `UnitSeq` 변경 알림, OPC UA 세션이 열린 직후, MQTT가 다시 연결된 직후.
  - `After + 1`이 버퍼의 가장 오래된 순번보다 작으면 그만큼은 버퍼에서 밀려나 잃은 것이다. gateway가 잃은 수를 경고 로그로 남긴다.
  - 중복: gateway가 재시작했거나 PUBACK 전에 끊기면 같은 이벤트를 다시 보낼 수 있다. ingest가 `unit_id` 고유 인덱스로 무시한다 (최소 한 번 전달).
  - simulator 재시작은 `BootId`가 바뀐 것으로 안다. 그러면 `acked`를 0으로 되돌린다. 재시작 전에 보내지 못한 이벤트는 재공과 함께 사라진다 (dispatch의 `remaining`으로 다시 투입).
- cmd: OPC UA가 끊겨 있으면 쌓지 않고 버리고 경고 로그를 남긴다 (늦게 도착한 고장 주입이 나중에 실행되지 않게). 모르는 설비·명령도 로그만 남긴다.
- dispatch: gateway는 마지막으로 받은 payload를 원문 그대로 기억하고 `ApplyDispatch`로 넘긴다. OPC UA 세션이 새로 열릴 때마다 기억한 것을 다시 넘긴다.
  MQTT를 다시 구독했는데 retained dispatch가 오지 않아도(브로커 재시작으로 사라짐) 기억한 것을 지우지 않는다. 대기열을 비우는 것은 `orders`가 빈 dispatch를 받았을 때뿐이다.
  끊긴 동안 여러 번 받으면 마지막 것만 넘긴다 (상태 발행이므로). 해석·기동 대기·"이미 아는 작업지시" 규칙은 simulator가 dispatch 절 그대로 따른다.
  gateway만 다시 붙는 경우는 dispatch 절의 "MQTT만 끊겼다 다시 붙는 경우"와 같다 (simulator 프로세스가 살아 있어 재공이 그대로).
- connection과 MES 재발행 (D-14 기동 대기)
  - MES는 `sys/connection/simulator`의 `online: true`를 받으면 dispatch를 다시 발행한다 (2주차). gateway만 다시 붙어도 발행되지만 dispatch는 상태라 중복에 안전하다.
  - gateway가 비정상 종료하면 `sys/connection/simulator`는 마지막 값으로 남는다. `sys/connection/gateway`가 `online: false`이면 simulator 상태는 "알 수 없음"으로 본다.
- 동시성: gateway는 asyncio로 OPC UA를 다루고 MQTT는 paho(별도 스레드)를 쓴다. paho 콜백은 받은 메시지를 asyncio 큐로 넘기기만 한다.
- 순수 로직과 I/O 분리: 읽은 값 → telemetry·status payload 변환, `seq` 중복 판정, `acked`·`BootId` 처리, simulator의 unit 버퍼(`FetchUnits` 계산)는 순수 함수/클래스로 두고 단위 테스트한다.
  OPC UA 연동은 테스트 안에서 같은 프로세스에 asyncua 서버를 띄워 통합 테스트한다 (Docker 불필요, CI에서 돈다).

#### 장애·재시작
재연결은 1초 간격으로 계속 시도한다 (로컬 서버 1대라 점점 늘리는 방식은 쓰지 않는다).

| 상황 | gateway 동작 | 데이터 |
|---|---|---|
| simulator 재시작 | 세션 끊김 → `simulator` offline → 재연결 → 새 `BootId`이므로 설비별 `seq` 기준·`acked`·직전 status를 지운다 → 기억한 dispatch를 넘기고 `simulator` online → MES가 최신 dispatch를 다시 발행 → 기동 대기 안에 도착 | 재공·보내지 못한 unit은 사라진다. `seq`는 1부터 (ingest가 재시작으로 인식) |
| gateway 재시작 | simulator는 계속 생산한다 | 꺼진 동안 telemetry는 빈다 (ingest seq 누락 경고). status는 다시 켜질 때 모두 다시 발행(retain). unit은 버퍼 안이면 `FetchUnits(0)`으로 되찾는다 (중복은 ingest가 무시). dispatch는 retained로 다시 받아 넘긴다 |
| OPC UA 연결만 끊김 | `simulator` offline → 재연결. `BootId`가 같으면 기준을 유지한다 | telemetry 빈 구간, unit은 되찾는다 |
| MQTT 끊김 (브로커 재시작 포함) | paho가 다시 연결. `acked`는 올리지 않는다. 다시 연결되면 `sys/connection/gateway`·`sys/connection/simulator`(지금 OPC UA 세션 상태)를 다시 발행하고, 직전 status를 지워 다음 telemetry에서 8대 status를 모두 다시 발행한다 | telemetry는 버린다. unit은 재연결 후 다시 가져와 보낸다. 브로커가 재시작했으면(`persistence false`) retained status·connection·dispatch가 사라지는데, status·connection은 위처럼 gateway가 복원하고, dispatch는 `simulator` online을 받은 MES가 다시 발행한다 (Codex 리뷰로 보강, PR #31) |

- 기동 대기 `SIM_DISPATCH_GRACE_S` 기본값을 5초에서 10초로 늘린다: simulator 기동 → gateway 재연결(최대 1초 간격) → 기억한 dispatch 전달 → `online` → MES 재발행 → 전달이 모두 대기 안에 끝나야 한다. 구현 PR의 Docker 확인에서 실제 걸린 시간을 잰다.
- 한계: simulator 버퍼(1000건)를 넘게 gateway가 꺼져 있으면 unit 이벤트를 잃는다 (설비 `good_total`·`ng_total` 차분으로 빠진 수를 안다). gateway가 꺼져 있는 동안 cmd는 전달되지 않는다.

## 3. Rule 알람 (ingest)

| rule | 조건 | level |
|---|---|---|
| vibration_warn | vibration_mm_s > 7.1 | WARN |
| vibration_critical | vibration_mm_s > 11.2 | CRITICAL |
| temperature_warn | temperature_c > 70 | WARN |
| equipment_down | status == DOWN | CRITICAL |

같은 설비·같은 rule은 60초 안에 다시 발생시키지 않는다(cooldown).
PHM(3주차)의 목표는 **이 Rule 알람보다 먼저** 이상을 감지하는 것이다.

### 수집 신뢰성 (ingest)
- **spool**: DB 저장에 실패한 묶음은 `INGEST_SPOOL_DIR`에 JSON Lines 파일 하나(`{UTC시각}-{순번}.jsonl`)로 보관한다.
  매 flush 주기마다 오래된 파일부터 다시 저장하고 성공하면 지운다. spool이 남아 있는 동안 새 묶음도 spool 뒤에 붙인다(순서 유지).
  전체 크기가 `INGEST_SPOOL_MAX_MB`를 넘으면 `.failed` 파일(아래)을 먼저, 그다음 가장 오래된 파일부터 버린다.
  방금 저장한 묶음은 그것 하나만으로 상한을 넘어도 버리지 않는다.
- spool에서 다시 저장한 알람은 DB에만 넣고 MQTT로 발행하지 않는다 (지난 알람을 실시간 알람처럼 보내지 않기 위해).
- 데이터 자체가 잘못돼 다시 넣어도 실패하는 묶음(제약 위반 등)은 `.failed` 파일로 따로 두고 재시도 대상에서 뺀다
  (뒤의 데이터를 막지 않게 하기 위해). 연결 오류만 재시도한다.
- DB가 끊기면 루프마다 한 번만 재연결을 시도하고, 그동안 들어온 데이터는 spool로 보낸다. 기동 시 DB가 꺼져 있어도 기다리지 않고 같은 방식으로 spool에 보관한다.
- 다시 저장하다 중복이 생겨도 고유 인덱스와 `ON CONFLICT DO NOTHING`으로 무시된다.
- 한계 (두 가지)
  - ingest 프로세스가 죽으면 아직 DB에도 spool에도 쓰지 않은 수신 큐 데이터(최대 flush 주기 1초분)는 사라진다.
  - ingest가 꺼져 있는 동안 발행된 메시지는 persistent session이 없어 브로커가 보관하지 않으므로 받지 못한다 (꺼져 있던 시간만큼 빈다. telemetry는 QoS 0).
  - 둘 다 확장 트랙(무손실 수집: QoS 1 + persistent session)에서 보완한다.
- **seq 누락 감지**: 설비별 직전 seq보다 큰 값으로 건너뛰면 누락으로 보고 경고 로그를 남긴다.
  직전보다 작거나 같으면 시뮬레이터 재시작으로 보고 기준을 다시 잡는다. seq가 없는 payload는 검사하지 않는다.

## 4. DB 스키마

`db/init/001_schema.sql` 참고. 요약:
- 기준정보: `process`, `equipment`
- 시계열: `telemetry` (TimescaleDB hypertable, 고유 인덱스 `(equipment_code, ts)`)
  - UNS 전환 때 추가: `idle_reason TEXT` (`STARVED`/`BLOCKED`/`NO_ORDER`/null), `work_order_id BIGINT` (FK 없음: 작업지시 없이 돈 차·MES 밖 ID도 받기 위해)
- 이벤트: `alarm` (고유 인덱스 `(equipment_code, rule, ts)`)
- 실적: `production_unit` (UNS 전환 때 추가) — `unit` 이벤트 1건 = 1행
  - 컬럼: `ts`, `unit_id TEXT` (고유), `work_order_id BIGINT` (FK 없음), `vehicle_model TEXT`, `equipment_code`, `result` (`GOOD`/`NG`)
  - 작업지시별 실적 = `work_order_id`로 묶은 `result`별 개수. 집계·상태 전이 규칙은 2주차 MES 설계에서 정한다.
- MES(2주차): `production_plan`, `work_order`, `defect`, `downtime`
  - `work_order`는 공정별이 아니라 **라인 단위**로 바꾼다 (`process_code` 삭제). 차 1대가 모든 공정을 거치므로 작업지시 1건이 라인 전체를 지난다 (D-14).
- 스키마가 바뀌므로 로컬 DB 볼륨을 한 번 초기화한다 (`docker compose down -v`).

## 5. 모듈 소유

모듈별 진행 상황의 원본은 이 표다 (README·roadmap에는 적지 않는다). 일정·기술 스택·전체 기획은 `docs/roadmap.md` 참고.

| 모듈 | 폴더 | 상태 |
|---|---|---|
| 라인 시뮬레이터 | `simulator/` | 1주차 완료, UNS 토픽·라인 흐름(버퍼·대기 이유·`unit` 이벤트)·작업지시 하달(dispatch·기동 대기·CLI) 구현. OPC UA 서버로 전환(주소 공간·메서드·unit 버퍼, MQTT 직접 연결 제거, 기동 대기 10초) |
| OPC UA 게이트웨이 | `gateway/` | 구현 (§2 "OPC UA 연결과 gateway", D-20): telemetry·status·unit(최소 한 번)·cmd·dispatch 전달, connection 2종, 1초 재연결, `BootId`로 재시작 인식 |
| 수집·Rule 엔진 | `ingest/` | 1주차 완료, spool·seq 누락 감지·LWT, UNS 구독·설비별 알람 토픽·`idle_reason`·`work_order_id` 저장·`unit` → `production_unit` 저장 구현 |
| MES API | `mes-api/` | 2주차 |
| 대시보드 | `dashboard/` | 3주차 |
| PHM | `phm/` | 3주차 |
| SD Brain-lite | `brain/` | 4주차 |
