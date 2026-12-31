#!/usr/bin/env python3
"""静的サイト生成（サイト名・ブランドは site.json の title / brand / sport_name / sport_en）。

原本: events.json（大会・会場・チーム・リーグ）/ sport.json / articles/*.md / site.json / templates/ / static/
生成物: dist/ （毎回削除して作り直す。手で編集しない）

使い方:
  python3 build.py              # dist/ を生成
  python3 build.py --drafts     # 下書き記事も含めて生成（確認用。公開には使わない）
  python3 build.py --serve      # 生成後 http://localhost:8000 で配信
  python3 build.py --today 2026-12-01   # 基準日（日本時間）を指定して生成（確認用）
  python3 build.py --events test.json --out /tmp/preview   # 別データで確認用に生成
"""
import argparse
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path

import corelib as L

ROOT = L.ROOT          # 競技フォルダ（データ・記事・競技の画像）
ENGINE = L.ENGINE      # 共通エンジン（テンプレート・CSS・JS）
DIST = L.REPO / "dist" / L.SPORT_SLUG
TEMPLATE = (ENGINE / "templates" / "base.html").read_text(encoding="utf-8")

e = html.escape


def ue(text):
    """読者の投稿の文字列。HTML に加えて {{…}}（ページの差し込み）も無効にする。"""
    return html.escape(text).replace("{", "&#123;").replace("}", "&#125;")


def asset_version():
    """CSS・JSの内容から短い版番号を作る（更新後に古いキャッシュが使われないように URL に付ける）。"""
    import hashlib
    h = hashlib.sha1()
    for name in ("style.css", "site.js"):
        h.update((ENGINE / "static" / name).read_bytes())
    return h.hexdigest()[:8]


# ---------- 共通 ----------

def short_name(series):
    name = re.sub(r"^第\d+回", "", series["name"])
    for word in TITLE_STRIP:
        name = name.replace(word, "")
    return name


def event_title(ev, series):
    if not TITLE_ROUND or ev.get("provided_by"):   # 主催者提供の大会は、届いた名前をそのまま使う
        return short_name(series[ev["series"]])
    return "%s %s" % (short_name(series[ev["series"]]), ev["round"])


NOTES_LEAD = "観戦メモ、プレビュー、試合レポート、リーグ戦のまとめ。どの記事も、{{site_title}} が公式発表から確認した大会データ（日程・対戦・スコア・順位表）をもとに書いています。"   # copy.json の notes_lead で上書き
TITLE_ROUND = True   # 大会名の後ろに round を付けるか（copy.json の title_with_round。1大会1件の競技は false）
TITLE_STRIP = []   # 大会名の短縮で消す語（copy.json の title_strip。例 ["ラクロス", "大会"]）


def VT(ctx):
    """会場ページの名前（copy.json の venues_title。例「コート・施設」。既定「会場」）。"""
    return ctx["copy"].get("venues_title", "会場")


def abs_url(ctx, path=""):
    """競技サイト内のパス（例 static/img/hero.jpg）を絶対URLに。"""
    return ctx["site"]["base_url"].rstrip("/") + "/" + path.lstrip("/")


def x_account():
    """公式の X アカウント（portal/site.json の x_url・x_handle）。(URL, ハンドル) を返す。"""
    d = L.load_json(L.REPO / "portal" / "site.json")   # フォームの設定と違い、テストでも差し替えない
    url, handle = d.get("x_url", ""), d.get("x_handle", "")
    if not url.startswith("https://x.com/") or not handle.startswith("@"):
        raise SystemExit("portal/site.json の x_url（https://x.com/…）と x_handle（@…）が必要です")
    return url, handle


def x_follow(url, handle):
    """記事・ガイド・大会ページの末尾の「Xでフォロー」。リンクを押したときだけ X を開く。"""
    return ('<section class="wrap narrow x-follow" aria-label="Xでフォロー"><p><a class="share-btn share-x" href="%s" target="_blank" rel="noopener noreferrer">Xでフォロー</a>'
            '<span class="fine"> 新着の大会・記事を %s でお知らせしています。</span></p></section>\n') % (e(url), e(handle))


def jsonld(obj):
    """構造化データ（JSON-LD）。ページに表示している内容だけを入れる。"""
    return '<script type="application/ld+json">%s</script>\n' % json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def breadcrumb_ld(ctx, items):
    """パンくず（[(名前, 競技サイト内のパス)]）の BreadcrumbList。先頭は競技サイトのトップ。"""
    trail = [(ctx["site"]["title"], "")] + list(items)
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": abs_url(ctx, p)} for i, (n, p) in enumerate(trail)]}


def page(out_path, title, content, ctx, description=None, kind="page", nav=None, og_type="website", image=None, ld=(), noindex=False):
    content = content.replace("LISTVENUEWORD", e(ctx["copy"].get("list_venue_word", "会場"))).replace("VENUESTITLE", e(VT(ctx))).replace("VENUEWORD", e(ctx["copy"].get("venue_word", "会場")))
    depth = len(Path(out_path).parts) - 1
    root = "../" * depth
    site = ctx["site"]
    canonical = ""
    url = abs_url(ctx, str(out_path).replace("index.html", ""))
    content = content.replace("SHAREBAR", share_bar(url, title))
    if site.get("base_url") and kind != "404":
        canonical = '<link rel="canonical" href="%s">\n<meta property="og:url" content="%s">\n' % (e(url), e(url))
    img = image or site.get("hero_image", "static/img/hero.jpg")
    xurl, xhandle = x_account()
    canonical += ('<meta property="og:image" content="%s">\n<meta name="twitter:card" content="summary_large_image">\n'
                  '<meta name="twitter:site" content="%s">\n') % (e(abs_url(ctx, img)), e(xhandle))
    if kind in ("article", "event", "guide", "feature"):
        content += x_follow(xurl, xhandle)
    if noindex or kind == "404":
        canonical += '<meta name="robots" content="noindex">\n'
    canonical += "".join(jsonld(x) for x in ld if x)
    if 'class="ad-item' in content or 'class="ad-inline' in content:
        # 広告を表示するページは、ファーストビュー（本文の先頭）に「PR」を表示する（景品表示法のステルスマーケティング規制）
        content = '<div class="wrap">%s</div>\n' % PR_NOTICE + content
    values = {
        "title": e(title),
        "description": e(description or site["description"]),
        "root": root,
        "content": brandify(content, site).replace("{{root}}", root),
        "page_kind": kind,
        "canonical": canonical,
        "og_type": og_type,
    }
    for key in ("home", "calendar", "teams", "venues", "leagues", "notes", "community", "guide", "rules", "records", "recruit", "tools", "classes"):
        values["nav_" + key] = ' aria-current="page"' if nav == key else ""
    for k in ("brand", "sport_name", "sport_en", "governing_body", "org_url", "operator"):
        values[k] = e(site[k])
    values["site_title"] = e(site["title"])
    values["x_url"], values["x_handle"] = e(xurl), e(xhandle)
    values["site_purpose"] = e(ctx["copy"].get("site_purpose", site["sport_name"] + "を知る・観る・プレーする人"))   # フッターの「〜のための独立系メディア」
    values["asset_v"] = ctx.setdefault("asset_v", asset_version())
    values["tracking_tags"] = tracking_tags(site)
    nav_html, tab_html, footer_html = menus(ctx)
    out = (TEMPLATE.replace("{{nav_cta}}", e(ctx["copy"].get("nav_cta", "日程を探す"))).replace("{{nav_cta_href}}", ctx["copy"].get("nav_cta_href", "calendar/"))
           .replace("{{sport_switch}}", sport_switch(ctx)).replace("{{nav_links}}", nav_html).replace("{{tab_links}}", tab_html).replace("{{footer_links}}", footer_html))
    for k, v in values.items():
        out = out.replace("{{%s}}" % k, v)
    # A8.net の広告リンクに出どころのパラメータ（id1＝競技、id2＝ページの種類、id3＝text / banner）
    parts = Path(out_path).parts
    out = L.a8_params(out, L.SPORT_SLUG, parts[0] if len(parts) > 1 else Path(out_path).stem)
    target = DIST / out_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(out, encoding="utf-8")
    ctx["pages"].append(str(out_path))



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


def brandify(text, site):
    """本文中の {{site_title}} / {{brand}} を site.json の値に置き換える（他競技に転用するときに文言を直さなくてよいように）。"""
    return (text.replace("{{site_title}}", e(site["title"])).replace("{{brand}}", e(site["brand"]))
            .replace("{{sport_en}}", e(site["sport_en"])))

# メニュー（ヘッダーとスマートフォンのタブバー）。項目と順番は copy.json の nav / tabbar、表示名は nav_labels で上書きできる
NAV_ITEMS = {
    "calendar": "<a href=\"{{root}}calendar/\"{{nav_calendar}}>大会日程</a>",
    "notes": "<a href=\"{{root}}notes/\"{{nav_notes}}>記事</a>",
    "leagues": "<a href=\"{{root}}leagues/\"{{nav_leagues}}>順位</a>",
    "teams": "<a href=\"{{root}}teams/\"{{nav_teams}}>チーム</a>",
    "venues": "<a href=\"{{root}}venues/\"{{nav_venues}}>会場</a>",
    "community": "<a href=\"{{root}}community/\"{{nav_community}}>みんなの投稿</a>",
    "guide": "<a href=\"{{root}}guide/\"{{nav_guide}}>はじめての方へ</a>",
    "rules": "<a href=\"{{root}}rules/\"{{nav_rules}}>ルール</a>",
    "records": "<a href=\"{{root}}records/\"{{nav_records}}>記録</a>",
    "recruit": "<a href=\"{{root}}recruit/\"{{nav_recruit}}>メンバー募集</a>",
    "tools": "<a href=\"{{root}}tools/\"{{nav_tools}}>ツール</a>",
    "classes": "<a href=\"{{root}}classes/\"{{nav_classes}}>教室・体験会</a>"
}
TAB_ITEMS = {
    "home": "<a href=\"{{root}}\"{{nav_home}}><svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" aria-hidden=\"true\"><path d=\"M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z\"/></svg>ホーム</a>",
    "calendar": "<a href=\"{{root}}calendar/\"{{nav_calendar}}><svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" aria-hidden=\"true\"><rect x=\"3\" y=\"5\" width=\"18\" height=\"16\" rx=\"2\"/><path d=\"M3 10h18M8 3v4M16 3v4\"/></svg>日程</a>",
    "notes": "<a href=\"{{root}}notes/\"{{nav_notes}}><svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" aria-hidden=\"true\"><path d=\"M6 3h9l4 4v14H6z\"/><path d=\"M9 12h7M9 16h7M9 8h4\"/></svg>記事</a>",
    "leagues": "<a href=\"{{root}}leagues/\"{{nav_leagues}}><svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" aria-hidden=\"true\"><path d=\"M4 20V10M10 20V4M16 20v-7M22 20H2\"/></svg>順位</a>",
    "teams": "<a href=\"{{root}}teams/\"{{nav_teams}}><svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" aria-hidden=\"true\"><path d=\"M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6z\"/></svg>チーム</a>",
    "venues": "<a href=\"{{root}}venues/\"{{nav_venues}}><svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" aria-hidden=\"true\"><path d=\"M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11z\"/><circle cx=\"12\" cy=\"10\" r=\"2.5\"/></svg>会場</a>",
    "guide": "<a href=\"{{root}}guide/\"{{nav_guide}}><svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" aria-hidden=\"true\"><circle cx=\"12\" cy=\"12\" r=\"9\"/><path d=\"M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17.5v.01\"/></svg>ガイド</a>",
    "rules": "<a href=\"{{root}}rules/\"{{nav_rules}}><svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" aria-hidden=\"true\"><path d=\"M5 4h11l3 3v13H5z\"/><path d=\"M8 10h8M8 14h8M8 18h5\"/></svg>ルール</a>"
}


def menu_keys(ctx, key):
    """メニューの項目。記事が0本のあいだは「記事」をメニューに出さない（ページ自体は残し、検索エンジンには登録しない）。
    読者の投稿が公開されたら、ヘッダーのメニューの「はじめての方へ」の前に「みんなの投稿」を加える。"""
    keys = [k for k in ctx["copy"][key] if not (k == "notes" and not ctx["articles"])]
    has_reports = any(s["type"] == "report" for s in ctx.get("submissions", []))
    if key == "nav" and has_reports and "community" not in keys:
        keys.insert(keys.index("guide") if "guide" in keys else len(keys), "community")
    if not has_reports:
        keys = [k for k in keys if k != "community"]
    # メンバー・練習会の募集が掲載期限内にあるときだけ、ヘッダーのメニューに「メンバー募集」を加える
    if key == "nav" and active_recruits(ctx) and "recruit" not in keys:
        keys.insert(keys.index("guide") if "guide" in keys else len(keys), "recruit")
    if not active_recruits(ctx):
        keys = [k for k in keys if k != "recruit"]
    return keys


def menus(ctx):
    c = ctx["copy"]
    labels = c.get("nav_labels", {})

    def relabel(html, key):
        if key in labels:
            html = re.sub(r">([^<>]+)</a>$", ">%s</a>" % labels[key], html)
        return html
    nav = "\n".join("      " + relabel(NAV_ITEMS[k], k) for k in menu_keys(ctx, "nav"))
    tab_labels = c.get("tab_labels", {})   # スマートフォンのタブだけ短い名前にしたいとき

    def relabel_tab(html, key):
        if key in tab_labels:
            return re.sub(r">([^<>]+)</a>$", ">%s</a>" % tab_labels[key], html)
        return relabel(html, key)
    tab = "\n".join("  " + relabel_tab(TAB_ITEMS[k], k) for k in menu_keys(ctx, "tabbar"))
    footer = "".join('<a href="{{root}}%s/">%s</a>' % (k, re.search(r">([^<>]+)</a>$", relabel(NAV_ITEMS[k], k)).group(1))
                     for k in menu_keys(ctx, "nav"))
    return nav, tab, footer


def portal_sports():
    """入口（portal/site.json）に載っている競技の一覧。ヘッダーの競技切り替えに使う。"""
    p = L.REPO / "portal" / "site.json"
    return L.load_json(p).get("sports", []) if p.exists() else []


def sport_switch(ctx):
    """ヘッダーの競技切り替え。総合トップに戻らずに他の競技へ移れるようにする（リンクは相対パス）。"""
    items = []
    for s in portal_sports():
        slug = s["path"].strip("/")
        cur = ' aria-current="page"' if slug == L.SPORT_SLUG else ""
        items.append('<li><a href="{{root}}../%s/"%s data-track="select_sport" data-sport="%s">%s</a></li>' % (slug, cur, e(slug), e(s["name"])))
    if not items:
        return ""
    return ('<details class="sport-switch"><summary><span class="ss-label">競技</span><span class="visually-hidden">を切り替える</span></summary>'
            '<ul><li><a href="{{root}}../">%s トップ</a></li>%s</ul></details>') % (e(ctx["site"]["brand"]), "".join(items))


def ext_link(url, label, cls=""):
    c = ' class="%s"' % cls if cls else ""
    return '<a%s href="%s" rel="noopener" target="_blank">%s</a>' % (c, e(url), e(label))


def vname(ev, ctx):
    return L.venue_name(ev, ctx["venues_by_id"])


def team_link(tid, ctx):
    t = ctx["teams_by_id"][tid]
    return '<a href="{{root}}teams/%s/">%s</a>' % (tid, e(t["name"]))


def venue_html(ev, ctx):
    detail = (" " + e(ev["venue_detail"])) if ev.get("venue_detail") else ""
    return '<a href="{{root}}venues/%s/">%s</a>%s' % (ev["venue_id"], e(ctx["venues_by_id"][ev["venue_id"]]["name"]), detail)


def matchup_html(g, ctx):
    """対戦表示。チームIDがあればチーム名をチームページへのリンクにする（括弧の補足は残す）。"""
    parts = g["matchup"].split(" vs ")
    if not g.get("teams") or len(parts) != 2:
        return e(g["matchup"])
    out = []
    for part, tid in zip(parts, g["teams"]):
        name = ctx["teams_by_id"][tid]["name"]
        out.append(team_link(tid, ctx) + e(part[len(name):]) if part.startswith(name) else e(part))
    return " vs ".join(out)


def game_line(g, ctx):
    return "<li><b>%s %s</b> %s</li>" % (e(g["division"]), e(g.get("start", "")), matchup_html(g, ctx))


def result_html(g, ctx):
    r = L.game_result(g)
    if not r:
        return ""
    w, l, ws, ls = r
    note = "（%s）" % e(g["result_note"]) if g.get("result_note") else ""
    return '%s <span class="sc">%d-%d</span> %s%s' % (team_link(w, ctx), ws, ls, team_link(l, ctx), note)


ILLUST = ROOT / "static" / "illust"


def illust(name):
    """static/illust の SVG をページに埋め込む（アニメーションを CSS で制御するため）。"""
    return (ILLUST / name).read_text(encoding="utf-8")


# アフィリエイト（ASP）のドメインと、プライバシーポリシーに記載済みであることを示す tracking_disclosed のキー。
# ASP の広告コードは、ページを開いただけで計測用の画像などを ASP に読み込ませることがある（外部送信）。
ASP_HOSTS = L.ASP_HOSTS


def check_ads_disclosed(ads, site):
    """広告枠に ASP のコード・リンクがあるのに、プライバシーポリシーに記載していなければビルドを止める。"""
    disclosed = set(site.get("tracking_disclosed", []))
    text = json.dumps(ads, ensure_ascii=False)
    for key, pat in ASP_HOSTS.items():
        if re.search(pat, text, re.I) and key not in disclosed:
            raise SystemExit("ads.json に %s の広告があります。先にプライバシーポリシー（外部送信）にこのサービスを記載して公開し、"
                             "site.json の tracking_disclosed に %s を追加してください" % (key, key))


def ad_by(it):
    """広告の下に添える広告主の表示（「提供：○○」）。広告であることは枠の「広告」「PR」とページ上部の PR 表示で示す。"""
    return ("提供：%s" % e(it["advertiser"])) if it.get("advertiser") else "広告"


def ad_slot(name, ctx):
    """広告・アフィリエイト枠。ads.json の items が空なら何も出さない（--ads-preview では枠の位置を表示）。"""
    slot = ctx["ads"].get("slots", {}).get(name)
    if slot is None:
        raise SystemExit("ads.json に枠 %s がありません" % name)
    items = slot.get("items", [])
    size = e(slot.get("size", "banner"))
    if not items:
        if not ctx["ads_preview"]:
            return ""
        return '<aside class="ad-slot ad-%s ad-empty" aria-label="広告枠"><p class="ad-label">広告</p><p class="ad-ph">広告枠 %s<br><small>%s</small></p></aside>' % (
            size, e(name), e(slot.get("note", "")))
    out = []
    for it in items:
        if it.get("html"):
            out.append('<div class="ad-item ad-raw">%s<small class="ad-kind">%s</small></div>' % (it["html"], ad_by(it)))
            continue
        img = ('<img src="{{root}}%s" alt="" loading="lazy" width="%d" height="%d">' % (
            e(it["image"]), it.get("width", 120), it.get("height", 120))) if it.get("image") else ""
        out.append('<a class="ad-item" href="%s" rel="sponsored noopener" target="_blank">%s<span class="ad-text"><b>%s</b>%s%s</span></a>' % (
            e(it["url"]), img, e(it["title"]), ("<span>%s</span>" % e(it["text"])) if it.get("text") else "",
            "<small>%s</small>" % ad_by(it)))
    return '<aside class="ad-slot ad-%s" aria-label="広告"><p class="ad-label">広告</p>%s</aside>' % (size, "".join(out))


def ad_inline(name, ctx):
    """本文の関連する箇所に置くテキスト広告（ガイドの {{ad:枠名}}）。ads.json の枠の items の html を「PR」付きの囲みで出す。"""
    slot = ctx["ads"].get("slots", {}).get(name)
    if slot is None:
        raise SystemExit("ads.json に枠 %s がありません" % name)
    items = slot.get("items", [])
    if not items:
        return ""
    lead = ('<p class="ad-inline-lead">%s</p>' % e(slot["lead"])) if slot.get("lead") else ""
    rows = "".join('<li>%s<small class="ad-kind">%s</small></li>' % (it["html"], ad_by(it)) for it in items)
    return '<aside class="ad-inline" aria-label="広告"><span class="ad-pr">PR</span>%s<ul>%s</ul></aside>' % (lead, rows)


PR_NOTICE = '<p class="pr-notice" role="note"><span class="ad-pr">PR</span>このページには広告（アフィリエイト広告を含む）が表示されます。広告は「PR」「広告」と表示した枠の中にあります。</p>'


def first_start(ev):
    starts = sorted(g["start"].zfill(5) for g in ev.get("games", []) if g.get("start"))
    return starts[0] if starts else None


def next_match(ctx):
    """日本時間で今日以降、開催予定の最初の大会。"""
    for ev in ctx["events"]:
        if ev["status"] == "scheduled" and L.event_when(ev, ctx["today"]) != "finished":
            return ev
    return None


def ics_text(ev, ctx):
    """大会1件のカレンダー登録用 .ics。開始時刻が公式にない場合は終日予定。終了時刻は公式にないので入れない。"""
    import datetime as dt
    st = first_start(ev)
    if st:
        h, m = map(int, st.split(":"))
        d = L.parse_date(ev["date"])
        utc = dt.datetime(d.year, d.month, d.day, h, m, tzinfo=L.JST).astimezone(dt.timezone.utc)
        dtstart = "DTSTART:%s" % utc.strftime("%Y%m%dT%H%M%SZ")
    else:
        dtstart = "DTSTART;VALUE=DATE:%s" % ev["date"].replace("-", "")
        if ev.get("date_end"):
            end = L.parse_date(ev["date_end"]) + dt.timedelta(days=1)   # 終日予定の DTEND は翌日
            dtstart += "\r\nDTEND;VALUE=DATE:%s" % end.strftime("%Y%m%d")
    desc = "\\n".join(["%s %s %s" % (g["division"], g.get("start", ""), g["matchup"]) for g in ev.get("games", [])]
                       + ["公式案内: %s" % ev["sources"][0]["url"], "最新情報は公式案内を確認してください（%s）" % ctx["site"]["title"]])
    esc = lambda x: x.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;")
    # UID は登録済みカレンダーとの重複を防ぐため、ブランド変更後も @laxfield のまま変えない
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//%s//JA" % ctx["site"]["title"], "CALSCALE:GREGORIAN", "BEGIN:VEVENT",
             "UID:%s@laxfield" % ev["id"], "DTSTAMP:%sT000000Z" % ctx["today"].strftime("%Y%m%d"), dtstart,
             "SUMMARY:%s" % esc(event_title(ev, ctx["series"])), "LOCATION:%s" % esc(vname(ev, ctx)),
             "DESCRIPTION:%s" % esc(desc).replace("\\\\n", "\\n"), "URL:%s" % ev["sources"][0]["url"]]
    if ev["status"] == "cancelled":
        lines.append("STATUS:CANCELLED")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


def team_ics(team, games, ctx):
    """チームの試合をまとめた .ics（掲載している大会のうち、そのチームが出る試合）。中身は大会1件の .ics と同じ作り方。"""
    import datetime as dt
    events = []
    for ev, g, opp in games:
        one = ics_text(ev, ctx)
        body = one.split("BEGIN:VEVENT\r\n", 1)[1].split("END:VEVENT", 1)[0]
        body = body.replace("UID:%s@laxfield" % ev["id"], "UID:%s-%s@coresports" % (ev["id"], team["id"]))
        if g.get("start"):   # その試合の開始時刻（大会の最初の試合ではなく）
            h, m = map(int, g["start"].split(":"))
            d = L.parse_date(ev["date"])
            utc = dt.datetime(d.year, d.month, d.day, h, m, tzinfo=L.JST).astimezone(dt.timezone.utc)
            body = re.sub(r"DTSTART[^\r]*", "DTSTART:%s" % utc.strftime("%Y%m%dT%H%M%SZ"), body, count=1)
        body = re.sub(r"SUMMARY:[^\r]*", lambda m_: m_.group(0) + " " + ("%s vs %s" % (g["division"], ctx["teams_by_id"][opp]["name"] if opp in ctx["teams_by_id"] else "")).replace(",", "\\,").replace(";", "\\;"), body, count=1)
        events.append("BEGIN:VEVENT\r\n" + body + "END:VEVENT")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//%s//JA" % ctx["site"]["title"], "CALSCALE:GREGORIAN",
             "X-WR-CALNAME:%s の試合（%s）" % (team["name"], ctx["site"]["title"])] + events + ["END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


def monogram(name):
    """チームの頭文字アイコン（ロゴは使わない）。色は名前から決める。"""
    import hashlib
    hue = int(hashlib.md5(name.encode()).hexdigest()[:4], 16) % 360
    ch = name.strip()[0]
    return '<span class="monogram" style="--hue:%d" aria-hidden="true">%s</span>' % (hue, e(ch))


def end_attr(ev):
    """複数日の大会は終了日も属性に持たせる（site.js が閲覧時に「本日開催／終了」を判定する）。"""
    return (' data-date-end="%s"' % ev["date_end"]) if ev.get("date_end") else ""


def range_suffix(ev):
    """日程カードの日付に付ける終了日（例 1.23 → 1.23–24、月をまたぐと 1.31–2.01）。"""
    if not ev.get("date_end") or ev["date_end"] == ev["date"]:
        return ""
    a, b = L.parse_date(ev["date"]), L.parse_date(ev["date_end"])
    return '<span class="fx-range">%s</span>' % (("–%02d" % b.day) if a.month == b.month else ("–%d.%02d" % (b.month, b.day)))


def times_text(ev):
    return " ／ ".join("%s %s" % (g["division"], g["start"]) for g in ev.get("games", []) if g.get("start"))


def status_badges(ev, when):
    out = []
    if ev["status"] == "postponed":
        out.append('<span class="badge badge-postponed">延期</span>')
    elif ev["status"] == "cancelled":
        out.append('<span class="badge badge-cancelled">中止</span>')
    elif ev["status"] == "unverified":
        out.append('<span class="badge badge-unverified">日程未確認</span>')
    label = {"today": "本日開催", "finished": "終了", "upcoming": ""}[when]
    out.append('<span class="badge badge-when" data-when-badge>%s</span>' % label)
    return "".join(out)


def status_line(ev):
    if ev["status"] == "postponed":
        msg = "この大会は延期されました。"
        if ev.get("original_date"):
            msg += "当初の予定は%sです。" % L.fmt_date(ev["original_date"])
        if ev.get("status_note"):
            msg += ev["status_note"]
        return '<p class="status-note postponed">%s</p>' % e(msg)
    if ev["status"] == "cancelled":
        msg = "この大会は中止になりました。" + ev.get("status_note", "")
        return '<p class="status-note cancelled">%s</p>' % e(msg)
    if ev["status"] == "unverified":
        msg = "この大会の日程・会場は、公式の最新の案内で確認できていません。" + ev.get("status_note", "") + "参加を決める前に、必ず公式の案内を確認してください。"
        return '<p class="status-note unverified">%s</p>' % e(msg)
    return ""


def fixture(ev, ctx, heading="h3"):
    d = L.parse_date(ev["date"])
    when = L.event_when(ev, ctx["today"])
    series = ctx["series"]
    times = times_text(ev)
    official = ev["sources"][0]["url"]
    return """<article class="fixture status-{status} when-{when}" id="ev-{id}" data-category="{cat}" data-region="{region}" data-date="{date}"{end_attr} data-status="{status}"{beg_attr}>
  <time class="fx-date" datetime="{date}"><span class="md">{m}.{dd}{range}</span><small>{y} / {wd}</small></time>
  <div class="fx-main">
    <div class="meta">{cat} <span aria-hidden="true">·</span> {region} {badges}{beg}</div>
    <{h}><a href="{{{{root}}}}events/{id}/">{title}</a></{h}>
    <p class="venue" data-w="LISTVENUEWORD">{venue}</p>
    {times}{status_line}
  </div>
  {source}
</article>""".format(
        status=ev["status"], when=when, id=ev["id"], cat=e(ev["category"]), region=e(ev["region"]),
        date=ev["date"], end_attr=end_attr(ev), range=range_suffix(ev), m=d.month, dd="%02d" % d.day, y=d.year, wd=L.WEEKDAYS[d.weekday()],
        badges=status_badges(ev, when), h=heading, title=e(event_title(ev, series)), venue=venue_html(ev, ctx),
        times=('<p class="times">%s</p>' % e(times)) if times else "",
        status_line=status_line(ev),
        source=ext_link(official, "公式案内", "source").replace("<a ", '<a data-track="click_official_link" data-event="%s" ' % ev["id"], 1),
        beg_attr=' data-beginner="1"' if is_beginner(ev, ctx) else "",
        beg=('<span class="badge badge-beginner">初心者歓迎</span>' if is_beginner(ev, ctx) else "") + (
            '<span class="badge badge-provided">%s</span>' % e(L.PROVIDER_LABELS[ev["provided_by"]]) if ev.get("provided_by") else ""),
    )


# ---------- 提供情報・読者の投稿 ----------

def provider_chip(provider):
    """情報の出どころのラベル（チーム提供・施設提供・主催者提供・読者の投稿）。"""
    return '<span class="chip chip-provided chip-%s">%s</span>' % (provider, e(L.PROVIDER_LABELS[provider]))


def paras(text):
    """投稿の本文を段落に（HTML はすべてエスケープ。リンクにはしない）。"""
    return "".join("<p>%s</p>" % e(p).replace("\n", "<br>") for p in re.split(r"\n\s*\n", text.strip()) if p.strip())


def active_recruits(ctx, **rel):
    """掲載期限内のメンバー・練習会の募集。"""
    return [x for x in subs_of(ctx, "recruit", **rel) if L.recruit_active(x, ctx["today"])] if ctx.get("submissions") else []


def site_path(ctx, rel=""):
    """サイト内のページの、ドメインからのパス（例 /lacrosse/teams/x/）。お気に入りの保存に使う（競技をまたいで同じ一覧に入れる）。"""
    from urllib.parse import urlparse
    return urlparse(ctx["site"]["base_url"]).path.rstrip("/") + "/" + rel


def fav_button(ctx, kind, oid, title, rel, date=""):
    """お気に入りのボタン。保存は閲覧者の端末（ブラウザの localStorage）だけで、どこにも送らない（site.js）。"""
    return ('<button type="button" class="fav-btn" aria-pressed="false" data-fav="%s:%s:%s" data-fav-kind="%s" data-fav-title="%s" data-fav-url="%s" '
            'data-fav-sport="%s"%s><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"/></svg>'
            '<span class="fav-on">お気に入りに登録済み</span><span class="fav-off">お気に入りに追加</span></button>') % (
        L.SPORT_SLUG, kind, e(oid), kind, e(title), e(site_path(ctx, rel)), e(ctx["site"]["sport_name"]),
        (' data-fav-date="%s"' % e(date)) if date else "")


def subs_of(ctx, type_, **rel):
    out = [s for s in ctx["submissions"] if s["type"] == type_ and all(s.get(k) == v for k, v in rel.items())]
    return sorted(out, key=lambda s: (s["published_at"], s["submission_id"]), reverse=True)


def yesno(v, yes="あり", no="なし"):
    return yes if v is True else no if v is False else e(str(v))


FACILITY_FLAGS = (("lessons", "初心者向けレッスン"), ("trial", "体験会・体験レッスン"), ("rental", "レンタル用具"), ("open_practice", "一般開放・自主練習"))
# 施設の区分（facility.kinds）。公共体育施設の教室を専用施設と混同しない
FACILITY_KINDS = {"dedicated": "専用・常設設備のある施設", "school": "定期教室", "municipal_class": "公共体育施設で開かれる教室",
                  "temporary_event": "体験会などの一時開催"}


def facility_rows(v):
    """施設の公式サイトで確認した情報（venues[].facility）を、会場ページの表の行に。"""
    f = v.get("facility") or {}
    if not f:
        return []
    rows = [("区分", e(" ・ ".join(FACILITY_KINDS[k] for k in f["kinds"])))] if f.get("kinds") else []
    if "municipal_class" in (f.get("kinds") or []) and "dedicated" not in f["kinds"]:
        rows.append(("ご注意", "公共の体育施設です。パルクール専用の施設ではなく、教室が開かれている会場として掲載しています。"))
    if f.get("address"):
        rows.append(("住所", e(f["address"])))
    rows += [("屋内・屋外", e(f["setting"]))] if f.get("setting") else []
    rows += [(label, "あり") for key, label in FACILITY_FLAGS if f.get(key)]
    if f.get("note"):
        rows.append(("備考", e(f["note"])))
    if f.get("booking_url"):
        rows.append(("予約", ext_link(f["booking_url"], "施設の予約ページ")))
    rows.append(("確認", "公式ページで確認（%s ・ %s）。料金・空き状況・対象は公式の案内を確認してください。" % (
        e(f["checked_at"]), " ".join(ext_link(x["url"], x["label"]) for x in f.get("sources", [])))))
    return rows


def facility_tags(v):
    """施設一覧のカードに出す短いラベル。"""
    f = v.get("facility") or {}
    tags = [{"dedicated": "専用施設", "school": "教室", "municipal_class": "公共施設の教室", "temporary_event": "一時開催"}[k] for k in f.get("kinds", [])]
    tags += [f["setting"]] if f.get("setting") else []
    tags += [label for key, label in (("lessons", "レッスン"), ("trial", "体験"), ("rental", "レンタル"), ("open_practice", "一般開放")) if f.get(key)]
    return tags


def profile_block(s, title):
    """チーム・施設から提供いただいた紹介。"""
    f = s.get("fields", {})
    rows = []
    for key, label in (("base_area", "活動拠点"), ("activities", "活動内容"), ("indoor", "屋内・屋外"), ("rental", "レンタル用具")):
        if f.get(key):
            rows.append((label, e(f[key])))
    for key, label in (("lessons", "初心者向けレッスン"), ("trial", "体験会")):
        if key in f:
            rows.append((label, yesno(f[key])))
    if "recruiting" in f:
        rows.append(("メンバー募集", yesno(f["recruiting"], "募集中", "募集していません") + (
            "（%s）" % ext_link(f["recruiting_url"], "募集の案内") if f.get("recruiting_url") else "")))
    links = [ext_link(f["website"], "公式サイト")] if f.get("website") else []
    links += [ext_link(u, re.sub(r"^https?://(www\.)?", "", u).split("/")[0]) for u in f.get("sns", [])]
    if f.get("booking_url"):
        links.append(ext_link(f["booking_url"], "予約ページ"))
    if links:
        rows.append(("リンク", " ・ ".join(links)))
    return """<section class="provided" id="provided">
  <h2 class="group-h">%s %s</h2>
  <div class="prose">%s</div>
  %s
  <p class="fine">%s。掲載日 %s%s。内容は提供元の責任で提供されたもので、編集部が確認できた範囲で掲載しています。</p>
</section>""" % (e(title), provider_chip(L.SUBMISSION_TYPES[s["type"]]["provider"]), paras(s["body"]),
                 ('<dl class="detail narrow">%s</dl>' % "".join("<div><dt>%s</dt><dd>%s</dd></div>" % (e(k), v) for k, v in rows)) if rows else "",
                 e(L.PROVIDER_LABELS[L.SUBMISSION_TYPES[s["type"]]["provider"]]), e(s["published_at"]),
                 ("・更新日 %s" % e(s["updated_at"])) if s.get("updated_at") and s["updated_at"] != s["published_at"] else "")


def report_target(s, ctx):
    """レポートのあて先の名前（大会名か施設名）。"""
    ev = ctx["events_by_id"].get(s.get("related_event_id"))
    if ev:
        return event_title(ev, ctx["series"])
    v = ctx["venues_by_id"].get(s.get("related_venue_id"))
    return v["name"] if v else ""


def report_card(s, ctx):
    ev = ctx["events_by_id"].get(s.get("related_event_id"))
    return """<article class="report-card">
  <p class="pc-meta">%s<span class="chip">%s</span><time datetime="%s">%s</time></p>
  <h3><a href="{{root}}community/%s/">%s</a></h3>
  <p class="rc-by">%s%s</p>
  <p>%s</p>
</article>""" % (provider_chip("reader"), e(s.get("fields", {}).get("kind", "")), s["published_at"], e(L.fmt_date(s["published_at"], with_year=False)),
                 s["submission_id"], e(s["title"]), e(s["author_display_name"]),
                 (" ・ %s" % e(report_target(s, ctx))) if report_target(s, ctx) else "", e(s["body"][:90] + ("…" if len(s["body"]) > 90 else "")))


def reports_section(reports, ctx, heading="観戦・参加レポート"):
    if not reports:
        return ""
    return '<section class="related" id="reports"><h2>%s</h2><div class="report-grid">%s</div><p class="fine">読者の投稿は投稿者の体験と意見で、{{site_title}} 編集部の見解ではありません。<a href="{{org_url}}submit/#report" data-track="click_submit_content">レポートを投稿する</a></p></section>' % (
        e(heading), "".join(report_card(s, ctx) for s in reports))


def cheer_section(msgs, ctx, target, path):
    """応援メッセージ（読者の投稿 type: cheer）。編集部が承認したものだけを表示する。
    送信はページの入力欄から専用の Google フォームへ（portal/site.json の cheer_form。送信ボタンを押したときだけ）。未設定なら情報掲載ページへ案内する。"""
    items = "".join('<li class="cheer-msg"><p>%s</p><small>%s ・ <time datetime="%s">%s</time></small></li>' % (
        ue(m["body"]), ue(m["author_display_name"]), m["published_at"], e(L.fmt_date(m["published_at"], with_year=False))) for m in msgs[:12])
    lst = ('<ul class="cheer-list">%s</ul>' % items) if items else '<p class="empty">まだ応援メッセージはありません。最初のメッセージを送ってみませんか。</p>'
    cf = ctx.get("cheer_form")
    if cf:
        lead = '<p class="cf-lead">%sへの応援メッセージを募集しています（%d字まで）。表示名はニックネームで構いません。</p>' % (e(target), L.CHEER_MAX)
        box = lead + inline_form(cf, CHEER_FORM_KEYS, "cheer", abs_url(ctx, path), L.CHEER_MAX, "応援メッセージを入力する", "応援メッセージを送る", name_required=True)
    else:
        box = """<div class="cheer-cta"><p>%sへの応援メッセージを募集しています（%d字まで。表示名はニックネームで構いません）。編集部が内容を確認してから掲載します。</p>
  <a class="btn" href="{{org_url}}submit/#cheer" data-track="click_submit_content">応援メッセージを送る</a></div>""" % (e(target), L.CHEER_MAX)
    return """<section class="related cheer" id="cheer">
  <h2>応援メッセージ %s</h2>
  %s
  %s
  <p class="fine">応援メッセージは読者の投稿で、{{site_title}} 編集部の見解ではありません。選手個人の名前や、誹謗中傷にあたる内容は掲載しません。編集部が内容を確認してから掲載するため、すぐには表示されません。%s</p>
</section>""" % (provider_chip("reader"), lst, box, "送信ボタンを押すと、入力した内容が Google フォーム（Google LLC）に送られます。" if cf else "")


COMMENT_FORM_KEYS = ("article", "body", "name", "consent")
CHEER_FORM_KEYS = ("page", "body", "name", "consent")
FORM_ACTION_RE = re.compile(r"^https://docs\.google\.com/forms/d/e/[A-Za-z0-9_-]+/formResponse$")


SHARE_TAGS = ("coresports", "コアスポ")   # 共有の文章に付けるハッシュタグ（X・Threads・Bluesky。Facebook・LINE・はてブは URL だけ）


def share_bar(url, title):
    """主要な SNS で共有するリンク。リンクを押したときだけ各サービスを開く（ページを開いただけでは外部に送らない）。"""
    from urllib.parse import quote
    tags = " ".join("#" + t for t in SHARE_TAGS)
    text = "%s %s" % (title, tags)
    links = [
        ("x", "X", "https://x.com/intent/post?text=%s&url=%s&hashtags=%s" % (quote(title), quote(url, safe=""), quote(",".join(SHARE_TAGS)))),
        ("facebook", "Facebook", "https://www.facebook.com/sharer/sharer.php?u=%s" % quote(url, safe="")),
        ("line", "LINE", "https://social-plugins.line.me/lineit/share?url=%s" % quote(url, safe="")),
        ("threads", "Threads", "https://www.threads.net/intent/post?text=%s" % quote("%s %s" % (text, url))),
        ("bluesky", "Bluesky", "https://bsky.app/intent/compose?text=%s" % quote("%s %s" % (text, url))),
        ("hatena", "はてブ", "https://b.hatena.ne.jp/entry/%s" % re.sub(r"^https://", "s/", url)),
    ]
    items = "".join('<a class="share-btn share-%s" href="%s" target="_blank" rel="noopener noreferrer nofollow" data-track="share_content" data-link-type="%s">%s</a>' % (
        k, e(href), k, label) for k, label, href in links)
    return ('<div class="share-bar" aria-label="このページを共有"><span class="share-label">共有</span>%s'
            '<button type="button" class="share-btn share-copy" data-share-copy="%s" data-track="share_content" data-link-type="copy">URLをコピー</button></div>') % (items, e(url))


def form_config(key, keys):
    """ページから直接送る Google フォームの設定（portal/site.json の comment_form・cheer_form）。未設定なら None。"""
    p = Path(os.environ.get("CORESPORTS_PORTAL_SITE") or L.REPO / "portal" / "site.json")   # テストでは差し替える
    cf = (L.load_json(p).get(key) or {}) if p.exists() else {}
    if not cf.get("action"):
        return None
    ent = cf.get("entries") or {}
    if not FORM_ACTION_RE.match(cf["action"]) or any(not re.fullmatch(r"entry\.\d+", ent.get(k, "")) for k in keys) or not cf.get("consent_value"):
        raise SystemExit("portal/site.json の %s は action（https://docs.google.com/forms/d/e/…/formResponse）・"
                         "entries（%s がそれぞれ entry.数字）・consent_value（同意の選択肢の文言）が必要です。"
                         "python3 scripts/comment_form_entries.py <フォームのURL> で調べられます" % (key, "・".join(keys)))
    return cf


def comment_form_config():
    return form_config("comment_form", COMMENT_FORM_KEYS)


def cheer_form_config():
    return form_config("cheer_form", CHEER_FORM_KEYS)


def inline_form(cf, keys, kind, target_url, maxlen, placeholder, button, name_required=False):
    """入力欄と送信ボタン。送信は site.js が送信ボタンを押したときだけ Google フォームに送る（フォームを埋め込まない）。
    entries は送る値の役割（target＝ページのURL・body・name・consent）→ フォームの質問の ID。"""
    ent = {"target": cf["entries"][keys[0]], "body": cf["entries"]["body"], "name": cf["entries"]["name"], "consent": cf["entries"]["consent"]}
    pre = "cf-%s" % kind
    name_ph = "表示名（ニックネーム可）" if name_required else "表示名（任意）"
    return """<form class="comment-form" data-comment-form data-kind="%s" data-action="%s" data-entries="%s" data-consent="%s" data-target-url="%s"%s novalidate>
    <label class="visually-hidden" for="%s-body">%s</label>
    <textarea id="%s-body" name="body" maxlength="%d" rows="4" required placeholder="%s（%d字まで）"></textarea>
    <p class="cf-note">※<a href="{{org_url}}submit/#rules">投稿のガイドライン</a>をお読みのうえ、誹謗中傷や名誉毀損、他の人に不快感を与える投稿をしないようご注意ください。個人の連絡先は書かないでください。</p>
    <label class="cf-consent"><input type="checkbox" name="consent" required> <span><a href="{{org_url}}privacy/">プライバシーポリシー</a>に同意し、編集部の確認後に掲載されることを了承します</span></label>
    <div class="cf-row">
      <span class="cf-count" aria-live="polite"><span data-cf-count>0</span> / %d</span>
      <label class="visually-hidden" for="%s-name">%s</label>
      <input id="%s-name" name="name" maxlength="30" autocomplete="nickname" placeholder="%s"%s>
      <div class="cf-hp" aria-hidden="true"><label>空欄のままにしてください<input name="website" tabindex="-1" autocomplete="off"></label></div>
      <button type="submit" class="btn">%s</button>
    </div>
    <p class="cf-status" role="status" aria-live="polite" data-cf-status></p>
  </form>""" % (kind, e(cf["action"]), e(json.dumps(ent)), e(cf["consent_value"]), e(target_url),
               " data-name-required" if name_required else "", pre, e(placeholder), pre, maxlen, e(placeholder), maxlen, maxlen,
               pre, name_ph, pre, name_ph, " required" if name_required else "", e(button))


def comment_section(ctx, a):
    """記事へのコメント（読者の投稿 type: comment）。承認したものだけを表示する。送信は専用の Google フォームへ（送信ボタンを押したときだけ）。"""
    cf = ctx.get("comment_form")
    msgs = subs_of(ctx, "comment", related_article_slug=a["slug"])
    if a.get("status") != "published" or not (cf or msgs):
        return ""
    items = "".join('<li class="comment"><p>%s</p><small>%s ・ <time datetime="%s">%s</time></small></li>' % (
        ue(m["body"]), ue(m.get("author_display_name") or L.COMMENT_ANON), m["published_at"], e(L.fmt_date(m["published_at"]))) for m in reversed(msgs))
    lst = ('<ol class="comment-list">%s</ol>' % items) if items else ""
    form = inline_form(cf, COMMENT_FORM_KEYS, "comment", abs_url(ctx, "notes/%s/" % a["slug"]), L.COMMENT_MAX,
                       "コメントを入力する", "コメントを送る") if cf else ""
    return """<section class="related comments" id="comments">
  <h2>この記事へのコメント %s</h2>
  %s
  %s
  <p class="fine">コメントは読者の投稿で、{{site_title}} 編集部の見解ではありません。編集部が内容を確認してから掲載するため、すぐには表示されません。%s掲載後の削除のご依頼は<a href="{{org_url}}contact/">お問い合わせフォーム</a>から。</p>
</section>""" % (provider_chip("reader"), lst, form,
                 "送信ボタンを押すと、入力した内容が Google フォーム（Google LLC）に送られます。" if cf else "")


def build_community(ctx):
    """みんなの投稿（読者の観戦・参加レポート）。公開中の投稿がなければページを作らない。"""
    reports = subs_of(ctx, "report")
    if not reports:
        return
    content = """<section class="wrap section page-head">
  <p class="eyebrow">( COMMUNITY )</p>
  <h1>みんなの投稿</h1>
  <p class="lead">大会を観に行った人、出てみた人、施設で体験した人のレポートです。編集部が確認して掲載しています。</p>
</section>
<section class="wrap section">
  <div class="report-grid">%s</div>
  <p class="fine">読者の投稿は投稿者の体験と意見で、{{site_title}} 編集部の見解ではありません。掲載の基準は<a href="{{org_url}}editorial/#submissions">編集方針</a>をご覧ください。</p>
  <p class="actions"><a class="btn" href="{{org_url}}submit/#report" data-track="click_submit_content">レポートを投稿する</a></p>
</section>""" % "".join(report_card(s, ctx) for s in reports)
    page("community/index.html", "みんなの投稿｜%s" % ctx["site"]["title"], content, ctx, kind="community", nav="community",
         description="%sの観戦・参加レポート（読者の投稿）。" % ctx["site"]["sport_name"], ld=[breadcrumb_ld(ctx, [("みんなの投稿", "community/")])])
    for s in reports:
        ev = ctx["events_by_id"].get(s.get("related_event_id"))
        ven = ctx["venues_by_id"].get(s.get("related_venue_id")) if not ev else None
        if ev:
            rel = [x for x in reports if x is not s and x.get("related_event_id") == s.get("related_event_id")][:3]
        else:
            rel = [x for x in reports if x is not s and x.get("related_venue_id") and x.get("related_venue_id") == s.get("related_venue_id")][:3]
        content = """<article class="wrap section article">
  <header class="article-head">
    <p class="crumbs"><a href="{{root}}community/">みんなの投稿</a> / %s</p>
    <p class="pc-meta">%s<span class="chip">%s</span></p>
    <h1>%s</h1>
    <p class="byline">%s ・ <time datetime="%s">%s</time> 掲載</p>
  </header>
  <div class="narrow article-body">
    <div class="prose">%s</div>
    %s
    <aside class="ai-disclosure"><b>読者の投稿です</b><p>投稿者の体験と意見で、{{site_title}} 編集部の見解ではありません。編集部が<a href="{{org_url}}editorial/#submissions">掲載の基準</a>に沿って確認し、掲載しています。内容の修正・削除のご依頼は<a href="{{org_url}}contact/">お問い合わせ</a>から。</p></aside>
    <div class="actions"><a class="btn" href="{{org_url}}submit/#report" data-track="click_submit_content">レポートを投稿する</a></div>
    SHAREBAR
    %s
  </div>
</article>""" % (e(s.get("fields", {}).get("kind", "")), provider_chip("reader"), e(s.get("fields", {}).get("kind", "")), e(s["title"]),
                 e(s["author_display_name"]), s["published_at"], e(L.fmt_date(s["published_at"])), paras(s["body"]),
                 ('<section class="related"><h2>この投稿の大会</h2><ul class="mini-fixtures">%s</ul></section>' % mini_fixture(ev, ctx)) if ev else
                 ('<section class="related"><h2>この投稿の施設</h2><p><a class="pill-link" href="{{root}}venues/%s/">%s</a> <small>%s</small></p></section>' % (ven["id"], e(ven["name"]), e(ven.get("area") or ven["region"]))) if ven else "",
                 reports_section(rel, ctx, "同じ大会のレポート" if ev else "同じ施設のレポート"))
        art = {"@context": "https://schema.org", "@type": "Article", "headline": s["title"], "datePublished": s["published_at"],
               "author": {"@type": "Person", "name": s["author_display_name"]}, "mainEntityOfPage": abs_url(ctx, "community/%s/" % s["submission_id"])}
        page("community/%s/index.html" % s["submission_id"], "%s｜みんなの投稿｜%s" % (s["title"], ctx["site"]["title"]), content, ctx,
             description="%s（読者の%sレポート）" % (s["body"][:80], s.get("fields", {}).get("kind", "")), kind="report", nav="community", og_type="article",
             image=og_image(ctx, "static/og/report-%s.jpg" % s["submission_id"], "読者の%sレポート" % s.get("fields", {}).get("kind", ""), s["title"],
                            ("%s ・ %s" % (event_title(ev, ctx["series"]), L.fmt_event_date(ev))) if ev else (ven["name"] if ven else L.fmt_date(s["published_at"]))),
             ld=[art, breadcrumb_ld(ctx, [("みんなの投稿", "community/"), (s["title"], "community/%s/" % s["submission_id"])])])


def home_community(ctx):
    reports = subs_of(ctx, "report")[:3]
    if not reports:
        return ""
    return """<section class="wrap section reveal" id="community">
  %s
  <div class="report-grid">%s</div>
</section>""" % (section_heading("( COMMUNITY )", "みんなの投稿<span>観戦・参加レポート</span>", "community/", "すべての投稿"), "".join(report_card(s, ctx) for s in reports))


def apply_event_listings(data, subs):
    """承認された「大会・イベント掲載」を大会データに加える（主催者提供のラベル付き。events.json は書き換えない）。"""
    venues = {v["id"] for v in data.get("venues", [])}
    for s in subs:
        if s["type"] != "event_listing":
            continue
        f = s["fields"]
        sid = s["submission_id"]
        vid = s.get("related_venue_id")
        if not vid or vid not in venues:
            vid = "v-" + sid
            data.setdefault("venues", []).append({"id": vid, "name": f["venue_name"], "region": f["region"], "provided_by": "organizer"})
            venues.add(vid)
        data["series"][sid] = {"name": s["title"], "official_name": s["title"], "official_url": f["official_url"], "category": f["category"]}
        ev = {"id": sid, "series": sid, "category": f["category"], "round": f.get("event_kind", "大会"), "date": f["date"], "region": f["region"],
              "venue_id": vid, "status": "scheduled", "sources": [{"label": "主催者の公式案内", "url": f["official_url"]}],
              "checked_at": s["reviewed_at"], "summary": "%sが主催する%s。主催者から提供いただいた情報です。" % (f["organizer"], f.get("event_kind", "大会")),
              "provided_by": "organizer", "submission": s}
        if f.get("date_end"):
            ev["date_end"] = f["date_end"]
        if f.get("beginner_ok") is True:
            ev["beginner"] = True
        if f.get("entry_url"):
            ev["entry_url"] = f["entry_url"]
        data["events"].append(ev)


# ---------- 記事（簡易Markdown） ----------

def inline(text, ctx):
    def short(m):
        kind, eid = m.group(1), m.group(2)
        ev = ctx["events_by_id"].get(eid)
        if ev is None:
            raise SystemExit("記事内の大会IDが見つかりません: %s" % eid)
        if kind == "date":
            return '<a href="{{root}}events/%s/">%s</a>' % (eid, e(L.fmt_event_date(ev, with_year=False)))
        if kind == "venue":
            return '<a href="{{root}}venues/%s/">%s</a>' % (ev["venue_id"], e(vname(ev, ctx)))
        return m.group(0)

    def ref(m):
        kind, rid = m.group(1), m.group(2)
        if kind == "team":
            if rid not in ctx["teams_by_id"]:
                raise SystemExit("記事内のチームIDが見つかりません: %s" % rid)
            return team_link(rid, ctx)
        if kind == "league":
            lg = ctx["leagues_by_id"].get(rid)
            if lg is None:
                raise SystemExit("記事内のリーグIDが見つかりません: %s" % rid)
            return '<a href="{{root}}leagues/%s/">%s</a>' % (rid, e(lg["name"]))
        return m.group(0)

    # チーム・リーグのリンクはエスケープ後に戻すため、いったん番号に置き換える
    refs = []

    def stash(m):
        refs.append(ref(m))
        return "\x00%d\x00" % (len(refs) - 1)

    text = L.REF_RE.sub(stash, text)
    parts = []
    pos = 0
    for m in L.SHORTCODE_RE.finditer(text):
        parts.append(e(text[pos:m.start()]))
        parts.append(short(m))
        pos = m.end()
    parts.append(e(text[pos:]))
    s = "".join(parts)
    s = re.sub("\x00(\\d+)\x00", lambda m: refs[int(m.group(1))], s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
               lambda m: '<a href="%s" rel="noopener" target="_blank">%s</a>' % (m.group(2), m.group(1)), s)
    return s


def render_markdown(body, ctx):
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    out, para, items = [], [], []

    def flush():
        if para:
            out.append("<p>%s</p>" % inline(" ".join(para), ctx))
            para.clear()
        if items:
            out.append("<ul>%s</ul>" % "".join("<li>%s</li>" % inline(i, ctx) for i in items))
            items.clear()

    for raw in body.splitlines():
        line = raw.strip()
        m = re.fullmatch(r"\{\{event:([a-z0-9-]+)\}\}", line)
        blk = re.fullmatch(r"\{\{(results|standings):([a-z0-9-]+)\}\}", line)
        if blk:
            flush()
            out.append(results_block(blk.group(2), ctx) if blk.group(1) == "results" else league_block(blk.group(2), ctx))
            continue
        if not line:
            flush()
        elif m:
            flush()
            ev = ctx["events_by_id"].get(m.group(1))
            if ev is None:
                raise SystemExit("記事内の大会IDが見つかりません: %s" % m.group(1))
            out.append(event_panel(ev, ctx))
        elif line.startswith("### "):
            flush(); out.append("<h3>%s</h3>" % inline(line[4:], ctx))
        elif line.startswith("## "):
            flush(); out.append("<h2>%s</h2>" % inline(line[3:], ctx))
        elif line.startswith("- "):
            if para:
                flush()
            items.append(line[2:])
        else:
            if items:
                flush()
            para.append(line)
    flush()
    return "\n".join(out)


def event_panel(ev, ctx):
    """記事内に差し込む大会カード。日程・会場・時刻・チケット・配信は大会データから描画する。"""
    when = L.event_when(ev, ctx["today"])
    rows = [
        ("開催日", e(L.fmt_event_date(ev))),
        ("会場", venue_html(ev, ctx) + ("（%s）" % e(ev["venue_note"]) if ev.get("venue_note") else "")),
    ]
    games = "".join(game_line(g, ctx) for g in ev.get("games", []))
    links = []
    if ev.get("tickets"):
        links.append(ext_link(ev["tickets"]["url"], "チケット（公式案内）", "btn"))
    for s in ev.get("streaming", []):
        links.append(ext_link(s["url"], "配信：" + s["label"], "btn btn-ghost"))
    links.append(ext_link(ev["sources"][0]["url"], "公式の大会情報", "btn btn-ghost"))
    return """<aside class="event-panel status-{status} when-{when}" data-date="{date}"{end_attr}>
  <div class="meta">{cat} · {region} {badges}</div>
  <h3><a href="{{{{root}}}}events/{id}/">{title}</a></h3>
  {status_line}
  <dl>{rows}</dl>
  {games}
  <div class="actions">{links}</div>
  <p class="fine">大会データ 確認日 {checked}</p>
</aside>""".format(
        status=ev["status"], when=when, date=ev["date"], end_attr=end_attr(ev), cat=e(ev["category"]), region=e(ev["region"]),
        badges=status_badges(ev, when), id=ev["id"], title=e(event_title(ev, ctx["series"])),
        status_line=status_line(ev),
        rows="".join("<div><dt>%s</dt><dd>%s</dd></div>" % (e(k), v) for k, v in rows),
        games=('<ul class="games">%s</ul>' % games) if games else "",
        links="".join(links), checked=e(ev["checked_at"]),
    )


def results_block(eid, ctx):
    """記事内に差し込む大会の結果（大会データのスコアから表示）。"""
    ev = ctx["events_by_id"].get(eid)
    if ev is None:
        raise SystemExit("記事内の大会IDが見つかりません: %s" % eid)
    rows = "".join('<li><b>%s</b><span>%s</span></li>' % (e(g["division"]), result_html(g, ctx) or "結果未掲載")
                   for g in ev.get("games", []))
    return '<aside class="result-panel"><p class="rp-head"><a href="{{root}}events/%s/">%s</a> <small>%s ・ %s</small></p><ul>%s</ul><p class="fine">スコアは公式発表（確認日 %s）</p></aside>' % (
        eid, e(event_title(ev, ctx["series"])), e(L.fmt_event_date(ev, with_year=False)), e(vname(ev, ctx)), rows, e(ev["checked_at"]))


def league_block(lid, ctx):
    lg = ctx["leagues_by_id"].get(lid)
    if lg is None:
        raise SystemExit("記事内のリーグIDが見つかりません: %s" % lid)
    return '<aside class="league-panel"><p class="rp-head"><a href="{{root}}leagues/%s/">%s</a></p>%s<p class="fine">公式の星取表（%s 更新）より ・ 確認日 %s</p></aside>' % (
        lid, e(lg["name"]), standings_table(lg, ctx), e(lg.get("as_of", "")), e(lg["checked_at"]))


# static/img の画像（トップ背景・記事カバー・帯の背景）の表記。site.json の image_credit（画像生成AIなら「AI生成イメージ」）。
# 画像生成AIの画像は、画像の上には表記を重ねず、フッターの脚注でまとめて説明する（base.html）。
SITE_IMAGE_CREDIT = ""


def photo_credit(a):
    """記事の前付け image に重ねる表記。写真の提供元などだけ（画像生成AIの画像はフッターで説明するので重ねない）。"""
    t = a.get("image_credit", "") if a.get("image") else ""
    return "" if (not t or "AI生成" in t) else t


def type_of(a):
    return L.ARTICLE_TYPES.get(a.get("type", "memo"), L.ARTICLE_TYPES["memo"])


def cover_image(a):
    """記事のカバー画像のパス。前付け image、なければ種類ごとの背景（その種類の画像がなければ観戦メモの背景）。"""
    if a.get("image"):
        return a["image"]
    img = "static/img/cover-%s.jpg" % a.get("type", "memo")
    return img if (L.ROOT / img).exists() else "static/img/cover-memo.jpg"


def og_image(ctx, file, label, title, sub):
    """ページごとの OGP 画像。描く内容を ctx["og"] に記録し（scripts/make_og.py が .cache/og.json から画像を作る）、
    画像が今の内容で作られていればそのパスを返す（なければ・古ければ None。共通の画像を使う）。"""
    spec = {"file": file, "label": label, "title": title, "sub": sub}
    ctx.setdefault("og", []).append(spec)
    return file if L.og_stamp(L.ROOT / file) == L.og_key(spec) else None


def cover(a, cls="cover"):
    """記事のカバー。前付け image があれば写真、なければ種類ごとの背景に英字ラベルを重ねる。"""
    t = type_of(a)
    img = cover_image(a)
    alt = a.get("image_alt", "")
    credit_text = photo_credit(a)
    credit = ('<small class="cv-credit">%s</small>' % e(credit_text)) if credit_text else ""
    load = 'fetchpriority="high"' if cls == "article-cover" else 'loading="lazy" decoding="async"'
    return '<div class="%s"><img src="{{root}}%s" alt="%s" %s><span class="cv-en" aria-hidden="true">%s</span>%s</div>' % (
        cls, e(img), e(alt), load, e(t["en"]), credit)


def ai_badge(a):
    if a.get("author") not in ("ai", "ai-guide"):
        return ""
    src = "大会データ" if a["author"] == "ai" else "公式サイトの情報"
    return '<span class="chip chip-ai" title="%sをもとにAIが下書きし、編集部が確認">AI×編集部</span>' % src


def article_card(a, ctx, cls="post-card"):
    t = type_of(a)
    return """<article class="{cls}" data-type="{type}">
  <a class="pc-link" href="{{{{root}}}}notes/{slug}/">{cover}</a>
  <div class="pc-body">
    <p class="pc-meta"><span class="chip">{label}</span>{ai}<time datetime="{date}">{dlabel}</time></p>
    <h3><a href="{{{{root}}}}notes/{slug}/">{title}</a></h3>
    <p>{summary}</p>
  </div>
</article>""".format(cls=cls, type=e(a.get("type", "memo")), slug=a["slug"], cover=cover(a), label=e(t["label"]), ai=ai_badge(a),
                     date=a["date"], dlabel=e(L.fmt_date(a["date"], with_year=False)), title=e(a["title"]),
                     summary=e(a.get("summary", "")))


def side_post(a, ctx):
    """記事の右の列の「関連する記事」の1行（小さな画像と題名）。"""
    return '<li><a href="{{root}}notes/%s/"><span class="sp-img"><img src="{{root}}%s" alt="" loading="lazy" decoding="async"></span><span class="sp-text"><small>%s ・ %s</small><b>%s</b></span></a></li>' % (
        a["slug"], e(cover_image(a)), e(type_of(a)["label"]), e(L.fmt_date(a["date"], with_year=False)), e(a["title"]))


def related_articles(ctx, events=(), teams=(), leagues=(), exclude=None, limit=3):
    ev, tm, lg = set(events), set(teams), set(leagues)
    out = []
    for a in ctx["articles"]:
        if a is exclude:
            continue
        a_teams = set(a.get("teams", []))
        for eid in a["events"]:
            for g in ctx["events_by_id"][eid].get("games", []):
                a_teams.update(g.get("teams") or [])
        if ev & set(a["events"]) or tm & a_teams or lg & set(a.get("leagues", [])):
            out.append(a)
    return out[:limit]


def C(ctx, key):
    """競技ごとの文言（sports/<slug>/copy.json）。"""
    if key not in ctx["copy"]:
        raise SystemExit("copy.json に %s がありません" % key)
    return ctx["copy"][key]


def guide_html(ctx):
    """はじめての観戦ガイド（sports/<slug>/guide.html）。{{illust:ファイル名}} はイラストに置き換える。"""
    text = (ROOT / "guide.html").read_text(encoding="utf-8").rstrip("\n")
    text = re.sub(r"\{\{ad:([\w-]+)\}\}", lambda m: ad_inline(m.group(1), ctx), text)
    return re.sub(r"\{\{illust:([\w.-]+)\}\}", lambda m: illust(m.group(1)), text)


def bracket(label):
    return '<p class="eyebrow">%s</p>' % e(label)


# ---------- ページ ----------

TICKER_MAX = 12        # 帯に流す開催予定の大会の数（多いと帯が長くなるので、近いものから）
TICKER_SPEED = 80      # 帯が流れる速さ（1秒あたりのピクセルの目安）。長さから流れる時間を決め、件数が多くても速さを一定にする


def ticker_items(ctx):
    """横に流れる帯：開催予定の大会と最新の結果。"""
    items = []
    upcoming = [ev for ev in ctx["events"] if L.event_when(ev, ctx["today"]) != "finished" and ev["status"] == "scheduled"]
    for ev in upcoming[:TICKER_MAX]:
            d = L.parse_date(ev["date"])
            items.append('<a href="{{root}}events/%s/"><b>%d.%02d</b> %s ・ %s</a>' % (
                ev["id"], d.month, d.day, e(event_title(ev, ctx["series"])), e(ev["region"])))
    for ev, g in latest_results(ctx, limit=6):
        w, l, ws, ls = L.game_result(g)
        items.append('<a href="{{root}}events/%s/"><b>RESULT</b> %s %s %d-%d %s</a>' % (
            ev["id"], e(g["division"]), e(ctx["teams_by_id"][w]["name"]), ws, ls, e(ctx["teams_by_id"][l]["name"])))
    return items


def ticker(ctx):
    items = ticker_items(ctx)
    if not items:
        return ""
    row = '<span class="tk-dot" aria-hidden="true"></span>'.join(items)
    chars = len(re.sub(r"<[^>]+>", "", row))
    dur = max(30, round((chars * 15 + len(items) * 52) / TICKER_SPEED))   # 1文字およそ15px、項目の間およそ52px
    return """<div class="ticker" role="region" aria-label="開催予定と最新の結果" style="--tk-dur:DURs">
  <button type="button" class="tk-toggle" aria-pressed="false" data-ticker-toggle><span class="visually-hidden">帯の動きを</span>停止</button>
  <div class="tk-track"><div class="tk-row">%s<span class="tk-dot" aria-hidden="true"></span></div><div class="tk-row" aria-hidden="true">%s<span class="tk-dot"></span></div></div>
</div>""".replace("DURs", "%ds" % dur) % (row, row.replace('<a href', '<a tabindex="-1" href'))


def next_card(ctx):
    nm = next_match(ctx)
    if not nm:
        return ""
    st = first_start(nm)
    iso = "%sT%s:00+09:00" % (nm["date"], st) if st else ""
    games = "".join('<li><b>%s</b>%s</li>' % (e(g["division"]), matchup_html(g, ctx)) for g in nm.get("games", [])[:2])
    return """<div class="next-card" data-date="%s"%s>
      <p class="nc-label">( NEXT MATCH )</p>
      <a class="nc-title" href="{{root}}events/%s/">%s</a>
      <p class="nc-meta"><time datetime="%s">%s%s</time> ・ %s</p>
      <ul class="nc-games">%s</ul>
      <p class="nc-count" data-countdown aria-live="off">%s</p>
    </div>""" % (nm["date"], (' data-start="%s"' % iso) if iso else "", nm["id"], e(event_title(nm, ctx["series"])),
                 iso or nm["date"], e(L.fmt_event_date(nm, with_year=False)), (" " + st) if st else "",
                 e(vname(nm, ctx)), games, ("開始時刻は公式発表を確認中" if not ctx["copy"].get("event_entry") else "申込ページと要項で詳細を確認") if not st else "")


def stats_row(ctx):
    n_results = sum(1 for ev in ctx["events"] for g in ev.get("games", []) if L.game_result(g))
    today = ctx["today"]
    upcoming = [ev for ev in ctx["events"] if ev.get("status") != "cancelled" and L.parse_date(ev.get("date_end") or ev["date"]) >= today]
    venue_label = ctx["copy"].get("venue_stat_label", VT(ctx))
    # 数字のある項目から順に4つまで（チーム・リーグのデータがない競技は、会場・開催予定・記事などで埋める）
    stats = [(len(ctx["events"]), "掲載中の大会" if not ctx["teams"] else "大会", "calendar/"), (len(ctx["teams"]), "チーム", "teams/"),
             (len(ctx["leagues"]), "リーグ順位表", "leagues/"), (n_results, "試合結果", "calendar/?when=finished"),
             (len(ctx["venues"]), venue_label, "venues/"), (len(upcoming), "これからの大会", "calendar/"),
             (sum(1 for ev in upcoming if is_beginner(ev, ctx)), "初心者歓迎", "calendar/?beginner=1"),
             (len(ctx["articles"]), "記事", "notes/")]
    stats = [x for x in stats if x[0]][:4]
    return "".join('<a class="stat" href="{{root}}%s"><b data-count="%d">%d</b><span>%s</span></a>' % (href, n, n, e(label))
                   for n, label, href in stats)


def league_leaders(ctx, limit=None):
    out = []
    for lg in ctx["leagues"][:limit]:
        if not lg["standings"]:
            continue
        top = ctx["teams_by_id"][lg["standings"][0]["team"]]
        out.append('<a class="leader" href="{{root}}leagues/%s/"><span class="ld-meta">%s ・ %s ・ %s</span><b>%s</b><span class="ld-pts">勝ち点 %s</span></a>' % (
            lg["id"], e(lg["region"]), e(lg["category"]), e(lg["division"]), e(top["name"]), e(str(lg["standings"][0].get("points", "–")))))
    return "".join(out)


def is_beginner(ev, ctx):
    """初心者向けの大会か（大会データの beginner、または copy.json の beginner_categories の区分）。公式の案内がないものは付けない。"""
    return bool(ev.get("beginner")) or ev["category"] in ctx["copy"].get("beginner_categories", [])


def upcoming_events(ctx, pred=None, limit=None):
    out = [ev for ev in ctx["events"] if L.event_when(ev, ctx["today"]) != "finished" and (pred is None or pred(ev))]
    return out[:limit] if limit else out


def section_heading(eyebrow, title_html, link_href=None, link_label=None, light=False):
    link = ('<a class="pill-link%s" href="{{root}}%s">%s</a>' % (" pill-light" if light else "", link_href, e(link_label))) if link_href else ""
    return '<div class="section-heading"><div>%s<h2>%s</h2></div>%s</div>' % (bracket(eyebrow), title_html, link)


def home_upcoming(ctx):
    upcoming = upcoming_events(ctx, limit=4)
    c = ctx["copy"]
    empty = c.get("home_upcoming_empty_html", "現在、掲載している開催予定の大会はありません。")
    up_html = "\n".join(fixture(ev, ctx) for ev in upcoming) or '<p class="empty">%s</p>' % empty
    return """<section class="wrap section" id="upcoming">
  %s
  <div class="fixtures" data-hide-finished>%s</div>
  %s
</section>""" % (section_heading("( NEXT EVENTS )", c.get("home_upcoming_heading_html", "直近の大会<span>日本時間で自動更新</span>"), "calendar/", c.get("home_upcoming_link", "すべての日程")), up_html,
        # 開催予定が1件もないときは、上の文がすでに出ているので、JS 用の予備の文は出さない（同じ文が2回出るのを防ぐ）
        ('<p class="empty" data-empty-upcoming hidden>%s<a href="{{root}}calendar/?when=finished">終了した大会</a></p>' % empty) if upcoming else "")


def home_beginner(ctx):
    """初心者歓迎の大会・体験会（copy.json の beginner_categories か大会データの beginner）。なければ出さない。"""
    c = ctx["copy"]
    cats = c.get("home_beginner_categories")   # トップではこの区分だけを出す（例 体験会・練習会）。なければ初心者歓迎の大会すべて
    pred = (lambda ev: ev["category"] in cats) if cats else (lambda ev: is_beginner(ev, ctx))
    evs = upcoming_events(ctx, pred, limit=4)
    if not evs:
        return ""
    href = "calendar/?cat=%s" % cats[0] if cats else "calendar/?beginner=1"
    return """<section class="wrap section" id="beginner">
  %s
  <div class="fixtures" data-hide-finished>%s</div>
</section>""" % (section_heading("( FOR BEGINNERS )", c.get("home_beginner_heading_html", "初心者歓迎の大会・体験会<span>申込ページで案内されているもの</span>"), href,
                                 c.get("home_beginner_link", "初心者歓迎を探す")), "\n".join(fixture(ev, ctx) for ev in evs))


def home_stories(ctx):
    arts = ctx["articles"]
    if not arts:
        return ""
    return """<section class="band band-ink reveal" id="stories">
  <div class="wrap section">
    %s
    <div class="post-grid">%s%s</div>
  </div>
</section>""" % (section_heading("( STORIES )", "記事<span>大会データから、試合の前後を読む。</span>", "notes/", "すべての記事"),
                 article_card(arts[0], ctx, "post-card is-lead"), "".join(article_card(a, ctx) for a in arts[1:4]))


def home_results(ctx):
    res = latest_results(ctx, limit=6)
    if not res:
        return ""
    return """<section class="wrap section reveal" id="results">
  %s
  <ul class="result-list scroller">%s</ul>
</section>""" % (section_heading("( LATEST RESULTS )", "最新の結果<span>公式発表のスコア</span>", "calendar/?when=finished", "終了した大会"), "".join(
        '<li><a class="rl-event" href="{{root}}events/%s/">%s %s</a><span class="rl-score"><b>%s</b> %s</span></li>' % (
            ev["id"], e(L.fmt_date(ev["date"], with_year=False)), e(event_title(ev, ctx["series"])), e(g["division"]), result_html(g, ctx))
        for ev, g in res))


def home_standings(ctx):
    leaders = league_leaders(ctx)
    if not leaders:
        return ""
    return """<section class="wrap section reveal" id="leagues">
  %s
  <div class="leaders">%s</div>
  %s
</section>""" % (section_heading("( STANDINGS )", C(ctx, "home_leaders_heading_html"), "leagues/", "順位表を見る"), leaders,
                 '<p class="actions"><a class="btn btn-ghost" href="{{root}}teams/">チームを探す（%dチーム）</a></p>' % len(ctx["teams"]) if ctx["teams"] else "")


def home_venues(ctx):
    """施設ガイドのある競技（copy.json の venue_directory）：地域ごとの施設数。"""
    if not ctx["venues"] or not ctx["copy"].get("venue_directory"):
        return ""
    counts = {}
    for v in ctx["venues"]:
        counts[v["region"]] = counts.get(v["region"], 0) + 1
    chips = "".join('<a class="region-chip" href="{{root}}venues/#r-%s"><b>%s</b><span>%d</span></a>' % (e(r), e(r), n)
                    for r, n in sorted(counts.items(), key=lambda x: -x[1]))
    c = ctx["copy"]
    return """<section class="wrap section reveal" id="venues">
  %s
  <div class="region-chips">%s</div>
</section>""" % (section_heading("( %s )" % c.get("home_venues_en", "VENUES"), c.get("home_venues_heading_html", "VENUESTITLEを探す<span>地域ごとの掲載数</span>"), "venues/",
                                 "すべてのVENUESTITLE"), chips)


def home_statement(ctx):
    return """<section class="wrap section statement reveal">
  %s
  <h2 class="big-two-tone">%s</h2>
  <div class="stats">%s</div>
</section>""" % (bracket("( WHY %s )" % ctx["site"]["brand"].upper()), C(ctx, "statement_html"), stats_row(ctx))


def home_guide(ctx):
    steps = [tuple(x) for x in C(ctx, "home_steps")]
    steps_html = "".join('<a class="step-tile" href="{{root}}%s"><i>0%d</i>%s<b>%s</b><span>%s</span></a>' % (href, i + 1, illust(img), t, d)
                         for i, (img, t, d, href) in enumerate(steps))
    return """<section class="band band-field reveal">
  %s
  <div class="wrap section">
    %s
    <div class="step-grid">%s</div>
  </div>
</section>""" % ("", section_heading("( FIRST STEP )", C(ctx, "home_guide_heading_html"), "guide/", C(ctx, "home_guide_link"), light=True), steps_html)


def home_join(ctx):
    """情報掲載の募集（大会主催者・チーム・施設向け）。受付は入口の「情報掲載について」から。"""
    c = ctx["copy"]
    return """<section class="wrap section reveal" id="join">
  <div class="join-card">
    %s
    <h2>%s</h2>
    <p>%s</p>
    <a class="btn" href="{{org_url}}submit/" data-track="click_submit_content">情報掲載について</a>
  </div>
</section>""" % (bracket("( JOIN US )"), e(c.get("join_heading", "あなたの大会・チーム・施設を掲載しませんか")),
                 e(c.get("join_text", "大会の主催者、チーム・クラブ、施設の方からの情報をお待ちしています。編集部が公式の情報と照らして確認したうえで掲載します。")))


def home_ad(ctx):
    slot = ad_slot("home-mid", ctx)
    return ('<div class="wrap">%s</div>' % slot) if slot else ""


def class_active(c, ctx):
    """掲載日程が終わっていない教室。date_to を過ぎたら自動で外れ、開催を延長して見せない。"""
    return L.parse_date(c["date_to"]) >= ctx["today"]


def class_card(c, ctx, ended=False):
    v = ctx["venues_by_id"].get(c.get("venue_id"))
    where = '<a href="{{root}}venues/%s/">%s</a>' % (v["id"], e(v["name"])) if v else ""
    period = "%s〜%s" % (L.fmt_date(c["date_from"]), L.fmt_date(c["date_to"]))
    state = ('<p class="status-note done">公式ページに掲載されていた日程は終了しました。</p>' if ended else "")
    return """<article class="note-card class-card"><p class="cc-kind"><span class="chip">%s</span></p><h3>%s</h3>
  <p>%s%s</p><p>開催：%s</p><p class="fine">公式ページに掲載されている日程：%s（%s）。クラス・時間・対象・料金・申込は、公式ページで最新の案内を確認してください。</p>%s
  <p>%s <small>情報確認日 %s</small></p></article>""" % (
        e(c.get("kind_label", "定期教室")), e(c["name"]), where, (" ・ " + e(c["area"])) if c.get("area") else "", e(c["schedule_summary"]),
        e(period), e(c.get("period_note", "それ以降の開催は未確認")), state, ext_link(c["official_url"], "公式ページ"), e(L.fmt_date(c["schedule_verified_at"])))


def home_classes(ctx):
    act = [c for c in ctx["classes"] if class_active(c, ctx)]
    if not act:
        return ""
    c0 = ctx["copy"]
    return """<section class="wrap section reveal" id="classes">
  %s
  <div class="note-grid">%s</div>
  <p class="fine">%s</p>
</section>""" % (section_heading("( CLASSES )", c0.get("home_classes_heading_html", "体験会・定期教室<span>公式ページの日程の範囲だけ掲載</span>"), "classes/", "教室・体験会の一覧"),
                 "".join(class_card(c, ctx) for c in act),
                 e(c0.get("home_classes_note", "定期教室は大会の日程とは別に掲載しています。掲載しているのは、公式ページで日程が確認できる期間だけです。")))


def home_past(ctx):
    """終了した主要な大会（アーカイブ）。"""
    fin = [ev for ev in ctx["events"] if L.event_when(ev, ctx["today"]) == "finished" and ev["status"] != "cancelled"]
    if not fin:
        return ""
    c = ctx["copy"]
    return """<section class="wrap section reveal" id="past">
  %s
  <div class="fixtures">%s</div>
</section>""" % (section_heading("( PAST EVENTS )", c.get("home_past_heading_html", "終了した主要大会<span>公式ページで確認</span>"), "calendar/?when=finished", "大会アーカイブ"),
                 "\n".join(fixture(ev, ctx) for ev in reversed(fin[-4:])))


def home_block(name):
    """copy.json の home_blocks[name]（eyebrow・heading_html・body_html・links）をそのまま置く文章のセクション。"""
    def render(ctx):
        b = ctx["copy"].get("home_blocks", {}).get(name)
        if not b:
            return ""
        links = "".join('<a class="btn btn-ghost" href="{{root}}%s">%s</a> ' % (e(h), e(t)) for t, h in b.get("links", []))
        return """<section class="wrap section reveal" id="%s">
  %s
  <div class="prose">%s</div>%s
</section>""" % (e(name), section_heading(b.get("eyebrow", "( INFO )"), b["heading_html"]), b["body_html"], ('<p class="actions">%s</p>' % links) if links else "")
    return render


HOME_SECTIONS = {"classes": home_classes, "past": home_past, "community": home_community, "upcoming": home_upcoming, "beginner": home_beginner, "stories": home_stories, "results": home_results,
                 "standings": home_standings, "venues": home_venues, "statement": home_statement, "guide": home_guide,
                 "join": home_join, "ad": home_ad}
HOME_DEFAULT = ["statement", "upcoming", "stories", "community", "results", "ad", "standings", "guide", "join"]


def hero_video(ctx):
    """トップのファーストビューの動画（site.json の hero_video、競技の static/ からのパス）。ない競技は画像だけ。
    画像（hero-bg）を先に表示し、動画は site.js が読み込んで再生できたら重ねる。「視差効果を減らす」・データセーバーの人には読み込まない。"""
    v = ctx["site"].get("hero_video")
    if not v:
        return ""
    if not (ROOT / v).exists():
        raise SystemExit("site.json hero_video のファイルがありません: %s" % v)
    return ('\n  <video class="hero-bg hero-video" data-src="{{root}}%s" muted loop playsinline preload="none" aria-hidden="true" tabindex="-1" '
            'disablepictureinpicture></video>' % e(v))


def build_index(ctx):
    """競技のトップ。ヒーローと帯のあとに、copy.json の home_sections の順でセクションを並べる（データがないセクションは出さない）。"""
    order = ctx["copy"].get("home_sections", HOME_DEFAULT)
    for k in order:
        if k.startswith("block:"):
            continue
        if k not in HOME_SECTIONS:
            raise SystemExit("copy.json home_sections の %s は未対応です（%s）" % (k, " / ".join(HOME_SECTIONS)))
    parts = [x for x in ((home_block(k[6:]) if k.startswith("block:") else HOME_SECTIONS[k])(ctx) for k in order) if x]
    side = ad_slot("home-side", ctx)
    if parts and side:   # ファーストビューのすぐ下は2カラム：左に最初のセクション、右に広告（狭い画面では下）
        parts[0] = '<div class="wrap home-split"><div class="hs-main">%s</div><aside class="hs-side">%s</aside></div>' % (parts[0], side)
    sections = "\n".join(parts)
    lead = ctx["articles"][0] if ctx["articles"] else None
    lead_mini = ('<a class="mini-card" href="{{root}}notes/%s/">%s<span><small>%s</small>%s</span></a>' % (
        lead["slug"], cover(lead, "mini-cover"), e(type_of(lead)["label"]), e(lead["title"]))) if lead else ""
    content = """<section class="hero">
  <img class="hero-bg" src="{{root}}%s" alt="" fetchpriority="high">%s
  <div class="wrap hero-inner">
    <div class="hero-top">%s<p class="hero-coord">JAPAN ・ {{sport_en}} ・ %s</p></div>
    <p class="wordmark" aria-hidden="true"WMSTYLE>{{sport_en}}<span>.</span></p>
    <div class="hero-grid">
      <div class="hero-copy">
        HEROHTML
        %s
      </div>
      %s
    </div>
  </div>
</section>
%s
%s""" % (e(ctx["site"].get("hero_image", "static/img/hero.jpg")), hero_video(ctx), bracket("( %s ・ %s )" % (ctx["site"]["brand"].upper(), ctx["site"]["sport_en"])),
         e(ctx["copy"].get("hero_coord", "DISCOVER. PLAY. SUPPORT.")), lead_mini, next_card(ctx), ticker(ctx), sections)
    wm = ctx["copy"].get("wordmark_size")   # 長い英字の競技名は copy.json で文字の大きさを指定（例 "clamp(40px,12.5vw,185px)"）
    content = content.replace("WMSTYLE", (' style="font-size:%s"' % e(wm)) if wm else "")
    content = content.replace("HEROHTML", C(ctx, "hero_html"))
    org = {"@context": "https://schema.org", "@type": "WebSite", "name": ctx["site"]["title"], "url": abs_url(ctx),
           "publisher": {"@type": "Organization", "name": ctx["site"]["operator"]}, "inLanguage": "ja"}
    xurl, _ = x_account()
    brand_org = {"@context": "https://schema.org", "@type": "Organization", "name": ctx["site"]["brand"], "alternateName": "コアスポ",
                 "url": ctx["site"]["org_url"], "sameAs": [xurl]}
    page("index.html", "%s｜%s" % (ctx["site"]["title"], ctx["site"]["tagline"]), content, ctx, kind="home", nav="home", ld=[org, brand_org])


def build_calendar(ctx):
    events = ctx["events"]
    regions = []
    for ev in events:
        if ev["region"] not in regions:
            regions.append(ev["region"])
    cats = [c for c in L.CATEGORIES if any(ev["category"] == c for ev in events)]
    cat_buttons = '<button type="button" data-filter="cat" data-value="" aria-pressed="true">すべて</button>' + "".join(
        '<button type="button" data-filter="cat" data-value="%s" aria-pressed="false">%s</button>' % (e(c), e(c)) for c in cats)
    region_opts = '<option value="">すべて</option>' + "".join('<option value="%s">%s</option>' % (e(r), e(r)) for r in regions)
    months = sorted({ev["date"][:7] for ev in events})
    month_opts = '<option value="">すべて</option>' + "".join('<option value="%s">%d年%d月</option>' % (m, int(m[:4]), int(m[5:])) for m in months)
    has_beginner = any(is_beginner(ev, ctx) for ev in events)
    beginner_box = ('<label class="filter-group filter-check"><input type="checkbox" id="beginner" name="beginner" value="1"> 初心者歓迎のみ</label>'
                    if has_beginner and len({is_beginner(ev, ctx) for ev in events}) > 1 else "")
    items = "\n".join(fixture(ev, ctx) for ev in events)
    content = """<section class="wrap section page-head">
  <p class="eyebrow">( EVENT CALENDAR )</p>
  <h1>CALTITLE</h1>
  <p class="lead">CALLEAD</p>
</section>
<section class="wrap section" id="schedule">
  <form class="filters" aria-label="大会の絞り込み" onsubmit="return false">
    <div class="filter-group"><span class="filter-label">区分</span><div class="tabs" role="group" aria-label="区分">%s</div></div>
    <label class="filter-group"><span class="filter-label">開催地</span><select id="region" name="region">%s</select></label>
    <label class="filter-group"><span class="filter-label">開催状況</span><select id="when" name="when">
      <option value="upcoming">開催予定</option><option value="finished">開催終了</option><option value="">すべて</option></select></label>
    <label class="filter-group"><span class="filter-label">時期</span><select id="month" name="month">%s</select></label>
    %s
  </form>
  <p class="result-count" id="result-count" aria-live="polite"></p>
  <div class="fixtures" id="events">%s</div>
  <p class="empty" id="empty" hidden>条件に合う大会はありません。絞り込み条件を変更してください。<button type="button" id="reset" class="linkish">条件をリセット</button></p>
  <p class="fine">CALFINE</p>
  %s
</section>""" % (cat_buttons, region_opts, month_opts, beginner_box, items, ad_slot("calendar-bottom", ctx))
    content = (content.replace("CALLEAD", C(ctx, "calendar_lead")).replace("CALFINE", C(ctx, "calendar_fine_html"))
               .replace("CALTITLE", e(ctx["copy"].get("calendar_title", "大会日程"))))
    page("calendar/index.html", "%s｜%s" % (ctx["copy"].get("calendar_title", "大会日程"), ctx["site"]["title"]), content, ctx, kind="calendar", nav="calendar",
         description=C(ctx, "calendar_description"), ld=[breadcrumb_ld(ctx, [(ctx["copy"].get("calendar_title", "大会日程"), "calendar/")])])


def related_events(ev, ctx, limit=4):
    """この大会と関連する、開催予定の大会（同じシリーズ・会場・地域・区分の順に重み付け）。"""
    scored = []
    for x in upcoming_events(ctx):
        if x["id"] == ev["id"]:
            continue
        s = 4 * (x["series"] == ev["series"]) + 3 * (x["venue_id"] == ev["venue_id"]) + 2 * (x["region"] == ev["region"]) + (x["category"] == ev["category"])
        if s:
            scored.append((-s, x["date"], x["id"], x))
    return [x for *_, x in sorted(scored)[:limit]]


def gcal_url(ev, ctx):
    """Google カレンダーの登録画面へのリンク（終日予定。開くまで外部には何も送られない）。"""
    import datetime as dt
    from urllib.parse import urlencode
    start = L.parse_date(ev["date"])
    end = L.parse_date(ev.get("date_end") or ev["date"]) + dt.timedelta(days=1)
    details = "\n".join(["%s %s %s" % (g["division"], g.get("start", ""), g["matchup"]) for g in ev.get("games", [])]
                         + ["公式案内: %s" % ev["sources"][0]["url"], abs_url(ctx, "events/%s/" % ev["id"])])
    return "https://calendar.google.com/calendar/render?" + urlencode({
        "action": "TEMPLATE", "text": event_title(ev, ctx["series"]), "dates": "%s/%s" % (start.strftime("%Y%m%d"), end.strftime("%Y%m%d")),
        "details": details, "location": vname(ev, ctx), "ctz": "Asia/Tokyo"})


def event_ld(ev, ctx, title):
    st = first_start(ev)
    status = {"scheduled": "EventScheduled", "postponed": "EventPostponed", "cancelled": "EventCancelled", "unverified": "EventScheduled"}[ev["status"]]
    out = {"@context": "https://schema.org", "@type": "Event", "name": title,
           "startDate": ("%sT%s:00+09:00" % (ev["date"], st.zfill(5))) if st else ev["date"],
           "eventStatus": "https://schema.org/" + status, "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
           "location": {"@type": "Place", "name": vname(ev, ctx), "address": {"@type": "PostalAddress", "addressRegion": ev["region"], "addressCountry": "JP"}},
           "url": abs_url(ctx, "events/%s/" % ev["id"]), "image": [abs_url(ctx, ctx["site"].get("hero_image", "static/img/hero.jpg"))]}
    if ev.get("date_end"):
        out["endDate"] = ev["date_end"]
    if ev.get("summary"):
        out["description"] = ev["summary"]
    if ev.get("original_date"):
        out["previousStartDate"] = ev["original_date"]
    return out


def mini_fixture(ev, ctx):
    d = L.parse_date(ev["date"])
    return '<li><a href="{{root}}events/%s/"><time datetime="%s">%d.%02d（%s）</time><b>%s</b><span>%s ・ %s</span></a></li>' % (
        ev["id"], ev["date"], d.month, d.day, L.WEEKDAYS[d.weekday()], e(event_title(ev, ctx["series"])), e(ev["category"]), e(ev["region"]))


def build_event_pages(ctx):
    for ev in ctx["events"]:
        when = L.event_when(ev, ctx["today"])
        series = ctx["series"][ev["series"]]
        title = event_title(ev, ctx["series"])
        rows = [("開催日", e(L.fmt_event_date(ev)) + ('<small>（当初 %s）</small>' % e(L.fmt_date(ev["original_date"])) if ev.get("original_date") else "")),
                (ctx["copy"].get("event_venue_label", "会場"), venue_html(ev, ctx) + ('<small>%s</small>' % e(ev["venue_note"]) if ev.get("venue_note") else "")),
                (ctx["copy"].get("event_region_label", "開催地"), e(ev["region"])),
                ("大会", e(series["official_name"])),
                (ctx["copy"].get("round_label", "ラウンド"), e(ev["round"]))]
        entry = ctx["copy"].get("event_entry")   # 参加型の競技：開始時刻・チケット・配信の代わりに申込の案内を出す
        sub = ev.get("submission")
        if sub:   # 主催者から提供いただいた大会・イベント
            f = sub["fields"]
            for key, label in (("start_time", "開始時刻"), ("organizer", "主催"), ("target", "対象"), ("fee", "参加費"), ("deadline", "申込の締切")):
                if f.get(key):
                    rows.append((label, e(f[key])))
            if "beginner_ok" in f:
                rows.append(("初心者の参加", yesno(f["beginner_ok"], "できる", "できない")))
            if "spectators_ok" in f:
                rows.append(("観戦", yesno(f["spectators_ok"], "できる", "できない")))
            rows.append(("申込", ext_link(f.get("entry_url") or f["official_url"], "申込・詳細（主催者の案内）")))
        elif entry:
            rows.append(("申込", ext_link(ev["sources"][0]["url"], ev["sources"][0]["label"]) + "<small>%s</small>" % e(entry)))
        elif ev.get("games"):
            rows.append(("試合", '<ul class="games">%s</ul>' % "".join(game_line(g, ctx) for g in ev["games"])))
        else:
            rows.append(("開始時刻", "公式発表を確認中です"))
        if not entry and not sub:
            rows.append(("チケット", (ext_link(ev["tickets"]["url"], "公式の購入案内") + "<small>%s</small>" % e(ev["tickets"].get("note", "")))
                         if ev.get("tickets") else "公式発表を確認中です"))
            rows.append(("配信", "<br>".join(ext_link(s["url"], s["label"]) for s in ev["streaming"])
                         if ev.get("streaming") else "公式に案内された配信は確認できていません"))
        results = [(g["division"], result_html(g, ctx)) for g in ev.get("games", []) if L.game_result(g)]
        if results:
            rows.append(("結果", '<ul class="games">%s</ul>' % "".join(
                "<li><b>%s</b> %s</li>" % (e(d), r) for d, r in results)))
        if ev.get("results_links"):
            rows.append(("公式の結果", "<br>".join(ext_link(x["url"], x["label"]) for x in ev["results_links"])
                         + '<small>%s</small>' % e(C(ctx, "results_links_note"))))
        rows.append(("出典", "<br>".join(ext_link(s["url"], s["label"]) for s in ev["sources"])))
        rows.append(("確認日", e(ev["checked_at"])))
        related = related_articles(ctx, events=[ev["id"]])
        rel_html = ('<section class="related"><h2>この大会の記事</h2><div class="post-grid">%s</div></section>' % "".join(article_card(a, ctx) for a in related)) if related else ""
        rel_ev = related_events(ev, ctx)
        rep_html = reports_section(subs_of(ctx, "report", related_event_id=ev["id"]), ctx)
        if ev["status"] != "cancelled":
            rep_html += cheer_section(subs_of(ctx, "cheer", related_event_id=ev["id"]), ctx, "この大会", "events/%s/" % ev["id"])
        provided_html = ('<section class="provided"><h2 class="group-h">主催者からの案内 %s</h2><div class="prose">%s</div><p class="fine">主催者から提供いただいた情報です（掲載日 %s）。編集部が主催者の公式案内で確認できた範囲で掲載しています。</p></section>' % (
            provider_chip("organizer"), paras(sub["body"]), e(sub["published_at"]))) if sub else ""
        next_html = ('<section class="related"><h2>%s</h2><ul class="mini-fixtures">%s</ul><p><a class="pill-link" href="{{root}}calendar/">%sを見る</a></p></section>' % (
            "次の大会・関連する大会" if when == "finished" else "関連する大会", "".join(mini_fixture(x, ctx) for x in rel_ev),
            e(ctx["copy"].get("calendar_title", "大会日程")))) if rel_ev else ""
        guide_html_ = '<section class="related guide-link"><h2>%s</h2><p>%s</p><a class="btn btn-ghost" href="{{root}}guide/">%s</a></section>' % (
            e(C(ctx, "guide_title")), e(C(ctx, "guide_description")), "ガイドを読む")
        done_html = ('<p class="status-note done">この大会は終了しました。%s</p>' % ("結果は下の表と公式発表で確認できます。" if (ev.get("games") or ev.get("results_links")) else "次の大会は下の一覧から探せます。")) \
            if when == "finished" and ev["status"] == "scheduled" else ""
        cal_btns = "" if (when == "finished" or ev["status"] == "unverified") else (
            '<a class="btn btn-ghost" href="event.ics" download data-track="add_to_calendar" data-event="%s" data-link-type="ics">カレンダーに追加（.ics）</a>'
            '<a class="btn btn-ghost" href="%s" rel="noopener" target="_blank" data-track="add_to_calendar" data-event="%s" data-link-type="google">Google カレンダー</a>' % (ev["id"], e(gcal_url(ev, ctx)), ev["id"]))
        history = "".join("<li><time>%s</time> %s</li>" % (e(h["date"]), e(h["change"])) for h in ev.get("history", []))
        history = ('<details class="history"><summary>掲載内容の更新履歴</summary><ul>%s</ul></details>' % history) if history else ""
        content = """<section class="wrap section page-head event-head status-{status} when-{when}" data-date="{date}"{end_attr}>
  <p class="crumbs"><a href="{{{{root}}}}calendar/">{caltitle}</a> / {cat}</p>
  <div class="meta">{cat} · {region} {badges}{prov}</div>
  <h1>{title}</h1>
  <p class="lead">{summary}</p>
  {fav}
  {status_line}{done}
</section>
<section class="wrap section narrow">
  <dl class="detail">{rows}</dl>
  <div class="actions">{ticket}{official}{cal}</div>
  SHAREBAR
  {next_first}
  {provided}
  {ad}
  {related}
  {reports}
  {next_last}
  {guide}
  {history}
  <p class="fine">{fine}</p>
  <p class="fine contrib">大会の主催者・関係者の方へ：掲載内容の追加・訂正は<a href="{{{{org_url}}}}submit/" data-track="click_submit_content">情報掲載について</a>からお知らせください。</p>
</section>""".format(caltitle=e(ctx["copy"].get("calendar_title", "大会日程")), done=done_html, provided=provided_html, reports=rep_html, prov=provider_chip(ev["provided_by"]) if ev.get("provided_by") else "", next_first=next_html if when == "finished" else "", next_last="" if when == "finished" else next_html,
            cal=cal_btns, guide=feature_links(ctx, [f for f in features(ctx) if f["event"] == ev["id"]]) + guide_html_, fav=fav_button(ctx, "event", ev["id"], title, "events/%s/" % ev["id"], ev["date"]),
            status=ev["status"], when=when, date=ev["date"], end_attr=end_attr(ev), cat=e(ev["category"]), region=e(ev["region"]),
            badges=status_badges(ev, when), title=e(title), summary=e(ev.get("summary", "")),
            status_line=status_line(ev),
            rows="".join('<div><dt>%s</dt><dd>%s</dd></div>' % (e(k), v) for k, v in rows),
            ticket=ext_link(ev["tickets"]["url"], "チケットの公式案内", "btn") if ev.get("tickets") else "",
            official=ext_link(series["official_url"], ctx["copy"].get("event_official_button", "大会の公式ページ"), "btn btn-ghost").replace("<a ", '<a data-track="click_official_link" data-event="%s" ' % ev["id"], 1),
            fine=e(ctx["copy"].get("event_fine", "開始時刻・チケット・配信は公式に確認できた項目だけを掲載しています。最新情報は主催者の公式案内を確認してください。")),
            related=rel_html, history=history, ad=ad_slot("event-detail", ctx))
        desc = "%s %s・%s。%s" % (L.fmt_event_date(ev), vname(ev, ctx), title, ctx["copy"].get("event_description_tail", "日程、会場、チケット・配信の公式案内。"))
        (DIST / "events" / ev["id"]).mkdir(parents=True, exist_ok=True)
        (DIST / "events" / ev["id"] / "event.ics").write_bytes(ics_text(ev, ctx).encode("utf-8"))
        page("events/%s/index.html" % ev["id"], "%s %s%s（%s）｜%s" % (title, ev["region"], ctx["copy"].get("event_title_suffix", "会場"), L.fmt_event_date(ev, with_year=False), ctx["site"]["title"]),
             content, ctx, description=desc, kind="event", nav="calendar",
             image=og_image(ctx, "static/og/event-%s.jpg" % ev["id"], ev["category"], title,
                            "%s ・ %s" % (L.fmt_event_date(ev), vname(ev, ctx))),
             ld=[event_ld(ev, ctx, title), breadcrumb_ld(ctx, [(ctx["copy"].get("calendar_title", "大会日程"), "calendar/"), (title, "events/%s/" % ev["id"])])])


def team_games(tid, ctx):
    """チームが出る試合を日付順に [(event, game, opponent_id)]。"""
    out = []
    for ev in ctx["events"]:
        for g in ev.get("games", []):
            if tid in (g.get("teams") or []):
                a, b = g["teams"]
                out.append((ev, g, b if a == tid else a))
    return out


def outcome(tid, g):
    """チームから見た結果 ('勝'|'敗'|'分', 自分の得点, 相手の得点) または None。"""
    if not L.game_result(g):
        return None
    i = g["teams"].index(tid)
    mine, theirs = g["score"][i], g["score"][1 - i]
    return ("勝" if mine > theirs else "敗" if mine < theirs else "分"), mine, theirs


def build_teams(ctx):
    teams = ctx["teams"]
    if not teams:
        return
    groups = []
    for kind in L.TEAM_KINDS:
        members = sorted((t for t in teams if t["kind"] == kind), key=lambda t: t["name"])
        if not members:
            continue
        cards = []
        for t in members:
            games = team_games(t["id"], ctx)
            divs = [d for d in L.DIVISIONS if any(g["division"] == d for _, g, _ in games)
                    or any(lg["division"] == d and any(r["team"] == t["id"] for r in lg["standings"]) for lg in ctx["leagues"])]
            nlg = sum(1 for lg in ctx["leagues"] if any(r["team"] == t["id"] for r in lg["standings"]))
            cards.append('<article class="note-card team-card" data-name="%s" data-kind="%s" data-divs="%s">%s<div><h3><a href="{{root}}teams/%s/">%s</a></h3><p>%s ・ %s</p></div></article>'
                         % (e(t["name"].lower()), e(t["kind"]), e(" ".join(divs)), monogram(t["name"]), t["id"], e(t["name"]), e("・".join(divs) or "—"),
                            ("全国大会 %d試合" % len(games)) if games else ("リーグ順位 %d" % nlg)))
        groups.append('<div class="team-group" data-group="%s"><h2 class="group-h">%s</h2><div class="note-grid">%s</div></div>' % (e(kind), e(kind), "".join(cards)))
    kinds = [k for k in L.TEAM_KINDS if any(t["kind"] == k for t in teams)]
    divs_all = [d for d in L.DIVISIONS if any(g["division"] == d for ev in ctx["events"] for g in ev.get("games", []))]
    finder = """<form class="filters team-finder" role="search" aria-label="チームを探す" onsubmit="return false">
    <label class="filter-group grow"><span class="filter-label">チーム名</span><input type="search" id="team-q" placeholder="例：%s" autocomplete="off"></label>
    <label class="filter-group"><span class="filter-label">区分</span><select id="team-kind"><option value="">すべて</option>%s</select></label>
    %s
  </form>
  <p class="result-count" id="team-count" aria-live="polite"></p>
  <p class="empty" id="team-empty" hidden>条件に合うチームはありません。</p>""" % (
        e(teams[0]["name"]), "".join('<option>%s</option>' % e(k) for k in kinds),
        ('<label class="filter-group"><span class="filter-label">男女</span><select id="team-div"><option value="">すべて</option>%s</select></label>' % "".join('<option>%s</option>' % e(d) for d in divs_all)) if len(divs_all) > 1 else "")
    content = """<section class="wrap section page-head">
  <p class="eyebrow">( TEAMS )</p>
  <h1>チーム</h1>
  <p class="lead">%s</p>
</section>
<section class="wrap section">%s%s<div id="team-groups">%s</div>
  <p class="fine">選手個人の情報は掲載していません。チームの詳しい情報は各チームの公式サイト・SNSをご確認ください。男女の絞り込みは、{{site_title}} に掲載している試合・順位表にもとづきます。</p>
  <p class="fine contrib">チーム関係者の方へ：チーム情報の追加・更新は<a href="{{org_url}}submit/#team" data-track="click_submit_content">こちら</a>から。</p>
</section>""" % (C(ctx, "teams_lead"), ('<p class="actions"><a class="btn btn-ghost" href="{{root}}leagues/">リーグ順位表を見る</a></p>' if ctx["leagues"] else ""), finder, "".join(groups))
    page("teams/index.html", "チーム｜%s" % ctx["site"]["title"], content, ctx, kind="teams", nav="teams",
         description=C(ctx, "teams_description"), ld=[breadcrumb_ld(ctx, [("チーム", "teams/")])])

    for t in teams:
        games = team_games(t["id"], ctx)
        rows, record = [], {}
        for ev, g, opp in games:
            res = outcome(t["id"], g)
            if res:
                rec = record.setdefault(g["division"], {"勝": 0, "敗": 0, "分": 0})
                rec[res[0]] += 1
                cell = '<b class="res res-%s">%s</b> %d-%d' % ({"勝": "w", "敗": "l", "分": "d"}[res[0]], res[0], res[1], res[2])
                if g.get("result_note"):
                    cell += "（%s）" % e(g["result_note"])
            elif ev["status"] != "scheduled":
                cell = L.STATUSES[ev["status"]]
            elif L.event_when(ev, ctx["today"]) == "finished":
                cell = "結果未掲載"
            else:
                cell = "開始 %s" % e(g["start"]) if g.get("start") else "開催予定"
            rows.append('<tr class="when-%s"><td data-label="日付"><time datetime="%s">%s</time></td><td data-label="大会"><a href="{{root}}events/%s/">%s</a></td><td data-label="区分">%s</td><td data-label="相手">%s</td><td data-label="会場">%s</td><td data-label="結果"><span>%s</span></td></tr>' % (
                L.event_when(ev, ctx["today"]), ev["date"], e(L.fmt_date(ev["date"], with_year=False)), ev["id"],
                e(event_title(ev, ctx["series"])), e(g["division"]), team_link(opp, ctx), venue_html(ev, ctx), cell))
        summary = " ／ ".join("%s %d勝%d敗%s" % (d, r["勝"], r["敗"], ("%d分" % r["分"]) if r["分"] else "")
                              for d, r in sorted(record.items(), key=lambda x: L.DIVISIONS.index(x[0])))
        ev_ids = {ev["id"] for ev, _, _ in games}
        related = related_articles(ctx, events=ev_ids, teams=[t["id"]])
        rel_html = ('<section class="related"><h2>このチームの記事</h2><div class="post-grid">%s</div></section>'
                    % "".join(article_card(a, ctx) for a in related)) if related else ""
        info = [("区分", e(t["kind"]))]
        if t.get("league"):
            lg = ctx["leagues_by_id"][t["league"]]
            info.append(("リーグ", '<a href="{{root}}leagues/%s/">%s</a>' % (lg["id"], e(lg["name"]))))
        if t.get("links"):
            info.append(("公式", "<br>".join(ext_link(x["url"], x["label"]) for x in t["links"])
                         + '<br><small>確認日 %s（%s から確認）</small>' % (e(t.get("checked_at", "")), ext_link(t["links_source"], "確認したページ") if t.get("links_source") else "")))
        if summary:
            info.append(("掲載試合の成績", e(summary)))
        nxt = next(((ev, g, opp) for ev, g, opp in games if ev["status"] == "scheduled" and L.event_when(ev, ctx["today"]) != "finished"), None)
        if nxt:
            ev, g, opp = nxt
            info.insert(0, ("次の試合", '<a href="{{root}}events/%s/">%s %s</a>（%s ・ vs %s）' % (
                ev["id"], e(L.fmt_event_date(ev, with_year=False)), e(event_title(ev, ctx["series"])), e(g["division"]), team_link(opp, ctx))))
        prof = subs_of(ctx, "team_profile", related_team_id=t["id"])
        prof_html = profile_block(prof[0], "チームから") if prof else ""
        team_reports = reports_section([s for s in subs_of(ctx, "report") if s.get("related_team_id") == t["id"] or s.get("related_event_id") in ev_ids][:4], ctx)
        content = """<section class="wrap section page-head">
  <p class="crumbs"><a href="{{root}}teams/">チーム</a> / %s</p>
  <div class="team-title">%s<h1>%s</h1></div>
  TEAMFAV
</section>
<section class="wrap section">
  <dl class="detail narrow">%s</dl>
  TEAMPROFILE
  %s
  <p class="fine">成績は {{site_title}} に掲載している試合だけで数えています。結果は公式の試合結果を確認できたものだけを表示します。選手個人の情報は掲載していません。</p>
  %s
  <p class="fine contrib">チーム関係者の方へ：チーム情報の追加・更新は<a href="{{org_url}}submit/#team" data-track="click_submit_content">こちら</a>から（紹介文・活動拠点・公式サイト・SNS・メンバー募集など）。</p>
  %s
</section>""" % (e(t["kind"]), monogram(t["name"]), e(t["name"]), "".join('<div><dt>%s</dt><dd>%s</dd></div>' % (e(k), v) for k, v in info),
                 ("""<h2 class="group-h">全国大会の試合</h2>
  <div class="table-wrap"><table class="data stack">
    <thead><tr><th>日付</th><th>大会</th><th>区分</th><th>相手</th><th>会場</th><th>結果</th></tr></thead>
    <tbody>%s</tbody>
  </table></div>""" % "".join(rows)) if rows else '<p class="empty">{{site_title}} に掲載している全国大会の試合はまだありません。</p>',
                 standings_block(t, ctx) + rel_html, ad_slot("team-bottom", ctx))
        content = content.replace("TEAMPROFILE", prof_html).replace("TEAMFAV", fav_button(ctx, "team", t["id"], t["name"], "teams/%s/" % t["id"]))
        tcal = '<p class="actions"><a class="btn btn-ghost" href="team.ics" download data-track="add_to_calendar" data-content="%s" data-link-type="ics_team">このチームの試合をカレンダーに追加（.ics）</a></p>' % t["id"] if games and any(L.event_when(ev, ctx["today"]) != "finished" for ev, _, _ in games) else ""
        if games:
            (DIST / "teams" / t["id"]).mkdir(parents=True, exist_ok=True)
            (DIST / "teams" / t["id"] / "team.ics").write_bytes(team_ics(t, games, ctx).encode("utf-8"))
        content = content.replace('<p class="fine">成績は', tcal + '\n  <p class="fine">成績は', 1)
        team_reports = recruit_section(active_recruits(ctx, related_team_id=t["id"]), ctx) + team_reports
        team_reports += cheer_section(subs_of(ctx, "cheer", related_team_id=t["id"]), ctx, t["name"], "teams/%s/" % t["id"])
        content = content.replace('<p class="fine contrib">チーム関係者の方へ', team_reports + '\n  <p class="fine contrib">チーム関係者の方へ', 1)
        page("teams/%s/index.html" % t["id"], "%s｜チーム｜%s" % (t["name"], ctx["site"]["title"]), content, ctx,
             description=C(ctx, "team_description") % (t["name"], t["kind"]), kind="team", nav="teams",
             ld=[breadcrumb_ld(ctx, [("チーム", "teams/"), (t["name"], "teams/%s/" % t["id"])])])


def build_classes(ctx):
    """定期教室・体験会のページ（classes.json がある競技だけ）。大会カレンダーとは混ぜない。"""
    if not ctx["classes"]:
        return
    act = [c for c in ctx["classes"] if class_active(c, ctx)]
    ended = [c for c in ctx["classes"] if not class_active(c, ctx)]
    c0 = ctx["copy"]
    content = """<section class="wrap section page-head">
  <p class="eyebrow">( CLASSES )</p>
  <h1>%s</h1>
  <p class="lead">%s</p>
</section>
<section class="wrap section">
  <div class="note-grid">%s</div>%s
  <p class="fine">掲載しているのは、公式ページで日程が確認できた期間だけです。期間が過ぎた教室は自動で「掲載日程の終了」になり、開催が続くかどうかは公式ページで確認してください。個々の開催日・料金・空き状況は掲載していません。</p>
</section>""" % (e(c0.get("classes_title", "体験会・定期教室")),
                 e(c0.get("classes_lead", "大会とは別に、教室・体験会の案内を掲載しています。")),
                 "".join(class_card(c, ctx) for c in act) or '<p class="empty">いま、公式ページで日程を確認できる教室は掲載していません。</p>',
                 ('<h2 class="group-h">掲載日程が終了した教室</h2><div class="note-grid">%s</div>' % "".join(class_card(c, ctx, True) for c in ended)) if ended else "")
    page("classes/index.html", "%s｜%s" % (c0.get("classes_title", "体験会・定期教室"), ctx["site"]["title"]), content, ctx,
         description=c0.get("classes_description", "定期教室・体験会の案内。"), kind="classes", nav="classes",
         ld=[breadcrumb_ld(ctx, [(c0.get("classes_title", "体験会・定期教室"), "classes/")])])


def build_venues(ctx):
    venues = ctx["venues"]
    if not venues:
        return
    regions = []
    for ev in ctx["events"]:
        r = ctx["venues_by_id"][ev["venue_id"]]["region"]
        if r not in regions:
            regions.append(r)
    for v in venues:   # 大会のない施設の地域も1回だけ足す（重複すると同じ地域の見出しが何度も出る）
        if v["region"] not in regions:
            regions.append(v["region"])
    groups = []
    for r in regions:
        cards = []
        for v in sorted((v for v in venues if v["region"] == r), key=lambda v: v["name"]):
            n = sum(1 for ev in ctx["events"] if ev["venue_id"] == v["id"])
            tags = "".join('<span class="chip">%s</span>' % e(x) for x in facility_tags(v))
            cards.append('<article class="note-card"><h3><a href="{{root}}venues/%s/">%s</a></h3><p>%s ・ 掲載大会 %d</p>%s</article>'
                         % (v["id"], e(v["name"]), e(v.get("area") or v["region"]), n, ('<p class="venue-tags">%s</p>' % tags) if tags else ""))
        groups.append('<h2 class="group-h" id="r-%s">%s</h2><div class="note-grid">%s</div>' % (e(r), e(r), "".join(cards)))
    jump = ('<nav class="region-jump" aria-label="地域へ移動">%s</nav>' % "".join('<a href="#r-%s">%s</a>' % (e(r), e(r)) for r in regions)) if len(regions) > 4 else ""
    content = """<section class="wrap section page-head">
  <p class="eyebrow">( VENUES )</p>
  <h1>VENUESTITLE</h1>
  <p class="lead">%s</p>
</section>
<section class="wrap section">%s%s%s
  <p class="fine contrib">施設・会場の方へ：掲載内容の追加・訂正は<a href="{{org_url}}submit/#venue" data-track="click_submit_content">情報掲載について</a>からお知らせください。</p>
</section>""" % (C(ctx, "venues_lead"), feature_links(ctx, features(ctx)), jump, "".join(groups))
    page("venues/index.html", "%s｜%s" % (VT(ctx), ctx["site"]["title"]), content, ctx, kind="venues", nav="venues",
         description=C(ctx, "venues_description"), ld=[breadcrumb_ld(ctx, [(VT(ctx), "venues/")])])

    for v in venues:
        evs = [ev for ev in ctx["events"] if ev["venue_id"] == v["id"]]
        notes, seen = [], set()
        for ev in evs:
            if ev.get("venue_note") and ev["venue_note"] not in seen:
                seen.add(ev["venue_note"])
                notes.append('<li>%s <small>（<a href="{{root}}events/%s/">%s</a>の公式案内より・確認日 %s）</small></li>' % (
                    e(ev["venue_note"]), ev["id"], e(event_title(ev, ctx["series"])), e(ev["checked_at"])))
        info = [("所在地", e(v.get("area") or "公式案内を確認中です")), ("開催地", e(v["region"]))]
        if v.get("url"):
            info.append(("施設の公式案内", ext_link(v["url"], v["name"])))
        info += facility_rows(v)
        content = """<section class="wrap section page-head">
  <p class="crumbs"><a href="{{root}}venues/">VENUESTITLE</a> / %s</p>
  <div class="venue-head"><h1>%s</h1><div class="venue-art">%s</div></div>
  VENUEFAV
</section>
<section class="wrap section">
  <dl class="detail narrow">%s</dl>
  %s
  VENUECLASSES
  <h2 class="group-h">このVENUEWORDの大会</h2>
  <div class="fixtures">%s</div>
  <p class="fine">会場の設備・交通・駐車場の最新情報は、施設と各大会の公式案内を確認してください。</p>
  NEARBY
  <p class="fine contrib">施設・会場の方へ：掲載内容の追加・訂正は<a href="{{org_url}}submit/#venue" data-track="click_submit_content">情報掲載について</a>からお知らせください。</p>
  %s
</section>""" % (e(v["region"]), e(v["name"]), illust(ctx["copy"]["venue_illust"]) if ctx["copy"].get("venue_illust") else "", "".join('<div><dt>%s</dt><dd>%s</dd></div>' % (e(k), x) for k, x in info),
                 ('<h2 class="group-h">アクセス・来場の注意</h2><ul class="plain">%s</ul>' % "".join(notes)) if notes else "",
                 "\n".join(fixture(ev, ctx) for ev in evs) or ('<p class="empty">%s</p>' % e(ctx["copy"].get("venue_no_events", "この会場で開かれる大会は、いま掲載していません。"))),
                 ad_slot("venue-bottom", ctx))
        vcl = [x for x in ctx["classes"] if x.get("venue_id") == v["id"]]
        content = content.replace("VENUECLASSES", ('<h2 class="group-h">この施設で開かれている教室</h2><div class="note-grid">%s</div>' % "".join(
            class_card(x, ctx, not class_active(x, ctx)) for x in vcl)) if vcl else "")
        content = content.replace("VENUEFAV", fav_button(ctx, "venue", v["id"], v["name"], "venues/%s/" % v["id"]))
        vrep = [x for x in subs_of(ctx, "report") if x.get("related_venue_id") == v["id"]][:4]
        content = content.replace("NEARBY", recruit_section(active_recruits(ctx, related_venue_id=v["id"]), ctx)
                                  + reports_section(vrep, ctx, "施設体験レポート") + "NEARBY", 1)
        vprof = subs_of(ctx, "venue_profile", related_venue_id=v["id"])
        content = content.replace("NEARBY", (profile_block(vprof[0], "施設から") if vprof else "") + "NEARBY", 1)
        near = [x for x in venues if x["region"] == v["region"] and x["id"] != v["id"]][:6]
        content = content.replace("NEARBY", ('<section class="related"><h2>%sのほかのVENUEWORD</h2><ul class="plain near-list">%s</ul></section>' % (
            e(v["region"]), "".join('<li><a href="{{root}}venues/%s/">%s</a> <small>%s</small></li>' % (x["id"], e(x["name"]), e(x.get("area") or "")) for x in near))) if near else "")
        page("venues/%s/index.html" % v["id"], "%s｜%s｜%s" % (v["name"], VT(ctx), ctx["site"]["title"]), content, ctx,
             description=C(ctx, "venue_description") % (v["name"], v.get("area") or v["region"]),
             kind="venue", nav="venues", ld=[breadcrumb_ld(ctx, [(VT(ctx), "venues/"), (v["name"], "venues/%s/" % v["id"])])])


def standings_table(lg, ctx, highlight=None):
    cols = L.SPORT["standings_columns"]
    head = "".join("<th>%s</th>" % e(c["label"]) for c in cols)
    body = "".join('<tr%s><td>%s</td><td>%s</td>%s</tr>' % (
        ' class="is-team"' if r["team"] == highlight else "", e(str(r["rank"])), team_link(r["team"], ctx),
        "".join("<td>%s</td>" % e(str(r.get(c["key"], "–"))) for c in cols)) for r in lg.get("standings", []))
    return '<div class="table-wrap"><table class="data standings"><thead><tr><th>順位</th><th>チーム</th>%s</tr></thead><tbody>%s</tbody></table></div>' % (head, body)


def standings_block(team, ctx):
    """チームページに所属リーグの順位表を出す（公式発表の数字のみ）。"""
    lgs = [lg for lg in ctx["leagues"] if any(r["team"] == team["id"] for r in lg.get("standings", []))]
    out = []
    for lg in lgs:
        out.append('<h2 class="group-h">%s</h2>%s<p class="fine">出典: %s ・ 確認日 %s ・ <a href="{{root}}leagues/%s/">順位表のページ</a></p>' % (
            e(lg["name"]), standings_table(lg, ctx, team["id"]),
            " ".join(ext_link(x["url"], x["label"]) for x in lg["sources"]), e(lg["checked_at"]), lg["id"]))
    return "".join(out)


def build_leagues(ctx):
    """リーグ順位表。公式に公表された順位・数字だけを載せる（計算しない）。データがなければページを作らない。"""
    leagues = ctx["leagues"]
    if not leagues:
        return
    groups = []
    for cat in L.CATEGORIES:
        lgs = [lg for lg in leagues if lg["category"] == cat]
        if not lgs:
            continue
        cards = "".join('<article class="note-card league-card"><p class="meta">%s ・ %s</p><h3><a href="{{root}}leagues/%s/">%s</a></h3><p>1位 %s ・ %s 更新</p></article>' % (
            e(lg["region"]), e(lg["division"]), lg["id"], e(lg["name"]),
            e(ctx["teams_by_id"][lg["standings"][0]["team"]]["name"]) if lg["standings"] else "—", e(lg.get("as_of", lg["checked_at"]))) for lg in lgs)
        groups.append('<h2 class="group-h">%s</h2><div class="note-grid">%s</div>' % (e(cat), cards))
    content = """<section class="wrap section page-head"><p class="eyebrow">( STANDINGS )</p><h1>リーグ順位</h1>
  <p class="lead">LEAGUESLEAD</p></section>
<section class="wrap section">%s
  <p class="fine">順位・勝ち点などの数字は公式の星取表のとおりで、{{site_title}} では計算していません。リーグ戦の後に行われるプレーオフや入れ替え戦の結果は含みません。</p>
</section>""" % "".join(groups)
    content = content.replace("LEAGUESLEAD", C(ctx, "leagues_lead"))
    page("leagues/index.html", "リーグ順位｜%s" % ctx["site"]["title"], content, ctx, kind="leagues",
         description=C(ctx, "leagues_description"), nav="leagues")
    for lg in leagues:
        content = """<section class="wrap section page-head"><p class="crumbs"><a href="{{root}}leagues/">リーグ順位</a> / %s</p>
  <h1>%s</h1><p class="lead">%s ・ %s ・ %s</p></section>
<section class="wrap section">
  %s
  <p class="fine">公式の星取表（%s 更新）時点の順位です。出典: %s ・ 確認日 %s。数字は公式発表のとおりで、{{site_title}} では計算していません。プレーオフ・入れ替え戦の結果は含みません。</p>
  %s
</section>""" % (e(lg["region"]), e(lg["name"]), e(lg["category"]), e(lg["division"]), e(lg.get("season", "")), standings_table(lg, ctx), e(lg.get("as_of", "")),
                 " ".join(ext_link(s["url"], s["label"]) for s in lg["sources"]), e(lg["checked_at"]),
                 (lambda rel: ('<section class="related"><h2>このリーグの記事</h2><div class="post-grid">%s</div></section>' % "".join(article_card(a, ctx) for a in rel)) if rel else "")(
                     related_articles(ctx, leagues=[lg["id"]])))
        page("leagues/%s/index.html" % lg["id"], "%s｜リーグ順位｜%s" % (lg["name"], ctx["site"]["title"]), content, ctx,
             description="%sの順位表（公式発表）。" % lg["name"], kind="league", nav="leagues")


def latest_results(ctx, limit=4):
    """結果が掲載された試合を新しい順に。"""
    out = [(ev, g) for ev in ctx["events"] for g in ev.get("games", []) if L.game_result(g)]
    out.sort(key=lambda x: x[0]["date"], reverse=True)
    return out[:limit]


def sources_section(sources):
    """記事の「出典」。先頭の HTML コメントに書いた公式ページの名前・URL・確認日だけを出す（メモの部分は出さない）。"""
    if not sources:
        return ""
    return '<section class="related article-sources"><h2>出典</h2><ul class="plain">%s</ul></section>' % "".join(
        '<li><a href="%s" rel="noopener" target="_blank">%s</a> <small>確認 %s</small></li>' % (e(x["url"]), e(x["name"]), e(x["checked_at"]))
        for x in sources)


def build_notes(ctx):
    arts = ctx["articles"]
    types = [k for k in L.ARTICLE_TYPES if any(a.get("type", "memo") == k for a in arts)]
    chips = '<button type="button" data-type-filter="" aria-pressed="true">すべて</button>' + "".join(
        '<button type="button" data-type-filter="%s" aria-pressed="false">%s</button>' % (k, e(L.ARTICLE_TYPES[k]["label"])) for k in types)
    items = "\n".join(article_card(a, ctx, "post-card is-lead" if i == 0 else "post-card") for i, a in enumerate(arts)) \
        or '<div class="empty">記事は準備中です。いまは<a href="{{root}}calendar/">%s</a>と<a href="{{root}}guide/">%s</a>をご覧ください。</div>' % (
            e(ctx["copy"].get("calendar_title", "大会日程")), e(C(ctx, "guide_title")))
    content = """<section class="wrap section page-head">
  <p class="eyebrow">( STORIES )</p>
  <h1>記事</h1>
  <p class="lead">%s</p>
</section>
<section class="wrap section">
  <div class="tabs type-tabs" role="group" aria-label="記事の種類">%s</div>
  <div class="post-grid" id="posts">%s</div>
  <p class="fine ai-note">「AI×編集部」の記事は、公式発表から確認した大会データや、公式サイトで確かめた情報をもとにAIが下書きし、編集部が承認したものだけを公開しています。取材にもとづく記事ではありません。<a href="{{org_url}}editorial/">編集方針・AIの利用</a></p>
</section>""" % (ctx["copy"].get("notes_lead", NOTES_LEAD), chips if len(types) > 1 else "", items)
    page("notes/index.html", "記事｜%s" % ctx["site"]["title"], content, ctx, kind="notes", nav="notes",
         description=C(ctx, "notes_description"), noindex=not arts)
    for a in arts:
        t = type_of(a)
        body = render_markdown(a["_body"], ctx)
        sources = L.article_sources(a)
        updated = a.get("updated") if a.get("updated", "") > a["date"] else ""
        evs = [ctx["events_by_id"][i] for i in a["events"]]
        lgs = [ctx["leagues_by_id"][i] for i in a.get("leagues", [])]
        evlist = "".join('<li><a href="{{root}}events/%s/">%s（%s）</a></li>' % (
            ev["id"], e(event_title(ev, ctx["series"])), e(L.fmt_event_date(ev, with_year=False))) for ev in evs)
        evlist += "".join('<li><a href="{{root}}leagues/%s/">%s</a></li>' % (lg["id"], e(lg["name"])) for lg in lgs)
        draft = '<p class="status-note postponed">下書きプレビュー（公開版には含まれません）</p>' if a["status"] == "draft" else ""
        author = "{{site_title}} 編集部" if a.get("author") not in ("ai", "ai-guide") else "AI下書き・{{site_title}} 編集部承認"
        disclosure = ""
        if a.get("author") == "ai":
            disclosure = '<aside class="ai-disclosure"><b>この記事のつくり方</b><p>{{site_title}} の大会データ（公式発表から編集部が確認した日程・対戦・スコア・順位表）だけを材料にAIが下書きし、編集部が承認して公開しました（承認日 %s）。取材にもとづく記事ではなく、試合内容の描写や選手個人の情報は含みません。本文のスコアと2桁以上の数字は、公開の処理の中で大会データと自動で照合しています。<a href="{{org_url}}editorial/">編集方針・AIの利用</a></p></aside>' % e(a.get("reviewed_at", ""))
        elif a.get("author") == "ai-guide":
            disclosure = '<aside class="ai-disclosure"><b>この記事のつくり方</b><p>競技団体や施設などの公式サイトで確かめた情報をもとにAIが下書きし、編集部が内容を確認して公開しました（承認日 %s）。取材にもとづく記事ではありません。もとにしたページは「出典」に載せています。<a href="{{org_url}}editorial/">編集方針・AIの利用</a></p></aside>' % e(a.get("reviewed_at", ""))
        rel = related_articles(ctx, events=a["events"], teams=a.get("teams", []), leagues=a.get("leagues", []), exclude=a, limit=4)
        if len(rel) < 4:   # 関連が少ないときは同じ種類の記事、次に新しい記事で埋める
            rel += [x for x in ctx["articles"] if x is not a and x not in rel and x.get("type") == a.get("type")]
            rel += [x for x in ctx["articles"] if x is not a and x not in rel]
            rel = rel[:4]
        rel_html = ('<section class="side-box side-related"><h2>関連する記事</h2><ul class="side-posts">%s</ul></section>' % "".join(side_post(x, ctx) for x in rel)) if rel else ""
        content = """<div class="read-progress" aria-hidden="true"></div>
<div class="wrap section article-layout">
<article class="article">
  <header class="article-head">
    <p class="crumbs"><a href="{{root}}notes/">記事</a> / %s</p>
    %s
    <p class="pc-meta"><span class="chip">%s</span>%s</p>
    <h1>%s</h1>
    <p class="byline"><time datetime="%s">%s</time> 公開%s · %s</p>
    %s
  </header>
  <div class="article-body">
    <p class="lead">%s</p>
    <div class="prose">%s</div>
    %s
    %s
    SHAREBAR
    <section class="related"><h2>この記事のデータ</h2><ul class="plain">%s</ul>
    <p class="fine">記事内の日程・会場・時刻・チケット・配信・スコア・順位は大会データ（各大会ページ・順位表）から表示しています。</p></section>
    %s
  </div>
</article>
<aside class="article-side" aria-label="広告と関連する記事">
  %s
  %s
</aside>
</div>""" % (e(t["label"]), draft, e(t["label"]), ai_badge(a), e(a["title"]), a["date"], e(L.fmt_date(a["date"])),
                 (' · <time datetime="%s">%s</time> 更新' % (updated, e(L.fmt_date(updated)))) if updated else "", e(author),
                 cover(a, "article-cover"), e(a.get("summary", "")), body, sources_section(sources), disclosure, evlist, comment_section(ctx, a), ad_slot("article-side", ctx), rel_html)
        art_ld = {"@context": "https://schema.org", "@type": "Article", "headline": a["title"], "datePublished": a["date"],
                  "image": [abs_url(ctx, cover_image(a))],
                  "author": {"@type": "Organization", "name": "%s 編集部" % ctx["site"]["title"]},
                  "publisher": {"@type": "Organization", "name": ctx["site"]["operator"]}, "mainEntityOfPage": abs_url(ctx, "notes/%s/" % a["slug"])}
        if a.get("summary"):
            art_ld["description"] = a["summary"]
        art_ld["dateModified"] = updated or a["date"]
        if sources:
            art_ld["citation"] = [x["url"] for x in sources]
        page("notes/%s/index.html" % a["slug"], "%s｜%s" % (a["title"], ctx["site"]["title"]), content, ctx,
             description=a.get("summary"), kind="article", nav="notes", og_type="article",
             image=a.get("image") or (a.get("status") == "published" and og_image(
                 ctx, "static/og/note-%s.jpg" % a["slug"], type_of(a)["label"], a["title"], L.fmt_date(a["date"]))) or cover_image(a),
             ld=[art_ld, breadcrumb_ld(ctx, [("記事", "notes/"), (a["title"], "notes/%s/" % a["slug"])])])


def build_guide(ctx):
    content = guide_html(ctx)
    page("guide/index.html", "%s｜%s" % (C(ctx, "guide_title"), ctx["site"]["title"]), content, ctx, kind="guide", nav="guide",
         description=C(ctx, "guide_description"))


def build_rules(ctx):
    """ルール解説（sports/<slug>/rules.html）。公式の競技規則の要点を編集部がまとめたもの。ファイルがなければ作らない。"""
    path = ROOT / "rules.html"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8").rstrip("\n")
    text = re.sub(r"\{\{ad:([\w-]+)\}\}", lambda m: ad_inline(m.group(1), ctx), text)
    text = re.sub(r"\{\{illust:([\w.-]+)\}\}", lambda m: illust(m.group(1)), text)
    name = ctx["site"]["sport_name"]
    page("rules/index.html", "%sのルール｜%s" % (name, ctx["site"]["title"]), text, ctx, kind="rules", nav="rules",
         description=ctx["copy"].get("rules_description", "%sのルールを、公式の競技規則をもとにわかりやすく解説します。" % name),
         ld=[breadcrumb_ld(ctx, [("ルール", "rules/")])])


def features(ctx):
    """特集ページ（copy.json の features。1ページ＝競技フォルダの HTML 1つ）。"""
    return ctx["copy"].get("features", [])


def feature_links(ctx, items, heading="特集"):
    """大会ページ・施設一覧に置く、特集ページへの案内。"""
    return "".join('<section class="related guide-link"><h2>%s</h2><p>%s</p><a class="btn btn-ghost" href="{{root}}%s/" data-track="click_related_content">%s</a></section>' % (
        e(heading), e(f["summary"]), e(f["slug"]), e(f["name"])) for f in items)


def feature_table(vs):
    """体験の案内がある施設の表。施設のデータ（venues[].facility）から作る。"""
    mark = lambda v: '<span class="yes">あり</span>' if v is True else '<span class="unk">–</span>'
    rows = []
    for v in vs:
        f = v["facility"]
        src = next((x for x in f["sources"] if "体験" in x["label"]), f["sources"][0])
        rows.append('<tr><td data-label="施設"><a href="{{root}}venues/%s/">%s</a></td><td data-label="所在地">%s</td><td data-label="レッスン">%s</td><td data-label="レンタル">%s</td>'
                    '<td data-label="公式"><span>%s<br>%s</span></td><td data-label="確認日">%s</td></tr>' % (
                        v["id"], e(v["name"]), e(v.get("area") or v["region"]), mark(f.get("lessons")), mark(f.get("rental")),
                        ext_link(src["url"], "体験の案内"), ext_link(v["url"], "公式サイト"), e(f["checked_at"])))
    return ('<div class="table-wrap"><table class="data stack"><thead><tr><th>施設</th><th>所在地</th><th>レッスン</th><th>レンタル</th><th>公式の案内</th><th>確認日</th></tr></thead>'
            '<tbody>%s</tbody></table></div>') % "".join(rows)


def build_features(ctx):
    for f in features(ctx):
        ev = ctx["events_by_id"][f["event"]]
        order = f.get("venue_order", [])
        vs = [v for v in ctx["venues"] if (v.get("facility") or {}).get("trial")]
        vs.sort(key=lambda v: order.index(v["id"]) if v["id"] in order else len(order))
        values = {"event_date": e(L.fmt_event_date(ev)), "event_venue": e(vname(ev, ctx)), "event_checked": e(ev["checked_at"]),
                  "trial_count": str(len(vs)), "trial_names": e("、".join(v["name"] for v in vs)), "trial_table": feature_table(vs)}
        text = (ROOT / f["file"]).read_text(encoding="utf-8").rstrip("\n")
        for k, v in values.items():
            text = text.replace("{{%s}}" % k, v)
        desc = f["description"].format(event_date=L.fmt_event_date(ev), event_venue=vname(ev, ctx), trial_count=len(vs))
        path = f["slug"] + "/"
        page(path + "index.html", "%s｜%s" % (f["title"], ctx["site"]["title"]), text, ctx, kind="feature", description=desc, image=f["image"],
             ld=[breadcrumb_ld(ctx, [(f["name"], path)])])


def recruit_card(s, ctx):
    f = s.get("fields", {})
    rows = [("団体", e(f["organizer"])), ("地域", e(f["region"] + (" " + f["area"] if f.get("area") else "")))]
    for key, label in (("schedule", "活動日時"), ("target", "対象"), ("fee", "費用")):
        if f.get(key):
            rows.append((label, e(f[key])))
    if "beginner_ok" in f:
        rows.append(("初心者", yesno(f["beginner_ok"], "歓迎", "経験者向け")))
    t = ctx["teams_by_id"].get(s.get("related_team_id"))
    v = ctx["venues_by_id"].get(s.get("related_venue_id"))
    if t:
        rows.append(("チーム", team_link(t["id"], ctx)))
    if v:
        rows.append(("施設", '<a href="{{root}}venues/%s/">%s</a>' % (v["id"], e(v["name"]))))
    return """<article class="recruit-card" id="r-%s">
  <p class="pc-meta">%s<span class="chip">%s</span></p>
  <h3>%s</h3>
  <dl class="detail">%s</dl>
  <div class="prose">%s</div>
  <p class="actions"><a class="btn" href="%s" rel="noopener" target="_blank" data-track="click_official_link" data-content="%s" data-link-type="recruit">募集の案内・問い合わせ</a></p>
  <p class="fine">掲載 %s ・ 掲載期限 %s</p>
</article>""" % (s["submission_id"], provider_chip(L.submission_provider(s)), e(f["kind"]), e(s["title"]),
                 "".join('<div><dt>%s</dt><dd>%s</dd></div>' % (e(k), x) for k, x in rows), paras(s["body"]),
                 e(f["contact_url"]), s["submission_id"], e(L.fmt_date(s["published_at"])), e(L.fmt_date(f["expires"])))


def recruit_section(items, ctx):
    if not items:
        return ""
    return '<section class="related" id="recruit"><h2>メンバー・練習会の募集</h2><div class="recruit-grid">%s</div><p class="fine">募集の内容は、募集する団体から提供いただいた情報です。参加の条件・連絡先は募集の案内で確認してください。</p></section>' % "".join(recruit_card(x, ctx) for x in items)


def build_recruit(ctx):
    """メンバー・練習会の募集（掲載期限内のもの）。なければページを作らない。"""
    items = active_recruits(ctx)
    if not items:
        return
    content = """<section class="wrap section page-head">
  <p class="eyebrow">( JOIN A TEAM )</p>
  <h1>メンバー・練習会の募集</h1>
  <p class="lead">チーム・クラブ・施設から届いた、メンバーと練習会の参加者の募集です。編集部が募集の案内ページを確認して掲載しています。</p>
</section>
<section class="wrap section">
  <div class="recruit-grid">%s</div>
  <p class="fine">募集は掲載期限を過ぎると表示しません。参加の条件・費用・連絡先は、かならず募集の案内ページで確認してください。{{site_title}} は参加の申込や連絡の仲介をしていません。</p>
  <p class="actions"><a class="btn" href="{{org_url}}submit/#recruit" data-track="click_submit_content">募集を掲載する</a></p>
</section>""" % "".join(recruit_card(x, ctx) for x in items)
    page("recruit/index.html", "メンバー・練習会の募集｜%s" % ctx["site"]["title"], content, ctx, kind="recruit", nav="recruit",
         description="%sのメンバー・練習会の参加者の募集（チーム・クラブ・施設から）。" % ctx["site"]["sport_name"],
         ld=[breadcrumb_ld(ctx, [("メンバー募集", "recruit/")])])


def gl_points(rec, sex, equipment, lift, bodyweight, result):
    """IPF GL ポイント（IPF の公式文書のとおり：係数を小数6桁に丸め、結果を掛けて小数6桁に丸める）。計算できなければ None。"""
    from decimal import Decimal, ROUND_HALF_UP
    import math
    try:
        a, b, c = rec["gl"][sex][equipment][lift]
    except KeyError:
        return None
    if bodyweight is None or bodyweight < rec.get("gl_min_bodyweight", {}).get(sex, 0) or not result:
        return None
    coef = Decimal(str(100 / (a - b * math.exp(-c * bodyweight)))).quantize(Decimal("0.000001"), ROUND_HALF_UP)
    return (coef * Decimal(str(result))).quantize(Decimal("0.001"), ROUND_HALF_UP)


def build_records(ctx):
    """記録（sport.json の records がある競技）：公式記録への案内と、読者の自己ベスト（自己申告記録）のデータベース。"""
    rec = L.records_config()
    if not rec:
        return
    pbs = sorted(subs_of(ctx, "personal_best"), key=lambda s: (rec["lifts"].index(s["fields"]["lift"]), -L.num(s["fields"]["weight_kg"]), s["submission_id"]))
    rows = []
    for s in pbs:
        f = s["fields"]
        bw = L.num(f.get("bodyweight_kg"))
        glp = gl_points(rec, f["sex"], f["equipment"], f["lift"], bw, L.num(f["weight_kg"])) if f["lift"] in ("トータル", "ベンチプレス") else None
        ev = ctx["events_by_id"].get(s.get("related_event_id"))
        where = f["setting"] + ((' <a href="{{root}}events/%s/">%s</a>' % (ev["id"], e(event_title(ev, ctx["series"])))) if ev else "")
        rows.append('<tr data-lift="%s" data-sex="%s" data-equipment="%s"><td data-label="種目">%s</td><td data-label="記録"><b>%s kg</b></td><td data-label="区分">%s ・ %s%s</td>'
                    '<td data-label="体重">%s</td><td data-label="GL（参考）">%s</td><td data-label="達成日"><time datetime="%s">%s</time></td><td data-label="場面">%s</td><td data-label="表示名">%s%s</td></tr>' % (
                        e(f["lift"]), e(f["sex"]), e(f["equipment"]), e(f["lift"]), e(("%g" % L.num(f["weight_kg"]))), e(f["sex"]), e(f["equipment"]),
                        (" ・ " + e(f["weight_class"])) if f.get("weight_class") else "", ("%g kg" % bw) if bw else "–", glp if glp is not None else "–",
                        f["achieved_on"], e(L.fmt_date(f["achieved_on"])), where, e(s["author_display_name"]),
                        ('<small class="pb-note">%s</small>' % e(s["body"])) if s.get("body") else ""))
    sel = lambda name, label, opts: '<label>%s<select data-rec-filter="%s"><option value="">すべて</option>%s</select></label>' % (
        label, name, "".join('<option>%s</option>' % e(o) for o in opts))
    table = ("""<div class="rec-filters">%s%s%s<span class="rec-count" aria-live="polite"></span></div>
  <div class="table-wrap"><table class="data stack rec-table">
    <thead><tr><th>種目</th><th>記録</th><th>区分</th><th>体重</th><th>GL（参考）</th><th>達成日</th><th>場面</th><th>表示名</th></tr></thead>
    <tbody>%s</tbody>
  </table></div>""" % (sel("lift", "種目", rec["lifts"]), sel("sex", "男女", L.PB_SEXES), sel("equipment", "用具", L.PB_EQUIPMENT), "".join(rows))) if rows else \
        '<p class="empty">まだ自己ベストの報告はありません。最初の記録を報告してみませんか。</p>'
    gs = rec["gl_source"]
    content = """<section class="wrap section page-head">
  <p class="eyebrow">( RECORDS )</p>
  <h1>記録</h1>
  <p class="lead">公式の記録は競技団体の発表で確認できます。このページの「みんなの自己ベスト」は、読者の自己申告の記録です。公式記録とは別のものとして掲載しています。</p>
</section>
<section class="wrap section">
  <h2 class="group-h">公式の記録</h2>
  <ul class="plain">%s</ul>
  <p class="fine">日本記録・ランキングは、競技団体が公開している最新の資料をご覧ください（{{site_title}} では転載していません。確認日 %s）。</p>
  <h2 class="group-h">みんなの自己ベスト %s</h2>
  <p>読者から報告いただいた自己ベストです。表示名はニックネームです。</p>
  %s
  <p class="fine">自己申告の記録で、公式の記録ではありません。編集部は記録が正しいかどうかを確かめていません（審判・計量の有無も、報告した人によります）。GL は IPF GL ポイント（<a href="%s" rel="noopener" target="_blank">%s</a>の係数で計算した参考値）で、トータルとベンチプレスだけに付けています。ベンチプレスの GL は、ベンチプレス単独の大会の係数です。</p>
  <p class="actions"><a class="btn" href="{{org_url}}submit/#pb" data-track="click_submit_content">自己ベストを報告する</a><a class="btn btn-ghost" href="{{root}}tools/gl/">GL ポイントを計算する</a></p>
</section>""" % ("".join('<li>%s</li>' % ext_link(x["url"], x["label"]) for x in rec["official"]), e(rec.get("official_checked_at", "")),
                 provider_chip("self"), table, e(gs["doc_url"]), e(gs["doc_label"]))
    page("records/index.html", "記録・みんなの自己ベスト｜%s" % ctx["site"]["title"], content, ctx, kind="records", nav="records",
         description="%sの公式記録の案内と、読者の自己ベスト（自己申告記録）。" % ctx["site"]["sport_name"], noindex=not rows,
         ld=[breadcrumb_ld(ctx, [("記録", "records/")])])


def tool_gl(ctx, tool):
    rec = L.records_config()
    gs = rec["gl_source"]
    data = json.dumps({"gl": rec["gl"], "min": rec.get("gl_min_bodyweight", {})}, ensure_ascii=False).replace("</", "<\\/")
    radios = lambda name, opts: "".join('<label><input type="radio" name="%s" value="%s"%s> %s</label>' % (name, e(o), " checked" if i == 0 else "", e(o)) for i, o in enumerate(opts))
    return """<form class="tool-form gl-calc" data-gl-calc onsubmit="return false">
  <fieldset><legend>男女</legend>%s</fieldset>
  <fieldset><legend>用具</legend>%s</fieldset>
  <fieldset><legend>種目</legend><label><input type="radio" name="lift" value="トータル" checked> 3種目（トータル）</label><label><input type="radio" name="lift" value="ベンチプレス"> ベンチプレス（単独の大会）</label></fieldset>
  <label class="tool-num">体重（kg）<input type="number" name="bw" inputmode="decimal" min="0" step="0.01" placeholder="例 74.5"></label>
  <label class="tool-num">記録（kg）<input type="number" name="result" inputmode="decimal" min="0" step="0.5" placeholder="例 500"></label>
  <output class="gl-out" aria-live="polite"><span class="gl-label">IPF GL ポイント</span><b data-gl-points>–</b><small data-gl-coef></small></output>
</form>
<script type="application/json" id="gl-data">%s</script>
<div class="prose tool-notes">
  <h2>計算のしかた</h2>
  <p>IPF（国際パワーリフティング連盟）が公開している IPF GL Formula で計算します。GL ポイント＝記録×係数、係数＝100÷(A−B×e<sup>−C×体重</sup>)です。A・B・C は男女・用具・種目ごとの定数で、IPF の文書の表のとおりです。係数は小数6桁に丸めてから記録に掛けます。体重は男子 %skg 以上、女子 %skg 以上が対象です。</p>
  <p>使っている係数は、IPF の公式ページ（<a href="%s" rel="noopener" target="_blank">%s</a>）に掲載されている「<a href="%s" rel="noopener" target="_blank">%s</a>」の値です。この文書には適用期間として %s と書かれています（確認 %s）。大会の公式の得点・順位は、各大会の公式の結果で確認してください。</p>
  <p>ここで計算した数字は、端末の中だけで計算しています（入力した体重・記録は送信しません）。</p>
</div>""" % (radios("sex", L.PB_SEXES), radios("equipment", L.PB_EQUIPMENT), data, rec["gl_min_bodyweight"]["男子"], rec["gl_min_bodyweight"]["女子"],
             e(gs["url"]), e(gs["label"]), e(gs["doc_url"]), e(gs["doc_label"]), e(gs["period"]), e(gs["checked_at"]))


def tool_checklist(ctx, tool):
    items = "".join('<li><label><input type="checkbox" data-check="%d"> %s</label></li>' % (i, e(x)) for i, x in enumerate(tool["items"]))
    return """<div class="checklist" data-checklist="%s:%s">
  <ul class="check-items">%s</ul>
  <p class="actions"><button type="button" class="btn btn-ghost" data-check-reset>チェックをすべて外す</button></p>
  <p class="fine">チェックした状態は、この端末のブラウザにだけ保存します（送信しません）。大会ごとの持ち物・注意は、かならず大会の公式案内（要項）で確認してください。</p>
</div>""" % (L.SPORT_SLUG, e(tool["id"]), items)


def tool_venue_compare(ctx, tool):
    vs = [v for v in ctx["venues"] if v.get("facility")]
    regions = []
    for v in vs:
        if v["region"] not in regions:
            regions.append(v["region"])
    mark = lambda f, k: '<span class="yes">あり</span>' if f.get(k) is True else '<span class="unk">–</span>'
    rows = "".join('<tr data-region="%s" data-lessons="%d" data-trial="%d" data-rental="%d"><td data-label="施設"><a href="{{root}}venues/%s/">%s</a></td><td data-label="所在地">%s</td>'
                   '<td data-label="屋内・屋外">%s</td><td data-label="レッスン">%s</td><td data-label="体験会">%s</td><td data-label="レンタル">%s</td><td data-label="予約">%s</td><td data-label="確認日">%s</td></tr>' % (
                       e(v["region"]), v["facility"].get("lessons") is True, v["facility"].get("trial") is True, v["facility"].get("rental") is True,
                       v["id"], e(v["name"]), e(v.get("area") or v["region"]), e(v["facility"].get("indoor", "–")),
                       mark(v["facility"], "lessons"), mark(v["facility"], "trial"), mark(v["facility"], "rental"),
                       ext_link(v["facility"]["booking_url"], "予約ページ") if v["facility"].get("booking_url") else "–", e(v["facility"].get("checked_at", "")))
                   for v in sorted(vs, key=lambda v: (regions.index(v["region"]), v["name"])))
    return """<div class="cmp-filters" data-compare>
  <label>地域<select data-cmp="region"><option value="">すべて</option>%s</select></label>
  <label><input type="checkbox" data-cmp="lessons"> 初心者向けレッスンあり</label>
  <label><input type="checkbox" data-cmp="trial"> 体験会あり</label>
  <label><input type="checkbox" data-cmp="rental"> レンタル用具あり</label>
  <span class="rec-count" aria-live="polite"></span>
</div>
<div class="table-wrap"><table class="data stack cmp-table">
  <thead><tr><th>施設</th><th>所在地</th><th>屋内・屋外</th><th>レッスン</th><th>体験会</th><th>レンタル</th><th>予約</th><th>確認日</th></tr></thead>
  <tbody>%s</tbody>
</table></div>
<p class="fine">各施設の公式サイトで確認できた項目だけを「あり」と表示しています。「–」は公式サイトで確認できていない項目で、「ない」という意味ではありません。料金・空き状況・最新の内容は、施設の公式サイトで確認してください。施設の情報がまだない施設は、この表に入っていません（<a href="{{root}}venues/">一覧</a>）。</p>""" % (
        "".join('<option>%s</option>' % e(r) for r in regions), rows)


def tool_team_calendar(ctx, tool):
    teams = []
    for t in ctx["teams"]:
        games = [x for x in team_games(t["id"], ctx) if L.event_when(x[0], ctx["today"]) != "finished" and x[0]["status"] == "scheduled"]
        if games:
            teams.append((t, games))
    if not teams:
        return '<p class="empty">いま掲載している、これからの試合はありません。</p>'
    rows = "".join('<li><a href="{{root}}teams/%s/">%s</a> <small>これからの試合 %d ・ 次は %s</small> <a class="pill-link" href="{{root}}teams/%s/team.ics" download data-track="add_to_calendar" data-content="%s" data-link-type="ics_team">カレンダーに追加（.ics）</a></li>' % (
        t["id"], e(t["name"]), len(g), e(L.fmt_event_date(g[0][0], with_year=False)), t["id"], t["id"]) for t, g in teams)
    return """<ul class="plain team-cal">%s</ul>
<p class="fine">.ics ファイルを開くと、そのチームの試合（{{site_title}} に掲載している全国大会の試合）をまとめてカレンダーに登録できます。ファイルはダウンロードした時点の内容です。日程の変更は大会ページと公式発表で確認してください。</p>""" % rows


TOOL_KINDS = {"gl_calc": tool_gl, "checklist": tool_checklist, "venue_compare": tool_venue_compare, "team_calendar": tool_team_calendar}


def build_tools(ctx):
    """競技別の実用ツール（copy.json の tools）。/tools/ に一覧、/tools/<id>/ に各ツール。"""
    tools = ctx["copy"].get("tools", [])
    if not tools:
        return
    cards = "".join('<article class="note-card"><h3><a href="{{root}}tools/%s/">%s</a></h3><p>%s</p></article>' % (t["id"], e(t["title"]), e(t["lead"])) for t in tools)
    page("tools/index.html", "ツール｜%s" % ctx["site"]["title"], """<section class="wrap section page-head">
  <p class="eyebrow">( TOOLS )</p>
  <h1>ツール</h1>
  <p class="lead">%sをする人・観る人のための、ちょっと便利な道具です。</p>
</section>
<section class="wrap section"><div class="note-grid">%s</div></section>""" % (e(ctx["site"]["sport_name"]), cards), ctx, kind="tools", nav="tools",
         description="%sの実用ツール：%s" % (ctx["site"]["sport_name"], "、".join(t["title"] for t in tools)), ld=[breadcrumb_ld(ctx, [("ツール", "tools/")])])
    for t in tools:
        body = TOOL_KINDS[t["kind"]](ctx, t)
        content = """<section class="wrap section page-head">
  <p class="crumbs"><a href="{{root}}tools/">ツール</a> / %s</p>
  <h1>%s</h1>
  <p class="lead">%s</p>
</section>
<section class="wrap section">%s</section>""" % (e(t["title"]), e(t["title"]), e(t["lead"]), body)
        page("tools/%s/index.html" % t["id"], "%s｜%s" % (t["title"], ctx["site"]["title"]), content, ctx, kind="tool", nav="tools",
             description=t["lead"], ld=[breadcrumb_ld(ctx, [("ツール", "tools/"), (t["title"], "tools/%s/" % t["id"])])])


def build_404(ctx):
    content = """<section class="wrap section page-head"><h1>ページが見つかりません</h1>
<p class="lead">URLが変わったか、削除された可能性があります。</p>
<div class="actions"><a class="btn" href="{{root}}calendar/">大会日程へ</a><a class="btn btn-ghost" href="{{root}}">トップへ</a></div></section>"""
    page("404.html", "ページが見つかりません｜%s" % ctx["site"]["title"], content, ctx, kind="404")


def build_data_json(ctx):
    """site.js と外部連携用に、公開中の大会データを書き出す。"""
    data = [dict({k: ev[k] for k in ("id", "category", "round", "date", "region", "venue_id", "status", "checked_at")},
                 venue=vname(ev, ctx)) for ev in ctx["events"]]
    (DIST / "events.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def feed_items(ctx):
    """全サイトの /feed.json（X への自動投稿などの外部連携用）に載せる、この競技の掲載アイテム。
    published_at は、大会は初回掲載の記録（history）、記事・ガイドはそのファイルが初めてコミットされた日時（git log）。"""
    slug, name, base = L.SPORT_SLUG, ctx["site"]["sport_name"], "https://coresports.jp/%s/" % L.SPORT_SLUG
    events_commit = L.first_commit_iso(L.EVENTS_FILE)
    items = []

    def jst(d):
        return d + "T00:00:00+09:00" if len(d) == 10 else d
    for ev in ctx["events"]:
        if ev["status"] == "cancelled":
            continue
        first = (ev.get("history") or [{}])[0].get("date") or ev.get("checked_at")
        items.append({"id": "/%s/events/%s/" % (slug, ev["id"]), "type": "event", "sport": slug, "sport_ja": name,
                      "title": " ".join(event_title(ev, ctx["series"]).split()), "prefecture": L.prefecture_name(ev["region"]),
                      "event_date": ev["date"], "url": base + "events/%s/" % ev["id"], "status": ev["status"],
                      "description": ev.get("summary") or "",
                      "published_at": jst(first) if first else (events_commit or "")})
    for a in ctx["articles"]:
        if not L.is_public_article(a):
            continue
        items.append({"id": "/%s/notes/%s/" % (slug, a["slug"]), "type": "article", "sport": slug, "sport_ja": name,
                      "title": a["title"], "url": base + "notes/%s/" % a["slug"], "description": a.get("summary", ""),
                      "published_at": max(L.first_commit_iso(a["_path"]) or "", jst(str(a["date"])))})
    guide = ROOT / "guide.html"
    if guide.exists():
        items.append({"id": "/%s/guide/" % slug, "type": "guide", "sport": slug, "sport_ja": name,
                      "title": C(ctx, "guide_title"), "url": base + "guide/", "description": C(ctx, "guide_description"),
                      "published_at": L.first_commit_iso(guide) or ""})
    return items


def build_feed(ctx):
    """入口（coresports.jp/）のトップに載せるための、この競技の公開データの要約（dist/_feeds/<slug>.json）。
    入口の生成が読み込んだあと削除する（公開しない）。公開ページに出ている情報だけを入れる。"""
    if DIST.parent != L.REPO / "dist":
        return
    c = ctx["copy"]
    evs = []
    for ev in upcoming_events(ctx):
        if ev["status"] == "cancelled":
            continue
        evs.append({"id": ev["id"], "title": event_title(ev, ctx["series"]), "date": ev["date"], "date_end": ev.get("date_end"),
                    "region": ev["region"], "category": ev["category"], "status": ev["status"], "beginner": is_beginner(ev, ctx),
                    "kind": "体験会" if any(w in ev["category"] for w in ("体験", "練習")) else "大会"})
    arts = [{"slug": a["slug"], "title": a["title"], "date": a["date"], "label": type_of(a)["label"], "summary": a.get("summary", ""),
             "cover": cover_image(a),
             "credit": photo_credit(a)} for a in ctx["articles"][:8]]
    # 特集ページも、入口の「新着記事」と記事の一覧に出す（path＝競技サイト内の場所）
    arts += [{"slug": f["slug"], "path": f["slug"] + "/", "title": f["name"], "date": f["date"], "label": "特集", "summary": f["summary"],
              "cover": f["image"], "credit": ""} for f in features(ctx)]
    data = {"slug": L.SPORT_SLUG, "sport_name": ctx["site"]["sport_name"], "sport_en": ctx["site"]["sport_en"], "title": ctx["site"]["title"],
            "pitch": c.get("portal_pitch", ctx["site"]["description"]), "theme": c.get("portal_theme", ""),
            "guide_title": C(ctx, "guide_title"), "guide_description": C(ctx, "guide_description"),
            "calendar_title": c.get("calendar_title", "大会日程"), "events": evs, "articles": arts,
            "reports": [{"id": s["submission_id"], "title": s["title"], "date": s["published_at"], "kind": s.get("fields", {}).get("kind", ""),
                         "author": s["author_display_name"], "excerpt": s["body"][:80]} for s in subs_of(ctx, "report")[:6]],
            "counts": {"events": len(ctx["events"]), "teams": len(ctx["teams"]), "venues": len(ctx["venues"]), "articles": len(ctx["articles"])},
            "image_credit": SITE_IMAGE_CREDIT}
    data["feed_items"] = feed_items(ctx)
    out = L.REPO / "dist" / "_feeds"
    out.mkdir(parents=True, exist_ok=True)
    (out / ("%s.json" % L.SPORT_SLUG)).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def build(today=None, drafts=False, events_path=None, ads_preview=False, submissions_path=None):
    global SITE_IMAGE_CREDIT, TITLE_STRIP, TITLE_ROUND
    site = L.load_site()
    SITE_IMAGE_CREDIT = site.get("image_credit", "")
    TITLE_STRIP = L.load_json(ROOT / "copy.json").get("title_strip", [site["sport_name"], "大会"])
    TITLE_ROUND = L.load_json(ROOT / "copy.json").get("title_with_round", True)
    data = L.load_events(events_path or L.EVENTS_FILE)
    subs = L.load_submissions(submissions_path)
    apply_event_listings(data, subs)
    events = sorted(data["events"], key=lambda ev: (ev["date"], ev["id"]))
    # date が先の日付の記事は、その日の再ビルド（毎日 0:05 JST）まで出さない（まとめて承認して1本ずつ公開するため）
    articles = [a for a in L.load_articles() if L.is_public_article(a) or (drafts and a.get("status") in ("draft", "published"))]
    articles.sort(key=lambda a: (a["date"], a["slug"]), reverse=True)
    ctx = {"site": site, "series": data["series"], "events": events,
           "events_by_id": {ev["id"]: ev for ev in events}, "articles": articles,
           "venues": data.get("venues", []), "venues_by_id": {v["id"]: v for v in data.get("venues", [])},
           "teams": data.get("teams", []), "teams_by_id": {t["id"]: t for t in data.get("teams", [])},
           "classes": L.load_classes(),
           "leagues": data.get("leagues", []), "leagues_by_id": {g["id"]: g for g in data.get("leagues", [])},
           "ads": L.load_json(ROOT / "ads.json"), "ads_preview": ads_preview,
           "copy": L.load_json(ROOT / "copy.json"), "submissions": subs, "comment_form": comment_form_config(), "cheer_form": cheer_form_config(),
           "today": today or L.today_jst(), "pages": []}
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    shutil.copytree(ENGINE / "static", DIST / "static")
    shutil.copytree(ROOT / "static", DIST / "static", dirs_exist_ok=True)
    check_ads_disclosed(ctx["ads"], site)
    build_index(ctx)
    build_calendar(ctx)
    build_event_pages(ctx)
    build_teams(ctx)
    build_venues(ctx)
    build_classes(ctx)
    build_leagues(ctx)
    build_notes(ctx)
    build_guide(ctx)
    build_rules(ctx)
    build_features(ctx)
    build_community(ctx)
    build_recruit(ctx)
    build_records(ctx)
    build_tools(ctx)
    build_404(ctx)
    build_data_json(ctx)
    build_feed(ctx)
    if DIST.parent == L.REPO / "dist" and not drafts and not events_path and not submissions_path:
        # 公開用のビルドのときだけ、OGP 画像の内容を記録する（下書きの題名を画像にしない）
        (ROOT / ".cache").mkdir(exist_ok=True)
        (ROOT / ".cache" / "og.json").write_text(json.dumps(ctx.get("og", []), ensure_ascii=False, indent=1), encoding="utf-8")
    (DIST / ".nojekyll").write_text("", encoding="utf-8")
    return ctx


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--drafts", action="store_true", help="下書き記事も生成する（確認用）")
    p.add_argument("--today", help="基準日 YYYY-MM-DD（日本時間）")
    p.add_argument("--serve", action="store_true", help="生成後にローカルサーバーを起動")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--events", help="大会データのパス（確認用。既定は events.json）")
    p.add_argument("--out", help="出力先（確認用。既定は dist/）")
    p.add_argument("--ads-preview", action="store_true", help="空の広告枠も位置がわかるように表示する（確認用）")
    p.add_argument("--submissions", help="投稿データのパス（確認・テスト用。既定は submissions.json）")
    args = p.parse_args(argv)
    global DIST
    if args.out:
        DIST = Path(args.out).resolve()
    today = L.parse_date(args.today) if args.today else None
    ctx = build(today=today, drafts=args.drafts, events_path=args.events, ads_preview=args.ads_preview, submissions_path=args.submissions)
    print("%s に %d ページを生成しました（基準日 %s JST, 記事 %d 本%s）" % (
        DIST.name + "/", len(ctx["pages"]), ctx["today"], len(ctx["articles"]), "、下書き含む" if args.drafts else ""))
    if args.serve:
        import functools
        import http.server
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DIST))
        print("http://localhost:%d/ で配信中（Ctrl+C で終了）" % args.port)
        http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler).serve_forever()


if __name__ == "__main__":
    sys.exit(main())
