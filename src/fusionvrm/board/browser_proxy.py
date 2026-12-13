"""GUI-thread proxy for the isolated browser process."""
import json
from fusionvrm.board.settings import board_settings
import os
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from fusionvrm.board.remote_media import load_url
from fusionvrm.media.client import MediaError
from pathlib import Path
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer
from fusionvrm.board.board import validate_url, MAX_HTML

class BrowserProxy(QObject):
    def __init__(self,owner,glass=False):
        super().__init__(owner); self.owner=owner; self.glass=glass; self.active=False; self.suppressed=False; self.desired_visible=False; self.status='未表示'; self.source_kind='empty';self.media_type=None;self.media_id=None; self.buffer=b''; self.callbacks={}; self.counter=0;self.display_seq=0;self.pending_display=None
        self.music_id=None
        self.remote_executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='board-url')
        self.remote_token=None;self.remote_job=None;self.remote_future=None;self.remote_cancel=None;self.remote_callback=None;self.remote_url=None
        self.remote_timer=QTimer(self);self.remote_timer.setInterval(100);self.remote_timer.timeout.connect(self.poll_remote)
        self.process=QProcess(self); self.process.readyReadStandardOutput.connect(self.read); self.process.readyReadStandardError.connect(self.stderr); self.process.finished.connect(self.finished); self.process.errorOccurred.connect(self.error)
    def geometry(self): return self.owner.browser_geometry()
    def send(self,op,**kw):
        if self.process.state()==QProcess.ProcessState.NotRunning:
            if op in ('hide','follow','quit','suppress','music_state','raise','parent'): return
            self.buffer=b''
            env=QProcessEnvironment.systemEnvironment()
            package_parent=str(Path(__file__).resolve().parents[2])
            env.insert("PYTHONPATH",package_parent+(os.pathsep+env.value("PYTHONPATH") if env.value("PYTHONPATH") else ""))
            if os.environ.get('FUSIONVRM_BROWSER_SOFTWARE')=='1':
                env.insert('QTWEBENGINE_CHROMIUM_FLAGS',(env.value('QTWEBENGINE_CHROMIUM_FLAGS')+' --disable-gpu').strip())
                env.insert('QT_OPENGL','software')
            self.process.setProcessEnvironment(env)
            self.process.start(sys.executable,['-u','-m','fusionvrm.board.browser_process']+(['--glass'] if self.glass else []))
        if op in ('navigate','html','media'):
            self.display_seq+=1;self.pending_display=self.display_seq;kw['display_seq']=self.display_seq
            self.music_id=kw.get('music_id') if op=='html' else None
        if op in ('navigate','html'):
            self.source_kind='url' if op=='navigate' else 'html';self.media_type=None;self.media_id=None
            if hasattr(self.owner,'media'):self.owner.media.set_board(None)
        if op=='media':
            self.source_kind='media';self.media_type=kw['kind'];self.media_id=kw['media_id']
            if hasattr(self.owner,'media'):self.owner.media.set_board(None)
        if op in ('navigate','html','show','media'):self.desired_visible=True
        elif op=='hide':self.desired_visible=False
        # Pass the parent's native ID, not an X11 stacking command.
        kw['overlay_window']=int(self.owner.winId())
        self.process.write((json.dumps(dict(op=op,geometry=self.geometry(),suppressed=self.suppressed,**kw),ensure_ascii=True)+'\n').encode())
    def sync_parent(self):
        self.send('parent')
    def read(self):
        self.buffer+=bytes(self.process.readAllStandardOutput())
        while b'\n' in self.buffer:
            line,self.buffer=self.buffer.split(b'\n',1)
            try: d=json.loads(line)
            except ValueError: continue
            if 'music_action' in d:
                if (self.music_id is not None and d.get('music_id')==self.music_id and d.get('music_seq')==self.display_seq and self.source_kind=='html' and self.desired_visible and d['music_action'] in ('play','pause','stop') and not self.owner.quitting):
                    self.owner.music_player.board_control(self.music_id,d['music_action'])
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
            if 'active' in d:self.active=bool(d['active']); self.owner.board_layout(self.active)
            if 'request' in d:
                cb=self.callbacks.pop(d['request'],None)
                if cb:cb(d.get('report'))
    def stderr(self):
        print(bytes(self.process.readAllStandardError()).decode(errors='replace'),end='',file=sys.stderr,flush=True)
    def finished(self,code,status):
        self.music_id=None;self.pending_display=None;self.active=False; self.desired_visible=False; self.source_kind='empty';self.media_id=None;self.media_type=None
        if hasattr(self.owner,'media'):self.owner.media.set_board(None)
        self.owner.board_layout(False); self.status=f'ブラウザ終了 (exit={code})'; print(self.status,flush=True)
        callbacks,self.callbacks=self.callbacks,{}
        for cb in callbacks.values():cb(None)
    def error(self,error):
        self.status='ブラウザプロセス: '+self.process.errorString(); print(self.status,flush=True)
        if self.process.state()==QProcess.ProcessState.NotRunning:
            self.music_id=None;self.pending_display=None;self.active=False;self.desired_visible=False;self.source_kind="empty";self.media_id=None;self.media_type=None
            if hasattr(self.owner,"media"):self.owner.media.set_board(None)
            self.owner.board_layout(False)
            callbacks,self.callbacks=self.callbacks,{}
            for cb in callbacks.values():cb(None)
    def cancel_remote(self):
        self.remote_timer.stop()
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
        self.remote_timer.start()
    def poll_remote(self):
        f=self.remote_future
        if f is None or not f.done():return
        self.remote_timer.stop();self.remote_future=None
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
    def navigate(self,url):self.start_url(url)
    def html(self,source):
        self.cancel_remote()
        if len(source.encode())>MAX_HTML:raise ValueError('HTML exceeds 512 KiB')
        self.status='読込要求'; self.send('html',html=source)
    def music_html(self,source,ident):
        self.cancel_remote()
        if len(source.encode())>MAX_HTML:raise ValueError('HTML exceeds 512 KiB')
        self.status='読込要求';self.send('html',html=source,music_id=ident)
    def music_state(self,ident,state):
        if ident==self.music_id and self.source_kind=='html' and self.process.state()!=QProcess.ProcessState.NotRunning:
            self.send('music_state',music_id=ident,music_seq=self.display_seq,state=state)
    def media(self,path,kind,ident,name=None):
        self.cancel_remote()
        self.status='メディア表示要求';self.send('media',path=str(path),kind=kind,media_id=ident,name=name)
    def set_suppressed(self,value):
        self.suppressed=bool(value)
        if self.process.state()!=QProcess.ProcessState.NotRunning:self.send('suppress')
    def show_board(self, *, activate=False):self.send('show',activate=bool(activate))
    def raise_board(self):
        if self.desired_visible and not self.suppressed:self.show_board(activate=True)
    def hide_board(self):self.cancel_remote();self.send('hide')
    def reset_position(self):self.send('reset')
    def follow(self,delta):self.send('follow',delta=[delta.x(),delta.y()])
    def appearance(self,opacity,frame):
        settings=board_settings();settings.setValue('opacity',opacity);settings.setValue('frame',frame);settings.sync()
        if self.process.state()!=QProcess.ProcessState.NotRunning:self.send('appearance',opacity=opacity,frame=frame)
    def report(self,op,callback,**kw):
        if op=='navigate':self.start_url(kw['url'],callback);return
        if op=='board_get_state' and self.remote_token:
            callback({'ok':True,'visible':self.active,'source_kind':self.source_kind,'media_id':self.media_id,'media_type':self.media_type,'status':'remote_media_pending','pending_task_id':self.remote_job});return
        if op=='html':self.cancel_remote()
        self._report(op,callback,**kw)
    def _report(self,op,callback,**kw):
        if op.startswith('board_get_') and self.process.state()==QProcess.ProcessState.NotRunning:
            callback({'ok':op=='board_get_state','visible':False,'status':'未表示'});return
        self.counter+=1; request=self.counter; self.callbacks[request]=callback
        def expire():
            cb=self.callbacks.pop(request,None)
            if cb:cb(None)
        QTimer.singleShot(35000 if op in ('navigate','html') else 10000,expire)
        self.send(op,request=request,**kw)
    def shutdown(self):
        self.cancel_remote();self.remote_executor.shutdown(wait=False,cancel_futures=True)
        if self.process.state()!=QProcess.ProcessState.NotRunning:
            self.send('quit'); self.process.waitForBytesWritten(300)
            if not self.process.waitForFinished(1200):
                self.process.terminate()
                if not self.process.waitForFinished(500):self.process.kill(); self.process.waitForFinished(500)
