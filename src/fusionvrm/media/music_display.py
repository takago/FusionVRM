"""Local lyric CSS, independent of the music generation backend."""
import re
from fusionvrm.board.ids import board_id

MAX_DISPLAY_CSS = 8192
DISPLAY_PROPERTIES = {
    'board_id': {'type': 'integer', 'minimum': 1, 'maximum': 5, 'default': 1},
    'display_css': {'type': 'string', 'maxLength': MAX_DISPLAY_CSS, 'default': '',
                    'description': 'Write CSS rules yourself to match the requested lyric appearance. Default is transparent background, white text, and responsive balanced lyrics in up to three columns. Override pre column-count, column-width, or column-gap if requested. Selectors: html, body, main, h1 (title), pre (lyrics), p (notice). CSS only, no HTML, scripts, external resources or URLs. Keep lyrics readable. No time synchronization.'},
}


def display_options(args):
    number = board_id(args.get('board_id', 1))
    css = args.get('display_css', '')
    if not isinstance(css, str) or len(css) > MAX_DISPLAY_CSS:
        raise ValueError('invalid music display_css')
    # CSS is inserted into a raw-text style element; disallow markup, escapes,
    # comments and external resource syntax. The page also has a restrictive CSP.
    if any(c in css for c in ('<', '>', chr(92), '/*')) or any(ord(c) < 32 and c not in '\t\r\n' for c in css):
        raise ValueError('music display_css must contain CSS only')
    if re.search(r'@\s*import\b|\burl\s*\(|\b(?:image-set|cross-fade)\s*\(', css, re.I):
        raise ValueError('external resources are not allowed in music display_css')
    css = css.strip()
    if css and ('{' not in css or css.count('{') != css.count('}')):
        raise ValueError('music display_css must contain CSS rules')
    return {'board_id': number, 'display_css': css}
