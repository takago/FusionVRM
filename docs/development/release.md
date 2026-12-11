# テスト・配布

```bash
.venv/bin/python -m pip install pytest  # 初回のみ
make test
make release
fusionvrm
```

`make release` は `make install`（ビルド・Wheelのpipx導入）に続いて `make stage`（レンダラーのハッシュ検査・Git登録・差分表示）を実行します．失敗時は後続処理を実行しません．コミット・pushは自動実行しません．`make build` は既存の `build.sh` を実行し，依存ライブラリのライセンスもレンダラーに含めます．pipx版の動作確認後，終了してから登録内容を確認します．

```bash
git diff --cached --stat
git commit -m "Release v0.19.6"
git push origin main
```

未追跡ファイルも登録されるため，秘密情報や個人用素材が含まれないことを確認してください．`package-lock.json` と `src/fusionvrm/resources/dist/` は `make stage` で強制登録します．

配布前にはクリーンな環境で `pipx install git+https://github.com/takago/FusionVRM.git` を試し，Node.jsなしで起動できることを確認してください．`fusionvrm --install-desktop` で登録し，実際にメニューから起動できること，`fusionvrm --uninstall-desktop` で解除できることも確認してください．VRM描画，四隅のリサイズ，Realtime音声・テキスト，ツール呼び出し，Kiwixの画像表示と学内プロキシ，旧データ移行を実機で確認してください．

ソースアーカイブにはビルド済みレンダラーを含めていません．`./build.sh` が成功してからリリースしてください．

[開発者向け目次](README.md)
