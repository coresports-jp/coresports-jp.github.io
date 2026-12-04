# PR ごとのテストサイト（マージ前の確認）

PR を出すと、その内容で全体をビルドしたテストサイトが Cloudflare Pages にでき、URL が PR にコメントされる（`.github/workflows/preview.yml`）。マージ前に、スマートフォンや別の Mac からも見た目を確かめられる。

- URL：`https://pr-<PR番号>.coresports-preview.pages.dev/`（PR に push するたびに更新）。コミットごとの固定の URL もコメントに載る。
- 中身：PR のブランチの内容で `python3 build.py --drafts`。**下書きの記事も表示する**ので、公開前の記事の確認にも使える。
- 全ページに「テスト用のページです」の帯と `noindex` を付け、`robots.txt` で全ページを拒否する（`scripts/mark_preview.py`）。検索エンジンには登録されない。
- URL を知っていればだれでも開ける。見せたくないときは、下の「見られる人を限る」を設定する。
- 広告の枠は本番と同じ広告のコードを読み込む（テストサイトを開くと ASP に表示の計測が送られる）。テストサイトの広告はクリックしない。
- 本番（coresports.jp）には影響しない。本番の公開は、これまでどおり main へのマージ（`deploy.yml`）。

## 最初の設定（運営者が1回だけ）

1. **Cloudflare のアカウント**（無料）を作る：https://dash.cloudflare.com/sign-up
2. **Pages のプロジェクトを作る**：ダッシュボードの「Workers & Pages」→「作成」→「Pages」→「アセットをアップロード（Direct Upload）」。プロジェクト名は **`coresports-preview`**（1文字も違わないように）。最初のアップロードは、`index.html` を1つ入れただけのフォルダでよい。
3. **API トークンを作る**：右上のアカウント →「プロフィール」→「API トークン」→「トークンを作成」→「カスタムトークン」。権限は **アカウント ／ Cloudflare Pages ／ 編集** だけ。アカウントのリソースは自分のアカウントだけ。作ったトークンは画面に1回だけ表示されるので、そのまま次の手順で使う（メモに残さない）。
4. **アカウント ID** を確かめる：「Workers & Pages」の概要ページの右側（または URL の `dash.cloudflare.com/<アカウントID>/…`）。
5. **GitHub に登録する**：リポジトリのルートで次を実行し、聞かれたら値を貼る（画面に表示されない）。

```bash
gh secret set CLOUDFLARE_API_TOKEN
```

```bash
gh secret set CLOUDFLARE_ACCOUNT_ID
```

（GitHub の画面なら Settings → Secrets and variables → Actions → New repository secret。）

6. 開いている PR があれば、Actions の「preview」を「Re-run」するか、PR に push するとテストサイトができる。

Secrets が未設定のあいだ、`preview` のジョブは何もせずに成功する（マージの条件にはしていない）。

## 見られる人を限る（任意）

Cloudflare Zero Trust の Access（50人まで無料）で、`*.coresports-preview.pages.dev` をメールアドレスのワンタイムコードでログインした人だけに限れる。「Workers & Pages」→ `coresports-preview` →「設定」→「アクセス ポリシー」から有効にする。

## 片付け

テストサイトは PR を閉じても残る（URL を知らなければ見つからない）。不要になったら Cloudflare のダッシュボードの `coresports-preview` →「デプロイ」から削除できる。
