"""Development only: how the corrector's thresholds trade repairs against false edits.

Replays saved development transcripts (this study's pilot and Study 1's final run) through the
corrector at every threshold pair and writes ``evidence/development/threshold_grid.csv``.
No provider is contacted and no final clip is read. Run from the repository root:

    PYTHONPATH=. uv run python docs/papers/japanese-asr-contextual-biasing/threshold_grid.py
"""

import csv
import hashlib
from collections import Counter
from pathlib import Path

from evals.asr.biasing import EntityMatcher
from evals.asr.correction import CorrectionSettings, Corrector
from evals.asr.runner import load_predictions
from evals.shared.records import Case, Catalog, parse_rows

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PILOT = HERE / "evidence/pilot-v1-run1"
STUDY_1 = ROOT / "docs/papers/japanese-asr-benchmark/evidence/final-v1-human-run1"
STUDY_1_CATALOG = ROOT / "data/speech/asr-benchmark/catalog.jsonl"
OUT = HERE / "evidence/development"
POOLS = {"pilot": (PILOT, ("auto", "bilingual_keywords")), "study1": (STUDY_1, ("gpt-transcribe-hint", "whisper-auto"))}
DISTANCES, MARGINS = (0.10, 0.15, 0.20, 0.25, 0.30), (0.05, 0.10, 0.15, 0.20)
BASE = dict(scripts=("KATAKANA", "LATIN"), max_tokens=5, top_k=5)


def transcripts(runtime: Catalog) -> list[tuple[str, str, frozenset[str]]]:
    """Every usable development transcript as (pool, text, expected entity IDs in this study's catalog)."""
    by_name = {entity.display_name: entity.entity_id for entity in runtime.entities}
    earlier = {entity.entity_id: entity.display_name for entity in Catalog.load(STUDY_1_CATALOG).entities}
    found = []
    for pool, (folder, arms) in POOLS.items():
        cases = {case.id: case for case in parse_rows(Case, folder / "dataset/cases.jsonl")}
        for (case_id, arm), row in load_predictions(folder / "predictions.jsonl").items():
            if arm in arms and row.prediction:
                ids = cases[case_id].expected_entity_ids
                expected = ids if pool == "pilot" else [by_name.get(earlier[i], f"study1:{i}") for i in ids]
                found.append((f"{pool}:{arm}", row.prediction, frozenset(expected)))
    return found


def main() -> None:
    runtime, gold = Catalog.load(PILOT / "inputs/catalog.jsonl"), Catalog.load(PILOT / "inputs/gold.jsonl")
    matcher = EntityMatcher.build(runtime.merged(gold), ("LATIN", "KATAKANA"))
    runtime_ids = {entity.entity_id for entity in runtime.entities}
    named = lambda text: {next(iter(m.entity_ids)) for m in matcher.mentions(text) if len(m.entity_ids) == 1}  # noqa: E731
    pool = transcripts(runtime)
    table = []
    for representation in ("phonetic", "lexical"):
        # The chosen span and its ranking do not depend on the thresholds, so each transcript is ranked once.
        open_settings = CorrectionSettings(representation=representation, max_distance=1.0, min_margin=0.0, **BASE)
        corrector, ranked = Corrector.build(runtime, open_settings), {}
        for _, text, _ in pool:
            if text not in ranked:
                result = corrector.correct(text)
                candidates = result.proposal.candidates if result.proposal else ()
                gap = candidates[1].distance - candidates[0].distance if len(candidates) > 1 else 1.0
                ranked[text] = (result, candidates[0].distance if candidates else None, gap, named(text), named(result.text))
        for distance in DISTANCES:
            for margin in MARGINS:
                tally = Counter()
                for source, text, expected in pool:
                    result, top, gap, before, after = ranked[text]
                    edited = result.changed and top <= distance and gap >= margin
                    was_right, is_right = before == expected, (after if edited else before) == expected
                    in_catalog = bool(expected & runtime_ids)
                    group = source.split(":")[0]
                    tally[f"{group}_transcripts"] += 1
                    tally[f"{group}_repaired"] += in_catalog and not was_right and is_right
                    tally[f"{group}_broken"] += in_catalog and was_right and not is_right
                    tally[f"{group}_wrong_entity"] += in_catalog and edited and result.entity_id not in expected
                    tally[f"{group}_false_edits"] += not in_catalog and edited
                table.append({"representation": representation, "max_distance": distance, "min_margin": margin,
                              **{f"{group}_{name}": tally[f"{group}_{name}"] for group in POOLS
                                 for name in ("transcripts", "repaired", "broken", "wrong_entity", "false_edits")}})
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "threshold_grid.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(table[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(table)
    (OUT / "SHA256SUMS").write_text(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n", encoding="utf-8")
    print(f"{len(table)} threshold pairs over {len(pool)} development transcripts -> {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
