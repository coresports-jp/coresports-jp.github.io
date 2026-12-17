#!/usr/bin/env python3
"""公式情報チェックの PR が「中止への変更だけ」かを判定する（自動マージの条件）。

PR のコードは実行しない。API で取った events.json（データ）を JSON として読み比べるだけ。
条件（すべて満たすときだけ eligible）:
  - 変更ファイルが sports/<slug>/events.json だけ
  - events 以外のキー（venues など）は変更なし
  - 大会の追加・削除なし
  - 変更された大会は、status が scheduled → cancelled になり、
    変更してよいキーは status・status_note・checked_at・history だけ
    （history は既存の記録を変えず、末尾に1件追加するだけ）
  - 変更が1件以上ある
環境変数 REPO・PR（番号）・BASE_SHA・HEAD_SHA が必要。判定は標準出力と終了コード（0=自動マージ可、1=不可）で返す。
"""
import base64
import json
import os
import re
import subprocess
import sys

ALLOWED_KEYS = {"status", "status_note", "checked_at", "history"}
PATH_RE = re.compile(r"^sports/[a-z0-9-]+/events\.json$")


def gh(path):
    out = subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def load(repo, path, sha):
    r = gh(f"repos/{repo}/contents/{path}?ref={sha}")
    return json.loads(base64.b64decode(r["content"]).decode("utf-8"))


def check_file(base, head):
    """問題があれば理由（文字列）のリストを返す。変更件数も返す。"""
    problems, changed = [], 0
    for k in (set(base) | set(head)) - {"events"}:
        if base.get(k) != head.get(k):
            problems.append(f"events 以外のキー `{k}` が変更されている")
    be = {e["id"]: e for e in base.get("events", [])}
    he = {e["id"]: e for e in head.get("events", [])}
    if set(be) != set(he):
        problems.append("大会の追加または削除がある: " + ", ".join(sorted(set(be) ^ set(he))))
    for i in sorted(set(be) & set(he)):
        b, h = be[i], he[i]
        if b == h:
            continue
        changed += 1
        diff = {k for k in set(b) | set(h) if b.get(k) != h.get(k)}
        if not diff <= ALLOWED_KEYS:
            problems.append(f"{i}: 変更してよいキー以外が変わっている: {sorted(diff - ALLOWED_KEYS)}")
        if not (b.get("status") == "scheduled" and h.get("status") == "cancelled"):
            problems.append(f"{i}: scheduled → cancelled の変更ではない（{b.get('status')} → {h.get('status')}）")
        bh, hh = b.get("history", []), h.get("history", [])
        if not (len(hh) == len(bh) + 1 and hh[: len(bh)] == bh):
            problems.append(f"{i}: history が「末尾に1件追加」だけではない")
    return problems, changed


def main():
    repo, pr = os.environ["REPO"], os.environ["PR"]
    base_sha, head_sha = os.environ["BASE_SHA"], os.environ["HEAD_SHA"]
    files = [f["filename"] for f in gh(f"repos/{repo}/pulls/{pr}/files?per_page=100")]
    problems, total = [], 0
    if not files:
        problems.append("変更ファイルがない")
    for f in files:
        if not PATH_RE.match(f):
            problems.append(f"対象外のファイルが変更されている: {f}")
            continue
        p, n = check_file(load(repo, f, base_sha), load(repo, f, head_sha))
        problems += [f"{f}: {x}" for x in p]
        total += n
    if not problems and total == 0:
        problems.append("大会データに変更がない")
    if problems:
        print("自動マージの対象外:")
        for x in problems:
            print(" -", x)
        return 1
    print(f"自動マージの対象: 中止への変更 {total} 件のみ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
