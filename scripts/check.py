#!/usr/bin/env python3
"""生成済みの HTML が src/ と一致しているか、内部リンク・アンカーが切れていないかを確かめる（CI と手元で使う）。

  python3 build.py && python3 scripts/check.py
"""
import html.parser
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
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
    if "src" in f.relative_to(ROOT).parts or ".git" in f.parts:
        continue
    text = f.read_text(encoding="utf-8")
    if "{{" in text:
        errors.append("%s: 置き換えられていない {{ があります" % f.relative_to(ROOT))
    p = P()
    p.feed(text)
    pages[f.resolve()] = p
for f, p in pages.items():
    for link in p.links:
        u = urlsplit(link)
        if u.scheme or link.startswith(("//", "mailto:")):
            continue
        target = (f.parent / unquote(u.path)).resolve() if u.path else f
        if u.path.startswith("lacrosse/") or "/lacrosse/" in ("/" + u.path):
            continue  # 競技サイトは別リポジトリ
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
