"""Priority lane for explicit spoken motion requests; independent of speech epochs."""
from fusionvrm.core.paths import temporary_motion_dir
import json, queue, re, threading, time, tempfile
from pathlib import Path
from fusionvrm.motion.autonomous import request_json, decision_duration
from fusionvrm.core.config_store import motion_config
from fusionvrm.motion.text_motion import normalize_segments
from fusionvrm.motion.stream import MotionStream
from fusionvrm.motion.prompt_label import japanese_text, label_for
from fusionvrm.motion.continuous import validate_repeat

PROMPT = '''あなたは人形の身体動作指示の判定器です．入力はユーザの発話です．人形自身への明示的な身体動作依頼だけを判定してください．質問，説明，ユーザ自身の動作，引用，否定された指示は none．動作依頼は motion，動作を止めて元の待機姿勢に戻る依頼は reset．motion_prompt は具体的な英語の全身動作指示（左右や速度を保持）．動作終了後は最終姿勢を維持します．複数の明確な連続動作は segments に順番に {"text":"英語の動作","duration":秒数} として指定してください（各1～10秒）．ダンスや体操の継続依頼は action=repeat，motion_prompt と total_duration（秒数，指定がなければnull）を使います．単一の動作は従来の motion_prompt と duration を使います．JSONのみ: 単一の場合 {"action":"none|motion|reset","motion_prompt":"","duration":3}，連続の場合 {"action":"motion","segments":[{"text":"Walk forward","duration":3},{"text":"Wave right hand","duration":2}]}，繰り返し生成の場合 {"action":"repeat","motion_prompt":"Dance energetically","total_duration":30}'''

PROMPT += '\n動作がある場合はJSONの最上位に "motion_ja" も追加します．生成用の motion_prompt または segments の text は英語のままにし，motion_ja には左右，方向，順序を保った全動作の短い日本語訳だけを書きます．例：{"action":"motion","motion_prompt":"Wave your right hand.","motion_ja":"右手を振る","duration":3}'


def classify(text, cfg):
    return classify_with_label(text, cfg)[0]


def classify_with_label(text, cfg):
    payload=dict(model=cfg['model'],temperature=0,stream=False,messages=[dict(role='system',content=PROMPT),dict(role='user',content=text)])
    if cfg.get('reasoning_effort','auto')!='auto':payload['reasoning_effort']=cfg['reasoning_effort']
    r=request_json(cfg['base_url'].rstrip('/')+'/chat/completions',json.dumps(payload).encode(),'application/json',cfg['api_key'].strip(),cfg['timeout'])
    s=r['choices'][0]['message']['content'].strip()
    s=re.sub(r'^```(?:json)?\s*|\s*```$','',s,flags=re.I)
    d=json.loads(s); action=d.get('action'); prompt=d.get('motion_prompt','')
    ja=japanese_text(d.get('motion_ja'))
    if action=='repeat':
        total=d.get('total_duration');validate_repeat(prompt,total);return (action,prompt.strip()[:1000],total),ja
    if action=='motion' and d.get('segments') is not None:
        return (action,normalize_segments(d['segments']),None),ja
    if action not in ('none','motion','reset') or not isinstance(prompt,str) or (action=='motion' and not prompt.strip()):raise ValueError('invalid motion decision')
    return (action,prompt.strip()[:1000],decision_duration(d.get('duration'))),ja


class UserMotion:
    def __init__(self,auto):
        self.auto=auto;self.ctl=auto.ctl;self.lock=threading.RLock();self.seq=0;self.phase='idle';self.active=None
        self.input_seq=0;self.classifying=False;self.jobs=queue.Queue(maxsize=1);self.commands=queue.Queue(maxsize=1)
        for target in (self.classify_work,self.work):threading.Thread(target=target,daemon=True).start()
    def blocked(self):
        with self.lock:return self.classifying or self.phase!='idle'
    def valid(self,token):
        with self.lock:return token==self.seq and self.phase!='idle' and self.auto.realtime and not self.auto.closed
    def cancel(self):
        with self.lock:self.seq+=1;self.input_seq+=1;self.classifying=False;self.phase='idle';self.active=None
    def finish(self,token):
        with self.lock:
            if token==self.seq:self.phase='idle';self.active=None
    def feed(self,text):
        a=self.auto
        if not (text.strip() and a.realtime and a.cfg['llm']['enabled'] and a.cfg['llm']['model'].strip()):return
        with self.lock:
            self.input_seq+=1;self.classifying=True
            a.replace(self.jobs,(self.input_seq,text.strip()[:4000]))
    def accept(self,index,decision,ja=''):
        action,prompt,duration=decision
        with self.lock:
            if index!=self.input_seq or not self.auto.realtime or self.auto.closed:return
            self.classifying=False
            if action=='none':return
            self.seq+=1;token=self.seq;self.phase='generate';self.active=None
        continuous=getattr(self.ctl,'continuous_motion',None)
        if action=='repeat':
            try:
                if continuous:continuous.start(prompt,duration,display_ja=ja)
            except ValueError as exc:self.auto.log('連続動作見送り: '+str(exc))
            finally:self.finish(token)
            return
        if continuous:continuous.cancel(stop=True)
        invalidate=getattr(self.ctl,"invalidate_idle_return",None)
        if invalidate:invalidate()
        # Keep the current motion playing until its replacement is ready.
        self.auto.realtime_boundary()
        f=self.ctl.submit('reset_body_pose',user_motion_token=token) if action=='reset' else None
        self.auto.replace(self.commands,(token,action,prompt,duration,f,ja))
    def classify_work(self):
        while not self.auto.closed:
            try:index,text=self.jobs.get(timeout=.2)
            except queue.Empty:continue
            try:
                decision,ja=classify_with_label(text,self.auto.cfg['llm'])
                self.auto.log('ユーザ動作指示: '+decision[0]+' '+str(decision[1]));self.accept(index,decision,ja)
            except Exception as exc:
                self.auto.log('ユーザ動作判定エラー: '+str(exc)[:250])
                with self.lock:
                    if index==self.input_seq:self.classifying=False
    def work(self):
        while not self.auto.closed:
            try:token,action,prompt,duration,stop,ja=self.commands.get(timeout=.2)
            except queue.Empty:continue
            if not self.valid(token):continue
            temp=None;playing=False
            try:
                if stop is not None and not stop.result(timeout=10).get('ok'):continue
                if action=='reset' or not self.valid(token):continue
                m=self.auto.cfg['motion_api']
                policy=self.auto.policy;r=None
                if policy.generate_allowed(self.auto.cfg):
                    temp=temporary_motion_dir(prefix='fusionvrm-user-')
                    options={}
                    if isinstance(prompt,list):
                        options={'segments':prompt,'continuous':True};duration=None
                        prompt='; then '.join(s['text'] for s in prompt)[:4000]
                    def check():
                        if not self.valid(token):raise RuntimeError('Motion superseded')
                    if m.get('stream'):
                        playback=MotionStream(self.ctl.submit,check,user_motion_token=token,motion_prompt=label_for(prompt,ja))
                        options['playback']=playback
                    self.auto.log('ユーザ動作生成開始: '+prompt)
                    while self.valid(token):
                        try:
                            r=self.ctl.text_motion.generate(prompt,duration,override=motion_config(self.auto.cfg),api_key=m['api_key'],save=False,preview_dir=temp.name,**options)
                            self.auto.log('ユーザ動作生成完了: '+prompt);break
                        except Exception as exc:
                            if str(exc)=='Motion generation already in progress':time.sleep(.05);continue
                            self.auto.log('ユーザ動作生成失敗: '+str(exc)[:200]);break
                else:self.auto.log('VRM-Motion-API が無効なため動作を生成できません')
                if r is None:continue
                if not self.valid(token):continue
                with self.lock:
                    if not self.valid(token):continue
                    self.phase='playing';self.active=playback.name if r.get('streamed') else r['name']
                if r.get('streamed'):
                    playing=self.ctl.snapshot().get('motion')==playback.name
                    continue
                f=self.ctl.submit('motion',user_motion_token=token,motion_prompt=label_for(r.get('prompt') or prompt,ja),url=Path(r['path']).as_uri(),name=r['name'],loop=False,fade=.6,speed=1.)
                if temp:f.add_done_callback(lambda _,d=temp:d.cleanup());temp=None
                playing=bool(f.result(timeout=60).get('ok'))
                self.auto.log('ユーザ動作再生開始: '+r['name'] if playing else 'ユーザ動作再生失敗: '+r['name'])
            except Exception as exc:self.auto.log('ユーザ動作エラー: '+str(exc)[:250])
            finally:
                if temp:temp.cleanup()
                if not playing:self.finish(token)
    def motion_done(self,name,token=None):
        with self.lock:
            if (token is None or token==self.seq) and self.active==name and self.active is not None:
                self.active=None;self.phase='idle'
