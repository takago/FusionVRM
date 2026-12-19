"""Build the shared avatar context menu and system tray menu."""
from PySide6.QtGui import QActionGroup
from fusionvrm.character.lighting_preferences import lighting_options
from fusionvrm.character.stroll_preferences import stroll_options
from fusionvrm.character.touch_physics import physics_settings
from fusionvrm.studio.input_policy import input_policy
from fusionvrm.board.settings import board_settings

def populate_menu(self,m,tray=False):
    if tray:m.addAction('キャラクター・ボードを表示' if self._tray_hidden else 'キャラクター・ボードを非表示',self.toggle_tray_visibility);m.addSeparator()
    group=QActionGroup(m);group.setExclusive(True)
    for title,mode in [('音声連動モード','audio'),('リアルタイムチャットモード','chat'),('待機モード','idle')]:
        a=m.addAction(title);a.setCheckable(True);group.addAction(a);a.setChecked(self.mode==mode);a.setEnabled(not self.studio_user);a.triggered.connect(lambda checked=False,v=mode:self.set_mode(v))
    if self.walk_mode:
        a=m.addAction('ユーザ制御');a.setCheckable(True);a.setChecked(self.studio_user);a.triggered.connect(self.set_studio_user)
        m.addAction('モーション操作…',self.open_motion_control).setEnabled(self.studio_user)
        m.addAction('モーション停止',self.stop_studio_motion).setEnabled(self.studio_user)
    m.addSeparator();a=m.addAction('AIモーション');a.setCheckable(True);a.setChecked(self.autonomy.enabled);a.setEnabled(not self.studio_user);a.triggered.connect(self.toggle_autonomy)
    a=m.addAction('頭上の処理状況を表示');a.setCheckable(True);a.setChecked(self.realtime_status_enabled);a.triggered.connect(self.toggle_realtime_status)
    a=m.addAction('カーソル重ね時に受信文字数を表示');a.setCheckable(True);a.setChecked(self.receive_progress_enabled);a.triggered.connect(self.toggle_receive_progress)
    touch=m.addAction('マウス接触反応（音声）');touch.setCheckable(True);touch.setChecked(self.touch_enabled);touch.triggered.connect(self.toggle_touch)
    m.addAction('マウス接触反応（音声）設定…',self.open_touch_settings)
    physics=m.addAction('マウス接触反応（揺れ）');physics.setCheckable(True);physics.setChecked(physics_settings(self.config)['enabled']);physics.triggered.connect(self.toggle_touch_physics)
    m.addAction('マウス接触反応（揺れ）設定…',self.open_touch_physics_settings)
    m.addAction('応答生成を中断',self.cancel_realtime_response).setEnabled(bool(self._can_cancel))
    m.addSeparator();fr=m.addMenu('表示設定');fg=QActionGroup(fr);fg.setExclusive(True)
    for title,mode in [('全身','full'),('上半身','upper'),('胸上','bust'),('顔アップ','face')]:
        a=fr.addAction(title);a.setCheckable(True);fg.addAction(a);a.setChecked(self.view_cfg['framing']==mode);a.triggered.connect(lambda checked=False,v=mode:self.set_framing(v))
    if not self.desktop_stage:fr.addSeparator();fr.addAction('横幅を自動調整',self.reset_width)
    fr.addSeparator()
    a=fr.addAction('スタジオモード（Studio Mode）');a.setCheckable(True);a.setChecked(self.walk_mode);a.setEnabled(self.desktop_stage);a.triggered.connect(self.set_walk_mode)
    a=fr.addAction('自由散歩');a.setCheckable(True);a.setChecked(stroll_options(self.config.get('stage_options'))['stroll']);a.setEnabled(self.desktop_stage);a.triggered.connect(self.set_stroll_enabled)
    foot = fr.addAction('足元にモーション生成プロンプトを表示')
    foot.setCheckable(True)
    foot.setChecked(self.config.get('foot_prompt',True))
    foot.triggered.connect(self.set_foot_prompt)
    cameras = fr.addMenu('カメラモード')
    group_camera = QActionGroup(cameras)
    group_camera.setExclusive(True)
    for key, label in (('free','自由視点'), ('track','正面追従'), ('fps','一人称（ステージ）'),
                       ('tps','後方追従'), ('orbit','周回'), ('live','ライブ')):
        item = cameras.addAction(label)
        item.setCheckable(True)
        item.setChecked(self.camera_mode == key)
        item.setEnabled((key != 'fps' or self.walk_mode) and (not self.walk_mode or input_policy(self.config.get('studio_input'))['rotate']))
        group_camera.addAction(item)
        item.triggered.connect(lambda checked=False, mode=key: self.select_user_camera(mode))
    fr.addAction('カメラの自動ヨー揺らぎ…',self.open_sway_settings)
    fr.addAction('散歩設定…',self.open_stroll_settings).setEnabled(self.desktop_stage)
    fr.addAction('AI Director 接続設定…',self.ai_director.configure)
    a=fr.addAction('デスクトップ：ジョイパッド操作');a.setCheckable(True);a.setChecked(self.config.get('desktop_gamepad',True));a.toggled.connect(lambda on:self.set_desktop_option('desktop_gamepad',on))
    lighting=fr.addMenu('共通：照明方式');lg=QActionGroup(lighting);lg.setExclusive(True)
    current_light=lighting_options(self.config)['lightMode']
    for title,mode in [('カメラ水平追従','camera'),('固定照明','fixed'),('真上照明','overhead')]:
        a=lighting.addAction(title);a.setCheckable(True);lg.addAction(a);a.setChecked(current_light==mode);a.triggered.connect(lambda checked=False,v=mode:self.set_lighting_mode(v))
    fr.addAction('グリッドの原点へ歩いて戻る',lambda:self.ctl.submit('walk_home')).setEnabled(self.desktop_stage)
    fr.addAction('3D空間内の位置をリセット（即時）',self.reset_world_position).setEnabled(self.desktop_stage)
    fr.addAction('画面中央に表示位置を戻す',self.reset_position)
    fr.addAction('姿勢をリセット（Aポーズ）',lambda:self.ctl.submit('reset_body_pose'))
    cm=m.addMenu('キャラクター');cg=QActionGroup(cm);cg.setExclusive(True)
    for profile in self.config['characters']:
        a=cm.addAction(profile['name']);a.setCheckable(True);cg.addAction(a);a.setChecked(profile['id']==self.config['active_character']);a.triggered.connect(lambda checked=False,i=profile['id']:self.switch_character(i))
    cm.addSeparator();cm.addAction('キャラクター管理…',self.manage_characters)
    self.populate_board_menu(m.addMenu('ボード表示'))
    chat=getattr(self,'text_input',None)
    a=m.addAction('チャット表示');a.setCheckable(True);a.setChecked(bool(chat and chat.isVisible()));a.triggered.connect(self.toggle_stage_chat)
    m.addAction('モーションモニター…', self.open_motion_monitor)
    m.addSeparator();tests=m.addMenu('テスト');tests.addAction('モーションテスト…',self.open_motion_test);tests.addAction('リップシンクテスト…',self.open_lipsync_test).setEnabled(self.mode!='chat' and not (self.realtime_chat_test and self.realtime_chat_test.chat.transport));tests.addAction('ボード表示テスト…',self.open_board_test);tests.addAction('Realtime Chatテスト…',self.open_realtime_chat_test);tests.addAction('音声入力調整・診断…',self.open_input_test);tests.addAction('ツールテスト…',self.open_tool_test)
    settings=m.addMenu('設定');settings.addAction('キャラクター設定…',self.manage_characters);settings.addAction('LLM・STT設定…',lambda:self.open_backend_settings('llm'));settings.addSeparator();settings.addAction('リアルタイムチャット設定…',self.open_realtime);settings.addAction('音声連動設定…',self.open_audio_settings);camera_menu=settings.addMenu('カメラデバイス');camera_menu.aboutToShow.connect(lambda:self.populate_camera_menu(camera_menu));settings.addSeparator();settings.addAction('生成・非同期処理設定…',self.open_media_settings);settings.addAction('VRM-Motion-API設定…',lambda:self.open_backend_settings('motion'));settings.addAction('自律モーション設定…',self.open_pose_recovery_settings)
    video_settings=board_settings()
    autoplay=settings.addAction('ボード動画の自動再生');autoplay.setCheckable(True);autoplay.setChecked(video_settings.value('video/autoplay',True,type=bool))
    def save_autoplay(on):
        video_settings.setValue('video/autoplay',on);video_settings.sync()
    autoplay.triggered.connect(save_autoplay)
    m.addSeparator();m.addAction('作業・生成物…',self.open_media_tasks);m.addAction('楽曲再生を停止',self.music_player.stop);m.addAction('モーションを停止',lambda:self.ctl.submit('stop'));m.addAction('生成物フォルダを開く',self.open_generated_folder);m.addAction('ログ…',self.open_logs);m.addAction('FusionVRMについて…',self.open_about);m.addSeparator();m.addAction('終了',self.quit_app)
