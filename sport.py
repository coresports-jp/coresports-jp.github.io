#!/usr/bin/env python3
"""競技を指定して共通エンジンのスクリプトを実行する。

  python3 sport.py lacrosse factsheet --suggest
  python3 sport.py lacrosse factsheet --event jnclc2026-sf-tokyo
  python3 sport.py lacrosse validate --data-only
  python3 sport.py lacrosse diff_events --base origin/main
  python3 sport.py lacrosse fetch_sources --report-file .cache/fetch-report.md
  python3 sport.py lacrosse gen_images --list
  python3 sport.py lacrosse build --drafts      # この競技だけ dist/<競技>/ に生成

使えるスクリプト: engine/scripts/ の validate / factsheet / diff_events / fetch_sources / gen_images / gen_video / make_visuals / import_submissions / roundup / make_og と build。
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main(argv):
    if len(argv) < 2 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    sport, script, rest = argv[0], argv[1], argv[2:]
    sd = ROOT / "sports" / sport
    if not (sd / "site.json").exists():
        raise SystemExit("競技フォルダがありません: sports/%s" % sport)
    target = ROOT / "engine" / ("sitegen.py" if script == "build" else "scripts/%s.py" % script)
    if not target.exists():
        raise SystemExit("スクリプトがありません: %s" % target.relative_to(ROOT))
    env = dict(os.environ, CORESPORTS_SPORT_DIR=str(sd))
    return subprocess.run([sys.executable, str(target)] + rest, env=env, cwd=str(sd)).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
