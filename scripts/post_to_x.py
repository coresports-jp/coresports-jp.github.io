#!/usr/bin/env python3
"""CoreSports の新着情報を X に投稿する（標準ライブラリのみ）。

  python3 scripts/post_to_x.py run --mode dry-run          # 投稿せず、投稿予定の文面を表示（何も書き込まない）
  python3 scripts/post_to_x.py run --mode approval         # 投稿案を GitHub Issue（ラベル x-draft）にする
  python3 scripts/post_to_x.py run --mode auto             # そのまま投稿する
  python3 scripts/post_to_x.py approved --issue 12         # 承認（ラベル approved）された Issue の文面を投稿して閉じる

入力：dist/feed.json（`python3 build.py` が作る。--feed で変更）と、投稿済みIDの一覧（既定 data/x_posted.json。環境変数 X_STATE_FILE か --state で変更）。
初回（状態ファイルがない）は、いまある全アイテムを「投稿済み」に登録するだけで、投稿しない。

投稿の型：
  new      新着の大会・体験会（event_date が今日以降）を1投稿に最大4件。5件以上は「ほか◯件」
  article  記事・ガイドの新着を1件ずつ（1日2本まで）
  weekend  金曜 20 時以降の実行だけ。その週の土日に開催の大会を最大4件
1日の合計は最大4本（超えた分は翌日以降）。1回の実行では最大 --max-per-run 本（既定2）。23:00〜7:00（日本時間）は投稿しない。

認証は OAuth 2.0。環境変数 X_CLIENT_ID / X_CLIENT_SECRET / X_REFRESH_TOKEN（更新後の値は X_TOKEN_OUT のファイルへ）。ログにも出さない。
Issue の作成・更新には GITHUB_TOKEN と GITHUB_REPOSITORY を使う。
"""
import argparse
import base64
import datetime as dt
import json
import os
import re
import secrets
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JST = dt.timezone(dt.timedelta(hours=9))
SITE = "https://coresports.jp/"
TWEET_URL = "https://api.x.com/2/tweets"
MAX_WEIGHT = 280
URL_WEIGHT = 23
LIST_MAX = 4              # 1投稿に載せる大会の最大件数
DAILY_MAX = 4             # 1日の合計
DAILY_INDIVIDUAL_MAX = 2  # うち、記事・ガイドの個別投稿
QUIET_START, QUIET_END = 23, 7   # 日本時間の 23:00〜7:00 は投稿しない
WEEKDAYS = "月火水木金土日"
CAMPAIGN = {"new": "auto_new", "article": "auto_article", "weekend": "auto_weekend"}
MARKER = "x-post"


# ---------- 文字数（X の重み付けカウント：全角2・半角1・URLは一律23） ----------

URL_RE = re.compile(r"https?://[^\s]+")


def _char_weight(ch):
    cp = ord(ch)
    # X の twitter-text の設定：次の範囲は1、それ以外（日本語・絵文字など）は2
    if 0x0000 <= cp <= 0x10FF or 0x2000 <= cp <= 0x200D or 0x2010 <= cp <= 0x201F or 0x2032 <= cp <= 0x2037:
        return 1
    return 2


def weighted_len(text):
    text = unicodedata.normalize("NFC", text)
    total, pos = 0, 0
    for m in URL_RE.finditer(text):
        total += sum(_char_weight(c) for c in text[pos:m.start()]) + URL_WEIGHT
        pos = m.end()
    return total + sum(_char_weight(c) for c in text[pos:])


def clip(text, limit):
    """重み付けカウントが limit 以内になるまで末尾を切り、切ったら「…」を付ける。"""
    if weighted_len(text) <= limit:
        return text
    out = text
    while out and weighted_len(out + "…") > limit:
        out = out[:-1]
    return out.rstrip() + "…" if out else ""


# ---------- 文面 ----------

def with_utm(url, kind):
    sep = "&" if "?" in url else "?"
    return "%s%sutm_source=x&utm_medium=social&utm_campaign=%s" % (url, sep, CAMPAIGN[kind])


def sport_tag(sport_ja):
    word = re.sub(r"[^\w]", "", sport_ja)
    return "#" + word if word else ""


def mdn(date_iso):
    d = dt.date.fromisoformat(date_iso)
    return "%d/%d" % (d.month, d.day)


def event_line(it, with_pref=True):
    where = "（%s・%s）" % (it["prefecture"], mdn(it["event_date"])) if with_pref and it.get("prefecture") else "（%s）" % mdn(it["event_date"])
    return "🟢 %s｜%s%s" % (it["sport_ja"], it["title"], where)


def compose_list(header, events, total, url, with_tags=True, with_pref=True):
    lines = [header, ""] + [event_line(it, with_pref) for it in events]
    if total > len(events):
        lines.append("（ほか%d件）" % (total - len(events)))
    lines += ["", "一覧👇", url]
    if with_tags:
        tags = []
        for it in events:   # 載せた大会の競技（重複なし・最大2つ）
            t = sport_tag(it["sport_ja"])
            if t and t not in tags:
                tags.append(t)
        if tags:
            lines.append(" ".join(tags[:2]))
    return "\n".join(lines)


def fit_list(header, events, url):
    """4件まで載せ、280 に収まらなければ、ハッシュタグ→都道府県→載せる件数の順に削る（競技名は残す）。"""
    shown = events[:LIST_MAX]
    steps = [(len(shown), True, True), (len(shown), False, True)] + [(n, False, False) for n in range(len(shown), 0, -1)]
    for n, with_tags, with_pref in steps:
        text = compose_list(header, shown[:n], len(events), url, with_tags, with_pref)
        if weighted_len(text) <= MAX_WEIGHT:
            return text
    return compose_list(header, shown[:1], len(events), url, False, False)


def build_new(events):
    return fit_list("新しく掲載した大会・体験会📅", events, with_utm(SITE + "events/", "new"))


def build_weekend(events, sat):
    sun = sat + dt.timedelta(days=1)
    return fit_list("今週末（%d/%d・%d/%d）の大会・体験会📅" % (sat.month, sat.day, sun.month, sun.day), events,
                    with_utm(SITE + "events/", "weekend"))


DESC_MAX = 60   # 説明文（meta description）の最大文字数


def build_single(item):
    """記事・ガイドの1件。収まらないときは説明文→ハッシュタグ→タイトルの順に削る。"""
    url = with_utm(item["url"], "article")
    tag = sport_tag(item["sport_ja"])
    head = "【%s】" % item["sport_ja"]
    title = item["title"]
    desc = (item.get("description") or "").strip()
    if len(desc) > DESC_MAX:
        desc = desc[:DESC_MAX].rstrip() + "…"

    def compose(title, desc, tag):
        parts = [head + title]
        if desc:
            parts.append(desc)
        parts.append(url + ("\n" + tag if tag else ""))
        return "\n\n".join(parts)
    while desc and weighted_len(compose(title, desc, tag)) > MAX_WEIGHT:   # 1) 説明文
        desc = desc[:-2].rstrip("… ") + "…" if len(desc) > 3 else ""
    if weighted_len(compose(title, desc, tag)) > MAX_WEIGHT:               # 2) ハッシュタグ
        tag = ""
    if weighted_len(compose(title, desc, tag)) > MAX_WEIGHT:               # 3) タイトル
        title = clip(title, MAX_WEIGHT - weighted_len(compose("", desc, tag)) - weighted_len(head))
    return compose(title, desc, tag)


# ---------- 何を投稿するか ----------

class Post:
    def __init__(self, kind, keys, text):
        self.kind, self.keys, self.text = kind, keys, text

    def as_dict(self):
        return {"kind": self.kind, "keys": self.keys, "text": self.text}


def upcoming_events(items, today, handled):
    out = [it for it in items if it["type"] == "event" and it["id"] not in handled and it.get("status") == "scheduled"
           and it.get("event_date", "") >= today.isoformat()]
    return sorted(out, key=lambda it: (it["event_date"], it["id"]))


def weekend_dates(now):
    """金曜の実行で、その週末（土・日）。金曜でなければ None。"""
    if now.weekday() != 4:
        return None
    sat = now.date() + dt.timedelta(days=1)
    return sat, sat + dt.timedelta(days=1)


def plan_posts(items, handled, now, quota_total, quota_single, max_per_run):
    """投稿予定を返す（weekend → new → 記事・ガイドの順。1日の上限と1回の上限を守る）。"""
    today = now.date()
    posts = []
    wk = weekend_dates(now) if now.hour >= 20 else None
    if wk:
        key = "weekend:%s" % wk[0].isoformat()
        evs = sorted((it for it in items if it["type"] == "event" and it.get("status") == "scheduled"
                      and wk[0].isoformat() <= it.get("event_date", "") <= wk[1].isoformat()), key=lambda it: (it["event_date"], it["id"]))
        if evs and key not in handled:
            posts.append(Post("weekend", [key], build_weekend(evs, wk[0])))
    new = upcoming_events(items, today, handled)
    if new:
        posts.append(Post("new", [it["id"] for it in new], build_new(new)))
    singles = sorted((it for it in items if it["type"] in ("article", "guide") and it["id"] not in handled),
                     key=lambda it: (it["published_at"], it["id"]))
    for it in singles[:max(quota_single, 0)]:
        posts.append(Post("article", [it["id"]], build_single(it)))
    # 上限を守る（個別投稿は quota_single まで、合計は quota_total と max_per_run まで）
    out, singles_used = [], 0
    for p in posts:
        if len(out) >= min(quota_total, max_per_run):
            break
        if p.kind == "article":
            if singles_used >= quota_single:
                continue
            singles_used += 1
        out.append(p)
    return out


def in_quiet_hours(now):
    return now.hour >= QUIET_START or now.hour < QUIET_END


# ---------- 状態（投稿済みID） ----------

def load_state(path):
    p = Path(path)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def save_state(path, state):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def new_state(now, ids):
    at = now.isoformat(timespec="seconds")
    return {"version": 1, "initialized_at": at, "posted": {i: {"at": at, "note": "初回登録（投稿していない）"} for i in ids}, "posts": []}


def record(state, now, post, tweet_id):
    at = now.isoformat(timespec="seconds")
    for k in post.keys:
        state["posted"][k] = {"at": at, "tweet_id": tweet_id}
    state["posts"].append({"at": at, "kind": post.kind, "keys": post.keys, "tweet_id": tweet_id})


def count_today(entries, today):
    """今日（日本時間）の投稿数（合計と、うち記事・ガイドの個別投稿）。entries は {at, kind}。"""
    total = single = 0
    for e in entries:
        try:
            when = dt.datetime.fromisoformat(e["at"]).astimezone(JST).date()
        except (KeyError, ValueError):
            continue
        if when == today:
            total += 1
            single += e["kind"] == "article"
    return total, single


# ---------- X API v2（OAuth 2.0・User context） ----------
# 2026-12-01 以降に作ったアプリは OAuth 1.0a が使えないので、更新用トークン（refresh token）で
# アクセストークン（約2時間）を取り直して Bearer で投稿する。更新用トークンは使い捨てで、
# 更新のたびに新しい値が返る。新しい値は X_TOKEN_OUT のファイルに書き出し、ワークフローが Secrets に書き戻す。

TOKEN_URL = "https://api.x.com/2/oauth2/token"


_CREDS = {}


def credentials():
    """1回の実行では同じ辞書を使い回す（更新用トークンは使い捨てなので、更新は1回だけにする）。"""
    if not _CREDS:
        names = ("X_CLIENT_ID", "X_CLIENT_SECRET", "X_REFRESH_TOKEN")
        missing = [n for n in names if not os.environ.get(n)]
        if missing:
            raise SystemExit("X の認証情報が未設定です（環境変数名: %s）" % ", ".join(missing))
        _CREDS.update({n: os.environ[n] for n in names})
    return _CREDS


def refresh_access_token(creds):
    """更新用トークンでアクセストークンを取り直す。新しい更新用トークンは直ちにファイルへ書く（ログには出さない）。"""
    basic = base64.b64encode(("%s:%s" % (creds["X_CLIENT_ID"], creds["X_CLIENT_SECRET"])).encode()).decode()
    body = urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": creds["X_REFRESH_TOKEN"],
                                   "client_id": creds["X_CLIENT_ID"]}).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST",
                                 headers={"Authorization": "Basic " + basic, "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            tok = json.loads(r.read())
    except urllib.error.HTTPError as ex:   # 本文のうちエラーの説明だけを出す（トークンは出さない）
        try:
            err = json.loads(ex.read().decode("utf-8", "replace"))
            detail = "%s %s" % (err.get("error", ""), err.get("error_description", ""))
        except ValueError:
            detail = ""
        raise RuntimeError("X のトークン更新が %d を返しました: %s" % (ex.code, detail.strip()[:300]))
    creds["access_token"] = tok["access_token"]
    new_refresh = tok.get("refresh_token")
    if new_refresh:
        creds["X_REFRESH_TOKEN"] = new_refresh
        out = os.environ.get("X_TOKEN_OUT")
        if out:
            fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(new_refresh)
    return creds["access_token"]


def post_tweet(text, creds):
    if weighted_len(text) > MAX_WEIGHT:
        raise RuntimeError("文字数が上限を超えています（%d/%d）" % (weighted_len(text), MAX_WEIGHT))
    token = creds.get("access_token") or refresh_access_token(creds)   # 1回の実行で更新は1回だけ
    req = urllib.request.Request(TWEET_URL, data=json.dumps({"text": text}).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())["data"]["id"]
    except urllib.error.HTTPError as ex:   # 応答の本文だけを出す（リクエストの認証情報は出さない）
        raise RuntimeError("X API が %d を返しました: %s" % (ex.code, ex.read().decode("utf-8", "replace")[:500]))


# ---------- GitHub（Issue） ----------

class GitHub:
    def __init__(self):
        self.repo = os.environ.get("GITHUB_REPOSITORY")
        self.token = os.environ.get("GITHUB_TOKEN")
        if not (self.repo and self.token):
            raise SystemExit("approval モードには GITHUB_REPOSITORY と GITHUB_TOKEN が必要です")

    def call(self, method, path, body=None):
        req = urllib.request.Request("https://api.github.com/repos/%s%s" % (self.repo, path), method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": "Bearer " + self.token, "Accept": "application/vnd.github+json",
                                              "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as ex:
            raise RuntimeError("GitHub API %s %s が %d: %s" % (method, path, ex.code, ex.read().decode("utf-8", "replace")[:300]))

    def drafts(self, state="all"):
        out, page = [], 1
        while page <= 10:
            chunk = self.call("GET", "/issues?labels=x-draft&state=%s&per_page=100&page=%d" % (state, page))
            out += [i for i in chunk if "pull_request" not in i]
            if len(chunk) < 100:
                break
            page += 1
        return out


def issue_body(post):
    meta = json.dumps({"kind": post.kind, "keys": post.keys}, ensure_ascii=False)
    return ("X への投稿案です。内容を直したいときは、下の ``` の中を編集してください。\n"
            "**ラベル `approved` を付けると、この文面で投稿して Issue を閉じます。** 投稿しないときは、そのまま閉じてください。\n\n"
            "## 投稿文（%d/%d）\n\n```text\n%s\n```\n\n<!-- %s: %s -->\n" % (weighted_len(post.text), MAX_WEIGHT, post.text, MARKER, meta))


def parse_issue(body):
    m = re.search(r"<!-- %s: (\{.*?\}) -->" % MARKER, body or "")
    t = re.search(r"```text\n(.*?)\n```", body or "", re.S)
    if not (m and t):
        raise RuntimeError("Issue から投稿文を読み取れませんでした（x-draft の Issue の形式ではありません）")
    meta = json.loads(m.group(1))
    return Post(meta["kind"], meta["keys"], t.group(1).strip())


# ---------- 実行 ----------

def jst_now(arg=None):
    if arg:
        return dt.datetime.fromisoformat(arg).astimezone(JST) if "+" in arg or "Z" in arg else dt.datetime.fromisoformat(arg).replace(tzinfo=JST)
    return dt.datetime.now(JST)


def load_feed(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))["items"]


def show(post, i=None):
    print("---- %s%s  [%d/%d]  keys=%d ----" % ("%d. " % i if i else "", post.kind, weighted_len(post.text), MAX_WEIGHT, len(post.keys)))
    print(post.text)
    print()


def cmd_run(a):
    now = jst_now(a.now)
    items = load_feed(a.feed)
    state = load_state(a.state)
    if state is None:
        print("初回です。いまある %d 件を「投稿済み」に登録します（投稿はしません）。" % len(items))
        if a.mode != "dry-run":
            save_state(a.state, new_state(now, [it["id"] for it in items]))
        else:
            print("（dry-run なので状態ファイルは書きません）")
        return 0
    handled = set(state["posted"])
    used = state["posts"]
    gh = None
    if a.mode == "approval":
        gh = GitHub()
        drafts = gh.drafts()
        for d in drafts:   # すでに案になっているもの（承認待ち・見送りを含む）は作り直さない
            try:
                handled.update(parse_issue(d["body"]).keys)
            except RuntimeError:
                pass
        # 今日つくった案も1日の本数に数える
        used = used + [{"at": d["created_at"], "kind": (re.search(r'"kind": "(\w+)"', d["body"] or "") or [0, ""])[1]} for d in drafts]
    total, single = count_today(used, now.date())
    plans = plan_posts(items, handled, now, DAILY_MAX - total, DAILY_INDIVIDUAL_MAX - single, a.max_per_run)
    print("日本時間 %s ／ モード %s ／ 今日これまで %d 本（個別 %d 本）／ 今回の予定 %d 本" % (now.strftime("%Y-%m-%d %H:%M"), a.mode, total, single, len(plans)))
    for i, p in enumerate(plans, 1):
        show(p, i)
    if a.mode == "dry-run":
        if in_quiet_hours(now):
            print("（23:00〜7:00 の実行なので、実際には投稿しません）")
        return 0
    failed = 0
    if a.mode == "approval":
        for p in plans:
            title = "[X投稿案] %s｜%s" % ({"new": "新着の大会", "weekend": "今週末の大会", "article": "記事・ガイド"}[p.kind], p.text.split("\n")[0][:50])
            r = gh.call("POST", "/issues", {"title": title, "body": issue_body(p), "labels": ["x-draft"]})
            print("Issue を作りました: #%d" % r["number"])
        # 承認されたまま投稿できていない案（夜間に承認された・失敗した）も、この回で投稿する
        return process_approved(gh, a, state, now)
    if not plans:
        return 0
    if in_quiet_hours(now):
        print("23:00〜7:00（日本時間）は投稿しません。")
        return 0
    creds = credentials()
    for p in plans:
        try:
            tid = post_tweet(p.text, creds)
        except RuntimeError as ex:
            failed += 1
            print("投稿に失敗しました（%s）: %s" % (p.kind, ex), file=sys.stderr)
            continue
        record(state, now, p, tid)
        save_state(a.state, state)   # 成功したぶんだけ、すぐ書く
        print("投稿しました: %s" % tid)
    return 1 if failed else 0


def process_approved(gh, a, state, now):
    """ラベル approved が付いた、まだ開いている x-draft の Issue を投稿する。"""
    if in_quiet_hours(now):
        print("23:00〜7:00（日本時間）のため、承認された案は次の実行で投稿します。")
        return 0
    failed = 0
    for d in gh.drafts("open"):
        if "approved" not in [l["name"] for l in d["labels"]]:
            continue
        failed += post_issue(gh, d, a, state, now)
    return 1 if failed else 0


def post_issue(gh, issue, a, state, now):
    try:
        post = parse_issue(issue["body"])
        if all(k in state["posted"] for k in post.keys):
            gh.call("POST", "/issues/%d/comments" % issue["number"], {"body": "すでに投稿済みのため、閉じます。"})
            gh.call("PATCH", "/issues/%d" % issue["number"], {"state": "closed"})
            return 0
        tid = post_tweet(post.text, credentials())
    except (RuntimeError, SystemExit) as ex:
        print("投稿に失敗しました（#%d）: %s" % (issue["number"], ex), file=sys.stderr)
        return 1
    record(state, now, post, tid)
    save_state(a.state, state)
    gh.call("POST", "/issues/%d/comments" % issue["number"], {"body": "投稿しました: https://x.com/i/web/status/%s" % tid})
    gh.call("PATCH", "/issues/%d" % issue["number"], {"state": "closed"})
    print("投稿しました（Issue #%d）: %s" % (issue["number"], tid))
    return 0


def cmd_approved(a):
    now = jst_now(a.now)
    state = load_state(a.state)
    if state is None:
        raise SystemExit("状態ファイル %s がありません（先に run を実行してください）" % a.state)
    gh = GitHub()
    issue = gh.call("GET", "/issues/%d" % a.issue)
    names = [l["name"] for l in issue["labels"]]
    if issue["state"] != "open" or "x-draft" not in names or "approved" not in names:
        print("Issue #%d は投稿の対象ではありません（open・x-draft・approved が必要）。" % a.issue)
        return 0
    if in_quiet_hours(now):
        print("23:00〜7:00（日本時間）のため、次の定期実行で投稿します。")
        return 0
    return 1 if post_issue(gh, issue, a, state, now) else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--state", default=os.environ.get("X_STATE_FILE", str(ROOT / "data" / "x_posted.json")))
    common.add_argument("--now", help="日本時間の現在時刻を指定（確認用。例 2026-12-18T20:00）")
    r = sub.add_parser("run", parents=[common])
    r.add_argument("--mode", choices=["dry-run", "approval", "auto"], default=os.environ.get("X_POST_MODE") or "approval")
    r.add_argument("--feed", default=str(ROOT / "dist" / "feed.json"))
    r.add_argument("--max-per-run", type=int, default=2)
    r.set_defaults(fn=cmd_run)
    q = sub.add_parser("approved", parents=[common])
    q.add_argument("--issue", type=int, required=True)
    q.set_defaults(fn=cmd_approved)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
