# テスト・配布

## 準備と回帰テスト

[開発環境](setup.md) を用意し，作業ツリーと基準コミットを確認します．秘密情報，ユーザのVRM・VRMA，個人設定をコミットしないでください．

```bash
git status --short
.venv/bin/python -m pip install pytest
make test
```

PythonテストとNode.jsのテストを実行します．依存不足による収集エラーやテスト失敗は解消してからリリースします．テストのスキップは理由を確認してください．モックによるテストは実機動作の保証ではありません．

## バージョンと変更履歴

次の5ファイルのバージョンを同じ値にそろえます．`CHANGELOG.md` の `Unreleased` を対象バージョンに変更します．

- `VERSION` と `src/fusionvrm/resources/VERSION`
- `pyproject.toml`
- `package.json`
- `package-lock.json` のルートと `packages[""]` のversion

`fusionvrm.__version__` はパッケージ内のVERSIONを読みます．バージョン更新後に再度 `make test` を実行してください．

## ビルドと登録

インストール済みのFusionVRMを更新せずに配布物を用意する場合：

```bash
make prepare-release
```

pipx版の導入と動作確認も同時に行う場合は，FusionVRMを終了してから `make release` を使用します．既存の `make release` は `make install` に続いて `make stage` を実行します．いずれも失敗時は後続処理を止め，コミット・pushは行いません．

`make stage` は `tools/renderer_manifest.py --check` でレンダラーの入力・出力ハッシュを検査し，Gitに登録します．`git add -A` を使うので，登録内容を必ず確認します．生成済みレンダラーと依存ライセンス，`package-lock.json` は公開版に含めます．

## 実機確認

- VRM読み込み，Desktop/Studio切替，X11のクリック透過，チャット・Board・モーションモニターの表示・移動．
- Realtime音声・テキスト，割り込み，Fcitx5日本語入力，カメラ，MCP，非同期生成・音楽再生．
- Engine v0.16.0または互換性のある新版で，姿勢送信・認識，自律行動・立位復帰・継続生成・手動操作の排他と終了通知．チャットの非表示やフォーカス切替後も確認．
- AI Directorのシーン生成・停止・楽曲演出，StudioのUser/Agent切替，SRT／WebSocket映像制御．
- 配布版のpipx導入，Node.jsなしでの起動，アプリケーションメニューへの登録・解除．

## GitHubへの公開

以下はバージョン更新・テスト・実機確認・差分確認を終えた後の例です．既存のタグやリリースがある場合は上書きしません．

```bash
git diff --cached --check
git diff --cached --stat
version="v$(cat VERSION)"
git commit -m "Release $version"
git tag -a "$version" -m "Release $version"
git push --atomic origin main "$version"
gh release create "$version" --verify-tag --title "FusionVRM $version" --notes-file /path/to/release-notes.md
```

`/path/to/release-notes.md` は今回の変更点と互換性・検証範囲を記載した実在のファイルに置き換えてください．`gh auth status` で認証を確認し，公開前にタグとmainの基準コミットを確認してください．force pushは不要です．

利用者は [更新手順](../user/installation.md) に従います．開発時の過去のテスト結果は [履歴資料](history/README.md) に保存しています．

[開発者向け目次](README.md)
