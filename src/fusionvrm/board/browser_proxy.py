"""GUI-thread proxy for the isolated browser process."""
import json
from fusionvrm.board.ids import BOARD_IDS, board_id
from fusionvrm.board.settings import board_settings
import os
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from fusionvrm.board.remote_media import load_url
from fusionvrm.media.client import MediaError
from pathlib import Path
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal, Slot, Qt
from fusionvrm.board.board import validate_url, MAX_HTML

class BrowserProxy(QObject):
    remote_finished = Signal(object)
    def __init__(self,owner,glass=False):
        super().__init__(owner); self.owner=owner; self.glass=glass; self.active=False; self.suppressed=False; self.desired_visible=False; self.status='未表示'; self.source_kind='empty';self.media_type=None;self.media_id=None; self.buffer=b''; self.callbacks={}; self.counter=0;self.display_seq=0;self.pending_display=None
        self.music_id=None;self.layer_music={};self.music_serial=0
        self.group_active=False;self.group_desired=False;self.board_count=0;self.desired_board_ids=set()
        self.remote_executor=ThreadPoolExecutor(max_workers=5,thread_name_prefix='board-url')
        self.remote_token=None;self.remote_job=None;self.remote_future=None;self.remote_cancel=None;self.remote_callback=None;self.remote_url=None
        self.layer_remote={}
        self.remote_finished.connect(self.finish_remote, Qt.ConnectionType.QueuedConnection)
        self.process=QProcess(self); self.process.readyReadStandardOutput.connect(self.read); self.process.readyReadStandardError.connect(self.stderr); self.process.finished.connect(self.finished); self.process.errorOccurred.connect(self.error)
    def geometry(self): return self.owner.browser_geometry()
    def send(self,op,**kw):
        number=board_id(kw.get("board_id",1))
        if self.process.state()==QProcess.ProcessState.NotRunning:
            if op in ('hide','group_hide','follow','quit','suppress','music_state','music_frame','parent'): return
            self.buffer=b''
            env=QProcessEnvironment.systemEnvironment()
            package_parent=str(Path(__file__).resolve().parents[2])
            env.insert("PYTHONPATH",package_parent+(os.pathsep+env.value("PYTHONPATH") if env.value("PYTHONPATH") else ""))
            if os.environ.get('FUSIONVRM_BROWSER_SOFTWARE')=='1':
                env.insert('QTWEBENGINE_CHROMIUM_FLAGS',(env.value('QTWEBENGINE_CHROMIUM_FLAGS')+' --disable-gpu').strip())
                env.insert('QT_OPENGL','software')
            self.process.setProcessEnvironment(env)
            self.process.start(sys.executable,['-u','-m','fusionvrm.board.browser_process']+(['--glass'] if self.glass else []))
        if number!=1 and op in ('navigate','html','media'):
            self.layer_music.pop(number,None)
            if op=='html' and kw.get('music_id'):
                self.music_serial+=1;kw['display_seq']=self.music_serial
                self.layer_music[number]=(kw['music_id'],self.music_serial)
        if number==1 and op in ('navigate','html','media'):
            self.display_seq+=1;self.pending_display=self.display_seq;kw['display_seq']=self.display_seq
            self.music_id=kw.get('music_id') if op=='html' else None
        if number==1 and op in ('navigate','html'):
            self.source_kind='url' if op=='navigate' else 'html';self.media_type=None;self.media_id=None
            if hasattr(self.owner,'media'):self.owner.media.set_board(None)
        if number==1 and op=='media':
            self.source_kind='media';self.media_type=kw['kind'];self.media_id=kw['media_id']
            if hasattr(self.owner,'media'):self.owner.media.set_board(None)
        if number==1 and op in ('navigate','html','show','media'):self.desired_visible=True
        elif number==1 and op=='hide':self.desired_visible=False
        # Pass the parent's native ID, not an X11 stacking command.
        kw['overlay_window']=int(self.owner.winId())
        self.process.write((json.dumps(dict(op=op,geometry=self.geometry(),suppressed=self.suppressed,**kw),ensure_ascii=True)+'\n').encode())
    def sync_parent(self, *, remap=False):
        if remap:self.send('parent',remap=True)
        else:self.send('parent')
    def read(self):
        self.buffer+=bytes(self.process.readAllStandardOutput())
        while b'\n' in self.buffer:
            line,self.buffer=self.buffer.split(b'\n',1)
            try: d=json.loads(line)
            except ValueError: continue
            if 'board_user_hidden' in d:
                if d['board_user_hidden']==1:self.cancel_remote()
                else:self.cancel_layer_remote(d['board_user_hidden'])
                continue
            if 'group_active' in d:
                self.group_active=bool(d['group_active']);self.group_desired=bool(d['group_desired']);self.board_count=int(d['board_count'])
                self.desired_board_ids=set(d['desired_board_ids'])
                self.owner.board_layout(self.group_active)
                continue
            if 'music_action' in d:
                number=d.get('board_id',1)
                if type(number) is not int or not 1<=number<=5:continue
                if number==1:
                    valid=(self.music_id is not None and d.get('music_id')==self.music_id and d.get('music_seq')==self.display_seq and self.source_kind=='html' and self.desired_visible)
                else:
                    valid=(self.layer_music.get(number)==(d.get('music_id'),d.get('music_seq')) and number in self.desired_board_ids)
                action=d['music_action']
                seek=isinstance(action,str) and action.startswith('seek:') and action[5:].isascii() and action[5:].isdigit() and len(action)<=12
                if valid and (action in ('play','pause','stop') or seek) and not self.owner.quitting:
                    self.owner.music_player.board_control(d['music_id'],d['music_action'],board_id=number)
                continue
            ack=d.get('display_ack')
            stale=(self.pending_display is not None and ack!=self.pending_display) or (ack is not None and ack!=self.display_seq)
            if stale:
                if 'request' in d:
                    cb=self.callbacks.pop(d['request'],None)
                    if cb:cb(d.get('report'))
                continue
            if ack is not None:self.pending_display=None
            if 'status' in d:self.status=d['status']
            if 'source_kind' in d:self.source_kind=d['source_kind']
            if 'media_type' in d:self.media_type=d['media_type']
            if 'media_id' in d:self.media_id=d['media_id']
            if 'desired_visible' in d:
                if self.desired_visible and not d['desired_visible'] and getattr(self,'remote_token',None):self.cancel_remote()
                self.desired_visible=bool(d['desired_visible'])
            if hasattr(self.owner,'media') and ('source_kind' in d or 'media_id' in d or 'desired_visible' in d):
                self.owner.media.set_board(self.media_id if self.desired_visible and self.source_kind=='media' and '失敗' not in self.status else None)
            if 'active' in d:self.active=bool(d['active']); self.owner.board_layout(getattr(self,'group_active',self.active))
            if 'request' in d:
                cb=self.callbacks.pop(d['request'],None)
                if cb:cb(d.get('report'))
    def stderr(self):
        print(bytes(self.process.readAllStandardError()).decode(errors='replace'),end='',file=sys.stderr,flush=True)
    def finished(self,code,status):
        self.cancel_all_layers()
        self.group_active=self.group_desired=False;self.board_count=0;self.desired_board_ids=set()
        self.music_id=None;self.layer_music.clear();self.pending_display=None;self.active=False; self.desired_visible=False; self.source_kind='empty';self.media_id=None;self.media_type=None
        if hasattr(self.owner,'media'):self.owner.media.set_board(None)
        self.owner.board_layout(False); self.status=f'ブラウザ終了 (exit={code})'; print(self.status,flush=True)
        callbacks,self.callbacks=self.callbacks,{}
        for cb in callbacks.values():cb(None)
    def error(self,error):
        self.status='ブラウザプロセス: '+self.process.errorString(); print(self.status,flush=True)
        if self.process.state()==QProcess.ProcessState.NotRunning:
            self.cancel_all_layers()
            self.group_active=self.group_desired=False;self.board_count=0;self.desired_board_ids=set()
            self.music_id=None;self.layer_music.clear();self.pending_display=None;self.active=False;self.desired_visible=False;self.source_kind="empty";self.media_id=None;self.media_type=None
            if hasattr(self.owner,"media"):self.owner.media.set_board(None)
            self.owner.board_layout(False)
            callbacks,self.callbacks=self.callbacks,{}
            for cb in callbacks.values():cb(None)
    def cancel_remote(self):
        if self.remote_cancel:self.remote_cancel.set()
        if self.remote_future:self.remote_future.cancel()
        if self.remote_job:self.owner.media.cancel(self.remote_job)
        cb=self.remote_callback
        self.remote_token=None;self.remote_job=None;self.remote_future=None;self.remote_cancel=None;self.remote_callback=None;self.remote_url=None
        if cb:cb({'ok':False,'accepted':False,'error':'board request superseded'})
    def start_url(self,url,callback=None):
        validate_url(url);self.cancel_remote()
        self.remote_token=uuid.uuid4().hex;self.remote_cancel=threading.Event();self.remote_callback=callback;self.remote_url=url
        self.remote_future=self.remote_executor.submit(load_url,url,self.owner.media,self.remote_token,self.remote_cancel)
        self.remote_future.add_done_callback(self.notify_remote_finished)
    def notify_remote_finished(self, future):
        # Worker threads never touch Qt widgets; stale completions are ignored.
        try:self.remote_finished.emit(future)
        except RuntimeError:pass  # QObject already destroyed during shutdown
    @Slot(object)
    def finish_remote(self, f):
        if f is not self.remote_future:
            self.finish_layer_remote(f);return
        self.remote_future=None
        cb=self.remote_callback;self.remote_callback=None
        try:ident=f.result()
        except Exception as e:
            message=str(e) if isinstance(e,MediaError) else 'リモートメディア取得失敗'
            self.cancel_remote();self.status=message
            if cb:cb({'ok':False,'accepted':True,'error':'remote_media_failed','message':message,'status':message})
            else:self.owner.ctl.dispatch.emit(dict(op='show_message',text='メディア取得失敗',duration=3.,style='normal'))
            return
        if ident is None:
            url=self.remote_url;self.cancel_remote();self.status='読込要求'
            if cb:self._report('navigate',cb,url=url)
            else:self.send('navigate',url=url)
            return
        self.remote_url=None;self.remote_job=ident
        if cb:cb({'ok':True,'accepted':True,'status':'queued','task_id':ident,'message':'Remote media downloaded; local conversion/display is pending. Do not claim it is displayed yet.'})
        # Conversion might already have finished before the GUI sees the result.
        self.remote_completed(self.owner.media.status(ident),self.remote_token)
    def remote_completed(self,row,token):
        if token!=self.remote_token or row.get('id')!=self.remote_job:return False
        if row['state'] not in ('completed','failed','cancelled'):return False
        self.remote_job=None;self.remote_token=None;self.remote_cancel=None
        if row['state']=='completed':self.owner.show_media(row['media_id'])
        else:self.status='リモートメディア変換失敗'
        return True
    def cancel_layer_remote(self,number):
        row=self.layer_remote.pop(number,None)
        if row is None:return
        row['cancel'].set()
        row['future'].cancel()
        if row.get('job'):self.owner.media.cancel(row['job'])
        if row.get('callback'):row['callback']({'ok':False,'board_id':number,'accepted':False,'error':'board request superseded'})

    def cancel_all_layers(self):
        for number in list(self.layer_remote):self.cancel_layer_remote(number)

    def start_layer_url(self,number,url,callback):
        validate_url(url);self.cancel_layer_remote(number)
        token=uuid.uuid4().hex;cancel=threading.Event()
        future=self.remote_executor.submit(load_url,url,self.owner.media,token,cancel)
        self.layer_remote[number]=dict(token=token,cancel=cancel,future=future,url=url,callback=callback,job=None)
        future.add_done_callback(self.notify_remote_finished)

    def finish_layer_remote(self,future):
        for number,row in list(self.layer_remote.items()):
            if row['future'] is not future:continue
            callback=row.pop('callback',None)
            try:ident=future.result()
            except Exception as e:
                self.layer_remote.pop(number,None)
                message=str(e) if isinstance(e,MediaError) else 'リモートメディア取得失敗'
                if callback:callback(dict(ok=False,accepted=True,board_id=number,error='remote_media_failed',message=message))
                return
            if ident is None:
                self.layer_remote.pop(number,None)
                self._report('navigate',callback,url=row['url'],board_id=number);return
            row['job']=ident
            if callback:callback(dict(ok=True,accepted=True,status='queued',board_id=number,task_id=ident))
            self.layer_remote_completed(self.owner.media.status(ident),row['token']);return

    def layer_remote_completed(self,row,token):
        for number,pending in list(self.layer_remote.items()):
            if pending['token']!=token or pending['job']!=row.get('id'):continue
            if row['state'] not in ('completed','failed','cancelled'):return False
            self.layer_remote.pop(number,None)
            if row['state']=='completed':
                try:
                    ident,ref=self.owner.media.resolve(row['media_id'])
                    self.send('media',board_id=number,path=str(ref['path']),kind=ref['kind'],media_id=ident,name=ref['name'])
                except Exception:
                    self.owner.ctl.dispatch.emit(dict(op='show_message',text=f'Board {number} メディア表示失敗',duration=3.,style='normal'))
            else:self.owner.ctl.dispatch.emit(dict(op='show_message',text=f'Board {number} メディア変換失敗',duration=3.,style='normal'))
            return True
        return False

    def navigate(self,url):self.start_url(url)
    def html(self,source):
        self.cancel_remote()
        if len(source.encode())>MAX_HTML:raise ValueError('HTML exceeds 512 KiB')
        self.status='読込要求'; self.send('html',html=source)
    def music_html(self,source,ident,board_id=1):
        if board_id==1:
            self.cancel_remote();self.status='読込要求'
        else:self.cancel_layer_remote(board_id)
        if len(source.encode())>MAX_HTML:raise ValueError('HTML exceeds 512 KiB')
        self.send('html',html=source,music_id=ident,board_id=board_id)
    def music_state(self,ident,state,board_id=1):
        if self.process.state()==QProcess.ProcessState.NotRunning:return
        if board_id==1:
            seq=self.display_seq if ident==self.music_id and self.source_kind=='html' else None
        else:
            entry=self.layer_music.get(board_id)
            seq=entry[1] if entry and entry[0]==ident else None
        if seq is not None:self.send('music_state',music_id=ident,music_seq=seq,state=state,board_id=board_id)
    def hide_music(self,ident,board_id=1):
        # Do not hide another board or cancel a user's in-flight replacement.
        if board_id==1:
            matches=self.music_id==ident and self.source_kind=='html' and not self.remote_token
        else:
            entry=self.layer_music.get(board_id)
            matches=entry and entry[0]==ident and board_id not in self.layer_remote
        if matches:self.hide_board(board_id)

    def music_frame(self,ident,data,board_id=1):
        if self.process.state()==QProcess.ProcessState.NotRunning:return
        if board_id==1:
            seq=self.display_seq if ident==self.music_id and self.source_kind=='html' else None
        else:
            entry=self.layer_music.get(board_id);seq=entry[1] if entry and entry[0]==ident else None
        if seq is not None and self.process.bytesToWrite()<65536:self.send('music_frame',music_id=ident,music_seq=seq,frame=data,board_id=board_id)
    def media(self,path,kind,ident,name=None):
        self.cancel_remote()
        self.status='メディア表示要求';self.send('media',path=str(path),kind=kind,media_id=ident,name=name)
    def set_suppressed(self,value):
        self.suppressed=bool(value)
        if self.process.state()!=QProcess.ProcessState.NotRunning:self.send('suppress')
    def show_board(self, *, activate=False, number=1):
        self.send('show',board_id=board_id(number),activate=bool(activate))
    def hide_board(self,number=1):
        number=board_id(number)
        if number==1:self.cancel_remote()
        else:self.cancel_layer_remote(number)
        self.send('hide',board_id=number)
    def show_group(self,*,activate=False):self.send('group_show',activate=bool(activate))
    def hide_group(self):self.cancel_remote();self.cancel_all_layers();self.send('group_hide')
    def reset_position(self):self.send('reset')
    def follow(self,delta):self.send('follow',delta=[delta.x(),delta.y()])
    def appearance(self,opacity,frame):
        settings=board_settings();settings.setValue('opacity',opacity);settings.setValue('frame',frame);settings.sync()
        if self.process.state()!=QProcess.ProcessState.NotRunning:self.send('appearance',opacity=opacity,frame=frame)
    def report(self,op,callback,**kw):
        number=board_id(kw.get('board_id',1))
        if op=='board_list':
            def complete_list(result):
                if isinstance(result,dict) and result.get('ok'):
                    for entry in result['boards']:
                        n=entry['board_id'];pending=self.layer_remote.get(n)
                        if n==1 and self.remote_token:entry.update(status='remote_media_pending',pending_task_id=self.remote_job)
                        elif pending:entry.update(status='remote_media_pending',pending_task_id=pending['job'])
                callback(result)
            self._report(op,complete_list,**kw);return
        if number!=1:
            if op=='navigate':self.start_layer_url(number,kw['url'],callback);return
            if op in ('html','hide','media'):self.cancel_layer_remote(number)
            if op=='board_get_state' and number in self.layer_remote:
                def complete_state(result):
                    pending=self.layer_remote.get(number)
                    if isinstance(result,dict) and pending:result.update(status='remote_media_pending',pending_task_id=pending['job'])
                    callback(result)
                self._report(op,complete_state,**kw);return
            self._report(op,callback,**kw);return
        if op=='hide':self.cancel_remote()
        if op=='navigate':self.start_url(kw['url'],callback);return
        if op=='board_get_state' and self.remote_token:
            callback({'ok':True,'visible':self.active,'source_kind':self.source_kind,'media_id':self.media_id,'media_type':self.media_type,'status':'remote_media_pending','pending_task_id':self.remote_job});return
        if op in ('html','media'):self.cancel_remote()
        self._report(op,callback,**kw)
    def _report(self,op,callback,**kw):
        if self.process.state()==QProcess.ProcessState.NotRunning:
            if op=='board_list':
                callback({'ok':True,'boards':[dict(board_id=n,exists=False,visible=False,desired_visible=False,status='未表示',source_kind='empty') for n in BOARD_IDS]});return
            if op.startswith('board_get_') or op=='hide':
                callback({'ok':op in ('board_get_state','hide'),'board_id':kw.get('board_id',1),'exists':False,'visible':False,'status':'未表示'});return
        self.counter+=1; request=self.counter; self.callbacks[request]=callback
        def expire():
            cb=self.callbacks.pop(request,None)
            if cb:cb(None)
        QTimer.singleShot(35000 if op in ('navigate','html') else 10000,expire)
        self.send(op,request=request,**kw)
    def shutdown(self):
        self.cancel_remote();self.cancel_all_layers();self.remote_executor.shutdown(wait=False,cancel_futures=True)
        if self.process.state()!=QProcess.ProcessState.NotRunning:
            self.send('quit'); self.process.waitForBytesWritten(300)
            if not self.process.waitForFinished(1200):
                self.process.terminate()
                if not self.process.waitForFinished(500):self.process.kill(); self.process.waitForFinished(500)
