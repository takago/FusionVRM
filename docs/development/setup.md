# 開発環境

Python 3.12，Node.js 22（npm），[OS依存ライブラリ](../user/installation.md) を導入し，リポジトリを取得します．

```bash
git clone https://github.com/takago/FusionVRM.git
cd FusionVRM
./setup.sh
source .venv/bin/activate
python main.py --init
python main.py --paths
# VRMをデータディレクトリの characters/ に配置（任意）
python main.py
```

`setup.sh` はVoxLockの標準INT8モデルも取得します（失敗時は警告して続行）．VADを取得しない開発環境では `./setup.sh --no-vad` とします．旧版から移行する場合は，初期化・初回GUI起動前に `python main.py --migrate /path/to/old/FusionVRM` を実行します．開発版もインストール版と同じXDG設定を使用します．テスト用にはXDG環境変数を分離してください．

npmはJavaScript依存関係の管理，Viteはレンダラーのビルドを担当します．Pythonだけを編集した場合は再ビルド不要です．`renderer/`，`index.html`，`package.json` 等を変更した場合は `npm run build` を実行してください．生成物は `src/fusionvrm/resources/dist/` に配置されます．

[開発者向け目次](README.md)
