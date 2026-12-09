#!/usr/bin/env python3
"""Regenerate the paper's numbers, tables and figures from exported evidence.

Reads only `evidence/<run-id>/` and writes TeX under `build/generated/`. The
manuscript cites a value as `\\num{key}`; an unknown key stops the PDF build, so
no reported number can outlive the evidence it came from. Standard library only.
"""

from __future__ import annotations

import csv
import json
import statistics
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"
OUT = HERE / "build" / "generated"

# "final" is the human-audited corpus. "machine" is the same audio before any human exclusion.
RUNS = {"final": "final-v1-human-run1", "machine": "final-v1-run1", "pilot": "pilot-v1-run1",
        "jecs": "jecs-v1-run1", "golden": "golden-v1-run1"}
SYNTHETIC = ("final", "machine", "pilot")
ARMS = {"gpt-transcribe-hint": ("gpt", "gpt-transcribe"), "whisper-auto": ("wauto", "Whisper, auto"),
        "whisper-hint": ("whint", "Whisper, hinted")}
METRICS = {
    "strict_cer": ("strict", "Strict CER"), "relaxed_cer": ("relaxed", "Relaxed CER"),
    "alias_folded_cer": ("folded", "Alias-folded CER"), "span_cer.en": ("span-en", "English-span CER"),
    "span_cer.ja": ("span-ja", "Japanese-span CER"), "wer.en": ("wer-en", "English WER"),
    "script_loss.en": ("scriptloss-en", "Latin-script loss"),
    "entity_error_rate": ("entity", "Entity error rate"),
    "entity_not_authored_rate": ("notauthored", "Entity not in authored form"),
    "inexact_rate": ("inexact", "Inexact after relaxation"), "boundary_error_rate": ("boundary", "Switch-boundary error rate"),
    "operational_strict_cer": ("operational", "Operational strict CER"),
}
LANGUAGE_SETS = {"mixed": "Mixed", "mono-ja": "Japanese only", "mono-en": "English only"}
MINUS = "\u2212"


def rows(run: str, name: str) -> list[dict]:
    path = EVIDENCE / RUNS[run] / name
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def jsonl(run: str, name: str) -> list[dict]:
    path = EVIDENCE / RUNS[run] / name
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def number(text: str) -> float | None:
    return None if text in ("", None) else float(text)


def pct(value: float | None, digits: int = 1) -> str:
    return "n/a" if value is None else f"{100 * value:.{digits}f}"


def signed(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "n/a"
    text = f"{100 * value:+.{digits}f}"
    return text if float(text) != 0 else text.lstrip("+-")


def count(text: str) -> str:
    return "n/a" if text in ("", None) else f"{round(float(text)):,}"


def tex(text: str) -> str:
    table = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{",
             "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "".join(table.get(character, character) for character in text)


class Numbers:
    """Keyed values for prose. Keys are dotted paths; values are already formatted."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def set(self, key: str, value: str) -> None:
        if self.values.setdefault(key, value) != value:
            raise ValueError(f"Conflicting values for {key}")

    def text(self) -> str:
        lines = [r"\makeatletter",
                 r"\newcommand{\num}[1]{\@ifundefined{num@#1}{\errmessage{Unknown evidence number: #1}}{\@nameuse{num@#1}}}"]
        lines += [rf"\@namedef{{num@{key}}}{{{value}}}" for key, value in sorted(self.values.items())]
        return "\n".join([*lines, r"\makeatother", ""])


def summary_numbers(numbers: Numbers, run: str) -> None:
    for row in rows(run, "summary.csv"):
        if row["metric"] not in METRICS:
            continue
        metric, arm = METRICS[row["metric"]][0], ARMS[row["arm"]][0]
        scope = f"{run}.{row['population']}.{row['language_set']}"
        if row["slice"] != "all" and row["analysis"] != "paired_delta":
            scope = f"{run}.slice.{row['slice'].replace('=', '-')}"
        value, low, high = (number(row[name]) for name in ("value", "ci_low", "ci_high"))
        if row["analysis"] == "rate":
            key = f"{scope}.{arm}.{row['source_type']}.{metric}"
            numbers.set(key, pct(value))
            numbers.set(f"{key}.lo", pct(low))
            numbers.set(f"{key}.hi", pct(high))
            numbers.set(f"{key}.num", count(row["numerator"]))
            numbers.set(f"{key}.den", count(row["denominator"]))
            numbers.set(f"{key}.n", row["n_cases"])
            numbers.set(f"{key}.families", row["n_families"])
        elif row["analysis"] == "paired_delta" and row["slice"] == "all":
            key = f"{scope}.{arm}.delta.{metric}"
            numbers.set(key, signed(value).replace("-", MINUS))
            numbers.set(f"{key}.lo", signed(low).replace("-", MINUS))
            numbers.set(f"{key}.hi", signed(high).replace("-", MINUS))
            for name, column in (("better", "stitched_better"), ("worse", "stitched_worse"), ("tied", "tied"),
                                 ("fixed", "exact_fixed"), ("regressed", "exact_regressed"),
                                 ("units", "n_units"), ("families", "n_families")):
                numbers.set(f"{key}.{name}", row[column])
        elif row["analysis"] == "paired_delta":
            key = f"{run}.slice.{row['slice'].replace('=', '-')}.{arm}.{metric}"
            numbers.set(key, signed(value).replace("-", MINUS))
            numbers.set(f"{key}.lo", signed(low).replace("-", MINUS))
            numbers.set(f"{key}.hi", signed(high).replace("-", MINUS))
            numbers.set(f"{key}.whole", pct(number(row["whole"])))
            numbers.set(f"{key}.stitched", pct(number(row["stitched"])))
            for name, column in (("better", "stitched_better"), ("worse", "stitched_worse"), ("tied", "tied"),
                                 ("units", "n_units")):
                numbers.set(f"{key}.{name}", row[column])
        elif row["analysis"] in ("engine_contrast", "engine_by_source_interaction"):
            kind = "contrast." + row["source_type"] if row["analysis"] == "engine_contrast" else "interaction"
            key = f"{scope}.{kind}.{metric}"
            numbers.set(key, signed(value).replace("-", MINUS))
            numbers.set(f"{key}.lo", signed(low).replace("-", MINUS))
            numbers.set(f"{key}.hi", signed(high).replace("-", MINUS))


def figure_numbers(numbers: Numbers, run: str) -> None:
    flow = rows(run, "figure-data/corpus_flow.csv")
    stages = ("prepared", "excluded", "accepted", "flagged", "verified")
    for row in flow:
        for stage in stages:
            numbers.set(f"{run}.flow.{row['source_type']}.{row['language_set']}.{stage}", row[stage])
    for stage in stages:
        numbers.set(f"{run}.flow.total.{stage}", str(sum(int(row[stage]) for row in flow)))
        for source in sorted({row["source_type"] for row in flow}):
            total = sum(int(row[stage]) for row in flow if row["source_type"] == source)
            numbers.set(f"{run}.flow.{source}.total.{stage}", str(total))
        for language_set in sorted({row["language_set"] for row in flow}):
            total = sum(int(row[stage]) for row in flow if row["language_set"] == language_set)
            numbers.set(f"{run}.flow.all.{language_set}.{stage}", str(total))
    for source in sorted({row["source_type"] for row in flow}):
        prepared = sum(int(row["prepared"]) for row in flow if row["source_type"] == source)
        accepted = sum(int(row["accepted"]) for row in flow if row["source_type"] == source)
        numbers.set(f"{run}.flow.{source}.total.yield", pct(accepted / prepared))
    statuses = rows(run, "figure-data/status_counts.csv")
    for row in statuses:
        numbers.set(f"{run}.status.{ARMS[row['arm']][0]}.{row['status']}", row["cases"])
        numbers.set(f"{run}.status.{ARMS[row['arm']][0]}.planned", row["planned"])
    numbers.set(f"{run}.status.total.planned", str(sum(int(r["cases"]) for r in statuses)))
    numbers.set(f"{run}.status.total.ok", str(sum(int(r["cases"]) for r in statuses if r["status"] == "ok")))
    for row in rows(run, "figure-data/latency.csv"):
        if not row["p50_seconds"]:
            continue
        key = f"{run}.latency.{ARMS[row['arm']][0]}.{row['sample']}"
        numbers.set(f"{key}.calls", row["calls"])
        numbers.set(f"{key}.p50", f"{float(row['p50_seconds']):.2f}")
        numbers.set(f"{key}.p95", f"{float(row['p95_seconds']):.2f}")
        numbers.set(f"{key}.ratio", f"{float(row['clip_time_ratio']):.2f}")
    for row in rows(run, "figure-data/costs.csv"):
        if row["stage"] == "tts":
            key = f"{run}.cost.tts.{row['item']}"
            numbers.set(f"{key}.requests", count(row["calls"]))
            numbers.set(f"{key}.cachehits", count(row["cache_hits"]))
            numbers.set(f"{key}.characters", count(row["characters"]))
            numbers.set(f"{key}.credits", count(row["observed_credits"]))
        else:
            key = f"{run}.cost.asr.{ARMS[row['item']][0]}"
            numbers.set(f"{key}.minutes", f"{float(row['audio_minutes'] or 0):.1f}")
            if row["estimated_usd"]:
                numbers.set(f"{key}.usd", f"{float(row['estimated_usd']):.3f}")
    tts = [row for row in rows(run, "figure-data/costs.csv") if row["stage"] == "tts"]
    if tts:
        for name, column in (("requests", "calls"), ("characters", "characters"), ("credits", "observed_credits")):
            numbers.set(f"{run}.cost.tts.total.{name}", count(str(sum(float(row[column] or 0) for row in tts))))
    for row in rows(run, "figure-data/detected_language.csv"):
        key = f"{run}.detected.{ARMS[row['arm']][0]}.{row['language_set']}.{row['source_type']}.{row['detected_language']}"
        numbers.set(key, row["cases"])


def latin_letters(text: str) -> int:
    return sum(character.isalpha() and unicodedata.name(character, "").startswith("LATIN")
               for character in unicodedata.normalize("NFKC", text))


def listener_numbers(numbers: Numbers, run: str) -> None:
    """What the independent listener heard, by frame language and mode, before any benchmarked recognizer ran."""
    cases = {case["audit_id"]: case for case in jsonl(run, "dataset/cases.jsonl")}
    records = [record for record in jsonl(run, "dataset/audit.jsonl") if record.get("heard")
               and record["audit_id"] in cases and cases[record["audit_id"]]["language_set"] == "mixed"]
    for frame in sorted({cases[record["audit_id"]]["matrix_locale"] for record in records}):
        for mode in ("whole", "stitched"):
            group = [record for record in records if cases[record["audit_id"]]["matrix_locale"] == frame
                     and cases[record["audit_id"]]["source_type"] == mode]
            key = f"{run}.listener.{frame}.{mode}"
            numbers.set(f"{key}.clips", str(len(group)))
            numbers.set(f"{key}.flagged", str(sum(bool(record["flags"]) for record in group)))
            numbers.set(f"{key}.mismatch", str(sum("listener_mismatch" in record["flags"] for record in group)))
            expected = sum(len(record["entity_realization"]) for record in group)
            missing = sum(not found for record in group for found in record["entity_realization"].values())
            numbers.set(f"{key}.entities", str(expected))
            numbers.set(f"{key}.entitiesmissing", str(missing))
            written = sum(latin_letters(record["intended_reference"]) for record in group)
            lost = sum(max(0, latin_letters(record["intended_reference"]) - latin_letters(record["heard"]["text"]))
                       for record in group)
            numbers.set(f"{key}.latinloss", pct(lost / written) if written else "n/a")


def human_numbers(numbers: Numbers, run: str) -> None:
    """What the human reviewer decided, and on what basis, from the audit ledger."""
    records = jsonl(run, "dataset/audit.jsonl")
    reviews = [record for record in records if record.get("human")]
    if not reviews:
        return
    mode = lambda record: record["audit_id"].rsplit("--", 1)[1]  # noqa: E731
    excluded = [record for record in reviews if record["decision"] == "exclude"]
    numbers.set(f"{run}.human.rendered", str(len(records)))
    numbers.set(f"{run}.human.required", str(sum(bool(record.get("requires_human")) for record in records)))
    numbers.set(f"{run}.human.reviewed", str(len(reviews)))
    numbers.set(f"{run}.human.unreviewed", str(len(records) - len(reviews)))
    numbers.set(f"{run}.human.accepted", str(len(reviews) - len(excluded)))
    numbers.set(f"{run}.human.excluded", str(len(excluded)))
    for name in ("whole", "stitched"):
        numbers.set(f"{run}.human.excluded.{name}", str(sum(mode(record) == name for record in excluded)))
    numbers.set(f"{run}.human.excluded.pairs", str(len({record["audit_id"].rsplit("--", 1)[0] for record in excluded})))
    numbers.set(f"{run}.human.excluded.scripts", str(len({record["audit_id"].split("--", 1)[0] for record in excluded})))
    numbers.set(f"{run}.human.corrected", str(sum(bool(record["human"].get("observed_reference")) for record in reviews)))
    for basis in ("per_clip", "blanket_statement"):
        numbers.set(f"{run}.human.basis.{basis.replace('_', '')}",
                    str(sum(record["human"].get("basis", "per_clip") == basis for record in reviews)))
    numbers.set(f"{run}.human.pronunciation.recorded", str(sum(
        record["human"]["pronunciation"] in ("source_like", "frame_like", "between") for record in reviews)))


def rerun_numbers(numbers: Numbers, first: str, second: str) -> None:
    """How often each arm returned the same transcript for the same audio in two separate runs."""
    earlier = {(row["id"], row["arm"]): row for row in rows(first, "scores.csv")}
    for arm, (short, _) in ARMS.items():
        pairs = [(earlier[(row["id"], arm)], row) for row in rows(second, "scores.csv")
                 if row["arm"] == arm and (row["id"], arm) in earlier
                 and row["input_sha256"] == earlier[(row["id"], arm)]["input_sha256"]]
        same = sum(before["prediction"] == after["prediction"] for before, after in pairs)
        numbers.set(f"rerun.{short}.clips", str(len(pairs)))
        numbers.set(f"rerun.{short}.identical", str(same))
        numbers.set(f"rerun.{short}.changed", str(len(pairs) - same))
        numbers.set(f"rerun.{short}.identical.pct", pct(same / len(pairs)) if pairs else "n/a")


def audit_numbers(numbers: Numbers, run: str) -> None:
    """Join and listener statistics for rendered clips, straight from the audit ledger."""
    records = jsonl(run, "dataset/audit.jsonl")
    if not any(record.get("acoustic") for record in records):
        return
    listener_numbers(numbers, run)
    mode = lambda record: record["audit_id"].rsplit("--", 1)[1]  # noqa: E731
    unit = lambda record: record["audit_id"].rsplit("--", 1)[0]  # noqa: E731
    joins = [join for record in records for join in record["acoustic"]["joins"]]
    gaps = [join["gap_ms"] for join in joins]
    jumps = [abs(join["level_jump_db"]) for join in joins]
    numbers.set(f"{run}.audit.joins", str(len(joins)))
    numbers.set(f"{run}.audit.gap.median", f"{statistics.median(gaps):.0f}")
    numbers.set(f"{run}.audit.gap.max", f"{max(gaps):.0f}")
    numbers.set(f"{run}.audit.jump.median", f"{statistics.median(jumps):.1f}")
    numbers.set(f"{run}.audit.jump.max", f"{max(jumps):.1f}")
    duration = {name: {unit(r): r["acoustic"]["duration_ms"] for r in records if mode(r) == name}
                for name in ("whole", "stitched")}
    ratios = [duration["stitched"][key] / duration["whole"][key] for key in duration["whole"] if key in duration["stitched"]]
    numbers.set(f"{run}.audit.ratio.median", f"{statistics.median(ratios):.2f}")
    numbers.set(f"{run}.audit.ratio.min", f"{min(ratios):.2f}")
    numbers.set(f"{run}.audit.ratio.max", f"{max(ratios):.2f}")
    pauses = [r["acoustic"]["longest_internal_silence_ms"] for r in records if mode(r) == "whole"]
    numbers.set(f"{run}.audit.wholepause.median", f"{statistics.median(pauses):.0f}")
    numbers.set(f"{run}.audit.wholepause.max", f"{max(pauses):.0f}")
    for name in ("whole", "stitched"):
        seconds = sum(duration[name].values()) / 1000
        numbers.set(f"{run}.audit.{name}.minutes", f"{seconds / 60:.1f}")
        numbers.set(f"{run}.audit.{name}.meanseconds", f"{seconds / len(duration[name]):.2f}")
        flagged = [r for r in records if mode(r) == name]
        for flag in ("listener_mismatch", "entity_unconfirmed", "join_gap", "level_jump"):
            numbers.set(f"{run}.audit.flag.{flag.replace('_', '')}.{name}", str(sum(flag in r["flags"] for r in flagged)))
        exact = sum(r["heard_relaxed_cer"] == 0 for r in flagged)
        numbers.set(f"{run}.audit.heardexact.{name}", str(exact))
    numbers.set(f"{run}.audit.minutes", f"{sum(sum(d.values()) for d in duration.values()) / 60000:.1f}")
    numbers.set(f"{run}.audit.decided.machine", str(sum(r["reviewer_id"].startswith("machine") for r in records)))
    numbers.set(f"{run}.audit.decided.human", str(sum(not r["reviewer_id"].startswith("machine") for r in records)))
    events = jsonl(run, "dataset/render_events.jsonl")
    billed = [event for event in events if not event["cache_hit"]]
    numbers.set(f"{run}.render.events", f"{len(events):,}")
    numbers.set(f"{run}.render.billed", f"{len(billed):,}")
    numbers.set(f"{run}.render.retried", str(sum(event["attempts"] > 1 for event in billed)))
    numbers.set(f"{run}.render.failed", str(sum(event["status"] != "ok" for event in events)))
    numbers.set(f"{run}.render.p50", f"{statistics.median(e['elapsed_ms'] for e in billed) / 1000:.2f}")


# ---------------------------------------------------------------- tables


def tabular(spec: str, header: list[str], body: list[list[str] | None], groups: str = "") -> str:
    """A booktabs tabular. `None` in the body draws a rule between groups; `groups` is an optional spanning header row."""
    lines = [rf"\begin{{tabular}}{{{spec}}}", r"\toprule", *([groups] if groups else []),
             " & ".join(header) + r" \\", r"\midrule"]
    lines += [r"\midrule" if row is None else " & ".join(row) + r" \\" for row in body]
    return "\n".join([*lines, r"\bottomrule", r"\end{tabular}", ""])


def find(summary: list[dict], **equals) -> dict | None:
    return next((row for row in summary if all(row[key] == value for key, value in equals.items())), None)


def interval(row: dict, formatter=signed) -> str:
    low, high = number(row["ci_low"]), number(row["ci_high"])
    return "" if low is None else f"({formatter(low)} to {formatter(high)})".replace("-", "$-$")


def delta_cells(row: dict) -> list[str]:
    value = signed(number(row["value"])).replace("-", "$-$")
    return [pct(number(row["whole"])), pct(number(row["stitched"])), f"{value} {interval(row)}".strip(),
            f"{row['stitched_better']}/{row['stitched_worse']}/{row['tied']}"]


def paired_table(run: str, language_set: str, metrics: list[str], population: str = "common", level: str = "all") -> str:
    summary = rows(run, "summary.csv")
    body: list[list[str] | None] = []
    for metric in metrics:
        if body:
            body.append(None)
        for position, arm in enumerate(ARMS):
            row = find(summary, analysis="paired_delta", population=population, language_set=language_set,
                       slice=level, arm=arm, metric=metric)
            if row is None:
                continue
            body.append([METRICS[metric][1] if position == 0 else "", ARMS[arm][1], *delta_cells(row)])
    return tabular("llrrrc", ["Metric", "Recognizer", "Whole", "Stitched", r"$\Delta$ pp (95\% CI)", "B/W/T"], body)


def controls_table(run: str) -> str:
    summary = rows(run, "summary.csv")
    body: list[list[str] | None] = []
    for language_set in ("mono-ja", "mono-en"):
        if body:
            body.append(None)
        for position, arm in enumerate(ARMS):
            cells = [LANGUAGE_SETS[language_set] if position == 0 else "", ARMS[arm][1]]
            for metric in ("strict_cer", "relaxed_cer"):
                row = find(summary, analysis="paired_delta", population="common", language_set=language_set,
                           slice="all", arm=arm, metric=metric)
                cells += delta_cells(row)[:3]
            body.append(cells)
    header = ["Control", "Recognizer", "Whole", "Stitched", r"$\Delta$ pp (95\% CI)", "Whole", "Stitched",
              r"$\Delta$ pp (95\% CI)"]
    groups = (r" & & \multicolumn{3}{c}{Strict CER} & \multicolumn{3}{c}{Relaxed CER} \\"
              r" \cmidrule(lr){3-5} \cmidrule(lr){6-8}")
    return tabular("llrrrrrr", header, body, groups)


def slices_table(run: str, metric: str = "relaxed_cer") -> str:
    summary = [row for row in rows(run, "summary.csv") if row["analysis"] == "paired_delta" and row["metric"] == metric]
    labels = {"voice": "Voice", "switches": "Switch points", "scenario": "Scenario"}
    names = sorted({row["slice"] for row in summary if row["slice"].split("=")[0] in labels},
                   key=lambda name: (list(labels).index(name.split("=")[0]), name))
    arms = [arm for arm in ARMS if arm != "whisper-hint"]
    body: list[list[str] | None] = []
    previous = None
    for name in names:
        kind, level = name.split("=")
        if previous not in (None, kind):
            body.append(None)
        cells = [labels[kind] if kind != previous else "", tex(level)]
        for arm in arms:
            row = find(summary, slice=name, arm=arm)
            cells += [row["n_units"]] if arm == arms[0] else []
            cells += [pct(number(row["whole"])), pct(number(row["stitched"])),
                      signed(number(row["value"])).replace("-", "$-$"),
                      f"{row['stitched_better']}/{row['stitched_worse']}/{row['tied']}"]
        body.append(cells)
        previous = kind
    header = ["Slice", "Level", "Units", "Whole", "Stitched", r"$\Delta$", "B/W/T", "Whole", "Stitched", r"$\Delta$", "B/W/T"]
    groups = (rf" & & & \multicolumn{{4}}{{c}}{{{ARMS[arms[0]][1]}}} & \multicolumn{{4}}{{c}}{{{ARMS[arms[1]][1]}}} \\"
              r" \cmidrule(lr){4-7} \cmidrule(lr){8-11}")
    return tabular("llrrrrcrrrc", header, body, groups)


def entity_table(run: str) -> str:
    summary = rows(run, "summary.csv")
    body = []
    for arm in ARMS:
        cells = [ARMS[arm][1]]
        for metric in ("entity_error_rate", "entity_not_authored_rate"):
            pair = {source: find(summary, analysis="rate", population="common", language_set="mixed", slice="all", arm=arm,
                                 source_type=source, metric=metric) for source in ("whole", "stitched")}
            delta = find(summary, analysis="paired_delta", population="common", language_set="mixed", slice="all",
                         arm=arm, metric=metric)
            for source in ("whole", "stitched"):
                cells.append(f"{count(pair[source]['numerator'])}/{count(pair[source]['denominator'])} "
                             f"({pct(number(pair[source]['value']))})")
            cells.append(f"{signed(number(delta['value']))} {interval(delta)}".replace("-", "$-$").replace("$$-$$", "$-$"))
        body.append(cells)
    header = ["Recognizer", "Whole", "Stitched", r"$\Delta$ pp (95\% CI)", "Whole", "Stitched", r"$\Delta$ pp (95\% CI)"]
    groups = (r" & \multicolumn{3}{c}{Not resolved by any alias} & \multicolumn{3}{c}{Not in authored form} \\"
              r" \cmidrule(lr){2-4} \cmidrule(lr){5-7}")
    return tabular("lrrrrrr", header, body, groups)


def cost_table(run: str) -> str:
    latency = {(row["arm"], row["sample"]): row for row in rows(run, "figure-data/latency.csv")}
    costs = {row["item"]: row for row in rows(run, "figure-data/costs.csv") if row["stage"] == "asr"}
    status = rows(run, "figure-data/status_counts.csv")
    body = []
    for arm in ARMS:
        warm = latency[(arm, "warm")]
        ok = sum(int(row["cases"]) for row in status if row["arm"] == arm and row["status"] == "ok")
        planned = next(int(row["planned"]) for row in status if row["arm"] == arm)
        usd = costs[arm]["estimated_usd"]
        body.append([ARMS[arm][1], f"{ok}/{planned}", f"{float(warm['p50_seconds']):.2f}",
                     f"{float(warm['p95_seconds']):.2f}", f"{float(warm['clip_time_ratio']):.2f}",
                     f"{float(costs[arm]['audio_minutes']):.1f}", f"\\${float(usd):.3f}" if usd else "local"])
    header = ["Recognizer", "Scored/planned", "p50 s", "p95 s", "Time/audio", "Audio min", "Est. cost"]
    return tabular("lrrrrrr", header, body)


def flow_table(run: str) -> str:
    flow = rows(run, "figure-data/corpus_flow.csv")
    body: list[list[str] | None] = []
    for source in ("whole", "stitched"):
        if body:
            body.append(None)
        for position, language_set in enumerate(LANGUAGE_SETS):
            row = find(flow, source_type=source, language_set=language_set)
            body.append([source.capitalize() if position == 0 else "", LANGUAGE_SETS[language_set], row["prepared"],
                         row["excluded"], row["accepted"], row["flagged"], row["verified"]])
    return tabular("llrrrrr", ["Mode", "Scripts", "Rendered", "Excluded", "Frozen", "Flagged", "Listener-verified"], body)


def external_table(run: str, arms: list[str], language_sets: list[str], source: str, metrics: list[str]) -> str:
    summary = rows(run, "summary.csv")
    body: list[list[str] | None] = []
    for language_set in language_sets:
        if body:
            body.append(None)
        for position, arm in enumerate(arms):
            cells = [LANGUAGE_SETS[language_set] if position == 0 else "", ARMS[arm][1]]
            for index, metric in enumerate(metrics):
                row = find(summary, analysis="rate", population="common", language_set=language_set, slice="all", arm=arm,
                           source_type=source, metric=metric)
                if row is None or row["value"] == "":
                    cells += ([row["n_cases"] if row else "0"] if index == 0 else []) + ["n/a"]
                    continue
                cells += [row["n_cases"]] if index == 0 else []
                cells.append(f"{pct(number(row['value']))} {interval(row, pct)}".strip())
            body.append(cells)
    header = ["Speech", "Recognizer", "Clips", *(METRICS[metric][1] for metric in metrics)]
    return tabular("llr" + "r" * len(metrics), header, body)


FRAMES = {"ja-JP": "Japanese frame", "en-US": "English frame"}


def paired_scores(run: str) -> list[dict]:
    """Scored synthetic rows whose script, voice and arm were scored in both modes."""
    scored = [row for row in rows(run, "scores.csv") if row["scored"] == "True"]
    modes: dict[tuple[str, str, str], set[str]] = {}
    for row in scored:
        modes.setdefault((row["script_id"], row["voice"], row["arm"]), set()).add(row["source_type"])
    return [row for row in scored if modes[(row["script_id"], row["voice"], row["arm"])] >= {"whole", "stitched"}]


def entity_agreement(run: str) -> dict[tuple[str, str], dict[str, int]]:
    """Per frame and mode: clips with an expected entity, and which systems failed to resolve one."""
    cases = {case["id"]: case for case in jsonl(run, "dataset/cases.jsonl")}
    heard = {record["audit_id"]: not all(record["entity_realization"].values())
             for record in jsonl(run, "dataset/audit.jsonl") if record.get("entity_realization")}
    missed: dict[str, dict[str, bool]] = {}
    for row in paired_scores(run):
        if int(row["entities_expected"]) > 0:
            missed.setdefault(row["id"], {})[row["arm"]] = int(row["entities_missed"]) > 0
    table: dict[tuple[str, str], dict[str, int]] = {}
    for case_id, by_arm in sorted(missed.items()):
        case = cases[case_id]
        cell = table.setdefault((case["matrix_locale"], case["source_type"]), dict.fromkeys(
            ("clips", "gpt", "whisper", "listener", "all", "none"), 0))
        flags = (by_arm["gpt-transcribe-hint"], by_arm["whisper-auto"], heard[case["audit_id"]])
        cell["clips"] += 1
        for name, flag in zip(("gpt", "whisper", "listener"), flags):
            cell[name] += flag
        cell["all"] += all(flags)
        cell["none"] += not any(flags)
    return table


def entity_agreement_table(run: str) -> str:
    table = entity_agreement(run)
    body: list[list[str] | None] = []
    for frame, label in FRAMES.items():
        if body:
            body.append(None)
        for position, mode in enumerate(("whole", "stitched")):
            cell = table[(frame, mode)]
            body.append([label if position == 0 else "", mode.capitalize(),
                         *(str(cell[name]) for name in ("clips", "gpt", "whisper", "listener", "all", "none"))])
    header = ["Frame", "Mode", "Clips", ARMS["gpt-transcribe-hint"][1], ARMS["whisper-auto"][1], "Listener", "All three", "None"]
    groups = r" & & & \multicolumn{5}{c}{Clips with an entity not resolved by} \\ \cmidrule(lr){4-8}"
    return tabular("llrrrrrr", header, body, groups)


def entity_agreement_numbers(numbers: Numbers, run: str) -> None:
    for (frame, mode), cell in entity_agreement(run).items():
        for name, value in cell.items():
            numbers.set(f"{run}.entityclips.{frame}.{mode}.{name}", str(value))


OUTCOMES = {"exact": "Exact after relaxation", "alias": "Differs only by an approved alias",
            "script": "Latin text not kept, entities resolved", "other": "Other edits, entities resolved",
            "entity": "Entity not resolved"}


def outcome(row: dict) -> str:
    """One label per scored mixed clip, most consequential first."""
    if int(row["entities_missed"]) > 0:
        return "entity"
    if int(row["relaxed_edits"]) == 0:
        return "exact"
    if int(row["folded_edits"]) == 0:
        return "alias"
    return "script" if int(row["script_lost.en"]) > 0 else "other"


def outcome_counts(run: str) -> dict[tuple[str, str, str], int]:
    counts: dict[tuple[str, str, str], int] = {}
    for row in paired_scores(run):
        if row["language_set"] == "mixed":
            key = (row["arm"], row["source_type"], outcome(row))
            counts[key] = counts.get(key, 0) + 1
    return counts


def outcome_table(run: str) -> str:
    counts = outcome_counts(run)
    arms = [arm for arm in ARMS if any(key[0] == arm for key in counts)]
    body = [[label, *(str(counts.get((arm, source, name), 0)) for arm in arms for source in ("whole", "stitched"))]
            for name, label in OUTCOMES.items()]
    totals = [str(sum(counts.get((arm, source, name), 0) for name in OUTCOMES)) for arm in arms for source in ("whole", "stitched")]
    groups = " & " + " & ".join(rf"\multicolumn{{2}}{{c}}{{{ARMS[arm][1]}}}" for arm in arms) + r" \\ " + " ".join(
        rf"\cmidrule(lr){{{2 + 2 * index}-{3 + 2 * index}}}" for index in range(len(arms)))
    return tabular("l" + "rr" * len(arms), ["Outcome of a mixed clip", *["Whole", "Stitched"] * len(arms)],
                   [*body, None, ["Scored clips", *totals]], groups)


def outcome_numbers(numbers: Numbers, run: str) -> None:
    counts = outcome_counts(run)
    for arm in {key[0] for key in counts}:
        for source in ("whole", "stitched"):
            total = sum(counts.get((arm, source, name), 0) for name in OUTCOMES)
            for name in OUTCOMES:
                value = counts.get((arm, source, name), 0)
                numbers.set(f"{run}.outcome.{ARMS[arm][0]}.{source}.{name}", str(value))
                numbers.set(f"{run}.outcome.{ARMS[arm][0]}.{source}.{name}.pct", pct(value / total))
            for name, parts in (("harmless", ("exact", "alias")), ("atrisk", ("other", "entity"))):
                numbers.set(f"{run}.outcome.{ARMS[arm][0]}.{source}.{name}",
                            str(sum(counts.get((arm, source, part), 0) for part in parts)))


def examples_table(run: str, rule: str, limit: int) -> str:
    examples = [row for row in rows(run, "figure-data/failure_examples.csv")
                if row["selection_rule"] == rule and row["arm"] != "whisper-hint"]
    chosen = sorted({int(row["example"]) for row in examples})[:limit]
    lines = [r"\begin{tabularx}{\linewidth}{@{}llXr@{}}", r"\toprule",
             r"Recognizer & Mode & Output & CER \\"]
    for example in chosen:
        group = [row for row in examples if int(row["example"]) == example]
        lines += [r"\midrule", rf"\multicolumn{{4}}{{@{{}}l}}{{\textbf{{{tex(group[0]['script_id'])}}}, "
                  rf"{tex(group[0]['voice'])}. Reference: {tex(group[0]['reference'])}}} \\"]
        for row in sorted(group, key=lambda r: (list(ARMS).index(r["arm"]), r["source_type"] != "whole")):
            lines.append(f"{ARMS[row['arm']][1]} & {row['source_type']} & {tex(row['prediction'])} & "
                         f"{pct(number(row['relaxed_cer']), 0)} \\\\")
    return "\n".join([*lines, r"\bottomrule", r"\end{tabularx}", ""])


# ---------------------------------------------------------------- figures

COLORS = {"whole": "warmochre", "stitched": "mutedblue"}


def axis(x_max: float, width: float, bottom: float, top: float, step: float, x_min: float = 0.0) -> tuple[list[str], float]:
    scale = width / (x_max - x_min)
    lines = [rf"\draw[black!55] (0,{bottom}) -- ({width},{bottom});"]
    tick = x_min
    while tick <= x_max + 1e-9:
        x = (tick - x_min) * scale
        lines.append(rf"\draw[black!12] ({x:.3f},{bottom}) -- ({x:.3f},{top});")
        lines.append(rf"\node[below, font=\footnotesize] at ({x:.3f},{bottom}) {{{tick:g}}};")
        tick += step
    return lines, scale


def paired_figure(run: str, metrics: list[str]) -> str:
    summary = rows(run, "summary.csv")
    cells = []
    for metric in metrics:
        for arm in ARMS:
            pair = {source: find(summary, analysis="rate", population="common", language_set="mixed", slice="all", arm=arm,
                                 source_type=source, metric=metric) for source in COLORS}
            cells.append((metric, arm, pair))
    highest = max(number(row["ci_high"] or row["value"]) for _, _, pair in cells for row in pair.values())
    x_max = 10 * (int(100 * highest / 10) + 1)
    height = 0.46 * len(cells) + 0.5 * (len(metrics) - 1)
    lines, scale = axis(x_max, 8.6, 0, height + 0.15, 10 if x_max <= 60 else 20)
    y = height
    previous = None
    for metric, arm, pair in cells:
        if previous not in (None, metric):
            y -= 0.5
        if previous != metric:
            lines.append(rf"\node[anchor=east, font=\small\bfseries] at (-2.55,{y - 0.23:.2f}) {{{METRICS[metric][1]}}};")
        y -= 0.46
        lines.append(rf"\node[anchor=east, font=\footnotesize] at (-0.15,{y + 0.23:.2f}) {{{ARMS[arm][1]}}};")
        for source, offset in (("whole", 0.31), ("stitched", 0.15)):
            row, color = pair[source], COLORS[source]
            value, low, high = (100 * number(row[name]) * scale for name in ("value", "ci_low", "ci_high"))
            lines.append(rf"\draw[{color}, line width=0.9pt] ({low:.3f},{y + offset:.2f}) -- ({high:.3f},{y + offset:.2f});")
            lines.append(rf"\fill[{color}] ({value:.3f},{y + offset:.2f}) circle (1.9pt);")
        previous = metric
    legend = height + 0.5
    lines += [rf"\fill[warmochre] (0.1,{legend}) circle (1.9pt); \node[anchor=west, font=\footnotesize] at (0.2,{legend}) {{Whole utterance}};",
              rf"\fill[mutedblue] (3.0,{legend}) circle (1.9pt); \node[anchor=west, font=\footnotesize] at (3.1,{legend}) {{Stitched}};",
              rf"\node[font=\footnotesize] at (4.3,-0.62) {{Error rate on mixed clips (\%), with 95\% interval}};"]
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}\n"


def delta_figure(run: str, metrics: list[str]) -> str:
    summary = rows(run, "summary.csv")
    cells = [(metric, arm, find(summary, analysis="paired_delta", population="common", language_set="mixed",
                                slice="all", arm=arm, metric=metric)) for metric in metrics for arm in ARMS]
    low = min(100 * number(row["ci_low"]) for _, _, row in cells)
    high = max(100 * number(row["ci_high"]) for _, _, row in cells)
    x_min, x_max = 10 * (int(low // 10)), 10 * (int(high // 10) + 1)
    height = 0.36 * len(cells) + 0.4 * (len(metrics) - 1)
    lines, scale = axis(x_max, 8.6, 0, height + 0.1, 10, x_min)
    zero = -x_min * scale
    lines.append(rf"\draw[black!70] ({zero:.3f},0) -- ({zero:.3f},{height + 0.1});")
    marks = {"gpt-transcribe-hint": "inkblue", "whisper-auto": "warmochre", "whisper-hint": "warmochre!55"}
    y = height
    previous = None
    for metric, arm, row in cells:
        if previous not in (None, metric):
            y -= 0.4
        if previous != metric:
            lines.append(rf"\node[anchor=east, font=\small\bfseries] at (-2.55,{y - 0.18:.2f}) {{{METRICS[metric][1]}}};")
        y -= 0.36
        value, lo, hi = ((100 * number(row[name]) - x_min) * scale for name in ("value", "ci_low", "ci_high"))
        lines.append(rf"\node[anchor=east, font=\footnotesize] at (-0.15,{y + 0.18:.2f}) {{{ARMS[arm][1]}}};")
        lines.append(rf"\draw[{marks[arm]}, line width=0.9pt] ({lo:.3f},{y + 0.18:.2f}) -- ({hi:.3f},{y + 0.18:.2f});")
        lines.append(rf"\fill[{marks[arm]}] ({value:.3f},{y + 0.18:.2f}) circle (1.9pt);")
        previous = metric
    lines += [rf"\node[font=\footnotesize] at (4.3,-0.62) {{Stitched minus whole (percentage points); left of zero favors stitched}};"]
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}\n"


def scatter_figure(run: str, arms: list[str]) -> str:
    """Each mixed unit's relaxed CER in both modes. Marker area grows with the number of coincident units."""
    scores = [row for row in rows(run, "scores.csv") if row["language_set"] == "mixed" and row["scored"] == "True"]
    size, panels = 4.6, []
    for index, arm in enumerate(arms):
        units: dict[tuple[str, str], dict[str, float]] = {}
        for row in scores:
            if row["arm"] == arm:
                cer = min(1.0, int(row["relaxed_edits"]) / int(row["relaxed_chars"]))
                units.setdefault((row["script_id"], row["voice"]), {})[row["source_type"]] = cer
        pairs = [(unit["whole"], unit["stitched"]) for unit in units.values() if len(unit) == 2]
        left = index * (size + 1.7)
        lines = [rf"\begin{{scope}}[shift={{({left},0)}}]",
                 rf"\draw[black!55] (0,0) rectangle ({size},{size});",
                 rf"\draw[black!30, dashed] (0,0) -- ({size},{size});"]
        for tick in (0, 25, 50, 75, 100):
            at = tick / 100 * size
            lines.append(rf"\node[below, font=\footnotesize] at ({at:.2f},0) {{{tick}}};")
            lines.append(rf"\node[left, font=\footnotesize] at (0,{at:.2f}) {{{tick}}};")
        counted: dict[tuple[float, float], int] = {}
        for whole, stitched in pairs:
            key = (round(whole * 50) / 50, round(stitched * 50) / 50)
            counted[key] = counted.get(key, 0) + 1
        for (whole, stitched), total in sorted(counted.items()):
            color = "mutedblue" if stitched < whole else "warmochre" if stitched > whole else "black!45"
            radius = 1.3 * total ** 0.5
            lines.append(rf"\fill[{color}, fill opacity=0.6] ({whole * size:.3f},{stitched * size:.3f}) circle ({radius:.2f}pt);")
        better = sum(stitched < whole for whole, stitched in pairs)
        worse = sum(stitched > whole for whole, stitched in pairs)
        lines += [rf"\node[font=\small\bfseries] at ({size / 2},{size + 0.3}) {{{ARMS[arm][1]}}};",
                  rf"\node[anchor=south east, font=\footnotesize, text=mutedblue] at ({size - 0.05},0.05) {{stitched better: {better}}};",
                  rf"\node[anchor=north west, font=\footnotesize, text=warmochre] at (0.05,{size - 0.05}) {{stitched worse: {worse}}};",
                  rf"\node[font=\footnotesize] at ({size / 2},-0.62) {{Whole-utterance relaxed CER (\%)}};"]
        if index == 0:
            lines.append(rf"\node[rotate=90, font=\footnotesize] at (-0.85,{size / 2}) {{Stitched relaxed CER (\%)}};")
        panels.append("\n".join([*lines, r"\end{scope}"]))
    return "\\begin{tikzpicture}\n" + "\n".join(panels) + "\n\\end{tikzpicture}\n"


def flow_figure(run: str) -> str:
    flow = rows(run, "figure-data/corpus_flow.csv")
    status = rows(run, "figure-data/status_counts.csv")
    scripts = len({record["audit_id"].split("--", 1)[0] for record in jsonl(run, "dataset/audit.jsonl")})
    total = lambda stage, source: sum(int(r[stage]) for r in flow if r["source_type"] == source)  # noqa: E731
    arms = len({row["arm"] for row in status})
    ok = sum(int(row["cases"]) for row in status if row["status"] == "ok")
    planned = sum(int(row["cases"]) for row in status)
    boxes = [("Scripts", f"{scripts}", "held out"),
             ("Rendered", f"{total('prepared', 'whole')} + {total('prepared', 'stitched')}", "whole + stitched"),
             ("Excluded", f"{total('excluded', 'whole')} + {total('excluded', 'stitched')}", "by the audit"),
             ("Frozen", f"{total('accepted', 'whole')} + {total('accepted', 'stitched')}", "eligible clips"),
             ("Verified", f"{total('verified', 'whole')} + {total('verified', 'stitched')}", "unflagged"),
             ("Scored", f"{ok}/{planned}", f"results, {arms} arms")]
    lines = []
    for index, (title, value, note) in enumerate(boxes):
        x = index * 2.58
        lines.append(rf"\node[draw=inkblue, rounded corners=2pt, text width=1.95cm, minimum height=1.45cm, align=center, "
                     rf"font=\footnotesize] (b{index}) at ({x:.2f},0) {{\textbf{{{title}}}\\[1pt]{{\normalsize {value}}}\\[1pt]{note}}};")
        if index:
            lines.append(rf"\draw[-{{Stealth[length=4pt]}}, inkblue] (b{index - 1}) -- (b{index});")
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    numbers = Numbers()
    present = [run for run, run_id in RUNS.items() if (EVIDENCE / run_id).is_dir()]
    for run in present:
        summary_numbers(numbers, run)
        figure_numbers(numbers, run)
        audit_numbers(numbers, run)
        human_numbers(numbers, run)
        if run in SYNTHETIC:
            outcome_numbers(numbers, run)
            entity_agreement_numbers(numbers, run)
            durations = [case["duration_ms"] / 1000 for case in jsonl(run, "dataset/cases.jsonl")]
            numbers.set(f"{run}.clip.maxseconds", f"{max(durations):.1f}")
            numbers.set(f"{run}.clip.medianseconds", f"{statistics.median(durations):.1f}")
    if {"final", "machine"} <= set(present):
        rerun_numbers(numbers, "machine", "final")
    outputs = {"numbers.tex": numbers.text()}
    for run in (name for name in SYNTHETIC if name in present):
        outputs |= {
            f"{run}-tab-flow.tex": flow_table(run),
            f"{run}-tab-main.tex": paired_table(run, "mixed", ["strict_cer", "relaxed_cer", "alias_folded_cer",
                                                               "span_cer.en", "span_cer.ja", "script_loss.en"]),
            f"{run}-tab-verified.tex": paired_table(run, "mixed", ["strict_cer", "relaxed_cer"], "verified"),
            f"{run}-tab-controls.tex": controls_table(run),
            **{f"{run}-tab-frame-{frame[:2]}.tex": paired_table(
                run, "mixed", ["strict_cer", "relaxed_cer", "script_loss.en", "entity_error_rate"], level=f"frame={frame}")
               for frame in ("ja-JP", "en-US")},
            f"{run}-tab-entity.tex": entity_table(run),
            f"{run}-tab-outcome.tex": outcome_table(run),
            f"{run}-tab-entityclips.tex": entity_agreement_table(run),
            f"{run}-tab-slices.tex": slices_table(run),
            f"{run}-tab-cost.tex": cost_table(run),
            f"{run}-tab-examples.tex": examples_table(run, "largest_swing", 6),
            f"{run}-tab-examples-random.tex": examples_table(run, "seeded_random", 6),
            f"{run}-fig-flow.tex": flow_figure(run),
            f"{run}-fig-paired.tex": paired_figure(run, ["strict_cer", "relaxed_cer", "alias_folded_cer"]),
            f"{run}-fig-delta.tex": delta_figure(run, ["strict_cer", "relaxed_cer", "alias_folded_cer", "span_cer.en",
                                                       "span_cer.ja", "entity_error_rate"]),
            f"{run}-fig-scatter.tex": scatter_figure(run, ["gpt-transcribe-hint", "whisper-auto"]),
        }
    if "jecs" in present:
        outputs["jecs-tab.tex"] = external_table("jecs", ["whisper-auto", "whisper-hint"],
                                                 ["mixed", "mono-ja", "mono-en"], "human",
                                                 ["strict_cer", "relaxed_cer", "span_cer.en"])
    if "golden" in present:
        outputs["golden-tab.tex"] = external_table("golden", list(ARMS), ["mono-ja"], "external",
                                                   ["strict_cer", "relaxed_cer"])
    for name, text in outputs.items():
        (OUT / name).write_text(text, encoding="utf-8")
    print(f"{len(numbers.values)} numbers and {len(outputs) - 1} tables and figures from {', '.join(present)}")


if __name__ == "__main__":
    main()
