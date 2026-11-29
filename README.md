# CoreSports（coresports.jp）

全競技の入口ページと、全サイト共通のページ（運営者情報・編集方針・広告掲載ポリシー・プライバシーポリシー・免責事項・お問い合わせ）。各競技のサイトは同じ組織の別リポジトリ（例 `lacrosse` → https://coresports.jp/lacrosse/）で、フッターからここへリンクする。

## 編集のしかた

```bash
python3 build.py           # src/ から index.html と <ページ>/index.html を生成（生成物もコミットする）
python3 scripts/check.py   # 未置換の {{ }}・内部リンク・アンカーの確認（PR の validate でも実行）
```

main はブランチ保護あり（PR 必須・validate の合格が必須）。作業ブランチで直して PR を作り、validate が通ったらマージする。マージすると GitHub Pages に公開される。

| ファイル | 内容 |
|---|---|
| `src/site.json` | 運営者名・所在地・制定日・お問い合わせフォームの埋め込みURL・計測タグのID・競技一覧 |
| `src/pages/*.html` | 各ページの本文。`{{operator}}` などは site.json の値に置き換わる |
| `src/layout.html` | 共通のヘッダー・フッター |
| `static/style.css` | スタイル |

## 計測タグ（Google アナリティクス・Google 広告・Meta ピクセル）

`src/site.json` の `tracking` に ID を入れて `python3 build.py`。空のタグは出力しない。各競技のサイトにも同じ ID を `site.json` の `tracking` に入れる（同じ ID を使うと全サイトをまとめて計測できる）。新しい外部サービスを入れるときは、先に `src/pages/privacy.html` の「外部送信について」に追記する。

## 新しい競技を足すとき

1. 組織 `coresports-jp` に競技のリポジトリを作る（`coresports.jp/<リポジトリ名>/` で公開される）
2. `src/pages/index.html` の競技一覧と、`src/layout.html` のメニューにリンクを足す
