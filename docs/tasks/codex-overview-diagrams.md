# 작업 memo: overview 그림 그리기 [단순] — 담당 Codex

> 결과: [PR #6](https://github.com/pyosjung/Mini-SDF/pull/6) (codex-plugin-cc로 위임)

> Claude가 작성한 Codex 작업 memo (AGENTS.md 협업 > 맥락 전달). 설계 대화를 못 본 상태에서도 이 memo만으로 작업할 수 있어야 한다.

## 목표
`docs/overview.md`(처음 보는 사람용 project 설명서)의 `<!-- 그림 N: ... -->` 자리 7곳에 그림을 넣어,
비전공자·면접관도 그림만 보고 project 구조를 이해할 수 있게 한다.

## 단순 판정 근거
새 결정 없음(내용은 이미 문서에 있음), 문서 folder만 수정, 장애·schema·보안 무관 → checklist 5개 모두 "아니오".

## 형식
- **Mermaid** code block(```` ```mermaid ````)을 `docs/overview.md`의 해당 주석 바로 아래에 넣는다. GitHub에서 바로 rendering되고, 글로 되어 있어 review·수정이 쉽다.
- Mermaid로 표현이 어려운 그림(그림 2, 4)은 SVG file(`docs/images/*.svg`, 직접 작성한 vector)로 만들고 `![설명](images/file.svg)`로 넣어도 된다. PNG 등 binary image는 쓰지 않는다.
- label은 한국어, 설비·module code(`ASSY-02`, `ingest` 등)는 원문 그대로.
- 각 그림 아래에 한 줄 설명(*기울임*)을 붙인다.
- 색: 3~4가지 이내. "구현 완료"와 "예정"은 색이나 점선으로 구분한다. dark mode에서도 읽히는지 확인.
- 주석(`<!-- 그림 N ... -->`)은 지우고 그 자리에 그림을 넣는다. 본문 글은 고치지 않는다 (틀린 내용을 발견하면 PR 본문에 적는다).

## 그림 목록과 근거 자료
**문서에 없는 사실을 새로 만들지 않는다.** 숫자·이름은 아래 근거에서만 가져온다.

| 번호 | 그림 | 종류(권장) | 꼭 들어갈 것 | 근거 |
|---|---|---|---|---|
| 1 | 전체 구성도 | flowchart LR | simulator → Mosquitto → ingest → TimescaleDB, alarm `factory/alarms`. 예정: OPC UA server·gateway, mes-api, dashboard, phm, brain (점선/회색) | overview 2절, roadmap.md architecture, spec.md 5절 |
| 2 | line 배치 infographic | SVG 또는 flowchart | 차체 → 도장 → 의장 3공정, 설비 8개 code·이름, 설비가 보내는 값(상태·진동·전류·온도·cycle time·양품/불량) | spec.md 1절, telemetry payload |
| 3 | data 흐름 순서도 | sequenceDiagram | 설비→broker(telemetry, seq 포함)→ingest→Rule 판정→1초 묶음 DB 저장, alarm이면 DB + `factory/alarms` 발행 | overview 4절, spec.md 2·3절 |
| 4 | 고장 timeline | xychart-beta 또는 SVG | x: 시간(실제 약 3분), y: 진동. 정상 → 7.1(WARN) → 11.2(CRITICAL) → 약 13(DOWN). "PHM 목표: 경고 전에 감지" 구간 표시. 곡선 모양은 개념도임을 명시 | overview 5절, spec.md control payload·3절 |
| 5 | DB 장애 scenario | flowchart 3단 또는 sequenceDiagram | ① 정상: ingest→DB ② DB 멈춤: ingest→spool file ③ 복구: spool→DB(오래된 것부터), file 삭제 | overview 6절, spec.md 수집 신뢰성 |
| 6 | 4주 roadmap | gantt 또는 timeline | 1~4주 작업, 완료/진행/예정 구분, 현재 위치(1주차 후반) | roadmap.md 4주 일정 |
| 7 | 작업 흐름 | flowchart | 사람 결정 → AI 구현(Claude 복잡 / Codex 단순) → 다른 AI가 PR review → 구현한 쪽이 수정 → 사람이 Docker test·merge | overview 8절, AGENTS.md 협업 |

## README 연결
- `README.md` "architecture" 절의 text 그림 아래에 그림 1을 같은 Mermaid로 넣는다 (text 그림은 그대로 둔다).
- `README.md` "문서" 목록 맨 위에 `[docs/overview.md](docs/overview.md) — 처음 보는 사람을 위한 그림 설명서` 한 줄 추가.

## branch·PR
- main에서 `docs/overview-diagrams` branch, PR 제목 `[단순] docs: overview 그림 추가`.
- PR 본문: 그림별 사용한 형식, 근거 문서, GitHub 미리보기에서 rendering 확인 여부, 본문에서 발견한 오류(있다면).
- code 변경이 없으므로 pytest·ruff 결과는 "대상 없음"으로 적는다.
- review는 Claude가 한다. merge는 사람만 한다.

## 완료 기준
- [ ] 7개 그림 모두 GitHub PR의 file 미리보기(Rich diff)에서 오류 없이 rendering된다
- [ ] 그림 속 숫자·이름이 근거 문서와 일치한다 (설비 8개, 7.1/11.2/약 13, 3분, 주차별 작업)
- [ ] 구현 완료와 예정이 구분된다
- [ ] 본문 글은 바뀌지 않았다 (그림·설명 줄·README link만 추가)
- [ ] binary image 없음
