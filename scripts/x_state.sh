#!/usr/bin/env bash
# X 自動投稿の「投稿済みID」(data/x_posted.json) を、保護された main ではなく専用ブランチ x-state に置くための補助。
#   scripts/x_state.sh prepare   state/ に x-state ブランチを取り出す（なければ空のブランチを作る）。ラベルも用意する
#   scripts/x_state.sh commit    state/ の変更を x-state ブランチにコミット・push する
#   scripts/x_state.sh error LOG 実行の失敗を、ログの末尾つきの Issue（ラベル x-error）にする
# 必要な環境変数: GH_TOKEN（GITHUB_TOKEN）、GITHUB_REPOSITORY
set -euo pipefail
cmd="${1:-}"
case "$cmd" in
  prepare)
    rm -rf state && mkdir state && cd state
    git init -q
    git remote add origin "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
    if git fetch -q --depth 1 origin x-state 2>/dev/null; then
      git checkout -q -B x-state FETCH_HEAD
    else
      git checkout -q --orphan x-state
    fi
    git config user.name "github-actions[bot]"
    git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
    mkdir -p data
    cd ..
    gh label create x-draft --color 1D76DB --description "X への投稿案" >/dev/null 2>&1 || true
    gh label create approved --color 0E8A16 --description "この投稿案を X に投稿してよい" >/dev/null 2>&1 || true
    gh label create x-error --color B60205 --description "X への投稿の失敗" >/dev/null 2>&1 || true
    ;;
  commit)
    cd state
    if [ -f data/x_posted.json ]; then git add data/x_posted.json; fi
    if git diff --cached --quiet; then echo "状態の変更はありません"; exit 0; fi
    git commit -q -m "X 投稿済みの記録を更新 ($(TZ=Asia/Tokyo date '+%Y-%m-%d %H:%M'))"
    git push -q origin HEAD:x-state
    ;;
  error)
    log="${2:-x_post.log}"
    url="${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}"
    {
      echo "X への自動投稿が失敗しました。"
      echo
      echo "- 実行: ${url}"
      echo "- 日時（日本時間）: $(TZ=Asia/Tokyo date '+%Y-%m-%d %H:%M')"
      echo
      echo "## ログの末尾"
      echo
      echo '```text'
      if [ -f "$log" ]; then tail -n 60 "$log"; else echo "（ログがありません。実行のページを確認してください）"; fi
      echo '```'
    } > error_body.md
    gh issue create --label x-error --title "[X投稿] 失敗しました（$(TZ=Asia/Tokyo date '+%m/%d %H:%M')）" --body-file error_body.md
    ;;
  *) echo "使い方: $0 prepare|commit|error [LOG]" >&2; exit 2 ;;
esac
