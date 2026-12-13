"""Isolate native browser crashes from the avatar process, using private stdio IPC."""
import json
import faulthandler
import sys
import threading
from PySide6.QtCore import QObject, Signal, QPoint, QTimer
from PySide6.QtWidgets import QApplication
from fusionvrm.board.board_read import read_script, parse_read
from fusionvrm.board.board_network import configure_board_proxy


def send(**data):
    print(json.dumps(data, ensure_ascii=True), flush=True)

class Owner:
    def __init__(self): self.geometry = [100,100,420,680]; self.board=None
    def x(self): return self.geometry[0]
    def y(self): return self.geometry[1]
    def width(self): return self.geometry[2]
    def screen(self): return QApplication.screenAt(QPoint(self.x()+self.width()//2,self.y()+40)) or QApplication.primaryScreen()
    def board_layout(self,visible): send(active=visible,desired_visible=self.board.desired_visible if self.board else visible,source_kind=self.board.source_kind if self.board else 'empty',media_type=self.board.media_type if self.board else None,media_id=self.board.media_id if self.board else None,status=self.board.status if self.board else '未表示')

class Commands(QObject):
    received = Signal(str)
    def __init__(self,app,relay=None):
        super().__init__(); self.app=app; self.owner=Owner(); self.board=None; self.relay=relay; self.load_request=None
        self.received.connect(self.run)
        self.overlay_window=0
    def run(self,line):
        d={}
        try:
            d=json.loads(line); op=d['op']
            if op=='quit':
                if self.board: self.board.hide_board(); self.board.view.stop()
                self.app.quit(); return
            if 'geometry' in d: self.owner.geometry=d['geometry']
            if 'overlay_window' in d:self.overlay_window=int(d['overlay_window']) if QApplication.platformName()=='xcb' else 0
            if op=='parent' and self.board is None:return
            if op.startswith('board_get_'):
                self.read_board(d); return
            if self.board is None:
                from fusionvrm.board.board import MiniBrowser
                print('browser: creating native surface',file=sys.stderr,flush=True)
                self.board=MiniBrowser(self.owner,glass='--glass' in sys.argv)
                self.owner.board=self.board
                self.board.music_callback=lambda ident, seq, action: send(music_action=action, music_id=ident, music_seq=seq)
                if self.relay:
                    def proxy_auth(url, auth, host):
                        if host in ('127.0.0.1', f'127.0.0.1:{self.relay.server_port}'):
                            auth.setUser(self.relay.user); auth.setPassword(self.relay.password)
                    self.board.page().proxyAuthenticationRequired.connect(proxy_auth)
                print('browser: native surface created',file=sys.stderr,flush=True)
                self.board.view.loadFinished.connect(self.loaded)
            b=self.board
            b.set_overlay_parent(self.overlay_window)
            if op=='parent':return
            if op=='music_state':
                b.update_music_controls(d['music_id'],d['music_seq'],d['state']);return
            b.set_suppressed(d.get('suppressed',False))
            if op in ('navigate','html'):
                if b.status=='読込中' and not (b.music_id or (op=='html' and d.get('music_id'))):
                    if 'request' in d:send(request=d['request'],report={'ok':False,'accepted':False,'retryable':True,'error':'board loading; retry later','status':b.status})
                    else:send(status='読込中（新しい表示要求を受理できません）')
                    send(display_ack=d.get('display_seq'),status=b.status,active=b.active,desired_visible=b.desired_visible,source_kind=b.source_kind,media_type=b.media_type,media_id=b.media_id)
                    return
                if b.status=='読込中' and (b.music_id or d.get('music_id')):
                    if self.load_request is not None:send(request=self.load_request,report={'ok':False,'accepted':True,'error':'music replaced pending page'})
                    self.load_request=None;b.view.stop()
                self.load_request=d.get('request')
                if op=='navigate':b.navigate(d['url'])
                else:
                    b.html(d['html'])
                    if d.get('music_id'):b.show_music_controls(d['music_id'],d['display_seq'])
                request=self.load_request
                if request is not None:
                    def expire():
                        if self.load_request==request:
                            self.load_request=None;send(request=request,report={'ok':False,'accepted':True,'error':'page load timeout','status':b.status});b.view.stop()
                    QTimer.singleShot(30000,expire)
            elif op=='media':
                if self.load_request is not None:send(request=self.load_request,report={'ok':False,'accepted':True,'error':'media replaced pending page'})
                self.load_request=None;b.media(d['path'],d['kind'],d['media_id'],d.get('name'))
            elif op=='suppress':pass
            elif op=='show': b.show_board(activate=d.get('activate') is True)
            elif op=='raise':
                if b.active and b.desired_visible and not b.suppressed:b.raise_()
            elif op=='hide': b.hide_board(reason='IPC')
            elif op=='appearance': b.appearance(d['opacity'],d['frame'])
            elif op=='reset': b.reset_position()
            elif op=='follow': b.follow(QPoint(*d['delta']))
            elif op=='diagnose': b.page().runJavaScript(d['script'],lambda result:send(report=result,request=d['request']))
            elif op=='logs': send(report='\n'.join(b.page().console_log),request=d['request'])
            else: raise ValueError('unknown browser command')
            send(display_ack=d.get('display_seq'),status=b.status,active=b.active,desired_visible=b.desired_visible,source_kind=b.source_kind,media_type=b.media_type,media_id=b.media_id)
        except Exception as e:
            if 'request' in d:
                if self.load_request==d['request']:self.load_request=None
                send(report={'ok':False,'error':type(e).__name__},request=d['request'])
            else: send(status=str(e))
            if 'display_seq' in d:send(display_ack=d['display_seq'],status='メディア表示失敗' if d.get('op')=='media' else '表示要求失敗',source_kind='empty',media_id=None,media_type=None)

    def loaded(self,ok):
        if self.board.source_kind=='media':return
        send(status=self.board.status,source_kind=self.board.source_kind,media_type=self.board.media_type,media_id=self.board.media_id)
        request,self.load_request=self.load_request,None
        if request is not None:
            send(request=request,report={'ok':bool(ok),'accepted':True,'status':self.board.status,'visible':self.board.active,'scope':'main page; individual resources not verified'})

    def read_board(self,d):
        op=d['op']; request=d['request']; b=self.board
        def reply(**result): send(report=result,request=request)
        if b is None:
            reply(ok=op=='board_get_state',visible=False,status='未表示',error='no board content' if op!='board_get_state' else None); return
        if b.source_kind=='media':
            reply(ok=op=='board_get_state',visible=b.active,status=b.status,source_kind='media',media_type=b.media_type,media_id=b.media_id,error=None if op=='board_get_state' else 'local media: DOM unavailable');return
        url=b.page().url()
        # setHtml uses data: URLs which may contain the entire document.
        kind='url' if url.scheme() in ('http','https') else b.source_kind
        state=dict(visible=b.active,status=b.status,source_kind=kind,
                   url=url.toString()[:2048] if url.scheme() in ('http','https') else None,
                   title=b.page().title()[:512])
        if op=='board_get_state': reply(ok=True,**state); return
        if not (b.active or (b.suppressed and b.desired_visible)) or b.status!='読込完了':
            reply(ok=False,error='board hidden or page not ready',retryable=b.active and b.status=='読込中',**state); return
        script=read_script(op,d.get('offset',0),d.get('limit',4000))
        revision=b.revision
        def done(raw):
            if not (b.active or (b.suppressed and b.desired_visible)) or b.revision!=revision or b.status!='読込完了':
                reply(ok=False,error='board changed while reading'); return
            try: reply(ok=True,**state,**parse_read(raw,op))
            except Exception: reply(ok=False,error='DOM read failed')
        from PySide6.QtWebEngineCore import QWebEngineScript
        b.page().runJavaScript(script,QWebEngineScript.ScriptWorldId.ApplicationWorld.value,done)

def main():
    faulthandler.enable()
    relay=configure_board_proxy()
    # Import WebEngine only after the network flags have been set.
    from fusionvrm.board.board import MiniBrowser
    app=QApplication([]); app.setQuitOnLastWindowClosed(False)
    c=Commands(app,relay)
    def reader():
        for line in sys.stdin: c.received.emit(line)
        c.received.emit('{"op":"quit"}')
    threading.Thread(target=reader,daemon=True).start()
    try: app.exec()
    finally:
        if relay: relay.close()

if __name__=='__main__': main()
