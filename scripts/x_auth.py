#!/usr/bin/env python3
"""X（OAuth 2.0・PKCE）の最初の更新用トークンを取り、GitHub の Secret `X_REFRESH_TOKEN` に直接登録する。手元で1回だけ実行する。

  python3 scripts/x_auth.py                 # Client ID / Secret を入力（画面に出ない）→ ブラウザで許可 → Secret に登録
  python3 scripts/x_auth.py --print-only    # Secret には登録せず、画面に出す（通常は使わない）

事前に：
  - Developer Portal のアプリで、ユーザー認証を OAuth 2.0・Web App（機密クライアント）・Read and write にする
  - Callback URI に http://127.0.0.1:8080/callback を登録する
  - gh（GitHub CLI）にログイン済みで、このリポジトリの Secrets を書ける
Client ID・Client Secret・トークンは、画面にもファイルにも残さない（環境変数 X_CLIENT_ID / X_CLIENT_SECRET があればそれを使う）。
標準ライブラリのみ。
"""
import argparse
import base64
import getpass
import hashlib
import http.server
import json
import os
import secrets
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

AUTH_URL = "https://x.com/i/oauth2/authorize"
TOKEN_URL = "https://api.x.com/2/oauth2/token"
REDIRECT = "http://127.0.0.1:8080/callback"
SCOPES = "tweet.read tweet.write users.read offline.access"
REPO = "coresports-jp/coresports-jp.github.io"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--print-only", action="store_true")
    ap.add_argument("--repo", default=REPO)
    a = ap.parse_args()

    cid = os.environ.get("X_CLIENT_ID") or getpass.getpass("Client ID: ").strip()
    csec = os.environ.get("X_CLIENT_SECRET") or getpass.getpass("Client Secret: ").strip()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": cid, "redirect_uri": REDIRECT, "scope": SCOPES,
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256"})

    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("許可を受け取りました。このタブを閉じて、ターミナルに戻ってください。".encode())

        def log_message(self, *args):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 8080), H)
    print("ブラウザで X の許可画面を開きます。開かない場合は次の URL を開いてください：\n" + url + "\n")
    webbrowser.open(url)
    while "code" not in got and "error" not in got:
        srv.handle_request()
    srv.server_close()
    if got.get("error") or got.get("state") != state:
        sys.exit("許可に失敗しました: %s" % got.get("error", "state が一致しません"))

    basic = base64.b64encode(("%s:%s" % (cid, csec)).encode()).decode()
    body = urllib.parse.urlencode({"grant_type": "authorization_code", "code": got["code"], "redirect_uri": REDIRECT,
                                   "code_verifier": verifier, "client_id": cid}).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST",
                                 headers={"Authorization": "Basic " + basic, "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            tok = json.loads(r.read())
    except urllib.error.HTTPError as ex:
        sys.exit("トークンの取得に失敗しました（%d）: %s" % (ex.code, ex.read().decode("utf-8", "replace")[:300]))
    refresh = tok.get("refresh_token")
    if not refresh:
        sys.exit("更新用トークンが返りませんでした（offline.access の権限を確認してください）。scope: %s" % tok.get("scope"))
    print("取得しました。scope: %s" % tok.get("scope"))

    if a.print_only:
        print(refresh)
        return
    for name, val in (("X_REFRESH_TOKEN", refresh), ("X_CLIENT_ID", cid), ("X_CLIENT_SECRET", csec)):
        r = subprocess.run(["gh", "secret", "set", name, "--repo", a.repo], input=val.encode(), capture_output=True)
        if r.returncode:
            sys.exit("Secret %s の登録に失敗しました: %s" % (name, r.stderr.decode()[:300]))
        print("Secret %s を登録しました。" % name)


if __name__ == "__main__":
    main()
