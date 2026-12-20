#!/usr/bin/env python3
"""en/index.html · en/privacy.html 정적 영어 페이지 생성기.

i18n-data.js(window.QR_I18N)의 en 사전을 index.html · privacy.html 의
data-i18n / data-i18n-attr 위치에 적용해 정적 영어 HTML을 만든다.
(런타임 전환은 i18n.js 가 같은 사전으로 처리한다.)

사용:
  python3 tools/build_en.py          # en/ 페이지 생성
  python3 tools/build_en.py --check  # 저장된 en/ 페이지가 최신인지 확인
"""
import html as htmllib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "i18n-data.js"
OUT_DIR = ROOT / "en"


def load_dict():
    src = DATA.read_text(encoding="utf-8")
    body = src[src.index("{"): src.rindex("}") + 1]
    data = json.loads(body)
    assert set(data["ko"]) == set(data["en"]), "ko/en 키가 일치하지 않습니다"
    return data


def strip_html(s):
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]*>", "", s)
    s = (s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
          .replace("&quot;", '"').replace("&#39;", "'"))
    return re.sub(r"\s+", " ", s).strip()


def build_ld(en):
    base = "https://qr.1yeol.com/en/"
    qa = []
    for i in range(1, 6):
        qa.append({
            "@type": "Question",
            "name": strip_html(en[f"faq.q{i}.q"]),
            "acceptedAnswer": {"@type": "Answer", "text": strip_html(en[f"faq.q{i}.a"])},
        })
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "SoftwareApplication",
                "@id": base + "#app",
                "name": en["ld.name"],
                "url": base,
                "applicationCategory": "UtilitiesApplication",
                "applicationSubCategory": en["ld.subCategory"],
                "operatingSystem": "Web",
                "inLanguage": "en",
                "browserRequirements": en["ld.browserReq"],
                "datePublished": "2026-12-16",
                "dateModified": "2026-12-20",
                "description": en["ld.description"],
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
                "featureList": [en[f"ld.feature{i}"] for i in range(1, 7)],
            },
            {"@type": "FAQPage", "@id": base + "#faq", "mainEntity": qa},
        ],
    }


ELEM_RE = re.compile(
    r'<([a-zA-Z][a-zA-Z0-9]*)([^>]*\bdata-i18n="([^"]+)"[^>]*)>(.*?)</\1>', re.S
)
ATTR_ELEM_RE = re.compile(r'<[a-zA-Z][^>]*\bdata-i18n-attr="[^"]*"[^>]*>')


def apply_translations(src, en):
    # <html lang="ko"> → <html lang="en">
    src = re.sub(r'(<html\b[^>]*\blang=")[^"]*(")', r'\1en\2', src, count=1)

    def elem_repl(m):
        tag, attrs, key, _inner = m.groups()
        if key not in en:
            raise KeyError(f"missing en key: {key}")
        return f"<{tag}{attrs}>{en[key]}</{tag}>"

    src = ELEM_RE.sub(elem_repl, src)

    def attr_repl(m):
        tag = m.group(0)
        spec = re.search(r'data-i18n-attr="([^"]*)"', tag).group(1)
        for pair in spec.split(";"):
            if ":" not in pair:
                continue
            attr, key = [p.strip() for p in pair.split(":", 1)]
            if key not in en:
                raise KeyError(f"missing en key: {key}")
            val = htmllib.escape(en[key], quote=True)
            pat = re.compile(r'(\b' + re.escape(attr) + r'=")[^"]*(")')
            if pat.search(tag):
                tag = pat.sub(lambda mm: mm.group(1) + val + mm.group(2), tag, count=1)
            else:
                tag = tag[:-1].rstrip("/") + f' {attr}="{val}">'
        return tag

    src = ATTR_ELEM_RE.sub(attr_repl, src)
    return src


def absolutize_assets(src):
    repls = [
        ('<link rel="stylesheet" href="style.css', '<link rel="stylesheet" href="/style.css'),
        ('<script src="i18n-data.js', '<script src="/i18n-data.js'),
        ('<script src="i18n.js', '<script src="/i18n.js'),
        ('<script src="vendor/qrcode.min.js"', '<script src="/vendor/qrcode.min.js"'),
        ('<script src="app.js', '<script src="/app.js'),
    ]
    for a, b in repls:
        src = src.replace(a, b)
    return src


def build_index(en):
    src = (ROOT / "index.html").read_text(encoding="utf-8")
    src = apply_translations(src, en)
    src = absolutize_assets(src)
    ld = json.dumps(build_ld(en), ensure_ascii=False, indent=2)
    src, n = re.subn(
        r'(<script type="application/ld\+json">)(.*?)(</script>)',
        lambda m: m.group(1) + "\n" + ld + "\n" + m.group(3),
        src, count=1, flags=re.S,
    )
    assert n == 1, "JSON-LD block not found"
    return src


def build_privacy(en):
    src = (ROOT / "privacy.html").read_text(encoding="utf-8")
    src = apply_translations(src, en)
    src = absolutize_assets(src)
    return src


def main():
    check = "--check" in sys.argv
    data = load_dict()
    en = data["en"]
    outputs = {
        OUT_DIR / "index.html": build_index(en),
        OUT_DIR / "privacy.html": build_privacy(en),
    }
    if check:
        bad = []
        for path, content in outputs.items():
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                bad.append(str(path.relative_to(ROOT)))
        if bad:
            print("오래된 en/ 페이지:", ", ".join(bad))
            sys.exit(1)
        print("en/ 페이지 최신 상태 확인 OK")
        return
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for path, content in outputs.items():
        path.write_text(content, encoding="utf-8")
        print("wrote", path.relative_to(ROOT), f"({len(content):,} bytes)")


if __name__ == "__main__":
    main()
