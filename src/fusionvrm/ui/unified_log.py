"""Single modeless log window for normal operation and live monitors."""
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog,QVBoxLayout
from fusionvrm.core.paths import CONFIG_DIR
from fusionvrm.core.process_monitor import ProcessMonitor
from fusionvrm.mcp.tool_diagnostics import LOG
from fusionvrm.ui.log_tabs import LogTabs


class UnifiedLog(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.realtime=owner.realtime_instance()
        self.setWindowTitle('FusionVRM — ログ');self.resize(850,540)
        self.settings=QSettings(str(CONFIG_DIR/'logs.ini'),QSettings.Format.IniFormat)
        self.processes=ProcessMonitor()
        self.tool_seq=-1;self.tool_text=''
        rt=self.realtime
        extra=[
            ('能動通知','notifications',lambda:'\n'.join(rt.notice_history),rt.notice_history.clear,500,'今回の起動中の直近100行．'),
            ('Function Calling','tools',self.tools,LOG.clear,500,'直近200イベント．引数・結果に機密情報が含まれる場合があります．'),
            ('音声','audio',self.audio,None,1000,'現在の音声処理状況（1秒間隔）．累積値はセッション単位．'),
            ('モーション','motion',lambda:'\n'.join(owner.debug_lines),owner.debug_lines.clear,500,'STT・LLM判定・モーション生成／再生（直近100行）．' if owner.auto_cfg['debug']['enabled'] else 'ログ収集は無効です．debug.enabled を有効にして再起動してください．'),
            ('リソース','resources',self.resources,None,1000,'1論理CPU = 100％．RSSは共有メモリを含むため合算不可．GPU負荷は対象外．'),
        ]
        layout=QVBoxLayout(self);self.logs=LogTabs(rt.log,rt.system_log,self,extra=extra);layout.addWidget(self.logs)
        self.logs.tabs.currentChanged.connect(self.selection_changed)
        size=self.settings.value('size')
        if size is not None:
            try:self.resize(size)
            except TypeError:pass
        key=self.settings.value('tab','conversation')
        self.select(key)
        self.logs.follow.setChecked(self.settings.value('follow',True,type=bool))

    def select(self,key):
        for i,source in enumerate(self.logs.sources):
            if source[0]==key:self.logs.tabs.setCurrentIndex(i);return

    def selection_changed(self,*_):
        if self.logs.sources[self.logs.tabs.currentIndex()][0]!='resources':
            self.processes.reset()

    def hideEvent(self,event):
        self.processes.reset()
        self.settings.setValue('size',self.size())
        self.settings.setValue('tab',self.logs.sources[self.logs.tabs.currentIndex()][0])
        self.settings.setValue('follow',self.logs.follow.isChecked());self.settings.sync()
        super().hideEvent(event)

    def tools(self):
        seq,rows=LOG.snapshot()
        if seq!=self.tool_seq:
            self.tool_seq=seq
            self.tool_text='\n\n'.join(f'{stamp} [{source}] {stage}\n'+'\n'.join(f'{k}: {v}' for k,v in fields.items()) for _,stamp,source,stage,fields in rows)
        return self.tool_text

    def audio(self):
        rt=self.realtime
        lines=[f'音声連動：{self.owner.monitor_status}']
        if self.owner.mode=='audio':
            level,prob=self.owner.last_monitor_meter
            lines += [f'口パク指令：{level*100:.0f}%',f'発話確率：{prob*100:.0f}%']
        if not rt.transport or not rt.audio:return '\n'.join(lines+['Realtime Chat：停止中'])
        lines += ['Realtime Chat：'+('接続済み' if rt.ready else '接続中'), 'マイク：'+('無効' if rt.mic_muted else '有効')]
        try:
            a=rt.audio;d=a.diagnostics();q=rt.transport.out.diagnostics()
            hits,miss=a.reference_hits,a.reference_misses
            lines += ['AEC3：'+('ON' if rt.cfg.get('aec') else 'OFF'), f'PC参照一致：{hits}/{hits+miss} ({100*hits/(hits+miss):.1f}%)' if hits+miss else 'PC参照一致：—',
                      f"音声キュー：再生 {d['queued_seconds']:.2f}秒 / 破棄 {d['dropped_seconds']:.2f}秒",f"送信待ち：{q['audio']}件 / 送信破棄 {q['dropped']}件"]
            if rt.isolation:
                v=rt.isolation.diagnostics()
                lines += ['',f"VoxLock：{v.get('backend','ON')} / PID {v['pid']}",f"入力 {v['input']}件 / 出力 {v['output']}件",f"推論：平均 {v['mean_ms']:.1f}ms / 最大 {v['max_ms']:.1f}ms",f"最大待機 {v['queue_ms']:.1f}ms / 最大往復 {v['ipc_ms']:.1f}ms",f"入力破棄 {v['input_drop_seconds']:.2f}秒 / 出力破棄 {v['output_drop_seconds']:.2f}秒"]
                if v.get('gpu_pid'):lines.append(f"CUDA推論PID：{v['gpu_pid']}")
                if v.get('fallback'):lines.append('CPU選択理由：'+v['fallback'])
            else:lines.append('VoxLock：OFF')
        except (OSError,RuntimeError,ValueError,AttributeError,NotImplementedError):lines.append('音声診断を取得できません（停止・切り替え中）')
        return '\n'.join(lines)

    def resources(self):
        rt=self.realtime;vox=rt.isolation.worker.pid if rt.isolation else None
        try:rows=self.processes.sample(vox, getattr(rt.isolation,'gpu_pid',None))
        except OSError:return 'Linux /proc の情報を取得できません．'
        lines=['PID         CPU%       RSS MiB  プロセス']
        for pid,label,cpu,rss in rows:
            usage='—' if cpu is None else f'{cpu:.1f}'
            lines.append(f'{pid:<10} {usage:>7} {rss:>12.1f}  {label}')
        if not rows:lines.append('プロセス情報なし')
        return '\n'.join(lines)
