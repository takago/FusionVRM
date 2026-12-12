# AIモーションとText-to-VRMA

「設定」→「LLM・STT設定…」「Text-to-VRMA設定…」から編集します．保存後は再起動してください．JSONを直接編集することもできます．初めて設定する場合は `fusionvrm --init` を実行します（既存ファイルは上書きしません）．

```bash
fusionvrm --init
```

| セクション | 設定内容 |
|---|---|
| `[autonomous]` | `enabled`，`emotion_enabled`，`motion_enabled`，解析・生成間隔，動作頻度 |
| `[stt]` | 音声連動モード用STTの接続先，モデル，APIキー |
| `[llm]` | 表情・身体動作・ユーザ動作指示の解析用LLMの接続先，モデル，APIキー |
| `[text_to_vrma]` | モーション生成サーバの接続先，APIキー，エンジン |
| `[expression]` | 表情の強度，フェード，持続時間 |

AIモーションの自動生成は `[autonomous] enabled = true`，`[llm] enabled = true` と有効なLLM設定が必要です．音声連動での解析にはSTTとVADも有効にします．身体モーションの自動生成を許可するには `motion_enabled = true`，表情には `emotion_enabled = true` を設定します．メニューの「AIモーション」で一時的なON/OFFを切り替えられます．解析・生成のログは右クリックメニューまたはトレイメニューの「ログ…」の「モーション」タブから直接確認できます．STT（リアルタイムチャットのユーザ認識結果を含む），LLM判定，モーション生成・再生などを時刻付きで表示します．直近100行を保持し，モニターを閉じても処理は継続します．ログ収集を止めるには `config.json` の `debug.enabled` を false を設定して再起動してください．

リアルタイムチャットの明示的な動作指示は，AIモーションのON/OFFとは独立し，`[llm]` の有効な設定が必要です．生成サーバが無効な場合は動作を生成しません．自動表現にはリアルタイムAPIから受け取ったテキストを利用し，PC再生音の再認識は行いません．

### Text-to-VRMAの設定例（ARDY）

[Text-to-VRMA（姿勢制約対応Fork）](https://github.com/takago/text-to-vrma) を推奨します．Docker Composeによる導入手順はリンク先のREADMEを参照してください．Text-to-VRMAとARDYが一緒に起動するため，ARDYを別途起動する必要はありません．

サーバ起動後，以下のように設定します．

```json
{
  "text_to_vrma": {
    "enabled": true,
    "url": "http://127.0.0.1:8787/v1/motions",
    "api_key": "",
    "engine": "ardy",
    "planner": "none",
    "duration": 3.0,
    "use_jev": false,
    "timeout": 120,
    "pose_conditioning": true,
    "idle_return": true,
    "idle_return_delay": 10
  }
}
```
既存の `config.json` の該当セクションを更新する例です．他の項目は維持してください．

接続先とAPIキーは実環境に合わせてください．リモート接続ではHTTPSを推奨します．「テスト」→「モーションテスト…」から手動生成・再生・保存も可能です．生成は1件ずつ実行します．古い指示の結果は破棄しますが，送信済みHTTPリクエストの強制中断には対応していません．ARDYの姿勢指定・自動復帰を有効にすると，終了姿勢を保持し，既定では10秒後に現在姿勢から立位への6秒のモーションを生成します．旧サーバでは姿勢指定と自動復帰をOFFにしてください．

`motion_frequency` は `low`，`normal`，`high` から選べます．`[llm] reasoning_effort` は `none`，`low`，`medium`，`high`，`auto`（接続先の既定値）を指定できます．

### モーションテスト

VRMAのファイル選択・再生とText-to-VRMAによる生成・保存・再再生を同じ画面で利用できます．再生速度，ループ再生，VRM標準表情のテストにも対応します．生成結果の保存は任意です．お気に入りや分類の管理，固定の仕草，保存済み素材の削除機能はありません．自動表現はVRM標準表情とText-to-VRMAを利用します．生成APIが無効な場合はAIによる動作生成を省略します．

### VRMA素材

手持ちのVRMAは `~/.local/share/fusionvrm/motions/` に置きます．外部素材の取得機能はありません．素材がなくてもText-to-VRMAによる生成を利用できます．

AIによる身体動作は常に新規生成し，一時ファイルとして扱います．生成失敗時は登録済みモーションに切り替えず，次の動作要求で新規生成を試みます．旧 `generate_motion` 設定は無視します．登録済みVRMAはモーションテストから手動再生できます．

モーションテストでは生成・再生後に「保存…」から任意のVRMAファイルへ保存できます．登録一覧・Description管理は廃止しました．既存VRMAはファイル選択で再生でき，削除しません．

[オリジナルのText-to-VRMA](https://github.com/Kirakun0328/text-to-vrma) とNVIDIA ARDYの開発者の皆様に感謝します．

[READMEへ戻る](../../README.md)
