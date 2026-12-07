# CoreSports スカッシュ — 競技ごとのルール

> このファイルは **スカッシュ固有** のルール（`sports/squash/`）。全体の構成・ビルド・公開・共通ルールはルートの `CLAUDE.md`、データ形式の詳細はラクロスの `sports/lacrosse/CLAUDE.md` と同じ。コマンドはリポジトリのルートで実行する。

- 公開URL: https://coresports.jp/squash/ ／ サイトの軸: **参加する（知る・施設を探す）＋大会日程**（お手本は `sports/padel/` の施設ガイドと `sports/orienteering/` の参加型の文言）。
- 対象: 日本スカッシュ協会（JSA）。チーム・リーグ・順位のページは作らない。

## 情報源

- 大会: JSA「団体会員主催大会・その他」（https://squash.or.jp/game/other/ ）の一覧と詳細ページ（`detail/?pid=…`。開催日・会場・主催・募集要項）。ほかに全日本選手権（/game/japan/）など。年間スケジュール PDF（/img/schedule.pdf）は日付の確認の手がかりで、読めないことがある。掲載日が古い・日付があいまいな大会は載せるか迷ったら `status: "unverified"`（`status_note` 必須）。
- 競技の説明・ルール: JSA「スカッシュとは」「スカッシュをはじめよう」「スカッシュルール」。
- 施設: JSA「コートリスト」（/court/。自動取得が 403 になることがあり、ブラウザで確認）と、各施設・クラブの公式サイト。掲載するのは名称・所在地（市区町村まで）・https の公式サイトと、公式サイトに書かれた `facility`（体験・レッスン・レンタル・予約ページ）。「ない」ことは記録しない。料金・営業時間・面数は書かない。公式サイトが確認できない大会会場は URL なしで載せる。
- 注意: 民間の紹介サイトの本文は根拠にしない（JSA と施設の公式サイトだけ）。

## データのルール

- 1件 = 1つの大会。`category` は `体験会・初心者向け` / `一般大会` / `公式・国際大会`。結果は載せず、選手個人の氏名・結果は載せない。
- 施設は大会がなくても載せる（`venue_directory: true`）。大会・施設の ID は公開後に変えない・削除しない。

## 文言・画像

- 文言は `copy.json`、ガイドは `guide.html`、ルールは `rules.html`（末尾の出典と確認日を更新）。画像は `docs/image-prompts.json`（顔・文字・数字・ロゴなし）。AI画像の説明はフッターの脚注。
- 広告は未提携のため `ads.json` の `items` はすべて空。提携後に追加する。

## 定期確認と記事

- 手順は `routines/official-check.md`（`./scripts/run_official_check.sh squash`）。初心者向けの記事は `articles/*-beginner-*.md`（公開は編集者が `status: published` に）。
