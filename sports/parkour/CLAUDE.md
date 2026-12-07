# CoreSports パルクール — 競技ごとのルール

> このファイルは **パルクール固有** のルール（`sports/parkour/`）。全体の構成・ビルド・公開・共通ルールはルートの `CLAUDE.md`、データ形式の詳細は `sports/lacrosse/CLAUDE.md` と同じ。コマンドはリポジトリのルートで実行する。

- 公開URL: https://coresports.jp/parkour/ ／ サイトの軸: **参加する（教室・練習場所・安全）＋競技のしくみ**
- 対象: 日本体操協会（JGA）パルクール委員会の国内大会、FIG のパルクール国際大会、日本パルクール協会（JPA）の安全・普及の案内。

## 情報源

- 国内大会・ルール・ニュース: 日本体操協会 パルクール委員会（https://www.japanparkourcommission.jp/ の `event`・`news`・`rules`）。
- 安全・倫理・用語・普及（パルクールの日など）: 日本パルクール協会（https://parkour.jp/ の `safety-ethics`・`about-parkour`・お知らせ）。
- 国際: FIG（World Gymnastics）のパルクール（世界ランキング https://www.gymnastics.sport/site/rankings/ranking_pk.php ほか）。
- 教室・施設: 各施設の公式サイトだけを根拠にする（JPA のお知らせにジムの名前が出ても、公式サイトを確認できるまで載せない）。

## 掲載の基準（最重要）

- **公共の場所（公園・駅・商業施設など）や他人の敷地での無断の練習を勧めない。** guide・記事・各ページで、施設の規則・管理者の許可・指導者の下での段階的な練習・ウォームアップ・自分の力量を超える技をしないことを、公式の案内にある範囲で明記する。
- 技の紹介は用語の解説に留める。危険な技や動画映えを煽らない。
- 選手の個人名・個人の結果・コメントは載せない（結果は公式の結果ページを `results_links` に）。
- 大会は公式ページで日程を確かめられたものだけ。確かめられないときは載せないか `status: "unverified"`（`status_note` 必須）。料金・住所の細部・営業時間は推測しない。
- 施設（`venues`）は名称・都道府県・市区町村・https の公式サイトと、公式サイトに書かれている `facility` だけ。大会がなくても載せる。**2026-12-07 の追加時点では、公式サイトを確認できた施設がなく `venues` は空**（JPA のお知らせに名前のある各地のジムは、公式サイトの確認待ち）。
- チーム・順位のページは作らない。広告は未提携のため `ads.json` の items は空。

## 定期確認と記事

- `routines/official-check.md`。初心者向けの記事は `status: draft` で下書き済み。公開は運営者が確認して `status: published` にする。
- 画像は `docs/image-prompts.json`（顔・ロゴ・文字なし）。いまの `static/img/` は仮の画像。

## 教室・施設・定期教室（2026-12-08 追加）

- 施設は `events.json` の `venues[].facility.kinds` で区分する：`dedicated`（専用・常設設備）／`school`（定期教室）／`municipal_class`（公共体育施設で開かれる教室。専用施設と表示しない）／`temporary_event`（体験会などの一時開催）。公式で確認できた区分だけ付ける。
- 定期教室・体験会は大会と混ぜず `classes.json`（`event_type: recurring_class`、`schedule_summary`・`date_from`・`date_to`・`official_url`・`schedule_verified_at`）に入れる。`date_to` は公式ページに載っている日程の最終日。過ぎると自動で「掲載日程の終了」になり、開催を延長して見せない。個々の開催日・料金は載せない。
- 大会は公式（日本体操協会 https://jpn-gym.or.jp/event/ ）で確認できたものだけ。今後の日程が未発表のときは推測で登録せず、トップに「今後の公式日程は未発表」と出る。
