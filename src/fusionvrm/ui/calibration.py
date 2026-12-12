"""Calibration tabs attached to the existing input diagnostic dialog."""
import json
import math
import threading
import tempfile
import time
import os
from pathlib import Path
import numpy as np
from PySide6.QtCore import Signal, Qt, QTimer
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QPushButton,QLineEdit,QListWidget,QTableWidget,QTableWidgetItem,QMessageBox,QFileDialog,QDoubleSpinBox,QComboBox,QCheckBox,QHeaderView,QProgressBar,QGroupBox,QSpinBox,QSlider,QPlainTextEdit)
from fusionvrm.audio.calibration import PHRASES,PARAMS,levels,fixed_gain,generate_phrases,synthesize,evaluate,recommended,ranked_results,eligible,export_csv,api_settings,validate_api,list_models,realtime_base,wizard_steps,cue_ready,GUIDES,GAIN_PHRASE,play_guide
from fusionvrm.audio.input_test import InputTest,save_wav
from fusionvrm.audio.realtime_audio import RATE,Resampler,apply_gain,pcm
from fusionvrm.audio.voice_isolation import SAMPLE,save_sample
from fusionvrm.network.system_proxy import resolve_proxy
from fusionvrm.realtime.realtime_client import endpoint

class NumberItem(QTableWidgetItem):
    def __lt__(self,other):
        a=self.data(Qt.ItemDataRole.UserRole);b=other.data(Qt.ItemDataRole.UserRole)
        return a<b if isinstance(a,(float,int)) and isinstance(b,(float,int)) else super().__lt__(other)

class Calibration(QWidget):
    finished=Signal(str,object,str);progress=Signal(str);meter=Signal(object);trial_progress=Signal(int,int,str);partial_rows=Signal(object)
    def __init__(self,dialog,tabs,realtime):
        super().__init__();self.dialog=dialog;self.rt=realtime;self.cfg=dict(dialog.cfg);self.initial=dict(self.cfg);self.quiet=None;self.speech=None;self.samples=[];self.rows=[];self.reference=None;self.enrollment=None;self.worker=None;self.stop_event=threading.Event();self.buttons=[];self.phrases=list(PHRASES);self.tabs=tabs
        self.wizard=QWidget();tabs.addTab(self.wizard,'自動調整');tabs.addTab(self,'詳細操作');layout=QVBoxLayout(self);layout.addWidget(QLabel('① 無音・発話を録音 → ゲイン決定　② 話者登録（必要時）　③ 評価用録音　④ Gateway評価'))
        form=QFormLayout();layout.addLayout(form);self.gain=QDoubleSpinBox();self.gain.setRange(.1,8);self.gain.setDecimals(3);self.gain.setValue(self.cfg.get('mic_gain',1.));form.addRow('固定ゲイン',self.gain)
        self.gain.valueChanged.connect(self.gain_changed)
        row=QHBoxLayout();layout.addLayout(row)
        self.button(row,'無音3秒',lambda:self.record('quiet',3));self.button(row,'通常発話5秒',lambda:self.record('speech',5));self.button(row,'ゲイン自動決定',self.calculate_gain);self.button(row,'ゲインのみ保存',self.apply_gain_only)
        self.level=QLabel('ゲイン測定では1倍の原音を使用します．');layout.addWidget(self.level);self.live=QProgressBar();self.live.setRange(0,100);self.live.setFormat('入力ピーク %p%');layout.addWidget(self.live)
        from fusionvrm.ui.input_test import Waveforms
        self.live_wave=Waveforms();self.live_wave.setMinimumHeight(100);self.live_wave.setMaximumHeight(130);layout.addWidget(self.live_wave)
        row=QHBoxLayout();layout.addLayout(row);self.enroll_status=QLabel();row.addWidget(self.enroll_status);self.button(row,'5秒録音',lambda:self.record('enroll',5));self.button(row,'登録音声を保存',self.save_enrollment);self.button(row,'登録削除',self.delete_enrollment)
        self.refresh_enrollment()
        self.prompt=QComboBox();self.prompt.setEditable(True);self.prompt.addItems(self.phrases);form.addRow('評価文（読み上げる文章）',self.prompt)
        row=QHBoxLayout();layout.addLayout(row);self.button(row,'LLMで試験文生成',self.llm);self.button(row,'評価文を録音',lambda:self.record('positive',7));self.button(row,'無発話を録音',lambda:self.record('negative',5))
        self.ref=QCheckBox('TTSをスピーカーから再生して録音（発話直後・重複・エコー試験）');layout.addWidget(self.ref)
        self.tts_text=QLineEdit('今日はゆっくりお話ししましょう．');form.addRow('TTS試験文（接続先はAPI設定）',self.tts_text)
        row=QHBoxLayout();layout.addLayout(row);self.button(row,'TTS試験音声生成',lambda:self.tts());self.ref_status=QLabel('未生成');row.addWidget(self.ref_status)
        self.sample_list=QListWidget();layout.addWidget(self.sample_list,1);row=QHBoxLayout();layout.addLayout(row);self.button(row,'選択録音を表示',self.show_sample);self.button(row,'選択録音を削除',self.remove_sample);self.button(row,'全録音消去',self.clear_samples)
        row=QHBoxLayout();layout.addLayout(row);self.button(row,'Gateway自動評価を開始',lambda:self.run_evaluation());self.stop=QPushButton('中止');self.stop.clicked.connect(self.cancel)
        self.status=QLabel('待機中');self.status.setWordWrap(True)
        self.results=QWidget();tabs.addTab(self.results,'評価結果');rl=QVBoxLayout(self.results);self.summary=QLabel('未評価');self.summary.setWordWrap(True);rl.addWidget(self.summary);self.summary.setStyleSheet('font-weight: bold; font-size: 15px;');self.result_note=QLabel('誤検出 → 冒頭欠落 → 文字誤り率 → VAD設定時間・STT時間の順で比較します．有効なフィルタを勝手に無効化しません．');self.result_note.setWordWrap(True);rl.addWidget(self.result_note)
        self.table=QTableWidget(0,13);self.table.setHorizontalHeaderLabels(['順位・判定','条件','閾値','開始ms','保持ms','終了ms','AEC3','VoxLock','CER %','冒頭削除 %','誤検出 %','STT ms','状態']);self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers);self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows);self.table.setSortingEnabled(True);rl.addWidget(self.table);self.table.itemSelectionChanged.connect(self.select_row);
        for j,width in enumerate((92,75,55,65,65,65,60,65,65,85,75,65)):self.table.setColumnWidth(j,width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.detail=QTableWidget(0,8);self.detail.setHorizontalHeaderLabels(['試験条件','正解文','STT結果','CER %','先頭削除文字数','VAD開始ms','VAD終了ms','STT ms']);self.detail.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers);self.detail.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows);self.detail.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);self.detail.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch);rl.addWidget(self.detail);self.detail.cellDoubleClicked.connect(self.show_detail)
        row=QHBoxLayout();rl.addLayout(row);self.button(row,'推奨設定を適用',self.apply);self.button(row,'開始時設定に復元',self.restore);self.button(row,'CSV保存',self.csv);self.button(row,'JSON保存',self.json);self.button(row,'選択音声をWAV保存',self.wav)
        rl.addWidget(QLabel('詳細行をダブルクリックすると共通波形画面で確認できます．開始・終了はGateway報告の音声位置であり，応答遅延ではありません．'))
        self.build_api();self.build_wizard()
        # Shared feedback remains visible in every tab, even during a network request.
        bottom=QHBoxLayout();dialog.layout().addLayout(bottom);bottom.addWidget(self.status,1);bottom.addWidget(self.stop)
        self.progress_bar=QProgressBar();self.progress_bar.setRange(0,100);self.progress_bar.hide();dialog.layout().addWidget(self.progress_bar)
        self.elapsed=QLabel('');dialog.layout().addWidget(self.elapsed);self.elapsed.hide()
        self.clock=QTimer(self);self.clock.setInterval(250);self.clock.timeout.connect(self.tick_progress)
        self.finished.connect(self.done);self.progress.connect(self.on_progress);self.meter.connect(self.on_meter);self.trial_progress.connect(self.update_trial);self.partial_rows.connect(self.update_results);self.refresh()
    def button(self,layout,text,fn):
        b=QPushButton(text);b.clicked.connect(fn);layout.addWidget(b);self.buttons.append(b);return b
    def refresh(self):
        busy=self.worker is not None or self.wizard_active
        for b in self.buttons:b.setEnabled(not busy)
        for w in (self.gain,self.prompt,self.ref,self.tts_text,self.api_tab):w.setEnabled(not busy or w is self.api_tab and self.tabs.currentWidget() is self.api_tab)
        for w in self.api_controls:w.setEnabled(not busy)
        self.stop.setEnabled(busy);self.wizard_start.setEnabled(not busy)
        self.wizard_apply.setEnabled(not busy and recommended(self.rows,self.cfg) is not None);self.reenroll.setEnabled(not busy)
        self.wizard_retry.setEnabled(not busy and self.retry_step is not None)
        self.wizard_retry.setVisible(self.retry_step is not None)
        self.volume_box.setEnabled(not busy);self.guide_enabled.setEnabled(not busy);self.mode.setEnabled(not busy);self.setup_options.setVisible(not self.wizard_active);self.wizard_start.setVisible(not self.wizard_active);self.wizard_apply.setVisible(not self.wizard_active and recommended(self.rows,self.cfg) is not None)
        for i in range(self.tabs.count()):
            w=self.tabs.widget(i);self.tabs.setTabEnabled(i,not busy or w is self.tabs.currentWidget() or self.evaluating and w in (self.wizard,self.results))

    def build_api(self):
        self.api_tab=QWidget();self.tabs.addTab(self.api_tab,'API設定');layout=QVBoxLayout(self.api_tab)
        saved=self.rt.window.config.get('calibration_api',{});defaults=api_settings(saved,self.dialog.parent().auto_cfg['llm'],self.cfg)
        self.api_fields={};self.api_controls=[]
        for kind,title,desc in [('llm','評価用文章の生成（LLM）','OpenAI互換LLM APIで読み上げ文を生成します．未使用の場合は既定の文章を使います．'),('tts','テスト用音声の生成（TTS）','エコー・同時発話・AI発話直後の評価用音声データを生成するため，OpenAI互換TTS APIにアクセスする必要があります．未使用の場合はこれらの評価を省略します．')]:
            group=QGroupBox(title);layout.addWidget(group);form=QFormLayout(group);label=QLabel(desc);label.setWordWrap(True);form.addRow(label)
            d=defaults[kind];enabled=QCheckBox('このAPIを使用する');enabled.setChecked(d['enabled']);form.addRow(enabled)
            url=QLineEdit(d['base_url']);url.setPlaceholderText('http://server:8000/v1');key=QLineEdit(d['api_key']);key.setEchoMode(QLineEdit.EchoMode.Password);model=QComboBox();model.setEditable(True);model.setEditText(d['model'])
            form.addRow('Base URL（/v1）',url);form.addRow('APIキー',key);form.addRow('モデル名',model);fields=dict(enabled=enabled,base_url=url,api_key=key,model=model)
            if kind=='llm':
                from fusionvrm.core.config_store import REASONING_EFFORTS
                effort=QComboBox();effort.addItems(list(REASONING_EFFORTS));effort.setCurrentText(d['reasoning_effort']);form.addRow('Reasoning Effort',effort);fields['reasoning_effort']=effort
                help_text=QLabel('none：推論を無効にする指定（既定） / auto：APIに指定を送信しない');help_text.setWordWrap(True);form.addRow(help_text)
            if kind=='tts':
                voice=QLineEdit(d['voice']);form.addRow('Voice ID',voice);fields['voice']=voice
            self.api_fields[kind]=fields;self.api_controls.extend(fields.values())
            row=QHBoxLayout();form.addRow(row)
            self.api_controls.append(self.button(row,'Realtime設定からコピー',lambda checked=False,k=kind:self.copy_api(k)))
            self.api_controls.append(self.button(row,'接続確認・モデル一覧取得',lambda checked=False,k=kind:self.fetch_models(k)))
            if kind=='tts':self.api_controls.append(self.button(row,'テスト音声生成・試聴',self.preview_tts))
            else:
                self.api_controls.append(self.button(row,'LLM生成テスト',self.preview_llm));self.llm_result=QPlainTextEdit();self.llm_result.setReadOnly(True);self.llm_result.setPlaceholderText('試験文の生成結果・応答時間を表示します．');self.llm_result.setMaximumHeight(110);form.addRow(self.llm_result)
        label=QLabel('STT・VAD評価は既存のRealtime Chat設定を使用します．LLMとTTSの接続先・APIキーは独立しています．');label.setWordWrap(True);layout.addWidget(label)
        row=QHBoxLayout();layout.addLayout(row);self.button(row,'API設定を保存',lambda:self.save_api());layout.addStretch()

    def api_values(self):
        return {k:{**{'timeout':30.},**{n:(w.isChecked() if isinstance(w,QCheckBox) else w.currentText().strip() if isinstance(w,QComboBox) else w.text().strip()) for n,w in fields.items()}} for k,fields in self.api_fields.items()}

    def copy_api(self,kind):
        fields=self.api_fields[kind];fields['base_url'].setText(realtime_base(self.cfg['url']));fields['api_key'].setText(self.cfg['api_key'])

    def save_api(self,quiet=False):
        try:
            data=self.api_values()
            for k,c in data.items():
                if c['enabled']:validate_api(c,k)
            config=self.rt.window.config;old=config.get('calibration_api');config['calibration_api']=data;old_guide=config.get('calibration_voice_guide');config['calibration_voice_guide']=self.guide_enabled.isChecked();old_mode=config.get('calibration_mode');config['calibration_mode']=self.mode.currentData()
            if not self.rt.window.save_view():
                if old is None:config.pop('calibration_api',None)
                else:config['calibration_api']=old
                if old_mode is None:config.pop('calibration_mode',None)
                else:config['calibration_mode']=old_mode
                if old_guide is None:config.pop('calibration_voice_guide',None)
                else:config['calibration_voice_guide']=old_guide
                raise RuntimeError('API設定の保存に失敗しました．')
            if not quiet:self.status.setText('API設定を保存しました．')
            return True
        except Exception as e:self.warn(e);return False

    def fetch_models(self,kind):
        cfg=self.api_values()[kind];self.launch('models_'+kind,lambda:list_models(cfg))

    def preview_llm(self):
        cfg=self.api_values()['llm']
        try:validate_api(cfg,'llm')
        except Exception as e:self.llm_result.setPlainText('エラー：'+str(e));return
        self.llm_result.setPlainText('LLM応答待ち…')
        self.launch('llm_preview',lambda:generate_phrases(cfg,report=True))

    def preview_tts(self):
        self.tts(preview=True)

    def build_wizard(self):
        self.wizard_active=False;self.evaluating=False;self.steps=[];self.step_index=0;self.retry_step=None;self.capture_seconds=0;self.capture_message='';self.started_at=0;self.trial_counts=None;self.pending_enroll=None;self.temp_enrollment=None;self.countdown=None;self.wizard_api={};self.guide_cache={};self.guide_key=None;self.guide_failed=False;self.want_enroll=False;self.guide_reason=""
        layout=QVBoxLayout(self.wizard)
        self.volume_box=QGroupBox('最初にマイクとスピーカーを確認してください');vl=QVBoxLayout(self.volume_box);layout.addWidget(self.volume_box)
        note=QLabel('普段の会話で使用する音量に合わせます．スピーカー音量はFusionVRM内のみ変更し，推奨設定の適用時に保存します．マイクゲインは後で自動決定します．入力が歪む場合はOSのマイク入力音量を下げてください．');note.setWordWrap(True);vl.addWidget(note)
        row=QHBoxLayout();vl.addLayout(row);row.addWidget(QLabel('スピーカー音量'));self.volume=QSpinBox();self.volume.setRange(0,100);self.volume.setSuffix(' %');self.volume.setValue(round(self.cfg.get('speaker_gain',1.)*100));self.volume.valueChanged.connect(self.volume_changed);row.addWidget(self.volume);slider=QSlider(Qt.Orientation.Horizontal);slider.setRange(0,100);slider.setValue(self.volume.value());slider.valueChanged.connect(self.volume.setValue);self.volume.valueChanged.connect(slider.setValue);row.addWidget(slider,1);self.button(row,'試聴',self.volume_preview);self.button(row,'マイク確認（10秒）',self.check_mic)
        self.guide_enabled=QCheckBox('TTS音声ガイドを使用する（TTS有効時）');self.guide_enabled.setChecked(bool(self.rt.window.config.get('calibration_voice_guide',True)));vl.addWidget(self.guide_enabled)
        self.step_label=QLabel('音声入力の自動調整');layout.addWidget(self.step_label)
        self.instruction=QLabel('開始後は画面の指示に従って，話したり静かにしたりするだけです．');self.instruction.setWordWrap(True);self.instruction.setAlignment(Qt.AlignmentFlag.AlignCenter);font=self.instruction.font();font.setPointSize(17);self.instruction.setFont(font);layout.addWidget(self.instruction,1)
        self.phrase_box=QGroupBox('読み上げる文章（この枠内だけを読んでください）');pl=QVBoxLayout(self.phrase_box);layout.addWidget(self.phrase_box);self.phrase_box.setStyleSheet('QGroupBox { border: 2px solid #6289ad; border-radius: 6px; margin-top: 12px; padding: 8px; } QGroupBox::title { subcontrol-origin: margin; left: 10px; }')
        self.wizard_phrase=QLabel('');self.wizard_phrase.setWordWrap(True);self.wizard_phrase.setAlignment(Qt.AlignmentFlag.AlignCenter);font=self.wizard_phrase.font();font.setPointSize(19);self.wizard_phrase.setFont(font);pl.addWidget(self.wizard_phrase);self.phrase_box.hide()
        self.wizard_phase=QLabel('');self.wizard_phase.setAlignment(Qt.AlignmentFlag.AlignCenter);font=self.wizard_phase.font();font.setPointSize(19);font.setBold(True);self.wizard_phase.setFont(font);self.wizard_phase.setWordWrap(True);layout.addWidget(self.wizard_phase)
        self.countdown_box=QGroupBox('録音開始まで');cl=QVBoxLayout(self.countdown_box);self.countdown_box.setStyleSheet('QGroupBox { border: 2px solid #6289ad; border-radius: 8px; margin-top: 12px; padding: 6px; } QGroupBox::title { subcontrol-origin: margin; left: 10px; }')
        self.countdown_number=QLabel();self.countdown_number.setAlignment(Qt.AlignmentFlag.AlignCenter);font=self.countdown_number.font();font.setPointSize(64);font.setBold(True);self.countdown_number.setFont(font);cl.addWidget(self.countdown_number)
        countdown_hint=QLabel('まだ話さないでください．「録音中」の表示を待ってください．');countdown_hint.setWordWrap(True);countdown_hint.setAlignment(Qt.AlignmentFlag.AlignCenter);cl.addWidget(countdown_hint);layout.addWidget(self.countdown_box);self.countdown_box.hide()
        self.wizard_meter=QProgressBar();self.wizard_meter.setRange(0,100);self.wizard_meter.setFormat('入力ピーク %p%');layout.addWidget(self.wizard_meter)
        from fusionvrm.ui.input_test import Waveforms
        self.wizard_wave=Waveforms();self.wizard_wave.setMinimumHeight(130);layout.addWidget(self.wizard_wave,1)
        self.setup_options=QWidget();ol=QVBoxLayout(self.setup_options);ol.setContentsMargins(0,0,0,0);layout.addWidget(self.setup_options);row=QHBoxLayout();ol.addLayout(row);row.addWidget(QLabel('評価モード'));self.mode=QComboBox();self.mode.addItem('簡易評価（推奨）','quick');self.mode.addItem('詳細評価（従来方式）','full');saved_mode=self.rt.window.config.get('calibration_mode','quick');self.mode.setCurrentIndex(1 if saved_mode=='full' else 0);row.addWidget(self.mode,1);self.mode.setToolTip('簡易：少数の音声で候補を絞り，全録音で再確認．詳細：従来の全録音評価．');self.reenroll=QCheckBox('VoxLockの登録音声を新しく収録する');self.reenroll.setChecked(not SAMPLE.is_file());ol.addWidget(self.reenroll)
        self.wizard_hint=QLabel('LLM・TTSを使用する場合は「API設定」で接続先を設定してください．録音はRealtime APIに送信されます．推奨設定を適用するまでは現在の音声設定を維持します．');self.wizard_hint.setWordWrap(True);layout.addWidget(self.wizard_hint)
        row=QHBoxLayout();layout.addLayout(row);self.wizard_start=QPushButton('自動調整を開始');self.wizard_start.clicked.connect(self.start_wizard);row.addWidget(self.wizard_start);self.wizard_retry=QPushButton('この段階を再試行');self.wizard_retry.clicked.connect(self.retry_wizard);row.addWidget(self.wizard_retry);self.wizard_apply=QPushButton('推奨設定を適用');self.wizard_apply.clicked.connect(self.apply);row.addWidget(self.wizard_apply)
        self.count_timer=QTimer(self);self.count_timer.setInterval(100);self.count_timer.timeout.connect(self.count_tick);self.wizard_meter.hide();self.wizard_wave.hide()

    def capture_view(self,visible):
        self.wizard_meter.setVisible(visible);self.wizard_wave.setVisible(visible)
        if not visible:self.wizard_wave.result=None;self.wizard_wave.update();self.wizard_meter.setValue(0)

    def volume_changed(self,value):
        if self.rows or self.samples:
            self.clear_samples();self.clear_pending_enrollment();self.retry_step=None;self.status.setText('スピーカー音量変更：自動調整を再実行してください．');self.refresh()
        self.cfg['speaker_gain']=value/100

    def volume_preview(self):
        self.dialog.close_player();c=self.api_values()['tts'];gain=self.volume.value()/100;speaker=self.dialog.speaker
        def work():
            if c['enabled']:
                validate_api(c,'tts');self.progress.emit('試聴音声を生成中…');raw=synthesize(c['base_url'],c['api_key'],c['model'],c['voice'],'こんにちは．聞き取りやすい音量に調整してください．')
            else:
                # Gentle tone for the fallback, no network request.
                t=np.arange(RATE*2)/RATE;raw=pcm(6500*np.sin(2*np.pi*440*t)*np.minimum(1,np.minimum(t,2-t)*10))
            self.progress.emit('スピーカー試聴中…');play_guide(raw,speaker,gain,self.stop_event)
        self.launch('volume_preview',work)

    def check_mic(self):
        self.instruction.setText('普段の声量で枠内の文章を読んでください．');self.wizard_phrase.setText('こんにちは．今日もよろしくお願いします．');self.phrase_box.show();self.wizard_phase.setText('マイク準備中・まだ話さないでください．')
        self.capture_view(True);self.capture_seconds=10;self.dialog.close_player();cfg={**self.cfg,'aec':False,'voxlock':False,'local_vad':False,'mic_gain':1.}
        def work():
            out=[];w=InputTest(self.dialog.mic,self.dialog.speaker,cfg,self.meter.emit,out.append,seconds=10);w.stop_event=self.stop_event;w.run();r=out[0]
            if r['error']:raise RuntimeError(r['error'])
            return r
        self.launch('mic_check',work)

    def prepare_guides(self):
        c=self.wizard_api['tts'];key=(c['base_url'],c['api_key'],c['model'],c['voice'])
        if key!=self.guide_key:self.guide_cache.clear();self.guide_key=key
        missing=[v for v in dict.fromkeys(GUIDES.values()) if v not in self.guide_cache]
        if not missing:return self.next_wizard()
        self.instruction.setText('音声ガイドを準備しています．操作は不要です．');self.wizard_phase.clear()
        def work():
            data={}
            for i,text in enumerate(missing):
                if self.stop_event.is_set():break
                self.progress.emit(f'音声ガイド生成中 {i+1}/{len(missing)}')
                try:data[text]=synthesize(c['base_url'],c['api_key'],c['model'],c['voice'],text)
                except Exception as e:return data,str(e)
            return data,''
        self.launch('prepare_guides',work)

    def start_wizard(self):
        if self.worker or self.wizard_active:return
        if self.volume.value()==0 and self.api_values()['tts']['enabled']:return self.warn('TTS試験にはスピーカー音量を0より大きくしてください．')
        if not self.cfg['api_key']:return self.warn('Realtime APIキーを設定してください．')
        try:url=endpoint(self.cfg['url'],self.cfg['model'])
        except Exception as e:return self.warn(e)
        if not self.save_api(quiet=True):return
        if QMessageBox.question(self,'自動調整',('暗号化なしのRealtime接続です．\n' if url.startswith('ws://') else '')+'マイクを録音し，設定済みRealtime APIへ音声を送信します．LLM・TTSを有効にした場合は指定した接続先を使用します．開始しますか？')!=QMessageBox.StandardButton.Yes:return
        self.clear_samples();self.quiet=None;self.speech=None;self.reference=None;self.enrollment=None;self.clear_pending_enrollment();self.retry_step=None;self.phrases=list(PHRASES);self.wizard_api=self.api_values();self.wizard_active=True;self.step_index=0;self.wizard_hint.clear();self.capture_view(False)
        self.want_enroll=self.reenroll.isChecked() or self.cfg['voxlock'] and not SAMPLE.is_file();self.cfg['speaker_gain']=self.volume.value()/100;self.guide_failed=False;self.guide_reason='';self.volume_box.hide();self.wizard_wave.result=None;self.wizard_wave.update();self.wizard_meter.setValue(0)
        self.steps=wizard_steps(self.want_enroll,self.wizard_api['llm']['enabled'],self.wizard_api['tts']['enabled'])
        self.use_guide=self.guide_enabled.isChecked() and self.wizard_api['tts']['enabled'];self.refresh()
        if self.use_guide:self.prepare_guides()
        else:self.next_wizard()

    def next_wizard(self):
        if not self.wizard_active:return
        if self.step_index>=len(self.steps):return
        kind,seconds,msg,phrase=self.steps[self.step_index];self.capture_view(False);self.retry_step=None;self.refresh();self.reenroll.setEnabled(False)
        self.step_label.setText(f'ステップ {self.step_index+1} / {len(self.steps)}');self.instruction.setText(msg);self.wizard_phrase.setText(self.phrases[phrase] if isinstance(phrase,int) else phrase);self.phrase_box.setVisible(bool(self.wizard_phrase.text()));self.wizard_phase.clear()
        if kind=='evaluation':self.instruction.setText('録音が終了しました．操作は不要です．')
        if kind in GUIDES and self.use_guide and not self.guide_failed:
            raw=self.guide_cache.get(GUIDES[kind]);self.wizard_phase.setText('音声ガイド再生中' if kind=='evaluation' else '音声ガイド再生中・まだ話さないでください．');speaker=self.dialog.speaker;gain=self.cfg['speaker_gain']
            if raw:return self.launch('guide',lambda:play_guide(raw,speaker,gain,self.stop_event))
        self.begin_step()

    def begin_step(self):
        kind,seconds,msg,phrase=self.steps[self.step_index]
        if kind=='llm':return self.launch('llm',lambda:generate_phrases(self.wizard_api['llm']))
        if kind=='tts':
            c=self.wizard_api['tts'];return self.launch('tts',lambda:synthesize(c['base_url'],c['api_key'],c['model'],c['voice'],'今日はゆっくりお話ししましょう．これから音声入力の確認を行います．'))
        if kind=='evaluation':
            self.wizard_phase.clear();self.capture_view(False);self.countdown_box.hide();self.instruction.setText('自動評価中です．操作は不要です．');self.wizard_hint.setText('録音は終了しました．');return self.run_evaluation(wizard=True)
        self.wizard_phase.clear();self.countdown=time.monotonic()+3.5;self.countdown_box.show();self.count_timer.start();self.count_tick();self.refresh()

    def count_tick(self):
        if not self.wizard_active or self.countdown is None:self.count_timer.stop();self.countdown_box.hide();return
        remain=self.countdown-time.monotonic()
        if remain>0:
            # The first half-second remains the acoustic settling interval.
            number='…' if remain>3 else str(math.ceil(remain))
            if self.countdown_number.text()!=number:self.countdown_number.setText(number)
            self.wizard_phase.clear();self.status.setText('');return
        self.count_timer.stop();self.countdown=None;self.countdown_box.hide()
        kind,seconds,msg,phrase=self.steps[self.step_index];ref=self.reference if kind in ('echo','overlap','after') else None
        text=self.phrases[phrase] if isinstance(phrase,int) else ''
        if text:seconds=max(seconds,min(30,4+(len(text)+2)//3))
        if ref:seconds=min(30,max(10,int(len(ref)/(RATE*2))+max(10,seconds)))
        self.record('negative' if kind=='echo' else 'positive' if kind in ('overlap','after') else kind,seconds,automatic=True,text=text,ref=ref)

    def finish_wizard(self,msg,retry=False):
        self.wizard_active=False;self.capture_view(False);self.count_timer.stop();self.countdown=None;self.countdown_box.hide();self.reenroll.setEnabled(True);self.retry_step=self.step_index if retry else None;self.instruction.setText(msg);self.wizard_phrase.clear();self.phrase_box.hide();self.wizard_phase.clear();self.volume_box.show();self.refresh()

    def retry_wizard(self):
        if self.retry_step is None or self.worker:return
        self.step_index=self.retry_step
        kind=self.steps[self.step_index][0]
        if kind in ('llm','tts'):
            cfg=self.api_values()[kind]
            try:validate_api(cfg,kind)
            except Exception as e:return self.warn(e)
            self.wizard_api[kind]=cfg
        self.wizard_active=True;self.volume_box.hide();self.next_wizard()

    def clear_pending_enrollment(self):
        self.pending_enroll=None
        if self.temp_enrollment:self.temp_enrollment.cleanup();self.temp_enrollment=None


    def tick_progress(self):
        elapsed=max(0,time.monotonic()-self.started_at)
        def fmt(t):return f'{int(t)//60:02d}:{int(t)%60:02d}'
        extra=''
        if self.trial_counts:
            done,total=self.trial_counts;extra=' / 残り推定 '+(fmt(elapsed*(total-done)/done) if done and total>done else '計測中')
        self.elapsed.setText('処理経過 '+fmt(elapsed)+extra)

    def on_progress(self,msg):
        if not self.stop_event.is_set():self.status.setText(msg)

    def update_trial(self,done,total,msg):
        if self.stop_event.is_set():return
        self.trial_counts=(done,total);self.progress_bar.setRange(0,max(1,total));self.progress_bar.setValue(done);self.progress_bar.setFormat(f'処理済み {done}/{total}（%p%）');self.status.setText(msg);self.tick_progress()

    def refresh_enrollment(self):self.enroll_status.setText('VoxLock：'+('登録済み' if SAMPLE.is_file() else '未登録'))
    def warn(self,msg):QMessageBox.warning(self,'音声入力調整・診断',str(msg))
    def invalidate(self):self.rows=[];self.fill_results()
    def gain_changed(self,v):
        if self.samples or self.enrollment:
            self.samples=[];self.sample_list.clear();self.enrollment=None;self.clear_pending_enrollment();self.invalidate();self.status.setText('ゲイン変更：評価録音を取り直してください．既存の登録音声は維持します．')
        self.cfg['mic_gain']=v
    def launch(self,kind,fn):
        if self.worker:return
        self.stop_event=threading.Event();self.started_at=time.monotonic();self.trial_counts=None;self.progress_bar.setRange(0,0);self.progress_bar.show();self.elapsed.show();self.clock.start();self.status.setText({'llm':'LLM応答待ち…','llm_preview':'LLM応答待ち…','tts':'TTS音声生成中…','tts_preview':'TTS試聴音声生成中…','evaluation':'評価準備中…','guide':'音声ガイド再生中…','complete_guide':'完了ガイド再生中…','prepare_guides':'音声ガイド生成中…','mic_check':'マイク準備中…','volume_preview':'試聴準備中…'}.get(kind,'処理準備中…'));self.tick_progress()
        def work():
            try:r=fn();err=''
            except Exception as e:r=None;err=str(e) or type(e).__name__
            self.finished.emit(kind,r,err)
        self.worker=threading.Thread(target=work,daemon=True,name='audio-calibration');self.refresh();self.worker.start()
    def cancel(self):
        self.stop_event.set()
        if not self.worker:self.finish_wizard('中止しました．');self.status.setText('中止');return
        self.status.setText('中止処理中…（通信中は応答またはタイムアウトまで待機）')
    def record(self,kind,seconds,automatic=False,text='',ref=None):
        if not automatic:text=self.prompt.currentText().strip() if kind=='positive' else ''
        if kind=='positive' and not text:return self.warn('正解文を入力してください')
        if kind in ('positive','negative') and len(self.samples)>=8:return self.warn('最大8録音です．不要な録音を削除してください')
        if not automatic:ref=self.reference if kind in ('positive','negative') and self.ref.isChecked() else None
        if not automatic and kind in ('positive','negative') and self.ref.isChecked() and not ref:return self.warn('TTS音声を先に生成してください')
        if ref:seconds=min(30,max(seconds,round(len(ref)/(RATE*2))+5))
        message={'quiet':'静かにしてください．','speech':'普段の声量で話し続けてください．','enroll':'静かな場所で5秒間話し続けてください．','positive':'OKの後，録音開始を確認して読み上げてください：\n'+text,'negative':'話さずに録音してください．'}[kind]
        if ref and kind=='positive':message+='\nTTS再生中または再生終了直後に発声してください．'
        if not automatic and QMessageBox.information(self,'録音',message,QMessageBox.StandardButton.Ok|QMessageBox.StandardButton.Cancel)!=QMessageBox.StandardButton.Ok:return
        # Gain measurement and enrollment must not include echo or another speaker.
        cfg={**self.cfg,'mic_gain':1. if kind in ('quiet','speech') else self.gain.value(),'aec':kind in ('positive','negative'),'voxlock':False,'local_vad':False}
        self.capture_seconds=seconds;self.capture_message=message;self.status.setText('録音準備中…');self.dialog.close_player()
        if automatic:self.capture_view(True);self.wizard_phase.setText('マイク準備中です．まだ話さないでください．')
        def work():
            out=[];w=InputTest(self.dialog.mic,self.dialog.speaker,cfg,self.meter.emit,out.append,reference=ref,seconds=seconds);w.stop_event=self.stop_event;w.run();r=out[0]
            if r['error']:raise RuntimeError(r['error'])
            if self.stop_event.is_set():raise InterruptedError('中止')
            if not r['audio']['mic']:raise ValueError('録音なし')
            return (r,text,bool(ref))
        self.launch(kind,work)
    def on_meter(self,d):
        self.live.setValue(round(d['levels']['mic']*100));self.live_wave.result={'audio':{'mic':d.get('preview',b'')},'ranges':[]};self.live_wave.update()
        if self.stop_event.is_set():return
        self.status.setText(f"録音中 {d['seconds']:.1f}秒 / 入力ピーク {d['levels']['mic']*100:.0f}%")
        self.progress_bar.setRange(0,1000);self.progress_bar.setValue(min(1000,round(1000*d['seconds']/max(1,self.capture_seconds))));self.progress_bar.setFormat('録音 %p%')
        if self.wizard_active:
            self.wizard_meter.setValue(self.live.value());self.wizard_wave.result=self.live_wave.result;self.wizard_wave.update()
            kind,_,msg,_=self.steps[self.step_index];ready=cue_ready(kind,d)
            self.wizard_phase.setText(('録音中・今，枠内の文章を読んでください！' if self.wizard_phrase.text() else '録音中・静かにしてください．') if ready else 'まだ話さないでください．合図を待ってください．')
            self.step_label.setText(f'ステップ {self.step_index+1}/{len(self.steps)}　残り {max(0,int(self.capture_seconds-d["seconds"]+.999))} 秒')
            self.status.clear();self.progress_bar.hide();self.elapsed.hide()
        elif self.capture_seconds==10:
            if self.phrase_box.isVisible():self.wizard_phase.setText(f'録音中・残り {max(0,int(10-d["seconds"]+.999))} 秒')
            self.wizard_meter.setValue(self.live.value());self.wizard_wave.result=self.live_wave.result;self.wizard_wave.update()
    def calculate_gain(self):
        try:
            if not self.quiet or not self.speech:raise ValueError('無音と通常発話を録音してください')
            gain,info=fixed_gain(self.quiet,self.speech);self.gain.setValue(gain);self.level.setText(f"推奨 {gain:.3f}倍 / 雑音 {info['noise_db']:.1f} dBFS / SNR推定 {info['snr_db']:.1f} dB")
        except Exception as e:self.warn(e)
    def apply_gain_only(self):
        try:self.apply_settings({**self.rt.config(),'mic_gain':self.gain.value()});self.status.setText('固定ゲインを保存しました')
        except Exception as e:self.warn(e)
    def save_enrollment(self):
        if not self.enrollment:return self.warn('先に話者登録用音声を録音してください')
        if QMessageBox.question(self,'話者登録','現在のVoxLock登録音声を置き換えますか？')!=QMessageBox.StandardButton.Yes:return
        try:
            x=np.frombuffer(self.enrollment,dtype='<i2').astype(np.float32)/32768;save_sample(Resampler(RATE,16000).process(x));self.clear_pending_enrollment();self.invalidate();self.refresh_enrollment();self.rt.refresh_enrollment();self.status.setText('登録しました．評価用には別の録音を使用します．')
        except Exception as e:self.warn(e)
    def delete_enrollment(self):
        if QMessageBox.question(self,'話者登録','登録音声を削除しますか？')!=QMessageBox.StandardButton.Yes:return
        try:SAMPLE.unlink(missing_ok=True);self.enrollment=None;self.clear_pending_enrollment();self.invalidate();self.refresh_enrollment();self.rt.refresh_enrollment()
        except OSError as e:self.warn(e)
    def llm(self):
        cfg=self.api_values()['llm']
        try:validate_api(cfg,'llm')
        except Exception as e:return self.warn(e)
        self.launch('llm',lambda:generate_phrases(cfg))
    def tts(self,preview=False):
        cfg=self.api_values()['tts'];text=self.tts_text.text().strip()
        try:validate_api(cfg,'tts')
        except Exception as e:return self.warn(e)
        if not text:return self.warn('TTS試験文を入力してください．')
        self.launch('tts_preview' if preview else 'tts',lambda:synthesize(cfg['base_url'],cfg['api_key'],cfg['model'],cfg['voice'],text))
    def show_sample(self):
        i=self.sample_list.currentRow()
        if 0<=i<len(self.samples):self.display(self.samples[i]['capture'])
    def remove_sample(self):
        i=self.sample_list.currentRow()
        if 0<=i<len(self.samples):self.samples.pop(i);self.sample_list.takeItem(i);self.invalidate()
    def clear_samples(self):self.samples=[];self.sample_list.clear();self.invalidate()
    def run_evaluation(self,wizard=False):
        def fail(msg):
            if wizard:self.finish_wizard('エラー：'+str(msg),retry=True);self.status.setText(str(msg))
            else:self.warn(msg)
        if not any(s['text'] for s in self.samples):return fail('正解文付きの評価録音が必要です')
        cfg={**self.cfg,'mic_gain':self.gain.value()};samples=list(self.samples)
        if self.pending_enroll:cfg['enrollment_path']=str(self.pending_enroll)
        if not cfg['api_key']:return fail('Realtime APIキーを設定してください')
        if len(set(s['text'] for s in samples if s['text']))<2:return fail('異なる正解文を2回以上録音してください')
        try:url=endpoint(cfg['url'],cfg['model']);proxy,_=resolve_proxy(url)
        except Exception as e:return fail(e)
        if not wizard and QMessageBox.question(self,'Gateway試験',('暗号化なしの接続です．\n' if url.startswith('ws://') else '')+'録音を設定済みRealtime APIへ送信します．独立したセッションで評価し，会話・ツールは実行しません．開始しますか？')!=QMessageBox.StandardButton.Yes:return
        self.invalidate();mode=self.mode.currentData() if wizard else 'full';self.evaluating=True;self.launch('evaluation',lambda:evaluate(cfg,samples,self.stop_event,self.progress.emit,proxy,progress=self.trial_progress.emit,mode=mode,on_row=self.partial_rows.emit))
    def done(self,kind,r,err):
        self.worker=None;cancelled=self.stop_event.is_set();
        if kind=='evaluation':self.evaluating=False
        self.clock.stop();self.progress_bar.hide();self.elapsed.hide();self.refresh()
        if err and not cancelled and kind in ('guide','complete_guide','prepare_guides'):
            self.guide_failed=True;self.guide_reason=err;self.wizard_hint.setText('音声ガイドを使用できません．画面の指示で続行します：'+err)
            if kind=='complete_guide':return self.show_completed()
            if kind=='prepare_guides':return self.next_wizard()
            return self.begin_step()
        if err and not cancelled and self.wizard_active and kind=='tts':
            self.reference=None;self.wizard_api['tts']['enabled']=False;self.guide_failed=True;self.guide_reason=err
            self.wizard_hint.setText('試験音声生成に失敗したため，エコー・同時発話・発話直後は未評価です：'+err)
            self.steps=[step for step in self.steps if step[0] not in ('echo','overlap','after')];self.step_index+=1;return self.next_wizard()
        if err and not cancelled and self.wizard_active and kind=='llm':
            self.wizard_hint.setText('LLM接続に失敗したため，既定の評価文を使用します：'+err);self.step_index+=1;return self.next_wizard()
        if err or cancelled:
            if kind=='llm_preview':self.llm_result.setPlainText('中止' if cancelled else 'エラー：'+err)
            if kind=='mic_check':self.phrase_box.hide();self.wizard_phrase.clear();self.instruction.setText('マイクとスピーカーの確認');self.wizard_phase.clear()
            self.status.setText('中止' if cancelled else 'エラー：'+err)
            if kind=='evaluation' and r:self.rows=r;self.fill_results(select_best=True);self.summary.setText('中止・完了済み条件のみ：'+self.summary.text() if cancelled else self.summary.text())
            if self.wizard_active:self.finish_wizard('中止しました．' if cancelled else 'エラー：'+err,retry=not cancelled)
            if kind=='evaluation' and r:self.tabs.setCurrentWidget(self.results)
            return
        try:
            if kind=='prepare_guides':
                data,error=r;self.guide_cache.update(data)
                if error:self.guide_failed=True;self.guide_reason=error;self.wizard_hint.setText('音声ガイドの生成に失敗しました．画面の指示で続行します：'+error)
                return self.next_wizard()
            if kind=='guide':return self.begin_step()
            if kind=='complete_guide':return self.show_completed()
            if kind=='volume_preview':self.status.setText('試聴終了');return
            if kind=='mic_check':
                raw=r['audio']['mic'];info=levels(raw);self.phrase_box.hide();self.wizard_phrase.clear();self.instruction.setText('マイクとスピーカーの確認');self.wizard_phase.setText(f'マイク確認完了：ピーク {info["peak_db"]:.1f} dBFS / RMS {info["rms_db"]:.1f} dBFS');self.status.setText('クリッピングあり：OS側の入力音量を下げてください．' if info['clip']>.001 else 'マイク確認完了');return
            if kind in ('quiet','speech','enroll','positive','negative'):
                capture,text,ref=r;raw=capture['audio']['mic']
                if kind=='quiet':self.quiet=raw
                elif kind=='speech':self.speech=raw
                elif kind=='enroll':self.enrollment=raw
                else:self.samples.append(dict(text=text,capture=capture,reference=ref,scenario=self.steps[self.step_index][0] if self.wizard_active else ('TTS併用' if ref else '手動')));self.sample_list.addItem(('TTS併用：' if ref else '')+(text or '無発話'));self.invalidate()
                self.status.setText(f"録音完了 / RMS {levels(raw)['rms_db']:.1f} dBFS");self.dialog.result=capture;self.dialog.wave.result=capture;self.dialog.wave.update();self.dialog.refresh()
            elif kind=='llm_preview':
                usage=r['usage'];tokens=usage.get('total_tokens');self.llm_result.setPlainText(f"生成成功 / {r['elapsed_ms']/1000:.2f}秒 / reasoning: {r['effort']}"+(f' / {tokens} tokens' if tokens is not None else '')+'\n'+'\n'.join(r['phrases']));self.status.setText('LLM生成テスト完了')
            elif kind=='llm':self.phrases=list(r);self.prompt.clear();self.prompt.addItems(r);self.status.setText('試験文を生成しました')
            elif kind=='tts':self.reference=r;self.ref_status.setText(f'生成済み {len(r)/(RATE*2):.1f}秒');self.status.setText('TTS音声を生成しました')
            elif kind=='tts_preview':
                self.reference=r;self.ref_status.setText(f'生成済み {len(r)/(RATE*2):.1f}秒');self.dialog.result={'audio':{'gateway':r},'ranges':[]};self.display(self.dialog.result);self.dialog.play('gateway');self.status.setText('試聴中')
            elif kind.startswith('models_'):
                w=self.api_fields[kind.removeprefix('models_')]['model'];old=w.currentText();w.clear();w.addItems(r);w.setEditText(old or (r[0] if r else ''));self.status.setText(f'接続成功：{len(r)}モデル（一覧にないモデルは直接入力できます）')
            elif kind=='evaluation':self.rows=r;self.fill_results(select_best=True);self.status.setText('評価完了' if recommended(r,self.cfg) else '評価失敗・条件不足：結果表を確認してください．')
            if self.wizard_active:
                if kind=='speech':
                    gain,info=fixed_gain(self.quiet,self.speech);self.gain.setValue(gain);self.level.setText(f'固定ゲイン {gain:.3f}倍');self.wizard_hint.setText(('音声ガイドなし：'+self.guide_reason+' / ' if self.guide_failed else '')+f'固定ゲイン {gain:.3f}倍 / SNR推定 {info["snr_db"]:.1f} dB'+(' / TTSなし：エコー・同時発話・発話直後は未評価' if not self.wizard_api['tts']['enabled'] else ''))
                    if self.want_enroll:
                        try:self.stage_enrollment(apply_gain(self.speech,gain))
                        except ValueError:
                            self.steps.insert(self.step_index+1,('enroll',15,'話者登録のため，枠内の文章を読んでください．',GAIN_PHRASE))
                elif kind=='enroll':self.stage_enrollment(raw)
                elif kind=='positive' and levels(raw)['rms']<.003:
                    self.samples.pop();self.sample_list.takeItem(self.sample_list.count()-1);raise ValueError('発話音量が不足しています．再録音してください．')
                elif kind=='evaluation':
                    if self.use_guide and not self.guide_failed and self.guide_cache.get(GUIDES['complete']):
                        raw=self.guide_cache[GUIDES['complete']];speaker=self.dialog.speaker;gain=self.cfg['speaker_gain'];self.instruction.setText('評価が終了しました．');self.wizard_phase.setText('完了ガイド再生中');return self.launch('complete_guide',lambda:play_guide(raw,speaker,gain,self.stop_event))
                    return self.show_completed()
                self.step_index+=1;self.next_wizard()
            elif kind=='evaluation':self.tabs.setCurrentWidget(self.results)
        except Exception as e:
            if self.wizard_active:self.finish_wizard('エラー：'+str(e),retry=True);self.status.setText('エラー：'+str(e))
            else:self.warn(e)
        finally:self.refresh()
    def stage_enrollment(self,raw):
        # Require at least three seconds of audible speech, not just a long silent recording.
        x=np.frombuffer(raw,dtype='<i2').astype(np.float32)/32768;frames=x[:len(x)//480*480].reshape(-1,480)
        if np.count_nonzero(np.sqrt(np.mean(frames**2,axis=1))>.01)<150:raise ValueError('話者登録には3秒以上の発声が必要です．')
        tmp=tempfile.TemporaryDirectory(prefix='fusionvrm-enrollment-');path=Path(tmp.name)/'enrollment.wav'
        try:save_sample(Resampler(RATE,16000).process(x),path)
        except Exception:tmp.cleanup();raise
        self.clear_pending_enrollment();self.temp_enrollment=tmp;self.pending_enroll=path;self.enrollment=raw

    def show_completed(self):
        self.finish_wizard('評価完了．結果表を確認して，推奨設定を適用してください．' if recommended(self.rows,self.cfg) else '評価できませんでした．結果表のエラーを確認してください．');self.tabs.setCurrentWidget(self.results)

    def display(self,r):
        self.dialog.close_player();self.dialog.result=r;self.dialog.wave.result=r;self.dialog.wave.update();self.dialog.refresh();self.tabs.setCurrentIndex(0)
    def update_results(self,rows):
        if not self.evaluating:return
        self.rows=rows;self.fill_results()

    def fill_results(self,select_best=False):
        selected=self.current_row();selected_id=selected['id'] if selected else None
        self.table.setSortingEnabled(False);self.table.blockSignals(True);self.table.setRowCount(0);self.detail.setRowCount(0);rec=recommended(self.rows,self.cfg);rank=0;target=None
        for order,r in enumerate(ranked_results(self.rows,self.cfg)):
            i=self.table.rowCount();self.table.insertRow(i);c=r['config'];full=r.get('stage','full')=='full';qualified=full and eligible(r,self.cfg)
            if qualified:rank+=1
            mark=('暫定1位' if self.evaluating else '★ 推奨') if r is rec else str(rank)+'位' if qualified else '—'
            state=r['error'] or ('全録音評価' if full else '簡易試験のみ')
            if full and not qualified and not r['error']:state+='・推奨対象外'
            vals=[mark,r['id'],*([c[k] for k in PARAMS[:4]]),'ON' if c['aec'] else 'OFF','ON' if c['voxlock'] else 'OFF',*[round(100*r[k],2) if r.get(k) is not None else '未評価' for k in ('cer','missing','false')],round(r['stt_ms']) if r.get('stt_ms') is not None else '未評価',state]
            for j,v in enumerate(vals):
                item=NumberItem('0（現在）' if j==1 and r['id']==0 else str(v));item.setData(Qt.ItemDataRole.UserRole,order if j==0 else v)
                if r is rec:
                    item.setBackground(QBrush(QColor('#d6efdc')));item.setForeground(QBrush(QColor('#153a23')));font=item.font();font.setBold(True);item.setFont(font)
                self.table.setItem(i,j,item)
            if r['id']==selected_id and not select_best or r is rec and (select_best or selected_id is None):target=r['id']
        self.table.setSortingEnabled(True);self.table.sortItems(0,Qt.SortOrder.AscendingOrder);self.table.blockSignals(False)
        if target is not None:
            for i in range(self.table.rowCount()):
                if self.table.item(i,1).data(Qt.ItemDataRole.UserRole)==target:self.table.selectRow(i);break
        self.select_row()
        base=next((r for r in self.rows if r['id']==0 and not r['error']),None)
        prefix='暫定最良' if self.evaluating else '推奨'
        self.summary.setText(f"{prefix}：条件 {rec['id']} / 固定ゲイン {self.gain.value():.3f}倍 / CER {base['cer']*100:.1f}% → {rec['cer']*100:.1f}% / 冒頭削除 {base['missing']*100:.1f}% → {rec['missing']*100:.1f}%" if rec and base else '評価中・未評価' if self.evaluating else '推奨なし（未評価・条件不足）')
        if self.rows and not any(s.get('reference') for s in self.samples):self.summary.setText(self.summary.text()+' / TTS併用試験なし')
        if self.rows:
            pre=sum(r.get('preprocess_ms',0) for r in self.rows)/1000;gateway=sum(r.get('gateway_ms',0) for r in self.rows)/1000
            parts=[sum(r.get(k,0) for r in self.rows)/1000 for k in ('connect_ms','send_ms','wait_ms')]
            self.result_note.setText(f'優先順：誤検出 → 冒頭欠落 → CER → VAD設定時間・STT時間．簡易試験のみ・推奨対象外は順位なし．\n前処理 {pre:.1f}秒 / Gateway {gateway:.1f}秒（接続・設定 {parts[0]:.1f}秒 / 音声送信 {parts[1]:.1f}秒 / 送信後待機・切断 {parts[2]:.1f}秒）')
    def current_row(self):
        item=self.table.item(self.table.currentRow(),1)
        return next((r for r in self.rows if item and r['id']==item.data(Qt.ItemDataRole.UserRole)),None)
    def select_row(self):
        r=self.current_row();self.detail.setRowCount(0)
        for d in (r or {}).get('details',[]):
            i=self.detail.rowCount();self.detail.insertRow(i)
            for j,v in enumerate([{'positive':'通常発話','negative':'無発話','echo':'AI音声のみ','overlap':'同時発話','after':'AI発話直後'}.get(d.get('scenario'),d.get('scenario','手動')),d['expected'],d['actual'],round(d['cer']*100,2),d['leading'],d['starts'],d['ends'],d.get('stt_ms')]):self.detail.setItem(i,j,QTableWidgetItem(str(v)))
    def show_detail(self,i,j):
        if self.worker or self.wizard_active:return
        r=self.current_row()
        if not r or i>=len(r['details']):return
        d=r['details'][i];capture=dict(d['capture']);audio=dict(capture['audio']);audio['gateway']=audio['vox']+bytes(RATE*2*2);capture['audio']=audio;capture['ranges']=[(round(a*RATE/1000),round(b*RATE/1000)) for a,b in zip(d['starts'],d['ends']) if isinstance(a,(int,float)) and isinstance(b,(int,float)) and b>=a];self.display(capture)
    def apply_settings(self,cfg):
        if self.dialog.parent().active_realtime():raise RuntimeError('Realtime Chatを停止してください')
        previous=self.rt.config()
        for k in (*PARAMS,'mic_gain','speaker_gain'):
            w=self.rt.fields[k];v=cfg[k]
            if isinstance(w,QCheckBox):w.setChecked(v)
            else:w.setValue(v)
        old=self.rt.window.config.get('realtime',{}).copy()
        from fusionvrm.character.character_profiles import common_config
        self.rt.window.config['realtime']={**old,**common_config(self.rt.config())}
        if not self.rt.window.save_view():
            self.rt.window.config['realtime']=old
            for k in (*PARAMS,'mic_gain','speaker_gain'):
                w=self.rt.fields[k];v=previous[k]
                if isinstance(w,QCheckBox):w.setChecked(v)
                else:w.setValue(v)
            raise RuntimeError('設定の保存に失敗しました')
        self.dialog.original=None;self.dialog.cfg.update(cfg);self.dialog.aec.setChecked(cfg['aec']);self.dialog.vox.setChecked(cfg['voxlock'])
        for k,w in self.dialog.fields.items():w.setValue(cfg[k])
        self.dialog.refresh()
    def apply(self):
        r=recommended(self.rows,self.cfg)
        if not r:return self.warn('適用可能な推奨設定がありません')
        try:
            previous=SAMPLE.read_bytes() if SAMPLE.is_file() else None
            if self.pending_enroll:
                SAMPLE.parent.mkdir(mode=0o700,parents=True,exist_ok=True);fd,tmp=tempfile.mkstemp(dir=SAMPLE.parent,suffix='.wav')
                with os.fdopen(fd,'wb') as f:f.write(self.pending_enroll.read_bytes())
                os.replace(tmp,SAMPLE)
            try:self.apply_settings({**r['config'],'mic_gain':self.gain.value(),'speaker_gain':self.cfg.get('speaker_gain',1.)})
            except Exception:
                if self.pending_enroll:
                    if previous is None:SAMPLE.unlink(missing_ok=True)
                    else:SAMPLE.write_bytes(previous)
                raise
            self.clear_pending_enrollment();self.refresh_enrollment();self.rt.refresh_enrollment();self.status.setText('推奨設定を適用しました');self.instruction.setText('推奨設定を適用しました．')
        except Exception as e:self.warn(e)
    def restore(self):
        try:self.apply_settings(self.initial);self.gain.setValue(self.initial.get('mic_gain',1.));self.volume.setValue(round(self.initial.get('speaker_gain',1.)*100));self.cfg['speaker_gain']=self.initial.get('speaker_gain',1.);self.status.setText('開始時の設定に復元しました（登録音声は変更しません）')
        except Exception as e:self.warn(e)
    def csv(self):
        path,_=QFileDialog.getSaveFileName(self,'CSV保存','calibration.csv','CSV (*.csv)')
        if path:
            try:export_csv(path,self.rows)
            except Exception as e:self.warn(e)
    def json(self):
        path,_=QFileDialog.getSaveFileName(self,'JSON保存','calibration.json','JSON (*.json)')
        if path:
            try:
                rows=[{**r,'details':[{k:v for k,v in d.items() if k!='capture'} for d in r['details']]} for r in self.rows];Path(path).write_text(json.dumps(dict(gain=self.gain.value(),rows=rows),ensure_ascii=False,indent=2),encoding='utf-8')
            except Exception as e:self.warn(e)
    def wav(self):
        r=self.current_row();i=self.detail.currentRow()
        if not r or not 0<=i<len(r['details']):return self.warn('評価の詳細行を選択してください')
        path=QFileDialog.getExistingDirectory(self,'WAV保存先')
        if path:
            try:
                for k,v in r['details'][i]['capture']['audio'].items():save_wav(Path(path)/f"condition{r['id']}_sample{i}_{k}.wav",v)
                save_wav(Path(path)/f"condition{r['id']}_sample{i}_gateway.wav",r['details'][i]['capture']['audio']['vox']+bytes(RATE*2*2))
            except Exception as e:self.warn(e)
