# 第三者ソフトウェア・素材

FusionVRM自身のMITライセンスは第三者のコード・モデル・ライブラリには適用されません．以下は直接依存関係の主要ライセンスと確認先です．Python依存ライブラリは利用者の環境でインストールされます．ビルド済みJavaScriptとそのライセンス文書は配布時に同梱します．実際に導入されたバージョンのLICENSE・NOTICEおよび間接依存関係の条件を優先してください．

| 名称 | 主なライセンス | 確認先 |
|---|---|---|
| PySide6 / Qt | LGPLv3 / GPL / 商用（モジュールによる） | https://doc.qt.io/qtforpython-6/licenses.html |
| Qt WebEngine | LGPLv3 / GPL / 商用およびChromium等の第三者条件 | https://doc.qt.io/qt-6/qtwebengine-licensing.html |
| MCP Python SDK | MIT | https://github.com/modelcontextprotocol/python-sdk |
| Uvicorn | BSD-3-Clause | https://github.com/encode/uvicorn |
| Starlette | BSD-3-Clause | https://github.com/encode/starlette |
| websockets | BSD-3-Clause | https://github.com/python-websockets/websockets |
| ONNX Runtime | MIT | https://github.com/microsoft/onnxruntime |
| NumPy | BSD-3-Clause | https://numpy.org/doc/stable/license.html |
| sounddevice | MIT | https://github.com/spatialaudio/python-sounddevice |
| PortAudio | MIT系 | https://www.portaudio.com/license.html |
| pywebrtc-audio | Apache-2.0（WebRTC等の第三者条件も適用） | https://pypi.org/project/pywebrtc-audio/ |
| Three.js | MIT | https://github.com/mrdoob/three.js |
| three-vrm / three-vrm-animation | MIT | https://github.com/pixiv/three-vrm |
| three-procedural-locomotion v0.11.1 | MIT | https://github.com/PabloMesquida/three-procedural-locomotion/blob/v0.11.1/LICENSE |
| xpbd-body | MIT | https://github.com/opaopa6969/xpbd-body/blob/main/LICENSE |
| Vite | MIT | https://github.com/vitejs/vite |
| Silero VAD v6.2.1 | MIT | https://github.com/snakers4/silero-vad/blob/v6.2.1/LICENSE |

Silero VADの取得時には上流LICENSEを `models/LICENSE.silero-vad.txt` に保存します．VRM素材は同梱・自動取得しません．VRMAは起き上がり試験用の3本のみ同梱し，外部素材を自動取得しません．試験用VRMAには生成元モデルの利用条件が適用されます．既存のローカル素材には元の利用条件が適用されます．外部APIの実装やモデルも別個の利用条件に従います．

ビルド済みJavaScriptやPython環境，バイナリを再配布する場合は，依存ライブラリの著作権表示・LICENSE・NOTICEを保持し，Qt等の適用条件も別途確認してください．本一覧はすべての間接依存関係を網羅するものではありません．

## FusionVRMアイコン

`src/fusionvrm/resources/assets/fusionvrm.png` は本プロジェクト用に生成AIで作成した図案を縮小・整形したものです．外部のアイコン素材は使用していません．

- VoxLock (Apache-2.0), https://github.com/arbazsiddiqui/voxlock — optional-at-runtime target-speaker extraction; installed as a Python dependency, model downloaded separately.

- three-procedural-locomotion v0.11.1 — Copyright (c) 2026 Pablo Mesquida．MITライセンス．上流LICENSEは上記リンクを参照し，ビルド時にライセンス文を同梱します．

- xpbd-body — Copyright (c) 2026 opaopa6969．MITライセンス．上流LICENSEはビルド時に収集・同梱します．参照用ライセンス文は `src/fusionvrm/resources/licenses/xpbd-body-MIT.txt` にも収録しています．

## 外部モーション生成サーバ

- 推奨：[Text-to-VRMA（姿勢制約対応Fork）](https://github.com/takago/text-to-vrma)．Docker Composeで導入できます．
- 本家：[Text-to-VRMA](https://github.com/Kirakun0328/text-to-vrma)．本家およびNVIDIA ARDYの開発者の皆様に感謝します．外部サーバのコード・モデルはFusionVRMとは別のライセンスに従います．
