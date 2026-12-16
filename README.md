# 만료 없는 QR코드 생성기 — 평생 무료·만료 없는 정적 QR 1초 생성기

서버 전송·광고 리다이렉트·만료 없이 **100% 브라우저 안에서** 바로 만들어지는 정적 QR코드 생성기입니다.
입력한 값은 어디로도 전송되지 않고, 외부 QR API도 호출하지 않습니다(외부 요청 0건). 서버비 0원, 회원가입 0.

- **링크(URL)** — 웹사이트·유튜브·인스타·네이버 지도 주소 (`https://` 자동 보정, http/https만 허용)
- **매장 와이파이(Wi-Fi)** — SSID + 비밀번호 + 보안방식(WPA/WEP/없음) + 숨김 SSID → `WIFI:T:WPA;S:...;P:...;;` 표준 포맷 자동 생성, 특수문자(`\ ; , : "`) 자동 이스케이프
- **텍스트 / 메모** — 한글 UTF-8, 줄바꿈·이모지 그대로
- **연락처 / 계좌 안내** — 명함용 vCard 3.0 (`BEGIN:VCARD … END:VCARD`, CRLF, 필드 이스케이프) 또는 계좌 안내문 텍스트
- **실시간 미리보기** — 입력 즉시 QR 생성(40ms 디바운스), 빈 입력이면 예시 QR을 흐리게 보여주고 다운로드 버튼 비활성
- **커스텀** — 다운로드 크기 300 / 600 / 1200px, 고대비 색상 프리셋 5종 + 직접 색 선택(명도 대비 4.5:1 미만이면 경고), 오류복원등급 L/M/Q/H(등급별 최대 바이트 자동 검사)
- **다운로드** — PNG(정확히 300/600/1200px, 모듈 경계 픽셀 정렬로 선명) + SVG 벡터(확대해도 깨지지 않음)
- **인쇄** — 제목을 넣은 **A4 안내판 바로 인쇄** (와이파이는 SSID·비밀번호까지 크게 표시, QR은 SVG 벡터, A4 1장)

## 파일 구성

```
index.html            메인 (생성기 · 직답 설명 · 정적/동적 비교표 · Wi-Fi 3단계 · FAQ 5개 · 광고 자리 3개)
style.css             디자인 시스템 (인디고 계열 브랜드, 반응형, A4 인쇄 스타일)
app.js                페이로드 생성 · Canvas/SVG 렌더 · 다운로드 · 인쇄 (네트워크 전송 없음)
vendor/qrcode.min.js  qrcode(=node-qrcode) 1.4.4 브라우저 번들 (MIT, 로컬 번들 — CDN 요청 없음)
vendor/qrcode.LICENSE qrcode 라이선스 원문
privacy.html          개인정보처리방침 (입력값 미전송·미저장, QR 내용의 공개성, AdSense 쿠키 고지)
ads.txt               google.com, pub-3132562341790872, DIRECT, f08c47fec0942fa0
robots.txt            sitemap.xml, /tests/ · /tools/ 크롤링 제외
sitemap.xml           https://qr.1yeol.com/ , https://qr.1yeol.com/privacy
_headers              보안 헤더 + 캐시 헤더 (Cloudflare Pages)
og-image.png          og:image 1200×630 (실제 QR 합성)
tools/make_og.py      og-image.png 생성 스크립트
tests/test_core.py    QR 생성 로직 단위 테스트 77건
tests/test_ui.py      Playwright UI 테스트 135건 + 스크린샷 11장
screenshots/          PC·모바일·인쇄 미리보기 스크린샷
```

## 동작 방식

| 단계 | 구현 | 비고 |
| --- | --- | --- |
| 인코딩 | `QRCode.create(text, {errorCorrectionLevel})` (vendor/qrcode.min.js) | 바이트 모드 UTF-8. 외부 요청 0 |
| Canvas 렌더 | 모듈 경계를 `Math.round(i * px / total)` 로 픽셀 정렬해 `fillRect` | 안티앨리어싱 없음(색 2개) → 흐림 없이 선명. 정확히 300/600/1200px |
| SVG 렌더 | 가로로 이어진 검은 모듈을 `path` 하나로 합침 | `viewBox="0 0 총모듈 총모듈"`, `shape-rendering="crispEdges"` |
| 여백 | 쿼이어트 존 4모듈 고정 | 인쇄 안내판에도 동일 |
| 용량 검사 | 등급별 byte-mode 최대(L 2953 / M 2331 / Q 1663 / H 1273) | 초과 시 안내 문구, 라이브러리 예외도 잡아 표시 |
| 파일 이름 | `qr-{tab}-{slug}-{size}px.png`, `qr-{tab}-{slug}.svg` | 예: `qr-url-naver-com-300px.png` |

미리보기 캔버스는 480px로 그려 CSS로 260px까지 줄여 보여주고, 다운로드할 때 선택한 크기로 다시 렌더링합니다.
`localStorage`·`sessionStorage`·쿠키는 쓰지 않습니다. 새로고침하면 입력값이 사라집니다.

## SEO · GEO(AI 인용) 구조

- `SoftwareApplication` + `FAQPage` JSON-LD (`@graph`) — `offers` price 0 KRW, `featureList` 6개
- FAQ 5개는 화면의 `<details>` 내용과 **글자까지 동일** (테스트로 대조)
- 직답 섹션: “왜 무료 QR 생성기는 나중에 유료로 바뀌거나 만료되나요?” → 만료는 리다이렉트 서버에 의존하는 동적 QR의 문제, 이 도구는 무늬 안에 직접 넣는 정적 QR이라는 설명
- 정적 QR vs 동적 QR 비교표 9행, 매장 Wi-Fi QR 만드는 법 3단계 + 인쇄 팁
- canonical · og:image(1200×630) · twitter card · sitemap · robots

## 애드센스 3슬롯 placeholder (위치·형식별 분리)

게시자 ID `ca-pub-3132562341790872`. **실제 슬롯 ID는 아직 발급하지 않았으므로 `<ins>`·로더 스크립트는 전부 HTML 주석 상태**이고,
화면에는 점선 자리 박스(`data-ad-placeholder`)만 보입니다. 지금 상태에서는 광고 관련 외부 요청도 0건입니다.

| 위치 | 화면 자리 | placeholder 슬롯 ID | 형식 |
| --- | --- | --- | --- |
| 히어로 아래 · 도구 위 | `top-display` | `0000000001` | 디스플레이 `data-ad-format="auto"` + `data-full-width-responsive="true"` |
| 직답 섹션 아래 · 비교표 앞 | `mid-inarticle` | `0000000002` | 인아티클 `data-ad-layout="in-article" data-ad-format="fluid"` |
| FAQ 아래 · 푸터 위 | `bottom-multiplex` | `0000000003` | 멀티플렉스 `data-ad-format="autorelaxed"` |

활성화 방법:
1. AdSense에서 위치별 슬롯을 발급받아 `index.html` 의 주석 3곳(`0000000001~0000000003`)에서 `data-ad-slot` 을 실제 ID로 교체
2. `<head>` 의 `adsbygoogle.js` 로더 주석과 각 슬롯의 `<ins>…</ins><script>…push({})</script>` 주석을 해제
3. 점선 자리 박스(`.ad-slot-box` 를 담은 `aside`)는 실제 광고 영역으로 바꾸거나 제거

## 검증 결과 (2026-12-16)

```bash
LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_core.py
LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
```

의존성: `playwright`(chromium), `pillow`, `zxing-cpp`(QR 디코드 검증), `pypdf`(인쇄 PDF 쪽 수 검증).

**단위 테스트 77/77 통과** (`tests/test_core.py`)
- URL 정규화 14건 (`naver.com`→`https://naver.com/`, `javascript:`·`data:`·`ftp:` 거부, 한글 경로 퍼센트 인코딩)
- Wi-Fi 이스케이프 `\;` `\,` `\:` `\\` `\"` 및 `WPA`/`WEP`/`nopass`/`H:true` 포맷, 한글 SSID, 오류 케이스
- vCard 3.0(CRLF, `N:성;이름;;;`, `ADR;TYPE=WORK:;;…;;;;`, 필드 이스케이프), 계좌 안내문, 텍스트(한글·줄바꿈·이모지)
- Canvas: 300/600/1200px 정확한 크기·2색만 사용·모서리 배경색·쿼이어트 존 4모듈·색 대체, L/M/Q/H 버전 차이(v5→v8), H등급 중앙 20% 가려도 복원
- SVG: `viewBox="0 0 33 33"`, 색상 반영, 래스터화 후 디코드 일치
- zxing-cpp 로 **실제 디코드 왕복**: URL, Wi-Fi(이스케이프 포함), 한글 텍스트(이모지), vCard, 계좌 안내문 모두 바이트 일치
- 명도 대비(흑백 21:1, 프리셋 4종 7.95~12.99:1), 콘솔 오류 0

**UI 테스트 135/135 통과** (`tests/test_ui.py`)
- 4개 탭 입력 → 실시간 생성 → 미리보기 캔버스 디코드 일치, 위험한 URL 거부
- PNG 300/600/1200px 다운로드(파일명·크기·디코드), 네이비 프리셋 2색 검증, 저대비 경고, H등급 버전 증가
- Wi-Fi 특수문자·숨김·개방형·WEP·비밀번호 누락 오류·한글 SSID 600px PNG 디코드
- 텍스트 한글·이모지 SVG 다운로드(색 `#0b5d3b`, 래스터화 디코드 일치)
- vCard 전체 필드·CRLF, 계좌 안내문, 모드 전환 시 입력 유지
- A4 안내판: `window.print` 호출, 제목·자동 제목, SSID·비밀번호 표시, 안내판 QR SVG 디코드, 인쇄 모드에서 본문 숨김, PDF **A4 1장**
- **외부 도메인 요청 0건 · fetch/XHR 0건** (모든 요청이 127.0.0.1 로컬), 콘솔·페이지 오류 0, 4xx/5xx 0, 저장소·쿠키 미사용
- 1440 / 1024 / 768 / 390 / 360px 모두 가로 넘침 없음 (6개 상태 각각)
- SEO/GEO: JSON-LD 2종, FAQ 5개 화면=구조화데이터 문장 일치, 비교표 9행, 3단계
- 애드센스: 주석 `<ins>` 3블록(슬롯·형식·게시자 ID), 화면 자리 박스 3개, 실제 `<ins>` DOM 0개, 광고 위치 순서

스크린샷 (`screenshots/`): `01-desktop-first`, `02-desktop-full`, `03-desktop-wifi`, `04-desktop-contact`,
`05-desktop-print`, `06-desktop-faq`, `07-desktop-why`, `08-mobile-first`, `09-mobile-wifi`, `10-mobile-full`, `11-desktop-tool`.
대표 스크린샷은 `attachments/2026-12-16/qr-tool-preview.png`.

## 배포 전에 사람이 정할 것

1. **도메인** — `https://qr.1yeol.com/` 로 가정해 canonical·og:url·sitemap·robots·privacy.html 을 작성했습니다.
   실제 2차 도메인이 다르면 `index.html`, `privacy.html`, `sitemap.xml`, `robots.txt` 의 주소를 치환하세요.
2. **애드센스 슬롯 발급** — 위 표의 `0000000001~0000000003` 을 실제 슬롯 ID로 바꾸고 주석을 해제.
3. **배포** — 이 작업에서는 GitHub 푸시·Cloudflare Pages 연결을 하지 않았습니다(로컬 완성본만).
   표준 파이프라인(GitHub 새 저장소 → Cloudflare Pages → `*.1yeol.com` DNS → 광고 송출 확인)은 메인 에이전트가 진행하세요.

## 배포 완료 (2026-12-16)
- 라이브: https://qr.1yeol.com (GitHub `stst12345/qr-tool` → Cloudflare Pages `qr-tool`)
- 애드센스 슬롯 3개 반영: 상단 디스플레이 `9062924497` / 중간 인아티클 `8291613350` / 하단 멀티플렉스 `9394096986` (`adsbygoogle.js` 로더 활성화, placeholder 박스 제거)
