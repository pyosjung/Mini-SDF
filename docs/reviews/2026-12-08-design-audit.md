# 2026-12-08 기획·설계 점검 (Codex) — 정리

> 작업 memo: [codex-design-audit.md](../tasks/codex-design-audit.md). 점검 대상: main `8bc86a0`, LLM wiki 계획([2026-12-08-llm-wiki-검토.md](../sessions/2026-12-08-llm-wiki-검토.md)) 포함.
> Codex는 읽기 전용으로 점검했고, Claude가 근거(file·줄)를 직접 확인한 뒤 분류했다. 결정은 사람이 한다.
> 분류: **동의**(Claude가 해당 작업 때 반영) / **반론**(이유) / **사람 결정 필요**.

## 요약
| # | 심각도 | 지적 | 분류 | 반영할 곳 |
|---|---|---|---|---|
| 1 | 높음 | UNS 전환에서 제어·alarm·연결 topic 계약이 빠짐 | 동의 | UNS 설계 PR |
| 2 | 높음 | OPC UA 재연결 후 중복·새 sample 구분 계약 없음, LWT 시각 의미 | 동의 | OPC UA gateway 설계 PR |
| 3 | 높음 | MES 작업지시별 실적의 원천이 정의되지 않음 | **사람 결정 필요** | spec.md (MES API 명세 전) |
| 4 | 중간 | wiki 작업의 일정·연기 기준이 없음 | **사람 결정 필요** | roadmap.md |
| 5 | 중간 | wiki glossary와 spec의 역할 충돌 | 동의 | wiki 설계 PR |
| 6 | 중간 | 검토 중인 D-3 진동 기준을 alarm에 ISO 등급으로 표시 | 동의 + **사람 결정 필요** | rules.py 문구, D-3 |
| 7 | 중간 | 수집 보호 범위·검증 상태가 문서마다 다름 | 동의 | spec·decisions·overview 정정 PR |
| 8 | 중간 | PHM 조기 감지의 합격 기준 없음 | 동의 | PHM 설계 PR (3주차) |
| 9 | 중간 | brain wiki 비교 실험의 판정 기준 없음 | 동의 | wiki·brain 설계 PR |
| 10 | 중간 | dashboard OEE·alarm 이력의 data 경로가 없음 | **사람 결정 필요** (OEE 범위) | roadmap·spec |

반론은 없다. 높음 3건 중 2건은 다음 [복잡] 작업(UNS, gateway) 설계 PR에서 바로 다룬다.

---

## 1. 높음 — UNS 전환에서 제어·alarm·연결 topic의 계약이 빠져 있다 → 동의
- **Codex 요지**: spec §2는 topic 5종을 모두 함께 전환한다고 하지만, roadmap의 UNS 경로 예시는 `telemetry|status`만 있다. 제어 명령 수신자, alarm·연결 상태의 새 주소, 구 topic에 남은 retained message 정리가 비어 있다.
- **확인**: [spec.md](../spec.md) §2 28–36줄, [roadmap.md](../roadmap.md) 36–39줄 — 맞다.
- **Claude 의견**: UNS 설계 PR에서 다섯 topic 모두의 새 경로·발행자·구독자·QoS·retain을 표로 확정한다. 다음도 포함한다.
  - 영역(`assy`, 소문자)과 설비 code(`ASSY-02`, 대문자)의 mapping 규칙
  - 직접 MQTT 단계와 gateway 도입 단계에서 발행자가 어떻게 바뀌는지
  - 구 topic retained message 삭제(빈 payload를 retain으로 발행) 절차를 Docker 검증 항목에 추가

## 2. 높음 — OPC UA 재연결 후 새 sample과 중복을 구분할 계약이 없다 → 동의
- **Codex 요지**: gateway가 재연결 뒤 같은 sample에 새 ts를 붙이면 `(equipment_code, ts)` 고유 index로 중복을 막지 못한다. MQTT가 살아 있어도 OPC UA 쪽이 멈출 수 있다. LWT payload의 ts는 등록(접속) 시각이라 끊긴 시각이 아니다.
- **확인**: [simulator/simulator/main.py](../../simulator/simulator/main.py) 55–58줄 `will_set(... datetime.now(...))`는 접속 시각을 담는다 — 맞다. D-5(56–63줄)는 node 탐색·UNS 수신까지만 확인 절차로 적었다.
- **Claude 의견**: gateway 설계 PR에서 다음을 정한다.
  - ts·seq를 만드는 쪽: simulator(OPC UA server)가 만들고 gateway는 그대로 전달한다 (OPC UA SourceTimestamp 사용). 이렇게 하면 재연결 후 다시 받은 값은 같은 ts라서 기존 고유 index로 걸러진다.
  - node ID·type·단위, 한 sample의 경계(여러 node를 한 묶음으로 읽는 방법)
  - OPC UA 단절을 알리는 방법(gateway가 연결 topic에 상류 상태를 함께 발행할지)과 오래된 값 표시
  - LWT의 ts는 "접속 시각"이라고 spec에 명시하고, 끊긴 시각은 ingest가 받은 시각으로 기록한다.
  - 중복·역순·시계 역행 scenario를 단위 test와 Docker 검증에 넣는다.

## 3. 높음 — MES 작업지시별 실적의 원천이 정의되지 않았다 → 사람 결정 필요
- **Codex 요지**: 2주차에 실적 API·집계를 하는데, telemetry에는 작업지시 ID가 없고 누적 수량은 simulator 시작 기준이다. 설비별 수량을 합쳐 line 완성차나 작업지시별 실적으로 볼 근거가 없다. 작업지시 상태 전이가 2주차와 확장 track에 모두 나온다.
- **확인**: [db/init/001_schema.sql](../../db/init/001_schema.sql) 시계열 table에 작업지시 column 없음, roadmap 작업 배정 80줄도 "API 형식은 아직 없다"고 적음 — 맞다.
- **결정할 것**: 실적을 어디서 만들까
  - **(A) 추천: 계측 기반 자동 집계** — line 마지막 설비(검사 공정)의 양품·불량 count 증가분을, 그 시간대에 `RUNNING`인 작업지시에 귀속한다. 한 line에 동시에 진행 중인 작업지시는 1개로 제한하고, counter가 작아지면(재시작) 그 지점부터 다시 센다. MES와 설비 연동을 함께 보여 줄 수 있어 portfolio 목적에 맞다.
  - (B) API로 수동 입력 — 단순하지만 설비 data와 MES가 연결되지 않는다.
  - (C) simulator가 작업지시 ID를 받아 telemetry에 싣는다 — 가장 정확하지만 payload 변경과 제어 경로가 늘어 2주차 일정이 빠듯하다.
- 정해지면 MVP에서 지원할 상태 전이(예: `PLANNED → RUNNING → DONE`)와 함께 spec.md에 먼저 반영하고, 그 뒤 CRUD를 Codex에 넘긴다.

## 4. 중간 — wiki 작업의 일정과 연기 기준이 비어 있다 → 사람 결정 필요
- **Codex 요지**: 1주차 작업(UNS·OPC UA·통합 검증)이 남았는데 session 기록은 wiki 설계·구현도 다음 할 일로 올렸다. 4주차에 brain 비교 실험이 추가되지만 CI·review 자동화·시연 일정은 그대로다.
- **결정할 것**: wiki를 언제 할까
  - **추천**: 1주차 완료 기준을 "UNS + OPC UA gateway + 복구 검증"으로 고정하고, wiki는 **brain에 필요한 최소 용어집만** 4주차 brain 작업 안에 넣는다. domain note 추가, `docs/study/` 이관, Codex review 대응 자동화는 일정이 밀리면 가장 먼저 미루는 항목으로 roadmap에 적는다.
  - 대안: wiki 설계 PR을 지금 먼저 연다 — 1주차가 더 밀린다.

## 5. 중간 — wiki 작성 기준과 brain용 용어집의 역할이 충돌한다 → 동의
- **Codex 요지**: wiki 계획의 판별 기준("이 project를 지워도 맞는 내용이면 wiki")에 따르면 table·column·계산식은 spec 몫인데, glossary에 적기로 해 정의가 두 곳으로 갈린다. project 전용인 Docker 검증 기록을 wiki로 옮기는 것도 기준과 맞지 않고, overview의 link 갱신이 이관 목록에 없다.
- **Claude 의견**: 맞다. wiki 설계 PR에서 고친다.
  - 지표 정의·계산식·data 계약의 원본은 spec.md에 둔다. glossary에는 업무 동의어("가동률"="availability")와 spec 절 link만 둔다.
  - `docs/study/docker-test.md`는 project 전용이므로 wiki로 옮기지 않는다 (옮긴다면 같은 PR에서 overview link도 고친다).

## 6. 중간 — '검토 중'인 D-3 진동 기준이 alarm에는 ISO 등급으로 표시된다 → 동의 + 사람 결정 필요
- **Codex 요지**: D-3은 표준 원문·설비 등급을 확인하지 않았다고 적었는데, 실제 alarm message는 "ISO 10816 Zone C/D"라고 표시한다. 온도 70°C의 근거도 없다. PHM이 이 Rule을 비교 기준으로 쓴다.
- **확인**: [ingest/ingest/rules.py](../../ingest/ingest/rules.py) 51–53줄 — 맞다.
- **Claude 의견**: 확정 전까지 alarm 문구를 "진동 경고 (임시 기준 7.1 mm/s)"처럼 바꾸고, 온도 70°C도 "임시"로 decisions에 근거를 남긴다 (작은 수정이라 [단순]으로 Codex에 넘길 수 있다). PHM 평가에는 사용한 Rule version을 기록한다.
- **결정할 것**: 이미 사람 할 일에 있는 "ISO 10816 원문 확인 후 D-3 확정 여부". 확인 전까지 문구를 '임시'로 바꿀지.

## 7. 중간 — 수집 보호 범위와 검증 상태가 문서마다 다르다 → 동의
- **Codex 요지와 확인**
  - [overview.md](../overview.md) 83줄 "최대 1초분 유실"은 이미 받은 미저장 queue만 말한다. [docker-test.md](../study/docker-test.md) 단계 5는 ingest가 꺼진 동안 QoS 0 message가 빠질 수 있다고 적었다 — 맞다. 독자에게 두 한계가 하나로 읽힌다.
  - D-9(92–97줄)는 '확정'인데 확인 방법이 "Docker에서 확인 (예정)"이다. 실제로는 PR #1 작동 test 단계 6에서 확인됐다 — 맞다.
  - spec §3 95줄은 "가장 오래된 file부터 버린다"인데, [spool.py](../../ingest/ingest/spool.py) 95–107줄은 `.failed` file을 먼저 지우고, 방금 저장한 묶음은 상한을 넘어도 남긴다 — 맞다. 구현 쪽이 합리적이므로 spec을 구현에 맞춘다.
- **Claude 의견**: Claude가 쓴 문서의 불일치다. 정정 PR 하나로 spec §3, D-7·D-9 확인 결과, overview 한계 문단을 맞춘다. ai-log에 "Codex 설계 점검으로 발견"으로 남긴다 (session 정리 때).

## 8. 중간 — PHM의 조기 감지 목표에 재현 가능한 합격 기준이 없다 → 동의
- **Codex 요지**: overview는 "첫 진동 WARN보다 먼저"를 목표로 하는데 spec은 Rule alarm 전체를 가리킨다. 오탐을 함께 재지 않으면 "자주 일찍 울리는" model도 목표를 통과한다.
- **Claude 의견**: PHM 설계 PR(3주차)에서 평가 기준을 정한다: 첫 진동 WARN 대비 선행 시간, 고장 검출률, 정상·대기 시간당 오탐 수. 평가 설비·seed·시간을 고정하고 조정 구간과 평가 구간을 나눈다.

## 9. 중간 — brain wiki 비교 실험의 판정 기준과 권한 범위가 비어 있다 → 동의
- **Codex 요지**: 세 조건(용어집 없음/용어집/용어집+domain note)을 비교하지만 page 선택 규칙과 정답 기준이 없다. 조건마다 schema 설명·권한이 달라지면 차이를 wiki 효과로 볼 수 없다.
- **Claude 의견**: wiki·brain 설계 PR에 적는다. 같은 질문·DB snapshot·model·schema 설명·읽기 전용 권한으로 고정하고, SQL 실행 결과 일치 여부, 모호한 질문의 재질문, 범위 밖 질의 차단을 채점한다.

## 10. 중간 — dashboard의 OEE와 alarm 이력이 일정·data 경로에 없다 → 사람 결정 필요 (OEE 범위)
- **Codex 요지**: architecture 그림은 OEE를 보여 준다고 하지만 3주차 일정에는 실시간 상태·alarm만 있다. spool에서 복구한 alarm은 MQTT로 재발행하지 않으므로, 실시간 구독만 하면 dashboard에서 복구 alarm 이력이 비어 보인다.
- **Claude 의견 (alarm 이력)**: 동의. dashboard는 처음 열 때 DB에서 최근 alarm·현재 상태를 API로 불러오고, 이후 실시간 구독으로 이어 붙인다. 3주차 dashboard 설계 때 정한다.
- **결정할 것 (OEE)**
  - **추천: MVP에 단순 OEE를 넣는다** — 가용률(status 시간 비율) × 성능(이상 cycle time 대비) × 품질(양품/전체)을 설비별·시간 범위별로 계산한다. 계획 가동시간 = 조회 구간 전체로 단순화한다. MES·제조 data 직무에서 OEE는 거의 꼭 묻는 지표다. 계산 logic은 #3 실적 결정과 같이 spec에 적는다.
  - 대안: OEE를 확장 track으로 미루고 architecture 그림에서 뺀다.

---

## 사람에게 묻는 것 (요약)
1. **#3 실적 원천**: (A) 검사 공정 count → 진행 중인 작업지시에 자동 귀속 (추천) / (B) 수동 입력 / (C) 작업지시 ID를 telemetry에 실음
2. **#4 wiki 일정**: wiki는 4주차 brain 작업 안에서 최소 용어집만, 1주차는 UNS·gateway 먼저 (추천) / wiki 설계 지금
3. **#6 D-3**: ISO 원문 확인 전까지 alarm 문구를 '임시 기준'으로 바꿀지 (추천: 바꾼다)
4. **#10 OEE**: MVP에 단순 OEE 포함 (추천) / 확장 track으로

## 다음 작업 (결정 후)
- UNS 설계 PR: #1 반영
- 문서 정정 PR: #7 (spec §3 spool, D-7·D-9, overview)
- spec MES 실적·OEE 절: #3, #10 결정 반영
- roadmap: #4 결정 반영
- wiki 설계 PR: #5, #9
- gateway 설계 PR: #2 / PHM 설계 PR: #8
