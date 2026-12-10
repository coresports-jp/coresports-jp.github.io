#!/usr/bin/env python3
"""PR が「大会の中止（cancelled）への変更だけ」かを機械的に確かめる。自動マージしてよいかの判定用。

  python3 scripts/check_cancel_only.py --base origin/main [--head HEAD] [--max-events 5]

合格（終了コード 0）の条件（すべて満たすこと）:
  1. base...head で変わったファイルが sports/<slug>/events.json 1つだけ
  2. series・venues・teams・leagues など events 以外のキーは変わらない
  3. 大会の追加・削除がない（IDの集合が同じ）
  4. 変わった大会はすべて status が cancelled になっており、scheduled/postponed からの変更である
     （すでに cancelled のものは変更不可）
  5. 変わってよいのは status・status_note（空でない文字列）・checked_at・history（末尾に1件追加、既存は不変）だけ
     日程・開催地・区分・sources など、ほかの項目は一切変えない
  6. 変わった大会は --max-events 件以下、差分の行数は 60 行以下
不合格（終了コード 1）は理由を表示する。自動マージは合格したときだけ。
"""
import argparse
import json
import subprocess
import sys

ALLOWED = {"status", "status_note", "checked_at", "history"}


def git(*a):
    return subprocess.run(["git", *a], check=True, capture_output=True, text=True).stdout


def check(base, head, max_events=5, max_lines=60):
    errs = []
    files = [f for f in git("diff", "--name-only", "%s...%s" % (base, head)).split("\n") if f]
    if len(files) != 1 or not (files[0].startswith("sports/") and files[0].endswith("/events.json")
                               and files[0].count("/") == 2):
        return ["変更ファイルが sports/<slug>/events.json 1つだけではない: %s" % files], None
    path = files[0]
    nstat = git("diff", "--numstat", "%s...%s" % (base, head), "--", path).split()
    if len(nstat) < 2 or nstat[0] == "-" or int(nstat[0]) + int(nstat[1]) > max_lines:
        errs.append("差分が大きい（%s 行）" % ("+".join(nstat[:2]) if nstat else "?"))
    old = json.loads(git("show", "%s:%s" % (base, path)))
    new = json.loads(git("show", "%s:%s" % (head, path)))
    for k in set(old) | set(new):
        if k != "events" and old.get(k) != new.get(k):
            errs.append("events 以外のキー %r が変わっている" % k)
    o = {e["id"]: e for e in old["events"]}
    n = {e["id"]: e for e in new["events"]}
    if set(o) != set(n) or len(old["events"]) != len(new["events"]):
        errs.append("大会の追加・削除がある: +%s -%s" % (sorted(set(n) - set(o)), sorted(set(o) - set(n))))
    changed = []
    for i in sorted(set(o) & set(n)):
        a, b = o[i], n[i]
        if a == b:
            continue
        changed.append(i)
        if a.get("status") not in ("scheduled", "postponed") or b.get("status") != "cancelled":
            errs.append("%s: status が scheduled/postponed → cancelled ではない（%s → %s）" % (i, a.get("status"), b.get("status")))
        diff = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
        if diff - ALLOWED:
            errs.append("%s: 変えてはいけない項目が変わっている: %s" % (i, sorted(diff - ALLOWED)))
        note = b.get("status_note")
        if not isinstance(note, str) or not note.strip():
            errs.append("%s: status_note が空" % i)
        ha, hb = a.get("history", []), b.get("history", [])
        if len(hb) != len(ha) + 1 or hb[:len(ha)] != ha:
            errs.append("%s: history は既存を変えず末尾に1件だけ追加する" % i)
    if not changed:
        errs.append("変わった大会がない")
    if len(changed) > max_events:
        errs.append("変わった大会が多い（%d 件 > %d）" % (len(changed), max_events))
    return errs, (path, changed)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--max-events", type=int, default=5)
    a = ap.parse_args()
    errs, info = check(a.base, a.head, a.max_events)
    if errs:
        print("不合格（自動マージしない）:")
        for e in errs:
            print(" -", e)
        sys.exit(1)
    print("合格: %s の中止への変更だけ（%s）" % (info[0], ", ".join(info[1])))


if __name__ == "__main__":
    main()
