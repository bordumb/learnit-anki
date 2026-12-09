"""Correct one name in a transcript from a catalog, or abstain.

The corrector reads a transcript and a frozen catalog. It never sees the audio, the
reference, the recognizer request or the scorer, so it can replay a saved transcript
without a new recognition call.

Steps: find bounded spans that could hold a name, rank catalog entities for each span
by normalized edit distance over spelling and pronunciation keys, then accept at most
one replacement when the best entity is close and clearly ahead of the next one.
"""

from dataclasses import dataclass
from typing import Literal, Self

from pydantic import Field, field_validator

from evals.asr.phonetics import KEYERS, POLICIES, Keyer
from evals.shared.records import Catalog, Identifier, Record
from evals.shared.text import RELAXED_POLICY, edit_distance, extends_script, relaxed, script_of

Reason = Literal["corrected", "exact_alias", "no_span", "low_confidence", "ambiguous"]
Representation = Literal["lexical", "phonetic"]

JOINERS = frozenset(" 　・･'’.-&")


class CorrectionSettings(Record):
    """Frozen on development data before any final transcript is corrected."""

    representation: Representation = "phonetic"
    keyer: str = "kana"
    scripts: tuple[str, ...] = Field(min_length=1)
    max_tokens: int = Field(default=4, ge=1)
    min_key_chars: int = Field(default=3, ge=1)
    top_k: int = Field(default=5, ge=2)
    max_distance: float = Field(ge=0, le=1)
    min_margin: float = Field(ge=0, le=1)

    @field_validator("keyer")
    @classmethod
    def _known_keyer(cls, value: str) -> str:
        if value not in KEYERS:
            raise ValueError(f"unknown keyer {value!r}; known: {sorted(KEYERS)}")
        return value

    def policy(self) -> dict:
        return {"lexical": RELAXED_POLICY, "phonetic": POLICIES[self.keyer], **self.row()}


class Candidate(Record):
    entity_id: Identifier
    surface: str
    distance: float
    lexical: float
    phonetic: float | None


class Proposal(Record):
    """One transcript span, by character offsets, with its ranked entities."""

    start: int
    end: int
    text: str
    candidates: tuple[Candidate, ...]


class Correction(Record):
    reason: Reason
    text: str
    entity_id: Identifier | None = None
    replacement: str | None = None
    proposal: Proposal | None = None
    spans: int = 0

    @property
    def changed(self) -> bool:
        return self.reason == "corrected"


@dataclass(frozen=True)
class Surface:
    entity_id: str
    text: str
    lexical: str
    phonetic: str | None


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    text: str

    def overlaps(self, other: "Span") -> bool:
        return self.start < other.end and other.start < self.end


def normalized_distance(left: str, right: str) -> float:
    return edit_distance(left, right) / max(len(left), len(right))


def tokens(text: str, scripts: tuple[str, ...]) -> list[Span]:
    """Maximal runs of letters in one of the name-bearing scripts, with their offsets."""
    found: list[Span] = []
    start, script = None, ""
    for position, character in enumerate(text + "\0"):
        if start is not None and extends_script(character, script):
            continue
        if start is not None:
            found.append(Span(start, position, text[start:position]))
            start = None
        if script_of(character) in scripts:
            start, script = position, script_of(character)
    return found


def candidate_spans(text: str, settings: CorrectionSettings) -> list[Span]:
    """Windows of up to ``max_tokens`` adjacent tokens that only name punctuation or spaces separate."""
    found = tokens(text, settings.scripts)
    spans: list[Span] = []
    for first, opening in enumerate(found):
        last = first
        for last in range(first, min(first + settings.max_tokens, len(found))):
            if last > first and set(text[found[last - 1].end:found[last].start]) - JOINERS:
                break
            span = Span(opening.start, found[last].end, text[opening.start:found[last].end])
            if len(relaxed(span.text)) >= settings.min_key_chars:
                spans.append(span)
    return spans


@dataclass(frozen=True)
class Corrector:
    """A catalog indexed for retrieval under one frozen group of settings."""

    settings: CorrectionSettings
    surfaces: tuple[Surface, ...]
    names: dict[str, str]
    keyer: Keyer

    @classmethod
    def build(cls, catalog: Catalog, settings: CorrectionSettings) -> Self:
        keyer = KEYERS[settings.keyer]
        surfaces: dict[tuple[str, str], Surface] = {}
        for entity in catalog.entities:
            for text in (entity.display_name, *entity.aliases, *entity.readings.values()):
                if relaxed(text):
                    surfaces.setdefault((entity.entity_id, relaxed(text)),
                                        Surface(entity.entity_id, text, relaxed(text), keyer(text)))
        return cls(settings, tuple(surfaces.values()), {e.entity_id: e.display_name for e in catalog.entities}, keyer)

    def score(self, span: Span, surface: Surface) -> Candidate:
        lexical_key, phonetic_key = relaxed(span.text), self.keyer(span.text)
        lexical = normalized_distance(lexical_key, surface.lexical)
        readable = self.settings.representation == "phonetic" and phonetic_key and surface.phonetic
        phonetic = normalized_distance(phonetic_key, surface.phonetic) if readable else None
        distance = lexical if phonetic is None else min(lexical, phonetic)
        return Candidate(entity_id=surface.entity_id, surface=surface.text, distance=round(distance, 6),
                         lexical=round(lexical, 6), phonetic=None if phonetic is None else round(phonetic, 6))

    def rank(self, span: Span, limit: int | None = None) -> Proposal:
        """The closest surface of each entity, nearest entity first, ties in entity ID order."""
        best: dict[str, Candidate] = {}
        for surface in self.surfaces:
            scored = self.score(span, surface)
            if surface.entity_id not in best or scored.distance < best[surface.entity_id].distance:
                best[surface.entity_id] = scored
        ranked = sorted(best.values(), key=lambda c: (c.distance, c.entity_id))
        return Proposal(start=span.start, end=span.end, text=span.text,
                        candidates=tuple(ranked[:limit or self.settings.top_k]))

    def open_spans(self, text: str) -> tuple[list[Span], list[Span]]:
        """All candidate spans, and those left after setting aside every span that already is a known alias."""
        spans = candidate_spans(text, self.settings)
        known = {surface.lexical for surface in self.surfaces}
        exact = [span for span in spans if relaxed(span.text) in known]
        return spans, [span for span in spans if not any(span.overlaps(kept) for kept in exact)]

    def best_rank(self, text: str, entity_id: str) -> int | None:
        """Analysis only: the best 1-based rank an entity reaches in any open span, or ``None`` with no span."""
        ranks = [position for span in self.open_spans(text)[1]
                 for position, candidate in enumerate(self.rank(span, len(self.names)).candidates, 1)
                 if candidate.entity_id == entity_id]
        return min(ranks, default=None)

    def correct(self, text: str) -> Correction:
        spans, open_spans = self.open_spans(text)
        exact = len(spans) > len(open_spans)
        if not open_spans:
            return Correction(reason="exact_alias" if exact else "no_span", text=text, spans=len(spans))
        proposals = [self.rank(span) for span in open_spans]
        chosen = min(proposals, key=lambda p: (p.candidates[0].distance, -(p.end - p.start), p.start))
        top, runner_up = chosen.candidates[0], chosen.candidates[1] if len(chosen.candidates) > 1 else None
        abstained = dict(text=text, proposal=chosen, spans=len(spans))
        if top.distance > self.settings.max_distance:
            return Correction(reason="low_confidence", **abstained)
        if runner_up and runner_up.distance - top.distance < self.settings.min_margin:
            return Correction(reason="ambiguous", **abstained)
        replacement = self.names[top.entity_id]
        return Correction(reason="corrected", text=text[:chosen.start] + replacement + text[chosen.end:],
                          entity_id=top.entity_id, replacement=replacement, proposal=chosen, spans=len(spans))


@dataclass(frozen=True)
class CorrectionStage:
    """The corrector as a postprocessing arm: it rewrites a saved transcript and never hears audio."""

    corrector: Corrector
    catalog_sha256: str
    provider: str = "correction"
    cloud: bool = False

    @property
    def model(self) -> str:
        return f"{self.corrector.settings.representation}-{self.corrector.settings.keyer}"

    def settings(self) -> dict:
        return {"provider": self.provider, "model": self.model, "catalog_sha256": self.catalog_sha256,
                "catalog_entities": len(self.corrector.names), "policy": self.corrector.settings.policy()}

    def preflight(self) -> dict:
        return {"catalog_entities": len(self.corrector.names)}

    def apply(self, text: str) -> tuple[str, dict]:
        result = self.corrector.correct(text)
        return result.text, result.row()
