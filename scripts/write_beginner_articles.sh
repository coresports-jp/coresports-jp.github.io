#!/usr/bin/env bash
# 競技を指定して、初心者向けの記事4本（docs/routines/beginner-articles.md）を Claude Code で下書きし、下書きPRを作る。
#   ./scripts/write_beginner_articles.sh pickleball
# 記事は status: draft。公開は運営者が内容を確認して status: published にする。
set -euo pipefail
cd "$(dirname "$0")/.."   # リポジトリのルート

slug="${1:-}"
[[ -n "$slug" && -f "sports/$slug/site.json" ]] || { echo "使い方: $0 <競技>（sports/$slug/site.json がありません）"; exit 1; }
command -v claude >/dev/null || { echo "claude コマンドが見つかりません"; exit 1; }

routine="$(cat docs/routines/beginner-articles.md)"
prompt="次の手順書に従って、<slug> = ${slug} の初心者向けの記事を4本下書きしてください。今日の日付は $(TZ=Asia/Tokyo date +%F)（日本時間）。
書き終えて検証が通ったら、git switch -c bot/beginner-${slug} → コミット → git push -u origin HEAD → gh pr create --draft で下書きPRを作り、PR の本文に手順書の「報告」を書いてください。

${routine}"

# main への push・マージを防ぐため、許可するコマンドを限定する
claude -p "$prompt" \
  --allowedTools "Read,Edit,Write,Glob,Grep,WebFetch,WebSearch,Bash(python3 *),Bash(ls *),Bash(git status*),Bash(git diff*),Bash(git fetch*),Bash(git switch -c bot/*),Bash(git add *),Bash(git commit *),Bash(git push -u origin bot/*),Bash(git push -u origin HEAD),Bash(git show *),Bash(git log*),Bash(gh pr create --draft *),Bash(TZ=Asia/Tokyo date*),Bash(date*)" \
  --disallowedTools "Bash(git push origin main*),Bash(git push --force*),Bash(gh pr merge*),Bash(gh pr review*),Bash(gh pr ready*)"
