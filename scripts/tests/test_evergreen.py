#!/usr/bin/env python3
"""定常記事の題材選び・公開日の予約・出典の取り出しのテスト。"""
import datetime as dt
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(REPO / "engine"), str(REPO / "scripts")]
import corelib as L  # noqa: E402
import evergreen_pick as E  # noqa: E402

MON = dt.date(2027, 1, 4)


def art(slug, date, status="published"):
    return {"slug": slug, "date": date, "status": status}


class Pick(unittest.TestCase):
    def setUp(self):
        self.topics = [{"sport": "a", "slug": "a1", "demand": "中"}, {"sport": "a", "slug": "a2", "demand": "高"},
                       {"sport": "b", "slug": "b1", "demand": "高", "months": [6]}, {"sport": "b", "slug": "b2", "demand": "中"}]
        self.state = {"a": {"events": [{"date": "2027-01-10"}], "articles": [art("x", "2026-12-20")]},
                      "b": {"events": [], "articles": [art("y", "2026-12-20")]}}

    def test_quiet_sport_first_one_per_sport_in_season(self):
        self.assertEqual([(p["slug"], p["publish_date"]) for p in E.pick(self.topics, self.state, MON)],
                         [("b2", "2027-01-05"), ("a2", "2027-01-07")])

    def test_skips_written_and_taken_dates(self):
        self.state["b"]["articles"].append(art("b2", "2027-01-05", "draft"))
        self.assertEqual([(p["slug"], p["publish_date"]) for p in E.pick(self.topics, self.state, MON)], [("a2", "2027-01-07")])

    def test_ongoing_event_is_not_quiet(self):
        self.assertFalse(E.quiet([{"date": "2027-01-01", "date_end": "2027-01-05"}], MON))
        self.assertTrue(E.quiet([{"date": "2027-03-01"}], MON))


class Topics(unittest.TestCase):
    def test_backlog(self):
        ts = json.loads((REPO / "docs/evergreen-topics.json").read_text(encoding="utf-8"))["topics"]
        self.assertEqual(len({(t["sport"], t["slug"]) for t in ts}), len(ts))
        for t in ts:
            self.assertTrue((REPO / "sports" / t["sport"]).is_dir(), t)
            self.assertRegex(t["slug"], L.ID_RE)
            self.assertIn(t["demand"], ("高", "中"))


class Article(unittest.TestCase):
    def test_publish_date(self):
        self.assertFalse(L.is_public_article(art("x", "2027-01-05"), MON))
        self.assertTrue(L.is_public_article(art("x", "2027-01-04"), MON))
        self.assertFalse(L.is_public_article(art("x", "2027-01-01", "draft"), MON))

    def test_sources_hide_memo(self):
        body = ("<!-- 出典（編集部の確認用）:\n- 協会「A」 https://e.jp/a （確認 2026-12-03）: 秘密のメモ\n- 同「B」 https://e.jp/b （確認 2026-12-03）: x\n"
                "- 協会「C」 https://e.jp/c （確認 2026-12-03）: x\n※ 編集メモ https://e.jp/z\n-->\n本文 [C](https://e.jp/c)")
        got = L.article_sources({"_body": body})
        self.assertEqual([(x["name"], x["url"]) for x in got], [("協会「A」", "https://e.jp/a"), ("協会「B」", "https://e.jp/b")])
        self.assertEqual(L.article_sources({"_body": "本文だけ"}), [])


if __name__ == "__main__":
    unittest.main()
