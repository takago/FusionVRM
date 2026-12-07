# 設定の保存とアップデート

- `config.json`（アプリケーションが管理するため，通常は直接編集不要）：モデル・表示位置・音声設定・動作モード・リアルタイムチャット設定（APIキー含む）．
- `config.toml`（ユーザが直接編集する設定）：STT・LLM・Text-to-VRMA・MCP等の接続設定．
- 旧版の `text_motion.json` の生成モード設定は無視します．接続設定は `config.toml` を使用します．

APIキーはローカルファイルに平文で保存します．設定ファイルは外部に公開せず，Gitに登録しないでください．`config.json` は保存時に権限0600で作成します．環境変数 `VRM_REALTIME_API_KEY` は保存済みキーが空の場合に使用できます．

VRM-Bodyから更新する際は，本体を終了し，既存の `config.json`，`config.toml`，`text_motion.json`，`characters/`，`motions/` をバックアップしてください．新しいZIPを別の場所に展開し，その中身を既存のVRM-Bodyディレクトリへ上書きできます．名称変更のために既存ディレクトリを改名する必要はありません（仮想環境のパスを維持できます）．

```bash
cd ~/Desktop/VRM-Body
source .venv/bin/activate
pip install -r requirements.txt
npm run build
python main.py
```

既存の設定形式は維持します．v0.10.11のモジュール改名に伴う上書き更新時の注意は [開発者向け構成](development.md) を参照してください．旧版の完全透過・部分透過切り替え設定は使用せず，X11では部分透過を有効にします．

STT・LLM・Text-to-VRMAの設定例は [AIモーション](motion.md)，音声対話の設定は [リアルタイムチャット](realtime.md) を参照してください．

[READMEへ戻る](../README.md)

## キャラクター管理（v0.11.0）

右クリックまたはトレイの「キャラクター」→「キャラクター管理…」で登録・編集・複製・削除できます．保存時に選択中のキャラクターへ切り替えます．VRMファイル自体は削除しません．音声IDは手入力で，空欄はサーバ既定値です．表示サイズ・表示範囲は操作時にキャラクターごとに保存します．位置・ボード・API接続・モーションライブラリは共通です．

初回は従来のモデル・Voice ID・システムプロンプト・表示サイズを `config.json` の `characters` に自動移行します．`active_character` が現在の登録IDです．旧版に戻す場合は更新前の `config.json` のバックアップを使用してください．切り替え時は従来の会話セッションを終了し，新規セッションを開始します（会話履歴は引き継ぎません）．
