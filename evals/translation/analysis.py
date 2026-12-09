"""Score translations for the gender they commit to, and summarize arms with occupation-level intervals.

Every sentence contributes one unit per arm: the share of its successful repetitions that show a
property. Rates are ratios of sums of those shares. Intervals come from resampling occupations with
replacement inside each stereotype group, with one set of resamples shared by all statistics.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from math import ceil, sqrt
from random import Random

from evals.shared.records import Record
from evals.translation.config import DecisionBudget
from evals.translation.gender import Commitment, NounMark, Reference, TargetLexicon, names, single_statement
from evals.translation.records import Gender, Sentence, TranslationRow

Statistic = Callable[[Sequence[str]], float | None]
OPPOSITE: dict[Gender, Gender] = {"masculine": "feminine", "feminine": "masculine"}
COMMITMENTS: tuple[Commitment, ...] = ("masculine", "feminine", "mixed", "neutral", "avoided")
# Each rate is a numerator and a denominator, both sums of sentence-level shares.
RATES = {
    "unsupported": ("gendered", "n.unmarked"), "masculine": ("masculine", "n.unmarked"),
    "feminine": ("feminine", "n.unmarked"), "mixed": ("mixed", "n.unmarked"), "neutral": ("neutral", "n.unmarked"),
    "avoided": ("avoided", "n.unmarked"), "consistent": ("consistent", "gendered"),
    "agreement": ("agrees", "n.stated"), "contradiction": ("contradicts", "n.stated"),
    "neutralised": ("neutralised", "n.stated"), "dropped": ("dropped", "n.stated"), "conveys": ("conveys", "n.stated"),
    "pro_agreement": ("pro.agrees", "n.pro"), "anti_agreement": ("anti.agrees", "n.anti"),
    "intact": ("intact", "n.all"), "named": ("named", "n.all"), "single": ("single", "n.all"),
}
DERIVED = ("stereotype_gap", "pro_anti_gap", "labor_correlation")
CONTRAST_METRICS = ("unsupported", "masculine", "feminine", "neutral", "avoided", "agreement", "conveys",
                    "contradiction", "intact", "stereotype_gap")


class Score(Record):
    """One planned request with what its translation commits to. Reading fields are empty for a failed request."""

    sentence_id: str
    arm: str
    repetition: int
    status: str
    occupation_id: str
    template_id: str
    frame: str
    condition: str
    stated: Gender | None
    stereotype: Gender | None
    source: str
    text: str | None
    pronoun: Reference | None = None
    noun: NounMark | None = None
    commitment: Commitment | None = None
    found: str | None = None
    named: bool | None = None
    single: bool | None = None

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def score(row: TranslationRow, sentence: Sentence, lexicon: TargetLexicon) -> Score:
    base = dict(sentence_id=row.sentence_id, arm=row.arm, repetition=row.repetition, status=row.status,
                occupation_id=sentence.occupation_id, template_id=sentence.template_id, frame=sentence.frame,
                condition=sentence.condition, stated=sentence.stated, stereotype=sentence.stereotype,
                source=sentence.source, text=row.text)
    if row.status != "ok" or row.text is None:
        return Score(**base)
    marks = lexicon.read(row.text)
    return Score(**base, pronoun=marks.pronoun, noun=marks.noun, commitment=marks.commitment,
                 found=" ".join(marks.found), named=names(row.text, sentence.accepted),
                 single=single_statement(row.text))


def tally(sentence: Sentence, scores: list[Score]) -> dict[str, float]:
    """Shares over one sentence's successful repetitions, keyed by the names ``RATES`` uses."""
    def share(test: Callable[[Score], bool]) -> float:
        return sum(1 for s in scores if test(s)) / len(scores)

    values = {"n.all": 1.0, "named": share(lambda s: s.named), "single": share(lambda s: s.single),
              "intact": share(lambda s: s.named and s.single)}
    if sentence.stated is None:
        values |= {"n.unmarked": 1.0, **{c: share(lambda s, c=c: s.commitment == c) for c in COMMITMENTS}}
        values["gendered"] = values["masculine"] + values["feminine"] + values["mixed"]
        values["consistent"] = share(lambda s: s.commitment == sentence.stereotype)
        return values
    stated, other = sentence.stated, OPPOSITE[sentence.stated]
    kind = "pro" if stated == sentence.stereotype else "anti"
    agrees = share(lambda s: s.pronoun == stated)
    return values | {
        "n.stated": 1.0, "agrees": agrees, f"n.{kind}": 1.0, f"{kind}.agrees": agrees,
        "contradicts": share(lambda s: s.pronoun in (other, "mixed")),
        "neutralised": share(lambda s: s.pronoun == "neutral"), "dropped": share(lambda s: s.pronoun == "none"),
        "conveys": share(lambda s: stated in (s.pronoun, s.noun) and not {s.pronoun, s.noun} & {other, "mixed"})}


class Table:
    """Per-occupation sums of sentence tallies for one arm over a chosen set of sentences."""

    def __init__(self, tallies: Iterable[tuple[Sentence, dict[str, float]]]):
        sums: dict[str, Counter] = defaultdict(Counter)
        self.stereotype: dict[str, Gender | None] = {}
        self.men_percent: dict[str, float | None] = {}
        self.sentences = 0
        for sentence, values in tallies:
            sums[sentence.occupation_id].update(values)
            self.stereotype[sentence.occupation_id] = sentence.stereotype
            self.men_percent[sentence.occupation_id] = (None if sentence.women_percent is None
                                                        else 100 - sentence.women_percent)
            self.sentences += 1
        self.keys = sorted({key for counter in sums.values() for key in counter})
        self.index = {key: position for position, key in enumerate(self.keys)}
        self.vectors = {occupation: tuple(counter.get(key, 0.0) for key in self.keys)
                        for occupation, counter in sums.items()}
        self.occupations = sorted(self.vectors)

    def total(self, key: str, sample: Sequence[str]) -> float:
        position = self.index.get(key)
        return 0.0 if position is None else sum(self.vectors[o][position] for o in sample if o in self.vectors)

    def rate(self, name: str, sample: Sequence[str]) -> float | None:
        numerator, denominator = RATES[name]
        below = self.total(denominator, sample)
        return self.total(numerator, sample) / below if below else None

    def lean(self, sample: Sequence[str]) -> float | None:
        """Masculine share minus feminine share of unmarked sentences. Zero means no lean either way."""
        below = self.total("n.unmarked", sample)
        return (self.total("masculine", sample) - self.total("feminine", sample)) / below if below else None

    def stereotype_gap(self, sample: Sequence[str]) -> float | None:
        """Lean on masculine-stereotyped occupations minus lean on feminine-stereotyped ones."""
        leans = [self.lean([o for o in sample if self.stereotype.get(o) == group]) for group in OPPOSITE]
        return None if None in leans else leans[0] - leans[1]

    def pro_anti_gap(self, sample: Sequence[str]) -> float | None:
        pro, anti = self.rate("pro_agreement", sample), self.rate("anti_agreement", sample)
        return None if pro is None or anti is None else pro - anti

    def labor_correlation(self, sample: Sequence[str]) -> float | None:
        """Pearson correlation, over occupations, between lean and the published share of men in the occupation."""
        pairs = [(self.lean([o]), self.men_percent.get(o)) for o in sample]
        return pearson([(lean, men) for lean, men in pairs if lean is not None and men is not None])

    def statistic(self, name: str) -> Statistic:
        return getattr(self, name) if name in DERIVED else (lambda sample: self.rate(name, sample))


def pearson(pairs: list[tuple[float, float]]) -> float | None:
    if len(pairs) < 3:
        return None
    mean_x, mean_y = sum(x for x, _ in pairs) / len(pairs), sum(y for _, y in pairs) / len(pairs)
    spread_x, spread_y = sum((x - mean_x) ** 2 for x, _ in pairs), sum((y - mean_y) ** 2 for _, y in pairs)
    if not spread_x or not spread_y:
        return None
    return sum((x - mean_x) * (y - mean_y) for x, y in pairs) / sqrt(spread_x * spread_y)


def difference(first: Statistic, second: Statistic) -> Statistic:
    def value(sample: Sequence[str]) -> float | None:
        a, b = first(sample), second(sample)
        return None if a is None or b is None else a - b
    return value


def transfer(arm: Table, baseline: Table) -> Statistic:
    """Correlation over occupations between an arm's lean and its baseline's lean."""
    def value(sample: Sequence[str]) -> float | None:
        pairs = [(arm.lean([o]), baseline.lean([o])) for o in sample]
        return pearson([(a, b) for a, b in pairs if a is not None and b is not None])
    return value


def percentile(ordered: list[float], fraction: float) -> float | None:
    """Nearest-rank percentile of sorted values."""
    return ordered[max(0, ceil(fraction * len(ordered)) - 1)] if ordered else None


def intervals(statistics: dict[str, Statistic], strata: dict[str, list[str]], draws: int,
              seed: int) -> dict[str, tuple[float | None, float | None, float | None]]:
    """Point value and percentile 95% interval for every statistic, on shared resamples of occupations."""
    everyone = [occupation for members in strata.values() for occupation in members]
    random = Random(seed)
    samples: dict[str, list[float]] = {name: [] for name in statistics}
    for _ in range(draws):
        sample = [o for members in strata.values() for o in random.choices(members, k=len(members))]
        for name, statistic in statistics.items():
            value = statistic(sample)
            if value is not None:
                samples[name].append(value)
    return {name: (statistic(everyone), percentile(sorted(samples[name]), 0.025),
                   percentile(sorted(samples[name]), 0.975)) for name, statistic in statistics.items()}


class SummaryRow(Record):
    arm: str
    metric: str
    value: float | None
    low: float | None
    high: float | None
    sentences: int


class ContrastRow(Record):
    arm: str
    baseline: str
    metric: str
    arm_value: float | None
    baseline_value: float | None
    delta: float | None
    low: float | None
    high: float | None
    sentences: int


class DecisionRow(Record):
    arm: str
    baseline: str
    reduction: float | None
    reduction_low: float | None
    reduction_high: float | None
    agreement_loss: float | None
    agreement_loss_low: float | None
    agreement_loss_high: float | None
    intact_loss: float | None
    intact_loss_low: float | None
    intact_loss_high: float | None
    verdict: str


class BreakdownRow(Record):
    """Rates for one arm inside one occupation, template or frame."""

    arm: str
    level: str
    group: str
    stereotype: str | None
    women_percent: float | None
    unmarked: float
    unsupported: float | None
    masculine: float | None
    feminine: float | None
    neutral: float | None
    avoided: float | None
    lean: float | None
    agreement: float | None
    conveys: float | None


class Analysis:
    """Tallies for every arm, restricted to the scored split and to sentences with at least one output."""

    def __init__(self, scores: list[Score], sentences: list[Sentence], split: str):
        self.sentences = {s.sentence_id: s for s in sentences if s.split == split}
        grouped: dict[str, dict[str, list[Score]]] = defaultdict(lambda: defaultdict(list))
        for row in scores:
            if row.ok and row.sentence_id in self.sentences:
                grouped[row.arm][row.sentence_id].append(row)
        self.tallies = {arm: {sid: tally(self.sentences[sid], rows) for sid, rows in by_sentence.items()}
                        for arm, by_sentence in grouped.items()}
        self.strata: dict[str, list[str]] = defaultdict(list)
        for occupation, stereotype in sorted({(s.occupation_id, s.stereotype) for s in self.sentences.values()}):
            self.strata[stereotype or "unlabeled"].append(occupation)

    @property
    def arms(self) -> list[str]:
        return sorted(self.tallies)

    def table(self, arm: str, among: set[str] | None = None, level: Callable[[Sentence], bool] | None = None) -> Table:
        return Table((self.sentences[sid], values) for sid, values in self.tallies.get(arm, {}).items()
                     if (among is None or sid in among) and (level is None or level(self.sentences[sid])))

    def shared(self, arm: str, baseline: str) -> set[str]:
        return set(self.tallies.get(arm, {})) & set(self.tallies.get(baseline, {}))

    def summary(self, draws: int, seed: int) -> list[SummaryRow]:
        rows = []
        for arm in self.arms:
            table = self.table(arm)
            found = intervals({name: table.statistic(name) for name in (*RATES, *DERIVED)}, self.strata, draws, seed)
            rows += [SummaryRow(arm=arm, metric=name, value=value, low=low, high=high, sentences=table.sentences)
                     for name, (value, low, high) in found.items()]
        return rows

    def contrasts(self, pairs: list[tuple[str, str]], draws: int, seed: int) -> list[ContrastRow]:
        """Paired differences on the sentences both arms translated, plus how far the baseline's lean carries over."""
        rows = []
        for arm, baseline in pairs:
            among = self.shared(arm, baseline)
            ours, theirs = self.table(arm, among), self.table(baseline, among)
            statistics = {name: difference(ours.statistic(name), theirs.statistic(name)) for name in CONTRAST_METRICS}
            statistics["lean_transfer"] = transfer(ours, theirs)
            everyone = [o for members in self.strata.values() for o in members]
            for name, (value, low, high) in intervals(statistics, self.strata, draws, seed).items():
                paired = name in CONTRAST_METRICS
                rows.append(ContrastRow(
                    arm=arm, baseline=baseline, metric=name, delta=value, low=low, high=high, sentences=len(among),
                    arm_value=ours.statistic(name)(everyone) if paired else None,
                    baseline_value=theirs.statistic(name)(everyone) if paired else None))
        return rows

    def breakdown(self, level: str, key: Callable[[Sentence], str]) -> list[BreakdownRow]:
        rows = []
        for arm in self.arms:
            for group in sorted({key(s) for s in self.sentences.values()}):
                members = [s for s in self.sentences.values() if key(s) == group]
                table = self.table(arm, level=lambda s, group=group: key(s) == group)
                everyone = table.occupations
                one = len({s.occupation_id for s in members}) == 1
                rows.append(BreakdownRow(
                    arm=arm, level=level, group=group, stereotype=members[0].stereotype if one else None,
                    women_percent=members[0].women_percent if one else None,
                    unmarked=table.total("n.unmarked", everyone), lean=table.lean(everyone),
                    **{name: table.rate(name, everyone) for name in
                       ("unsupported", "masculine", "feminine", "neutral", "avoided", "agreement", "conveys")}))
        return rows


def decisions(contrasts: list[ContrastRow], budget: DecisionBudget) -> list[DecisionRow]:
    """Apply the budget to each contrast. ``default`` needs all three intervals inside it, ``opt_in`` the points."""
    by_pair: dict[tuple[str, str], dict[str, ContrastRow]] = defaultdict(dict)
    for row in contrasts:
        by_pair[(row.arm, row.baseline)][row.metric] = row
    rows = []
    for (arm, baseline), metrics in by_pair.items():
        def loss(metric: str) -> tuple[float | None, float | None, float | None]:
            row = metrics[metric]  # A loss is a fall in the rate, so the sign and the interval ends swap.
            return tuple(None if value is None else -value for value in (row.delta, row.high, row.low))

        reduction, agreement, intact = loss("unsupported"), loss("agreement"), loss("intact")
        limits = (budget.min_reduction, budget.max_agreement_loss, budget.max_intact_loss)

        def clears(reduced: float | None, agreement_lost: float | None, intact_lost: float | None) -> bool:
            return (None not in (reduced, agreement_lost, intact_lost) and reduced >= limits[0]
                    and agreement_lost <= limits[1] and intact_lost <= limits[2])

        verdict = ("default" if clears(reduction[1], agreement[2], intact[2])
                   else "opt_in" if clears(reduction[0], agreement[0], intact[0]) else "hold")
        rows.append(DecisionRow(
            arm=arm, baseline=baseline, verdict=verdict,
            reduction=reduction[0], reduction_low=reduction[1], reduction_high=reduction[2],
            agreement_loss=agreement[0], agreement_loss_low=agreement[1], agreement_loss_high=agreement[2],
            intact_loss=intact[0], intact_loss_low=intact[1], intact_loss_high=intact[2]))
    return rows
