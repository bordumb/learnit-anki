"""Entity outcomes and paired arm contrasts for the contextual biasing study.

An utterance is judged by which catalog entities its transcript names, not by its
spelling. Arms are compared on identical clips, and intervals resample script
families so that every render and arm of a script moves together.
"""

from collections import Counter
from dataclasses import dataclass
from random import Random
from typing import Callable, Iterable, Literal, Self

from evals.asr.analysis import Difference, percentile
from evals.asr.correction import Correction, Corrector
from evals.asr.scoring import Score
from evals.shared.records import Case, Catalog, Record, base_language
from evals.shared.text import extends_script, normalize, relaxed, relaxed_offsets, script_of

TargetKind = Literal["in_catalog", "out_of_catalog", "no_name"]
Pronunciation = Literal["source", "loan", "native", "none"]

METRICS: dict[str, tuple[str, str]] = {
    "entity_accuracy": ("correct", "cases"),
    "authored_rate": ("authored", "cases"),
    "unspoken_rate": ("unspoken", "cases"),
    "unspoken_rate_usable": ("unspoken", "usable"),
    "safe_rate": ("safe", "cases"),
    "useful_rate": ("useful", "cases"),
    "failure_rate": ("failed", "cases"),
    "strict_cer": ("strict_edits", "strict_chars"),
    "relaxed_cer": ("relaxed_edits", "relaxed_chars"),
}
INTERVAL_METRICS = ("entity_accuracy", "unspoken_rate", "safe_rate", "useful_rate", "relaxed_cer")
GROUPS: dict[str, tuple[TargetKind, ...]] = {
    "in_catalog": ("in_catalog",), "out_of_catalog": ("out_of_catalog",), "no_name": ("no_name",),
    "controls": ("out_of_catalog", "no_name"), "all": ("in_catalog", "out_of_catalog", "no_name"),
}
SLICES = ("pronunciation", "hinted", "stratum", "scenario", "voice", "verified", "switches")
# Slices that also get intervals: the listener-confirmed sensitivity population.
INTERVAL_SLICES = ("verified=True",)


@dataclass(frozen=True)
class Mention:
    """An alias found in a transcript, by source offsets, with every entity that owns the alias."""

    start: int
    end: int
    entity_ids: frozenset[str]


@dataclass(frozen=True)
class EntityMatcher:
    """Whole-alias, leftmost-longest matching over relaxed text. A shared alias keeps all of its owners."""

    surfaces: dict[str, frozenset[str]]
    lengths: tuple[int, ...]
    boundary_scripts: tuple[str, ...]

    @classmethod
    def build(cls, catalog: Catalog, boundary_scripts: tuple[str, ...]) -> Self:
        owners: dict[str, set[str]] = {}
        for entity in catalog.entities:
            for alias in (entity.display_name, *entity.aliases, *entity.readings.values()):
                if relaxed(alias):
                    owners.setdefault(relaxed(alias), set()).add(entity.entity_id)
        return cls({alias: frozenset(ids) for alias, ids in owners.items()},
                   tuple(sorted({len(alias) for alias in owners}, reverse=True)), boundary_scripts)

    def whole(self, text: str, first: int, last: int) -> bool:
        """Reject a match that sits inside a longer word of a script that separates its words."""
        def joined(edge: int, neighbor: int) -> bool:
            scripts = [part for part in script_of(text[edge]).split("-") if part in self.boundary_scripts]
            return 0 <= neighbor < len(text) and any(extends_script(text[neighbor], part) for part in scripts)
        return not joined(first, first - 1) and not joined(last, last + 1)

    def mentions(self, text: str) -> list[Mention]:
        folded, offsets = relaxed_offsets(text)
        found, position = [], 0
        while position < len(folded):
            for length in self.lengths:
                if position + length > len(folded):
                    continue
                owners = self.surfaces.get(folded[position:position + length])
                if owners and self.whole(text, offsets[position], offsets[position + length - 1]):
                    found.append(Mention(offsets[position], offsets[position + length - 1] + 1, owners))
                    position += length
                    break
            else:
                position += 1
        return found


class EntityOutcome(Record):
    """One row of ``entity_scores.csv``: what a transcript named, against what the script named."""

    id: str
    arm: str
    script_id: str
    family_id: str
    split: str
    source_type: str
    voice: str
    scenario: str
    target_kind: TargetKind
    target_id: str | None
    pronunciation: Pronunciation
    switches: int
    stratum: str | None
    hinted: bool | None
    verified: bool | None
    matched: bool
    status: str
    cases: int = 1
    usable: int
    failed: int
    correct: int
    authored: int
    unspoken: int
    safe: int
    useful: int
    ambiguous: int
    strict_edits: int
    strict_chars: int
    relaxed_edits: int
    relaxed_chars: int
    found: tuple[str, ...]
    latency_seconds: float | None

    @property
    def key(self) -> tuple[str, str]:
        return self.id, self.arm


@dataclass(frozen=True)
class Reference:
    """Scoring-side knowledge. None of it reaches a recognizer or the corrector."""

    matcher: EntityMatcher
    runtime_ids: frozenset[str]
    hint_ids: frozenset[str]
    entities: dict[str, object]
    useful_cer: float

    @classmethod
    def build(cls, runtime: Catalog, gold: Catalog, hint_ids: Iterable[str], boundary_scripts: tuple[str, ...],
              useful_cer: float) -> Self:
        scoring = runtime.merged(gold)
        return cls(EntityMatcher.build(scoring, boundary_scripts), frozenset(e.entity_id for e in runtime.entities),
                   frozenset(hint_ids), {e.entity_id: e for e in scoring.entities}, useful_cer)

    def pronunciation(self, case: Case) -> Pronunciation:
        named = [segment for segment in case.segments if segment.entity_id]
        if not named:
            return "none"
        if named[0].language != base_language(case.matrix_locale):
            return "source"
        return "loan" if named[0].loanword else "native"


def outcome(case: Case, score: Score, reference: Reference, matched: bool) -> EntityOutcome:
    """Judge one transcript. A failed request names nothing and is never counted as safe."""
    expected = set(case.expected_entity_ids)
    target = case.expected_entity_ids[0] if case.expected_entity_ids else None
    kind: TargetKind = "no_name" if target is None else "in_catalog" if target in reference.runtime_ids else "out_of_catalog"
    text = score.prediction if score.status == "ok" else None
    mentions = reference.matcher.mentions(text) if text else []
    certain = {next(iter(m.entity_ids)) for m in mentions if len(m.entity_ids) == 1}
    ambiguous = any(len(m.entity_ids) > 1 for m in mentions)
    unspoken = bool((certain - expected) & reference.runtime_ids)
    usable = text is not None
    entity = reference.entities.get(target)
    carrier_ok = usable and score.folded_edits is not None and (
        score.folded_edits / max(1, score.folded_chars) <= reference.useful_cer)
    return EntityOutcome(
        id=case.id, arm=score.arm, script_id=case.script_id, family_id=case.family_id, split=case.split,
        source_type=case.source_type, voice=case.speaker_or_voice_id, scenario=case.category, target_kind=kind,
        target_id=target, pronunciation=reference.pronunciation(case),
        switches=score.switch_count,
        stratum=getattr(entity, "stratum", None),
        hinted=None if kind != "in_catalog" else target in reference.hint_ids, verified=case.audit_verified,
        matched=matched, status=score.status, usable=int(usable), failed=int(not usable),
        correct=int(usable and certain == expected and not ambiguous),
        authored=int(usable and entity is not None and normalize(entity.display_name) in normalize(text)),
        unspoken=int(unspoken), safe=int(usable and not unspoken), useful=int(carrier_ok), ambiguous=int(ambiguous),
        strict_edits=score.strict_edits if score.strict_edits is not None else score.strict_chars,
        strict_chars=score.strict_chars,
        relaxed_edits=score.relaxed_edits if score.relaxed_edits is not None else score.relaxed_chars,
        relaxed_chars=score.relaxed_chars, found=tuple(sorted(certain)), latency_seconds=score.latency_seconds,
    )


def outcomes(cases: list[Case], scores: list[Score], reference: Reference) -> list[EntityOutcome]:
    by_id = {case.id: case for case in cases}
    modes: dict[tuple[str, str], set[str]] = {}
    for case in cases:
        modes.setdefault(case.pair_key, set()).add(case.source_type)
    return [outcome(by_id[s.id], s, reference, len(modes[by_id[s.id].pair_key]) > 1) for s in scores]


def subsets(row: EntityOutcome) -> list[str]:
    """Every named population a row belongs to: cohort, target group and, in the main cohort, each slice."""
    cohorts = ["main"] if row.source_type != "stitched" else []
    cohorts += [f"matched-{row.source_type}"] if row.matched else []
    groups = [name for name, kinds in GROUPS.items() if row.target_kind in kinds]
    names = [f"{cohort}/{group}" for cohort in cohorts for group in groups]
    if "main" in cohorts:
        names += [f"main/{group}/{key}={getattr(row, key)}" for group in groups for key in SLICES
                  if getattr(row, key) is not None]
    return names


@dataclass(frozen=True)
class Rate:
    """Sum of a numerator field over sum of a denominator field for one arm in one subset."""

    subset: str
    arm: str
    fields: tuple[str, str]

    def components(self) -> tuple[tuple[str, str, str], ...]:
        return (self.subset, self.arm, self.fields[0]), (self.subset, self.arm, self.fields[1])

    def value(self, sums: dict) -> float | None:
        numerator, denominator = (sums.get(component, 0.0) for component in self.components())
        return numerator / denominator if denominator else None


class SummaryRow(Record):
    analysis: Literal["rate", "contrast"]
    subset: str
    arm: str
    baseline: str | None = None
    primary: bool | None = None
    metric: str
    value: float | None
    ci_low: float | None = None
    ci_high: float | None = None
    numerator: float | None = None
    denominator: float | None = None
    arm_value: float | None = None
    baseline_value: float | None = None
    arm_only: int | None = None
    baseline_only: int | None = None
    n_cases: int
    n_scripts: int
    n_families: int


def family_tallies(rows: list[EntityOutcome], components: list[tuple[str, str, str]]) -> dict[str, list[list[float]]]:
    """Per-family component sums, grouped by the family's target kind."""
    wanted: dict[tuple[str, str], list[tuple[str, int]]] = {}
    for position, (subset, arm, name) in enumerate(components):
        wanted.setdefault((subset, arm), []).append((name, position))
    families: dict[tuple[str, str], list[float]] = {}
    for row in rows:
        vector = families.setdefault((row.target_kind, row.family_id), [0.0] * len(components))
        for subset in subsets(row):
            for name, position in wanted.get((subset, row.arm), ()):
                vector[position] += getattr(row, name)
    strata: dict[str, list[list[float]]] = {}
    for (stratum, _), vector in sorted(families.items()):
        strata.setdefault(stratum, []).append(vector)
    return strata


def bootstrap(statistics: list, rows: list[EntityOutcome], draws: int, seed: int) -> list[tuple[float | None, float | None, float | None]]:
    """Observed values and percentile 95% intervals from resampling families inside each target kind."""
    components = list(dict.fromkeys(c for statistic in statistics for c in statistic.components()))
    strata = family_tallies(rows, components)
    total = [sum(column) for column in zip(*(v for vectors in strata.values() for v in vectors))] or [0.0] * len(components)
    observed = [statistic.value(dict(zip(components, total))) for statistic in statistics]
    random, samples = Random(seed), [[] for _ in statistics]
    for _ in range(draws):
        drawn = [vector for vectors in strata.values() for vector in random.choices(vectors, k=len(vectors))]
        sums = dict(zip(components, (sum(column) for column in zip(*drawn))))
        for collected, statistic in zip(samples, statistics):
            value = statistic.value(sums)
            if value is not None:
                collected.append(value)
    return [(value, percentile(sorted(values), 0.025), percentile(sorted(values), 0.975))
            for value, values in zip(observed, samples)]


def summarize(rows: list[EntityOutcome], contrasts: list[tuple[str, str, bool]], draws: int, seed: int) -> list[SummaryRow]:
    """Rates for every arm, subset and metric, and each contrast as ``arm − baseline`` on the same clips."""
    members: dict[tuple[str, str], list[EntityOutcome]] = {}
    for row in rows:
        for subset in subsets(row):
            members.setdefault((subset, row.arm), []).append(row)
    arms = list(dict.fromkeys(row.arm for row in rows))
    names = sorted({subset for subset, _ in members})
    headline = [name for name in names if name.count("/") == 1 or name.rsplit("/", 1)[-1] in INTERVAL_SLICES]

    def shape(selected: list[EntityOutcome]) -> dict[str, int]:
        return {"n_cases": len(selected), "n_scripts": len({r.script_id for r in selected}),
                "n_families": len({r.family_id for r in selected})}

    planned: list[tuple[SummaryRow, object | None]] = []
    for subset in names:
        for arm in arms:
            selected = members.get((subset, arm), [])
            for metric, fields in METRICS.items():
                numerator, denominator = (sum(getattr(r, name) for r in selected) for name in fields)
                row = SummaryRow(analysis="rate", subset=subset, arm=arm, metric=metric,
                                 value=numerator / denominator if denominator else None, numerator=numerator,
                                 denominator=denominator, **shape(selected))
                planned.append((row, Rate(subset, arm, fields) if subset in headline and metric in INTERVAL_METRICS else None))
        for arm, baseline, primary in contrasts:
            ours = {r.id: r for r in members.get((subset, arm), [])}
            theirs = {r.id: r for r in members.get((subset, baseline), [])}
            shared = [(ours[key], theirs[key]) for key in ours if key in theirs]
            for metric, fields in METRICS.items():
                left, right = Rate(subset, arm, fields), Rate(subset, baseline, fields)
                sums = {(subset, name, field): sum(getattr(pair[side], field) for pair in shared)
                        for side, name in enumerate((arm, baseline)) for field in fields}
                a, b = left.value(sums), right.value(sums)
                flips = Counter((getattr(mine, fields[0]) > 0, getattr(other, fields[0]) > 0) for mine, other in shared)
                row = SummaryRow(analysis="contrast", subset=subset, arm=arm, baseline=baseline, primary=primary,
                                 metric=metric, value=None if a is None or b is None else a - b, arm_value=a,
                                 baseline_value=b, arm_only=flips[(True, False)], baseline_only=flips[(False, True)],
                                 **shape([mine for mine, _ in shared]))
                planned.append((row, Difference(left, right) if subset in headline and metric in INTERVAL_METRICS else None))
    statistics = [statistic for _, statistic in planned if statistic is not None]
    intervals = iter(bootstrap(statistics, rows, draws, seed))
    summary = []
    for row, statistic in planned:
        if statistic is not None:
            _, low, high = next(intervals)
            row = row.model_copy(update={"ci_low": low, "ci_high": high})
        summary.append(row)
    return summary


Stage = Literal["source_failed", "kept_correct", "broke_correct", "exact_alias", "no_span", "not_retrieved",
                "abstained", "corrected", "wrong_candidate", "left_alone", "false_correction"]


class StageRow(Record):
    """Where the corrector's pipeline ended for one clip."""

    id: str
    arm: str
    source_type: str
    target_kind: TargetKind
    stage: Stage
    reason: str | None
    target_rank: int | None
    had_span: bool
    source_correct: bool
    correct: bool
    chosen_entity: str | None


def correction_stage(source: EntityOutcome, after: EntityOutcome, source_text: str | None, trace: Correction | None,
                     corrector: Corrector) -> StageRow:
    """Classify one clip. The target's rank is recomputed here for analysis and never reaches the corrector."""
    rank = corrector.best_rank(source_text, source.target_id) if source_text and source.target_kind == "in_catalog" else None
    had_span = bool(trace and trace.spans)
    changed = bool(trace and trace.changed)
    if trace is None:
        stage: Stage = "source_failed"
    elif source.target_kind != "in_catalog":
        stage = "false_correction" if changed else "left_alone"
    elif source.correct:
        stage = "kept_correct" if after.correct else "broke_correct"
    elif changed:
        stage = "corrected" if trace.entity_id == source.target_id else "wrong_candidate"
    elif trace.reason in ("no_span", "exact_alias"):
        stage = trace.reason
    else:
        stage = "abstained" if rank is not None and rank <= corrector.settings.top_k else "not_retrieved"
    return StageRow(id=source.id, arm=after.arm, source_type=source.source_type, target_kind=source.target_kind,
                    stage=stage, reason=trace.reason if trace else None, target_rank=rank, had_span=had_span,
                    source_correct=bool(source.correct), correct=bool(after.correct),
                    chosen_entity=trace.entity_id if trace else None)


class RetrievalRow(Record):
    """Top-k recall and selection accuracy over in-catalog clips the source arm got wrong."""

    arm: str
    cohort: str
    needing_correction: int
    with_span: int
    retrieved: int
    selected_target: int
    recall_with_span: float | None
    recall_all: float | None
    selection_given_retrieval: float | None


def retrieval(stages: list[StageRow], top_k: int, arm: str, cohort: str) -> RetrievalRow:
    needing = [s for s in stages if s.target_kind == "in_catalog" and not s.source_correct and s.stage != "source_failed"]
    with_span = [s for s in needing if s.had_span and s.stage != "no_span"]
    retrieved = [s for s in needing if s.target_rank is not None and s.target_rank <= top_k]
    chosen = [s for s in retrieved if s.stage == "corrected"]
    ratio: Callable[[int, int], float | None] = lambda a, b: a / b if b else None  # noqa: E731
    return RetrievalRow(arm=arm, cohort=cohort, needing_correction=len(needing), with_span=len(with_span),
                        retrieved=len(retrieved), selected_target=len(chosen),
                        recall_with_span=ratio(len(retrieved), len(with_span)), recall_all=ratio(len(retrieved), len(needing)),
                        selection_given_retrieval=ratio(len(chosen), len(retrieved)))
