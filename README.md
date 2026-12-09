<p align="center">
  <img src="src/fusionvrm/resources/assets/fusionvrm.png" width="112" alt="FusionVRM icon">
</p>

# FusionVRM

FusionVRMは，VRMキャラクターをデスクトップ上に表示し，AIとのリアルタイム音声対話，表情や身体動作，Webコンテンツの表示を実現するオープンソースのデスクトップキャラクターシステムです．

外部AIサーバと連携することで，キャラクターごとに性格や声を設定したり，会話に合わせたモーションを生成したりできます．AIサーバを用意せず，VRMビューアやPC音声に連動するデスクトップキャラクターとして利用することもできます．

**対応環境：Linux / X11，Python 3.11以上（3.12推奨）**．

[インストール](#インストールlinux-mint--ubuntu) ｜ [初回起動](#3初回起動の準備新規利用者) ｜ [音声対話とテスト](#音声対話の設定と確認) ｜ [開発者向け](#開発者向け) ｜ [ドキュメント](#ドキュメント)

右クリックメニューまたはシステムトレイメニューの「FusionVRMについて…」から，バージョン，TAKAGO_LAB，GitHub，ライセンス情報を確認できます．会話中も開ける非モーダルダイアログです．

## デモ動画

[FusionVRMの動画を見る（YouTube）](https://www.youtube.com/watch?v=Lx7I9qF3LtU)

## 主な機能

- **キャラクター管理**：複数のVRMモデル，性格，話し方，音声を登録し，メニューから切り替え．
- **リアルタイム音声対話**：OpenAI互換Realtime APIを利用した会話，リップシンク，WebRTC AEC3によるエコー除去（PC再生音のモニター参照に対応）．
- **テキスト対話**：キャラクターの左ダブルクリックまたは右クリックメニューの「テキスト対話…」から入力し，音声対話と同じRealtimeセッションで音声回答を受け取れます．
- **登録話者音声抽出**：VoxLock（INT8・CPU）により登録した話者の音声を抽出．
- **音声入力テスト**：マイク，AEC3，VoxLock，ローカルVADの比較・試聴・WAV保存．
- **PC音声連動**：PCの再生音声に合わせたリップシンクと，発話内容に応じた表情・身体動作．
- **AIモーション**：Text-to-VRMAによる自然言語からの身体動作の毎回新規生成．登録済みVRMAは手動で再生可能．
- **デスクトップ描画**：X11環境で全モニターを覆う単一の透明な描画空間を利用し，モニター間を移動できるキャラクター表示．
- **自然な頭上ステータス**：発声検出時は「聴いています」，発声終了後は「音声を認識中」を即時表示．思考中は「うーん」「えーと」などをランダムに表示し，通常の待機動作を維持．
- **処理状況表示**：Realtime Chatの応答待ちやツール処理中に頭上の状態（キャラクターにカーソルを重ねると受信文字数），トレイの点滅で処理状況を表示．応答生成をキャラクター下部の停止ボタンやメニューから中断可能．
- **ボード表示**：半透明・フレーム切り替え可能なボード上にWebページ，HTML，画像，動画，JavaScriptコンテンツを表示．ローカルのKiwixなどへのアクセス時もOSのプロキシ除外設定を参照．
- **画像・動画生成（開発版）**：キャラクターへの素材ドロップ，静止画生成・編集，動画生成を非同期に実行．WebP・WebMで保存し，完了を能動通知・ボード表示．[利用ガイド](docs/user/media.md)．
- **Realtime Function Calling**：会話用LLMからローカルのボード・身体動作・表情を操作（対応サーバが必要，既定OFF）．修正可能なツールエラーでは最大2回の再試行を促し，失敗が続く場合は短い音声応答を要求．
- **MCPによる外部制御**：外部アプリケーションやLLMから表情，身体動作，ボードなどを操作．
- **カメラ・画像入力（開発版）**：カメラ・画像・クリップボード・画面入力と，必要時のAI撮影．カメラ取得は別プロセス（UNIXドメインソケット），カメラ画像は一時的な会話情報として管理します．[使い方](docs/user/vision.md)．

## 動作環境

Linux Mint（X11推奨），Python 3.12推奨（3.11以上）を想定しています．FusionVRM本体にCUDAやPyTorchは不要です．会話LLM，STT，TTS，モーション生成は別途用意するAPIサーバで実行します．VoxLockとローカルSilero VADはCPUで実行します．

### 必要な外部サービス

利用する機能に応じてAPIサーバを用意してください．すべてのサーバを揃える必要はありません．

| 機能 | 必要な外部AIサービス |
|---|---|
| VRM表示・待機動作 | 不要 |
| PC音声連動リップシンク | 不要 |
| 登録済みVRMAの手動再生 | 不要 |
| ボード表示 | 不要 |
| リアルタイム音声対話・テキスト会話テスト | Realtime API |
| AIによる表情・身体動作の判断 | LLM API |
| PC再生音声の発話内容解析 | STT API |
| 新規モーション生成 | Text-to-VRMA API |
| 画像・動画生成 | OpenAI互換Images / Videos API（動画変換はFFmpeg） |

Realtime API側には音声認識（STT），LLM，音声合成（TTS）を含む対話環境が必要です．ボードで外部Webサイトを表示する場合はネットワーク接続が必要です．

## インストール（Linux Mint / Ubuntu）

一般利用者はNode.js・npmやPython仮想環境の手動作成は不要です．ビルド済みレンダラーが登録されたGitHubリポジトリから導入します．

### 1．初回のみ：OSの依存ライブラリ

```bash
sudo apt-get update
sudo apt-get install -y pipx git python3-venv pulseaudio-utils \
    libportaudio2 libxcb-cursor0 libxcb-shape0 libxcb-xinerama0 \
    libxcb-xinput0 libxkbcommon-x11-0 libegl1 libgl1 libopengl0
pipx ensurepath
```

端末を開き直してください．

### 2．FusionVRMの導入

```bash
pipx install git+https://github.com/takago/FusionVRM.git
fusionvrm --install-desktop
```

### 3．初回起動の準備（新規利用者）

VRMアバターは同梱されていません．手持ちの `.vrm` ファイルを用意してください．初期設定と保存用フォルダは次のコマンドで作成できます（既存の設定は上書きしません）．

```bash
fusionvrm --init
fusionvrm --paths
xdg-open ~/.local/share/fusionvrm/characters/
```

開いたフォルダにVRMファイルをコピーしてください．例えばダウンロードした `avatar.vrm` を利用する場合は，次のようにします（実際のファイル名に読み替えてください）．

```bash
cp ~/Downloads/avatar.vrm ~/.local/share/fusionvrm/characters/
```

既存の別のフォルダにあるVRMを直接選択することもできます．ファイルは自動コピーされないため，選択後に移動・削除しないでください．

旧版から移行する場合は，旧版を終了してバックアップを取り，初期化やGUI起動より先に次を実行してください（旧版の実際のパスに読み替えます）．

```bash
fusionvrm --migrate /path/to/old/FusionVRM
```

### 4．起動と基本操作

Linuxのアプリケーションメニューで **FusionVRM** を検索し，アイコンをクリックしてください．端末からも起動できます．

```bash
fusionvrm
```

初回はVRM選択画面が開きます．用意したVRMを選択するとデスクトップに表示されます．次回は保存されたモデルを使用します．AIサーバを用意していなくても，待機モードで表示や移動を試せます．端末から `fusionvrm --no-monitor` で起動すると，音声監視を停止した状態で開始します．

| 操作 | 方法 |
|---|---|
| 移動 | キャラクターを左ドラッグ |
| サイズ変更 | マウスホイール |
| 設定・終了 | キャラクターまたはトレイアイコンを右クリック |
| 表示・非表示 | トレイアイコンを左クリック |
| アバターの追加 | メニューの「キャラクター」→「キャラクター管理…」 |

## 音声対話の設定と確認

対応するRealtime APIサーバを用意し，「設定」→「リアルタイムチャット設定…」で接続先，モデルID，APIキー，マイク・スピーカーを設定します．キャラクター管理でVoice IDや性格を設定し，「リアルタイムチャットモード」に切り替えます．[OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway) を接続先として利用できます．詳しくは [音声対話ガイド](docs/user/realtime.md) を参照してください．VADモデルが必要な場合は `fusionvrm --download-vad` で取得できます．

### 音声処理の設定

通常の会話では，マイク → AEC3 → VoxLock（任意）→ Realtime API → サーバ側VAD・STT → LLM・TTS の順で処理します．AEC3とVoxLockは独立した設定です．

| 設定 | 初期値・用途 |
|---|---|
| WebRTC AEC3 | ON．再生音の回り込みを抑制 |
| PC再生音もエコー除去する | ON．選択した出力のモニターを参照 |
| VoxLock | OFF．録音・登録してから有効化 |
| VAD閾値 / 発話開始 / 発話前保持 / 発話終了 | 0.5 / 160ms / 300ms / 400ms |
| Function Calling | OFF．身体・ボード・カメラ等の操作を許可する場合にON |

### VoxLock（登録話者音声抽出）

1. Realtime Chatを停止し，「リアルタイムチャット設定…」を開きます．
2. YouTube等の再生を止め，静かな場所で「5秒録音・登録」を押して話します．
3. 「VoxLock（登録話者のみ抽出）」をONにし，保存して再接続します．

標準はINT8・CPUです．開発用 `setup.sh` はモデルを事前取得します．手動取得は `.venv/bin/voxlock download`，pipx版は `~/.local/share/pipx/venvs/fusionvrm/bin/voxlock download`（既定のpipx配置先の場合）で実行できます．実際のpipx環境は `pipx list` で確認してください．登録音声はローカルに保存し，Gatewayへ登録音声そのものは送信しません．登録削除で消去できます．話者抽出は本人認証ではなく，別の話者の声が残る場合もあります．障害時に未処理音声へ勝手に切り替えることはありません．

### 音声入力テスト

「テスト」→「音声入力テスト…」を開き，最大30秒間の音声を録音します．Gatewayへの接続は不要です．各段階の波形・音量・発話区間・推論時間を確認し，個別に試聴・WAV保存できます．例えば発話の最初の音が認識されない場合，マイク入力とAEC3後・VoxLock後を聴き比べます．ローカルSilero VADはGateway側の判定と同一ではありません．再テストは録音済みのAEC3出力を使用し，AEC3を再計算しません．

### 会話が不安定な場合

| 症状 | 確認方法 |
|---|---|
| 発話が欠ける | 音声入力テストで各段階を比較．VAD閾値・発話前保持を確認 |
| YouTubeの音を認識する | PC再生音参照の設定・出力先・AEC3参照一致率を確認．必要ならVoxLockを有効化 |
| AIが無言になる | 会話ログとFunction Callingモニターを確認．中断して再度話しかける |
| モーション生成失敗 | Text-to-VRMA接続先とサーバログを確認 |
| 起動・ビルド失敗 | `fusionvrm --doctor`，[トラブルシューティング](docs/user/troubleshooting.md) |

v0.14.9ではマイク側のAEC3・VoxLock・送信準備を専用スレッドで処理し，応答タイムアウトからの復旧，作業前音声の再生待ち失敗時の接続維持，明示的モーション優先を改善しました．詳細は [変更内容](BUILD_STATUS.md) を参照してください．

## 設定メニュー

右クリックまたはトレイメニューから設定します．基本設定にTOMLの手動編集は不要です．

| メニュー | 内容 | 反映時期 |
|---|---|---|
| キャラクター設定 | VRM・名前・Voice ID・性格 | 保存時 |
| 表示設定 | 表示範囲・位置リセット | 即時 |
| LLM・STT設定 | API URL・キー・モデル一覧取得・自律動作・MCP等 | 再起動 |
| Text-to-VRMA設定 | API URL・キー・エンジン・生成条件 | 再起動 |
| 音声連動設定 | PC再生音連動 | 従来どおり |
| リアルタイムチャット設定 | Realtime接続・AEC3・VoxLock・VAD | 再接続 |
| 能動通知設定 | 通知API・キーの表示／コピー／再生成・割り込み | 再接続 |
| カメラ設定 | デバイス・撮影音・AI撮影許可 | 即時 |
| 画像・動画生成設定 | API・モデル・保存先・同時実行数・通知 | ツール有効化は再接続，新規タスクは保存後 |

LLM/STTのモデル一覧取得は `/models` の接続確認を兼ねます．推論そのものの確認ではありません．Text-to-VRMAは設定保存・再起動後に「テスト」→「モーションテスト…」で生成を確認できます．モーション登録一覧やDescription管理は廃止し，VRMAのファイル保存・手動再生は残しています．能動通知の試験は「テスト」→「能動通知テスト…」から行います．

VRMは初回選択・キャラクター登録・ドラッグ＆ドロップ時に専用フォルダへコピーします．既存の外部VRM参照も読み取れるものは初回起動時に取り込みます．同名で内容が異なるファイルは別名にし，元ファイルや既存の素材は削除しません．

## 画像・動画生成（v0.16.6）

動画プレーヤーの操作部は統一SVGアイコンとボードに合わせた淡い半透明の操作パネルを使用します．リピート有効時は淡い青緑で表示します．

「設定」→「画像・動画生成設定…」で機能を有効にし，対応モデルを指定します．Realtime ChatのFunction Callingを有効にして再接続してください．VRMの身体に画像をドロップしてから「この画像を編集して」「この画像を動画にして」と指示できます．通常の対話は継続し，完了時に通知します．動画変換には `sudo apt install ffmpeg` が必要です．保存先の `generated/images/` と `generated/videos/` は起動時に作成します（保存先の変更にも対応）．画像・動画は生成APIから返されたURLを優先して取得し，信頼するAPIが返した別オリジンのURLにも対応します．生成物はフォルダアイコンから，作業は「作業中：N件」または「作業・生成物…」から確認できます．通常の編集・画像からの動画化は現在のボードを優先し，過去の画像は明示指定します．生成方式ごとにプロンプト生成ガイドを選べます．ガイド管理で新規作成・編集・複製が可能です．変更後はRealtime Chatを再接続してください．詳細・制約は[画像・動画生成ガイド](docs/user/media.md)を参照してください．

## 設定・アバターの保存場所

| 保存先（XDG既定値） | 内容 |
|---|---|
| `~/.config/fusionvrm/config.json` | 全般・LLM/STT・モーション・キャラクター・Realtime API設定 |
| `~/.config/fusionvrm/board.ini` | ボード設定 |
| `~/.local/share/fusionvrm/characters/` | 登録VRMのコピー先 |
| `~/.local/share/fusionvrm/motions/` | VRMAモーション |
| `~/.local/share/fusionvrm/models/` | VADモデル等 |
| `~/.local/share/fusionvrm/voice/enrollment.wav` | VoxLock登録音声（個人情報として管理） |
| `~/.cache/fusionvrm/` | キャッシュ |
| `~/.local/state/fusionvrm/` | 状態保存用 |

`--init` はフォルダと `config.json` を作成します．旧TOMLは初回にJSONへ統合し，移行前のファイルを `.pre-v0153.bak` として保存します．旧TOMLは削除せず，以後は参照しません．XDG環境変数を変更している場合は `fusionvrm --paths` で実際の場所を確認してください．APIキーを含む設定ファイルは公開しないでください．

起動できない場合は `fusionvrm --doctor` で依存関係を確認し，[トラブルシューティング](docs/user/troubleshooting.md) を参照してください．

## 更新・アンインストール

```bash
# 更新
pipx upgrade fusionvrm
# アイコンを更新する場合（v0.13.6への更新時など）
fusionvrm --install-desktop

# アンインストールする場合（メニュー登録を先に解除）
fusionvrm --uninstall-desktop
pipx uninstall fusionvrm
```

設定やVRM・VRMAは削除されません．メニュー登録は任意で，管理者権限は不要です．

## 開発者向け

一般利用者向けのpipx導入とは異なり，開発にはNode.jsとnpmが必要です（Node.js 22推奨）．

```bash
git clone https://github.com/takago/FusionVRM.git
cd FusionVRM
./setup.sh
source .venv/bin/activate
python main.py
```

`setup.sh` はPython依存関係，VoxLock標準モデル，npm依存関係，レンダラー，ローカルVADモデルを準備します．VAD取得を省く場合は `./setup.sh --no-vad` を利用できます．

ソースを変更し，動作確認が済んだら次を実行します．

```bash
./build.sh && pipx install --force .
git add -A
git add -f package-lock.json src/fusionvrm/resources/dist/
git status
```

`build.sh` はレンダラーとPython wheelを生成します．npmのオプション依存関係に関する不整合を避けるため `npm install --include=optional` を使用しています．GitHubからpipxで導入できるよう，`package-lock.json` とビルド済みレンダラーを必ずコミットしてください．ソースZIPにはこれらを含まない場合があります．詳しくは [開発環境の構築](docs/development/setup.md) と [テスト・配布](docs/development/release.md) を参照してください．

## ドキュメント

- [利用者向け](docs/user/README.md)：インストール，設定，音声対話，ボード，モーション，MCP，画像・動画生成，実践例．
- [開発者向け](docs/development/README.md)：開発環境，内部構成，ビルド，テスト，リリース．

## ライセンス

MITライセンス（[LICENSE](LICENSE)）．第三者ライブラリ・モデルの条件は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) を参照してください．VRM・VRMA素材は同梱しません．


## キャラクターの操作アイコン（v0.15.5）

キャラクターの身体にカーソルを重ねると，下部の固定位置に耳・カメラ・■・フォルダを表示します．アイコンへ移動できるよう約1秒の猶予を設けます．作業中の件数は常時表示します．耳とカメラは緑（有効）／灰色の斜線（無効・利用不可）の2状態です．未接続時に耳をクリックするとRealtime Chatを開始し，接続済みなら音声入力だけを切り替えます．ミュート中もRealtime接続，AIの音声出力，能動通知は継続します．音声デバイスは開いたまま入力を無音化し，未送信音声を破棄して `input_audio_buffer.clear` を送信します．既にサーバに送信・確定した音声を取り消す機能ではありません．再接続時は入力有効に戻ります．

カメラは「設定」→「カメラ設定…」で起動すると，AIによる撮影も自動的に許可されます．停止時は許可を解除します．カメラアイコンでカメラを直接開始・停止します．開始するとAI撮影を許可し，停止すると許可を解除します．カメラ設定でデバイスを選択できます．撮影中・画像受付待ち・接続中は頭上表示またはツールチップで確認できます．■は応答の生成・発声・ツール処理中は赤，待機中は灰色で操作不可です．受信文字数はキャラクターの描画領域にカーソルを重ねた場合に頭上に表示します．

## 能動通知（試験機能）

「設定」→「能動通知設定…」の「能動通知を有効にする」をONにして接続すると，FusionVRMが外部プログラムからのイベントを受け付け，空き時間にAIから音声で通知します．初期値はOFFです．Gateway側には標準Realtime APIの `response.create`（応答単位の `instructions`，`output_modalities`，`tool_choice`），手動応答制御（`server_vad.create_response=false`）への対応が必要です．Criticalによる中断は別途許可し，`response.cancel` と `conversation.item.truncate` にも対応したGatewayを使用してください．

通知APIの待ち受けは既定で `127.0.0.1` です．信頼できるLANから通知を受ける場合は設定で `0.0.0.0` を選択できます．APIキー認証は必須で，HTTPは暗号化されません．

通知の受信・保留・処理中・発声中は頭上に表示します．「能動通知履歴…」で起動中の直近100ログ行を確認できます（永続保存なし）．Gatewayから返るエラー詳細は会話ログに表示します．

詳しい設定，curlの例，優先度，制約は [能動通知ガイド](docs/user/proactive.md) を参照してください．カメラの自律観察は未実装です．独立した画像分析用の内部クライアントを用意していますが，通常の会話への自動接続は次の段階です．
