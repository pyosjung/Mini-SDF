# ingest — 수집기 (MQTT → DB, alarm)

> code를 읽지 않고 수집기가 무엇을 하는지 이해하기 위한 설명서다 (사람용).
> 정확한 계약은 [docs/spec.md](../docs/spec.md) §2·§3이 기준이다. 이 문서는 **지금 code가 실제로 하는 일**을 적는다.

## 한 줄 요약
simulator가 방송하는 설비 data와 차 1대 단위 실적 event를 받아 1초 단위로 묶어 DB에 저장하고, 기준을 넘으면 alarm을 낸다. DB가 죽어도 data를 disk에 잠시 맡겨 두었다가 나중에 넣는다.

## 1초 동안 하는 일
```
MQTT 수신 (계속)          main loop (1초마다)
──────────────          ─────────────────────────────────────
message 받기               ① 쌓인 message(설비 data·실적)를 한 묶음으로 꺼냄
JSON 확인                ② 일련번호(seq) 건너뜀 확인 → log
대기열에 넣기  ───────▶   ③ alarm 규칙 검사
                         ④ DB에 저장 (안 되면 disk에 맡김)
                         ⑤ 저장에 성공했으면 alarm 방송
```
받기와 저장을 다른 줄(thread)에서 하는 이유: DB가 느려도 message 받기가 막히지 않게 하려고.

## alarm 규칙 (`rules.py`)
| 규칙 | 조건 | 등급 | message |
|---|---|---|---|
| vibration_warn | 진동 > 7.1 mm/s | WARN | 진동 경고 (ISO 10816 Zone C) |
| vibration_critical | 진동 > 11.2 mm/s | CRITICAL | 진동 위험 (ISO 10816 Zone D) |
| temperature_warn | 온도 > 70℃ | WARN | 설비 온도 과열 |
| equipment_down | 상태 = DOWN | CRITICAL | 설비 정지 |

- 같은 설비·같은 규칙은 **60초에 한 번**만 alarm을 낸다. 1초마다 같은 alarm이 쏟아지는 것을 막기 위해서다.
- 진동 기준 7.1/11.2는 아직 '검토 중'(D-3)이다.

## DB가 죽었을 때 (`delivery.py`, `spool.py`)
DB에 못 넣은 묶음은 `spool/` folder에 file 하나로 맡긴다. DB가 살아나면 **오래된 것부터** 다시 넣고, 다 넣은 뒤에야 새 data를 바로 넣는다 (순서가 뒤섞이지 않게).

| 상황 | 처리 |
|---|---|
| DB 연결 끊김, 시작할 때부터 DB 없음 | 맡겨 두고 1초마다 다시 연결 시도 |
| DB가 살아남 | 맡긴 file을 한 번에 최대 50개씩 다시 넣음 |
| data 자체가 잘못돼 DB가 거절 | 계속 실패할 것이라 `.failed` file로 따로 빼 둠 (다시 시도 안 함, 사람이 확인) |
| folder가 한도(기본 500MB) 넘음 | `.failed` file부터, 그다음 가장 오래된 file부터 지움 (log 남김) |
| disk가 꽉 차 맡기지도 못함 | 그 묶음은 잃는다 (log 남김). 수집기는 멈추지 않음 |
| 같은 묶음이 두 번 들어감 | DB의 고유 key(설비 data: 설비+시각, 실적: 차 ID)로 중복은 무시됨 |

- file은 임시 이름으로 다 쓴 뒤 이름을 바꾼다. 쓰다가 꺼져도 반쯤 쓴 file이 남지 않는다.
- 다시 넣은 묶음의 alarm은 MQTT로 다시 방송하지 않는다 (이미 지난 alarm이라서). DB에는 들어간다.
- folder 한도를 지킬 때 방금 맡긴 묶음은 지우지 않는다 (그 하나만으로 한도를 넘어도 남긴다).

### 그래도 잃을 수 있는 경우 (남은 한계)
| 상황 | 잃는 양 | 이유 |
|---|---|---|
| ingest 자체가 갑자기 죽음 | 아직 DB에도 spool에도 못 쓴 최대 1초분 | memory에서 묶는 중이던 data라서 |
| ingest가 꺼져 있는 동안 | 꺼져 있던 시간 전체 | broker가 받는 쪽이 없는 message를 보관하지 않음 (persistent session 없음, telemetry는 QoS 0) |

둘 다 확장 track(무손실 수집)에서 보완한다. Docker로 확인한 과정: [docs/study/docker-test.md](../docs/study/docker-test.md)

## message 누락 감지 (`sequence.py`)
설비마다 마지막 `seq` 번호를 기억한다. 5 다음에 8이 오면 "6~7번 2개 누락"을 log로 남긴다. 번호가 작아지면 simulator가 다시 켜진 것으로 보고 새로 센다.

## 접속 상태 (`connection.py`)
- 켜질 때 `msdf/plant1/sys/connection/ingest`에 'online', 꺼질 때 'offline'을 보낸다. 갑자기 죽으면 broker가 'offline'을 대신 보낸다.
- 다른 program(예: simulator)의 online/offline도 받아서 log로 남긴다.

## 실적 event (`unit`)
차 1대가 line을 떠날 때(완성 또는 불량) simulator가 한 번 보낸다. ingest는 이것을 `production_unit` 표에 1행으로 넣는다.
- 작업지시별 실적은 이 표에서 작업지시 번호로 묶어 센다 (설비의 누적 수량 `good_total`이 아니라).
- 같은 차 ID가 두 번 오면(QoS 1 재전송, spool 재저장) 한 번만 저장된다.
- 필수 값이 빠졌거나 결과가 `GOOD`/`NG`가 아니면 버리고 log를 남긴다.
- 한계: ingest가 꺼져 있는 동안의 실적은 받지 못한다. 그때는 설비별 `good_total`·`ng_total` 차이와 비교해 빠진 수를 알 수 있다.

## 받는 것 / 보내는 것 (UNS topic)
| 방향 | topic | 내용 |
|---|---|---|
| 받음 | `msdf/plant1/+/line1/+/telemetry` | 설비 data (모든 공정·설비, QoS 0) |
| 받음 | `msdf/plant1/+/line1/+/unit` | 차 1대 실적 (QoS 1) |
| 받음 | `msdf/plant1/sys/connection/+` | 다른 program의 접속 상태 |
| 보냄 | `msdf/plant1/{영역}/line1/{설비}/alarm` | alarm (설비별 topic. 예 `msdf/plant1/assy/line1/ASSY-02/alarm`) |
| 보냄 | `msdf/plant1/sys/connection/ingest` | 자기 접속 상태 |

저장하는 표: `telemetry`(설비 data, 대기 이유·작업지시 포함), `alarm`(alarm), `production_unit`(실적). 표 설명은 [db/README.md](../db/README.md).

## 설정 (환경변수)
| 이름 | 기본값 | 뜻 |
|---|---|---|
| `DATABASE_URL` | (필수) | DB 주소 |
| `MQTT_HOST` / `MQTT_PORT` | localhost / 1883 | broker 주소 |
| `INGEST_FLUSH_S` | 1.0 | 몇 초마다 묶어서 저장할지 |
| `INGEST_SPOOL_DIR` | spool | 맡겨 둘 folder |
| `INGEST_SPOOL_MAX_MB` | 500 | 맡겨 둘 folder 한도 |

## file 지도
| file | 하는 일 | 직접 읽는다면 |
|---|---|---|
| `ingest/rules.py` | alarm 규칙과 60초 중복 방지. DB·MQTT를 모른다 | 가장 쉬움. 추천 |
| `ingest/sequence.py` | seq 누락 계산 | 짧음 |
| `ingest/topics.py` | UNS topic 이름, 받은 설비 data·실적 message 검사 | 짧음 |
| `ingest/connection.py` | 접속 상태 message 만들기·읽기 | 짧음 |
| `ingest/spool.py` | disk에 맡기기·꺼내기·한도 지키기 | 중간 |
| `ingest/delivery.py` | "DB로 바로 / 맡기기 / 따로 빼기" 결정 | 가장 어려움. 위 표를 먼저 볼 것 |
| `ingest/db.py` | DB에 한 묶음 저장 (설비 data·alarm·실적, 중복 무시) | SQL을 안다면 짧음 |
| `ingest/main.py` | 위를 모두 이어 붙이는 1초 loop | 전체 흐름 |
| `tests/` | file마다 test. `test_delivery.py`가 위 장애 표를 확인한다 | |
