# v0.13.8 ソースアーカイブの検証状況

- v0.13.7を基にローカルFunction Callingの回復処理，頭上表示，安全なエラー詳細，再試行上限，READMEと利用者ガイドを更新．
- Python単体・模擬WebSocketテスト148件，JavaScriptテスト10件成功．
- 実際のGateway・LLMによる修正・音声応答，Linux Mint GUI，配布wheelは未検証．
- Gateway内部のMCPツールは変更していない．再試行のツール選択はLLM依存．
- ビルド済みレンダラーとpackage-lock.jsonは未収録．開発環境で `./build.sh` を実行し，`package-lock.json` と `src/fusionvrm/resources/dist/` をGitに登録してください．
