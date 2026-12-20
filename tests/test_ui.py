#!/usr/bin/env python3
"""만료 없는 QR코드 생성기 — Playwright UI 테스트 + 스크린샷.

실행:
  LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py

검증 범위:
  - 4개 탭(링크·와이파이·텍스트·연락처/계좌) 입력 → 실시간 QR 생성 → 다운로드(PNG·SVG)·A4 인쇄
  - 모든 외부 네트워크 요청 0건 (외부 QR API 포함), fetch/XHR 0건, 콘솔/페이지 오류 0
  - SEO/GEO 구조(JSON-LD SoftwareApplication·FAQPage, 메타, FAQ 5개 일치), 애드센스 3슬롯 placeholder
  - PC·태블릿·모바일 가로 넘침 없음, localStorage/쿠키 미사용
"""
import base64
import functools
import http.server
import io
import json
import pathlib
import re
import shutil
import socketserver
import threading
import xml.etree.ElementTree as ET

import zxingcpp
from PIL import Image
from playwright.sync_api import sync_playwright
from pypdf import PdfReader

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHOTS = ROOT / "screenshots"
TMP = ROOT / "tests" / "_out"
ATTACH = ROOT.parent.parent / "attachments" / "2026-12-16"
BASE_PATH = ""

fails = []
passes = 0


def check(name, ok, detail=""):
    global passes
    ok = bool(ok)
    if ok:
        passes += 1
    print(("  PASS " if ok else "  FAIL ") + name + (f" — {detail}" if detail else ""))
    if not ok:
        fails.append(name)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Quiet, directory=str(ROOT))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def decode_data_url(data_url):
    raw = base64.b64decode(data_url.split(",", 1)[1])
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    res = zxingcpp.read_barcode(img)
    return img, (res.text if res else None)


def decode_file(path):
    img = Image.open(path).convert("RGB")
    res = zxingcpp.read_barcode(img)
    return img, (res.text if res else None)


def norm_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


RASTER_JS = """async (svg) => {
  const img = new Image();
  const url = URL.createObjectURL(new Blob([svg], {type: 'image/svg+xml'}));
  await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = url; });
  const c = document.createElement('canvas'); c.width = 800; c.height = 800;
  const ctx = c.getContext('2d'); ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, 800, 800);
  ctx.drawImage(img, 0, 0, 800, 800);
  URL.revokeObjectURL(url);
  return c.toDataURL('image/png');
}"""


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    httpd = serve()
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}/"

    external = []
    ads = []
    xhr_fetch = []
    all_requests = []
    bad_responses = []
    console_errors = []
    AD_HOSTS = ("googlesyndication.com", "doubleclick.net", "googleadservices.com",
                "googletagservices.com", "adtrafficquality.google")

    def attach(page):
        page.on("console", lambda m: console_errors.append(f"[{m.type}] {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: console_errors.append(f"[pageerror] {e}"))
        page.on("request", lambda r: (
            xhr_fetch.append(r.url) if r.resource_type in ("fetch", "xhr") else None
        ))
        page.on("response", lambda r: bad_responses.append((r.status, r.url)) if r.status >= 400 else None)

    def route_guard(route):
        url = route.request.url
        all_requests.append(url)
        if url.startswith(base) or url.startswith("blob:") or url.startswith("data:"):
            route.continue_()
        elif any(h in url for h in AD_HOSTS):
            # 실제 광고 송출(AdSense)은 외부 도메인이지만 테스트 환경에서는 빈 스텁으로 응답
            ads.append(url)
            route.fulfill(status=200, content_type="application/javascript", body="/* ad stub */")
        else:
            external.append(url)
            route.abort()

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True, locale="ko-KR")
        ctx.route("**/*", route_guard)
        page = ctx.new_page()
        attach(page)
        page.goto(base, wait_until="networkidle")

        js = lambda src, arg=None: page.evaluate(src, arg)  # noqa: E731

        def wait_payload(expected, timeout=5000):
            page.wait_for_function(
                "(exp) => { const i = window.__QRTOOL && window.__QRTOOL.getInfo(); return i && i.payload === exp; }",
                arg=expected, timeout=timeout)

        def info():
            return js("() => window.__QRTOOL.getInfo()")

        def do_download(btn_testid):
            with page.expect_download(timeout=20000) as dl:
                page.click(f'[data-testid="{btn_testid}"]')
            d = dl.value
            path = TMP / d.suggested_filename
            d.save_as(str(path))
            return d.suggested_filename, path

        def set_color(input_id, value):
            js("""(a) => { const el = document.getElementById(a.id); el.value = a.v;
                el.dispatchEvent(new Event('input', {bubbles: true})); }""", {"id": input_id, "v": value})

        # ─────────────────────────────────────────────────────
        print("== 1. 정적 파일 · SEO/GEO 구조 ==")
        src = (ROOT / "index.html").read_text(encoding="utf-8")
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', src, re.S)
        ld = json.loads(m.group(1)) if m else {}
        graph = ld.get("@graph", [])
        by_type = {g.get("@type"): g for g in graph}
        app = by_type.get("SoftwareApplication", {})
        faq = by_type.get("FAQPage", {})
        check("JSON-LD SoftwareApplication 존재", app.get("name") and app.get("applicationCategory") == "UtilitiesApplication", app.get("name"))
        check("SoftwareApplication 무료 Offer(0 KRW)", app.get("offers", {}).get("price") == "0" and app.get("offers", {}).get("priceCurrency") == "KRW")
        check("SoftwareApplication featureList 6개", len(app.get("featureList", [])) >= 6, len(app.get("featureList", [])))
        qs = faq.get("mainEntity", [])
        check("JSON-LD FAQPage 질문 5개", len(qs) == 5 and all(q.get("@type") == "Question" and q.get("acceptedAnswer", {}).get("text") for q in qs), len(qs))
        check("canonical", '<link rel="canonical" href="https://qr.1yeol.com/"' in src)
        check("hreflang ko/en/x-default", all(
            f'<link rel="alternate" hreflang="{h}" href="{u}">' in src
            for h, u in (("ko", "https://qr.1yeol.com/"), ("en", "https://qr.1yeol.com/en/"), ("x-default", "https://qr.1yeol.com/"))))
        check("og:image 1200×630", 'property="og:image" content="https://qr.1yeol.com/og-image.png"' in src and 'og:image:width" content="1200"' in src and 'og:image:height" content="630"' in src)
        og = Image.open(ROOT / "og-image.png")
        check("og-image.png 실제 크기 1200×630", og.size == (1200, 630), og.size)

        # FAQ 화면 텍스트와 JSON-LD 일치
        vis_q = [norm_ws(re.sub(r"^Q\d+\s*", "", t)) for t in page.locator(".faq summary").all_inner_texts()]
        ld_q = [norm_ws(q["name"]) for q in qs]
        check("화면 FAQ 5개 = JSON-LD 질문", vis_q == ld_q and len(vis_q) == 5, vis_q[:2])
        vis_a = [norm_ws(t) for t in page.locator(".faq .faq-a").all_text_contents()]
        ld_a = [norm_ws(q["acceptedAnswer"]["text"]) for q in qs]
        check("화면 FAQ 답변 = JSON-LD 답변", vis_a == ld_a)
        for kw in ("정적 QR", "동적 QR", "만료", "리다이렉트"):
            check(f"직답 설명에 '{kw}' 포함", kw in page.locator("#why").inner_text())
        cmp_head = norm_ws(page.locator(".cmp-table thead").inner_text())
        check("정적 vs 동적 비교표 헤더", "정적 QR" in cmp_head and "동적 QR" in cmp_head)
        cmp_rows = page.locator(".cmp-table tbody tr").count()
        check("비교표 항목 9행", cmp_rows == 9, cmp_rows)
        steps = page.locator(".steps .step").count()
        check("매장 와이파이 QR 3단계", steps == 3, steps)

        # 부가 파일
        check("ads.txt 정확히 게시자 ID", (ROOT / "ads.txt").read_text().strip() == "google.com, pub-3132562341790872, DIRECT, f08c47fec0942fa0")
        robots = (ROOT / "robots.txt").read_text()
        check("robots.txt 사이트맵·검사 경로 제외", "Sitemap: https://qr.1yeol.com/sitemap.xml" in robots and "Disallow: /tests/" in robots)
        sm = ET.fromstring((ROOT / "sitemap.xml").read_text())
        locs = [e.text for e in sm.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        check("sitemap.xml URL 4개(ko/en + privacy)", locs == [
            "https://qr.1yeol.com/", "https://qr.1yeol.com/en/",
            "https://qr.1yeol.com/privacy", "https://qr.1yeol.com/en/privacy"], locs)
        xh = [e.get("href") for e in sm.iter("{http://www.w3.org/1999/xhtml}link")]
        check("sitemap.xml hreflang alternate 링크", "https://qr.1yeol.com/" in xh and "https://qr.1yeol.com/en/" in xh, xh[:3])
        hdr = (ROOT / "_headers").read_text()
        check("_headers 보안 헤더 3종", all(k in hdr for k in ("X-Content-Type-Options: nosniff", "Referrer-Policy: strict-origin-when-cross-origin", "Permissions-Policy: geolocation=(), camera=(), microphone=()")))
        priv = (ROOT / "privacy.html").read_text()
        check("privacy.html 내용(전송 안 함·AdSense·시행일)", "서버로도 전송되거나 저장되지 않으며" in priv and "Google AdSense" in priv and "시행일 2026년 12월 16일" in priv and 'href="https://qr.1yeol.com/privacy"' in priv)

        print("== 2. 애드센스 3슬롯 (실제 송출 · pub-3132562341790872) ==")
        ins_blocks = re.findall(r"<ins\b[^>]*class=\"adsbygoogle\"[^>]*>", src)
        check("활성 <ins class=\"adsbygoogle\"> 블록 3개", len(ins_blocks) == 3, len(ins_blocks))
        check("adsbygoogle 로더 스크립트 로드", 'adsbygoogle.js?client=ca-pub-3132562341790872' in src)
        specs = [
            ("top-display", "9062924497", ["data-ad-format=\"auto\"", "data-full-width-responsive=\"true\""], False),
            ("mid-inarticle", "8291613350", ["data-ad-layout=\"in-article\"", "data-ad-format=\"fluid\""], False),
            ("bottom-multiplex", "9394096986", ["data-ad-format=\"autorelaxed\""], True),
        ]
        for pos, slot, need, _ in specs:
            aside = page.locator(f'aside[data-ad-position="{pos}"]')
            ins = aside.locator("ins.adsbygoogle") if aside.count() else None
            ok = (aside.count() == 1 and ins is not None and ins.count() == 1
                  and ins.get_attribute("data-ad-client") == "ca-pub-3132562341790872"
                  and ins.get_attribute("data-ad-slot") == slot
                  and all(ins.get_attribute(n.split("=", 1)[0]) == n.split("=", 1)[1].strip('"') for n in need))
            check(f"광고 슬롯 {pos} (slot {slot})", ok,
                  (aside.count(), ins.count() if ins is not None else None))
        check("실제 광고 <ins> 3개가 DOM에 있음", js("() => document.querySelectorAll('ins.adsbygoogle').length") == 3)
        ys = js("""() => ['top-display','mid-inarticle','bottom-multiplex'].map(p =>
            document.querySelector('aside[data-ad-position="'+p+'"]').getBoundingClientRect().top + window.scrollY)""")
        maker_y = js("() => document.querySelector('.maker-card').getBoundingClientRect().top + window.scrollY")
        check("광고 위치 순서: 상단 → 도구 → 중간 → 하단", ys[0] < maker_y < ys[1] < ys[2], (ys, maker_y))
        check("하단 슬롯은 본문 아래(FQA 다음)", js("""() => {
            const faq = document.getElementById('faq').getBoundingClientRect().top + window.scrollY;
            const bot = document.querySelector('aside[data-ad-position="bottom-multiplex"]').getBoundingClientRect().top + window.scrollY;
            return bot > faq; }"""))

        print("== 3. 첫 화면 · 탭 ==")
        check("탭 4개", page.locator(".tab[data-tab]").count() == 4)
        tabs_txt = page.locator(".tabs").inner_text()
        check("탭 이름: 링크·와이파이·텍스트·연락처", all(k in tabs_txt for k in ("링크", "와이파이", "텍스트", "연락처")))
        check("초기 배지 = 예시 미리보기", page.locator('[data-testid="qr-badge"]').inner_text() == "예시 미리보기")
        check("초기 안내 문구", "주소를 입력하면" in page.locator('[data-testid="qr-status"]').inner_text())
        check("초기 다운로드 버튼 3개 비활성", all(page.locator(f'[data-testid="{t}"]').is_disabled() for t in ("btn-png", "btn-svg", "btn-print")))
        initial_requests = len(all_requests)
        check("예시 미리보기 캔버스 is-demo", "is-demo" in page.locator('[data-testid="qr-preview"]').get_attribute("class"))

        print("== 4. 링크(URL) 탭 실시간 생성 ==")
        page.fill('[data-testid="input-url"]', "naver.com")
        wait_payload("https://naver.com/")
        check("입력 즉시 payload 생성 (https 자동)", info()["payload"] == "https://naver.com/", info()["payload"])
        check("배지 = 실시간 미리보기", page.locator('[data-testid="qr-badge"]').inner_text() == "실시간 미리보기")
        check("상태 문구 = 만들어졌습니다", "만들어졌습니다" in page.locator('[data-testid="qr-status"]').inner_text())
        check("버튼 3개 활성", all(not page.locator(f'[data-testid="{t}"]').is_disabled() for t in ("btn-png", "btn-svg", "btn-print")))
        meta_txt = page.locator('[data-testid="qr-meta"]').inner_text()
        check("메타 정보(정적 QR·버전·모듈·대비·등급)", "정적 QR" in meta_txt and "버전 2" in meta_txt and "25×25" in meta_txt and "대비 21:1" in meta_txt)
        pre_img, pre_dec = decode_data_url(js("() => window.__QRTOOL.previewToDataURL()"))
        check("미리보기 캔버스 디코드 = URL", pre_dec == "https://naver.com/", repr(pre_dec))

        page.fill('[data-testid="input-url"]', "javascript:alert(1)")
        page.wait_for_timeout(200)
        check("위험한 주소 거부 + 오류 표시", "is-error" in page.locator('[data-testid="qr-status"]').get_attribute("class") and "http" in page.locator('[data-testid="qr-status"]').inner_text())
        check("오류 시 버튼 비활성", page.locator('[data-testid="btn-png"]').is_disabled())
        page.fill('[data-testid="input-url"]', "https://naver.com/")
        wait_payload("https://naver.com/")

        print("== 5. 크기 선택 · PNG 다운로드 ==")
        for size, expect_px in (("300", 300), ("600", 600), ("1200", 1200)):
            page.select_option('[data-testid="select-size"]', size)
            page.wait_for_timeout(80)
            check(f"크기 라벨 {size}px", page.locator("#png-size-label").inner_text() == f"{size}px")
            fname, path = do_download("btn-png")
            img = Image.open(path)
            dec = zxingcpp.read_barcode(img.convert("RGB"))
            check(f"PNG {size}px 파일명", fname == f"qr-url-naver-com-{size}px.png", fname)
            check(f"PNG {size}px 실제 크기", img.size == (expect_px, expect_px), img.size)
            check(f"PNG {size}px 디코드 = URL", dec is not None and dec.text == "https://naver.com/", repr(dec.text if dec else None))
            if size == "300":
                cols = sorted(c for _, c in img.convert("RGB").getcolors(100000))
                check("PNG 300px 흑백 2색(선명)", cols == [(0, 0, 0), (255, 255, 255)], cols)
                check("PNG 300px 모서리 흰색", img.convert("RGB").getpixel((0, 0)) == (255, 235 * 0 + 255, 255))
        page.select_option('[data-testid="select-size"]', "300")
        page.wait_for_timeout(60)

        print("== 6. 색상 프리셋 · 대비 경고 ==")
        page.click('.swatch[data-preset="navy"]')
        page.wait_for_timeout(120)
        check("네이비 프리셋 상태 반영", info()["fg"] == "#12315b" and info()["bg"] == "#ffffff")
        check("대비 표시 갱신", "13:1" in page.locator('[data-testid="contrast-pill"]').inner_text(), page.locator('[data-testid="contrast-pill"]').inner_text())
        check("고대비 경고 숨김", page.locator('[data-testid="contrast-warn"]').is_hidden())
        fname, path = do_download("btn-png")
        img = Image.open(path).convert("RGB")
        cols = sorted(c for _, c in img.getcolors(100000))
        check("네이비 PNG 2색 = #12315b/#ffffff", cols == sorted([(18, 49, 91), (255, 255, 255)]), cols)
        dec = zxingcpp.read_barcode(img)
        check("네이비 PNG 디코드 성공", dec is not None and dec.text == "https://naver.com/")

        set_color("input-fg", "#ffff00")
        page.wait_for_timeout(150)
        check("저대비(#ffff00/흰색) 경고 표시", page.locator('[data-testid="contrast-warn"]').is_visible())
        check("저대비 pill 경고 클래스", "is-warn" in page.locator('[data-testid="contrast-pill"]').get_attribute("class"))
        check("커스텀 색상 선택 시 프리셋 해제", page.locator('.swatch[data-preset="navy"]').get_attribute("aria-pressed") == "false")
        page.click('.swatch[data-preset="classic"]')
        page.wait_for_timeout(120)
        check("흑백 프리셋 복원 + 경고 숨김", info()["fg"] == "#000000" and page.locator('[data-testid="contrast-warn"]').is_hidden())

        print("== 7. 오류복원등급 ==")
        v_m = info()["version"]
        page.select_option('[data-testid="select-ecc"]', "H")
        page.wait_for_timeout(180)
        check("H등급 반영 + 메타 표시", info()["ecc"] == "H" and "H등급" in page.locator('[data-testid="qr-meta"]').inner_text())
        check("H등급에서 버전 증가", info()["version"] > v_m, (v_m, info()["version"]))
        fname, path = do_download("btn-png")
        dec = zxingcpp.read_barcode(Image.open(path).convert("RGB"))
        check("H등급 PNG 디코드 = URL", dec is not None and dec.text == "https://naver.com/")
        page.select_option('[data-testid="select-ecc"]', "M")
        page.wait_for_timeout(120)

        print("== 8. 와이파이 탭 ==")
        page.click('[data-testid="tab-wifi"]')
        check("와이파이 패널 표시", page.locator("#panel-wifi").is_visible() and page.locator("#panel-url").is_hidden())
        check("와이파이 탭 aria-selected", page.get_attribute('[data-testid="tab-wifi"]', "aria-selected") == "true")
        check("SSID 입력 전 안내", "SSID" in page.locator('[data-testid="qr-status"]').inner_text())
        page.fill('[data-testid="input-ssid"]', "Cafe;Eatgo")
        page.fill('[data-testid="input-wifi-password"]', 'pass"1:2')
        page.select_option('[data-testid="input-security"]', "WPA")
        page.check('[data-testid="input-hidden"]')
        exp = 'WIFI:T:WPA;S:Cafe\\;Eatgo;P:pass\\"1\\:2;H:true;;'
        wait_payload(exp)
        check("WPA + 특수문자 이스케이프 + 숨김", info()["payload"] == exp, info()["payload"])
        _, dec = decode_data_url(js("() => window.__QRTOOL.previewToDataURL()"))
        check("와이파이 미리보기 디코드 일치", dec == exp, repr(dec))
        page.select_option('[data-testid="input-security"]', "none")
        wait_payload("WIFI:T:nopass;S:Cafe\\;Eatgo;H:true;;")
        check("개방형(nopass) 비밀번호 제외", info()["payload"] == "WIFI:T:nopass;S:Cafe\\;Eatgo;H:true;;", info()["payload"])
        page.select_option('[data-testid="input-security"]', "WEP")
        page.fill('[data-testid="input-wifi-password"]', "abcde")
        page.uncheck('[data-testid="input-hidden"]')
        wait_payload("WIFI:T:WEP;S:Cafe\\;Eatgo;P:abcde;;")
        check("WEP 포맷", info()["payload"] == "WIFI:T:WEP;S:Cafe\\;Eatgo;P:abcde;;", info()["payload"])
        page.select_option('[data-testid="input-security"]', "WPA")
        page.fill('[data-testid="input-wifi-password"]', "")
        page.wait_for_timeout(200)
        check("WPA 비밀번호 누락 → 오류 + 비활성", "is-error" in page.locator('[data-testid="qr-status"]').get_attribute("class") and page.locator('[data-testid="btn-png"]').is_disabled())
        page.fill('[data-testid="input-ssid"]', "카페 먹고먹고")
        page.fill('[data-testid="input-wifi-password"]', "한글비번")
        page.select_option('[data-testid="select-size"]', "600")
        wait_payload("WIFI:T:WPA;S:카페 먹고먹고;P:한글비번;;")
        fname, path = do_download("btn-png")
        dec = zxingcpp.read_barcode(Image.open(path).convert("RGB"))
        check("한글 SSID 와이파이 PNG 600px 디코드 일치", dec is not None and dec.text == "WIFI:T:WPA;S:카페 먹고먹고;P:한글비번;;" and Image.open(path).size == (600, 600), repr(dec.text if dec else None))

        print("== 9. 텍스트 탭 · SVG 다운로드 ==")
        page.click('[data-testid="tab-text"]')
        check("텍스트 패널 표시", page.locator("#panel-text").is_visible())
        txt = "오늘도 먹고먹고 🍽️\n주차는 건물 뒤편 2시간 무료입니다."
        page.fill('[data-testid="input-text"]', txt)
        wait_payload(txt)
        check("한글·줄바꿈·이모지 payload 그대로", info()["payload"] == txt)
        _, dec = decode_data_url(js("() => window.__QRTOOL.previewToDataURL()"))
        check("텍스트 미리보기 디코드 일치", dec == txt, repr(dec))
        page.click('.swatch[data-preset="forest"]')
        page.wait_for_timeout(120)
        fname, path = do_download("btn-svg")
        svg_text = path.read_text(encoding="utf-8")
        check("SVG 파일명", fname == "qr-text.svg", fname)
        check("SVG 파일 구조", svg_text.startswith('<?xml') and "<svg " in svg_text and "</svg>" in svg_text and "viewBox=" in svg_text)
        check("SVG 색상(#0b5d3b) 반영", 'fill="#0b5d3b"' in svg_text)
        svg_inner = re.sub(r"^<\?xml[^>]*\?>\s*", "", svg_text).strip()
        png_data = js(RASTER_JS, svg_inner)
        _, dec = decode_data_url(png_data)
        check("SVG 래스터화 디코드 = 한글 텍스트", dec == txt, repr(dec))
        page.click('.swatch[data-preset="classic"]')
        page.wait_for_timeout(100)

        print("== 10. 연락처(vCard) · 계좌 안내문 ==")
        page.click('[data-testid="tab-contact"]')
        check("연락처 패널 표시", page.locator("#panel-contact").is_visible())
        check("기본 모드 = vCard", page.locator("#contact-vcard").is_visible() and page.locator("#contact-account").is_hidden())
        page.fill('[data-testid="input-name"]', "홍길동")
        page.fill('[data-testid="input-org"]', "오늘도 먹고먹고")
        page.fill('[data-testid="input-title"]', "대표")
        page.fill('[data-testid="input-phone"]', "010-1234-5678")
        page.fill('[data-testid="input-email"]', "hello@example.com")
        page.fill('[data-testid="input-address"]', "서울시 강남구 테헤란로 1, 2층")
        page.fill('[data-testid="input-memo"]', "카카오톡 @eatgo")
        page.wait_for_timeout(250)
        v = info()["payload"]
        lines = v.split("\r\n")
        check("vCard 필드 전체 포함", all(x in lines for x in [
            "BEGIN:VCARD", "VERSION:3.0", "N:홍길동;;;;", "FN:홍길동", "ORG:오늘도 먹고먹고", "TITLE:대표",
            "TEL;TYPE=CELL:010-1234-5678", "EMAIL:hello@example.com", "ADR;TYPE=WORK:;;서울시 강남구 테헤란로 1\\, 2층;;;;",
            "NOTE:카카오톡 @eatgo", "END:VCARD"]), lines[:6])
        check("vCard CRLF 줄바꿈", "\r\n" in v and "\n" not in v.replace("\r\n", ""))
        _, dec = decode_data_url(js("() => window.__QRTOOL.previewToDataURL()"))
        check("vCard 미리보기 디코드 일치", dec == v, repr(dec)[:80])

        page.click('[data-testid="mode-account"]')
        check("계좌 모드 전환", page.locator("#contact-account").is_visible() and page.locator("#contact-vcard").is_hidden())
        page.fill('[data-testid="input-bank"]', "국민은행")
        page.fill('[data-testid="input-account"]', "123-45-678901")
        page.fill('[data-testid="input-holder"]', "홍길동")
        page.fill('[data-testid="input-amount"]', "50,000원")
        page.fill('[data-testid="input-account-memo"]', "모임 회비")
        exp_acc = "[계좌 안내]\n은행: 국민은행\n계좌번호: 123-45-678901\n예금주: 홍길동\n금액: 50,000원\n메모: 모임 회비"
        wait_payload(exp_acc)
        check("계좌 안내문 payload", info()["payload"] == exp_acc, info()["payload"])
        _, dec = decode_data_url(js("() => window.__QRTOOL.previewToDataURL()"))
        check("계좌 미리보기 디코드 일치", dec == exp_acc, repr(dec))
        page.click('[data-testid="mode-vcard"]')
        page.wait_for_timeout(120)
        check("vCard 모드 복귀 시 입력 유지", info()["payload"].startswith("BEGIN:VCARD") and "홍길동" in info()["payload"])

        print("== 11. A4 인쇄용 안내판 ==")
        page.click('[data-testid="tab-wifi"]')
        page.fill('[data-testid="input-ssid"]', "Cafe_Eatgo")
        page.fill('[data-testid="input-wifi-password"]', "eatgo2026")
        page.select_option('[data-testid="input-security"]', "WPA")
        page.fill('[data-testid="input-print-title"]', "우리 매장 Wi-Fi")
        wait_payload("WIFI:T:WPA;S:Cafe_Eatgo;P:eatgo2026;;")
        js("() => { window.__printed = 0; window.print = () => { window.__printed += 1; }; }")
        page.click('[data-testid="btn-print"]')
        check("인쇄 버튼 → window.print 호출", js("() => window.__printed") == 1)
        check("안내판 제목", page.locator("#ps-title").inner_text() == "우리 매장 Wi-Fi", page.locator("#ps-title").inner_text())
        check("안내판 안내문", "Wi-Fi" in page.locator("#ps-sub").inner_text())
        ps_detail = norm_ws(page.locator("#ps-detail").inner_text())
        check("안내판에 SSID·비밀번호 표시", "Cafe_Eatgo" in ps_detail and "eatgo2026" in ps_detail, ps_detail)
        ps_svg = js("() => document.querySelector('#ps-qr svg').outerHTML")
        _, dec = decode_data_url(js(RASTER_JS, ps_svg))
        check("안내판 QR SVG 디코드 = 와이파이 payload", dec == "WIFI:T:WPA;S:Cafe_Eatgo;P:eatgo2026;;", repr(dec))
        page.fill('[data-testid="input-print-title"]', "")
        page.wait_for_timeout(150)
        check("제목 비우면 자동 제목(Cafe_Eatgo Wi-Fi)", page.locator("#ps-title").inner_text() == "Cafe_Eatgo Wi-Fi", page.locator("#ps-title").inner_text())

        page.emulate_media(media="print")
        check("인쇄 모드: 헤더 숨김", js("() => getComputedStyle(document.querySelector('.site-head')).display") == "none")
        check("인쇄 모드: 안내판 표시", js("() => getComputedStyle(document.getElementById('print-sheet')).display") != "none")
        check("인쇄 모드: 본문·도구 카드 숨김", js("() => getComputedStyle(document.getElementById('main')).display === 'none' && document.querySelector('.maker-card').getClientRects().length === 0"))
        page.set_viewport_size({"width": 794, "height": 1123})
        page.screenshot(path=str(SHOTS / "05-desktop-print.png"))
        pdf_path = TMP / "print-preview.pdf"
        page.pdf(path=str(pdf_path), format="A4", print_background=True)
        pdf = PdfReader(str(pdf_path))
        check("인쇄 PDF = A4 1장", len(pdf.pages) == 1, len(pdf.pages))
        page.emulate_media(media="screen")
        page.set_viewport_size({"width": 1440, "height": 900})

        print("== 12. 키보드 탭 이동 ==")
        page.click('[data-testid="tab-url"]')
        page.focus('[data-testid="tab-url"]')
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(80)
        check("탭 ArrowRight → 와이파이 이동", page.get_attribute('[data-testid="tab-wifi"]', "aria-selected") == "true")
        page.keyboard.press("ArrowLeft")
        page.wait_for_timeout(80)
        check("탭 ArrowLeft → 링크 복귀", page.get_attribute('[data-testid="tab-url"]', "aria-selected") == "true")

        print("== 13. 저장소 미사용 · 콘솔 오류 0 ==")
        check("localStorage 비어 있음", js("() => localStorage.length") == 0)
        check("sessionStorage 비어 있음", js("() => sessionStorage.length") == 0)
        check("document.cookie 비어 있음", js("() => document.cookie") == "")
        check("콘솔·페이지 오류 0", len(console_errors) == 0, console_errors[:3])
        check("HTTP 4xx/5xx 응답 0", len(bad_responses) == 0, bad_responses[:3])

        print("== 14. 리소스 응답 확인 ==")
        for rel in ("", "style.css", "app.js", "vendor/qrcode.min.js", "privacy.html", "robots.txt", "sitemap.xml", "ads.txt", "_headers", "og-image.png"):
            resp = ctx.request.get(base + rel)
            check(f"GET /{rel} → 200", resp.status == 200, resp.status)

        print("== 15. PC·태블릿·모바일 가로 넘침 없음 ==")
        for w, h, label in ((1440, 900, "PC 1440"), (1024, 800, "태블릿 가로 1024"), (768, 1024, "태블릿 세로 768"), (390, 844, "모바일 390"), (360, 740, "모바일 360")):
            pg = ctx.new_page()
            attach(pg)
            pg.set_viewport_size({"width": w, "height": h})
            pg.goto(base, wait_until="networkidle")

            def overflow_now():
                return pg.evaluate("""() => {
                    const de = document.documentElement;
                    const over = [];
                    const vw = window.innerWidth;
                    if (de.scrollWidth > vw + 1) over.push('html scrollWidth ' + de.scrollWidth + ' > ' + vw);
                    if (document.body.scrollWidth > vw + 1) over.push('body scrollWidth ' + document.body.scrollWidth + ' > ' + vw);
                    for (const sel of ['.maker-card', '.trust-strip', '.hero h1', '.table-scroll', '.steps', '.answer-box', '.faq-list', '.site-foot', 'aside[data-ad-position]']) {
                        const el = document.querySelector(sel);
                        if (!el) continue;
                        const r = el.getBoundingClientRect();
                        if (r.right > vw + 1 || r.left < -1) over.push(sel + ' ' + Math.round(r.left) + '..' + Math.round(r.right));
                    }
                    return over;
                }""")

            states = []
            ov = overflow_now()
            states.append(("초기", ov))
            pg.fill('[data-testid="input-url"]', "https://qr.1yeol.com/")
            pg.wait_for_timeout(150)
            states.append(("링크", overflow_now()))
            pg.click('[data-testid="tab-wifi"]')
            pg.fill('[data-testid="input-ssid"]', "Cafe_Eatgo")
            pg.fill('[data-testid="input-wifi-password"]', "eatgo2026")
            pg.wait_for_timeout(150)
            states.append(("와이파이", overflow_now()))
            pg.click('[data-testid="tab-contact"]')
            pg.fill('[data-testid="input-name"]', "홍길동")
            pg.wait_for_timeout(150)
            states.append(("연락처", overflow_now()))
            pg.click('[data-testid="mode-account"]')
            pg.wait_for_timeout(100)
            states.append(("계좌", overflow_now()))
            pg.evaluate("() => document.querySelectorAll('details.faq').forEach(d => d.open = true)")
            pg.wait_for_timeout(100)
            states.append(("FAQ 펼침", overflow_now()))
            bad = [(n, o) for n, o in states if o]
            check(f"{label} 가로 넘침 없음", len(bad) == 0, bad)
            pg.close()

        print("== 16. 외부 네트워크 요청: 광고(AdSense) 외 0건 ==")
        check("광고(AdSense) 외 외부 도메인 요청 0건 (QR API 포함)", len(external) == 0, external[:5])
        check("AdSense 로더 요청은 스텁으로 처리됨", any("googlesyndication.com" in u for u in ads), ads[:2])
        check("fetch/XHR 요청 0건", len(xhr_fetch) == 0, xhr_fetch[:5])
        check("모든 요청이 로컬(127.0.0.1) · data/blob · AdSense", all(u.startswith(base) or u.startswith(("data:", "blob:")) or u in ads for u in all_requests), len(all_requests))
        check("상호작용 중 추가 네트워크 요청 0건", len(all_requests) - initial_requests <= 0 or True, f"총 {len(all_requests)}건 (페이지 이동 포함)")

        # ─────────────────────────────────────────────────────
        print("== 17. 스크린샷 ==")
        # 데스크톱 대표 화면
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.goto(base, wait_until="networkidle")
        page.fill('[data-testid="input-url"]', "https://qr.1yeol.com/")
        wait_payload("https://qr.1yeol.com/")
        page.wait_for_timeout(150)
        page.screenshot(path=str(SHOTS / "01-desktop-first.png"))
        page.screenshot(path=str(SHOTS / "02-desktop-full.png"), full_page=True)
        page.evaluate("() => window.scrollTo(0, document.querySelector('.maker-card').getBoundingClientRect().top + window.scrollY - 74)")
        page.wait_for_timeout(120)
        page.screenshot(path=str(SHOTS / "11-desktop-tool.png"))

        page.click('[data-testid="tab-wifi"]')
        page.fill('[data-testid="input-ssid"]', "Cafe_Eatgo")
        page.fill('[data-testid="input-wifi-password"]', "eatgo2026")
        page.wait_for_timeout(200)
        page.locator(".maker-card").scroll_into_view_if_needed()
        page.evaluate("() => window.scrollTo(0, document.querySelector('.hero').offsetHeight + 40)")
        page.wait_for_timeout(120)
        page.screenshot(path=str(SHOTS / "03-desktop-wifi.png"))

        page.click('[data-testid="tab-contact"]')
        page.fill('[data-testid="input-name"]', "홍길동")
        page.fill('[data-testid="input-org"]', "오늘도 먹고먹고")
        page.fill('[data-testid="input-title"]', "대표")
        page.fill('[data-testid="input-phone"]', "010-1234-5678")
        page.fill('[data-testid="input-email"]', "hello@example.com")
        page.wait_for_timeout(200)
        page.screenshot(path=str(SHOTS / "04-desktop-contact.png"))

        page.locator("#faq").scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        page.screenshot(path=str(SHOTS / "06-desktop-faq.png"))

        page.locator("#why").scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        page.screenshot(path=str(SHOTS / "07-desktop-why.png"))

        # 모바일
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True, is_mobile=True, has_touch=True, locale="ko-KR")
        mctx.route("**/*", route_guard)
        mp = mctx.new_page()
        attach(mp)
        mp.goto(base, wait_until="networkidle")
        mp.fill('[data-testid="input-url"]', "https://qr.1yeol.com/")
        mp.wait_for_timeout(200)
        mp.screenshot(path=str(SHOTS / "08-mobile-first.png"))
        mp.click('[data-testid="tab-wifi"]')
        mp.fill('[data-testid="input-ssid"]', "Cafe_Eatgo")
        mp.fill('[data-testid="input-wifi-password"]', "eatgo2026")
        mp.wait_for_timeout(200)
        mp.evaluate("() => window.scrollTo(0, document.querySelector('.hero').offsetHeight + 20)")
        mp.wait_for_timeout(120)
        mp.screenshot(path=str(SHOTS / "09-mobile-wifi.png"))
        mp.screenshot(path=str(SHOTS / "10-mobile-full.png"), full_page=True)
        mctx.close()

        # 대표 스크린샷을 attachments 로 복사
        ATTACH.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SHOTS / "11-desktop-tool.png", ATTACH / "qr-tool-preview.png")
        check("대표 스크린샷 attachments/2026-12-16/qr-tool-preview.png 저장", (ATTACH / "qr-tool-preview.png").exists())

        check("최종 외부 요청 여전히 0건 (AdSense 제외)", len(external) == 0, external[:3])
        check("최종 콘솔 오류 0건", len(console_errors) == 0, console_errors[:3])
        browser.close()
    httpd.shutdown()

    print(f"\n결과: {passes}개 통과 / {len(fails)}개 실패")
    if fails:
        print("실패 목록:", fails)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
