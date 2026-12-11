"""Local realtime preferences."""
from fusionvrm.core.config_store import write_config  # compatibility for existing callers

OLD_PROMPT = 'あなたは親しみやすいキャラクターです．自然な日本語で簡潔に会話してください．'
DEFAULT_PROMPT = 'あなたの名前は「アイ」で親しみやすいキャラクターです．自然な日本語で簡潔に会話してください．回答の際は，感情を表す絵文字を使ってください．'

def preferences(defaults, saved):
    cfg = {**defaults, **saved}
    if cfg.get('proactive_host') not in ('127.0.0.1', '0.0.0.0'):
        cfg['proactive_host'] = '127.0.0.1'
    if cfg['instructions'] == OLD_PROMPT:
        cfg['instructions'] = DEFAULT_PROMPT
    return cfg
