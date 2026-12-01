# CoreSports パデル — 競技ごとのルール

> このファイルは **パデル固有** のルール（`sports/padel/`）。全体の構成・ビルド・公開・共通ルールはルートの `CLAUDE.md`、データ形式の詳細はラクロスの `sports/lacrosse/CLAUDE.md` と同じ。コマンドはリポジトリのルートで実行する。

- 公開URL: https://coresports.jp/padel/ ／ サイトの軸: **観る＋施設・体験**（大会カレンダーとコート・施設ガイド）
- 対象: 日本パデル協会（JPA）のジャパンパデルツアー（JPT）と全日本選手権。

## 情報源

- 大会: Padel Players System（PPS、https://players.japanpadel.com/#/ ）の大会一覧と大会ページ（`#/tournament/<ID>`）。JavaScript で表示されるので、確認はブラウザで行う。大会ページに日時・開催施設・種別・グレード・「観客の観戦」の有無がある。
- 大会カレンダー: 公開 ICS（`sources.json` の `jpa-padel-calendar-ics`）。場所の記入がないことが多く、中止は件名に【中止】が付く。**ICS だけで掲載しない**（PPS の大会ページで施設・日時を確認してから）。
- 施設: JPA「コート一覧」（`sources.json` の `jpa-padel-courts`）。掲載するのは名称・所在地（市区町村まで）・施設の公式サイトだけ。施設の紹介文は転載しない。面数・屋内外・料金・予約は書かず、施設の公式サイトへ誘導する。
- ニュース: JPA ニュース、PPS のニュース（ドロー・OOP・エントリーリスト・大会の中止）。

## データのルール

- 1件 = 1つの大会（全日本選手権は予選と本戦を別の件にする）。`category` はグレード（`全日本選手権` / `オープン` / `チャレンジ` / `フューチャー`）、`round` は種別（男子ダブルス・女子ダブルスなど。サイト上の表示名は「種別」）。開始時刻は大会ページの開催日時を `games[].start` に。
- 週末の大会は **中止・変更が多い**。PPS のニュースに「大会中止」が出たら `status: "cancelled"`（削除しない）。
- **選手個人の情報は載せない**（エントリーリスト・ドロー・結果・ランキングの氏名）。結果は公式の大会ページを `results_links` に入れて誘導する。
- 施設（`venues`）は大会がなくても載せる（施設ガイド。`copy.json` の `venue_directory: true` で「どの大会にも使われていない」警告を出さない）。施設の公式サイトは https のものだけ（Y'sスポーツガーデンは http のみのため、2026-11-30 時点でリンクなし）。大会がない施設のページには `copy.json` の `venue_no_events` を表示する。
- 確認できない大会（例: ICS にあるが PPS の大会一覧にない 2026/12/28「男子佐倉アドバンス」）は載せない。

## 文言・画像

- 文言は `copy.json`（メニューの表示名「コート・施設」「はじめてのパデル」、タブは「施設」「ガイド」）、ガイドは `guide.html`（観戦の確認方法・コートの探し方・ルールの基本）。
- 画像は `docs/image-prompts.json`（顔・ロゴ・文字なし）。「AI生成イメージ」を表示する。

## 定期確認と記事

- 公式情報チェックの手順は `routines/official-check.md`（毎週月曜・木曜。ICS で変化を見つけ、PPS の大会ページ（ブラウザ）で確認して下書きPRを作る）。手元では `./scripts/run_official_check.sh padel`、取得だけなら `--fetch-only`。
- 週末・月間の大会まとめは `python3 sport.py padel roundup --weekend` / `--month YYYY-MM`（大会データだけから `type: roundup`・`author: ai`・`status: draft` の記事を作る。`--write` で `articles/` に書き出す）。公開は編集者が確認して `status: published` と `reviewed_at` を入れる。
