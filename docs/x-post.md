# X への新着の自動投稿

CoreSports の新着（大会・記事・ガイド）を X に投稿する仕組み。ビルドが作る `/feed.json` と、投稿済みIDの一覧を突き合わせて、未投稿のものだけを投稿する。

## 構成

| ファイル | 役割 |
|---|---|
| `portal/build_portal.py` の `write_feed_json`、`engine/sitegen.py` の `feed_items` | `dist/feed.json`（`https://coresports.jp/feed.json`。公開してよい情報だけ）を作る。項目：`id`（URLパス）・`type`（event / article / guide）・`sport`・`sport_ja`・`title`・`prefecture`・`event_date`（大会のみ）・`url`・`description`・`published_at`。`status`（大会の開催状況）も付く。中止の大会と下書きの記事は載せない。`published_at` は、記事・ガイドはファイルの初回コミット日時（`git log`）、大会は `history` の「初回掲載」の日付 |
| `scripts/post_to_x.py` | 投稿の本体（標準ライブラリのみ）。`run --mode dry-run｜approval｜auto` と `approved --issue N` |
| `scripts/tests/test_post_to_x.py` | 文字数カウント・文面・投稿の選び方・承認の流れのテスト（`validate` ワークフローでも実行） |
| `scripts/x_state.sh` | 投稿済みの記録の取り出し・保存、失敗の Issue |
| `.github/workflows/x-post.yml` | 定期実行（毎日 12:15・19:30、金曜は 20:00 も。日本時間）と手動実行 |
| `.github/workflows/x-post-approved.yml` | Issue にラベル `approved` が付いたら投稿 |

## 投稿のルール

- 初回（記録がない）は、いまある全アイテムを「投稿済み」に登録するだけで投稿しない。
- **新着まとめ**：未投稿で `event_date` が今日以降の大会（日程が確認済みのもの）を1投稿に最大4件。5件以上は「ほか◯件」。載せた分も「ほか」の分も投稿済みにする。
- **個別投稿**：未投稿の記事・ガイドを古い順に1件ずつ。1日2本まで。
- **週末まとめ**：金曜 20 時以降の実行だけ。その週の土日の大会を最大4件。週ごとに1回。
- 1日の合計は最大4本（日本時間の日付）。1回の実行では最大2本（`--max-per-run`）で、残りは次の実行・翌日に回る。
- 23:00〜7:00（日本時間）は投稿しない。
- 文字数は X の重み付け（全角2・半角1・URLは一律23）で280以内。超えるときの削る順：記事・ガイドは説明文（先に60字で切る）→ハッシュタグ→タイトル。大会の一覧はハッシュタグ→都道府県→載せる件数（競技名は残す）。文面はテンプレートだけで組み立て、生成AIは使わない。「ニッチ」「マイナー」は使わない。
- URL には `?utm_source=x&utm_medium=social&utm_campaign=auto_new｜auto_article｜auto_weekend`。

## モード

リポジトリ変数 `X_POST_MODE`（Settings → Secrets and variables → Actions → Variables）。未設定は `approval`。

- `dry-run`：投稿せず、投稿予定の文面をログに出す。何も書き込まない。
- `approval`：投稿案を Issue（ラベル `x-draft`）にする。文面は Issue の ``` の中で、直してから承認してよい。ラベル `approved` を付けると、その文面で投稿して Issue を閉じる。投稿しないときは、Issue をそのまま閉じる（その案のアイテムは二度と案にならない）。夜間に承認した案は次の定期実行で投稿する。
- `auto`：そのまま投稿する。

手動で試すときは、Actions → x-post → Run workflow の `mode`。

## 設定（最初に1回）

1. X の開発者ポータルで、アプリのユーザー認証を **OAuth 2.0・Web App（機密クライアント）・Read and write** にし、Callback URI に `http://127.0.0.1:8080/callback` を登録する。2026-12-01 以降に作ったアプリは OAuth 1.0a が使えないので、OAuth 2.0 を使う（Consumer Key / Access Token は使わない）。
2. 手元で `python3 scripts/x_auth.py` を1回実行する。Client ID・Client Secret を入力（画面に出ない）→ ブラウザで許可 → 最初の更新用トークンを取り、Secrets の `X_CLIENT_ID`・`X_CLIENT_SECRET`・`X_REFRESH_TOKEN` に `gh secret set` で直接登録する。
3. 更新用トークンは**使い捨て**（実行のたびに新しい値になり、古い値は無効）。ワークフローが更新後の値を Secrets の `X_REFRESH_TOKEN` に書き戻すため、**`X_SECRETS_PAT`** を Secrets に登録する：fine-grained PAT（対象はこのリポジトリのみ、Repository permissions は **Secrets: Read and write** だけ。有効期限を設けたら、切れる前に作り直す）。リポジトリが公開なので、トークンを `x-state` ブランチなどの git には置かない。投稿の前に、この PAT で Secrets に書き込めるか（テスト用の Secret `X_PREFLIGHT`）を確かめ、書けなければ更新用トークンを使わずに止める（Resource owner・対象リポジトリ・権限の誤りで、新しいトークンを失わないため）。更新用トークンを失ったら、Developer Portal で OAuth 2.0 のアクセストークンを再発行し、出たリフレッシュトークンを `X_REFRESH_TOKEN` に登録し直す。
4. Settings → Actions → General → Workflow permissions は「Read and write」、「Allow GitHub Actions to create and approve pull requests」は不要。
5. 初回は、まず `dry-run` で手動実行して文面を確かめ、そのあと `approval` のまま（変数を作らなければ `approval`）にする。最初の定期実行（または `approval`/`auto` の手動実行）で、いまある全アイテムを投稿済みとして登録する。

## 投稿済みの記録

`data/x_posted.json`。`main` はブランチ保護で直接 push できないので、専用ブランチ **`x-state`** に置く（なければ最初の実行が作る。`main` とは無関係の履歴）。キーは投稿済みのID、`posts` は投稿の履歴（1日の本数の数え方に使う）。メールアドレスなどの個人情報は入らない。**このブランチにはブランチ保護や Ruleset をかけない**（かけると保存できずに失敗する）。

直したいとき（例：もう一度投稿させたい）は、`x-state` ブランチの `data/x_posted.json` から該当IDを消してコミットする。

## 失敗したとき

実行が失敗すると、ログの末尾つきの Issue（ラベル `x-error`）ができる。ログにキーは出ない。X が 401 を返すのは、更新用トークンが無効のとき（二重に使った・Secrets への書き戻しに失敗した・アプリで再生成した）。`python3 scripts/x_auth.py` をやり直す。X が 403 を返すのは、権限が Read のまま・同じ文面の重複・無料枠の上限などが多い。成功した投稿は失敗した回でも記録される。

## 注意

- 定期実行は `main` をビルドして feed.json を作る。`main` にマージした直後は、公開（deploy）が終わるまで URL が開けないことがある。
- 同じ文面は X が重複として拒否する。

## 件数を Notion に送る（自社事業ダッシュボード用）

`.github/workflows/sns-stats.yml` が毎日 7:00 と 19:45（日本時間）に、X 投稿の件数を Notion の「プロジェクト台帳」の CoreSports の行（`SNS確認待ち`・`SNS投稿待ち`・`SNS直近7日の公開`・`SNS集計日時`）に書き込む。本体は `scripts/sns_stats_to_notion.py`（標準ライブラリのみ。投稿はしない）。

| 項目 | 数え方 |
|---|---|
| 確認待ち | 開いている Issue（ラベル `x-draft`）のうち `approved` が付いていないもの |
| 投稿待ち | 開いている Issue（ラベル `x-draft`）のうち `approved` が付いているもの |
| 直近7日の公開 | `x-state` ブランチの `data/x_posted.json` の `posts` のうち、`tweet_id` があり、いまから7日以内のもの |

設定（1回だけ）：

1. https://www.notion.so/profile/integrations で内部インテグレーションを作り、トークンをコピーする（機能は「コンテンツを更新」だけでよい）。
2. Notion の「プロジェクト台帳」を開き、右上「…」→「接続」から、そのインテグレーションを追加する。
3. このリポジトリの Settings → Secrets and variables → Actions で、Secret `NOTION_TOKEN`（手順1のトークン）と、Variable `NOTION_PAGE_ID`（台帳の CoreSports の行のページID）を登録する。
4. Actions の「sns-stats」を「Run workflow」で一度動かし、台帳に数字が入ることを確かめる。

どちらかが未設定のあいだは、件数をログに出すだけで終わる（失敗にはしない）。
