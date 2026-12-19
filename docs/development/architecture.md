# 内部構成

FusionVRM固有の実装は `src/fusionvrm/` 以下に配置します．v0.24.0から汎用ジョブ基盤は `src/asyncjob/` に独立しています．

| パッケージ | 責務 |
|---|---|
| `core/` | XDGパス，設定，移行，素材カタログ |
| `character/` | Qtブリッジ，キャラクタープロファイル，描画領域 |
| `realtime/` | WebSocket，キャラクター連携，ステータス，設定，内部作業イベントの応答調停 |
| `audio/` | PCM，PortAudio，VAD，AEC3，リップシンク |
| `motion/` | LLMによる判断，VRM-Motion-API，動作選択 |
| `board/` | ボード，ブラウザサブプロセス，読み取り，プロキシ |
| `network/` | HTTP・システムプロキシ |
| `mcp/` | MCP・Function Callingの共通ツール実行と診断 |
| `job_bridge.py` | ジョブの公開API，設定，連携（エンジンの継承なし） |
| `media/catalog.py`・`history.py`・`workspace.py` | 参照素材，履歴の保存・復元方針，一時領域の管理 |
| `ui/job_events.py` | 完了イベントの登録制振り分け，表示・再生・通知の方針 |
| `job_adapters/` | 画像・動画・音楽・明示的なモーションの登録と実行 |
| `ui/` | メインウィンドウ・設定・テスト画面 |
| `resources/` | 読み取り専用のアイコン，プロンプト，設定ひな形，レンダラー |

ルートの `main.py` は開発用ランチャーです．CLIは `fusionvrm.cli:main`．ボードは同じPython環境から `python -m fusionvrm.board.browser_process` で起動し，従来のstdio IPCを維持します．

`renderer/` はThree.js・Viteのソースで，配布時にビルド済みファイルを同梱します．頭上の文字は頭部の画面投影サイズに応じて平方根で拡縮します（11～28 CSS px）．正確な頭部輪郭ではなく頭部ボーンと頭頂オフセットの距離を利用します．

設定・ユーザデータ・キャッシュはパッケージ外に保存し，通常の機能は従来のAPI仕様を維持します．

## 非同期処理の依存関係

```text
FusionVRM UI / Function Calling / MCP
              │ JobRequest / JobEvent
              ▼
      job_bridge.TaskManager ──── asyncjob.AsyncJobManager
              │                         │
              └── register ────────── job_adapters (prepare / execute / cleanup)
```

`asyncjob` はPython標準ライブラリ以外をimportせず，FusionVRM固有の結果やメディアの種別を認識しません．履歴保存は注入された `JsonHistory`，アダプタは `Prepared` と `Execution` の公開インターフェースで処理します．Qtのスレッドへの通知はFusionVRM側が担当します．`ui/main.py` のキュー接続を経由し，`ui/job_events.py` が完成・失敗・中止時の動作を選択します．[アダプタ追加手順](asyncjob-extension.md)も参照してください．[単体仕様](../../src/asyncjob/README.md)を参照してください．

## v0.29.0 の分離境界

- `ui/screen_layout.py`：Qtの画面構成変化を監視し，同一イベントループ内の通知をまとめます．ウィンドウの配置・全画面化自体は既存の `Window` が担当します．
- `realtime/protocol.py`：セッション設定・プロトコルメッセージの生成．`realtime/outbox.py`：有界送信キューと既処理ID．`realtime/wakeup.py`：スレッド間の送信起床通知．WebSocket接続と応答調停は `realtime_client.py` に残します．
- `renderer/input_mask_render.js`：ボディ用GPU描画パス，レンダーターゲット，読み出しバッファ．マスクの領域計算は `performance.js`，X11の入力領域設定は `character/input_shape.py` が担当します．

[開発者向け目次](README.md)

## v0.45.0 の分離境界

- `ui/main_menu.py`：コンテキストメニューとトレイメニューの構築．
- `ui/main_feedback.py`：会話・モーション・トレイの状態表示．
- `realtime/realtime_client.py`：接続とセッション実行の分離．入力・アイドル状態は `response_state.InputActivity` に保持．
- `renderer/avatar.js`：シミュレーション，描画，HUD更新の関数分離．実行順序とフレーム制御を維持．
- `ui/window_controls.py`：ネイティブリサイズ要求の共通化．Boardの既存フォールバックは維持．

詳細は [リファクタリング計画](refactoring-plan.md) と [検証報告](refactoring-report.md) を参照．

## v0.45.1 の分離境界

- `ui/main_stage.py`：Studioのブリッジ命令とゲームパッド監視・配信．WindowがQtスロット，タイマー，所有権を維持する．
- `realtime/response_state.py`：`ToolBatch` と `UnsolicitedState` を追加．各WebSocket接続に独立した状態を持ち，送受信とキャンセルの順序は維持する．
- `renderer/avatar.js`：`applyViewCommand` と `applyReceiveProgress` に同期処理を分離．命令形式と戻り値は維持する．
- `ui/window_controls.py`：ネイティブ移動要求を共通化．Boardのフォールバックは維持する．

### Shared speech and settings (v0.45.4)

`audio/speech.py` provides HTTP WAV synthesis and cancellable PCM playback for calibration and Director cues. `network/openai_settings.py` validates OpenAI-compatible HTTP settings and lists models. Realtime streaming retains its separate lifecycle. `core/numbers.py` distinguishes coercing/clamping persisted preferences from strict numeric validation.
