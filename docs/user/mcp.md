# MCP・外部PCM入力

`~/.config/fusionvrm/config.toml` を直接編集し，`[mcp] enabled = true` を設定して再起動します．接続先は `http://127.0.0.1:17869/mcp`（Streamable HTTP）です．認証なしのローカル接続専用です．LANやインターネットには公開しないでください．

| 主なツール | 機能 |
|---|---|
| `get_state`，`list_characters`，`load_character` | 状態確認・モデル選択 |
| `list_motions`，`search_motions` | ファイル名・Descriptionによるモーション検索 |
| `play_motion`，`stop_motion`，`generate_motion` | モーション再生・停止・生成 |
| `set_expression`，`reset_expression` | 表情設定 |
| `look_at`，`set_scale`，`set_auto_motion` | 視線・表示・レンダラーの自動動作 |

`set_auto_motion` はレンダラーの待機動作制御であり，メニューのAIモーションとは別機能です．

外部WebSocket入力は `[websocket] enabled = true` を設定し，「設定」→「音声連動設定…」で外部WebSocketを選択して使用します．`ws://127.0.0.1:17869/audio` へ24kHz PCM16 LEモノラルを実時間で送ります（推奨20ms / 960バイト）．この機能は音声連動モードのオプションです．待機・リアルタイムチャットモードでは外部PCMによる口パクは無効です．

ボード操作のMCPツールは [ボード表示](board.md) を参照してください．v0.10.1では `gesture` を廃止し，`search_motions` の引数を `query`，`limit`，`offset` に整理しました．身体動作には `generate_motion` または `play_motion` を使用してください．

`generate_motion(prompt, play=true, duration=null, save=false)` は通常一時生成して再生します．明示的な保存（`save=true`），または再生しない生成（`play=false`）では登録します．MCPの明示的な生成要求は自動生成設定に影響されず，生成失敗は呼び出し元に返します．

[READMEへ戻る](README.md)

### 頭上メッセージ

`show_message(text, duration=5.0, style="normal")` は1～40文字のプレーンテキストを1～15秒間表示します．`style` は `normal`（通常），`summary`（要約），`comic`（漫画風）です．例：`{"text":"ガーン！","duration":5,"style":"comic"}`．新しいメッセージが前の表示を置き換えます．音声は生成しません．
