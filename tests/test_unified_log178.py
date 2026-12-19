from pathlib import Path
import os
import time
import subprocess
import sys

from fusionvrm.core.log_buffer import LogBuffer
from fusionvrm.core.process_monitor import ProcessMonitor, Process, parse_stat, descendants


def test_log_buffer_is_bounded_and_multiline():
    b = LogBuffer(3)
    b.appendPlainText('one\ntwo')
    b.appendPlainText('three\nfour')
    assert b.toPlainText() == 'two\nthree\nfour'
    b.clear()
    assert b.toPlainText() == '' and b.revision == 3


def stat(pid, parent, name, user=0, sys=0, start=100, rss=3):
    fields=['S']+['0']*21
    for i,v in [(1,parent),(11,user),(12,sys),(19,start),(21,rss)]:fields[i]=str(v)
    return f'{pid} ({name}) '+ ' '.join(fields)


def test_proc_parse_and_tree():
    p=parse_stat(stat(1,0,'abc ) def',30,20,99,3),4096)
    assert p==Process(1,0,'abc ) def',50,99,12288)
    tree={1:p,2:Process(2,1,'child',0,0,0),3:Process(3,2,'grandchild',0,0,0),4:Process(4,9,'other',0,0,0)}
    assert [p.pid for p in descendants(tree,1)]==[1,2,3]


def test_cpu_delta_and_pid_reuse(tmp_path):
    now=[1.0]
    monitor=ProcessMonitor(root=1,proc=tmp_path,clock=lambda:now[0])
    def write(pid,parent,name,ticks,start=100):
        d=tmp_path/str(pid);d.mkdir(exist_ok=True)
        (d/'stat').write_text(stat(pid,parent,name,ticks,start=start))
    write(1,0,'python',0);write(2,1,'python',0);write(3,1,'QtWebEngineProc',0);write(4,9,'python',0)
    rows=monitor.sample(2)
    assert [r[1] for r in rows]==['FusionVRM本体','VoxLock','QtWebEngine']
    assert all(r[2] is None for r in rows)
    now[0]+=1
    write(1,0,'python',monitor.hz*2);write(2,1,'python',monitor.hz);write(3,1,'QtWebEngineProc',10,start=101)
    rows=monitor.sample(2)
    assert [r[2] for r in rows]==[200.,100.,None]
    monitor.reset();assert all(r[2] is None for r in monitor.sample(2))


def test_live_proc_child():
    child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(10)'])
    try:
        monitor=ProcessMonitor();rows=monitor.sample(child.pid)
        assert any(r[0]==os.getpid() and r[1]=='FusionVRM本体' for r in rows)
        assert any(r[0]==child.pid and r[1]=='VoxLock' for r in rows)
        time.sleep(.04)
        assert all(r[2] is not None for r in monitor.sample(child.pid) if r[0] in (os.getpid(),child.pid))
    finally:
        child.terminate();child.wait(timeout=5)


def test_main_has_single_log_entry_and_no_old_dialogs():
    ui=Path(__file__).resolve().parents[1]/'src/fusionvrm/ui'
    main=(ui/'main.py').read_text();rt=(ui/'realtime_dialog.py').read_text()
    assert "m.addAction('ログ…',self.open_logs)" in (ui/'main_menu.py').read_text()
    assert 'self.log_dialog=UnifiedLog(self)' in main
    assert not any(s in main for s in ('self.open_chat_log','self.open_tool_monitor','self.open_autonomy_monitor','open_notice_history'))
    assert 'self.system_log=LogBuffer()' in rt and 'notice_view' not in rt


def test_qt_visible_tab_only(monkeypatch):
    import pytest
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    pytest.importorskip('PySide6.QtWidgets')
    from PySide6.QtWidgets import QApplication
    from fusionvrm.ui.log_tabs import LogTabs
    from fusionvrm.realtime.conversation_log import ConversationLog
    app=QApplication.instance() or QApplication([])
    reads=[]
    c=ConversationLog();s=LogBuffer()
    w=LogTabs(c,s,extra=[('live','live',lambda:reads.append(1) or 'sample',None,1000)])
    w.show();app.processEvents();assert not reads
    c.append_user('hi');s.appendPlainText('diag');w.sync();assert 'hi' in w.chat.toPlainText()
    assert w.views[1].toPlainText()==''
    w.tabs.setCurrentIndex(1);assert w.views[1].toPlainText()=='diag'
    w.clear();assert s.toPlainText()=='' and 'hi' in c.toPlainText()
    w.tabs.setCurrentIndex(2);assert reads and w.timer.interval()==1000 and not w.clear_button.isEnabled()
    n=len(reads);w.text();assert len(reads)==n
    w.hide();app.processEvents();assert not w.timer.isActive();w.sync();assert len(reads)==n
    w.close()
