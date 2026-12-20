<p align="center">
  <img src="src/fusionvrm/resources/assets/fusionvrm.png" width="96" alt="FusionVRM">
</p>

# FusionVRM

**3Dキャラクターとの対話と演出を楽しむインタラクティブなAIスタジオ．**

VRMキャラクターとの対話，自然な動作の生成，空間演出を自然言語で楽しめます．FusionVRMは [MotionAI](https://github.com/takago/MotionAI) のLinux向けデスクトップアプリケーションです．AI推論は別途設定したサービスで実行します．

[English](README.md) ｜ [クイックスタート](#クイックスタート) ｜ [利用ガイド](docs/user/README.md)

## デモ動画

[![AI Directorによる幽霊のシーン](https://img.youtube.com/vi/RtXeNgq0a3Y/mqdefault.jpg)](https://www.youtube.com/watch?v=RtXeNgq0a3Y&t=60s)

AI Directorが幽霊の漂う空間とキャラクターの演技をその場で生成します．[最初から再生](https://www.youtube.com/watch?v=RtXeNgq0a3Y)（冒頭約60秒は推論待ち）｜ [従来のデモ](https://www.youtube.com/watch?v=Lx7I9qF3LtU)．

## 主な特徴

- **AI対話**：リアルタイム音声・テキスト対話，リップシンク，キャラクタープロファイル，カメラ入力．
- **MotionAI**：VRM-Motion-Engineによる動作生成・認識，継続生成，自律動作・立位復帰，ローカルVRMA再生．
- **Studio Mode**：キャラクターの移動，視点操作，テキスト・音声・映像による手動モーション操作．
- **AI Director**：背景，床，照明，パーティクル，カメラ，セリフや演技を自然言語で演出．楽曲に対応したシーンの保存・再利用．
- **生成メディアとBoard**：画像・動画・音楽の非同期生成，対話型Board，歌詞・楽曲連動の視覚演出．
- **オープンな連携**：OpenAI互換API，外部MCPツール，ローカルMCP制御サーバ．

AI Directorと自律モーションは実験的機能です．生成品質・タイミングは接続先のサービスに依存します．

<a id="導入"></a>

## クイックスタート

Linux/X11（Mint・Ubuntu），Python 3.11以上（3.12推奨），OpenGL環境，手持ちのVRMモデルが必要です．VRM表示とローカルVRMA再生にはAIサーバは不要です．

OS側の依存ライブラリを導入します（音声・映像の追加パッケージは [インストールガイド](docs/user/installation.md) を参照）．

```bash
sudo apt update
sudo apt install -y pipx git python3-venv pulseaudio-utils \
  libportaudio2 libxcb-cursor0 libxcb-shape0 libxcb-xinerama0 \
  libxcb-xinput0 libxkbcommon-x11-0 libegl1 libgl1 libopengl0
pipx ensurepath
```

端末を開き直してください．公開リポジトリにはビルド済みレンダラーが含まれるため，通常の導入にNode.jsは不要です．

```bash
pipx install git+https://github.com/takago/FusionVRM.git
fusionvrm --setup-ime
fusionvrm --init
fusionvrm --install-desktop
fusionvrm --no-monitor
```

手持ちのVRMを選択してください．右クリックで設定，ドラッグで移動，ホイールでサイズ変更，チャットアイコンで会話ウィンドウを開けます．旧版からの移行は初期化の前に [インストールガイド](docs/user/installation.md) を参照してください．

## 外部AIサービス

利用したい機能に応じて設定します．

| 機能 | 必要なサービス | ガイド |
|---|---|---|
| 対話 | OpenAI互換Realtime API | [音声対話](docs/user/realtime.md) |
| AI Director | OpenAI互換Chat Completions API | [AI Director](docs/user/ai-director.md) |
| モーション | [VRM-Motion-Engine](https://github.com/takago/VRM-Motion-Engine) | [AIモーション](docs/user/motion.md) |
| Directorのセリフ | OpenAI互換TTS（PCM16 WAV） | [AI Director](docs/user/ai-director.md) |
| 画像・動画 | OpenAI互換Images / Videos API | [生成メディア](docs/user/media.md) |
| 音楽・外部ツール | 対応MCPサーバ | [MCP](docs/user/mcp.md)，[生成メディア](docs/user/media.md) |

自律動作と立位復帰にはbehavior-v2対応Engine（v0.16.0または互換性のある新版）を使用し，姿勢送信と連続動作認識を有効にします．姿勢ストリームの通信仕様は引き続きversion 1です．[OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway) は任意であり，対応サービスへ直接接続することもできます．

## AI Directorを試す

チャット左上のプロフィールからAI Directorに切り替え，Chat CompletionsのURL（末尾`/v1`まで），モデル，APIキーを指定します．「床を青く光らせて，金色の星を降らせて」などと指示します．身体の演技には上記Engineの設定とStudio ModeのAgent制御が必要です．詳細は [AI Directorガイド](docs/user/ai-director.md) を参照してください．

## 更新・開発

pipxで導入した場合はFusionVRMを終了して更新します．

```bash
pipx upgrade fusionvrm
fusionvrm --setup-ime
```

ソースから開発する場合はPython，Node.js 22/npm，GNU Make，OS依存ライブラリを用意して実行します．

```bash
git clone https://github.com/takago/FusionVRM.git
cd FusionVRM
make
make run
```

`make` はレンダラーも自動ビルドします．詳細は [開発環境](docs/development/setup.md) と [リリース手順](docs/development/release.md) を参照してください．設定と素材は作業ディレクトリとは別に保存されます．

## ドキュメント

| 利用者向け | 開発者向け |
|---|---|
| [導入・更新・移行](docs/user/installation.md) | [開発環境](docs/development/setup.md) |
| [基本操作・設定](docs/user/guide.md) | [内部構成](docs/development/architecture.md) |
| [Studio Mode](docs/studio-mode.md) | [テスト・リリース](docs/development/release.md) |
| [AI Director](docs/user/ai-director.md) | [モーション診断](docs/development/draw-mode-diagnostics.md) |
| [Board・生成メディア](docs/user/media.md) | [変更履歴](CHANGELOG.md) |
| [トラブルシューティング](docs/user/troubleshooting.md) | [開発者ガイド目次](docs/development/README.md) |

## 関連プロジェクト

[MotionAI](https://github.com/takago/MotionAI) ｜ [VRM-Motion-Engine](https://github.com/takago/VRM-Motion-Engine) ｜ [OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway) ｜ [ChronoIris365](https://github.com/takago/chronoIris365)．

## ライセンス・謝辞

TAKAGO_LABによる [MITライセンス](LICENSE) のプロジェクトです．外部ライブラリ・モデル・素材には個別の利用条件が適用されます（[第三者ライセンス](THIRD_PARTY_NOTICES.md)）．VRMアバターは同梱しません．

[Three.js](https://github.com/mrdoob/three.js)，[three-vrm](https://github.com/pixiv/three-vrm)，[three-procedural-locomotion](https://github.com/PabloMesquida/three-procedural-locomotion)，[xpbd-body](https://github.com/opaopa6969/xpbd-body)，[Text-to-VRMA](https://github.com/Kirakun0328/text-to-vrma)，NVIDIA ARDYなどの開発者に感謝します．
