#!/usr/bin/env python3
"""Regenerate the paper's numbers, tables and figures from exported evidence.

Reads only `evidence/` and writes TeX under `build/generated/`. The manuscript cites a
value as `\\num{key}`; an unknown key stops the PDF build, so no reported number can
outlive the evidence it came from. Standard library only. The generic TeX helpers are
shared with the Study 1 paper.
"""

from __future__ import annotations

import csv
import importlib.util
import json
import statistics
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"
OUT = HERE / "build" / "generated"

_spec = importlib.util.spec_from_file_location("benchmark_evidence", HERE.parent / "japanese-asr-benchmark" / "render_evidence.py")
shared = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shared)
Numbers, tabular, tex, pct, signed, number, axis = (shared.Numbers, shared.tabular, shared.tex, shared.pct,
                                                    shared.signed, shared.number, shared.axis)

RUNS = {"final": "final-v1-run1", "pilot": "pilot-v1-run1"}
WALKTHROUGH_CLIP = "final-086--voice-1--whole"
# arm -> (number key, table label)
ARMS = {"auto": ("auto", "No hint"), "matrix": ("matrix", "Japanese hint"), "bilingual": ("bi", "Both languages"),
        "bilingual_keywords": ("kw", "Both languages + keywords"), "phonetic": ("ph", "Phonetic correction"),
        "lexical": ("lx", "Lexical correction"), "keywords_phonetic": ("kwph", "Keywords + phonetic correction")}
SHORT = {"auto": "No hint", "matrix": "Japanese", "bilingual": "Both", "bilingual_keywords": "Keywords",
         "phonetic": "Phonetic", "lexical": "Lexical", "keywords_phonetic": "Kw + phonetic"}
REQUEST_ARMS = ("auto", "matrix", "bilingual", "bilingual_keywords")
METRICS = {"entity_accuracy": "acc", "authored_rate": "authored", "unspoken_rate": "unspoken",
           "unspoken_rate_usable": "unspokenusable", "safe_rate": "safe", "useful_rate": "useful",
           "failure_rate": "fail", "strict_cer": "strict", "relaxed_cer": "cer"}
PARTS = {"in_catalog": "incat", "out_of_catalog": "ooc", "no_name": "noname", "controls": "controls", "all": "all",
         "main": "main", "matched-whole": "mwhole", "matched-stitched": "mstitched", "pronunciation": "pron",
         "True": "yes", "False": "no"}
KINDS = {"in_catalog": "In catalog", "out_of_catalog": "Out of catalog", "no_name": "No name"}
PRONUNCIATIONS = {"source": "English name, English pronunciation", "loan": "Loanword name in katakana",
                  "native": "Japanese name", "none": "No name"}
STAGES = {"corrected": "Corrected to the target", "abstained": "Target retrieved, abstained",
          "wrong_candidate": "Replaced with another entity", "not_retrieved": "Target outside the top five",
          "no_span": "No candidate span", "exact_alias": "Only known aliases found"}
STAGE_COLORS = {"corrected": "inkblue", "abstained": "mutedblue!70", "wrong_candidate": "red!65!black",
                "not_retrieved": "warmochre", "no_span": "black!35", "exact_alias": "black!15"}
MINUS = "\u2212"


def rows(run: str, name: str) -> list[dict]:
    with (EVIDENCE / RUNS[run] / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def jsonl(run: str, name: str) -> list[dict]:
    return [json.loads(line) for line in (EVIDENCE / RUNS[run] / name).read_text(encoding="utf-8").splitlines() if line.strip()]


def subset_key(subset: str) -> str:
    parts = []
    for part in subset.split("/"):
        name, _, value = part.partition("=")
        parts.append(PARTS.get(name, name) + (f"-{PARTS.get(value, value)}" if value else ""))
    return ".".join(parts)


def whole(text: str) -> str:
    return "n/a" if text in ("", None) else f"{round(float(text)):,}"


def minus(text: str) -> str:
    return text.replace("-", MINUS)


def upper_bound(events: int, trials: int, confidence: float = 0.95) -> float | None:
    """One-sided Clopper–Pearson upper bound on a proportion, by bisection on the binomial tail."""
    if not trials:
        return None
    if events >= trials:
        return 1.0

    def tail(p: float) -> float:
        term, total = (1 - p) ** trials, 0.0
        for k in range(events + 1):
            total += term
            term *= (trials - k) / (k + 1) * p / (1 - p)
        return total

    low, high = 0.0, 1.0
    for _ in range(60):
        middle = (low + high) / 2
        low, high = (middle, high) if tail(middle) > 1 - confidence else (low, middle)
    return high


# ---------------------------------------------------------------- numbers


def summary_numbers(numbers: Numbers, run: str) -> None:
    for row in rows(run, "summary.csv"):
        if row["arm"] not in ARMS:
            continue
        sliced = row["subset"].count("/") > 1
        if sliced and row["metric"] not in ("entity_accuracy", "unspoken_rate", "authored_rate"):
            continue
        metric, arm = METRICS[row["metric"]], ARMS[row["arm"]][0]
        scope = f"{run}.{subset_key(row['subset'])}"
        value, low, high = (number(row[name]) for name in ("value", "ci_low", "ci_high"))
        if row["analysis"] == "rate":
            key = f"{scope}.{arm}.{metric}"
            numbers.set(key, pct(value))
            numbers.set(f"{key}.num", whole(row["numerator"]))
            numbers.set(f"{key}.den", whole(row["denominator"]))
            if metric == "acc":
                numbers.set(f"{scope}.{arm}.n", row["n_cases"])
                numbers.set(f"{scope}.{arm}.scripts", row["n_scripts"])
                numbers.set(f"{scope}.{arm}.families", row["n_families"])
            if low is not None:
                numbers.set(f"{key}.lo", pct(low))
                numbers.set(f"{key}.hi", pct(high))
        else:
            key = f"{scope}.{arm}-{ARMS[row['baseline']][0]}.{metric}"
            numbers.set(key, minus(signed(value)))
            numbers.set(f"{key}.gained", row["arm_only"])
            numbers.set(f"{key}.lost", row["baseline_only"])
            numbers.set(f"{key}.n", row["n_cases"])
            if low is not None:
                numbers.set(f"{key}.lo", minus(signed(low)))
                numbers.set(f"{key}.hi", minus(signed(high)))


def risk_numbers(numbers: Numbers, run: str) -> None:
    """Upper bounds on the unspoken-name rate, counting each script family once so two voices are not two trials."""
    scores = [row for row in rows(run, "entity_scores.csv") if row["source_type"] != "stitched"]
    for arm, (key, _) in ARMS.items():
        for group, kinds in (("controls", ("out_of_catalog", "no_name")), ("noname", ("no_name",))):
            families: dict[str, int] = {}
            for row in scores:
                if row["arm"] == arm and row["target_kind"] in kinds:
                    families[row["family_id"]] = max(families.get(row["family_id"], 0), int(row["unspoken"]))
            if families:
                bound = upper_bound(sum(families.values()), len(families))
                numbers.set(f"{run}.main.{group}.{key}.unspoken.families", str(sum(families.values())))
                numbers.set(f"{run}.main.{group}.{key}.unspoken.upper", pct(bound))


def table_numbers(numbers: Numbers, run: str) -> None:
    flow = rows(run, "figure-data/corpus_flow.csv")
    for stage in ("prepared", "excluded", "accepted", "flagged", "verified"):
        numbers.set(f"{run}.flow.total.{stage}", str(sum(int(row[stage]) for row in flow)))
        for source in sorted({row["source_type"] for row in flow}):
            numbers.set(f"{run}.flow.{source}.{stage}", str(sum(int(r[stage]) for r in flow if r["source_type"] == source)))
    for row in rows(run, "figure-data/latency.csv"):
        key = f"{run}.latency.{ARMS[row['arm']][0]}"
        digits = 0 if row["kind"] == "request" else 1
        for name in ("p50_ms", "p95_ms", "pipeline_p50_ms", "pipeline_p95_ms"):
            places = 0 if name.startswith("pipeline") else digits
            numbers.set(f"{key}.{name.replace('_ms', '').replace('pipeline_', 'pipe')}", f"{float(row[name]):,.{places}f}")
        numbers.set(f"{key}.calls", row["calls"])
    for row in rows(run, "figure-data/decision.csv"):
        key = f"{run}.decision.{ARMS[row['arm']][0]}-{ARMS[row['baseline']][0]}"
        numbers.set(f"{key}.gain", minus(signed(number(row["accuracy_gain"]))))
        numbers.set(f"{key}.gain.lo", minus(signed(number(row["gain_low"]))))
        numbers.set(f"{key}.gain.hi", minus(signed(number(row["gain_high"]))))
        numbers.set(f"{key}.harm", minus(signed(number(row["unspoken_increase"]))))
        numbers.set(f"{key}.harm.hi", minus(signed(number(row["harm_high"]))))
        numbers.set(f"{key}.latency", minus(whole_ms(row['added_p95_ms'])))
        numbers.set(f"{key}.latency.lo", minus(whole_ms(row['added_p95_low'])))
        numbers.set(f"{key}.latency.hi", minus(whole_ms(row['added_p95_high'])))
        numbers.set(f"{key}.verdict", {"default": "default", "opt_in": "opt-in", "hold": "hold"}[row["verdict"]])
    for row in rows(run, "figure-data/retrieval.csv"):
        key = f"{run}.retrieval.{ARMS[row['arm']][0]}.{row['cohort']}"
        for name in ("needing_correction", "with_span", "retrieved", "selected_target"):
            numbers.set(f"{key}.{name.split('_')[0]}", row[name])
        for name, short in (("recall_with_span", "recallspan"), ("recall_all", "recallall"), ("selection_given_retrieval", "selection")):
            numbers.set(f"{key}.{short}", pct(number(row[name])))
    stages = Counter((row["arm"], row["target_kind"], row["stage"]) for row in rows(run, "figure-data/stages.csv")
                     if row["source_type"] != "stitched")
    names = ("source_failed", "kept_correct", "broke_correct", "exact_alias", "no_span", "not_retrieved", "abstained",
             "corrected", "wrong_candidate", "left_alone", "false_correction")
    for arm in {arm for arm, _, _ in stages}:
        for kind in KINDS:
            for name in names:
                numbers.set(f"{run}.stage.{ARMS[arm][0]}.{PARTS[kind]}.{name.replace('_', '')}", str(stages[(arm, kind, name)]))
    for row in rows(run, "figure-data/inputs.csv"):
        numbers.set(f"{run}.inputs.{row['name']}.rows", row["rows"])
        numbers.set(f"{run}.inputs.{row['name']}.sha", row["sha256"][:12])
    costs = rows(run, "figure-data/costs.csv")
    numbers.set(f"{run}.cost.tts.credits", f"{sum(int(r['observed_credits'] or 0) for r in costs if r['stage'] == 'tts'):,}")
    numbers.set(f"{run}.cost.tts.requests", f"{sum(int(r['calls']) for r in costs if r['stage'] == 'tts'):,}")
    numbers.set(f"{run}.cost.tts.characters", f"{sum(int(r['characters'] or 0) for r in costs if r['stage'] == 'tts'):,}")
    asr = [r for r in costs if r["stage"] == "asr"]
    numbers.set(f"{run}.cost.asr.usd", f"{sum(float(r['estimated_usd'] or 0) for r in asr):.2f}")
    numbers.set(f"{run}.cost.asr.calls", f"{sum(int(r['calls']) for r in asr):,}")
    numbers.set(f"{run}.cost.asr.minutes", f"{max(float(r['audio_minutes'] or 0) for r in asr):.1f}")
    numbers.set(f"{run}.cost.asr.usdperarm", f"{max(float(r['estimated_usd'] or 0) for r in asr):.3f}")
    for row in rows(run, "figure-data/status_counts.csv"):
        numbers.set(f"{run}.status.{ARMS[row['arm']][0]}.{row['status'].replace('_', '')}", row["cases"])
        numbers.set(f"{run}.status.{ARMS[row['arm']][0]}.planned", row["planned"])


def corpus_numbers(numbers: Numbers, run: str) -> None:
    cases = jsonl(run, "dataset/cases.jsonl")
    scores = [row for row in rows(run, "entity_scores.csv") if row["arm"] == "auto"]
    durations = [case["duration_ms"] / 1000 for case in cases]
    numbers.set(f"{run}.clip.medianseconds", f"{statistics.median(durations):.1f}")
    numbers.set(f"{run}.clip.maxseconds", f"{max(durations):.1f}")
    numbers.set(f"{run}.clip.minutes", f"{sum(durations) / 60:.1f}")
    numbers.set(f"{run}.clips", str(len(cases)))
    main = [row for row in scores if row["source_type"] != "stitched"]
    numbers.set(f"{run}.main.clips", str(len(main)))
    numbers.set(f"{run}.main.scripts", str(len({row["script_id"] for row in main})))
    numbers.set(f"{run}.stitched.clips", str(len(scores) - len(main)))
    numbers.set(f"{run}.stitched.scripts", str(len({row["script_id"] for row in scores if row["source_type"] == "stitched"})))
    numbers.set(f"{run}.voices", str(len({row["voice"] for row in main})))
    for kind in KINDS:
        chosen = [row for row in main if row["target_kind"] == kind]
        numbers.set(f"{run}.main.{PARTS[kind]}.clips", str(len(chosen)))
        numbers.set(f"{run}.main.{PARTS[kind]}.scripts", str(len({row["script_id"] for row in chosen})))
        numbers.set(f"{run}.main.{PARTS[kind]}.verified", str(sum(row["verified"] == "True" for row in chosen)))
        for pronunciation in PRONUNCIATIONS:
            picked = [row for row in chosen if row["pronunciation"] == pronunciation]
            numbers.set(f"{run}.main.{PARTS[kind]}.pron-{pronunciation}.scripts", str(len({r["script_id"] for r in picked})))
    targets = [row for row in main if row["target_kind"] == "in_catalog"]
    for flag, name in (("True", "hinted"), ("False", "unhinted")):
        numbers.set(f"{run}.main.incat.{name}.scripts", str(len({r["script_id"] for r in targets if r["hinted"] == flag})))
    for stratum in ("common", "uncommon"):
        numbers.set(f"{run}.main.incat.{stratum}.scripts", str(len({r["script_id"] for r in targets if r["stratum"] == stratum})))
    catalog = jsonl(run, "inputs/catalog.jsonl")
    numbers.set(f"{run}.catalog.entities", str(len(catalog)))
    for kind, total in Counter(entity["entity_type"] for entity in catalog).items():
        numbers.set(f"{run}.catalog.{kind}", str(total))
    numbers.set(f"{run}.catalog.surfaces", str(sum(len({e["display_name"], *e["aliases"], *e["readings"].values()}) for e in catalog)))
    spoken = {row["target_id"] for row in main if row["target_kind"] == "in_catalog"}
    hinted = {row["entity_id"] for row in jsonl(run, "inputs/hints.jsonl")}
    numbers.set(f"{run}.hints.entities", str(len(hinted)))
    numbers.set(f"{run}.hints.spoken", str(len(hinted & spoken)))
    numbers.set(f"{run}.hints.unspoken", str(len(hinted - spoken)))
    numbers.set(f"{run}.catalog.unspoken", str(len({e["entity_id"] for e in catalog} - spoken)))
    manifest = jsonl(run, "run.jsonl")[0]
    numbers.set(f"{run}.revision", manifest["provenance"]["git_revision"][:12])
    numbers.set(f"{run}.config.sha", manifest["config_sha256"][:12])
    numbers.set(f"{run}.manifest.sha", manifest["manifest_sha256"][:12])
    detected = Counter(row.get("detected_language") or "none" for row in jsonl(run, "predictions.jsonl") if row["arm"] == "auto")
    for code, total in detected.items():
        numbers.set(f"{run}.detected.auto.{code.replace(',', '-')}", str(total))
    usage: Counter = Counter()
    for row in jsonl(run, "predictions.jsonl"):
        if row.get("usage"):
            usage[row["arm"]] += row["usage"].get("seconds", 0)
    if len(set(usage.values())) != 1:
        raise SystemExit(f"{run}: provider usage differs between request arms: {dict(usage)}")
    numbers.set(f"{run}.usage.seconds", f"{next(iter(usage.values())):,.0f}")


def grid_numbers(numbers: Numbers) -> None:
    path = EVIDENCE / "development" / "threshold_grid.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = f"grid.{row['representation']}.{round(float(row['max_distance']) * 100)}.{round(float(row['min_margin']) * 100)}"
            numbers.set(f"{key}.repaired", str(int(row["pilot_repaired"]) + int(row["study1_repaired"])))
            numbers.set(f"{key}.false", str(int(row["pilot_false_edits"]) + int(row["study1_false_edits"])))
            numbers.set(f"{key}.broken", str(int(row["pilot_broken"]) + int(row["study1_broken"]) +
                                             int(row["pilot_wrong_entity"]) + int(row["study1_wrong_entity"])))
            numbers.set("grid.transcripts", str(int(row["pilot_transcripts"]) + int(row["study1_transcripts"])))


# ---------------------------------------------------------------- tables


def walkthrough_numbers(numbers: Numbers, run: str) -> None:
    """The in-app transcription runs on one held-out clip, with and without the optional vocabulary."""
    path = EVIDENCE / "walkthrough" / "action_to_draft.jsonl"
    if not path.is_file():
        return
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    case = next(row for row in jsonl(run, "dataset/cases.jsonl") if row["id"] == WALKTHROUGH_CLIP)
    names = {row["entity_id"]: row["display_name"] for row in jsonl(run, "inputs/catalog.jsonl")}
    spoken = [names[entity_id] for entity_id in case["expected_entity_ids"]]
    numbers.set("walk.clip", WALKTHROUGH_CLIP)
    numbers.set("walk.clip.sha", case["sha256"][:12])
    numbers.set("walk.clip.seconds", f"{case['duration_ms'] / 1000:.1f}")
    for key, enabled in (("without", False), ("with", True)):
        chosen = [row for row in records if row["vocabulary"] is enabled]
        waits = sorted(row["action_to_draft_ms"] for row in chosen)
        numbers.set(f"walk.{key}.runs", str(len(chosen)))
        numbers.set(f"walk.{key}.median", f"{statistics.median(waits):,.0f}")
        numbers.set(f"walk.{key}.min", f"{waits[0]:,}")
        numbers.set(f"walk.{key}.max", f"{waits[-1]:,}")
        numbers.set(f"walk.{key}.named", str(sum(all(name in row["draft"] for name in spoken) for row in chosen)))
    commands_path = EVIDENCE / "walkthrough" / "command_to_draft.jsonl"
    if commands_path.is_file():
        commands = [json.loads(line) for line in commands_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        numbers.set("headless.runs", str(len(commands)))
        numbers.set("headless.failed", str(sum(row["status"] != "ok" for row in commands)))
        numbers.set("headless.blocks", str(len({row["block"] for row in commands})))
        for key, enabled in (("without", False), ("with", True)):
            chosen = [row for row in commands if row["vocabulary"] is enabled and row["status"] == "ok"]
            waits = sorted(row["command_to_draft_ms"] for row in chosen)
            numbers.set(f"headless.{key}.runs", str(len(chosen)))
            numbers.set(f"headless.{key}.median", f"{statistics.median(waits):,.0f}")
            numbers.set(f"headless.{key}.min", f"{waits[0]:,}")
            numbers.set(f"headless.{key}.max", f"{waits[-1]:,}")
            numbers.set(f"headless.{key}.named", str(sum(all(name in row["draft"] for name in spoken) for row in chosen)))
    clicks_path = EVIDENCE / "walkthrough" / "click_to_draft.jsonl"
    if not clicks_path.is_file():
        return
    clicks = [json.loads(line) for line in clicks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    numbers.set("click.runs", str(len(clicks)))
    numbers.set("click.launches", str(len({row["launch"] for row in clicks})))
    numbers.set("click.with.runs", str(sum(row["vocabulary"] for row in clicks)))
    numbers.set("click.named", str(sum(all(name in row["draft"] for name in spoken) for row in clicks)))
    for bound in ("lower", "upper"):
        waits = sorted(row[f"{bound}_ms"] for row in clicks)
        numbers.set(f"click.{bound}.min", f"{waits[0]:,}")
        numbers.set(f"click.{bound}.max", f"{waits[-1]:,}")
        numbers.set(f"click.{bound}.median", f"{statistics.median(waits):,.0f}")


def rate(summary: list[dict], subset: str, arm: str, metric: str) -> dict | None:
    return next((r for r in summary if r["analysis"] == "rate" and r["subset"] == subset and r["arm"] == arm
                 and r["metric"] == metric), None)


def contrast(summary: list[dict], subset: str, arm: str, baseline: str, metric: str) -> dict | None:
    return next((r for r in summary if r["analysis"] == "contrast" and r["subset"] == subset and r["arm"] == arm
                 and r["baseline"] == baseline and r["metric"] == metric), None)


def share(row: dict | None, counts: bool = True) -> str:
    if row is None or row["value"] == "":
        return "n/a"
    return f"{pct(number(row['value']))}" + (f" ({whole(row['numerator'])}/{whole(row['denominator'])})" if counts else "")


def spread(row: dict | None, formatter=pct) -> str:
    if row is None or row["ci_low"] == "":
        return ""
    return f"{formatter(number(row['ci_low']))} to {formatter(number(row['ci_high']))}".replace("-", "$-$")


def delta(row: dict | None) -> str:
    if row is None or row["value"] == "":
        return "n/a"
    value = signed(number(row["value"])).replace("-", "$-$")
    return f"{value} ({spread(row, signed)})" if row["ci_low"] != "" else value


def pair_label(arm: str, baseline: str) -> str:
    other = ARMS[baseline][1]
    return f"{ARMS[arm][1]} vs. {other if other.startswith('Japanese') else other[0].lower() + other[1:]}"


def arms_in(run: str) -> list[str]:
    present = {row["arm"] for row in rows(run, "figure-data/status_counts.csv")}
    return [arm for arm in ARMS if arm in present]


def flow_table(run: str) -> str:
    scores = [row for row in rows(run, "entity_scores.csv") if row["arm"] == "auto"]
    body = []
    for source, label in (("whole", "Whole utterance (main cohort)"), ("stitched", "Stitched (matched subset)")):
        for kind, name in KINDS.items():
            chosen = [row for row in scores if row["source_type"] == source and row["target_kind"] == kind]
            if chosen:
                body.append([label, name, str(len({r["script_id"] for r in chosen})), str(len(chosen)),
                             str(sum(r["verified"] == "True" for r in chosen))])
                label = ""
        body.append(None)
    return tabular("llrrr", ["Render", "Target", "Scripts", "Clips", "Listener-confirmed"], body[:-1])


def corpus_table(run: str) -> str:
    scores = [row for row in rows(run, "entity_scores.csv") if row["arm"] == "auto" and row["source_type"] != "stitched"]
    body = []
    for kind, name in KINDS.items():
        for pronunciation, label in PRONUNCIATIONS.items():
            chosen = [row for row in scores if row["target_kind"] == kind and row["pronunciation"] == pronunciation]
            if not chosen:
                continue
            scripts = {row["script_id"] for row in chosen}
            hinted = {row["script_id"] for row in chosen if row["hinted"] == "True"}
            body.append([name, label, str(len(scripts)), str(len(hinted)) if kind == "in_catalog" else "--", str(len(chosen))])
            name = ""
        body.append(None)
    return tabular("llrrr", ["Target", "How the name is spoken", "Scripts", "On hint list", "Clips"], body[:-1])


def main_table(run: str) -> str:
    summary = rows(run, "summary.csv")
    body = []
    for arm in arms_in(run):
        accuracy = rate(summary, "main/in_catalog", arm, "entity_accuracy")
        body.append([ARMS[arm][1], share(accuracy), spread(accuracy), share(rate(summary, "main/in_catalog", arm, "authored_rate"), False),
                     share(rate(summary, "main/out_of_catalog", arm, "entity_accuracy"), False),
                     share(rate(summary, "main/controls", arm, "unspoken_rate"), False),
                     share(rate(summary, "main/all", arm, "useful_rate"), False),
                     share(rate(summary, "main/all", arm, "relaxed_cer"), False)])
        if arm == REQUEST_ARMS[-1]:
            body.append(None)
    return tabular("@{}lrrrrrrr@{}", ["Arm", "Entity accuracy", "95\\% interval", "Authored", "Unknown kept", "Unspoken",
                                      "Useful", "CER"], body)


def contrast_table(run: str, subset_prefix: str = "main", suffix: str = "") -> str:
    summary = rows(run, "summary.csv")
    body, pairs = [], [(r["arm"], r["baseline"], r["primary"] == "True") for r in rows(run, "figure-data/decision.csv")]
    for index, (arm, baseline, primary) in enumerate(pairs):
        if index and primary != pairs[index - 1][2]:
            body.append(None)
        accuracy = contrast(summary, f"{subset_prefix}/in_catalog{suffix}", arm, baseline, "entity_accuracy")
        harm = contrast(summary, f"{subset_prefix}/controls{suffix}", arm, baseline, "unspoken_rate")
        if accuracy is None:
            continue
        body.append([pair_label(arm, baseline), accuracy["n_cases"], delta(accuracy), accuracy["arm_only"], accuracy["baseline_only"], delta(harm)])
    return tabular("@{}>{\\raggedright\\arraybackslash}p{4.7cm}rrrrr@{}",
                   ["Arm vs. baseline", "Clips", "$\\Delta$ accuracy, pp", "Gained", "Lost", "$\\Delta$ unspoken, pp"], body)


def slice_table(run: str, arms: list[str]) -> str:
    summary = rows(run, "summary.csv")
    groups = [("Pronunciation", [("pronunciation=source", "English pronunciation"), ("pronunciation=loan", "Katakana loanword"),
                                 ("pronunciation=native", "Japanese name")]),
              ("Keyword list", [("hinted=True", "Name on the list"), ("hinted=False", "Name not on the list")]),
              ("Catalog stratum", [("stratum=common", "Common"), ("stratum=uncommon", "Uncommon")]),
              ("Entity type", [("scenario=artist", "Artist"), ("scenario=track", "Track"), ("scenario=podcast", "Podcast"),
                               ("scenario=guest", "Guest")]),
              ("Voice", [("voice=voice-1", "Voice 1"), ("voice=voice-2", "Voice 2")]),
              ("Language switches", [("switches=0", "None"), ("switches=1", "One"), ("switches=2", "Two")]),
              ("Listener", [("verified=True", "Confirmed the name"), ("verified=False", "Did not confirm")])]
    body = []
    for group, entries in groups:
        label = group
        for name, text in entries:
            cells = [rate(summary, f"main/in_catalog/{name}", arm, "entity_accuracy") for arm in arms]
            if cells[0] is None:
                continue
            body.append([label, text, cells[0]["n_cases"], *[pct(number(cell["value"])) for cell in cells]])
            label = ""
        body.append(None)
    header = ["Slice", "", "Clips", *[SHORT[arm] for arm in arms]]
    return tabular("@{}ll" + "r" * (len(arms) + 1) + "@{}", header, body[:-1])


def stage_counts(run: str, cohort: str = "main") -> Counter:
    keep = (lambda row: row["source_type"] != "stitched") if cohort == "main" else (lambda row: row["source_type"] == "stitched")
    return Counter((row["arm"], row["target_kind"], row["stage"]) for row in rows(run, "figure-data/stages.csv") if keep(row))


def stage_table(run: str) -> str:
    counts = stage_counts(run)
    arms = [arm for arm in ARMS if any(key[0] == arm for key in counts)]
    lines = [("In catalog, source transcript already correct", None),
             ("kept_correct", "Left correct"), ("broke_correct", "Broken by an edit"),
             ("In catalog, source transcript wrong", None),
             *[(name, label) for name, label in STAGES.items()],
             ("Out of catalog or no name", None), ("left_alone", "Left alone"), ("false_correction", "Catalog name inserted"),
             ("Source request failed", None), ("source_failed", "Not processed")]
    body = []
    for name, label in lines:
        if label is None:
            body.append(None)
            body.append([rf"\textit{{{name}}}", *[""] * len(arms)])
            continue
        kinds = ("out_of_catalog", "no_name") if name in ("left_alone", "false_correction") else KINDS
        body.append([rf"\quad {label}", *[str(sum(counts[(arm, kind, name)] for kind in kinds)) for arm in arms]])
    header = ["Where the clip ended", *[SHORT[arm] for arm in arms]]
    return tabular("@{}l" + "r" * len(arms) + "@{}", header, body[1:])


def retrieval_table(run: str) -> str:
    body = []
    for row in rows(run, "figure-data/retrieval.csv"):
        if row["cohort"] != "main":
            continue
        ratio = lambda name: "n/a" if row[name] == "" else pct(number(row[name]))  # noqa: E731
        body.append([ARMS[row["arm"]][1], row["needing_correction"], row["with_span"], row["retrieved"], row["selected_target"],
                     ratio("recall_with_span"), ratio("recall_all"), ratio("selection_given_retrieval")])
    order = {label: index for index, (_, label) in enumerate(ARMS.values())}
    body.sort(key=lambda cells: order[cells[0]])
    return tabular("@{}p{4.6cm}rrrrrrr@{}", ["Arm", "Wrong", "Span", "Top 5", "Chosen", "Recall, span", "Recall, all", "Selection"], body)


def tradeoff_table(run: str) -> str:
    summary = rows(run, "summary.csv")
    timing = {row["arm"]: row for row in rows(run, "figure-data/latency.csv")}
    costs = {row["item"]: row for row in rows(run, "figure-data/costs.csv") if row["stage"] == "asr"}
    body = []
    for arm in arms_in(run):
        request = arm in REQUEST_ARMS
        source = arm if request else {"phonetic": "auto", "lexical": "auto", "keywords_phonetic": "bilingual_keywords"}[arm]
        cost = costs[source]
        per_hour = 60 * float(cost["estimated_usd"]) / float(cost["audio_minutes"])
        body.append([ARMS[arm][1], pct(number(rate(summary, "main/in_catalog", arm, "entity_accuracy")["value"])),
                     pct(number(rate(summary, "main/controls", arm, "unspoken_rate")["value"])),
                     f"{float(timing[arm]['pipeline_p50_ms']):,.0f}", f"{float(timing[arm]['pipeline_p95_ms']):,.0f}",
                     "--" if request else f"{float(timing[arm]['p95_ms']):.1f}", "1", f"{per_hour:.2f}"])
        if arm == REQUEST_ARMS[-1]:
            body.append(None)
    return tabular("@{}lrrrrrrr@{}", ["Arm", "Accuracy", "Unspoken", "p50 ms", "p95 ms", "Added p95", "Requests",
                                      "USD/hour"], body)


def whole_ms(value: str) -> str:
    """A signed whole number of milliseconds, with no sign on a value that rounds to zero."""
    rounded = round(float(value))
    return f"{rounded:+,d}" if rounded else "0"


def decision_table(run: str) -> str:
    body = []
    table = rows(run, "figure-data/decision.csv")
    for index, row in enumerate(table):
        if index and row["primary"] != table[index - 1]["primary"]:
            body.append(None)
        gain = f"{signed(number(row['accuracy_gain']))} ({signed(number(row['gain_low']))} to {signed(number(row['gain_high']))})"
        harm = f"{signed(number(row['unspoken_increase']))} ({signed(number(row['harm_low']))} to {signed(number(row['harm_high']))})"
        verdict = {"default": "Default candidate", "opt_in": "Opt-in", "hold": "Hold"}[row["verdict"]]
        wait = f"{whole_ms(row['added_p95_ms'])} ({whole_ms(row['added_p95_low'])} to {whole_ms(row['added_p95_high'])})"
        body.append([pair_label(row["arm"], row["baseline"]), gain.replace("-", "$-$"), harm.replace("-", "$-$"),
                     wait.replace("-", "$-$"), verdict])
    return tabular("@{}>{\\raggedright\\arraybackslash}p{3.7cm}rrrl@{}",
                   ["Arm vs. baseline", "Accuracy gain, pp", "Unspoken, pp", "Added p95, ms", "Verdict"], body)


def examples_table(run: str, pairs: list[tuple[str, str]], kinds: list[str], limit: int) -> str:
    body = []
    labels = {"rescued": "Gained", "lost": "Lost", "inserted": "Unspoken name", "respelled": "Respelled"}
    table = rows(run, "figure-data/examples.csv")
    for arm, baseline in pairs:
        for kind in kinds:
            chosen = [row for row in table if (row["arm"], row["baseline"], row["kind"]) == (arm, baseline, kind)][:limit]
            for row in chosen:
                body.append([labels[kind], tex(row["reference"]), tex(row["baseline_prediction"] or "(failed)"),
                             tex(row["arm_prediction"] or "(failed)")])
        body.append(None)
        body.append([rf"\multicolumn{{4}}{{@{{}}l}}{{\textit{{{pair_label(arm, baseline)}}}}}"])
    # Put each contrast's caption row above its examples.
    ordered, block = [], []
    for row in body:
        if row is None:
            continue
        if len(row) == 1:
            ordered += [None, row, *block] if ordered else [row, *block]
            block = []
        else:
            block.append(row)
    spec = "@{}l>{\\raggedright\\arraybackslash}p{4.2cm}>{\\raggedright\\arraybackslash}p{4.4cm}>{\\raggedright\\arraybackslash}p{4.4cm}@{}"
    return tabular(spec, ["", "Script", "Baseline transcript", "Arm transcript"], ordered)


def matched_table(run: str, arms: list[str]) -> str:
    summary = rows(run, "summary.csv")
    body = []
    for arm in arms:
        whole_row, stitched = (rate(summary, f"matched-{mode}/in_catalog", arm, "entity_accuracy") for mode in ("whole", "stitched"))
        if whole_row is None or stitched is None:
            continue
        body.append([ARMS[arm][1], share(whole_row), share(stitched)])
    return tabular("@{}lrr@{}", ["Arm", "Whole utterance", "Stitched"], body)


def grid_table() -> str:
    with (EVIDENCE / "development" / "threshold_grid.csv").open(encoding="utf-8", newline="") as handle:
        table = [row for row in csv.DictReader(handle) if row["min_margin"] == "0.1"]
    body = []
    for index, row in enumerate(table):
        if index and row["representation"] != table[index - 1]["representation"]:
            body.append(None)
        total = lambda name: str(int(row[f"pilot_{name}"]) + int(row[f"study1_{name}"]))  # noqa: E731
        body.append([row["representation"].capitalize(), f"{float(row['max_distance']):.2f}", row["pilot_repaired"],
                     row["study1_repaired"], total("broken"), total("wrong_entity"), row["pilot_false_edits"],
                     row["study1_false_edits"]])
    return tabular("@{}lrrrrrrr@{}", ["Distance", "Limit", "Repaired, pilot", "Repaired, Study 1", "Broken", "Wrong entity",
                                      "False edits, pilot", "False edits, Study 1"], body)


# ---------------------------------------------------------------- figures


def gain_figure(run: str) -> str:
    """Paired gains and regressions: in-catalog clips only one side resolved, for each contrast."""
    summary = rows(run, "summary.csv")
    pairs = [(r["arm"], r["baseline"], r["primary"] == "True") for r in rows(run, "figure-data/decision.csv")]
    cells = [(arm, baseline, primary, contrast(summary, "main/in_catalog", arm, baseline, "entity_accuracy"))
             for arm, baseline, primary in pairs]
    cells = [cell for cell in cells if cell[3] is not None]
    most = max(max(int(row["arm_only"]), int(row["baseline_only"])) for *_, row in cells)
    step = 5 if most <= 25 else 10
    limit = step * (most // step + 1)
    width, unit, height = 5.6, 0.78, 0.78 * len(cells) + 0.45
    scale = (width / 2) / limit
    middle = width / 2
    lines = [rf"\draw[black!55] (0,0) -- ({width},0);"]
    for tick in range(-limit, limit + 1, step):
        x = middle + tick * scale
        lines.append(rf"\draw[black!12] ({x:.3f},0) -- ({x:.3f},{height});")
        lines.append(rf"\node[below, font=\footnotesize] at ({x:.3f},0) {{{abs(tick)}}};")
    lines.append(rf"\draw[black!70] ({middle:.3f},0) -- ({middle:.3f},{height});")
    y, previous = height - 0.1, True
    for arm, baseline, primary, row in cells:
        if previous and not primary:
            y -= 0.35
            lines.append(rf"\draw[black!30, dashed] (-5.2,{y + 0.2:.2f}) -- ({width + 3.2},{y + 0.2:.2f});")
        previous = primary
        y -= unit
        gained, lost = int(row["arm_only"]), int(row["baseline_only"])
        label = pair_label(arm, baseline)
        lines.append(rf"\node[anchor=east, font=\footnotesize, text width=5.0cm, align=right] at (-0.15,{y + 0.19:.2f}) {{{label}}};")
        lines.append(rf"\fill[inkblue] ({middle:.3f},{y + 0.04:.2f}) rectangle ({middle + gained * scale:.3f},{y + 0.34:.2f});")
        lines.append(rf"\fill[warmochre] ({middle - lost * scale:.3f},{y + 0.04:.2f}) rectangle ({middle:.3f},{y + 0.34:.2f});")
        value = signed(number(row["value"])).replace("-", "$-$")
        lines.append(rf"\node[anchor=west, font=\footnotesize] at ({width + 0.1},{y + 0.19:.2f}) {{{value} ({spread(row, signed)})}};")
    lines += [rf"\node[font=\footnotesize, anchor=east] at ({middle - 0.2:.2f},-0.62) {{$\leftarrow$ clips lost}};",
              rf"\node[font=\footnotesize, anchor=west] at ({middle + 0.2:.2f},-0.62) {{clips gained $\rightarrow$}};",
              rf"\node[font=\footnotesize, anchor=west] at ({width + 0.1},{height + 0.2:.2f}) {{$\Delta$ pp (95\% interval)}};"]
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}\n"


def stage_figure(run: str) -> str:
    """For each correction arm, where the in-catalog clips its source transcript got wrong ended up."""
    counts = stage_counts(run)
    arms = [arm for arm in ARMS if any(key[0] == arm for key in counts)]
    totals = {arm: sum(counts[(arm, "in_catalog", stage)] for stage in STAGES) for arm in arms}
    most = max(totals.values()) or 1
    step = 2 if most <= 12 else 5 if most <= 40 else 10
    x_max = step * (most // step + 1)
    height = 0.62 * len(arms) + 0.2
    lines, scale = axis(x_max, 8.2, 0, height, step)
    y = height - 0.1
    for arm in arms:
        y -= 0.62
        lines.append(rf"\node[anchor=east, font=\footnotesize] at (-0.15,{y + 0.2:.2f}) {{{ARMS[arm][1]}}};")
        x = 0.0
        for stage in STAGES:
            size = counts[(arm, "in_catalog", stage)] * scale
            if size:
                lines.append(rf"\fill[{STAGE_COLORS[stage]}] ({x:.3f},{y:.2f}) rectangle ({x + size:.3f},{y + 0.4:.2f});")
                if size > 0.32:
                    shade = "white" if stage in ("corrected", "wrong_candidate", "warmochre", "not_retrieved") else "black"
                    lines.append(rf"\node[font=\scriptsize, text={shade}] at ({x + size / 2:.3f},{y + 0.2:.2f}) "
                                 rf"{{{counts[(arm, 'in_catalog', stage)]}}};")
                x += size
    legend_y = height + 0.35
    for index, (stage, label) in enumerate(STAGES.items()):
        column, row = index % 2, index // 2
        x0, y0 = -3.6 + column * 6.4, legend_y + 0.38 * (2 - row)
        lines.append(rf"\fill[{STAGE_COLORS[stage]}] ({x0:.2f},{y0 - 0.1:.2f}) rectangle ({x0 + 0.28:.2f},{y0 + 0.1:.2f});")
        lines.append(rf"\node[anchor=west, font=\footnotesize] at ({x0 + 0.35:.2f},{y0:.2f}) {{{label}}};")
    lines.append(r"\node[font=\footnotesize] at (4.1,-0.62) {In-catalog clips the source transcript got wrong};")
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}\n"


def accuracy_figure(run: str) -> str:
    """Entity accuracy on in-catalog clips and unspoken-name rate on controls for every arm, with intervals."""
    summary = rows(run, "summary.csv")
    arms = arms_in(run)
    height = 0.42 * len(arms) + 0.3
    lines, scale = axis(100, 8.4, 0, height, 10)
    y = height - 0.05
    for arm in arms:
        y -= 0.42
        lines.append(rf"\node[anchor=east, font=\footnotesize] at (-0.15,{y + 0.2:.2f}) {{{ARMS[arm][1]}}};")
        for subset, metric, color, offset in (("main/in_catalog", "entity_accuracy", "inkblue", 0.27),
                                              ("main/controls", "unspoken_rate", "warmochre", 0.11)):
            row = rate(summary, subset, arm, metric)
            value, low, high = (100 * number(row[name]) * scale for name in ("value", "ci_low", "ci_high"))
            lines.append(rf"\draw[{color}, line width=0.9pt] ({low:.3f},{y + offset:.2f}) -- ({high:.3f},{y + offset:.2f});")
            lines.append(rf"\fill[{color}] ({value:.3f},{y + offset:.2f}) circle (1.9pt);")
    legend = height + 0.35
    lines += [rf"\fill[inkblue] (0.1,{legend}) circle (1.9pt); \node[anchor=west, font=\footnotesize] at (0.2,{legend}) {{Entity accuracy, in-catalog clips}};",
              rf"\fill[warmochre] (5.0,{legend}) circle (1.9pt); \node[anchor=west, font=\footnotesize] at (5.1,{legend}) {{Unspoken name, controls}};",
              r"\node[font=\footnotesize] at (4.2,-0.62) {Share of clips (\%), with 95\% interval};"]
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    numbers = Numbers()
    present = [run for run, run_id in RUNS.items() if (EVIDENCE / run_id).is_dir()]
    grid_numbers(numbers)
    if "final" in present:
        walkthrough_numbers(numbers, "final")
    outputs = {"tab-grid.tex": grid_table()}
    primary = [("bilingual", "matrix"), ("bilingual_keywords", "bilingual"), ("phonetic", "auto")]
    for run in present:
        summary_numbers(numbers, run)
        risk_numbers(numbers, run)
        table_numbers(numbers, run)
        corpus_numbers(numbers, run)
        outputs |= {
            f"{run}-tab-flow.tex": flow_table(run), f"{run}-tab-corpus.tex": corpus_table(run),
            f"{run}-tab-main.tex": main_table(run), f"{run}-tab-contrasts.tex": contrast_table(run),
            f"{run}-tab-verified.tex": contrast_table(run, suffix="/verified=True"),
            f"{run}-tab-slices.tex": slice_table(run, ["auto", "matrix", "bilingual", "bilingual_keywords", "phonetic"]),
            f"{run}-tab-stages.tex": stage_table(run), f"{run}-tab-retrieval.tex": retrieval_table(run),
            f"{run}-tab-tradeoff.tex": tradeoff_table(run), f"{run}-tab-decision.tex": decision_table(run),
            f"{run}-tab-examples.tex": examples_table(run, primary[1:], ["rescued", "lost", "inserted"], 3),
            f"{run}-tab-matched.tex": matched_table(run, arms_in(run)),
            f"{run}-fig-gain.tex": gain_figure(run), f"{run}-fig-stages.tex": stage_figure(run),
            f"{run}-fig-accuracy.tex": accuracy_figure(run),
        }
    outputs["numbers.tex"] = numbers.text()
    for name, text in outputs.items():
        (OUT / name).write_text(text, encoding="utf-8")
    print(f"{len(numbers.values)} numbers and {len(outputs) - 1} tables and figures from {', '.join(present)}")


if __name__ == "__main__":
    main()
