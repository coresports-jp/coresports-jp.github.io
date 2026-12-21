# Search Console のクリック数を台帳に書き込む

`.github/workflows/gsc-stats.yml` が毎週月曜 8:17（日本時間）に、Search Console の「検索からのクリック数」を取得し、Notion のプロジェクト台帳の CoreSports の行の「副KPI今週の値」「副KPI前週の値」「副KPI更新日」に書き込む。オクノテの自社事業ダッシュボードの「事業別KPI」に「（副）」として出る。

- 今週＝データが確定している最後の日（3日前）までの7日間、前週＝その前の7日間。
- 読むだけ。サイトや Search Console の設定は変えない。
- `GSC_SA_KEY` が未設定なら何もせず終わる（失敗にはしない）。

## 設定（一度だけ）

1. Google Cloud コンソールでプロジェクトを選び（なければ作る）、「API とサービス」→「ライブラリ」で **Google Search Console API** を有効にする。
2. 「IAM と管理」→「サービス アカウント」→ 作成（名前は例：`coresports-gsc-reader`。ロールは付けなくてよい）。
3. 作ったサービスアカウントの「鍵」→「鍵を追加」→「JSON」。ダウンロードされた JSON ファイルは他に共有しない。
4. Search Console の coresports.jp のプロパティ →「設定」→「ユーザーと権限」→「ユーザーを追加」で、サービスアカウントのメールアドレス（`…@….iam.gserviceaccount.com`）を **制限付き** で追加する。
5. GitHub のこのリポジトリ →「Settings」→「Secrets and variables」→「Actions」
   - **Secrets** タブ：`GSC_SA_KEY` に JSON ファイルの中身をまるごと貼る。
   - **Variables** タブ：プロパティが URL プレフィックス型（`https://coresports.jp/`）なら `GSC_SITE` にその URL を入れる。ドメイン型なら不要（既定 `sc-domain:coresports.jp`）。
   - `NOTION_TOKEN`・`NOTION_PAGE_ID` は sns-stats と同じものを使う（設定済み）。
6. 「Actions」→「gsc-stats」→「Run workflow」で一度動かし、ログに「Notion の台帳（副KPI）に書き込みました」と出れば完了。

## 止め方

「Actions」→「gsc-stats」→「Disable workflow」。
