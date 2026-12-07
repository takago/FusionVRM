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
- **リアルタイム音声対話**：OpenAI互換Realtime APIを利用した会話，リップシンク，WebRTC AEC3によるエコー除去．
- **PC音声連動**：PCの再生音声に合わせたリップシンクと，発話内容に応じた表情・身体動作．
- **AIモーション**：Text-to-VRMAによる自然言語からの身体動作生成と，登録済みVRMAの選択・再生．
- **デスクトップ描画**：X11環境で透明な描画空間を利用し，ウィンドウの狭い境界に制約されないキャラクター表示．
- **自然な頭上ステータス**：思考中は「うーん」「えーと」などをランダムに表示し，通常の待機動作を維持．
- **処理状況表示**：Realtime Chatの応答待ちやツール処理中に頭上の状態，下部の受信文字数，トレイの点滅で処理状況を表示．応答生成をキャラクター下部の停止ボタンやメニューから中断可能．
- **ボード表示**：半透明・フレーム切り替え可能なボード上にWebページ，HTML，画像，動画，JavaScriptコンテンツを表示．ローカルのKiwixなどへのアクセス時もOSのプロキシ除外設定を参照．
- **Realtime Function Calling**：会話用LLMからローカルのボード・身体動作・表情を操作（対応サーバが必要，既定OFF）．
- **MCPによる外部制御**：外部アプリケーションやLLMから表情，身体動作，ボードなどを操作．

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

### 3．起動

Linuxのアプリケーションメニューで **FusionVRM** を検索し，アイコンをクリックしてください．端末からも起動できます．

```bash
fusionvrm
```

最初に手持ちのVRMモデルを選択します．音声対話を使う場合は設定画面でRealtime APIの接続先を設定してください．詳しくは [利用者向けガイド](docs/user/README.md) を参照してください．

v0.12系から設定を引き継ぐ場合は，初回起動前に `fusionvrm --migrate /path/to/old/FusionVRM` を実行してください（旧ディレクトリの実際のパスに読み替えます）．既存のファイルは上書きしません．

### 更新・アンインストール

```bash
# 更新
pipx upgrade fusionvrm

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
