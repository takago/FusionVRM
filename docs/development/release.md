# テスト・配布

```bash
source .venv/bin/activate
python -m pip install pytest
PYTHONPATH=src python -m pytest -q tests
node --test tests/*.mjs
./build.sh
```

`build.sh` はnpm依存関係を導入し，レンダラーを生成してwheelを作成します．npm初回実行で作られた `package-lock.json` と `src/fusionvrm/resources/dist/` をGitに登録してください．依存ライブラリのライセンス文書もレンダラーに含めます．生成物のハッシュとソースのハッシュをビルド時に照合します．

```bash
git add package-lock.json src/fusionvrm/resources/dist/
# 他の変更とともにコミット・pushする
```

配布前にはクリーンな環境で `pipx install git+https://github.com/takago/FusionVRM.git` を試し，Node.jsなしで起動できることを確認してください．`fusionvrm --install-desktop` で登録し，実際にメニューから起動できること，`fusionvrm --uninstall-desktop` で解除できることも確認してください．VRM描画，四隅のリサイズ，Realtime音声・テキスト，ツール呼び出し，Kiwixの画像表示と学内プロキシ，旧データ移行を実機で確認してください．

ソースアーカイブにはビルド済みレンダラーを含めていません．`./build.sh` が成功してからリリースしてください．

[開発者向け目次](README.md)
