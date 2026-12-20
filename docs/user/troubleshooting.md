# トラブルシューティング

| 症状 | 確認事項 |
|---|---|
| リアルタイムチャットに接続できない | WSS URL，モデルID，APIキー，ゲートウェイの起動状態 |
| マイク・スピーカーが動かない | 音声デバイステスト，`python -m sounddevice`，`libportaudio2` |
| AIの音声を拾う | AEC3の有効化，出力デバイス，遅延補正，音量 |
| PC音声に反応しない | 音声連動モード，`pactl info`，`pactl list short sources` |
| VADモデルがない | `fusionvrm --download-vad` または音声連動設定の取得ボタン |
| 口が動かない | リップシンクテスト，VRMの `aa` 表情 |
| AIモーションが動かない | `~/.config/fusionvrm/config.json` のLLM・STT・VRM-Motion-API設定とログ |
| 描画・起動エラー | QtのX11依存ライブラリ，X11セッション，`fusionvrm --doctor`（開発版のみレンダラーの再ビルドを確認） |

音声処理なしで切り分けるには `fusionvrm --no-monitor` を使用できます．

## Realtime APIのプロキシ接続

`InvalidProxyStatus (HTTP 403)` はプロキシによる接続拒否，`HTTP 407` はプロキシ認証要求を示します．非標準ポート（例：18765）へのCONNECTが許可されているか確認してください．システム側で接続先を除外する場合は，管理者の方針に従って `no_proxy` を設定してください．FusionVRMは自動的にプロキシを迂回しません．

websocketsが14以下の場合は `pipx upgrade fusionvrm --include-injected` などで依存関係を更新するか，開発版の仮想環境内で `python -m pip install 'websockets>=15,<17'` を実行してください．

## 起動時にセグメンテーションフォルトが発生する場合

```bash
fusionvrm --safe-view --no-monitor
```

診断用に初期の表示サイズと全身表示を使い，X11の部分クリック透過を無効にします．保存済みの表示設定は上書きしません．GPU設定は変更しません．

v0.27.3以降はX11でもウィンドウマネージャの標準機能で最前面表示と従属ウィンドウを管理します．`--free-window`（既定）は全画面透明ウィンドウ方式を有効にする互換オプションです．`--no-free-window` または `--compact-window` でコンパクト表示を選択できます．ウィンドウマネージャによって配置やクリック透過の挙動が異なる場合があります．

ミニブラウザだけが異常終了する場合は `FUSIONVRM_BROWSER_SOFTWARE=1 fusionvrm` でブラウザ側だけのGPU無効化を試せます．VRM側のGPU設定は変更しません．

[READMEへ戻る](README.md)

Realtime接続時にターミナルへ `Realtime proxy:` と接続方式が表示されます．Qtが直接接続と判断した場合は `直接接続 (Qtシステムプロキシ)` と表示されます．LinuxのQtビルドによってはGUIのプロキシ設定を参照できないため，必要に応じてシステムの除外設定や `no_proxy` を確認してください．

## AIモーションのLLM・STT・VRM-Motion-APIの接続エラー

v0.10.10から，これらのHTTP APIもRealtimeと同じプロキシ判定を利用します．Linuxの `gsettings` の除外設定に一致する接続先には，環境変数のプロキシが設定されていても直接接続します．エラーには接続方式を付記します．`UNEXPECTED_EOF_WHILE_READING` が続く場合は，接続先のTLS設定・サーバログも確認してください．SSL証明書の検証を無効化したり，プロキシ拒否後に直接接続を再試行したりしません．HTTP APIはHTTPプロキシ（HTTPS接続先へのCONNECTを含む）に対応し，SOCKSやTLSで接続するHTTPSプロキシは明示的にエラーとします．Silero VADのダウンロード処理は変更していません．ボードのプロキシ除外はv0.12.5でChromiumの起動時にも明示する方式に変更しました．[ボード表示](board.md)を参照してください．


## Kiwixなどの画像が通常のブラウザでは表示されるがボードでは表示されない

1. `gsettings get org.gnome.system.proxy mode` と `gsettings get org.gnome.system.proxy ignore-hosts` でOS側の除外設定を確認します．
2. FusionVRMを完全に終了し，通常どおり `fusionvrm` で再起動します．ボードの読み込み時に `Board proxy:` のログを確認します．
3. ボード表示テストでURL直接表示とHTML内の画像表示を比較します．詳細診断のブラウザログに読み込みエラーやTLSエラーがないか確認します．
4. `QTWEBENGINE_CHROMIUM_FLAGS="--no-proxy-server" fusionvrm` は原因切り分け用です．すべてのブラウザ通信が直接接続になるため，通常運用では指定しないでください．

頭上の処理状況表示が出ない場合は，メニューの「頭上の処理状況を表示」がONか，開発版の場合はレンダラーを再ビルドしたかを確認します．Realtime Chatテストでは送信から1秒以上処理が継続すると表示します．音声会話ではサーバの音声終了イベントなどに基づいて表示します．

- 下部に「サーバ応答待ち」が表示される場合，5秒以上テキストのdeltaが届いていません．必ずしもフリーズではありません．Gateway側のLLM・TTSログを確認してください．必要ならトレイのメニューから応答を中断できます．

Boardが前面に出ない場合は，現象が発生している状態で別の端末から `python3 tools/window-state.py` を実行してください（X11用，`x11-utils` が必要）．本体とBoardのXID，WM_TRANSIENT_FOR，ウィンドウ種別・状態・配置を一度だけ取得します．常時監視やウィンドウの変更は行いません．


## Fcitx5で日本語入力できない

Linux Mint / UbuntuのQtとpip版PySide6のQtのABIが異なると，Fcitx5のQt6用プラグインが読み込めません．`Qt_6_PRIVATE_API` や `undefined symbol` が目印です．OS更新後に発生することがあります．Mint 27 / Ubuntu 26.04系を含め，OS名ではなく実際のQtバージョンを検出します．

```bash
fusionvrm --doctor
fusionvrm --setup-ime
```

開発版の場合は `make run RUN_ARGS=--doctor` / `make run RUN_ARGS=--setup-ime` を使用します．FusionVRMを終了してから調整してください．

- Fcitx5のQt6プラグインがない場合は，Mint/Ubuntuでは `sudo apt install fcitx5-frontend-qt6` を実行します．OS側のパッケージ導入は自動では行いません．
- 現在のQtで読み込みできるならバージョン変更は行いません．できない場合はOS Qtと同じPySide6（6.8以上）を取得できるか事前に検査します．対応ホイールがあれば専用venvのQt関連パッケージだけを調整します．古い版に統合されているPDF/WebEngineの分離パッケージは必要に応じて除去します．
- Qt変更後に依存関係・プラグインの読み込みを確認します．失敗時は元のQtパッケージへの復旧を試みます．ネットワークやパッケージ配布状況によって復旧できない場合は，専用venvを再構築してください．
- 他のIME，未選択のFcitx5，検出できないOS Qtや対応ホイールのない環境では無理にQtを変更しません．既存の管理対象外プラグインは上書きしません．
- `FUSIONVRM_SKIP_IME=1 make` / `FUSIONVRM_SKIP_IME=1 make install` で調整を無効にできます．通常のGUI起動時にはパッケージの変更は行いません．

初回はQtの通常導入後に調整するため，追加のダウンロードが発生する場合があります．読み込み検査は日本語変換の実機動作を保証しません．X11/Waylandのチャットで実際に変換を確認してください．
