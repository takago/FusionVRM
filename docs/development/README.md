# 開発者向けドキュメント

- [開発環境・npmの役割](setup.md)
- [内部構成](architecture.md)
- [テストと配布](release.md)

[プロジェクトトップ](../../README.md)

v0.13.1の頭上メッセージは `core/head_message.py` で検証し，MCPとRealtimeの共有ツールから `show_message` をレンダラーへ送ります．HUDは通常のステータスと期限付きメッセージを別管理します．ボードの一括非表示はブラウザIPCの `suppressed` と `desired_visible` で管理し，表示要求と実際の表示を区別します．

- [非同期処理の拡張手順（v0.24.1）](asyncjob-extension.md)

- [変更履歴](../../CHANGELOG.md)
- [旧README（履歴資料）](legacy-readme.md)
