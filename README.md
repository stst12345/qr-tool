# 만료 없는 QR코드 생성기 — 평생 무료·만료 없는 정적 QR 1초 생성기

서버 전송·광고 리다이렉트·만료 없이 **100% 브라우저 안에서** 바로 만들어지는 정적 QR코드 생성기입니다.
입력한 값은 어디로도 전송되지 않고, 외부 QR API도 호출하지 않습니다(외부 요청 0건). 서버비 0원, 회원가입 0.
**한국어(KR) / 영어(EN) 완전 다국어** — 헤더 `KR / EN` 토글로 즉시 전환되고, `/en/` 정적 영문 페이지와 `hreflang`·sitemap 으로 글로벌 검색 노출까지 지원합니다.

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
index.html            메인 (KR 정적 · 생성기 · 직답 설명 · 정적/동적 비교표 · Wi-Fi 3단계 · FAQ 5개 · 광고 3슬롯)
style.css             디자인 시스템 (인디고 계열 브랜드, KR/EN 토글, 반응형, A4 인쇄 스타일)
app.js                페이로드 생성 · Canvas/SVG 렌더 · 다운로드 · 인쇄 (네트워크 전송 없음, i18n 문구 연동)
i18n-data.js          KR/EN UI 문구 사전 (window.QR_I18N, 313키 × 2언어)
i18n.js               언어 결정 우선순위 · 즉시 전환 · title/meta/JSON-LD/URL 갱신 · localStorage 저장
en/index.html         정적 영어 메인 (/en/ — lang=en, 영문 title/meta/JSON-LD, hreflang·canonical)
en/privacy.html       정적 영어 개인정보처리방침 (/en/privacy)
tools/build_en.py     i18n-data.js 사전으로 en/ 정적 HTML 생성기 (--check 지원)
vendor/qrcode.min.js  qrcode(=node-qrcode) 1.4.4 브라우저 번들 (MIT, 로컬 번들 — CDN 요청 없음)
vendor/qrcode.LICENSE qrcode 라이선스 원문
privacy.html          개인정보처리방침 (입력값 미전송·미저장, 언어 설정만 localStorage, QR 내용의 공개성, AdSense 쿠키 고지)
ads.txt               google.com, pub-3132562341790872, DIRECT, f08c47fec0942fa0
robots.txt            sitemap.xml, /tests/ · /tools/ 크롤링 제외
sitemap.xml           ko/en + privacy 4개 URL · xhtml:link hreflang alternate
_headers              보안 헤더 + 캐시 헤더 (Cloudflare Pages)
og-image.png          og:image 1200×630 (실제 QR 합성)
tools/make_og.py      og-image.png 생성 스크립트
tests/test_core.py    QR 생성 로직 단위 테스트 77건
tests/test_ui.py      Playwright UI 테스트 136건 + 스크린샷 11장
tests/test_i18n.py    KR/EN 전환 · 영문 정적 SEO · 모바일 테스트 165건
screenshots/          PC·모바일·인쇄·영문 미리보기 스크린샷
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
입력값은 저장하지 않으며(리프레시 시 사라짐) `sessionStorage`·쿠키도 쓰지 않습니다. `localStorage`에는 사용자가 고른 화면 언어(`qr_lang` = `ko`/`en`)만 저장됩니다.

## 다국어 (KR / EN) · 글로벌 SEO

- **언어 결정 우선순위**: 1) URL `?lang=ko|en` · 경로 `/en` → 2) `localStorage.qr_lang` → 3) `navigator.language` (`ko`로 시작하지 않으면 기본 `en`)
- **헤더 토글**: 우측 상단 `KR / EN` 세그먼트 버튼. 클릭 즉시 `<html lang>` · `document.title` · `<meta name="description">` · OG/Twitter 메타 · 화면 전체 문구 · JSON-LD(FAQ 포함) · canonical/og:url 이 전환되고, `localStorage.qr_lang` 에 저장되며 `history.pushState` 로 경로가 `/` ↔ `/en/` 로 맞춰집니다.
- **정적 영문 페이지**: `en/index.html`(`/en/`) · `en/privacy.html`(`/en/privacy`). 소스는 `index.html` · `privacy.html` · `i18n-data.js` 이며 `python3 tools/build_en.py` 로 재생성합니다(런타임은 `i18n.js` 가 같은 사전을 적용).
- **번역 범위**: 탭·입력 placeholder·힌트·보안/크기/오류복원등급 옵션·색상 프리셋·다운로드/인쇄 버튼·실시간 상태/메타/오류 문구·계좌 안내문 payload·직답/비교표/3단계/FAQ·푸터·A4 인쇄 안내판·개인정보처리방침까지 100%.
- **hreflang**: ko(`https://qr.1yeol.com/`) · en(`https://qr.1yeol.com/en/`) · x-default(`https://qr.1yeol.com/`) — 메인·privacy 양쪽에 `<link rel="alternate">` + `sitemap.xml` 의 `xhtml:link`.
- **JSON-LD**: 한국어 `ko-KR`(0 KRW) / 영어 `en`(0 USD) 각각 별도 정적 JSON-LD, 화면 FAQ 문구와 일치.

## SEO · GEO(AI 인용) 구조

- `SoftwareApplication` + `FAQPage` JSON-LD (`@graph`) — `offers` price 0, `featureList` 6개
- FAQ 5개는 화면의 `<details>` 내용과 **글자까지 동일** (테스트로 대조 — ko/en 모두)
- 직답 섹션: “왜 무료 QR 생성기는 나중에 유료로 바뀌거나 만료되나요?” → 만료는 리다이렉트 서버에 의존하는 동적 QR의 문제, 이 도구는 무늬 안에 직접 넣는 정적 QR이라는 설명
- 정적 QR vs 동적 QR 비교표 9행, 매장 Wi-Fi QR 만드는 법 3단계 + 인쇄 팁
- canonical · hreflang(ko/en/x-default) · og:image(1200×630) · twitter card · sitemap · robots

## 애드센스 3슬롯 (활성 · 위치·형식별 분리)

게시자 ID `ca-pub-3132562341790872`. 2026-12-19 송출 활성화 상태이며 KR(`index.html`)·EN(`en/index.html`) 동일하게 유지합니다.

| 위치 | `data-ad-position` | 슬롯 ID | 형식 |
| --- | --- | --- | --- |
| 히어로 아래 · 도구 위 | `top-display` | `9062924497` | 디스플레이 `data-ad-format="auto"` + `data-full-width-responsive="true"` |
| 직답 섹션 아래 · 비교표 앞 | `mid-inarticle` | `8291613350` | 인아티클 `data-ad-layout="in-article" data-ad-format="fluid"` |
| FAQ 아래 · 푸터 위 | `bottom-multiplex` | `9394096986` | 멀티플렉스 `data-ad-format="autorelaxed"` |

## 검증 결과 (2026-12-20)

```bash
LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_core.py   # 77/77
LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py     # 136/136
LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_i18n.py   # 165/165
python3 tools/build_en.py --check                                                      # en/ 최신 확인
```

의존성: `playwright`(chromium), `pillow`, `zxing-cpp`(QR 디코드 검증), `pypdf`(인쇄 PDF 쪽 수 검증).

- **test_core 77건**: QRCore 순수 함수·Canvas/SVG 렌더·zxing-cpp 디코드 왕복(한국어 기본 로케일 ko-KR).
- **test_ui 136건**: 4개 탭·PNG/SVG 다운로드·A4 인쇄 PDF 1장·반응형 5종류(1440~360)·SEO/GEO·활성 애드센스 3슬롯(게시자·슬롯 ID·형식·위치 순서) · AdSense 외 외부 요청 0 · 콘솔 오류 0.
- **test_i18n 165건**: 언어 우선순위 14케이스, `/en/` 정적 페이지 한글 0·영문 메타·hreflang·JSON-LD=화면 FAQ, 영문 동적 문구·오류·계좌 payload·PNG 디코드, KR↔EN 토글(즉시 전환·URL·localStorage·reload 유지), privacy 토글, 영문 360/390/768 가로 넘침 없음.

스크린샷 (`screenshots/`): `01`~`11` (KR 데스크톱·모바일·인쇄) + `12-en-mobile-360`, `13-en-mobile-390`, `14-en-desktop-first`, `15-en-desktop-tool`.
대표 스크린샷은 `attachments/2026-12-16/qr-tool-preview.png`.

## 배포
- 라이브: https://qr.1yeol.com (GitHub `stst12345/qr-tool` → Cloudflare Pages `qr-tool`)
- 영문: https://qr.1yeol.com/en/ , https://qr.1yeol.com/en/privacy
- 애드센스 슬롯 3개 활성: 상단 디스플레이 `9062924497` / 중간 인아티클 `8291613350` / 하단 멀티플렉스 `9394096986`
- 2026-12-20 KR/EN 다국어·정적 영문 페이지·hreflang·sitemap 반영 배포.
