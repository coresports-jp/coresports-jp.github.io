#!/usr/bin/env python3
"""次に書く定常記事（試合のない時期も出す記事）の題材を選ぶ。

  python3 scripts/evergreen_pick.py            # 次の3本と公開日を表示
  python3 scripts/evergreen_pick.py --json     # 機械で読む形
  python3 scripts/evergreen_pick.py --today 2027-01-04 --count 3

選び方（1回につき1競技1本まで）:
  - docs/evergreen-topics.json のうち、同じ slug の記事（下書きを含む）がまだない題材
  - months がある題材は、公開日の月が合うときだけ
  - 点数 = 最後の記事からの日数（上限60）+ 向こう21日に大会がない競技 +30 + 検索の需要が「高」 +15
公開日は、実行日の翌日以降で空いている火・木・土。すでに記事の公開日になっている日は使わない。
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "engine"))
import corelib as L  # noqa: E402

SLOTS = (1, 3, 5)      # 火・木・土
QUIET_DAYS = 21


def load_state(repo=REPO):
    state = {}
    for d in sorted((repo / "sports").iterdir()):
        if not (d / "events.json").exists():
            continue
        events = json.loads((d / "events.json").read_text(encoding="utf-8"))["events"]
        state[d.name] = {"events": [e for e in events if e.get("status") != "cancelled"],
                         "articles": L.load_articles(d / "articles")}
    return state


def quiet(events, today):
    """向こう QUIET_DAYS 日に開催（開催中を含む）の大会がなければ True。"""
    end = (today + dt.timedelta(days=QUIET_DAYS)).isoformat()
    return not any(e["date"] <= end and (e.get("date_end") or e["date"]) >= today.isoformat() for e in events)


def pick(topics, state, today, count=3):
    dates = {str(a.get("date")) for s in state.values() for a in s["articles"]}
    slots, d = [], today
    while len(slots) < count:
        d += dt.timedelta(days=1)
        if d.weekday() in SLOTS and d.isoformat() not in dates:
            slots.append(d)
    out, used = [], set()
    for slot in slots:
        best = None
        for i, t in enumerate(topics):
            s = state.get(t["sport"])
            if s is None or t["sport"] in used or any(a.get("slug") == t["slug"] for a in s["articles"]):
                continue
            if t.get("months") and slot.month not in t["months"]:
                continue
            last = max((str(a["date"]) for a in s["articles"] if a.get("status") == "published"), default="2000-01-01")
            days = min(60, max(0, (today - dt.date.fromisoformat(last)).days))
            q = quiet(s["events"], today)
            key = (days + 30 * q + 15 * (t.get("demand") == "高"), -i)
            if best is None or key > best[0]:
                best = (key, dict(t, publish_date=slot.isoformat(), score=key[0], days_since_last=days, quiet=q))
        if best is None:
            break
        out.append(best[1])
        used.add(best[1]["sport"])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", help="YYYY-MM-DD（既定は日本時間の今日）")
    ap.add_argument("--count", type=int, default=3)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    today = dt.date.fromisoformat(a.today) if a.today else L.today_jst()
    topics = json.loads((REPO / "docs/evergreen-topics.json").read_text(encoding="utf-8"))["topics"]
    state = load_state()
    res = pick(topics, state, today, a.count)
    left = sum(not any(x.get("slug") == t["slug"] for x in state[t["sport"]]["articles"]) for t in topics if t["sport"] in state)
    if a.json:
        print(json.dumps({"today": today.isoformat(), "remaining": left, "picks": res}, ensure_ascii=False, indent=1))
        return
    for r in res:
        print("%s  %-12s %s（%s）  最後の記事から%d日・%s・%d点" % (
            r["publish_date"], r["sport"], r["title"], r["slug"], r["days_since_last"],
            "向こう3週間大会なし" if r["quiet"] else "大会あり", r["score"]))
    print("残りの題材: %d" % left)


if __name__ == "__main__":
    main()
