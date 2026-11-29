#!/usr/bin/env bash
# 公式情報チェックを手元で実行する（定期実行と同じ手順）。
#   ./sports/lacrosse/run_official_check.sh          # Claude Code に sports/lacrosse/routines/official-check.md を実行させる
#   ./sports/lacrosse/run_official_check.sh --fetch-only   # 公式ページの取得とレポートだけ（Claudeなし）
set -euo pipefail
cd "$(dirname "$0")/../.."   # リポジトリのルート

if [[ "${1:-}" == "--fetch-only" ]]; then
  python3 sport.py lacrosse fetch_sources --report-file .cache/fetch-report.md
  echo "本文テキスト: sports/lacrosse/.cache/sources/ ／ レポート: sports/lacrosse/.cache/fetch-report.md"
  exit 0
fi

command -v claude >/dev/null || { echo "claude コマンドが見つかりません"; exit 1; }
# main への push・マージを防ぐため、許可するコマンドを限定する
claude -p "$(cat sports/lacrosse/routines/official-check.md)" \
  --allowedTools "Read,Edit,Write,Glob,Grep,WebFetch,Bash(python3 *),Bash(git status*),Bash(git diff*),Bash(git fetch*),Bash(git switch -c bot/*),Bash(git add *),Bash(git commit *),Bash(git push -u origin bot/*),Bash(git push -u origin HEAD),Bash(git show *),Bash(gh pr create --draft *),Bash(TZ=Asia/Tokyo date*),Bash(date*)" \
  --disallowedTools "Bash(git push origin main*),Bash(git push --force*),Bash(gh pr merge*),Bash(gh pr review*),Bash(gh pr ready*)"
