# 非同期処理の拡張手順（v0.24.1）

## 責務と依存方向

```text
UI / Function Calling / MCP
    │ submit_job(request)
    ▼
job_bridge.TaskManager ──► asyncjob.AsyncJobManager
    │                         │ execute(Execution)
    │ register_builtin        ▼
    ├─────────────────── job_adapters/*
    │                         │ progress / complete
    ├─ media/catalog.py       │
    ├─ media/history.py       │ JobEvent
    └─ media/workspace.py     ▼
                         Qt queued signal
                              │
                         ui/job_events.py
                              │
                         表示・再生・通知
```

- `asyncjob` は汎用エンジン．FusionVRM，Qt，メディア形式，API等に依存しない．`protocol.py` でJSON互換入力・イベントを定義し，`manager.py` は実行と状態遷移を担当する．
- `job_bridge.py` はFusionVRMの公開ファサード．設定と実行器登録を接続し，素材・履歴を専門のモジュールへ委譲する．内部のジョブ辞書には触れない．
- `job_adapters/__init__.py` は組み込みアダプタ登録と `SubmissionPolicy`（既定タイムアウトの設定キー・素材追跡の要否）を担当する．明示的なモーションだけはコントローラ生成後に登録する．
- `job_adapters/image.py`・`video.py` は登録宣言，`media_common.py` は共通の準備・取得・変換・公開処理．`io.py` はキャンセル可能な非同期待機と上限付きコピーを提供する．`music.py`・`motion.py` は固有のサービスを呼ぶ．
- `media/catalog.py` は素材ID，並び順，ボード選択，取り込み容量を管理する．アダプタは `publish` 等を通して素材を登録する．`media/history.py` は保存対象・復元条件・公開ステータスの方針，`workspace.py` は一時フォルダの作成と他インスタンスとの排他を扱う．
- `ui/job_events.py` はQtメインスレッドで呼び出す完了イベントのハンドラ登録・通知方針．`ui/main.py` には実行器種別ごとの完了分岐を追加しない．未知の実行器を画像・動画として扱わない．`context.action` は信頼済みのハンドラでのみ解釈する．

## 新しい処理を追加する場合

1. `job_adapters/` に実行器を追加する．必要に応じて `prepare` で引数を検証し `Prepared(private, metadata)` を返し，実行中に `job.check()` と `job.progress()` を使用する．完了はJSON互換の辞書を返すか `job.complete()` を呼ぶ．中止・失敗時も資源を解放する．
2. `register_builtin()` 等の登録箇所で新しい実行器と必要なレーンを登録する．設定からタイムアウトを得る場合には `SubmissionPolicy` を登録する．設定キーの追加は設定の定義・検証側で行う．
3. 呼び出し元は `submit_job({'executor': ..., 'arguments': ..., 'options': ..., 'context': ...})` を使う．Function Callingの公開が必要ならツール定義と呼び出し側を追加する．
4. 完了時に画面・音声を操作する場合は `JobEventDispatcher.register(executor, handler)` にハンドラを登録する．登録はアプリ側の信頼できるコードに限定する．イベント受信後は実行器名・状態の一致を検証し，Qtメインスレッド上で処理する．
5. 永続履歴が必要なら `media/history.py` の復元対象と保存方針に追加する．新しい素材種類の復元が必要なら `media/catalog.py` の復元条件も設計する．秘密情報を履歴やイベントに載せない．
6. 個別実行器とイベントハンドラの単体テスト，既存機能の回帰テストを追加する．

標準の画像・動画・音楽・明示モーション以外の処理を追加するとき，汎用エンジンの変更は必要ありません．UIの設定項目や新しい結果の表示形式など，アプリ固有の拡張は必要になります．

## 守るべき条件

- 同一プロセスのまま運用する．ワーカーはQtオブジェクトを直接操作せず，イベントをキューへ渡す．外部の生成サーバは従来どおり利用する．
- 参照素材の選択とジョブ登録・結果公開は共有RLockにより整合性を保つ．長時間の生成や大容量ファイルコピーはロック外で行う．
- 中止・タイムアウトは協調的．外部サーバの実行停止を保証しない．古いモーションとボード要求は，置換グループ・モデル・リモートトークンの確認により除外する．
- 既存設定キー，履歴ファイル，JobRequest/JobEvent v1.0，アプリのメニューと通常動作を維持する．
- v0.28.0で旧 `fusionvrm.async_jobs` と `fusionvrm.media.tasks` を削除した．アプリコード・テスト・外部Pythonコードでは `asyncjob`，`fusionvrm.job_adapters`，`fusionvrm.job_bridge` を使用する．`session_temp` は `fusionvrm.media.workspace` から直接importする．
- 自動モーション・姿勢復帰・設定画面の試験生成は従来の経路を維持する．本改修で無理に統合しない．

## テスト

```bash
make test
```

Qtや生成サーバなしで非同期機能と完了ポリシーを確認する場合：

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q \
    tests/test_asyncjob240.py tests/test_async_jobs230.py \
    tests/test_job_refactor241.py tests/test_media160.py \
    tests/test_media161.py tests/test_media162.py tests/test_remote_media171.py
```

`test_asyncjob240.py` の独立実行テストはFusionVRMなし，`python -I -S` でのライブラリ動作も確認する．`test_job_refactor241.py` はQtを必要とせず，表示・通知・モーションの古い結果排除・リモートトークン・履歴と素材・共通I/Oを検証する．実際のGPU生成・音声・描画は実機で確認すること．
