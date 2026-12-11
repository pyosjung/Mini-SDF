# gateway — OPC UA ↔ MQTT 다리

> code를 읽지 않고 gateway가 무엇을 하는지 이해하기 위한 설명서다 (사람용).
> 정확한 계약(topic·payload·주소 공간)은 [docs/spec.md](../docs/spec.md) §2 "OPC UA 연결과 gateway"가 기준이다 (결정 D-20). 이 문서는 **지금 code가 실제로 하는 일**을 적는다.

## 한 줄 요약
simulator(OPC UA server)에 OPC UA client로 붙어 설비 값을 읽고, 그것을 UNS topic의 MQTT message로 내보낸다. 반대로 MQTT로 온 명령·작업지시를 OPC UA method로 simulator에 넘긴다.

```
simulator (OPC UA server) ◀──OPC UA──▶ gateway ◀──MQTT──▶ broker ◀──▶ ingest · 운영자 CLI · (mes-api, dashboard)
```
실제 공장에서 설비(PLC)는 OPC UA로 말하고, 위쪽 system은 MQTT로 듣는다. 그 사이를 잇는 것이 이 program이다.

## 무엇을 어디로 옮기나
| MQTT topic | 방향 | 어떻게 |
|---|---|---|
| `…/{설비}/telemetry` | OPC UA → MQTT | 설비의 `Seq`가 바뀌었다는 알림을 받으면, 그 설비의 변수 12개를 **한 번에** 읽어 message를 만든다 (QoS 0) |
| `…/{설비}/status` | OPC UA → MQTT | 위에서 읽은 상태·대기 이유가 직전에 보낸 것과 다를 때만 (QoS 1, retain). 그 순간의 `work_order_id`도 담는다 (MES가 비가동을 작업지시에 연결) |
| `…/{설비}/unit` | OPC UA → MQTT | `UnitSeq`가 바뀌면 `FetchUnits`로 새 event를 가져와 `kind`가 `unit`인 것을 보낸다 (QoS 1). 아래 "실적은 잃지 않는다" |
| `…/BODY-01/launch` | OPC UA → MQTT | 같은 `FetchUnits`에서 `kind`가 `launch`(투입 보고)인 것. 실적과 번호를 같이 쓰므로 한 차의 launch가 실적보다 먼저 나간다 |
| `…/{설비}/cmd` | MQTT → OPC UA | `fault` → `InjectFault()`, `repair` → `Repair()`. 받은 순서대로 |
| `msdf/plant1/mes/dispatch` | MQTT → OPC UA | 원문 그대로 `ApplyDispatch`로 넘긴다. 마지막 것을 기억한다. `units` 목록이 없는 message(빈 retained 삭제, 2주차 전 `orders` 형식)는 넘기지 않는다 |
| `msdf/plant1/sys/connection/gateway` | gateway 자신 | 접속하면 online. 갑자기 죽으면 broker가 대신 offline (Last Will) |
| `msdf/plant1/sys/connection/simulator` | gateway가 대신 | "gateway가 simulator에 붙어 있는가". 붙으면 online(`boot_id` 포함: MES가 simulator 재시작을 아는 값), 끊기거나 gateway가 정상 종료하면 offline |

- 설비 목록은 gateway가 따로 갖고 있지 않다. 붙을 때마다 `Plant1` 아래를 훑어 `Seq` 변수가 있는 것을 설비로 본다. 설비를 추가해도 gateway는 고칠 필요가 없다.
- 값은 바꾸지 않고 옮긴다. 시각(`Ts`)만 `2026-12-08T09:00:00.000+00:00` 형식의 글자로 바꾸고, 빈 값(Null)은 JSON `null`이 된다.
- 같은 `seq`는 두 번 보내지 않는다 (설비마다 직전에 보낸 번호보다 큰 것만). 읽는 사이에 1초가 지나 더 큰 번호를 읽으면 그것을 보내고, 건너뛴 번호는 ingest가 "누락"으로 알려 준다.

## 실적은 잃지 않는다 (simulator가 살아 있는 동안)
1. simulator는 투입(launch)·실적(unit) event마다 번호(`unit_seq`)와 종류(`kind`)를 붙여 최근 1000건을 기억한다. gateway는 보낼 때 이 둘을 뺀다.
2. gateway는 "broker가 받았다고 확인한(PUBACK) 마지막 번호" `acked`를 갖고 있다.
3. `FetchUnits(acked)`로 그 뒤의 것을 최대 100건 받아 보내고, broker가 확인한 만큼만 `acked`를 올린다. 더 없을 때까지 반복한다.
4. 다시 가져오는 때: `UnitSeq`가 바뀔 때, simulator에 새로 붙었을 때, MQTT에 다시 붙었을 때. 확인이 안 온 것은 1초 뒤 다시 시도한다.

- gateway를 다시 켜면 `acked`가 0이라 기억된 것을 처음부터 다시 보낸다. 겹치는 것은 ingest가 `unit_id`로 걸러 낸다 (최소 한 번 전달).
- 가져오려는데 앞 번호가 이미 buffer에서 밀려났으면 "N unit events were lost" 경고를 남긴다.
- 모르는 `kind`나 모르는 설비의 event는 경고 log만 남기고 건너뛴다 (뒤의 event를 막지 않게 `acked`는 올린다).

## 장애가 나면
재연결은 1초 간격으로 계속 시도한다.

| 상황 | gateway가 하는 일 | data |
|---|---|---|
| simulator 재시작 | `simulator` offline → 다시 붙음 → `BootId`가 바뀐 것을 보고 seq·status·`acked` 기준을 지움 → 기억한 dispatch를 넘김 → `simulator` online | line 안의 차와 못 보낸 실적은 사라진다. seq는 1부터 |
| gateway 재시작 | (simulator는 계속 생산) 켜지면 status 8개를 다시 보내고, 실적은 buffer에서 되찾고, retained dispatch를 다시 받아 넘긴다 | 꺼진 동안 telemetry는 빈다 (ingest seq 누락 경고) |
| OPC UA 연결만 끊김 | `simulator` offline → 다시 붙음. `BootId`가 같으면 기준을 그대로 둔다 | telemetry 빈 구간, 실적은 되찾는다 |
| MQTT 끊김 (broker 재시작 포함) | paho가 다시 붙으면 connection 2개를 다시 보내고, 다음 telemetry 때 status 8개를 모두 다시 보낸다 | 끊긴 동안 telemetry는 버린다. 실적은 다시 붙은 뒤 보낸다 |

- simulator에 붙어 있지 않을 때 온 명령(`cmd`)은 쌓지 않고 버린다. 늦게 도착한 고장 명령이 한참 뒤에 실행되면 안 되기 때문이다.
- dispatch는 마지막 것을 기억했다가 simulator에 새로 붙을 때마다 다시 넘긴다. broker가 재시작해 retained dispatch가 사라져도 기억한 것은 지우지 않는다. 대기열을 비우는 것은 `units`가 빈 dispatch를 받았을 때뿐이다.
- simulator가 재시작될 때 asyncua library가 `Publish iteration crashed` 오류 log(Traceback)를 한 번 남긴다. 끊긴 연결로 보내던 요청이 실패한 것이고, gateway는 이어서 다시 붙는다.

## 설정 (환경변수)
| 이름 | 기본값 | 뜻 |
|---|---|---|
| `OPCUA_URL` | opc.tcp://localhost:4840/msdf/ | simulator OPC UA server (compose에서는 `opc.tcp://simulator:4840/msdf/`) |
| `MQTT_HOST` / `MQTT_PORT` | localhost / 1883 | broker 주소 |
| `GATEWAY_RECONNECT_S` | 1.0 | OPC UA 재연결 간격 (초) |

## file 지도
| file | 하는 일 | 직접 읽는다면 |
|---|---|---|
| `gateway/payloads.py` | 읽은 값 → telemetry·status payload, cmd 해석, 투입·실적 event 처리(`kind` → topic). 통신을 모른다 | 가장 쉬움 |
| `gateway/state.py` | 설비별 직전 seq·status, `acked`, `BootId`가 바뀌면 초기화. 통신을 모른다 | 위 "장애가 나면" 표와 같이 보기 |
| `gateway/topics.py` | UNS topic 이름 | 짧음 |
| `gateway/opcua.py` | OPC UA session: 설비 찾기(browse), 한 번에 읽기, method 부르기 | 중간 |
| `gateway/bridge.py` | 전달 규칙과 재연결 (이 module의 핵심). OPC UA·MQTT 양쪽을 잇는다 | `_run_session()`부터 |
| `gateway/main.py` | paho(MQTT) 연결, 종료 처리 | 짧음 |
| `tests/` | `test_payloads.py`·`test_state.py`(순수 logic), `test_bridge.py`(같은 process에 띄운 가짜 OPC UA server `fake_simulator.py`로 전달·재시작 확인) | 무엇을 보장하는지 목록으로 보기 좋음 |

동시성: OPC UA는 asyncio로 다루고, MQTT library(paho)는 자기 thread에서 돈다. paho가 받은 message는 asyncio 쪽 대기열로 넘기기만 하고, 실제 처리는 모두 asyncio 한 곳에서 한다.
