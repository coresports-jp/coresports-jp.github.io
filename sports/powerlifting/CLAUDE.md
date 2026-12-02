# CoreSports パワーリフティング — 競技ごとのルール

> このファイルは **パワーリフティング固有** のルール（`sports/powerlifting/`）。全体の構成・ビルド・公開・共通ルールはルートの `CLAUDE.md`、データ形式の詳細はラクロスの `sports/lacrosse/CLAUDE.md`（大会データ・記事・広告枠の項）と同じ。コマンドはリポジトリのルートで実行する。

- 公開URL: https://coresports.jp/powerlifting/ ／ サイトの軸: **観る**（全国大会の観戦ガイド）
- 対象: 日本パワーリフティング協会（JPA）が主催する全国大会。地方大会は、情報源を確認できたものから追加を検討する。パラ・パワーリフティング（日本パラ・パワーリフティング連盟）は別団体なので、載せるときは出典を分ける。

## 情報源

- 日程・要項・結果: JPA「大会情報」 https://www.jpa-powerlifting.or.jp/championships.php （`sources.json`）。要項・進行表・結果はPDFで、ファイル名に日付が入り版ごとに変わる。決まったURLではなく一覧ページの変化を見る。
- 配信: JPA の YouTube。大会ごとの配信予定は公式 X・Instagram で告知される。大会ページの `streaming` には、公式に告知された配信URLだけを入れる。
- 入場料・チケット: 大会ごとに違う。公式の案内（大会情報・要項・販売ページ）で確認できたものだけ `tickets` に入れる。

## データのルール

- 1件 = 1つの全国大会（会期が複数日なら `date` と `date_end`）。`category` は種目（`パワーリフティング` / `ベンチプレス`）、`round` は部門（例「第28回クラシック部門」。サイト上の表示名は「部門」）。
- 大会IDは `<略称><回>-<開催地>`（例 `jcbp28-osaka`）。一度公開したら変えない。
- **選手個人の情報は載せない**（氏名・所属・生年・体重・試技の重量・順位）。結果・記録・ランキングは、公式の PDF・ページへのリンクを `results_links` に入れて誘導する。日本記録の数値を載せる場合も氏名は載せない（導入するときは編集部で方針を確認する）。
- チーム・リーグのデータはない（チーム・順位のページは作らない）。団体戦（都道府県・クラブ対抗）の結果を扱うかは未定。
- 推測で埋めない。要項が未掲載の大会は `review_notes` に記録する。

## 文言・画像

- 文言は `copy.json`、ガイドは `guide.html`（3種目・3回の試技・3人の審判の判定など、競技規則の基本だけ。選手の話は書かない）。
- 画像は `docs/image-prompts.json`（顔・ロゴ・文字なし）で `python3 sport.py powerlifting gen_images` から生成。画像生成AIの画像であることはフッターの脚注で説明する（画像の上には表記を重ねない）。

## 定期確認と記事

- 公式情報チェックの手順は `routines/official-check.md`（毎週月曜。JPA の大会情報ページと要項・結果の PDF を確認して下書きPRを作る）。手元では `./scripts/run_official_check.sh powerlifting`、取得だけなら `--fetch-only`。
- 週末・月間の大会まとめは `python3 sport.py powerlifting roundup --weekend` / `--month YYYY-MM`（大会データだけから `type: roundup`・`author: ai`・`status: draft` の記事を作る。`--write` で `articles/` に書き出す）。公開は編集者が確認して `status: published` と `reviewed_at` を入れる。
