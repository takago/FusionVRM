"""Manual testing of the exact local Function Calling allowlist and dispatcher."""
import asyncio
import json
import threading
import time
from PySide6.QtCore import Signal, QTimer
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,
    QPlainTextEdit,QPushButton,QApplication)
from fusionvrm.mcp.realtime_tools import LocalTools
from fusionvrm.mcp.tool_diagnostics import LOG, example, validate

class ToolTest(QDialog):
    completed=Signal(str,object)
    def __init__(self, owner):
        super().__init__(owner);self.owner=owner;self.definitions=[];self.busy=False
        self.setWindowTitle('ツールテスト');self.resize(760,720)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel('ローカル実行：LLM・Realtime通信・MCP HTTP通信は使用しません．'))
        row=QHBoxLayout();layout.addLayout(row);self.combo=QComboBox();row.addWidget(self.combo,1)
        self.reload=QPushButton('一覧更新');row.addWidget(self.reload);self.reload.clicked.connect(self.refresh)
        self.desc=QPlainTextEdit();self.desc.setReadOnly(True);self.desc.setMaximumHeight(85);layout.addWidget(self.desc)
        layout.addWidget(QLabel('ツール定義（OpenAI形式 / JSON Schema）'))
        self.schema=QPlainTextEdit();self.schema.setReadOnly(True);layout.addWidget(self.schema,1)
        layout.addWidget(QLabel('引数（JSON）'));self.args=QPlainTextEdit();layout.addWidget(self.args,1)
        row=QHBoxLayout();layout.addLayout(row)
        self.restore=QPushButton('入力例を復元');row.addWidget(self.restore);self.restore.clicked.connect(self.restore_example)
        self.check=QPushButton('引数を検証');row.addWidget(self.check);self.check.clicked.connect(self.check_args)
        self.run=QPushButton('ツールを実行');row.addWidget(self.run);self.run.clicked.connect(self.execute)
        self.status=QLabel('');layout.addWidget(self.status)
        layout.addWidget(QLabel('実行結果（JSON）'));self.result=QPlainTextEdit();self.result.setReadOnly(True);layout.addWidget(self.result,1)
        copy=QPushButton('結果をコピー');layout.addWidget(copy);copy.clicked.connect(lambda:QApplication.clipboard().setText(self.result.toPlainText()))
        self.combo.currentIndexChanged.connect(self.changed);self.completed.connect(self.on_tool_completed);self.refresh()
    def selected(self):
        i=self.combo.currentIndex();return self.definitions[i] if 0<=i<len(self.definitions) else None
    def controls(self):
        self.reload.setEnabled(not self.busy);self.combo.setEnabled(not self.busy)
        self.args.setReadOnly(self.busy)
        for w in (self.restore,self.check,self.run):w.setEnabled(not self.busy and self.selected() is not None)
    def launch(self,kind,work):
        if self.busy:return
        self.busy=True;self.controls();self.status.setText('処理中…')
        def worker():
            try:self.completed.emit(kind,asyncio.run(work()))
            except Exception as exc:self.completed.emit('error',type(exc).__name__)
        threading.Thread(target=worker,daemon=True).start()
    def refresh(self):
        async def work():
            from fusionvrm.mcp.control_server import create_mcp
            return await LocalTools(create_mcp(self.owner.ctl,realtime=True)).definitions()
        self.launch('list',work)
    def changed(self,*_):
        d=self.selected()
        self.desc.setPlainText(d['description'] if d else '')
        self.schema.setPlainText(json.dumps(d,ensure_ascii=False,indent=2) if d else '')
        self.restore_example();self.controls()
    def restore_example(self):
        d=self.selected();self.args.setPlainText(example(d) if d else '{}')
    def check_args(self):
        try:
            validate(self.selected(),self.args.toPlainText());self.status.setText('引数の検証に成功（実行はしていません）');return True
        except Exception as exc:self.status.setText('引数エラー: '+str(exc).splitlines()[0][:300]);return False
    def execute(self):
        if self.busy or not self.check_args():return
        d=self.selected();raw=self.args.toPlainText();name=d['name']
        async def work():
            from fusionvrm.mcp.control_server import create_mcp
            tools=LocalTools(create_mcp(self.owner.ctl,realtime=True));await tools.definitions()
            start=time.monotonic();LOG.add('local','実行要求',name=name,arguments=raw)
            output=await tools.execute({'name':name,'arguments':raw});ms=round((time.monotonic()-start)*1000)
            LOG.add('local','実行結果',name=name,output=output,elapsed_ms=ms)
            return output,ms
        self.launch('result',work)
    def on_tool_completed(self,kind,data):
        self.busy=False
        if kind=='list':
            self.combo.blockSignals(True);self.combo.clear();self.definitions=data;self.combo.addItems([d['name'] for d in data]);self.combo.blockSignals(False);self.changed();self.status.setText(f'{len(data)} 個のツール')
        elif kind=='result':
            output,ms=data;self.result.setPlainText(json.dumps(json.loads(output),ensure_ascii=False,indent=2));self.status.setText(f'実行結果を受信（{ms} ms）．成功・失敗はJSONを確認してください．')
        else:self.status.setText('処理エラー: '+data)
        self.controls()

class ToolMonitor(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.setWindowTitle('Function Callingモニター');self.resize(850,600);self.seq=-1
        layout=QVBoxLayout(self);layout.addWidget(QLabel('直近200イベント（メモリのみ）．引数・結果を含むため機密情報に注意してください．'))
        self.text=QPlainTextEdit();self.text.setReadOnly(True);layout.addWidget(self.text)
        row=QHBoxLayout();layout.addLayout(row)
        clear=QPushButton('クリア');row.addWidget(clear);clear.clicked.connect(LOG.clear)
        copy=QPushButton('コピー');row.addWidget(copy);copy.clicked.connect(lambda:QApplication.clipboard().setText(self.text.toPlainText()))
        self.timer=QTimer(self);self.timer.timeout.connect(self.refresh);self.timer.start(500)
    def refresh(self):
        if not self.isVisible():return
        seq,rows=LOG.snapshot()
        if seq==self.seq:return
        self.seq=seq;bar=self.text.verticalScrollBar();bottom=bar.value()>=bar.maximum()-2;pos=bar.value()
        self.text.setPlainText('\n\n'.join(f'{stamp} [{source}] {stage}\n'+'\n'.join(f'{k}: {v}' for k,v in fields.items()) for _,stamp,source,stage,fields in rows))
        bar.setValue(bar.maximum() if bottom else pos)
