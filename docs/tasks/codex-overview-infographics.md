# 작업 메모: overview 인포그래픽 (대표 이미지 + SVG) [단순] — 담당 Codex

> Claude가 작성한 Codex 작업 메모 (AGENTS.md 협업 > 맥락 전달). 위임 절차는 AGENTS.md "Codex 위임" 절을 따른다.
> 이전 작업: [codex-overview-diagrams.md](codex-overview-diagrams.md) (Mermaid 그림, PR #6)

## 목표
지금 `docs/overview.md`의 Mermaid 그림은 정확하지만 기본 도형이라 투박하다. 면접관·처음 보는 사람이 한눈에 이해하고 "잘 정리됐다"고 느끼도록
1. README 맨 위에 **생성형 AI로 만든 대표 이미지** 1장을 넣고,
2. 설명용 그림은 **직접 디자인한 SVG 인포그래픽**으로 바꾼다.

생성형 이미지는 글자·숫자가 틀리기 쉬우므로 **설명·숫자는 SVG에만** 넣고, 대표 이미지에는 글자를 넣지 않는다 (사람 결정, 2026-12-08).

## 단순 판정 근거
새 기술 결정 없음(내용은 문서에 있음), 문서·이미지만 수정, 장애·스키마·보안 무관 → 체크리스트 5개 모두 "아니오".
(이전 메모의 "바이너리 이미지 금지"는 이번 작업에서 대표 이미지 1장에 한해 사람이 예외로 허용했다.)

## 1. 대표 이미지 (생성형 AI)
- 도구: Codex 이미지 생성 기능.
- 파일: `docs/images/hero.png` (16:9, 가로 1600px 안팎, **500KB 이하**. 넘으면 해상도를 줄이거나 WebP로 저장하고 파일명을 맞춘다).
- 내용: 자동차 조립라인(차체 → 도장 → 의장 로봇) 위로 데이터가 흘러 하나의 관제 화면·AI로 모이는 장면. 깔끔한 플랫/아이소메트릭 일러스트, 밝은 배경.
- **금지**
  - 이미지 안의 글자·숫자·로고 (제목은 README 마크다운에 있다). 알아볼 수 있는 글자가 생기면 다시 생성한다.
  - 실제 회사·자동차 브랜드·제품을 떠올리게 하는 로고·엠블럼·차 모양.
  - 사람 얼굴 클로즈업.
- 색: 아래 SVG 팔레트와 어울리게 (남색·청록 계열 + 흰 배경).
- 기록: 사용한 프롬프트 원문과 생성 날짜를 `docs/images/hero-prompt.md`에 남긴다 (다시 만들 수 있게, AI 생성임을 밝히기 위해).
- README 반영: 제목(`# Mini-SDF ...`) 바로 아래에 `![Mini-SDF 개념 일러스트: 자동차 조립라인의 데이터가 관제 화면과 AI로 모이는 모습](docs/images/hero.png)` 과 그 아래 *생성형 AI로 만든 개념 이미지* 한 줄.

## 2. SVG 인포그래픽
`docs/overview.md`의 그림을 아래처럼 바꾼다. **근거 문서에 없는 사실을 새로 만들지 않는다** (근거는 이전 메모의 표와 같다: overview 각 절, `docs/spec.md`, `docs/roadmap.md`, `AGENTS.md`, `simulator/simulator/config.py`).

| 그림 | 바꿀 형식 | 파일 |
|---|---|---|
| 1 전체 구성도 | SVG (README의 그림 1도 같은 SVG로 교체) | `docs/images/fig1-architecture.svg` |
| 2 라인 배치 | SVG | `docs/images/fig2-line.svg` |
| 3 데이터 흐름 | SVG | `docs/images/fig3-dataflow.svg` |
| 4 고장 타임라인 | SVG (실제 꺾은선 그래프: x=시간, y=진동, 7.1/11.2 기준선에 라벨, PHM 목표 구간 음영) | `docs/images/fig4-fault.svg` |
| 5 DB 장애 시나리오 | SVG | `docs/images/fig5-spool.svg` |
| 6 4주 로드맵 | **Mermaid 그대로 둔다** (매주 바뀌므로 글로 고치기 쉬운 쪽 유지) | — |
| 7 작업 흐름 | SVG | `docs/images/fig7-workflow.svg` |

- 넣는 방법: Mermaid 코드 블록을 지우고 `![그림 설명(alt)](images/figN-....svg)` 로 바꾼다. 아래 *기울임 설명 줄*은 유지하고, 그림과 다르게 된 부분만 고친다.
- 그림 4의 캡션 내용(회색 기준선·파란 진동선, `SIM_SPEED=10`, 개념도)은 SVG 안 범례로 옮기고 캡션도 남긴다.

### 디자인 기준 (7개 그림이 한 세트로 보이게)
- 크기: `viewBox` 가로 960 기준, 높이는 내용에 맞게. 파일당 **100KB 이하**.
- 배경: 흰색 둥근 사각형 카드(모서리 16px)를 깔아 GitHub 다크 모드에서도 글자가 보이게 한다 (투명 배경 금지).
- 팔레트 (이 4색 + 회색만):
  - 남색 `#1F3A5F` (제목·주요 상자), 청록 `#1A9E8F` (데이터 흐름·정상), 주황 `#E8833A` (경고), 빨강 `#D64545` (위험·장애)
  - 회색 `#8A94A6` + 점선 = 예정(아직 구현 안 됨). 연한 배경 `#F4F6FA`.
- 글꼴: `font-family="Pretendard, 'Noto Sans KR', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif"`. 제목 22px 굵게, 본문 14~16px. 글자는 `<text>`로 둔다 (윤곽선 변환 금지 — 리뷰에서 글자를 읽을 수 있어야 함).
- 아이콘: 단순한 도형으로 직접 그린다 (로봇 팔, 데이터베이스 원통, 화면 등). 외부 아이콘 폰트·이미지 링크 금지.
- GitHub는 SVG를 `<img>`로 보여 주므로 `<script>`, 외부 링크, `foreignObject`, 웹폰트 로드를 쓰지 않는다.
- 라벨은 한국어, 설비·모듈 코드(`ASSY-02`, `ingest`, `factory/alarms`)는 원문 그대로.
- 구현 완료(실선·색)와 예정(회색 점선)을 모든 그림에서 같은 방식으로 구분한다.

### 꼭 맞아야 하는 숫자·이름 (리뷰 때 SVG 글자를 이 목록과 대조한다)
- 공정 3개·설비 8개: BODY-01 차체 용접로봇 #1, BODY-02 차체 용접로봇 #2, BODY-03 실러 도포 로봇, PAINT-01 도장 로봇 #1, PAINT-02 도장 로봇 #2, ASSY-01 체결 공구 스테이션, ASSY-02 도어 장착 로봇, ASSY-03 액 주입기
- 진동: 정상 1.4~2.5, WARN 7.1 초과, CRITICAL 11.2 초과, 정지 약 13 mm/s, 기본 설정(`SIM_SPEED=10`)에서 약 3분
- 1초 주기 전송, 1초 묶음 저장, `factory/alarms`
- LWT는 프로그램(simulator·ingest) 단위, 설비 고장은 상태 `DOWN`

## 브랜치·PR
- main에서 `docs/overview-infographics` 브랜치. 위임 절차대로 임시 복사본에서 커밋(작성자 noreply, `Co-Authored-By: Codex`), push·PR은 Claude.
- 커밋은 둘로 나눈다: ① 대표 이미지 + README ② SVG 인포그래픽 + overview.
- PR 본문(Claude가 Codex 보고를 옮김): 그림별 파일과 크기, 대표 이미지 프롬프트 위치, 확인 못 한 항목.

## 완료 기준
- [ ] `hero.png` 500KB 이하, 이미지 안에 글자·로고 없음, `hero-prompt.md`에 프롬프트 기록
- [ ] SVG 6개가 각 100KB 이하, 흰 카드 배경, 팔레트·글꼴 기준을 따름, 외부 참조·스크립트 없음
- [ ] SVG 안 숫자·이름이 위 목록과 일치
- [ ] overview 본문 글은 그대로 (그림 교체, 설명 줄 조정만)
- [ ] README 그림 1과 overview 그림 1이 같은 파일
- [ ] (사람) GitHub PR 미리보기에서 라이트·다크 모드 모두 그림이 잘 보임
