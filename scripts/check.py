#!/usr/bin/env python3
"""dist/ の全ページ（入口・共通ページと各競技）について、未置換の {{ }}・内部リンク・アンカーと、
A8.net の広告リンクの出どころのパラメータ（id1〜id3。ビルドが付ける）を確かめる。

  python3 build.py && python3 scripts/check.py
"""
import html.parser
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent / "dist"
errors = []


class P(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.ids = [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        for k in ("href", "src"):
            if a.get(k):
                self.links.append(a[k])


pages = {}
for f in ROOT.rglob("*.html"):
    text = f.read_text(encoding="utf-8")
    if "{{" in text:
        errors.append("%s: 置き換えられていない {{ があります" % f.relative_to(ROOT))
    p = P()
    p.feed(text)
    pages[f.resolve()] = p


def check_a8(f, link):
    """px.a8.net へのリンク（楽天アフィリエイトの 84XAEQ を除く）に id1＝第1階層・id2・id3＝text / banner があるか"""
    q = parse_qs(urlsplit(link).query)
    if "84XAEQ" in link:
        return
    rel = f.relative_to(ROOT).parts
    want1 = rel[0] if len(rel) > 1 and (ROOT / rel[0] / "index.html").exists() and (ROOT / rel[0] / "static").is_dir() else "top"
    got = [q.get(k, [""])[0] for k in ("id1", "id2", "id3")]
    if got[0] != want1 or not re.fullmatch(r"[A-Za-z0-9-]+", got[1]) or got[2] not in ("text", "banner"):
        errors.append("%s: A8.net のリンクの id1〜id3 が正しくありません（id1 は %s のはず）: %s" % (f.relative_to(ROOT), want1, link))


for f, p in pages.items():
    for link in p.links:
        u = urlsplit(link)
        if u.netloc == "px.a8.net":
            check_a8(f, link)
        if u.scheme or link.startswith(("//", "mailto:")):
            continue
        target = (f.parent / unquote(u.path)).resolve() if u.path else f
        if target.is_dir() or u.path.endswith("/"):
            target = target / "index.html"
        if not target.exists():
            errors.append("%s: リンク切れ %s" % (f.relative_to(ROOT), link))
        elif u.fragment and target in pages and u.fragment not in pages[target].ids:
            errors.append("%s: アンカー #%s がありません" % (f.relative_to(ROOT), u.fragment))
for e in errors:
    print("エラー: " + e)
print("確認したページ %d、エラー %d 件" % (len(pages), len(errors)))
sys.exit(1 if errors else 0)
