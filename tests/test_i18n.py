#!/usr/bin/env python3
"""qr.1yeol.com — KR/EN 다국어 UI · 글로벌 SEO 테스트 (Playwright).

실행:
  LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_i18n.py

검증 범위:
  - 언어 결정 우선순위 (?lang= / /en 경로 → localStorage → navigator.language)
  - 헤더 KR/EN 토글의 즉시 전환(HTML lang·title·meta description·본문·JSON-LD·URL·localStorage)
  - 영어 UI 100% 번역(탭·placeholder·옵션·버튼·상태/오류·설명·FAQ·인쇄 안내판)과 한국어 복귀
  - 영문 정적 HTML(en/index.html, en/privacy.html)의 SEO(head/lang/canonical/hreflang/JSON-LD/광고 3슬롯)
  - 영어 UI에서 QR 생성·디코드 왕복(PNG·미리보기)과 오류 문구
  - 영어 화면 모바일(360/390px) 가로 넘침 없음, 콘솔 오류 0, 광고 외 외부 요청 0
"""
import base64
import functools
import http.server
import io
import json
import pathlib
import re
import socketserver
import subprocess
import sys
import threading

import zxingcpp
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
TMP = ROOT / "tests" / "_out"
fails = []
passes = 0

AD_HOSTS = ("googlesyndication.com", "doubleclick.net", "googleadservices.com",
            "googletagservices.com", "adtrafficquality.google")
HANGUL = re.compile(r"[\uac00-\ud7a3]")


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


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def main():
    TMP.mkdir(parents=True, exist_ok=True)
    httpd = serve()
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}/"

    console_errors = []
    external = []
    ads = []
    xhr_fetch = []

    def guard(route):
        url = route.request.url
        if url.startswith(base) or url.startswith(("data:", "blob:")):
            route.continue_()
        elif any(h in url for h in AD_HOSTS):
            ads.append(url)
            route.fulfill(status=200, content_type="application/javascript", body="/* ad stub */")
        else:
            external.append(url)
            route.abort()

    def open_page(browser, path="", locale="ko-KR", init_script=None, viewport=None, **kw):
        ctx = browser.new_context(locale=locale, viewport=viewport or {"width": 1280, "height": 900}, **kw)
        ctx.route("**/*", guard)
        if init_script:
            ctx.add_init_script(init_script)
        page = ctx.new_page()
        page.on("console", lambda m: console_errors.append(f"[{path}] {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: console_errors.append(f"[{path}] {e}"))
        page.on("request", lambda r: xhr_fetch.append(r.url) if r.resource_type in ("fetch", "xhr") else None)
        page.goto(base + path, wait_until="networkidle")
        return ctx, page

    def lang_of(page):
        return page.evaluate("() => document.documentElement.lang")

    def ld_of(page):
        return page.evaluate(
            "() => JSON.parse(document.querySelector('script[type=\"application/ld+json\"]').textContent)"
        )

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])

        # ─────────────────────────────────────────────
        print("== 1. 언어 결정 우선순위 ==")
        cases = [
            ("ko-KR", "", None, "ko", "navigator ko → ko"),
            ("en-US", "", None, "en", "navigator en → 기본 en"),
            ("en-US", "?lang=ko", None, "ko", "?lang=ko → ko"),
            ("ko-KR", "?lang=en", None, "en", "?lang=en → en"),
            ("en-US", "en/", None, "en", "/en/ 경로 → en (ko가 아닌 브라우저)"),
            ("ko-KR", "en/", None, "en", "/en/ 경로 → en (ko 브라우저도)"),
            ("en-US", "", "localStorage.setItem('qr_lang','ko')", "ko", "localStorage ko → ko"),
            ("ko-KR", "", "localStorage.setItem('qr_lang','en')", "en", "localStorage en → en"),
            ("ko-KR", "en/", "localStorage.setItem('qr_lang','ko')", "en", "/en 경로가 localStorage보다 우선"),
            ("ko-KR", "?lang=en", "localStorage.setItem('qr_lang','ko')", "en", "?lang=en 이 localStorage보다 우선"),
            ("en-US", "?lang=ko", "localStorage.setItem('qr_lang','en')", "ko", "?lang=ko 가 localStorage보다 우선"),
            ("en-US", "en/?lang=ko", None, "ko", "?lang=ko 가 /en 경로보다 우선"),
            ("en-US", "?lang=EN", None, "en", "?lang=EN 대문자 허용"),
            ("ko-KR", "?lang=xx", "localStorage.setItem('qr_lang','en')", "en", "알 수 없는 ?lang 은 무시"),
        ]
        for loc, path, init, want, label in cases:
            ctx, page = open_page(browser, path, locale=loc, init_script=init)
            got = lang_of(page)
            title = page.title()
            check(f"우선순위 · {label}", got == want, f"lang={got}")
            if want == "en":
                check(f"  └ {label}: 영문 title", "Free QR Code Generator" in title, title[:50])
            else:
                check(f"  └ {label}: 한국어 title", "만료 없는 QR코드 생성기" in title, title[:50])
            ctx.close()

        # ─────────────────────────────────────────────
        print("== 2. 정적 HTML · 글로벌 SEO ==")
        ko_src = (ROOT / "index.html").read_text(encoding="utf-8")
        en_src = (ROOT / "en" / "index.html").read_text(encoding="utf-8")
        enc_src = (ROOT / "en" / "privacy.html").read_text(encoding="utf-8")
        check("ko index.html html lang=ko", '<html lang="ko">' in ko_src)
        check("en index.html html lang=en", '<html lang="en">' in en_src)
        check("ko canonical", '<link rel="canonical" href="https://qr.1yeol.com/"' in ko_src)
        check("en canonical /en/", '<link rel="canonical" href="https://qr.1yeol.com/en/"' in en_src)
        for label, src in (("ko", ko_src), ("en", en_src)):
            check(f"{label} hreflang ko", '<link rel="alternate" hreflang="ko" href="https://qr.1yeol.com/">' in src)
            check(f"{label} hreflang en", '<link rel="alternate" hreflang="en" href="https://qr.1yeol.com/en/">' in src)
            check(f"{label} hreflang x-default", '<link rel="alternate" hreflang="x-default" href="https://qr.1yeol.com/">' in src)
        check("ko index.html 에 영문 링크 없음(한국어 정적 유지)", "만료 없는 QR코드" in ko_src and "Free QR Code Generator" not in ko_src)

        # 정적 영어 HTML에 한글 잔존 없음 (본문·속성 전체)
        en_soup_text = re.sub(r"<script.*?</script>", " ", en_src, flags=re.S)
        en_soup_text = re.sub(r"<style.*?</style>", " ", en_soup_text, flags=re.S)
        en_soup_text = re.sub(r"<[^>]+>", " ", en_soup_text)
        check("en index.html 정적 텍스트에 한글 0", not HANGUL.search(en_soup_text), HANGUL.findall(en_soup_text)[:5])
        en_nc = re.sub(r"<!--.*?-->", " ", en_src, flags=re.S)
        en_nc = re.sub(r"<script.*?</script>", " ", en_nc, flags=re.S)
        check("en index.html 주석 제외 전체(속성 포함)에 한글 0", not HANGUL.search(en_nc), HANGUL.findall(en_nc)[:5])
        enc_visible = re.sub(r"<[^>]+>", " ", re.sub(r"<style.*?</style>", " ", enc_src, flags=re.S))
        check("en privacy.html 텍스트에 한글 0", not HANGUL.search(enc_visible), HANGUL.findall(enc_visible)[:5])
        check("en privacy canonical", '<link rel="canonical" href="https://qr.1yeol.com/en/privacy"' in enc_src)
        check("en privacy hreflang", 'hreflang="en" href="https://qr.1yeol.com/en/privacy"' in enc_src and 'hreflang="ko" href="https://qr.1yeol.com/privacy"' in enc_src)
        check("en 페이지 정적 자산 절대 경로", 'src="/app.js' in en_src and 'href="/style.css' in en_src and 'src="/i18n.js' in en_src)

        # 정적 영문 JSON-LD
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', en_src, re.S)
        eld = json.loads(m.group(1)) if m else {}
        eg = {g.get("@type"): g for g in eld.get("@graph", [])}
        eapp, efaq = eg.get("SoftwareApplication", {}), eg.get("FAQPage", {})
        check("en JSON-LD SoftwareApplication", eapp.get("inLanguage") == "en" and eapp.get("url") == "https://qr.1yeol.com/en/", eapp.get("name"))
        check("en JSON-LD Offer 0 USD", eapp.get("offers", {}).get("price") == "0" and eapp.get("offers", {}).get("priceCurrency") == "USD")
        check("en JSON-LD featureList 6개", len(eapp.get("featureList", [])) == 6)
        check("en JSON-LD FAQ 5개", len(efaq.get("mainEntity", [])) == 5)
        check("en JSON-LD 에 한글 0", not HANGUL.search(json.dumps(eld, ensure_ascii=False)))

        # 광고 3슬롯 (ko/en 모두 동일하게 유지)
        for label, src in (("ko", ko_src), ("en", en_src)):
            ins_blocks = re.findall(r'<ins\b[^>]*class="adsbygoogle"[^>]*>', src)
            check(f"{label} 애드센스 활성 <ins> 3개", len(ins_blocks) == 3, len(ins_blocks))
            check(f"{label} 게시자 ID pub-3132562341790872 ×3", src.count('data-ad-client="ca-pub-3132562341790872"') == 3)
            check(f"{label} 슬롯 ID 3종 유지",
                  all(f'data-ad-slot="{s}"' in src for s in ("9062924497", "8291613350", "9394096986")))
            check(f"{label} adsbygoogle 로더", "adsbygoogle.js?client=ca-pub-3132562341790872" in src)

        # 빌드 산출물 최신 여부
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "build_en.py"), "--check"], capture_output=True, text=True)
        check("tools/build_en.py --check (en/ 페이지 최신)", r.returncode == 0, (r.stdout + r.stderr).strip())

        # ─────────────────────────────────────────────
        print("== 3. 영문 정적 페이지(/en/) 렌더 · SEO ==")
        ctx, page = open_page(browser, "en/", locale="ko-KR")
        check("/en/ html lang=en", lang_of(page) == "en")
        check("/en/ title 영문", page.title().startswith("Free QR Code Generator"), page.title()[:40])
        desc = page.locator('meta[name="description"]').get_attribute("content")
        check("/en/ meta description 영문", desc and desc.startswith("Create static QR codes") and not HANGUL.search(desc))
        kw = page.locator('meta[name="keywords"]').get_attribute("content")
        check("/en/ meta keywords 영문", kw and "QR code generator" in kw and not HANGUL.search(kw))
        check("/en/ og:locale en_US", page.locator('meta[property="og:locale"]').get_attribute("content") == "en_US")
        check("/en/ og:url /en/", page.locator('meta[property="og:url"]').get_attribute("content") == "https://qr.1yeol.com/en/")
        check("/en/ canonical /en/", page.locator('link[rel="canonical"]').get_attribute("href") == "https://qr.1yeol.com/en/")
        body_text = page.locator("body").inner_text()
        check("/en/ 렌더 본문 한글 0", not HANGUL.search(body_text), HANGUL.findall(body_text)[:5])
        attrs = page.evaluate("""() => {
            const out = [];
            document.querySelectorAll('[placeholder],[aria-label],[title]').forEach(el => {
                ['placeholder','aria-label','title'].forEach(a => { const v = el.getAttribute(a); if (v) out.push(v); });
            });
            document.querySelectorAll('option').forEach(o => out.push(o.textContent));
            return out.join(' ');
        }""")
        check("/en/ placeholder·aria-label·title·option 한글 0", not HANGUL.search(attrs), HANGUL.findall(attrs)[:5])
        check("/en/ 탭 영문", all(k in page.locator(".tabs").inner_text() for k in ("Link", "Wi-Fi", "Text", "Contact")))
        check("/en/ 초기 상태 문구 영문", page.locator("#qr-status").inner_text() == "Enter a link and your QR code appears instantly.", page.locator("#qr-status").inner_text())
        check("/en/ 초기 배지 영문", page.locator("#qr-badge").inner_text() == "Sample preview")
        check("/en/ 초기 메타 영문", page.locator("#qr-meta").inner_text() == "Static QR · Version 2 · Modules 25×25 · Contrast 21:1 · Level M", page.locator("#qr-meta").inner_text())
        check("/en/ 대비 pill 영문", page.locator("#contrast-pill").inner_text() == "Contrast 21:1")
        check("/en/ 토글 EN 활성", page.locator('[data-testid="lang-en"]').get_attribute("aria-pressed") == "true" and page.locator('[data-testid="lang-ko"]').get_attribute("aria-pressed") == "false")
        check("/en/ 다운로드 버튼 영문", "Download PNG" in page.locator("#btn-png").inner_text() and page.locator("#btn-svg").inner_text() == "SVG Vector")
        check("/en/ 인쇄 버튼 영문", "Print A4 sign" in page.locator("#btn-print").inner_text())
        opt_txt = page.evaluate("""() => [...document.querySelectorAll('#select-size option, #select-ecc option')].map(o => o.textContent).join(' | ')""")
        check("/en/ 크기·등급 옵션 영문", all(k in opt_txt for k in ("300px (web & social)", "600px (cards & stickers)", "1200px (poster print)", "L · 7% recovery", "M · 15% recovery (recommended)", "Q · 25% recovery", "H · 30% recovery")), opt_txt)
        check("/en/ 비교표 9행 · 영문 헤더", page.locator(".cmp-table tbody tr").count() == 9 and "Static QR" in page.locator(".cmp-table thead").inner_text() and "Dynamic QR" in page.locator(".cmp-table thead").inner_text())
        check("/en/ 3단계 영문", page.locator(".steps .step").count() == 3 and "3 steps" in page.locator("#wifi-guide").inner_text())
        # 화면 FAQ = 정적 JSON-LD FAQ
        vis_q = [norm(t) for t in page.locator(".faq .faq-q").all_inner_texts()]
        ld_q = [norm(q["name"]) for q in efaq.get("mainEntity", [])]
        check("/en/ 화면 FAQ 질문 5개 = 정적 JSON-LD", vis_q == ld_q and len(vis_q) == 5, vis_q[:1])
        vis_a = [norm(t) for t in page.locator(".faq .faq-a p").all_text_contents()]
        ld_a = [norm(q["acceptedAnswer"]["text"]) for q in efaq.get("mainEntity", [])]
        check("/en/ 화면 FAQ 답변 = 정적 JSON-LD", vis_a == ld_a, (vis_a[:1], ld_a[:1]))
        ctx.close()

        # ─────────────────────────────────────────────
        print("== 4. 영문 UI 기능 · 동적 문구 · QR 디코드 ==")
        ctx, page = open_page(browser, "en/", locale="en-US", accept_downloads=True)
        info = lambda: page.evaluate("() => window.__QRTOOL.getInfo()")  # noqa: E731

        page.fill("#input-url", "example.com")
        page.wait_for_function("() => { const i = window.__QRTOOL.getInfo(); return i && i.payload === 'https://example.com/'; }")
        check("EN URL 생성 payload", info()["payload"] == "https://example.com/")
        st = page.locator("#qr-status").inner_text()
        check("EN 상태 문구", st == "QR code created · 20 bytes", st)
        check("EN 배지", page.locator("#qr-badge").inner_text() == "Live preview")
        mt = page.locator("#qr-meta").inner_text()
        check("EN 메타 문구", mt == "Static QR · Version 2 · Modules 25×25 · Contrast 21:1 · Level M", mt)
        _, dec = decode_data_url(page.evaluate("() => window.__QRTOOL.previewToDataURL()"))
        check("EN 미리보기 디코드 = URL", dec == "https://example.com/", dec)
        with page.expect_download() as dl:
            page.click('[data-testid="btn-png"]')
        d = dl.value
        path = TMP / ("en-" + d.suggested_filename)
        d.save_as(str(path))
        img = Image.open(path).convert("RGB")
        res = zxingcpp.read_barcode(img)
        check("EN PNG 다운로드 파일명", d.suggested_filename == "qr-url-example-com-600px.png", d.suggested_filename)
        check("EN PNG 디코드 = URL", img.size == (600, 600) and res is not None and res.text == "https://example.com/")

        page.fill("#input-url", "javascript:alert(1)")
        page.wait_for_timeout(200)
        st = page.locator("#qr-status").inner_text()
        check("EN 오류 문구(스킴)", "is-error" in page.locator("#qr-status").get_attribute("class") and "Only http:// or https://" in st, st)
        check("EN 오류 시 버튼 비활성", page.locator("#btn-png").is_disabled())
        page.fill("#input-url", "not a url")
        page.wait_for_timeout(200)
        check("EN 오류 문구(공백)", "A link cannot contain spaces." in page.locator("#qr-status").inner_text(), page.locator("#qr-status").inner_text())

        # Wi-Fi
        page.fill("#input-url", "")
        page.click('[data-testid="tab-wifi"]')
        check("EN Wi-Fi 초기 안내", "Enter the network name (SSID) to create a Wi-Fi QR code." == page.locator("#qr-status").inner_text(), page.locator("#qr-status").inner_text())
        check("EN Wi-Fi 라벨", all(k in page.locator("#panel-wifi").inner_text() for k in ("Network name (SSID)", "Password", "Security", "Hidden network (SSID not broadcast)")))
        check("EN Wi-Fi placeholder", page.locator("#input-ssid").get_attribute("placeholder") == "e.g. Cafe_Free_WiFi" and page.locator("#input-wifi-password").get_attribute("placeholder") == "Leave blank if there is no password")
        check("EN 보안 옵션 None (Open)", "None (Open)" in page.evaluate("() => [...document.querySelectorAll('#input-security option')].map(o=>o.textContent).join('|')"))
        page.fill("#input-ssid", "Cafe Free")
        page.wait_for_timeout(150)
        check("EN WPA 비밀번호 누락 오류", "Enter a password or change the security type" in page.locator("#qr-status").inner_text(), page.locator("#qr-status").inner_text())
        page.fill("#input-wifi-password", "pass1234")
        page.wait_for_function("() => { const i = window.__QRTOOL.getInfo(); return i && i.payload === 'WIFI:T:WPA;S:Cafe Free;P:pass1234;;'; }")
        check("EN Wi-Fi payload 동일", info()["payload"] == "WIFI:T:WPA;S:Cafe Free;P:pass1234;;")
        _, dec = decode_data_url(page.evaluate("() => window.__QRTOOL.previewToDataURL()"))
        check("EN Wi-Fi 미리보기 디코드", dec == "WIFI:T:WPA;S:Cafe Free;P:pass1234;;", dec)
        check("EN Wi-Fi 인쇄 제목 자동", page.locator("#ps-title").inner_text() == "Cafe Free Wi-Fi", page.locator("#ps-title").inner_text())
        check("EN 인쇄 부제", page.locator("#ps-sub").inner_text() == "Scan with your camera to connect to Wi-Fi automatically", page.locator("#ps-sub").inner_text())
        psd = norm(page.locator("#ps-detail").inner_text())
        check("EN 인쇄 상세 라벨", "Network" in psd and "Password" in psd and "Security" in psd, psd)
        check("EN 인쇄 하단 문구", "Do not trim the white margin" in page.locator(".ps-foot").inner_text())

        # Text
        page.click('[data-testid="tab-text"]')
        check("EN 텍스트 안내", page.locator("#qr-status").inner_text() == "Enter some text and your QR code appears instantly.", page.locator("#qr-status").inner_text())
        check("EN 텍스트 라벨·placeholder", page.locator('[data-i18n="text.label"]').inner_text() == "Text or note to encode" and page.locator("#input-text").get_attribute("placeholder").startswith("e.g. Parking is free"))
        page.fill("#input-text", "Hello world")
        page.wait_for_timeout(150)
        check("EN 텍스트 payload", info()["payload"] == "Hello world")

        # Contact (vCard)
        page.click('[data-testid="tab-contact"]')
        check("EN 연락처 초기 안내", page.locator("#qr-status").inner_text() == "Enter a name to create a contact (vCard) QR code.", page.locator("#qr-status").inner_text())
        ct = page.locator("#panel-contact").inner_text()
        check("EN 연락처 모드 버튼", "Business card · Contact (vCard)" in ct and "Bank transfer info" in ct)
        check("EN 연락처 라벨", all(k in ct for k in ("Name", "Required", "Company", "Job title · Role", "Phone", "Email", "Address", "Note")))
        check("EN 연락처 placeholder", page.locator("#input-name").get_attribute("placeholder") == "e.g. Jane Doe" and page.locator("#input-email").get_attribute("placeholder") == "e.g. hello@example.com")
        page.fill("#input-name", "Jane Doe")
        page.fill("#input-phone", "+1 555 123 4567")
        page.wait_for_timeout(150)
        check("EN vCard payload", "FN:Jane Doe" in info()["payload"] and "TEL;TYPE=CELL:+1 555 123 4567" in info()["payload"], info()["payload"][:80])
        page.click('[data-testid="mode-account"]')
        at = page.locator("#panel-contact").inner_text()
        check("EN 계좌 라벨", all(k in at for k in ("Bank", "Account holder", "Account number", "Amount (optional)", "Note (optional)")))
        page.fill("#input-bank", "Chase")
        page.fill("#input-account", "123-45-678901")
        page.fill("#input-holder", "Jane Doe")
        page.fill("#input-amount", "$50")
        page.fill("#input-account-memo", "Dinner")
        exp_acc = "[Bank Transfer Info]\nBank: Chase\nAccount No.: 123-45-678901\nAccount Holder: Jane Doe\nAmount: $50\nNote: Dinner"
        page.wait_for_function("(exp) => { const i = window.__QRTOOL.getInfo(); return i && i.payload === exp; }", arg=exp_acc)
        check("EN 계좌 안내문 payload 영문", info()["payload"] == exp_acc, info()["payload"])
        _, dec = decode_data_url(page.evaluate("() => window.__QRTOOL.previewToDataURL()"))
        check("EN 계좌 미리보기 디코드", dec == exp_acc, repr(dec)[:60])
        psd = norm(page.locator("#ps-detail").inner_text())
        check("EN 계좌 인쇄 상세", all(k in psd for k in ("Bank", "Account No.", "Account Holder", "Amount")), psd)

        # 색상·등급·크기
        page.click('.swatch[data-preset="navy"]')
        page.wait_for_timeout(120)
        check("EN 네이비 대비 pill", page.locator("#contrast-pill").inner_text() == "Contrast 13:1", page.locator("#contrast-pill").inner_text())
        page.evaluate("""() => { const el = document.getElementById('input-fg'); el.value = '#ffff00';
            el.dispatchEvent(new Event('input', {bubbles: true})); }""")
        page.wait_for_timeout(120)
        check("EN 저대비 경고 영문", page.locator("#contrast-warn").is_visible() and "Contrast is below 4.5:1" in page.locator("#contrast-warn").inner_text())
        page.click('.swatch[data-preset="classic"]')
        page.select_option("#select-ecc", "H")
        page.wait_for_timeout(150)
        check("EN H등급 메타", "Level H" in page.locator("#qr-meta").inner_text(), page.locator("#qr-meta").inner_text())
        page.select_option("#select-ecc", "M")
        page.select_option("#select-size", "1200")
        page.wait_for_timeout(100)
        check("EN 크기 라벨 1200px", page.locator("#png-size-label").inner_text() == "1200px")

        # 인쇄
        page.click('[data-testid="tab-wifi"]')
        page.fill("#input-print-title", "Store Wi-Fi")
        page.wait_for_timeout(150)
        page.evaluate("() => { window.__printed = 0; window.print = () => { window.__printed += 1; }; }")
        page.click('[data-testid="btn-print"]')
        check("EN 인쇄 호출 + 제목", page.evaluate("() => window.__printed") == 1 and page.locator("#ps-title").inner_text() == "Store Wi-Fi")
        ctx.close()

        # ─────────────────────────────────────────────
        print("== 5. KR/EN 토글 · 즉시 전환 · 저장 ==")
        ctx, page = open_page(browser, "", locale="ko-KR")
        check("토글 전: ko", lang_of(page) == "ko" and page.locator('[data-testid="lang-ko"]').get_attribute("aria-pressed") == "true")
        check("토글 전 localStorage 비어 있음", page.evaluate("() => localStorage.length") == 0)
        page.click('[data-testid="lang-en"]')
        page.wait_for_timeout(250)
        check("EN 클릭 → html lang=en", lang_of(page) == "en")
        check("EN 클릭 → title 영문", page.title().startswith("Free QR Code Generator"), page.title()[:40])
        d_en = page.locator('meta[name="description"]').get_attribute("content")
        check("EN 클릭 → meta description 영문", d_en.startswith("Create static QR codes") and not HANGUL.search(d_en))
        check("EN 클릭 → h1 영문", "QR codes that never expire" in page.locator("h1").inner_text())
        check("EN 클릭 → 탭 영문", all(k in page.locator(".tabs").inner_text() for k in ("Link", "Wi-Fi", "Text", "Contact")))
        check("EN 클릭 → placeholder 영문", page.locator("#input-url").get_attribute("placeholder").startswith("e.g. example.com"))
        check("EN 클릭 → 상태 문구 영문", page.locator("#qr-status").inner_text() == "Enter a link and your QR code appears instantly.", page.locator("#qr-status").inner_text())
        check("EN 클릭 → 비교표/설명/FAQ 영문",
              "Static QR vs Dynamic QR at a glance" in page.locator("#compare").inner_text()
              and "Why do free QR codes later expire or turn paid?" in page.locator("#why").inner_text()
              and "Is this QR code generator really free forever? Does it expire?" in page.locator("#faq").inner_text())
        vis_q = [norm(t) for t in page.locator(".faq .faq-q").all_inner_texts()]
        rld = ld_of(page)
        rfaq = {g.get("@type"): g for g in rld.get("@graph", [])}.get("FAQPage", {})
        check("EN 클릭 → JSON-LD en · FAQ 일치",
              rld["@graph"][0]["inLanguage"] == "en"
              and vis_q == [norm(q["name"]) for q in rfaq.get("mainEntity", [])], rld["@graph"][0]["inLanguage"])
        check("EN 클릭 → canonical·og:url /en/",
              page.locator('link[rel="canonical"]').get_attribute("href") == "https://qr.1yeol.com/en/"
              and page.locator('meta[property="og:url"]').get_attribute("content") == "https://qr.1yeol.com/en/")
        check("EN 클릭 → URL /en/ (pushState)", page.evaluate("() => location.pathname") == "/en/", page.evaluate("() => location.pathname"))
        check("EN 클릭 → localStorage qr_lang=en", page.evaluate("() => localStorage.getItem('qr_lang')") == "en")
        check("EN 클릭 → 토글 상태", page.locator('[data-testid="lang-en"]').get_attribute("aria-pressed") == "true" and page.locator('[data-testid="lang-ko"]').get_attribute("aria-pressed") == "false")
        check("저장 항목은 언어뿐 (cookie·sessionStorage 비어 있음)",
              page.evaluate("() => localStorage.length === 1 && sessionStorage.length === 0 && document.cookie === ''"))

        # 영문 상태에서 입력 → 영문 동적 문구
        page.fill("#input-url", "naver.com")
        page.wait_for_timeout(150)
        check("EN 클릭 후 입력 → 상태·메타 영문",
              "QR code created" in page.locator("#qr-status").inner_text()
              and "Static QR · Version 2" in page.locator("#qr-meta").inner_text()
              and page.locator("#contrast-pill").inner_text() == "Contrast 21:1",
              page.locator("#qr-status").inner_text())

        # 새로고침(경로 /en/) → 영문 유지
        page.reload(wait_until="networkidle")
        check("EN 상태로 /en/ 새로고침 → 영문 유지", lang_of(page) == "en" and page.title().startswith("Free QR Code Generator"))

        # KR 복귀
        page.fill("#input-url", "naver.com")
        page.wait_for_timeout(150)
        page.click('[data-testid="lang-ko"]')
        page.wait_for_timeout(250)
        check("KR 클릭 → html lang=ko", lang_of(page) == "ko")
        check("KR 클릭 → title 한국어", page.title().startswith("만료 없는 QR코드 생성기"), page.title()[:40])
        d_ko = page.locator('meta[name="description"]').get_attribute("content")
        check("KR 클릭 → meta description 한국어", d_ko.startswith("광고 QR 리다이렉트 없이"))
        check("KR 클릭 → h1·탭·버튼 한국어",
              "만료 없는 QR코드" in page.locator("h1").inner_text()
              and "링크" in page.locator(".tabs").inner_text()
              and "PNG 다운로드" in page.locator("#btn-png").inner_text())
        check("KR 클릭 → 상태 문구 한국어", "QR코드가 만들어졌습니다" in page.locator("#qr-status").inner_text(), page.locator("#qr-status").inner_text())
        check("KR 클릭 → canonical·URL /",
              page.locator('link[rel="canonical"]').get_attribute("href") == "https://qr.1yeol.com/"
              and page.evaluate("() => location.pathname") == "/"
              and page.evaluate("() => localStorage.getItem('qr_lang')") == "ko")
        rld = ld_of(page)
        vis_q = [norm(t) for t in page.locator(".faq .faq-q").all_inner_texts()]
        check("KR 클릭 → JSON-LD ko · FAQ 한국어",
              rld["@graph"][0]["inLanguage"] == "ko-KR" and vis_q[0] == "이 QR코드 생성기는 정말 평생 무료인가요? 만료되나요?")
        check("KR 클릭 → FAQ 답변 = JSON-LD",
              [norm(t) for t in page.locator(".faq .faq-a p").all_text_contents()]
              == [norm(q["acceptedAnswer"]["text"]) for q in {g.get("@type"): g for g in rld["@graph"]}["FAQPage"]["mainEntity"]])
        ctx.close()

        print("== 6. 저장값·쿼리·영문 정적 페이지에서의 토글 ==")
        # localStorage=en + ko 브라우저, 경로 / → 영문
        ctx, page = open_page(browser, "", locale="ko-KR", init_script="localStorage.setItem('qr_lang','en')")
        check("경로 / + localStorage en → 영문", lang_of(page) == "en" and "Free QR Code Generator" in page.title())
        check("localStorage en → canonical /en/", page.locator('link[rel="canonical"]').get_attribute("href") == "https://qr.1yeol.com/en/")
        ctx.close()

        # ?lang=en 은 저장하지 않음, 클릭 시 저장
        ctx, page = open_page(browser, "?lang=en", locale="ko-KR")
        check("?lang=en → 영문, localStorage 미저장", lang_of(page) == "en" and page.evaluate("() => localStorage.getItem('qr_lang')") is None)
        page.click('[data-testid="lang-ko"]')
        page.wait_for_timeout(200)
        check("?lang=en 에서 KR 클릭 → 한국어·경로 /·저장 ko",
              lang_of(page) == "ko" and page.evaluate("() => location.pathname") == "/"
              and page.evaluate("() => localStorage.getItem('qr_lang')") == "ko"
              and page.evaluate("() => location.search") == "")
        ctx.close()

        # /en/ 정적 페이지에서 KR 클릭 → 즉시 한국어 (재로드 없이)
        ctx, page = open_page(browser, "en/", locale="en-US")
        page.click('[data-testid="lang-ko"]')
        page.wait_for_timeout(250)
        check("/en/ 에서 KR 클릭 → 한국어 즉시 전환",
              lang_of(page) == "ko" and "만료 없는 QR코드" in page.locator("h1").inner_text()
              and page.locator("#qr-status").inner_text() == "주소를 입력하면 QR코드가 바로 만들어집니다."
              and page.evaluate("() => location.pathname") == "/"
              and page.evaluate("() => localStorage.getItem('qr_lang')") == "ko")
        ctx.close()

        # 개인정보처리방침 토글
        ctx, page = open_page(browser, "privacy.html", locale="ko-KR")
        check("privacy 초기 한국어", lang_of(page) == "ko" and page.locator("h1").inner_text() == "개인정보처리방침")
        page.click('[data-testid="lang-en"]')
        page.wait_for_timeout(200)
        check("privacy EN 클릭 → Privacy Policy",
              lang_of(page) == "en" and page.locator("h1").inner_text() == "Privacy Policy"
              and page.title().startswith("Privacy Policy")
              and page.locator('link[rel="canonical"]').get_attribute("href") == "https://qr.1yeol.com/en/privacy"
              and page.evaluate("() => location.pathname") == "/en/privacy"
              and page.evaluate("() => localStorage.getItem('qr_lang')") == "en")
        check("privacy EN 본문 한글 0", not HANGUL.search(page.locator("main").inner_text()), HANGUL.findall(page.locator("main").inner_text())[:3])
        page.click('[data-testid="lang-ko"]')
        page.wait_for_timeout(200)
        check("privacy KR 복귀", lang_of(page) == "ko" and page.locator("h1").inner_text() == "개인정보처리방침"
              and page.evaluate("() => location.pathname") == "/privacy")
        ctx.close()

        ctx, page = open_page(browser, "en/privacy.html", locale="ko-KR")
        check("en/privacy.html 정적 영문", lang_of(page) == "en" and page.locator("h1").inner_text() == "Privacy Policy" and page.title().startswith("Privacy Policy"))
        check("en/privacy.html 본문 한글 0", not HANGUL.search(page.locator("main").inner_text()))
        ctx.close()

        # ─────────────────────────────────────────────
        print("== 7. 영문 화면 반응형(360/390) 가로 넘침 없음 ==")

        def overflow_now(pg):
            return pg.evaluate("""() => {
                const de = document.documentElement, over = [], vw = window.innerWidth;
                if (de.scrollWidth > vw + 1) over.push('html ' + de.scrollWidth + '>' + vw);
                if (document.body.scrollWidth > vw + 1) over.push('body ' + document.body.scrollWidth + '>' + vw);
                for (const sel of ['.site-head .head-in', '.brand', '.lang-switch', '.maker-card', '.trust-strip', '.hero h1', '.table-scroll', '.steps', '.answer-box', '.faq-list', '.site-foot']) {
                    const el = document.querySelector(sel);
                    if (!el) continue;
                    const r = el.getBoundingClientRect();
                    if (r.right > vw + 1 || r.left < -1) over.push(sel + ' ' + Math.round(r.left) + '..' + Math.round(r.right));
                }
                return over;
            }""")

        for w, h, label in ((360, 740, "모바일 360"), (390, 844, "모바일 390"), (768, 1024, "태블릿 768")):
            ctx, pg = open_page(browser, "en/", locale="en-US", viewport={"width": w, "height": h})
            states = [("초기", overflow_now(pg))]
            pg.fill("#input-url", "https://qr.1yeol.com/")
            pg.wait_for_timeout(120)
            states.append(("URL", overflow_now(pg)))
            pg.click('[data-testid="tab-wifi"]')
            pg.fill("#input-ssid", "Cafe_Free_WiFi")
            pg.fill("#input-wifi-password", "password123")
            pg.wait_for_timeout(120)
            states.append(("Wi-Fi", overflow_now(pg)))
            pg.click('[data-testid="tab-contact"]')
            pg.fill("#input-name", "Jane Doe")
            pg.wait_for_timeout(120)
            states.append(("연락처", overflow_now(pg)))
            pg.click('[data-testid="mode-account"]')
            pg.wait_for_timeout(100)
            states.append(("계좌", overflow_now(pg)))
            pg.evaluate("() => document.querySelectorAll('details.faq').forEach(d => d.open = true)")
            pg.wait_for_timeout(100)
            states.append(("FAQ 펼침", overflow_now(pg)))
            bad = [(n, o) for n, o in states if o]
            check(f"EN {label} 가로 넘침 없음", len(bad) == 0, bad)
            if w == 360:
                vis = pg.locator('[data-testid="lang-switch"]').is_visible()
                check("모바일 360 KR/EN 토글 표시", vis)
                pg.screenshot(path=str(ROOT / "screenshots" / "12-en-mobile-360.png"))
            if w == 390:
                pg.screenshot(path=str(ROOT / "screenshots" / "13-en-mobile-390.png"))
            ctx.close()

        # 데스크톱 영문 스크린샷
        ctx, pg = open_page(browser, "en/", locale="en-US", viewport={"width": 1440, "height": 1000})
        pg.fill("#input-url", "https://qr.1yeol.com/")
        pg.wait_for_timeout(150)
        pg.screenshot(path=str(ROOT / "screenshots" / "14-en-desktop-first.png"))
        pg.evaluate("() => window.scrollTo(0, document.querySelector('.maker-card').getBoundingClientRect().top + window.scrollY - 74)")
        pg.wait_for_timeout(120)
        pg.screenshot(path=str(ROOT / "screenshots" / "15-en-desktop-tool.png"))
        ctx.close()

        # 한국어 헤더(토글 포함) 360 넘침 확인
        ctx, pg = open_page(browser, "", locale="ko-KR", viewport={"width": 360, "height": 740})
        check("KO 모바일 360 헤더 넘침 없음", overflow_now(pg) == [], overflow_now(pg))
        ctx.close()

        print("== 8. 콘솔 오류 0 · 광고 외 외부 요청 0 ==")
        check("콘솔·페이지 오류 0", len(console_errors) == 0, console_errors[:3])
        check("광고(AdSense) 외 외부 요청 0건", len(external) == 0, external[:5])
        check("AdSense 요청 스텁 처리", len(ads) > 0, ads[:1])
        check("fetch/XHR 0건", len(xhr_fetch) == 0, xhr_fetch[:3])

        browser.close()
    httpd.shutdown()
    print(f"\n결과: {passes}개 통과 / {len(fails)}개 실패")
    if fails:
        print("실패 목록:", fails)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
