"""Validation and model listing for OpenAI-compatible HTTP endpoints."""
import json
from urllib.request import Request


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
