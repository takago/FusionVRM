# 開発環境

Python 3.12，Node.js 22（npm），GNU Make，[OS依存ライブラリ](../user/installation.md) を導入し，リポジトリを取得します．

```bash
git clone https://github.com/takago/FusionVRM.git
cd FusionVRM
make
make run RUN_ARGS=--init
make run RUN_ARGS=--paths
# VRMをデータディレクトリの characters/ に配置（任意）
make run
```

`setup.sh` はVoxLockの標準INT8モデルを取得し（失敗時は警告して続行），NVIDIA GPU対応環境なら専用venvにCUDA推論環境を構築します．`--cpu` でGPU環境を使わず，`--cuda` でCUDA構築を必須にできます．VADを取得しない開発環境では `./setup.sh --no-vad` とします．旧版から移行する場合は，初期化・初回GUI起動前に `make run RUN_ARGS="--migrate /path/to/old/FusionVRM"` を実行します．開発版もインストール版と同じXDG設定を使用します．テスト用にはXDG環境変数を分離してください．

Fcitx5を選択している環境では `make` がIMEを自動検査・調整します．再実行は `make run RUN_ARGS=--setup-ime`，診断は `make run RUN_ARGS=--doctor` です．`FUSIONVRM_SKIP_IME=1 make` で自動調整を無効にできます．`make install` はpipx環境の調整とメニュー登録も行い，`make uninstall` は登録解除後にpipx環境を削除します．詳細は [IMEトラブルシューティング](../user/troubleshooting.md#fcitx5で日本語入力できない) を参照してください．

npmはJavaScript依存関係の管理，Viteはレンダラーのビルドを担当します．Pythonだけを編集した場合は再ビルド不要です．`renderer/`，`index.html`，`package.json` 等を変更した場合は `make build` を実行してください．生成物は `src/fusionvrm/resources/dist/` に配置されます．

[開発者向け目次](README.md)
