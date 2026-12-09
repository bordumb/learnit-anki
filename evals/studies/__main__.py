"""Command line for the speech studies: plan, prepare, audit, review, freeze, run, score, report, replay."""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from pydantic import ValidationError

from evals.asr.scoring import EntityIndex
from evals.shared.records import Catalog, Identifier, ScriptSet, parse_rows
from evals.studies import asr_benchmark, asr_biasing, corpus
from evals.studies.config import ROOT, StudyConfig, secret_settings
from evals.tts.audit import FixtureListener, Listener, Review, ScribeListener
from evals.tts.render import FixtureSynthesizer, Synthesizer

STAGES = ("plan", "prepare", "audit", "review", "freeze", "run", "score", "report", "replay")


def identifier(value: str) -> str:
    from pydantic import TypeAdapter

    return TypeAdapter(Identifier).validate_python(value)


def synthesizer(config: StudyConfig, secrets: dict[str, str]) -> Synthesizer:
    if config.tts.provider == "fixture":
        return FixtureSynthesizer()
    if not secrets.get("ELEVENLABS_API_KEY"):
        raise ValueError("Set ELEVENLABS_API_KEY in the local .env before rendering")
    if not shutil.which("ffmpeg"):
        raise ValueError("Install FFmpeg before rendering ElevenLabs audio")
    from evals.tts.elevenlabs import ElevenLabsSynthesizer

    return ElevenLabsSynthesizer(secrets["ELEVENLABS_API_KEY"])


def listener(config: StudyConfig, secrets: dict[str, str], dataset: corpus.DatasetDir) -> Listener:
    if config.audit.listener == "fixture":
        return FixtureListener()
    if not secrets.get("ELEVENLABS_API_KEY"):
        raise ValueError("Set ELEVENLABS_API_KEY in the local .env before the machine audit")
    return ScribeListener(secrets["ELEVENLABS_API_KEY"], config.audit.model, dataset.listener_cache)


def reference_catalog(config: StudyConfig) -> Catalog:
    """Every entity a script may name: the runtime catalog plus, in a biasing study, the scoring-only names."""
    catalog = Catalog.load(config.path(config.dataset.catalog))
    return catalog.merged(Catalog.load(config.path(config.biasing.gold))) if config.biasing else catalog


def render_matrix(args, config: StudyConfig, secrets: dict[str, str]) -> tuple[list[corpus.Clip], dict[str, str]]:
    scripts = ScriptSet.load(config.path(config.dataset.scripts))
    reference_catalog(config).require(scripts)
    voices = config.tts.resolved_voices(secrets, args.voice_count)
    return corpus.build_matrix(scripts.select(args.split or "dev", args.script_id), voices, config.tts), voices


def stage(args, config: StudyConfig) -> dict:
    secrets = secret_settings() if args.stage in ("prepare", "audit", "run") else {}
    datasets, runs = args.work_dir / "datasets", args.work_dir / "runs"
    dataset = corpus.DatasetDir(datasets / identifier(args.dataset_id)) if args.dataset_id else None
    run = asr_benchmark.RunDir(runs / identifier(args.run_id)) if args.run_id else None
    needs = {"prepare": dataset, "audit": dataset, "review": dataset, "freeze": dataset, "run": dataset and run,
             "score": run, "report": run, "replay": run and args.case_id}
    if args.stage in needs and not needs[args.stage]:
        raise ValueError({"run": "--dataset-id and --run-id are required", "replay": "--run-id and --case-id are required",
                          "score": "--run-id is required", "report": "--run-id is required"}.get(
                              args.stage, "--dataset-id is required"))
    progress = (lambda *parts: print(*parts, file=sys.stderr, flush=True)) if args.verbose else None
    study = asr_biasing if config.biasing else asr_benchmark
    match args.stage:
        case "plan":
            matrix, voices = render_matrix(args, config, {})
            return {**corpus.plan(matrix, config.tts).row(), "voices_used": list(voices),
                    "asr_arms": list(config.asr.arms), "max_asr_calls": config.asr.max_calls,
                    "planned_asr_rows": len(matrix) * len(config.asr.arms)}
        case "prepare" if args.source:
            source = config.external[args.source]
            cases = corpus.import_external(args.source, source, config.path(source.manifest), dataset)
            return {"dataset_id": dataset.dataset_id, "imported": len(cases), "audit": str(dataset.audit)}
        case "prepare":
            matrix, _ = render_matrix(args, config, secrets)
            summary = corpus.plan(matrix, config.tts)
            if args.dry_run:
                return {"dry_run": True, **summary.row()}
            cases = corpus.prepare(matrix, synthesizer(config, secrets), dataset, args.work_dir.parent / "tts-cache",
                                   config.tts, config.dataset.source_url, config.dataset.license, progress)
            return {**summary.row(), "prepared_clips": len(cases), "audit": str(dataset.audit),
                    "listening_sheet": str(dataset.sheet)}
        case "audit":
            entities = EntityIndex.build(reference_catalog(config))
            decisions = corpus.machine_audit(dataset, listener(config, secrets, dataset), entities, config.audit,
                                             (lambda record: progress(record.audit_id, record.decision, record.flags))
                                             if progress else None)
            return {"dataset_id": dataset.dataset_id, "decisions": dict(decisions),
                    "flow": [row.row() for row in corpus.corpus_flow(dataset)], "listening_sheet": str(dataset.sheet)}
        case "review":
            if args.from_dataset:
                corpus.revise(corpus.DatasetDir(datasets / identifier(args.from_dataset)), dataset)
            summary = (corpus.apply_reviews(dataset, parse_rows(Review, args.reviews)) if args.reviews
                       else corpus.review_summary(dataset))
            return {**summary.row(), "listening_sheet": str(dataset.sheet)}
        case "freeze":
            voices = config.tts.resolved_voices({})
            frozen = corpus.freeze(dataset, asr_benchmark.describe_freeze(dataset, config, voices))
            return {key: value for key, value in frozen.row().items() if key != "planned_matrix"} | {
                "planned_rows": len(frozen.planned_matrix)}
        case "run":
            return asr_benchmark.execute(run, dataset, config, secrets, args.split, set(args.arm), args.retry_failed,
                                         args.dry_run, (lambda row: progress(row.arm, row.id, row.status))
                                         if progress else None)
        case "score":
            return study.score(run, args.work_dir, config)
        case "report":
            return study.report(run, args.work_dir, args.evidence_dir, config)
        case "replay":
            return study.replay(run, args.work_dir, args.case_id)
    raise ValueError(f"Unknown stage {args.stage}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, default=ROOT / "output/speech/asr-benchmark")
    parser.add_argument("--dataset-id")
    parser.add_argument("--run-id")
    parser.add_argument("--split", help="Script split to render, or frozen split to run. Rendering defaults to dev.")
    parser.add_argument("--voice-count", type=int)
    parser.add_argument("--script-id", action="append", default=[])
    parser.add_argument("--source", help="Import a configured external source instead of rendering.")
    parser.add_argument("--arm", action="append", default=[], help="Limit a run to these arms. Can be repeated.")
    parser.add_argument("--retry-failed", action="store_true", help="Attempt timed-out and provider-error rows again.")
    parser.add_argument("--dry-run", action="store_true", help="Print the planned work without provider calls.")
    parser.add_argument("--case-id", help="Case to replay.")
    parser.add_argument("--from-dataset", help="Audited dataset to open as a new revision for human listening.")
    parser.add_argument("--reviews", type=Path, help="Review rows downloaded from the listening sheet.")
    parser.add_argument("--evidence-dir", type=Path, help="Export publishable evidence here during report.")
    parser.add_argument("--verbose", action="store_true", help="Print progress to standard error.")
    args = parser.parse_args()
    try:
        print(json.dumps(stage(args, StudyConfig.load(args.config)), ensure_ascii=False, indent=2))
    except ValidationError as error:
        first = error.errors()[0]
        print(f"{args.stage}: {'.'.join(str(p) for p in first['loc'])}: {first['msg']}", file=sys.stderr)
        return 1
    except (KeyError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"{args.stage}: {error}", file=sys.stderr)
        return 1
    except Exception as error:  # Provider errors can carry request bodies, so print the type and status only.
        response = getattr(error, "response", None)
        status = f" (HTTP {response.status_code})" if response is not None else ""
        print(f"{args.stage}: {type(error).__name__}{status}. See the local stage ledger.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
