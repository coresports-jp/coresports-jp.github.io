#!/usr/bin/env python3
"""PR ごとのテストサイト（Cloudflare Pages）用に、dist/ を「テスト用のページ」にする。本番の公開には使わない。

  python3 build.py --drafts && python3 scripts/mark_preview.py --pr 27 --sha abc1234

- すべてのページに noindex を入れ、上部に「テスト用のページ」の帯を出す（下書きの記事も含む）。
- robots.txt を全ページ拒否にし、sitemap.xml を消す。Cloudflare Pages の _headers で X-Robots-Tag: noindex も付ける。
"""
import argparse
import html
import re
import sys
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "dist"
BANNER = ('<div style="position:sticky;top:0;z-index:9999;background:#b42318;color:#fff;font:700 13px/1.6 sans-serif;'
          'padding:6px 12px;text-align:center">テスト用のページです（%s）。本番の <a href="https://coresports.jp/" style="color:#fff">coresports.jp</a> '
          'ではありません。下書きの記事も表示しています。</div>')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pr", default="")
    ap.add_argument("--sha", default="")
    args = ap.parse_args(argv)
    if not (DIST / "index.html").exists():
        raise SystemExit("dist/ がありません。先に python3 build.py --drafts を実行してください")
    label = html.escape(" ・ ".join(x for x in ("PR #%s" % args.pr if args.pr else "", args.sha[:7]) if x) or "PR のプレビュー")
    n = 0
    for p in DIST.rglob("*.html"):
        s = p.read_text(encoding="utf-8")
        if 'name="robots"' in s:
            s = re.sub(r'<meta name="robots" content="[^"]*">', '<meta name="robots" content="noindex, nofollow">', s)
        else:
            s = s.replace("<head>", '<head>\n<meta name="robots" content="noindex, nofollow">', 1)
        s = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + BANNER % label, s, count=1)
        p.write_text(s, encoding="utf-8")
        n += 1
    (DIST / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    (DIST / "sitemap.xml").unlink(missing_ok=True)
    (DIST / "CNAME").unlink(missing_ok=True)
    (DIST / "_headers").write_text("/*\n  X-Robots-Tag: noindex, nofollow\n", encoding="utf-8")
    print("テスト用にしました: %d ページ（%s）" % (n, label))
    return 0


if __name__ == "__main__":
    sys.exit(main())
