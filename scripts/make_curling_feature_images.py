#!/usr/bin/env python3
"""カーリングの特集ページ（/curling/watch-and-try/）の図解を作る。Pillow と Anton・Noto Sans JP が必要（サイトのビルドには不要）。

  python3 scripts/make_curling_feature_images.py

- sports/curling/static/img/watch-and-try-main.png   ページのメイン画像・OGP（1200×630）
- sports/curling/static/img/watch-and-try-venues.png 体験できる施設の一覧の図（1200×900）
- sports/curling/docs/press/ に同じ図の2倍の大きさ（プレスリリース用。サイトには出さない）

施設の名前・所在地・数、大会の日程・会場は events.json から取る。データが変わったら作り直す。
図形だけで描く（写真・生成AIの画像・大会のロゴ・選手は使わない）。
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SPORT = ROOT / "sports" / "curling"
INK, TEAL_D, TEAL, LIME = (12, 15, 14), (6, 32, 27), (14, 79, 67), (212, 255, 63)
PAPER, WHITE, MUTED, ICE = (244, 244, 240), (255, 255, 255), (91, 102, 98), (226, 240, 240)
RED, YELLOW, STONE, STONE_D = (206, 66, 58), (240, 190, 48), (142, 152, 158), (96, 106, 112)
JA = Path.home() / "Library/Fonts/NotoSansJP-VariableFont_wght.ttf"
ANTON = Path.home() / "Library/Fonts/Anton-Regular.ttf"
S = 2   # 2倍で描き、サイト用は縮小する


class Pen:
    def __init__(self, w, h, bg):
        self.img = Image.new("RGB", (w * S, h * S), bg)
        self.d = ImageDraw.Draw(self.img)

    def font(self, size, weight=700, en=False):
        f = ImageFont.truetype(str(ANTON if en else JA), round(size * S))
        if not en:
            f.set_variation_by_axes([weight])
        return f

    def text(self, x, y, s, size, fill, weight=700, en=False, anchor="ls", max_w=None):
        f = self.font(size, weight, en)
        while max_w and self.d.textlength(s, font=f) > max_w * S:
            size -= 1
            f = self.font(size, weight, en)
        self.d.text((x * S, y * S), s, font=f, fill=fill, anchor=anchor)
        return self.d.textlength(s, font=f) / S

    def circle(self, x, y, r, fill=None, outline=None, width=0):
        self.d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=fill, outline=outline, width=width * S)

    def box(self, x, y, w, h, r, fill):
        self.d.rounded_rectangle([x * S, y * S, (x + w) * S, (y + h) * S], radius=r * S, fill=fill)

    def line(self, x1, y1, x2, y2, fill, width):
        self.d.line([x1 * S, y1 * S, x2 * S, y2 * S], fill=fill, width=round(width * S))

    def stone(self, x, y, r, color):
        """上から見たストーン（花崗岩の胴と、色の付いた持ち手）。"""
        self.circle(x + 3, y + 5, r, fill=(150, 178, 180))
        self.circle(x, y, r, fill=STONE, outline=STONE_D, width=2)
        self.circle(x, y, r * .62, fill=color)
        self.line(x - r * .34, y, x + r * .34, y, WHITE, r * .2)

    def logo(self, x, y, size, fill):
        w = self.text(x, y, "CoreSports", size, fill, en=True)
        self.text(x + w, y, ".", size, LIME if fill == WHITE else TEAL, en=True)

    def save(self, name):
        press, web = SPORT / "docs" / "press", SPORT / "static" / "img"
        press.mkdir(parents=True, exist_ok=True)
        self.img.save(press / name.replace(".png", "@2x.png"), optimize=True)
        small = self.img.resize((self.img.width // S, self.img.height // S), Image.LANCZOS)
        small.quantize(256, dither=Image.Dither.NONE).save(web / name, optimize=True)
        print("書き出し", name, small.size)


def day(iso):
    y, m, d = (int(x) for x in iso.split("-"))
    return m, d


def load():
    data = json.loads((SPORT / "events.json").read_text(encoding="utf-8"))
    feature = json.loads((SPORT / "copy.json").read_text(encoding="utf-8"))["features"][0]
    by = {v["id"]: v for v in data["venues"]}
    venues = [by[i] for i in feature["venue_order"]]
    trial = {v["id"] for v in data["venues"] if (v.get("facility") or {}).get("trial")}
    if trial != set(feature["venue_order"]):
        sys.exit("体験のある施設が copy.json の venue_order と違います: %s" % sorted(trial ^ set(feature["venue_order"])))
    ev = next(e for e in data["events"] if e["id"] == "jcc2027")
    return venues, ev, by[ev["venue_id"]]


def main_image(venues, ev, hall):
    p = Pen(1200, 630, TEAL_D)
    # 右：上から見たシートとハウス
    p.d.rectangle([700 * S, 0, 1200 * S, 630 * S], fill=ICE)
    cx, cy = 940, 330
    for r, c in ((196, (47, 111, 158)), (131, WHITE), (66, RED), (22, WHITE)):
        p.circle(cx, cy, r, fill=c)
    p.line(cx, 0, cx, 630, (120, 150, 155), 2)
    p.line(700, cy, 1200, cy, (120, 150, 155), 2)
    p.line(700, 72, 1200, 72, (120, 150, 155), 2)
    for x, y, c in ((968, 306, YELLOW), (884, 392, RED), (1040, 424, YELLOW), (902, 214, RED), (846, 540, YELLOW)):
        p.stone(x, y, 31, c)
    # 左：題名と2つの案内（入口の記事カードでは左右が約100px切れるので、文字は内側に置く）
    p.logo(128, 96, 34, WHITE)
    p.text(300, 94, "カーリング特集", 20, LIME, 800)
    p.text(128, 178, "カーリングを", 50, WHITE, 900)
    p.text(128, 246, "観る・体験する", 58, WHITE, 900)
    p.text(558, 246, "2027", 58, LIME, en=True)
    (m1, d1), (m2, d2) = day(ev["date"]), day(ev["date_end"])
    p.box(128, 290, 548, 128, 16, TEAL)
    p.text(152, 330, "観る", 22, LIME, 900)
    p.text(218, 330, "日本カーリング選手権 横浜2027", 22, WHITE, 800, max_w=450)
    w = p.text(152, 394, "%d/%d–%d/%d" % (m1, d1, m2, d2), 44, WHITE, en=True)
    p.text(152 + w + 22, 392, hall["name"], 24, WHITE, 700)
    p.box(128, 434, 548, 128, 16, TEAL)
    p.text(152, 474, "体験する", 22, LIME, 900)
    p.text(262, 474, "体験の案内があるカーリング場", 22, WHITE, 800, max_w=410)
    w = p.text(152, 540, str(len(venues)), 52, WHITE, en=True)
    w2 = p.text(152 + w + 8, 538, "施設", 26, WHITE, 800)
    regions = list(dict.fromkeys(v["region"] for v in venues))
    p.text(152 + w + w2 + 32, 537, "・".join(regions), 21, WHITE, 600)
    p.save("watch-and-try-main.png")


def venues_image(venues):
    p = Pen(1200, 900, PAPER)
    p.logo(60, 78, 30, INK)
    p.text(60, 142, "体験できるカーリング場 %d施設" % len(venues), 44, INK, 900)
    regions = list(dict.fromkeys(v["region"] for v in venues))
    checked = min(v["facility"]["checked_at"] for v in venues)
    y = 178
    n = 0
    for r in regions:
        vs = [v for v in venues if v["region"] == r]
        h = 72 * len(vs) + 6
        p.box(60, y, 1080, h, 14, WHITE)
        p.box(60, y, 150, h, 14, TEAL)
        p.d.rectangle([190 * S, y * S, 210 * S, (y + h) * S], fill=TEAL)
        p.text(135, y + h / 2, r, 26, WHITE, 900, anchor="mm")
        for i, v in enumerate(vs):
            n += 1
            my = y + 3 + 72 * i + 36
            if i:
                p.line(230, my - 36, 1120, my - 36, (226, 228, 223), 1)
            p.stone(252, my, 21, RED if n % 2 else YELLOW)
            p.text(292, my, v["name"], 24, INK, 800, anchor="lm", max_w=520)
            pref = {"北海道": "北海道"}.get(r, "")
            place = v["area"][len(pref):] if pref else v["area"][3:]
            p.text(1116, my, place, 20, MUTED, 600, anchor="rm", max_w=280)
        y += h + 12
    m = checked.split("-")
    p.text(60, 872, "各施設の公式サイトで体験の案内を確認（%s年%d月%d日）。受付状況・対象・料金は各施設の公式サイトへ。" % (m[0], int(m[1]), int(m[2])), 18, MUTED, 600, max_w=1080)
    p.save("watch-and-try-venues.png")


if __name__ == "__main__":
    vs, event, hall_ = load()
    main_image(vs, event, hall_)
    venues_image(vs)
