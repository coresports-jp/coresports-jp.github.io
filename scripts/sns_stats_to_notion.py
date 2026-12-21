#!/usr/bin/env python3
"""CoreSports の X 投稿の件数を、Notion の「プロジェクト台帳」の CoreSports の行に書き込む（標準ライブラリのみ）。

数えるもの
  確認待ち         : 開いている投稿案の Issue（ラベル x-draft）のうち、approved が付いていないもの
  投稿待ち         : 開いている投稿案の Issue のうち、approved が付いているもの（夜間に承認して次の定期実行を待つ案など）
  直近7日の公開    : 投稿済みの記録（x-state ブランチの data/x_posted.json）のうち、tweet_id があり、いまから7日以内のもの

書き込む先（Notion のページのプロパティ）
  SNS確認待ち・SNS投稿待ち・SNS直近7日の公開（数値）、SNS集計日時（日時）

必要な環境変数
  GITHUB_REPOSITORY・GITHUB_TOKEN : Issue を読む
  NOTION_TOKEN                     : Notion のインテグレーションのトークン（Secrets）
  NOTION_PAGE_ID                   : 台帳の CoreSports の行のページID（リポジトリ変数）
  X_STATE_FILE                     : 投稿済みの記録（既定 state/data/x_posted.json）
  --dry-run を付けると Notion に書かず、件数だけ表示する
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

JST = dt.timezone(dt.timedelta(hours=9))
NOTION_VERSION = "2022-06-28"


def http_json(method, url, headers, body=None):
    req = urllib.request.Request(url, method=method, headers=headers,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as ex:
        raise RuntimeError("%s %s が %d: %s" % (method, url, ex.code, ex.read().decode("utf-8", "replace")[:300]))


def open_drafts(repo, token):
    out, page = [], 1
    headers = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    while page <= 10:
        chunk = http_json("GET", "https://api.github.com/repos/%s/issues?labels=x-draft&state=open&per_page=100&page=%d"
                          % (repo, page), headers)
        out += [i for i in chunk if "pull_request" not in i]
        if len(chunk) < 100:
            break
        page += 1
    return out


def parse_at(s):
    t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=JST)


def count(drafts, state, now):
    labels = [{l["name"] for l in d.get("labels", [])} for d in drafts]
    waiting = sum(1 for ls in labels if "approved" not in ls)
    queued = sum(1 for ls in labels if "approved" in ls)
    since = now - dt.timedelta(days=7)
    recent = 0
    for p in (state or {}).get("posts", []):
        if not p.get("tweet_id"):
            continue
        try:
            if since <= parse_at(p["at"]) <= now + dt.timedelta(hours=1):
                recent += 1
        except (KeyError, ValueError):
            continue
    return {"確認待ち": waiting, "投稿待ち": queued, "直近7日の公開": recent}


def write_notion(token, page_id, counts, now):
    props = {
        "SNS確認待ち": {"number": counts["確認待ち"]},
        "SNS投稿待ち": {"number": counts["投稿待ち"]},
        "SNS直近7日の公開": {"number": counts["直近7日の公開"]},
        "SNS集計日時": {"date": {"start": now.isoformat(timespec="seconds")}},
    }
    http_json("PATCH", "https://api.notion.com/v1/pages/%s" % page_id.replace("-", ""),
              {"Authorization": "Bearer " + token, "Notion-Version": NOTION_VERSION, "Content-Type": "application/json"},
              {"properties": props})


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    repo, gh_token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not (repo and gh_token):
        raise SystemExit("GITHUB_REPOSITORY と GITHUB_TOKEN が必要です")
    state_path = Path(os.environ.get("X_STATE_FILE", "state/data/x_posted.json"))
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else None
    now = dt.datetime.now(JST)
    counts = count(open_drafts(repo, gh_token), state, now)
    print(json.dumps(counts, ensure_ascii=False))
    if a.dry_run:
        return
    token, page_id = os.environ.get("NOTION_TOKEN"), os.environ.get("NOTION_PAGE_ID")
    if not (token and page_id):
        raise SystemExit("NOTION_TOKEN（Secrets）と NOTION_PAGE_ID（変数）が必要です。docs/x-post.md の「件数を Notion に送る」を参照")
    write_notion(token, page_id, counts, now)
    print("Notion に書き込みました")


if __name__ == "__main__":
    sys.exit(main())
