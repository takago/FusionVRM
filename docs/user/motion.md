# AIモーションとText-to-VRMA

`~/.config/fusionvrm/config.toml` を直接編集します．設定ファイルの編集後は再起動してください．初めて設定する場合は `fusionvrm --init` を実行します（既存ファイルは上書きしません）．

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

AIモーションの自動生成は `[autonomous] enabled = true`，`[llm] enabled = true` と有効なLLM設定が必要です．音声連動での解析にはSTTとVADも有効にします．身体モーションの自動生成を許可するには `motion_enabled = true`，表情には `emotion_enabled = true` を設定します．メニューの「AIモーション」で一時的なON/OFFを切り替えられます．解析・生成のログは右クリックメニューまたはトレイメニューの「AIモーションモニター…」から直接確認できます．STT（リアルタイムチャットのユーザ認識結果を含む），LLM判定，モーション生成・再生などを時刻付きで表示します．直近100行を保持し，モニターを閉じても処理は継続します．ログ収集を止めるには `~/.config/fusionvrm/config.toml` の `[debug] enabled = false` を設定して再起動してください．

リアルタイムチャットの明示的な動作指示は，AIモーションのON/OFFとは独立し，`[llm]` の有効な設定が必要です．生成サーバが無効な場合も登録済みモーションを選択できます．自動表現にはリアルタイムAPIから受け取ったテキストを利用し，PC再生音の再認識は行いません．

### Text-to-VRMAの設定例（ARDY）

外部の [Text-to-VRMA](https://github.com/Kirakun0328/text-to-vrma) サーバを起動し，以下のように設定します．

```toml
[text_to_vrma]
enabled = true
url = "http://127.0.0.1:8787/v1/motions"
api_key = ""
engine = "ardy"
planner = "none"
duration = 3.0
use_jev = false
timeout = 120
```

接続先とAPIキーは実環境に合わせてください．リモート接続ではHTTPSを推奨します．「テスト」→「モーションテスト…」から手動生成・再生・保存も可能です．生成は1件ずつ実行します．古い指示の結果は破棄しますが，送信済みHTTPリクエストの強制中断には対応していません．生成されたVRMAの終了後は0.8秒かけて滑らかに待機姿勢へ戻ります．

`motion_frequency` は `low`，`normal`，`high` から選べます．`[llm] reasoning_effort` は `none`，`low`，`medium`，`high`，`auto`（接続先の既定値）を指定できます．

### モーションテスト

保存済みVRMAの検索・再生・ファイル選択とText-to-VRMAによる生成・保存・再再生を同じ画面で利用できます．再生速度，ループ再生，VRM標準表情のテストにも対応します．生成結果の保存は任意です．お気に入りや分類の管理，固定の仕草，保存済み素材の削除機能はありません．自動表現はVRM標準表情とText-to-VRMAを利用します．生成APIが無効な場合は登録済みモーションから選択します．

### VRMA素材

手持ちのVRMAは `~/.local/share/fusionvrm/motions/` に置きます．外部素材の取得機能はありません．素材がなくてもText-to-VRMAによる生成を利用できます．

通常は新規生成し，一時ファイルとして扱います．メニューの「モーションを毎回生成する」をOFFにすると登録済みモーションのみを利用します．設定は `config.json` に保存され，初期値は `[autonomous] generate_motion = true` です．旧 `motion_cache` と `disposable` は自動生成の方式には使用しません．生成に失敗した場合も登録済みモーションから選択し，30秒以降の次の動作要求で生成を再試行します．適切な候補がなければ身体動作を省略します．一覧は登録済み選択時のみ制御用LLMに渡します．

モーションテストでは生成・再生後に「保存…」を選択できます．保存先は `~/.local/share/fusionvrm/motions/generated/` です．ファイル名とDescriptionを指定し，生成プロンプト・要求時間とともにJSONへ保存します．Descriptionは制御用LLMで提案し，失敗時は生成プロンプトを初期値にします．実際の動きを確認して編集してください．説明編集とフォルダを開く機能も利用できます．

[READMEへ戻る](README.md)
