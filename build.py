#!/usr/bin/env python3
"""coresports.jp 全体（入口・共通ページ＋各競技）を dist/ に生成する。標準ライブラリのみ（Python 3.9 以上）。

  python3 build.py                     # 全部
  python3 build.py --sport lacrosse    # 入口とラクロスだけ
  python3 build.py --drafts            # 下書き記事も含める（確認用。公開には使わない）
  python3 build.py --today 2026-12-06  # 基準日（日本時間）を指定（確認用）
  python3 build.py --serve             # 生成後 http://localhost:8000/ で配信

競技は sports/<slug>/（site.json があるフォルダ）。公開URLは coresports.jp/<slug>/。
各競技は engine/sitegen.py を、環境変数 CORESPORTS_SPORT_DIR に競技フォルダを入れて別プロセスで実行する。
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"


def sports(only=None):
    found = sorted(p.parent for p in (ROOT / "sports").glob("*/site.json"))
    if only:
        found = [p for p in found if p.name in only]
        missing = set(only) - {p.name for p in found}
        if missing:
            raise SystemExit("競技が見つかりません: %s" % ", ".join(sorted(missing)))
    return found


BASE_URL = "https://coresports.jp/"


def write_sitemap(drafts=False):
    """dist/ の全ページ（404 を除く）を sitemap.xml に、robots.txt にその場所を書く。下書きを含むビルドでは作らない。"""
    if drafts:
        return
    import datetime as dt
    from xml.sax.saxutils import escape
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    urls = []
    for f in sorted(DIST.rglob("index.html")):
        if 'name="robots" content="noindex"' in f.read_text(encoding="utf-8"):
            continue   # 中身のないページ（記事0本の一覧など）は登録しない
        rel = f.parent.relative_to(DIST).as_posix()
        urls.append(BASE_URL + ("" if rel == "." else rel + "/"))
    body = "".join("<url><loc>%s</loc><lastmod>%s</lastmod></url>\n" % (escape(u), today) for u in urls)
    (DIST / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                      '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s</urlset>\n' % body,
                                      encoding="utf-8")
    (DIST / "robots.txt").write_text("User-agent: *\nAllow: /\n\nSitemap: %ssitemap.xml\n" % BASE_URL, encoding="utf-8")


def run_sport(sport_dir, extra):
    env = dict(os.environ, CORESPORTS_SPORT_DIR=str(sport_dir))
    return subprocess.run([sys.executable, str(ROOT / "engine" / "sitegen.py")] + extra, env=env).returncode


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sport", action="append", help="この競技だけ生成（複数指定可）")
    p.add_argument("--drafts", action="store_true")
    p.add_argument("--today")
    p.add_argument("--ads-preview", action="store_true")
    p.add_argument("--serve", action="store_true")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args(argv)
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()
    extra = (["--drafts"] if args.drafts else []) + (["--today", args.today] if args.today else []) \
        + (["--ads-preview"] if args.ads_preview else [])
    for sd in sports(args.sport):
        if run_sport(sd, extra) != 0:
            raise SystemExit("競技 %s の生成に失敗しました" % sd.name)
    # 入口は各競技のあとに作る（各競技が書き出した dist/_feeds/ の大会・記事を、トップの「今週末」「新着記事」に使う）
    sys.path.insert(0, str(ROOT / "portal"))
    import build_portal
    build_portal.main(today=args.today)
    write_sitemap(args.drafts)
    (DIST / "CNAME").write_text("coresports.jp\n", encoding="utf-8")
    (DIST / ".nojekyll").write_text("", encoding="utf-8")
    if args.serve:
        import functools
        import http.server
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DIST))
        print("http://localhost:%d/ で配信中（Ctrl+C で終了）" % args.port)
        http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler).serve_forever()


if __name__ == "__main__":
    sys.exit(main())
