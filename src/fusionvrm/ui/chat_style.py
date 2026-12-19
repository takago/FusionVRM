"""Board-inspired chat palette; opacity affects the background, not text."""


def normalize_opacity(value):
    try:
        value=int(value)
    except (TypeError,ValueError,OverflowError):
        return 92
    return max(70,min(100,value))


def chat_palette(dark, director=False):
    if director:
        if dark:
            return dict(bg='35,35,35',fg='#f1f1f1',muted='#bcbcbc',border='175,175,175',
                        user='69,69,69',ai='46,46,46',composer='28,28,28',accent='#626262',
                        hover='190,190,190',connected='#9ce3c9',scroll='#858585')
        return dict(bg='244,244,244',fg='#292929',muted='#656565',border='125,125,125',
                    user='221,221,221',ai='255,255,255',composer='255,255,255',accent='#606060',
                    hover='110,110,110',connected='#246b50',scroll='#a0a0a0')
    if dark:
        return dict(bg='24,43,58',fg='#e5f4ff',muted='#a9c2d2',border='140,215,245',
                    user='40,82,106',ai='38,58,73',composer='20,35,47',accent='#286b89',
                    hover='140,215,245',connected='#9ce3c9',scroll='#658799')
    return dict(bg='242,248,252',fg='#233746',muted='#526b7b',border='76,123,151',
                user='207,231,245',ai='255,255,255',composer='255,255,255',accent='#236380',
                hover='76,123,151',connected='#246b50',scroll='#8daab9')


def chat_stylesheet(dark,opacity,director=False):
    p=chat_palette(dark,director);alpha=round(255*normalize_opacity(opacity)/100)
    return f'''QDialog {{background:transparent;}}
        QFrame#chatPanel {{background:rgba({p['bg']},{alpha});border:1px solid rgba({p['border']},120);border-radius:12px;}}
        QScrollArea#chatScroll, QWidget#chatViewport, QWidget#messages {{background:transparent;border:0;}}
        QLabel {{color:{p['fg']};background:transparent;}}
        QLabel#secondary, QLabel#connection {{color:{p['muted']};font-size:12px;}}
        QFrame#profileSwitch {{background:transparent;border:1px solid transparent;border-radius:9px;}}
        QFrame#profileSwitch:hover {{background:rgba({p['hover']},35);border:1px solid rgba({p['border']},100);}}
        QFrame#profileSwitch:focus {{border:1px solid rgba({p['border']},160);}}
        QFrame#chatMoveHandle {{background:transparent;border:1px solid transparent;border-radius:9px;}}
        QLabel#profileSwitchIcon {{color:{p['muted']};background:transparent;}}
        QFrame#profileSwitch:hover QLabel#profileSwitchIcon {{color:{p['fg']};}}
        QLabel#eyebrow {{color:{p['muted']};font-size:10px;}}
        QLabel#chatName {{font-size:17px;font-weight:600;}}
        QLabel#directorProgress {{font-size:15px;font-weight:600;}}
        QLabel#avatar {{background:{p['accent']};color:white;border-radius:21px;font-size:19px;font-weight:600;}}
        QFrame#headerLine {{background:rgba({p['border']},65);border:0;}}
        QFrame#userBubble {{background:rgba({p['user']},245);border-radius:13px;}}
        QFrame#aiBubble {{background:rgba({p['ai']},245);border-radius:13px;}}
        QLabel#messageName {{color:{p['muted']};font-size:11px;font-weight:600;}}
        QTextBrowser,QPlainTextEdit {{background:transparent;color:{p['fg']};font-size:14px;selection-background-color:{p['accent']};selection-color:white;border:0;}}
        QFrame#composer {{background:rgba({p['composer']},245);border:1px solid rgba({p['border']},85);border-radius:14px;}}
        QPushButton {{background:transparent;color:{p['fg']};border:1px solid rgba({p['border']},85);border-radius:8px;padding:6px 10px;}}
        QPushButton#quiet,QPushButton#iconButton {{border:0;background:transparent;padding:0;}}
        QPushButton:checked {{background:rgba({p['hover']},65);border-color:{p['accent']};}}
        QPushButton:hover {{background:rgba({p['hover']},42);}}
        QPushButton#send {{background:{p['accent']};color:white;border:0;font-weight:600;}}
        QPushButton#send:hover {{background:{('#787878' if dark else '#4d4d4d') if director else ('#337d9a' if dark else '#347d9a')};}}
        QPushButton:disabled {{color:{p['muted']};background:transparent;}}
        QPushButton#send:disabled {{background:rgba({p['border']},35);color:{p['muted']};}}
        QScrollBar:vertical {{background:transparent;width:8px;margin:2px 0;}}
        QScrollBar::handle:vertical {{background:{p['scroll']};border-radius:3px;min-height:26px;}}
        QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
        QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {{background:transparent;}}
        QMenu {{background:rgb({p['bg']});color:{p['fg']};border:1px solid rgba({p['border']},120);}}
        QMenu::item:selected {{background:rgba({p['hover']},50);}}'''
