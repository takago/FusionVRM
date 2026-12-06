"""Local realtime preferences and explicit persistent head-direction commands."""
import json
import os
import re
import tempfile
from pathlib import Path

OLD_PROMPT = 'あなたは親しみやすいキャラクターです．自然な日本語で簡潔に会話してください．'
DEFAULT_PROMPT = 'あなたの名前は「アイ」で親しみやすいキャラクターです．自然な日本語で簡潔に会話してください．回答の際は，感情を表す絵文字を使ってください．'

def preferences(defaults, saved):
    cfg = {**defaults, **saved}
    if cfg['instructions'] == OLD_PROMPT:
        cfg['instructions'] = DEFAULT_PROMPT
    return cfg

def write_config(path, data):
    """Atomic private local config, including when replacing an existing file."""
    path = Path(path)
    fd, name = tempfile.mkstemp(prefix='.config-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            os.fchmod(f.fileno(), 0o600)
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n')
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)

# Only direct requests, not ordinary mentions of directions or quoted speech.
_DIRECTION = re.compile(r'^(?:アイ[、，,！!\s]*|ちょっと[、，,\s]*)*(右側?|左側?|上|下|正面|前|こっち|こちら)(?:の方|のほう)?(?:を|に|へ)?\s*(?:見て|みて|向いて|むいて|向き直って|見続けて|みつづけて|向いたままで)(?:ください|下さい|くれる|もらえる|ね|よ|ほしい)?[。．、，！？!?\s]*$')
_RESET = re.compile(r'^(?:アイ[、，,！!\s]*)?(?:元に戻って|もとに戻って|視線を戻して|顔を戻して|正面に戻って)(?:ください|ね)?[。．！？!?\s]*$')

def gaze_command(text):
    text = text.strip()
    if _RESET.fullmatch(text): return (0, 0)
    m = _DIRECTION.fullmatch(text)
    if not m: return None
    direction = m.group(1)
    # Normalized avatar faces +Z; its right is -X. Positive X rotation looks down.
    return {'右':(-35,0),'右側':(-35,0),'左':(35,0),'左側':(35,0),'上':(0,-20),'下':(0,20)}.get(direction,(0,0))
