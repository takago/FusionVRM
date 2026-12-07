# 開発者向け構成

v0.10.11では，既存のUI・設定形式・API仕様を維持したまま，責務の分離とモジュール名の整理を行いました．

| モジュール | 責務 |
|---|---|
| `main.py` | 起動・終了，VRMウィンドウ，メニュー，動作モードと各画面の管理 |
| `character_controller.py` | Qt WebChannelブリッジ，描画コマンドの発行・結果通知，手動制御とAI制御の優先順位 |
| `control_server.py` | localhost向けMCPツールとPCM WebSocketエンドポイント |
| `config_store.py` | GUI状態のJSON読み書き，TOML設定の読み込み・検証，バックエンドの既定値 |
| `system_proxy.py` | HTTP API・Realtime WebSocket・ボードに共通のプロキシ判定 |
| `backend_http.py` | バックエンドHTTP通信 |
| `realtime_client.py` | Realtime WebSocketクライアント |
| `realtime_dialog.py` / `realtime_chat_test.py` | 音声対話 / テキスト会話テスト |
| `realtime_character.py` | 両Realtimeモードの共通キャラクター制御 |
| `autonomous.py` / `user_motion.py` / `motion_policy.py` | 自律解析，明示的な動作要求，生成・登録済みモーションの選択 |
| `board.py` / `browser_proxy.py` / `browser_process.py` | ボードUI，プロセス間通信，独立ブラウザプロセス |
| `board_network.py` | ボードプロセスのプロキシ設定・認証付きローカルHTTP中継 |
| `realtime_status.py` / `renderer/realtime_status.js` | Realtimeイベントからの状態管理・頭上の表示 |

## 更新時の注意

旧 `board_chat.py`，`mini_browser.py`，`realtime_proxy.py` はそれぞれ `realtime_chat_test.py`，`board.py`，`system_proxy.py` に改名しました．上書き更新では旧ファイルが残るため，新しいディレクトリへの展開を推奨します．上書きする場合，旧モジュールと `tests/test_board_chat.py`，`tests/test_realtime_proxy.py` は不要です．ユーザの設定・素材は削除しないでください．

`config.json` はアプリケーションが管理し，`config.toml` は利用者が管理します．このバージョンでは設定スキーマを変更していません．キャラクタープロファイルは既存の `config.json` に保存します．

## 回帰テスト

```bash
python -m unittest discover -s tests -v
for test in tests/*.mjs; do node "$test" || exit 1; done
```

単体テストとは別に，実機ではVRM描画・移動，ボードの透過・移動，Realtime音声・テキスト会話，AIモーション，MCP，学内プロキシ除外を確認してください．

[READMEへ戻る](../README.md)

v0.11.0: `character_profiles.py` はGUI非依存のプロファイル移行・選択・Realtime設定合成を担当し，`character_manager.py` は編集ダイアログを担当します．プロファイルは既存の `config.json` に保存し，別の設定ファイルは追加しません．
