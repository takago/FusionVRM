# 非同期処理・音楽生成（v0.25.0 開発版）

静止画生成・編集，動画生成，楽曲生成，明示的なモーション生成を共通のasyncjobで実行します．

## YuE2-Turboの設定

1. 右クリックまたはトレイの「設定」→「生成・非同期処理設定…」を開きます．画像・動画の既存設定は引き続き使えます．
2. 「音楽生成を有効にする」をONにし，YuE2-Turbo Base URL（例 `https://gateway.example.jp:18765/v1`）とPassthrough Keyを指定します．直接接続なら `http://127.0.0.1:48002/v1` とYuE2のキーを設定できます．旧MCP設定は使用しません．
3. CoTは既定 `full` です（`melody` / `off` も選択可）．Realtime ChatのFunction Callingを有効にして再接続します．通知専用の設定は不要です．
4. 「春の歌を作って歌って」と依頼すると曲名・歌詞・曲調をLLMが作り，`generate_music` を呼びます．「曲を作って」だけなら完了通知のみ，「歌って」なら再生も予約します．曲長の厳密な指定はできません．
5. 「作業・生成物…」で進捗・中止・生成済み楽曲の再生ができます．ボード下部の ▶（再生・再開），Ⅱ（一時停止），■（停止・先頭へ戻る）で操作できます．右クリックの「楽曲再生を停止」または頭上の停止操作も利用できます．生成自体の中止はタスク一覧から行います．

音楽アダプタは `POST /v1/jobs`，`GET /v1/jobs/{id}`（1秒ポーリング），`GET /v1/jobs/{id}/audio`，必要時に `POST /v1/jobs/{id}/cancel` を使用します．GatewayとYuE2-Turboの改修は不要です．正確な割合はAPIから取得できないため，処理段階と経過時間で表示します．`truncated` は途中まで生成された楽曲として保存します．

## 再生と通知

AIに「Board 3で桜色の歌詞を表示して歌って」と指定できます．`generate_music` と `play_music` は `board_id`（1〜5，既定1）と `display_css`（LLMが生成するCSSルール）を受け付けます．CSSの省略時は透明背景・白文字です．表示指定は生成後の自動再生にも引き継がれますが，YuE2 APIには送信しません．再生中の曲を別のBoardへ表示したり，CSSを変更したりしても音声は継続します．歌詞の時間同期ではありません．Boardを重ねる場合はHTML背景も透明にし，背景不透明度を0%に設定してください．

保存先 `music/<job_id>/song.flac` と `song.json`（曲名・歌詞・曲調）を保持します．再生時にボードへ曲名・歌詞を表示します．通常の音声会話中は再生を待機し，楽曲再生中もマイク設定を変更せず，音声・テキスト会話を継続できます．AEC3とPC再生音参照を有効にし，出力先のモニターを選択してください．Function Callingの `stop_music`・`pause_music`・`resume_music` で音声やテキストから操作できます．再開は通常会話や通知の発話が終わってから行います．停止・自然終了後もボードの歌詞を保持し，▶で先頭から再生します．ボードを非表示にするだけでは再生を停止しません．歌声分離・リップシンク・歌唱ダンスは行いません．

完了・失敗・音楽の中止は内部イベントを介して既存Realtime APIへ応答を要求します．外部通知HTTPサーバ・専用認証・設定・テストは削除しました．保留イベントはメモリ上だけで管理され，応答の競合を避けます．再生や保存はLLMの通知成功に依存しません．本家OpenAIへの接続互換性は実機未検証です．

## 開発者向け：共通インターフェース

`asyncjob.AsyncJobManager` はFusionVRMパッケージの外にあり，標準ライブラリだけに依存します．GUI，OpenAI API，MCP，モデルや生成物の種類を認識しません．`fusionvrm.job_bridge.TaskManager` は継承せず，独立したエンジンを保持して公開APIで操作します．`job_adapters/` の画像・動画・音楽・モーション実行器が個別API，準備・変換・後処理を担当します．保存形式と参照素材管理はFusionVRM側で決定します．詳細は [asyncjob単体の仕様](../../src/asyncjob/README.md) を参照してください．v0.28.0では従来の互換importパスを削除しました．外部Pythonコードも正規のimportパスを使用してください．[拡張手順](../development/asyncjob-extension.md)に各層の責務を記載しています．

```python
from asyncjob import AsyncJobManager

jobs = AsyncJobManager()
jobs.add_lane('default', workers=1)
jobs.register_executor('example', lambda job: {'value': job.arguments['value']})
unsubscribe = jobs.subscribe(lambda event: print(event))
accepted = jobs.submit_job({
    'executor': 'example',
    'arguments': {'value': 123},
    'options': {'timeout': 60},
    'context': {'action': 'none'},
})
# accepted['id'] を使って get_status / get_result / cancel を呼べます．
# 終了時は jobs.close() を呼びます．
```

受付は完了を意味しません．`options` は `timeout`（実行開始後の秒数），`group`，`policy`（`parallel` / `replace`）です．`context` はJSON互換データで，管理部は内容を解釈せずイベントに引き継ぎます．実行器は信頼できるプログラムが事前登録します．モデルの指定した任意のコマンドやPythonコードは実行しません．`replace` は同一グループの旧ジョブを中止要求し，遅れて返る生成結果を無効にします．

イベントは `job.queued`，`job.started`，`job.progress`，`job.cancelling`，`job.completed`，`job.failed`，`job.cancelled`．完了例：

```json
{
  "version": "1.0",
  "event_id": "event-id",
  "job_id": "job-id",
  "type": "job.completed",
  "executor": "music",
  "status": "completed",
  "timestamp": 0,
  "stage": "完了",
  "progress": 100,
  "result": {"artifacts": [{"role": "music", "path": "/path/song.flac", "mime_type": "audio/flac"}]},
  "error": null,
  "context": {"action": "play_music", "announce": true}
}
```

`subscribe` は解除関数を返します．イベント処理は短くし，Qt側ではqueued signalでGUIスレッドへ移送します．`context` は内部の信頼できる呼び出し側が決め，UIは許可した操作だけを行います．アダプタ側では `job.check()` を適宜実行し，中止・期限を確認してください．タイムアウトは失敗イベントとなります．バックエンドの実行停止ができるとは限りません．特にサーバがジョブを受理した後でID応答を失った場合は中止できません．

## 今回の範囲・制約

- 画像・動画の既存の参照素材処理と変換，ボード表示，Realtimeによる作業完了発話を維持します．音楽と明示的なモーションを共通基盤に追加しました．
- 音楽とモーションは各1ワーカー，画像・動画は既存の並列設定（1〜4）です．GPU全体を横断するリソース予約は行いません．
- 明示的なMCP/Realtimeのモーション生成は非同期化しました．自動モーション・姿勢復帰・設定画面の試験生成は今回の移行対象外です．旧モーションの遅延結果を抑止しますが，任意の姿勢の接続品質は保証しません．
- 処理部は独立してインストール可能なPythonパッケージで，同一プロセス内で利用しています．現在のジョブ履歴を保存しますが，再起動後に実行中ジョブを再接続・再開する仕組み，別プロセス化，独自HTTP通知API，公式MCP Tasksは今回未実装です．
- YuE2-Turboの重みは同梱しません．モデルと生成物の利用条件を別途確認してください．[YuE2-Turbo](https://github.com/NoizAI/YuE2-Turbo)．
- モックによる機能試験は実施しましたが，実際のYuE2-Turbo・Qt・VRM・GPU環境での総合動作は未検証です．

## 独立性の確認（開発者向け）

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_asyncjob240.py tests/test_async_jobs230.py
```

`src/asyncjob/` だけを空のディレクトリにコピーし，Pythonの `-I -S` でsite-packagesを読み込まない状態でも，登録・完了・中止・履歴保存ができることを検証します．独立導入する場合は `src/asyncjob/` を別ディレクトリへコピーして `python -m pip install .` を実行します．FusionVRMの通常ビルドでは同じソースが同梱されるので個別導入は不要です．
