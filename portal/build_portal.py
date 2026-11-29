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


def main():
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
    import shutil
    DIST.mkdir(exist_ok=True)
    shutil.copytree(SRC / "static", DIST / "static", dirs_exist_ok=True)
    asset_v = hashlib.sha1((SRC / "static" / "style.css").read_bytes()).hexdigest()[:8]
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
        values = {"title": html.escape(title), "description": html.escape(desc), "content": body,
                  "canonical": site["base_url"] + ("" if slug == "index" else slug + "/"), "root": root, "asset_v": asset_v}
        values["tracking_tags"] = tracking_tags(site)
        for k in ("about", "contact"):
            values["nav_" + k] = ' aria-current="page"' if slug == k else ""
        out_html = layout
        for k, v in values.items():
            out_html = out_html.replace("{{%s}}" % k, v)
        out_html = out_html.replace("{{contact_form_block}}", site["contact_form_block"])
        for k, v in site.items():
            if isinstance(v, str):
                out_html = out_html.replace("{{%s}}" % k, html.escape(v))
        out_html = out_html.replace("{{root}}", root)
        if "{{" in out_html:
            raise SystemExit("%s: 置き換えられていない {{...}} があります: %s" % (p.name, re.findall(r"\{\{[^}]+\}\}", out_html)))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(out_html, encoding="utf-8")
        print("生成: %s" % out.relative_to(ROOT))


if __name__ == "__main__":
    main()
