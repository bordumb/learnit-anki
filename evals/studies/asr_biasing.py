"""Study 2 stages past the run: entity scoring, paired arm contrasts, the adoption decision, report and replay."""

from pathlib import Path
from random import Random

from evals.asr import analysis
from evals.asr.biasing import (EntityOutcome, Reference, RetrievalRow, StageRow, SummaryRow, correction_stage,
                               outcomes, retrieval, summarize)
from evals.asr.correction import Correction, CorrectionSettings, Corrector
from evals.asr.runner import load_derivations
from evals.shared.artifacts import digest, read_csv, read_rows, write_bytes, write_csv
from evals.shared.records import Catalog, Record
from evals.studies import asr_benchmark
from evals.studies.asr_benchmark import RunDir, RunManifest, export_evidence, load_run, scored_rows
from evals.studies.config import BiasingConfig, StudyConfig
from evals.studies.corpus import corpus_flow

ACCURACY, HARM = ("main/in_catalog", "entity_accuracy"), ("main/controls", "unspoken_rate")


class DecisionRow(Record):
    """One contrast against the frozen budget. ``verdict`` is ``default`` only when the intervals clear it."""

    arm: str
    baseline: str
    primary: bool
    accuracy_gain: float | None
    gain_low: float | None
    gain_high: float | None
    unspoken_increase: float | None
    harm_low: float | None
    harm_high: float | None
    added_p95_ms: float | None
    added_p95_low: float | None
    added_p95_high: float | None
    meets_point: bool
    meets_interval: bool
    verdict: str


class LatencyRow(Record):
    """``pipeline`` is what a caller waits for: the request, plus postprocessing where an arm adds it."""

    arm: str
    kind: str
    calls: int
    p50_ms: float | None
    p95_ms: float | None
    pipeline_p50_ms: float | None
    pipeline_p95_ms: float | None


class ExampleRow(Record):
    kind: str
    arm: str
    baseline: str
    id: str
    target_kind: str
    reference: str
    baseline_prediction: str | None
    arm_prediction: str | None
    baseline_found: str
    arm_found: str


class InputRow(Record):
    name: str
    sha256: str
    rows: int


def study_inputs(config: StudyConfig) -> tuple[BiasingConfig, Catalog, Catalog, list[str]]:
    settings = config.biasing
    if settings is None:
        raise ValueError("This configuration has no [biasing] section")
    return (settings, Catalog.load(config.path(config.dataset.catalog)), Catalog.load(config.path(settings.gold)),
            [row["entity_id"] for row in read_rows(config.path(settings.hints))])


def pipeline_ms(rows: list[EntityOutcome], sources: dict[str, str]) -> dict[tuple[str, str], float]:
    """What a caller waits for on each main-cohort clip: the request, plus postprocessing where an arm adds it."""
    timed = {row.key: row.latency_seconds * 1000 for row in rows
             if row.latency_seconds is not None and row.source_type != "stitched"}
    return {(case_id, arm): ms + (timed.get((case_id, sources[arm]), float("nan")) if arm in sources else 0.0)
            for (case_id, arm), ms in timed.items()}


def latency(rows: list[EntityOutcome], sources: dict[str, str]) -> list[LatencyRow]:
    """Per-arm timing on the main cohort. ``sources`` maps each postprocessing arm to the arm it replays."""
    whole = pipeline_ms(rows, sources)
    table = []
    for arm in dict.fromkeys(row.arm for row in rows):
        own = sorted(row.latency_seconds * 1000 for row in rows
                     if row.arm == arm and row.latency_seconds is not None and row.source_type != "stitched")
        waited = sorted(ms for (_, name), ms in whole.items() if name == arm and ms == ms)
        table.append(LatencyRow(arm=arm, kind="added_postprocessing" if arm in sources else "request", calls=len(own),
                                p50_ms=analysis.percentile(own, 0.5), p95_ms=analysis.percentile(own, 0.95),
                                pipeline_p50_ms=analysis.percentile(waited, 0.5),
                                pipeline_p95_ms=analysis.percentile(waited, 0.95)))
    return table


def added_p95(rows: list[EntityOutcome], sources: dict[str, str], arm: str, baseline: str, draws: int,
              seed: int) -> tuple[float | None, float | None, float | None]:
    """Difference in whole-pipeline p95 latency on shared clips, with a family-bootstrap 95% interval."""
    waited = pipeline_ms(rows, sources)
    families: dict[str, list[tuple[float, float]]] = {}
    for row in rows:
        pair = waited.get((row.id, arm)), waited.get((row.id, baseline))
        if row.arm == arm and None not in pair and pair[0] == pair[0] and pair[1] == pair[1]:
            families.setdefault(row.family_id, []).append(pair)
    if not families:
        return None, None, None

    def gap(groups: list[list[tuple[float, float]]]) -> float:
        ours, theirs = (sorted(pair[side] for group in groups for pair in group) for side in (0, 1))
        return analysis.percentile(ours, 0.95) - analysis.percentile(theirs, 0.95)

    groups, random = list(families.values()), Random(f"{seed}:latency:{arm}:{baseline}")
    sampled = sorted(gap(random.choices(groups, k=len(groups))) for _ in range(draws))
    return gap(groups), analysis.percentile(sampled, 0.025), analysis.percentile(sampled, 0.975)


def decisions(summary: list[SummaryRow], rows: list[EntityOutcome], sources: dict[str, str], settings: BiasingConfig,
              draws: int, seed: int) -> list[DecisionRow]:
    """Compare each contrast with the budget. ``default`` needs every interval inside its limit."""
    found = {(r.subset, r.metric, r.arm, r.baseline): r for r in summary if r.analysis == "contrast"}
    budget, table = settings.budget, []
    for contrast in settings.contrasts:
        gain = found.get((*ACCURACY, contrast.arm, contrast.baseline))
        harm = found.get((*HARM, contrast.arm, contrast.baseline))
        added, low, high = added_p95(rows, sources, contrast.arm, contrast.baseline, draws, seed)
        if not gain or not harm or added is None or gain.value is None or harm.value is None:
            continue
        point = (gain.value >= budget.min_accuracy_gain and harm.value <= budget.max_unspoken_increase
                 and added <= budget.max_added_p95_ms)
        interval = (point and high <= budget.max_added_p95_ms
                    and gain.ci_low is not None and gain.ci_low >= budget.min_accuracy_gain
                    and harm.ci_high is not None and harm.ci_high <= budget.max_unspoken_increase)
        table.append(DecisionRow(
            arm=contrast.arm, baseline=contrast.baseline, primary=contrast.primary, accuracy_gain=gain.value,
            gain_low=gain.ci_low, gain_high=gain.ci_high, unspoken_increase=harm.value, harm_low=harm.ci_low,
            harm_high=harm.ci_high, added_p95_ms=round(added, 3), added_p95_low=round(low, 3),
            added_p95_high=round(high, 3), meets_point=point, meets_interval=interval,
            verdict="default" if interval else "opt_in" if point else "hold"))
    return table


def examples(rows: list[EntityOutcome], texts: dict[tuple[str, str], tuple[str, str | None]],
             settings: BiasingConfig, size: int, seed: int) -> list[ExampleRow]:
    """A seeded sample of clips where a contrast changed the entity outcome, by kind of change."""
    by_key = {row.key: row for row in rows}
    table = []
    for contrast in settings.contrasts:
        kinds: dict[str, list[tuple[EntityOutcome, EntityOutcome]]] = {}
        for row in rows:
            other = by_key.get((row.id, contrast.baseline))
            if row.arm != contrast.arm or other is None or row.source_type == "stitched":
                continue
            kind = ("rescued" if row.correct > other.correct and row.target_kind == "in_catalog" else
                    "lost" if row.correct < other.correct else
                    "inserted" if row.unspoken > other.unspoken else
                    "respelled" if row.correct and other.correct and row.authored != other.authored else None)
            if kind:
                kinds.setdefault(kind, []).append((row, other))
        for kind, pairs in sorted(kinds.items()):
            for row, other in Random(f"{seed}:{contrast.arm}:{kind}").sample(pairs, min(size, len(pairs))):
                table.append(ExampleRow(
                    kind=kind, arm=contrast.arm, baseline=contrast.baseline, id=row.id, target_kind=row.target_kind,
                    reference=texts[row.key][0], baseline_prediction=texts[other.key][1], arm_prediction=texts[row.key][1],
                    baseline_found=" ".join(other.found), arm_found=" ".join(row.found)))
    return table


def stage_tables(run: RunDir, manifest: RunManifest, rows: list[EntityOutcome], runtime: Catalog,
                 texts: dict[tuple[str, str], tuple[str, str | None]]) -> tuple[list[StageRow], list[RetrievalRow]]:
    """Trace every postprocessing arm's clips through span, retrieval, decision and outcome."""
    traces = load_derivations(run.derivations)
    by_key = {row.key: row for row in rows}
    stages, recall = [], []
    for arm, settings in manifest.arm_configs.items():
        if settings.get("provider") != "correction":
            continue
        corrector = Corrector.build(runtime, CorrectionSettings.model_validate(settings["settings"]))
        mine = []
        for row in rows:
            source = by_key.get((row.id, settings["source_arm"]))
            trace = traces.get(row.key)
            if row.arm != arm or source is None:
                continue
            detail = Correction.model_validate(trace.detail) if trace and trace.detail else None
            mine.append(correction_stage(source, row, texts[source.key][1], detail, corrector))
        stages += mine
        for cohort, keep in (("main", lambda s: s.source_type != "stitched"), ("stitched", lambda s: s.source_type == "stitched")):
            if any(keep(s) for s in mine):
                recall.append(retrieval([s for s in mine if keep(s)], corrector.settings.top_k, arm, cohort))
    return stages, recall


def score(run: RunDir, work_dir: Path, config: StudyConfig) -> dict:
    """Write CER scores, entity outcomes, the summary and every figure table from persisted results."""
    settings, runtime, gold, hint_ids = study_inputs(config)
    manifest, dataset, cases = load_run(run, work_dir)
    scores = scored_rows(run, manifest, cases, runtime.merged(gold))
    reference = Reference.build(runtime, gold, hint_ids, settings.boundary_scripts, settings.useful_cer)
    rows = outcomes(cases, scores, reference)
    frozen = manifest.analysis
    summary = summarize(rows, [(c.arm, c.baseline, c.primary) for c in settings.contrasts], frozen.draws, frozen.seed)
    texts = {(s.id, s.arm): (s.reference, s.prediction) for s in scores}
    derived = {arm: arm_settings["source_arm"] for arm, arm_settings in manifest.arm_configs.items()
               if arm_settings.get("provider") == "correction"}
    timing = latency(rows, derived)
    stages, recall = stage_tables(run, manifest, rows, runtime, texts)
    paths = {"catalog": config.dataset.catalog, "gold": settings.gold, "hints": settings.hints,
             "scripts": config.dataset.scripts}
    headline = lambda r: r.subset.count("/") == 1  # noqa: E731
    tables: dict[str, list[Record]] = {
        "rates": [r for r in summary if r.analysis == "rate" and headline(r)],
        "contrasts": [r for r in summary if r.analysis == "contrast" and headline(r)],
        "slices": [r for r in summary if not headline(r) and r.metric in ("entity_accuracy", "unspoken_rate", "authored_rate")],
        "decision": decisions(summary, rows, derived, settings, frozen.draws, frozen.seed), "latency": timing, "stages": stages, "retrieval": recall,
        "examples": examples(rows, texts, settings, frozen.error_audit_size, frozen.seed),
        "status_counts": analysis.status_counts(scores), "corpus_flow": corpus_flow(dataset),
        "costs": [row for row in asr_benchmark.costs(dataset, manifest, scores) if row.item not in derived],
        "inputs": [InputRow(name=name, sha256=digest(config.path(path)), rows=len(read_rows(config.path(path))))
                   for name, path in paths.items()],
    }
    write_csv(run.scores, [row.row() for row in scores])
    write_csv(run.entity_scores, [row.row() for row in rows])
    write_csv(run.summary, [row.row() for row in summary])
    for name, table in tables.items():
        if table:
            write_csv(run.figures / f"{name}.csv", [row.row() for row in table])
    return {"run_id": run.run_id, "scores": len(scores), "summary_rows": len(summary),
            "config_matches_run": config.digest() == manifest.config_sha256,
            "figure_tables": sorted(name for name, table in tables.items() if table)}


def points(text: str) -> str:
    return "n/a" if text == "" else f"{float(text) * 100:+.1f}"


def report(run: RunDir, work_dir: Path, evidence: Path | None, config: StudyConfig) -> dict:
    """Write a Markdown report from the saved tables and optionally export publishable evidence."""
    settings, *_ = study_inputs(config)
    manifest, dataset, _ = load_run(run, work_dir)
    if not run.summary.exists():
        raise ValueError("Score the run before reporting")
    label = "FIXTURE WIRING CHECK, NOT EVIDENCE" if manifest.fixture_only else "live run"
    lines = [f"# Run {run.run_id} ({label})", "",
             f"Dataset `{manifest.dataset_id}`, manifest `{manifest.manifest_sha256[:12]}`, "
             f"revision `{manifest.provenance.git_revision[:12]}`"
             f"{' with uncommitted changes' if manifest.provenance.git_dirty else ''}.", "",
             "## Status", "", "| Arm | Status | Cases | Planned |", "| --- | --- | ---: | ---: |"]
    lines += [f"| {r['arm']} | {r['status']} | {r['cases']} | {r['planned']} |"
              for r in read_csv(run.figures / "status_counts.csv")]
    lines += ["", "## Contrasts on the main cohort, in percentage points", "",
              "| Arm − baseline | Subset | Metric | Baseline % | Arm % | Δ pp | 95% interval | Arm only | Baseline only | Clips |",
              "| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |"]
    for r in read_csv(run.figures / "contrasts.csv"):
        if (r["subset"], r["metric"]) in (ACCURACY, HARM, ("main/out_of_catalog", "entity_accuracy")):
            lines.append(f"| {r['arm']} − {r['baseline']} | {r['subset']} | {r['metric']} | {points(r['baseline_value'])} | "
                         f"{points(r['arm_value'])} | {points(r['value'])} | {points(r['ci_low'])} to {points(r['ci_high'])} | "
                         f"{r['arm_only']} | {r['baseline_only']} | {r['n_cases']} |")
    decision = run.figures / "decision.csv"
    if decision.exists():
        budget = settings.budget
        lines += ["", f"## Decision against the frozen budget (gain ≥ {budget.min_accuracy_gain * 100:g} pp, unspoken-name "
                  f"increase ≤ {budget.max_unspoken_increase * 100:g} pp, added p95 ≤ {budget.max_added_p95_ms:g} ms)", "",
                  "| Arm − baseline | Gain pp | Harm pp | Added p95 ms | Point estimate | Interval | Verdict |",
                  "| --- | ---: | ---: | ---: | --- | --- | --- |"]
        lines += [f"| {r['arm']} − {r['baseline']} | {points(r['accuracy_gain'])} | {points(r['unspoken_increase'])} | "
                  f"{float(r['added_p95_ms']):.1f} | {r['meets_point']} | {r['meets_interval']} | {r['verdict']} |"
                  for r in read_csv(decision)]
    write_bytes(run.report, ("\n".join(lines) + "\n").encode("utf-8"))
    inputs = {config.path(path): f"inputs/{name}.jsonl" for name, path in (
        ("catalog", config.dataset.catalog), ("gold", settings.gold), ("hints", settings.hints),
        ("scripts", config.dataset.scripts))}
    exported = export_evidence(run, dataset, evidence, inputs) if evidence else []
    return {"report": str(run.report), "evidence_files": len(exported)}


def replay(run: RunDir, work_dir: Path, case_id: str) -> dict:
    """Show one case with every arm's transcript, its entity outcome and any proposed or accepted correction."""
    shown = asr_benchmark.replay(run, work_dir, case_id)
    scored = {row["arm"]: row for row in (read_csv(run.entity_scores) if run.entity_scores.exists() else [])
              if row["id"] == case_id}
    traces = load_derivations(run.derivations)
    for arm, output in shown["outputs"].items():
        if arm in scored:
            output["entity"] = {key: scored[arm][key] for key in ("target_kind", "target_id", "correct", "unspoken", "found")}
        trace = traces.get((case_id, arm))
        if trace:
            output["correction"] = {"source_arm": trace.source_arm, "seconds": trace.seconds, **(trace.detail or {})}
    return shown
