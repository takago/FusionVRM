"""GUI-thread proxy for the isolated browser process."""
import json
from fusionvrm.board.settings import board_settings
import os
import sys
from pathlib import Path
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer
from fusionvrm.board.board import validate_url, MAX_HTML

class BrowserProxy(QObject):
    def __init__(self,owner,glass=False):
        super().__init__(owner); self.owner=owner; self.glass=glass; self.active=False; self.suppressed=False; self.desired_visible=False; self.status='未表示'; self.buffer=b''; self.callbacks={}; self.counter=0
        self.process=QProcess(self); self.process.readyReadStandardOutput.connect(self.read); self.process.readyReadStandardError.connect(self.stderr); self.process.finished.connect(self.finished); self.process.errorOccurred.connect(self.error)
    def geometry(self): return self.owner.browser_geometry()
    def send(self,op,**kw):
        if self.process.state()==QProcess.ProcessState.NotRunning:
            if op in ('hide','follow','quit','suppress'): return
            self.buffer=b''
            env=QProcessEnvironment.systemEnvironment()
            package_parent=str(Path(__file__).resolve().parents[2])
            env.insert("PYTHONPATH",package_parent+(os.pathsep+env.value("PYTHONPATH") if env.value("PYTHONPATH") else ""))
            if os.environ.get('FUSIONVRM_BROWSER_SOFTWARE')=='1':
                env.insert('QTWEBENGINE_CHROMIUM_FLAGS',(env.value('QTWEBENGINE_CHROMIUM_FLAGS')+' --disable-gpu').strip())
                env.insert('QT_OPENGL','software')
            self.process.setProcessEnvironment(env)
            self.process.start(sys.executable,['-u','-m','fusionvrm.board.browser_process']+(['--glass'] if self.glass else []))
        if op in ('navigate','html','show'):self.desired_visible=True
        elif op=='hide':self.desired_visible=False
        self.process.write((json.dumps(dict(op=op,geometry=self.geometry(),suppressed=self.suppressed,**kw),ensure_ascii=True)+'\n').encode())
    def read(self):
        self.buffer+=bytes(self.process.readAllStandardOutput())
        while b'\n' in self.buffer:
            line,self.buffer=self.buffer.split(b'\n',1)
            try: d=json.loads(line)
            except ValueError: continue
            if 'status' in d:self.status=d['status']
            if 'desired_visible' in d:self.desired_visible=bool(d['desired_visible'])
            if 'active' in d:self.active=bool(d['active']); self.owner.board_layout(self.active)
            if 'request' in d:
                cb=self.callbacks.pop(d['request'],None)
                if cb:cb(d.get('report'))
    def stderr(self):
        print(bytes(self.process.readAllStandardError()).decode(errors='replace'),end='',file=sys.stderr,flush=True)
    def finished(self,code,status):
        self.active=False; self.desired_visible=False; self.owner.board_layout(False); self.status=f'ブラウザ終了 (exit={code})'; print(self.status,flush=True)
        callbacks,self.callbacks=self.callbacks,{}
        for cb in callbacks.values():cb(None)
    def error(self,error):
        self.status='ブラウザプロセス: '+self.process.errorString(); print(self.status,flush=True)
        if self.process.state()==QProcess.ProcessState.NotRunning:
            self.active=False;self.desired_visible=False;self.owner.board_layout(False)
            callbacks,self.callbacks=self.callbacks,{}
            for cb in callbacks.values():cb(None)
    def navigate(self,url):validate_url(url); self.status='読込要求'; self.send('navigate',url=url)
    def html(self,source):
        if len(source.encode())>MAX_HTML:raise ValueError('HTML exceeds 512 KiB')
        self.status='読込要求'; self.send('html',html=source)
    def set_suppressed(self,value):
        self.suppressed=bool(value)
        if self.process.state()!=QProcess.ProcessState.NotRunning:self.send('suppress')
    def show_board(self):self.send('show')
    def hide_board(self):self.send('hide')
    def reset_position(self):self.send('reset')
    def follow(self,delta):self.send('follow',delta=[delta.x(),delta.y()])
    def appearance(self,opacity,frame):
        settings=board_settings();settings.setValue('opacity',opacity);settings.setValue('frame',frame);settings.sync()
        if self.process.state()!=QProcess.ProcessState.NotRunning:self.send('appearance',opacity=opacity,frame=frame)
    def report(self,op,callback,**kw):
        if op.startswith('board_get_') and self.process.state()==QProcess.ProcessState.NotRunning:
            callback({'ok':op=='board_get_state','visible':False,'status':'未表示'});return
        self.counter+=1; request=self.counter; self.callbacks[request]=callback
        def expire():
            cb=self.callbacks.pop(request,None)
            if cb:cb(None)
        QTimer.singleShot(35000 if op in ('navigate','html') else 10000,expire)
        self.send(op,request=request,**kw)
    def shutdown(self):
        if self.process.state()!=QProcess.ProcessState.NotRunning:
            self.send('quit'); self.process.waitForBytesWritten(300)
            if not self.process.waitForFinished(1200):
                self.process.terminate()
                if not self.process.waitForFinished(500):self.process.kill(); self.process.waitForFinished(500)
