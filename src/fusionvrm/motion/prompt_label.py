"""Legacy presentation metadata; no translation or network dependency."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class PromptLabel:
    original: str
    japanese: str


def japanese_text(text):
    if not isinstance(text, str) or not re.search(r'[ぁ-んァ-ヶ一-龯]', text):
        return ''
    return ' '.join(text.split())[:1000]


def label_for(original, translation):
    ja = japanese_text(translation)
    return PromptLabel(original, ja) if ja else original
