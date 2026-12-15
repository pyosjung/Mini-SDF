# simulator — 가상 조립 line

> code를 읽지 않고 simulator가 무엇을 하는지 이해하기 위한 설명서다 (사람용).
> 정확한 계약(topic·payload)은 [docs/spec.md](../docs/spec.md)가 기준이다. 이 문서는 **지금 code가 실제로 하는 일**을 적는다.

## 한 줄 요약
차가 설비 8대를 차례로 지나가는 조립 line을 흉내 낸다. 실제 공장의 설비처럼 **OPC UA server**를 열고, 설비마다 1초에 한 번 "지금 내 상태"를 server의 변수에 쓴다. 차 1대가 line을 떠날 때마다 실적 event를 쌓아 둔다.
MQTT에는 직접 붙지 않는다. [gateway](../gateway/README.md)가 OPC UA로 읽어 MQTT로 내보내고, MQTT로 온 명령(고장·수리)과 투입 순서(dispatch)를 OPC UA method로 넘겨 준다.

```
simulator (OPC UA server) ◀──OPC UA──▶ gateway ◀──MQTT──▶ broker ◀──▶ ingest · 운영자 CLI
```

## line 구성 (`config.py`)

| 설비 | 공정 | 이름 | 1대 만드는 시간 | 평소 진동 | 평소 전류 | 평소 불량률 |
|---|---|---|---|---|---|---|
| BODY-01 | 차체 | 차체 용접 robot #1 | 50초 | 2.2 mm/s | 14 A | 1.0% |
| BODY-02 | 차체 | 차체 용접 robot #2 | 50초 | 2.3 | 14 | 1.0% |
| BODY-03 | 차체 | sealer 도포 robot | 45초 | 1.8 | 9 | 1.5% |
| PAINT-01 | 도장 | 도장 robot #1 | 55초 | 1.6 | 8 | 2.0% |
| PAINT-02 | 도장 | 도장 robot #2 | 55초 | 1.7 | 8 | 2.0% |
| ASSY-01 | 의장 | 체결 공구 station | 48초 | 1.5 | 6 | 0.8% |
| ASSY-02 | 의장 | 도어 장착 robot | 52초 | 2.5 | 12 | 1.2% |
| ASSY-03 | 의장 | 액 주입기 | 40초 | 1.4 | 5 | 1.0% |

이 표는 DB의 `equipment` 기준정보([db/init/001_schema.sql](../db/init/001_schema.sql))와 같아야 한다.

## line 흐름 (`line.py`)
차 1대가 위 표의 순서대로 8대를 **모두** 거친다. 설비 사이에는 차를 잠시 세워 두는 자리(buffer)가 있다.

```
투입 → BODY-01 →[1]→ BODY-02 →[1]→ BODY-03 →[5]→ PAINT-01 →[1]→ PAINT-02 →[5]→ ASSY-01 →[1]→ ASSY-02 →[1]→ ASSY-03 → 완성
```
- `[n]`은 buffer에 세울 수 있는 차 수. 같은 공정 안은 1대, 공정이 바뀌는 곳은 5대.
- 설비는 앞 buffer에서 차 1대를 꺼내 작업하고, 끝나면 뒤 buffer에 넣는다. 첫 설비(BODY-01)는 MES가 보낸 투입 순서의 다음 차를 투입한다.
- 가장 느린 도장(55초)이 line 속도를 정한다. 4시간(가상) 돌리면 약 260대가 나온다.

### 설비 상태
| 상태 | 대기 이유 | 뜻 |
|---|---|---|
| RUN | — | 차를 작업 중 |
| IDLE | `STARVED` | 앞 buffer가 비어 작업할 차가 없음 (앞이 느리거나 멈춤) |
| IDLE | `BLOCKED` | 작업을 끝냈는데 뒤 buffer가 가득 차 차를 들고 기다림 (뒤가 느리거나 멈춤) |
| IDLE | `NO_ORDER` | 첫 설비가 투입할 차가 없음 (목록이 비었거나 이번 기동용 목록이 아직 안 옴) |
| DOWN | — | 고장 정지. 작업 중이던 차를 붙든 채 멈춘다 |

- 대기는 흐름에서만 생긴다. 예전의 무작위 대기(자재 결품 흉내)는 없앴다.
- 한 설비가 DOWN이 되면 앞 설비들은 차례로 `BLOCKED`, 뒤 설비들은 `STARVED`가 된다. `repair` 후에는 붙들고 있던 차의 남은 작업부터 이어서 한다.

### 불량
각 설비가 작업을 끝낼 때 불량률로 판정한다. 불량인 차는 **그 설비에서 line 밖으로 빠지고** 뒤로 가지 않는다.

### 차 ID
MES가 정한다: `U` + 투입 순서 번호 9자리 (예 `U000000153`). simulator는 받은 ID를 그대로 쓴다.
작업지시 없이 돈 차(`SIM_FREE_RUN`)만 simulator가 `{기동 ID}-{투입 순번}`(예 `20261208090000-153`)으로 만든다. 기동 ID는 cold start한 시각이고 warm 재시작에서는 그대로이며 순번도 이어 가므로 겹치지 않는다.
평소 재시작(warm)에서는 line 안의 차가 그대로 남아 끝까지 간다. 상태 file이 없어 cold start하면 line 안에 있던 차는 사라지고 (그 차들은 실적 event가 오지 않는다), MES가 새 기동을 보고 그 차들을 같은 ID로 다시 투입 순서에 넣는다. 아래 "재시작과 상태 보존".

## 투입 순서 (`orders.py`)
MES가 **다음에 투입할 차 목록**(앞에서 최대 20대)을 `dispatch` message로 보낸다. broker가 마지막 값을 기억한다(retain).
목록의 순서가 투입 순서다. 첫 설비(BODY-01)가 비면 목록에서 차 1대를 꺼내 투입하고 **launch**(투입 보고)를 낸다.

| 상황 | simulator가 하는 일 |
|---|---|
| 목록의 `boot_id`가 이번 기동과 같음 | 목록에서 **이번 기동에 아직 투입하지 않은** 첫 차를 투입 |
| 목록의 `boot_id`가 다름 (옛 retained, null) | 받기만 하고 투입하지 않는다 (`NO_ORDER`). MES가 이번 기동용 목록을 보낼 때까지 기다린다 |
| 이미 투입한 차가 목록에 또 있음 | 건너뛴다. MES가 launch를 아직 처리하지 못한 옛 목록을 다시 받아도 같은 차를 두 번 넣지 않는다 |
| 목록에 없는 차 | 투입하지 않는다. 차가 목록에서 빠지는 이유는 세 가지다: ① 이미 투입돼 MES가 투입 대기에서 뺐다 (가장 흔함) ② 작업지시가 취소됐다 ③ 재시작으로 되돌린 차가 목록 앞에 들어가 뒤쪽 차가 20대 밖으로 밀렸다 (앞의 차가 투입되면 다시 들어온다). simulator는 이유를 구분하지 않는다. 이미 line 안의 차는 끝까지 간다 |
| 같은 내용을 또 받음 | 결과가 같다 |
| 투입할 차가 없음 | `SIM_FREE_RUN=true`(기본)면 작업지시 없는 차(`work_order_id: null`, launch 없음)를 계속 투입, `false`면 `NO_ORDER`로 멈춤 |

**왜 `boot_id`를 맞추나 (기동 handshake)**: simulator가 cold start하면 "이번 기동에 투입한 차" 기억이 사라진다 (warm 재시작은 기억도 복원하고 `boot_id`도 같다). 이때 옛 목록으로 투입하면,
MES가 아직 처리하지 못한 사이에 이미 완성된 차를 다시 만들 수 있다. MES는 옛 기동의 event를 모두 처리하고 새 `boot_id`를 받은 뒤 그 `boot_id`로 목록을 보내므로,
그 목록에는 투입 안 된 차와 재시작으로 사라진 차만 있다. mes-api가 꺼져 있으면 새 기동은 투입하지 않고 기다린다.
(예전의 기동 대기 10초 `SIM_DISPATCH_GRACE_S`는 이 handshake로 바뀌어 없어졌다.)

- 이번 기동에 투입한 차 ID는 **최근 1000개**만 기억한다. warm 재시작으로 기동이 몇 날이고 이어지면 모두 기억할 때 상태 file이 계속 커지기 때문이다 (속도 10배에서 하루 약 1.7만 개).
  1000개면 충분하다: 목록은 앞 20대(`MES_SEQUENCE_WINDOW`)뿐이라 MES가 아직 반영하지 않은 투입은 20대 안팎이다. `MES_SEQUENCE_WINDOW`를 수백 대로 올리면 `orders.py`의 `LAUNCH_MEMORY`도 올린다.
- 잘못된 dispatch(`units`가 없음, `unit_id`가 비었거나 겹침, `work_order_id`가 정수가 아님 등)는 통째로 무시하고 log를 남긴다. 절반만 적용하면 나머지 차가 취소된 것처럼 보이기 때문이다.
- 2주차 전의 작업지시별 `remaining` 형식(`orders`)은 더 받지 않는다.

## 시간: 실제 1초 = 가상 10초
- 1초(`SIM_TICK_S`)마다 한 번씩 line 전체를 가상 10초(`SIM_SPEED`)만큼 진행시킨다.
- 그래서 50초짜리 작업은 실제로 약 5초마다 1대씩 끝난다. 작업이 한 번에 끝나고 남은 시간은 다음 차 작업에 이어 쓴다.
- 난수 씨앗(`SIM_SEED`, 기본 42)이 같으면 매번 같은 흐름이 나온다.

## 매 순간 계산하는 값
- **생산 수량**: `good_total`은 양품으로 다음에 넘긴 수, `ng_total`은 불량으로 판정한 수. simulator를 켠 뒤부터의 누적이다.
- **cycle time**(`cycle_time_s`): 마지막으로 1대 만드는 데 걸린 **작업 시간** (기다린 시간·고장 시간은 빼고, 약간의 흔들림 포함).
- **작업지시**(`work_order_id`): 지금 설비에 있는 차의 작업지시. 차가 없거나 작업지시 없는 차면 비어 있다.
- **진동**(`vibration_mm_s`): 평소 값 근처에서 조금씩 흔들린다. IDLE이면 평소의 40%, DOWN이면 거의 0.
- **전류**(`current_a`): 평소 값 근처. IDLE이면 30%, DOWN이면 거의 0.
- **온도**(`temperature_c`): 주변 35℃, 일하면 38℃ 쪽으로 천천히 따라간다 (가상 2분 정도 늦게 따라감).

## 고장을 넣으면 (`fault`)
설비 안에 "열화도"라는 숫자가 있다. 0은 건강, 1은 고장이다. 고장을 넣으면 가상 30분(실제 3분)에 걸쳐 0 → 1로 올라간다.

| 열화도가 오르면 | 변화 |
|---|---|
| 진동 | 처음엔 조금, 끝으로 갈수록 가파르게 올라 정지 직전 13 mm/s. bearing이 닳는 모양을 흉내 낸 것 |
| 온도 | 끝으로 갈수록 크게 올라 최대 83℃ 근처 |
| 전류 | 최대 35% 증가 |
| 작업 속도 | 최대 30% 느려짐 (cycle time 증가) |
| 불량률 | 최대 6배 |
| 열화도 1 도달 | 상태가 DOWN이 되고 차를 붙든 채 멈춘다 |

ASSY-02를 예로 들면 (실제 시간 기준, 대략):

```
0분      고장 넣음. 겉으로는 거의 변화 없음
약 2분   진동 7.1 넘음  → ingest가 WARN alarm
약 2.7분 진동 11.2 넘음 → CRITICAL alarm
         온도 70℃ 넘음 → WARN alarm (거의 같은 때)
3분      DOWN          → CRITICAL alarm '설비 정지'. 앞은 BLOCKED, 뒤는 STARVED로 번진다
```
어느 설비든 멈추기 전에 진동 alarm 두 단계를 반드시 거치도록 만들었다. 예지보전(PHM)이 "멈추기 전에 알아채는지" 보여 주기 위해서다.

`repair` 명령을 받으면 열화도 0, 상태 RUN으로 바로 돌아간다.

## 주고받는 것 (OPC UA server)
주소 `opc.tcp://simulator:4840/msdf/` (보안 없음, 익명). 이 PC에서는 `opc.tcp://localhost:4840/msdf/`로 UaExpert 같은 OPC UA 도구로 직접 열어 볼 수 있다.

```
Objects
└─ Plant1
   ├─ LineController            line 전체: 기동 ID, 투입·실적 event, 투입 순서
   ├─ Body/Line1/  BODY-01, BODY-02, BODY-03
   ├─ Paint/Line1/ PAINT-01, PAINT-02
   └─ Assy/Line1/  ASSY-01, ASSY-02, ASSY-03
```

**설비 1대의 변수** (모두 읽기 전용, 1초마다 바뀜): `Ts`(시각), `Seq`(일련번호), `Process`, `Status`, `IdleReason`, `WorkOrderId`, `CycleTimeS`, `VibrationMmS`, `CurrentA`, `TemperatureC`, `GoodTotal`, `NgTotal`. 위 "매 순간 계산하는 값"과 같다.
- 값이 없으면(대기 이유가 없을 때, 차가 없을 때 등) 빈 값(Null)이다.
- 한 번에 8대의 값을 모두 쓰고 그 사이에 다른 요청을 받지 않는다. 그래서 한 번 읽은 값들은 항상 같은 순간의 값이다.
- `Seq`는 설비마다 1, 2, 3… 하나씩 커진다. cold start하면 켜지자마자(첫 계산 전)는 0이고 1부터 시작한다. warm 재시작은 켜지자마자 저장된 `Seq`·`GoodTotal`·`NgTotal`·`UnitSeq`를 보여 주고 거기서 이어 간다.

**설비 1대의 method**: `InjectFault()`(고장 넣기), `Repair()`(고치기).

**LineController**
| 이름 | 종류 | 하는 일 |
|---|---|---|
| `BootId` | 변수 | cold start한 시각 `YYYYMMDDHHMMSS` (warm 재시작에서는 그대로). 바뀌면 "simulator가 빈 line으로 다시 켜졌다"는 뜻. MES가 dispatch에 같은 값을 넣어야 투입한다 |
| `UnitSeq` | 변수 | 투입·실적 event가 생길 때마다 1씩 커지는 번호 (cold start 때 0부터, warm 재시작은 이어 간다) |
| `ApplyDispatch(Payload)` | method | 투입 순서 message(dispatch) 원문을 받아 위 투입 순서 규칙대로 적용. 결과를 글로 돌려준다 |
| `FetchUnits(After)` | method | 번호가 `After`보다 큰 event를 오래된 순으로 최대 100건 돌려준다 (JSON). 각 event의 `kind`가 `launch`(투입)인지 `unit`(실적)인지 알려 준다 |

- 투입과 실적이 한 번호 체계를 쓰므로 한 차의 launch가 항상 실적보다 먼저 나간다.
- event는 최근 `SIM_UNIT_BUFFER`(기본 1000)건만 기억한다 (속도 10배에서 투입·실적을 합쳐 약 45분분). gateway가 오래 꺼져 있어 그보다 많이 쌓이면 오래된 것부터 잃는다.

MQTT topic(`telemetry`, `status`, `unit`, `launch`, `cmd`, `dispatch`, `sys/connection/simulator`)으로 바꾸는 일은 gateway가 한다 ([gateway/README.md](../gateway/README.md)).

## 재시작과 상태 보존 (`state.py`)
실제 PLC처럼 꺼졌다 켜져도 멈추기 직전 상태에서 이어 간다 (**warm 재시작**). 그러려고 line 상태를 JSON file 1개(`SIM_STATE_FILE`, compose에서는 volume `simulator-state`의 `/var/lib/simulator/state.json`)에 저장한다.

| | warm 재시작 | cold start |
|---|---|---|
| 언제 | 상태 file이 있고 읽을 수 있을 때. `docker compose restart simulator`, container 재생성, 갑자기 죽은(SIGKILL) 뒤 모두 | 상태 file이 없을 때 (처음, `docker compose down -v`, 아래 지우기 명령), 읽을 수 없는 file일 때 |
| 기동 ID(`boot_id`) | 그대로 | 새로 (그 시각) |
| line | 설비 안의 차와 남은 작업, buffer의 차, 열화·고장, counter, 설비 `seq`, `UnitSeq`, 투입 기억, 받은 dispatch 목록, 난수 상태까지 그대로 | 빈 line, 순번 모두 0부터 |
| gateway·MES | 기동 ID가 같으니 연결만 끊겼던 것으로 보고 이어 간다 | MES가 line 안에 있던 차를 투입 순서에 되돌려 다시 투입한다 |

**언제 저장하나**: 1초 tick마다 "계산 → 그 tick의 투입·실적 event를 unit buffer에 넣기 → **file 저장** → OPC UA 변수 쓰기" 순서다. 고장·수리 명령과 dispatch도 적용한 뒤 결과를 돌려주기 전에 저장한다.
이 순서라서 gateway(그리고 그 뒤의 MES·ingest)가 본 것은 언제나 file에 이미 있다. 저장이 뒤처지면, 예를 들어 저장 뒤에 투입한 차가 복원한 line에 없는데 MES는 그 차를 line 안에 있다고 보고 끝나기를 영원히 기다리게 된다.

**깨지지 않게 쓰기**: `state.json.tmp`에 다 쓰고 disk에 내려보낸(`fsync`) 뒤 이름을 `state.json`으로 바꾼다. 쓰는 도중에 죽어도 `state.json`은 직전 것 그대로다.

**꺼져 있던 시간**: line은 멈춰 있던 것으로 본다. 켜진 뒤 첫 tick도 평소처럼 가상 10초만 진행한다. 고장(`DOWN`)이던 설비는 켜진 뒤에도 `DOWN`이고, MES 비가동 구간도 이어진다.

**문제가 생기면**
- 저장 실패 (disk 가득, 권한): error log를 한 번 남기고 상태 file을 **지운다**. 오래된 file로 warm 재시작하면 위처럼 MES와 어긋나지만, cold start는 MES가 맞춰 주기 때문이다. 생산은 계속하고 다음 tick에 다시 저장한다. 성공하면 "state save works again" log가 남는다. 지우기도 실패하면 error log만 남기고 계속한다.
- 읽기 실패 (깨진 JSON, 값이 없거나 형식이 틀림, file 형식 version·설비 순서·buffer 크기·`SIM_SPEED`가 지금과 다름): 경고 log를 남기고 cold start한다. file은 원인을 볼 수 있게 `state.json.broken`으로 남긴다 (직전 `.broken`은 덮어쓴다). `SIM_SPEED`가 바뀌면 cold start하는 이유는 배속이 바뀐 구간을 기동 단위로 나눠 OEE를 계산하기 위해서다.
- 종료 직전 tick: OPC UA 변수는 마지막 값만 들고 있어, gateway가 읽기 전에 꺼지면 그 tick의 telemetry는 나가지 못한다. warm 재시작은 `seq`를 이어 가므로 ingest가 누락 경고를 남긴다. 그래서 정상 종료(SIGTERM) 때는 마지막 tick 뒤 1초 기다렸다가 server를 닫는다. 갑자기 죽은 경우(SIGKILL)는 설비마다 `seq` 1~2개가 빌 수 있다 (투입·실적 event는 unit buffer에 저장돼 잃지 않는다).

**일부러 cold start하기** (실행 중에 지우면 다음 tick에 다시 저장되므로 먼저 멈춘다):
```bash
docker compose stop simulator
docker compose run --rm --no-deps simulator python -m simulator.state discard
docker compose start simulator
```

**크기와 시간**: file은 평소 약 60 KB, unit buffer 1000건이 가득 차면 약 230 KB다. container 안에서 230 KB를 300번 저장해 재 보니 평균 13 ms, 최대 21 ms였다 (1초 tick 안에서 충분).
켜질 때 log 첫 줄이 `warm restart (boot …): N units on the line …` 또는 `cold start (boot …)`라서 어느 쪽인지 바로 알 수 있다. 저장 시간은 600번 저장마다 log에 평균·최대가 남는다.

## 명령 보내기
```bash
docker compose exec simulator python -m simulator.control fault ASSY-02           # 고장 넣기
docker compose exec simulator python -m simulator.control repair ASSY-02          # 고치기
```
CLI는 MQTT로 `cmd`를 보낸다. gateway가 받아 OPC UA method로 넘긴다 (gateway가 꺼져 있으면 명령은 전달되지 않는다).
투입 순서(dispatch)는 mes-api만 보낸다 (예전 `control dispatch`는 없앴다. CLI 작업지시 번호와 MES 번호가 섞이지 않게).

## 설정 (환경변수)
| 이름 | 기본값 | 뜻 |
|---|---|---|
| `SIM_OPCUA_ENDPOINT` | opc.tcp://0.0.0.0:4840/msdf/ | OPC UA server 주소 |
| `MQTT_HOST` / `MQTT_PORT` | localhost / 1883 | broker 주소 (명령 CLI만 쓴다) |
| `SIM_TICK_S` | 1.0 | 몇 초마다 방송할지 (실제 시간) |
| `SIM_SPEED` | 10 | 실제 1초에 가상 몇 초를 진행할지 |
| `SIM_SEED` | 42 | 난수 씨앗 |
| `SIM_FREE_RUN` | true | 투입할 차가 없을 때 작업지시 없는 차를 계속 투입할지 (mes-api가 compose에 들어오면 false) |
| `SIM_UNIT_BUFFER` | 1000 | gateway가 가져가도록 기억해 두는 투입·실적 event 수 |
| `SIM_STATE_FILE` | (빈 값) | warm 재시작용 상태 file 경로. 비우면 저장하지 않고 항상 cold start (단위 test·compose 밖 실행). compose는 `/var/lib/simulator/state.json` |

## file 지도
| file | 하는 일 | 직접 읽는다면 |
|---|---|---|
| `simulator/config.py` | 위의 설비 표, buffer 크기, 설정값 | 가장 쉬움 |
| `simulator/topics.py` | UNS topic 이름 만들기 | 짧음 |
| `simulator/orders.py` | 투입 순서와 dispatch 규칙 (기동 handshake, 투입한 차 기억). 통신을 모른다 | 위의 투입 순서 표와 같이 보기 |
| `simulator/line.py` | line 흐름 (buffer·투입·차 이동·대기 이유·투입/실적 event). 통신을 모른다 | 이 module의 핵심. `step()`부터 |
| `simulator/equipment.py` | 설비 1대의 계산 (열화·작업·sensor값). 통신을 모른다 | 중간 |
| `simulator/units.py` | 투입·실적 event 번호 매기기와 최근 N건 보관 (`FetchUnits`의 계산). 통신을 모른다 | 짧음 |
| `simulator/commands.py` | 명령(fault/repair)과 dispatch를 line에 적용 | 짧음 |
| `simulator/state.py` | 상태 ↔ JSON 바꾸기와 읽기 검사(순수 함수), file 저장·읽기·지우기, 지우기 명령 | 위의 재시작 절과 같이 보기 |
| `simulator/server.py` | OPC UA 주소 공간 만들기, 1초 계산 결과를 변수에 쓰기(쓰기 전에 저장), method 연결(결과 전에 저장) | 통신 부분 |
| `simulator/main.py` | 켤 때 warm/cold 결정, 1초마다 계산 → 저장 → server에 쓰기, 종료 전 1초 대기 | 짧음 |
| `simulator/control.py` | 고장·수리 명령을 MQTT로 보내는 작은 program | 짧음 |
| `tests/` | `test_line.py`(흐름), `test_orders.py`(투입 순서·기동 handshake), `test_equipment.py`(sensor·고장), `test_topics.py`(topic), `test_units.py`(실적 보관), `test_server.py`(OPC UA 주소 공간·method·한 번에 쓰기·쓰기 전 저장), `test_restart_state.py`(복원한 line이 꺼지지 않은 line과 똑같이 움직이는지, 깨진 file, 저장 실패) | 무엇을 보장하는지 목록으로 보기 좋음 |

계산(`line.py`, `orders.py`, `equipment.py`, `units.py`, `state.py`의 변환)과 통신·file(`server.py`, `state.py`의 저장)을 나눠 둔 이유: 계산은 통신 없이도 test할 수 있어야 하기 때문이다 (AGENTS.md 규칙).

참고: 사용한 library(asyncua)는 값이 있던 변수에 빈 값(Null)을 쓰는 것을 막는다. 빈 값은 계약의 일부이고 바깥에서는 변수를 쓸 수 없으므로, 이 server에서는 그 검사를 끈다 (`server.py`).
