#!/usr/bin/env python3
"""Search Console の「検索からのクリック数」を、Notion の「プロジェクト台帳」の CoreSports の行（副KPI）に書き込む。

標準ライブラリのみ。サービスアカウントの署名には openssl コマンドを使う（GitHub Actions の ubuntu-latest に入っている）。

数えるもの
  今週 : Search Console のデータが確定している最後の日（日本時間で3日前）までの7日間のクリック数
  前週 : その前の7日間のクリック数

書き込む先（Notion のページのプロパティ）
  副KPI今週の値・副KPI前週の値（数値）、副KPI更新日（日付）

必要な環境変数
  GSC_SA_KEY      : Google Cloud のサービスアカウントの鍵（JSON の中身そのまま。Secrets）
  GSC_SITE        : Search Console のプロパティ（既定 sc-domain:coresports.jp。URL プレフィックスなら https://coresports.jp/）
  NOTION_TOKEN    : Notion のインテグレーションのトークン（Secrets。sns-stats と同じもの）
  NOTION_PAGE_ID  : 台帳の CoreSports の行のページID（リポジトリ変数。sns-stats と同じもの）
  --dry-run を付けると Notion に書かず、数字だけ表示する
"""
import argparse
import base64
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

JST = dt.timezone(dt.timedelta(hours=9))
NOTION_VERSION = "2022-06-28"
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
LAG_DAYS = 3


def http(method, url, headers, body=None, form=None):
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers = dict(headers, **{"Content-Type": "application/x-www-form-urlencoded"})
    elif body is not None:
        data = json.dumps(body).encode()
        headers = dict(headers, **{"Content-Type": "application/json"})
    req = urllib.request.Request(url, method=method, headers=headers, data=data)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as ex:
        raise RuntimeError("%s %s が %d: %s" % (method, url.split("?")[0], ex.code,
                                                ex.read().decode("utf-8", "replace")[:300]))


def b64url(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def access_token(sa):
    now = int(time.time())
    header = b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claim = b64url(json.dumps({"iss": sa["client_email"], "scope": SCOPE, "aud": sa["token_uri"],
                               "iat": now, "exp": now + 3600}).encode())
    signing = (header + "." + claim).encode()
    with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as f:
        f.write(sa["private_key"])
        key_path = f.name
    try:
        os.chmod(key_path, 0o600)
        sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key_path], input=signing,
                             capture_output=True, check=True).stdout
    finally:
        os.unlink(key_path)
    jwt = header + "." + claim + "." + b64url(sig)
    res = http("POST", sa["token_uri"], {}, form={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                                   "assertion": jwt})
    return res["access_token"]


def periods(today):
    end = today - dt.timedelta(days=LAG_DAYS)
    start = end - dt.timedelta(days=6)
    return (start, end), (start - dt.timedelta(days=7), start - dt.timedelta(days=1))


def clicks(token, site, start, end):
    url = "https://www.googleapis.com/webmasters/v3/sites/%s/searchAnalytics/query" % urllib.parse.quote(site, safe="")
    res = http("POST", url, {"Authorization": "Bearer " + token},
               body={"startDate": start.isoformat(), "endDate": end.isoformat(), "dataState": "final"})
    rows = (res or {}).get("rows") or []
    return int(round(sum(r.get("clicks", 0) for r in rows)))


def write_notion(token, page_id, now_v, prev_v, today):
    props = {
        "副KPI今週の値": {"number": now_v},
        "副KPI前週の値": {"number": prev_v},
        "副KPI更新日": {"date": {"start": today.isoformat()}},
    }
    http("PATCH", "https://api.notion.com/v1/pages/" + page_id.replace("-", ""),
         {"Authorization": "Bearer " + token, "Notion-Version": NOTION_VERSION}, body={"properties": props})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    raw = os.environ.get("GSC_SA_KEY", "").strip()
    if not raw:
        print("GSC_SA_KEY が未設定のため終了します（手順は docs/search-console.md）")
        return 0
    sa = json.loads(raw)
    site = os.environ.get("GSC_SITE", "").strip() or "sc-domain:coresports.jp"
    today = dt.datetime.now(JST).date()
    (s1, e1), (s0, e0) = periods(today)
    token = access_token(sa)
    now_v = clicks(token, site, s1, e1)
    prev_v = clicks(token, site, s0, e0)
    print("%s 検索からのクリック：今週 %s〜%s %d回／前週 %s〜%s %d回" % (site, s1, e1, now_v, s0, e0, prev_v))

    if args.dry_run:
        return 0
    nt, page = os.environ.get("NOTION_TOKEN", ""), os.environ.get("NOTION_PAGE_ID", "")
    if not nt or not page:
        print("NOTION_TOKEN または NOTION_PAGE_ID が未設定のため、Notion には書きません")
        return 0
    write_notion(nt, page, now_v, prev_v, today)
    print("Notion の台帳（副KPI）に書き込みました")
    return 0


if __name__ == "__main__":
    sys.exit(main())
