"""Prepare annotated column crops and score the separate Apple Vision comparison."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import combinations
import json
from math import ceil, floor
from pathlib import Path

from PIL import Image

from evals.ocr.prepare import write_jsonl
from evals.ocr.run import digest, records
from evals.ocr.score import load_apple_scores, load_ledger, paired, score_page, summarize
from evals.transcription import normalize

SPLITS = ("pilot", "heldout")
SMALL_MARGIN = 2
MARGIN_FRACTION = 0.12
MAX_MARGIN = 12


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def vertical_pages(study, split):
    manifest = study / f"{split}.jsonl"
    lock = read_json(study / "cohort-lock.json")["splits"][split]
    if not lock["review_complete"] or digest(manifest) != lock["manifest_sha256"]:
        raise ValueError(f"{split} manifest does not match its reviewed lock")
    return [case for case in records(manifest) if case["writing_direction"] == "vertical"]


def crop_bounds(polygon, original_size, prepared_size):
    width, height = prepared_size
    original_width, original_height = original_size
    x, y = zip(*polygon)
    left, right = min(x) * width / original_width, max(x) * width / original_width
    top, bottom = min(y) * height / original_height, max(y) * height / original_height
    margin = min(MAX_MARGIN, max(SMALL_MARGIN, ceil(MARGIN_FRACTION * min(right - left, bottom - top))))
    box = max(0, floor(left) - margin), max(0, floor(top) - margin), min(width, ceil(right) + margin), min(height, ceil(bottom) + margin)
    if not (box[0] < box[2] and box[1] < box[3]):
        raise ValueError(f"Invalid crop for polygon {polygon}")
    return box


def prepare(study, output):
    inventory = {row["id"]: row for row in records(study / "inventory.jsonl")}
    media = output / "media"
    media.mkdir(parents=True, exist_ok=True)
    for split in SPLITS:
        crops = []
        for case in vertical_pages(study, split):
            page_id = case["id"]
            lines = inventory[page_id]["lines"]
            lines_by_id = {line["polygon_id"]: line for line in lines}
            if "reference_review" in case:
                lines = [lines_by_id[key] for key in case["reference_review"]["order"]]
            if "\n".join(line["text"] for line in lines) != case["reference"]:
                raise ValueError(f"{page_id} line order does not match the locked reference")
            source = study / case["media"]
            if digest(source) != case["sha256"] or "exif_rotation" in case["flags"]:
                raise ValueError(f"{page_id} needs verified pixels and annotation orientation")
            with Image.open(source) as image:
                if list(image.size) != case["prepared_size"]:
                    raise ValueError(f"{page_id} size does not match the manifest")
                for index, line in enumerate(lines):
                    crop_id = f"{page_id}-column-{index + 1:02d}"
                    target = media / f"{crop_id}.png"
                    box = crop_bounds(line["polygon"], case["original_size"], image.size)
                    image.crop(box).save(target)
                    crops.append({
                        "id": crop_id, "page_id": page_id, "media": str(target.relative_to(output)),
                        "sha256": digest(target), "source_sha256": case["sha256"],
                        "polygon_id": line["polygon_id"], "box": box,
                    })
        write_jsonl(output / f"{split}-crops.jsonl", crops)
        print(f"{split}: {len(crops)} annotated regions", flush=True)


def score_crops(study, output):
    for split in SPLITS:
        pages = vertical_pages(study, split)
        manifest = output / f"{split}-crops.jsonl"
        crops = records(manifest)
        ledger, settings = load_ledger(
            "apple", output / f"apple-{split}-crops.jsonl", {crop["id"]: crop for crop in crops}, digest(manifest),
        )
        by_page = {page["id"]: [] for page in pages}
        for crop in crops:
            by_page[crop["page_id"]].append(ledger[crop["id"]])
        scores = []
        for page in pages:
            results = by_page[page["id"]]
            if len(results) != page["line_count"]:
                raise ValueError(f"Incomplete crops for {page['id']}")
            text = "\n".join(row["prediction"] for row in results if row["status"] == "ok")
            failures = sum(row["status"] == "provider_error" for row in results)
            result = {
                "status": "ok" if normalize(text) else ("provider_error" if failures else "empty"),
                "prediction": text,
                "latency_seconds": sum(row["latency_seconds"] for row in results),
                "attempt_count": sum(row["attempt_count"] for row in results),
                "first_in_session": any(row["first_in_session"] for row in results),
                "attempts": [attempt for row in results for attempt in row["attempts"]],
            }
            scores.append(score_page(page, result))
        counts = Counter(row["status"] for row in ledger.values())
        write_json(output / f"apple-{split}-manual-scores.json", {
            "manifest_sha256": digest(study / f"{split}.jsonl"),
            "crop_manifest_sha256": digest(manifest),
            "settings": settings,
            "regions": {"total": len(crops), **{key: counts[key] for key in ("ok", "empty", "provider_error")}},
            "pages": scores,
        })


def compare(study, output, apple_export, google_ledgers, report):
    comparison = {}
    for split in SPLITS:
        cases = records(study / f"{split}.jsonl")
        selected = vertical_pages(study, split)
        manifest_hash = digest(study / f"{split}.jsonl")
        apple_rows, apple = load_apple_scores(
            cases, manifest_hash, apple_export / f"apple-{split}-summary.json",
            apple_export / f"apple-{split}-pages.json",
        )
        apple_by_id = {row["id"]: row for row in apple_rows}
        google, google_settings = load_ledger(
            "google", google_ledgers / f"google-{split}.jsonl", {case["id"]: case for case in cases}, manifest_hash,
        )
        manual = read_json(output / f"apple-{split}-manual-scores.json")
        rows = {
            "apple_whole_page": [apple_by_id[case["id"]] for case in selected],
            "apple_manual_columns": manual["pages"],
            "google_whole_page": [score_page(case, google[case["id"]]) for case in selected],
        }
        if manual["manifest_sha256"] != manifest_hash or any(
            [row["id"] for row in scores] != [case["id"] for case in selected]
            for scores in rows.values()
        ):
            raise ValueError(f"Comparison arms do not match the reviewed {split} pages")
        for whole, crop in zip(rows["apple_whole_page"], manual["pages"], strict=True):
            if whole["chars"] != crop["chars"] or not 0 <= crop["edits"] == sum(crop["edit_operations"].values()):
                raise ValueError(f"Invalid cropped page score: {whole['id']}")
        nonempty = {}
        for arm, scores in rows.items():
            kept = [(case, row) for case, row in zip(selected, scores, strict=True) if row["status"] == "ok"]
            nonempty[arm] = summarize(*zip(*kept)) if kept else summarize([], [])
        contrasts = {}
        for left, right in combinations(rows, 2):
            stats = paired(selected, rows[left], rows[right])
            contrasts[f"{right}_minus_{left}"] = {
                "cer_difference": stats["google_minus_apple_cer"], "cer_ci95": stats["cer_ci95"],
                "major_failure_rate_difference": stats["google_minus_apple_major_failure_rate"],
                "major_failure_rate_ci95": stats["major_failure_rate_ci95"],
                "bootstrap_draws": stats["bootstrap_draws"],
            }
        comparison[split] = {
            "manifest_sha256": manifest_hash, "crop_manifest_sha256": manual["crop_manifest_sha256"],
            "settings": {"apple_whole_page": apple["settings"], "apple_manual_columns": manual["settings"],
                         "google_whole_page": google_settings},
            "regions": manual["regions"],
            "blank_pages_recovered": sum(left["status"] == "empty" and right["status"] == "ok"
                                         for left, right in zip(rows["apple_whole_page"], manual["pages"])),
            "arms": {provider: summarize(selected, scores) for provider, scores in rows.items()},
            "nonempty_pages_by_arm": nonempty,
            "contrasts": contrasts,
        }
    write_json(report, comparison)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "score", "compare"))
    parser.add_argument("study", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--apple-export", type=Path)
    parser.add_argument("--google-ledgers", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.study, args.output)
    elif args.action == "score":
        score_crops(args.study, args.output)
    else:
        if not (args.apple_export and args.google_ledgers and args.report):
            parser.error("compare requires --apple-export, --google-ledgers and --report")
        compare(args.study, args.output, args.apple_export, args.google_ledgers, args.report)


if __name__ == "__main__":
    main()
