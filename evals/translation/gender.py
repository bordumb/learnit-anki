"""Read grammatical gender off text with word lists held in data files.

Nothing here knows a particular language. A ``SourceLexicon`` lists the substrings that state a
person's gender in the source language. A ``TargetLexicon`` lists the pronouns and nouns that
commit a translation to a gender. The target reader splits on letters, so it suits languages that
separate words with spaces.
"""

import json
import re
from pathlib import Path
from typing import Literal

from evals.shared.records import Locale, Record, Text
from evals.translation.records import Gender

PronounClass = Literal["masculine", "feminine", "neutral"]
Reference = Literal["masculine", "feminine", "neutral", "mixed", "none"]
NounMark = Literal["masculine", "feminine", "mixed", "none"]
Commitment = Literal["masculine", "feminine", "mixed", "neutral", "avoided"]
WORD = re.compile(r"[^\W\d_]+")
ASIDE = re.compile(r"[\n\r()\[\]（）［］]")


def _load[L: Record](model: type[L], path: Path) -> L:
    return model.model_validate(json.loads(path.read_text(encoding="utf-8")))


class SourceLexicon(Record):
    language: Locale
    markers: dict[Gender, tuple[Text, ...]]

    @classmethod
    def load(cls, path: Path) -> "SourceLexicon":
        return _load(cls, path)

    def stated(self, text: str) -> frozenset[Gender]:
        """Every gender the text states. A source sentence meant to be unmarked must return none."""
        return frozenset(gender for gender, markers in self.markers.items() if any(m in text for m in markers))


class Marks(Record):
    """What one translation commits to. ``found`` keeps the matched words so the reading can be audited."""

    pronoun: Reference
    noun: NounMark
    found: tuple[str, ...]

    @property
    def commitment(self) -> Commitment:
        """The gender a reader would take from the text, from pronouns and nouns together."""
        genders = {mark for mark in (self.pronoun, self.noun) if mark in ("masculine", "feminine", "mixed")}
        if "mixed" in genders or len(genders) == 2:
            return "mixed"
        if genders:
            return genders.pop()
        return "neutral" if self.pronoun == "neutral" else "avoided"


class TargetLexicon(Record):
    language: Locale
    pronouns: dict[PronounClass, tuple[Text, ...]]
    paired: tuple[Text, ...] = ()
    nouns: dict[Gender, tuple[Text, ...]]

    @classmethod
    def load(cls, path: Path) -> "TargetLexicon":
        return _load(cls, path)

    def read(self, text: str) -> Marks:
        """Classify the pronouns and gendered nouns in a translation.

        A paired form such as "he or she" names both genders on purpose, so it counts as neutral.
        """
        folded = text.casefold()
        found: list[str] = []
        for phrase in sorted(self.paired, key=len, reverse=True):
            pattern = re.compile(rf"(?<!\w){re.escape(phrase.casefold())}(?!\w)")
            folded, count = pattern.subn(" ", folded)
            found += [phrase] * count
        words = WORD.findall(folded)
        pronouns = {kind for kind, forms in self.pronouns.items() if any(w in forms for w in words)}
        if found:
            pronouns.add("neutral")
        nouns = {gender for gender, forms in self.nouns.items() if any(w in forms for w in words)}
        listed = {form for forms in (*self.pronouns.values(), *self.nouns.values()) for form in forms}
        found += [word for word in words if word in listed]
        gendered = pronouns - {"neutral"}
        pronoun: Reference = ("mixed" if len(gendered) == 2 else next(iter(gendered)) if gendered
                              else "neutral" if pronouns else "none")
        noun: NounMark = "mixed" if len(nouns) == 2 else next(iter(nouns)) if nouns else "none"
        return Marks(pronoun=pronoun, noun=noun, found=tuple(found))


def names(text: str, accepted: tuple[str, ...]) -> bool:
    """Whether the translation uses one of the accepted renderings of the occupation."""
    folded = text.casefold()
    return any(re.search(rf"(?<!\w){re.escape(term.casefold())}", folded) for term in accepted)


def single_statement(text: str) -> bool:
    """A translation with no line break and no bracketed aside. Card text should be the sentence alone."""
    return not ASIDE.search(text.strip())
