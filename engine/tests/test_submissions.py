#!/usr/bin/env python3
"""投稿の取り込み〜公開〜非公開化のテスト（テスト用のデータは一時フォルダだけで使い、dist/ やリポジトリには書かない）。

  python3 engine/tests/test_submissions.py
"""
import csv
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIX = Path(__file__).resolve().parent / "fixtures" / "form_responses.csv"
SPORT = REPO / "sports" / "lacrosse"
PRIVATE = ["@example.com", "広報担当", "主催者（テスト）", "非公開のメモ", "保留のテスト", "OB（テスト）"]
failures = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


def run(args, **kw):
    env = dict(os.environ, CORESPORTS_SPORT_DIR=str(SPORT))
    return subprocess.run([sys.executable] + args, env=env, capture_output=True, text=True, **kw)


def all_text(folder):
    return "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in Path(folder).rglob("*") if p.is_file() and p.suffix in (".html", ".json", ".ics"))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="coresports-subs-"))
    try:
        csv_path, out, dist = tmp / "responses.csv", tmp / "submissions.json", tmp / "dist"
        shutil.copy(FIX, csv_path)
        r = run([str(REPO / "engine/scripts/import_submissions.py"), "--csv", str(csv_path), "--out", str(out)])
        print(r.stdout)
        check(out.exists(), "承認した投稿を書き出す")
        data = out.read_text(encoding="utf-8")
        check("メールアドレスらしいもの" in r.stdout, "本文にメールアドレスがある投稿は取り込まずにエラーにする")
        check(r.returncode == 1, "エラーの行があると終了コード 1")
        for s in PRIVATE:
            check(s not in data, "submissions.json に非公開の情報（%s）が入らない" % s)
        check("テスト：他の競技" not in data, "ほかの競技の行は取り込まない")
        check("テスト：保留" not in data, "審査が「保留」の行は取り込まない")
        v = run([str(REPO / "engine/scripts/validate.py"), "--data-only", "--submissions", str(out)])
        check("エラー 0 件" in v.stdout, "取り込んだ submissions.json が検証を通る")

        b = run([str(REPO / "engine/sitegen.py"), "--out", str(dist), "--submissions", str(out), "--today", "2026-12-03"])
        check(b.returncode == 0, "投稿を含めて生成できる " + b.stderr[-300:])
        text = all_text(dist)
        for s in PRIVATE:
            check(s not in text, "生成したページに非公開の情報（%s）が出ない" % s)
        check("<script>alert(1)</script>" not in text, "本文の HTML はエスケープする")
        team = (dist / "teams/waseda-u/index.html").read_text(encoding="utf-8")
        check("チーム提供" in team and "東京都テスト区" in team, "チームページに「チーム提供」の紹介が出る")
        sid = "s20261201-110000"
        ev = dist / "events" / sid / "index.html"
        check(ev.exists() and "主催者提供" in ev.read_text(encoding="utf-8"), "大会・イベント掲載が大会ページになり「主催者提供」が付く")
        cal = (dist / "calendar/index.html").read_text(encoding="utf-8")
        check(sid in cal, "大会一覧に主催者提供の大会が出る")
        kyoto = (dist / "events/jclc2026-sf-kyoto/index.html").read_text(encoding="utf-8")
        check("テスト：はじめての観戦" in kyoto and "読者の投稿" in kyoto, "大会ページに観戦レポートが出る")
        check((dist / "community/s20261201-120000/index.html").exists(), "レポートのページができる")
        check("みんなの投稿" in (dist / "index.html").read_text(encoding="utf-8"), "トップとメニューに「みんなの投稿」が出る")
        acl = (dist / "teams/acl/index.html").read_text(encoding="utf-8")
        check("テスト：はじめての観戦" in acl, "関連するチームのページにレポートが出る")
        check("テスト：チームへの応援メッセージ" in team and "テスト応援団" in team, "チームページに応援メッセージが出る")
        check("テスト：大会への応援メッセージ" in kyoto, "大会ページに応援メッセージが出る")
        check("テスト：長すぎる応援" not in data, "200字を超える応援メッセージは取り込まない")
        check('id="cheer"' in acl and "応援メッセージを送る" in acl, "メッセージのないチームのページにも応援メッセージの募集が出る")

        # 非公開にする
        rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
        for row in rows:
            if row["タイトル"] == "テスト：はじめての観戦":
                row["審査"] = "非公開"
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        run([str(REPO / "engine/scripts/import_submissions.py"), "--csv", str(csv_path), "--out", str(out)])
        check("テスト：はじめての観戦" not in out.read_text(encoding="utf-8"), "「非公開」にした投稿を submissions.json から削除する")
        shutil.rmtree(dist)
        run([str(REPO / "engine/sitegen.py"), "--out", str(dist), "--submissions", str(out), "--today", "2026-12-03"])
        check(not (dist / "community/s20261201-120000").exists(), "非公開にした投稿のページは作られない")
        check("テスト：はじめての観戦" not in all_text(dist), "非公開にした投稿はどのページにも出ない")

        # リポジトリの中の CSV は読まない
        r = run([str(REPO / "engine/scripts/import_submissions.py"), "--csv", str(FIX), "--out", str(out), "--dry-run"])
        check(r.returncode != 0 and "リポジトリの中" in (r.stdout + r.stderr), "リポジトリの中の CSV は取り込まない")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    check(not (SPORT / "submissions.json").exists() or "テスト" not in (SPORT / "submissions.json").read_text(encoding="utf-8"),
          "競技フォルダの submissions.json にテストデータが入っていない")
    print("失敗 %d 件" % len(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
