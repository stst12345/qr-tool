#!/usr/bin/env python3
"""만료 없는 QR코드 생성기 — QR 생성 로직 단위 테스트 (Playwright + zxing-cpp 디코드 검증).

실행:
  LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_core.py

검증 범위:
  - QRCore 순수 함수 (URL 정규화, Wi-Fi 이스케이프/포맷, 한글 UTF-8, vCard, 계좌 안내문)
  - Canvas 렌더 (300/600/1200px 정확한 크기, 색상, 여백, 오류복원)
  - SVG 렌더 (벡터 문자열, 실제 래스터화 후 디코드)
  - 디코드한 내용이 원래 페이로드와 바이트 단위로 같은지
"""
import base64
import functools
import http.server
import io
import json
import pathlib
import socketserver
import sys
import threading

import zxingcpp
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "_out"
OUT.mkdir(parents=True, exist_ok=True)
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


def decode_image(img):
    res = zxingcpp.read_barcode(img)
    if res is None:
        return None
    return res.text


def decode_data_url(data_url):
    raw = base64.b64decode(data_url.split(",", 1)[1])
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    return img, decode_image(img)


def colors_of(img, limit=64):
    cols = img.convert("RGB").getcolors(maxcolors=1_000_000)
    return sorted(cols or [], reverse=True)[:limit]


def main():
    httpd = serve()
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}/"
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1200, "height": 900}, locale="ko-KR")
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(base, wait_until="networkidle")

        js = lambda src, arg=None: page.evaluate(src, arg)  # noqa: E731

        print("== 1. URL 정규화 ==")
        cases = [
            ("naver.com", True, "https://naver.com/"),
            ("  https://youtu.be/abc123?t=10  ", True, "https://youtu.be/abc123?t=10"),
            ("http://example.com/path", True, "http://example.com/path"),
            ("www.instagram.com/eatgo", True, "https://www.instagram.com/eatgo"),
            ("map.naver.com/p/search/맛집", True, "https://map.naver.com/p/search/%EB%A7%9B%EC%A7%91"),
            ("", False, ""),
            ("   ", False, ""),
            ("javascript:alert(1)", False, ""),
            ("data:text/html,hi", False, ""),
            ("ftp://example.com/file", False, ""),
            ("not a url", False, ""),
            ("https://", False, ""),
        ]
        for raw, ok_exp, val_exp in cases:
            r = js("(s) => QRCore.normalizeUrl(s)", raw)
            check(
                f"normalizeUrl({raw!r})",
                r["ok"] == ok_exp and (not ok_exp or r["value"] == val_exp),
                f"ok={r['ok']} value={r['value']!r} err={r['error']!r}",
            )
        r = js("(s) => QRCore.normalizeUrl(s)", "http://example.com")
        check("http:// 유지", r["value"] == "http://example.com/", r["value"])
        r = js("(s) => QRCore.normalizeUrl(s)", "javascript:alert(1)")
        check("위험 스킴 오류 메시지", "http" in r["error"], r["error"])

        print("== 2. Wi-Fi 이스케이프 & 표준 포맷 ==")
        e = js("(s) => QRCore.escapeWifi(s)", 'Cafe;Wi,Fi:1\\"')
        check("escapeWifi 특수문자 \\; \\, \\: \\\\ \\\"", e == 'Cafe\\;Wi\\,Fi\\:1\\\\\\"', repr(e))
        e2 = js("(s) => QRCore.escapeWifi(s)", "백슬래시\\하나")
        check("escapeWifi 백슬래시 우선 이스케이프", e2 == "백슬래시\\\\하나", repr(e2))

        w = js("(w) => QRCore.buildWifiPayload(w)", {"ssid": "Cafe_Eatgo", "password": "pass1234", "security": "WPA"})
        check("WPA 기본 포맷", w["value"] == "WIFI:T:WPA;S:Cafe_Eatgo;P:pass1234;;", repr(w["value"]))
        w = js("(w) => QRCore.buildWifiPayload(w)", {"ssid": 'My;Net:1,2"3\\4', "password": 'p;w:1,2"3\\4', "security": "WPA"})
        check(
            "WPA 특수문자 이스케이프",
            w["value"] == 'WIFI:T:WPA;S:My\\;Net\\:1\\,2\\"3\\\\4;P:p\\;w\\:1\\,2\\"3\\\\4;;',
            repr(w["value"]),
        )
        w = js("(w) => QRCore.buildWifiPayload(w)", {"ssid": "OldRouter", "password": "abcde", "security": "WEP"})
        check("WEP 포맷", w["value"] == "WIFI:T:WEP;S:OldRouter;P:abcde;;", repr(w["value"]))
        w = js("(w) => QRCore.buildWifiPayload(w)", {"ssid": "OpenCafe", "password": "ignored", "security": "none"})
        check("개방형(nopass) 포맷 · 비밀번호 제외", w["value"] == "WIFI:T:nopass;S:OpenCafe;;", repr(w["value"]))
        w = js("(w) => QRCore.buildWifiPayload(w)", {"ssid": "HiddenNet", "password": "1234", "security": "WPA", "hidden": True})
        check("숨김 SSID H:true", w["value"] == "WIFI:T:WPA;S:HiddenNet;P:1234;H:true;;", repr(w["value"]))
        w = js("(w) => QRCore.buildWifiPayload(w)", {"ssid": "카페 먹고먹고", "password": "한글비번!", "security": "WPA"})
        check("한글 SSID·비밀번호 유지", w["ok"] and "S:카페 먹고먹고;P:한글비번!;" in w["value"], repr(w["value"]))
        w = js("(w) => QRCore.buildWifiPayload(w)", {"ssid": "  ", "password": "1", "security": "WPA"})
        check("SSID 없음 → 오류", (not w["ok"]) and "SSID" in w["error"], w["error"])
        w = js("(w) => QRCore.buildWifiPayload(w)", {"ssid": "Cafe", "password": "", "security": "WPA"})
        check("WPA인데 비밀번호 없음 → 오류", (not w["ok"]) and "비밀번호" in w["error"], w["error"])
        w = js("(w) => QRCore.buildWifiPayload(w)", {"ssid": "  Cafe  ", "password": " pass ", "security": "WPA"})
        check("SSID는 trim, 비밀번호 공백은 유지", w["value"] == "WIFI:T:WPA;S:Cafe;P: pass ;;", repr(w["value"]))

        print("== 3. 텍스트 · vCard · 계좌 ==")
        t = js("(s) => QRCore.buildTextPayload(s)", "오늘도 먹고먹고\n둘째 줄 🍽️")
        check("텍스트 한글·줄바꿈·이모지 그대로", t["value"] == "오늘도 먹고먹고\n둘째 줄 🍽️", repr(t["value"]))
        t = js("(s) => QRCore.buildTextPayload(s)", "   ")
        check("빈 텍스트 → 오류", not t["ok"] and t["error"], t["error"])

        e = js("(s) => QRCore.escapeVCard(s)", "A,B;C\\D\nE")
        check("escapeVCard 이스케이프", e == "A\\,B\\;C\\\\D\\nE", repr(e))

        v = js("(v) => QRCore.buildVCardPayload(v)", {"name": "홍길동"})
        expect_min = "BEGIN:VCARD\r\nVERSION:3.0\r\nN:홍길동;;;;\r\nFN:홍길동\r\nEND:VCARD"
        check("vCard 최소(한글) + CRLF", v["value"] == expect_min, repr(v["value"]))
        v = js("(v) => QRCore.buildVCardPayload(v)", {
            "name": "홍길동", "org": "오늘도 먹고먹고", "title": "대표", "phone": "010-1234-5678",
            "email": "hello@example.com", "address": "서울시 강남구 테헤란로 1", "memo": "카카오톡 @eatgo"})
        lines = v["value"].split("\r\n")
        check("vCard 필드 전체 포함", all(x in lines for x in [
            "BEGIN:VCARD", "VERSION:3.0", "N:홍길동;;;;", "FN:홍길동", "ORG:오늘도 먹고먹고", "TITLE:대표",
            "TEL;TYPE=CELL:010-1234-5678", "EMAIL:hello@example.com",
            "ADR;TYPE=WORK:;;서울시 강남구 테헤란로 1;;;;", "NOTE:카카오톡 @eatgo", "END:VCARD"]), v["value"][:120])
        check("vCard 줄 구분은 CRLF만", v["value"].count("\r\n") == len(lines) - 1 and "\n" not in v["value"].replace("\r\n", ""))
        v = js("(v) => QRCore.buildVCardPayload(v)", {"name": "John Doe"})
        check("vCard 영문 이름 N:Doe;John;;;", "N:Doe;John;;;" in v["value"], repr(v["value"]))
        v = js("(v) => QRCore.buildVCardPayload(v)", {"name": "홍길동", "org": "A,B;C\\D"})
        check("vCard 필드값 이스케이프", "ORG:A\\,B\\;C\\\\D" in v["value"], repr(v["value"]))
        v = js("(v) => QRCore.buildVCardPayload(v)", {"name": " "})
        check("vCard 이름 없음 → 오류", not v["ok"] and "이름" in v["error"], v["error"])

        a = js("(a) => QRCore.buildAccountPayload(a)", {
            "bank": "국민은행", "account": "123-45-678901", "holder": "홍길동", "amount": "50,000원", "memo": "모임 회비"})
        expect_acc = "[계좌 안내]\n은행: 국민은행\n계좌번호: 123-45-678901\n예금주: 홍길동\n금액: 50,000원\n메모: 모임 회비"
        check("계좌 안내문 전체", a["value"] == expect_acc, repr(a["value"]))
        a = js("(a) => QRCore.buildAccountPayload(a)", {"holder": "홍길동"})
        check("계좌번호 없음 → 오류", not a["ok"] and "계좌번호" in a["error"], a["error"])
        a = js("(a) => QRCore.buildAccountPayload(a)", {"account": "123"})
        check("예금주 없음 → 오류", not a["ok"] and "예금주" in a["error"], a["error"])

        print("== 4. buildPayload 디스패치 · 바이트 수 ==")
        d1 = js("(s) => QRCore.buildPayload(s)", {"tab": "url", "url": "naver.com"})
        d2 = js("(s) => QRCore.buildPayload(s)", {"tab": "wifi", "wifi": {"ssid": "A", "password": "B", "security": "WPA"}})
        d3 = js("(s) => QRCore.buildPayload(s)", {"tab": "text", "text": "hi"})
        d4 = js("(s) => QRCore.buildPayload(s)", {"tab": "contact", "contactMode": "vcard", "vcard": {"name": "홍"}})
        d5 = js("(s) => QRCore.buildPayload(s)", {"tab": "contact", "contactMode": "account", "account": {"account": "1", "holder": "홍"}})
        check("디스패치 url/wifi/text/vcard/account",
              d1["value"] == "https://naver.com/" and d2["value"] == "WIFI:T:WPA;S:A;P:B;;" and d3["value"] == "hi"
              and d4["value"].startswith("BEGIN:VCARD") and d5["value"].startswith("[계좌 안내]"))
        bl = js("(s) => QRCore.utf8ByteLength(s)", "홍길동")
        check("utf8ByteLength('홍길동') = 9", bl == 9, bl)
        caps = js("() => QRCore.MAX_BYTES_BY_ECC")
        check("오류복원등급별 최대 바이트(byte mode)", caps == {"L": 2953, "Q": 1663, "M": 2331, "H": 1273}, caps)
        over = js("() => { try { QRCore.createModel('a'.repeat(3000), 'M'); return 'no-throw'; } catch (e) { return 'throw'; } }")
        check("용량 초과 시 라이브러리가 예외", over == "throw", over)

        print("== 5. 명도 대비 ==")
        c = js("() => QRCore.contrastRatio('#000000', '#ffffff')")
        check("흑백 대비 21:1", abs(c - 21) < 1e-6, c)
        c1 = js("() => QRCore.contrastRatio('#ffffff', '#ffffff')")
        check("같은 색 대비 1:1", abs(c1 - 1) < 1e-6, c1)
        for name, fg, bg in [("navy", "#12315b", "#ffffff"), ("forest", "#0b5d3b", "#ffffff"),
                             ("wine", "#7a1f2b", "#ffffff"), ("plum", "#3f36c9", "#ffffff")]:
            r = js("(a) => QRCore.contrastRatio(a[0], a[1])", [fg, bg])
            check(f"프리셋 {name} 대비 ≥ 4.5:1", r >= 4.5, f"{r:.2f}:1")

        print("== 6. Canvas 렌더 ==")
        out = js("""(o) => {
            const c = document.createElement('canvas');
            const info = QRCore.renderToCanvas(c, o.text, o);
            return { data: c.toDataURL('image/png'), info };
        }""", {"text": "https://naver.com/", "size": 300, "fg": "#000000", "bg": "#ffffff", "ecc": "M", "margin": 4})
        img, dec = decode_data_url(out["data"])
        check("300px 정확한 크기", img.size == (300, 300), img.size)
        check("300px 디코드 = URL", dec == "https://naver.com/", repr(dec))
        cols = colors_of(img)
        check("흑백 2색만 사용(안티앨리어싱 없음)", [c for _, c in cols] == [(255, 255, 255), (0, 0, 0)] or [c for _, c in cols] == [(0, 0, 0), (255, 255, 255)], cols)
        check("모서리 = 배경색", img.getpixel((0, 0)) == (255, 255, 255) and img.getpixel((299, 299)) == (255, 255, 255))
        check("info.version/modules", out["info"]["version"] == 2 and out["info"]["modules"] == 25 and out["info"]["pixels"] == 300, out["info"])

        for size in (600, 1200):
            out = js("""(o) => {
                const c = document.createElement('canvas');
                QRCore.renderToCanvas(c, o.text, o);
                return { data: c.toDataURL('image/png'), w: c.width, h: c.height };
            }""", {"text": "https://youtu.be/abc123", "size": size, "fg": "#000000", "bg": "#ffffff", "ecc": "M", "margin": 4})
            img, dec = decode_data_url(out["data"])
            check(f"{size}px 정확한 크기", out["w"] == size and out["h"] == size and img.size == (size, size), img.size)
            check(f"{size}px 디코드 일치", dec == "https://youtu.be/abc123", repr(dec))

        out = js("""() => {
            const c = document.createElement('canvas');
            QRCore.renderToCanvas(c, 'https://qr.1yeol.com/', {size: 600, fg: '#12315b', bg: '#ffffff', ecc: 'M', margin: 4});
            return c.toDataURL('image/png');
        }""")
        img, dec = decode_data_url(out)
        cols = colors_of(img)
        check("커스텀 전경색(#12315b)+배경색 2색", sorted(c for _, c in cols) == sorted([(18, 49, 91), (255, 255, 255)]), cols)
        check("커스텀 색상도 디코드 성공", dec == "https://qr.1yeol.com/", repr(dec))

        out = js("""() => {
            const c = document.createElement('canvas');
            QRCore.renderToCanvas(c, 'https://qr.1yeol.com/', {size: 300, fg: 'not-a-color', bg: '#ffffff', ecc: 'M', margin: 4});
            return c.toDataURL('image/png');
        }""")
        img, dec = decode_data_url(out)
        cols = sorted(c for _, c in colors_of(img))
        check("잘못된 색상값은 흑백으로 안전 대체", cols == sorted([(0, 0, 0), (255, 255, 255)]), cols)

        # 쿼이어트 존(여백 4모듈)
        out = js("""() => {
            const c = document.createElement('canvas');
            const info = QRCore.renderToCanvas(c, 'https://naver.com/', {size: 300, fg: '#000000', bg: '#ffffff', ecc: 'M', margin: 4});
            const ctx = c.getContext('2d');
            const d = ctx.getImageData(0, 0, 300, 300).data;
            let firstDarkX = -1, borderDirty = 0;
            for (let x = 0; x < 300; x++) if (d[(150*300+x)*4] < 128 && firstDarkX < 0) firstDarkX = x;
            const q = Math.floor(4 * 300 / info.total);
            for (let y = 0; y < 300; y++) for (let x = 0; x < 300; x++) {
                if (x < q || x >= 300 - q || y < q || y >= 300 - q) {
                    if (d[(y*300+x)*4] < 250) borderDirty++;
                }
            }
            return { firstDarkX, borderDirty, q, total: info.total };
        }""")
        check("여백(쿼이어트 존) 안쪽에만 모듈 존재", out["firstDarkX"] >= out["q"] and out["borderDirty"] == 0, out)

        print("== 7. 오류복원등급 (L/M/Q/H) ==")
        text = "https://example.com/" + "QR-test-" * 8
        models = js("""(t) => ['L','M','Q','H'].map(e => {
            const c = document.createElement('canvas');
            const info = QRCore.renderToCanvas(c, t, {size: 600, fg:'#000000', bg:'#ffffff', ecc: e, margin: 4});
            return { ecc: e, version: info.version, modules: info.modules, data: c.toDataURL('image/png') };
        })""", text)
        for m in models:
            img, dec = decode_data_url(m["data"])
            check(f"{m['ecc']}등급 렌더·디코드 (v{m['version']}, {m['modules']}모듈)", dec == text, repr(dec)[:60])
        versions = {m["ecc"]: m["version"] for m in models}
        check("등급이 높을수록 버전(모듈 수)이 같거나 큼", versions["L"] <= versions["M"] <= versions["Q"] <= versions["H"], versions)
        check("L과 H는 버전 차이 발생", versions["L"] < versions["H"], versions)

        # H등급은 가운데를 가려도 복원
        damaged = js("""(t) => {
            const c = document.createElement('canvas');
            QRCore.renderToCanvas(c, t, {size: 600, fg:'#000000', bg:'#ffffff', ecc: 'H', margin: 4});
            const ctx = c.getContext('2d');
            ctx.fillStyle = '#ffffff';
            ctx.fillRect(240, 240, 120, 120);
            return c.toDataURL('image/png');
        }""", text)
        img, dec = decode_data_url(damaged)
        check("H등급: 중앙 20% 가려도 디코드 복원", dec == text, repr(dec)[:60])

        print("== 8. SVG 벡터 렌더 ==")
        svg = js("(t) => QRCore.renderSvgString(t, {fg:'#0b5d3b', bg:'#ffffff', ecc:'M', margin:4})", "https://naver.com/")
        check("SVG 문자열 형식", svg.startswith("<svg ") and svg.endswith("</svg>") and 'viewBox="0 0 33 33"' in svg, svg[:110])
        check("SVG 전경/배경 색 반영", 'fill="#0b5d3b"' in svg and 'fill="#ffffff"' in svg)
        check("SVG는 벡터 path 사용(모듈 rect 없음)", '<path fill="#0b5d3b"' in svg and "<rect width=" in svg)
        png_svg = js("""async (svg) => {
            const img = new Image();
            const url = URL.createObjectURL(new Blob([svg], {type: 'image/svg+xml'}));
            await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = url; });
            const c = document.createElement('canvas'); c.width = 720; c.height = 720;
            const ctx = c.getContext('2d'); ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, 720, 720);
            ctx.drawImage(img, 0, 0, 720, 720);
            URL.revokeObjectURL(url);
            return c.toDataURL('image/png');
        }""", svg)
        _, dec = decode_data_url(png_svg)
        check("SVG 래스터화 후 디코드 = URL", dec == "https://naver.com/", repr(dec))

        svg_m = js("(t) => QRCore.renderSvgString(t, {fg:'#000000', bg:'#ffffff', ecc:'M', margin:0})", "hi")
        check("margin 0 이면 viewBox가 모듈 수와 동일", 'viewBox="0 0 21 21"' in svg_m or ('viewBox="0 0 ' in svg_m and ' 21"' in svg_m), svg_m[:80])

        print("== 9. 실제 페이로드 디코드 왕복 (와이파이·한글·vCard·계좌) ==")
        payloads = {
            "wifi": js("(w) => QRCore.buildWifiPayload(w)['value']", {"ssid": 'Cafe;Eatgo "1"', "password": "p;w:1,2\\3", "security": "WPA", "hidden": True}),
            "korean": "오늘도 먹고먹고 🍽️\n주차는 건물 뒤편 2시간 무료입니다.",
            "vcard": js("(v) => QRCore.buildVCardPayload(v)['value']", {
                "name": "홍길동", "org": "오늘도 먹고먹고", "title": "대표", "phone": "010-1234-5678",
                "email": "hello@example.com", "address": "서울시 강남구 테헤란로 1, 2층", "memo": "카카오톡 @eatgo"}),
            "account": js("(a) => QRCore.buildAccountPayload(a)['value']", {
                "bank": "국민은행", "account": "123-45-678901", "holder": "홍길동", "amount": "50,000원", "memo": "모임 회비"}),
        }
        for name, payload in payloads.items():
            out = js("""(t) => {
                const c = document.createElement('canvas');
                QRCore.renderToCanvas(c, t, {size: 900, fg: '#000000', bg: '#ffffff', ecc: 'M', margin: 4});
                return c.toDataURL('image/png');
            }""", payload)
            img, dec = decode_data_url(out)
            check(f"디코드 왕복 · {name}", dec == payload, repr(dec)[:90])

        print("== 10. 콘솔 오류 ==")
        check("페이지 오류 0", len(errors) == 0, errors[:3])
        browser.close()
    httpd.shutdown()

    print(f"\n결과: {passes}개 통과 / {len(fails)}개 실패")
    if fails:
        print("실패 목록:", fails)
        sys.exit(1)


if __name__ == "__main__":
    main()
