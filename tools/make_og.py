#!/usr/bin/env python3
"""og:image (1200×630) 생성 — 만료 없는 QR코드 생성기.

실행:
  LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tools/make_og.py

실제 QR(https://qr.1yeol.com/)을 Playwright 로 로컬 페이지에서 렌더링해 합성한다.
"""
import base64
import functools
import http.server
import io
import pathlib
import socketserver
import threading

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"
W, H = 1200, 630
BG = (22, 21, 84)
BG2 = (56, 48, 180)
INK = (255, 255, 255)
MUTED = (206, 210, 245)
AMBER = (255, 209, 102)
LIME = (158, 240, 196)


def font(size):
    return ImageFont.truetype(FONT, size)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Quiet, directory=str(ROOT))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def make_qr_png():
    """index.html 의 QRCore.renderToCanvas 로 실제 QR PNG(바이트)를 만든다."""
    httpd = serve()
    port = httpd.server_address[1]
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{port}/", wait_until="load")
            data_url = page.evaluate(
                """() => {
                    const c = document.createElement('canvas');
                    QRCore.renderToCanvas(c, 'https://qr.1yeol.com/', {size: 480, fg: '#14152b', bg: '#ffffff', ecc: 'M', margin: 2});
                    return c.toDataURL('image/png');
                }"""
            )
            browser.close()
    finally:
        httpd.shutdown()
    raw = base64.b64decode(data_url.split(",", 1)[1])
    return Image.open(io.BytesIO(raw)).convert("RGB")


def grad():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        c = tuple(int(BG2[i] + (BG[i] - BG2[i]) * t) for i in range(3))
        d.line([(0, y), (W, y)], fill=c)
    return img


def main():
    img = grad()
    d = ImageDraw.Draw(img, "RGBA")
    # 배경 장식
    d.ellipse([820, -200, 1420, 400], fill=(255, 209, 102, 26))
    d.ellipse([-180, 400, 380, 960], fill=(129, 140, 248, 30))

    # 브랜드
    d.rounded_rectangle([72, 56, 128, 112], radius=15, fill=(63, 54, 201), outline=(255, 255, 255, 90), width=2)
    d.rounded_rectangle([84, 68, 98, 82], radius=2, fill=AMBER)
    d.rounded_rectangle([102, 68, 116, 82], radius=2, fill=AMBER)
    d.rounded_rectangle([84, 86, 98, 100], radius=2, fill=AMBER)
    d.rectangle([104, 88, 108, 92], fill=AMBER)
    d.rectangle([112, 88, 116, 92], fill=AMBER)
    d.text((144, 70), "만료 없는 QR코드 생성기", font=font(30), fill=INK, stroke_width=1, stroke_fill=INK)

    # 배지
    d.rounded_rectangle([72, 146, 500, 194], radius=24, fill=(255, 209, 102, 42))
    d.text((94, 156), "서버 전송 0건 · 회원가입 없음 · 만료 없음", font=font(21), fill=AMBER)

    # 제목
    t = font(64)
    d.text((72, 218), "만료 없는 QR코드,", font=t, fill=INK, stroke_width=2, stroke_fill=INK)
    d.text((72, 300), "1초 만에 바로", font=t, fill=AMBER, stroke_width=2, stroke_fill=INK)
    d.rounded_rectangle([76, 394, 300, 405], radius=6, fill=AMBER)

    d.text((72, 432), "Wi-Fi · 링크 · 텍스트 · 연락처 · 계좌 안내", font=font(27), fill=MUTED)
    d.text((72, 478), "브라우저에서만 생성 → PNG · SVG · A4 인쇄", font=font(25), fill=MUTED)

    # QR 카드
    cx, cy, cw = 800, 104, 328
    d.rounded_rectangle([cx, cy, cx + cw, cy + cw + 76], radius=26, fill=(255, 255, 255, 255))
    qr = make_qr_png().resize((264, 264), Image.NEAREST)
    img.paste(qr, (cx + (cw - 264) // 2, cy + 28))
    d = ImageDraw.Draw(img, "RGBA")
    d.text((cx + 96, cy + cw + 18), "qr.1yeol.com", font=font(24), fill=(40, 40, 90), stroke_width=1, stroke_fill=(40, 40, 90))

    out = ROOT / "og-image.png"
    img.save(out, "PNG", optimize=True)
    print(f"saved {out} ({out.stat().st_size:,} bytes, {W}x{H})")


if __name__ == "__main__":
    main()
