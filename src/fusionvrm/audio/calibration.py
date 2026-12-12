"""Opt-in input calibration. Recorded audio stays in memory unless explicitly saved.
Realtime trials never request a response or register tools. Offline replay is not a
measurement of real-time filter backlog or interruption scheduling.
"""
import base64
import csv
import io
import json
import math
import re
import time
import unicodedata
import wave
from urllib.request import Request
from pathlib import Path
import numpy as np
from fusionvrm.audio.realtime_audio import RATE, Resampler, pcm

PARAMS=('threshold','speech_start_ms','prefix_padding_ms','silence_duration_ms','aec','voxlock')
PHRASES=['こんにちは，今日の天気を教えてください．','そうですね．もう少し詳しく教えてください．','右を向いてから，ゆっくり戻ってください．']


def levels(raw):
    x=np.frombuffer(raw,dtype='<i2').astype(np.float64)/32768
    if not len(x):raise ValueError('録音がありません')
    rms=float(np.sqrt(np.mean(x*x)));peak=float(np.max(np.abs(x)))
    db=lambda v:20*math.log10(max(1e-8,v))
    return dict(rms_db=db(rms),peak_db=db(peak),clip=float(np.mean(np.abs(x)>=32767/32768)),rms=rms,peak=peak)


def fixed_gain(quiet, speech):
    q,s=levels(quiet),levels(speech)
    x=np.frombuffer(speech,dtype='<i2').astype(np.float64)/32768
    frames=x[:len(x)//480*480].reshape(-1,480)
    if not len(frames):raise ValueError('発話録音が短すぎます')
    active=np.sqrt(np.mean(frames**2,axis=1));active=active[active>max(.005,q['rms']*3)]
    if not len(active) or s['clip']>.001:raise ValueError('音量不足または入力クリッピング：マイク側を確認してください')
    gain=max(.1,min(8.,10**(-18/20)/float(np.median(active)),10**(-3/20)/max(s['peak'],1e-8)))
    return round(gain,3),dict(noise_db=q['rms_db'],speech_db=s['rms_db'],peak_db=s['peak_db'],snr_db=20*math.log10(max(1e-8,float(np.median(active)))/max(1e-8,q['rms'])))


def normalize(text):
    return ''.join(c for c in unicodedata.normalize('NFKC',text).casefold() if not c.isspace() and not unicodedata.category(c).startswith('P'))


def errors(expected, actual):
    """Levenshtein and leading deletion count along a deterministic optimal alignment."""
    a,b=normalize(expected),normalize(actual);n,m=len(a),len(b)
    if not n:return (0.,0,bool(m))
    d=[[0]*(m+1) for _ in range(n+1)]
    for i in range(n+1):d[i][0]=i
    for j in range(m+1):d[0][j]=j
    for i in range(1,n+1):
        for j in range(1,m+1):d[i][j]=min(d[i-1][j]+1,d[i][j-1]+1,d[i-1][j-1]+(a[i-1]!=b[j-1]))
    i,j=n,m;ops=[]
    while i or j:
        if i and j and d[i][j]==d[i-1][j-1]+(a[i-1]!=b[j-1]):ops.append('M' if a[i-1]==b[j-1] else 'S');i-=1;j-=1
        elif i and d[i][j]==d[i-1][j]+1:ops.append('D');i-=1
        else:ops.append('I');j-=1
    leading=0
    for op in reversed(ops):
        if op=='I':continue
        if op!='D':break
        leading+=1
    return d[n][m]/n,leading,False


def candidates(cfg, allow_filters=True):
    base={k:cfg[k] for k in PARAMS};out=[base]
    for k,values in [('threshold',[.35,.45,.6]),('speech_start_ms',[64,96]),('prefix_padding_ms',[600,1000]),('silence_duration_ms',[250,600])]:
        for v in values:
            c={**base,k:v}
            if c not in out:out.append(c)
    if allow_filters:
        for k in ('aec','voxlock'):
            c={**base,k:not base[k]}
            if c not in out:out.append(c)
    return out


GAIN_PHRASE='こんにちは．今日もよろしくお願いします．これから音声入力の調整を行います．いつもと同じ声の大きさでお話ししています．'
GUIDES={
 'quiet':'周囲の雑音を測定します．合図のあとも静かにしてください．',
 'speech':'画面に録音中と表示されたら，枠内の文章を普段の声量で読んでください．',
 'enroll':'話者登録を行います．録音中の表示が出たら，枠内の文章を読んでください．',
 'positive':'録音中の表示が出たら，画面の枠内の文章を読んでください．',
 'negative':'無発話の確認を行います．静かにしてください．',
 'echo':'試験音声を再生します．静かにしてください．',
 'overlap':'試験音声が流れている間に，画面の合図に合わせて枠内の文章を読んでください．',
 'after':'試験音声が終わったら，画面の合図に合わせて枠内の文章を読んでください．',
 'evaluation':'音声の収集が終わりました．自動評価を行います．操作は不要です．',
 'complete':'自動評価が終了しました．画面の評価結果を確認してください．',
}

def play_guide(raw, speaker, gain, stop, audio_factory=None):
    """Return only after the output queue and PortAudio device buffer drain.
    Cancellation aborts rather than draining. Never use TTS generation completion as playback completion.
    """
    if stop.is_set():raise InterruptedError('中止')
    if not raw:raise ValueError('再生音声がありません')
    if audio_factory is None:
        from fusionvrm.audio.realtime_audio import AudioIO
        audio_factory=AudioIO
    audio=audio_factory(speaker=speaker,capture=False,speaker_gain=gain)
    try:
        audio.write(raw);audio.start()
        deadline=time.monotonic()+len(raw)/(RATE*2)+30
        while audio.state()[0]:
            audio.check()
            if stop.wait(.02):raise InterruptedError('中止')
            if time.monotonic()>deadline:raise TimeoutError('音声再生タイムアウト')
        if stop.is_set():raise InterruptedError('中止')
        audio.check()
        # PortAudio stop waits for pending output buffers to play.
        audio.sink.stop()
        if stop.is_set():raise InterruptedError('中止')
    finally:audio.close()


def wizard_steps(enroll, llm, tts):
    """Separate instructions and reading text; gain recording may also enroll."""
    steps=[('quiet',3,'静かにしてください．',''),('speech',15,'普段の声量で枠内の文章を読んでください．',GAIN_PHRASE)]
    # Enrollment is derived from the gain recording if it passes quality checks.
    if llm:steps.append(('llm',0,'評価用文章を生成しています．',''))
    if tts:steps.append(('tts',0,'テスト用音声を生成しています．',''))
    steps.extend([('positive',10,'枠内の文章を読んでください．',0),('positive',10,'枠内の文章を読んでください．',1),('negative',4,'静かにしてください．','')])
    if tts:steps.extend([('echo',0,'試験音声を再生します．静かにしてください．',''),('overlap',0,'合図に合わせて枠内の文章を読んでください．',2),('after',0,'試験音声が終わったら枠内の文章を読んでください．',0)])
    steps.append(('evaluation',0,'自動評価しています．操作は不要です．',''))
    return steps


def cue_ready(kind, progress):
    if kind=='overlap':return bool(progress.get('reference_started'))
    if kind=='after':return bool(progress.get('reference_done'))
    return True


def realtime_base(url):
    from urllib.parse import urlsplit, urlunsplit
    p=urlsplit(url)
    if p.scheme not in ('ws','wss') or not p.hostname:return ''
    path=p.path.rstrip('/')
    if not path.endswith('/realtime'):return ''
    return urlunsplit(('https' if p.scheme=='wss' else 'http',p.netloc,path[:-len('/realtime')],'',''))


def api_settings(saved, llm, realtime):
    """Independent persisted settings; existing values are only initial defaults."""
    base=realtime_base(realtime.get('url',''))
    defaults={'llm':dict(enabled=False,base_url=llm.get('base_url',''),api_key=llm.get('api_key',''),model=llm.get('model',''),timeout=30.,reasoning_effort='none'),
              'tts':dict(enabled=False,base_url=base,api_key=realtime.get('api_key',''),model='',voice=realtime.get('voice',''))}
    return {k:{**v,**(saved.get(k,{}) if isinstance(saved.get(k),dict) else {})} for k,v in defaults.items()}


def validate_api(cfg, kind, require_model=True):
    from fusionvrm.core.config_store import check_url
    check_url(cfg['base_url'])
    if not cfg['base_url'].rstrip('/').endswith('/v1'):raise ValueError('Base URLは /v1 まで指定してください．')
    if any(ord(c)<32 or ord(c)>126 for c in cfg['api_key']):raise ValueError('APIキーは印字可能なASCII文字を使用してください．')
    if require_model and not cfg['model'].strip():raise ValueError('モデル名を指定してください．')
    if kind=='llm':
        from fusionvrm.core.config_store import validate_reasoning_effort
        validate_reasoning_effort(cfg.get('reasoning_effort','none'))
    if require_model and kind=='tts' and not cfg['voice'].strip():raise ValueError('Voice IDを指定してください．')


def list_models(cfg):
    from fusionvrm.network.backend_http import read_backend
    validate_api(cfg,'llm',False)
    headers={'Accept':'application/json'}
    if cfg['api_key']:headers['Authorization']='Bearer '+cfg['api_key']
    raw=read_backend(Request(cfg['base_url'].rstrip('/')+'/models',headers=headers),timeout=15,limit=2*1024*1024,label='モデル一覧')
    if len(raw)>2*1024*1024:raise ValueError('モデル一覧が大きすぎます．')
    return sorted({m['id'] for m in json.loads(raw)['data'] if isinstance(m,dict) and isinstance(m.get('id'),str)})


def generate_phrases(cfg, *, report=False):
    from fusionvrm.motion.autonomous import request_json
    payload=dict(model=cfg['model'],stream=False,messages=[dict(role='user',content='日本語音声認識試験用の短文を3つ，JSON文字列配列だけで出力してください．挨拶，相づち，質問を含め，1文20〜35文字以内．')])
    from fusionvrm.core.config_store import validate_reasoning_effort
    effort=validate_reasoning_effort(cfg.get('reasoning_effort','none'))
    if effort!='auto':payload['reasoning_effort']=effort
    started=time.monotonic()
    r=request_json(cfg['base_url'].rstrip('/')+'/chat/completions',json.dumps(payload).encode(),'application/json',cfg['api_key'],cfg['timeout'])
    content=r['choices'][0]['message']['content'].strip();content=re.sub(r'^```(?:json)?\s*|\s*```$','',content,flags=re.I)
    values=json.loads(content)
    if not isinstance(values,list) or len(values)!=3 or any(not isinstance(v,str) or not 2<=len(v)<=80 for v in values):raise ValueError('LLMの試験文形式が不正です')
    if len(set(map(normalize,values)))!=3 or any(not normalize(v) for v in values):raise ValueError('LLMの試験文が重複または空です')
    return dict(phrases=values,elapsed_ms=round((time.monotonic()-started)*1000),usage=r.get('usage') or {},effort=effort) if report else values


def synthesize(base,key,model,voice,text):
    from fusionvrm.core.config_store import check_url
    from fusionvrm.network.backend_http import read_backend
    url=base.rstrip('/')+'/audio/speech';check_url(url)
    payload=dict(model=model,voice=voice,input=text,response_format='wav')
    headers={'Content-Type':'application/json','Accept':'audio/wav'}
    if key:headers['Authorization']='Bearer '+key
    raw=read_backend(Request(url,data=json.dumps(payload).encode(),headers=headers,method='POST'),timeout=60,limit=8*1024*1024,label='TTS')
    if len(raw)>8*1024*1024:raise ValueError('TTS音声が大きすぎます')
    with wave.open(io.BytesIO(raw),'rb') as w:
        if w.getsampwidth()!=2 or not 1<=w.getnchannels()<=2 or not 8000<=w.getframerate()<=96000 or w.getnframes()>w.getframerate()*20:raise ValueError('TTSは20秒以内のPCM16 WAVが必要です')
        x=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').reshape(-1,w.getnchannels()).astype(np.float32).mean(axis=1)
        return pcm(Resampler(w.getframerate(),RATE).process(x))


def gateway_trial(cfg, raw, stop, proxy=None, connect=None):
    from fusionvrm.realtime.realtime_client import endpoint,session_update
    if connect is None:
        from websockets.sync.client import connect
    if not raw:raise ValueError('送信音声なし')
    url=endpoint(cfg['url'],cfg['model']);update=session_update({**cfg,'interrupt':False,'text_test':False},controlled_audio=True)
    update['session']['instructions']='音声認識試験．応答生成禁止．'
    update['session']['tools']=[]
    text=[];starts=[];ends=[];pending=set();complete=set();failed=[];sent=0;stopped={};latencies=[]
    def check():
        if stop.is_set():raise InterruptedError('中止')
    def event(e):
        k=e.get('type');item=e.get('item_id')
        if k in ('error','response.created'):raise RuntimeError('Gateway試験エラー：'+str(e.get('error',{}).get('code',k)))
        if k=='input_audio_buffer.speech_started':starts.append(e.get('audio_start_ms'));pending.add(item)
        if k=='input_audio_buffer.speech_stopped':ends.append(e.get('audio_end_ms'));pending.add(item);stopped[item]=time.monotonic()
        if k=='input_audio_buffer.committed':pending.add(item)
        if k in ('conversation.item.input_audio_transcription.completed','conversation.item.input_audio_transcription.failed','conversation.item.deleted'):
            if item not in complete:
                if k.endswith('completed'):
                    text.append(str(e.get('transcript','')))
                    if item in stopped:latencies.append(1000*(time.monotonic()-stopped[item]))
                elif k.endswith('failed'):failed.append(item)
                complete.add(item)
    connected_at=time.monotonic()
    with connect(url,proxy=proxy,additional_headers={'Authorization':'Bearer '+cfg['api_key']},open_timeout=10,close_timeout=1,max_size=4*1024*1024) as ws:
        ws.send(json.dumps(update));deadline=time.monotonic()+10
        while True:
            check()
            if time.monotonic()>deadline:raise TimeoutError('session.updated timeout')
            try:e=json.loads(ws.recv(timeout=.2))
            except TimeoutError:continue
            if e.get('type')=='session.updated':
                td=e.get('session',{}).get('audio',{}).get('input',{}).get('turn_detection') or {}
                if td.get('create_response') is not False:raise RuntimeError('Gatewayの自動応答OFFを確認できません')
                for k in PARAMS[:4]:
                    if k not in td or td[k]!=cfg[k]:raise RuntimeError('GatewayがVAD設定を反映していません：'+k)
                break
            event(e)
        # Include silence after the recorded input so server VAD can close the utterance.
        data=raw+bytes(RATE*2*2);start=time.monotonic();connect_ms=1000*(start-connected_at)
        for pos in range(0,len(data),1536):
            check();chunk=data[pos:pos+1536];ws.send(json.dumps(dict(type='input_audio_buffer.append',audio=base64.b64encode(chunk).decode('ascii'))));sent+=len(chunk)
            target=start+sent/(RATE*2)
            while time.monotonic()<target:
                check()
                try:event(json.loads(ws.recv(timeout=min(.05,max(.001,target-time.monotonic())))))
                except TimeoutError:pass
        sent_at=time.monotonic();deadline=sent_at+20;quiet_until=sent_at+1
        while time.monotonic()<deadline:
            check()
            if not (pending-complete) and time.monotonic()>quiet_until:break
            try:event(json.loads(ws.recv(timeout=.2)));quiet_until=time.monotonic()+.4
            except TimeoutError:pass
        if pending-complete:raise TimeoutError('STT完了イベント未受信')
        if failed:raise RuntimeError('STT失敗イベント受信')
    return dict(text=' '.join(text).strip(),starts=starts,ends=ends,sent_bytes=sent,stt_ms=sum(latencies)/len(latencies) if latencies else None,connect_ms=connect_ms,send_ms=1000*(sent_at-start),wait_ms=1000*(time.monotonic()-sent_at))


QUICK_DEFAULTS=dict(threshold=.45,speech_start_ms=64,prefix_padding_ms=1000,silence_duration_ms=250)


def quick_candidates(cfg):
    current={k:cfg[k] for k in PARAMS};base={**current,**QUICK_DEFAULTS};out=[current]
    def add(c):
        if c not in out:out.append(c)
    add(base)
    for key,values in [('threshold',[.35,.45,.55]),('speech_start_ms',[32,64,96]),('prefix_padding_ms',[600,800,1000,1200]),('silence_duration_ms',[200,250,350])]:
        for value in values:add({**base,key:value})
    for key in ('aec','voxlock'):add({**base,key:not base[key]})
    return out


def screening_samples(samples):
    # Prioritize the actual onset problem and an echo/false-positive check.
    positive=next((i for i,s in enumerate(samples) if s['text'] and s.get('scenario')=='after'),None)
    if positive is None:positive=next(i for i,s in enumerate(samples) if s['text'])
    negative=next((i for i,s in enumerate(samples) if not s['text'] and s.get('scenario')=='echo'),None)
    if negative is None:negative=next((i for i,s in enumerate(samples) if not s['text']),None)
    return [positive]+([negative] if negative is not None else [])


def eligible(row,cfg):
    return not row['error'] and all(not cfg[k] or row['config'][k] for k in ('aec','voxlock')) and (row['false'] is not None or all(row['config'][k]==cfg[k] for k in ('aec','voxlock')))


def rank_key(r):
    return (r['false'] or 0,r['missing'],r['cer'],r['config']['silence_duration_ms']+r['config']['speech_start_ms'],r['stt_ms'] if r.get('stt_ms') is not None else float('inf'),r['id'])


def evaluate(cfg,samples,stop,notify,proxy,trial=gateway_trial,progress=None,*,mode='full',on_row=None):
    from fusionvrm.audio.input_test import InputTest
    from fusionvrm.audio.voice_isolation import SAMPLE
    rows=[];cache={};trial_cache={};done=0
    def publish(row):
        rows[:]=[r for r in rows if r['id']!=row['id']]+[row]
        if on_row:on_row(list(rows))
    def run(i,c,indices,stage,total):
        nonlocal done
        previous=next((r for r in rows if r['id']==i),{})
        row=dict(id=i,config=c,details=[],error='',stage=stage,preprocess_ms=previous.get('preprocess_ms',0.),gateway_ms=previous.get('gateway_ms',0.),**{k:previous.get(k,0.) for k in ('connect_ms','send_ms','wait_ms')})
        notify(f'条件 {i+1}：'+('簡易試験' if stage=='screen' else '全録音評価'))
        try:
            if c['voxlock'] and not Path(cfg.get('enrollment_path',SAMPLE)).is_file():raise ValueError('話者未登録')
            for j in indices:
                if stop.is_set():raise InterruptedError('中止')
                s=samples[j]
                if progress:progress(done,total,f'条件 {i+1}・音声 {j+1}：前処理')
                if c['aec'] and not s['capture']['aec']:raise ValueError('AEC3録音なし')
                k=(j,c['aec'],c['voxlock']);start=time.monotonic()
                if k not in cache:
                    result=[];worker=InputTest(None,None,{**cfg,**c,'local_vad':False},lambda _:None,result.append,replay=s['capture']['audio']);worker.stop_event=stop;worker.run();r=result[0]
                    if r['error']:raise RuntimeError(r['error'])
                    if stop.is_set():raise InterruptedError('中止')
                    if any(r['metrics'].get(key,0)>0 for key in ('vox_input_drop','vox_output_drop')):raise RuntimeError('VoxLock音声破棄あり')
                    cache[k]=r
                row['preprocess_ms']+=1000*(time.monotonic()-start)
                r=cache[k];raw=r['audio']['vox'];tk=(i,j)
                if progress:progress(done,total,f'条件 {i+1}・音声 {j+1}：Gateway VAD・STT応答待ち')
                start=time.monotonic()
                if tk not in trial_cache:
                    trial_cache[tk]=trial({**cfg,**c},raw,stop,proxy)
                    for field in ('connect_ms','send_ms','wait_ms'):row[field]+=trial_cache[tk].get(field,0.)
                got=trial_cache[tk];row['gateway_ms']+=1000*(time.monotonic()-start)
                cer,leading,false=errors(s['text'],got['text']);row['details'].append(dict(sample=j,scenario=s.get('scenario','手動'),expected=s['text'],actual=got['text'],cer=cer,leading=leading,false=false or (not s['text'] and bool(got['starts'])),starts=got['starts'],ends=got['ends'],stt_ms=got.get('stt_ms'),capture=r))
                done+=1
            pos=[d for d in row['details'] if d['expected']];neg=[d for d in row['details'] if not d['expected']]
            if not pos:raise ValueError('正解文付き録音なし')
            delays=[d['stt_ms'] for d in pos if d['stt_ms'] is not None]
            row.update(stt_ms=sum(delays)/len(delays) if delays else None,cer=sum(d['cer'] for d in pos)/len(pos),missing=sum(d['leading']>0 for d in pos)/len(pos),false=sum(d['false'] for d in neg)/len(neg) if neg else None)
        except Exception as e:row['error']=str(e);done+=len(indices)-len(row['details'])
        publish(row)
        if progress:progress(done,total,f'条件 {i+1}：'+('エラー' if row['error'] else '完了'))
        return row
    all_indices=list(range(len(samples)))
    if mode=='quick':
        configs=quick_candidates(cfg);subset=screening_samples(samples);total=len(configs)*len(subset)+3*len(samples)
        # Always verify current settings on the complete corpus first.
        base=run(0,configs[0],all_indices,'full',total)
        if base['error'] or stop.is_set():return rows
        # Compare on identical screening samples (reuse baseline STT results).
        screen=[]
        for i,c in enumerate(configs):
            if stop.is_set():break
            if i==0:
                # Keep the complete baseline row, but rank its matched subset.
                detail=[d for d in base['details'] if d['sample'] in subset];pos=[d for d in detail if d['expected']];neg=[d for d in detail if not d['expected']]
                screen.append({**base,'cer':sum(d['cer'] for d in pos)/len(pos),'missing':sum(d['leading']>0 for d in pos)/len(pos),'false':sum(d['false'] for d in neg)/len(neg) if neg else None});done+=len(subset)
            else:screen.append(run(i,c,subset,'screen',total))
        finalists=sorted((r for r in screen if r['id']!=0 and eligible(r,cfg)),key=rank_key)[:2]
        for r in finalists:
            if stop.is_set():break
            run(r['id'],r['config'],all_indices,'full',total)
        if progress and not stop.is_set():progress(done,done,'評価完了')
        return rows
    # Original detailed search: one parameter at a time, then a combined candidate.
    configs=candidates(cfg);initial_count=len(configs)
    for i,c in enumerate(configs):
        if stop.is_set():break
        row=run(i,c,all_indices,'full',len(configs)*len(samples))
        if i==0 and row['error']:break
        if i==len(configs)-1 and len(configs)==initial_count and not stop.is_set():
            base=rows[0];combined=dict(base['config'])
            for key in PARAMS[:4]:
                group=[base]+[r for r in rows[1:] if not r['error'] and all(r['config'][k]==base['config'][k] for k in PARAMS if k!=key)]
                best=recommended(group,cfg)
                if best:combined[key]=best['config'][key]
            if combined not in configs:configs.append(combined)
    return rows


def recommended(rows,cfg):
    full=[r for r in rows if r.get('stage','full')=='full']
    if not any(r['id']==0 and not r['error'] for r in full):return None
    valid=[r for r in full if eligible(r,cfg)]
    return min(valid,key=rank_key) if valid else None


def ranked_results(rows,cfg):
    rec=recommended(rows,cfg)
    return sorted(rows,key=lambda r:(0 if r is rec else 1 if r.get('stage','full')=='full' and eligible(r,cfg) else 2 if not r['error'] else 3,rank_key(r) if not r['error'] else (r['id'],)))


def export_csv(path, rows):
    with open(path,'w',encoding='utf-8-sig',newline='') as f:
        fields=['id',*PARAMS,'cer','missing','false','stt_ms','stage','preprocess_ms','gateway_ms','connect_ms','send_ms','wait_ms','error'];w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for r in rows:w.writerow({k:({**r,**r['config']}).get(k) for k in fields})
