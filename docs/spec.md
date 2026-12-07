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

설비 상태: `RUN`(가동) / `IDLE`(대기, 자재 결품 등) / `DOWN`(고장 정지)

## 2. MQTT 토픽

| 토픽 | 발행자 | 주기 | retain | 설명 |
|---|---|---|---|---|
| `factory/{process}/{equipment}/telemetry` | simulator | 1초 | X | 설비 계측값 |
| `factory/{process}/{equipment}/status` | simulator | 상태 변경 시 | O | 현재 상태 |
| `factory/control` | 운영자/스크립트 | 이벤트 | X | 고장 주입·수리 명령 |
| `factory/alarms` | ingest | 이벤트 | X | Rule 알람 |

### telemetry payload
```json
{
  "ts": "2026-12-08T09:00:00.000+00:00",
  "equipment": "ASSY-02",
  "process": "ASSY",
  "status": "RUN",
  "cycle_time_s": 52.3,
  "vibration_mm_s": 2.61,
  "current_a": 12.4,
  "temperature_c": 36.2,
  "good_total": 120,
  "ng_total": 2
}
```
- `cycle_time_s`: 마지막으로 완료한 1대의 사이클타임(아직 없으면 null)
- `good_total`, `ng_total`: 시뮬레이터 시작 이후 누적 수량 (구간 생산량은 차분으로 계산)

### control payload
```json
{"command": "fault", "equipment": "ASSY-02"}
{"command": "repair", "equipment": "ASSY-02"}
```
`fault`는 베어링 열화를 시작시킨다: 진동이 시뮬레이션 시간 1800초(`FAULT_DURATION_S`)에 걸쳐
약 13 mm/s까지 증가한 뒤 `DOWN`. 기본 `SIM_SPEED=10`이면 실제로는 약 3분이 걸린다.
`repair`는 설비를 정상 상태(`RUN`, 열화 0)로 되돌린다.

### alarm payload
```json
{"ts": "...", "equipment": "ASSY-02", "level": "WARN", "rule": "vibration_warn",
 "message": "진동 경고 (ISO 10816 Zone C)", "value": 7.4}
```

## 3. Rule 알람 (ingest)

| rule | 조건 | level |
|---|---|---|
| vibration_warn | vibration_mm_s > 7.1 | WARN |
| vibration_critical | vibration_mm_s > 11.2 | CRITICAL |
| temperature_warn | temperature_c > 70 | WARN |
| equipment_down | status == DOWN | CRITICAL |

같은 설비·같은 rule은 60초 안에 다시 발생시키지 않는다(cooldown).
PHM(3주차)의 목표는 **이 Rule 알람보다 먼저** 이상을 감지하는 것이다.

## 4. DB 스키마

`db/init/001_schema.sql` 참고. 요약:
- 기준정보: `process`, `equipment`
- 시계열: `telemetry` (TimescaleDB hypertable)
- 이벤트: `alarm`
- MES(2주차): `production_plan`, `work_order`, `defect`, `downtime`

## 5. 모듈 소유

일정과 전체 기획은 `docs/roadmap.md` 참고.

| 모듈 | 폴더 | 언어 | 상태 |
|---|---|---|---|
| 라인 시뮬레이터 | `simulator/` | Python | 1주차 완료 (OPC UA 서버 추가 예정) |
| OPC UA 게이트웨이 | `gateway/` | Python | 1주차 남음 |
| 수집·Rule 엔진 | `ingest/` | Python | 1주차 완료 (UNS 토픽 전환 예정) |
| MES API | `mes-api/` | Java 21 + Spring Boot | 2주차 |
| 대시보드 | `dashboard/` | React + TS | 3주차 |
| PHM | `phm/` | Python | 3주차 |
| SD Brain-lite | `brain/` | Python | 4주차 |
