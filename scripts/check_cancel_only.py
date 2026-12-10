#!/usr/bin/env python3
"""PR が「events.json の中止（cancelled）への変更だけ」かを機械的に確かめる。

使い方: python3 scripts/check_cancel_only.py [--base origin/main] [--head HEAD]
合格（終了コード0）の条件:
  - 変更ファイルがすべて sports/<slug>/events.json
  - 大会の追加・削除がない。events 以外のキー（series・venues・teams・leagues など）が変わらない
  - 変更された大会は、status が scheduled/postponed から cancelled に変わったものだけ
  - その大会で変わってよい項目は status・status_note・history・checked_at・sources だけ
    （日付・会場・games・tickets などは変えない）
  - status_note が空でない／history は追記だけ（既存の履歴を変えない）／sources は追加のみ
  - 変更された大会は1ファイルあたり最大 3 件
合格しない場合は理由を出して終了コード 1（人間のレビューに回す）。
"""
import argparse, json, re, subprocess, sys

ALLOWED = {"status", "status_note", "history", "checked_at", "sources"}
MAX_EVENTS = 3


def git(*a):
    return subprocess.run(["git", *a], check=True, capture_output=True, text=True).stdout


def load(ref, path):
    return json.loads(git("show", f"{ref}:{path}"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--head", default="HEAD")
    a = ap.parse_args()
    base = git("merge-base", a.base, a.head).strip()
    files = [f for f in git("diff", "--name-only", base, a.head).splitlines() if f]
    errs = []
    if not files:
        errs.append("変更ファイルがない")
    for f in files:
        if not re.fullmatch(r"sports/[a-z0-9-]+/events\.json", f):
            errs.append(f"events.json 以外のファイルが変わっている: {f}")
    if errs:
        return fail(errs)
    n_changed = 0
    for f in files:
        old, new = load(base, f), load(a.head, f)
        for k in set(old) | set(new):
            if k != "events" and old.get(k) != new.get(k):
                errs.append(f"{f}: events 以外のキー '{k}' が変わっている")
        oe = {e["id"]: e for e in old["events"]}
        ne = {e["id"]: e for e in new["events"]}
        if set(oe) != set(ne):
            errs.append(f"{f}: 大会の追加・削除がある: {sorted(set(oe) ^ set(ne))}")
            continue
        changed = [i for i in oe if oe[i] != ne[i]]
        if len(changed) > MAX_EVENTS:
            errs.append(f"{f}: 変更された大会が {len(changed)} 件（上限 {MAX_EVENTS}）")
        for i in changed:
            o, n = oe[i], ne[i]
            n_changed += 1
            if n.get("status") != "cancelled" or o.get("status") not in ("scheduled", "postponed"):
                errs.append(f"{i}: status が scheduled/postponed → cancelled の変更ではない（{o.get('status')} → {n.get('status')}）")
            diff = {k for k in set(o) | set(n) if o.get(k) != n.get(k)}
            if diff - ALLOWED:
                errs.append(f"{i}: 中止以外の項目が変わっている: {sorted(diff - ALLOWED)}")
            if not str(n.get("status_note", "")).strip():
                errs.append(f"{i}: status_note が空")
            oh, nh = o.get("history", []), n.get("history", [])
            if nh[:len(oh)] != oh or len(nh) <= len(oh):
                errs.append(f"{i}: history が追記だけになっていない")
            if any(s not in n.get("sources", []) for s in o.get("sources", [])):
                errs.append(f"{i}: 既存の sources が消えている")
    if not errs and n_changed == 0:
        errs.append("変更された大会がない")
    if errs:
        return fail(errs)
    print(f"合格: 中止への変更のみ（{n_changed} 件）。差分が小さいことを確認しました。")
    return 0


def fail(errs):
    print("不合格（人間のレビューが必要）:")
    for e in errs:
        print(" -", e)
    return 1


if __name__ == "__main__":
    sys.exit(main())
