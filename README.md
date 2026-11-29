# CoreSports（coresports.jp）

マイナースポーツの観戦メディア。入口・全サイト共通のページと、競技ごとのサイト（`coresports.jp/<競技>/`）をこのリポジトリで生成・公開する。

```bash
python3 build.py --serve    # http://localhost:8000/
python3 build.py && python3 validate.py
```

構成とルールは `CLAUDE.md`、競技ごとのルールは `sports/<競技>/CLAUDE.md`。
