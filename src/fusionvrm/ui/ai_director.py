"""GUI-thread owner for the independent Director conversation and Studio timeline."""
import copy
import json
import time
import uuid
from concurrent.futures import Future
from pathlib import Path
from PySide6.QtCore import QObject, QTimer, Signal, Qt
from PySide6.QtWidgets import (QDialog, QFormLayout, QLineEdit, QDialogButtonBox,
    QMessageBox, QFileDialog, QMenu)
from fusionvrm.core.config_store import CONFIG, write_config, REASONING_EFFORTS
from fusionvrm.realtime.conversation_log import ConversationLog
from fusionvrm.studio.director import director_config, register_director, DirectorProgress
from fusionvrm.studio.scene import validate_scene, motion_at, PRESETS, MAX_SCENE_BYTES
from fusionvrm.studio.input_policy import input_policy
from fusionvrm.studio.cues import CueCursor
from fusionvrm.studio.music_scene import load_music_scene, save_music_scene
from fusionvrm.studio.cue_audio import CueAudio
from fusionvrm.media.music_library import music_rows, catalog, music_metadata
from fusionvrm.realtime.receive_progress import BUSY_PHASES
from fusionvrm.studio.motion_status import motion_blocker, motion_progress
from fusionvrm.character.lighting_preferences import lighting_options


class AIDirector(QObject):
    changed = Signal()
    requested = Signal(object)

    def __init__(self, window):
        super().__init__(window)
        self.window=window;self.log=ConversationLog();self.history=[];self.current=None
        self.undo_stack=[];self.redo_stack=[];self.pending=None;self.proposals=[];self.proposal_prompt='';self.pending_proposal=False;self.pending_music_id=None;self.status='待機';self.started=0.;self.preview=DirectorProgress()
        self.elapsed=0.;self.last_tick=time.monotonic();self.scene_start_at=0.;self.last_motion=None;self.original_motion=None
        self.last_audio=0.;self.motion_ended=False;self.motion_fault_since=None;self.original_camera=None;self.enabled_last=False;self.motion_status=''
        self.cue_cursor=CueCursor();self.cue_audio=None;self.cue_status='';self.music_status='';self.music_motion_active=False
        self.requested.connect(self._remote_request,Qt.ConnectionType.QueuedConnection)
        register_director(window.media.engine)
        window.job_events.register('director',self.completed)
        self.timer=QTimer(self);self.timer.setInterval(50);self.timer.timeout.connect(self.tick)

    def settings(self):
        return director_config(self.window.config.get('director'))

    def operation_settings(self):
        return {**input_policy(self.window.config.get('studio_input')),
                'grid': bool(lighting_options(self.window.config).get('grid', True)),
                'follow': bool(lighting_options(self.window.config).get('follow', True))}

    def set_operation(self, name, enabled):
        if name in ('grid','follow'):
            self.window.config['stage_options'] = {**lighting_options(self.window.config), name: bool(enabled)}
        elif name in input_policy():
            self.window.config['studio_input'] = {**input_policy(self.window.config.get('studio_input')), name: bool(enabled)}
        else:
            return
        self.window.send_view()
        self.window.save_timer.start(400)
        self.changed.emit()

    def resume_camera(self):
        self.window.ctl.dispatch.emit({'op': 'director_resume_camera'})

    def tts_settings(self):
        raw=self.window.config.get('director_tts')
        if isinstance(raw,dict):return raw
        calibration=self.window.config.get('calibration_api') or {}
        tts=calibration.get('tts') or {}
        return tts if all(tts.get(k) for k in ('base_url','model','voice')) and tts.get('enabled') else {}

    def configure(self):
        raw=self.window.config.get('director') or {}
        d=QDialog(self.window);d.setWindowTitle('AI Director — 接続設定');form=QFormLayout(d)
        url=QLineEdit(str(raw.get('base_url','')));url.setPlaceholderText('https://example.org/v1')
        model=QLineEdit(str(raw.get('model','')));key=QLineEdit(str(raw.get('api_key','')));key.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow('Base URL（/v1）',url);form.addRow('モデル名',model);form.addRow('APIキー',key)
        tts=self.tts_settings()
        tts_url=QLineEdit(str(tts.get('base_url','')));tts_model=QLineEdit(str(tts.get('model','')));tts_voice=QLineEdit(str(tts.get('voice','')));tts_key=QLineEdit(str(tts.get('api_key','')));tts_key.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow('セリフTTS URL（/v1）',tts_url);form.addRow('TTS モデル',tts_model);form.addRow('TTS Voice ID',tts_voice);form.addRow('TTS APIキー',tts_key)
        tts_url.textChanged.connect(lambda _:tts_key.clear())
        # Explicit copying keeps credentials tied to a URL rather than silently
        # inheriting credentials when a different endpoint is entered.
        from PySide6.QtWidgets import QPushButton, QComboBox
        effort=QComboBox();effort.addItems(list(REASONING_EFFORTS));effort.setCurrentText(str(raw.get('reasoning_effort','auto')));form.addRow('Reasoning Effort',effort)
        inherit=QPushButton('既存LLM設定をコピー');form.addRow(inherit)
        def copy_settings():
            c=self.window.auto_cfg['llm'];url.setText(c.get('base_url',''));model.setText(c.get('model',''));key.setText(c.get('api_key',''));effort.setCurrentText(c.get('reasoning_effort','auto'))
        inherit.clicked.connect(copy_settings)
        previous=[url.text()]
        def changed_url(value):
            if value!=previous[0]:key.clear();previous[0]=value
        url.textChanged.connect(changed_url)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);form.addRow(buttons)
        def save():
            try:
                cfg=director_config({'base_url':url.text(),'model':model.text(),'api_key':key.text(),'reasoning_effort':effort.currentText()})
                tts_cfg={'base_url':tts_url.text().strip(),'model':tts_model.text().strip(),'voice':tts_voice.text().strip(),'api_key':tts_key.text().strip()}
                if any(tts_cfg.values()):
                    from fusionvrm.network.openai_settings import validate_api
                    validate_api(tts_cfg,'tts')
                old=self.window.config.get('director');old_tts=self.window.config.get('director_tts');self.window.config['director']=cfg;self.window.config['director_tts']=tts_cfg
                try:write_config(CONFIG,self.window.config)
                except OSError:
                    if old is None:self.window.config.pop('director',None)
                    else:self.window.config['director']=old
                    if old_tts is None:self.window.config.pop('director_tts',None)
                    else:self.window.config['director_tts']=old_tts
                    raise
            except (ValueError,OSError) as e:QMessageBox.warning(d,'AI Director',str(e));return
            d.accept();self.changed.emit()
        buttons.accepted.connect(save);buttons.rejected.connect(d.reject);d.exec()

    def music_context(self):
        player=self.window.music_player;rows=music_rows(self.window.media.history_rows())
        path=player.current
        context={'library':catalog(rows)}
        if path:
            context.update(music_metadata(path),id=path.parent.name,duration=max(0,player.player.duration())/1000,playback='paused' if player.paused else 'playing' if player.playing.is_set() else 'loading')
        selected=(self.current or {}).get('music')
        if selected in rows:
            state='current' if path and path.parent.name==selected else 'queued' if any(p.parent.name==selected for p in player.queue) else 'stopped'
            context['selected']={'id':selected,'playback':state}
            if state!='current':context['selected'].update(music_metadata(rows[selected][1]))
            if selected not in {track['id'] for track in context['library']}:
                context['library'].extend(catalog({selected:rows[selected]}))
        return context

    def play_scene_music(self,ident,*,restart=False):
        if self.window.studio_user:raise ValueError('楽曲再生にはAgentモードが必要です．')
        rows=music_rows(self.window.media.history_rows())
        if ident not in rows:raise ValueError('保存済み楽曲が見つかりません．')
        self.window.music_player.play_selected(rows[ident][0],restart=restart)

    def music_control(self,action):
        p=self.window.music_player
        ident=(self.current or {}).get('music') or (p.current.parent.name if p.current else None)
        if not ident:raise ValueError('楽曲を選択してください．')
        if action=='replay':
            self.play_scene_music(ident,restart=True)
            self.elapsed=0.;self.last_tick=time.monotonic();self.cue_cursor=CueCursor();self.motion_ended=False
            if self.cue_audio:self.cue_audio.interrupt()
            if self.current:self.sync_renderer()
            self.music_status='楽曲：再生待ち'
        elif action=='stop':
            p.stop_track(ident);self.music_status='楽曲：停止'
        elif action in ('pause','resume'):
            if p.current is None or p.current.parent.name!=ident:raise ValueError('対象の楽曲は再生されていません．')
            if action=='pause':p.pause()
            else:p.resume()
        else:raise ValueError('楽曲操作が不正です．')
        self.changed.emit()

    def music_menu(self,parent,button):
        menu=QMenu(parent)
        menu.addAction('生成済み楽曲を選択…',self.choose_music)
        for action,label in (('replay','最初から再生'),('pause','一時停止'),('resume','再開'),('stop','楽曲停止')):
            menu.addAction(label,lambda checked=False,a=action:self.music_command(a))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def music_command(self,action):
        try:self.music_control(action)
        except (ValueError,OSError) as e:QMessageBox.warning(self.window,'楽曲',str(e))

    def choose_music(self):
        from PySide6.QtWidgets import QInputDialog
        rows=music_rows(self.window.media.history_rows());tracks=catalog(rows,limit=len(rows))
        if not tracks:QMessageBox.information(self.window,'楽曲','生成済み楽曲がありません．');return
        labels=[f'{i+1}．{r["title"]}' for i,r in enumerate(tracks)]
        label,ok=QInputDialog.getItem(self.window,'Director — 楽曲選択','再生する楽曲',labels,0,False)
        if not ok:return
        ident=tracks[labels.index(label)]['id']
        try:
            saved=load_music_scene(rows[ident][0])
        except (ValueError,OSError) as e:
            QMessageBox.warning(self.window,'楽曲','保存済み演出を読み込めませんでした．\n'+str(e));saved=None
        modes={'新しい演出で再生':'new','楽曲のみ再生':'music'}
        if saved is not None:modes={'演出付き再生': 'saved',**modes}
        label,ok=QInputDialog.getItem(self.window,'Director — 再生方法','再生方法'+('（保存済み演出なし）' if saved is None else ''),list(modes),0,False)
        if not ok:return
        try:self.select_music(ident,modes[label])
        except (ValueError,OSError) as e:QMessageBox.warning(self.window,'楽曲',str(e))

    def select_music(self,ident,mode):
        if self.window.studio_user:raise ValueError('楽曲再生にはAgentモードが必要です．')
        rows=music_rows(self.window.media.history_rows())
        if ident not in rows:raise ValueError('保存済み楽曲が見つかりません．')
        if mode=='saved':
            scene=load_music_scene(rows[ident][0])
            if scene is None:raise ValueError('保存済み演出がありません．')
            self.stop_pending();self.apply(scene,restart_music=True,save=False)
        elif mode=='new':
            self.submit('選択した楽曲の歌詞・曲調に合う新しい演出を最初から設計してください．背景・照明・カメラと，曲調に合うダンスや演技の自律モーションを楽曲の再生位置に合わせて設計し，選択した曲を最初から再生する演出を生成してください．',replace=True,music_id=ident)
        elif mode=='music':
            self.stop_pending();self.play_scene_music(ident,restart=True)
            if self.current is not None:self._set(None)
            self.status='楽曲のみ再生';self.changed.emit()
        else:raise ValueError('再生方法が不正です．')

    def submit(self,prompt,*,propose=False,selected=None,replace=False,music_id=None):
        if self.pending and not replace:raise ValueError('AI Directorは演出を生成中です．停止するか完了後に送信してください．')
        cfg=self.settings();prompt=prompt.strip()
        if not 0<len(prompt)<=8000:raise ValueError('演出指示は1～8000文字です．')
        if not self.window.desktop_stage:raise ValueError('Studio Modeが利用可能な描画環境が必要です．')
        if music_id is not None:
            if self.window.studio_user or propose or selected is not None:raise ValueError('楽曲演出の生成にはAgentモードが必要です．')
            rows=music_rows(self.window.media.history_rows())
            if music_id not in rows:raise ValueError('保存済み楽曲が見つかりません．')
            track=catalog({music_id:rows[music_id]})[0]
            metadata=music_metadata(rows[music_id][1]);metadata.pop('title',None)
            music={**track,**metadata,'playback':'selected','library':[track],'selected':{**track,**metadata,'playback':'selected'}}
            current=None;history=[]
        else:
            music=self.music_context();current=copy.deepcopy(self.current)
        if self.pending:self.stop_pending()
        if music_id is None:history=list(self.history)
        self.preview=DirectorProgress()
        private={'preview':self.preview,'config':cfg,'prompt':prompt,'current':current,'history':history,'music':music,'propose':propose}
        if selected is not None:private['selected']=selected
        row=self.window.media._submit({'executor':'director','options':{'timeout':620,'group':'studio_director','policy':'replace'}},private=private)
        self.pending=row['id'];self.pending_proposal=propose;self.pending_music_id=music_id;self.proposals=[];self.proposal_prompt=prompt if propose else '';display='選択した演出案：'+selected['title']+'\n'+selected['description'] if selected else ('新しい楽曲演出：'+track['title']+'\n'+prompt if music_id else prompt);self.log.append_user(display);self.history.append(('user',display));self.history=self.history[-16:]
        self.status='演出案を考案中' if propose else '演出を設計中';self.changed.emit();return row['id']

    def choose_proposal(self,index):
        if self.pending or not 0<=index<len(self.proposals):return
        proposal=self.proposals[index]
        # Pass the full original request separately from the selected concept.
        return self.submit(self.proposal_prompt,selected=proposal)

    def request_from_chat(self,prompt):
        """Thread-safe handoff from the normal Realtime function caller."""
        future=Future();self.requested.emit((prompt,future));return future

    def _remote_request(self,request):
        prompt,future=request
        if not future.set_running_or_notify_cancel():return
        try:future.set_result({'ok':True,'status':'queued','job_id':self.submit(prompt)})
        except Exception as e:future.set_result({'ok':False,'message':str(e)[:200]})

    def completed(self,event,row):
        if row['id']!=self.pending:return
        self.pending=None
        proposing=self.pending_proposal;self.pending_proposal=False
        music_id=getattr(self,'pending_music_id',None);self.pending_music_id=None
        if row['state']=='completed' and proposing:
            self.proposals=event['result']['proposals'];self.status='演出案を選択してください'
            reply='演出案を3つ考えました．\n\n'+'\n\n'.join(f'{i+1}．{p["title"]}\n{p["description"]}' for i,p in enumerate(self.proposals))
            self.history.append(('assistant',reply));self.history=self.history[-16:]
        elif row['state']=='completed':
            result=event['result'];reply=result['reply']
            if result['scene'] is not None:
                try:
                    if music_id:
                        # Bind the result to the user's explicit selection, never another track.
                        self.apply(dict(result['scene'],music=music_id,clock='music'),restart_music=True)
                    else:self.apply(result['scene'])
                    reply+='\nスタジオに反映しました．'
                except (ValueError,OSError) as e:reply+='\nスタジオへの反映に失敗しました．'+str(e);self.status='反映失敗'
                except Exception:reply+='\nスタジオへの反映に失敗しました．';self.status='反映失敗'
            elif music_id:
                reply+='\n新しい演出が生成されませんでした．';self.status='演出生成失敗'
            else:self.status='待機'
            if not music_id and result.get('music_action') and self.status!='反映失敗':
                try:self.music_control(result['music_action']);reply+='\n楽曲操作を受け付けました．'
                except (ValueError,OSError) as e:reply+='\n楽曲操作：'+str(e);self.status='楽曲操作失敗'
            self.history.append(('assistant',reply));self.history=self.history[-16:]
        else:
            reply='演出生成を中止しました．' if row['state']=='cancelled' else '演出生成に失敗しました．\n'+str(event.get('error') or row.get('stage') or '詳細不明')[:250]
            self.status=reply
        self.log.delta(uuid.uuid4().hex,reply);self.changed.emit()

    def _set(self,scene,*,restart_music=False):
        # Internal only: apply validates external scenes; undo/redo store copies
        # of those validated scenes.
        previous=self.current
        fade=restart_music or (previous is None)!=(scene is None) or bool(previous and scene and (previous.get('music'),previous['name'])!=(scene.get('music'),scene['name']))
        # Validate and queue a new selection before changing the scene. An
        # ordinary edit with the same selection must not restart the song.
        if scene and scene.get('music'):
            if restart_music:self.play_scene_music(scene['music'],restart=True)
            elif scene.get('music')!=(self.current or {}).get('music'):self.play_scene_music(scene['music'])
        self.close_cue_audio();self.cue_cursor=CueCursor();self.cue_status='';self.music_status=''
        self.setup_cue_audio(scene)
        self.restore_motion(stand=scene is None);self.proposals=[];self.proposal_prompt='';self.motion_ended=False;self.motion_fault_since=None;self.current=scene;self.elapsed=0.;self.last_tick=time.monotonic();self.last_motion=None;self.last_audio=0.;self.motion_status=''
        if scene is not None and not self.window.walk_mode:self.window.set_walk_mode(True)
        if scene and scene.get('music') and scene['clock']=='music':
            p=self.window.music_player
            if p.current and p.current.parent.name==scene['music']:
                self.elapsed=max(0,p.player.position())/1000
                if self.elapsed>0:self.cue_cursor.previous=self.elapsed
        self.scene_start_at=(self.last_tick+.5 if fade else max(self.last_tick,getattr(self,'scene_start_at',0.))) if scene else 0.
        self.sync_renderer(fade=fade);self.status='演出中' if scene is not None else '演出停止'
        if scene is None:self.timer.stop()
        else:self.timer.start()

    def apply(self,scene,*,restart_music=False,save=True):
        if not self.window.desktop_stage:raise ValueError('Studio Mode is unavailable')
        scene=validate_scene(scene);previous=copy.deepcopy(self.current)
        if restart_music:self._set(scene,restart_music=True)
        else:self._set(scene)
        self.undo_stack=(self.undo_stack+[previous])[-24:];self.redo_stack=[]
        if save and (scene.get('music') or scene['clock']=='music'):self.remember_music_scene(scene)
        self.changed.emit()

    def remember_music_scene(self,scene):
        ident=scene.get('music')
        rows=music_rows(self.window.media.history_rows())
        if not ident:
            path=self.window.music_player.current
            if not path or path.parent.name not in rows or rows[path.parent.name][1]!=path:return
            ident=path.parent.name
        try:
            if ident not in rows:raise ValueError('保存済み楽曲が見つかりません．')
            save_music_scene(rows[ident][0],dict(scene,music=ident))
        except (ValueError,OSError) as e:
            self.status+='（演出の保存に失敗しました）'
            self.log.delta(uuid.uuid4().hex,'楽曲演出の保存に失敗しました．\n'+str(e))

    def sync_renderer(self,*,fade=False):
        self.window.ctl.dispatch.emit({'op':'director_scene','scene':self.current,'fade':fade})
        self.window.ctl.dispatch.emit({'op':'director_clock','seconds':self.elapsed,'rms':self.last_audio})

    def music_start_blocked(self,path):
        return bool(self.current and self.current.get('music')==path.parent.name and time.monotonic()<self.scene_start_at)

    def music_finished(self,path):
        # Music-clock scenes follow their selected song, or the current song
        # when no explicit selection was made. Elapsed-clock scenes are independent.
        if self.window.quitting or not self.current or self.current['clock']!='music' or self.current.get('music') not in (None,path.parent.name):return
        previous=copy.deepcopy(self.current)
        self._set(None)
        self.undo_stack=(self.undo_stack+[previous])[-24:];self.redo_stack=[]
        self.window.music_player.hide_lyrics(path)
        self.status='演出終了';self.changed.emit()

    def stop_pending(self):
        if self.pending:
            ident=self.pending;self.pending=None;self.pending_proposal=False;self.pending_music_id=None;self.window.media.cancel(ident);self.history.append(('assistant','[Previous scene generation interrupted by the user; no new scene was applied. Follow the next request without repeating completed work.]'));self.history=self.history[-16:];self.status='生成を中止しました';self.log.delta(uuid.uuid4().hex,'演出生成を中止しました．');self.changed.emit()

    def stop(self):
        self.stop_pending();self.proposals=[];self.proposal_prompt=''
        if self.current is not None:
            self.undo_stack=(self.undo_stack+[copy.deepcopy(self.current)])[-24:];self.redo_stack=[];self._set(None)
        self.changed.emit()

    def undo(self):
        self.stop_pending()
        if self.undo_stack:
            previous=copy.deepcopy(self.current)
            try:self._set(self.undo_stack[-1])
            except (ValueError,OSError) as e:QMessageBox.warning(self.window,'AI Director',str(e));return
            self.undo_stack.pop();self.redo_stack.append(previous);self.changed.emit()

    def redo(self):
        self.stop_pending()
        if self.redo_stack:
            previous=copy.deepcopy(self.current)
            try:self._set(self.redo_stack[-1])
            except (ValueError,OSError) as e:QMessageBox.warning(self.window,'AI Director',str(e));return
            self.redo_stack.pop();self.undo_stack.append(previous);self.changed.emit()

    def clear(self):
        self.stop_pending();self.proposals=[];self.proposal_prompt='';self.log.clear();self.history=[];self.preview=DirectorProgress();self.changed.emit()

    def stand_if_owned(self):
        ctl=self.window.ctl;adapter=getattr(ctl,'idle_return',None)
        if adapter is None or not self.last_motion or self.last_motion[0] in ('keep','off') or ctl.direct_control:return
        if (adapter.cfg.get('behavior_mode'),adapter.cfg.get('behavior_policy',''))!=self.last_motion:return
        # Invalidate in-flight Engine requests; the renderer only resets Engine-owned poses.
        ctl.invalidate_idle_return();ctl.dispatch.emit({'op':'director_stand'})

    def restore_motion(self,stand=False):
        self.music_motion_active=False
        adapter=getattr(self.window.ctl,'idle_return',None)
        if stand:self.stand_if_owned()
        if adapter is not None and self.original_motion is not None:
            # Do not overwrite a behavior changed by the user or character after us.
            if self.last_motion and adapter.cfg.get('behavior_mode')==self.last_motion[0] and adapter.cfg.get('behavior_policy','')==self.last_motion[1]:
                adapter.update_settings(self.original_motion)
        self.original_motion=None;self.last_motion=None

    def update_motion(self):
        m=motion_at(self.current,self.elapsed);pair=(m['mode'],m['prompt'].strip())
        # End the action on the first tick after a non-looping scene finishes,
        # while leaving its final visuals in place. A rewind may resume it.
        if not self.current['loop'] and self.elapsed>=self.current['duration'] and not (getattr(self,'music_motion_active',False) and self.current['clock']=='music' and self.current.get('music')):
            if not self.motion_ended:
                self.motion_ended=True
                if self.last_motion and self.last_motion[0] not in ('keep','off'):
                    self.stand_if_owned()
                    adapter=getattr(self.window.ctl,'idle_return',None)
                    if adapter is not None and (adapter.cfg.get('behavior_mode'),adapter.cfg.get('behavior_policy',''))==self.last_motion:
                        adapter.update_settings({'behavior_mode':'off','behavior_policy':''});self.last_motion=('off','')
            self.motion_status='モーション：演出終了・待機';return
        self.motion_ended=False
        if pair[0]=='keep':
            self.motion_fault_since=None;self.restore_motion();self.motion_status='モーション：現在の動作を維持（Directorの新規指示なし）';return
        ctl=self.window.ctl;adapter=getattr(ctl,'idle_return',None)
        blocked=motion_blocker(ctl,pair[0])
        if blocked:
            self.motion_status='モーション：'+blocked;self.check_motion_fault(True);return
        if pair!=self.last_motion:
            if pair[0]=='off':self.stand_if_owned()
            self.motion_fault_since=None
            if self.original_motion is None:self.original_motion={'behavior_mode':adapter.cfg.get('behavior_mode','off'),'behavior_policy':adapter.cfg.get('behavior_policy','')}
            adapter.update_settings({'behavior_mode':pair[0],'behavior_policy':pair[1]});self.last_motion=pair
        if pair[0]=='off':self.motion_fault_since=None;self.motion_status='モーション：自律動作OFF';return
        if adapter.cfg.get('behavior_mode')!=pair[0] or adapter.cfg.get('behavior_policy','')!=pair[1]:
            self.motion_status='モーション：別の操作で自律動作設定が変更されました';return
        progress=motion_progress(ctl,adapter)
        self.motion_status='モーション：'+progress+' ｜ 指示：'+pair[1][:160]
        self.check_motion_fault(progress.startswith('Engineエラー：'))
        if pair[0]=='autonomous' and hasattr(adapter,'stalled_playback') and adapter.stalled_playback():
            self.stand_if_owned()
            self.motion_status='モーション：完了待ちを解消・再開準備中'

    def check_motion_fault(self,failed):
        # A normal planning/generation wait is not a failure. Return to a stand
        # once only after a sustained fault; do not interrupt a playing clip.
        if not failed:self.motion_fault_since=None;return
        if self.motion_fault_since is None:self.motion_fault_since=time.monotonic()
        elif time.monotonic()-self.motion_fault_since>=3 and not self.window.ctl.snapshot().get('motion'):
            self.stand_if_owned();self.motion_fault_since=float('inf')

    def close_cue_audio(self):
        if self.cue_audio:self.cue_audio.close();self.cue_audio=None

    def setup_cue_audio(self,scene):
        phrases=[c['speech'] for c in (scene or {}).get('cues',[]) if 'speech' in c]
        if not phrases:return
        cfg=self.tts_settings()
        if not all(cfg.get(k) for k in ('base_url','model','voice')):
            self.cue_status='セリフ：Director設定でTTS接続先を指定してください';return
        session=self.window.active_realtime();speaker=None
        if session and hasattr(session,'devices'):speaker=session.devices['speaker'].currentData()
        gain=float((getattr(session,'cfg',None) or self.window.config.get('realtime',{})).get('speaker_gain',1.))
        self.cue_audio=CueAudio({**cfg,'api_key':cfg.get('api_key','')},phrases,speaker,max(0.,min(1.,gain)))
        self.cue_status='セリフ：待機'

    def conversation_busy(self):
        session=self.window.active_realtime()
        return bool(session and (session.progress.phase in BUSY_PHASES|{'listen','recognize'} or getattr(session,'listening',False) or (session.audio and session.audio.state()[0]) or getattr(session.transport,'notice_active',False)))

    def execute_cues(self,seconds):
        busy=self.conversation_busy()
        if self.cue_audio and self.cue_audio.play_error:self.cue_status='セリフ：音声再生に失敗しました'
        elif self.cue_audio and self.cue_audio.errors and not self.cue_audio.playing:
            self.cue_status='セリフ：音声生成に失敗'
        elif self.cue_audio and self.cue_status=='セリフ：生成中' and not self.cue_audio.generating:
            self.cue_status='セリフ：再生中' if self.cue_audio.playing else 'セリフ：待機'
        elif self.cue_audio and self.cue_status.startswith('セリフ：再生中') and not self.cue_audio.playing:
            self.cue_status='セリフ：待機'
        if busy and self.cue_audio and self.cue_audio.playing:
            self.cue_audio.interrupt();self.cue_status='セリフ：通常会話を優先して中断'
        for cue in self.cue_cursor.advance(self.current,seconds):
            if 'message' in cue:self.window.ctl.dispatch.emit({'op':'show_message',**cue['message']})
            if 'expression' in cue:
                e=cue['expression'];self.window.ctl.dispatch.emit(dict(op='emotion',name=e['name'],value=e['intensity'],duration=e['duration'],fade_in=.15,fade_out=.3))
            if 'speech' in cue:
                if busy:self.cue_status='セリフ：通常会話を優先して省略'
                elif not self.cue_audio:self.cue_status='セリフ：TTS未設定'
                elif self.cue_audio.trigger(cue['speech']):self.cue_status='セリフ：生成中' if self.cue_audio.generating else 'セリフ：再生中'
                else:self.cue_status='セリフ：別のセリフを生成・再生中のため省略'

    def suspend_music_motion(self):
        """Freeze the selected-song scene without stopping other owners' motion."""
        ctl=self.window.ctl;self.music_motion_active=False
        adapter=getattr(ctl,'idle_return',None)
        if self.last_motion and self.last_motion[0]=='autonomous' and adapter is not None:
            if (adapter.cfg.get('behavior_mode'),adapter.cfg.get('behavior_policy',''))==self.last_motion:
                self.stand_if_owned();adapter.update_settings({'behavior_mode':'off','behavior_policy':''});self.last_motion=('off','')
        self.motion_status='モーション：楽曲の再生待ち'

    def tick(self):
        now=time.monotonic();dt=max(0,min(1,now-self.last_tick));self.last_tick=now
        if self.current is None or self.window.quitting:return
        if now<getattr(self,'scene_start_at',0.):return
        if not self.window.walk_mode or self.window.studio_user:
            if self.cue_audio:self.cue_audio.interrupt()
            self.restore_motion();self.motion_status="モーション：ユーザ制御中" if self.window.studio_user else "モーション：Studio Mode停止中";return
        p=self.window.music_player;ident=self.current.get('music')
        matching=p.current is not None and (ident is None or p.current.parent.name==ident)
        playing=matching and p.playing.is_set() and not p.paused
        clock_music=self.current['clock']=='music'
        if clock_music:
            if matching:self.elapsed=max(0,p.player.position())/1000
            elif ident and getattr(p,'last_ended',None) and p.last_ended[0].parent.name==ident:
                self.elapsed=p.last_ended[1]
        else:self.elapsed+=dt
        if not clock_music or playing:self.execute_cues(self.elapsed)
        elif self.cue_audio:self.cue_audio.interrupt()
        rms=float(p.analysis.get('rms',0)) if playing else 0.
        self.last_audio=rms
        self.window.ctl.dispatch.emit({'op':'director_clock','seconds':self.elapsed,'rms':rms,'spectrum':p.analysis.get('spectrum',[]) if playing else []})
        if ident:
            queued=any(path.parent.name==ident for path in p.queue)
            self.music_status='楽曲：再生中' if playing else '楽曲：一時停止' if matching and p.paused else '楽曲：再生待ち' if queued else '楽曲：停止・終了'
        # Never let an unrelated queued track drive a saved scene. Keep the
        # final visuals and resume the scene only when its own song plays.
        if ident and clock_music and not playing:
            if matching and p.paused:
                # Pausing audio freezes cues and scene time, not body control.
                return
            self.suspend_music_motion();return
        self.music_motion_active=bool(playing and (ident or clock_music))
        self.update_motion()

    def presets(self,parent,button):
        menu=QMenu(parent)
        for name,scene in PRESETS.items():menu.addAction(name,lambda checked=False,s=scene:self.load_builtin(s))
        menu.addSeparator();menu.addAction('JSONを開く…',self.load_file);menu.addAction('現在の演出を保存…',self.save_file).setEnabled(self.current is not None)
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def load_builtin(self,scene):
        try:self.stop_pending();self.apply(scene)
        except ValueError as e:QMessageBox.warning(self.window,'AI Director',str(e))

    def load_file(self):
        name,_=QFileDialog.getOpenFileName(self.window,'スタジオ設定を開く','','Studio JSON (*.json)')
        if not name:return
        try:
            p=Path(name)
            if p.stat().st_size>MAX_SCENE_BYTES:raise ValueError('設定ファイルが大きすぎます')
            scene=json.loads(p.read_text(encoding='utf-8'));previous=(self.current or {}).get('music')
            self.stop_pending();self.apply(scene)
            if previous and previous==scene.get('music'):self.music_control('replay')
        except (OSError,ValueError,TypeError) as e:QMessageBox.warning(self.window,'AI Director',str(e))

    def save_file(self):
        if self.current is None:return
        name,_=QFileDialog.getSaveFileName(self.window,'スタジオ設定を保存','studio.json','Studio JSON (*.json)')
        if name:
            try:write_config(Path(name),self.current)
            except OSError as e:QMessageBox.warning(self.window,'AI Director',str(e))
