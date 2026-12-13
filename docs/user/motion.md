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
    "idle_return_delay": 7,
    "idle_return_standing_prompt": "A person is standing in a relaxed posture.",
    "idle_return_other_prompt": "A person naturally gets up.",
    "idle_return_standing_duration": 3.0,
    "idle_return_other_duration": 3.0
  }
}
```
既存の `config.json` の該当セクションを更新する例です．他の項目は維持してください．

接続先とAPIキーは実環境に合わせてください．リモート接続ではHTTPSを推奨します．「テスト」→「モーションテスト…」から手動生成・再生・保存も可能です．生成は1件ずつ実行します．古い指示の結果は破棄しますが，送信済みHTTPリクエストの強制中断には対応していません．ARDYの姿勢指定・自動復帰を有効にすると，終了姿勢を保持し，既定では通常モーションの正常終了から7秒後に，現在姿勢を始点とする3秒の復元モーションを一度だけ生成します．操作・歩行・優先動作中は延期または見送ります．旧サーバでは姿勢指定と自動復帰をOFFにしてください．

### 連続モーション（v0.26.0，ARDY）

改良版 [Text-to-VRMA](https://github.com/takago/text-to-vrma) の `segments` / `continuous` に対応します．複数の動作を個別のVRMAへ分割せず，1回のリクエストで1本の連続VRMAを生成します．従来の単一 `prompt` 形式も変更していません．連続生成には新API対応サーバと `engine: ardy` が必要です．

Realtimeの `generate_motion` Function Calling の例：

```json
{
  "continuous": true,
  "segments": [
    {"text": "Walk forward", "duration": 3},
    {"text": "Wave the right hand", "duration": 2},
    {"text": "Bow politely", "duration": 2}
  ]
}
```

上位の `duration` は指定せず，各区間に1～10秒を指定します．FusionVRM側の入力保護として最大16区間・合計60秒としています（サーバ側の上限は別途適用されます）．現在姿勢の `initialPose` を既存設定に従い送信し，復元は1本のVRMA全体の再生終了後に処理します．

「テスト → モーションテスト…」で「連続モーション（自然言語／ARDY）」をONにし，日本語または英語で動作を入力して「生成して再生」を押します．

例：3秒前に歩いて，右手を2秒振り，最後にお辞儀する．

設定済みのLLM（`llm` の接続設定）で動作と秒数を解析し，画面に解析結果を表示してから `segments` として生成APIへ送ります．時間指定のない動作は秒数欄を目安に補います．開発者向けのJSON直接入力も引き続き利用できます．LLM未設定や不正応答は日本語のエラーになります．

生成済みの `.vrma` はVRMキャラクターの身体上にドロップして，生成物フォルダの `motions/` にコピーして再生できます．ステージモード・デスクトップモードの双方に対応し，ファイル選択による再生も維持します．

### 姿勢復元設定（v0.24.3以降）

「設定」→「姿勢復元設定…」で自動復元の有効・無効，待機時間，立位・非立位それぞれのプロンプトとモーション時間（1～10秒）を変更できます．腰の高さが基準の80％以上で，腰から首への方向が鉛直から30度以内なら立位と判定します．判定不可の場合は生成を見送ります．復元は `initialPose` のみ送信し，終点姿勢はARDYに任せます．

「姿勢判定テスト」で現在の判定と編集中のプロンプトを確認できます．v0.24.4以降は設定画面を開いたままVRMを操作でき，姿勢取得中も画面を操作できます．「適用」で保存し，「今すぐ復元（保存済み設定）」で試してください．復元設定の変更は再起動不要です．既に保存されている待機時間は維持します．新しい既定値にするには「初期値に戻す」→「適用」を選びます．接続設定の変更は従来どおり再起動が必要です．

`motion_frequency` は `low`，`normal`，`high` から選べます．`[llm] reasoning_effort` は `none`，`low`，`medium`，`high`，`auto`（接続先の既定値）を指定できます．

### モーションテスト

VRMAのファイル選択・再生とText-to-VRMAによる生成・保存・再再生を同じ画面で利用できます．再生速度，ループ再生，VRM標準表情のテストにも対応します．生成結果の保存は任意です．お気に入りや分類の管理，固定の仕草，保存済み素材の削除機能はありません．自動表現はVRM標準表情とText-to-VRMAを利用します．生成APIが無効な場合はAIによる動作生成を省略します．

### VRMA素材

手持ちのVRMAは `~/.local/share/fusionvrm/motions/` に置きます．外部素材の取得機能はありません．素材がなくてもText-to-VRMAによる生成を利用できます．

AIによる身体動作は常に新規生成し，一時ファイルとして扱います．生成失敗時は登録済みモーションに切り替えず，次の動作要求で新規生成を試みます．旧 `generate_motion` 設定は無視します．登録済みVRMAはモーションテストから手動再生できます．

モーションテストでは生成・再生後に「保存…」から任意のVRMAファイルへ保存できます．登録一覧・Description管理は廃止しました．既存VRMAはファイル選択で再生でき，削除しません．

[オリジナルのText-to-VRMA](https://github.com/Kirakun0328/text-to-vrma) とNVIDIA ARDYの開発者の皆様に感謝します．

[READMEへ戻る](../../README.md)
