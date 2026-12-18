# 非同期処理・音楽生成

静止画生成・編集，動画生成，楽曲生成，明示的なモーション生成を共通のasyncjobで実行します．

## MCPによる音楽生成

外部MCPサーバ管理から音楽非同期プロファイルを登録し，外部音楽生成・音源の取得とローカル再生を有効にします．詳しくは [外部MCPの設定](media.md#fusionvrmから外部mcpに直接接続v0432) を参照してください．

「春の歌を作って歌って」と依頼すると，外部MCPのツール定義に従ってLLMが生成を依頼します．FusionVRMが状態監視・音源取得・完了通知を行います．作曲のみなら保存，歌唱・再生の依頼なら自動再生を選択します．「作業・生成物…」で進捗・中止・再生を操作できます．従来の内蔵音楽生成APIは廃止しました．旧専用設定は起動時に除去されます．外部音楽生成・音源の取得とローカル再生を有効にすれば，既に保存された楽曲も引き続き再生できます．

## 再生と通知

AIに「Board 3で桜色の歌詞を表示して歌って」と指定できます．`play_music` と外部MCPの `fusionvrm_playback` は `board_id`（1〜5，既定1）と `display_css`（LLMが生成するCSSルール）を受け付けます．CSSの省略時は透明背景・白文字です．表示指定は生成後の自動再生にも引き継がれますが，外部生成サーバには送信しません．再生中の曲を別のBoardへ表示したり，CSSを変更したりしても音声は継続します．歌詞の時間同期ではありません．Boardを重ねる場合はHTML背景も透明にし，背景不透明度を0%に設定してください．

保存先 `music/<job_id>/song.mp3`・`song.flac`・`song.wav` のいずれかと `song.json`（曲名・歌詞など）を保持します．再生時にボードへ曲名・歌詞を表示します．通常の音声会話中は再生を待機し，楽曲再生中もマイク設定を変更せず，音声・テキスト会話を継続できます．AEC3とPC再生音参照を有効にし，出力先のモニターを選択してください．Function Callingの `stop_music`・`pause_music`・`resume_music` で音声やテキストから操作できます．再開は通常会話や通知の発話が終わってから行います．停止・自然終了後もボードの歌詞を保持し，▶で先頭から再生します．ボードを非表示にするだけでは再生を停止しません．歌声分離・リップシンク・歌唱ダンスは行いません．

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
  "executor": "music_mcp",
  "status": "completed",
  "timestamp": 0,
  "stage": "完了",
  "progress": 100,
  "result": {"artifacts": [{"role": "music", "path": "/path/song.mp3", "mime_type": "audio/mpeg"}]},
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
- モックによる機能試験は実施しましたが，実際の外部MCP・Qt・VRM・GPU環境での総合動作は未検証です．

## 独立性の確認（開発者向け）

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_asyncjob240.py tests/test_async_jobs230.py
```

`src/asyncjob/` だけを空のディレクトリにコピーし，Pythonの `-I -S` でsite-packagesを読み込まない状態でも，登録・完了・中止・履歴保存ができることを検証します．独立導入する場合は `src/asyncjob/` を別ディレクトリへコピーして `python -m pip install .` を実行します．FusionVRMの通常ビルドでは同じソースが同梱されるので個別導入は不要です．
