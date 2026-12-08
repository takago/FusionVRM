<p align="center">
  <img src="src/fusionvrm/resources/assets/fusionvrm.png" width="112" alt="FusionVRM icon">
</p>

# FusionVRM

FusionVRMは，VRMキャラクターをデスクトップ上に表示し，AIとのリアルタイム音声対話，表情や身体動作，Webコンテンツの表示を実現するオープンソースのデスクトップキャラクターシステムです．

外部AIサーバと連携することで，キャラクターごとに性格や声を設定したり，会話に合わせたモーションを生成したりできます．AIサーバを用意せず，VRMビューアやPC音声に連動するデスクトップキャラクターとして利用することもできます．

## デモ動画

[FusionVRMの動画を見る（YouTube）](https://www.youtube.com/watch?v=Lx7I9qF3LtU)

## 主な機能

- **キャラクター管理**：複数のVRMモデル，性格，話し方，音声を登録し，メニューから切り替え．
- **リアルタイム音声対話**：OpenAI互換Realtime APIを利用した会話，リップシンク，WebRTC AEC3によるエコー除去（PC再生音のモニター参照に対応）．
- **PC音声連動**：PCの再生音声に合わせたリップシンクと，発話内容に応じた表情・身体動作．
- **AIモーション**：Text-to-VRMAによる自然言語からの身体動作の毎回新規生成．登録済みVRMAは手動で再生可能．
- **デスクトップ描画**：X11環境で全モニターを覆う単一の透明な描画空間を利用し，モニター間を移動できるキャラクター表示．
- **自然な頭上ステータス**：発声検出時は「聴いています」，発声終了後は「音声を認識中」を即時表示．思考中は「うーん」「えーと」などをランダムに表示し，通常の待機動作を維持．
- **処理状況表示**：Realtime Chatの応答待ちやツール処理中に頭上の状態，下部の受信文字数，トレイの点滅で処理状況を表示．応答生成をキャラクター下部の停止ボタンやメニューから中断可能．
- **ボード表示**：半透明・フレーム切り替え可能なボード上にWebページ，HTML，画像，動画，JavaScriptコンテンツを表示．ローカルのKiwixなどへのアクセス時もOSのプロキシ除外設定を参照．
- **Realtime Function Calling**：会話用LLMからローカルのボード・身体動作・表情を操作（対応サーバが必要，既定OFF）．修正可能なツールエラーでは最大2回の再試行を促し，失敗が続く場合は短い音声応答を要求．
- **MCPによる外部制御**：外部アプリケーションやLLMから表情，身体動作，ボードなどを操作．

- **FusionVRM Vision（開発版）**：カメラ・画像・クリップボード・画面入力と，必要時のAI撮影．カメラ取得は別プロセス（UNIXドメインソケット），カメラ画像は一時的な会話情報として管理します．[使い方](docs/user/vision.md)．

## 動作環境

Linux Mint（X11推奨），Python 3.12推奨（3.11以上）を想定しています．FusionVRM本体にCUDAやPyTorchは不要です．AIの推論は別途用意するAPIサーバで実行します．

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

### 5．音声対話を利用する場合（任意）

対応するRealtime APIサーバを用意し，「設定」→「リアルタイムチャット設定…」で接続先，モデルID，APIキー，マイク・スピーカーを設定します．キャラクター管理でVoice IDや性格を設定し，「リアルタイムチャットモード」に切り替えます．[OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway) を接続先として利用できます．詳しくは [音声対話ガイド](docs/user/realtime.md) を参照してください．VADモデルが必要な場合は `fusionvrm --download-vad` で取得できます．

### 設定・アバターの保存場所

| 保存先（XDG既定値） | 内容 |
|---|---|
| `~/.config/fusionvrm/config.toml` | STT・LLM・モーション・MCP等の詳細設定 |
| `~/.config/fusionvrm/config.json` | GUI設定・キャラクター・Realtime API設定 |
| `~/.config/fusionvrm/board.ini` | ボード設定 |
| `~/.local/share/fusionvrm/characters/` | VRMの推奨配置先 |
| `~/.local/share/fusionvrm/motions/` | VRMAモーション |
| `~/.local/share/fusionvrm/models/` | VADモデル等 |
| `~/.cache/fusionvrm/` | キャッシュ |
| `~/.local/state/fusionvrm/` | 状態保存用 |

`--init` はフォルダと `config.toml` を作成します．GUI設定は保存時などに作成されます．XDG環境変数を変更している場合は `fusionvrm --paths` で実際の場所を確認してください．APIキーを含む設定ファイルは公開しないでください．

起動できない場合は `fusionvrm --doctor` で依存関係を確認し，[トラブルシューティング](docs/user/troubleshooting.md) を参照してください．

### 更新・アンインストール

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

### 開発者向け

ソースZIPから開発する場合は [開発環境の構築](docs/development/setup.md) を参照してください．リリース前には `./build.sh` を実行し，`package-lock.json` と `src/fusionvrm/resources/dist/` をGitに登録します．ビルド済みレンダラーがない，または古いソースからのpipxインストールは安全のため停止します．

## ドキュメント

- [利用者向け](docs/user/README.md)：インストール，設定，音声対話，ボード，モーション，MCP，実践例．
- [開発者向け](docs/development/README.md)：開発環境，内部構成，ビルド，テスト，リリース．

## ライセンス

MITライセンス（[LICENSE](LICENSE)）．第三者ライブラリ・モデルの条件は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) を参照してください．VRM・VRMA素材は同梱しません．

### VoxLock（登録話者音声抽出，v0.14.7）

リアルタイムチャットを停止した状態で設定を開き，静かな環境で「5秒録音・登録」を実行してください．「VoxLock（登録話者のみ抽出）」を有効にして保存し，会話を開始します．初回起動時はモデルのダウンロードと初期化に時間がかかる場合があります．事前取得は `.venv/bin/voxlock download`（pipx環境では `pipx runpip fusionvrm` で依存関係を確認し，その環境の voxlock コマンドを利用）で行えます．登録音声は `$XDG_DATA_HOME/fusionvrm/voice/enrollment.wav`（既定 `~/.local/share/fusionvrm/voice/enrollment.wav`）に保存され，登録削除で消去できます．AEC3後の24kHz音声を16kHzに変換してINT8 CPU推論し，24kHzに戻してGatewayに送ります．未登録・推論エラー時に未処理音声へ自動で切り替えることはありません．VoxLockを無効にすれば従来動作になります．話者抽出は本人認証ではなく，他の話者の声が残ることもあります．

### 音声入力テスト（v0.14.8）

「テスト」→「音声入力テスト…」から，Gatewayに接続せずマイク・AEC3・VoxLock・ローカルSilero VADを比較できます．最大30秒の録音，波形，VAD区間，試聴，WAV保存，推論時間を利用できます．同じ録音でVoxLock/VADを再テストできます．AEC3は録音時の処理結果を再利用し，再計算はしません．ローカルVADはGatewayの判定と完全には一致しません．`setup.sh` は標準INT8モデルも事前取得します．取得に失敗した場合は警告を出して続行します．
