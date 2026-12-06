#!/usr/bin/env python3
"""投稿フォーム（Google フォーム）の回答を、承認したものだけ submissions.json に取り込む。

  python3 sport.py lacrosse import_submissions --csv ~/Downloads/投稿.csv --dry-run
  python3 sport.py lacrosse import_submissions --csv ~/Downloads/投稿.csv

- CSV は、回答のスプレッドシートを「ファイル → ダウンロード → CSV」で保存したもの。リポジトリの中に置かない。
- 取り込むのは「競技」がこの競技で、「審査」が「承認」の行だけ。「非公開」「却下」の行が submissions.json にあれば削除する。
- メールアドレス・投稿者と団体との関係・審査メモは取り込まない（公開する項目だけを書き出す）。
- 列の名前は docs/submissions.md の表のとおり。取り込んだあとは build・validate をして、PR で公開する。
- 記事へのコメント（専用のフォーム。列「記事のURL」「コメント」）も同じコマンドで取り込める。競技と記事は「記事のURL」から決める。
- 応援メッセージ（専用のフォーム。列「ページのURL」「応援メッセージ」）も同じ。競技とあて先のチーム・大会は「ページのURL」から決める。
"""
import argparse
import csv
import datetime as dt
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import corelib as L  # noqa: E402

TYPE_BY_LABEL = {"チーム紹介": "team_profile", "施設紹介": "venue_profile", "大会・イベント掲載": "event_listing", "観戦・参加レポート": "report", "応援メッセージ": "cheer",
                 "自己ベスト報告": "personal_best", "メンバー・練習会募集": "recruit"}
# CSV の列名 → fields の項目（種類ごとに使う列だけを取り込む）
FIELD_COLUMNS = {
    "team_profile": {"活動拠点": "base_area", "活動内容": "activities", "チームの公式サイト": "website", "チームのSNS": "sns", "メンバー募集": "recruiting",
                     "募集の案内ページ": "recruiting_url"},
    "venue_profile": {"施設の公式サイト": "website", "予約ページ": "booking_url", "屋内・屋外": "indoor", "初心者向けレッスン": "lessons",
                      "体験会": "trial", "レンタル用具": "rental"},
    "event_listing": {"区分": "category", "種類": "event_kind", "開催日": "date", "終了日": "date_end", "開始時刻": "start_time",
                      "都道府県": "region", "開催場所": "venue_name", "主催者": "organizer", "対象者": "target", "初心者の参加": "beginner_ok",
                      "観戦": "spectators_ok", "参加費": "fee", "申込の締切": "deadline", "公式ページのURL": "official_url", "申込ページのURL": "entry_url"},
    "report": {"観戦か参加か": "kind"},
    "cheer": {},
    "personal_best": {"種目": "lift", "重さ（kg）": "weight_kg", "用具": "equipment", "男女": "sex", "階級": "weight_class", "体重（kg）": "bodyweight_kg",
                      "達成日": "achieved_on", "大会か練習か": "setting"},
    "recruit": {"募集の種類": "kind", "団体名": "organizer", "活動地域（都道府県）": "region", "活動地域（市区町村）": "area", "活動日時": "schedule",
                "募集の対象者": "target", "費用": "fee", "初心者の参加（募集）": "beginner_ok", "募集の案内ページのURL": "contact_url", "掲載期限": "expires"},
    "comment": {},
}
# 本文の列。フォームで種類ごとに文字数の上限を変えるため、応援メッセージ・自己ベストは専用の質問でもよい（どちらか空でないほうを使う）
BODY_COLUMNS = {"cheer": ["応援メッセージ（200文字以内）", "応援メッセージ", "本文"], "personal_best": ["ひとこと（200文字以内）", "本文"], "comment": ["コメント"]}
SHORT_TYPES = ("cheer", "personal_best")   # 題名なし・本文は200字まで
PAGE_URL_RE = re.compile(r"^https://[^/]+/([a-z][a-z0-9-]*)/(teams|events)/([A-Za-z0-9][A-Za-z0-9_-]*)/?(?:[?#].*)?$")
ARTICLE_URL_RE = re.compile(r"^https://[^/]+/([a-z][a-z0-9-]*)/notes/([a-z0-9][a-z0-9-]*)/?(?:[?#].*)?$")
PRIVATE_COLUMNS = {"メールアドレス", "投稿者と団体との関係", "審査メモ"}   # 読み込まない
LIMITS = {"title": 80, "body": 3000, "author_display_name": 30}
YES = {"できる", "はい", "あり", "募集中", "true", "TRUE"}
NO = {"できない", "いいえ", "なし", "募集していない", "false", "FALSE"}


def clean(text, limit=None):
    """制御文字を除き、改行をそろえ、前後の空白を取る（HTML はページを作るときにエスケープする）。"""
    if text is None:
        return ""
    text = unicodedata.normalize("NFC", str(text)).replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(ch for ch in text if ch == "\n" or unicodedata.category(ch)[0] != "C")
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if limit and len(text) > limit:
        raise ValueError("%d文字を超えています（%d文字）" % (limit, len(text)))
    return text


def parse_ts(value):
    """Google フォームのタイムスタンプ（例 2026/12/01 10:23:45）。"""
    for fmt in ("%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            return dt.datetime.strptime(value.strip(), fmt)
        except ValueError:
            pass
    raise ValueError("タイムスタンプを読めません: %r" % value)


def norm_date(value):
    value = clean(value)
    if not value:
        return ""
    m = re.fullmatch(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", value)
    if not m:
        raise ValueError("日付は YYYY/MM/DD: %r" % value)
    return "%04d-%02d-%02d" % tuple(int(x) for x in m.groups())


def to_bool(value):
    v = clean(value)
    if v in YES:
        return True
    if v in NO:
        return False
    return None


def is_comment_row(row):
    """記事へのコメントのフォームの行（「投稿の種類」の列がなく「コメント」の列がある）。"""
    return "コメント" in row and not clean(row.get("投稿の種類"))


def is_cheer_row(row):
    """応援メッセージのフォームの行（「投稿の種類」の列がなく「ページのURL」の列がある）。"""
    return "ページのURL" in row and not clean(row.get("投稿の種類"))


def cheer_target(row):
    """「ページのURL」から（競技のslug, "teams"/"events", ID）。読めなければ (None, None, None)。"""
    m = PAGE_URL_RE.match(clean(row.get("ページのURL")))
    return m.groups() if m else (None, None, None)


def comment_target(row):
    """「記事のURL」から（競技のslug, 記事のslug）。読めなければ (None, None)。"""
    m = ARTICLE_URL_RE.match(clean(row.get("記事のURL")))
    return (m.group(1), m.group(2)) if m else (None, None)


def row_to_submission(row, existing):
    t = "comment" if is_comment_row(row) else "cheer" if is_cheer_row(row) else TYPE_BY_LABEL.get(clean(row.get("投稿の種類")))
    if not t:
        raise ValueError("投稿の種類が不明です: %r" % row.get("投稿の種類"))
    ts = parse_ts(row["タイムスタンプ"])
    sid = "s%s-%s" % (ts.strftime("%Y%m%d"), ts.strftime("%H%M%S"))
    reviewed = norm_date(row.get("確認日")) or L.today_jst().isoformat()
    old = existing.get(sid, {})
    s = {"submission_id": sid, "type": t,
         "title": "" if t in SHORT_TYPES + ("comment",) else clean(row.get("タイトル"), LIMITS["title"]),
         "body": clean(next((row[c] for c in BODY_COLUMNS.get(t, ["本文"]) if clean(row.get(c))), ""),
                       L.CHEER_MAX if t in SHORT_TYPES else L.COMMENT_MAX if t == "comment" else LIMITS["body"]),
         "related_article_slug": comment_target(row)[1] if t == "comment" else "",
         "author_display_name": clean(row.get("表示名"), LIMITS["author_display_name"]),
         "related_event_id": clean(row.get("大会ID")), "related_team_id": clean(row.get("チームID")), "related_venue_id": clean(row.get("施設ID")),
         "source_url": clean(row.get("確認したURL")),
         "permission_confirmed": clean(row.get("掲載の許諾")).startswith("同意"),
         "moderation_status": "published",
         "submitted_at": ts.date().isoformat(), "reviewed_at": reviewed,
         "published_at": old.get("published_at") or reviewed, "updated_at": reviewed}
    if is_cheer_row(row):
        _, kind, target = cheer_target(row)
        s["related_team_id" if kind == "teams" else "related_event_id"] = target
    fields = {}
    for col, key in FIELD_COLUMNS[t].items():
        raw = row.get(col)
        if raw is None or not clean(raw):
            continue
        if key in ("date", "date_end", "achieved_on", "expires"):
            fields[key] = norm_date(raw)
        elif key in ("weight_kg", "bodyweight_kg"):
            x = L.num(clean(raw).replace("ｋｇ", "").replace("，", "."))
            if x is None:
                raise ValueError("%s は数字で: %r" % (col, raw))
            fields[key] = x
        elif key in ("beginner_ok", "spectators_ok", "recruiting", "lessons", "trial"):
            b = to_bool(raw)
            fields[key] = b if b is not None else clean(raw, 200)
        elif key == "sns":
            fields[key] = [u for u in (clean(x) for x in clean(raw).split()) if u]
        else:
            fields[key] = clean(raw, 300)
    if fields:
        s["fields"] = fields
    return {k: v for k, v in s.items() if v not in ("", None, [], {})}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", required=True, help="回答のスプレッドシートを CSV で保存したファイル（リポジトリの外に置く）")
    ap.add_argument("--out", default=str(L.SUBMISSIONS_FILE))
    ap.add_argument("--events", default=str(L.EVENTS_FILE))
    ap.add_argument("--dry-run", action="store_true", help="書き出さずに結果だけ表示")
    args = ap.parse_args(argv)
    csv_path = Path(args.csv).expanduser().resolve()
    if L.REPO in csv_path.parents:
        raise SystemExit("CSV をリポジトリの中に置かないでください（メールアドレスが含まれます）: %s" % csv_path)
    site = L.load_site()
    data = L.load_events(args.events)
    out = Path(args.out)
    current = L.load_json(out)["submissions"] if out.exists() else []
    existing = {s["submission_id"]: s for s in current}
    added, updated, removed, errors = [], [], [], []
    published = {a["slug"] for a in L.load_articles() if a.get("status") == "published"}
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):
            row = {k.strip(): v for k, v in row.items() if k and k.strip() not in PRIVATE_COLUMNS}
            if is_comment_row(row):
                sport, _ = comment_target(row)
                if sport is None:
                    if clean(row.get("審査")) == "承認":   # 未審査・却下の行の不正なURLは報告しない
                        errors.append("%d行目: 記事のURLを読めません（https://coresports.jp/<競技>/notes/<記事>/ の形）: %r" % (i, row.get("記事のURL")))
                    continue
                if sport != L.SPORT_SLUG:
                    continue
            elif is_cheer_row(row):
                sport, _, _ = cheer_target(row)
                if sport is None:
                    if clean(row.get("審査")) == "承認":
                        errors.append("%d行目: ページのURLを読めません（https://coresports.jp/<競技>/teams/<ID>/ か /events/<ID>/ の形）: %r" % (i, row.get("ページのURL")))
                    continue
                if sport != L.SPORT_SLUG:
                    continue
            elif clean(row.get("競技")) != site["sport_name"]:
                continue
            status = clean(row.get("審査"))
            try:
                ts = parse_ts(row["タイムスタンプ"])
            except (KeyError, ValueError) as ex:
                errors.append("%d行目: %s" % (i, ex))
                continue
            sid = "s%s-%s" % (ts.strftime("%Y%m%d"), ts.strftime("%H%M%S"))
            if status in ("非公開", "却下"):
                if sid in existing:
                    existing.pop(sid)
                    removed.append(sid)
                continue
            if status != "承認":
                continue
            try:
                s = row_to_submission(row, existing)
            except ValueError as ex:
                errors.append("%d行目（%s）: %s" % (i, sid, ex))
                continue
            errs = L.check_submission(s, events={e["id"] for e in data["events"]}, teams={t["id"] for t in data.get("teams", [])},
                                      venues={v["id"] for v in data.get("venues", [])}, categories=L.CATEGORIES, articles=published)
            if errs:
                errors += ["%d行目: %s" % (i, x) for x in errs]
                continue
            (updated if sid in existing else added).append(sid)
            existing[sid] = s
    for e in errors:
        print("エラー: " + e)
    print("追加 %d 件、更新 %d 件、削除 %d 件%s" % (len(added), len(updated), len(removed), "（エラーの行は取り込んでいません）" if errors else ""))
    for sid in added:
        print("  + %s %s" % (sid, existing[sid].get("title") or existing[sid].get("body", "")[:30] or existing[sid]["type"]))
    for sid in removed:
        print("  - %s" % sid)
    if args.dry_run:
        print("（--dry-run のため書き出していません）")
        return 1 if errors else 0
    body = {"schema_version": 1, "_comment": "投稿フォームで受け付け、編集部が承認した投稿（公開する項目だけ）。import_submissions.py が書き出す。手で直すときは validate を通す。",
            "submissions": sorted(existing.values(), key=lambda s: s["submission_id"])}
    out.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("書き出し: %s" % out)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
