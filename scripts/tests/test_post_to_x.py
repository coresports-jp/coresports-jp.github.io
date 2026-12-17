#!/usr/bin/env python3
"""X への自動投稿（scripts/post_to_x.py）のテスト。ネットワークには出ない。

  python3 scripts/tests/test_post_to_x.py
"""
import datetime as dt
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import post_to_x as X   # noqa: E402

JST = X.JST


def ev(i, date, title="全日本大学選手権 決勝", sport="ラクロス", pref="東京都", status="scheduled"):
    return {"id": i, "type": "event", "sport": "x", "sport_ja": sport, "title": title, "prefecture": pref, "event_date": date,
            "url": "https://coresports.jp/x/events/%s/" % i, "description": "", "published_at": "2026-12-01T00:00:00+09:00", "status": status}


def art(i, title="記事のタイトル", desc="説明文", t="article", at="2026-12-10T00:00:00+09:00"):
    return {"id": i, "type": t, "sport": "x", "sport_ja": "ラクロス", "title": title, "url": "https://coresports.jp/x/notes/%s/" % i,
            "description": desc, "published_at": at}


class WeightTest(unittest.TestCase):
    def test_ascii_is_one(self):
        self.assertEqual(X.weighted_len("abc123 #tag"), 11)

    def test_japanese_is_two(self):
        self.assertEqual(X.weighted_len("ラクロス"), 8)
        self.assertEqual(X.weighted_len("全角ＡＢ"), 8)

    def test_mixed(self):
        self.assertEqual(X.weighted_len("a大b"), 4)

    def test_newline_is_one(self):
        self.assertEqual(X.weighted_len("あ\nあ"), 5)

    def test_url_is_23_whatever_the_length(self):
        short = "https://a.jp/"
        long_ = "https://coresports.jp/lacrosse/events/jnclc2026-final/?utm_source=x&utm_medium=social&utm_campaign=auto_new"
        self.assertEqual(X.weighted_len(short), 23)
        self.assertEqual(X.weighted_len(long_), 23)
        self.assertEqual(X.weighted_len("あ\n" + long_), 2 + 1 + 23)

    def test_limit_boundary(self):
        self.assertLessEqual(X.weighted_len("あ" * 140), 280)
        self.assertGreater(X.weighted_len("あ" * 141), 280)

    def test_clip(self):
        t = X.clip("あ" * 200, 20)
        self.assertLessEqual(X.weighted_len(t), 20)
        self.assertTrue(t.endswith("…"))
        self.assertEqual(X.clip("短い", 20), "短い")


class TextTest(unittest.TestCase):
    def test_every_text_is_within_limit(self):
        long_title = "とても長い大会の名前" * 6
        events = [ev("e%d" % i, "2026-12-2%d" % i, title=long_title) for i in range(7)]
        for text in (X.build_new(events), X.build_weekend(events, dt.date(2026, 12, 19)),
                     X.build_single(art("a", long_title, "長い説明文。" * 80)), X.build_single(art("g", "t", "d" * 500, t="guide"))):
            self.assertLessEqual(X.weighted_len(text), 280, text)
            self.assertIn("utm_source=x&utm_medium=social&utm_campaign=auto_", text)

    def test_new_template(self):
        events = [ev("e1", "2026-12-19", title="大会A", sport="ラクロス", pref="東京都"),
                  ev("e2", "2026-12-20", title="大会B", sport="モルック", pref="兵庫県")]
        self.assertEqual(X.build_new(events), "\n".join([
            "新しく掲載した大会・体験会📅", "", "🟢 ラクロス｜大会A（東京都・12/19）", "🟢 モルック｜大会B（兵庫県・12/20）", "",
            "一覧👇", "https://coresports.jp/events/?utm_source=x&utm_medium=social&utm_campaign=auto_new", "#ラクロス #モルック"]))

    def test_weekend_template(self):
        text = X.build_weekend([ev("e1", "2026-12-19", title="大会A")], dt.date(2026, 12, 19))
        self.assertEqual(text.split("\n")[0], "今週末（12/19・12/20）の大会・体験会📅")
        self.assertIn("utm_campaign=auto_weekend\n#ラクロス", text)

    def test_single_template(self):
        text = X.build_single(art("a", "題名", "説明文"))
        self.assertEqual(text, "【ラクロス】題名\n\n説明文\n\nhttps://coresports.jp/x/notes/a/?utm_source=x&utm_medium=social&utm_campaign=auto_article\n#ラクロス")

    def test_description_is_cut_at_60_chars(self):
        text = X.build_single(art("a", "題", "あ" * 100))
        desc = text.split("\n\n")[1]
        self.assertEqual(desc, "あ" * 60 + "…")

    def test_list_shows_four_and_rest_count(self):
        events = [ev("e%d" % i, "2026-12-%02d" % (20 + i), title="大会%d" % i) for i in range(6)]
        text = X.build_new(events)
        self.assertEqual(text.count("🟢"), 4)
        self.assertIn("（ほか2件）", text)

    def test_list_without_rest(self):
        self.assertNotIn("ほか", X.build_new([ev("e1", "2026-12-20")]))

    def test_cut_order_hashtags_then_prefecture_then_count(self):
        title = "大会名" * 9
        events = [ev("e%d" % i, "2026-12-20", title=title) for i in range(4)]
        text = X.build_new(events)
        self.assertNotIn("#", text)                 # ハッシュタグは削った
        self.assertNotIn("東京都", text)            # 都道府県も削った
        self.assertLessEqual(text.count("🟢"), 3)   # 件数を減らした
        self.assertIn("ラクロス｜", text)           # 競技名は残る

    def test_hashtags_cut_first(self):
        events = [ev("e%d" % i, "2026-12-20", title="大会名" * 3 + str(i)) for i in range(4)]
        text = X.build_new(events)
        self.assertLessEqual(X.weighted_len(text), 280)
        if "#" not in text:
            self.assertIn("東京都", text)

    def test_description_cut_before_hashtag_and_title(self):
        text = X.build_single(art("a", "題" * 60, "説明" * 30))
        self.assertLessEqual(X.weighted_len(text), 280)
        self.assertIn("#ラクロス", text)            # 説明文を短くして、ハッシュタグは残す
        self.assertLess(len(text.split("\n\n")[1]), 60)
        text = X.build_single(art("a", "題" * 125, "説明" * 30))
        self.assertLessEqual(X.weighted_len(text), 280)
        self.assertNotIn("説明", text)              # 説明文が尽きたら、次はハッシュタグ
        self.assertNotIn("#", text)

    def test_banned_words_not_in_templates(self):
        events = [ev("e1", "2026-12-20")]
        for text in (X.build_new(events), X.build_weekend(events, dt.date(2026, 12, 19)), X.build_single(art("a"))):
            for w in ("ニッチ", "マイナー"):
                self.assertNotIn(w, text)


class PlanTest(unittest.TestCase):
    now = dt.datetime(2026, 12, 17, 12, 15, tzinfo=JST)   # 木曜

    def plan(self, items, handled=(), now=None, total=4, single=2, per_run=2):
        return X.plan_posts(items, set(handled), now or self.now, total, single, per_run)

    def test_past_and_unverified_events_not_posted(self):
        items = [ev("old", "2026-12-16"), ev("unv", "2026-12-20", status="unverified"), ev("ok", "2026-12-17")]
        p = self.plan(items)
        self.assertEqual([x.keys for x in p], [["ok"]])

    def test_handled_items_skipped(self):
        self.assertEqual(self.plan([ev("a", "2026-12-20")], handled=["a"]), [])

    def test_new_events_grouped_in_one_post(self):
        p = self.plan([ev("a", "2026-12-20"), ev("b", "2026-12-21"), ev("c", "2026-12-22"), ev("d", "2026-12-23"), ev("e", "2026-12-24")])
        self.assertEqual(len(p), 1)
        self.assertEqual(len(p[0].keys), 5)   # 5件とも投稿済みにする
        self.assertIn("ほか1件", p[0].text)

    def test_articles_one_by_one_two_a_day(self):
        items = [art("a1", at="2026-12-01T00:00:00+09:00"), art("a2", at="2026-12-02T00:00:00+09:00"), art("a3", at="2026-12-03T00:00:00+09:00")]
        p = self.plan(items, per_run=10)
        self.assertEqual([x.keys for x in p], [["a1"], ["a2"]])

    def test_daily_total_cap(self):
        items = [ev("a", "2026-12-20"), art("a1")]
        self.assertEqual(len(self.plan(items, total=1)), 1)
        self.assertEqual(self.plan(items, total=0), [])

    def test_single_quota_used_up(self):
        p = self.plan([art("a1"), ev("a", "2026-12-20")], single=0)
        self.assertEqual([x.kind for x in p], ["new"])

    def test_per_run_cap_defers_the_rest(self):
        items = [ev("a", "2026-12-20"), art("a1"), art("a2")]
        self.assertEqual(len(self.plan(items, per_run=2)), 2)

    def test_weekend_only_on_friday_evening(self):
        items = [ev("sat", "2026-12-19"), ev("sun", "2026-12-20"), ev("mon", "2026-12-21")]
        fri_pm = dt.datetime(2026, 12, 18, 20, 0, tzinfo=JST)
        kinds = [x.kind for x in self.plan(items, now=fri_pm)]
        self.assertEqual(kinds, ["weekend", "new"])
        weekend = self.plan(items, now=fri_pm)[0]
        self.assertEqual(weekend.keys, ["weekend:2026-12-19"])
        self.assertIn("🟢", weekend.text)
        self.assertNotIn("・12/21", weekend.text)
        self.assertNotIn("12/21）", weekend.text)
        self.assertEqual([x.kind for x in self.plan(items, now=dt.datetime(2026, 12, 18, 12, 15, tzinfo=JST))], ["new"])   # 金曜の昼は出さない
        self.assertEqual([x.kind for x in self.plan(items, now=dt.datetime(2026, 12, 17, 20, 0, tzinfo=JST))], ["new"])    # 木曜は出さない

    def test_weekend_once_per_week(self):
        items = [ev("sat", "2026-12-19")]
        fri_pm = dt.datetime(2026, 12, 18, 20, 0, tzinfo=JST)
        self.assertEqual([x.kind for x in self.plan(items, handled=["weekend:2026-12-19"], now=fri_pm)], ["new"])

    def test_quiet_hours(self):
        for h, quiet in ((6, True), (7, False), (12, False), (22, False), (23, True), (0, True)):
            self.assertEqual(X.in_quiet_hours(dt.datetime(2026, 12, 17, h, 0, tzinfo=JST)), quiet, h)


class StateTest(unittest.TestCase):
    def test_count_today_in_jst(self):
        entries = [{"at": "2026-12-17T03:00:00+00:00", "kind": "new"},       # JST 12:00 の 12/17
                   {"at": "2026-12-16T16:00:00+00:00", "kind": "article"},   # JST 01:00 の 12/17
                   {"at": "2026-12-16T14:00:00+00:00", "kind": "article"}]   # JST 23:00 の 12/16
        self.assertEqual(X.count_today(entries, dt.date(2026, 12, 17)), (2, 1))

    def test_first_run_state_registers_all(self):
        s = X.new_state(dt.datetime(2026, 12, 17, 12, 0, tzinfo=JST), ["a", "b"])
        self.assertEqual(set(s["posted"]), {"a", "b"})
        self.assertEqual(s["posts"], [])


class IssueTest(unittest.TestCase):
    def test_issue_roundtrip(self):
        p = X.Post("new", ["a", "b"], "【新着】テスト\n\nhttps://coresports.jp/events/?utm_source=x")
        q = X.parse_issue(X.issue_body(p))
        self.assertEqual((q.kind, q.keys, q.text), (p.kind, p.keys, p.text))

    def test_edited_text_is_used(self):
        body = X.issue_body(X.Post("article", ["a"], "元の文")).replace("元の文", "直した文")
        self.assertEqual(X.parse_issue(body).text, "直した文")


class OAuth2Test(unittest.TestCase):
    """トークン更新と Bearer 投稿（HTTP は差し替え、ネットワークには出ない）。"""

    class Resp:
        def __init__(self, data):
            self.data = data

        def read(self):
            return json.dumps(self.data).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def setUp(self):
        import tempfile
        self.out = Path(tempfile.mkdtemp()) / "new_refresh"
        self.reqs = []
        self._open = X.urllib.request.urlopen
        self._env = dict(os.environ)
        os.environ["X_TOKEN_OUT"] = str(self.out)

        def fake(req, timeout=0):
            self.reqs.append(req)
            if req.full_url == X.TOKEN_URL:
                return self.Resp({"access_token": "AT1", "refresh_token": "RT2", "expires_in": 7200})
            return self.Resp({"data": {"id": "t%d" % len(self.reqs)}})
        X.urllib.request.urlopen = fake

    def tearDown(self):
        import shutil
        X.urllib.request.urlopen = self._open
        os.environ.clear()
        os.environ.update(self._env)
        shutil.rmtree(self.out.parent)

    def creds(self):
        return {"X_CLIENT_ID": "cid", "X_CLIENT_SECRET": "csec", "X_REFRESH_TOKEN": "RT1"}

    def test_refresh_then_bearer_post(self):
        c = self.creds()
        self.assertEqual(X.post_tweet("こんにちは", c), "t2")
        tok, tweet = self.reqs
        import base64
        self.assertEqual(tok.get_header("Authorization"), "Basic " + base64.b64encode(b"cid:csec").decode())
        self.assertIn(b"grant_type=refresh_token", tok.data)
        self.assertIn(b"refresh_token=RT1", tok.data)
        self.assertEqual(tweet.get_header("Authorization"), "Bearer AT1")

    def test_new_refresh_token_saved_and_private(self):
        X.post_tweet("a", self.creds())
        self.assertEqual(self.out.read_text(), "RT2")
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)

    def test_refresh_only_once_per_run(self):
        c = self.creds()
        X.post_tweet("a", c)
        X.post_tweet("b", c)
        self.assertEqual(sum(r.full_url == X.TOKEN_URL for r in self.reqs), 1)

    def test_credentials_are_cached(self):
        X._CREDS.clear()
        os.environ.update({"X_CLIENT_ID": "i", "X_CLIENT_SECRET": "s", "X_REFRESH_TOKEN": "r"})
        a = X.credentials()
        a["access_token"] = "x"
        self.assertIs(X.credentials(), a)
        X._CREDS.clear()

    def test_missing_credentials(self):
        X._CREDS.clear()
        for n in ("X_CLIENT_ID", "X_CLIENT_SECRET", "X_REFRESH_TOKEN"):
            os.environ.pop(n, None)
        with self.assertRaises(SystemExit):
            X.credentials()


class FlowTest(unittest.TestCase):
    """run / approved の流れ（X と GitHub は差し替えて、ネットワークには出ない）。"""

    def setUp(self):
        import json, tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.feed = self.tmp / "feed.json"
        self.state = self.tmp / "data" / "x_posted.json"
        self.items = [ev("old", "2026-12-30"), art("a1")]
        self.feed.write_text(json.dumps({"items": self.items}), encoding="utf-8")
        self.sent = []
        self._post = X.post_tweet
        X.post_tweet = lambda text, creds: self.sent.append(text) or "id%d" % len(self.sent)
        self._cred = X.credentials
        X.credentials = lambda: {}

    def tearDown(self):
        import shutil
        X.post_tweet, X.credentials = self._post, self._cred
        shutil.rmtree(self.tmp)

    def run_cli(self, mode, now):
        return X.main(["run", "--mode", mode, "--feed", str(self.feed), "--state", str(self.state), "--now", now])

    def test_first_run_registers_without_posting_then_posts_only_new(self):
        import json
        self.assertEqual(self.run_cli("auto", "2026-12-17T12:15"), 0)
        self.assertEqual(self.sent, [])
        self.assertEqual(set(json.loads(self.state.read_text())["posted"]), {"old", "a1"})
        self.items += [ev("new1", "2026-12-31"), art("a2")]
        self.feed.write_text(json.dumps({"items": self.items}), encoding="utf-8")
        self.assertEqual(self.run_cli("auto", "2026-12-17T12:15"), 0)
        self.assertEqual(len(self.sent), 2)
        self.run_cli("auto", "2026-12-17T19:30")   # 同じものは二度投稿しない
        self.assertEqual(len(self.sent), 2)

    def test_dry_run_writes_nothing(self):
        self.run_cli("dry-run", "2026-12-17T12:15")
        self.assertFalse(self.state.exists())

    def test_quiet_hours_post_nothing(self):
        import json
        self.run_cli("auto", "2026-12-17T12:15")
        self.items.append(ev("new1", "2026-12-31"))
        self.feed.write_text(json.dumps({"items": self.items}), encoding="utf-8")
        self.run_cli("auto", "2026-12-17T23:30")
        self.run_cli("auto", "2026-12-18T06:59")
        self.assertEqual(self.sent, [])

    def test_failure_keeps_item_unposted_and_exits_nonzero(self):
        import json
        self.run_cli("auto", "2026-12-17T12:15")
        self.items.append(ev("new1", "2026-12-31"))
        self.feed.write_text(json.dumps({"items": self.items}), encoding="utf-8")

        def boom(text, creds):
            raise RuntimeError("403")
        X.post_tweet = boom
        self.assertEqual(self.run_cli("auto", "2026-12-17T12:15"), 1)
        self.assertNotIn("new1", json.loads(self.state.read_text())["posted"])

    def test_approval_creates_issue_and_approved_posts_edited_text(self):
        import json
        calls = []

        class FakeGH:
            issues = []

            def call(self, method, path, body=None):
                calls.append((method, path, body))
                if method == "POST" and path == "/issues":
                    n = len(self.issues) + 1
                    self.issues.append({"number": n, "state": "open", "body": body["body"], "created_at": "2026-12-17T03:15:00Z",
                                        "labels": [{"name": l} for l in body["labels"]]})
                    return {"number": n}
                if method == "GET":
                    return self.issues[int(path.rsplit("/", 1)[1]) - 1]
                if method == "PATCH":
                    self.issues[int(path.split("/")[2]) - 1]["state"] = "closed"

            def drafts(self, state="all"):
                return [i for i in self.issues if state == "all" or i["state"] == state]
        gh = FakeGH()
        orig = X.GitHub
        X.GitHub = lambda: gh
        try:
            self.run_cli("auto", "2026-12-17T12:15")
            self.items.append(ev("new1", "2026-12-31"))
            self.feed.write_text(json.dumps({"items": self.items}), encoding="utf-8")
            self.run_cli("approval", "2026-12-17T12:15")
            self.assertEqual(len(gh.issues), 1)
            self.run_cli("approval", "2026-12-17T19:30")   # 案がすでにあるので作り直さない
            self.assertEqual(len(gh.issues), 1)
            self.assertEqual(self.sent, [])
            gh.issues[0]["body"] = gh.issues[0]["body"].replace("新しく掲載した", "【直した】")
            gh.issues[0]["labels"].append({"name": "approved"})
            self.assertEqual(X.main(["approved", "--issue", "1", "--state", str(self.state), "--now", "2026-12-17T19:35"]), 0)
            self.assertEqual(len(self.sent), 1)
            self.assertTrue(self.sent[0].startswith("【直した】"))
            self.assertEqual(gh.issues[0]["state"], "closed")
            self.assertIn("new1", json.loads(self.state.read_text())["posted"])
        finally:
            X.GitHub = orig


if __name__ == "__main__":
    unittest.main(verbosity=1)
