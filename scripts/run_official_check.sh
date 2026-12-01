#!/usr/bin/env bash
# 競技を指定して、公式情報チェック（sports/<競技>/routines/official-check.md）を手元で実行する。
#   ./scripts/run_official_check.sh padel               # Claude Code に手順書を実行させる（下書きPRまで）
#   ./scripts/run_official_check.sh padel --fetch-only  # 公式ページの取得とレポートだけ（Claude なし）
set -euo pipefail
cd "$(dirname "$0")/.."   # リポジトリのルート

sport="${1:-}"
routine="sports/${sport}/routines/official-check.md"
[[ -n "$sport" && -f "$routine" ]] || { echo "使い方: $0 <競技> [--fetch-only]（手順書がありません: $routine）"; exit 1; }

if [[ "${2:-}" == "--fetch-only" ]]; then
  python3 sport.py "$sport" fetch_sources --report-file .cache/fetch-report.md
  echo "本文テキスト: sports/${sport}/.cache/sources/ ／ レポート: sports/${sport}/.cache/fetch-report.md"
  exit 0
fi

command -v claude >/dev/null || { echo "claude コマンドが見つかりません"; exit 1; }
# main への push・マージを防ぐため、許可するコマンドを限定する
claude -p "$(cat "$routine")" \
  --allowedTools "Read,Edit,Write,Glob,Grep,WebFetch,Bash(python3 *),Bash(git status*),Bash(git diff*),Bash(git fetch*),Bash(git switch -c bot/*),Bash(git add *),Bash(git commit *),Bash(git push -u origin bot/*),Bash(git push -u origin HEAD),Bash(git show *),Bash(gh pr create --draft *),Bash(TZ=Asia/Tokyo date*),Bash(date*)" \
  --disallowedTools "Bash(git push origin main*),Bash(git push --force*),Bash(gh pr merge*),Bash(gh pr review*),Bash(gh pr ready*)"
