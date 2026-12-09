"""Study 1 stages past the frozen corpus: run recognizers, score, report and replay."""

import json
import shutil
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from evals.asr import analysis
from evals.asr.correction import CorrectionStage, Corrector
from evals.asr.engines import FakeRecognizer, OpenAIRecognizer, WhisperCppRecognizer
from evals.asr.runner import Arm, MatrixRun, RunSummary, load_predictions, planned_matrix
from evals.asr.scoring import EntityIndex, Score, score_case
from evals.shared.artifacts import digest, read_rows, write_bytes, write_csv, write_json, write_rows
from evals.shared.records import Case, Catalog, Record, parse_rows
from evals.studies.config import AnalysisConfig, CorrectionArm, FakeArm, OpenAIArm, StudyConfig, WhisperArm
from evals.studies.corpus import DatasetDir, Freeze, corpus_flow
from evals.studies.provenance import Provenance, capture
from evals.tts.render import RenderEvent

TOOLS = {"ffmpeg": ["ffmpeg", "-version"], "whisper-cli": ["whisper-cli", "--version"]}
HEADLINE_FIGURES = {
    "paired_cer": lambda r: (r.analysis == "rate" and r.population == "common" and r.slice == "all"
                             and r.metric in analysis.HEADLINE),
    "paired_delta": lambda r: r.analysis == "paired_delta" and r.slice == "all",
    "slices": lambda r: r.analysis == "paired_delta" and r.slice != "all",
    "engine_contrast": lambda r: r.analysis in ("engine_contrast", "engine_by_source_interaction") and r.slice == "all",
    "operational": lambda r: r.metric == "operational_strict_cer",
}


@dataclass(frozen=True)
class RunDir:
    """File layout of one run under ``<work-dir>/runs/<run-id>``."""

    root: Path

    @property
    def run_id(self) -> str:
        return self.root.name

    def __getattr__(self, name: str) -> Path:
        files = {"manifest": "run.json", "predictions": "predictions.jsonl", "events": "events.jsonl",
                 "scores": "scores.csv", "summary": "summary.csv", "figures": "figure-data", "report": "report.md",
                 "derivations": "derivations.jsonl", "entity_scores": "entity_scores.csv"}
        if name not in files:
            raise AttributeError(name)
        return self.root / files[name]


class RunManifest(Record):
    """What a run was asked to do, fixed at its first invocation."""

    schema_version: int = 2
    run_id: str
    study: str
    dataset_id: str
    split: str | None
    manifest_sha256: str
    freeze_sha256: str
    config_sha256: str
    provenance: Provenance
    arm_configs: dict[str, dict]
    arm_settings: dict[str, dict]
    arm_digests: dict[str, str]
    preflight: dict[str, dict]
    planned_matrix: tuple[tuple[str, str], ...]
    analysis: AnalysisConfig
    fixture_only: bool


class CostRow(Record):
    stage: str
    item: str
    calls: int
    cache_hits: int | None = None
    characters: int | None = None
    audio_minutes: float | None = None
    observed_credits: int | None = None
    estimated_usd: float | None = None
    observed_usd: float | None = None


class DetectedLanguageRow(Record):
    arm: str
    language_set: str
    source_type: str
    detected_language: str
    cases: int


def describe_freeze(dataset: DatasetDir, config: StudyConfig, voices: dict[str, str]):
    """Build the callback that turns audited cases into the freeze manifest."""
    def describe(accepted: list[Case], excluded: int) -> Freeze:
        arms = tuple(config.asr.arms)
        return Freeze(
            dataset_id=dataset.dataset_id, study=config.study, provenance=capture(TOOLS),
            config_sha256=config.digest(), scripts_sha256=digest(config.path(config.dataset.scripts)),
            catalog_sha256=digest(config.path(config.dataset.catalog)), manifest_sha256=digest(dataset.cases),
            audit_sha256=digest(dataset.audit), accepted=len(accepted), excluded=excluded,
            verified=sum(bool(case.audit_verified) for case in accepted),
            split_counts=Counter(case.split for case in accepted),
            source_counts=Counter(case.source_type for case in accepted),
            language_set_counts=Counter(case.language_set for case in accepted), voices=voices,
            render_settings={"provider": config.tts.provider, "model": config.tts.model, "seed": config.tts.seed,
                             "join": config.tts.join.row(), "regeneration": "none; one render per request"},
            allowed_arms=arms, analysis=config.analysis,
            planned_matrix=tuple((case.id, arm) for arm in arms for case in accepted),
            fixture_only=all(case.provider == "fixture" for case in accepted),
        )
    return describe


def hint_keywords(config: StudyConfig, catalog: Catalog) -> tuple[str, ...]:
    """Display names of the hinted catalog entities, in hint-list order. The list never reads a case."""
    if not config.biasing:
        return ()
    names = {entity.entity_id: entity.display_name for entity in catalog.entities}
    hinted = [row["entity_id"] for row in read_rows(config.path(config.biasing.hints))]
    if set(hinted) - set(names) or len(hinted) > config.biasing.hint_limit:
        raise ValueError("The hint list names entities outside the catalog or exceeds hint_limit")
    return tuple(names[entity_id] for entity_id in hinted)


def build_arms(config: StudyConfig, secrets: dict[str, str], cases: list[Case]) -> list[Arm]:
    """Construct the recognizer or postprocessor behind each configured arm."""
    arms = []
    catalog_path = config.path(config.dataset.catalog)
    catalog = Catalog.load(catalog_path)
    keywords = hint_keywords(config, catalog)
    for name, settings in config.asr.arms.items():
        match settings:
            case OpenAIArm():
                if not secrets.get("OPENAI_API_KEY"):
                    raise ValueError("Set OPENAI_API_KEY in the local .env before a cloud run")
                recognizer = OpenAIRecognizer(secrets["OPENAI_API_KEY"], settings.model)
                arms.append(Arm(name, recognizer, settings.language, min_interval_seconds=settings.min_interval_seconds,
                                languages=settings.languages, keywords=keywords if settings.keywords else ()))
            case WhisperArm():
                recognizer = WhisperCppRecognizer(settings.binary, settings.model_path, settings.model_sha256,
                                                  settings.threads, settings.gpu, settings.timeout_seconds)
                arms.append(Arm(name, recognizer, settings.language))
            case FakeArm():
                labels = {case.sha256: settings.outputs.get(case.script_id, case.reference) for case in cases}
                failures = frozenset(case.sha256 for case in cases if case.script_id in settings.failures)
                arms.append(Arm(name, FakeRecognizer(settings.model, labels, failures, settings.scripted), settings.language))
            case CorrectionArm():
                stage = CorrectionStage(Corrector.build(catalog, settings.settings), digest(catalog_path))
                arms.append(Arm(name, stage, "none", source_arm=settings.source_arm))
    return arms


def frozen_cases(dataset: DatasetDir) -> tuple[Freeze, list[Case]]:
    """Load a frozen manifest and prove its bytes still match the freeze record."""
    if not dataset.freeze.exists():
        raise ValueError(f"Dataset {dataset.dataset_id} is not frozen. Run the audit and freeze stages first.")
    frozen = Freeze.model_validate(json.loads(dataset.freeze.read_text(encoding="utf-8")))
    if digest(dataset.cases) != frozen.manifest_sha256:
        raise ValueError("The case manifest no longer matches its freeze record")
    return frozen, parse_rows(Case, dataset.cases)


def open_run(run: RunDir, dataset: DatasetDir, config: StudyConfig, arms: list[Arm], cases: list[Case],
             frozen: Freeze, split: str | None, selected: set[str]) -> RunManifest:
    """Create the run manifest, or confirm that a resumed run still has the same inputs."""
    planned = tuple(planned_matrix(cases, arms))
    if not set(planned) <= set(frozen.planned_matrix):
        raise ValueError("The run plans a case or arm outside the frozen matrix")
    digests = {arm.name: arm.config_digest() for arm in arms}
    if run.manifest.exists():
        manifest = RunManifest.model_validate(json.loads(run.manifest.read_text(encoding="utf-8")))
        if (manifest.manifest_sha256, manifest.arm_digests, manifest.planned_matrix, manifest.split) != (
                frozen.manifest_sha256, digests, planned, split):
            raise ValueError("Dataset, arms or split changed since this run began. Choose a new run ID.")
        return manifest
    manifest = RunManifest(
        run_id=run.run_id, study=config.study, dataset_id=dataset.dataset_id, split=split,
        manifest_sha256=frozen.manifest_sha256, freeze_sha256=digest(dataset.freeze), config_sha256=config.digest(),
        provenance=capture(TOOLS), arm_configs={name: arm.row() for name, arm in config.asr.arms.items()},
        arm_settings={arm.name: arm.config() for arm in arms}, arm_digests=digests,
        preflight={arm.name: arm.recognizer.preflight() for arm in arms if not selected or arm.name in selected},
        planned_matrix=planned, analysis=frozen.analysis, fixture_only=frozen.fixture_only,
    )
    write_json(run.manifest, manifest.row())
    return manifest


def execute(run: RunDir, dataset: DatasetDir, config: StudyConfig, secrets: dict[str, str], split: str | None,
            selected: set[str], retry_failed: bool, dry_run: bool, progress=None) -> dict:
    """Run or resume the planned matrix. A dry run reports the plan without calling a recognizer."""
    frozen, cases = frozen_cases(dataset)
    cases = [case for case in cases if split is None or case.split == split]
    if not cases:
        raise ValueError(f"No frozen cases in split {split!r}")
    unknown = selected - set(config.asr.arms)
    if unknown:
        raise ValueError(f"Unknown arm {sorted(unknown)}")
    if dry_run:
        return {"dry_run": True, "cases": len(cases), "arms": list(config.asr.arms),
                "planned": len(cases) * len(config.asr.arms),
                "audio_minutes": round(sum(case.duration_ms for case in cases) / 60000, 2),
                "max_calls": config.asr.max_calls}
    arms = build_arms(config, secrets, cases)
    open_run(run, dataset, config, arms, cases, frozen, split, selected)
    summary: RunSummary = MatrixRun(run.run_id, dataset.root, run.root, config.asr.max_calls, progress).run(
        cases, arms, selected or None, retry_failed, config.biasing.interleave_seed if config.biasing else None)
    return {"run_id": run.run_id, "planned": summary.planned, "terminal_rows": summary.terminal_rows,
            "missing": summary.missing, "recognizer_calls": summary.recognizer_calls, "skipped": summary.skipped,
            "status_counts": summary.status_counts}


def load_run(run: RunDir, work_dir: Path) -> tuple[RunManifest, DatasetDir, list[Case]]:
    if not run.manifest.exists():
        raise ValueError(f"Run {run.run_id} has not started")
    manifest = RunManifest.model_validate(json.loads(run.manifest.read_text(encoding="utf-8")))
    dataset = DatasetDir(work_dir / "datasets" / manifest.dataset_id)
    frozen, cases = frozen_cases(dataset)
    if frozen.manifest_sha256 != manifest.manifest_sha256:
        raise ValueError("The dataset changed after this run recorded its manifest hash")
    wanted = {case_id for case_id, _ in manifest.planned_matrix}
    return manifest, dataset, [case for case in cases if case.id in wanted]


def scored_rows(run: RunDir, manifest: RunManifest, cases: list[Case], catalog: Catalog) -> list[Score]:
    """Score every planned row. A missing terminal row means the run is incomplete."""
    predictions = load_predictions(run.predictions)
    missing = [key for key in manifest.planned_matrix if tuple(key) not in predictions]
    if missing:
        raise ValueError(f"{len(missing)} planned rows have no terminal result, starting with {missing[0]}. Resume the run.")
    by_id = {case.id: case for case in cases}
    entities = EntityIndex.build(catalog)
    scores = []
    for case_id, arm in manifest.planned_matrix:
        result, case = predictions[(case_id, arm)], by_id[case_id]
        if (result.input_sha256, result.config_sha256) != (case.sha256, manifest.arm_digests[arm]):
            raise ValueError(f"Prediction for {case_id} / {arm} was made with different audio or settings")
        scores.append(score_case(case, result, entities, manifest.analysis.boundary_window,
                                 manifest.analysis.word_scripts))
    return scores


def costs(dataset: DatasetDir, manifest: RunManifest, scores: list[Score]) -> list[CostRow]:
    """Observed TTS credits from the render ledger and estimated ASR charges from audio duration."""
    rows = []
    events = parse_rows(RenderEvent, dataset.render_events) if dataset.render_events.exists() else []
    for strategy in sorted({event.strategy for event in events}):
        chosen = [event for event in events if event.strategy == strategy and event.status == "ok"]
        billed = [event for event in chosen if not event.cache_hit]
        rows.append(CostRow(stage="tts", item=strategy, calls=len(billed),
                            cache_hits=len(chosen) - len(billed), characters=sum(e.characters for e in billed),
                            observed_credits=sum(e.character_cost or 0 for e in billed)))
    for arm in manifest.arm_digests:
        called = [s for s in scores if s.arm == arm and s.latency_seconds is not None]
        minutes = sum(s.audio_duration_ms for s in called) / 60000
        price = manifest.arm_configs[arm].get("usd_per_audio_minute")
        rows.append(CostRow(stage="asr", item=arm, calls=len(called), audio_minutes=round(minutes, 4),
                            estimated_usd=None if price is None else round(minutes * price, 4)))
    return rows


def detected_languages(scores: list[Score]) -> list[DetectedLanguageRow]:
    counts = Counter((s.arm, s.language_set, s.source_type, s.detected_language) for s in scores if s.detected_language)
    return [DetectedLanguageRow(arm=a, language_set=l, source_type=s, detected_language=d, cases=n)
            for (a, l, s, d), n in sorted(counts.items())]


def score(run: RunDir, work_dir: Path, config: StudyConfig) -> dict:
    """Write deterministic scores, the summary and every figure table from persisted results."""
    manifest, dataset, cases = load_run(run, work_dir)
    scores = scored_rows(run, manifest, cases, Catalog.load(config.path(config.dataset.catalog)))
    settings = manifest.analysis
    summary = analysis.summarize(scores, settings.primary_arms, settings.draws, settings.seed)
    write_csv(run.scores, [row.row() for row in scores])
    write_csv(run.summary, [row.row() for row in summary])
    tables: dict[str, list[Record]] = {
        **{name: [row for row in summary if keep(row)] for name, keep in HEADLINE_FIGURES.items()},
        "status_counts": analysis.status_counts(scores), "latency": analysis.latency(scores),
        "failure_examples": analysis.error_audit(scores, settings.error_audit_size, settings.seed)
        if {"whole", "stitched"} <= {s.source_type for s in scores} else [],
        "corpus_flow": corpus_flow(dataset), "costs": costs(dataset, manifest, scores),
        "detected_language": detected_languages(scores),
    }
    for name, rows in tables.items():
        if rows:
            write_csv(run.figures / f"{name}.csv", [row.row() for row in rows])
    return {"run_id": run.run_id, "scores": len(scores), "summary_rows": len(summary),
            "figure_tables": sorted(name for name, rows in tables.items() if rows)}


def percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.2f}"


def report(run: RunDir, work_dir: Path, evidence: Path | None, config: StudyConfig | None = None) -> dict:
    """Write a Markdown report from the saved tables and optionally export publishable evidence."""
    from evals.shared.artifacts import read_csv

    manifest, dataset, _ = load_run(run, work_dir)
    if not run.summary.exists():
        raise ValueError("Score the run before reporting")
    number = lambda text: float(text) if text else None  # noqa: E731
    label = "FIXTURE WIRING CHECK, NOT EVIDENCE" if manifest.fixture_only else "live run"
    lines = [f"# Run {run.run_id} ({label})", "",
             f"Dataset `{manifest.dataset_id}`, manifest `{manifest.manifest_sha256[:12]}`, "
             f"revision `{manifest.provenance.git_revision[:12]}`"
             f"{' with uncommitted changes' if manifest.provenance.git_dirty else ''}.", "",
             "## Status", "", "| Arm | Status | Cases | Planned |", "| --- | --- | ---: | ---: |"]
    lines += [f"| {r['arm']} | {r['status']} | {r['cases']} | {r['planned']} |"
              for r in read_csv(run.figures / "status_counts.csv")]
    delta_file = run.figures / "paired_delta.csv"
    if delta_file.exists():
        lines += ["", "## Stitched minus whole, common population", "",
                  "| Language set | Arm | Metric | Whole % | Stitched % | Δ pp | 95% interval | Units | Families |",
                  "| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |"]
        for r in read_csv(delta_file):
            if r["population"] == "common" and r["metric"] in analysis.HEADLINE:
                interval = f"{percent(number(r['ci_low']))} to {percent(number(r['ci_high']))}"
                lines.append(f"| {r['language_set']} | {r['arm']} | {r['metric']} | {percent(number(r['whole']))} | "
                             f"{percent(number(r['stitched']))} | {percent(number(r['value']))} | {interval} | "
                             f"{r['n_units']} | {r['n_families']} |")
    lines += ["", "## Latency at the recognizer boundary", "", "| Arm | Sample | Calls | p50 s | p95 s | Clip-time ratio |",
              "| --- | --- | ---: | ---: | ---: | ---: |"]
    lines += [f"| {r['arm']} | {r['sample']} | {r['calls']} | {r['p50_seconds'][:6]} | {r['p95_seconds'][:6]} | "
              f"{r['clip_time_ratio'][:6]} |" for r in read_csv(run.figures / "latency.csv")]
    write_bytes(run.report, ("\n".join(lines) + "\n").encode("utf-8"))
    exported = export_evidence(run, dataset, evidence) if evidence else []
    return {"report": str(run.report), "evidence_files": len(exported)}


def export_evidence(run: RunDir, dataset: DatasetDir, evidence: Path, inputs: dict[Path, str] | None = None) -> list[Path]:
    """Copy tracked-format evidence and write its checksums. JSON manifests become one-row JSONL."""
    target = evidence / run.run_id
    if target.exists():
        shutil.rmtree(target)
    copies = {
        dataset.cases: "dataset/cases.jsonl", dataset.audit: "dataset/audit.jsonl",
        dataset.render_events: "dataset/render_events.jsonl", run.predictions: "predictions.jsonl",
        run.events: "events.jsonl", run.scores: "scores.csv", run.summary: "summary.csv", run.report: "report.md",
        run.derivations: "derivations.jsonl", run.entity_scores: "entity_scores.csv", **(inputs or {}),
        **{path: f"figure-data/{path.name}" for path in sorted(run.figures.glob("*.csv"))},
    }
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


def replay(run: RunDir, work_dir: Path, case_id: str) -> dict:
    """Show the approved audio, reference, and every arm's saved output for one case."""
    manifest, dataset, cases = load_run(run, work_dir)
    case = next((c for c in cases if c.id == case_id), None)
    if case is None:
        raise ValueError(f"{case_id} is not part of run {run.run_id}")
    predictions = load_predictions(run.predictions)
    audit = next((row for row in read_rows(dataset.audit) if row["audit_id"] == case.audit_id), {})
    return {
        "case_id": case.id, "audio": str(dataset.root / case.media), "sha256": case.sha256,
        "duration_ms": case.duration_ms, "source_type": case.source_type, "voice": case.speaker_or_voice_id,
        "reference": case.reference, "intended_reference": case.intended_reference,
        "audit": {key: audit.get(key) for key in ("decision", "reviewer_id", "flags", "heard_relaxed_cer")},
        "outputs": {arm: {"status": row.status, "prediction": row.prediction, "attempts": row.attempt_count,
                          "latency_seconds": row.latency_seconds, "error_code": row.error_code,
                          "detected_language": row.detected_language}
                    for (identifier, arm), row in predictions.items() if identifier == case.id},
    }
