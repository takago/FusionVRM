<p align="center">
  <img src="src/fusionvrm/resources/assets/fusionvrm.png" width="96" alt="FusionVRM">
</p>

# FusionVRM

**3Dキャラクターとの対話と演出を楽しむインタラクティブなAIスタジオ．**

FusionVRMは，VRMキャラクターとのリアルタイム音声対話，自然言語によるモーション生成，生成AIコンテンツの表示を統合したLinux向けアプリケーションです．AI Directorを利用すると，空間演出やキャラクターの演技をその場で生成できます．

[English](README.md) ｜ [導入](#導入) ｜ [利用ガイド](docs/user/README.md) ｜ [MotionAI](https://github.com/takago/MotionAI)

## デモ動画

[![AI Directorによる幽霊のシーン](https://img.youtube.com/vi/RtXeNgq0a3Y/mqdefault.jpg)](https://www.youtube.com/watch?v=RtXeNgq0a3Y&t=60s)

**AI Director：自然言語で空間と演技を演出**

「幽霊が漂う不気味な空間．恐る恐る歩き続けて，30秒後に驚いて尻餅をつく」

LLMがその場でシーンと演技の指示を生成します．冒頭約60秒は推論完了待ちです．

[演技開始付近から再生](https://www.youtube.com/watch?v=RtXeNgq0a3Y&t=60s) ｜ [最初から再生](https://www.youtube.com/watch?v=RtXeNgq0a3Y) ｜ [従来のFusionVRMデモ](https://www.youtube.com/watch?v=Lx7I9qF3LtU)

## 主な特徴

- **AIキャラクター**：音声・テキスト対話，リップシンク，性格・音声設定，カメラ入力．
- **AI Director**：背景，発光床，照明，SVGパーティクル，カメラワーク，セリフ・表情・頭上文字を時間軸に沿って演出．生成したシーンは保存・再利用可能．
- **MotionAI**：自然言語によるモーション生成・認識，連続生成，自律動作，VRMAの手動再生．
- **Studio Mode**：キャラクターの移動・視点変更，テキスト・音声・映像によるモーション操作．
- **生成AIコンテンツ**：画像・動画・音楽を非同期生成し，Boardに表示．楽曲に合わせたLLM生成の視覚演出と歌詞表示．
- **オープンな連携**：OpenAI互換API，外部MCPツール，外部からの操作用ローカルMCPサーバ．

AI Directorと自律モーションは実験的機能です．演出や演技の品質・タイミングは接続先のモデルやサービスに依存します．

## 導入

Linux / X11（Linux Mint・Ubuntu），Python 3.11以上（3.12推奨），OpenGLが利用可能な環境，手持ちのVRMモデルが必要です．VRM表示とローカルVRMA再生にはAIサーバは不要です．AI推論は別途設定したサービスで実行します．

### インストール

```bash
sudo apt update
sudo apt install -y pipx git python3-venv pulseaudio-utils \
  libportaudio2 libxcb-cursor0 libxcb-shape0 libxcb-xinerama0 \
  libxcb-xinput0 libxkbcommon-x11-0 libegl1 libgl1 libopengl0
pipx ensurepath
```

端末を開き直し，ビルド済みレンダラーを含むGitHubリポジトリから導入します．

```bash
pipx install git+https://github.com/takago/FusionVRM.git
fusionvrm --setup-ime
fusionvrm --init
fusionvrm --install-desktop
fusionvrm --no-monitor
```

初回起動時に手持ちのVRMを選択してください．右クリックで設定，左ドラッグで移動，ホイールでサイズ変更ができます．チャットアイコンから会話ウィンドウを開きます．音声設定・VoxLock・更新・旧データ移行は [インストールガイド](docs/user/installation.md) を参照してください．

### 外部AIサービス

使いたい機能に応じて設定します．すべてのサーバを用意する必要はありません．

| 機能 | 必要なサービス | ガイド |
|---|---|---|
| 音声・テキスト対話 | OpenAI互換Realtime API | [音声対話](docs/user/realtime.md) |
| AI Director | OpenAI互換Chat Completions API | [AI Director](docs/user/ai-director.md) |
| モーション生成・自律動作 | [VRM-Motion-Engine](https://github.com/takago/VRM-Motion-Engine) | [AIモーション](docs/user/motion.md) |
| Directorのセリフ | OpenAI互換TTS（PCM16 WAV） | [AI Director](docs/user/ai-director.md) |
| 画像・動画生成 | OpenAI互換Images / Videos API | [生成メディア](docs/user/media.md) |
| 音楽生成・外部ツール | 対応MCPサーバ | [MCP・音楽](docs/user/media.md) |

複数のAIサービスをまとめる場合は [OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway) を利用できます．対応APIに直接接続する場合は必須ではありません．

### AI Directorを試す

1. チャット左上のプロフィールをクリックし，AI Directorに切り替えます．
2. Directorの「設定」でBase URL（`/v1`まで），モデル，APIキーを指定します．
3. プリセットを選ぶか，「床を青く光らせて，金色の星を降らせて」などと指示します．
4. キャラクターの演技には，VRM-Motion-Engineの姿勢送信・連続動作認識・自律動作を設定し，Studio ModeをAgent制御にします．

詳細は [AI Directorガイド](docs/user/ai-director.md) を参照してください．

## ドキュメント

| 利用者向け | 開発者向け |
|---|---|
| [利用者ガイド目次](docs/user/README.md) | [開発者ガイド目次](docs/development/README.md) |
| [導入・更新・移行](docs/user/installation.md) | [開発環境](docs/development/setup.md) |
| [Studioとモーション操作](docs/studio-mode.md) | [内部構成](docs/development/architecture.md) |
| [AI Director](docs/user/ai-director.md) | [テスト・リリース](docs/development/release.md) |
| [Board・生成メディア](docs/user/media.md) | [開発履歴](CHANGELOG.md) |
| [トラブルシューティング](docs/user/troubleshooting.md) | [第三者ライセンス](THIRD_PARTY_NOTICES.md) |

開発者はPython・Node.js 22/npm・GNU MakeとOS依存ライブラリを導入してから，次を実行します．

```bash
git clone https://github.com/takago/FusionVRM.git
cd FusionVRM
make
make run
```

ソースのみのZIPもこの方法でビルドします．`make` と `make install` はFcitx5環境を自動検査します．`make install` はpipx導入・メニュー登録，`make uninstall` はメニュー解除・アンインストール（ユーザデータ維持）を実行します．`make release` は導入とGit登録を実行しますが，コミット・pushは行いません．日本語入力については [トラブルシューティング](docs/user/troubleshooting.md#fcitx5で日本語入力できない) を参照してください．

## 関連プロジェクト

- [MotionAI](https://github.com/takago/MotionAI)：自然に動く3Dキャラクターのためのプラットフォーム．
- [VRM-Motion-Engine](https://github.com/takago/VRM-Motion-Engine)：モーション生成・認識・自律動作エンジン．
- [OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway)：AI API統合ゲートウェイ．
- [ChronoIris365](https://github.com/takago/chronoIris365)：連続映像認識・時系列記録．

## ライセンス・謝辞

TAKAGO_LABによるMITライセンスのプロジェクトです（[LICENSE](LICENSE)）．外部ライブラリ・モデル・素材にはそれぞれの利用条件が適用されます（[第三者ライセンス](THIRD_PARTY_NOTICES.md)）．VRMアバターは同梱しません．

[Three.js](https://github.com/mrdoob/three.js)，[three-vrm](https://github.com/pixiv/three-vrm)，[three-procedural-locomotion](https://github.com/PabloMesquida/three-procedural-locomotion)，[xpbd-body](https://github.com/opaopa6969/xpbd-body)，[Text-to-VRMA](https://github.com/Kirakun0328/text-to-vrma)，NVIDIA ARDYなどの開発者に感謝します．
