# asyncjob-core

Python 3.11以上の標準ライブラリだけを使用する非同期ジョブ実行基盤です．このディレクトリだけを別プロジェクトにコピーし，`python -m pip install .` で独立して導入できます．FusionVRM本体からは同じソースを同梱利用します．

```python
from asyncjob import AsyncJobManager, Prepared

jobs = AsyncJobManager()
jobs.add_lane('default', workers=2)

def execute(job):
    job.check()
    return {'value': job.arguments['number'] * 2}

jobs.register_executor('double', execute)
unsubscribe = jobs.subscribe(print)
try:
    accepted = jobs.submit_job({
        'executor': 'double',
        'arguments': {'number': 21},
        'options': {'timeout': 30},
        'context': {'request_source': 'example'},
    })
    # accepted['id'] で get_status / get_result / cancel を呼び出せる．
    import time
    while jobs.count():
        time.sleep(.05)
    print(jobs.get_result(accepted['id']))
finally:
    unsubscribe()
    jobs.close()
```

- `submit_job` はJSON互換の共通入力，`subscribe` はJSON互換のイベントを受け取る．`context` は意味を解釈せず返す．`get_result` は処理固有のJSONオブジェクトを返す．`result` の特定のキーや値を基盤が解釈することはない．
- `register_executor(name, handler, lane=..., title=..., prepare=..., cleanup=...)` で信頼できる処理を登録する．`prepare(request, private)` は投入時に検証し `Prepared(private, metadata)` を返す．`private` は同一プロセス内の信頼された呼び出し専用（FDや設定のスナップショットなど）であり，イベント・履歴に含まれない．`metadata` は状態行の付加情報としてJSON互換でなければならない．状態，ID，結果等の予約キーは上書きできない．準備中に失敗した場合はprepare自身が資源を解放する．
- `handler(job)` は `job.arguments`，`job.private`，`job.id`，`job.executor`，`job.deadline`，`job.cancel_event` を利用できる．`job.check()` で協調的に期限・中止を確認する．`job.progress(state, stage, progress=...)` で進捗を発行する．結果を返すか，`job.complete(result, summary=..., commit=..., **metadata)` で明示的に完了する．任意の `commit` は結果の検証・中止と期限の最終確認後，状態遷移のロック内で短時間の資源公開を行うコールバック．後者の `summary` は旧状態行との互換用の任意JSONデータであり，基盤は結果を解釈しない．`cleanup(job)` は実行後および待機中の中止時に呼ばれる．
- `options` は `timeout`（実行開始時からの秒数），`group`，`policy`（`parallel` または `replace`）．同一グループの置換では旧ジョブに中止要求を発行する．`is_current` で遅延イベントを除外できる．タイムアウト・キャンセルは協調型であり，外部プロセスやサーバでの実行停止を強制しない．
- 任意の `store` は `save(rows)` を実装する．同梱の `JsonHistory` は上限付きJSONを原子的に保存する．保存対象を `project(row)` で選択できる．秘密情報を引数・結果・メタデータ・contextに入れないこと．保存失敗は `on_error` で通知できる．実行中ジョブを再起動後に再開する機能はない．
- アダプタとイベント受信側は短時間の処理にすること．状態遷移・通知の順序を保つため，コールバックはロック内で呼ばれる場合がある．コールバック内でジョブ終了を待たず，GUIではキューへ転送する．必要な場合，呼び出し側の `threading.RLock` を `lock=` で共有し，資源の公開と完了イベントを同じクリティカルセクションで行える．
- Pythonの依存関係を分離したライブラリであり，別プロセス実行，HTTP/MCPサーバ，外部イベント永続配信は含まない．
