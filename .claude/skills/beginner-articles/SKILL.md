---
name: beginner-articles
description: CoreSports の競技の初心者向けの記事を4本、公式情報を確認して下書きする（status: draft）。「初心者向けの記事を書いて」と言われたときや、競技を追加したあとに使う。引数は競技の slug（複数可）。
---

引数: $ARGUMENTS（競技の slug。複数あれば、それぞれ）

`docs/routines/beginner-articles.md` を読み、その手順どおりに競技ごとに4本を下書きする。

- 複数の競技を同時に書くときは、競技ごとにサブエージェントを1つずつ動かしてよい。そのときは、各サブエージェントは自分の `sports/<slug>/articles/` だけを触り、`python3 build.py` は実行しない（`python3 sport.py <slug> build --drafts` と `python3 validate.py --sport <slug>` で確かめる）。全体のビルド・検証とコミットは最後にまとめて行う。
- 記事は公開しない（`status: draft`）。公開は運営者が内容を確認して行う。
