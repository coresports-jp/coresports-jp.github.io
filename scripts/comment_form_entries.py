#!/usr/bin/env python3
"""記事へのコメントの Google フォームから、送信先と質問の ID（entry.数字）を読み、portal/site.json の comment_form に入れる値を表示する。

  python3 scripts/comment_form_entries.py https://docs.google.com/forms/d/e/<ID>/viewform

フォームの質問のタイトルは「記事のURL」「コメント」「表示名」「掲載の許諾」（docs/submissions.md の「記事へのコメント」）。
表示した JSON を portal/site.json の "comment_form" に貼り、python3 build.py && python3 validate.py で確かめる。
"""
import html
import json
import re
import sys
import urllib.request

TITLES = {"article": "記事のURL", "body": "コメント", "name": "表示名", "consent": "掲載の許諾"}


def main(argv):
    if len(argv) != 1 or not re.match(r"^https://docs\.google\.com/forms/d/e/[A-Za-z0-9_-]+/viewform", argv[0]):
        print(__doc__)
        return 2
    url = argv[0].split("?")[0]
    req = urllib.request.Request(url, headers={"User-Agent": "CoreSports-comment-form-setup/1.0", "Accept-Language": "ja"})
    raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="replace")
    m = re.search(r"FB_PUBLIC_LOAD_DATA_\s*=\s*(\[.*?\]);\s*</script>", raw, re.S)
    if not m:
        print("フォームの質問を読めませんでした（公開されていない、またはログインが必要なフォームかもしれません）")
        return 1
    data = json.loads(m.group(1))
    found, consent_value = {}, ""
    for item in data[1][1] or []:
        title = html.unescape(item[1] or "").strip()
        if not item[4]:
            continue
        entry_id, options = item[4][0][0], item[4][0][1] or []
        for key, t in TITLES.items():
            if title == t:
                found[key] = "entry.%d" % entry_id
                if key == "consent" and options:
                    consent_value = options[0][0]
    missing = [TITLES[k] for k in TITLES if k not in found]
    if missing:
        print("見つからない質問があります: %s（質問のタイトルを docs/submissions.md のとおりにしてください）" % "、".join(missing))
        return 1
    out = {"action": url.rsplit("/", 1)[0] + "/formResponse", "entries": {k: found[k] for k in TITLES}, "consent_value": consent_value}
    print(json.dumps({"comment_form": out}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
