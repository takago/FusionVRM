"""Local lyric CSS, independent of the music generation backend."""
import re
from fusionvrm.board.ids import board_id

MAX_DISPLAY_CSS = 8192
MAX_VISUAL_HTML = 24000
DISPLAY_PROPERTIES = {
    'visual_html': {'type':'string','maxLength':MAX_VISUAL_HTML,'description':'Self-contained HTML/CSS/JavaScript visual design. For every new song or newly imported song, normally supply a non-empty visual_html with original visuals matching its lyrics, musical style, mood and user request, even when the user does not explicitly ask for visuals. Omit only if the user requests no visuals, or when replaying a saved track without a requested redesign. Freely decide the content, type, size, placement and animation. No illustration or particular style is required. The default visual canvas covers the Board viewport behind the lyrics without reserving a separate region. Use display_css to arrange the visual canvas and lyrics together if desired. Keep the design responsive and its background transparent. Write a fragment, not a player. No remote assets, links, navigation or storage. Receive live read-only playback data via window.addEventListener("message", e => { if(e.source===parent && e.data.type==="fusionvrm.music") { /* e.data.position, duration (seconds), playing, volume, rms, spectrum (32 bands 0..1), waveform (64 values -1..1), analysis_available */ } }). Use position/duration for broad scene progression, not exact lyric timing; react to spectrum or rms for musical effects, and freeze motion while paused. Keep animation light. Lyrics are rendered by FusionVRM; never duplicate or obscure them. FusionVRM supplies the only playback controls, seek bar and time display outside the fragment. Never draw another progress/seek bar, clock, player, controls or lyrics. Use live playback and audio analysis data when useful for the design. A simple effect is enough; no particular illustration, visual size or layout is mandatory.'},
    'board_id': {'type': 'integer', 'minimum': 1, 'maximum': 5, 'default': 1},
    'display_css': {'type': 'string', 'maxLength': MAX_DISPLAY_CSS, 'default': '',
                    'description': 'Optional CSS for the overall design, including layout, spacing, typography and visual canvas placement. Choose freely to suit the song and user request. Default is transparent background, white text, and responsive balanced lyrics in up to three columns. Override pre column-count, column-width, or column-gap if requested. Selectors: html, body, main, h1 (title), pre (lyrics), p (notice), #visual (optional sandboxed canvas, fixed behind main by default; its position, width and height can be changed). CSS only, no HTML, scripts, external resources or URLs. Keep lyrics readable and always visible; never hide lyrics or controls. No time synchronization.'},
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
    out={'board_id': number, 'display_css': css}
    if 'visual_html' in args:
        visual=args['visual_html']
        if not isinstance(visual,str) or len(visual)>MAX_VISUAL_HTML or '\x00' in visual:
            raise ValueError('invalid music visual_html')
        out['visual_html']=visual
    return out
