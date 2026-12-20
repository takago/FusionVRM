# 内部構成

FusionVRM固有の実装は `src/fusionvrm/` 以下に配置します．汎用ジョブ基盤は `src/asyncjob/` に独立しています．

| パッケージ | 責務 |
|---|---|
| `core/` | XDGパス，設定，移行，素材カタログ |
| `character/` | Qtブリッジ，キャラクタープロファイル，描画領域 |
| `realtime/` | WebSocket，キャラクター連携，ステータス，設定，内部作業イベントの応答調停 |
| `audio/` | PCM，PortAudio，VAD，AEC3，リップシンク |
| `motion/` | Engineとの通信，モーション制御・再生調停 |
| `board/` | ボード，ブラウザサブプロセス，読み取り，プロキシ |
| `network/` | HTTP・システムプロキシ |
| `mcp/` | MCP・Function Callingの共通ツール実行と診断 |
| `job_bridge.py` | ジョブの公開API，設定，連携（エンジンの継承なし） |
| `media/catalog.py`・`history.py`・`workspace.py` | 参照素材，履歴の保存・復元方針，一時領域の管理 |
| `ui/job_events.py` | 完了イベントの登録制振り分け，表示・再生・通知の方針 |
| `job_adapters/` | 画像・動画・音楽・明示的なモーションの登録と実行 |
| `studio/` | AI Director，シーン検証・生成，時間軸と演出用音声 |
| `vision/` | カメラ撮影・ワーカー・IPC |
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

## モーションと描画

- `motion/pose_session.py`：最新の姿勢をネットワークスレッドに渡し，20Hzを既定とする姿勢ストリームversion 1で送信する．姿勢の鮮度と接続IDを区別する．behavior-v2の状態・再生イベント・ACK再送を扱う．
- `motion/idle_return.py`：歴史的なファイル名だが，実装は `MotionCoordinator`．Qtスレッド上でEngine所有のモーションを読み込み・再生・終了まで調停し，レンダラー通知を正とする．立位復帰そのものはEngineが計画する．
- `motion/motion_gate.py` と `studio/motion_status.py`：実行可否の判定結果を診断とDirectorに利用する．手動操作・会話・他のモーションとの排他を維持する．
- `renderer/avatar.js` と `renderer/draw_scheduler.js`：既定はrAF描画．骨格更新と姿勢通知は描画から独立して実行する．Qtの補助パルスは姿勢通知の停滞を補助する．
- `renderer/pose_wire.js`：22関節の回転・位置と腰オフセットを共通姿勢形式に変換する．

## Realtime・UI・音声

`realtime/protocol.py` はセッション設定とメッセージ生成，`outbox.py` は制御メッセージ優先の有界送信キュー，`response_state.py` は接続内の応答状態，`wakeup.py` はスレッド間通知を担当する．WebSocketの接続・送受信・キャンセル順序は `realtime_client.py` が管理する．

`ui/main_menu.py` はメニュー，`main_feedback.py` は状態表示，`main_stage.py` はStudio操作，`window_controls.py` はネイティブ移動・リサイズ要求を担当する．Qtコールバックと所有権はWindowに残す．Boardの別プロセス・IPCとX11ウィンドウ管理を維持する．

`audio/speech.py` はHTTP WAV合成とキャンセル可能なPCM再生，`network/openai_settings.py` はHTTP設定検証・モデル一覧，`core/numbers.py` は数値検証を担当する．Realtime音声のライフサイクルとは区別する．

[開発者向け目次](README.md) ｜ [過去の設計・検証記録](history/README.md)
