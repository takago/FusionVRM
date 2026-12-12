# 非同期処理・音楽生成（v0.24.1 開発版）

静止画生成・編集，動画生成，楽曲生成，明示的なモーション生成を，共通のジョブ実行基盤で扱います．従来の話者登録・音声入力診断は維持しています．

## 使い方

1. 右クリックまたはトレイの「設定」→「生成・非同期処理設定…」を開きます．画像・動画の従来設定は引き続き使えます．
2. 楽曲生成を利用する場合は「音楽生成を有効にする」をONにし，YuE2 MCP URL（例 `http://127.0.0.1:8087/mcp`）と必要に応じてAPIキーを設定します．APIキーはBearerの文字列部分のみを入力します．サーバ側の `YUE2_MCP_PUBLIC_URL` は，FusionVRMから見たMCP URLと同じスキーム・ホスト・ポートを指定してください．別ホストのURLはダウンロードしません．
3. Realtime ChatのFunction CallingをONにして再接続します．「春をテーマに30秒くらいの明るい歌を作って歌って」のように依頼します．会話LLMが歌詞・曲調を作り，ローカルツール `generate_music` を呼びます．
4. 「作業・生成物…」で状態確認・中止・生成済み楽曲の再生を行えます．自動再生をONにすると生成後に再生を予約し，会話・通知中は待機します．右クリックの「楽曲再生を停止」は再生と再生待ちを止めます（生成の中止はタスク一覧から）．

YuE2はFusionVRMの音楽アダプタが直接MCP通信します．GatewayへのMusic APIの追加やYuE2の改造は不要です．同じ会話から二重に生成されないよう，この方式ではYuE2をGatewayにも重複登録しないでください．Hangry Labs YuE2 v1.0.0のJSON応答型Streamable HTTPを対象に実装しています．一般的なSSE応答型MCPクライアントや新MCP Tasks仕様ではありません．`skill` の取得とトークン引き継ぎ，`generate_song`，`get_song`，必要時の `cancel_song` をアダプタが担当します．作詞はLLMに任せ，サービスから取得したガイド本文をLLMへ注入しません．元楽曲はFLACで保存されます．HTTPでLANを越えてAPIキーを送る場合はTLSまたは信頼できる閉域ネットワークを利用してください．生成物URLやキーをLLMに渡さず，ローカルで取得します．

## 歌声分離（任意）

元の楽曲をスピーカーで再生しながら，Demucsで分離した歌声だけの音量包絡（50Hz）で口を動かします．音素推定ではなく簡易的な開口量です．分離処理まで完了してから歌唱準備完了となります．

DemucsはFusionVRMの通常環境に自動導入しません．専用の仮想環境を推奨します．例えば以下の方法があります（PyTorch・torchaudio・GPUドライバとの互換性は利用環境に応じて確認してください）．初回はDemucsモデル取得が必要になる場合があります．

```bash
python3 -m venv "$HOME/.local/share/fusionvrm/demucs-venv"
"$HOME/.local/share/fusionvrm/demucs-venv/bin/python" -m pip install demucs
```

「Demucs環境のPython」に上記Pythonの絶対パスを設定します．空欄では歌声分離をせず，口を伴奏に反応させず楽曲だけを再生します．専用の歌唱VRMAの自動生成は未実装です．楽曲・歌声・開口量データは保存先 `music/<job_id>/` に出力します．通常の音声会話とは別のQt音声再生経路です．AECや出力デバイスの相性は実機で確認してください．

## 開発者向け：共通インターフェース

`asyncjob.AsyncJobManager` はFusionVRMパッケージの外にあり，標準ライブラリだけに依存します．GUI，OpenAI API，MCP，モデルや生成物の種類を認識しません．`fusionvrm.job_bridge.TaskManager` は継承せず，独立したエンジンを保持して公開APIで操作します．`job_adapters/` の画像・動画・音楽・モーション実行器が個別API，準備・変換・後処理を担当します．保存形式と参照素材管理はFusionVRM側で決定します．詳細は [asyncjob単体の仕様](../../src/asyncjob/README.md) を参照してください．従来のimportパスは互換エイリアスです．v0.24.1以降の新規コードは正規のimportパスを使用してください．[拡張手順](../development/asyncjob-extension.md)に各層の責務を記載しています．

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

- 画像・動画の既存の参照素材処理と変換，ボード表示，能動通知を維持します．音楽と明示的なモーションを共通基盤に追加しました．
- 音楽とモーションは各1ワーカー，画像・動画は既存の並列設定（1〜4）です．GPU全体を横断するリソース予約は行いません．
- 明示的なMCP/Realtimeのモーション生成は非同期化しました．自動モーション・姿勢復帰・設定画面の試験生成は今回の移行対象外です．旧モーションの遅延結果を抑止しますが，任意の姿勢の接続品質は保証しません．
- 処理部は独立してインストール可能なPythonパッケージで，同一プロセス内で利用しています．現在のジョブ履歴を保存しますが，再起動後に実行中ジョブを再接続・再開する仕組み，別プロセス化，独自HTTP通知API，公式MCP Tasksは今回未実装です．
- YuE2・Demucsの重みは同梱しません．各モデルと生成物の利用条件を別途確認してください．[YuE2サーバ](https://github.com/hangry-labs/yue2)．
- モックによる機能試験は実施しましたが，実際のYuE2・Demucs・Qt・VRM・GPU環境での総合動作は未検証です．

## 独立性の確認（開発者向け）

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_asyncjob240.py tests/test_async_jobs230.py
```

`src/asyncjob/` だけを空のディレクトリにコピーし，Pythonの `-I -S` でsite-packagesを読み込まない状態でも，登録・完了・中止・履歴保存ができることを検証します．独立導入する場合は `src/asyncjob/` を別ディレクトリへコピーして `python -m pip install .` を実行します．FusionVRMの通常ビルドでは同じソースが同梱されるので個別導入は不要です．
