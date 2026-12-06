# FusionVRM

AI・音声・モーションを融合する，VRMベースのデスクトップキャラクターシステムです．
PCの再生音声に連動した表情や身振り，リアルタイム音声対話，ユーザの指示に応じた身体動作，MCPによる外部制御に対応します．

## 1．セットアップ

Linux Mint（X11推奨），Python 3.12，Node.js 22（npmを含む）を想定しています．FusionVRM本体にCUDAやPyTorchは不要です．音声対話やモーション生成には別途APIサーバが必要です．

```bash
unzip FusionVRM-v0.8.1.zip
cd FusionVRM
sudo apt install -y python3-venv pulseaudio-utils libxcb-cursor0 libxcb-shape0 libportaudio2
bash setup.sh
source .venv/bin/activate
python main.py
```

`setup.sh` は仮想環境の作成，Python依存ライブラリの導入，レンダラーのビルド，Silero VADモデルの取得を行います．
VRMモデルとVRMAモーションは同梱せず，自動取得もしません．初回起動時には利用条件を確認した手持ちのVRMファイルを選択してください．選択をキャンセルすると終了します．次回からは保存したモデルを使用します．起動時に直接指定することもできます．

```bash
python main.py --model /path/to/character.vrm
```

VRMは右クリックメニューから変更でき，ドラッグ＆ドロップにも対応しています．`characters/` に配置したモデルはMCPから名前で選択できます．

## 2．基本操作

右クリックメニューまたはシステムトレイから動作モードを選択します．3種類のモードは排他的です．

| モード | 動作 |
|---|---|
| 音声連動モード | PCの再生音声からリップシンクを制御．AIモーション有効時には発話内容を解析して表情・身振りを生成 |
| リアルタイムチャットモード | マイクでAIと会話．音声の再生，リップシンク，発話による割り込み，動作指示に対応 |
| 待機モード | 通常の音声監視・音声対話を停止．キャラクター表示と待機動作を維持 |

「AIモーション」は動作モードとは独立したON/OFF設定です．OFFにしてもリップシンクや通常の待機動作は継続し，ユーザからの明示的な動作指示（API設定済みの場合），手動モーション，MCP制御は利用できます．

| マウス操作 | 機能 |
|---|---|
| 左ドラッグ | キャラクターの移動 |
| ホイール | 表示サイズの変更 |
| Ctrl＋ホイール | カメラ倍率の変更 |
| 中ドラッグ | 撮影角度の変更 |
| 中ボタンダブルクリック | 撮影角度を正面へ戻す |
| 右クリック | メニュー表示 |

待機中や会話中は，設定した撮影角度を中心にカメラが左右へ最大約6度ゆっくり揺れます．VRMA再生・姿勢復帰・マウスドラッグ中は揺れを滑らかに抑えます．モデルの姿勢や保存されたカメラ角度は変更しません．

X11では透明部分のクリックを背後へ透過します．完全クリック透過の切り替えはありません．Waylandなどでは部分透過や移動が制限される場合があります．

トレイアイコンのダブルクリックで表示・非表示を切り替えられます．非表示でも選択中のモードは継続します．終了するにはメニューの「終了」またはCtrl＋Qを使用します．

## 3．リアルタイムチャット

[OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway) のRealtime APIを利用します．ゲートウェイ側にSTT・LLM・TTSを含むRealtimeモデルを登録してください．

1. 「リアルタイムチャット設定…」を開きます．
2. 接続先（例 `wss://HOST:18765/v1/realtime`），RealtimeモデルID，APIキーを入力します．音声IDは空欄でゲートウェイ既定値を使用します．
3. システムプロンプト，マイク，スピーカーを設定し，「設定を保存」を押します．
4. メニューの「リアルタイムチャットモード」を選択するか，設定画面の「開始」を押します．

**設定画面を閉じても会話は継続します．** 「会話ログ…」から会話を確認できます．終了するには別の動作モードに切り替えるか，設定画面で「停止」を押してください．接続に失敗した場合は待機モードになります．起動時のチャットモード復元は設定で明示的に有効にした場合のみ行います（既定OFF）．

既定のシステムプロンプト：

> あなたの名前は「アイ」で親しみやすいキャラクターです．自然な日本語で簡潔に会話してください．回答の際は，感情を表す絵文字を使ってください．

### 音声処理とエコー対策

- sounddevice（PortAudio）で音声入出力を行い，ゲートウェイとは24kHz・PCM16・モノラルで通信します．
- WebRTC AEC3が既定で有効です．実際の出力音声を参照してエコーを除去し，AI発話中にもマイク入力を送信します．共通の16/32/48kHz形式が必要です．
- AEC3無効時には再生中のマイク送信を抑止する方式も選べます．この場合は発話中の割り込みができません．
- VADはゲートウェイ側で実行します．既定値は閾値0.5，発話開始160ms，発話前保持300ms，終了判定400msです．
- AEC遅延補正の既定値は0ms（PortAudioのタイムスタンプによる自動値）です．エコーが残る場合は実機で調整してください．

「音声デバイステスト」ではネットワーク接続なしでマイクとスピーカーを個別に確認できます．

### ユーザによる動作指示

後述するLLMとText-to-VRMAを設定すると，「右手を上げて」「お辞儀して」などの確定発話を解析し，明示的な動作指示を通常のAIモーションより優先します．音声対話とモーション生成は並行して実行します．「元に戻って」は生成を伴わず待機姿勢に復帰します．動作指示の判定精度は使用するLLMに依存します．

## 4．音声連動

「音声連動設定…」で監視するPC再生音声，Silero VAD，閾値，口パク感度などを設定します．既定ではPulseAudio/PipeWireのデフォルト出力のモニターを使用します．仮想音声デバイスを作成する必要はありません．

AIモーションを使わない場合，音声連動によるリップシンクだけなら外部APIは不要です．AIモーションとSTTを有効にするとPC音声の発話区間が設定したSTTへ送信されます．送信先と利用許諾を確認してください．

リップシンクテストは右クリックメニューから開けます．手動開閉，自動開閉，PCM16 WAV再生などに対応します．リアルタイムチャットとの競合を避けるため，テストは音声連動または待機モードで実行します．単独WAV再生テストには従来のQt Multimediaを使用します．

## 5．AIモーションとText-to-VRMA

「AIモーション設定…」から `config.toml` を開けます．設定ファイルの編集後は再起動してください．初めて設定する場合は `config.example.toml` をコピーします（既存ファイルは上書きしません）．

```bash
(umask 077; cp -n config.example.toml config.toml)
chmod 600 config.toml
```

| セクション | 設定内容 |
|---|---|
| `[autonomous]` | `enabled`，`emotion_enabled`，`motion_enabled`，解析・生成間隔，動作頻度 |
| `[stt]` | 音声連動モード用STTの接続先，モデル，APIキー |
| `[llm]` | 表情・身体動作・ユーザ動作指示の解析用LLMの接続先，モデル，APIキー |
| `[text_to_vrma]` | モーション生成サーバの接続先，APIキー，エンジン |
| `[expression]` | 表情の強度，フェード，持続時間 |

AIモーションの自動生成は `[autonomous] enabled = true`，`[llm] enabled = true` と有効なLLM設定が必要です．音声連動での解析にはSTTとVADも有効にします．身体モーションの自動生成を許可するには `motion_enabled = true`，表情には `emotion_enabled = true` を設定します．メニューの「AIモーション」で一時的なON/OFFを切り替えられます．解析・生成のログは「AIモーション設定…」から確認できます．

リアルタイムチャットの明示的な動作指示は，AIモーションのON/OFFとは独立し，`[llm]` の有効な設定と `[text_to_vrma] enabled = true` が必要です．自動表現にはリアルタイムAPIから受け取ったテキストを利用し，PC再生音の再認識は行いません．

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

接続先とAPIキーは実環境に合わせてください．リモート接続ではHTTPSを推奨します．「モーションテスト…」から手動生成・再生・保存も可能です．生成は1件ずつ実行します．古い指示の結果は破棄しますが，送信済みHTTPリクエストの強制中断には対応していません．生成されたVRMAの終了後は0.8秒かけて滑らかに待機姿勢へ戻ります．

`motion_frequency` は `low`，`normal`，`high` から選べます．`[llm] reasoning_effort` は `none`，`low`，`medium`，`high`，`auto`（接続先の既定値）を指定できます．

### VRMA素材

手持ちのVRMAは `motions/` に置きます．外部素材の取得機能はありません．素材がなくてもText-to-VRMAによる生成を利用できます．

自動生成結果は `[autonomous] disposable = true`（既定）で一時ファイルとして扱います．`false` にすると保存します．

## 6．MCP・外部PCM入力

「MCP設定…」から `config.toml` を開き，`[mcp] enabled = true` を設定して再起動します．接続先は `http://127.0.0.1:17869/mcp`（Streamable HTTP）です．認証なしのローカル接続専用です．LANやインターネットには公開しないでください．

| 主なツール | 機能 |
|---|---|
| `get_state`，`list_characters`，`load_character` | 状態確認・モデル選択 |
| `list_motions`，`search_motions` | モーション検索 |
| `play_motion`，`stop_motion`，`generate_motion` | モーション再生・停止・生成 |
| `set_expression`，`reset_expression` | 表情設定 |
| `look_at`，`gesture`，`set_scale`，`set_auto_motion` | 視線・仕草・表示・レンダラーの自動動作 |

`set_auto_motion` はレンダラーの待機動作制御であり，メニューのAIモーションとは別機能です．

外部WebSocket入力は `[websocket] enabled = true` を設定し，「音声連動設定…」で外部WebSocketを選択して使用します．`ws://127.0.0.1:17869/audio` へ24kHz PCM16 LEモノラルを実時間で送ります（推奨20ms / 960バイト）．この機能は音声連動モードのオプションです．待機・リアルタイムチャットモードでは外部PCMによる口パクは無効です．

## 7．設定の保存とアップデート

- `config.json`：モデル・表示位置・音声設定・動作モード・リアルタイムチャット設定（APIキー含む）．
- `config.toml`：STT・LLM・Text-to-VRMA・MCP等の接続設定．
- `text_motion.json`：手動モーション生成モードの設定．

APIキーはローカルファイルに平文で保存します．設定ファイルは外部に公開せず，Gitに登録しないでください．`config.json` は保存時に権限0600で作成します．環境変数 `VRM_REALTIME_API_KEY` は保存済みキーが空の場合に使用できます．

VRM-Bodyから更新する際は，本体を終了し，既存の `config.json`，`config.toml`，`text_motion.json`，`characters/`，`motions/` をバックアップしてください．新しいZIPを別の場所に展開し，その中身を既存のVRM-Bodyディレクトリへ上書きできます．名称変更のために既存ディレクトリを改名する必要はありません（仮想環境のパスを維持できます）．

```bash
cd ~/Desktop/VRM-Body
source .venv/bin/activate
pip install -r requirements.txt
npm run build
python main.py
```

既存の設定形式は維持します．旧版の完全透過・部分透過切り替え設定は使用せず，X11では部分透過を有効にします．

## 8．トラブルシューティング

| 症状 | 確認事項 |
|---|---|
| リアルタイムチャットに接続できない | WSS URL，モデルID，APIキー，ゲートウェイの起動状態 |
| マイク・スピーカーが動かない | 音声デバイステスト，`python -m sounddevice`，`libportaudio2` |
| AIの音声を拾う | AEC3の有効化，出力デバイス，遅延補正，音量 |
| PC音声に反応しない | 音声連動モード，`pactl info`，`pactl list short sources` |
| VADモデルがない | `python setup_vad.py` または音声連動設定の取得ボタン |
| 口が動かない | リップシンクテスト，VRMの `aa` 表情 |
| AIモーションが動かない | `config.toml` のLLM・STT・Text-to-VRMA設定とログ |
| 描画・起動エラー | `npm run build`，QtのX11依存ライブラリ，X11セッション |

音声処理なしで切り分けるには `python -X faulthandler main.py --no-monitor` を使用できます．

## 9．ライセンス

FusionVRMのソースコードはMITライセンス（[LICENSE](LICENSE)）です．第三者の依存ライブラリにはそれぞれのライセンスが適用されます（[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）．

キャラクターモデルやモーション素材は同梱・自動取得しません．使用するVRM・VRMAおよび外部AIサーバの利用条件は各自で確認してください．音声連動用のSilero VAD v6.2.1（MIT）のみ，セットアップ時または明示的な取得操作でライセンス文書とともに取得します．

FusionVRMは開発中のソフトウェアです．OS・音声機器・VRMモデルによって動作が異なります．
