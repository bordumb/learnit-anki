"""Paired contrasts, engine contrasts and a stratified family bootstrap over scored cases.

Every reported rate is a ratio of sums over cases, so one tally per script family
is enough to recompute any statistic for a bootstrap draw.
"""

from dataclasses import dataclass
from math import ceil
from random import Random
from typing import Callable, Iterable

from evals.asr.scoring import Score
from evals.shared.records import Record

BASE_METRICS: dict[str, tuple[str, str]] = {
    "strict_cer": ("strict_edits", "strict_chars"),
    "relaxed_cer": ("relaxed_edits", "relaxed_chars"),
    "alias_folded_cer": ("folded_edits", "folded_chars"),
    "entity_error_rate": ("entities_missed", "entities_expected"),
    "entity_not_authored_rate": ("entities_not_authored_form", "entities_expected"),
    "inexact_rate": ("inexact_relaxed", "cases"),
    "boundary_error_rate": ("boundary_edits", "boundary_chars"),
}
OPERATIONAL = ("operational_strict_edits", "strict_chars")
HEADLINE = ("strict_cer", "relaxed_cer", "entity_error_rate")
INTERVALS = (*HEADLINE, "alias_folded_cer", "entity_not_authored_rate")
PAIR = ("whole", "stitched")

Component = tuple[str, str, str, str, str]  # population, arm, source type, language set, field
Sums = dict[Component, float]


def field(score: Score, name: str) -> float:
    """Read a numeric field. ``span_edits.ja`` reads one language from a per-language tally."""
    if name == "cases":
        return 1.0
    head, _, key = name.partition(".")
    value = getattr(score, head)
    return float((value or {}).get(key, 0) if key else value or 0)


def metrics_for(scores: list[Score]) -> tuple[dict[str, tuple[str, str]], tuple[str, ...]]:
    """All metrics for this run and the subset that gets intervals.

    Per-language span and word metrics are derived from the languages present in
    the scored data, so a new language pair needs no change here.
    """
    span_languages = sorted({language for score in scores for language in score.span_chars or {}})
    word_languages = sorted({language for score in scores for language in score.words})
    per_language = {
        **{f"span_cer.{language}": (f"span_edits.{language}", f"span_chars.{language}") for language in span_languages},
        **{f"wer.{language}": (f"word_edits.{language}", f"words.{language}") for language in word_languages},
        **{f"script_loss.{language}": (f"script_lost.{language}", f"script_chars.{language}") for language in word_languages},
    }
    return {**BASE_METRICS, **per_language}, (*INTERVALS, *per_language)


@dataclass(frozen=True)
class Ratio:
    """Sum of a numerator field over sum of a denominator field within one cell."""

    population: str
    arm: str
    source_type: str
    language_set: str
    fields: tuple[str, str]

    def components(self) -> tuple[Component, Component]:
        cell = (self.population, self.arm, self.source_type, self.language_set)
        return (*cell, self.fields[0]), (*cell, self.fields[1])

    def value(self, sums: Sums) -> float | None:
        numerator, denominator = (sums.get(component, 0.0) for component in self.components())
        return numerator / denominator if denominator else None


@dataclass(frozen=True)
class Difference:
    """``left − right``. Nesting two differences gives an interaction."""

    left: "Ratio | Difference"
    right: "Ratio | Difference"

    def components(self) -> tuple[Component, ...]:
        return (*self.left.components(), *self.right.components())

    def value(self, sums: Sums) -> float | None:
        left, right = self.left.value(sums), self.right.value(sums)
        return None if left is None or right is None else left - right


Statistic = Ratio | Difference


class SummaryRow(Record):
    """One line of ``summary.csv``. Rates are proportions, differences are in the same units."""

    analysis: str
    population: str
    language_set: str
    slice: str = "all"
    arm: str
    arm_b: str | None = None
    source_type: str
    metric: str
    value: float | None
    ci_low: float | None = None
    ci_high: float | None = None
    numerator: float | None = None
    denominator: float | None = None
    whole: float | None = None
    stitched: float | None = None
    n_cases: int | None = None
    n_units: int | None = None
    n_families: int | None = None
    stitched_better: int | None = None
    stitched_worse: int | None = None
    tied: int | None = None
    exact_fixed: int | None = None
    exact_regressed: int | None = None


class StatusRow(Record):
    arm: str
    status: str
    cases: int
    planned: int


class LatencyRow(Record):
    arm: str
    sample: str
    calls: int
    p50_seconds: float | None
    p95_seconds: float | None
    mean_seconds: float | None
    audio_seconds: float
    clip_time_ratio: float | None


class ExampleRow(Record):
    example: int
    selection_rule: str
    script_id: str
    voice: str
    language_set: str
    arm: str
    source_type: str
    case_id: str
    reference: str
    prediction: str | None
    strict_cer: float | None
    relaxed_cer: float | None
    entities_missed: int | None
    input_sha256: str


def compared_arms(scores: list[Score]) -> list[str]:
    """Arms that could receive at least one clip. An arm barred from a whole cohort is reported, not compared."""
    return sorted({score.arm for score in scores if score.status != "ineligible"})


@dataclass(frozen=True)
class Populations:
    """Named case sets. A unit is one script read by one voice, across source types and arms."""

    rows: dict[str, tuple[Score, ...]]

    @classmethod
    def build(cls, scores: list[Score]) -> "Populations":
        arms = compared_arms(scores)
        sources = sorted({score.source_type for score in scores})
        units: dict[tuple[str, str], list[Score]] = {}
        for score in scores:
            if score.arm in arms:
                units.setdefault(score.pair_key, []).append(score)
        complete = [rows for rows in units.values()
                    if {(r.arm, r.source_type) for r in rows} == {(a, s) for a in arms for s in sources}]
        common = [rows for rows in complete if all(r.scored for r in rows)]
        return cls({
            "planned": tuple(r for rows in complete if all(r.operational_strict_edits is not None for r in rows) for r in rows),
            "common": tuple(r for rows in common for r in rows),
            "verified": tuple(r for rows in common if all(r.audit_verified for r in rows) for r in rows),
        })

    def select(self, population: str, **equals) -> list[Score]:
        return [r for r in self.rows[population] if all(getattr(r, key) == value for key, value in equals.items())]

    def tallies(self, components: Iterable[Component]) -> dict[str, list[list[float]]]:
        """Per-family component sums, grouped by the family's language-set stratum."""
        index = {component: position for position, component in enumerate(dict.fromkeys(components))}
        families: dict[tuple[str, str], list[float]] = {}
        for population, rows in self.rows.items():
            for row in rows:
                vector = families.setdefault((row.language_set, row.family_id), [0.0] * len(index))
                for (pop, arm, source, language_set, name), position in index.items():
                    if (pop, arm, source, language_set) == (population, row.arm, row.source_type, row.language_set):
                        vector[position] += field(row, name)
        strata: dict[str, list[list[float]]] = {}
        for (stratum, _), vector in sorted(families.items()):
            strata.setdefault(stratum, []).append(vector)
        return strata


def percentile(ordered: list[float], fraction: float) -> float | None:
    """Nearest-rank percentile of sorted values."""
    return ordered[max(0, ceil(fraction * len(ordered)) - 1)] if ordered else None


def bootstrap(statistics: list[Statistic], populations: Populations, draws: int, seed: int) -> list[tuple[float | None, float | None]]:
    """Percentile 95% intervals from resampling families with replacement inside each stratum."""
    components = list(dict.fromkeys(c for statistic in statistics for c in statistic.components()))
    strata = populations.tallies(components)
    random = Random(seed)
    samples: list[list[float]] = [[] for _ in statistics]
    for _ in range(draws):
        total = [0.0] * len(components)
        for vectors in strata.values():
            for vector in random.choices(vectors, k=len(vectors)):
                total = [a + b for a, b in zip(total, vector)]
        sums = dict(zip(components, total))
        for collected, statistic in zip(samples, statistics):
            value = statistic.value(sums)
            if value is not None:
                collected.append(value)
    return [(percentile(sorted(values), 0.025), percentile(sorted(values), 0.975)) for values in samples]


def observed(populations: Populations, statistic: Statistic) -> float | None:
    sums: Sums = {}
    for component in statistic.components():
        population, arm, source, language_set, name = component
        sums[component] = sum(field(row, name) for row in populations.select(
            population, arm=arm, source_type=source, language_set=language_set))
    return statistic.value(sums)


def rate(rows: list[Score], fields: tuple[str, str]) -> tuple[float | None, float, float]:
    numerator = sum(field(row, fields[0]) for row in rows)
    denominator = sum(field(row, fields[1]) for row in rows)
    return (numerator / denominator if denominator else None), numerator, denominator


def pair_counts(rows: list[Score], fields: tuple[str, str]) -> dict[str, int]:
    """Compare each unit's stitched render with its whole render on one metric."""
    units: dict[tuple[str, str], dict[str, Score]] = {}
    for row in rows:
        units.setdefault(row.pair_key, {})[row.source_type] = row
    counts = dict(stitched_better=0, stitched_worse=0, tied=0, exact_fixed=0, exact_regressed=0)
    for unit in units.values():
        whole, stitched = (rate([unit[source]], fields)[0] for source in PAIR)
        if whole is None or stitched is None:
            continue
        counts["stitched_better" if stitched < whole else "stitched_worse" if stitched > whole else "tied"] += 1
        counts["exact_fixed"] += int(whole > 0 and stitched == 0)
        counts["exact_regressed"] += int(whole == 0 and stitched > 0)
    return counts


def shape(rows: list[Score]) -> dict[str, int]:
    return {"n_cases": len(rows), "n_units": len({r.pair_key for r in rows}), "n_families": len({r.family_id for r in rows})}


# Case attributes that get the full paired analysis, with intervals, inside each of their levels.
STRATIFIED_SLICES = {"frame": "matrix_locale"}
# Case attributes reported as descriptive paired counts only.
DESCRIPTIVE_SLICES = {"voice": "voice", "scenario": "category", "switches": "switch_count"}


def within_levels(scores: list[Score], primary: tuple[str, str], draws: int, seed: int) -> list[SummaryRow]:
    """Repeat the paired analysis of mixed scripts inside each level of the stratified slices."""
    mixed = [score for score in scores if score.language_set == "mixed"]
    rows = []
    for name, key in STRATIFIED_SLICES.items():
        for level in sorted({getattr(score, key) for score in mixed}, key=str):
            subset = [score for score in mixed if getattr(score, key) == level]
            rows += [row.model_copy(update={"slice": f"{name}={level}"})
                     for row in summarize(subset, primary, draws, seed, slices=False) if row.population == "common"]
    return rows


def summarize(scores: list[Score], primary: tuple[str, str], draws: int, seed: int, slices: bool = True) -> list[SummaryRow]:
    """Rates by source, stitched-minus-whole deltas, engine contrasts and their interaction."""
    populations = Populations.build(scores)
    arms = compared_arms(scores)
    sources = sorted({score.source_type for score in scores})
    language_sets = sorted({score.language_set for score in scores})
    paired = set(PAIR) <= set(sources)
    metrics, interval_metrics = metrics_for(scores)
    pending: list[tuple[SummaryRow, Statistic | None]] = []

    def add(row: SummaryRow, statistic: Statistic | None = None) -> None:
        pending.append((row, statistic))

    for population in ("common", "verified"):
        for language_set in language_sets:
            for arm in arms:
                cell = dict(arm=arm, language_set=language_set)
                for metric, fields in metrics.items():
                    interval = metric in interval_metrics
                    ratios = {s: Ratio(population, arm, s, language_set, fields) for s in sources}
                    for source in sources:
                        rows = populations.select(population, source_type=source, **cell)
                        value, numerator, denominator = rate(rows, fields)
                        add(SummaryRow(analysis="rate", population=population, language_set=language_set, arm=arm,
                                       source_type=source, metric=metric, value=value, numerator=numerator,
                                       denominator=denominator, **shape(rows)), ratios[source] if interval else None)
                    if paired:
                        rows = [r for r in populations.select(population, **cell) if r.source_type in PAIR]
                        delta = Difference(ratios["stitched"], ratios["whole"])
                        add(SummaryRow(analysis="paired_delta", population=population, language_set=language_set,
                                       arm=arm, source_type="stitched-minus-whole", metric=metric,
                                       value=observed(populations, delta), whole=observed(populations, ratios["whole"]),
                                       stitched=observed(populations, ratios["stitched"]), **shape(rows),
                                       **pair_counts(rows, fields)), delta if interval else None)
            for metric in HEADLINE if set(primary) <= set(arms) else ():
                first, second = (
                    {s: Ratio(population, arm, s, language_set, metrics[metric]) for s in sources} for arm in primary)
                rows = [r for r in populations.select(population, language_set=language_set) if r.arm in primary]
                for source in sources:
                    gap = Difference(first[source], second[source])
                    add(SummaryRow(analysis="engine_contrast", population=population, language_set=language_set,
                                   arm=primary[0], arm_b=primary[1], source_type=source, metric=metric,
                                   value=observed(populations, gap),
                                   **shape([r for r in rows if r.source_type == source])), gap)
                if paired:
                    interaction = Difference(Difference(first["stitched"], second["stitched"]),
                                             Difference(first["whole"], second["whole"]))
                    add(SummaryRow(analysis="engine_by_source_interaction", population=population,
                                   language_set=language_set, arm=primary[0], arm_b=primary[1],
                                   source_type="stitched-minus-whole", metric=metric,
                                   value=observed(populations, interaction), **shape(rows)), interaction)
    for language_set in language_sets:
        for arm in arms:
            for source in sources:
                rows = populations.select("planned", arm=arm, language_set=language_set, source_type=source)
                value, numerator, denominator = rate(rows, OPERATIONAL)
                add(SummaryRow(analysis="rate", population="planned", language_set=language_set, arm=arm,
                               source_type=source, metric="operational_strict_cer", value=value, numerator=numerator,
                               denominator=denominator, **shape(rows)),
                    Ratio("planned", arm, source, language_set, OPERATIONAL))
    if paired and slices:
        for name, key in DESCRIPTIVE_SLICES.items():
            for arm in arms:
                mixed = populations.select("common", arm=arm, language_set="mixed")
                for level in sorted({getattr(r, key) for r in mixed}, key=str):
                    rows = [r for r in mixed if getattr(r, key) == level]
                    for metric in HEADLINE:
                        whole, stitched = (rate([r for r in rows if r.source_type == s], metrics[metric])[0] for s in PAIR)
                        add(SummaryRow(
                            analysis="paired_delta", population="common", language_set="mixed", slice=f"{name}={level}",
                            arm=arm, source_type="stitched-minus-whole", metric=metric, whole=whole, stitched=stitched,
                            value=None if whole is None or stitched is None else stitched - whole,
                            **shape(rows), **pair_counts(rows, metrics[metric])))
    statistics = [statistic for _, statistic in pending if statistic is not None]
    intervals = iter(bootstrap(statistics, populations, draws, seed))
    summary = []
    for row, statistic in pending:
        low, high = next(intervals) if statistic is not None else (None, None)
        summary.append(row.model_copy(update={"ci_low": low, "ci_high": high}))
    return summary + (within_levels(scores, primary, draws, seed) if paired and slices else [])


def status_counts(scores: list[Score]) -> list[StatusRow]:
    rows = []
    for arm in sorted({score.arm for score in scores}):
        planned = [score for score in scores if score.arm == arm]
        for status in sorted({score.status for score in planned}):
            rows.append(StatusRow(arm=arm, status=status, cases=sum(s.status == status for s in planned), planned=len(planned)))
    return rows


def latency(scores: list[Score]) -> list[LatencyRow]:
    """Wall time at the recognizer boundary for calls that returned, split into cold and warm samples."""
    rows = []
    for arm in sorted({score.arm for score in scores}):
        timed = [s for s in scores if s.arm == arm and s.latency_seconds is not None and s.status in ("ok", "empty")]
        for sample, keep in (("all", lambda s: True), ("warm", lambda s: not s.cold), ("cold", lambda s: s.cold)):
            chosen: list[Score] = [s for s in timed if keep(s)]
            seconds = sorted(s.latency_seconds for s in chosen)
            audio = sum(s.audio_duration_ms for s in chosen) / 1000
            rows.append(LatencyRow(
                arm=arm, sample=sample, calls=len(chosen), p50_seconds=percentile(seconds, 0.5),
                p95_seconds=percentile(seconds, 0.95), mean_seconds=sum(seconds) / len(seconds) if seconds else None,
                audio_seconds=round(audio, 3), clip_time_ratio=sum(seconds) / audio if audio else None))
    return rows


def error_audit(scores: list[Score], size: int, seed: int) -> list[ExampleRow]:
    """Pick mixed units by a rule that ignores engine identity, then list every arm's output.

    Half are the units with the largest mean absolute stitched-minus-whole relaxed
    CER across arms. The rest are a seeded random draw from the remaining units.
    """
    mixed = Populations.build(scores).select("common", language_set="mixed")
    units: dict[tuple[str, str], list[Score]] = {}
    for row in mixed:
        units.setdefault(row.pair_key, []).append(row)
    cer: Callable[[Score], float] = lambda r: (r.relaxed_edits or 0) / r.relaxed_chars  # noqa: E731

    def swing(rows: list[Score]) -> float:
        by_arm: dict[str, dict[str, float]] = {}
        for row in rows:
            by_arm.setdefault(row.arm, {})[row.source_type] = cer(row)
        return sum(abs(v["stitched"] - v["whole"]) for v in by_arm.values()) / len(by_arm)

    ranked = sorted(units, key=lambda key: (-swing(units[key]), key))
    largest = ranked[:ceil(size / 2)]
    rest = ranked[len(largest):]
    sampled = sorted(Random(seed).sample(rest, min(size - len(largest), len(rest))))
    examples = []
    for number, (rule, key) in enumerate([("largest_swing", k) for k in largest] + [("seeded_random", k) for k in sampled], 1):
        for row in sorted(units[key], key=lambda r: (r.arm, r.source_type)):
            examples.append(ExampleRow(
                example=number, selection_rule=rule, script_id=row.script_id, voice=row.voice,
                language_set=row.language_set, arm=row.arm, source_type=row.source_type, case_id=row.id,
                reference=row.reference, prediction=row.prediction,
                strict_cer=(row.strict_edits or 0) / row.strict_chars, relaxed_cer=cer(row),
                entities_missed=row.entities_missed, input_sha256=row.input_sha256))
    return examples
