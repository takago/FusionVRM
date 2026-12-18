"""Isolate native browser crashes from the avatar process, using private stdio IPC."""
import json
import faulthandler
import sys
import threading
from PySide6.QtCore import QObject, Signal, QPoint, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from fusionvrm.board.ids import BOARD_IDS, board_id
from fusionvrm.board.board_read import read_script, parse_read
from fusionvrm.board.board_network import configure_board_proxy


def send(**data):
    print(json.dumps(data, ensure_ascii=True), flush=True)

class Owner:
    def __init__(self,group_changed): self.geometry = [100,100,420,680]; self.board=None; self.group_changed=group_changed
    def x(self): return self.geometry[0]
    def y(self): return self.geometry[1]
    def width(self): return self.geometry[2]
    def screen(self): return QApplication.screenAt(QPoint(self.x()+self.width()//2,self.y()+40)) or QApplication.primaryScreen()
    def board_layout(self,visible):
        send(active=visible,desired_visible=self.board.desired_visible if self.board else visible,source_kind=self.board.source_kind if self.board else 'empty',media_type=self.board.media_type if self.board else None,media_id=self.board.media_id if self.board else None,status=self.board.status if self.board else '未表示')
        self.group_changed()

class LayerOwner:
    def __init__(self,commands): self.commands=commands
    def x(self):return self.commands.owner.x()
    def y(self):return self.commands.owner.y()
    def width(self):return self.commands.owner.width()
    def screen(self):return self.commands.owner.screen()
    def board_layout(self,visible):self.commands.group_changed()

class Commands(QObject):
    received = Signal(str)
    def __init__(self,app,relay=None):
        super().__init__(); self.app=app; self.owner=Owner(self.group_changed); self.board=None; self.layers={}; self.restore_layers=[]; self.suppressed=False; self.relay=relay; self.load_request=None; self.layer_requests={}
        self.received.connect(self.run)
        self.overlay_window=0
    def boards(self):
        return ([self.board] if self.board is not None else [])+list(self.layers.values())

    def group_changed(self):
        boards=self.boards()
        send(group_active=any(b.active for b in boards),group_desired=any(b.desired_visible for b in boards),board_count=len(boards),desired_board_ids=sorted(b.board_number for b in boards if b.desired_visible))

    def wire_layer(self,b):
        b.music_callback=lambda ident, seq, action: self.music_action(b,ident,seq,action)
        b.new_board_callback=self.new_layer
        b.copy_board_callback=self.copy_layer
        b.select_board_callback=self.select_board
        b.manual_hide_callback=lambda number:send(board_user_hidden=number)
        b.manual_edit_callback=self.manual_edit
        if self.relay:
            def proxy_auth(url,auth,host):
                if host in ('127.0.0.1',f'127.0.0.1:{self.relay.server_port}'):
                    auth.setUser(self.relay.user);auth.setPassword(self.relay.password)
            b.page().proxyAuthenticationRequired.connect(proxy_auth)

    def music_action(self,b,ident,seq,action):
        if b not in self.boards() or not b.desired_visible or b.source_kind!='html':return
        if (ident,seq)!=(b.music_id,b.music_seq):return
        send(music_action=action,music_id=ident,music_seq=seq,board_id=b.board_number)

    def manual_edit(self,number):
        self.cancel_layer_request(number,'page replaced by manual edit')
        send(board_user_hidden=number)

    def select_board(self,number):
        b=self.board if number==1 else self.ensure_layer(number)
        if b is not None:b.show_board(activate=True)

    def new_layer(self,source):
        number=next((n for n in BOARD_IDS[1:] if n not in self.layers),None)
        if number is None:
            QMessageBox.information(source,'Board','最大5枚まで表示できます．');return None
        return self.ensure_layer(number,source,show=True)

    def ensure_layer(self,number,source=None,show=False):
        number=board_id(number)
        if number==1:return self.board
        if number in self.layers:return self.layers[number]
        from fusionvrm.board.board import MiniBrowser
        source=source or self.board
        b=MiniBrowser(LayerOwner(self),glass=source.glass if source else '--glass' in sys.argv,board_number=number)
        self.layers[number]=b;self.wire_layer(b);b.remove_board_callback=self.remove_layer
        b.view.loadStarted.connect(lambda b=b:self.layer_started(b))
        b.view.loadFinished.connect(lambda ok,b=b:self.layer_loaded(b,ok))
        b.set_overlay_parent(self.overlay_window);b.set_suppressed(self.suppressed)
        if not b._positioned and source is not None:
            b.resize(source.size());b.move(source.pos());b._positioned=True;b.follow(QPoint(32*(number-1),32*(number-1)))
        if show:b.show_board(activate=True)
        self.group_changed();return b

    def layer_started(self,b):
        pending=self.layer_requests.get(b.board_number)
        if self.layers.get(b.board_number) is b and pending is not None:
            # MiniBrowser increments revision in both html/navigate and loadStarted.
            self.layer_requests[b.board_number]=(pending[0],b.revision)

    def layer_loaded(self,b,ok):
        if self.layers.get(b.board_number) is not b or b.source_kind=='media':return
        pending=self.layer_requests.pop(b.board_number,None)
        if pending is not None:
            request,revision=pending
            send(request=request,report={'ok':bool(ok) and b.revision==revision,'accepted':True,'board_id':b.board_number,'status':b.status,'visible':b.active,'scope':'main page; individual resources not verified'})

    def cancel_layer_request(self,number,message):
        pending=self.layer_requests.pop(number,None)
        if pending is not None:send(request=pending[0],report={'ok':False,'accepted':True,'board_id':number,'error':message})

    def slot_state(self,number):
        b=self.board if number==1 else self.layers.get(number)
        if b is None:return dict(board_id=number,exists=False,visible=False,desired_visible=False,status='未表示',source_kind='empty')
        return dict(board_id=number,exists=True,visible=b.active,desired_visible=b.desired_visible,status=b.status,source_kind=b.source_kind,media_id=b.media_id,media_type=b.media_type,opacity=b.opacity_slider.value())

    def targeted(self,d,number):
        op=d['op'];request=d.get('request')
        def reply(**result):
            if request is not None:send(request=request,report=dict(board_id=number,**result))
        b=self.board if number==1 else self.layers.get(number)
        if op=='board_set_opacity':
            value=d['opacity']
            if type(value) is not int or not 0<=value<=100:raise ValueError('opacity must be 0..100')
            if b is None:b=self.ensure_layer(number)
            b.opacity_slider.setValue(value);reply(ok=True,opacity=value);return
        if op=='hide':
            if b is not None:
                self.restore_layers=[x for x in self.restore_layers if x is not b];b.hide_board(reason='IPC')
            reply(ok=True,visible=False);return
        if b is None:b=self.ensure_layer(number)
        if op=='show':
            b.show_board(activate=d.get('activate') is True);reply(ok=True,visible=b.active);return
        if op in ('navigate','html'):
            if b.status=='読込中':
                if not (getattr(b,'music_id',None) or d.get('music_id')):
                    reply(ok=False,accepted=False,retryable=True,error='board loading; retry later',status=b.status);return
                self.cancel_layer_request(number,'music replaced pending page');b.view.stop()
            if request is not None:self.layer_requests[number]=(request,b.revision+1)
            try:
                if op=='navigate':b.navigate(d['url'])
                else:
                    b.html(d['html'],music=bool(d.get('music_id')))
                    if d.get('music_id'):b.show_music_controls(d['music_id'],d['display_seq'])
            except Exception:
                self.cancel_layer_request(number,'page request failed');raise
            if request is not None:
                def expire():
                    if self.layer_requests.get(number,(None,None))[0]==request:
                        self.cancel_layer_request(number,'page load timeout');b.view.stop()
                QTimer.singleShot(30000,expire)
            return
        if op=='media':
            self.cancel_layer_request(number,'media replaced pending page');b.media(d['path'],d['kind'],d['media_id'],d.get('name'));reply(ok=True,visible=b.active);return
        raise ValueError('unknown targeted board command')

    def copy_layer(self,source):
        if source.music_id or source.source_kind not in ('url','html'):return
        if source.source_kind=='html' and source.original_html is None:return
        if source.source_kind=='url':
            from fusionvrm.board.board import validate_url
            url=source.page().url().toString()
            try:validate_url(url)
            except ValueError:return
        b=self.new_layer(source)
        if b is None:return
        if source.source_kind=='html':b.html(source.original_html)
        else:b.navigate(url)

    def remove_layer(self,b):
        if self.layers.get(b.board_number) is not b:return
        self.cancel_layer_request(b.board_number,'board removed')
        send(board_user_hidden=b.board_number)
        self.layers.pop(b.board_number);self.restore_layers=[x for x in self.restore_layers if x is not b]
        b.hide_board();b.shutdown();self.group_changed()

    def hide_group(self):
        # Keep contents and restore only windows that were visible by intent.
        visible=[b for b in self.boards() if b.desired_visible]
        if visible:self.restore_layers=visible
        for b in visible:b.hide_board(reason='group')
        self.group_changed()

    def show_group(self,activate=False):
        boards=self.boards()
        restore=[b for b in self.restore_layers if b in boards]
        self.restore_layers=[]
        for b in restore or ([self.board] if self.board else []):b.show_board(activate=activate and b is self.board)
        self.group_changed()

    def run(self,line):
        d={}
        try:
            d=json.loads(line); op=d['op']
            if op=='quit':
                for b in self.boards():b.hide_board();b.view.stop()
                self.app.quit(); return
            if 'geometry' in d: self.owner.geometry=d['geometry']
            if 'overlay_window' in d:self.overlay_window=int(d['overlay_window']) if QApplication.platformName()=='xcb' else 0
            if op=='parent' and self.board is None:return
            self.suppressed=bool(d.get('suppressed',self.suppressed))
            if op=='board_list':
                send(request=d['request'],report={'ok':True,'boards':[self.slot_state(n) for n in BOARD_IDS]});return
            number=board_id(d.get('board_id',1))
            if op.startswith('board_get_'):
                self.read_board(d); return
            if self.board is None:
                from fusionvrm.board.board import MiniBrowser
                print('browser: creating native surface',file=sys.stderr,flush=True)
                self.board=MiniBrowser(self.owner,glass='--glass' in sys.argv)
                self.owner.board=self.board
                self.wire_layer(self.board)
                print('browser: native surface created',file=sys.stderr,flush=True)
                self.board.view.loadFinished.connect(self.loaded)
            b=self.board
            for layer in self.boards():
                layer.set_overlay_parent(self.overlay_window)
            if op=='parent':
                if d.get('remap') is True and not self.suppressed:
                    for layer in self.boards():layer.remap_after_mode_change()
                return
            if op=='music_frame':
                target=b if number==1 else self.layers.get(number)
                if target is not None:target.update_music_frame(d['music_id'],d['music_seq'],d['frame'])
                return
            if op=='music_state':
                target=b if number==1 else self.layers.get(number)
                if target is not None:target.update_music_controls(d['music_id'],d['music_seq'],d['state'])
                return
            for layer in self.boards():layer.set_suppressed(self.suppressed)
            if op=='group_hide':self.hide_group();return
            if op=='group_show':self.show_group(d.get('activate') is True);return
            if number!=1 or op=='board_set_opacity':
                self.targeted(d,number);return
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
                    b.html(d['html'],music=bool(d.get('music_id')))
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
            elif op=='hide':
                self.restore_layers=[x for x in self.restore_layers if x is not b];b.hide_board(reason='IPC')
            elif op=='appearance': b.appearance(d['opacity'],d['frame'])
            elif op=='reset': b.reset_position()
            elif op=='follow':
                for layer in self.boards():layer.follow(QPoint(*d['delta']))
            elif op=='diagnose': b.page().runJavaScript(d['script'],lambda result:send(report=result,request=d['request']))
            elif op=='logs': send(report='\n'.join(b.page().console_log),request=d['request'])
            else: raise ValueError('unknown browser command')
            send(display_ack=d.get('display_seq'),status=b.status,active=b.active,desired_visible=b.desired_visible,source_kind=b.source_kind,media_type=b.media_type,media_id=b.media_id)
            if op in ('show','hide','media') and 'request' in d:send(request=d['request'],report={'ok':True,'board_id':1,'visible':b.active})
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
        op=d['op']; request=d['request']; number=board_id(d.get('board_id',1));b=self.board if number==1 else self.layers.get(number)
        def reply(**result): send(report=dict(board_id=number,**result),request=request)
        if b is None:
            reply(ok=op=='board_get_state',exists=False,visible=False,status='未表示',error='no board content' if op!='board_get_state' else None); return
        if b.source_kind=='media':
            reply(ok=op=='board_get_state',exists=True,opacity=b.opacity_slider.value(),visible=b.active,status=b.status,source_kind='media',media_type=b.media_type,media_id=b.media_id,error=None if op=='board_get_state' else 'local media: DOM unavailable');return
        url=b.page().url()
        # setHtml uses data: URLs which may contain the entire document.
        kind='url' if url.scheme() in ('http','https') else b.source_kind
        state=dict(exists=True,opacity=b.opacity_slider.value(),visible=b.active,status=b.status,source_kind=kind,
                   url=url.toString()[:2048] if url.scheme() in ('http','https') else None,
                   title=b.page().title()[:512])
        if op=='board_get_state': reply(ok=True,**state); return
        if not (b.active or (b.suppressed and b.desired_visible)) or b.status!='読込完了':
            reply(ok=False,error='board hidden or page not ready',retryable=b.active and b.status=='読込中',**state); return
        script=read_script(op,d.get('offset',0),d.get('limit',4000))
        revision=b.revision
        def done(raw):
            if (number!=1 and self.layers.get(number) is not b) or not (b.active or (b.suppressed and b.desired_visible)) or b.revision!=revision or b.status!='読込完了':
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
