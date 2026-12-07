"""Isolate native browser crashes from the avatar process, using private stdio IPC."""
import json
import faulthandler
import sys
import threading
from PySide6.QtCore import QObject, Signal, QPoint
from PySide6.QtWidgets import QApplication
from board import MiniBrowser


def send(**data):
    print(json.dumps(data, ensure_ascii=True), flush=True)

class Owner:
    def __init__(self): self.geometry = [100,100,420,680]
    def x(self): return self.geometry[0]
    def y(self): return self.geometry[1]
    def width(self): return self.geometry[2]
    def screen(self): return QApplication.screenAt(QPoint(self.x()+self.width()//2,self.y()+40)) or QApplication.primaryScreen()
    def board_layout(self,visible): send(active=visible)

class Commands(QObject):
    received = Signal(str)
    def __init__(self,app):
        super().__init__(); self.app=app; self.owner=Owner(); self.board=None
        self.received.connect(self.run)
    def run(self,line):
        try:
            d=json.loads(line); op=d['op']
            if op=='quit':
                if self.board: self.board.hide_board(); self.board.view.stop()
                self.app.quit(); return
            if 'geometry' in d: self.owner.geometry=d['geometry']
            if self.board is None:
                print('browser: creating native surface',file=sys.stderr,flush=True)
                self.board=MiniBrowser(self.owner,glass='--glass' in sys.argv)
                print('browser: native surface created',file=sys.stderr,flush=True)
                self.board.view.loadFinished.connect(lambda ok:send(status=self.board.status))
            b=self.board
            if op=='navigate': b.navigate(d['url'])
            elif op=='html': b.html(d['html'])
            elif op=='show': b.show_board()
            elif op=='hide': b.hide_board()
            elif op=='appearance': b.appearance(d['opacity'],d['frame'])
            elif op=='reset': b.reset_position()
            elif op=='follow': b.follow(QPoint(*d['delta']))
            elif op=='diagnose': b.page().runJavaScript(d['script'],lambda result:send(report=result,request=d['request']))
            elif op=='logs': send(report='\n'.join(b.page().console_log),request=d['request'])
            else: raise ValueError('unknown browser command')
            send(status=b.status,active=b.active)
        except Exception as e: send(status=str(e))

def main():
    faulthandler.enable()
    app=QApplication([]); app.setQuitOnLastWindowClosed(False)
    c=Commands(app)
    def reader():
        for line in sys.stdin: c.received.emit(line)
        c.received.emit('{"op":"quit"}')
    threading.Thread(target=reader,daemon=True).start()
    app.exec()

if __name__=='__main__': main()
