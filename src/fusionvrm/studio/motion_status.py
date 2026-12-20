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
    if ctl.local_lipsync and not (ctl.autonomous and ctl.autonomous.realtime) and not getattr(ctl,'director_active',False):
        return '発話終了待ち'
    info = ctl.pose_session.latest_behavior()
    if info and info.get('type') == 'behavior_error':
        return 'Engineエラー：'+str(info.get('detail',''))[:160]
    if info and info.get('stage'):
        return behavior_label(info,ctl)
    if not adapter.available():
        return '動作可能になるまで待機中（'+reason_label(adapter.unavailable_reason(),ctl)+'）'
    return 'Engineへの指示設定済み・応答待ち'


_REASONS = {
    'pose_connection_wait':'姿勢ストリーム接続待ち', 'behavior_unsupported':'Engineが自律動作に未対応',
    'engine_not_ready':'Engineの動作準備待ち',
    'renderer_unavailable':'描画からの姿勢通知待ち', 'ui_busy':'画面切替・会話・優先ジョブの終了待ち',
    'inactive':'自律動作無効・モデル未準備', 'motion_loading':'モーション読込中', 'motion_playback':'別のモーション再生中',
    'direct_control':'手動操作中', 'speech_playback':'発話中', 'music_playback':'楽曲再生中',
    'other_motion':'別の動作処理中（歩行・姿勢遷移など）', 'manual_hold':'操作後の待機',
    'renderer_revision_pending':'レンダラーとの世代同期中',
    'recognition_revision_mismatch':'新しい指示の認識待ち',
    'awaiting_new_recognition':'次の認識結果待ち',
    'completion_event_overdue':'終了イベント未確認（状態同期を確認）',
    'engine_loading':'Engineモーション読込中', 'engine_playback':'Engineモーション再生中',
    'completion_ack_missing':'完了通知の欠落', 'completion_timeout':'完了通知の期限超過',
    'prefetch_expired':'先読みの期限超過', 'planned_pause':'予定された休止', 'already_upright':'既に立位',
    'posture_uncertain':'姿勢不明・再評価中', 'posture_uncertain_no_safe_motion':'姿勢情報不足・安全な動作を再評価中',
    'posture_uncertain_verification':'姿勢遷移の確認待ち', 'posture_uncertain_recovery':'姿勢不明・現在姿勢を維持する動作で復旧',
    'inactive_revision':'指示の切替待ち', 'state_heartbeat_stale':'状態通知途絶', 'no_pose_frames':'骨格姿勢未受信',
    'pose_stream_stale':'骨格姿勢の更新待ち', 'idle_pose_not_received':'静止時の姿勢待ち',
    'awaiting_post_playback_frame':'再生完了後の姿勢待ち', 'client_busy':'クライアントの動作終了待ち',
    'prefetched_client_busy':'先読み済み・クライアントの動作終了待ち',
    'no_recognition_result':'認識結果未受信', 'empty_recognition_result':'認識結果が空',
    'awaiting_post_transition_window':'姿勢遷移後の認識待ち', 'recognition_result_stale':'認識結果の更新待ち',
    'awaiting_full_idle_window':'静止時の認識用フレーム収集中',
}


_UI_REASONS = {'hidden':'VRM非表示', 'switching':'画面・モデル切替中／終了中',
    'studio_user':'ユーザ制御中', 'speaking':'音声再生中', 'listening':'音声入力・認識中',
    'conversation_busy':'会話処理中', 'notice_active':'通知処理中', 'media_motion':'優先モーションジョブ実行中'}
_UI_PHASES = {'think':'応答生成', 'tool':'ツール実行', 'board':'Board操作', 'board_read':'Board読取',
    'motion':'モーション生成', 'answer':'回答', 'retry':'再試行', 'tool_failed':'ツール失敗処理'}


def reason_label(detail, ctl=None):
    detail=str(detail or '')
    if detail=='ui_busy' and ctl is not None:
        reasons=getattr(ctl,'engine_ui_reasons',[]) or []
        labels=[]
        for key in reasons:
            label=_UI_REASONS.get(key,key)
            if key=='conversation_busy':
                phase=getattr(ctl,'engine_ui_phase','')
                if phase:label+='：'+_UI_PHASES.get(phase,phase)
            labels.append(label)
        if labels:return '・'.join(labels)
    if detail in _REASONS:return _REASONS[detail]
    if detail:
        try:
            seconds=float(detail)
        except ValueError:
            return '詳細：'+detail[:120]
        if 0<=seconds<=60:return f'予定された休止 {seconds:g}秒'
    return '詳細なし'


def behavior_label(info, ctl=None):
    stage=info.get('stage','')
    label=_LABELS.get(stage,str(stage)[:80])
    detail=info.get('detail','')
    if info.get('type')=='behavior_error':return label+'：'+str(detail)[:160]
    return label+('（'+reason_label(detail,ctl)+'）' if detail else '')
