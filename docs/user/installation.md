# インストール・更新・移行

## Linux Mint / Ubuntu

Python 3.12推奨．OS側の依存パッケージは次のように導入します（環境によって追加のQt関連ライブラリが必要になる場合があります）．

```bash
sudo apt-get update
sudo apt-get install -y pipx git python3-venv pulseaudio-utils libportaudio2 libxcb-cursor0 libxcb-shape0 libxcb-xinerama0 libxcb-xinput0 libxkbcommon-x11-0 libegl1 libgl1 libopengl0
pipx ensurepath
```

ビルド済みレンダラーが登録されたリポジトリからインストールします．必要に応じて端末を開き直してください．

```bash
pipx install git+https://github.com/takago/FusionVRM.git
```

## 旧版からの移行（初回起動前）

旧版を終了してバックアップを取ります．以下のパスは実際の旧版の場所に読み替えてください．

```bash
fusionvrm --migrate ~/FusionVRM-v0.12.9/FusionVRM
fusionvrm --paths
```

`config.json`，`config.toml`，`characters/`，`motions/` をコピーします．キャラクターの相対参照を修正し，移行したモデルへの参照を更新します．外部モデルの絶対パスはそのままです．元のファイルは残ります．移行先と衝突した場合は上書きせず，CONFLICTを表示して終了コード1を返します．同名の異なるモデルには参照を切り替えません．部分的にコピー済みのファイルが残ることがあります．衝突時は手動で内容を確認してください．既存のQtボード設定は初回アクセス時に新しい `board.ini` へ引き継ぎます．VADモデルは再取得可能です．

## 初回起動の準備（新規利用者）

```bash
fusionvrm --init
fusionvrm --paths
xdg-open ~/.local/share/fusionvrm/characters/
```

VRM素材は同梱されません．開いたフォルダに手持ちのVRMをコピーし，初回起動時に選択してください．例えば `cp ~/Downloads/avatar.vrm ~/.local/share/fusionvrm/characters/` とします（ファイル名は適宜変更）．別の場所のVRMも選択できます．`--init` はフォルダと `config.toml` を作成し，既存ファイルは上書きしません．`config.json` と `board.ini` はGUI設定の保存時などに作成されます．旧版から移行する場合は上記の移行手順を先に行ってください．

AIサーバなしで試す場合は待機モードを選ぶか，端末から `fusionvrm --no-monitor` を実行してください．詳細な操作は [基本操作](guide.md) を参照してください．

## アプリケーションメニューへの登録・起動

pipxでインストールした後，次を一度実行すると，LinuxのアプリケーションメニューにFusionVRMのアイコンが登録されます．管理者権限は不要です．

```bash
fusionvrm --install-desktop
```

メニューでFusionVRMを検索して起動するか，端末で `fusionvrm` を実行します．メニューにすぐ反映されない場合は少し待つか，ログインし直してください．登録を繰り返しても重複しません．起動先にはpipxの公開コマンドの絶対パスを使用します．

既定の登録先は `~/.local/share/applications/fusionvrm.desktop` と `~/.local/share/icons/hicolor/256x256/apps/fusionvrm.png` です．絶対パスの `XDG_DATA_HOME` が指定されている場合はそちらを優先します．

最初に手持ちのVRMを選択します．選択したファイルは元の場所を参照し，自動コピーはしません．素材を一元管理したい場合は `~/.local/share/fusionvrm/characters/` に置いてから選択してください．音声連動でVADが必要な場合はGUIの取得ボタンまたは `fusionvrm --download-vad` を使用します．VRM・VRMAは自動取得しません．

## 更新・アンインストール

```bash
pipx upgrade fusionvrm
```

メニュー登録は通常そのまま利用できます．インストール場所やアイコンが変わった場合（v0.13.6への更新時など）は `fusionvrm --install-desktop` を再実行してください．削除時は次の順番で実行します．

```bash
fusionvrm --uninstall-desktop
pipx uninstall fusionvrm
```

設定と素材は維持されます．

## 保存先

| データ | XDG既定パス |
|---|---|
| GUI設定・API接続・ボード | `~/.config/fusionvrm/` |
| VRM・VRMA・VADモデル | `~/.local/share/fusionvrm/` |
| 一時モーション | `~/.cache/fusionvrm/motions/` |
| 状態ディレクトリ（将来の利用を含む） | `~/.local/state/fusionvrm/` |

XDG環境変数の絶対パスを優先します．

`fusionvrm --doctor` は依存関係の存在を確認します．GUI・音声デバイスの実機試験は別途必要です．

[利用者向け目次](README.md)
