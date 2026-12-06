#!/usr/bin/env python3
"""ファビコン（「コアスポ」の2行）と、入口の OGP 画像（portal/static/og.jpg）を作る。Pillow とフォントが必要（サイトのビルドには不要）。

  python3 scripts/make_brand_assets.py

- ファビコン：portal/static/favicon.ico（16・32・48px）、icon-192.png、apple-touch-icon.png（180px）。
  build_portal.py が favicon.ico を dist/ の直下にも置く。文字は Noto Sans JP の Black。
- 入口の OGP 画像：1200×630。各競技のカード画像（portal/static/<競技>.jpg）を背景に、ロゴ（Anton の「CoreSports.」と「コアスポ」）と見出し。
  背景は画像生成AIの画像だが、画像の中には表記を入れない（サイトのフッターの脚注で説明する）。
フォント：Noto Sans JP（~/Library/Fonts/NotoSansJP-VariableFont_wght.ttf）と Anton（~/Library/Fonts/Anton-Regular.ttf）。
"""
import json
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFont
except ImportError:  # pragma: no cover
    raise SystemExit("Pillow が必要です: python3 -m pip install Pillow")

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "portal" / "static"
INK = (12, 15, 14)
LIME = (212, 255, 63)
WHITE = (246, 247, 242)
MUTED = (196, 202, 196)
NOTO = [Path.home() / "Library/Fonts/NotoSansJP-VariableFont_wght.ttf", Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc")]
ANTON = [Path.home() / "Library/Fonts/Anton-Regular.ttf", Path("/usr/share/fonts/truetype/anton/Anton-Regular.ttf")]


def find(paths, name):
    p = next((p for p in paths if p.exists()), None)
    if not p:
        raise SystemExit("%s のフォントが見つかりません（%s）" % (name, " / ".join(str(x) for x in paths)))
    return p


def noto(size, weight):
    f = ImageFont.truetype(str(find(NOTO, "Noto Sans JP")), size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def anton(size):
    return ImageFont.truetype(str(find(ANTON, "Anton")), size)


def icon(size, rounded=True):
    """「コア／スポ」の2行。大きく描いてから縮める（小さいサイズでもつぶれにくい）。"""
    S = 1024
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, S - 1, S - 1), radius=200 if rounded else 0, fill=INK + (255,))
    f = noto(440, 900)
    for row, text in enumerate(("コア", "スポ")):
        box = d.textbbox((0, 0), text, font=f)
        w, h = box[2] - box[0], box[3] - box[1]
        y = S * (0.29 + 0.44 * row) - h / 2 - box[1]
        d.text(((S - w) / 2 - box[0], y), text, font=f, fill=LIME)
    return img.resize((size, size), Image.LANCZOS)


def draw_logo(d, x, y, size):
    """ロゴ：Anton の「CoreSports」＋ライムの「.」＋「コアスポ」。右端の x を返す。"""
    f = anton(size)
    d.text((x, y), "CoreSports", font=f, fill=WHITE)
    x2 = x + d.textlength("CoreSports", font=f)
    d.text((x2, y), ".", font=f, fill=LIME)
    x3 = x2 + d.textlength(".", font=f) + size * 0.22
    jf = noto(int(size * 0.36), 900)
    top = d.textbbox((0, 0), "C", font=f)[1]   # 英字の上端にそろえる
    d.text((x3, y + top), "コアスポ", font=jf, fill=LIME)
    return x3 + d.textlength("コアスポ", font=jf)


def portal_og():
    W, H = 1200, 630
    sports = [s["path"].strip("/") for s in json.loads((REPO / "portal" / "site.json").read_text(encoding="utf-8"))["sports"]]
    tiles = [STATIC / ("%s.jpg" % s) for s in sports if (STATIC / ("%s.jpg" % s)).exists()]
    bg = Image.new("RGB", (W, H), INK)
    n = max(len(tiles), 1)
    for i, p in enumerate(tiles):   # 競技の画像を縦の帯に並べる
        x0, x1 = round(W * i / n), round(W * (i + 1) / n)
        im = Image.open(p).convert("RGB")
        scale = max((x1 - x0) / im.width, H / im.height)
        im = im.resize((int(im.width * scale) + 1, int(im.height * scale) + 1), Image.LANCZOS)
        left = (im.width - (x1 - x0)) // 2
        bg.paste(im.crop((left, (im.height - H) // 2, left + x1 - x0, (im.height - H) // 2 + H)), (x0, 0))
    bg = ImageEnhance.Brightness(bg).enhance(0.42)
    shade = Image.new("L", (W, H))
    for x in range(W):   # 左側（文字の下）をさらに暗く
        shade.paste(int(150 * max(0.0, 1 - x / (W * 0.8))), (x, 0, x + 1, H))
    bg = Image.composite(Image.new("RGB", (W, H), INK), bg, shade)
    d = ImageDraw.Draw(bg)
    x = 72
    draw_logo(d, x, 64, 64)
    hf = noto(76, 900)
    d.text((x, 238), "スポーツの熱狂は、", font=hf, fill=WHITE)
    d.text((x, 336), "ひとつじゃない。", font=hf, fill=WHITE)
    d.text((x, 460), "知る。観る。プレーする。応援する。", font=noto(32, 900), fill=LIME)
    d.text((x, H - 76), "coresports.jp", font=noto(24, 700), fill=MUTED)
    return bg


def main():
    STATIC.mkdir(parents=True, exist_ok=True)
    icon(256).save(STATIC / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    icon(192).save(STATIC / "icon-192.png", optimize=True)
    icon(180, rounded=False).convert("RGB").save(STATIC / "apple-touch-icon.png", optimize=True)
    portal_og().save(STATIC / "og.jpg", "JPEG", quality=82, optimize=True, progressive=True)
    print("書き出し: portal/static/favicon.ico・icon-192.png・apple-touch-icon.png・og.jpg")
    return 0


if __name__ == "__main__":
    sys.exit(main())
