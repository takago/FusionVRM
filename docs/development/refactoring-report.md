# FusionVRM v0.45.5 — 総合リファクタリング報告

基準：ユーザ提供の v0.44.18 ZIP．v0.45.0〜v0.45.4の段階的な改修を統合した実機確認候補．GitHubへの書き込み・公開は行っていない．

## 主な変更
- メインウィンドウからメニュー構築，状態表示，スタジオ命令・ゲームパッド処理を分離．Qtのコールバック境界は維持．
- Realtimeの接続，応答，入力，ツール実行，通知，カメラ，ツール再検出の状態を整理し，監視処理を分離．送受信ループの全面分離は行っていない．
- レンダラーのフレーム更新を分離し，表情・感情遷移・瞬き・リップシンクを独立モジュールに集約．描画と姿勢更新の順序を維持する設計．
- ネイティブウィンドウ操作要求を共通化．Boardの従来フォールバックは維持．新しいリサイズ開始時に古いドラッグ状態を破棄．
- HTTP TTS・PCM再生・API設定検証・数値検証を共通化．空または不完全なWAVを拒否するよう修正．

## 不要コードの点検
Pythonのsrc配下のモジュールレベルimportをASTで解析し，名前参照がない候補を調査．内部の参照・既存テストに照らして以下の11 import名を削除した（モジュールやライブラリ自体の削除ではない）．

| ファイル（src/fusionvrm/配下） | 削除したimport名 |
|---|---|
| motion/user_motion.py | tempfile |
| motion/autonomous.py | tempfile |
| ui/media_dialog.py | Qt, validate_guides |
| ui/monitor_dialog.py | Qt |
| ui/settings_dialogs.py | time, QTimer, QHBoxLayout, QApplication |
| ui/touch_settings.py | Qt |
| ui/motion_test.py | QLineEdit |

レンダラーの関数・クラス名の参照も調査し，内部モジュール `renderer/pose_wire.js` の未参照関数 `constraint()` を削除した．実際に使用する `samplePose()` は維持．

削除保留：音声調整モジュールの旧importエイリアスは互換性テストが存在するため維持．config_store.ROOTは他モジュールから使用されているため維持．Qt Signal/Slot，QWebChannel，MCP経由の動的参照，設定移行，Boardのフォールバックは静的な未参照だけで削除しない．Windowのメニュー・状態表示・スタジオ操作の委譲メソッドは既存のコールバック契約を維持する目的がある．全デッドコードが除去されたことは保証しない．

## コード量比較（物理行数，空行・コメント含む）
| 対象 | v0.44.18 ファイル数 / 行数 | v0.45.5 ファイル数 / 行数 | 行数差 |
|---|---:|---:|---:|
| src/**/*.py | 168 / 19,283 | 174 / 19,397 | +114 |
| renderer/**/*.js | 43 / 2,947 | 44 / 2,993 | +46 |
| 合計 | 211 / 22,230 | 218 / 22,390 | +160 (+0.72%) |

生成済みバンドル・テスト・文書は上記集計から除外．責務分離による増加が削除量を上回っており，総行数削減は達成していない．

## 最終検証
- Python: `PYTHONPATH=src python -m pytest -q tests --continue-on-collection-errors --tb=short`：808 passed，9 skipped，18 subtests passed，収集エラー1件（MCP SDK未導入，test_pose_snapshot.py）．4件の旧ソース位置に依存するアサーションを移動先main_menu.py参照に修正した．
- JS: `node --test tests/*.mjs`：170 passed，8 failed（three／@pixiv/three-vrm-animation等の依存不足によるモジュール読み込み失敗）．未参照関数削除後に再実行．
- Python構文検査実施．生成済みrenderer/distは収録しない．npm依存を導入しmakeで再構築すること．
- 完全ビルド，Qt実画面，実サーバとのRealtime/TTS/MCP通信，実VRM・GPU描画は未確認．公開済みv0.44.18からの設定互換性についても実機で確認すること．

## 実機確認
`make`，`make test`，`make run`．通常会話・キャンセル・MotionAI・Director・Board・音楽・画面切替・カメラ・入力操作を重点確認する．不具合時はv0.44.18や段階別ZIPに戻せる．今回のZIPは公開版ではなく実機確認候補．
