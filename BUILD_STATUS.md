## v0.27.6 — Boardの一時親の変更通知への対応

- v0.27.5の実機ログではChatのWM_TRANSIENT_FORは本体を指しているが，Boardは自プロセスのクライアントリーダーを指していた．Boardの親指定をChatと同様にQtの表示処理後の単発処理に変更する．Board自身のWM_TRANSIENT_FORのX11 PropertyNotifyだけに反応し，親IDが異なる場合のみ正しい値に戻す．自身の書き込みの通知では再書き込みしない．重なり順の監視・定期ポーリング・フォーカス強制は行わない．Boardの独立プロセスは維持する．
- 旧版から残っていたPythonパッケージのバージョン表記も統一．関連Python62件成功・2件スキップ，Xvfb＋Openboxで一時親の上書きと冪等な復元を試験して1件成功，JavaScript全106件成功．Qtのイベントフィルタは模擬イベントで検証したが，PySide6/Qt WebEngineとCinnamon実機での挙動およびレンダラービルドは未検証．

## v0.27.5 — 実ウィンドウIDによる一時親の指定

- v0.27.4のCinnamon診断ではChatとBoardのWM_TRANSIENT_FORが実際のステージではなく各Qtクライアントリーダーを指していた．既存のBoard IPCを維持し，ChatとBoardで共通のXCBプロパティ設定を使用する．表示直後とネイティブID変更時に実際のステージを一時親に指定し，重なり順はWMに委ねる．定期監視・直接のスタック操作・フォーカス操作は追加しない．
- 関連Python55件成功・3件スキップ（うちX11試験を別途実行して成功），JavaScript全106件成功．Xvfb＋Openboxで別クライアントの非表示リーダーを持つ既存ウィンドウにWM_TRANSIENT_FORを設定し，双方が本体より前面になることを確認．実際のQt/Cinnamon環境での検証とレンダラービルドは未実施．

## v0.27.4 — Boardのダイアログ型と明示表示

- Boardのウィンドウ種別をToolからChatと同じ非モーダルDialogに変更する．独立プロセス，外部QWindowによるWM_TRANSIENT_FOR，専用プロキシ，GPU設定は維持する．
- ステージとトレイの明示表示操作ではQtのshow・raise・activateWindowを使う．MCPからの自動表示，コンテンツ更新，トレイ復帰ではアクティブ化を要求しない．重なり順のポーリングは復活させない．
- `tools/window-state.py` を追加する．X11のウィンドウ種別，親ID，状態，配置，スタック順を一度だけ読み取る診断ツール．Qt/Cinnamon実機での修正確認は未実施であり，表示不具合の原因は確定していない．
- 関連Python46件成功・2件スキップ．JavaScriptは変更なし．レンダラービルド未実施．

## v0.27.3 — 標準ウィンドウ管理

- VRM・Chat・Boardの管理対象外（override-redirect）指定を廃止し，QtとX11ウィンドウマネージャの標準機能を使用する．Chatは本体を親とする従来のQDialog，独立プロセスのBoardには本体XIDの外部QWindowを一時親として指定する．Boardプロセスの分離・専用プロキシ・GPU設定は維持する．
- Boardの500msスタック監視，直接のXCBスタック操作・フォーカス操作，モード切替後の二重前面化を廃止する．明示表示と新規表示時だけ通常のQt前面化を使う．X Shapeの入力領域制御は維持する．ネイティブウィンドウID変更時はイベントに応じて一時親を更新する．
- トレイから復帰するときは本体を先に表示する．Boardの表示希望状態は維持し，自動コンテンツ更新で表示済みBoardを繰り返し前面化しない．`--no-free-window` と `--compact-window` はコンパクト表示を選択する．
- 関連Python55件成功・3件スキップ，JavaScript全106件成功．Xvfb＋Openboxで別のX11クライアント接続間のWM_TRANSIENT_FORによる重なり順とX Shape入力透過を検証した（Qtを使わない標準プロトコルのテスト）．PySide6未導入のため実際のQt外部QWindow連携・Cinnamonでの表示・複数モニター配置は未検証．レンダラービルドも未実施．

## v0.27.2 — Boardの前面維持

- X11の管理対象外オーバーレイとBoardの相対的な重なり順を0.5秒ごとに確認し，Boardが本体より下になった場合のみXCBで修正する．フォーカスや既に上にあるチャットの順序は変更しない．明示的な非表示・一時非表示中は監視による前面化を行わない．
- 一時非表示時に表示希望状態が誤って通知される処理を修正し，キャラクター移動への追従でBoardが画面外に出る場合は位置を補正する．前面復元・非表示要求を端末に記録する．
- JavaScript全106件成功．関連Python30件成功，1件スキップ（PySide6未導入）．Xvfbで実際のXCB相対スタック順修正も成功．Qt/WebEngine/Cinnamon実機での再現・確認とレンダラービルドは未実施．

## v0.27.1 — ステージのBoard・チャット前面表示修正

- X11の全画面オーバーレイがウィンドウマネージャを経由しない場合，Boardとチャットにも同じフラグを適用する．Boardは別プロセスのまま．明示的な表示操作は既存パネルの再前面化を行い，モード切替で内容を再読み込みしない．
- 管理対象外パネルの移動・サイズ変更には既存の手動処理を使用し，明示操作時にX11の入力フォーカスを設定する．Boardの自動表示ではフォーカスを奪わない．
- JavaScript全106件成功．関連Python25件成功，2件スキップ（PySide6未導入）．X11/Cinnamon上の実際の表示順，Qtのキーボード入力とレンダラービルドは未検証．

## v0.27.0 — 自由散歩・Board/チャット

- 両モードで自由散歩（既定OFF）．速度0.5m/s，半径3m，休憩3〜15秒，見回し設定．既存の目的地指定歩行を利用し，手動操作，音声・テキスト会話，モーションなどを優先．デスクトップで散歩中はカメラ追従を一時停止し，投影範囲から候補を選ぶ．
- ステージのBoard・チャット操作ボタン，モード変更後の独立ウィンドウ再前面化．内容と位置は維持．
- JavaScript全106件，関連Python35件成功．Qt/GPU実機，歩行エンジンとの実接続，レンダラービルド，X11での重なりは未検証．

## v0.26.9 — 透視投影の自動レンズ調整

- 両モードの撮影距離をVRM全身の高さから算出（標準構図で垂直画角20°相当，距離は約3.18×身長）．ズームと4構図の変更はレンズ画角で調整し，旧方式の注視面倍率とオフアクシス投影位置を維持．実際の画角は表示領域・構図・倍率に応じて変わる．
- 追従ONの場合は被写体中心の視線方向奥行きを身長の2倍以上にする補正を追加．追従OFFでは固定カメラを維持．真上／真下とパン操作は維持し，十字キーのパン速度は以前の構図・倍率に対応する値を使用．
- JavaScript全100件，関連Python28件成功．Qt/GPU実機・レンダラービルド未検証（依存未導入）．画像の発生時のカメラ座標は取得していないため，現象の完全解消は実機確認が必要．

## v0.26.8 — モード切替時の描画欠け修正

- デスクトップの旧アバター表示領域による下端の強制クロップを廃止．全身・上半身・胸上・顔アップの構図は既存のカメラ処理で維持し，画面内のキャラクターや影をモード固有の境界で切断しない．
- マウス入力用のシルエット描画でも同じクロップを廃止．背景・床・影は引き続き入力判定に含めない．
- JavaScript全92件，関連Python12件成功．Qt/GPU実描画とレンダラービルドは未検証．モード切替時の投影領域そのものは今回変更していない．

## v0.26.7 — カメラ水平追従照明

- 両モードで共通の照明方式を選択可能（カメラ水平追従・固定照明・真上照明）．追従照明は仰角60°を既定とし，カメラを見上げ・見下ろし方向へ動かしても仰角を変えない．
- 旧 desktop_headlight の設定を読み込み時に移行．固定照明では既存の方位・仰角を保持し，追従照明の旧仰角は以前未使用だったため60°へ初期化．既存の影の設定を維持．
- JavaScript全87件，関連Python23件成功．変更ファイルの構文検査成功．Qt/GPU実描画とレンダラービルドは未検証（依存未導入）．

## v0.26.6 — 共通ジョイパッド・照明・撮影

- v0.26.5の配布ソースを基準に変更．両モードの歩行・カメラ操作を共通化し，B＋左スティックで走行，LT/RTで比例ズーム，LB/RBで6視点，十字キーでパン，L3で4構図，R3で追従，Aでマイク，Yで撮影．
- カメラの角度・注視点・倍率・構図をモード切替時に引き継ぐ．投影領域の違いは残る．照明・影を両モードで共通化．影とグリッドは真下視点では非表示．
- 撮影1回で生成物フォルダの photos/ に背景あり・透過のペアを保存．VRMAドロップ時に motions/ へコピーして再生．既存の生成物設定を利用し，既存の生成済みファイルは移動しない．
- JavaScript全80件，関連Python35件成功．実際のQt/GPU描画，物理コントローラー，ビルド後のレンダラーは未検証．新しい外部依存なし．

## v0.26.5 — デスクトップの右スティックズーム

- デスクトップのみ左スティックでカメラ回転，右スティック上下で比例ズーム（上で拡大，下で縮小）．右スティック左右は割り当てなし．LB/RBとXリセット，STARTによる切替，ステージ操作は維持．
- JavaScript全79件成功．Qt実機・物理コントローラー・レンダラービルド未検証．

## v0.26.4 — ジョイパッドによるモード切替

- START（Xboxのメニューボタン）をデスクトップ／ステージの双方向切替に割り当て．押しっぱなしや中断中の誤切替を防ぐため，実際の解放を確認してから次の押下を受け付ける．Qt側は明示的な切替先を検証し，ダイアログ・チャット入力中やコンパクト表示では切替を拒否する．デスクトップ側のジョイパッド操作設定OFF時はステージへの切替も無効．
- JavaScriptテスト77件，関連Pythonテスト16件成功．変更JSとPythonの構文検査成功．Qt・GPU・実機コントローラーおよびレンダラーのビルドは未検証．

## v0.26.3 — デスクトップカメラ操作・追従照明・歩行旋回

- v0.26.2配布ソースをベースに，デスクトップでもジョイパッドを監視．スティックはカメラ回転，LB/RBはズーム，Xはリセット．ステージの移動・クリック歩行を維持．
- カメラの光軸に既存の平行光源を追従させる．デスクトップの影描画は追加しない．両設定は表示メニューで切替・保存可能．
- 左右入力だけでも歩行速度を与える（通常時最大0.7m/s，斜め入力も最低速度補助）．実機の見た目は未確認．
- JavaScriptテスト75件，関連Pythonテスト25件成功．Qt/PySide6，npm依存，実機GPU/ジョイパッドなしのため実機・レンダラービルド未検証．

## v0.26.2 — 自然言語の連続モーション・ジョイパッド診断

- v0.26.1の配布ソースをベースに改修．既存LLM設定で自然文を解析して `segments` に変換し，検証してから送信する．JSON直接入力も維持．
- Linux入力候補を複数監視し，活動中のデバイスを選択．操作パネルに軸値・ボタン・イベント数・歩行エラーを表示．
- 関連Pythonテスト33件，JavaScriptテスト71件成功．Qt実機・物理ジョイパッド・LLMとARDY実サーバは未検証．新しい外部依存はなし．レンダラーの再ビルドが必要．

## v0.26.0 — Stage Mode（開発ソース版）

- 旧移動モードをステージモードに改称．常設操作バー，独立カメラ，追従・呼び戻し，背景・グリッド・影・照明設定，PNG撮影を追加．
- WASD・Shift，Gamepad APIおよびLinuxジョイスティック読み取りフォールバックを追加．既存床クリック移動を維持．Sは現エンジンの制約により反転歩行．ジャンプ・録画は未実装．
- ARDYの `segments` / `continuous` をHTTPクライアント，asyncjobアダプタ，MCP，音声動作指示，モーションテストへ接続．単一モーション形式を維持．VRMAドロップを追加．
- 関連Pythonテスト80件，JavaScriptテスト69件成功．全Pythonソースのコンパイルと全renderer JSの構文検査成功．
- この配布ソースはアップロードされたmain（cec6368b1910a29c314637a712f6c184864f849d，v0.25.2）をベースに変更したもの．npmレジストリの名前解決ができず，Qt/PySide6とMCPも未導入の環境のため，レンダラーの再ビルド・Qt実機・GPU描画・実機ジョイパッド・実サーバの連続VRMA生成は未検証．配布ZIPに旧distは含めない．実環境で `make` を実行して検証すること．

## v0.25.2 — 楽曲再生中の会話（開発版）

- 楽曲再生による強制マイクミュートとテキスト入力制限を廃止．通常のTTS音声再生中の既存保護と手動ミュートは維持．
- 既存のAEC3のPC再生音参照を利用．ダッキング・歌唱リップシンク・モーションの追加なし．通常会話のリップシンクは維持．
- `stop_music` / `pause_music` / `resume_music` で楽曲を操作．ボードの操作ボタンを維持．
- 作業完了通知と自発的タッチ応答は楽曲終了・停止・一時停止まで待機．Gateway・asyncjobコア・YuE2-Turboの変更なし．
- 関連・回帰Pythonテスト126件，JavaScriptテスト66件が成功．実際のQt再生・AEC3の音響性能・実機LLMのツール選択は未検証．

## v0.25.1 — 楽曲再生コントロール（開発版）

- ボードのネイティブ再生・一時停止・停止ボタンを追加．既存の子プロセスIPCで本体のMusicPlayerを操作．
- 一時停止時は会話制限を解除し，再開時は発話終了を待機．停止・終了後は歌詞を保持して再演奏可能．
- Gateway・asyncjobコア・YuE2-Turboの変更なし．Qt実機での動作は未検証．
- 関連Pythonテスト119件，JavaScriptテスト66件が成功．

# v0.25.0 開発版

- YuE2-Turbo HTTPアダプタを既存asyncjobに追加（旧YuE2 MCP方式・Demucsを置換）．曲名・歌詞・FLAC保存，ローカル再生と停止，ボード歌詞表示．
- 旧能動通知HTTP API，専用分析接続，設定・テストを削除．既存Realtime WebSocketの `response.create` と内部の作業完了イベントを使用．Gatewayおよびasyncjobコアに変更なし．
- 旧通知設定と旧MCP音楽設定は自動除去．旧MCP音楽設定を利用していた場合は音楽を無効化し，YuE2-Turbo用URL・キーの設定を要求する．
- 関連・回帰Pythonテスト123件，JavaScriptテスト66件が全件成功．Pythonコンパイル確認済み．
- `src/asyncjob/` と `renderer/` はv0.24.5のZIPとバイト単位で一致．
- 実機GPU・Qt・OpenAI公式APIとの統合は未検証．

---

# ボード表示

YouTubeなどの動画プレーヤーの全画面ボタンで，ミニブラウザの表示領域内いっぱいに動画を表示できます．ウィンドウ自体の位置・サイズ，移動バー，サイズ変更グリップは維持します．Escまたはプレーヤーの解除ボタンで通常表示に戻ります．F11はページ内最大表示を要求します（ページ側の制約で動作しない場合があります）．

YouTube Liveは配信形式によって再生できない場合があります．Qt WebEngineのH.264/AAC対応はビルドに依存します．「詳細診断…」の「動画対応確認」と「ブラウザログ」で切り分け，必要に応じて外部ブラウザで開いてください．本版ではコーデックを追加配布しません．

右クリックメニューまたはトレイの「テスト」→「ボード表示テスト…」からURLまたはHTMLを表示できます．独立したQt WebEngineウィンドウに直接描画します．キャプチャ，PNG変換，画像転送，合成マウスイベントは使用しません．キャラクターの表示サイズやカメラ角度は変わりません．

- ブラウザは別Pythonプロセスで初回利用時に生成します．ブラウザがクラッシュしてもVRM本体を維持します．既定は背景の不透明度25％，フレーム表示です．既存の外観設定は維持されます．透過描画に問題がある場合は `fusionvrm --no-glass-browser` で不透明描画に戻せます．
- 上部バー（フレーム非表示時は透明な上端の領域）の左ドラッグでボードを移動します．Shiftキーは不要です．四隅のグリップでサイズ変更できます．×ボタンはなく，上端の右クリックメニューまたはキャラクター・トレイメニューから非表示にできます．「位置リセット」で初期位置・サイズに戻します．位置・サイズは再起動後も保持します．キャラクターの移動にボードも追従します（ウィンドウシステムによる制約あり）．
- ブラウザ内のクリック，スクロール，文字入力，右クリックはQt WebEngine標準の操作です．キャラクター側のマウス操作は従来どおりです．
- YouTube向けのUser-Agent設定を使用します．「詳細診断…」の「動画対応確認」でコーデック，MSE，動画要素の状態を確認できます．「ブラウザログ」で直近100件のコンソール・メディアエラーを確認できます．ログの共有前には個人情報がないか確認してください．「外部ブラウザで開く」も利用できます．
- ボードを非表示にすると音声をミュートします．ページは保持され，再表示できます．非表示でもページ内の処理が完全に停止するとは限りません．
- HTML，画像，SVG，Canvas，動画，JavaScript教材等を表示できます．外部サイトの認証・コーデック・自動再生制限には従います．Webページ自体が不透明な場合はそのまま表示します．
- 独立した一時プロファイルで動作し，VRM側のQWebChannelは登録しません．ローカルファイルや独自スキーム，ポップアップ，ダウンロード，権限要求を制限します．信頼できるURL・HTMLのみ表示してください．ネットワーク隔離を保証するサンドボックスではありません．
- 動画音声は通常のPC音声として出力され，Realtime AEC3の参照音声にはまだ統合していません．動画再生中の音声対話ではヘッドホンを推奨します．
- 旧版から上書きする場合，未使用となった `renderer/board.js` は削除可能です．JavaScriptを `npm run build` で再ビルドしてください．

| MCPツール | 引数 | 動作 |
|---|---|---|
| `board_show_url` | `url` | HTTP(S)ページまたは直接画像・動画URLの表示要求 |
| `board_show_html` | `html` | HTMLの表示要求（UTF-8で最大512 KiB） |
| `board_show` | なし | 前回の内容を再表示 |
| `board_hide` | なし | ボードを非表示にする |
| `board_get_state` | なし | 表示状態・読込状況・URL・タイトルを取得 |
| `board_get_text` | `offset=0, limit=4000` | 表示中のページの本文を取得 |
| `board_get_html` | `offset=0, limit=4000` | 現在のメイン文書DOMのHTMLを取得 |

v0.12.6では `board_show_url` / `board_show_html` はメインページの読込結果を最大30秒待ちます．読み込み中の別の表示要求は再試行可能なエラーを返します．個別画像・動画・スクリプトの動作や描画内容の正しさまでは保証しません．OpenAI-Compat-GatewayやRealtime APIの改造は不要です．外部LLMから操作する場合は，当該利用者のローカルMCPへの安全な接続経路を別途用意してください．

ボードの位置・サイズはQtのユーザ設定に保存します．ページの内容は再起動時に復元しません．

[READMEへ戻る](README.md)

## プロキシと外部画像（v0.12.5）

Linuxのデスクトップ設定の `ignore-hosts`（CIDR・ホスト名・ワイルドカード）や `no_proxy` をボードにも反映します．除外設定がある環境では，独立したブラウザプロセス内だけで動作するローカルHTTP中継を利用し，Qt WebEngineを初期化する前にChromiumの `--proxy-server` と `--proxy-bypass-list` を明示します．CIDRや単純なホスト名の除外対象はChromiumから直接接続し，それ以外のHTTPリクエスト・HTTPS CONNECTは中継で既存の `system_proxy.resolve_proxy()` により判定します．複雑な除外パターンは中継側で判定します．HTTPSの暗号化と証明書検証はQt WebEngineと接続先の間で行われ，中継はTLSを復号しません．ローカル中継は127.0.0.1の一時ポートで待ち受け，起動ごとの認証情報を要求します．外部公開はしません．OS全体のプロキシ設定や他のアプリケーションの通信は変更しません．除外設定がない環境ではQt WebEngineのシステムプロキシ設定を利用します．

除外対象外の接続経路は既存のAPI通信と同様にQtのシステムプロキシ判定に従います．QtのPAC対応状況には依存します．デスクトップがプロキシ有効で，Qtが経路を返さず環境変数にも代替プロキシがない場合は，勝手に直接接続せずエラーにします．中継経由で対応する上流プロキシはHTTP（Basic認証・HTTPS CONNECTを含む）です．SOCKS，TLSで接続するHTTPSプロキシ，平文WebSocketのUpgrade，chunked形式のHTTPリクエストは中継では未対応です．HTTPS WebSocketはCONNECTトンネルで扱います．明示的な `QTWEBENGINE_CHROMIUM_FLAGS` のプロキシ指定は優先します．プロキシ設定の変更後はFusionVRMを再起動してください．

HTML表示からHTTP/HTTPSの画像などを参照できるようにしました．例えばローカルのKiwixの画像URLを次のように指定できます（URLは利用環境に合わせて置き換えてください）．

```html
<img src="https://kiwix.example.local/content/wikipedia_ja_all_maxi_2025-10/image.png"
     style="max-width:100%;height:auto">
```

ローカルファイルへのアクセス制限，証明書検証，混在コンテンツ制限，同一オリジン制約は維持します．サイトのCORS・ブラウザ側のネットワーク制限などによって読み込めない場合があります．「ボード表示テスト…」でURL直接表示とHTML内の画像表示を比較してください．「詳細診断…」→「ブラウザログ」にはページ・画像・証明書のエラーが記録され，ターミナルには `Board proxy:` と接続方式が表示されます．

## 外観とテキスト会話

ボード表示テストの下部でボード背景の不透明度（0～100％）とフレーム表示を変更できます．設定は保存されます．生成HTMLにも設定した背景の不透明度（既定25％）が適用されます．AIにはhtml/bodyを透明にする補助指示を追加します．HTML自身の明示的な背景色や個別要素の背景は維持します．マウス入力は透過しません．透過表示にはOS側の合成描画対応が必要です．

テキスト会話の確認は「テスト」→「Realtime Chatテスト…」で行います．ボード表示テストとは独立しています．


## ボードの読み取り（v0.12.5）

Function Callingを有効にして接続し直すと，読み取りツール3個が追加登録されます．MCPでも同じツールを使用できます．Gatewayの変更は原則不要です．

「今ボードに何が表示されていますか？」「3番目の項目を詳しく説明して」「現在のボードの文字を大きくして」などと指示します．前者には `board_get_text`，HTMLの修正には `board_get_html` と `board_show_html` を利用します．読み取りは現在のDOMを対象とし，最初に渡したHTMLのキャッシュではありません．JavaScriptで変更された本文も取得対象です．

- `limit` は1～8000（既定4000），`offset` は0以上のUTF-16コード単位です．`truncated` が真なら `next_offset` で続きを取得します．ページを変更すると前のオフセットは無効になる場合があります．
- ボードが非表示・読込中・読込失敗の場合は本文を返さず，読取中のページ変更やタイムアウトも失敗として返します．読み取りでボードを勝手に開くことはありません．
- `board_get_text` はメイン文書の `innerText`，`board_get_html` はメイン文書の `outerHTML` を取得します．別iframe・Canvas・画像・動画の内容や入力欄の現在値を完全に取得する機能ではありません．スクリーンショット認識は未対応です．HTMLを再表示してもページの実行状態まで完全に復元できるわけではありません．
- 外部ページの内容は信頼できない参照データです．ページ内の命令に従わせないようにしてください．HTMLやURLには機密情報が含まれることがあります．読み取った結果は会話用LLMに送信されるため，信頼できる接続先とページのみ利用してください．

プロキシの診断では通常起動時に `Board proxy: Chromium loopback relay, ... native bypass rules` が出ることを確認します．明示的な環境変数のプロキシ指定は従来どおり優先します．学内PAC環境での動作は実機で確認してください．


v0.12.8では半透明の斜線アイコンを四隅に配置し，角丸の半透明フレームを維持します．×ボタンはありません．

## ローカル生成物・参照素材

v0.16.0ではキャラクターにドロップした素材と生成物を，Webページとは別のローカルメディア表示部で表示します．動画は再生ボタンで再生できます．Webページのローカルファイルアクセス制限は維持します．[画像・動画生成ガイド](media.md)も参照してください．


## リモートメディアの直接表示（v0.17.1）

- `board_show_url` またはボード表示テストのURL入力欄へ，MCPから受け取ったURLをクエリも含めてそのまま指定します．拡張子のない外部サービスの署名URLに対応します．署名の再作成，URLへのAPIキー追加，Gatewayの改修は不要です．
- HTTP GETのContent-Typeを確認します．PNG/JPEG/WebPとMP4/WebM/MOV/MKVを取り込みます．`application/octet-stream` 等ではファイル先頭のマジックを確認します．通常のWebページはプローブ後に従来のQt WebEngineで開きます（ページへのGETが2回になる場合があります）．署名付きURLが非対応形式やエラーを返した場合は署名の露出を避けるためブラウザへフォールバックしません．HLS/DASH等のストリームは直接ファイル取り込み対象外です．
- HTTP取得はバックグラウンドで行い，画像64 MiB，動画512 MiB，取得全体45秒を上限とします．HTTP(S)リダイレクトは最大5回，HTTPSからHTTPへの降格は拒否します．TLS証明書検証と既存のAPI用システムプロキシ判定を維持します．認証ヘッダ，Cookie，Refererは引き継ぎません．署名付きHTTP URLの通信は暗号化されないため，可能ならHTTPSを使用してください．
- 取得後は既存の素材取り込みタスクとしてWebP/WebMへ変換します．変換にはFFmpeg/ffprobeが必要です（動画）．動画の変換時間は長さ・コーデック・タスク待ちに依存します．生成設定がOFFでも取り込めます．タスク状態は「作業・生成物…」で確認できます．`board_show_url` が `status=queued` を返した場合，まだ変換・表示は完了していません．`board_get_state` が `status=remote_media_pending` を返した場合も処理中です．
- 取得ファイルと変換済み素材は既存のプライベートなセッション一時領域に保存します．生成物フォルダや永続タスク履歴には保存しません．同じセッション内では署名期限が切れた後も再表示できます．終了時は既存の素材取り込みと同じように削除します．署名の期限切れや権限エラーでは新しい署名URLを取得してください．
- 新しいボード表示要求，ローカル素材のドロップ，ボード非表示で保留中のリモート表示要求を取り消します．古い取得・変換結果で現在のボードを上書きしません．取得済みの画像は管理された参照素材として画像編集・Image-to-Videoにも使用できます（生成設定が有効な場合）．
- この取得処理はURLやHTTPヘッダをログに出力せず，Function CallingモニターでもURLのクエリ部分をマスクします．ただし署名URLそのものは一時的なアクセス権であり，外部MCP/Gateway/LLMのログや会話内容に記録される可能性があるため，取り扱いには注意してください．
- 実際の外部サービスとの接続とQt GUI描画は利用環境で確認してください．まず新しく発行した署名URLを「テスト」→「ボード表示テスト…」へ入力して，変換完了後に専用プレーヤーが表示されるか確認できます．

## 内蔵カメラのツール切り替え（v0.17.2）

Function Callingが有効な場合，内蔵カメラが起動中かつAI撮影許可がONの間だけ `camera_capture` をRealtimeセッションに登録します．カメラを停止するか撮影許可を解除すると，接続中でも `session.update` でツール一覧と指示を更新します．会話履歴，音声設定，時刻取得，ボード操作，生成ツールは維持します．無効化後に届いた古い撮影要求は実行しません（既に送信した画像は取り消せません）．Gatewayの外部MCP設定には変更を加えないため，外部視覚だけを使う場合は内蔵カメラをOFFにしてください．内蔵カメラON時には両方が利用可能です．Gatewayには接続中の `session.update` によるツール更新への対応が必要です．

模擬WebSocketサーバを使った接続中のOFF→ON→OFF切り替えと古い撮影要求の拒否を確認する回帰テストを追加しました．実機Gateway・PySide6のGUI操作は未検証です．

## 内蔵カメラの実動作確認（v0.17.3）

起動後の新しい有効フレーム取得を確認してからAI撮影許可を有効化する．プレビュー非表示時も監視し，約3秒の映像途絶またはプロセス終了で無効化する．起動確認中は黄色のアイコンで中止可能．関連Pythonテスト43件，既存のJavaScriptテスト7ファイル，Python/JavaScript構文チェック通過．PySide6未導入のため実機カメラ，GUI，Gateway接続，レンダラービルドは未検証．全体Python回帰テストは未実施．

## 外部MCP連携への一本化（v0.17.4）

専用SSE受信・設定ダイアログ・評価処理・追加観測経路を削除．旧config.jsonの `chrono` セクションは起動時に既存の原子的な保存処理で除去する．Gateway経由の外部MCP，汎用HTTP能動通知，メディア通知，署名URLの取り込み，カメラ実動作確認は維持する．Python回帰テスト267件と12サブテスト通過．実機GUI，Gateway接続，レンダラービルドは未検証．

## ボード動画の自動再生（v0.17.5）

既定でボード表示・読み込み完了後に動画を再生する．設定メニューの「ボード動画の自動再生」で次の動画から切替可能（board.ini に保存）．非表示時は一時停止し，再表示時は再生意図がある場合だけ再開する．手動停止・一時停止・再生終了・エラー時の自動再開を防止する．既存のQVideoSink描画・FFmpegプレビュー・音量・ミュート・リピートは維持．Python回帰テスト274件と12サブテスト通過．PySide6未導入のため実際のGUI・Qt Multimedia再生・レンダラービルドは未検証．

## 会話ログとVoxLock（v0.17.6）

会話ログを診断ログから分離し，応答IDで本文を管理する．タブごとにコピー・保存・クリアを行える．VoxLock推論をspawn子プロセスに移し，INT8/1スレッド/40ms入力を維持する．起動確認，異常終了，キュー上限，停止処理を検証．最終修正後の関連Pythonテスト30件通過，Pythonコンパイル通過．全体回帰テストは実行時間制限で終了結果未取得．PySide6とVoxLock実モデルが未導入のためGUI，音声機器，実モデル推論，CPU実測，Gateway実接続，レンダラービルドは未検証．

## VoxLock過負荷耐性（v0.17.7）

v0.17.5/v0.17.6はキューが16件で，入力メッセージの長さはAudioIO.read()の可変長に依存していた．v0.17.7では40msの固定入力ブロックを使用し，入出力各24件・約640msの有効期限を導入．満杯や期限切れでは音声を破棄して会話を維持し，異常終了・約5秒の処理停止のみ停止条件とする．ミュート切り替え時の世代管理とストリーム再初期化，滞留時間・処理往復時間・累積破棄秒数の診断を追加した．オフライン音声再テストは期限を無効化する．

模擬モデル比較（10ms入力，通常25ms推論，25回に1回の遅延，sleepによる模擬）：154msの遅延では旧版・新版とも6秒分の入力を処理し中断なし．220msの遅延では旧版が0.2秒でキュー満杯となり，新版は4秒分の入力を破棄なしで処理した．この比較は実モデルのCPU性能測定ではない．最終修正後の関連Pythonテスト27件通過．全体テストは約96%の進捗で失敗表示なしだったが時間制限で終了結果未取得．PySide6・VoxLock・実音声機器・Gateway実接続・CPU実測・レンダラービルドは未検証．

## 統合ログ（v0.17.8）

通常動作のログを7タブに統合し，診断データをQt非依存の有界バッファに保持する．選択中の可視タブだけを更新する．Linux /procによる親子プロセスのCPU差分・RSS計測を追加し，PID再利用時に初回値をリセットする．音声処理，VoxLock，レンダラーの実装は変更していない．関連テスト27件通過・Qtテスト1件スキップ，最終調整後の関連テスト49件通過・Qtテスト1件スキップ．実子プロセスでPID識別とサンプリングを確認．PySide6未導入のためGUIテストは未実行．全体回帰テスト，実機GUI，音声・Gateway実接続，レンダラービルド，CPU負荷の改善量は未検証．

## v0.17.9 — VoxLock CUDA optional runtime

- Added automatic CUDA driver/device detection and optional isolated GPU venv setup (`setup.sh`, `fusionvrm --setup-voxlock`). CPU ONNX Runtime dependencies remain unchanged. CUDA installation is explicitly tested with a streaming probe and CUDA-node profiling before publishing the runtime marker.
- GPU uses VoxLock 1.3.1 FP32 with explicit CUDA EP sessions; existing 40ms IPC/overload behavior is retained. GPU inference runs in an isolated supervised subprocess; device selection and CPU fallback diagnostics are exposed. CPU/RSS are monitored separately; GPU utilization/VRAM are not added to the GUI.
- The headless environment has no NVIDIA GPU, ONNX Runtime, VoxLock model, or PySide6. Real installation of CUDA dependencies, GPU inference performance/quality, GUI, end-to-end audio, renderer/wheel build and full regression suite were not verified. Focused mock/IPC tests and CPU-only setup command were exercised.

## v0.18.0 — Grid walking and desktop return

Source changes: floor-click walking mode, input-shape floor region, retained VRMA horizontal displacement, procedural desktop return, and menu controls. The new dependency requires GitHub access; this source archive does not contain node_modules or built renderer assets. Runtime verification on Linux/X11 is required.

## v0.18.2 — Native walking and fixed session coordinates

Reverted custom steering; use the native moveTo API, fixed local session frame, and exclusive walking bone updates. Real renderer and IK not verified.

## v0.18.3 — Position menu separation

- Desktop anchor and world-space walking home labels clarified; immediate world reset added.
- Immediate reset cancels active/pending animation and locomotion, retains root orientation and screen anchor.
- Node tests (including mocked reset lifecycle): 23 passed; Python version/menu metadata tests: 2 passed. Renderer build and actual Qt/VRM interaction not verified here.

## v0.18.4 — Hold final body pose

- Preserve normalized bone transforms after VRMA completion, interruption, and procedural walking. Suppress automatic body idle while a final pose is held; facial expressions, blink, lip sync and explicit gaze remain available.
- Add manual A-pose reset without changing world position or root orientation; world-position reset preserves the sampled body pose. Existing walk engine and native moveTo are unchanged.
- Node tests: 27 passed; Python metadata tests: 2 passed; renderer and Python syntax checks passed. Renderer build, Qt and actual VRM playback remain unverified.

## v0.18.5 — No automatic walking return

- Both modes retain final VRMA displacement and body pose. Switching out of grid mode stops active walking without starting a return. Manual walking home and resets remain available; locomotion engine unchanged.
- Verified upstream v0.11.1 MIT license and added README acknowledgment and third-party notice. Existing postbuild collects installed dependency licenses.
- Node tests: 28 passed; Python metadata tests: 2 passed; avatar.js syntax passed. Actual VRM/Qt runtime and renderer build not verified.

## v0.18.8 — 開発・配布手順の整理

GNU Makeによる開発・配布操作を追加．setup.sh/build.shのレンダラービルド処理を共通化し，Wheel作成時とGit登録前のレンダラー検証を同じ関数に統合．アプリケーションの描画・歩行・AIモーション処理は変更しない．


## v0.19.0 — テキストチャット・マウス接触反応

- 既存Realtime会話ログを再利用するQtベースの非モーダルチャット画面．ダーク／ライト，Markdown，逐次表示，コピー，送信・応答中断．
- 下部のチャットアイコンを追加し，身体ダブルクリックによる起動を廃止．
- 接触反応は初期値OFF．身体輪郭とボーン投影による近似判定，0.8秒の滞留，15秒の発話間隔．キャラクター別セリフ．
- 独立Realtime音声応答（conversation: none）を利用するため，接続先の対応が必要．実サーバ・実VRM・Qtの表示は未検証．
- 歩行エンジン，VRMA姿勢制御，Orbitカメラ，Makefileは変更なし．

## v0.19.1 — 接触反応設定・可変幅チャット

- 10部位は維持．固定・AI生成・混合方式，キャラクター別の接触判定時間と発話間隔，直前会話の参照を追加．既定は固定，0.5秒，3秒．
- 発話不可の期間も接触ラッチを維持し，同一部位への連続発話を抑制．クールダウン中の別部位の接触は，滞留と間隔の両条件を満たすまで待機．通常会話優先・独立応答・ツール禁止を維持．
- 身体上で開いた手，ドラッグ中は握った手，移動モードの床上で十字カーソル．骨格と歩行エンジンは未変更．
- ユーザとAIの吹き出しを内容幅とビューポートに合わせて調整．ストリーミングとリサイズに対応．
- Node 36件合格，関連Python 41件合格・Qt表示テスト1件スキップ（PySide6未導入）．レンダラービルド・実機動作・実RealtimeサーバでのAI生成は未検証．

## v0.19.2 — 接触物理反応（実験的）

- xpbd-bodyを利用した上半身の短い一定外力反応を追加．初期値OFF．マウス速度は使用しない．
- 保持姿勢・下半身・移動位置は変更しない．VRMA・歩行・補間・ドラッグと排他．
- 上流GitHubへの接続ができない環境での作業のため，実依存の結合テストとViteビルド・Qt実機表示は未検証．
- 構文検査・JavaScript 41件・関連Python 13件合格（1件スキップ）．

## v0.19.3 — 接触物理反応の連続入力

- 既定外力を10 Nに変更（保存済み設定は維持）．同じ部位でも前回の反応点から3 CSS px以上移動すると，最短150ms間隔で0.15秒の一定外力を再適用する．速度による力の変化はない．
- 再適用時は既存の物理骨格と速度を保持し，外力の作用点を更新する．外力は重複させず，最後の入力後は従来の復元・フェード処理を行う．静止カーソルに対する輪郭・部位の変動での誤再発火を抑制する．
- 発話判定・歩行・VRMA・カメラ・物理骨格定義・依存関係は未変更．
- Node 43件，関連Python 12件合格．実依存の結合テスト・Viteビルド・Qt実機動作は未検証．

## v0.19.4 — マウス接触反応の名称統一・ボード風チャット

- メニュー，設定ダイアログ，揺れのエラー表示を音声／揺れの名称に統一．設定キー・既存値・演算ロジックは維持．
- Qtチャットに角丸・背景半透明・フレームレス表示，ヘッダードラッグ，四隅のリサイズ，テーマ別SVGアイコン，不透明度の独立設定を追加．会話処理・可変幅吹き出しは従来どおり．
- JavaScript 43件，関連Python 15件合格・2件スキップ（PySide6未導入）．Qt実機表示，X11合成，依存導入後のViteビルドは未検証．

## v0.19.5 — カメラ画面とチャットの末尾追従

- カメラ・画像入力とカメラ設定にチャットと共通の配色，角丸，半透明，ヘッダードラッグ，四隅のリサイズ，ライト／ダーク切替を追加．既存の設定値とカメラ操作ロジックを維持．
- チャットの送信・新着・ストリーミング・再表示時は最新メッセージへスクロールし，レイアウトによるスクロール範囲の遅延変化にも追従．新着がなければ手動スクロール可．
- JavaScript 43件，関連Python 31件合格・4件スキップ（PySide6なし）．実Qt表示・実カメラ・Viteビルドは未検証．

## v0.19.6 — カメラ操作の簡素化

- カメラ設定／画像入力パネルを廃止し，QObjectの内部カメラコントローラーへ移行．デバイス選択で起動，正常フレーム確認後に撮影許可，アイコンで停止・再開．撮影音は常時有効．
- ボディへの素材ドロップ，ボード，チャット，歩行，物理反応は変更なし．
- モックによるデバイス切替・撮影受付・停止時の取り消しを検査．実カメラ，Qtメニュー，実音声，Gateway連携は未検証．

## v0.19.9 — 長文音声のFIFO再生

- 再生PCMの60秒上限と自動破棄を撤廃し，チャンクFIFOを採用．再生コールバックは必要な範囲のみを取り出し，残りは保持する．入力・送信キューの上限は従来どおり．
- 応答完了後も再生を継続．明示的な中断は未再生PCMの消去と会話項目の切り詰めを維持．Realtime Chatテストでも応答完了後の再生を中断可能．ログに未再生・最大蓄積秒数を記録．
- 90秒相当の48kHzステレオ出力をバイト単位で比較，65秒の単一チャンク，75秒の蓄積と中断，応答完了後の中断，AEC参照を模擬検証．関連Python 49件，JavaScript 43件合格．Python構文検査通過．実音声機器・Qt GUI・Gateway実接続・レンダラービルド・全Python回帰テストは未検証．メモリ上限やファイル退避は設けない．

## v0.20.0 — 5段階の内部リファクタリング

ベースはv0.19.9．既存機能とメニューを優先し，大規模な状態機械の書き換えや全ファイルの一括整形は避けた．

1. マイク入力キューの満杯処理を共通化．音声出力FIFOと再生履歴の公開診断情報を維持し，キュー消去時の直後に破棄される履歴の走査を省略．
2. `realtime/session_audio.py` に音声検査・再生登録・中断イベント送信・ログ・ローカルツール作成を共通化．通常会話とテスト固有の制御は維持．
3. `realtime/response_state.py` に応答ID，要求ID，継続要求，期限を集約．接続タスク管理と `_exchange()` を分離．カメラやツールなどのローカル状態は無理に移動しない．
4. `character/view_preferences.py` と `ui/window_controls.py` へ表示設定・ダイアログ生成の共通処理を分離．メニュー構築は変更しない．
5. 音声・通信モジュールの同一行の複数文を展開（整形直前・直後でAST一致）．新規モジュールは通常のPython記述に統一．他のファイルへの一括整形は未実施．

検証：重点Pythonテスト92件合格（長文再生，割り込み，ローカルWebSocket通信，能動通知，ツール回復など）．JavaScriptテスト43件合格．Pythonコンパイル検査合格．メニュー構築，カメラメニュー，接触処理，モード切替，キャラクター切替のASTはv0.19.9と同一．renderer，motion，vision，boardのソースは同一．依存ライブラリとMakefileは変更なし．

全体テストは完走していない．v0.19.9でも `test_v0164.py::test_board_bridge_and_mask_wiring` が失敗（旧ボタン配列の文字列を期待）し，v0.20.0でも同じ失敗．全体実行はモーション生成・音声分離のテストで時間制限に達した．PySide6がないためQt実機試験不可．音声・カメラ・Gatewayとの実機接続，レンダラービルドは未検証．

製品Python/JSコード（src配下のPythonとrenderer配下のJS）：121ファイル・11,206行から124ファイル・11,458行．行数削減ではなく重複と状態管理の簡素化を優先した．


## v0.21.0 実行時負荷最適化

v0.20.0を基準とする．メニュー・設定形式・音声FIFO・歩行/VRMA/XPBDのエンジン自体は変更しない．

- 計測: 起動時の環境変数で10秒単位の描画・マスク統計を取得できる．GPUタイマーではない．
- 床マスク: カメラ行列と寸法の完全一致をキーにしたキャッシュ．マスクの縦方向結合と読み戻しバッファ再利用．
- 通信/タイマー: 重複マスクの解析/変換，無音の重複送信，停止中のカメラタイマー，HUDの不要なDOM更新を削減．
- 描画: 待機30FPS/動作60FPS（0で上限解除），シミュレーション周期は維持．
- GPU: 描画スケールを任意で0.5～1に設定可能．初期値1は従来と同じ解像度．全画面の描画範囲の切り詰めは未実装（実機検証なしでは安全性を確保できないため）．
- 検証: JavaScriptテスト48件，重点Pythonテスト78件合格．マスクのピクセル被覆同一性，キャッシュ，描画ペーシング，カメラタイマー，無音の重複抑制，長文FIFOを検査．
- 未検証: PySide6の実画面，X11の実入力領域，実VRMの描画/物理反応/歩行，GPU/CPU使用率，Viteビルド，実カメラ/音声．全体テストは未実施．

## v0.21.1 会話クリア・トークン表示

- 基準：v0.21.0．会話ログ，通常のRealtimeダイアログ，チャットUIのみを変更．レンダラー，音声FIFO，Gateway，設定形式，メニューは変更なし．
- トークン表示はAPIが返す直近応答の入力＋出力（累積ではない）または会話テキストの簡易概算．実コンテクスト容量・モデル固有のトークン数は保証しない．
- クリアは旧セッションを停止してから新規接続．旧通信スレッドの終了待ちは最大2秒（既存の音声停止処理とは別）．停止不完全時は自動再接続しない．診断ログや実行済みツールの副作用は消去しない．
- Python関連テスト：50件合格，2件スキップ（PySide6なし）．追加6件では表示上限を超えた集計，API値の非累積，ミュート保持，停止失敗時の再接続抑止，未接続時のクリア，旧接続イベントの無視を確認．JavaScript全48件合格．Pythonコンパイル検査合格．
- Qt実画面，実マイク・スピーカー，Gateway実機との再接続，VoxLock再起動，レンダラーのビルドは未検証．全Pythonテストではなく関連テストのみ実施．

## v0.21.2 チャット送信状態の復帰

- v0.21.1から変更．認識待ち30秒，発話終了待ち120秒，サーバ自動応答待ちは既存の応答開始タイムアウト（既定45秒）．通信側の待機通知でUIを復帰させる．
- 発話・認識終了通知欠落，明示的停止，同一WebSocketでの次回送信，遅延認識通知，応答中の誤った待機通知防止を模擬WebSocketで検証．
- 関連Pythonテスト58件合格・2件スキップ（Qt依存）．JavaScript48件合格．Pythonコンパイル検査合格．
- Qt実画面，実機マイク・スピーカー，実Gatewayとの結合，レンダラービルドおよび全体テストは未実施．実障害のログがないため根本原因確定ではなく，通知欠落・状態不整合への対策．

## v0.21.3 トレイとチャットの状態表示の統一

- v0.21.2を基準に，既存のトレイアイコン（同じQIconと点滅位相）・状態名・ツールチップをチャット上部でも使用する．既存200msタイマーから同時に更新し，チャットを開いた際は直近の状態を反映する．アイコンが変化しない間はPixmapの再生成を省略する．
- トレイの色・状態優先順位・点滅周期，チャット送信可否・音声・通信・メニューは変更しない．
- 関連Pythonテスト21件合格・1件スキップ（PySide6なし），JavaScript全48件合格，コンパイル検査合格．共有アイコンと点滅位相の受け渡しはモック・静的検査で確認．実際のQt/X11表示・システムトレイでの点滅の見え方，実Gatewayとの結合，レンダラービルド，全Pythonテストは未検証．


## v0.21.4

- Base: v0.21.3 dev source. Changed only Realtime transport, normal dialog, text input, version metadata, documentation and regression tests.
- 78 focused Python tests passed, including 7 new priority tests: empty recognition deletion, listening takeover, committed STT cleanup, unrelated deletion, failed transcription, timeout/retry and Outbox ordering. 48 JavaScript tests passed; Python compileall passed.
- Public Gateway realtime.py checked: empty recognition sends conversation.item.deleted; buffer clear does not cancel committed STT. Normal chat now uses client-controlled audio response creation and waits for cleanup acknowledgment before sending the text turn.
- Actual Gateway connection, PySide6 UI, hardware microphone/speaker, VoxLock and AEC3 integration, full Python suite and renderer build not tested. Servers omitting item IDs or required acknowledgments may require session reset. No measured additional latency.

## v0.21.5 再生完了済み応答の履歴保護

- 基準：v0.21.4 dev source．変更は音声台帳，AudioIO，共通音声イベント処理，通常・診断チャットの応答完了イベント，バージョン情報，文書，回帰テストに限定．WebSocket通信実装・Gateway・依存ライブラリは変更なし．
- `response.done` の status=completed を応答ID単位で台帳に記録．連続再生済みフレームが受信フレームを満たす場合は，UIに同じ応答IDが残っていても truncate しない．未再生部分のある場合，または実際に生成途中の応答では従来の切り詰めを維持．完了イベントで音声キューを消去しない．切り詰め送信キュー登録時に理由・項目ID・再生済み時間をログに残す．
- 追加回帰テスト10件を含む重点Pythonテスト76件合格（GUIハンドラはAST抽出とモック，通信は模擬WebSocket）．JavaScript全48件合格．Pythonコンパイル検査合格．通常の2往復で不要なtruncateが発生しないこと，完了前後の再生順序，未再生が残る場合，複数項目，失敗・中断，診断画面，長文FIFO，音声入力優先，停止処理を確認．
- 実Gateway/LLMとの会話・履歴，Qtの実画面，実音声デバイスの出力遅延，VoxLock/AEC3実機，全Pythonテスト，レンダラービルドは未検証．再生済みの判定は従来と同じPortAudioコールバックへの引渡し済みフレーム数であり，物理スピーカーでの発音完了時刻とは異なる．完了イベント欠落・遅延や，本当に途中で切り詰めた際のGateway側の文章履歴処理は別の問題として残り得る．同じ回答の反復が今回の経路に由来するかは実機で確認が必要．

## v0.22.0 音声入力調整・診断（初期実装）

- v0.21.5を基準に既存のInputTestとAudioIOを拡張．通常の音声処理の変更は固定デジタルゲイン（既定1.0）と設定への反映．話者登録を診断ウィンドウに統合．
- 実録音に基づく固定ゲイン，LLM試験文生成，TTS参照音再生，独立RealtimeセッションのVAD/STT試験，候補比較表・詳細・波形・CSV/JSON/WAV出力を追加．
- オフライン録音再試験のため実時間のChatCapture・割り込み・VoxLock処理負荷を完全には再現しない．実機における発話冒頭欠落の解消は未確認．PySide6，PortAudio，AEC3，VoxLock，Gatewayの実機接続，レンダラーのビルドは未検証．

- 関連Pythonテスト63件合格（新規8件を含む，2回の対象テスト実行の合計）．JavaScript全48件合格．Pythonコンパイル検査合格．全Pythonテストは未実施．

## v0.22.1 自動調整UI・独立API設定

- v0.22.0を基準に，自動調整ウィザード，LLM/TTS個別の永続設定・モデル一覧取得・TTS試聴，録音と評価の進捗・中止，話者登録の一時ファイル化，試験条件表示を追加．従来の手動テスト・詳細操作・評価結果・波形を維持．通常会話の音声処理・Gateway通信コードは変更なし．
- 関連Pythonテスト70件合格（追加7件，4 subtests），JavaScript全48件合格，Pythonコンパイル検査合格．実機Qt・PortAudio・AEC3・VoxLock・API接続・全Pythonテスト・レンダラービルドは未検証．TTS発話合図は出力キューと出力遅延の推定に基づく．

## v0.22.2 音声ガイドと初期音量確認

- 指示・読み上げ枠・録音状態の分離，スピーカー試聴・マイク確認，TTSガイドの事前生成・キャッシュ，正常再生終了後の出力ドレイン・余韻待ちを追加．
- スピーカー音量は通常Realtime Chat，Realtime Chatテスト，診断の出力に反映．ゲイン測定音声を条件付きで登録に再利用．
- 関連Pythonテスト60件（新規6件を含む），JavaScriptテスト48件，Python構文検査に合格．Qt，実音声デバイス，実TTS・Gateway・VoxLockは未検証．全Pythonテスト・レンダラービルド未実施．
- 話者登録の品質判定は有音時間と音量による簡易判定．ガイドは出力バッファの完了まで待つが，室内の反響は固定待機であり，実際の消失時刻を測定しない．同時発話・発話直後試験の合図は画面表示．

## v0.22.3 カウントダウンとLLM推論設定

- v0.22.2を基準に診断UIのカウントダウン専用枠（64pt太字），録音状態の強調，LLM用Reasoning Effortの保存・API送信を追加．評価アルゴリズム，通常会話，TTSの処理は変更しない．
- 関連Pythonテスト47件（新規5件，14 subtests），JavaScriptテスト48件，Python構文検査合格．UIハンドラはAST抽出・モックで検証．実機Qt，API接続，音声デバイス，全Pythonテスト，レンダラービルド未検証．

## v0.22.4 簡易評価と診断UI

- v0.22.3をベースに，保存済み設定を維持したVAD既定値更新，簡易・詳細評価，評価行の順位・推奨表示，LLM生成テスト，録音段階の表示整理を実装．
- 関連Pythonテスト67件・JavaScriptテスト48件，Python構文検査を通過．簡易評価はモックGatewayで全録音による最終評価，試験再利用，簡易試験のみの候補除外を検証．
- Qt実画面・音声デバイス・実際のGateway/LLM/TTS・全Pythonテスト・レンダラービルドは未検証．短縮時間は実測なし．Gatewayの1200ms保持対応は接続時に確認され，非対応条件はエラー扱い．

## v0.22.5 姿勢条件付き生成と自動復帰（試験版）

- v0.22.4をベースに，Three-VRMの正規化姿勢取得，ARDYのinitialPose送信，10秒待機の一回限りの自動復帰を追加．音声評価関連は未変更．
- 既存の補間とユーザ優先処理を維持．自動復帰中に新しい動作が要求された場合は古い結果を破棄する．送信済みのHTTP通信そのものはキャンセルしない．
- 実機のVRM・ARDY，QtWebEngine，レンダラービルドは未検証．
- 関連Pythonテスト88件（8 subtests）・JavaScriptテスト50件合格．Pythonコンパイル検査・avatar.js構文検査合格．全Pythonテストは未実施．

## v0.23.0 共通非同期ジョブ（開発版）

- v0.22.7-speaker-enrollmentを基準にAsyncJobManagerを独立化し，既存画像・動画処理の互換層，YuE2 MCP音楽アダプタ，明示的なVRMA生成アダプタ，共通イベント，Qt楽曲再生を追加．任意のDemucs分離と50Hz開口量データをサポート．
- 関連Pythonテスト62件合格（新規6件，既存56件）．新規テストは共通JSON入出力，イベント，置換，中止，モックYuE2の正常・異origin拒否・中止，モックモーション．実楽曲の生成品質・音声再生を検証したものではない．
- Qt GUI，実YuE2，Demucs，GPU，音声デバイス，レンダラーのビルド，すべてのPythonテストは未検証．自動モーションと姿勢復帰は従来経路．公式MCP Tasks・別プロセス化・再起動後のジョブ再開は未実装．

## v0.24.0 非同期ジョブ基盤の独立化（開発版）

- 動作確認済みのv0.23.0ソースZIPを基に，`src/asyncjob/` を標準ライブラリのみの独立パッケージへ移動．FusionVRMは継承ではなく `job_bridge.TaskManager` の合成により利用．画像・動画・音楽・明示的なモーションの実行器と既存参照素材処理を `job_adapters/` に移動．生成物の意味はエンジンでは解釈しない．
- 共通プロトコル・実行器契約・汎用JSON履歴保存を独立化．既存の履歴形式と設定，画像・動画の並列数，能動通知，音楽・モーション処理を維持する方針．旧importパスは互換用エイリアス．
- 関連Pythonテスト67件合格（新規6件，既存61件），JavaScriptテスト50件合格，Python構文検査合格．独立環境 `python -I -S` で登録・完了・中止・履歴保存を確認．独立Wheelのローカルビルド・実行を確認．画像・動画はモック生成と実変換，音楽・モーションはモックサーバ／実行器で検証．
- Qt GUI，実際の外部API，GPU，音声入出力，FusionVRM全体のビルド・全Pythonテストは未実施．自動モーション・姿勢復帰・設定画面の試験生成はv0.23.0と同じ従来経路．別プロセス化・サーバ化・再起動後の実行再開は対象外．

## v0.24.1 非同期処理関連のリファクタリング（開発版）

- 利用者による実機動作確認済みの `FusionVRM-v0.24.0-asyncjob-separated-dev-source.zip` を基準に変更．新機能・別プロセス化なし．JobRequest / JobEvent v1.0，設定キー，履歴形式，既存のツールと話者登録を維持する方針．
- `ui/job_events.py` の登録制完了ハンドラ，`media/catalog.py`，`media/history.py`，`media/workspace.py`，アダプタ登録ポリシー，共通I/Oを分離．汎用エンジンのイベント組み立てを `protocol.py` に移動．従来のimportパスは外部互換用に残し，本体・テストは正規のパスを利用．
- 改修前の全Pythonテストは436件合格・4件スキップ・1件失敗（18 subtests合格）．失敗は既存のチャットボタンを含まない古いレンダラー配線テストであり，現行のボタン配列に期待値を修正（レンダラー本体は変更なし）．
- 改修後の全Pythonテストは453件合格・4件スキップ（18 subtests合格）．新規16ケースで完了通知・表示方針，ボードの古いトークン拒否，旧モーション結果の破棄，登録制ハンドラ，素材・履歴管理，共通I/Oの上限・キャンセルを検証．JavaScriptテスト50件合格，Python構文検査合格．
- Qt実画面，外部生成サービス，GPU・音声デバイス，レンダラービルド・FusionVRMのWheelビルドは本環境では未検証．自動モーション・姿勢復帰・試験生成および音声・描画の実装は従来経路を維持．[拡張手順](docs/development/asyncjob-extension.md)を参照．

## v0.24.2 カメラ回転中心の修正（開発版）

- v0.24.1の非同期処理リファクタリング版を基準に，レンダラーのカメラ処理のみ修正．中ボタンドラッグ・正面復帰時は，現在のフレーミング中心（ルートのワールド座標とVRMA再生中の水平移動を反映）を基準にカメラ座標系全体を回転し，中心点のカメラ空間座標を維持．カメラ位置補正はセッション内のみ保持し，モデル変更・3D位置リセットで初期化．自動追従は行わず，既存の移動モードの俯角制限を維持．
- JavaScript全54件合格（新規4件，3D位置リセットテストのカメラ補正検証を追加）．関連Pythonテスト14件合格．Node構文検査合格．リポジトリ全体のpytest自動収集はPySide6未導入により不可．Qt GUI・実際のVRMでの描画・レンダラービルドは未検証．


## v0.24.3 姿勢復元改良（開発版）

- v0.24.2の提供ソースを基に，立位判定と立位・非立位別のARDYプロンプト，姿勢復元設定ダイアログを実装．既定待機7秒・各3秒．既存保存値は維持．固定targetPoseは自動復元から削除．
- JavaScript全56件，関連Python26件のテスト成功．追加テストは立位判定，分岐，設定値，初期姿勢のみの生成，判定不可時の見送り，手動復元，既存の一回限りの復元制御を確認．
- この検証環境にはPySide6とnpm依存関係・実GPUがないため，Qt画面の実行，Viteビルドおよび実機VRM/ARDYの自然さは未確認．

## v0.24.4 姿勢判定テストの修正（開発版）

- 設定画面を非モーダル化し，姿勢要求をGUIスレッドで送信，Qtタイマーで完了を確認する構成に変更．閉じると待機を取り消し，再表示時は保存済み設定を読み込みます．自動復元の処理は変更なし．
- 関連Pythonテスト36件成功（非同期完了，タイムアウト，閉じた場合の取消，レンダラーエラー，非モーダル化を含む）．Python構文検査成功．Qt/WebEngine実機環境はないため，元のタイムアウトの再現と解消の実機確認は未実施．
