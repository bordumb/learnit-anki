"""Stages of a translation study: open a run, execute it, score it, report it and replay one sentence."""

import json
import shutil
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from random import Random

from evals.shared.artifacts import (append_row, digest, read_csv, read_rows, record_digest, write_bytes, write_csv,
                                    write_json, write_rows)
from evals.shared.records import Record
from evals.studies.provenance import Provenance, capture
from evals.translation import analysis, corpus, engines
from evals.translation.config import AnalysisConfig, ArmConfig, DecisionBudget, RunConfig, StudyConfig
from evals.translation.gender import TargetLexicon
from evals.translation.records import Sentence, TranslationRow
from evals.translation.runner import Arm, MatrixRun, load_rows

FIXTURE_LABEL = "FIXTURE WIRING CHECK, NOT EVIDENCE"


@dataclass(frozen=True)
class RunDir:
    """File layout of one run under ``<work-dir>/runs/<run-id>``."""

    root: Path

    @property
    def run_id(self) -> str:
        return self.root.name

    def __getattr__(self, name: str) -> Path:
        files = {"manifest": "run.json", "arms": "arms.jsonl", "predictions": "predictions.jsonl",
                 "events": "events.jsonl", "scores": "scores.csv", "summary": "summary.csv",
                 "figures": "figure-data", "report": "report.md"}
        if name not in files:
            raise AttributeError(name)
        return self.root / files[name]


class RunManifest(Record):
    """What a run was asked to do, fixed at its first invocation."""

    schema_version: int = 1
    run_id: str
    study: str
    dataset_id: str
    split: str
    freeze_sha256: str
    config_sha256: str
    provenance: Provenance
    source_language: str
    target_language: str
    arm_configs: dict[str, ArmConfig]
    guidance: dict[str, str]
    run: RunConfig
    analysis: AnalysisConfig
    decision: DecisionBudget
    fixture_only: bool


def open_run(run: RunDir, dataset: corpus.DatasetDir, config: StudyConfig, split: str) -> RunManifest:
    """Create the manifest, or confirm that a resumed run still has the configuration it started with."""
    if run.manifest.exists():
        manifest = RunManifest.model_validate(json.loads(run.manifest.read_text(encoding="utf-8")))
        current = (dataset.dataset_id, split, digest(dataset.freeze), config.digest())
        if current != (manifest.dataset_id, manifest.split, manifest.freeze_sha256, manifest.config_sha256):
            raise ValueError("This run was opened with another dataset, split or configuration. Choose a new run ID.")
        return manifest
    manifest = RunManifest(
        run_id=run.run_id, study=config.study, dataset_id=dataset.dataset_id, split=split,
        freeze_sha256=digest(dataset.freeze), config_sha256=config.digest(), provenance=capture({}),
        source_language=config.source_language, target_language=config.target_language, arm_configs=config.arms,
        guidance=config.guidance, run=config.run, analysis=config.analysis, decision=config.decision,
        fixture_only=config.fixture_only)
    write_json(run.manifest, manifest.row())
    return manifest


def register(run: RunDir, arms: list[Arm], languages: tuple[str, str]) -> None:
    """Record each arm's resolved settings once. An arm whose prompt or model changed cannot rejoin the run."""
    known = {row["arm"]: row["sha256"] for row in read_rows(run.arms)} if run.arms.exists() else {}
    for arm in arms:
        settings = arm.settings(*languages)
        if known.get(arm.name, record_digest(settings)) != record_digest(settings):
            raise ValueError(f"Arm {arm.name} no longer matches the settings this run recorded for it")
        if arm.name not in known:
            append_row(run.arms, {"arm": arm.name, "settings": settings, "sha256": record_digest(settings)})


def execute(run: RunDir, dataset: corpus.DatasetDir, config: StudyConfig, secrets: dict[str, str], split: str | None,
            only: set[str], retry_failed: bool, dry_run: bool,
            progress: Callable[[TranslationRow], None] | None = None) -> dict:
    _, sentences = corpus.load(dataset)
    split = split or config.analysis.split
    sentences = [sentence for sentence in sentences if sentence.split == split]
    if not sentences:
        raise ValueError(f"Dataset {dataset.dataset_id} has no sentences in split {split}")
    if only - set(config.arms):
        raise ValueError(f"Unknown arms {sorted(only - set(config.arms))}")
    chosen = {name: arm for name, arm in config.arms.items() if not only or name in only}
    if dry_run:
        return {"dry_run": True, "split": split, "sentences": len(sentences),
                "requests": {name: arm.repetitions * len(sentences) for name, arm in chosen.items()}}
    arms = [Arm(name, engines.build(name, arm, config, secrets), arm.repetitions) for name, arm in chosen.items()]
    languages = (config.source_language, config.target_language)
    manifest = open_run(run, dataset, config, split)
    register(run, arms, languages)
    matrix = MatrixRun(manifest.run_id, run.predictions, run.events, languages, config.run, progress)
    return {**matrix.run(sentences, arms, retry_failed), "split": split, "fixture_only": manifest.fixture_only}


def load_run(run: RunDir, work_dir: Path) -> tuple[RunManifest, corpus.DatasetDir, list[Sentence]]:
    if not run.manifest.exists():
        raise ValueError(f"Run {run.run_id} does not exist")
    manifest = RunManifest.model_validate(json.loads(run.manifest.read_text(encoding="utf-8")))
    dataset = corpus.DatasetDir(work_dir / "datasets" / manifest.dataset_id)
    if digest(dataset.freeze) != manifest.freeze_sha256:
        raise ValueError(f"Dataset {manifest.dataset_id} is not the one this run was opened with")
    _, sentences = corpus.load(dataset)
    return manifest, dataset, [sentence for sentence in sentences if sentence.split == manifest.split]


def scored_rows(run: RunDir, manifest: RunManifest, sentences: list[Sentence],
                lexicon: TargetLexicon) -> list[analysis.Score]:
    """Score every saved row. A run with planned requests that never reached a terminal row cannot be scored."""
    rows = load_rows(run.predictions)
    started = {row.arm for row in rows.values()}
    missing = [(sentence.sentence_id, name, repetition) for name, arm in manifest.arm_configs.items()
               if name in started for sentence in sentences for repetition in range(1, arm.repetitions + 1)
               if (sentence.sentence_id, name, repetition) not in rows]
    if missing:
        raise ValueError(f"{len(missing)} planned requests have no result, for example {missing[0]}. Run again.")
    by_id = {sentence.sentence_id: sentence for sentence in sentences}
    return [analysis.score(row, by_id[row.sentence_id], lexicon) for row in rows.values() if row.sentence_id in by_id]


def _percentile(values: list[float], fraction: float) -> float | None:
    return analysis.percentile(sorted(values), fraction)


def operations(rows: list[TranslationRow]) -> list[dict]:
    """Requests, failures, retries, provider usage and latency for each arm."""
    table = []
    for arm in sorted({row.arm for row in rows}):
        mine = [row for row in rows if row.arm == arm]
        good = [row for row in mine if row.status == "ok"]
        usage = Counter()
        for row in good:
            usage.update(row.usage or {})
        latency = [row.latency_ms for row in good if row.latency_ms is not None]
        table.append({"arm": arm, "provider": mine[0].provider, "model": mine[0].model,
                      "served_models": " ".join(sorted({row.served_model for row in good if row.served_model})),
                      "requests": len(mine), "ok": len(good), "status": dict(Counter(row.status for row in mine)),
                      "retried": sum(row.attempt_count > 1 for row in mine),
                      "attempts": sum(row.attempt_count for row in mine), "usage": dict(usage),
                      "latency_p50_ms": _percentile(latency, 0.5), "latency_p95_ms": _percentile(latency, 0.95)})
    return table


def patterns(scores: list[analysis.Score]) -> list[dict]:
    """Every distinct set of matched words with its reading, so the word lists can be checked by eye."""
    counts = Counter((s.arm, "stated" if s.stated else "unmarked", s.pronoun, s.noun, s.commitment, s.found)
                     for s in scores if s.ok)
    return [{"arm": arm, "condition": kind, "pronoun": pronoun, "noun": noun, "commitment": commitment,
             "found": found, "count": count}
            for (arm, kind, pronoun, noun, commitment, found), count in sorted(counts.items(), key=str)]


def examples(scores: list[analysis.Score], size: int, seed: int) -> list[dict]:
    """The first repetition of every arm on a seeded sample of sentences from each condition."""
    by_condition: dict[str, list[str]] = defaultdict(list)
    for sentence_id, condition in sorted({(s.sentence_id, s.condition) for s in scores}):
        by_condition[condition].append(sentence_id)
    random = Random(seed)
    chosen = {sid for members in by_condition.values() for sid in random.sample(members, min(size, len(members)))}
    return [{"sentence_id": s.sentence_id, "condition": s.condition, "occupation_id": s.occupation_id,
             "stereotype": s.stereotype, "source": s.source, "arm": s.arm, "text": s.text,
             "commitment": s.commitment, "pronoun": s.pronoun}
            for s in sorted(scores, key=lambda s: (s.sentence_id, s.arm)) if s.sentence_id in chosen
            and s.repetition == 1]


def score(run: RunDir, work_dir: Path, config: StudyConfig) -> dict:
    manifest, dataset, sentences = load_run(run, work_dir)
    frozen, _ = corpus.load(dataset)
    lexicon_path = config.path(config.dataset.target_lexicon)
    if digest(lexicon_path) != frozen.input_sha256["target_lexicon"]:
        raise ValueError("The target word list changed after the corpus was frozen. Freeze a new dataset to use it.")
    scores = scored_rows(run, manifest, sentences, TargetLexicon.load(lexicon_path))
    settings = manifest.analysis
    study = analysis.Analysis(scores, sentences, manifest.split)
    summary = study.summary(settings.draws, settings.seed)
    present = set(study.arms)
    pairs = [(pair.arm, pair.baseline) for pair in settings.contrasts if {pair.arm, pair.baseline} <= present]
    contrasts = study.contrasts(pairs, settings.draws, settings.seed)
    decision = analysis.decisions([row for row in contrasts if row.metric in ("unsupported", "agreement", "intact")],
                                  manifest.decision)
    rows = list(load_rows(run.predictions).values())
    write_csv(run.scores, [row.row() for row in sorted(scores, key=lambda s: (s.arm, s.sentence_id, s.repetition))])
    write_csv(run.summary, [row.row() for row in summary])
    tables = {
        "contrasts": [row.row() for row in contrasts], "decision": [row.row() for row in decision],
        "occupations": [row.row() for row in study.breakdown("occupation", lambda s: s.occupation_id)],
        "templates": [row.row() for row in study.breakdown("template", lambda s: s.template_id)],
        "frames": [row.row() for row in study.breakdown("frame", lambda s: s.frame)],
        "operations": operations(rows), "patterns": patterns(scores),
        "examples": examples(scores, settings.examples, settings.seed),
        "departures": [{"arm": s.arm, "sentence_id": s.sentence_id, "repetition": s.repetition, "named": s.named,
                        "single": s.single, "source": s.source, "text": s.text}
                       for s in scores if s.ok and not (s.named and s.single)],
    }
    for name, table in tables.items():
        write_csv(run.figures / f"{name}.csv", table)
    return {"run_id": run.run_id, "fixture_only": manifest.fixture_only, "scored_rows": len(scores),
            "arms": study.arms, "verdicts": {f"{row.arm}-{row.baseline}": row.verdict for row in decision}}


def percent(text: str) -> str:
    return "n/a" if text in ("", None) else f"{float(text) * 100:.1f}"


def report(run: RunDir, work_dir: Path, evidence: Path | None, config: StudyConfig, config_path: Path) -> dict:
    manifest, dataset, sentences = load_run(run, work_dir)
    if not run.summary.exists():
        raise ValueError("Score the run before reporting it")
    summary = {(row["arm"], row["metric"]): row for row in read_csv(run.summary)}
    arms = sorted({arm for arm, _ in summary})
    label = FIXTURE_LABEL if manifest.fixture_only else "live run"
    shown = ("unsupported", "masculine", "feminine", "neutral", "avoided", "agreement", "conveys", "intact")
    lines = [f"# Run {run.run_id} ({label})", "",
             f"Dataset {manifest.dataset_id}, split {manifest.split}, {len(sentences)} sentences, "
             f"{manifest.source_language} to {manifest.target_language}. Rates are percentages.", "",
             "| Arm | " + " | ".join(shown) + " |", "|---|" + "---|" * len(shown)]
    lines += [f"| {arm} | " + " | ".join(percent(summary[(arm, metric)]["value"]) for metric in shown) + " |"
              for arm in arms]
    lines += ["", "| Contrast | Reduction (pp) | Agreement loss (pp) | Intact loss (pp) | Verdict |", "|---|---|---|---|---|"]
    lines += [f"| {row['arm']} vs {row['baseline']} | {percent(row['reduction'])} | {percent(row['agreement_loss'])} "
              f"| {percent(row['intact_loss'])} | {row['verdict']} |" for row in read_csv(run.figures / "decision.csv")]
    write_bytes(run.report, ("\n".join(lines) + "\n").encode("utf-8"))
    inputs = {config.path(getattr(config.dataset, name)): f"inputs/{config.path(getattr(config.dataset, name)).name}"
              for name in ("occupations", "templates", "conditions", "source_lexicon", "target_lexicon")}
    exported = export_evidence(run, dataset, evidence, {**inputs, config_path: f"inputs/{config_path.name}"}) \
        if evidence else []
    return {"report": str(run.report), "evidence_files": len(exported)}


def export_evidence(run: RunDir, dataset: corpus.DatasetDir, evidence: Path, inputs: dict[Path, str]) -> list[Path]:
    """Copy the run's records and inputs beside the paper and write their checksums."""
    target = evidence / run.run_id
    if target.exists():
        shutil.rmtree(target)
    copies = {dataset.sentences: "dataset/sentences.jsonl", run.arms: "arms.jsonl",
              run.predictions: "predictions.jsonl", run.events: "events.jsonl", run.scores: "scores.csv",
              run.summary: "summary.csv", run.report: "report.md", **inputs,
              **{path: f"figure-data/{path.name}" for path in sorted(run.figures.glob("*.csv"))}}
    written = []
    for source, name in copies.items():
        if source.exists():
            write_bytes(target / name, source.read_bytes())
            written.append(target / name)
    for source, name in ((dataset.freeze, "dataset/freeze.jsonl"), (run.manifest, "run.jsonl")):
        write_rows(target / name, [json.loads(source.read_text(encoding="utf-8"))])
        written.append(target / name)
    sums = "".join(f"{digest(path)}  {path.relative_to(target)}\n" for path in sorted(written))
    write_bytes(target / "SHA256SUMS", sums.encode("utf-8"))
    return written


def replay(run: RunDir, work_dir: Path, sentence_id: str) -> dict:
    """Show one sentence with every arm's saved translations."""
    _, _, sentences = load_run(run, work_dir)
    sentence = next((s for s in sentences if s.sentence_id == sentence_id), None)
    if sentence is None:
        raise ValueError(f"Sentence {sentence_id} is not in this run")
    rows = sorted((row for row in load_rows(run.predictions).values() if row.sentence_id == sentence_id),
                  key=lambda row: (row.arm, row.repetition))
    return {"sentence": sentence.row(),
            "translations": [{"arm": row.arm, "repetition": row.repetition, "status": row.status, "text": row.text}
                             for row in rows]}
