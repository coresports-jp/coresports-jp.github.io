#!/usr/bin/env python3
"""投稿の取り込み〜公開〜非公開化のテスト（テスト用のデータは一時フォルダだけで使い、dist/ やリポジトリには書かない）。

  python3 engine/tests/test_submissions.py
"""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIX = Path(__file__).resolve().parent / "fixtures" / "form_responses.csv"
SPORT = REPO / "sports" / "lacrosse"
PRIVATE = ["@example.com", "広報担当", "主催者（テスト）", "非公開のメモ", "保留のテスト", "OB（テスト）", "代表（テスト）"]
failures = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


def run(args, sport=None, env_extra=None, **kw):
    env = dict(os.environ, CORESPORTS_SPORT_DIR=str(sport or SPORT), **(env_extra or {}))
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

        # パワーリフティング：自己ベスト（自己申告の記録）と記録のページ
        pl = REPO / "sports" / "powerlifting"
        out2, dist2 = tmp / "pl.json", tmp / "pl-dist"
        r = run([str(REPO / "engine/scripts/import_submissions.py"), "--csv", str(csv_path), "--out", str(out2)], sport=pl)
        d2 = out2.read_text(encoding="utf-8") if out2.exists() else ""
        check("テストリフター" in d2 and "テストベンチ" in d2, "自己ベストを取り込む（ひとことは任意）")
        check("テスト重すぎ" not in d2 and "weight_kg" in r.stdout, "600kg を超える自己ベストは取り込まない")
        for x in PRIVATE:
            check(x not in d2, "自己ベストの submissions.json に非公開の情報（%s）が入らない" % x)
        b = run([str(REPO / "engine/sitegen.py"), "--out", str(dist2), "--submissions", str(out2), "--today", "2026-12-03"], sport=pl)
        check(b.returncode == 0, "自己ベストを含めて生成できる " + b.stderr[-300:])
        recp = (dist2 / "records/index.html").read_text(encoding="utf-8")
        check("テストリフター" in recp and "自己申告の記録" in recp and "公式の記録ではありません" in recp, "記録のページに自己ベストが「自己申告の記録」として出る")
        check(">69.425<" in recp, "トータルに GL（参考）が付く（IPF の式で 69.425）")
        check('content="noindex"' not in recp, "自己ベストがあれば記録のページを検索エンジンに登録する")
        check((dist2 / "tools/gl/index.html").exists(), "GL ポイントの計算のページができる")
        for x in PRIVATE:
            check(x not in all_text(dist2), "生成したページに非公開の情報（%s）が出ない（パワーリフティング）" % x)

        # パデル：メンバー・練習会の募集（掲載期限）と施設体験レポート
        pd = REPO / "sports" / "padel"
        out3, dist3 = tmp / "pd.json", tmp / "pd-dist"
        r = run([str(REPO / "engine/scripts/import_submissions.py"), "--csv", str(csv_path), "--out", str(out3)], sport=pd)
        d3 = out3.read_text(encoding="utf-8") if out3.exists() else ""
        check("テスト：練習会の参加者募集" in d3 and "テスト：施設で体験してみた" in d3, "募集と施設体験レポートを取り込む")
        check("テスト：期限が長すぎる募集" not in d3, "掲載期限が半年を超える募集は取り込まない")
        b = run([str(REPO / "engine/sitegen.py"), "--out", str(dist3), "--submissions", str(out3), "--today", "2026-12-03"], sport=pd)
        check(b.returncode == 0, "募集を含めて生成できる " + b.stderr[-300:])
        rec = (dist3 / "recruit/index.html").read_text(encoding="utf-8") if (dist3 / "recruit/index.html").exists() else ""
        check("テスト：練習会の参加者募集" in rec and "施設提供" in rec, "募集のページに掲載期限内の募集が「施設提供」で出る")
        check("テスト：期限切れの募集" not in all_text(dist3), "掲載期限を過ぎた募集はどのページにも出ない")
        ven = (dist3 / "venues/padel-plus-niseko/index.html").read_text(encoding="utf-8")
        check("テスト：練習会の参加者募集" in ven and "テスト：施設で体験してみた" in ven, "施設のページに募集と施設体験レポートが出る")
        check("メンバー募集</a>" in (dist3 / "index.html").read_text(encoding="utf-8"), "募集があるとメニューに「メンバー募集」が出る")
        for x in PRIVATE:
            check(x not in all_text(dist3), "生成したページに非公開の情報（%s）が出ない（パデル）" % x)
        b = run([str(REPO / "engine/sitegen.py"), "--out", str(dist3), "--submissions", str(out3), "--today", "2027-04-01"], sport=pd)
        check(not (dist3 / "recruit/index.html").exists(), "すべての募集の掲載期限が過ぎたら募集のページを作らない")

        # 記事へのコメント（専用のフォーム。競技と記事は「記事のURL」から）
        ccsv, out4, dist4, psite = tmp / "comments.csv", tmp / "pd-comments.json", tmp / "pd-comments-dist", tmp / "portal-site.json"
        shutil.copy(FIX.parent / "comment_responses.csv", ccsv)
        r = run([str(REPO / "engine/scripts/import_submissions.py"), "--csv", str(ccsv), "--out", str(out4)], sport=pd)
        d4 = out4.read_text(encoding="utf-8") if out4.exists() else ""
        check("テスト：わかりやすい記事でした。" in d4 and "beginner-what-is-padel" in d4, "承認したコメントを記事あてに取り込む")
        check("テスト：保留のコメント" not in d4, "審査が空のコメントは取り込まない")
        check("テスト：ラクロスのコメント" not in d4, "ほかの競技の記事へのコメントは取り込まない")
        check("テスト：ない記事へのコメント" not in d4 and "no-such-article" in r.stdout, "公開中の記事にないコメントは取り込まずにエラー")
        check("test@example.com" not in d4, "メールアドレスを含むコメントは取り込まない")
        check("テスト：長すぎる" not in d4 and "500" in r.stdout, "500字を超えるコメントは取り込まない")
        check("テスト：URLが不正" not in d4 and "記事のURLを読めません" in r.stdout, "記事のURLが読めない行はエラー")
        check("非公開のメモ" not in d4, "審査メモは取り込まない")
        v = run([str(REPO / "engine/scripts/validate.py"), "--data-only", "--submissions", str(out4)], sport=pd)
        check("エラー 0 件" in v.stdout, "取り込んだコメントが検証を通る " + v.stdout[-300:])
        # フォームが未設定：承認済みのコメントだけ表示し、入力欄は出さない
        psite.write_text('{"sports": [], "comment_form": {"action": ""}}', encoding="utf-8")
        env_site = dict(CORESPORTS_PORTAL_SITE=str(psite))
        b = run([str(REPO / "engine/sitegen.py"), "--out", str(dist4), "--submissions", str(out4), "--today", "2026-12-03"], sport=pd, env_extra=env_site)
        check(b.returncode == 0, "コメントを含めて生成できる " + b.stderr[-300:])
        art = (dist4 / "notes/beginner-what-is-padel/index.html").read_text(encoding="utf-8")
        check("この記事へのコメント" in art and "テスト：わかりやすい記事でした。" in art and "読者の投稿" in art, "記事にコメントが「読者の投稿」で出る")
        check(">読者 ・" in art, "表示名のないコメントは「読者」と表示する")
        check("<script>alert(1)</script>" not in art and "&#123;&#123;root&#125;&#125;" in art and "テスト&#123;&#123;site_title" in art,
              "コメントの HTML と {{…}} はエスケープする")
        check("data-comment-form" not in art, "フォームが未設定なら入力欄を出さない")
        other = (dist4 / "notes/beginner-watching/index.html").read_text(encoding="utf-8")
        check('id="comments"' not in other, "フォームが未設定でコメントもない記事にはコメント欄を出さない")
        # フォームを設定：入力欄が出る（送信先は Google フォーム。ページを開いただけでは送らない）
        psite.write_text(json.dumps({"sports": [], "comment_form": {"action": "https://docs.google.com/forms/d/e/TEST_FORM/formResponse",
                         "entries": {"article": "entry.1", "body": "entry.2", "name": "entry.3", "consent": "entry.4"}, "consent_value": "同意する"}}), encoding="utf-8")
        shutil.rmtree(dist4)
        b = run([str(REPO / "engine/sitegen.py"), "--out", str(dist4), "--submissions", str(out4), "--today", "2026-12-03"], sport=pd, env_extra=env_site)
        other = (dist4 / "notes/beginner-watching/index.html").read_text(encoding="utf-8")
        check(b.returncode == 0 and "data-comment-form" in other and "TEST_FORM/formResponse" in other, "フォームを設定すると全記事に入力欄が出る")
        check('<script src="https://docs.google.com' not in other and '<iframe' not in other, "フォームを埋め込まない（ページを開いただけでは送信しない）")
        psite.write_text('{"sports": [], "comment_form": {"action": "https://example.com/formResponse", "entries": {}}}', encoding="utf-8")
        b = run([str(REPO / "engine/sitegen.py"), "--out", str(dist4), "--submissions", str(out4), "--today", "2026-12-03"], sport=pd, env_extra=env_site)
        check(b.returncode != 0 and "comment_form" in (b.stdout + b.stderr), "Google フォーム以外の送信先は止める")

        # 応援メッセージ（専用のフォーム。競技とあて先は「ページのURL」から）
        hcsv, out5, dist5 = tmp / "cheers.csv", tmp / "pd-cheers.json", tmp / "pd-cheers-dist"
        shutil.copy(FIX.parent / "cheer_responses.csv", hcsv)
        r = run([str(REPO / "engine/scripts/import_submissions.py"), "--csv", str(hcsv), "--out", str(out5)], sport=pd)
        d5 = out5.read_text(encoding="utf-8") if out5.exists() else ""
        check("テスト：大会がんばってください！" in d5 and '"related_event_id": "jpc10-main-amagasaki"' in d5, "承認した応援メッセージを大会あてに取り込む")
        check("テスト：保留の応援" not in d5 and "テスト：ラクロスの応援" not in d5, "未審査・ほかの競技の応援メッセージは取り込まない")
        check("テスト：ない大会への応援" not in d5 and "no-such-event" in r.stdout, "ない大会への応援メッセージはエラー")
        check("テスト：URLが不正な応援" not in d5 and "ページのURLを読めません" in r.stdout, "チーム・大会のページでないURLはエラー")
        check("テスト：名前のない応援" not in d5, "表示名のない応援メッセージは取り込まない")
        check("非公開のメモ" not in d5, "審査メモは取り込まない（応援メッセージ）")
        psite.write_text(json.dumps({"sports": [], "cheer_form": {"action": "https://docs.google.com/forms/d/e/CHEER_FORM/formResponse",
                         "entries": {"page": "entry.11", "body": "entry.12", "name": "entry.13", "consent": "entry.14"}, "consent_value": "同意する"}}), encoding="utf-8")
        b = run([str(REPO / "engine/sitegen.py"), "--out", str(dist5), "--submissions", str(out5), "--today", "2026-12-03"], sport=pd, env_extra=env_site)
        check(b.returncode == 0, "応援メッセージの入力欄を含めて生成できる " + b.stderr[-300:])
        evp = (dist5 / "events/jpc10-main-amagasaki/index.html").read_text(encoding="utf-8")
        check("テスト：大会がんばってください！" in evp and 'data-kind="cheer"' in evp and "CHEER_FORM/formResponse" in evp
              and "https://coresports.jp/padel/events/jpc10-main-amagasaki/" in evp, "大会のページに応援メッセージと入力欄が出る")
        check("submit/#cheer" not in evp, "入力欄があるときは情報掲載ページへのボタンを出さない")
        psite.write_text('{"sports": [], "cheer_form": {"action": "https://example.com/formResponse", "entries": {}}}', encoding="utf-8")
        b = run([str(REPO / "engine/sitegen.py"), "--out", str(dist5), "--submissions", str(out5), "--today", "2026-12-03"], sport=pd, env_extra=env_site)
        check(b.returncode != 0 and "cheer_form" in (b.stdout + b.stderr), "応援メッセージも Google フォーム以外の送信先は止める")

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
