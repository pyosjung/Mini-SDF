# Mini-SDF 명세 (Single Source of Truth)

이 문서는 모든 module과 AI agent(Claude Code, Codex)가 따르는 공통 계약이다.
여기에 없는 topic·field·table을 새로 만들 때는 **먼저 이 문서를 수정**하고 code를 바꾼다.

## 1. domain

가상 자동차 공장의 3개 공정, 8개 설비.

| 공정 code | 공정명 | 설비 code | 설비명 | 기준 cycle(초) |
|---|---|---|---|---|
| BODY | 차체 | BODY-01 | 차체 용접 robot #1 | 50 |
| BODY | 차체 | BODY-02 | 차체 용접 robot #2 | 50 |
| BODY | 차체 | BODY-03 | sealer 도포 robot | 45 |
| PAINT | 도장 | PAINT-01 | 도장 robot #1 | 55 |
| PAINT | 도장 | PAINT-02 | 도장 robot #2 | 55 |
| ASSY | 의장 | ASSY-01 | 체결 공구 station | 48 |
| ASSY | 의장 | ASSY-02 | 도어 장착 robot | 52 |
| ASSY | 의장 | ASSY-03 | 액 주입기 | 40 |

설비 기준정보는 두 곳에 있다: `simulator/simulator/config.py`(simulation parameter)와
`db/init/001_schema.sql`(MES 기준정보 seed). **둘을 같이 수정해야 한다.**

설비 상태: `RUN`(가동) / `IDLE`(대기) / `DOWN`(고장 정지)

### line 흐름 (D-13)
차 1대(unit)가 위 표의 순서대로 8개 설비를 **모두 차례로** 거친다 (각 설비는 서로 다른 작업을 한다).

```
투입 → BODY-01 → [1] → BODY-02 → [1] → BODY-03 → [5] → PAINT-01 → [1] → PAINT-02 → [5] → ASSY-01 → [1] → ASSY-02 → [1] → ASSY-03 → 완성
                                                  ↑ 공정 사이 buffer                     ↑
```
- `[n]`: 설비 사이 buffer 용량(대). 같은 공정 안은 1, 공정 사이는 5 (`simulator/simulator/config.py`).
- 설비는 앞 buffer에서 1대를 꺼내 cycle time 동안 작업하고, 끝나면 뒤 buffer에 넣는다. 첫 설비(BODY-01)는 MES가 하달한 투입 순서(§2 dispatch)의 다음 차를 투입한다.
- 대기(`IDLE`)의 이유 `idle_reason`
  - `STARVED`: 앞 buffer가 비어 작업할 차가 없음
  - `BLOCKED`: 작업을 끝냈는데 뒤 buffer가 가득 차 내보내지 못함 (차를 들고 기다림)
  - `NO_ORDER`: 첫 설비가 투입할 작업지시가 없음
- 고장(`DOWN`): 작업 중인 차를 붙든 채 멈춘다. 그 결과 앞 설비는 `BLOCKED`, 뒤 설비는 `STARVED`로 이어진다. `repair` 후 남은 작업을 이어서 한다.
- 불량: 각 설비가 작업을 끝낼 때 불량률(열화되면 증가)로 판정한다. 불량인 차는 그 설비에서 line 밖으로 빠지고 뒤로 가지 않는다.
- 차 ID `unit_id`: MES가 정한다 (`U` + 투입 순서 번호 9자리, 예 `U000000153`, D-21). 작업지시 없이 돈 차(아래 `SIM_FREE_RUN`)만 simulator가 `{boot_id}-{n}`으로 만든다 (`boot_id`는 cold start한 시각 `YYYYMMDDHHMMSS`이고 warm 재시작에서는 그대로다, `n`은 투입 순번. 아래 "simulator 재시작과 상태 보존").
- 작업지시가 없을 때: `SIM_FREE_RUN=true`(기본값)이면 `work_order_id: null`인 차를 계속 투입한다 (MES 없이 simulator·PHM data를 만들기 위해).
  `false`이면 `NO_ORDER`로 멈춘다. MES 연동(2주차) 후 compose에서 `false`로 바꾼다.
- simulator 재시작: 평소에는 상태를 이어 가는 warm 재시작이다. 상태 file이 없을 때만 cold start하며, 그때 line 안의 차(재공)는 사라지고 끝나지 않은 차는 실적 event가 오지 않는다. MES가 새 `boot_id`를 보고 그 차들을 투입 순서에 되돌려 같은 `unit_id`로 다시 투입한다 (아래 절, §6 투입 순서).
- 기존의 무작위 `IDLE`(자재 결품 흉내)은 없앤다. 대기는 흐름에서만 생긴다.
- 흐름 계산(buffer·투입·차 이동)은 `Line` class의 순수 계산으로 두고 MQTT·OPC UA와 분리해 단위 test한다.

### simulator 재시작과 상태 보존 (D-26, D-30)
실제 PLC는 보존 memory(retentive memory)로 전원이 꺼졌다 켜져도 차 추적과 counter를 이어 가고, 차도 물리적으로 line에 남아 있다.
simulator도 평소 재시작은 멈추기 직전 상태에서 이어 가는 **warm 재시작**으로 하고, 기억을 일부러 지운 경우만 빈 line에서 시작하는 **cold start**로 한다.

| | warm 재시작 | cold start |
|---|---|---|
| 언제 | 상태 file이 있고 읽을 수 있을 때. `docker compose restart simulator`, container 재생성, 갑자기 죽은(SIGKILL·crash) 뒤 다시 뜰 때 모두 | 상태 file이 없을 때(처음 기동, `docker compose down -v`, 아래 지우기 명령), 또는 file을 쓸 수 없을 때(아래 "읽기 실패") |
| `boot_id` | file에 저장된 값 그대로 | 새로 만든다 (그 시각) |
| line | 설비 안의 차와 남은 작업, buffer의 차, 열화·고장, counter, 설비 `seq`, `UnitSeq`를 그대로 이어 간다 | 빈 line, 모든 순번 0부터 |
| gateway·MES | `BootId`가 같으므로 연결만 끊겼던 것으로 보고 이어 간다 (§2 장애 표, §6 장애 표). 코드 변경 없음 | 재시작으로 보고 MES가 재공을 되돌린다 (§6) |

- **저장하는 것** (JSON file 1개, 경로 `SIM_STATE_FILE`)
  - file 형식 version, `boot_id`, 설비 구성(설비 code 순서와 buffer 용량), `SIM_SPEED`
  - 설비별: 상태와 대기 이유, 열화 정도와 고장 진행 여부, 온도, `good_total`·`ng_total`, 마지막 cycle time, telemetry `seq`, 작업 중인 차와 진행률, 그 차에 지금까지 들인 작업 시간(열화로 cycle이 늘어난 시간 포함. 차를 끝낼 때 cycle time을 이 값으로 계산하므로 진행률만으로는 되살릴 수 없다, Codex review PR #58), 작업을 끝냈는지와 불량 판정, 난수 생성기 상태
    (난수 상태까지 저장하는 이유: 복원한 line이 꺼지지 않은 line과 똑같이 움직이는지를 단위 test로 확인할 수 있고, 재시작마다 같은 불량 순서가 되풀이되지 않는다)
  - buffer별 차 목록(순서 그대로), free-run 투입 순번 `n`
  - 투입 순서: 마지막으로 받은 이 기동의 dispatch 목록, 최근 투입한 `unit_id` (아래 "투입 기억")
  - unit buffer: `UnitSeq`와 buffer 안의 launch·unit event 전부
  - 저장하지 않는 것: OPC UA 연결과 구독(gateway가 다시 연결한다), `SIM_SPEED` 외의 설정(`SIM_FREE_RUN` 등은 다시 켤 때의 환경변수를 쓴다)
- **언제 저장하는가 (사람 결정, 2026-12-15)**: tick마다, **그 tick의 값을 OPC UA 변수에 쓰기 전에** 저장한다. method(`ApplyDispatch`, `InjectFault`, `Repair`)가 상태를 바꾸면 결과를 돌려주기 전에 저장한다.
  - 이유: 이 순서를 지키면 바깥(gateway를 거쳐 MES·ingest)이 본 것은 언제나 file에 이미 있는 상태다. 복원한 상태가 바깥이 본 것보다 뒤처지면 세 가지가 깨진다.
    (1) 저장 뒤에 투입한 차가 복원한 line에는 없는데, MES는 그 차를 `LAUNCHED`로 두고 `boot_id`가 같아 되돌리지 않으므로 그 차가 영원히 끝나지 않는다.
    (2) `UnitSeq`가 gateway의 `acked`보다 작아져, gateway가 그 순번을 넘는 event만 가져가므로 새 event를 건너뛴다.
    (3) 설비 `seq`가 되돌아가, gateway가 직전에 발행한 `seq`를 넘을 때까지 telemetry를 발행하지 않는다.
  - 저장한 뒤 OPC UA에 쓰기 전에 죽으면, 복원한 상태에 바깥이 아직 보지 못한 tick이 하나 들어 있다. 그 tick의 launch·unit event는 unit buffer에 있으므로 gateway가 가져간다 (잃지 않는다). 그 tick의 telemetry 1건만 나가지 않는다 (설비마다 `seq` 1개가 비어 ingest가 누락 경고를 남긴다).
  - 바깥이 아직 읽지 못한 마지막 tick: OPC UA 변수는 마지막 값만 들고 있고 gateway는 구독으로 200 ms마다 가져간다. 그래서 gateway가 읽기 전에 simulator가 끝나면 그 tick의 telemetry는 나가지 못한다. 예전(항상 cold start)에는 `seq`가 1로 돌아가 보이지 않았지만, warm 재시작은 `seq`를 이어 가므로 ingest가 누락 경고를 남긴다 (구현 PR의 Docker 확인에서 발견).
    정상 종료(`docker compose restart`·`stop`, SIGTERM)는 마지막 tick을 쓴 뒤 1초 기다렸다가 OPC UA server를 닫아 gateway가 읽게 한다. 그동안 tick은 돌지 않으므로 file이 마지막 상태 그대로다. 갑자기 죽은 경우(SIGKILL·crash)는 막을 수 없어 설비마다 `seq` 1~2개가 빌 수 있다 (launch·unit event는 unit buffer에 있어 잃지 않는다).
  - 저장은 asyncio loop 안에서 `await` 없이 한다. 그래서 tick 계산·저장·OPC UA 쓰기 사이에 method 호출이 끼어들지 않는다 (§2 "한 tick의 값은 한꺼번에 바뀐다"와 같은 이유).
- **깨지지 않게 쓰기**: 임시 file(`<경로>.tmp`)에 쓰고 `fsync`한 뒤 이름을 바꾼다(`os.replace`, 같은 folder 안이라 한 번에 바뀐다). Linux에서는 folder도 `fsync`해 이름 바꾸기까지 disk에 남긴다. 쓰는 도중에 죽어도 file은 직전 상태 그대로다.
- **꺼져 있던 시간**: line은 꺼져 있는 동안 멈춰 있던 것으로 본다 (전원이 꺼진 line과 같다). 다시 켜진 뒤 첫 tick은 평소 tick 길이만큼만 진행한다.
  고장(`DOWN`)이던 설비는 켜진 뒤에도 `DOWN`이고, MES의 비가동 구간도 닫히지 않고 이어진다 (꺼진 시간도 비가동에 들어간다). telemetry `ts`는 꺼진 시간만큼 건너뛴다.
- **저장 실패** (disk 가득, 권한 등): error log를 남기고 상태 file을 지운다. 그러면 다음 재시작은 cold start가 되어 MES가 재공을 맞춘다 (오래된 file로 warm 재시작하는 것보다 안전하다). 생산은 계속하고, 다음 tick에 다시 저장해 성공하면 warm 재시작이 다시 가능해진다.
  지우기도 실패하면 error log를 남기고 생산을 계속한다. process를 끝내면 다시 뜰 때 그 오래된 file로 warm 재시작하게 되어 더 나쁘다 (한계: 이 상태에서 재시작하면 위 세 문제가 생길 수 있다).
- **읽기 실패**: file이 깨졌거나(JSON 오류, 필수 값 없음), 형식 version·설비 구성·`SIM_SPEED`가 지금과 다르면 경고 log를 남기고 cold start한다. 원인을 볼 수 있게 file을 `<경로>.broken`으로 이름을 바꿔 남긴다 (직전 `.broken`은 덮어쓴다).
  `SIM_SPEED`가 다르면 cold start하는 이유: 배속이 바뀐 구간을 기동 단위로 나눠 OEE를 계산할 수 있게 한다 (§6 OEE).
- **일부러 cold start하기**: simulator를 멈춘 뒤 file을 지운다. 실행 중에 지우면 다음 tick에 다시 저장되므로 먼저 멈춘다.
  `docker compose stop simulator` → `docker compose run --rm --no-deps simulator python -m simulator.state discard` → `docker compose start simulator`.
- **투입 기억**: 이번 기동에 투입한 `unit_id`(§2 dispatch)는 최근 1000개만 기억한다. 지금은 기동하는 동안 모두 기억해 계속 커지는데(10배속에서 하루 약 1.7만 개), warm 재시작으로 기동이 길어지면 저장 file도 그만큼 커지기 때문이다.
  1000개면 충분한 이유: simulator는 dispatch 목록에 있는 차만 투입하고 목록은 앞 `MES_SEQUENCE_WINDOW`(기본 20)대뿐이다. 그래서 MES가 아직 반영하지 않은 투입(옛 목록에 다시 나올 수 있는 차)은 목록 길이 정도를 넘지 않는다. `MES_SEQUENCE_WINDOW`를 수백 대로 올리면 이 값도 함께 올린다.
- **설정** `SIM_STATE_FILE`: 기본값은 빈 값(저장하지 않음, 항상 cold start. 단위 test와 compose 밖 local 실행용). compose는 `/var/lib/simulator/state.json`을 named volume `simulator-state`에 둔다. PR 확인용 compose project(`msdf-prtest`)는 volume이 따로라 사람의 상태 file을 건드리지 않는다.
- **크기와 시간**: unit buffer 1000건이 대부분이라 file은 약 0.3 MB다. 1초 tick 안에서 충분히 쓸 수 있다고 보지만, 구현 PR에서 저장 시간을 재서 적는다 (기준: 평균 50 ms 이하).
- 상태 ↔ JSON 변환과 읽기 검사(version·구성 비교)는 순수 함수로 두고 단위 test한다. file 쓰기·이름 바꾸기만 I/O다.

## 2. MQTT topic (UNS, D-15)

ISA-95 계층: `msdf`(기업) / `plant1`(site) / `{area}`(영역) / `line1`(line) / `{equipment}`(설비) / `{message}`.
- `{area}`는 공정 code의 소문자다: `BODY`→`body`, `PAINT`→`paint`, `ASSY`→`assy`. `{equipment}`는 설비 code 그대로(대문자, 예 `ASSY-02`).
- 설비 단위가 아닌 message는 `msdf/plant1/mes/...`(MES 업무), `msdf/plant1/sys/...`(system)에 둔다. 설비 topic과 깊이가 달라 wildcard가 섞이지 않는다.
- payload의 `equipment` field가 원본이다. 받는 쪽은 topic에서 설비를 뽑지 않고 payload를 쓴다 (topic은 routing용).

| topic | 발행자 (gateway 도입 전 → 지금) | 구독자 (gateway 도입 전 → 지금) | 주기 | QoS | retain | 설명 |
|---|---|---|---|---|---|---|
| `msdf/plant1/{area}/line1/{equipment}/telemetry` | simulator → gateway | ingest, (phm, dashboard) | 1초 | 0 | X | 설비 계측값 |
| `msdf/plant1/{area}/line1/{equipment}/status` | simulator → gateway | mes-api, (dashboard) | 상태·대기 이유 변경 시 | 1 | O | 현재 상태 |
| `msdf/plant1/{area}/line1/{equipment}/unit` | simulator → gateway | ingest, mes-api | 차가 line을 떠날 때 | 1 | X | 대 단위 실적 event (완성·불량) |
| `msdf/plant1/body/line1/BODY-01/launch` | gateway | mes-api | 차를 투입할 때 | 1 | X | 투입 보고 (D-21) |
| `msdf/plant1/{area}/line1/{equipment}/cmd` | 운영자 CLI | simulator → gateway | event | 1 | X | 고장 주입·수리 명령 |
| `msdf/plant1/{area}/line1/{equipment}/alarm` | ingest | (dashboard) | event | 1 | X | Rule alarm |
| `msdf/plant1/mes/dispatch` | mes-api (운영자 CLI 하달은 2주차에 없앰) | simulator → gateway | 변경 시 | 1 | O | 투입 순서 하달 (다음에 투입할 차 목록, D-21) |
| `msdf/plant1/sys/connection/{client_id}` | 각 client (끊김 시 broker가 LWT로) | ingest, mes-api(`simulator`), (dashboard) | 연결·종료 시 | 1 | O | 연결 상태 |

- 구독 wildcard 예: 모든 계측 `msdf/plant1/+/line1/+/telemetry`, 모든 alarm `msdf/plant1/+/line1/+/alarm`.
- gateway 도입 후: OPC UA server(simulator)가 `ts`·`seq`·`unit_id`를 만들고 gateway는 값을 바꾸지 않고 전달한다. `cmd`·`dispatch`는 gateway가 받아 OPC UA로 설비에 쓴다.
  node 구성·전달 규칙·재연결 처리는 아래 "OPC UA 연결과 gateway" 절 (D-20). payload 형식은 바뀌지 않는다.
- 구 topic(`factory/...`)에서 바꿀 때: broker는 `persistence false`라 재시작하면 구 retained message가 사라진다. 전환 검증 때 `docker compose restart mqtt`로 정리한다.
  구 topic과 새 topic을 동시에 발행하는 기간은 두지 않는다 (simulator·ingest를 한 PR에서 바꾼다).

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
- `seq`: 설비별 message 순번. 1부터 1씩 증가하고, simulator가 cold start하면 1로 돌아간다. warm 재시작은 저장된 값에서 이어 간다 (§1 "simulator 재시작과 상태 보존").
- `idle_reason`: `status`가 `IDLE`일 때 `STARVED` / `BLOCKED` / `NO_ORDER`, 그 밖에는 null (§1 line 흐름).
- `work_order_id`: 지금 설비에 있는 차의 작업지시 ID. 차가 없거나 작업지시 없이 투입된 차면 null. 재공(작업지시별로 어느 설비에 차가 있는지)을 이것으로 본다.
- `cycle_time_s`: 마지막으로 완료한 1대의 cycle time(아직 없으면 null). 대기 시간은 포함하지 않는다.
- `good_total`, `ng_total`: simulator 시작 이후 이 설비에서 양품으로 넘긴 수 / 불량으로 판정한 수의 누적 (구간 생산량은 차분으로 계산).
  작업지시별 실적은 이 값이 아니라 `unit` event로 센다.

### status payload
```json
{"ts": "...", "equipment": "ASSY-02", "status": "DOWN", "idle_reason": null, "work_order_id": 17}
```
- `work_order_id`: 그 순간 설비에 있는 차의 작업지시 (telemetry와 같은 값). MES가 비가동을 작업지시에 연결할 때 쓴다 (§6). 발행 조건은 그대로 (`status`·`idle_reason`이 바뀔 때).

### unit payload (대 단위 실적 event, D-14)
차 1대가 line을 떠날 때 한 번 발행한다: 마지막 설비(ASSY-03)를 양품으로 나오면 `GOOD`, 어느 설비에서든 불량으로 빠지면 `NG`.
```json
{"ts": "...", "unit_id": "20261208090000-153", "work_order_id": 17, "vehicle_model": "AVANTE",
 "equipment": "PAINT-02", "result": "NG"}
```
- 발행 topic의 `{equipment}`는 차가 떠난 설비(GOOD이면 ASSY-03, NG이면 불량 판정 설비)다.
- `unit_id`는 차마다 한 번만 나온다. ingest는 `unit_id` 고유 index로 중복을 무시한다. mes-api도 같은 event를 받아 차 상태를 바꾼다 (§6, 같은 `unit_id`를 두 번 받아도 결과가 같다).

### launch payload (투입 보고, D-21)
첫 설비가 차를 투입할 때 한 번 나온다. unit과 같은 handshake(`FetchUnits`)로 전달돼 simulator가 살아 있는 동안 잃지 않는다.
```json
{"ts": "...", "unit_id": "U000000153", "work_order_id": 17, "vehicle_model": "AVANTE", "equipment": "BODY-01", "boot_id": "20261210090000"}
```
- 작업지시 없이 돈 차(`SIM_FREE_RUN`)는 launch를 내지 않는다.
- 한계: QoS 1이어도 ingest가 꺼져 있는 동안의 event는 받지 못한다 (D-7, persistent session 없음). 그때는 설비별 `good_total`·`ng_total` 차분과 비교해 빠진 수를 알 수 있다.

### cmd payload
```json
{"command": "fault", "equipment": "ASSY-02"}
{"command": "repair", "equipment": "ASSY-02"}
```
`fault`는 bearing 열화를 시작시킨다: 진동이 simulation 시간 1800초(`FAULT_DURATION_S`)에 걸쳐
약 13 mm/s까지 증가한 뒤 `DOWN`. 기본 `SIM_SPEED=10`이면 실제로는 약 3분이 걸린다.
`repair`는 설비를 정상 상태(`RUN`, 열화 0)로 되돌린다.
CLI는 그대로 `python -m simulator.control fault ASSY-02`이고, 설비 code로 topic을 찾는다.

### dispatch payload (투입 순서 하달, D-21)
MES가 **다음에 투입할 차 목록**을 retained로 발행한다 (명령이 아니라 상태). 순서가 투입 순서다.
```json
{"ts": "...", "boot_id": "20261210090000", "units": [
  {"unit_id": "U000000153", "work_order_id": 17, "vehicle_model": "AVANTE"},
  {"unit_id": "U000000154", "work_order_id": 17, "vehicle_model": "AVANTE"}
]}
```
- `boot_id`: MES가 이 목록을 만들 때 기준으로 삼은 simulator 기동 (MES가 그 기동의 `online`까지 처리하고 재공을 되돌린 뒤라는 뜻). 아직 simulator를 본 적이 없으면 null.
- 목록은 MES의 투입 대기(`QUEUED`) 차를 순서대로 앞에서 `MES_SEQUENCE_WINDOW`(기본 20)대까지 담는다. 실제 공장의 투입 순서(sequence) 하달처럼 앞의 몇십 대만 내려보낸다.
- simulator는 첫 설비가 비면 목록에서 **이번 기동에 아직 투입하지 않은** 첫 차를 투입하고 launch를 낸다. 이번 기동에 투입한 `unit_id`를 기억해 같은 차를 두 번 넣지 않는다.
  그래서 MES가 launch를 반영하기 전의 옛 목록을 다시 받아도(재전송·MQTT 재연결) 중복 투입이 없다.
- 목록이 통째로 바뀐다. 목록에 없는 차는 투입하지 않는다. 차가 목록에서 빠지는 이유는 세 가지다. simulator는 이유를 구분하지 않는다. 이미 line 안에 있는 차는 끝까지 간다.
  - 이미 투입돼 `QUEUED`가 아니게 됐다 (정상, 가장 흔함).
  - 작업지시 취소로 `CANCELLED`가 됐다.
  - 상태는 `QUEUED` 그대로인데 window 밖으로 밀렸다: simulator 재시작으로 되돌린 재공(`relaunch_count > 0`)이 목록 앞에 들어가면, 뒤쪽 차가 `MES_SEQUENCE_WINDOW` 밖으로 밀린다. 앞의 차가 투입되면 다시 목록에 들어온다 (Codex review, PR #48).
- 같은 내용을 여러 번 받아도 결과가 같다.
- 목록에 투입할 차가 없으면 `NO_ORDER`로 멈춘다 (`SIM_FREE_RUN=true`면 작업지시 없는 차를 투입. MES와 함께 돌릴 때는 compose에서 `false`).
- **재시작 (기동 handshake)**: cold start한 새 기동은 기억한 `unit_id`가 없으므로, dispatch의 `boot_id`가 **자기 `BootId`와 같을 때만** 그 목록으로 투입한다. 다른 `boot_id`(옛 retained, gateway가 기억한 옛 목록)는 받기만 하고 투입하지 않는다 (`NO_ORDER`).
  - 이유: mes-api가 멈췄거나 DB 장애로 launch 처리가 밀린 동안에는 옛 목록에 이미 투입·완료된 차가 남아 있을 수 있다. 그 목록으로 투입하면 완성된 차를 다시 만든다 (Codex review, PR #44).
    MES는 옛 기동의 event를 모두 처리하고 새 기동의 `online`을 받아 재공을 되돌린 뒤 그 `boot_id`로 dispatch를 내므로, 그 목록에는 투입 안 된 차와 재시작으로 사라진 재공만 있다.
  - mes-api가 꺼져 있으면 새 기동은 투입하지 않고 기다린다 (실제 line도 MES 투입 순서 없이 투입하지 않는다). `SIM_FREE_RUN=true`의 작업지시 없는 투입은 이 조건과 상관없다.
  - 같은 기동 안(gateway·MQTT 재연결, mes-api 재시작, simulator warm 재시작)에서는 이번 기동에 투입한 `unit_id`를 기억하므로 `boot_id`가 같은 옛 목록을 받아도 중복 투입이 없다.
    warm 재시작은 이 기억과 마지막 목록을 상태 file에서 되살린다. 기억은 최근 1000개다 (§1 "투입 기억").
  - 기동 대기(`SIM_DISPATCH_GRACE_S`)는 없앤다 (이 handshake가 대신한다).
- 2주차 전까지 쓰던 CLI 하달(`simulator.control dispatch`)과 작업지시별 `remaining` 형식은 없앤다. 하달은 mes-api API로만 한다 (CLI 작업지시 ID와 MES ID가 섞이지 않게, 점검 #4).

### alarm payload
```json
{"ts": "...", "equipment": "ASSY-02", "level": "WARN", "rule": "vibration_warn",
 "message": "진동 경고 (ISO 10816 Zone C)", "value": 7.4}
```

### connection payload
```json
{"client": "simulator", "online": true, "ts": "...", "boot_id": "20261210090000"}
```
QoS 1, retain. `boot_id`는 `simulator`의 `online: true`에만 있다 (gateway가 OPC UA `BootId`를 읽어 넣는다. MES가 재시작을 아는 데 쓴다, §6). 연결되면 client가 `online: true`를 발행하고, 정상 종료할 때 `online: false`를 발행한다.
비정상으로 끊기면 broker가 미리 등록된 Last Will(`online: false`)을 대신 발행한다.
- LWT는 접속할 때 미리 맡겨 두므로 그 `ts`는 **접속 시각**이다 (끊긴 시각이 아님). 끊긴 시각은 받는 쪽(ingest)이 받은 시각으로 기록한다.
- gateway 도입 후 `sys/connection/simulator`는 simulator가 아니라 gateway가 발행한다 (simulator는 MQTT에 붙지 않는다). 뜻은 "gateway가 simulator OPC UA server에 연결돼 있는가"다. 아래 절 참고.

### OPC UA 연결과 gateway (D-20)
gateway 도입 후 simulator는 OPC UA server만 열고 MQTT에 붙지 않는다. gateway가 OPC UA client이자 MQTT client로 둘을 잇는다.
운영자 CLI(`python -m simulator.control`)는 지금처럼 MQTT로 `cmd`를 발행하고, gateway가 받아 OPC UA로 전달한다 (`dispatch`는 mes-api가 발행한다).

```
simulator (OPC UA server) ◀──OPC UA──▶ gateway ◀──MQTT──▶ Mosquitto ◀──▶ ingest · 운영자 CLI · (mes-api, dashboard)
```

- library: `asyncua` (server·client 모두). version은 `requirements.txt`에서 고정한다 (2.1.0, Python 3.10 이상).
- endpoint: `opc.tcp://simulator:4840/msdf/` (gateway 설정 `OPCUA_URL`). 보안 없음(SecurityPolicy None, 익명 접속).
  compose 내부망 + host `127.0.0.1:4840`(UaExpert 확인용). PR 확인용 override(`docker-compose.prtest.yml`)는 이 port도 열지 않는다. 인증서 보안은 확장 track(설비연동).
- namespace URI `urn:msdf:plant1`. namespace 번호는 고정하지 않고 연결할 때 URI로 찾는다.

#### 주소 공간
ISA-95 계층을 UNS topic과 같은 모양으로 둔다. line 전체에 걸친 것(투입 대기열, 실적 buffer)은 line 제어기 `LineController`에 둔다.
```
Objects
└─ Plant1
   ├─ LineController                    line 제어기
   │   ├─ BootId      String            simulator 기동 ID (unit_id 앞부분과 같다)
   │   ├─ UnitSeq     Int64             마지막으로 생긴 unit event 순번 (기동마다 0부터)
   │   ├─ ApplyDispatch(Payload: String) → Result: String
   │   └─ FetchUnits(After: Int64) → Units: String
   ├─ Body/Line1/  BODY-01, BODY-02, BODY-03
   ├─ Paint/Line1/ PAINT-01, PAINT-02
   └─ Assy/Line1/  ASSY-01, ASSY-02, ASSY-03
```

설비 객체(예 `ASSY-02`)의 변수와 telemetry field:

| 변수 | OPC UA type | telemetry field |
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

설비 객체의 method: `InjectFault()`, `Repair()` (`cmd`의 `fault`·`repair`).
- NodeId는 문자열: 설비 객체 `s=ASSY-02`, 변수 `s=ASSY-02.VibrationMmS`, line 제어기 `s=LineController.FetchUnits`. BrowseName은 위 이름 그대로, 설비 객체의 Description은 설비명(§1).
- `equipment` field는 설비 객체 이름(설비 code)이다.
- null은 OPC UA의 Null 값(빈 Variant)으로 둔다. gateway는 JSON `null`로 바꾼다.
- 모든 변수는 읽기 전용이다. server 상태를 바꾸는 것은 method뿐이다.
- 값의 SourceTimestamp는 그 tick의 `Ts`다.
- **한 tick의 값은 한꺼번에 바뀐다**: simulator는 tick마다 8대의 변수를 쓰는 동안 다른 요청(Read·method) 처리에 양보하지 않는다(쓰기 사이에 `await`로 실제로 쉬지 않는다).
  그래서 gateway가 한 번의 Read로 읽은 값은 모두 같은 tick의 값이다. 구현 PR에서 test로 확인한다.
- 설비 목록: gateway는 연결할 때 `Plant1` 아래를 탐색(browse)해 `Seq` 변수를 가진 객체를 설비로 본다. gateway에는 설비 기준정보를 두지 않는다 (§1의 두 곳에 세 번째 곳을 만들지 않기 위해).
- simulator 안에서 tick 계산과 method 처리는 같은 asyncio loop 한 thread에서 돈다 (지금의 `Lock`이 필요 없다). `Line` 계산은 지금처럼 순수 계산으로 둔다.

#### gateway 전달 규칙
| MQTT topic | 방향 | OPC UA 쪽 | 방식 |
|---|---|---|---|
| `telemetry` | OPC UA → MQTT | 설비 변수 | 각 설비 `Seq`를 구독(바뀔 때 알림) → 알림이 온 설비의 변수를 Read 한 번으로 읽어 payload를 만든다 |
| `status` | OPC UA → MQTT | `Status`·`IdleReason` | telemetry로 읽은 값에서 설비별 직전 발행값과 (`status`, `idle_reason`)이 다를 때 발행 (지금 simulator와 같은 규칙). `ts`는 그 telemetry의 `ts` |
| `unit`, `launch` | OPC UA → MQTT | `UnitSeq` 구독 + `FetchUnits` | 아래 "unit 전달" |
| `cmd` | MQTT → OPC UA | `InjectFault()` / `Repair()` | 받은 순서대로 호출 |
| `dispatch` | MQTT → OPC UA | `ApplyDispatch(원문)` | 마지막 것만 기억해 호출 |
| `sys/connection/gateway` | gateway 자신 | - | gateway의 MQTT 연결 (LWT, 기존 connection 규칙) |
| `sys/connection/simulator` | gateway가 대신 | OPC UA session | session이 열리면 `online: true`(`boot_id` 포함), 끊긴 것을 알거나 gateway가 정상 종료하면 `online: false`. MQTT에 다시 연결될 때마다 지금 session 상태를 다시 발행한다 |

- telemetry
  - 구독 publishing interval 200 ms, `Seq`의 sampling interval 0(바뀔 때마다).
  - 설비별로 직전에 발행한 `seq`보다 큰 것만 발행한다 (재연결·중복 알림으로 같은 값을 두 번 보내지 않기 위해).
    Read 사이에 tick이 넘어가 알림보다 큰 `Seq`를 읽으면 읽은 값을 발행한다. 그래서 건너뛴 `seq`는 ingest의 seq 누락 경고로 드러난다.
  - `ts`는 `Ts`를 UTC ISO 8601 ms `+00:00` 형식 문자열로 쓴다 (지금 simulator와 같은 형식). 나머지 값은 그대로 옮긴다.
  - QoS 0. MQTT가 끊겨 있는 동안의 telemetry는 버린다 (지금과 같다).
- unit 전달 (simulator가 살아 있는 동안은 잃지 않는다)
  - simulator는 unit event가 생길 때마다 `UnitSeq`를 1 올리고, 최근 `SIM_UNIT_BUFFER`(기본 1000)건을 memory에 둔다 (속도 10배에서 launch·unit을 합쳐 약 45분분, free-run만이면 약 1.5시간분).
  - `FetchUnits(After)`: 순번이 `After`보다 큰 event를 오래된 순으로 최대 100건, JSON 배열 문자열로 돌려준다. 원소는 unit 또는 launch payload에 `unit_seq`와 `kind`(`unit`/`launch`)를 더한 것이다.
    gateway는 `unit_seq`·`kind`를 빼고 `kind`에 맞는 topic으로 그대로 발행한다 (QoS 1). launch와 unit이 같은 순번 체계를 쓰므로 한 차의 launch가 항상 unit보다 먼저 나간다.
  - gateway는 broker가 받았다고 확인(QoS 1 PUBACK)한 event까지만 자기 위치 `acked`를 올리고, 빈 배열이 올 때까지 다시 부른다.
    부르는 때: `UnitSeq` 변경 알림, OPC UA session이 열린 직후, MQTT가 다시 연결된 직후.
  - `After + 1`이 buffer의 가장 오래된 순번보다 작으면 그만큼은 buffer에서 밀려나 잃은 것이다. gateway가 잃은 수를 경고 log로 남긴다.
  - 중복: gateway가 재시작했거나 PUBACK 전에 끊기면 같은 event를 다시 보낼 수 있다. ingest가 `unit_id` 고유 index로 무시한다 (최소 한 번 전달).
  - simulator cold start는 `BootId`가 바뀐 것으로 안다 (warm 재시작은 `BootId`가 같아 `acked`를 그대로 두고, simulator가 `UnitSeq`와 unit buffer를 되살린다). 그러면 `acked`를 0으로 되돌린다. 재시작 전에 보내지 못한 event는 재공과 함께 사라진다 (MES가 그 차를 다시 투입 순서에 넣는다, §6).
- cmd: OPC UA가 끊겨 있으면 쌓지 않고 버리고 경고 log를 남긴다 (늦게 도착한 고장 주입이 나중에 실행되지 않게). 모르는 설비·명령도 log만 남긴다.
- dispatch: gateway는 마지막으로 받은 payload를 원문 그대로 기억하고 `ApplyDispatch`로 넘긴다. OPC UA session이 새로 열릴 때마다 기억한 것을 다시 넘긴다.
  MQTT를 다시 구독했는데 retained dispatch가 오지 않아도(broker 재시작으로 사라짐) 기억한 것을 지우지 않는다. 대기열을 비우는 것은 `orders`가 빈 dispatch를 받았을 때뿐이다.
  끊긴 동안 여러 번 받으면 마지막 것만 넘긴다 (상태 발행이므로). 해석과 "이번 기동에 투입한 차" 규칙은 simulator가 dispatch 절 그대로 따른다.
  gateway만 다시 붙는 경우 simulator process가 살아 있어 이번 기동에 투입한 차를 기억하므로, 옛 목록을 다시 받아도 중복 투입이 없다.
- connection과 MES 재발행
  - MES는 `sys/connection/simulator`의 `online: true`를 받으면 (`boot_id`가 바뀌었으면 재공을 되돌린 뒤) dispatch를 다시 발행한다 (§6). gateway만 다시 붙어도 발행되지만 dispatch는 상태라 중복에 안전하다.
  - 순서: gateway는 새 `BootId`를 알면 기억한 dispatch를 넘기고 `online`을 발행한다. 그 전에 옛 기동의 unit·launch는 이미 발행했거나 사라졌다. 같은 MQTT 연결로 차례로 발행하므로 MES는 옛 기동의 event를 `online`보다 먼저 받는다 (MQTT 표준은 같은 topic 안의 순서만 보장한다. topic이 달라도 Mosquitto가 받은 순서대로 넘기는지 구현 PR의 Docker 확인으로 검증한다. 어긋날 때의 처리는 §6 한계).
  - gateway가 비정상 종료하면 `sys/connection/simulator`는 마지막 값으로 남는다. `sys/connection/gateway`가 `online: false`이면 simulator 상태는 "알 수 없음"으로 본다.
- 동시성: gateway는 asyncio로 OPC UA를 다루고 MQTT는 paho(별도 thread)를 쓴다. paho callback은 받은 message를 asyncio queue로 넘기기만 한다.
- 순수 logic과 I/O 분리: 읽은 값 → telemetry·status payload 변환, `seq` 중복 판정, `acked`·`BootId` 처리, simulator의 unit buffer(`FetchUnits` 계산)는 순수 함수/class로 두고 단위 test한다.
  OPC UA 연동은 test 안에서 같은 process에 asyncua server를 띄워 통합 test한다 (Docker 불필요, CI에서 돈다).

#### 장애·재시작
재연결은 1초 간격으로 계속 시도한다 (local server 1대라 점점 늘리는 방식은 쓰지 않는다).

| 상황 | gateway 동작 | data |
|---|---|---|
| simulator warm 재시작 (평소) | session 끊김 → `simulator` offline → 재연결 → `BootId`가 같으므로 설비별 `seq` 기준·`acked`·직전 status를 그대로 둔다 → 기억한 dispatch를 다시 넘기고 `simulator` online(같은 `boot_id`) → MES는 dispatch만 다시 발행 | 재공은 line에 남아 끝까지 간다. 꺼진 동안 telemetry는 없지만 `seq`가 이어지므로 누락 경고는 없다 (갑자기 죽은 경우만 gateway가 읽지 못한 마지막 tick의 `seq`가 빌 수 있다, §1). unit·launch는 되살린 unit buffer에서 이어서 가져온다 (§1 "simulator 재시작과 상태 보존") |
| simulator cold start (상태 file 없음) | session 끊김 → `simulator` offline → 재연결 → 새 `BootId`이므로 설비별 `seq` 기준·`acked`·직전 status를 지운다 → 기억한 dispatch를 넘기고 `simulator` online(`boot_id`) → MES가 재공을 되돌리고 dispatch를 다시 발행 | 재공·보내지 못한 unit·launch는 사라진다. `seq`는 1부터 (ingest가 재시작으로 인식) |
| gateway 재시작 | simulator는 계속 생산한다 | 꺼진 동안 telemetry는 빈다 (ingest seq 누락 경고). status는 다시 켜질 때 모두 다시 발행(retain). unit은 buffer 안이면 `FetchUnits(0)`으로 되찾는다 (중복은 ingest가 무시). dispatch는 retained로 다시 받아 넘긴다 |
| OPC UA 연결만 끊김 | `simulator` offline → 재연결. `BootId`가 같으면 기준을 유지한다 | telemetry 빈 구간, unit은 되찾는다 |
| MQTT 끊김 (broker 재시작 포함) | paho가 다시 연결. `acked`는 올리지 않는다. 다시 연결되면 `sys/connection/gateway`·`sys/connection/simulator`(지금 OPC UA session 상태)를 다시 발행하고, 직전 status를 지워 다음 telemetry에서 8대 status를 모두 다시 발행한다 | telemetry는 버린다. unit은 재연결 후 다시 가져와 보낸다. broker가 재시작했으면(`persistence false`) retained status·connection·dispatch가 사라지는데, status·connection은 위처럼 gateway가 복원하고, dispatch는 `simulator` online을 받은 MES가 다시 발행한다 (Codex review로 보강, PR #31) |

- 한계: simulator buffer(1000건)를 넘게 gateway가 꺼져 있으면 unit event를 잃는다 (설비 `good_total`·`ng_total` 차분으로 빠진 수를 안다). gateway가 꺼져 있는 동안 cmd는 전달되지 않는다.

## 3. Rule alarm (ingest)

| rule | 조건 | level |
|---|---|---|
| vibration_warn | vibration_mm_s > 7.1 | WARN |
| vibration_critical | vibration_mm_s > 11.2 | CRITICAL |
| temperature_warn | temperature_c > 70 | WARN |
| equipment_down | status == DOWN | CRITICAL |

같은 설비·같은 rule은 60초 안에 다시 발생시키지 않는다(cooldown).
PHM(3주차)의 목표는 **이 Rule alarm보다 먼저** 이상을 감지하는 것이다.

### 수집 신뢰성 (ingest)
- **spool**: DB 저장에 실패한 묶음은 `INGEST_SPOOL_DIR`에 JSON Lines file 하나(`{UTC시각}-{순번}.jsonl`)로 보관한다.
  매 flush 주기마다 오래된 file부터 다시 저장하고 성공하면 지운다. spool이 남아 있는 동안 새 묶음도 spool 뒤에 붙인다(순서 유지).
  전체 크기가 `INGEST_SPOOL_MAX_MB`를 넘으면 `.failed` file(아래)을 먼저, 그다음 가장 오래된 file부터 버린다.
  방금 저장한 묶음은 그것 하나만으로 상한을 넘어도 버리지 않는다.
- spool에서 다시 저장한 alarm은 DB에만 넣고 MQTT로 발행하지 않는다 (지난 alarm을 실시간 alarm처럼 보내지 않기 위해).
- data 자체가 잘못돼 다시 넣어도 실패하는 묶음(제약 위반 등)은 `.failed` file로 따로 두고 재시도 대상에서 뺀다
  (뒤의 data를 막지 않게 하기 위해). 연결 오류만 재시도한다.
- DB가 끊기면 loop마다 한 번만 재연결을 시도하고, 그동안 들어온 data는 spool로 보낸다. 기동 시 DB가 꺼져 있어도 기다리지 않고 같은 방식으로 spool에 보관한다.
- 다시 저장하다 중복이 생겨도 고유 index와 `ON CONFLICT DO NOTHING`으로 무시된다.
- 한계 (두 가지)
  - ingest process가 죽으면 아직 DB에도 spool에도 쓰지 않은 수신 queue data(최대 flush 주기 1초분)는 사라진다.
  - ingest가 꺼져 있는 동안 발행된 message는 persistent session이 없어 broker가 보관하지 않으므로 받지 못한다 (꺼져 있던 시간만큼 빈다. telemetry는 QoS 0).
  - 둘 다 확장 track(무손실 수집: QoS 1 + persistent session)에서 보완한다.
- **seq 누락 감지**: 설비별 직전 seq보다 큰 값으로 건너뛰면 누락으로 보고 경고 log를 남긴다.
  직전보다 작거나 같으면 simulator 재시작으로 보고 기준을 다시 잡는다. seq가 없는 payload는 검사하지 않는다.

## 4. DB schema

`db/init/001_schema.sql` 참고. 요약:
- 기준정보: `process`, `equipment`
- 시계열: `telemetry` (TimescaleDB hypertable, 고유 index `(equipment_code, ts)`)
  - UNS 전환 때 추가: `idle_reason TEXT` (`STARVED`/`BLOCKED`/`NO_ORDER`/null), `work_order_id BIGINT` (FK 없음: 작업지시 없이 돈 차·MES 밖 ID도 받기 위해)
- event: `alarm` (고유 index `(equipment_code, rule, ts)`)
- 실적: `production_unit` (UNS 전환 때 추가) — `unit` event 1건 = 1행
  - column: `ts`, `unit_id TEXT` (고유), `work_order_id BIGINT` (FK 없음), `vehicle_model TEXT`, `equipment_code`, `result` (`GOOD`/`NG`)
  - 작업지시별 실적 = `work_order_id`로 묶은 `result`별 개수. 집계·상태 전이 규칙은 2주차 MES 설계에서 정한다.
  - 작업지시별 실적은 mes-api의 `vehicle_unit`이 원본이다 (§6). `production_unit`은 ingest가 받은 event 그대로의 기록이다 (분석·대조용).
- MES(2주차, §6): 아래 표. 바뀌는 것은 **굵게**.

| table | column | 비고 |
|---|---|---|
| `production_plan` | `id`, `plan_date`, `vehicle_model`, `quantity`, `created_at` | 그대로 |
| `work_order` | `id`, `plan_id`, `quantity`, `status`, `created_at`, `released_at`, `completed_at` | **`process_code` 삭제** (line 단위, D-14). **`status`에 `CANCELLED` 추가**. 차종은 계획을 따른다 |
| **`vehicle_unit`** | `unit_id TEXT PK`, `seq_no BIGINT UNIQUE`, `work_order_id FK`, `vehicle_model`, `status`, `launched_at`, `launched_boot_id`, `completed_at`, `completed_equipment`, `relaunch_count` | 새로. 차 1대 = 1행. 투입 순서 하달의 원본 (D-21) |
| `defect` | `id`, `ts`, `equipment_code`, `work_order_id`, **`unit_id TEXT UNIQUE`**, `defect_code`, `quantity`, `note` | NG 차 1대 = 1행. **`defect_code` 기본값 `UNCLASSIFIED`** |
| `downtime` | `id`, `equipment_code`, `started_at`, `ended_at`, **`work_order_id`**, `reason_code` **FK → `loss_reason`**, **`end_estimated BOOL`**, `note` | **설비당 열린 구간(`ended_at` null)은 하나** (부분 고유 index) |
| **`line_state`** | `line_code PK`, `sim_boot_id`, `updated_at` | 새로. mes-api가 마지막으로 처리한 simulator 기동 (`line1` 1행). mes-api가 재시작해도 dispatch `boot_id`를 이어 쓴다 |
| **`loss_reason`** | `code PK`, `name`, `category` | 새로 (D-23). `category`: `PLANNED`(계획 정지) / `BREAKDOWN` / `SETUP` / `WAIT`(대기·소정지) / `SPEED` / `DEFECT` / `STARTUP` |
| **`shift`** | `code PK`, `name`, `start_local TIME`, `end_local TIME`, `tz TEXT` | 새로 (D-23). 근무조. 공장 현지 시각으로 정의하고 계산할 때 UTC로 바꾼다 (기본 `Asia/Seoul`) |
| **`shift_break`** | `id`, `shift_code FK`, `start_local`, `end_local`, `reason_code FK` | 새로. 매일 반복되는 휴식 (계획 정지) |
| **`planned_stop`** | `id`, `equipment_code` (null이면 line 전체), `started_at`, `ended_at`, `reason_code FK`, `note` | 새로. 날짜가 정해진 계획 정지 (예방정비 등) |

- 기본 data(seed, `db/init/001_schema.sql`):
  - `loss_reason` 10개: `BREAK`(휴식)·`PM`(예방정비) → `PLANNED`, `BREAKDOWN_UNCLASSIFIED` → `BREAKDOWN`, `MODEL_CHANGE` → `SETUP`, `STARVED`·`BLOCKED`·`NO_ORDER`(telemetry `idle_reason`과 같은 이름) → `WAIT`, `SPEED_LOSS` → `SPEED`, `PROCESS_DEFECT` → `DEFECT`, `STARTUP_YIELD` → `STARTUP`
  - `shift`: `DAY` 06:00–15:00, `NIGHT` 15:00–24:00 (`Asia/Seoul`). `shift_break`: `DAY` 12:00–13:00, `NIGHT` 18:00–19:00 (사유 `BREAK`)
  - `line_state`: `line1` 1행, `sim_boot_id` null
- 제약: MQTT로 받은 시각(`vehicle_unit`, `downtime`의 시각)에는 순서 검사(끝 ≥ 시작)를 두지 않는다. mes-api는 DB 오류가 난 message를 다시 받으므로(§6 장애), 검사에 걸리는 message는 영원히 처리되지 않고 뒤를 막는다. 운영자가 입력하는 `planned_stop`·`shift_break`에만 끝 > 시작 검사를 둔다.
  설비 code(`equipment_code`, `completed_equipment`)는 `equipment` FK를 둔다 (`alarm`·`production_unit`과 같음). mes-api는 `equipment`에 없는 설비 code가 온 message를 DB에 넣기 전에 경고 log를 남기고 그 값 없이 처리한다(§6 구현 PR).
- schema가 바뀌므로 local DB volume을 한 번 초기화한다 (`docker compose down -v`). 2주차 전 CLI로 만든 실적도 이때 지워진다 (점검 #4).
- schema는 지금처럼 `db/init/`에 둔다 (container 최초 기동 시 실행). version별 migration 도구(Flyway)는 확장 track.

## 5. module 소유

module별 진행 상황의 원본은 이 표다 (README·roadmap에는 적지 않는다). 일정·기술 stack·전체 기획은 `docs/roadmap.md` 참고.

| module | folder | 상태 |
|---|---|---|
| line simulator | `simulator/` | 1주차 완료, UNS topic·line 흐름(buffer·대기 이유·`unit` event)·작업지시 하달(dispatch·기동 대기·CLI) 구현. OPC UA server로 전환(주소 공간·method·unit buffer, MQTT 직접 연결 제거). 차 1대 단위 투입(D-21): MES `unit_id` 목록 dispatch, 기동 handshake(`boot_id`), 이번 기동 투입 기억, launch event(`kind`). 기동 대기·CLI 하달 제거. warm 재시작(D-26·D-30): tick마다 OPC UA 쓰기 전 상태 file 저장·복원, 읽기 실패 때 cold start와 `.broken`, 저장 실패 때 file 삭제, 투입 기억 1000개, 지우기 명령, 종료 전 1초 대기, compose volume `simulator-state` |
| OPC UA gateway | `gateway/` | 구현 (§2 "OPC UA 연결과 gateway", D-20): telemetry·status(`work_order_id` 포함)·unit·launch(최소 한 번, `kind`로 topic 선택)·cmd·dispatch(`units` 형식) 전달, connection 2종(`simulator` online에 `boot_id`), 1초 재연결, `BootId`로 재시작 인식 |
| 수집·Rule engine | `ingest/` | 1주차 완료, spool·seq 누락 감지·LWT, UNS 구독·설비별 alarm topic·`idle_reason`·`work_order_id` 저장·`unit` → `production_unit` 저장 구현 |
| MES API | `mes-api/` | 2주차. 설계(§6, D-21·D-23·D-25). 구현: §4 MES table·seed, Spring Boot 뼈대(DB 연결·`/actuator/health`), compose·CI(`./gradlew test`), 차·작업지시·비가동 상태 계산(`domain` package: 하달·취소·launch·unit·simulator online, dispatch 목록, 비가동 열기·닫기). MQTT 처리(Paho persistent session·수동 ack, 처리 실패 시 다시 받기, 오래된 `DOWN` 거르기), dispatch 발행 thread, 생성·하달·취소 API(D-28). DB 접근을 JPA entity(상태 전이 method, dirty checking)와 `JdbcClient`(다른 module table 읽기)로 나눔(D-29). 남은 것: 조회 REST API(첫 번째 `GET /api/equipment`는 형식 설계됨, D-31), OpenAPI 계약 file |
| dashboard | `dashboard/` | 2주차 수직 slice 설계(§7 "line 현황" 화면, D-31). 구현 없음. 실시간 연결·alarm·OEE 화면은 3주차 |
| PHM | `phm/` | 3주차 |
| SD Brain-lite | `brain/` | 4주차 |

## 6. MES (mes-api, 2주차)

Java 21 + Spring Boot 3. DB는 위 §4 table을 쓰고, MQTT로 투입 순서를 하달하고 투입·실적·상태를 받는다.

### MQTT 연결
- library: Eclipse Paho Java (`org.eclipse.paho.client.mqttv3`). client ID `mes-api`, **persistent session**(`cleanSession=false`), 구독 QoS 1.
  mes-api가 잠깐 꺼져도 broker가 그동안의 launch·unit·status를 보관했다가 넘긴다 (broker 재시작 시는 사라짐, 아래 장애 표).
- 구독: `msdf/plant1/+/line1/+/unit`, `msdf/plant1/body/line1/BODY-01/launch`, `msdf/plant1/+/line1/+/status`, `msdf/plant1/sys/connection/simulator`.
- 발행: `msdf/plant1/mes/dispatch`(QoS 1, retain), `msdf/plant1/sys/connection/mes-api`(connection 규칙, LWT).
- 받은 message는 **한 thread에서 받은 순서대로** 처리한다 (같은 연결로 온 event의 순서를 지키기 위해). 처리마다 DB transaction 하나.
  처리 thread는 Paho가 message를 넘겨주는 callback thread 그대로다 (Paho는 callback을 thread 하나에서 받은 순서대로 부른다). 처리가 끝나야 ack한다 (`setManualAcks`).
- 연결할 때마다(재연결 포함) 다시 구독한다. broker가 재시작하면(`persistence false`) session과 구독이 사라지기 때문이다.
  MQTT 3.1.1은 구독할 때마다 retained message(status, connection)를 다시 보낸다. 같은 기동의 online은 dispatch만 다시 발행하고, status는 아래 "비가동"의 오래된 `DOWN` 규칙으로 걸러진다 (D-28).
- **DB 접근 (D-29)**: CRUD와 핵심 업무 logic은 JPA(Spring Data JPA, 구현체 Hibernate), 집계와 대량 처리 SQL은 `JdbcClient`.
  - JPA: mes-api가 쓰는 table(`production_plan`, `work_order`, `vehicle_unit`, `defect`, `downtime`, `line_state`)을 entity로 둔다. 차·작업지시 상태 전이는 entity의 method가 자기 field를 바꾸고, 저장은 transaction이 끝날 때 Hibernate가 바뀐 field를 찾아 UPDATE한다(dirty checking).
  - `JdbcClient`: 여러 table을 묶어 세는 집계(작업지시 실적, 불량·비가동 조회, 실적 대조, 설비 현재 상태, OEE), 다른 module이 쓰는 table 읽기(ingest의 `production_unit`·`telemetry`, 기준정보 `equipment`), 행을 한 번에 많이 바꾸는 처리.
  - 같은 transaction 안에서 JPA로 바꾼 MES table을 `JdbcClient`로 다시 읽지 않는다. Hibernate가 아직 DB에 쓰지 않은(flush 전) 변경은 SQL로 보이지 않기 때문이다. 지금 섞이는 곳은 simulator online 처리의 `production_unit` 읽기뿐이고, 이 table은 JPA가 바꾸지 않는다.
  - schema는 지금처럼 `db/init/`이 원본이다. Hibernate는 table을 만들거나 바꾸지 않고, 기동할 때 entity와 schema가 맞는지만 검사한다(`ddl-auto: validate`).
- **API와 MQTT 처리의 동시 실행**: 차·작업지시를 바꾸는 transaction(하달·취소 API, launch·unit·online 처리)은 시작할 때 `line_state`의 `line1` 행을 `SELECT … FOR UPDATE`로 잠근다.
  그래서 한 번에 하나씩 처리된다. 예: 취소 API와 그 작업지시 차의 launch가 동시에 와도 한쪽이 끝난 상태를 보고 다른 쪽이 계산한다. 하달 두 건이 동시에 와도 `seq_no`가 겹치지 않는다 (D-28).
- **dispatch 발행 thread**: 처리 thread는 commit 뒤 "발행 필요"만 표시하고, 별도 발행 thread가 그때 DB의 `QUEUED` 목록과 `line_state.sim_boot_id`를 한 번에 읽어 발행한다 (D-28).
  - 표시가 여러 번 쌓였으면 한 번만 발행한다. dispatch는 명령이 아니라 상태라서 마지막 목록만 뜻이 있다 (밀린 launch 100건을 처리하면 발행은 몇 번이면 된다).
  - 발행이 실패하면(MQTT 끊김, DB 읽기 실패) 1초 뒤 다시 한다. MQTT에 연결될 때마다(재연결 포함) 한 번 발행한다.
  - 처리 thread에서 직접 발행하고 완료를 기다리지 않는 이유: 밀린 message가 많으면 Paho의 수신 thread가 처리 대기열이 차서 멈추고, 그러면 발행 완료 응답(PUBACK)도 읽지 못해 두 thread가 서로를 기다린다.
- **처리 실패**
  - DB 오류 등 다시 하면 될 수 있는 실패: callback에서 예외를 던진다. Paho가 연결을 끊고, ack하지 않은 message(실패한 것과 그 뒤의 것)는 다시 연결했을 때 broker가 순서대로 다시 보낸다.
    재연결은 1초부터 늘려 최대 `MES_MQTT_MAX_RECONNECT_S`(기본 10초) 간격으로 계속한다.
  - 다시 받아도 결과가 같은 잘못된 payload(JSON이 아님, 필수 field 없음, 모르는 `status`·`result` 값, 시각 형식 오류): 경고 log를 남기고 ack한다. 뒤의 message를 막지 않기 위해서다.
  - 한계: code 결함으로 매번 실패하는 message는 계속 다시 받아 뒤를 막는다 (같은 오류 log가 반복돼 드러난다). 잃는 것보다 낫다고 본다.
- **`equipment`에 없는 설비 code** (§4 제약): status는 message 전체를 무시한다 (비가동 행의 주인이 설비라서). unit은 차의 실적(`GOOD`/`NG`)은 반영하고 `completed_equipment`는 비운다. NG여도 `defect` 행은 만들지 않는다 (`defect.equipment_code`가 비어 있을 수 없다). 모두 경고 log를 남긴다 (D-28).

### 투입 순서와 차 상태 (D-21)
`vehicle_unit.status`: `QUEUED`(투입 대기) → `LAUNCHED`(line 안) → `GOOD` / `NG` (끝). `QUEUED` → `CANCELLED`(작업지시 취소).

| 받은 것 | 처리 |
|---|---|
| 작업지시 하달 (API `release`) | 작업지시 수량만큼 `vehicle_unit`을 `QUEUED`로 만든다. `seq_no`는 전역 순서(마지막 + 1), `unit_id = "U" + seq_no 9자리`. 작업지시 `RELEASED`. dispatch 다시 발행 |
| launch | 그 차를 `LAUNCHED`, `launched_at`, `launched_boot_id = payload.boot_id`. `CANCELLED`인 차도 실제로 투입됐으므로 `LAUNCHED`로 바꾼다. 작업지시가 `RELEASED`면 `IN_PROGRESS`로 (이미 `CANCELLED`면 그대로). dispatch 다시 발행. 이미 끝난(`GOOD`/`NG`) 차면 무시하고 경고 log |
| unit | 그 차를 `GOOD`/`NG`, `completed_at`, `completed_equipment`. `NG`면 `defect` 1행(`UNCLASSIFIED`). 이미 끝난 차면 무시 (중복). `QUEUED`·`CANCELLED`인 차의 unit(launch를 놓쳤거나 취소와 엇갈린 경우)도 실적으로 받는다. 작업지시가 끝 상태가 아니면(`RELEASED`·`IN_PROGRESS`) `IN_PROGRESS`로 하고, 차가 모두 끝나면 `DONE` (`CANCELLED`면 그대로). launch를 놓쳐도 작업지시가 완료된다 (Codex review PR #44). `QUEUED`였던 차면 dispatch 다시 발행 |
| `simulator` online | `boot_id`가 다른 `LAUNCHED` 차마다: ingest의 `production_unit`에 그 `unit_id`가 있으면 unit을 받은 것과 같이 처리한다 (MES가 unit event를 놓친 경우, 작업지시 전이 포함). 없으면 `QUEUED`로 되돌리고 `relaunch_count + 1` (재시작으로 사라진 재공. 투입 기록 `launched_at`·`launched_boot_id`는 비우고 다시 투입할 때 새로 쓴다). 단 작업지시가 `CANCELLED`면 되돌리지 않고 `CANCELLED`로 둔다 (취소된 작업지시의 차를 다시 투입하지 않는다, D-27). 그 `boot_id`를 현재 기동으로 기억하고 dispatch를 `boot_id`와 함께 다시 발행. 열린 `downtime`은 online `ts`로 닫는다(`end_estimated`) |
| MES에 없는 `unit_id` (작업지시 없이 돈 차) | 무시 |

- dispatch 목록 = `QUEUED` 차를 `relaunch_count > 0`인 것 먼저, 그다음 `seq_no` 순으로 앞에서 `MES_SEQUENCE_WINDOW`대.
- 다시 발행하는 때: **`QUEUED` 차 목록이 바뀐 처리마다** (release·cancel, launch, `QUEUED` 차의 unit(launch를 놓친 경우), 재공 되돌리기), 그리고 `simulator` online, mes-api 기동 직후. 한 message 처리가 끝나고 transaction이 commit된 뒤 한 번 발행한다 (Codex review PR #44: launch를 놓친 차를 unit으로 끝낼 때 목록을 갱신하지 않으면 line이 멈춘다). `boot_id`는 `line_state.sim_boot_id`를 쓴다 (online 처리와 같은 transaction에서 바꾼다).
- 작업지시 수량은 **투입 대수**다. `NG` 차를 대신할 차를 자동으로 더 투입하지 않는다 (양품 부족은 실적에 그대로 보인다). 실제 공장의 수리(재작업) line은 확장 track.
- 상태·순서 계산(위 표)은 entity의 method와 계산 class로 두고, DB·MQTT 없이(entity 객체를 직접 만들어) 단위 test한다 (D-29).

### 작업지시 상태
`PLANNED`(생성) → `RELEASED`(하달) → `IN_PROGRESS`(첫 투입) → `DONE`(모든 차가 `GOOD`/`NG`/`CANCELLED`).
`PLANNED`·`RELEASED`·`IN_PROGRESS`에서 `CANCELLED` 가능: `QUEUED` 차만 `CANCELLED`가 되고, 이미 line 안의 차는 끝까지 간다 (끝나면 `CANCELLED` 유지, 실적은 남는다).
`CANCELLED`·`DONE`은 끝 상태다. `completed_at`은 끝 상태가 된 시각이다: `DONE`이면 그 작업지시 차들의 `completed_at` 중 가장 늦은 시각(event를 받은 순서가 아니라 실제로 마지막에 끝난 차. 재시작 때 놓친 실적을 여러 건 메우면 받은 순서와 다르다), `CANCELLED`면 취소한 시각 (D-27). 늦게 온 launch·unit은 차 상태와 실적에는 반영하지만 작업지시 상태는 바꾸지 않는다 (취소 직후 이미 투입된 차가 있을 수 있다, Codex review PR #44).

### 실적·불량 집계
- 작업지시별: `quantity`, `queued`, `wip`(`LAUNCHED`), `good`, `ng`, `cancelled`, 진척률 = (`good` + `ng`) / `quantity`, 양품률 = `good` / (`good` + `ng`).
- 불량: `defect`가 NG 차 1대당 1행이다. 설비(불량 판정 설비)·작업지시로 묶어 센다. 운영자가 API로 `defect_code`를 분류한다 (simulator는 사유를 만들지 않는다).
- `production_unit`(ingest)과 `vehicle_unit`의 `GOOD`/`NG` 수가 다르면 어느 한쪽이 event를 놓친 것이다. 대조 조회 API를 둔다.

### 비가동 (downtime)
- 원천: status message. 설비가 `DOWN`이 되면 `downtime` 행을 연다(`started_at` = status `ts`, `work_order_id` = status의 `work_order_id`). `DOWN`이 아닌 status를 받으면 `ended_at` = 그 `ts`로 닫는다.
- 고장 1번 = 1구간이다. 60초마다 반복되는 `equipment_down` alarm(§3 cooldown)은 alarm 이력이고 비가동 건수가 아니다. dashboard는 둘을 따로 보여 준다.
- `reason_code` 기본값 `BREAKDOWN_UNCLASSIFIED`(category `BREAKDOWN`). 운영자가 API로 바꾼다.
- 열린 구간이 있는 설비의 `DOWN` status를 다시 받으면(gateway·MQTT 재연결로 다시 발행된 것) 구간을 그대로 둔다. 고장 1번이 여러 구간으로 나뉘지 않는다 (Codex review, PR #44).
- **오래된 `DOWN`**: 열린 구간이 없을 때 받은 `DOWN`의 `ts`가 그 설비의 가장 늦게 닫힌 구간의 `ended_at`보다 이르거나 같으면 열지 않고 경고 log를 남긴다 (D-28).
  예: simulator 재시작으로 구간을 online 시각으로 닫은 직후, 새 기동의 status가 오기 전에 mes-api가 다시 연결하면 옛 기동의 `DOWN`이 retained로 다시 온다. 이것으로 구간을 다시 열면 없는 고장이 생긴다.
- 관측하지 못한 끝: simulator가 cold start하면(새 `boot_id` online) 열린 구간을 online `ts`로 닫고 `end_estimated = true` (재시작으로 고장도 사라진다).
  gateway가 끊긴 사이에 수리됐다면 다시 연결된 뒤의 비-`DOWN` status `ts`로 닫으므로 끝이 실제보다 늦을 수 있다 (한계).
- `IDLE`(대기)은 `downtime`에 넣지 않는다. 대기 시간은 OEE 계산 때 telemetry의 `status`·`idle_reason`으로 센다 (3주차).

### OEE (D-23, 계산은 3주차)
ISO 22400-2의 정의를 따른다. 2주차에는 table(§4)과 기준 data만 넣는다.
- 계획 가동 시간(PBT) = 근무조 시간(`shift`) − 휴식(`shift_break`) − 계획 정지(`planned_stop`)
- 가용률 = 실제 가동 시간(APT, `RUN`) / PBT, 성능률 = 기준 cycle(실제 시간) × 생산 대수 / APT, 품질률 = 양품 / 생산 대수, OEE = 셋의 곱
- **시간 기준**: 모든 시간은 실제 UTC 시각이다 (telemetry `ts`, 근무조). simulator는 `SIM_SPEED`배로 빨리 돌므로 기준 cycle(§1, simulation 초)을 실제 시간으로 바꿔 쓴다: `기준 cycle / SIM_SPEED` (Codex review, PR #44).
  `SIM_SPEED`는 compose에서 simulator와 OEE 계산이 같은 환경변수를 읽는다. 근무조 도중 배속을 바꾸면 그 구간 OEE는 틀린다 (배속 변경은 재시작이 필요하고, 배속이 바뀌면 warm 재시작 대신 cold start해 새 기동이 되므로(§1) 기동 단위로 나눠 계산하는 것은 3주차에 정한다).
- 손실은 `loss_reason.category`로 나눈다: 고장(`downtime`), 대기(`idle_reason`), 불량(`NG`), setup·속도·초기 수율은 3주차 simulator loss model과 함께
- 기본 data(seed): 근무조 `DAY` 06:00–15:00, `NIGHT` 15:00–24:00 (Asia/Seoul), 휴식 각 1시간, `loss_reason` 기본 code. simulator는 근무조와 상관없이 돌므로 근무 외 시간의 생산은 OEE에서 뺀다

### REST API
- 기본 경로 `/api`. JSON, 시각은 UTC ISO 8601. 오류는 RFC 7807 Problem Details (`application/problem+json`).
- 계약은 springdoc이 만드는 OpenAPI(`/v3/api-docs`)를 원본으로 하고, 구현 PR에서 `docs/api/openapi.json`으로 저장해 계약 test로 비교한다.

| method·경로 | 하는 일 |
|---|---|
| `GET /api/equipment` | 설비 8대 기준정보 + 현재 상태(마지막 telemetry). **수직 slice 첫 endpoint**, 형식은 아래 "설비 현재 상태" (D-31) |
| `POST /api/plans`, `GET /api/plans?date=` | 생산 계획 |
| `POST /api/work-orders` (`plan_id`, `quantity`) | 작업지시 생성 (`PLANNED`) |
| `GET /api/work-orders?status=`, `GET /api/work-orders/{id}` | 작업지시 + 실적 집계 (위 집계 field) |
| `POST /api/work-orders/{id}/release`, `POST /api/work-orders/{id}/cancel` | 하달·취소 (상태가 맞지 않으면 409) |
| `GET /api/work-orders/{id}/units` | 작업지시의 차 목록과 상태 |
| `GET /api/sequence` | 지금 하달 중인 투입 순서 (dispatch와 같은 내용) |
| `GET /api/defects?from=&to=&equipment=`, `PATCH /api/defects/{id}` (`defect_code`) | 불량 조회·분류 |
| `GET /api/downtime?from=&to=&equipment=`, `PATCH /api/downtime/{id}` (`reason_code`) | 비가동 조회·사유 입력 |
| `GET /api/production/reconcile?from=&to=` | `vehicle_unit`과 `production_unit`의 GOOD·NG 수 대조 |

- 생성·하달·취소 (mes-api 3번째 PR에서 먼저 만든다, D-28)
  - `POST /api/plans` body `plan_date`(날짜), `vehicle_model`, `quantity`(1 이상) → 201과 만든 계획 (`id`, `plan_date`, `vehicle_model`, `quantity`, `created_at`).
  - `POST /api/work-orders` body `plan_id`, `quantity`(1 이상) → 201과 만든 작업지시 (`id`, `plan_id`, `vehicle_model`, `quantity`, `status`, `created_at`, `released_at`, `completed_at`). 계획 수량보다 많이 지시해도 받는다 (계획 대비는 조회에서 본다).
  - `release`·`cancel` → 200과 바뀐 작업지시 (같은 형식).
  - 오류: body 값이 틀리면 400, 없는 계획·작업지시는 404, 상태가 맞지 않으면 409. 모두 Problem Details.
  - JSON field 이름은 snake_case다 (MQTT payload와 같게).
- OpenAPI 계약 file(`docs/api/openapi.json`)과 계약 test는 조회 API PR에서 springdoc과 함께 넣는다. 그때 위 4개 endpoint도 포함한다.
  첫 조회 API PR은 아래 `GET /api/equipment`다.

- **설비 현재 상태 `GET /api/equipment`** (D-31). dashboard의 첫 화면(§7)이 2초마다 부른다.
  ```json
  {
    "as_of": "2026-12-16T09:00:05.120Z",
    "stale_after_s": 10,
    "equipment": [
      {
        "code": "BODY-01", "name": "차체 용접로봇 #1",
        "process": "BODY", "process_name": "차체", "nominal_cycle_s": 50.0,
        "stale": false,
        "current": {
          "ts": "2026-12-16T09:00:04.000Z", "status": "IDLE", "idle_reason": "BLOCKED",
          "work_order_id": 17, "cycle_time_s": 50.8, "vibration_mm_s": 2.1,
          "current_a": 12.0, "temperature_c": 35.2, "good_total": 120, "ng_total": 2
        }
      }
    ]
  }
  ```
  - `equipment`: 기준정보 `equipment` table의 모든 설비(지금 8대). 순서는 line 순서(`process.seq`, 그다음 설비 code). telemetry가 없는 설비도 빠지지 않는다.
  - `current`: 그 설비의 **가장 최근 telemetry 1행** (`telemetry` table, `ts`가 가장 큰 행). field 이름·뜻은 §2 telemetry payload와 같다 (`seq`·`process`는 뺀다). telemetry가 한 번도 없으면 `null`.
  - `as_of`: mes-api가 응답을 만든 시각(UTC). 화면은 "마지막 수신 N초 전"을 `as_of − current.ts`로 계산한다. 브라우저 시계가 server와 달라도 틀리지 않게 하기 위해서다.
  - `stale`: `current`가 `null`이거나 `as_of − current.ts > stale_after_s`이면 `true`. 경계: 정확히 `stale_after_s`초 지난 행은 `false`. telemetry는 1초마다 오므로 10초(10건) 넘게 새 행이 없으면 simulator·gateway·ingest 중 어딘가 끊긴 것이다.
    `stale`이면 `current`의 `status`는 지금 상태가 아니라 마지막으로 알던 상태다. 화면은 상태 대신 "연결 끊김"을 보여 준다.
  - `stale_after_s`: 환경변수 `MES_EQUIPMENT_STALE_S` (기본 10). 화면 표시용으로 응답에 함께 준다.
  - 읽기는 `JdbcClient` SQL 1개(D-29: 다른 module이 쓰는 `telemetry`·기준정보 읽기): `equipment`·`process`에 설비별로 telemetry 마지막 1행을 `LEFT JOIN LATERAL (… ORDER BY ts DESC LIMIT 1)`로 붙인다. 고유 index `(equipment_code, ts)`를 타므로 telemetry 행 수와 상관없이 설비당 1행만 읽는다.
  - 오류: DB에 연결하지 못하거나 SQL이 실패하면 503 Problem Details. 화면은 이 응답과 network 오류를 같게 다룬다 (§7).
  - 진동·온도가 경고 수준인지는 이 응답에 넣지 않는다. 기준은 ingest의 Rule(§3)이 갖고 있고, 3주차 alarm 화면이 `alarm` table로 보여 준다 (기준을 두 곳에 두지 않기 위해).

### 장애·재시작
| 상황 | 동작 | 결과 |
|---|---|---|
| simulator warm 재시작 (평소) | 같은 `boot_id`의 online → 재공을 되돌리지 않고 dispatch만 다시 발행. 열린 비가동 구간은 그대로 둔다 | 재공은 line에 남아 끝까지 간다. 되돌림·재투입 없음. 고장 중이었으면 꺼진 시간도 비가동에 들어간다 |
| simulator cold start | 새 기동은 옛 `boot_id` 목록으로 투입하지 않음 → MES가 옛 기동 event를 먼저 처리 → 새 `boot_id` online → 재공을 `QUEUED`로 되돌려 목록 앞에 → 새 `boot_id`로 dispatch 재발행 → 투입 시작 | 재공은 같은 `unit_id`로 다시 투입. 초과 투입 없음 |
| simulator 재시작 + mes-api 정지·지연 | 새 기동은 새 `boot_id` dispatch가 올 때까지 투입하지 않는다 | line이 기다린다. 완성된 차를 다시 만들지 않는다 |
| mes-api 재시작 | persistent session이라 broker가 꺼진 동안의 message를 보관 → 다시 붙으면 차례로 처리 → dispatch 재발행 | 잃지 않음 |
| broker 재시작 (`persistence false`) | 보관 message·retained dispatch가 사라진다. gateway가 `simulator` online을 다시 발행 → mes-api가 dispatch 재발행 | broker가 꺼진 동안 event는 gateway가 다시 보낸다(D-20). mes-api queue에 남았던 것만 잃을 수 있다 → `reconcile`로 드러난다 |
| 같은 launch·unit 두 번 | 상태 표대로 무시 | 결과 같음 |
| DB 장애 | message 처리 실패 → 연결을 끊고 다시 붙어 persistent session으로 다시 받는다 (처리 성공 후에만 ack) | 잃지 않음. 처리 순서 유지 |
| gateway 재시작 | simulator는 그대로. dispatch를 retained로 다시 받아 넘긴다. simulator는 이번 기동에 투입한 차를 기억하므로 중복 투입 없음 | 영향 없음 |

- 한계: 옛 기동의 unit event가 새 `boot_id` online보다 **늦게** 도착하면(같은 연결이라 정상적으로는 없음), 이미 되돌려 다시 투입한 차가 두 번 만들어질 수 있다. mes-api는 두 번째 unit을 무시하고 경고 log를 남긴다.
- Paho의 수동 ack(`setManualAcks`)로 "처리 성공 후 ack"를 지킨다.

## 7. dashboard (D-31)

React + TypeScript (roadmap 기술 stack). 2주차 수직 slice에서는 **"line 현황" 화면 1개**만 만든다: 설비 8대의 지금 상태를 line 순서로 보여 준다.
실시간 연결(WebSocket/MQTT), alarm·OEE·MES 화면은 3주차에 따로 설계한다.

### 구성과 배포
- build: Vite. UI library·상태 관리 library는 쓰지 않는다 (화면 1개, CSS만). Node는 LTS(24), version은 구현 PR의 `package.json`·Dockerfile에 적는다.
- 배포: Docker multi-stage build — Node로 build한 정적 file을 nginx가 내보낸다. nginx가 `/api/`를 `http://mes-api:8080/api/`로 넘긴다 (reverse proxy).
  브라우저는 dashboard 주소 하나만 보므로 mes-api에 CORS(다른 origin 허용) 설정이 필요 없다.
- compose service `dashboard`, host port `127.0.0.1:3000:80` (`DASHBOARD_PORT`로 바꿀 수 있음). `docker-compose.prtest.yml`에서는 port를 열지 않는다.
- 개발할 때: `npm run dev`(Vite 개발 server)가 `/api`를 `MES_API_URL`(기본 `http://localhost:8080`)로 넘긴다. 사람의 compose mes-api를 그대로 쓴다.

### "line 현황" 화면
- 공정(차체·도장·의장)별로 묶어 line 순서로 설비 card 8개를 놓는다. card 하나에 다음을 보여 준다.
  - 설비 code·이름, **상태 표시**(아래 표), 작업지시 ID(`work_order_id`, 없으면 "-"), 진동 `mm/s`, 온도 `°C`, 전류 `A`, 마지막 cycle time과 기준 cycle(`nominal_cycle_s`), 누적 양품·불량.
  - 마지막 수신: `as_of − current.ts`를 "3초 전", "2분 전"처럼 (60초 미만은 초, 60분 미만은 분, 그 이상은 시간).
- 상태 표시는 색만으로 구분하지 않고 글자를 함께 쓴다.

| 조건 (위에서부터 먼저 맞는 것) | 글자 | 색 |
|---|---|---|
| `stale` (`current`가 `null` 포함) | 연결 끊김 | 회색 |
| `status = DOWN` | 고장 | 빨강 |
| `status = IDLE`, `idle_reason = STARVED` | 대기: 앞 공정 차 없음 | 노랑 |
| `status = IDLE`, `idle_reason = BLOCKED` | 대기: 뒤 공정 막힘 | 노랑 |
| `status = IDLE`, `idle_reason = NO_ORDER` | 대기: 작업지시 없음 | 노랑 |
| `status = IDLE`, 그 밖의 `idle_reason` | 대기 | 노랑 |
| `status = RUN` | 가동 | 초록 |
| 그 밖의 `status` (계약 밖 값) | 그 값 그대로 | 회색 |

- 시각은 브라우저의 지역 시간으로 보여 준다 (data는 UTC).

### 갱신과 장애 처리
- `GET /api/equipment`를 **2초마다** 부른다 (`VITE_POLL_INTERVAL_MS`, 기본 2000, build할 때 정해짐). 앞 요청이 끝난 뒤 2초를 기다려 다음 요청을 보낸다 (응답이 느려도 요청이 쌓이지 않는다). 요청 하나는 5초가 넘으면 끊는다.
- 실패(network 오류, 5초 초과, 200이 아닌 응답): 마지막으로 받은 화면을 그대로 두고 흐리게 한 뒤, 위에 "mes-api 응답 없음 — 마지막 성공 HH:MM:SS, N회 연속 실패" 띠를 띄운다. 처음부터 한 번도 받지 못했으면 card 대신 이 띠만 보인다.
  다음 요청이 성공하면 띠를 내리고 연속 실패 수를 0으로 되돌린다. 사람이 새로 고침할 필요가 없다.
- 장애마다 화면이 어떻게 보이는지:

| 장애 | 화면 |
|---|---|
| mes-api 정지·재시작, DB 정지 (503) | 위 띠. 복구되면 다음 요청에서 저절로 사라짐 |
| simulator·gateway·ingest 정지 | mes-api는 응답하므로 띠는 없고, 10초 뒤 모든 card가 "연결 끊김" |
| 설비 1대만 telemetry가 끊김 | 그 card만 "연결 끊김" |
| dashboard container 재시작 | 정적 file이라 상태가 없다. 새로 고침하면 그대로 |

### test
- 계산은 화면 code와 나눠 순수 함수로 두고 Vitest로 단위 test한다: 상태 표시 표의 각 행(우선순위 포함, `stale`이면 `DOWN`이어도 "연결 끊김"), 마지막 수신 표기의 경계(0초, 59초, 60초 → "1분 전", 3599초, 3600초 → "1시간 전"), 연속 실패 수(실패마다 1 증가, 성공하면 0).
- CI는 `dashboard/`에서 `npm ci` → `npm run typecheck`(`tsc --noEmit`) → `npm test`(Vitest)를 돌린다 (D-16에 더함). AGENTS.md의 commit 전 확인에도 이것을 더한다.
- 화면이 의도대로 읽히는지는 사람이 본다 (D-19 화면이 있는 PR).
