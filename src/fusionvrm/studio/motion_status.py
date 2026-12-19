"""Describe actual Engine behavior prerequisites without changing user settings."""


def motion_blocker(ctl, mode):
    adapter = getattr(ctl, 'idle_return', None)
    if adapter is None:
        return '自律動作アダプタがありません'
    if getattr(ctl, 'direct_control', False):
        return 'ユーザ制御中（Agentに切り替えてください）'
    if mode == 'off':
        return ''
    cfg = adapter.cfg
    if not cfg.get('enabled'):
        return 'モーションAPIが無効です'
    if not cfg.get('pose_stream', True):
        return '骨格姿勢の常時送信が無効です'
    if not cfg.get('pose_recognition', False):
        return '連続動作認識が無効です（モーションAPI設定）'
    session = ctl.pose_session
    if not session.recognize:
        return '姿勢セッションの認識が無効です（接続設定を再適用してください）'
    if not session.session_id():
        return '姿勢ストリーム接続待ち'
    if not session.behavior_supported:
        return '接続先Engineが behavior-v1 に対応していません'
    return ''


_LABELS = {'busy':'他の動作の終了待ち','pose':'姿勢待ち','recognition':'認識待ち',
           'stale_recognition':'再認識待ち','planning':'行動計画中','generation':'生成中',
           'prefetch_planning':'次の行動を計画中','prefetch_generation':'次の動作を生成中',
           'prefetched':'先読み完了','reconditioning':'姿勢を再確認・再生成',
           'waiting':'Engineによる待機','playback':'再生中','recovering':'状態を復旧・再計画中'}


def motion_progress(ctl, adapter):
    if adapter.active and ctl.snapshot().get('motion'):
        return 'Engineのモーション再生中'
    if ctl.music_playback:
        return '楽曲再生中のため自律動作待機'
    if ctl.local_lipsync and not (ctl.autonomous and ctl.autonomous.realtime):
        return '発話終了待ち'
    info = ctl.pose_session.latest_behavior()
    if info and info.get('type') == 'behavior_error':
        return 'Engineエラー：'+str(info.get('detail',''))[:160]
    if info and info.get('stage'):
        label=_LABELS.get(info['stage'], str(info['stage'])[:80])
        reason={'renderer_unavailable':'描画状態待ち','ui_busy':'UI操作中','motion_loading':'モーション読込中','motion_playback':'別のモーション再生中','direct_control':'手動操作中','speech_playback':'発話中','music_playback':'楽曲再生中','other_motion':'別の動作処理中','manual_hold':'操作後の待機','engine_loading':'Engineモーション読込中','engine_playback':'Engineモーション再生中','completion_ack_missing':'完了通知の欠落','completion_timeout':'完了通知の期限超過','prefetch_expired':'先読みの期限超過','planned_pause':'予定された休止'}.get(info.get('detail'))
        return label+('（'+reason+'）' if reason else '')
    if not adapter.available():
        return '動作可能になるまで待機中'
    return 'Engineへの指示設定済み・応答待ち'
