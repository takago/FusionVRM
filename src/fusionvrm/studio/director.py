"""Independent OpenAI-compatible Director. Only declarative scenes cross to renderer."""
import json
import threading
import re
from urllib.request import Request
from asyncjob import Prepared, JobError
from asyncjob.protocol import Cancelled
from .director_stream import stream_backend
from fusionvrm.core.config_store import validate_reasoning_effort
from .scene import validate_scene

from . import director_plan


def director_config(raw):
    from urllib.parse import urlsplit
    raw=raw or {};url=str(raw.get('base_url','')).strip().rstrip('/');model=str(raw.get('model','')).strip();key=str(raw.get('api_key','')).strip()
    u=urlsplit(url)
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment or not model:
        raise ValueError('DirectorのBase URL（/v1）とモデル名を設定してください．')
    if len(url)>2048 or len(model)>256 or len(key)>4096 or any(not 32<=ord(c)<=126 for c in key):raise ValueError('Director接続設定が不正です')
    return {'base_url':url,'model':model,'api_key':key,'reasoning_effort':validate_reasoning_effort(raw.get('reasoning_effort','auto'))}


class DirectorError(JobError):
    """Credential-free error suitable for job history and the chat UI."""


def _response_object(data, required):
    try:
        choice=json.loads(data)['choices'][0]
        content=choice['message']['content']
    except (ValueError, KeyError, IndexError, TypeError):
        raise DirectorError('API応答がChat Completions形式ではありません．') from None
    if choice.get('finish_reason')=='length':
        raise DirectorError('LLMの出力がトークン上限で途切れました．')
    if isinstance(content,list):
        content=''.join(p.get('text','') for p in content if isinstance(p,dict) and isinstance(p.get('text'),str))
    if not isinstance(content,str) or not content.strip():
        raise DirectorError('LLMの本文が空です．推論用モデルの出力設定を確認してください．')
    content=re.sub(r'<think>.*?</think>', '', content, flags=re.S|re.I).strip()
    content=re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '',content,flags=re.I)
    try:result=json.loads(content)
    except ValueError:
        # Some models surround JSON with a short explanation or Markdown.
        result=None
        decoder=json.JSONDecoder()
        for match in list(re.finditer(r'\{',content))[:128]:
            try:candidate,_=decoder.raw_decode(content,match.start())
            except ValueError:continue
            if isinstance(candidate,dict) and required<=candidate.keys():
                result=candidate;break
        if result is None:raise DirectorError('LLMの本文に有効な演出JSONがありません．') from None
    return result


def parse_response(data, current, music=None):
    result=_response_object(data, {'reply','scene'})
    if not isinstance(result,dict) or not {'reply','scene'}<=result.keys() or not isinstance(result['reply'],str) or len(result['reply'])>4000:
        raise DirectorError('演出JSONにはreplyとsceneが必要です．')
    try:scene=None if result['scene'] is None else validate_scene(result['scene'],current)
    except (ValueError,TypeError,OverflowError,RecursionError) as exc:
        # Only validator-authored diagnostics, never arbitrary model text.
        detail = str(exc) if isinstance(exc, ValueError) and re.fullmatch(r'[A-Za-z0-9 .,:_\-/]+', str(exc)) and str(exc).startswith(('Expected ', 'Unknown ', 'Invalid ', 'SVG ', 'Particle ', 'Autonomous ', 'Timeline ', 'At most ', 'Studio ', 'Canonical ')) else 'Invalid scene value'
        raise DirectorError('演出JSONがスタジオ仕様に適合しません：'+detail[:180]) from None
    out={'reply':result['reply'],'scene':scene}
    if scene is not None and scene.get('music') is not None and scene.get('music')!=(current or {}).get('music'):
        if scene['music'] not in {r['id'] for r in (music or {}).get('library',[])}:
            raise DirectorError('楽曲が一覧にありません．楽曲を選択してください．')
    if 'music_action' in result:
        action=result['music_action']
        if action not in ('replay','pause','resume','stop'):raise DirectorError('楽曲操作が不正です．')
        out['music_action']=action
    return out


PROPOSAL_SYSTEM = """You are FusionVRM AI Director. Propose exactly three distinct, feasible scene concepts in the user's language, based on the request, current scene and music context. Include atmosphere, lighting, particles, camera and character action where appropriate. Do not generate scene JSON, SVG, or execute anything yet. Return only {"proposals":[{"title":"short title","description":"concise scene concept"}, ...]} with three entries. Titles must be unique and at most 80 characters; descriptions at most 600 characters. A selected concept will be developed in a separate request."""


def parse_proposals(data):
    result=_response_object(data, {'proposals'})
    items=result.get('proposals') if isinstance(result,dict) else None
    if not isinstance(items,list) or len(items)!=3:
        raise DirectorError('演出案は3件必要です．')
    proposals=[]
    for item in items:
        if not isinstance(item,dict) or set(item)!={'title','description'}:
            raise DirectorError('演出案の形式が不正です．')
        title,description=item['title'],item['description']
        if not isinstance(title,str) or not isinstance(description,str):raise DirectorError('演出案の形式が不正です．')
        title,description=title.strip(),description.strip()
        if not 0<len(title)<=80 or not 0<len(description)<=600 or any(x['title']==title for x in proposals):
            raise DirectorError('演出案の長さまたはタイトルが不正です．')
        proposals.append({'title':title,'description':description})
    return {'proposals':proposals}


class DirectorProgress:
    """Thread-safe ephemeral progress; only the UI reads snapshots."""
    def __init__(self):
        self.lock=threading.Lock()
        self.reasoning=''
        self.reasoning_chars=self.content_chars=0
        self.stages={}
        self.stage_reasoning={}

    @staticmethod
    def label(name):
        return {'plan':'全体企画','merge':'統合・検証','proposal':'演出案'}.get(name,director_plan.PARTS.get(name,(name,))[0])

    def begin(self,names):
        with self.lock:
            self.stages={n:('waiting',0,0) for n in names}

    def extend(self,names):
        with self.lock:
            self.stages.update({n:('waiting',0,0) for n in names})

    def stage(self,name,state,attempt=0):
        with self.lock:
            _,old_attempt,count=self.stages.get(name,('waiting',0,0))
            self.stages[name]=(state,attempt,count if attempt==old_attempt else 0)

    def finish_pending(self,state):
        with self.lock:
            for n,(status,attempt,count) in self.stages.items():
                if status not in ('done','failed','cancelled'):
                    self.stages[n]=(state,attempt,count)

    def update_for(self,name):
        def update(reasoning,content):
            with self.lock:
                self.reasoning_chars+=len(reasoning);self.content_chars+=len(content)
                self.stage_reasoning[name]=(self.stage_reasoning.get(name,'')+reasoning)[-12000:]
                state,attempt,count=self.stages.get(name,('generating',1,0))
                self.stages[name]=(state,attempt,count+len(content))
        return update

    def update(self,reasoning,content):
        with self.lock:
            self.reasoning_chars+=len(reasoning);self.content_chars+=len(content)
            self.reasoning=(self.reasoning+reasoning)[-12000:]

    def snapshot(self):
        with self.lock:
            sections=[(name,value) for name,value in self.stage_reasoning.items() if value]
            reasoning=self.reasoning if not sections else sections[0][1] if len(sections)==1 else '\n\n'.join(self.label(n)+'\n'+v for n,v in sections)
            return reasoning[-12000:],self.reasoning_chars,self.content_chars

    def progress_snapshot(self):
        with self.lock:
            return [(self.label(n),state,attempt,count) for n,(state,attempt,count) in self.stages.items()]


def _request_json(config,system,context,history,*,timeout,check,update):
    messages=[{'role':'system','content':system}]
    messages.extend({'role':r,'content':s[:4000]} for r,s in list(history)[-16:] if r in ('user','assistant'))
    messages.append({'role':'user','content':json.dumps(context,ensure_ascii=False)})
    payload={'model':config['model'],'messages':messages,'stream':True,'temperature':.5}
    if config['reasoning_effort']!='auto':payload['reasoning_effort']=config['reasoning_effort']
    headers={'Content-Type':'application/json','Accept':'text/event-stream, application/json'}
    if config['api_key']:headers['Authorization']='Bearer '+config['api_key']
    try:
        data=stream_backend(Request(config['base_url']+'/chat/completions',data=json.dumps(payload,ensure_ascii=False).encode(),headers=headers,method='POST'),timeout=timeout,limit=512*1024,check=check,update=update)
    except RuntimeError as e:
        if str(e)=='AI Director SSE response interrupted':raise DirectorError('ストリームが完了前に切断されました．') from None
        if str(e)=='AI Director SSE response invalid':raise DirectorError('ストリーミング応答の形式が不正です．') from None
        if str(e)=='AI Director SSE response too large':raise DirectorError('API応答が大きすぎます．') from None
        # Extract only known diagnostic tokens, never arbitrary response bodies or URLs.
        match=re.search(r'AI Director HTTP (\d{3})',str(e))
        if match:
            code=int(match[1]);hint={400:'モデル名やAPIの入力仕様を確認してください',401:'APIキーを確認してください',403:'アクセス権限を確認してください',404:'Base URL（/v1まで）とモデル名を確認してください',429:'APIの利用制限を確認してください'}.get(code,'APIサーバの状態を確認してください')
            raise DirectorError(f'HTTP {code}：{hint}．') from None
        match=re.search(r'接続エラー: ([A-Za-z_][A-Za-z0-9_]*)',str(e))
        detail=match[1] if match else 'HTTP接続失敗'
        raise DirectorError(f'接続エラー（{detail}）．URL・TLS証明書・ネットワークを確認してください．') from None
    if len(data)>512*1024:raise DirectorError('API応答が大きすぎます．')
    return data


def request_director(config,prompt,current,history=(),music=None,timeout=600,check=None,preview=None,propose=False,selected=None):
    config=director_config(config)
    context={'request':prompt,'music':music}
    if selected is not None:context['selected_proposal']=selected
    def call(system,ctx,prior,**options):
        return _request_json(config,system,ctx,prior,**options)
    if propose:
        if preview:preview.begin(['proposal']);preview.stage('proposal','generating',1)
        try:
            result=parse_proposals(call(PROPOSAL_SYSTEM,{**context,'current_scene':director_plan.compact_scene(current)},history,timeout=timeout,check=check,update=preview.update_for('proposal') if preview else None))
        except BaseException as exc:
            if preview:preview.finish_pending('cancelled' if isinstance(exc,Cancelled) else 'failed')
            raise
        if preview:preview.stage('proposal','done',1)
        return result
    return director_plan.generate(call,_response_object,DirectorError,context,history,current,music,timeout=timeout,check=check,preview=preview)


def register_director(jobs):
    def prepare(request, private):
        if not isinstance(private,dict) or set(private)-{'config','prompt','current','history','music','preview','propose','selected'} or not {'config','prompt','current','history','music'}<=set(private):raise JobError('Director request invalid')
        if type(private.get('propose',False)) is not bool:raise JobError('Director request invalid')
        selected=private.get('selected')
        if selected is not None and (private.get('propose') or not isinstance(selected,dict) or set(selected)!={'title','description'} or not isinstance(selected['title'],str) or not isinstance(selected['description'],str) or not 0<len(selected['title'])<=80 or not 0<len(selected['description'])<=600):raise JobError('Director proposal invalid')
        director_config(private['config'])
        if not isinstance(private['prompt'],str) or not 0<len(private['prompt'])<=8000:raise JobError('Director prompt invalid')
        return Prepared(private)
    def execute(job):
        job.check();job.progress('running','スタジオ演出を設計中')
        try:result=request_director(**job.private,check=job.check)
        except (DirectorError, Cancelled):raise
        except Exception as e:
            # Do not publish endpoint, credentials, or raw generated text.
            raise JobError('Directorの応答または接続に失敗しました ('+type(e).__name__+')') from None
        job.check();return result
    jobs.add_lane('director')
    jobs.register_executor('director',execute,lane='director',title='AI Director',prepare=prepare)
