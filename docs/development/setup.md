# 開発環境・更新

通常のpipx利用者は [インストールガイド](../user/installation.md) を参照してください．公開リポジトリのビルド済みレンダラーを利用するだけならNode.js/npmは不要です．

## 初回セットアップ

Python 3.12（3.11以上），Node.js 22/npm，GNU Make，[OS依存ライブラリ](../user/installation.md) を用意します．

```bash
git clone https://github.com/takago/FusionVRM.git
cd FusionVRM
make
make run RUN_ARGS=--init
make run
```

`make` は `setup.sh` を実行し，専用venvへの依存導入，Fcitx5の確認・調整，VoxLock環境の準備，レンダラーのビルド，VADモデルの取得を行います．VoxLockモデルの取得に失敗した場合は警告して続行します．GPUを利用しない場合やVADが不要な場合は次のように指定できます．

```bash
make setup SETUP_ARGS="--cpu --no-vad"
```

`--cuda` はVoxLockのCUDA環境の構築を必須にします．`FUSIONVRM_SKIP_IME=1 make` でIME自動調整を無効にできます．再調整は `make run RUN_ARGS=--setup-ime`，診断は `make run RUN_ARGS=--doctor` です．OSのQtやFcitx5は変更しません．

## 更新

動作中のFusionVRMを終了し，自分の変更をコミットまたは退避してから実行します．

```bash
git status --short
git pull --ff-only
make
make run
```

Pythonコードだけの変更なら通常は `make run` で確認できます．`renderer/`，`index.html`，`package.json`，ロックファイルを変更した場合は `bash tools/build_renderer.sh` でレンダラーだけを再構築できます．`make build` はレンダラーに加えて配布用Wheelも生成します．

生成物は `src/fusionvrm/resources/dist/` に配置し，直接編集しません．Gitの公開版には生成物が含まれますが，ソースだけの配布物には含まれない場合があります．いずれもソースを修正した後は生成物を更新してください．

## データと設定

開発版もインストール版と同じXDG設定を利用します．旧版から移行する場合は初回起動前に [移行手順](../user/installation.md) を実行してください．実験用には別の絶対パスを `XDG_CONFIG_HOME`，`XDG_DATA_HOME`，`XDG_CACHE_HOME`，`XDG_STATE_HOME` に設定し，普段の設定と素材を分離できます．

## Makefile

| コマンド | 用途 |
|---|---|
| `make` / `make setup` | 開発環境の構築・更新・レンダラー生成 |
| `make run` | 開発版起動（`RUN_ARGS`で追加引数） |
| `make test` | JS・Python回帰テスト（pytestが必要） |
| `make build` | レンダラーと配布用Wheelの生成 |
| `make install` | Wheelのpipx導入・IME調整・メニュー登録 |
| `make uninstall` | メニュー解除・pipx削除（設定・素材維持） |
| `make stage` | レンダラーの整合性検査・Git登録 |
| `make prepare-release` | ビルドとGit登録（pipx環境を変更しない） |
| `make release` | ビルド・pipx導入・Git登録（pushしない） |
| `make help` | コマンド一覧 |

[開発者向け目次](README.md) ｜ [配布手順](release.md)
