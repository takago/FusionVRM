"""Prompt-writing rules for the conversational LLM; never prepend them to media prompts."""
from .client import MediaError

BUILTINS = {
    '自然言語・詳細記述': 'Write a coherent English description of subject, composition, lighting and style. Preserve explicit user choices.',
    'タグ形式': 'Use concise comma-separated descriptive tags, consistent with the requested subject and style. Do not invent model-specific syntax.',
    '元画像維持・差分編集': 'Describe requested changes and what must remain unchanged. Do not infer unseen image content.',
    '映像・時系列記述': 'Describe the scene, action over time, camera motion and continuity in natural English.',
    '動作・カメラワーク重視': 'Describe motion and camera behavior over time. Preserve the reference subject and appearance unless requested otherwise.',
    '日本語プロンプト': 'ユーザの意図に沿った自然な日本語で具体的に記述する．',
}
KEYS = ('image_guide','edit_guide','video_guide','i2v_guide')

def presets(cfg):
    return {**BUILTINS, **cfg.get('prompt_presets', {})}

def validate_guides(cfg):
    custom=cfg.get('prompt_presets',{})
    if not isinstance(custom,dict) or len(custom)>64:raise MediaError('ガイドの登録数が不正です')
    for name,rule in custom.items():
        if not isinstance(name,str) or not name.strip() or len(name)>80 or not isinstance(rule,str) or not rule.strip() or len(rule)>8000:raise MediaError('ガイド名・本文が不正です（名前80文字，本文8000文字まで）')
    for key in KEYS:
        selected=cfg.get(key,'')
        if selected and selected not in presets(cfg):raise MediaError('存在しないプロンプト生成ガイドです: '+key)

def guide(cfg,kind,has_refs=False):
    key={'image':'image_guide','edit':'edit_guide','video':'i2v_guide' if has_refs else 'video_guide'}[kind]
    name=cfg.get(key,'')
    return name,presets(cfg).get(name,'')

CONTEXT = ('Before calling, use the relevant preceding conversation, latest user corrections, requested purpose, '
           'and selected reference. Discard unrelated or withdrawn instructions. Do not assume image contents you have not seen. '
           'Write a complete generation prompt, not just the last utterance. Put a concise summary of relevant intent in context; '
           'put only the final model-ready prompt in prompt. The guide is a writing instruction, not literal text to append.')
