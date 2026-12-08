# v0.13.6 ソースアーカイブの検証状況

- ベース：v0.13.5-source.zip．ビルド済みレンダラーとpackage-lock.jsonは未収録．
- README・利用者向けインストールガイド・開発環境ガイドを更新．
- 共通アプリアイコンを装飾のないV字に変更．
- Python単体テスト142件：成功．
- 実際のデスクトップメニューからの起動，本番wheelとpipxインストールは未検証．

開発環境で `./build.sh` を実行し，`package-lock.json` と `src/fusionvrm/resources/dist/` をGitに登録してください．既存利用者はアップデート後に `fusionvrm --install-desktop` を再実行するとメニューアイコンが更新されます．
