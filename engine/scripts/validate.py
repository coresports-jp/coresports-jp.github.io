#!/usr/bin/env python3
"""大会データ・記事・生成ページの検証。エラーがあれば終了コード1。

  python3 scripts/validate.py            # データ検証 + dist/ の内部リンク検証
  python3 scripts/validate.py --data-only
  python3 scripts/validate.py --base-file old-events.json   # 既存IDの削除も検出

チェック内容:
  - 大会: 必須項目、ID形式・重複、日付形式（date / checked_at / original_date / history）、
          区分・状態の値、series・会場IDの存在、URL形式、確認日が未来でないこと
  - 試合: チームIDの存在、スコアの形式（teams と同じ並びの整数2つ）
  - 会場・チーム・リーグ: 必須項目、ID形式・重複、参照先の存在、使われていない項目（警告）
  - --base-file 指定時: 大会・会場・チーム・リーグのIDの削除
  - 記事: 必須項目、slug 重複、日付、状態、存在しない大会IDへの参照（前付け・本文の両方）
  - 生成ページ: href/src の内部リンク先とページ内アンカーの存在、<title> の重複
  - 警告: 記事本文に日付・時刻を直接書いている箇所（大会データの参照を推奨）
"""
import argparse
import html.parser
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit, unquote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import corelib as L  # noqa: E402

REQUIRED_EVENT = ["id", "series", "category", "round", "date", "region", "venue_id", "status", "sources", "checked_at"]
REQUIRED_VENUE = ["id", "name", "region"]
REQUIRED_TEAM = ["id", "name", "kind"]
REQUIRED_LEAGUE = ["id", "name", "category", "division", "region", "standings", "sources", "checked_at"]
COLLECTIONS = ("venues", "teams", "leagues")
REQUIRED_ARTICLE = ["title", "slug", "date", "status", "summary"]
ARTICLE_AUTHORS = {"editorial", "ai", "ai-guide"}   # ai＝大会データだけから、ai-guide＝公式サイトの情報からAIが下書き
ARTICLE_STATUSES = {"draft", "published"}

errors, warnings = [], []


def err(msg):
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


def check_url(where, url):
    if not isinstance(url, str) or not re.match(r"^https://[^\s]+$", url):
        err("%s: URLは https:// で始まる必要があります: %r" % (where, url))


def check_date(where, value):
    try:
        return L.parse_date(value)
    except (ValueError, TypeError) as ex:
        err("%s: 不正な日付 %r（%s）" % (where, value, ex))
        return None


def validate_collection(name, items, required):
    """会場・チーム・リーグの共通チェック。{id: item} を返す。"""
    out = {}
    if not isinstance(items, list):
        err("events.json: %s が配列ではありません" % name)
        return out
    for i, it in enumerate(items):
        where = "%s[%d](%s)" % (name, i, it.get("id", "?"))
        for k in required:
            if it.get(k) in (None, "", []):
                err("%s: 必須項目 %s がありません" % (where, k))
        iid = it.get("id", "")
        if iid and not L.ID_RE.match(iid):
            err("%s: IDは英小文字・数字・ハイフンのみ: %r" % (where, iid))
        if iid in out:
            err("%s: IDが重複しています" % where)
        out[iid] = it
        if it.get("url"):
            check_url(where + ".url", it["url"])
        for j, x in enumerate(it.get("links") or []):
            check_url("%s.links[%d]" % (where, j), x.get("url"))
            if not x.get("label"):
                err("%s.links[%d]: label がありません" % (where, j))
        if it.get("links"):
            if not it.get("checked_at"):
                err("%s: links を載せるときは、公式に確認した日 checked_at が必要です" % where)
            if not it.get("links_source"):
                err("%s: links を載せるときは、リンクを確かめたページ links_source（https）が必要です" % where)
        if it.get("checked_at"):
            check_date(where + ".checked_at", it["checked_at"])
        if it.get("links_source"):
            check_url(where + ".links_source", it["links_source"])
        if "facility" in it:
            validate_facility(where + ".facility", it["facility"])
    return out


FACILITY_SETTINGS = ("屋内", "屋外", "屋内・屋外")
FACILITY_KINDS = ("dedicated", "school", "municipal_class", "temporary_event")


def validate_classes(data):
    """定期教室・体験会（classes.json）。日程は公式ページに載っている期間だけ（date_to を過ぎたら自動で終了扱い）。"""
    venues = {v["id"] for v in data.get("venues", [])}
    seen = set()
    for i, c in enumerate(L.load_classes()):
        where = "classes[%d](%s)" % (i, c.get("id", "?"))
        for k in ("id", "name", "event_type", "venue_id", "schedule_summary", "date_from", "date_to", "official_url", "schedule_verified_at"):
            if c.get(k) in (None, "", []):
                err("%s: 必須項目 %s がありません" % (where, k))
        if c.get("id") in seen:
            err("%s: IDが重複しています" % where)
        seen.add(c.get("id"))
        if c.get("event_type") and c["event_type"] != "recurring_class":
            err("%s: event_type は recurring_class" % where)
        if c.get("venue_id") and c["venue_id"] not in venues:
            err("%s: venue_id %r が venues にありません" % (where, c["venue_id"]))
        if c.get("official_url"):
            check_url(where + ".official_url", c["official_url"])
        d = [check_date(where + "." + k, c[k]) for k in ("date_from", "date_to", "schedule_verified_at") if c.get(k)]
        if c.get("date_from") and c.get("date_to") and c["date_to"] < c["date_from"]:
            err("%s: date_to は date_from 以降にしてください" % where)


def validate_facility(where, f):
    """施設の公式サイトで確認した情報（venues[].facility）。あるものだけを true で記録し、「なし」は記録しない。"""
    if not isinstance(f, dict):
        err("%s: オブジェクトで指定してください" % where)
        return
    unknown = set(f) - {"setting", "lessons", "trial", "rental", "open_practice", "kinds", "address", "note", "booking_url", "sources", "checked_at"}
    if unknown:
        err("%s: 不明な項目 %s" % (where, ", ".join(sorted(unknown))))
    if "setting" in f and f["setting"] not in FACILITY_SETTINGS:
        err("%s.setting は %s のいずれか: %r" % (where, " / ".join(FACILITY_SETTINGS), f["setting"]))
    for k in f.get("kinds", []):
        if k not in FACILITY_KINDS:
            err("%s.kinds は %s のいずれか: %r" % (where, " / ".join(FACILITY_KINDS), k))
    for k in ("lessons", "trial", "rental", "open_practice"):
        if k in f and f[k] is not True:
            err("%s.%s: 公式サイトで確認できたときだけ true を入れてください（false・「なし」は記録しない）" % (where, k))
    if f.get("booking_url"):
        check_url(where + ".booking_url", f["booking_url"])
    if not f.get("sources"):
        err("%s: 確認した施設の公式ページ sources [{label, url}] が必要です" % where)
    for j, x in enumerate(f.get("sources") or []):
        check_url("%s.sources[%d]" % (where, j), x.get("url"))
        if not x.get("label"):
            err("%s.sources[%d]: label がありません" % (where, j))
    if not f.get("checked_at"):
        err("%s: 確認日 checked_at が必要です" % where)
    else:
        check_date(where + ".checked_at", f["checked_at"])


def validate_events(data, base=None):
    today = L.today_jst()
    series = data.get("series", {})
    venues = validate_collection("venues", data.get("venues", []), REQUIRED_VENUE)
    teams = validate_collection("teams", data.get("teams", []), REQUIRED_TEAM)
    leagues = validate_collection("leagues", data.get("leagues", []), REQUIRED_LEAGUE)
    for tid, t in teams.items():
        if t.get("kind") and t["kind"] not in L.TEAM_KINDS:
            err("teams(%s): kind は %s のいずれか: %r" % (tid, L.TEAM_KINDS, t["kind"]))
        if t.get("league") and t["league"] not in leagues:
            err("teams(%s): league %r が定義されていません" % (tid, t["league"]))
    for lid, lg in leagues.items():
        if lg.get("category") and lg["category"] not in L.CATEGORIES:
            err("leagues(%s): category は %s のいずれか" % (lid, L.CATEGORIES))
        if lg.get("division") and lg["division"] not in L.DIVISIONS:
            err("leagues(%s): division は %s のいずれか" % (lid, L.DIVISIONS))
        if lg.get("checked_at"):
            c = check_date("leagues(%s).checked_at" % lid, lg["checked_at"])
            if c and c > today:
                err("leagues(%s): checked_at %s が未来の日付です" % (lid, c))
        if lg.get("as_of"):
            check_date("leagues(%s).as_of" % lid, lg["as_of"])
        for j, s in enumerate(lg.get("sources") or []):
            check_url("leagues(%s).sources[%d]" % (lid, j), s.get("url"))
        for j, r in enumerate(lg.get("standings") or []):
            if r.get("team") not in teams:
                err("leagues(%s).standings[%d]: 存在しないチームID %r" % (lid, j, r.get("team")))
            if not isinstance(r.get("rank"), int):
                err("leagues(%s).standings[%d]: rank は整数" % (lid, j))
    used_venues, used_teams = set(), set()
    for sid, s in series.items():
        for k in ("name", "official_name", "category", "official_url"):
            if not s.get(k):
                err("series[%s]: %s がありません" % (sid, k))
        if s.get("official_url"):
            check_url("series[%s].official_url" % sid, s["official_url"])
    seen = {}
    events = data.get("events")
    if not isinstance(events, list):
        err("events.json: events が配列ではありません")
        return {}
    for i, ev in enumerate(events):
        where = "events[%d](%s)" % (i, ev.get("id", "?"))
        for k in REQUIRED_EVENT:
            if ev.get(k) in (None, "", []):
                err("%s: 必須項目 %s がありません" % (where, k))
        eid = ev.get("id", "")
        if eid and not L.ID_RE.match(eid):
            err("%s: IDは英小文字・数字・ハイフンのみ: %r" % (where, eid))
        if eid in seen:
            err("%s: IDが重複しています（events[%d] と同じ）" % (where, seen[eid]))
        seen[eid] = i
        if ev.get("series") and ev["series"] not in series:
            err("%s: series %r が定義されていません" % (where, ev["series"]))
        if ev.get("category") and ev["category"] not in L.CATEGORIES:
            err("%s: category は %s のいずれか: %r" % (where, L.CATEGORIES, ev["category"]))
        if ev.get("status") and ev["status"] not in L.STATUSES:
            err("%s: status は %s のいずれか: %r" % (where, list(L.STATUSES), ev["status"]))
        if ev.get("date"):
            check_date(where + ".date", ev["date"])
        if ev.get("original_date"):
            check_date(where + ".original_date", ev["original_date"])
        if ev.get("date_end"):
            check_date(where + ".date_end", ev["date_end"])
            if ev.get("date") and ev["date_end"] < ev["date"]:
                err("%s: date_end は date 以降にしてください" % where)
        for j, x in enumerate(ev.get("results_links", [])):
            if not x.get("label"):
                err("%s.results_links[%d]: label がありません" % (where, j))
            check_url("%s.results_links[%d].url" % (where, j), x.get("url"))
        if ev.get("checked_at"):
            c = check_date(where + ".checked_at", ev["checked_at"])
            if c and c > today:
                err("%s: checked_at %s が未来の日付です" % (where, c))
        for j, s in enumerate(ev.get("sources") or []):
            if not s.get("label"):
                err("%s.sources[%d]: label がありません" % (where, j))
            check_url("%s.sources[%d]" % (where, j), s.get("url"))
        if ev.get("tickets"):
            check_url(where + ".tickets", ev["tickets"].get("url"))
        for j, s in enumerate(ev.get("streaming") or []):
            check_url("%s.streaming[%d]" % (where, j), s.get("url"))
            if not s.get("label"):
                err("%s.streaming[%d]: label がありません" % (where, j))
        if ev.get("venue_id"):
            used_venues.add(ev["venue_id"])
            if ev["venue_id"] not in venues:
                err("%s: venue_id %r が venues に定義されていません" % (where, ev["venue_id"]))
            elif ev.get("region") and venues[ev["venue_id"]].get("region") != ev["region"]:
                err("%s: region %r が会場の region %r と一致しません" % (where, ev["region"], venues[ev["venue_id"]].get("region")))
        if "venue" in ev or "results" in ev:
            err("%s: venue / results は廃止しました。venue_id と games[].score を使ってください" % where)
        for j, g in enumerate(ev.get("games") or []):
            if not g.get("division") or not g.get("matchup"):
                err("%s.games[%d]: division と matchup が必要です" % (where, j))
            if g.get("division") and g["division"] not in L.DIVISIONS:
                err("%s.games[%d]: division は %s のいずれか: %r" % (where, j, L.DIVISIONS, g["division"]))
            gt = g.get("teams")
            if gt is not None:
                if not (isinstance(gt, list) and len(gt) == 2 and gt[0] != gt[1]):
                    err("%s.games[%d]: teams は異なるチームID 2つの配列" % (where, j))
                else:
                    for tid in gt:
                        used_teams.add(tid)
                        if tid not in teams:
                            err("%s.games[%d]: チームID %r が teams に定義されていません" % (where, j, tid))
            if "score" in g:
                sc = g["score"]
                if gt is None:
                    err("%s.games[%d]: score には teams が必要です" % (where, j))
                if not (isinstance(sc, list) and len(sc) == 2 and all(isinstance(x, int) and x >= 0 for x in sc)):
                    err("%s.games[%d]: score は teams と同じ並びの0以上の整数2つ: %r" % (where, j, sc))
                if ev.get("date") and ev["date"] > today.isoformat():
                    err("%s.games[%d]: 開催前の試合に score があります" % (where, j))
            if g.get("start") and not re.fullmatch(r"\d{1,2}:\d{2}", g["start"]):
                err("%s.games[%d]: start は HH:MM 形式: %r" % (where, j, g["start"]))
        for j, h in enumerate(ev.get("history") or []):
            check_date("%s.history[%d]" % (where, j), h.get("date"))
        if "beginner" in ev and not isinstance(ev["beginner"], bool):
            err("%s: beginner は true / false（公式に「初心者歓迎」などと案内されている大会だけ true）" % where)
        # 開催日（複数日なら最終日）から2日以上たっても結果が入っていない試合：公式の結果を確認する合図（推測では埋めない）
        end = ev.get("date_end") or ev.get("date")
        if ev.get("status") == "scheduled" and isinstance(end, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", end) \
                and (today - L.parse_date(end)).days >= 2:
            pending = [g.get("division", "") for g in ev.get("games") or [] if g.get("teams") and "score" not in g]
            if pending:
                warn("%s: 開催日を過ぎた試合に結果がありません（%s）。公式の結果を確認してください" % (where, "・".join(pending)))
        if ev.get("status") == "unverified" and not ev.get("status_note"):
            err("%s: 日程未確認（unverified）の大会は status_note に、何が確認できていないかを書いてください" % where)
        if ev.get("status") == "postponed" and not ev.get("status_note") and not ev.get("original_date"):
            warn("%s: 延期の大会は status_note か original_date の記載を推奨" % where)
    for tid in sorted(set(teams) - used_teams):
        if not any(r.get("team") == tid for lg in leagues.values() for r in lg.get("standings", [])):
            warn("teams(%s): どの試合・順位表にも使われていません" % tid)
    copy_path = L.ROOT / "copy.json"
    venue_directory = copy_path.exists() and L.load_json(copy_path).get("venue_directory")   # 施設ガイドとして大会のない会場も載せる競技
    for vid in sorted(set(venues) - used_venues):
        if not venue_directory:
            warn("venues(%s): どの大会にも使われていません" % vid)
    if base is not None:
        old_ids = {ev["id"] for ev in base.get("events", [])}
        for gone in sorted(old_ids - set(seen)):
            err("既存の大会ID %s が削除されています。終了・中止の大会も履歴として残してください" % gone)
        current = {"venues": venues, "teams": teams, "leagues": leagues}
        for name in COLLECTIONS:
            for gone in sorted({x["id"] for x in base.get(name, [])} - set(current[name])):
                err("既存の%sID %s が削除されています。公開済みのIDは残してください" % (
                    {"venues": "会場", "teams": "チーム", "leagues": "リーグ"}[name], gone))
    return {ev.get("id"): ev for ev in events}


DATE_IN_TEXT = re.compile(r"\d{1,2}月\d{1,2}日|\d{1,2}/\d{1,2}|\d{1,2}:\d{2}")


# 成果報酬（アフィリエイト）リンクのドメイン。記事本文には置かず、広告枠（ads.json）で表示する
AFFILIATE_HOSTS = re.compile(r"https?://(?:[\w-]+\.)*(?:a8\.net|moshimo\.com|valuecommerce\.com|valuecommerce\.ne\.jp|accesstrade\.net|"
                             r"afi-b\.com|felmat\.net|rentracks\.jp|linksynergy\.com|afl\.rakuten\.co\.jp|amzn\.to)\b|[?&]tag=[\w-]+-22\b", re.I)


def check_ai_facts(where, a, data):
    """AIが書いた記事（author: ai）の事実検証。本文の数字とスコアが大会データ・順位表にあるかを確かめる。

    - 「a-b」「a対b」の形はスコアとみなし、対象の試合に同じスコアがなければエラー
    - 10以上の数字は、対象の大会・試合・順位表に出てくる数字でなければエラー（1桁は件数などに使うので対象外）
    """
    facts = L.article_facts(a, data)
    body = re.sub(r"<!--.*?-->", "", a["_body"], flags=re.S)
    body = L.SHORTCODE_RE.sub("", L.REF_RE.sub("", body))
    body = re.sub(r"\]\(https?://[^)]+\)", "]", body)
    for m in L.SCORE_RE.finditer(body):
        pair = (int(m.group(1)), int(m.group(2)))
        if pair not in facts["scores"]:
            err("%s: スコア %r が対象の試合データにありません（AI記事の事実検証）" % (where, m.group(0)))
    rest = L.SCORE_RE.sub("", body)
    for m in L.NUM_RE.finditer(rest):
        n = int(m.group(0))
        if n >= 10 and n not in facts["numbers"]:
            err("%s: 数字 %s が対象の大会・試合・順位表のデータにありません（AI記事の事実検証）" % (where, m.group(0)))
    if not a.get("events") and not a.get("leagues"):
        err("%s: AI記事は前付け events か leagues で根拠のデータを指定してください" % where)


def validate_articles(articles, events_by_id, data=None):
    data = data or {"events": list(events_by_id.values()), "series": {}}
    team_ids = {t["id"] for t in data.get("teams", [])}
    league_ids = {lg["id"] for lg in data.get("leagues", [])}
    slugs = {}
    for a in articles:
        where = "articles/%s" % a["_path"].name
        for k in REQUIRED_ARTICLE:
            if a.get(k) in (None, "", []):
                err("%s: 必須項目 %s がありません" % (where, k))
        if a.get("slug"):
            if not L.ID_RE.match(a["slug"]):
                err("%s: slug は英小文字・数字・ハイフンのみ: %r" % (where, a["slug"]))
            if a["slug"] in slugs:
                err("%s: slug が %s と重複しています" % (where, slugs[a["slug"]]))
            slugs[a["slug"]] = where
        if a.get("date"):
            check_date(where + ".date", a["date"])
        if a.get("status") and a["status"] not in ARTICLE_STATUSES:
            err("%s: status は draft / published: %r" % (where, a["status"]))
        if not a.get("events") and not a.get("leagues") and a.get("author") == "ai":
            err("%s: 前付け events（大会ID）か leagues（リーグID）のどちらかが必要です（大会のない競技の解説記事は author: editorial なら不要）" % where)
        if a.get("type") not in L.ARTICLE_TYPES:
            err("%s: type は %s のいずれか: %r" % (where, " / ".join(L.ARTICLE_TYPES), a.get("type")))
        if a.get("author") not in ARTICLE_AUTHORS:
            err("%s: author は editorial / ai / ai-guide: %r" % (where, a.get("author")))
        if a.get("image") and not (L.ROOT / a["image"]).exists():
            err("%s: 画像 %s がありません" % (where, a["image"]))
        if a.get("image") and not a.get("image_credit"):
            err("%s: image を使う記事は image_credit が必要です（画像生成AIなら「AI生成イメージ」）" % where)
        if a.get("author") == "ai-guide" and not L.article_sources(a):
            err("%s: author: ai-guide の記事には、先頭の <!-- 出典 --> に「- ページ名 URL （確認 YYYY-MM-DD）: メモ」の行が必要です" % where)
        if a.get("author") in ("ai", "ai-guide") and a.get("status") == "published":
            # 人の承認なしにAIの原稿が公開されないよう、承認日の記録を必須にする
            if not a.get("reviewed_at"):
                err("%s: AI記事を公開するには、編集者が承認した日を reviewed_at に記録してください" % where)
            else:
                check_date(where + ".reviewed_at", a["reviewed_at"])
        if AFFILIATE_HOSTS.search(a["_body"]):
            err("%s: 本文に成果報酬（アフィリエイト）リンクがあります。広告は ads.json の広告枠で表示してください（記事内に置く表示の仕組みはありません）" % where)
        for eid in a.get("events", []):
            if eid not in events_by_id:
                err("%s: 前付け events に存在しない大会ID %s" % (where, eid))
        for lid in a.get("leagues", []):
            if lid not in league_ids:
                err("%s: 前付け leagues に存在しないリーグID %s" % (where, lid))
        for tid in a.get("teams", []):
            if tid not in team_ids:
                err("%s: 前付け teams に存在しないチームID %s" % (where, tid))
        body = a["_body"]
        for m in L.SHORTCODE_RE.finditer(body):
            if m.group(2) not in events_by_id:
                err("%s: 本文に存在しない大会ID %s" % (where, m.group(2)))
            elif m.group(1) == "event" and m.group(2) not in a.get("events", []):
                warn("%s: 本文の大会ID %s が前付け events にありません" % (where, m.group(2)))
        for m in L.REF_RE.finditer(body):
            ok = m.group(2) in (team_ids if m.group(1) == "team" else league_ids)
            if not ok:
                err("%s: 本文に存在しない%sID %s" % (where, "チーム" if m.group(1) == "team" else "リーグ", m.group(2)))
        if a.get("author") == "ai" and "events" in data and "series" in data and data["series"]:
            check_ai_facts(where, a, data)
        plain = re.sub(r"<!--.*?-->", "", L.REF_RE.sub("", L.SHORTCODE_RE.sub("", body)), flags=re.S)
        for m in DATE_IN_TEXT.finditer(plain):
            warn("%s: 本文に日付・時刻 %r を直接記載しています。{{date:ID}} や {{event:ID}} で大会データを参照してください"
                 % (where, m.group(0)))


class LinkParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.ids, self.title, self._in_title = [], set(), "", False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        for k in ("href", "src"):
            if a.get(k):
                self.links.append(a[k])
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def validate_dist(dist):
    if not dist.exists():
        err("dist/ がありません。先に python3 build.py を実行してください")
        return
    # カレンダー登録用の .ics に必須の項目があるか（UID・DTSTAMP・DTSTART）
    for ics in dist.rglob("*.ics"):
        lines = ics.read_text(encoding="utf-8").replace("\r", "").split("\n")
        for key in ("UID:", "DTSTAMP:", "DTSTART"):
            if not any(l.startswith(key) for l in lines):
                err("%s: %s がありません（カレンダーに登録できません）" % (ics.relative_to(dist), key.rstrip(":")))
    pages = {}
    for p in dist.rglob("*.html"):
        lp = LinkParser()
        lp.feed(p.read_text(encoding="utf-8"))
        pages[p.resolve()] = lp
    titles = {}
    for p, lp in pages.items():
        rel = p.relative_to(dist.resolve())
        if not lp.title.strip():
            err("dist/%s: <title> がありません" % rel)
        elif lp.title in titles:
            err("dist/%s: <title> が dist/%s と重複: %s" % (rel, titles[lp.title], lp.title))
        else:
            titles[lp.title] = rel
        if "{{" in p.read_text(encoding="utf-8"):
            err("dist/%s: 未置換のテンプレート記号 {{ が残っています" % rel)
        for link in lp.links:
            u = urlsplit(link)
            if u.scheme or link.startswith("//") or link.startswith("mailto:"):
                continue
            if link.startswith("/"):
                err("dist/%s: ルート相対リンクは公開先のパスに依存するため不可: %s" % (rel, link))
                continue
            if u.path:
                target = (p.parent / unquote(u.path)).resolve()
                if target.is_dir() or u.path.endswith("/"):
                    target = target / "index.html"
            else:
                target = p
            if not target.exists():
                err("dist/%s: リンク切れ %s" % (rel, link))
                continue
            if u.fragment and target in pages and u.fragment not in pages[target].ids:
                err("dist/%s: アンカー #%s が %s にありません" % (rel, u.fragment, target.relative_to(dist.resolve())))


def validate_ads(path):
    """ads.json: 枠の定義、リンクの形式、画像の存在、危険なHTMLの禁止。"""
    try:
        ads = L.load_json(path)
    except Exception as ex:
        err("ads.json を読めません: %s" % ex)
        return
    for name, slot in ads.get("slots", {}).items():
        if slot.get("size") not in ("banner", "rect", "text"):
            err("ads.json[%s]: size は banner / rect / text（本文中のテキスト広告。ガイドの {{ad:枠名}}）" % name)
        for j, it in enumerate(slot.get("items", [])):
            where = "ads.json[%s].items[%d]" % (name, j)
            if it.get("kind") not in ("ad", "affiliate"):
                err("%s: kind は ad（純広告）か affiliate（成果報酬型）を指定してください（広告の種類の記録）" % where)
            if it.get("html"):
                if re.search(r"<script|\son\w+\s*=|javascript:", it["html"], re.I):
                    err("%s: html に script・on〜属性・javascript: は使えません" % where)
                for a_tag in re.findall(r"<a\s[^>]*>", it["html"], re.I):
                    if not re.search(r"rel=[\"'][^\"']*sponsored", a_tag, re.I):
                        err("%s: html のリンクに rel=\"sponsored\" を付けてください（広告リンクであることを検索エンジンに伝える）" % where)
                continue
            if not it.get("title"):
                err("%s: title がありません" % where)
            check_url(where + ".url", it.get("url"))
            if it.get("image") and not (L.ROOT / it["image"]).exists():
                err("%s: 画像 %s がありません" % (where, it["image"]))


COPY_REQUIRED = ["hero_html", "statement_html", "home_guide_heading_html", "home_guide_link", "home_steps",
                 "calendar_lead", "calendar_fine_html", "calendar_description", "venues_lead", "venues_description",
                 "venue_description", "notes_description", "guide_title", "guide_description", "nav", "tabbar"]
NAV_NEEDS = {"teams": "teams", "leagues": "leagues"}   # このデータがないとページを作らないメニュー


def validate_copy(path, data):
    """copy.json（競技ごとの文言とメニュー）と guide.html。"""
    try:
        c = L.load_json(path)
    except Exception as ex:
        err("copy.json を読めません: %s" % ex)
        return
    for k in COPY_REQUIRED:
        if k not in c:
            err("copy.json: %s がありません" % k)
    if data.get("teams"):
        for k in ("teams_lead", "teams_description", "team_description"):
            if k not in c:
                err("copy.json: チームがあるので %s が必要です" % k)
    if data.get("leagues"):
        for k in ("leagues_lead", "leagues_description", "home_leaders_heading_html"):
            if k not in c:
                err("copy.json: リーグがあるので %s が必要です" % k)
    if any(ev.get("results_links") for ev in data.get("events", [])) and "results_links_note" not in c:
        err("copy.json: results_links を使うので results_links_note が必要です")
    for menu in ("nav", "tabbar"):
        for k in c.get(menu, []):
            if k in NAV_NEEDS and not data.get(NAV_NEEDS[k]):
                err("copy.json %s: %s のページはデータがないため作られません（メニューから外してください）" % (menu, k))
    if len(c.get("tabbar", [])) > 5:
        err("copy.json tabbar: スマートフォンのタブは5つまでです")
    if not (L.ROOT / "guide.html").exists():
        err("guide.html（はじめての観戦ガイド）がありません")
    tool_kinds = {"gl_calc", "checklist", "venue_compare", "team_calendar"}   # engine/sitegen.py の TOOL_KINDS
    for t in c.get("tools", []):
        for k in ("id", "kind", "title", "lead"):
            if not t.get(k):
                err("copy.json tools: %s が必要です（%r）" % (k, t.get("id")))
        if t.get("kind") not in tool_kinds:
            err("copy.json tools: kind は %s のいずれか（%r）" % (" / ".join(sorted(tool_kinds)), t.get("kind")))
        if t.get("kind") == "gl_calc" and not (L.records_config() or {}).get("gl"):
            err("copy.json tools: gl_calc には sport.json の records.gl（IPF GL の係数）が必要です")
        if t.get("kind") == "checklist" and not t.get("items"):
            err("copy.json tools: checklist には items が必要です")
        if t.get("kind") == "venue_compare" and not any(v.get("facility") for v in data.get("venues", [])):
            err("copy.json tools: venue_compare には venues[].facility のある施設が必要です")
        if t.get("kind") == "team_calendar" and not data.get("teams"):
            err("copy.json tools: team_calendar にはチームのデータが必要です")
    if any("tools" in c.get(m, []) for m in ("nav", "tabbar")) and not c.get("tools"):
        err("copy.json: メニューに tools がありますが tools（ツールの一覧）がありません")
    if any("records" in c.get(m, []) for m in ("nav", "tabbar")) and not L.records_config():
        err("copy.json: メニューに records がありますが sport.json に records がありません")
    rec = L.records_config()
    if rec:
        for x in rec.get("official", []):
            if not str(x.get("url", "")).startswith("https://"):
                err("sport.json records.official: リンクは https だけにしてください")
    trial = {v["id"] for v in data.get("venues", []) if (v.get("facility") or {}).get("trial")}
    for f in c.get("features", []):
        for k in ("slug", "file", "name", "title", "description", "summary", "date", "image", "event"):
            if not f.get(k):
                err("copy.json features: %s が必要です（%r）" % (k, f.get("slug")))
        for k in ("file", "image"):
            if f.get(k) and not (L.ROOT / f[k]).exists():
                err("copy.json features %s: %s がありません" % (f.get("slug"), f[k]))
        if f.get("event") not in {ev["id"] for ev in data.get("events", [])}:
            err("copy.json features %s: 大会 %s がありません" % (f.get("slug"), f.get("event")))
        if "venue_order" in f and set(f["venue_order"]) != trial:
            warn("copy.json features %s: 体験のある施設が venue_order と違います（図の画像と施設数の記載を作り直してください）: %s" % (
                f.get("slug"), "、".join(sorted(set(f["venue_order"]) ^ trial))))
    rules = L.ROOT / "rules.html"
    if any("rules" in c.get(m, []) for m in ("nav", "tabbar")) and not rules.exists():
        err("copy.json: メニューに rules がありますが rules.html（ルール解説）がありません")
    if rules.exists():
        rt = rules.read_text(encoding="utf-8")
        if 'class="rules-sources"' not in rt or not re.search(r"確認 \d{4}-\d{2}-\d{2}", rt):
            err("rules.html: 出典と確認日（<aside class=\"rules-sources\"> と「確認 YYYY-MM-DD」）が必要です")
        if re.search(r'href="http://', rt):
            err("rules.html: リンクは https だけにしてください")


def validate_submissions(path, data, events_by_id, articles=None):
    """submissions.json（承認済みの提供情報・読者の投稿）。公開しない項目・個人情報・参照先を確かめる。"""
    if not path.exists():
        return
    try:
        raw = L.load_json(path)
    except Exception as ex:
        err("submissions.json を読めません: %s" % ex)
        return
    seen = set()
    for s in raw.get("submissions", []):
        sid = s.get("submission_id")
        if sid in seen:
            err("submissions.json: submission_id %s が重複しています" % sid)
        seen.add(sid)
        if sid in events_by_id:
            err("submissions.json: submission_id %s が大会IDと重なっています" % sid)
        for x in L.check_submission(s, events=set(events_by_id), teams={t["id"] for t in data.get("teams", [])},
                                    venues={v["id"] for v in data.get("venues", [])}, categories=L.CATEGORIES,
                                    articles=None if articles is None else {a["slug"] for a in articles if a.get("status") == "published"}):
            err("submissions.json " + x)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-only", action="store_true")
    ap.add_argument("--events", default=str(L.EVENTS_FILE))
    ap.add_argument("--articles", default=str(L.ARTICLES_DIR))
    ap.add_argument("--dist", default=str(L.REPO / "dist" / L.SPORT_SLUG))
    ap.add_argument("--base-file", help="比較元の events.json（IDの削除を検出）")
    ap.add_argument("--submissions", default=str(L.SUBMISSIONS_FILE))
    args = ap.parse_args(argv)
    try:
        data = L.load_events(args.events)
    except Exception as ex:
        err("events.json を読めません: %s" % ex)
        data = {"events": []}
    base = L.load_events(args.base_file) if args.base_file else None
    by_id = validate_events(data, base)
    try:
        articles = L.load_articles(args.articles)
    except Exception as ex:
        err("記事を読めません: %s" % ex)
        articles = []
    validate_articles(articles, by_id, data)
    validate_classes(data)
    validate_ads(L.ROOT / "ads.json")
    validate_copy(L.ROOT / "copy.json", data)
    validate_submissions(Path(args.submissions), data, by_id, articles)
    if not args.data_only:
        validate_dist(Path(args.dist))
    for w in warnings:
        print("警告: " + w)
    for x in errors:
        print("エラー: " + x)
    print("検証結果: エラー %d 件、警告 %d 件（大会 %d 件、記事 %d 本）" % (len(errors), len(warnings), len(by_id), len(articles)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
