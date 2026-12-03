#!/usr/bin/env bash
# 競技の追加（docs/routines/add-sport.md）を Claude Code で実行する。初心者向けの記事4本の下書きと、下書きPRまで。
#   ./scripts/add_sport.sh pickleball ピックルボール
#   ./scripts/add_sport.sh sepaktakraw セパタクロー "観る＋体験。お手本は padel"   # 3つ目は補足（任意）
# 画像の生成に Gemini の API（有料）を使う。PR は下書きで、マージは運営者が行う。
set -euo pipefail
cd "$(dirname "$0")/.."   # リポジトリのルート

slug="${1:-}"; name="${2:-}"; note="${3:-}"
[[ "$slug" =~ ^[a-z][a-z0-9-]*$ && -n "$name" ]] || { echo "使い方: $0 <slug（英小文字）> <競技名> [補足]"; exit 1; }
[[ ! -e "sports/$slug" ]] || { echo "sports/$slug はすでにあります"; exit 1; }
command -v claude >/dev/null || { echo "claude コマンドが見つかりません"; exit 1; }

routine="$(cat docs/routines/add-sport.md)"
prompt="次の手順書に従って、競技を追加してください。今日の日付は $(TZ=Asia/Tokyo date +%F)（日本時間）。
- <slug> = ${slug}
- <競技名> = ${name}
${note:+- 補足: ${note}
}
初心者向けの記事の手順書は docs/routines/beginner-articles.md です。

${routine}"

# main への push・マージを防ぐため、許可するコマンドを限定する
claude -p "$prompt" \
  --allowedTools "Read,Edit,Write,Glob,Grep,WebFetch,WebSearch,Bash(python3 *),Bash(cp *),Bash(mkdir *),Bash(ls *),Bash(git status*),Bash(git diff*),Bash(git fetch*),Bash(git switch -c bot/*),Bash(git add *),Bash(git commit *),Bash(git push -u origin bot/*),Bash(git push -u origin HEAD),Bash(git show *),Bash(git log*),Bash(gh pr create --draft *),Bash(TZ=Asia/Tokyo date*),Bash(date*)" \
  --disallowedTools "Bash(git push origin main*),Bash(git push --force*),Bash(gh pr merge*),Bash(gh pr review*),Bash(gh pr ready*)"
