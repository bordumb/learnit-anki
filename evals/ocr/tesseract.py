"""Benchmark Tesseract on the original JaWildText whole-page inputs."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import time

from evals.ocr.columns import SPLITS, read_json, write_json
from evals.ocr.run import completed_attempts, digest, records
from evals.ocr.score import load_apple_scores, load_ledger, paired, score_page, summarize
from evals.transcription import normalize

MODEL_REVISION = "e12c65a915945e4c28e237a9b52bc4a8f39a0cec"
MODEL_HASHES = {
    "jpn": "36bdf9ac823f5911e624c30d0553e890b8abc7c31a65b3ef14da943658c40b79",
    "jpn_vert": "1258be6eb2a9851f18043234ad18cca13ed32690bfff62b335c898bbea371548",
}
ROUTES = {"horizontal": ("jpn", 3), "vertical": ("jpn_vert", 5)}
TIMEOUT = 60


def locked_cases(study, split):
    manifest = study / f"{split}.jsonl"
    settings = read_json(study / "cohort-lock.json")["splits"][split]
    sha = digest(manifest)
    if not settings["review_complete"] or settings["manifest_sha256"] != sha:
        raise ValueError(f"{split} does not match its reviewed manifest")
    return records(manifest), sha


def recognize(raster, direction, tessdata):
    lang, psm = ROUTES[direction]
    start = time.monotonic()
    cmd = [
        "tesseract", "stdin", "stdout", "--tessdata-dir", str(tessdata),
        "-l", lang, "--oem", "1", "--psm", str(psm),
    ]
    try:
        result = subprocess.run(
            cmd, input=raster, capture_output=True, timeout=TIMEOUT,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        )
    except subprocess.TimeoutExpired:
        return {"status": "provider_error", "prediction": "", "timeout": True,
                "latency_seconds": time.monotonic() - start}
    text = result.stdout.decode("utf-8") if result.returncode == 0 else ""
    return {
        "status": "provider_error" if result.returncode else ("ok" if normalize(text) else "empty"),
        "prediction": text, "exit_code": result.returncode, "latency_seconds": time.monotonic() - start,
    }


def run(study, output, tessdata, workers, vertical_control, horizontal_control):
    import hashlib

    if any(digest(tessdata / f"{lang}.traineddata") != sha for lang, sha in MODEL_HASHES.items()):
        raise ValueError("Tesseract model hashes do not match the pinned release")
    settings = {
        "version": subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0],
        "model_revision": MODEL_REVISION, "model_sha256": MODEL_HASHES, "oem": 1,
        "routes": {direction: list(route) for direction, route in ROUTES.items()},
        "route_source": "reviewed manifest page direction", "workers": workers, "omp_thread_limit": 1,
        "timeout_seconds": TIMEOUT,
    }
    for direction, control in (("vertical", vertical_control), ("horizontal", horizontal_control)):
        result = recognize(control.read_bytes(), direction, tessdata)
        if result["status"] != "ok":
            raise ValueError(f"{direction} preflight returned {result['status']}")
    output.mkdir(parents=True, exist_ok=True)
    for split in SPLITS:
        cases, manifest_hash = locked_cases(study, split)
        index = {case["id"]: case for case in cases}
        ledger = output / f"tesseract-{split}.jsonl"
        ledger.touch(mode=0o600, exist_ok=True)
        with ledger.open("a+b") as target:
            fcntl.flock(target, fcntl.LOCK_EX | fcntl.LOCK_NB)
            target.seek(0)
            done = set()
            while line := target.readline():
                if not line.endswith(b"\n"):
                    target.truncate(target.tell() - len(line))
                    break
                row = json.loads(line)
                case_id = row["id"]
                if (case_id not in index or case_id in done or row["manifest_sha256"] != manifest_hash
                        or row["settings"] != settings or row["provider"] != "tesseract"
                        or row["image_sha256"] != index[case_id]["sha256"]):
                    raise ValueError(f"Cannot resume mismatched Tesseract ledger entry {case_id}")
                done.add(case_id)

            def recognize_case(_, case):
                raster = (study / case["media"]).read_bytes()
                if hashlib.sha256(raster).hexdigest() != case["sha256"]:
                    raise ValueError(f"Prepared image hash mismatch for {case['id']}")
                attempt = recognize(raster, case["writing_direction"], tessdata)
                return dict(attempt, id=case["id"], provider="tesseract", settings=settings,
                            manifest_sha256=manifest_hash, image_sha256=case["sha256"],
                            attempt_count=1, first_in_session=True, attempts=[attempt])

            for _, case, row in completed_attempts(
                [case for case in cases if case["id"] not in done], recognize_case, workers,
            ):
                target.write((json.dumps(row, ensure_ascii=False) + "\n").encode())
                target.flush()
                done.add(case["id"])
                if len(done) % 25 == 0 or len(done) == len(cases):
                    print(f"tesseract {split}: {len(done)}/{len(cases)}", flush=True)


def compare(study, output, apple_export, manual_export, google_ledgers, report):
    result = {}
    for split in SPLITS:
        cases, sha = locked_cases(study, split)
        by_id = {case["id"]: case for case in cases}
        apple, apple_summary = load_apple_scores(
            cases, sha, apple_export / f"apple-{split}-summary.json", apple_export / f"apple-{split}-pages.json",
        )
        google, google_settings = load_ledger("google", google_ledgers / f"google-{split}.jsonl", by_id, sha)
        tess, tess_settings = load_ledger("tesseract", output / f"tesseract-{split}.jsonl", by_id, sha)
        manual = read_json(manual_export / f"apple-{split}-manual-scores.json")
        vertical = [case for case in cases if case["writing_direction"] == "vertical"]
        if manual["manifest_sha256"] != sha or [r["id"] for r in manual["pages"]] != [c["id"] for c in vertical]:
            raise ValueError(f"Invalid manual crop scores for {split}")

        arms = {"apple_whole_page": apple, "tesseract_whole_page": [score_page(c, tess[c["id"]]) for c in cases],
                "google_whole_page": [score_page(c, google[c["id"]]) for c in cases]}
        settings = {"apple_whole_page": apple_summary["settings"], "tesseract_whole_page": tess_settings,
                    "google_whole_page": google_settings, "apple_manual_columns": manual["settings"]}
        strata = {}
        for direction in ("all", "horizontal", "vertical"):
            indices = [i for i, c in enumerate(cases) if direction == "all" or c["writing_direction"] == direction]
            subset = [cases[i] for i in indices]
            scores = {arm: [rows[i] for i in indices] for arm, rows in arms.items()}
            if direction == "vertical":
                scores["apple_manual_columns"] = manual["pages"]
            comparisons = {}
            for arm, rows in scores.items():
                if arm == "tesseract_whole_page":
                    continue
                stats = paired(subset, rows, scores["tesseract_whole_page"])
                comparisons[f"tesseract_minus_{arm}"] = {
                    "cer_difference": stats["google_minus_apple_cer"], "cer_ci95": stats["cer_ci95"],
                    "major_failure_rate_difference": stats["google_minus_apple_major_failure_rate"],
                    "major_failure_rate_ci95": stats["major_failure_rate_ci95"],
                    "bootstrap_draws": stats["bootstrap_draws"],
                }
            strata[direction] = {"arms": {arm: summarize(subset, rows) for arm, rows in scores.items()},
                                 "contrasts": comparisons}
        result[split] = {"manifest_sha256": sha, "settings": settings, "strata": strata}
    write_json(report, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)
    runner = subparsers.add_parser("run")
    scorer = subparsers.add_parser("compare")
    for subparser in (runner, scorer):
        subparser.add_argument("study", type=Path)
        subparser.add_argument("output", type=Path)
    runner.add_argument("--tessdata", type=Path, required=True)
    runner.add_argument("--workers", type=int, default=6, choices=range(1, 9))
    runner.add_argument("--vertical-control", type=Path, required=True)
    runner.add_argument("--horizontal-control", type=Path, required=True)
    for name in ("apple-export", "manual-export", "google-ledgers", "report"):
        scorer.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "run":
        run(args.study, args.output, args.tessdata, args.workers, args.vertical_control, args.horizontal_control)
    else:
        compare(args.study, args.output, args.apple_export, args.manual_export, args.google_ledgers, args.report)


if __name__ == "__main__":
    main()
