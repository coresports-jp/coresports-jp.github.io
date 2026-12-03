---
name: add-sport
description: CoreSports に新しい競技のサイトを追加する（公式情報の調査、sports/<slug>/ の作成、入口への組み込み、初心者向けの記事4本の下書き、下書きPR）。「競技を追加して」「〇〇のサイトを作って」と言われたときに使う。引数は「<slug> <競技名> [補足]」。
---

引数: $ARGUMENTS（1つ目が slug、2つ目が競技名、残りは補足）

`docs/routines/add-sport.md` を読み、その手順どおりに競技を追加する。初心者向けの記事は `docs/routines/beginner-articles.md` に従う。

- 引数がなければ、追加する競技を運営者に聞く。
- 複数の競技を同時に追加するときは、競技ごとにサブエージェントを1つずつ動かしてよい。そのときは、各サブエージェントは自分の `sports/<slug>/` と `portal/static/<slug>.jpg` だけを触り、`python3 build.py` は実行しない（`dist/` を消して他の作業を壊すため。`python3 sport.py <slug> build` と `python3 validate.py --sport <slug>` で確かめる）。入口への組み込みと全体のビルド・検証・PR は最後にまとめて行う。
- 画像の生成は Gemini の API（有料）を使う。
