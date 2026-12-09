"""Sound-oriented keys for name retrieval.

A keyer turns text into a string in which similar pronunciations sit close under
edit distance. It returns ``None`` for text it cannot read, so a caller falls back
to spelling. Support for another writing system is one more entry in ``KEYERS``.
"""

import re
from typing import Callable

from evals.shared.text import relaxed

Keyer = Callable[[str], str | None]

KANA_POLICY = ("kana-v1: relaxed text, hiragana as katakana, Hepburn-style syllables, v as b, "
               "vowel length and gemination ignored, non-kana text unreadable")

_VOWELS = "aiueo"
_ROWS = {"": "アイウエオ", "k": "カキクケコ", "g": "ガギグゲゴ", "s": "サシスセソ", "z": "ザジズゼゾ",
         "t": "タチツテト", "d": "ダヂヅデド", "n": "ナニヌネノ", "h": "ハヒフヘホ", "b": "バビブベボ",
         "p": "パピプペポ", "m": "マミムメモ", "r": "ラリルレロ"}
_SYLLABLES = {kana: consonant + vowel for consonant, row in _ROWS.items() for kana, vowel in zip(row, _VOWELS)} | {
    "シ": "shi", "ジ": "ji", "チ": "chi", "ヂ": "ji", "ツ": "tsu", "ヅ": "zu", "フ": "fu", "ヤ": "ya", "ユ": "yu",
    "ヨ": "yo", "ワ": "wa", "ヰ": "i", "ヱ": "e", "ヲ": "o", "ン": "n", "ヴ": "bu"}
_SMALL_VOWELS = dict(zip("ァィゥェォ", _VOWELS))
_SMALL_GLIDES = dict(zip("ャュョ", "auo"))
_SILENT = "ーッ"
_SIBILANTS = ("sh", "ch", "j")
_REPEATED_VOWEL = re.compile(rf"([{_VOWELS}])\1+")


def _onset(syllable: str) -> str:
    return syllable.rstrip(_VOWELS)


def _revoweled(syllable: str, vowel: str) -> str:
    """A syllable followed by a small vowel: ティ reads ti, ファ reads fa, ウィ reads wi."""
    return ("w" if syllable == "u" else _onset(syllable)) + vowel


def _glided(syllable: str, vowel: str) -> str:
    """A syllable followed by a small ya, yu or yo: キャ reads kya, シュ reads shu."""
    onset = _onset(syllable)
    return onset + ("" if onset in _SIBILANTS else "y") + vowel


def kana_key(text: str) -> str | None:
    kana = "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in relaxed(text))
    syllables: list[str] = []
    for character in kana:
        if character in _SILENT:
            continue
        if character in _SMALL_VOWELS:
            vowel = _SMALL_VOWELS[character]
            syllables[-1:] = [_revoweled(syllables[-1], vowel)] if syllables else [vowel]
        elif character in _SMALL_GLIDES and syllables:
            syllables[-1] = _glided(syllables[-1], _SMALL_GLIDES[character])
        elif character in _SYLLABLES:
            syllables.append(_SYLLABLES[character])
        else:
            return None
    return _REPEATED_VOWEL.sub(r"\1", "".join(syllables)) or None


KEYERS: dict[str, Keyer] = {"kana": kana_key}
POLICIES: dict[str, str] = {"kana": KANA_POLICY}
