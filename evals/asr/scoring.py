"""Score one recognizer output against one audited reference."""

from dataclasses import dataclass
from typing import Self

from evals.shared.records import Case, Catalog, Prediction, Record, Segment, Status
from evals.shared.text import edit_distance, edit_operations, locate_spans, normalize, relaxed, script_of, script_words

FAILED: tuple[Status, ...] = ("empty", "timeout", "provider_error")


@dataclass(frozen=True)
class EntityIndex:
    """Approved aliases after relaxed normalization. An alias shared by two entities resolves to neither."""

    aliases: dict[str, str]
    by_entity: dict[str, tuple[str, ...]]

    @classmethod
    def build(cls, catalog: Catalog) -> Self:
        owners: dict[str, set[str]] = {}
        for entity in catalog.entities:
            for alias in (entity.display_name, *entity.aliases, *entity.readings.values()):
                if relaxed(alias):
                    owners.setdefault(relaxed(alias), set()).add(entity.entity_id)
        aliases = {alias: next(iter(ids)) for alias, ids in owners.items() if len(ids) == 1}
        by_entity: dict[str, list[str]] = {}
        for alias, entity_id in aliases.items():
            by_entity.setdefault(entity_id, []).append(alias)
        return cls(aliases, {key: tuple(sorted(values, key=lambda a: (-len(a), a))) for key, values in by_entity.items()})

    def resolved(self, text: str, expected: tuple[str, ...]) -> frozenset[str]:
        """Expected entities with an unambiguous approved alias inside the text."""
        folded = relaxed(text)
        return frozenset(e for e in expected if any(alias in folded for alias in self.by_entity.get(e, ())))

    def fold(self, text: str, expected: tuple[str, ...]) -> str:
        """Relaxed text with each expected entity's aliases collapsed to one private-use character."""
        folded = relaxed(text)
        for number, entity_id in enumerate(sorted(expected)):
            for alias in self.by_entity.get(entity_id, ()):
                folded = folded.replace(alias, chr(0xE000 + number))
        return folded


class SpanErrors(Record):
    """Relaxed-alignment edits attributed to reference spans by language and to switch windows."""

    edits: dict[str, int]
    chars: dict[str, int]
    boundary_substitutions: int = 0
    boundary_deletions: int = 0
    boundary_insertions: int = 0
    boundary_chars: int = 0


def span_errors(reference: str, prediction: str, segments: tuple[Segment, ...], window: int) -> SpanErrors | None:
    """Attribute each edit to the reference span it falls in. ``None`` when spans cannot be located."""
    spans = locate_spans(reference, [segment.text for segment in segments], relaxed)
    if not segments or spans is None:
        return None
    target = relaxed(reference)
    owner = [""] * (len(target) + 1)
    for (start, end), segment in zip(spans, segments):
        for index in range(start, end):
            owner[index] = segment.language
    for index in range(len(owner)):
        owner[index] = owner[index] or (owner[index - 1] if index else segments[0].language)
    switches = [right_span[0] for right_span, left, right in zip(spans[1:], segments, segments[1:])
                if left.language != right.language]
    near = {index for point in switches for index in range(max(0, point - window), min(len(target), point + window))}
    languages = dict.fromkeys(segment.language for segment in segments)
    edits = dict.fromkeys(languages, 0)
    boundary = {"sub": 0, "del": 0, "ins": 0}
    for operation, index in edit_operations(target, relaxed(prediction)):
        edits[owner[index]] += 1
        if index in near or (operation == "ins" and index - 1 in near):
            boundary[operation] += 1
    return SpanErrors(
        edits=edits, chars={language: owner[:-1].count(language) for language in languages},
        boundary_substitutions=boundary["sub"], boundary_deletions=boundary["del"],
        boundary_insertions=boundary["ins"], boundary_chars=len(near),
    )


def word_tallies(reference: str, prediction: str | None, word_scripts: dict[str, tuple[str, ...]]) -> tuple[dict[str, int], dict[str, int] | None]:
    """Reference word counts and word edits for each language that is scored by words."""
    words = {language: script_words(reference, scripts) for language, scripts in word_scripts.items()}
    counts = {language: len(tokens) for language, tokens in words.items()}
    if prediction is None:
        return counts, None
    return counts, {language: edit_distance(tokens, script_words(prediction, word_scripts[language]))
                    for language, tokens in words.items()}


def script_tallies(reference: str, prediction: str | None, word_scripts: dict[str, tuple[str, ...]]) -> tuple[dict[str, int], dict[str, int] | None]:
    """Reference characters in each scored language's scripts, and how many the transcript did not keep in them.

    A phrase written in another script, such as a loanword transliteration, loses
    its characters here even when the words were recognized.
    """
    def written(text: str, scripts: tuple[str, ...]) -> int:
        return sum(script_of(character) in scripts for character in relaxed(text))

    chars = {language: written(reference, scripts) for language, scripts in word_scripts.items()}
    if prediction is None:
        return chars, None
    return chars, {language: max(0, total - written(prediction, word_scripts[language])) for language, total in chars.items()}


class Score(Record):
    """One row of ``scores.csv``: a case, an arm, and every numerator and denominator."""

    id: str
    arm: str
    script_id: str
    family_id: str
    split: str
    language_set: str
    source_type: str
    voice: str
    category: str
    matrix_locale: str
    switch_count: int
    audit_verified: bool | None
    status: Status
    scored: bool
    strict_edits: int | None = None
    strict_chars: int
    operational_strict_edits: int | None = None
    relaxed_edits: int | None = None
    relaxed_chars: int
    folded_edits: int | None = None
    folded_chars: int
    inexact_strict: int | None = None
    inexact_relaxed: int | None = None
    word_edits: dict[str, int] | None = None
    words: dict[str, int]
    script_lost: dict[str, int] | None = None
    script_chars: dict[str, int]
    entities_expected: int
    entities_missed: int | None = None
    entities_not_authored_form: int | None = None
    span_edits: dict[str, int] | None = None
    span_chars: dict[str, int] | None = None
    boundary_edits: int | None = None
    boundary_chars: int | None = None
    boundary_substitutions: int | None = None
    boundary_deletions: int | None = None
    boundary_insertions: int | None = None
    latency_seconds: float | None = None
    audio_duration_ms: float
    cold: bool = False
    detected_language: str | None = None
    input_sha256: str
    prediction_sha256: str | None = None
    reference: str
    prediction: str | None = None

    @property
    def pair_key(self) -> tuple[str, str]:
        return self.script_id, self.voice


def score_case(case: Case, result: Prediction, entities: EntityIndex, window: int,
               word_scripts: dict[str, tuple[str, ...]]) -> Score:
    """Score a terminal row. Failed calls keep their denominators and score as an empty transcript."""
    reference = normalize(case.reference)
    folded_reference = entities.fold(case.reference, case.expected_entity_ids)
    switch_count = sum(a.language != b.language for a, b in zip(case.segments, case.segments[1:]))
    text = result.prediction or "" if result.status == "ok" else None
    words, word_edits = word_tallies(case.reference, text, word_scripts)
    script_chars, script_lost = script_tallies(case.reference, text, word_scripts)
    base = dict(
        id=case.id, arm=result.arm, script_id=case.script_id, family_id=case.family_id, split=case.split,
        language_set=case.language_set, source_type=case.source_type, voice=case.speaker_or_voice_id,
        category=case.category, matrix_locale=case.matrix_locale, switch_count=switch_count,
        audit_verified=case.audit_verified, status=result.status, scored=result.status == "ok",
        strict_chars=len(reference), relaxed_chars=len(relaxed(case.reference)), folded_chars=len(folded_reference),
        words=words, script_chars=script_chars, entities_expected=len(case.expected_entity_ids),
        latency_seconds=result.latency_seconds, audio_duration_ms=case.duration_ms, cold=result.cold,
        detected_language=result.detected_language, input_sha256=result.input_sha256,
        prediction_sha256=result.prediction_sha256, reference=case.reference, prediction=result.prediction,
    )
    if text is None:
        return Score(**base, operational_strict_edits=len(reference) if result.status in FAILED else None)
    strict_edits = edit_distance(reference, normalize(text))
    spans = span_errors(case.reference, text, case.segments, window)
    authored = sum(normalize(segment.text) in normalize(text) for segment in case.segments if segment.entity_id)
    return Score(
        **base, strict_edits=strict_edits, operational_strict_edits=strict_edits,
        relaxed_edits=edit_distance(relaxed(case.reference), relaxed(text)),
        folded_edits=edit_distance(folded_reference, entities.fold(text, case.expected_entity_ids)),
        inexact_strict=int(reference != normalize(text)),
        inexact_relaxed=int(relaxed(case.reference) != relaxed(text)),
        word_edits=word_edits, script_lost=script_lost,
        entities_missed=len(case.expected_entity_ids) - len(entities.resolved(text, case.expected_entity_ids)),
        entities_not_authored_form=len(case.expected_entity_ids) - authored,
        **({} if spans is None else dict(
            span_edits=spans.edits, span_chars=spans.chars,
            boundary_edits=spans.boundary_substitutions + spans.boundary_deletions + spans.boundary_insertions,
            boundary_chars=spans.boundary_chars, boundary_substitutions=spans.boundary_substitutions,
            boundary_deletions=spans.boundary_deletions, boundary_insertions=spans.boundary_insertions,
        )),
    )
