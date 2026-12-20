# タイマー描画実験と自律動作診断

通常の描画方式は従来どおり `raf` です．実験モードは起動時に選択します．

```bash
FUSIONVRM_DRAW_MODE=timer FUSIONVRM_POSE_LOG=1 make run 2>&1 | tee ~/fusionvrm-pose-04614-timer.log
```

比較用：

```bash
FUSIONVRM_DRAW_MODE=raf FUSIONVRM_POSE_LOG=1 make run 2>&1 | tee ~/fusionvrm-pose-04614-raf.log
```

起動時に `VRM draw mode: timer` または `VRM draw mode: raf` が出力されます．タイマー方式ではアバターの描画スケジューラから `requestAnimationFrame()` を一度も呼び出しません．既存のフレームペーサ（アクティブ・アイドルFPS設定），モーション更新，骨格送信，Qt補助パルスは維持します．WebEngineのタイマーやコンポジタそのものの抑制は解除しません．

モーションモニターの診断波形では以下を記録します．

- **新規動作不可**：自律動作アダプタの開始抑制条件，Engineモーションの読込・再生，接続待ち，Engineが報告する姿勢・認識・動作終了待ちなどを示します．通常再生中もONになるため，異常停止を直接表すものではありません．自律動作無効時は欠測です．理由はモニターとログの `motion_gate.reason` に表示されます．計画・生成・予定休止中は，別の開始抑制条件がなければOFFです．OFFは開始抑制が観測されないことを示すだけで，必ず動くという意味ではありません．
- **姿勢通知途絶**：モデル準備済み・姿勢セッション稼働中に，フレーム未受信または最後のPython受信から750ms以上経過したときON．再生中も独立して計測します．送信無効・モデル未準備時は欠測です．
- `draw_mode` は起動時の指定，`js_probe.result.pose.draw_mode` は実際のレンダラー側の方式です．`renderer.draw_fps` は最後の集計値，`js_probe.result.pose.draw_count` は独立した問い合わせ時の累積描画回数です．

診断結果は既存の制御条件を変更しません．姿勢リセット，強制再読み込み，フォーカス奪取は行いません．

## 廃止済みの実験機能

v0.46.16の実験的な自動初期姿勢補正はv0.47.0で削除しました．現在の立位復帰はEngineのbehavior-v2で行います．過去の動作は [変更履歴](../../CHANGELOG.md) を参照してください．
