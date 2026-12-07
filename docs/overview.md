# Mini-SDF 한눈에 보기

> 처음 보는 사람을 위한 설명서. 기술 세부는 [spec.md](spec.md), 결정 이유는 [decisions.md](decisions.md)에 있다.
> 그림은 Codex가 그린다 (`<!-- 그림 N -->` 자리). 작업 메모: [tasks/codex-overview-diagrams.md](tasks/codex-overview-diagrams.md)

## 1. 한 줄 소개
가상의 자동차 조립라인을 만들어, **설비 데이터 수집 → 저장·알람 → 생산관리(MES) → 대시보드 → 고장 예측 → 자연어 질의**까지
스마트팩토리의 기본 흐름을 처음부터 끝까지 직접 구현하는 개인 포트폴리오 프로젝트다.

- 목적: 스마트팩토리 관련 직무(MES/백엔드, 설비연동, 데이터/AI, 디지털트윈) 지원용
- 기간: 4주 MVP, 이후 직무별 확장
- 만드는 방식: 사람이 기획·결정하고, AI 두 개(Claude Code, Codex)가 역할을 나눠 구현·서로 검증

## 2. 쉽게 말하면
공장을 하나의 회사로 비유하면 이렇다.

| 실제 구성 | 비유 | 하는 일 |
|---|---|---|
| 설비 (simulator) | 현장 직원 | 1초마다 "지금 진동 2.6, 온도 36도, 정상 가동 중"이라고 보고 |
| MQTT 브로커 (Mosquitto) | 사내 우편실 | 보고서를 받아 필요한 부서로 나눠 줌. 보내는 쪽과 받는 쪽이 서로를 몰라도 됨 |
| ingest | 기록 담당자 | 보고서를 장부에 적고, 기준을 넘으면 경보를 울림 |
| DB (TimescaleDB) | 장부 보관 창고 | 시간순 기록을 쌓아 두고 언제든 꺼내 봄 |
| mes-api | 생산관리팀 | 오늘 몇 대 만들지, 몇 대 만들었는지, 불량·고장 시간 관리 |
| dashboard | 상황판 | 공장 상태를 한 화면에 보여 줌 |
| phm | 정비 전문가 | 진동 패턴을 보고 "곧 고장 날 것 같다"를 미리 알림 |
| brain | 비서 | "어제 제일 많이 멈춘 설비는?"처럼 말로 물으면 장부를 찾아 답함 |

```mermaid
flowchart LR
    simulator["가상 설비<br/>simulator"] -->|MQTT| broker["MQTT 브로커<br/>Mosquitto"]
    broker --> ingest["수집 · Rule 알람<br/>ingest"]
    ingest --> db[("TimescaleDB")]
    ingest -->|알람 발행| alarms["factory/alarms"]

    opc["가상 설비의 OPC UA 서버<br/>(예정)"] -.->|OPC UA| gateway["gateway"]
    gateway -.->|MQTT · UNS| broker
    db -.- mes["생산관리<br/>mes-api"]
    db -.- phm["이상 탐지<br/>phm"]
    db -.- brain["자연어 질의<br/>brain"]
    alarms -.-> dashboard["실시간 상황판<br/>dashboard"]
    db -.- dashboard

    classDef planned fill:#eaeef2,stroke:#6e7781,color:#24292f,stroke-dasharray:5 3
    class opc,gateway,mes,phm,brain,dashboard planned
```

*실선은 구현 완료, 회색 점선은 예정 부분이다.*

## 3. 가상 공장
3개 공정, 8개 설비로 된 자동차 조립라인이다. 차체가 차체 → 도장 → 의장 순서로 흘러간다.

| 공정 | 설비 |
|---|---|
| 차체 (BODY) | 용접로봇 #1, 용접로봇 #2, 실러 도포 로봇 |
| 도장 (PAINT) | 도장 로봇 #1, 도장 로봇 #2 |
| 의장 (ASSY) | 체결 공구 스테이션, 도어 장착 로봇, 액 주입기 |

각 설비는 1초마다 상태(가동·대기·고장), 진동, 전류, 온도, 사이클타임(1대 만드는 데 걸린 시간), 양품·불량 누적 수를 보낸다.

```mermaid
flowchart TB
    subgraph line["자동차 조립라인"]
        direction LR
        body["차체 (BODY)<br/>BODY-01 · 차체 용접로봇 #1<br/>BODY-02 · 차체 용접로봇 #2<br/>BODY-03 · 실러 도포 로봇"]
        paint["도장 (PAINT)<br/>PAINT-01 · 도장 로봇 #1<br/>PAINT-02 · 도장 로봇 #2"]
        assy["의장 (ASSY)<br/>ASSY-01 · 체결 공구 스테이션<br/>ASSY-02 · 도어 장착 로봇<br/>ASSY-03 · 액 주입기"]
        body --> paint --> assy
    end
    line -->|각 설비가 1초마다 전송| telemetry["상태 · 진동 · 전류 · 온도<br/>사이클타임 · 양품/불량 누적 수"]
```

*자동차가 차체 → 도장 → 의장 순으로 이동하는 동안 8개 설비가 각각 데이터를 보낸다.*

## 4. 데이터가 흐르는 길 (1초 동안 일어나는 일)
1. 설비가 측정값을 MQTT 메시지로 보낸다. 메시지마다 순번(seq)이 붙는다.
2. 브로커가 메시지를 ingest에 전달한다.
3. ingest가 Rule로 알람 여부를 판단하고, 1초 동안 모은 데이터를 한 번에 DB에 저장한다.
4. 알람이 생기면 DB에 저장하고 MQTT로도 알린다 (나중에 대시보드가 받음).

```mermaid
sequenceDiagram
    participant Equipment as 설비 (simulator)
    participant Broker as 브로커 (Mosquitto)
    participant Ingest as ingest
    participant DB as TimescaleDB

    Equipment->>Broker: telemetry 발행 (설비별 순번 seq 포함)
    Broker->>Ingest: telemetry 전달
    Ingest->>Ingest: Rule로 알람 여부 판정
    alt Rule 알람 발생
        Ingest->>DB: 1초 묶음 저장 (계측값과 알람)
        Ingest->>Broker: factory/alarms에 알람 발행
    else 알람 없음
        Ingest->>DB: 1초 묶음 저장 (계측값)
    end
```

*ingest는 Rule을 적용해 계측값과 알람을 모아 저장하고, 실시간 알람을 MQTT로도 알린다.*

## 5. 고장이 나면
고장을 일부러 일으키는 명령(`fault`)을 보내면, 설비의 베어링이 닳는 상황을 흉내 낸다.

| 단계 | 진동 (mm/s) | 무슨 일이 일어나나 |
|---|---|---|
| 정상 | 1.4~2.5 (설비마다 다름) | 알람 없음 |
| 경고 | 7.1 초과 | `WARN` 알람 |
| 위험 | 11.2 초과 | `CRITICAL` 알람 |
| 정지 | 약 13 | 설비가 멈추고(`DOWN`) `CRITICAL` 알람 |

기본 설정(`SIM_SPEED=10`, 시뮬레이션이 실제보다 10배 빠름)에서는 실제 시간으로 약 3분에 걸쳐 진동이 올라간다. 3주차에 만들 PHM의 목표는 **경고 알람보다 먼저** 이상을 알아채는 것이다.
(경고 기준 7.1/11.2는 진동 표준 ISO 10816을 참고했고, 원문 확인 중이다 — decisions D-3)

```mermaid
---
config:
  themeVariables:
    xyChart:
      plotColorPalette: '#737b86, #737b86, #2875c7'
---
xychart-beta
    x-axis "고장 주입 후 실제 시간" ["고장 주입", "경고 진입", "위험 진입", "정지 (약 3분)"]
    y-axis "진동 (mm/s)" 0 --> 14
    line [7.1, 7.1, 7.1, 7.1]
    line [11.2, 11.2, 11.2, 11.2]
    line [2.5, 7.1, 11.2, 13]
```

*회색 선 두 개는 WARN(7.1 mm/s)과 CRITICAL(11.2 mm/s) 기준선이고, 파란 선은 진동을 나타낸다. 진동 곡선의 모양과 중간 지점의 간격은 개념적으로 표현했다. 기본 설정(`SIM_SPEED=10`)에서는 약 3분 뒤 진동이 약 13 mm/s에 이르면 설비가 정지한다. 예정된 PHM의 감지 목표 구간은 고장 주입부터 WARN 진입 전까지다.*

## 6. 데이터를 잃지 않는 장치
공장 데이터는 한 번 놓치면 다시 만들 수 없다. 그래서 세 가지 장치를 두었다.

| 장치 | 막는 문제 | 방법 |
|---|---|---|
| spool (임시 보관 파일) | DB가 잠깐 멈추면 데이터가 버려짐 | DB에 못 쓴 데이터를 파일로 보관했다가, DB가 돌아오면 오래된 것부터 다시 저장 |
| seq (메시지 순번) | 중간에 메시지가 빠져도 모름 | 순번이 건너뛰면 "누락" 경고 |
| LWT (Last Will, 유언 메시지) | 프로그램(simulator·ingest)이 갑자기 끊겨도 모름 | 각 프로그램이 브로커에 접속할 때 "내가 끊기면 offline이라고 알려 달라"를 맡겨 둠. 설비 8대는 simulator 하나가 보내므로 설비별이 아니라 프로그램 단위로 알 수 있다 (설비 하나의 고장은 상태 `DOWN`으로 알림) |

남은 한계: ingest 프로그램 자체가 죽으면 아직 저장하지 못한 최대 1초분 데이터는 사라진다 (확장 트랙에서 보완 예정).
이 동작은 Docker로 직접 장애를 일으켜 확인했다 → [study/docker-test.md](study/docker-test.md)

```mermaid
flowchart TB
    subgraph normal["① 정상"]
        direction LR
        onlineIngest["ingest"] -->|묶음 저장| onlineDB[("TimescaleDB")]
    end
    subgraph stopped["② DB 멈춤"]
        direction LR
        offlineIngest["ingest"] -->|DB 저장 실패| offlineSpool["spool 파일"]
    end
    subgraph recovered["③ DB 복구"]
        direction LR
        queuedSpool["spool 파일"] -->|오래된 묶음부터 다시 저장| restoredDB[("TimescaleDB")]
        restoredDB -->|저장 성공| deleteFile["해당 파일 삭제"]
    end
    normal --> stopped --> recovered
```

*DB가 멈추면 수집한 묶음을 파일에 보관하고, 복구하면 오래된 파일부터 처리해 저장에 성공한 파일을 지운다.*

## 7. 모듈과 진행 상황

| 모듈 | 하는 일 | 기술 | 상태 |
|---|---|---|---|
| simulator | 가상 설비 8대 | Python, MQTT | 완료 |
| ingest | 수집·알람·데이터 보호 | Python, PostgreSQL | 완료 |
| gateway | 산업용 통신(OPC UA) → MQTT 변환 | Python, OPC UA | 1주차 남음 |
| mes-api | 생산계획·작업지시·실적·불량·비가동 | Java, Spring Boot | 2주차 |
| dashboard | 실시간 상황판 | React, TypeScript | 3주차 |
| phm | 고장 예측 | Python | 3주차 |
| brain | 자연어 질문 → SQL → 답변 | Python, LLM | 4주차 |

전체 일정은 [roadmap.md](roadmap.md).

```mermaid
---
config:
  themeVariables:
    cScale0: '#d5efdf'
    cScale1: '#d8e9fc'
    cScale2: '#eaeef2'
    cScaleLabel0: '#24292f'
    cScaleLabel1: '#24292f'
    cScaleLabel2: '#24292f'
---
timeline
    section 완료
        1주차 전반 : 시뮬레이터 · MQTT 수집 · DB 스키마
    section 진행 중 · 현재 1주차 후반
        1주차 후반 : UNS 토픽 전환
                  : OPC UA 서버와 gateway
                  : Docker 통합 검증
    section 예정
        2주차 : Spring Boot MES API와 테스트
             : 계획 · 지시 · 실적 · 불량 · 비가동
        3주차 : 실시간 대시보드와 알람
             : PHM 이상 탐지
        4주차 : SD Brain-lite와 평가셋
             : CI (Codex 리뷰 대응 자동화)
             : 시연 영상 · README 정리
```

*현재 1주차 후반이며, OPC UA 연동·UNS 토픽 전환·Docker 통합 검증이 남아 있다.*

## 8. AI와 함께 만드는 방식
| 누가 | 하는 일 |
|---|---|
| 사람 | 무엇을 만들지 결정, 결과를 직접 실행해 확인, 최종 승인(머지) |
| Claude Code | 설계 정리, 어려운 구현, Codex 작업 검토, 기록 |
| Codex | 쉬운 구현, Claude 작업 검토 |

- 만든 AI가 아닌 **다른 AI가 검토**한다 (스스로 검토 금지).
- 모든 변경은 PR(변경 요청)로 올리고 **사람만 승인**한다.
- AI가 틀렸던 점과 어떻게 잡았는지는 [ai-log.md](ai-log.md)에 남긴다.

```mermaid
flowchart TB
    decision["사람이 기획·설계 결정"]
    decision -->|복잡| claude["Claude Code 구현"]
    decision -->|단순| codex["Codex 구현"]
    claude --> codexReview["Codex가 PR 리뷰"]
    codex --> claudeReview["Claude Code가 PR 리뷰"]
    codexReview --> fix["구현한 AI가 리뷰 지적 수정"]
    claudeReview --> fix
    fix --> test["사람이 Docker 작동 테스트"]
    test --> merge["사람이 PR 머지"]
```

*구현을 맡지 않은 AI가 PR을 검토하고, 사람이 Docker 테스트와 머지를 맡는다.*

## 9. 용어 사전
| 용어 | 뜻 |
|---|---|
| 스마트팩토리 | 설비 데이터를 모아 생산을 관리·개선하는 공장 |
| MES | 생산실행시스템. 계획·작업지시·실적·품질을 관리 |
| MQTT | 설비가 데이터를 주고받는 가벼운 메시지 방식. 브로커가 중간에서 전달 |
| OPC UA | 산업 설비 통신 표준 |
| UNS | 공장 전체 데이터를 "사이트/공정/라인/설비" 주소 체계로 정리하는 방식 |
| TimescaleDB | 시간순 데이터에 강한 PostgreSQL 확장 |
| PHM | 고장 예측과 설비 건강 관리 |
| Rule 알람 | "진동 7.1 초과" 같은 정해진 기준으로 울리는 알람 |
| spool | 바로 처리하지 못한 데이터를 파일에 잠시 보관하는 것 |
| PR / 머지 | 변경 요청 / 승인해서 본 코드에 합치기 |
