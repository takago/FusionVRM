"""Automatic motion generation and optional manual asset descriptions."""
import json

class MotionPolicy:
    def generate_allowed(self,cfg):
        return bool(cfg['text_to_vrma']['enabled'])

def describe_motion(prompt,cfg,request_json):
    llm=cfg['llm']
    if not llm['enabled'] or not llm['model'].strip():return prompt
    payload={'model':llm['model'],'temperature':.2,'stream':False,'messages':[
        {'role':'system','content':'生成指示から動作と適切な使用場面を日本語で簡潔に説明してください．実際の動画は見ていないので生成指示にない動作を断定しないこと．説明文のみ，200文字以内．'},
        {'role':'user','content':prompt}]}
    if llm.get('reasoning_effort','auto')!='auto':payload['reasoning_effort']=llm['reasoning_effort']
    result=request_json(llm['base_url'].rstrip('/')+'/chat/completions',json.dumps(payload).encode(),'application/json',llm['api_key'].strip(),min(15,llm['timeout']))
    return str(result['choices'][0]['message']['content']).strip()[:500] or prompt
