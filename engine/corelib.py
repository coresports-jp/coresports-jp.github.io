"""CoreSports 共通エンジンのライブラリ：大会データと記事の読み込み、日本時間の扱い。

対象の競技フォルダは環境変数 CORESPORTS_SPORT_DIR（例 sports/lacrosse）。ルートの build.py / validate.py が競技ごとに設定して呼ぶ。

build.py / scripts/validate.py / scripts/diff_events.py から共通で使う。
標準ライブラリのみ（Python 3.9 以上）。
"""
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    JST = ZoneInfo("Asia/Tokyo")
except Exception:  # zoneinfo が使えない環境向け
    JST = dt.timezone(dt.timedelta(hours=9), "JST")

import os

ENGINE = Path(__file__).resolve().parent                     # 共通エンジン（テンプレート・CSS・JS）
REPO = ENGINE.parent
ROOT = Path(os.environ.get("CORESPORTS_SPORT_DIR", REPO / "sports" / "lacrosse")).resolve()   # 競技フォルダ
SPORT_SLUG = ROOT.name                                       # URL のパス（coresports.jp/<slug>/）
EVENTS_FILE = ROOT / "events.json"
ARTICLES_DIR = ROOT / "articles"
SITE_FILE = ROOT / "site.json"
SPORT_FILE = ROOT / "sport.json"   # 競技ごとに変える設定（区分・男女・順位表の項目）

WEEKDAYS = "月火水木金土日"
SPORT = json.loads(SPORT_FILE.read_text(encoding="utf-8"))
CATEGORIES = SPORT["categories"]
TEAM_KINDS = SPORT["team_kinds"]
DIVISIONS = SPORT["divisions"]
STATUSES = {"scheduled": "開催予定", "postponed": "延期", "cancelled": "中止"}
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SHORTCODE_RE = re.compile(r"\{\{(event|date|venue|results):([a-z0-9-]+)\}\}")   # 大会IDを参照
REF_RE = re.compile(r"\{\{(team|league|standings):([a-z0-9-]+)\}\}")            # チーム・リーグIDを参照

# 記事の種類（前付け type）。label は一覧の表示名、en はカバーの英字
ARTICLE_TYPES = {
    "memo": {"label": "観戦メモ", "en": "MATCH NOTE"},
    "preview": {"label": "対戦カード", "en": "PREVIEW"},
    "recap": {"label": "試合結果まとめ", "en": "RESULTS"},
    "standings": {"label": "順位表まとめ", "en": "STANDINGS"},
    "feature": {"label": "特集", "en": "FEATURE"},
    "roundup": {"label": "大会まとめ", "en": "ROUNDUP"},
}
LIST_FIELDS = ("events", "leagues", "teams")


# ASP（アフィリエイト）の広告コード・リンクのドメイン。ads.json にあれば、プライバシーポリシーへの記載（site.json の tracking_disclosed）が必要
ASP_HOSTS = {"a8": r"a8\.net", "moshimo": r"moshimo\.com", "valuecommerce": r"valuecommerce\.(?:com|ne\.jp)",
             "accesstrade": r"accesstrade\.net", "afb": r"afi-b\.com", "felmat": r"felmat\.net", "rentracks": r"rentracks\.jp",
             "rakuten_affiliate": r"afl\.rakuten\.co\.jp|hb\.afl\.rakuten", "amazon_associates": r"amzn\.to|amazon\.co\.jp/[^\"']*[?&]tag="}


def og_key(spec):
    """OGP 画像の内容（題名・日付など）の指紋。make_og.py が画像の JPEG コメントに入れ、ビルドが照合する。"""
    raw = json.dumps([spec.get(k, "") for k in ("label", "title", "sub")], ensure_ascii=False)
    # og2: 画像の中の「AI生成イメージ」の表記をやめた版（それより前の画像は使わない）
    return "coresports-og2:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def og_stamp(path):
    """JPEG のコメント（COM）を読む。なければ None。"""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker, size = data[i + 1], int.from_bytes(data[i + 2:i + 4], "big")
        if marker == 0xFE:
            return data[i + 4:i + 2 + size].decode("utf-8", "replace")
        if marker == 0xDA:   # 画像データの始まり
            return None
        i += 2 + size
    return None


def today_jst():
    return dt.datetime.now(JST).date()


def parse_date(value):
    """YYYY-MM-DD を date に。不正なら ValueError。"""
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("日付は YYYY-MM-DD 形式で指定してください: %r" % (value,))
    return dt.date.fromisoformat(value)


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_site():
    return load_json(SITE_FILE)


def load_events(path=EVENTS_FILE):
    return load_json(path)


def parse_front_matter(text):
    """--- で囲んだ key: value 形式の前付けを読む（依存ライブラリなし）。"""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    head = text[4:end]
    body = text[end + 4:].lstrip("\n")
    meta = {}
    for line in head.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise ValueError("前付けの行を解釈できません: %r" % line)
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip()
    for k in LIST_FIELDS:
        if k in meta:
            meta[k] = [x.strip() for x in meta[k].strip("[]").split(",") if x.strip()]
    return meta, body


def load_articles(directory=ARTICLES_DIR):
    articles = []
    for path in sorted(Path(directory).glob("*.md")):
        meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
        meta["_path"] = path
        meta["_body"] = body
        for k in LIST_FIELDS:
            meta.setdefault(k, [])
        meta.setdefault("type", "memo")
        meta.setdefault("author", "editorial")
        articles.append(meta)
    return articles


def event_when(event, today=None):
    """日本時間の今日を基準に upcoming / today / finished を返す。複数日の大会は date〜date_end の間を today とする。"""
    today = today or today_jst()
    d = parse_date(event["date"])
    end = parse_date(event["date_end"]) if event.get("date_end") else d
    if d > today:
        return "upcoming"
    if d <= today <= end:
        return "today"
    return "finished"


def venue_name(event, venues_by_id):
    """大会の会場表示名（会場名 + ピッチ等の詳細）。"""
    v = venues_by_id.get(event.get("venue_id"))
    name = v["name"] if v else event.get("venue_id", "")
    return name + (" " + event["venue_detail"] if event.get("venue_detail") else "")


def game_result(game):
    """スコアがあれば (勝者ID, 敗者ID, 勝者得点, 敗者得点)。同点は勝者・敗者を teams の順に返す。"""
    if not game.get("score") or not game.get("teams"):
        return None
    (a, b), (sa, sb) = game["teams"], game["score"]
    return (a, b, sa, sb) if sa >= sb else (b, a, sb, sa)


def fmt_date(value, with_year=True):
    d = parse_date(value) if isinstance(value, str) else value
    s = "%d月%d日（%s）" % (d.month, d.day, WEEKDAYS[d.weekday()])
    return ("%d年" % d.year + s) if with_year else s


def fmt_event_date(event, with_year=True):
    """大会の開催日。複数日なら「1月23日（土）〜24日（日）」「1月31日（土）〜2月1日（日）」の形。"""
    start = fmt_date(event["date"], with_year)
    if not event.get("date_end") or event["date_end"] == event["date"]:
        return start
    a, b = parse_date(event["date"]), parse_date(event["date_end"])
    end = ("%d日（%s）" % (b.day, WEEKDAYS[b.weekday()])) if (a.year, a.month) == (b.year, b.month) \
        else fmt_date(b, with_year and a.year != b.year)
    return start + "〜" + end


NUM_RE = re.compile(r"\d+")
SCORE_RE = re.compile(r"(\d+)\s*(?:-|－|–|対)\s*(\d+)")


def article_facts(article, data):
    """記事が使ってよい事実（数字・スコア）を大会データから集める。AI記事の事実検証と scripts/factsheet.py で使う。

    対象: 前付けの events / leagues / teams、その大会に出るチームの掲載試合すべて、そのチームが載っている順位表。
    """
    events = {ev["id"]: ev for ev in data["events"]}
    leagues = {lg["id"]: lg for lg in data.get("leagues", [])}
    teams = set(article.get("teams", []))
    evs = [events[i] for i in article.get("events", []) if i in events]
    for ev in evs:
        for g in ev.get("games", []):
            teams.update(g.get("teams") or [])
    for i in article.get("leagues", []):
        if i in leagues:
            teams.update(r["team"] for r in leagues[i]["standings"])
    games = [(ev, g) for ev in data["events"] for g in ev.get("games", [])
             if ev in evs or set(g.get("teams") or []) & teams]
    lgs = [lg for lg in leagues.values() if lg["id"] in article.get("leagues", [])
           or any(r["team"] in teams for r in lg["standings"])]
    numbers, scores = set(), set()

    def add_text(t):
        numbers.update(int(x) for x in NUM_RE.findall(str(t)))

    for ev, g in games:
        add_text(ev["date"]); add_text(ev["round"]); add_text(data["series"][ev["series"]]["name"])
        add_text(g.get("start", "")); add_text(g["matchup"])
        if g.get("score"):
            a, b = g["score"]
            numbers.update((a, b))
            scores.update(((a, b), (b, a)))
    for lg in lgs:
        add_text(lg["name"]); add_text(lg.get("season", "")); add_text(lg.get("as_of", ""))
        for r in lg["standings"]:
            for v in r.values():
                add_text(v)
    return {"numbers": numbers, "scores": scores, "teams": teams, "games": games, "leagues": lgs}


# ---------- 提供情報・読者の投稿（sports/<slug>/submissions.json） ----------
# 投稿フォーム（Google フォーム）で受け付け、編集部が承認したものだけを import_submissions.py で書き出す。
# ここには公開する項目だけを置く。メールアドレス・投稿者と団体の関係などの非公開の項目は、リポジトリにもビルド成果物にも入れない。

SUBMISSIONS_FILE = ROOT / "submissions.json"
SUBMISSION_TYPES = {
    "team_profile": {"label": "チーム紹介", "provider": "team", "needs": ["related_team_id"]},
    "venue_profile": {"label": "施設紹介", "provider": "venue", "needs": ["related_venue_id"]},
    "event_listing": {"label": "大会・イベント", "provider": "organizer", "needs": []},
    "report": {"label": "観戦・参加レポート", "provider": "reader", "needs": ["related_event_id"]},
    "cheer": {"label": "応援メッセージ", "provider": "reader", "needs": []},   # チームか大会あて（related_team_id か related_event_id）。題名なし
}
CHEER_MAX = 200   # 応援メッセージの本文の上限（文字）
PROVIDER_LABELS = {"official": "公式情報ベース", "team": "チーム提供", "venue": "施設提供", "organizer": "主催者提供", "reader": "読者の投稿"}
SUBMISSION_PUBLIC_KEYS = {"submission_id", "type", "title", "body", "author_display_name", "related_event_id", "related_team_id",
                          "related_venue_id", "source_url", "permission_confirmed", "moderation_status", "submitted_at", "reviewed_at",
                          "published_at", "updated_at", "fields"}
SUBMISSION_FIELDS = {   # 種類ごとの追加項目（fields）。値はすべて公開される
    "team_profile": {"base_area", "activities", "website", "sns", "recruiting", "recruiting_url"},
    "venue_profile": {"website", "booking_url", "indoor", "lessons", "trial", "rental"},
    "event_listing": {"category", "event_kind", "date", "date_end", "start_time", "region", "venue_name", "organizer", "target",
                      "beginner_ok", "spectators_ok", "fee", "deadline", "official_url", "entry_url"},
    "report": {"kind"},
    "cheer": set(),
}
SUB_ID_RE = re.compile(r"^s\d{8}-\d{2,6}$")          # 例 s20261201-102345（受付日と時刻。import_submissions.py が付ける）
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?<!\d)0\d{1,4}[-ー－ ]?\d{1,4}[-ー－ ]?\d{3,4}(?!\d)")
URL_RE = re.compile(r"^https?://[^\s<>\"']+$")


def load_submissions(path=None):
    """公開中（moderation_status が published）の投稿だけを返す。ファイルがなければ空。"""
    p = Path(path) if path else SUBMISSIONS_FILE
    if not p.exists():
        return []
    data = load_json(p)
    return [s for s in data.get("submissions", []) if s.get("moderation_status") == "published"]


def personal_info_in(text):
    """公開する文字列にメールアドレス・電話番号らしいものがあれば、その種類を返す。"""
    if not isinstance(text, str):
        return None
    if EMAIL_RE.search(text):
        return "メールアドレス"
    if PHONE_RE.search(text):
        return "電話番号"
    return None


def check_submission(s, events=None, teams=None, venues=None, categories=None):
    """投稿1件の検証。エラーの文字列のリスト。"""
    errs = []
    sid = s.get("submission_id", "?")
    extra = set(s) - SUBMISSION_PUBLIC_KEYS
    if extra:
        errs.append("%s: 公開しない項目があります（%s）。メールアドレスなどはリポジトリに入れません" % (sid, ", ".join(sorted(extra))))
    if not SUB_ID_RE.match(str(s.get("submission_id", ""))):
        errs.append("%s: submission_id は s<受付日8桁>-<時刻など>（例 s20261201-102345）" % sid)
    t = s.get("type")
    if t not in SUBMISSION_TYPES:
        errs.append("%s: type は %s のいずれか" % (sid, " / ".join(SUBMISSION_TYPES)))
        return errs
    for k in ("title", "body", "reviewed_at", "published_at", "submitted_at"):
        if k == "title" and t == "cheer":
            continue
        if not s.get(k):
            errs.append("%s: %s が必要です" % (sid, k))
    if t in ("report", "cheer") and not s.get("author_display_name"):
        errs.append("%s: レポート・応援メッセージには表示名（author_display_name）が必要です" % sid)
    if t == "cheer":
        if not (s.get("related_team_id") or s.get("related_event_id")):
            errs.append("%s: 応援メッセージには related_team_id か related_event_id（あて先のチームか大会）が必要です" % sid)
        if len(s.get("body") or "") > CHEER_MAX:
            errs.append("%s: 応援メッセージの本文は %d 文字まで" % (sid, CHEER_MAX))
    if s.get("permission_confirmed") is not True:
        errs.append("%s: 掲載の許諾（permission_confirmed: true）がありません" % sid)
    if s.get("moderation_status") not in ("published",):
        errs.append("%s: moderation_status は published だけを置きます（非公開・却下はファイルから削除）" % sid)
    for k in ("submitted_at", "reviewed_at", "published_at", "updated_at"):
        if s.get(k):
            try:
                parse_date(s[k])
            except ValueError:
                errs.append("%s: %s は YYYY-MM-DD" % (sid, k))
    for k in SUBMISSION_TYPES[t]["needs"]:
        if not s.get(k):
            errs.append("%s: %s が必要です" % (sid, k))
    if events is not None and s.get("related_event_id") and s["related_event_id"] not in events:
        errs.append("%s: related_event_id %s が大会データにありません" % (sid, s["related_event_id"]))
    if teams is not None and s.get("related_team_id") and s["related_team_id"] not in teams:
        errs.append("%s: related_team_id %s がチームにありません" % (sid, s["related_team_id"]))
    if venues is not None and s.get("related_venue_id") and s["related_venue_id"] not in venues:
        errs.append("%s: related_venue_id %s が会場にありません" % (sid, s["related_venue_id"]))
    f = s.get("fields") or {}
    bad = set(f) - SUBMISSION_FIELDS[t]
    if bad:
        errs.append("%s: fields に使えない項目があります（%s）" % (sid, ", ".join(sorted(bad))))
    if t == "event_listing":
        for k in ("category", "date", "region", "venue_name", "organizer", "official_url"):
            if not f.get(k):
                errs.append("%s: 大会・イベントには fields.%s が必要です" % (sid, k))
        if categories is not None and f.get("category") and f["category"] not in categories:
            errs.append("%s: fields.category は %s のいずれか" % (sid, categories))
        for k in ("date", "date_end"):
            if f.get(k):
                try:
                    parse_date(f[k])
                except ValueError:
                    errs.append("%s: fields.%s は YYYY-MM-DD" % (sid, k))
    if t == "report" and f.get("kind") not in ("観戦", "参加"):
        errs.append("%s: レポートの fields.kind は 観戦 か 参加" % sid)
    # URL と、公開する文字列の個人情報
    urls = [s.get("source_url")] + [f.get(k) for k in ("website", "booking_url", "official_url", "entry_url", "recruiting_url")] + list(f.get("sns") or [])
    for u in urls:
        if u and not URL_RE.match(u):
            errs.append("%s: URL の形式が違います: %r" % (sid, u))
    texts = [s.get("title"), s.get("body"), s.get("author_display_name")] + [v for v in f.values() if isinstance(v, str)]
    for x in texts:
        kind = personal_info_in(x)
        if kind:
            errs.append("%s: 公開する文章に%sらしいものがあります。削除してから掲載してください" % (sid, kind))
            break
    return errs
