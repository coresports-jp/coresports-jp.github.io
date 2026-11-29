#!/usr/bin/env python3
"""coresports.jp 全体の検証（ビルド後に実行）。入口・共通ページのリンク確認と、各競技のデータ・記事・ページの検証。

  python3 build.py && python3 validate.py
  python3 validate.py --sport lacrosse --data-only
  python3 validate.py --sport lacrosse --base-ref origin/main   # 既存IDの削除チェック（PR用）
"""
import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from build import sports  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sport", action="append")
    p.add_argument("--data-only", action="store_true", help="データと記事だけ（生成ページを見ない）")
    p.add_argument("--base-ref", help="比較元の git ref（例 origin/main）。既存IDの削除を検出する")
    args = p.parse_args(argv)
    failed = []
    if not args.data_only and not args.sport:
        if subprocess.run([sys.executable, str(ROOT / "scripts" / "check.py")]).returncode:
            failed.append("入口・共通ページ")
    for sd in sports(args.sport):
        print("== %s" % sd.name, flush=True)
        env = dict(os.environ, CORESPORTS_SPORT_DIR=str(sd))
        cmd = [sys.executable, str(ROOT / "engine" / "scripts" / "validate.py")]
        if args.data_only:
            cmd.append("--data-only")
        tmp = None
        if args.base_ref:
            rel = (sd / "events.json").relative_to(ROOT).as_posix()
            out = subprocess.run(["git", "show", "%s:%s" % (args.base_ref, rel)], cwd=ROOT, capture_output=True)
            if out.returncode == 0:
                tmp = tempfile.NamedTemporaryFile("wb", suffix=".json", delete=False)
                tmp.write(out.stdout)
                tmp.close()
                cmd += ["--base-file", tmp.name]
            else:
                print("（%s は比較元にないため、削除チェックはしません）" % rel)
        if subprocess.run(cmd, env=env).returncode:
            failed.append(sd.name)
        if tmp:
            os.unlink(tmp.name)
    if failed:
        print("検証エラー: %s" % "、".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
