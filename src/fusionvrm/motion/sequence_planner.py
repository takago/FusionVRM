"""Convert explicit natural-language motion instructions to validated ARDY segments."""
import json
import re
from fusionvrm.motion.autonomous import request_json
from fusionvrm.motion.text_motion import normalize_segments

PROMPT = '''You are a motion planner for a humanoid VRM character. Convert the user's motion instructions, into a chronological sequence of concrete full-body animation prompts in the user's input language. Do not translate the instructions. Preserve left/right, speed, pose, order, and explicitly specified duration. Each segment must be 1–10 seconds, at most 12 segments, total at most 60 seconds. Use the supplied default duration for unspecified durations, varying it if needed. Do not split simultaneous actions into separate steps. Do not add unrelated actions, reset or standing poses unless requested. Return ONLY a JSON object with the key segments, an array of objects with exactly text and duration. Example: {"segments":[{"text":"Walk forward","duration":3},{"text":"Wave the right hand","duration":2},{"text":"Bow politely","duration":2}]}'''


def plan_sequence(text, cfg, default_duration=3):
    text = text.strip()
    if not 1 <= len(text) <= 4000:
        raise ValueError('動作指示は1～4000文字にしてください．')
    # Retain explicit structured input for developers; do not require it in the UI.
    if text.startswith(('[', '{')):
        try:
            parsed = json.loads(text)
            return normalize_segments(parsed.get('segments') if isinstance(parsed, dict) else parsed)
        except (ValueError, TypeError) as exc:
            raise ValueError('JSON形式の動作指定が不正です: ' + str(exc)) from exc
    if not cfg.get('enabled') or not str(cfg.get('model', '')).strip():
        raise ValueError('自然言語の解析にはLLM設定（有効化・モデル名）が必要です．')
    payload = dict(model=cfg['model'], temperature=0, stream=False, messages=[
        dict(role='system', content=PROMPT),
        dict(role='user', content=json.dumps({'instruction': text, 'default_duration': default_duration}, ensure_ascii=False))])
    if cfg.get('reasoning_effort', 'auto') != 'auto':
        payload['reasoning_effort'] = cfg['reasoning_effort']
    reply = request_json(cfg['base_url'].rstrip('/') + '/chat/completions', json.dumps(payload, ensure_ascii=False).encode(), 'application/json', cfg.get('api_key', '').strip(), cfg['timeout'])
    try:
        content = reply['choices'][0]['message']['content']
        if not isinstance(content, str) or not content.strip():
            raise ValueError('LLMの応答が空です')
        content = re.sub(r'^```(?:json)?\s*|\s*```$', '', content.strip(), flags=re.I)
        parsed = json.loads(content)
        return normalize_segments(parsed.get('segments') if isinstance(parsed, dict) else parsed)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError('LLMの動作解析結果が不正です: ' + str(exc)) from exc
