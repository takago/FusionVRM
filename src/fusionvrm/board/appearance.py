"""Board background defaults and lightweight WebEngine scrollbar styling."""
import json

DEFAULT_OPACITY = 25


def initial_appearance(settings, board_number):
    """Read the primary defaults before entering the per-board group.

    Explicit values (including 0%) are retained. Newly used layers inherit
    the primary board's appearance, then keep their own settings.
    """
    opacity = settings.value('opacity', DEFAULT_OPACITY, type=int)
    frame = settings.value('frame', True, type=bool)
    if board_number != 1:
        settings.beginGroup(f'layer_{board_number}')
        opacity = settings.value('opacity', opacity, type=int)
        frame = settings.value('frame', frame, type=bool)
    return opacity, frame


SCROLLBAR_CSS = '''
/* Keep native scrolling and dragging; remove the opaque track. */
* { scrollbar-width: auto !important; scrollbar-color: auto !important; }
::-webkit-scrollbar { width: 7px !important; height: 7px !important; background: transparent !important; }
::-webkit-scrollbar-track, ::-webkit-scrollbar-track-piece, ::-webkit-scrollbar-corner { background: transparent !important; border: none !important; }
::-webkit-scrollbar-thumb { background: rgba(229,244,255,.30) !important; border: 1px solid rgba(24,43,58,.20) !important; border-radius: 7px !important; }
::-webkit-scrollbar-thumb:hover { background: rgba(229,244,255,.58) !important; }
::-webkit-scrollbar-thumb:active { background: rgba(229,244,255,.76) !important; }
::-webkit-scrollbar-button { display: none !important; }
'''


def scrollbar_script():
    # Run in the isolated application world, once per document. No remote assets.
    return ('''(() => {
      if (document.getElementById('fusionvrm-board-scrollbar')) return;
      const style = document.createElement('style');
      style.id = 'fusionvrm-board-scrollbar';
      style.textContent = ''' + json.dumps(SCROLLBAR_CSS) + ''';
      (document.head || document.documentElement).appendChild(style);
    })();''')
