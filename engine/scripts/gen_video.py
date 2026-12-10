#!/usr/bin/env python3
"""トップのファーストビューの動画を、Gemini API（Gemini Omni Flash）で今のトップ画像から作る。標準ライブラリのみ。

動画の生成は有料（無料枠なし。720p でおよそ 1秒 $0.07、8秒で約 $0.56。2026-12-10 確認。最新は Google の料金表）。
APIキーは gen_images.py と同じ場所（~/.config/niche-sports/.env）。キーは表示も保存もしない。

  python3 sport.py lacrosse gen_video                # .cache/generated/hero.mp4 に試作（サイトは変わらない）
  python3 sport.py lacrosse gen_video --apply        # 試作を static/video/hero.mp4 に反映し、site.json に hero_video を入れる

プロンプトは docs/image-prompts.json の videos.hero（なければ画像の hero のプロンプトに動きの指示を足す）。
画像と同じく、文字・ロゴ・見分けられる顔は入れない。音は使わない（サイトでは常に消音で再生する）。
ffmpeg があれば、反映のときに音を消し、再生して逆再生で戻るループにして、サイズを小さくする（H.264・720p・音なし）。
"""
import argparse
import base64
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_images as G  # noqa: E402

L = G.L
ROOT = L.ROOT
MODEL = "gemini-omni-1.2-flash"
OUT = G.STAGE / "hero.mp4"
DEST = ROOT / "static" / "video" / "hero.mp4"
MOTION = ("Animate this exact image into a calm, seamless looping background video. Keep the same framing, colors and lighting. "
          "Subtle, slow motion only: gentle camera push-in, light flicker, slight movement of the ball and equipment. "
          "Keep the left side of the frame calm and uncluttered. No cuts, no zoom jumps, no new objects. "
          "No dialogue, no music, no sound effects.")


def find_video(obj):
    if isinstance(obj, dict):
        if obj.get("type") == "video" and isinstance(obj.get("data"), str):
            return obj["data"]
        for v in obj.values():
            r = find_video(v)
            if r:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_video(v)
            if r:
                return r
    return None


def generate(prompt, image, seconds, key):
    body = {"model": MODEL,
            "input": [{"type": "image", "data": base64.b64encode(image.read_bytes()).decode(), "mime_type": "image/jpeg"},
                      {"type": "text", "text": prompt}],
            "response_format": {"type": "video", "duration": "%ds" % seconds, "resolution": "720p", "aspect_ratio": "16:9"}}
    res = G.post("%s/interactions" % G.API, body, key)
    data = find_video(res)
    if not data:   # 長い処理のときは id で問い合わせる
        iid = res.get("id") or res.get("name")
        for _ in range(60):
            time.sleep(5)
            import urllib.request
            req = urllib.request.Request("%s/interactions/%s" % (G.API, iid), headers={"x-goog-api-key": key})
            with urllib.request.urlopen(req, timeout=120) as r:
                res = json.load(r)
            data = find_video(res)
            if data or res.get("status") in ("failed", "cancelled"):
                break
    if not data:
        raise SystemExit("動画を受け取れませんでした: %s" % json.dumps(res, ensure_ascii=False)[:600])
    return base64.b64decode(data)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="試作を static/video/hero.mp4 に反映し、site.json に hero_video を入れる")
    ap.add_argument("--seconds", type=int, default=8)
    args = ap.parse_args(argv)
    cfg = L.load_json(G.PROMPTS)
    if args.apply:
        if not OUT.exists():
            raise SystemExit("試作がありません。先に --apply なしで作ってください")
        DEST.parent.mkdir(parents=True, exist_ok=True)
        if shutil.which("ffmpeg"):
            # 再生して逆再生で戻す（ピンポン）。カメラが寄る動きでも、ループのつなぎ目で画面が飛ばない
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(OUT), "-an",
                            "-filter_complex", "[0:v]scale=-2:720,split[a][b];[b]reverse,trim=start_frame=1[r];[a][r]concat=n=2:v=1:a=0[v]",
                            "-map", "[v]", "-c:v", "libx264", "-preset", "slow", "-crf", "30", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(DEST)], check=True)
        else:
            print("ffmpeg がないので、そのままコピーします（音の入ったまま・大きいまま）")
            shutil.copy(OUT, DEST)
        p = ROOT / "site.json"
        site = json.loads(p.read_text(encoding="utf-8"))
        site["hero_video"] = "static/video/hero.mp4"
        p.write_text(json.dumps(site, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("反映: %s（%.1f MB）。site.json に hero_video を入れました" % (DEST.relative_to(L.REPO), DEST.stat().st_size / 1e6))
        return 0
    v = cfg.get("videos", {}).get("hero", {})
    prompt = "%s\n\n%s\n\nStyle: %s\nRules: %s" % (MOTION, v.get("prompt", cfg["images"]["hero"]["prompt"]), cfg["style"], cfg["guardrails"])
    img = ROOT / cfg["images"]["hero"]["file"]
    print("生成中: %s から %d秒の動画（%s, 720p）。有料です" % (img.relative_to(L.REPO), args.seconds, MODEL), flush=True)
    data = generate(prompt, img, args.seconds, G.api_key())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(data)
    print("試作: %s（%.1f MB）。確認してから --apply で反映します" % (OUT.relative_to(L.REPO), len(data) / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main())
