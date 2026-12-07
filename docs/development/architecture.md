# 内部構成

実装は `src/fusionvrm/` 以下に配置します．

| パッケージ | 責務 |
|---|---|
| `core/` | XDGパス，設定，移行，素材カタログ |
| `character/` | Qtブリッジ，キャラクタープロファイル，描画領域 |
| `realtime/` | WebSocket，キャラクター連携，ステータス，設定 |
| `audio/` | PCM，PortAudio，VAD，AEC3，リップシンク |
| `motion/` | LLMによる判断，Text-to-VRMA，動作選択 |
| `board/` | ボード，ブラウザサブプロセス，読み取り，プロキシ |
| `network/` | HTTP・システムプロキシ |
| `mcp/` | MCP・Function Callingの共通ツール実行と診断 |
| `ui/` | メインウィンドウ・設定・テスト画面 |
| `resources/` | 読み取り専用のアイコン，プロンプト，設定ひな形，レンダラー |

ルートの `main.py` は開発用ランチャーです．CLIは `fusionvrm.cli:main`．ボードは同じPython環境から `python -m fusionvrm.board.browser_process` で起動し，従来のstdio IPCを維持します．

`renderer/` はThree.js・Viteのソースで，配布時にビルド済みファイルを同梱します．頭上の文字は頭部の画面投影サイズに応じて平方根で拡縮します（11～28 CSS px）．正確な頭部輪郭ではなく頭部ボーンと頭頂オフセットの距離を利用します．

設定・ユーザデータ・キャッシュはパッケージ外に保存し，通常の機能は従来のAPI仕様を維持します．

[開発者向け目次](README.md)
