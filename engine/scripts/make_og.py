#!/usr/bin/env python3
"""大会・記事のページごとの OGP 画像（SNS で共有したときの画像）を作る。Pillow と日本語フォントが必要（サイトのビルドには不要）。

  python3 build.py                              # 先に公開用のビルドをする（各競技の .cache/og.json に描く内容が記録される）
  python3 sport.py padel make_og                # sports/padel/static/og/ に 1200×630 の JPEG を書き出す
  python3 sport.py padel make_og --font <path>  # フォントを指定する

描くのは、ビルドが記録した大会名・記事の題名・日付・会場だけ（ページに表示している内容と同じ）。選手の名前や写真は使わない。
背景は競技のキービジュアル（static/img/hero.jpg）。画像生成AIの画像だが、画像の中には表記を入れない（サイトのフッターの脚注で説明する）。
画像には内容の指紋を入れ、ビルドは指紋が今の内容と合う画像だけを使う（大会の日程を直して画像を作り直していなければ、共通の画像に戻る）。
記録にない画像（公開をやめた記事など）は削除する。内容が同じなら同じ画像になるので、git の差分は変わったものだけになる。
画像がない大会・記事は、これまでどおり競技の共通の画像を使う。
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import corelib as L  # noqa: E402

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    raise SystemExit("Pillow が必要です: python3 -m pip install Pillow")

W, H = 1200, 630
AP = None   # Anton のパス（main で決める）
INK = (12, 15, 14)
LIME = (212, 255, 63)
WHITE = (246, 247, 242)
MUTED = (196, 202, 196)
FONTS = [
    Path.home() / "Library/Fonts/NotoSansJP-VariableFont_wght.ttf",
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    Path("/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc"),
]
ANTON = [Path.home() / "Library/Fonts/Anton-Regular.ttf", Path("/usr/share/fonts/truetype/anton/Anton-Regular.ttf")]   # ロゴの英字（サイトと同じ）


def font(path, size, weight):
    f = ImageFont.truetype(str(path), size)
    try:
        f.set_variation_by_axes([weight])   # 可変フォント（Noto Sans JP）の太さ
    except Exception:
        pass
    return f


def wrap(draw, text, f, width, max_lines):
    """1文字ずつ折り返す（日本語。行末近くに空白があればそこで切る）。入りきらなければ最後の行を「…」で切る。"""
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=f) > width:
            cut = cur.rfind(" ")
            if 0 < cut and len(cur) - cut <= 8:   # 近くに空白があれば、語の途中で切らない
                lines.append(cur[:cut])
                cur = cur[cut + 1:] + ch
            else:
                lines.append(cur)
                cur = ch.lstrip()
        else:
            cur += ch
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and draw.textlength(lines[-1] + "…", font=f) > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "…"
    return lines


def background(src):
    img = Image.open(src).convert("RGB")
    scale = max(W / img.width, H / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left, top = (img.width - W) // 2, (img.height - H) // 2
    img = img.crop((left, top, left + W, top + H))
    # 左から右へ暗くするグラデーション（文字を読みやすく）
    shade = Image.new("L", (W, 1))
    for x in range(W):
        shade.putpixel((x, 0), int(235 - 120 * x / W))
    shade = shade.resize((W, H))
    return Image.composite(Image.new("RGB", (W, H), INK), img, shade)


def render(spec, bg, site, fp):
    img = bg.copy()
    d = ImageDraw.Draw(img)
    x = 72
    # ロゴ：サイトのヘッダーと同じ Anton の「CoreSports.」＋「コアスポ」＋競技名
    brand = ImageFont.truetype(str(AP), 46)
    d.text((x, 56), "CoreSports", font=brand, fill=WHITE)
    bw = d.textlength("CoreSports", font=brand)
    d.text((x + bw, 56), ".", font=brand, fill=LIME)
    bw += d.textlength(".", font=brand)
    top = d.textbbox((0, 0), "C", font=brand)[1]
    ja_f = font(fp, 17, 900)
    d.text((x + bw + 10, 56 + top), "コアスポ", font=ja_f, fill=LIME)
    bw += 10 + d.textlength("コアスポ", font=ja_f)
    chip_f = font(fp, 24, 700)
    cx = x + bw + 18
    cw = d.textlength(site["sport_name"], font=chip_f)
    d.rounded_rectangle((cx, 66, cx + cw + 28, 106), radius=8, fill=LIME)
    d.text((cx + 14, 70), site["sport_name"], font=chip_f, fill=INK)

    label_f = font(fp, 28, 700)
    d.text((x, 196), spec["label"], font=label_f, fill=LIME)
    size = 64
    while True:
        title_f = font(fp, size, 800)
        lines = wrap(d, spec["title"], title_f, W - 2 * x, 3)
        if len(lines) <= 2 or size <= 50:
            break
        size -= 7
    y = 248
    for line in lines:
        d.text((x, y), line, font=title_f, fill=WHITE)
        y += int(size * 1.32)
    sub_f = font(fp, 30, 500)
    sub = wrap(d, spec["sub"], sub_f, W - 2 * x, 1)[0] if spec.get("sub") else ""
    d.text((x, H - 104), sub, font=sub_f, fill=MUTED)
    return img


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--font", help="日本語フォントのパス（既定は Noto Sans JP、なければヒラギノ角ゴシック）")
    args = ap.parse_args(argv)
    specs_path = L.ROOT / ".cache" / "og.json"
    if not specs_path.exists():
        raise SystemExit("先に python3 build.py を実行してください（%s がありません）" % specs_path)
    fp = Path(args.font) if args.font else next((p for p in FONTS if p.exists()), None)
    if not fp or not fp.exists():
        raise SystemExit("日本語フォントが見つかりません。--font で指定してください")
    global AP
    AP = next((p for p in ANTON if p.exists()), None)
    if not AP:
        raise SystemExit("ロゴのフォント Anton（Anton-Regular.ttf）が見つかりません。Google Fonts から入れてください: %s" % ANTON[0])
    specs = json.loads(specs_path.read_text(encoding="utf-8"))
    site = L.load_site()
    bg = background(L.ROOT / site.get("hero_image", "static/img/hero.jpg"))
    out_dir = L.ROOT / "static" / "og"
    out_dir.mkdir(parents=True, exist_ok=True)
    keep = set()
    for spec in specs:
        path = L.ROOT / spec["file"]
        keep.add(path.name)
        render(spec, bg, site, fp).save(path, "JPEG", quality=70, optimize=True, progressive=True,
                                       comment=L.og_key(spec).encode("utf-8"))   # ビルドが内容の一致を確かめる
    removed = [p for p in out_dir.glob("*.jpg") if p.name not in keep]
    for p in removed:
        p.unlink()
    print("%d 枚を書き出しました（%s）%s" % (len(specs), out_dir.relative_to(L.REPO),
                                        "、%d 枚を削除" % len(removed) if removed else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
