# dashboard의 Vite·Vitest·nginx·CORS (PR #61, 2026-12-16)

설계 PR #61(D-31) 대화 정리. 원본은 `docs/spec.md` §7.

## 화면이 브라우저에 뜨기까지
브라우저는 HTML·CSS·JavaScript만 실행한다. React + TypeScript code는 두 단계를 거친다.
1. **build**: JavaScript로 바꾸고 묶어 정적 file(`index.html`, `.js`, `.css`)을 만든다 → Vite
2. **내보내기**: 그 file을 HTTP로 브라우저에 보낸다 → nginx

## Vite (build 도구)
- `npm run build`: `src/`를 `dist/` 정적 file로 만든다. Docker image를 만들 때 한 번 실행한다.
- `npm run dev`: 개발 server. 저장하면 화면이 바로 바뀐다. `/api` 요청은 `MES_API_URL`(기본 `http://localhost:8080`)의 mes-api로 넘긴다.
- `VITE_`로 시작하는 환경변수(`VITE_POLL_INTERVAL_MS`)는 build할 때 JavaScript에 값으로 박힌다. 화면 code는 사람의 브라우저에서 돌아 server 환경변수를 읽을 수 없기 때문이다. 그래서 값을 바꾸려면 다시 build한다.

## Vitest (단위 test 도구)
- pytest·JUnit과 같은 역할이다. Vite 설정을 그대로 써서 TypeScript test에 따로 설정이 필요 없다.
- 화면 그리기와 떼어 낸 순수 함수를 test한다.
  - 상태 표시: `stale`이면 `DOWN`이어도 "연결 끊김"이 나오는지
  - 마지막 수신 표기: 59초 → "59초 전", 60초 → "1분 전"인지
  - 연속 실패 수: 실패하면 1 증가, 성공하면 0이 되는지
- CI는 `npm test`로 돌린다.

## nginx (HTTP server)
dashboard container 안에서 두 가지 일을 한다.
1. 정적 file 내보내기: `localhost:3000/` → `index.html`, `.js`
2. reverse proxy: `localhost:3000/api/equipment` 요청을 Docker network의 `mes-api:8080`으로 보내고, 받은 응답을 그대로 돌려준다.
```
브라우저 ──GET /             ──▶ nginx ──▶ 정적 file
브라우저 ──GET /api/equipment ──▶ nginx ──▶ mes-api:8080 ──▶ DB
```
- multi-stage build: 1단계 Node image에서 build하고, 2단계 nginx image에는 결과 file만 복사한다. 완성된 image에 Node·`node_modules`가 없어 작다.

## CORS
- origin = protocol + 주소 + port. `localhost:3000`과 `localhost:8080`은 서로 다른 origin이다.
- same-origin policy: 브라우저는 page의 JavaScript가 다른 origin의 응답을 읽지 못하게 막는다. 이 규칙이 없으면 아무 site의 JavaScript가 사람이 login해 둔 다른 site에 몰래 요청해 응답을 읽을 수 있다.
- CORS: 받는 server가 응답 header(`Access-Control-Allow-Origin`)로 "이 origin은 읽어도 된다"고 밝히는 예외 허용 방식이다.
- 이 project의 선택: mes-api에 CORS를 여는 대신 nginx proxy를 쓴다. 그러면 브라우저 입장에서 화면과 API가 같은 origin이라 막힐 요청이 없다. dashboard port가 바뀌어도 mes-api 설정을 고칠 필요가 없다.
- CORS는 브라우저만 지키는 규칙이다. nginx → mes-api처럼 server끼리 보내는 요청에는 적용되지 않는다. Vite 개발 server의 proxy도 같은 원리다.
