# OPC UA 연결과 gateway 정리 (PR #31, 2026-12-09)

PR #31(OPC UA server·gateway 설계, D-20)을 검토하며 나눈 설명을 공부용으로 정리했다.
명세의 원본은 `docs/spec.md` §2 "OPC UA 연결과 gateway"이고, 이 문서는 그것을 쉽게 풀어 쓴 것이다.

## 1. 구조: 무엇이 바뀌나

지금은 simulator가 MQTT broker에 직접 붙어 계측값을 보낸다.
```
simulator ──MQTT──▶ Mosquitto ──▶ ingest
```
바뀐 뒤에는 simulator가 OPC UA server만 열고, gateway가 OPC UA와 MQTT 사이를 잇는다.
```
simulator(OPC UA server) ◀──OPC UA──▶ gateway ◀──MQTT──▶ Mosquitto ◀──▶ ingest
```

- 실제 공장의 설비(PLC)는 MQTT보다 OPC UA로 통신한다. 설비 안의 값을 "tag(변수)"로 열어 둔다.
  - 설비 = **OPC UA server**: "진동값은 여기, 온도는 여기"라고 값을 열어 둔다.
  - gateway = **OPC UA client**: 설비에 접속해 값을 읽거나 바뀌면 알려 달라고 등록(구독)한다.
- 설비는 동시 접속 수가 적어서 gateway 하나만 붙고, 받은 값을 MQTT로 뿌린다. 나머지(ingest, dashboard, PHM)는 MQTT에서 받는다 (D-5).

| OPC UA 동작 | 뜻 | 이 project에서 |
|---|---|---|
| Read / 구독 | 값을 읽음 / 바뀌면 알림 받기 | 계측값, 실적 번호 |
| method 호출 | server의 함수를 실행 요청 | 고장 주입, 작업지시 전달, 실적 가져오기 |

## 2. "simulator → gateway로 바뀐다"의 뜻

**MQTT에 message를 올리는 주체**가 바뀐다는 뜻이다.

| | 지금 | 바뀐 뒤 |
|---|---|---|
| MQTT에 계측값 올리기 | simulator | gateway |
| cmd·dispatch 받기 | simulator | gateway가 받아 OPC UA로 simulator에 전달 |
| simulator가 MQTT에 접속하나 | 예 | 아니오 |

- topic과 message 형식은 그대로라 ingest는 바꿀 것이 없다. `ts`·`seq`·`unit_id`도 여전히 simulator가 만든다.
- 달라지는 것: `sys/connection/simulator`(연결 상태)는 simulator가 MQTT에 없으니 gateway가 대신 발행한다.
  뜻은 "gateway가 simulator와 OPC UA로 연결돼 있는가"다.

## 3. LineController

OPC UA server 안의 구조(주소 공간)는 folder tree와 같다.
```
Plant1
├─ LineController          line 전체를 관리하는 제어기 (현장의 line PLC 역할)
├─ Body/Line1/BODY-01 …    설비별 값
├─ Paint/Line1/PAINT-01 …
└─ Assy/Line1/ASSY-01 …
```
설비 하나에 속하지 않는 line 전체의 일을 둔다.

| 항목 | 하는 일 |
|---|---|
| `BootId` | simulator 기동 ID. 바뀌면 gateway가 "재시작했구나"를 안다 |
| `UnitSeq` | 지금까지 생긴 실적 event 번호. 늘어나면 새 실적이 있다 |
| `ApplyDispatch(...)` | 작업지시 대기열을 받는 method |
| `FetchUnits(After)` | "After번 이후 실적을 달라"고 꺼내 가는 method |

## 4. 계측값(telemetry)

설비 객체(예 ASSY-02) 안에 telemetry field와 1:1인 변수 12개가 있다 (`Seq`, `Ts`, `Status`, `VibrationMmS` …).
simulator는 1초(tick)마다 12개를 새 값으로 바꾸고 `Seq`를 1 올린다.

gateway가 가져오는 방법:
1. 각 설비의 **`Seq`만 구독**한다.
2. Seq가 바뀌었다는 알림이 오면 그 설비의 **12개를 한 번에 읽는다(Read)**.
3. 지금과 같은 telemetry JSON을 만들어 MQTT로 보낸다.

12개를 각각 구독하지 않는 이유: 알림이 따로 와서 **다른 시각의 값이 한 message에 섞일** 수 있다
(09:00:01의 진동 + 09:00:02의 온도). 그래서
- "바뀌었다" 신호 하나를 받고 한 번에 읽는다.
- simulator는 한 tick의 12개를 쓰는 도중 다른 요청을 처리하지 않는다 → 읽은 값은 항상 같은 tick.

중복·누락:
- 같은 Seq를 두 번 읽으면 gateway가 이미 보낸 번호라 보내지 않는다.
- 읽는 사이 tick이 넘어가 1234 → 1236이 되면 1235가 빠진다. ingest의 seq 누락 경고로 드러난다.

## 5. unit, cmd, dispatch

| 종류 | 방향 | 성격 | 끊겼을 때 |
|---|---|---|---|
| telemetry | 설비 → MQTT | 1초마다 계측값 | 빠지면 그대로 (누락 경고) |
| unit | 설비 → MQTT | 실적 event | 보관함에서 다시 꺼내 옴 (잃지 않음) |
| cmd | MQTT → 설비 | 명령 | 버림 (늦은 실행 방지) |
| dispatch | MQTT → 설비 | 상태 | 마지막 것을 기억했다가 다시 넘김 |

- **unit (실적)**: 차 1대가 완성·불량으로 line을 떠날 때 1건. 하나 빠지면 MES 생산 대수가 틀려서 계측값보다 중요하다.
  1. simulator는 실적마다 번호를 붙여 최근 1000건을 보관한다.
  2. gateway는 "몇 번까지 확실히 보냈나"를 기억하고 `FetchUnits(그 번호)`로 새 것을 가져온다.
  3. broker가 받았다고 확인(PUBACK)한 것까지만 "보냈음"으로 올린다.
  4. 두 번 보낼 수는 있지만 ingest가 `unit_id`로 중복을 거른다.
- **cmd (고장 주입·수리)**: CLI → MQTT → gateway → `InjectFault()`/`Repair()` 호출.
  OPC UA가 끊겨 있으면 쌓지 않고 버린다. 10분 뒤에 고장이 실행되면 운영자가 예상하지 못한다.
- **dispatch (작업지시)**: "AVANTE 100대, 그다음 SONATA 50대" 같은 대기열 **전체**. 명령이 아니라 상태라 여러 번 넘겨도 결과가 같다.
  gateway가 마지막 것을 기억해 두고 OPC UA에 다시 붙을 때마다 다시 넘긴다. broker 재시작으로 message가 사라져도 기억한 것은 지우지 않는다.

## 6. 기동 대기를 10초로 늘린 이유

> 2주차 차 1대 단위 투입(D-21)에서 기동 대기는 없어지고 **기동 handshake**로 바뀌었다: simulator는 dispatch의 `boot_id`가 자기 `BootId`와 같을 때만 투입한다 (`simulator/README.md` "투입 순서"). 아래는 그 전의 기록이다.

기동 대기(`SIM_DISPATCH_GRACE_S`)는 simulator가 켜진 직후 차를 바로 투입하지 않고 기다리는 시간이다.
재시작하면 line 안 재공이 사라지는데, broker에 남은 작업지시는 오래된 값일 수 있다 (100대 중 60대를 만들었는데 "100대 남음").
기다리는 동안 MES가 "simulator가 켜졌다"를 보고 최신 값("40대 남음")을 다시 보내면 그것으로 투입한다.

gateway가 생기면 거칠 단계가 늘어난다.
```
simulator 기동 (대기 시작)
 → OPC UA server 준비             (약 0.5~1초)
 → gateway 재연결              (최대 1초 간격)
 → 기억한 작업지시 전달
 → "simulator online" 발행
 → MES가 최신 작업지시 재발행
 → gateway가 받아 simulator에 전달   ← 여기까지 대기 안에 끝나야 함
```
5초는 빠듯해서 10초로 늘렸다 (사람 결정, 2026-12-09). 단점은 재시작 후 첫 투입이 5초 늦어지는 것뿐이다. 실제 걸린 시간은 구현 PR의 Docker 확인에서 잰다.

## 7. 실적 전달: handshake와 OPC UA event 중 무엇을 많이 쓰나

**질문의 두 선택지는 둘 다 OPC UA 위에서 동작한다.** 차이는 OPC UA의 어떤 기능으로 실적을 넘기느냐다.
- handshake: 변수(tag)·method로 "data 있음 → 읽음 → 확인" 순서를 주고받는다.
- OPC UA event: server가 event를 쏘고 구독한 client가 받는다.

실무에서 많이 쓰는 쪽 (AI 조사, 통계 아님. vendor 문서·현장 사례 기준):
- **생산 실적·품질 data처럼 잃으면 안 되는 data는 handshake가 흔하다.**
  - 전형적인 방식: PLC가 data를 쓰고 `DATA_READY`를 켠다 → MES가 읽고 확인 신호를 쓴다 → PLC가 다음 data를 준비한다.
  - 현장 조언: 한 신호(tag)는 한쪽만 쓴다. bit 대신 계속 늘어나는 번호를 확인 신호로 쓰면 꺼짐·켜짐 timing 문제를 피한다.
    → 우리 설계의 `UnitSeq` + `FetchUnits(After)`가 이 "늘어나는 번호" 방식이다.
  - OPC Foundation의 companion spec(OPC 40100)에도 "server가 정보를 올림 → client가 받았다고 확인 → server가 지움"의 확인 model이 있다.
- **OPC UA event(Alarms & Conditions)는 주로 alarm·상태 변화 통보에 쓴다.** 끊긴 동안의 event는 이력(History) 기능을 따로 붙여야 되찾는다.
- 참고: Siemens S7-1500처럼 OPC UA server가 "일관된 읽기" 기능을 제공하면 수동 handshake 없이 읽기도 한다 (제품별 기능).

**결론 (사람 결정, 2026-12-09): handshake(`FetchUnits`) 방식으로 간다.** 잃으면 안 되는 실적에 맞고, 현장에서 흔한 구조라 면접에서 설명하기 좋다.
OPC UA event + 이력 조회는 확장 후보로 둔다.

출처
- [MES–PLC handshaking methods (개인 blog)](https://tallrain.blogspot.com/2023/02/mes-plc-handshaking-methods-mes-in.html)
- [Inductive Automation forum: handshake 설계](https://forum.inductiveautomation.com/t/tag-provider-order-of-operations/101232.md)
- [OPC 40100 11.2 Client interaction](https://reference.opcfoundation.org/specs/OPC-40100-1/11.2)
- [Siemens OPC UA webinar 자료 (2020)](https://assets.new.siemens.com/siemens/assets/api/uuid:d01f17aa-551e-4f68-9c55-93c6689c00ce/siemens-opc-ua-webinar-27aug2020.pdf)

## 8. 보안 (사람 결정, 2026-12-09)

MVP는 보안 없음(익명)으로 하고 port 4840은 `127.0.0.1`에만 연다 (UaExpert 시연용).
인증서 기반 보안(SecurityPolicy, 사용자 인증)은 확장 track(설비연동)에서 한다.
