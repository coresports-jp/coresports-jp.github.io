#!/usr/bin/env python3
"""週末・月間の大会まとめ記事を、大会データ（events.json）だけから下書きする。

  python3 sport.py padel roundup --weekend                 # 次の土日（今日が土日ならその週末）
  python3 sport.py padel roundup --weekend 2026-12-05      # その日を含む週末
  python3 sport.py orienteering roundup --month 2026-12    # その月
  python3 sport.py orienteering roundup --month 2026-12 --write   # articles/ に書き出す（既にあれば上書きしない）

出力は `type: roundup`・`author: ai`・`status: draft` の記事。日付・会場は {{date:ID}}・{{event:ID}} で大会データから
差し込み、本文に日時や数字を直接書かない。中止の大会は載せない（延期は載せる）。
公開は編集者が内容を確認し、`status: published` と `reviewed_at` を入れて行う。対象の大会がなければ何も作らない（終了コード 3）。
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import corelib as L  # noqa: E402

DEFAULT_NOTES = [
    "日程・会場・申込などの案内は変わることがあります。出かける前に、各大会の公式案内で最新の情報を確認してください。",
    "{{site_title}} に載せているのは、編集部が公式発表で確認した大会だけです。",
]


def overlaps(ev, start, end):
    s = L.parse_date(ev["date"])
    e = L.parse_date(ev.get("date_end") or ev["date"])
    return s <= end and e >= start


def weekend_of(day):
    """day を含む週末（土・日）。平日なら次の土日。"""
    sat = day + dt.timedelta(days=(5 - day.weekday()) % 7) if day.weekday() != 6 else day - dt.timedelta(days=1)
    return sat, sat + dt.timedelta(days=1)


def tagged_beginner(ev):
    """大会データの beginner（公式に「初心者歓迎」と案内されている）。区分で初心者向けとしているものは含めない。"""
    return bool(ev.get("beginner"))


def beginner_intro(evs):
    n = sum(tagged_beginner(ev) for ev in evs)
    if n and n == len(evs):
        return ["ここに挙げた大会は、どれも公式の案内で「初心者歓迎」とされています。", ""]
    if n:
        return ["公式の案内で「初心者歓迎」とされている大会には、その旨を書き添えています。", ""]
    return []


def pick(events, start, end):
    evs = [ev for ev in events if ev.get("status") != "cancelled" and overlaps(ev, start, end)]
    return sorted(evs, key=lambda ev: (ev["date"], ev.get("date_end") or ev["date"], ev["id"]))


def front(title, slug, today, events, summary):
    return "\n".join([
        "---",
        "title: %s" % title,
        "slug: %s" % slug,
        "date: %s" % today.isoformat(),
        "status: draft",
        "type: roundup",
        "author: ai",
        "events: %s" % ", ".join(ev["id"] for ev in events),
        "summary: %s" % summary,
        "---",
    ])


def notes(copy):
    lines = ["## 出かける前に", ""]
    lines += ["- %s" % n for n in DEFAULT_NOTES + copy.get("roundup_notes", [])]
    return lines


def event_block(ev, copy, mark_beginner=True):
    out = ["{{event:%s}}" % ev["id"], ""]
    if ev.get("status") == "postponed":
        out += ["延期と発表されています。新しい日程は公式案内で確認してください。", ""]
    if mark_beginner and tagged_beginner(ev):
        out += ["公式の案内で「初心者歓迎」とされている大会です。", ""]
    out += ["<!-- 編集部へ：この大会の見どころ・注意点を、大会データ（summary・games・sources）にある事実だけで1〜2文足してよい -->", ""]
    return out


def weekend_article(events, site, copy, today, day):
    sat, sun = weekend_of(day)
    evs = pick(events, sat, sun)
    if not evs:
        return None
    label = "%d月%d日・%d日" % (sat.month, sat.day, sun.day) if sat.month == sun.month else \
        "%d月%d日・%d月%d日" % (sat.month, sat.day, sun.month, sun.day)
    title = "%sの%s 大会まとめ" % (label, site["sport_name"])
    slug = "%s-weekend-roundup" % sat.isoformat()
    groups = [("土曜の大会", [ev for ev in evs if ev["date"] == sat.isoformat() and (ev.get("date_end") or ev["date"]) == ev["date"]]),
              ("日曜の大会", [ev for ev in evs if ev["date"] == sun.isoformat()]),
              ("複数日にわたる大会", [ev for ev in evs if ev["date"] != sun.isoformat()
                                               and not (ev["date"] == sat.isoformat() and (ev.get("date_end") or ev["date"]) == ev["date"])])]
    body = ["この週末に開催予定の%sの大会を、%s の大会データからまとめました。日程・会場・公式案内へのリンクは各大会のカードから確認できます。"
            % (site["sport_name"], "{{site_title}}"), ""] + beginner_intro(evs)
    mark = not all(tagged_beginner(ev) for ev in evs)
    for heading, items in groups:
        if items:
            body += ["## %s" % heading, ""]
            for ev in items:
                body += event_block(ev, copy, mark)
    body += notes(copy)
    summary = "この週末（%s）に開催予定の%sの大会を、公式発表をもとにまとめました。" % (label, site["sport_name"])
    return slug, front(title, slug, today, evs, summary) + "\n\n" + "\n".join(body).rstrip() + "\n"


def month_article(events, site, copy, today, ym):
    first = L.parse_date(ym + "-01")
    nxt = (first.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    evs = pick(events, first, nxt - dt.timedelta(days=1))
    if not evs:
        return None
    title = "%d年%d月の%s 大会まとめ" % (first.year, first.month, site["sport_name"])
    slug = "%s-monthly-roundup" % ym
    order = {c: i for i, c in enumerate(L.CATEGORIES)}
    cats = sorted({ev["category"] for ev in evs}, key=lambda c: order.get(c, 99))
    body = ["この月に開催予定の%sの大会を、%s の大会データからまとめました。区分ごとに日付の順で並べています。"
            % (site["sport_name"], "{{site_title}}"), ""]
    body += beginner_intro(evs)
    mark = not all(tagged_beginner(ev) for ev in evs)
    for c in cats:
        body += ["## %s" % c, ""]
        for ev in [ev for ev in evs if ev["category"] == c]:
            body += event_block(ev, copy, mark)
    body += notes(copy)
    summary = "%d年%d月に開催予定の%sの大会を、公式発表をもとに区分ごとにまとめました。" % (first.year, first.month, site["sport_name"])
    return slug, front(title, slug, today, evs, summary) + "\n\n" + "\n".join(body).rstrip() + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--weekend", nargs="?", const="", metavar="YYYY-MM-DD", help="その日を含む週末（省略時は今日から見て次の週末）")
    g.add_argument("--month", metavar="YYYY-MM", help="その月")
    ap.add_argument("--today", help="記事の日付（既定は日本時間の今日）")
    ap.add_argument("--write", action="store_true", help="articles/ に書き出す（同じ slug の記事があれば書かない）")
    args = ap.parse_args(argv)

    today = L.parse_date(args.today) if args.today else L.today_jst()
    data = L.load_events()
    site = L.load_site()
    copy_path = L.ROOT / "copy.json"
    copy = json.loads(copy_path.read_text(encoding="utf-8")) if copy_path.exists() else {}
    if args.month is not None:
        res = month_article(data["events"], site, copy, today, args.month)
    else:
        res = weekend_article(data["events"], site, copy, today, L.parse_date(args.weekend) if args.weekend else today)
    if not res:
        print("対象の大会がありません（記事は作りません）", file=sys.stderr)
        return 3
    slug, text = res
    if not args.write:
        print(text)
        return 0
    existing = {a.get("slug"): a["_path"] for a in L.load_articles()}
    if slug in existing:
        print("同じ slug の記事があります（上書きしません）: articles/%s" % existing[slug].name, file=sys.stderr)
        return 0
    path = L.ARTICLES_DIR / ("%s.md" % slug)
    L.ARTICLES_DIR.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print("書き出しました: articles/%s" % path.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
