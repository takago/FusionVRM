"""Bounded, read-only board DOM inspection (no caller-supplied JavaScript)."""
import json

MAX_READ = 8000
MAX_OFFSET = 100_000_000


def read_script(kind, offset, limit):
    if kind not in ('board_get_text', 'board_get_html'):
        raise ValueError('unknown board read operation')
    if type(offset) is not int or not 0 <= offset <= MAX_OFFSET:
        raise ValueError('offset out of range')
    if type(limit) is not int or not 1 <= limit <= MAX_READ:
        raise ValueError('limit out of range')
    expr = ('document.body ? document.body.innerText : ""' if kind == 'board_get_text'
            else 'document.documentElement ? document.documentElement.outerHTML : ""')
    # JS offsets use UTF-16; never split a surrogate pair at the page boundary.
    return f'''(() => {{
      const value = {expr};
      let start = Math.min({offset}, value.length);
      const low = i => i < value.length && value.charCodeAt(i) >= 0xDC00 && value.charCodeAt(i) <= 0xDFFF;
      if (start > 0 && low(start)) start++;
      let end = Math.min(start + {limit}, value.length);
      if (end < value.length && low(end)) end++;
      return JSON.stringify({{content:value.slice(start,end),offset:start,
        total_length:value.length,truncated:end<value.length,next_offset:end<value.length?end:null}});
    }})()'''


def parse_read(raw, kind):
    if not isinstance(raw, str):
        raise ValueError('DOM not available')
    data = json.loads(raw)
    value = data.pop('content')
    if not isinstance(value, str) or len(value) > MAX_READ + 1:
        raise ValueError('invalid DOM response')
    # Unpaired UTF-16 surrogates may occur in arbitrary page content.
    value = value.encode('utf-8', errors='replace').decode('utf-8')
    return {**data, 'text' if kind == 'board_get_text' else 'html': value,
            'offset_unit': 'UTF-16', 'untrusted_page_content': True}
