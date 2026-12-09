# Docker 작동 test 정리 (PR #1, 2026-12-08)

PR #1(ingest 수집 신뢰성)을 merge하기 전에 사람이 직접 한 작동 test를 공부용으로 정리했다.
AI도 다음 작동 test 절차를 만들 때 이 문서를 참고한다.

## 1. 기본 개념

| 용어 | 뜻 | 이 project에서 |
|---|---|---|
| image | program + 실행 환경을 묶은 설치본 | `timescale/timescaledb`, `eclipse-mosquitto`, 그리고 `simulator/`·`ingest/` folder의 Dockerfile로 만든 image |
| container | image를 실행한 것 (작은 가상 PC 하나) | db, mqtt, simulator, ingest 4개 |
| Docker Compose | 여러 container를 `docker-compose.yml` 하나로 한꺼번에 띄우는 도구 | `docker compose up` 한 번으로 4개 실행 |
| service | compose file 안의 container 이름 | 명령에서 `docker compose stop db`처럼 이 이름을 쓴다 |
| volume | container를 지워도 남는 저장 공간 | `dbdata`(DB file), `ingest-spool`(DB 장애 때 보관 file) |

data 흐름: `simulator --MQTT--> mqtt(broker) --> ingest --> db(TimescaleDB)`

## 2. Docker Desktop을 켰는데 왜 terminal로 실행하나

- **Docker Desktop은 engine을 켜 두는 program이다.** 실제 일을 하는 Docker engine은 화면 없이 뒤에서 돈다. Desktop은 그 engine을 켜고, 실행 중인 container를 보여 주는 창이다. engine이 켜져 있어야 terminal 명령이 동작한다.
- **`docker compose`는 terminal 명령이다.** Desktop 화면에도 시작·정지 button은 있지만 아래 일들은 명령으로만 하거나, 명령이 훨씬 편하다.
  - `--build`: 바뀐 code로 image를 다시 만들기
  - `down -v`: volume까지 지워 DB를 새 schema로 다시 만들기
  - `exec`: container 안에서 명령 실행하기 (`ls /data/spool`, `psql`, `mosquitto_sub`)
  - `kill`: 장애처럼 강제로 죽이기 (`stop`은 정상 종료라서 장애 상황과 다르다)
- **기록·재현이 된다.** 명령은 PR 본문이나 문서에 그대로 적어 두면 누구나 같은 순서로 다시 할 수 있다. button click은 남기기 어렵다. 나중에 GitHub Actions(CI)에서 자동으로 돌릴 때도 같은 명령을 쓴다.
- Desktop은 **확인용**으로 쓰면 좋다. Containers 화면에서 4개가 초록색(Running)인지, container를 누르면 log가 보인다.

## 3. terminal을 3개 연 이유

| terminal | 명령 | 하는 일 |
|---|---|---|
| ① 조작 | `stop`, `kill`, `start`, `exec ... ls`, `psql` | 장애를 일으키고 결과를 확인 |
| ② ingest log | `docker compose logs -f ingest` | ingest가 지금 무슨 일을 하는지 계속 출력 |
| ③ 연결 상태 | `docker compose exec mqtt mosquitto_sub -t 'msdf/plant1/sys/connection/#' -v` | 누가 online/offline인지 계속 출력 |

- `logs -f`와 `mosquitto_sub`는 **끝나지 않는 명령**이다. 계속 화면에 출력하며 기다리므로, 그 terminal에서는 다른 명령을 칠 수 없다. 그래서 따로 띄운다.
- ①에서 장애를 일으킨 **바로 그 순간** ②·③에 어떤 반응이 나오는지 나란히 보는 것이 이 test의 핵심이다. 하나의 terminal로 하면 원인과 결과를 동시에 볼 수 없다.
- 실제 현장에서도 "log 창 + monitoring 창 + 작업 창"을 나눠 두고 장애 대응을 한다.

## 4. 단계별로 무엇을 확인했나

PowerShell 5.1에는 `&&`가 없으므로 명령을 한 줄씩 실행한다.

| 단계 | 명령 (terminal ①) | 기대 결과 | 확인하는 설계 |
|---|---|---|---|
| 1. 새로 띄우기 | `docker compose down -v` → `docker compose up --build -d` → `docker compose ps` | 4개 모두 running | schema가 바뀌어 DB를 새로 만들어야 함. `db/init/`의 SQL은 DB volume이 비어 있을 때 **최초 1회만** 실행되기 때문에 `-v`로 volume을 지운다 |
| 2. 연결 상태 | ③에서 구독 | simulator, ingest가 `"online": true` | LWT(Last Will): client가 접속할 때 "내가 죽으면 이 message를 보내 달라"고 broker에 맡겨 둔다 |
| 3. DB 장애 | `docker compose stop db` | ②에 `DB write failed, spooled N rows`, `exec ingest ls /data/spool`에 `.jsonl` file | DB에 못 쓴 data를 버리지 않고 spool file로 disk에 보관 (D-7) |
| 4. ingest도 죽음 + 복구 | `kill ingest` → `start db` → `start ingest` | ②에 `replayed N rows ... from spool`, spool folder가 비어 있음 | spool은 volume(disk)에 있어서 ingest가 죽어도 남는다. 재시작 후 DB가 살아 있으면 오래된 file부터 다시 저장 |
| 5. 빈 구간 확인 | `psql`로 10초 단위 행 수 조회 | DB가 꺼져 있던 구간도 행 수가 비슷 | 재전송이 실제로 빈 곳을 채웠는지 data로 확인. ingest가 죽어 있던 몇 초는 MQTT QoS 0이라 빠질 수 있음 (감수하기로 한 부분) |
| 6. simulator 장애 | `docker compose kill simulator` | ③에 `"online": false`, ②에 `client simulator OFFLINE` | `kill`은 정상 종료 인사 없이 끊기므로 broker가 맡겨 둔 LWT를 대신 보낸다 |
| 7. simulator 재시작 | `docker compose start simulator` | 누락 경고 없음 | 재시작하면 seq가 1부터 다시 시작한다. 이를 data 누락으로 착각하지 않는지 확인 |

결과: 사람이 작동 test를 한 뒤 PR #1을 merge했다 (merge commit `58af66e`).

## 5. 자주 쓰는 명령 정리

```powershell
docker compose ps                    # 상태 보기
docker compose logs -f <service>       # log 계속 보기 (Ctrl + C로 멈춤)
docker compose exec <service> <명령>   # container 안에서 명령 실행
docker compose stop <service>          # 정상 종료
docker compose kill <service>          # 강제 종료 (장애 흉내)
docker compose start <service>         # 다시 시작
docker compose down                  # 전체 정리, data(volume)는 남김
docker compose down -v               # 전체 정리 + data까지 삭제
```

## 6. 다시 볼 질문 (스스로 답해 보기)

- `stop`과 `kill`의 차이는? 6단계에서 왜 `kill`을 썼나?
- spool을 container 안 일반 folder가 아니라 volume에 둔 이유는?
- `down`과 `down -v` 중 어떤 걸 언제 쓰나? schema가 바뀌었을 때 `-v`가 필요한 이유는?
- ingest가 죽어 있는 동안 들어온 MQTT message는 왜 사라지나? 이를 막으려면? (hint: `docs/roadmap.md` 확장 track "무손실 수집")
