"""Command line for the translation studies: plan, freeze, run, score, report, replay."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from evals.shared.records import Identifier
from evals.studies.config import ROOT, secret_settings
from evals.translation import corpus, study
from evals.translation.config import StudyConfig

STAGES = ("plan", "freeze", "run", "score", "report", "replay")
NEEDS = {"freeze": ("dataset_id",), "run": ("dataset_id", "run_id"), "score": ("run_id",), "report": ("run_id",),
         "replay": ("run_id", "sentence_id")}


def identifier(value: str) -> str:
    return TypeAdapter(Identifier).validate_python(value)


def stage(args, config: StudyConfig) -> dict:
    missing = [f"--{name.replace('_', '-')}" for name in NEEDS.get(args.stage, ()) if not getattr(args, name)]
    if missing:
        raise ValueError(f"{' and '.join(missing)} required")
    dataset = corpus.DatasetDir(args.work_dir / "datasets" / identifier(args.dataset_id)) if args.dataset_id else None
    run = study.RunDir(args.work_dir / "runs" / identifier(args.run_id)) if args.run_id else None
    progress = (lambda row: print(row.arm, row.sentence_id, row.repetition, row.status, file=sys.stderr, flush=True)) \
        if args.verbose else None
    match args.stage:
        case "plan":
            sentences = corpus.build(config)
            return {"study": config.study, "sentences": len(sentences),
                    "requests": {split: {name: arm.repetitions * sum(s.split == split for s in sentences)
                                         for name, arm in config.arms.items()}
                                 for split in sorted({s.split for s in sentences})},
                    "max_calls": config.run.max_calls}
        case "freeze":
            frozen = corpus.freeze(dataset, config)
            return {key: value for key, value in frozen.row().items() if key != "provenance"}
        case "run":
            return study.execute(run, dataset, config, {} if args.dry_run else secret_settings(), args.split,
                                 set(args.arm), args.retry_failed, args.dry_run, progress)
        case "score":
            return study.score(run, args.work_dir, config)
        case "report":
            return study.report(run, args.work_dir, args.evidence_dir, config, args.config.resolve())
        case "replay":
            return study.replay(run, args.work_dir, args.sentence_id)
    raise ValueError(f"Unknown stage {args.stage}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, default=ROOT / "output/translation/gender")
    parser.add_argument("--dataset-id")
    parser.add_argument("--run-id")
    parser.add_argument("--split", help="Frozen split to run. Defaults to the scored split.")
    parser.add_argument("--arm", action="append", default=[], help="Limit a run to these arms. Can be repeated.")
    parser.add_argument("--retry-failed", action="store_true", help="Attempt failed rows again.")
    parser.add_argument("--dry-run", action="store_true", help="Print the planned work without provider calls.")
    parser.add_argument("--sentence-id", help="Sentence to replay.")
    parser.add_argument("--evidence-dir", type=Path, help="Export publishable evidence here during report.")
    parser.add_argument("--verbose", action="store_true", help="Print progress to standard error.")
    args = parser.parse_args()
    try:
        print(json.dumps(stage(args, StudyConfig.load(args.config)), ensure_ascii=False, indent=2))
    except ValidationError as error:
        first = error.errors()[0]
        print(f"{args.stage}: {'.'.join(str(p) for p in first['loc'])}: {first['msg']}", file=sys.stderr)
        return 1
    except (KeyError, OSError, ValueError, RuntimeError) as error:
        print(f"{args.stage}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
