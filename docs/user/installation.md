# インストール・更新・移行

## Linux Mint / Ubuntu

Python 3.12推奨．OS側の依存パッケージは次のように導入します（環境によって追加のQt関連ライブラリが必要になる場合があります）．

```bash
sudo apt-get update
sudo apt-get install -y pipx git python3-venv pulseaudio-utils libportaudio2 libxcb-cursor0 libxcb-shape0 libxcb-xinerama0 libxcb-xinput0 libxkbcommon-x11-0 libegl1 libgl1 libopengl0
pipx ensurepath
```

ビルド済みレンダラーが登録されたリポジトリからインストールします．通常のpipx導入にはNode.js/npmは不要です．必要に応じて端末を開き直してください．

```bash
pipx install git+https://github.com/takago/FusionVRM.git
fusionvrm --setup-ime
fusionvrm --setup-voxlock
```

音声分離を利用する場合のGPU環境の自動判定には `fusionvrm --setup-voxlock` を使用します．対応NVIDIA GPUがない場合はCPU版のままです．CUDAライブラリは専用venvに導入されます．`cpu` または `cuda` を引数に指定するとCPU固定またはCUDA構築必須にできます．VoxLockの設定は[音声対話ガイド](realtime.md)を参照してください．pipxのインストール自体は追加環境の構築を実行しません．

## Fcitx5の日本語入力

ソースからの `make` / `make install` ではFcitx5を選択している場合に専用venvのQtとIMEプラグインを自動検査します．直接pipxで導入・更新した場合は `fusionvrm --setup-ime` を実行してください．必要な場合に限り，OSのQtと同じバージョンのPySide6を取得できるか確認してから専用venvを調整します．OSのQtやFcitx5は変更しません．未対応環境は警告します．詳細は [トラブルシューティング](troubleshooting.md#fcitx5で日本語入力できない) を参照してください．

## 旧版からの移行（初回起動前）

旧版を終了してバックアップを取ります．以下のパスは実際の旧版の場所に読み替えてください．

```bash
fusionvrm --migrate ~/FusionVRM-v0.12.9/FusionVRM
fusionvrm --paths
```

`config.json`，`config.toml`，`characters/`，`motions/` をコピーします．キャラクターの相対参照を修正し，移行したモデルへの参照を更新します．外部モデルの絶対パスは移行時点ではそのままです．GUIの初回起動時に読めるVRMを専用フォルダへコピーします．元のファイルは残ります．移行先と衝突した場合は上書きせず，CONFLICTを表示して終了コード1を返します．同名の異なるモデルには参照を切り替えません．部分的にコピー済みのファイルが残ることがあります．衝突時は手動で内容を確認してください．既存のQtボード設定は初回アクセス時に新しい `board.ini` へ引き継ぎます．VADモデルは再取得可能です．

## 初回起動の準備（新規利用者）

```bash
fusionvrm --init
fusionvrm --paths
xdg-open ~/.local/share/fusionvrm/characters/
```

VRM素材は同梱されません．初回起動時に手持ちのVRMを選択すると `~/.local/share/fusionvrm/characters/` にコピーします．`--init` はフォルダと `config.json` を作成し，旧TOMLがあれば初回だけ移行します．既存設定は維持します．`board.ini` はボード設定の保存時に作成されます．旧版からの移行は上記の移行手順を先に行ってください．

AIサーバなしで試す場合は待機モードを選ぶか，端末から `fusionvrm --no-monitor` を実行してください．詳細な操作は [基本操作](guide.md) を参照してください．

## アプリケーションメニューへの登録・起動

pipxでインストールした後，次を一度実行すると，LinuxのアプリケーションメニューにFusionVRMのアイコンが登録されます．管理者権限は不要です．

```bash
fusionvrm --install-desktop
```

メニューでFusionVRMを検索して起動するか，端末で `fusionvrm` を実行します．メニューにすぐ反映されない場合は少し待つか，ログインし直してください．登録を繰り返しても重複しません．起動先にはpipxの公開コマンドの絶対パスを使用します．

既定の登録先は `~/.local/share/applications/fusionvrm.desktop` と `~/.local/share/icons/hicolor/256x256/apps/fusionvrm.png` です．絶対パスの `XDG_DATA_HOME` が指定されている場合はそちらを優先します．

最初に手持ちのVRMを選択します．選択したVRMファイルは `~/.local/share/fusionvrm/characters/` にコピーして管理します．元のファイルは維持します．音声連動でVADが必要な場合はGUIの取得ボタンまたは `fusionvrm --download-vad` を使用します．VRM・VRMAは自動取得しません．

## 更新・アンインストール

FusionVRMを終了してから更新します．
```bash
pipx upgrade fusionvrm
fusionvrm --setup-ime
fusionvrm --setup-voxlock
```

メニュー登録は通常そのまま利用できます．インストール場所やアイコンが変わった場合（v0.13.6への更新時など）は `fusionvrm --install-desktop` を再実行してください．削除時は次の順番で実行します．

```bash
fusionvrm --uninstall-desktop
pipx uninstall fusionvrm
```

設定と素材は維持されます．ソースの作業ディレクトリでは `make install` と `make uninstall` でメニュー登録・解除もまとめて実行できます．

映像や動画変換には `sudo apt install ffmpeg`，カメラの対応モード取得には `sudo apt install v4l-utils` を必要に応じて実行してください．ソース開発時の手順は [開発環境](../development/setup.md) を参照してください．

## 保存先

| データ | XDG既定パス |
|---|---|
| GUI設定・API接続・ボード | `~/.config/fusionvrm/` |
| VRM・VRMA・VADモデル | `~/.local/share/fusionvrm/` |
| 一時モーション | `~/.cache/fusionvrm/motions/` |
| 状態ディレクトリ（将来の利用を含む） | `~/.local/state/fusionvrm/` |

XDG環境変数の絶対パスを優先します．

`fusionvrm --doctor` は依存関係の存在とFcitx5プラグインの読み込みを確認します（環境の変更は行いません）．GUI・音声デバイスの実機試験は別途必要です．

[利用者向け目次](README.md)
