#!/usr/bin/env python3
"""coresports.jp の入口ページと全競技共通のページを dist/ に生成する（ルートの build.py から呼ぶ）。

portal/pages/*.html → dist/index.html, dist/<slug>/index.html
本文中の {{operator}} {{address}} などは portal/site.json の値に置き換わる。
"""
import hashlib
import html
import json
import re
from pathlib import Path

SRC = Path(__file__).resolve().parent          # portal/
ROOT = SRC.parent                               # リポジトリ
DIST = ROOT / "dist"



def corelib():
    """競技サイトと共通の engine/corelib.py"""
    import sys
    sys.path.insert(0, str(ROOT / "engine"))
    import corelib as L   # noqa: E402
    return L


def asp_hosts():
    """ASP（アフィリエイト）のドメイン。競技サイトと同じ engine/corelib.py の ASP_HOSTS"""
    return corelib().ASP_HOSTS


PR_NOTICE = ('<div class="wrap"><p class="pr-notice" role="note"><span class="ad-pr">PR</span>このページには広告（アフィリエイト広告を含む）が表示されます。'
             '広告は「PR」「広告」と表示した枠の中にあります。</p></div>')


def load_ads(site):
    """portal/ads.json。ASP のコードがあるのに tracking_disclosed にない（プライバシーポリシーに未記載）ならビルドを止める。"""
    path = SRC / "ads.json"
    if not path.exists():
        return {}
    ads = json.loads(path.read_text(encoding="utf-8")).get("slots", {})
    text = json.dumps(ads, ensure_ascii=False)
    disclosed = set(site.get("tracking_disclosed", []))
    for key, pat in asp_hosts().items():
        if re.search(pat, text, re.I) and key not in disclosed:
            raise SystemExit("portal/ads.json に %s の広告があります。先にプライバシーポリシー（外部送信）に記載して公開し、"
                             "portal/site.json の tracking_disclosed に %s を追加してください" % (key, key))
    for name, slot in ads.items():
        for it in slot.get("items", []):
            h = it.get("html", "")
            if re.search(r"<script|\son\w+\s*=", h, re.I):
                raise SystemExit("portal/ads.json %s: html に <script> や on〜 属性は使えません" % name)
            if it.get("kind") not in ("affiliate", "ad") or not it.get("advertiser"):
                raise SystemExit("portal/ads.json %s: 各 item に kind（affiliate / ad）と advertiser が必要です" % name)
            if 'rel="nofollow"' in h or ("<a " in h and "sponsored" not in h):
                raise SystemExit("portal/ads.json %s: 広告のリンクは rel=\"nofollow sponsored\" にしてください" % name)
    return ads


def ad_box(ads, name):
    """広告の枠の中身（「広告」の表示と広告主）。items が空なら空文字。"""
    if name not in ads:
        raise SystemExit("portal/ads.json に枠 %s がありません" % name)
    items = ads[name].get("items", [])
    if not items:
        return ""
    rows = "".join('<div class="ad-item">%s<small class="ad-kind">提供：%s</small></div>' % (it["html"], html.escape(it["advertiser"])) for it in items)
    return '<div class="ad-box"><p class="ad-label">広告</p>%s</div>' % rows


def ad_block(ads, name):
    box = ad_box(ads, name)
    return ('<aside class="ad-slot" aria-label="広告"><div class="wrap">%s</div></aside>' % box) if box else ""


def split_with_ad(block, ads, name):
    """ファーストビューのすぐ下の2カラム：ブロックの中身の右に広告（狭い画面では下）。ブロックがなければ広告だけを置く。"""
    box = ad_box(ads, name)
    if not box:
        return block
    side = '<aside class="ad-slot ad-side" aria-label="広告">%s</aside>' % box
    if not block:
        return '<section class="block"><div class="wrap">%s</div></section>' % side
    i = block.index('<div class="wrap">') + len('<div class="wrap">')
    j = block.rindex("</div></section>")
    return block[:i] + '<div class="split"><div class="split-main">' + block[i:j] + "</div>" + side + "</div>" + block[j:]


TRACKING_FORMATS = {"ga4": r"G-[A-Z0-9]{4,}", "google_ads": r"AW-\d{6,}", "meta_pixel": r"\d{10,20}"}


def tracking_tags(site):
    """site.json の tracking に ID があるタグだけを <head> に出す（空なら何も出さない）。
    ga4: Google アナリティクス（G-...）、google_ads: Google 広告（AW-...）、meta_pixel: Meta ピクセル（数字）。
    プライバシーポリシー（https://coresports.jp/privacy/ の「外部送信」）に載っているサービスだけを入れる。"""
    import re as _re
    t = site.get("tracking", {})
    for k, v in t.items():
        if k not in TRACKING_FORMATS:
            raise SystemExit("site.json tracking.%s は未対応です（%s）" % (k, " / ".join(TRACKING_FORMATS)))
        if v and not _re.fullmatch(TRACKING_FORMATS[k], v):
            raise SystemExit("site.json tracking.%s の形式が違います: %r" % (k, v))
    disclosed = set(site.get("tracking_disclosed", []))
    for k, v in t.items():
        if v and k not in disclosed:
            raise SystemExit("site.json tracking.%s に ID がありますが、tracking_disclosed にありません。先にプライバシーポリシー"
                             "（https://coresports.jp/privacy/ の外部送信）にこのサービスを記載し、公開してから tracking_disclosed に %s を追加してください" % (k, k))
    out = []
    gtag_ids = [x for x in (t.get("ga4"), t.get("google_ads")) if x]
    if gtag_ids:
        out.append('<script async src="https://www.googletagmanager.com/gtag/js?id=%s"></script>\n'
                   "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());%s</script>"
                   % (gtag_ids[0], "".join("gtag('config','%s');" % x for x in gtag_ids)))
    if t.get("meta_pixel"):
        out.append("<script>!function(f,b,e,v,n,t,s){if(f.fbq)return;n=f.fbq=function(){n.callMethod?n.callMethod.apply(n,arguments):n.queue.push(arguments)};"
                   "if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version='2.0';n.queue=[];t=b.createElement(e);t.async=!0;t.src=v;"
                   "s=b.getElementsByTagName(e)[0];s.parentNode.insertBefore(t,s)}(window,document,'script','https://connect.facebook.net/en_US/fbevents.js');"
                   "fbq('init','%s');fbq('track','PageView');</script>\n"
                   '<noscript><img height="1" width="1" style="display:none" alt="" src="https://www.facebook.com/tr?id=%s&amp;ev=PageView&amp;noscript=1"></noscript>'
                   % (t["meta_pixel"], t["meta_pixel"]))
    return "\n".join(out)


# ---------- 入口のトップ・全競技の一覧に差し込むブロック（各競技が書き出した dist/_feeds/<slug>.json から作る） ----------

WEEKDAYS = "月火水木金土日"
e = html.escape


def load_feeds(site):
    """portal/site.json の sports の順で、各競技の要約を読む（この回のビルドに含まれない競技は飛ばす）。"""
    feeds = []
    for s in site.get("sports", []):
        f = DIST / "_feeds" / ("%s.json" % s["path"].strip("/"))
        if f.exists():
            feeds.append(json.loads(f.read_text(encoding="utf-8")))
    return feeds


def write_feed_json(feeds):
    """全競技の掲載アイテムを dist/feed.json に（X への自動投稿などの外部連携用。公開してよい情報だけ）。"""
    items = [it for f in feeds for it in f.get("feed_items", [])]
    items.sort(key=lambda it: (it["published_at"], it["id"]), reverse=True)
    (DIST / "feed.json").write_text(json.dumps({"items": items}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def weekend_range(today):
    """直近の週末（土・日）。土日なら今日を含む週末。"""
    import datetime as dt
    wd = today.weekday()   # 月=0 … 日=6
    if wd == 6:
        return today, today
    sat = today + dt.timedelta(days=(5 - wd))
    return sat, sat + dt.timedelta(days=1)


def all_events(feeds):
    out = []
    for f in feeds:
        for ev in f["events"]:
            out.append(dict(ev, sport=f["sport_name"], slug=f["slug"]))
    out.sort(key=lambda ev: (ev["date"], ev["slug"], ev["id"]))
    return out


def fmt_md(d):
    import datetime as dt
    x = dt.date.fromisoformat(d)
    return "%d.%02d" % (x.month, x.day), WEEKDAYS[x.weekday()]


def event_row(ev, root):
    md, wd = fmt_md(ev["date"])
    end = ""
    if ev.get("date_end") and ev["date_end"] != ev["date"]:
        end = "–" + fmt_md(ev["date_end"])[0].split(".")[1] if ev["date_end"][:7] == ev["date"][:7] else "–" + fmt_md(ev["date_end"])[0]
    chips = '<span class="chip chip-sport">%s</span><span class="chip chip-kind">%s</span>' % (e(ev["sport"]), e(ev["kind"]))
    if ev.get("beginner"):
        chips += '<span class="chip chip-beginner">初心者歓迎</span>'
    if ev["status"] == "postponed":
        chips += '<span class="chip chip-warn">延期</span>'
    elif ev["status"] == "unverified":
        chips += '<span class="chip chip-warn">日程未確認</span>'
    return ('<li class="ev-row" data-sport="%s"%s><a href="%s%s/events/%s/" data-track="click_related_content" data-sport="%s">'
            '<time datetime="%s"><b>%s%s</b><small>%s</small></time><span class="ev-main"><span class="ev-chips">%s</span>'
            '<span class="ev-title">%s</span><span class="ev-meta">%s ・ %s</span></span></a></li>') % (
        e(ev["slug"]), ' data-beginner="1"' if ev.get("beginner") else "", root, ev["slug"], ev["id"], e(ev["slug"]),
        ev["date"], md, end, wd, chips, e(ev["title"]), e(ev["region"]), e(ev["category"]))


def block_weekend(feeds, today, root):
    """今週末の大会・体験会。少ないとき（3件未満）は、その後の予定で6件まで補う。"""
    sat, sun = weekend_range(today)
    evs = [ev for ev in all_events(feeds) if ev["date"] <= sun.isoformat() and (ev.get("date_end") or ev["date"]) >= sat.isoformat()]
    title = "今週末のスポーツ"
    sub = "%d月%d日（土）・%d日（日）" % (sat.month, sat.day, sun.day) if sat != sun else "%d月%d日（日）" % (sun.month, sun.day)
    rows = "".join(event_row(ev, root) for ev in evs[:8])
    more = ""
    if len(evs) < 3:
        later = [ev for ev in all_events(feeds) if ev["date"] > sun.isoformat()][:6 - len(evs)]
        if later:
            more = '<h3 class="ev-sub">その後の予定</h3><ul class="ev-list">%s</ul>' % "".join(event_row(ev, root) for ev in later)
    if not rows and not more:
        return ""
    body = ('<ul class="ev-list">%s</ul>' % rows) if rows else '<p class="note">今週末に開催の大会・体験会は、いま掲載していません。</p>'
    return """<section class="block" id="weekend"><div class="wrap">
  <div class="block-head"><div><p class="eyebrow">( THIS WEEKEND )</p><h2>%s<span>%s</span></h2></div><a class="pill" href="%sevents/">すべての大会・イベント</a></div>
  %s%s
</div></section>""" % (title, sub, root, body, more)


def block_sports(feeds, root):
    cards = []
    for f in feeds:
        nxt = next(iter(f["events"]), None)
        nxt_html = ('<a class="sc-next" href="%s%s/events/%s/"><small>次の%s</small>%s<span>%s（%s）・%s</span></a>' % (
            root, f["slug"], nxt["id"], e(nxt["kind"]), e(nxt["title"]), fmt_md(nxt["date"])[0], fmt_md(nxt["date"])[1], e(nxt["region"]))) if nxt else ""
        credit = ""   # 画像生成AIの画像は、画像に表記を重ねず、フッターの脚注で説明する
        cards.append("""<article class="card">
  <a class="cover" href="%s%s/" data-track="select_sport" data-sport="%s"><img src="%sstatic/%s.jpg" alt="" loading="lazy" width="640" height="400"><b>%s</b>%s</a>
  <div class="body">
    %s<h3><a href="%s%s/" data-track="select_sport" data-sport="%s">%s</a></h3>
    <p>%s</p>
    %s
    <p class="sc-links"><a href="%s%s/calendar/">%s</a><a href="%s%s/guide/">%s</a></p>
  </div>
</article>""" % (root, f["slug"], e(f["slug"]), root, f["slug"], e(f["sport_en"]), credit,
                 ('<p class="sc-theme">%s</p>' % e(f["theme"])) if f.get("theme") else "", root, f["slug"], e(f["slug"]), e(f["title"]),
                 e(f["pitch"]), nxt_html, root, f["slug"], e(f["calendar_title"]), root, f["slug"], e(f["guide_title"])))
    return "\n".join(cards)


def article_cards(feeds, root, limit=None):
    arts = []
    for f in feeds:
        for a in f["articles"]:
            arts.append(dict(a, sport=f["sport_name"], slug_sport=f["slug"], path=a.get("path") or "notes/%s/" % a["slug"]))
    arts.sort(key=lambda a: (a["date"], a["slug"]), reverse=True)
    arts = arts[:limit] if limit else arts
    return "".join("""<article class="post">
  <a class="post-cover" href="%s%s/%s" tabindex="-1" aria-hidden="true"><img src="%s%s/%s" alt="" loading="lazy" width="640" height="400">%s</a>
  <div class="post-body"><p class="post-meta"><span class="chip chip-sport">%s</span><span>%s</span><time datetime="%s">%s</time></p>
  <h3><a href="%s%s/%s" data-track="click_related_content">%s</a></h3><p>%s</p></div>
</article>""" % (root, a["slug_sport"], a["path"], root, a["slug_sport"], e(a["cover"]),
                 ('<small class="img-credit">%s</small>' % e(a["credit"])) if a.get("credit") else "", e(a["sport"]), e(a["label"]), a["date"],
                 "%d.%02d.%02d" % tuple(int(x) for x in a["date"].split("-")), root, a["slug_sport"], a["path"], e(a["title"]), e(a["summary"]))
                   for a in arts), len(arts)


def block_latest(feeds, root):
    cards, n = article_cards(feeds, root, limit=6)
    if not n:
        return ""
    return """<section class="block block-paper" id="latest"><div class="wrap">
  <div class="block-head"><div><p class="eyebrow">( LATEST )</p><h2>新着記事<span>全競技の記事から</span></h2></div><a class="pill" href="%sarticles/">すべての記事</a></div>
  <div class="posts">%s</div>
</div></section>""" % (root, cards)


COMMUNITY_MIN = 3   # 全競技で公開中のレポートがこの件数に達するまで、トップに「みんなの投稿」を出さない


def block_community(feeds, root):
    """みんなの投稿（全競技の観戦・参加レポート）。件数が少ないあいだは出さない（下の「情報掲載」で募集する）。"""
    reps = [dict(r, sport=f["sport_name"], slug=f["slug"]) for f in feeds for r in f.get("reports", [])]
    if len(reps) < COMMUNITY_MIN:
        return ""
    reps.sort(key=lambda r: (r["date"], r["id"]), reverse=True)
    cards = "".join("""<article class="post rep">
  <div class="post-body"><p class="post-meta"><span class="chip chip-sport">%s</span><span class="chip chip-reader">読者の投稿</span><span>%s</span><time datetime="%s">%s</time></p>
  <h3><a href="%s%s/community/%s/" data-track="click_related_content">%s</a></h3><p>%s…</p><p class="rep-by">%s</p></div>
</article>""" % (e(r["sport"]), e(r["kind"]), r["date"], r["date"].replace("-", "."), root, r["slug"], r["id"], e(r["title"]), e(r["excerpt"]), e(r["author"]))
                    for r in reps[:6])
    return """<section class="block" id="community"><div class="wrap">
  <div class="block-head"><div><p class="eyebrow">( COMMUNITY )</p><h2>みんなの投稿<span>観戦・参加レポート</span></h2></div><a class="pill" href="%ssubmit/#report">レポートを投稿する</a></div>
  <div class="posts">%s</div>
</div></section>""" % (root, cards)


def block_first_step(feeds, root):
    items = "".join('<a class="fs" href="%s%s/guide/"><b>%s</b><span>%s</span><small>%s</small></a>' % (
        root, f["slug"], e(f["sport_name"]), e(f["guide_title"]), e(f["guide_description"])) for f in feeds)
    return items


def block_all_events(feeds, root):
    evs = all_events(feeds)
    if not evs:
        return '<p class="note">開催予定の大会・イベントは、いま掲載していません。</p>'
    buttons = '<button type="button" data-sport-filter="" aria-pressed="true">すべて</button>' + "".join(
        '<button type="button" data-sport-filter="%s" aria-pressed="false">%s</button>' % (e(f["slug"]), e(f["sport_name"])) for f in feeds if f["events"])
    beg = '<label class="check"><input type="checkbox" id="only-beginner"> 初心者歓迎のみ</label>' if any(ev.get("beginner") for ev in evs) else ""
    months, rows = [], []
    for ev in evs:
        m = ev["date"][:7]
        if m not in months:
            months.append(m)
            rows.append('<li class="ev-month" data-month="%s">%d年%d月</li>' % (m, int(m[:4]), int(m[5:])))
        rows.append(event_row(ev, root))
    return """<div class="filter-bar" role="group" aria-label="競技で絞り込む">%s%s</div>
<p class="count" id="ev-count" aria-live="polite">%d件</p>
<ul class="ev-list" id="all-events">%s</ul>""" % (buttons, beg, len(evs), "".join(rows))


def block_all_articles(feeds, root):
    cards, n = article_cards(feeds, root)
    return ('<div class="posts">%s</div>' % cards) if n else '<p class="note">記事は準備中です。</p>'


def dynamic_blocks(site, today, root, ads=None):
    feeds = load_feeds(site)
    return {
        "weekend": block_weekend(feeds, today, root),
        "weekend_ad": split_with_ad(block_weekend(feeds, today, root), ads or {}, "home-top"), "sport_cards": block_sports(feeds, root), "latest": block_latest(feeds, root),
        "community": block_community(feeds, root), "first_step": block_first_step(feeds, root),
        "all_events": block_all_events(feeds, root), "all_articles": block_all_articles(feeds, root),
    }


def main(today=None):
    site = json.loads((SRC / "site.json").read_text(encoding="utf-8"))
    layout = (SRC / "layout.html").read_text(encoding="utf-8")
    # お問い合わせフォームは埋め込まず、外部のフォームページへのリンクにする
    # （ページを開いただけでは外部サービスに情報が送られないように。送られるのはリンクを押した人だけ）
    form = site.get("contact_form_url", "").strip()
    if form and not form.startswith("https://"):
        raise SystemExit("contact_form_url は https:// で始まるフォームページのURLにしてください")
    if "embedded=true" in form:
        raise SystemExit("contact_form_url は埋め込み用ではなく、通常のフォームページのURLにしてください")
    site["contact_form_block"] = (
        '<div class="form-link"><a class="form-btn" href="%s" target="_blank" rel="noopener noreferrer">お問い合わせフォームを開く</a>'
        '<p>%sのページが新しいタブで開きます。</p></div>' % (html.escape(form), html.escape(site.get("contact_form_service", "外部サービス")))) if form \
        else '<p class="note">お問い合わせフォームは準備中です。</p>'
    sub = site.get("submit_form_url", "").strip()   # 情報掲載・投稿のフォーム（Google フォーム。当面は代表者の個人アカウント、のちに法人へ移す）。空のあいだはお問い合わせフォームに案内する
    if sub and (not sub.startswith("https://") or "embedded=true" in sub):
        raise SystemExit("submit_form_url は https:// で始まる、埋め込み用でないフォームページのURLにしてください")
    site["submit_form_block"] = (
        '<div class="form-link"><a class="form-btn" href="%s" target="_blank" rel="noopener noreferrer" data-track="click_submit_content">投稿フォームを開く</a>'
        '<p>%sのページが新しいタブで開きます。このページを開いただけでは、外部に情報は送信されません。</p></div>' % (html.escape(sub), html.escape(site.get("contact_form_service", "外部サービス")))) if sub \
        else '<p class="note">投稿フォームは準備中です。それまでは<a href="../contact/">お問い合わせフォーム</a>から、掲載のご依頼であることと下の項目をご記入のうえお送りください（観戦・参加レポートは、投稿フォームの公開後に受け付けます）。</p>'
    import shutil
    import datetime as dt
    today_date = dt.date.fromisoformat(today) if today else dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
    DIST.mkdir(exist_ok=True)
    shutil.copytree(SRC / "static", DIST / "static", dirs_exist_ok=True)
    if (SRC / "static" / "favicon.ico").exists():   # ブラウザが既定で見に行く /favicon.ico（scripts/make_brand_assets.py が作る）
        shutil.copy(SRC / "static" / "favicon.ico", DIST / "favicon.ico")
    asset_v = hashlib.sha1((SRC / "static" / "style.css").read_bytes()).hexdigest()[:8]
    ads = load_ads(site)
    pages = sorted((SRC / "pages").glob("*.html"))
    for p in pages:
        text = p.read_text(encoding="utf-8")
        m = re.match(r"<!--\s*title:\s*(.+?)\ndescription:\s*(.+?)\n-->\n", text, re.S)
        if not m:
            raise SystemExit("%s: 先頭に <!-- title: ... description: ... --> が必要です" % p.name)
        title, desc, body = m.group(1).strip(), m.group(2).strip(), text[m.end():]
        slug = p.stem
        out = DIST / ("index.html" if slug == "index" else "%s/index.html" % slug)
        root = "" if slug == "index" else "../"
        values = {"title": html.escape(title), "description": html.escape(desc), "content": body, "page": slug,
                  "canonical": site["base_url"] + ("" if slug == "index" else slug + "/"), "root": root, "asset_v": asset_v}
        values["tracking_tags"] = tracking_tags(site)
        for k in ("about", "contact", "events", "articles", "submit"):
            values["nav_" + k] = ' aria-current="page"' if slug == k else ""
        values["asset_js"] = hashlib.sha1((SRC / "static" / "portal.js").read_bytes()).hexdigest()[:8]
        out_html = layout
        for k, v in values.items():
            out_html = out_html.replace("{{%s}}" % k, v)
        if slug == "index":   # 組織の構造化データ（公式の X を sameAs に）
            org = {"@context": "https://schema.org", "@type": "Organization", "name": site["brand"], "alternateName": "コアスポ",
                   "url": site["base_url"], "sameAs": [site["x_url"]]}
            out_html = out_html.replace("</head>", '<script type="application/ld+json">%s</script>\n</head>' % json.dumps(org, ensure_ascii=False), 1)
        if "<!-- noindex -->" in body:   # 閲覧者ごとに中身が変わるページ（お気に入り）は検索エンジンに登録しない
            out_html = out_html.replace("</head>", '<meta name="robots" content="noindex">\n</head>', 1)
        out_html = out_html.replace("{{contact_form_block}}", site["contact_form_block"]).replace("{{submit_form_block}}", site["submit_form_block"])
        if "{{ad:" in out_html:
            out_html = re.sub(r"\{\{ad:([\w-]+)\}\}", lambda m: ad_block(ads, m.group(1)), out_html)
        if "{{block:" in out_html:
            blocks = dynamic_blocks(site, today_date, root, ads)
            out_html = re.sub(r"\{\{block:(\w+)\}\}", lambda m: blocks[m.group(1)], out_html)
        if 'class="ad-slot' in out_html:   # 広告を表示するページは、ファーストビュー（本文の先頭）に「PR」を表示する
            out_html = out_html.replace('<main id="main" data-page="%s">\n' % slug, '<main id="main" data-page="%s">\n%s\n' % (slug, PR_NOTICE), 1)
        sw = "".join('<li><a href="%s%s" data-track="select_sport" data-sport="%s">%s</a></li>' % (root, s["path"], html.escape(s["path"].strip("/")), html.escape(s["name"])) for s in site["sports"])
        out_html = out_html.replace("{{sport_menu}}", sw).replace("{{sport_menu_flat}}", "".join(
            '<a href="%s%s">%s</a>' % (root, s["path"], html.escape(s["name"])) for s in site["sports"]))
        for k, v in site.items():
            if isinstance(v, str):
                out_html = out_html.replace("{{%s}}" % k, html.escape(v))
        out_html = out_html.replace("{{root}}", root)
        if "{{" in out_html:
            raise SystemExit("%s: 置き換えられていない {{...}} があります: %s" % (p.name, re.findall(r"\{\{[^}]+\}\}", out_html)))
        # A8.net の広告リンクに出どころのパラメータ（入口・共通ページは id1=top、id2＝ページ。トップは index）
        out_html = corelib().a8_params(out_html, "top", slug)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(out_html, encoding="utf-8")
        print("生成: %s" % out.relative_to(ROOT))
    write_feed_json(load_feeds(site))
    shutil.rmtree(DIST / "_feeds", ignore_errors=True)   # 各競技の要約は入口の生成にだけ使う（公開しない）


if __name__ == "__main__":
    main()
