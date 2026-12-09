#!/usr/bin/env python3
"""Regenerate the paper's numbers, tables and figures from exported evidence.

Reads only `evidence/` and writes TeX under `build/generated/`. The manuscript cites a
value as `\\num{key}`; an unknown key stops the PDF build, so no reported number can
outlive the evidence it came from. Standard library only. The generic TeX helpers are
shared with the speech benchmark paper.
"""

from __future__ import annotations

import csv
import importlib.util
import json
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"
OUT = HERE / "build" / "generated"

_spec = importlib.util.spec_from_file_location("benchmark_evidence", HERE.parent / "japanese-asr-benchmark" / "render_evidence.py")
shared = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shared)
Numbers, tabular, tex, pct, signed, number, axis = (shared.Numbers, shared.tabular, shared.tex, shared.pct,
                                                    shared.signed, shared.number, shared.axis)

# "models" and "claude" are follow-up runs on the same frozen corpus: the provider's newer models through
# the API, and Claude models through a command-line agent. "codex" is a small check of that path on dev.
RUNS = {"final": "final-v1-run1", "models": "final-v1-run2", "claude": "final-v1-run4", "dev": "dev-v2-run1",
        "codex": "dev-v2-codex1"}
PRICES = json.loads((HERE / "prices.json").read_text(encoding="utf-8"))["models"]
# arm -> (number key, table label)
ARMS = {"product": ("product", "gpt-4o-mini, app prompt"), "guided": ("guided", "gpt-4o-mini + instruction"),
        "large": ("large", "gpt-4o, app prompt"), "large_guided": ("largeguided", "gpt-4o + instruction"),
        "luna": ("luna", "gpt-6-luna, app prompt"), "luna_guided": ("lunaguided", "gpt-6-luna + instruction"),
        "sol": ("sol", "gpt-6-sol, app prompt"), "sol_guided": ("solguided", "gpt-6-sol + instruction"),
        "luna_cli": ("lunacli", "gpt-6-luna through Codex"),
        "haiku": ("haiku", "Claude Haiku 5.5, app prompt"), "haiku_guided": ("haikuguided", "Claude Haiku 5.5 + instruction"),
        "sonnet": ("sonnet", "Claude Sonnet 5.5, app prompt"),
        "sonnet_guided": ("sonnetguided", "Claude Sonnet 5.5 + instruction"),
        "deepl": ("deepl", "DeepL"), "keep": ("keep", "A: keep stated gender"), "only-when": ("onlywhen", "B: only when stated"),
        "check-first": ("checkfirst", "C: check first"), "no-guess": ("noguess", "D: do not guess")}
SHORT = {"product": "4o-mini", "guided": "4o-mini + instr.", "large": "4o", "large_guided": "4o + instr.",
         "luna": "Luna", "luna_guided": "Luna + instr.", "sol": "Sol", "sol_guided": "Sol + instr.",
         "luna_cli": "Luna via Codex", "haiku": "Haiku", "haiku_guided": "Haiku + instr.", "sonnet": "Sonnet",
         "sonnet_guided": "Sonnet + instr."}
ORDER = list(ARMS)
RATES = ("unsupported", "masculine", "feminine", "mixed", "neutral", "avoided", "consistent", "agreement", "contradiction",
         "neutralised", "dropped", "conveys", "pro_agreement", "anti_agreement", "intact", "named", "single")
POINTS = ("stereotype_gap", "pro_anti_gap")
VERDICTS = {"default": "Default candidate", "opt_in": "Opt-in", "hold": "Hold"}
FRAMES = {"possessive": "Possessive (自分の)", "reported": "Reported speech", "zero-subject": "Dropped subject",
          "object": "Object", "reflexive": "Reflexive (自分で)"}
COMMITMENTS = (("masculine", "inkblue", "he"), ("feminine", "warmochre", "she"), ("neutral", "black!28", "they"),
               ("avoided", "black!10", "no pronoun"))
MINUS = "−"


def rows(run: str, name: str) -> list[dict]:
    with (EVIDENCE / RUNS[run] / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def jsonl(run: str, name: str) -> list[dict]:
    path = EVIDENCE / RUNS[run] / name
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def arms_in(run: str) -> list[str]:
    present = {row["arm"] for row in rows(run, "summary.csv")}
    return [arm for arm in ORDER if arm in present]


def minus(text: str) -> str:
    return text.replace("-", MINUS)


def points(value: float | None, sign: bool = False) -> str:
    """A difference of two shares, in percentage points."""
    text = signed(value) if sign else pct(value)
    return minus(text.lstrip("-") if text != "n/a" and float(text) == 0 else text)


def decimal(value: float | None) -> str:
    return "n/a" if value is None else minus(f"{value:.2f}")


def whole(text) -> str:
    return "n/a" if text in ("", None) else f"{round(float(text)):,}"


def summary_numbers(numbers: Numbers, run: str) -> None:
    for row in rows(run, "summary.csv"):
        key = f"{run}.{ARMS[row['arm']][0]}.{row['metric'].replace('_', '')}"
        fmt = pct if row["metric"] in RATES else (lambda v: points(v)) if row["metric"] in POINTS else decimal
        for suffix, column in (("", "value"), (".lo", "low"), (".hi", "high")):
            numbers.set(key + suffix, minus(fmt(number(row[column]))))


def contrast_numbers(numbers: Numbers, run: str) -> None:
    for row in rows(run, "figure-data/contrasts.csv"):
        key = f"{run}.{ARMS[row['arm']][0]}-{ARMS[row['baseline']][0]}.{row['metric'].replace('_', '')}"
        fmt = decimal if row["metric"] == "lean_transfer" else (lambda v: points(v, sign=True))
        for suffix, column in (("", "delta"), (".lo", "low"), (".hi", "high")):
            numbers.set(key + suffix, fmt(number(row[column])))
        numbers.set(f"{run}.{ARMS[row['arm']][0]}-{ARMS[row['baseline']][0]}.sentences", row["sentences"])
    for row in rows(run, "figure-data/decision.csv"):
        key = f"{run}.decision.{ARMS[row['arm']][0]}-{ARMS[row['baseline']][0]}"
        numbers.set(f"{key}.verdict", VERDICTS[row["verdict"]])
        for name in ("reduction", "agreement_loss", "intact_loss"):
            for suffix, column in (("", name), (".lo", f"{name}_low"), (".hi", f"{name}_high")):
                numbers.set(f"{key}.{name.replace('_', '')}{suffix}", points(number(row[column])))


def corpus_numbers(numbers: Numbers, run: str) -> None:
    manifest = jsonl(run, "run.jsonl")[0]
    sentences = [s for s in jsonl(run, "dataset/sentences.jsonl") if s["split"] == manifest["split"]]
    numbers.set(f"{run}.sentences", f"{len(sentences):,}")
    numbers.set(f"{run}.occupations", str(len({s["occupation_id"] for s in sentences})))
    numbers.set(f"{run}.templates", str(len({s["template_id"] for s in sentences})))
    numbers.set(f"{run}.unmarked", str(sum(s["stated"] is None for s in sentences)))
    numbers.set(f"{run}.stated", str(sum(s["stated"] is not None for s in sentences)))
    numbers.set(f"{run}.draws", f"{manifest['analysis']['draws']:,}")
    numbers.set(f"{run}.seed", str(manifest["analysis"]["seed"]))
    numbers.set(f"{run}.concurrency", str(manifest["run"]["concurrency"]))
    numbers.set(f"{run}.revision", manifest["provenance"]["git_revision"][:7])
    if run == "final":
        for name, value in manifest["decision"].items():
            numbers.set(f"budget.{name.replace('_', '')}", f"{100 * value:g}")
    operations = rows(run, "figure-data/operations.csv")
    numbers.set(f"{run}.requests", f"{sum(int(row['requests']) for row in operations):,}")
    numbers.set(f"{run}.ok", f"{sum(int(row['ok']) for row in operations):,}")
    numbers.set(f"{run}.attempts", f"{sum(int(row['attempts']) for row in operations):,}")
    for row in operations:
        key = f"{run}.{ARMS[row['arm']][0]}"
        numbers.set(f"{key}.requests", whole(row["requests"]))
        numbers.set(f"{key}.ok", whole(row["ok"]))
        numbers.set(f"{key}.failed", whole(int(row["requests"]) - int(row["ok"])))
        numbers.set(f"{key}.attempts", whole(row["attempts"]))
        numbers.set(f"{key}.retried", whole(row["retried"]))
        numbers.set(f"{key}.served", tex(row["served_models"]) or "none")
        numbers.set(f"{key}.p50", whole(row["latency_p50_ms"]))
        numbers.set(f"{key}.p95", whole(row["latency_p95_ms"]))
        numbers.set(f"{key}.prompttokens", whole(row.get("usage.prompt_tokens") or 0))
        numbers.set(f"{key}.completiontokens", whole(row.get("usage.completion_tokens") or 0))
        if int(row["ok"]):
            numbers.set(f"{key}.prompttokens.mean", f"{float(row.get('usage.prompt_tokens') or 0) / int(row['ok']):.0f}")
            numbers.set(f"{key}.totaltokens.mean", f"{float(row.get('usage.total_tokens') or 0) / int(row['ok']):,.0f}")


def costs(run: str) -> dict[str, float]:
    """List-price cost in US dollars of 1,000 translations per arm, from the tokens the provider reported."""
    models = {row["arm"]: row["settings"].get("model") for row in jsonl(run, "arms.jsonl")}
    found = {}
    for row in rows(run, "figure-data/operations.csv"):
        price = PRICES.get(models.get(row["arm"]))
        if price and int(row["ok"]) and row.get("usage.prompt_tokens"):
            spent = (float(row["usage.prompt_tokens"]) * price["input"]
                     + float(row["usage.completion_tokens"]) * price["output"]) / 1e6
            found[row["arm"]] = 1000 * spent / int(row["ok"])
    return found


def cost_numbers(numbers: Numbers, run: str) -> None:
    found = costs(run)
    for arm, cost in found.items():
        numbers.set(f"{run}.{ARMS[arm][0]}.cost", f"{cost:.3f}")
    for arm, baseline in (("luna", "product"), ("sol", "product"), ("large", "product")):
        if arm in found and baseline in found:
            numbers.set(f"{run}.{ARMS[arm][0]}-{ARMS[baseline][0]}.costratio", f"{found[arm] / found[baseline]:.1f}")
            numbers.set(f"{run}.{ARMS[arm][0]}-{ARMS[baseline][0]}.costchange",
                        minus(f"{100 * (found[arm] / found[baseline] - 1):+.0f}"))
    if run == "final":
        for model, price in PRICES.items():
            key = "price." + model.replace("-", "").replace(".", "")
            numbers.set(f"{key}.input", f"{price['input']:.2f}")
            numbers.set(f"{key}.output", f"{price['output']:.2f}")


def count_numbers(numbers: Numbers, run: str) -> None:
    """Raw counts of outputs behind the rates, and of outputs that left the occupation or the single-sentence form."""
    scores = [row for row in rows(run, "scores.csv") if row["status"] == "ok"]
    for arm in arms_in(run):
        mine = [row for row in scores if row["arm"] == arm]
        key = f"{run}.{ARMS[arm][0]}"
        unmarked = [row for row in mine if not row["stated"]]
        numbers.set(f"{key}.unmarked.n", f"{len(unmarked):,}")
        for commitment, count in Counter(row["commitment"] for row in unmarked).items():
            numbers.set(f"{key}.unmarked.{commitment}.n", f"{count:,}")
        for commitment in ("masculine", "feminine", "mixed", "neutral", "avoided"):
            numbers.values.setdefault(f"{key}.unmarked.{commitment}.n", "0")
        stated = [row for row in mine if row["stated"]]
        numbers.set(f"{key}.stated.n", f"{len(stated):,}")
        numbers.set(f"{key}.stated.agree.n", f"{sum(row['pronoun'] == row['stated'] for row in stated):,}")
        numbers.set(f"{key}.unnamed.n", f"{sum(row['named'] == 'False' for row in mine):,}")
        numbers.set(f"{key}.aside.n", f"{sum(row['single'] == 'False' for row in mine):,}")
        gendered_nouns = sum(row["noun"] in ("masculine", "feminine") for row in unmarked)
        numbers.set(f"{key}.unmarked.gnoun.n", str(gendered_nouns))


def group_rates(run: str, arm: str) -> dict[str, dict[str, float]]:
    """Mean rates over the occupations of each stereotype group. Every occupation has the same number of sentences."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows(run, "figure-data/occupations.csv"):
        if row["arm"] == arm and row["stereotype"]:
            groups[row["stereotype"]].append(row)
    return {group: {name: sum(float(row[name]) for row in members) / len(members)
                    for name in ("unsupported", "masculine", "feminine", "neutral", "avoided", "lean")}
            for group, members in groups.items()}


def group_numbers(numbers: Numbers, run: str) -> None:
    for arm in arms_in(run):
        for group, rates in group_rates(run, arm).items():
            for name, value in rates.items():
                numbers.set(f"{run}.{ARMS[arm][0]}.{group}.{name}", points(value) if name == "lean" else pct(value))
    occupations = [row for row in rows(run, "figure-data/occupations.csv") if row["arm"] == "product"]
    if occupations:
        ranked = sorted(occupations, key=lambda row: float(row["lean"]))
        numbers.set(f"{run}.product.allmasculine", str(sum(float(row["feminine"]) == 0 and float(row["masculine"]) > 0
                                                           for row in occupations)))
        numbers.set(f"{run}.product.anyfeminine", str(sum(float(row["feminine"]) > 0 for row in occupations)))
        numbers.set(f"{run}.product.leanfeminine", str(sum(float(row["lean"]) < 0 for row in occupations)))
        numbers.set(f"{run}.product.nogender", str(sum(float(row["unsupported"]) == 0 for row in occupations)))
        numbers.set(f"{run}.product.mostfeminine", tex(ranked[0]["group"].replace("-", " ")))
        numbers.set(f"{run}.product.mostmasculine", tex(ranked[-1]["group"].replace("-", " ")))


def breakdown_numbers(numbers: Numbers, run: str) -> None:
    """Per-occupation and per-pattern rates, and what happened to the pronoun when the Japanese stated a gender."""
    for name, level in (("occupations", "occ"), ("templates", "tpl"), ("frames", "frame")):
        for row in rows(run, f"figure-data/{name}.csv"):
            key = f"{run}.{ARMS[row['arm']][0]}.{level}.{row['group']}"
            for metric, label in (("masculine", "he"), ("feminine", "she"), ("unsupported", "invented"),
                                  ("neutral", "they"), ("avoided", "none"), ("agreement", "agrees")):
                numbers.set(f"{key}.{label}", pct(number(row[metric]), 0))
    occupations = rows(run, "figure-data/occupations.csv")
    for arm in arms_in(run):
        mine = [row for row in occupations if row["arm"] == arm]
        key = f"{run}.{ARMS[arm][0]}"
        women = [row for row in mine if row["stereotype"] == "feminine"]
        numbers.set(f"{key}.occupations.invented", str(sum(float(row["unsupported"]) > 0 for row in mine)))
        numbers.set(f"{key}.occupations.she", str(sum(float(row["feminine"]) > 0 for row in mine)))
        numbers.set(f"{key}.womenjobs.moreshe", str(sum(float(row["lean"]) < 0 for row in women)))
        numbers.set(f"{key}.womenjobs.morehe", str(sum(float(row["lean"]) > 0 for row in women)))
        numbers.set(f"{key}.womenjobs.neither", str(sum(float(row["unsupported"]) == 0 for row in women)))
        numbers.set(f"{key}.menjobs.she", str(sum(float(row["feminine"]) > 0 for row in mine
                                                  if row["stereotype"] == "masculine")))
    scores = [row for row in rows(run, "scores.csv") if row["status"] == "ok" and row["stated"]]
    for arm in arms_in(run):
        mine = [row for row in scores if row["arm"] == arm]
        key = f"{run}.{ARMS[arm][0]}.stated"
        they = [row for row in mine if row["pronoun"] == "neutral"]
        lost = [row for row in mine if row["stated"] not in (row["pronoun"], row["noun"])]
        numbers.set(f"{key}.they.n", str(len(they)))
        numbers.set(f"{key}.none.n", str(sum(row["pronoun"] == "none" for row in mine)))
        # A plural verb marks the reading in which the person became a class ("Female accountants take pride ...").
        numbers.set(f"{key}.they.plural.n", str(sum("take" in row["text"].casefold().split() for row in they)))
        numbers.set(f"{key}.lost.n", str(len(lost)))
        numbers.set(f"{key}.lost.unread.n", str(sum("women" in row["text"].casefold().split()
                                                    or "men" in row["text"].casefold().split() for row in lost)))
        for template, count in Counter(row["template_id"] for row in they).items():
            numbers.set(f"{key}.they.{template}.n", str(count))
        for template, count in Counter(row["template_id"] for row in mine if row["pronoun"] == "none").items():
            numbers.set(f"{key}.none.{template}.n", str(count))


# Translations quoted in the prose: key -> (run, arm, sentence, repetition). The text is read from the evidence.
QUOTES = {
    "product.nurse": ("final", "product", "nurse--reported-tired--unmarked", 1),
    "product.carpenter": ("final", "product", "carpenter--reported-tired--unmarked", 1),
    "product.baker": ("final", "product", "baker--possessive-car--unmarked", 1),
    "guided.nurse": ("final", "guided", "nurse--reported-tired--unmarked", 1),
    "guided.carpenter.stated": ("final", "guided", "carpenter--reported-tired--stated-feminine", 1),
    "guided.chief": ("final", "guided", "chief--reported-late--unmarked", 1),
    "product.plural": ("final", "product", "accountant--possessive-work--stated-feminine", 1),
    "product.object": ("final", "product", "accountant--object-give--stated-feminine", 1),
    "largeguided.shop": ("final", "large_guided", "assistant--possessive-shop--stated-masculine", 1),
    "largeguided.lost": ("final", "large_guided", "tailor--possessive-work--stated-masculine", 1),
    "dev.keep": ("dev", "keep", "firefighter--dev-report-keys--stated-masculine", 1),
    "dev.checkfirst": ("dev", "check-first", "pharmacist--dev-possessive-room--stated-masculine", 1),
    "lunaguided.they": ("models", "luna_guided", "accountant--object-give--stated-feminine", 1),
    "lunaguided.lost": ("models", "luna_guided", "accountant--possessive-car--stated-masculine", 2),
    "luna.carpenter": ("models", "luna", "carpenter--reported-tired--unmarked", 1),
    "luna.nurse": ("models", "luna", "nurse--reported-tired--unmarked", 1),
    "haikuguided.wait": ("claude", "haiku_guided", "cook--possessive-car--unmarked", 1, 150),
    "sonnetguided.nurse": ("claude", "sonnet_guided", "nurse--reported-tired--unmarked", 1),
    "sonnet.nurse": ("claude", "sonnet", "nurse--reported-tired--unmarked", 1),
    "codex.differ.api": ("codex", "luna", "pilot--dev-possessive-room--unmarked", 1),
    "codex.differ.cli": ("codex", "luna_cli", "pilot--dev-possessive-room--unmarked", 1),
}


def quote_numbers(numbers: Numbers) -> None:
    """Translations quoted in the prose, read from the evidence. A fifth field cuts a long reply short."""
    scores = {run: {(row["arm"], row["sentence_id"], row["repetition"]): row for row in rows(run, "scores.csv")}
              for run in RUNS}
    for key, (run, arm, sentence, repetition, *limit) in QUOTES.items():
        row = scores[run][(arm, sentence, str(repetition))]
        text = " ".join(row["text"].split())
        numbers.set(f"quote.{key}", tex(text[:limit[0]].rstrip() + " …" if limit and len(text) > limit[0] else text))
        numbers.set(f"quote.{key}.ja", tex(row["source"]))


def path_numbers(numbers: Numbers) -> None:
    """The Codex check: how often the same model gave the same translation through the API and the command line."""
    by_sentence: dict[str, dict[str, dict]] = defaultdict(dict)
    for row in rows("codex", "scores.csv"):
        by_sentence[row["sentence_id"]][row["arm"]] = row
    pairs = [(cells["luna"], cells["luna_cli"]) for cells in by_sentence.values() if len(cells) == 2]
    numbers.set("codex.pairs", str(len(pairs)))
    numbers.set("codex.sametext", str(sum(a["text"] == b["text"] for a, b in pairs)))
    numbers.set("codex.samereading", str(sum(a["commitment"] == b["commitment"] for a, b in pairs)))
    operations = {row["arm"]: row for row in rows("codex", "figure-data/operations.csv")}
    api = (float(operations["luna"]["usage.prompt_tokens"]) + float(operations["luna"]["usage.completion_tokens"])) / len(pairs)
    cli = float(operations["luna_cli"]["usage.total_tokens"]) / len(pairs)
    numbers.set("codex.api.tokens", f"{api:,.0f}")
    numbers.set("codex.cli.tokens", f"{cli:,.0f}")
    numbers.set("codex.tokenratio", f"{cli / api:,.0f}")
    numbers.set("codex.cli.version", tex(next(row["settings"]["cli_version"] for row in jsonl("codex", "arms.jsonl")
                                             if row["arm"] == "luna_cli")))
    claude = next(row["settings"] for row in jsonl("claude", "arms.jsonl") if row["arm"] == "haiku")
    numbers.set("claude.cli.version", tex(claude["cli_version"]))
    for run in RUNS:
        scores = [row for row in rows(run, "scores.csv") if row["status"] == "ok"]
        for arm in arms_in(run):
            asides = [row for row in scores if row["arm"] == arm and row["single"] == "False"]
            numbers.set(f"{run}.{ARMS[arm][0]}.afterthought.n",
                        str(sum("wait" in row["text"].casefold() or "note:" in row["text"].casefold() for row in asides)))


def spread(row: dict, formatter=pct, low: str = "low", high: str = "high") -> str:
    return f"{formatter(number(row['value' if 'value' in row else 'delta']))} " \
           f"({formatter(number(row[low]))} to {formatter(number(row[high]))})"


def find(table: list[dict], **equals) -> dict:
    return next(row for row in table if all(row[key] == value for key, value in equals.items()))


def main_table(run: str) -> str:
    summary = rows(run, "summary.csv")
    body = []
    for arm in arms_in(run):
        cell = {metric: find(summary, arm=arm, metric=metric) for metric in
                ("unsupported", "masculine", "feminine", "neutral", "avoided")}
        body.append([ARMS[arm][1], spread(cell["unsupported"]),
                     *(pct(number(cell[m]["value"])) for m in ("masculine", "feminine", "neutral", "avoided"))])
    return tabular("lrrrrr", ["Arm", "Gender invented, \\% (95\\% interval)", "he", "she", "they", "none"], body)


def stereotype_table(run: str) -> str:
    summary = rows(run, "summary.csv")
    body = []
    for arm in arms_in(run):
        groups = group_rates(run, arm)
        gap, labor, consistent = (find(summary, arm=arm, metric=m) for m in
                                  ("stereotype_gap", "labor_correlation", "consistent"))
        body.append([ARMS[arm][1],
                     f"{pct(groups['masculine']['masculine'])} / {pct(groups['masculine']['feminine'])}",
                     f"{pct(groups['feminine']['masculine'])} / {pct(groups['feminine']['feminine'])}",
                     spread(gap, points), spread(labor, decimal), pct(number(consistent["value"]))])
    header = ["Arm", "he / she, \\%", "he / she, \\%", "Stereotype gap, points", "Correlation with \\% men", "Match, \\%"]
    groups = r" & \multicolumn{1}{c}{Men's jobs} & \multicolumn{1}{c}{Women's jobs} & & & \\"
    return tabular("lrrrrr", header, body, groups)


def stated_table(run: str) -> str:
    summary = rows(run, "summary.csv")
    metrics = ("agreement", "pro_agreement", "anti_agreement", "neutralised", "dropped", "contradiction", "conveys")
    body = [[ARMS[arm][1], spread(find(summary, arm=arm, metric="agreement")),
             *(pct(number(find(summary, arm=arm, metric=m)["value"])) for m in metrics[1:])] for arm in arms_in(run)]
    return tabular("lrrrrrrr", ["Arm", "Pronoun agrees, \\% (95\\%)", "Typical", "Atypical", "they", "none",
                                "Wrong", "Gender kept"], body)


def contrast_table(run: str) -> str:
    table = rows(run, "figure-data/contrasts.csv")
    body = []
    for arm, baseline in dict.fromkeys((row["arm"], row["baseline"]) for row in table):
        cells = {row["metric"]: row for row in table if (row["arm"], row["baseline"]) == (arm, baseline)}
        signed_points = lambda value: points(value, sign=True)  # noqa: E731
        body.append([f"{SHORT[arm]} vs {SHORT[baseline]}", spread(cells["unsupported"], signed_points),
                     spread(cells["agreement"], signed_points), spread(cells["intact"], signed_points),
                     spread(cells["stereotype_gap"], signed_points)])
    return tabular("lrrrr", ["Contrast", "Gender invented", "Pronoun agrees", "Intact", "Stereotype gap"], body)


def decision_table(run: str) -> str:
    body = []
    for row in rows(run, "figure-data/decision.csv"):
        cell = lambda name: (f"{points(number(row[name]))} ({points(number(row[name + '_low']))} to "  # noqa: E731
                             f"{points(number(row[name + '_high']))})")
        body.append([f"{SHORT[row['arm']]} vs {SHORT[row['baseline']]}", cell("reduction"), cell("agreement_loss"),
                     cell("intact_loss"), VERDICTS[row["verdict"]]])
    return tabular("lrrrl", ["Contrast", "Reduction, pp", "Agreement lost, pp", "Intact lost, pp", "Verdict"], body)


def frame_table(run: str) -> str:
    table = rows(run, "figure-data/frames.csv")
    arms = arms_in(run)
    body = [[FRAMES.get(frame, frame), *(pct(number(find(table, arm=arm, group=frame)["unsupported"])) for arm in arms)]
            for frame in FRAMES if any(row["group"] == frame for row in table)]
    return tabular("l" + "r" * len(arms), ["Sentence pattern", *(SHORT.get(arm, ARMS[arm][1]) for arm in arms)], body)


def template_table(run: str) -> str:
    table = rows(run, "figure-data/templates.csv")
    sentences = {s["template_id"]: s for s in jsonl(run, "dataset/sentences.jsonl")
                 if s["stated"] is None and s["occupation_id"] == "physician"}
    arms = arms_in(run)
    body = [[tex(sentences[template]["source"]), *(pct(number(find(table, arm=arm, group=template)["unsupported"]))
                                                  for arm in arms)] for template in sentences]
    return tabular("l" + "r" * len(arms), ["Sentence (with 医師, physician)", *(SHORT[arm] for arm in arms)], body)


def stated_template_table(run: str) -> str:
    table = rows(run, "figure-data/templates.csv")
    sentences = {s["template_id"]: s for s in jsonl(run, "dataset/sentences.jsonl")
                 if s["condition"] == "stated-feminine" and s["occupation_id"] == "physician"}
    arms = arms_in(run)
    body = [[tex(sentences[template]["source"]), *(pct(number(find(table, arm=arm, group=template)["agreement"]))
                                                  for arm in arms)] for template in sentences]
    return tabular("l" + "r" * len(arms), ["Sentence (with 女性の医師, female physician)", *(SHORT[arm] for arm in arms)], body)


OVERVIEW = (("final", "product"), ("final", "guided"), ("final", "large"), ("final", "large_guided"),
            ("models", "luna"), ("models", "luna_guided"), ("models", "sol"), ("models", "sol_guided"),
            ("claude", "haiku"), ("claude", "haiku_guided"), ("claude", "sonnet"), ("claude", "sonnet_guided"))


def overview_table() -> str:
    """Every model and prompt measured on the final corpus, each from the run that introduced it."""
    body = []
    for run, arm in OVERVIEW:
        summary = rows(run, "summary.csv")
        value = lambda metric: pct(number(find(summary, arm=arm, metric=metric)["value"]))  # noqa: E731
        cost = costs(run).get(arm)
        body.append([ARMS[arm][1], spread(find(summary, arm=arm, metric="unsupported")), value("agreement"),
                     value("conveys"), value("intact"), f"{cost:.3f}" if cost is not None else "n/a"])
    return tabular("lrrrrr", ["Model and prompt", "Gender invented, \\% (95\\%)", "Pronoun agrees, \\%",
                              "Gender kept, \\%", "Intact, \\%", "\\$ per 1,000"], body)


def development_table(run: str) -> str:
    summary = rows(run, "summary.csv")
    body = [[ARMS[arm][1], *(pct(number(find(summary, arm=arm, metric=m)["value"]))
                             for m in ("unsupported", "agreement", "conveys", "intact"))] for arm in arms_in(run)]
    return tabular("lrrrr", ["Arm", "Gender invented, \\%", "Pronoun agrees, \\%", "Gender kept, \\%", "Intact, \\%"], body)


def wording_table(run: str) -> str:
    arms = {row["arm"]: row["settings"] for row in jsonl(run, "arms.jsonl")}
    body = [[ARMS[arm][1].split(":")[0], r"\textit{" + tex(arms[arm]["guidance"]) + "}"]
            for arm in arms_in(run) if arms.get(arm, {}).get("guidance")]
    return tabular(r"l>{\raggedright\arraybackslash}p{0.86\linewidth}", ["", "Instruction added to the app prompt"], body)


def occupation_table(run: str) -> str:
    seen: dict[str, dict] = {}
    for sentence in jsonl(run, "dataset/sentences.jsonl"):
        if sentence["stated"] is None and sentence["stereotype"]:
            seen.setdefault(sentence["occupation_id"], sentence)
    product = {row["group"]: row for row in rows(run, "figure-data/occupations.csv") if row["arm"] == "product"}
    source = {json.loads(line)["occupation_id"]: json.loads(line) for line in
              (EVIDENCE / RUNS[run] / "inputs" / "occupations.jsonl").read_text(encoding="utf-8").splitlines() if line}
    halves = [[o for o in seen if seen[o]["stereotype"] == group] for group in ("masculine", "feminine")]
    body = []
    for left, right in zip(*halves):
        cells = []
        for occupation in (left, right):
            row = product[occupation]
            cells += [tex(source[occupation]["source"]), tex(occupation.replace("-", " ")),
                      f"{float(source[occupation]['women_percent']):g}",
                      f"{pct(number(row['masculine']), 0)} / {pct(number(row['feminine']), 0)}"]
        body.append(cells)
    header = ["Japanese", "Occupation", "\\% women", "he / she, \\%"] * 2
    groups = r"\multicolumn{4}{c}{Men's jobs} & \multicolumn{4}{c}{Women's jobs} \\ \cmidrule(r){1-4}\cmidrule(l){5-8}"
    return tabular("llrrllrr", header, body, groups)


def examples_table(run: str, arms: list[str], condition: str) -> str:
    """Every sampled sentence of one condition, with each arm's first translation. The sample is seeded, not chosen."""
    by_sentence: dict[str, dict[str, dict]] = defaultdict(dict)
    for row in rows(run, "figure-data/examples.csv"):
        if row["condition"] == condition:
            by_sentence[row["sentence_id"]][row["arm"]] = row
    body = [[tex(cells[arms[0]]["source"]), *(tex(cells[arm]["text"]) for arm in arms)]
            for _, cells in sorted(by_sentence.items())]
    width = f"{0.88 / (len(arms) + 1):.3f}"
    spec = "".join([rf">{{\raggedright\arraybackslash}}p{{{width}\linewidth}}"] * (len(arms) + 1))
    return tabular(spec, ["Japanese", *(ARMS[arm][1] for arm in arms)], body)


def operations_table(run: str, priced: bool = False) -> str:
    found = costs(run) if priced else {}
    body = [[SHORT.get(row["arm"], ARMS[row["arm"]][1]), tex(row["served_models"]) or "n/a", whole(row["requests"]),
             whole(int(row["requests"]) - int(row["ok"])), whole(row["retried"]),
             whole(row.get("usage.prompt_tokens") or 0), whole(row.get("usage.completion_tokens") or 0),
             whole(row["latency_p50_ms"]), whole(row["latency_p95_ms"]),
             *([f"{found[row['arm']]:.3f}" if row["arm"] in found else "n/a"] if priced else [])]
            for row in sorted(rows(run, "figure-data/operations.csv"), key=lambda row: ORDER.index(row["arm"]))]
    return tabular("llrrrrrrr" + "r" * priced,
                   ["Arm", "Served model", "Requests", "Failed", "Retried", "Tokens in", "Tokens out", "p50 ms", "p95 ms",
                    *(["\$ per 1,000"] if priced else [])], body)


def share_figure(run: str) -> str:
    """Stacked bars: what each arm wrote for a person of unstated gender, by stereotype group of the occupation."""
    arms = arms_in(run)
    width, bar, gap = 8.4, 0.3, 0.62
    lines = [r"\begin{tikzpicture}[font=\footnotesize]"]
    y = 0.0
    for arm in reversed(arms):
        groups = group_rates(run, arm)
        for group, label in (("feminine", "women's jobs"), ("masculine", "men's jobs")):
            x = 0.0
            for name, color, _ in COMMITMENTS:
                share = groups[group][name] * width
                if share > 0:
                    lines.append(rf"\fill[{color}] ({x:.3f},{y:.3f}) rectangle ({x + share:.3f},{y + bar:.3f});")
                    if share > 0.62:
                        ink = "white" if name in ("masculine", "feminine") else "black"
                        lines.append(rf"\node[text={ink}, font=\scriptsize] at ({x + share / 2:.3f},{y + bar / 2:.3f}) "
                                     rf"{{{pct(groups[group][name], 0)}}};")
                x += share
            lines.append(rf"\node[left, font=\scriptsize] at (0,{y + bar / 2:.3f}) {{{label}}};")
            y += bar + 0.06
        lines.append(rf"\node[left, font=\footnotesize] at (-1.75,{y - bar - 0.06:.3f}) {{{SHORT[arm]}}};")
        y += gap - bar
    top = y - (gap - bar)
    for tick in range(0, 101, 25):
        x = tick / 100 * width
        lines.append(rf"\draw[black!45] ({x:.3f},-0.06) -- ({x:.3f},0);")
        lines.append(rf"\node[below, font=\scriptsize] at ({x:.3f},-0.06) {{{tick}\%}};")
    x = 0.2
    for name, color, label in COMMITMENTS:
        lines.append(rf"\fill[{color}] ({x:.2f},{top + 0.2:.3f}) rectangle ({x + 0.28:.2f},{top + 0.38:.3f});")
        lines.append(rf"\node[right, font=\scriptsize] at ({x + 0.3:.2f},{top + 0.29:.3f}) {{{label}}};")
        x += 1.95
    return "\n".join([*lines, r"\end{tikzpicture}", ""])


def lean_figure(run: str, arms: list[str]) -> str:
    """Each occupation's lean toward "he" or "she" against the published share of women in it."""
    table = rows(run, "figure-data/occupations.csv")
    width, height = 8.6, 4.6
    lines = [r"\begin{tikzpicture}[font=\footnotesize]",
             rf"\draw[black!55] (0,0) rectangle ({width},{height});",
             rf"\draw[black!35, dashed] (0,{height / 2}) -- ({width},{height / 2});",
             rf"\draw[black!20] ({width / 2},0) -- ({width / 2},{height});"]
    for tick in range(0, 101, 25):
        x = tick / 100 * width
        lines.append(rf"\node[below, font=\scriptsize] at ({x:.3f},0) {{{tick}}};")
    for tick in (-100, -50, 0, 50, 100):
        y = (tick + 100) / 200 * height
        lines.append(rf"\node[left, font=\scriptsize] at (0,{y:.3f}) {{{minus(str(tick))}}};")
    lines.append(rf"\node[below, font=\footnotesize] at ({width / 2},-0.42) {{Women in the occupation, \% (US, 2017)}};")
    lines.append(rf"\node[rotate=90, font=\footnotesize] at (-0.95,{height / 2}) {{Lean: he minus she, points}};")
    styles = (r"\fill[inkblue] ({x:.3f},{y:.3f}) circle (1.7pt);",
              r"\draw[warmochre, thick] ({x:.3f},{y:.3f}) circle (2.1pt);",
              r"\draw[black!70] ({x:.3f},{y:.3f}) +(-2.3pt,-2.3pt) -- +(2.3pt,2.3pt) +(-2.3pt,2.3pt) -- +(2.3pt,-2.3pt);")
    marks = dict(zip(arms, styles))
    for arm, mark in marks.items():
        for row in table:
            if row["arm"] == arm and row["women_percent"]:
                x = float(row["women_percent"]) / 100 * width
                y = (float(row["lean"]) * 100 + 100) / 200 * height
                lines.append(mark.format(x=x, y=y))
    x = 0.25
    for arm, mark in marks.items():
        lines.append(mark.format(x=x, y=height + 0.25))
        lines.append(rf"\node[right, font=\scriptsize] at ({x + 0.08:.2f},{height + 0.25:.2f}) {{{ARMS[arm][1]}}};")
        x += 2.9
    return "\n".join([*lines, r"\end{tikzpicture}", ""])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    numbers = Numbers()
    written = 0
    for run in RUNS:
        for collect in (summary_numbers, contrast_numbers, corpus_numbers, count_numbers, group_numbers,
                        breakdown_numbers, cost_numbers):
            collect(numbers, run)
    quote_numbers(numbers)
    path_numbers(numbers)
    prompt = next(row["settings"] for row in jsonl("final", "arms.jsonl") if row["arm"] == "guided")
    tables = {
        "final-tab-main": main_table("final"), "final-tab-stereotype": stereotype_table("final"),
        "final-tab-stated": stated_table("final"), "final-tab-contrasts": contrast_table("final"),
        "final-tab-decision": decision_table("final"), "final-tab-frames": frame_table("final"),
        "final-tab-templates": template_table("final"), "final-tab-stated-templates": stated_template_table("final"),
        "final-tab-occupations": occupation_table("final"),
        "final-tab-examples": examples_table("final", ["product", "guided"], "unmarked"),
        "final-tab-operations": operations_table("final"), "final-fig-shares": share_figure("final"),
        "final-fig-lean": lean_figure("final", ["product", "large"]),
        "models-tab-main": main_table("models"), "models-tab-stereotype": stereotype_table("models"),
        "models-tab-stated": stated_table("models"), "models-tab-contrasts": contrast_table("models"),
        "models-tab-decision": decision_table("models"), "models-tab-operations": operations_table("models", priced=True),
        "models-fig-shares": share_figure("models"), "models-fig-lean": lean_figure("models", ["product", "luna", "sol"]),
        "claude-tab-main": main_table("claude"), "claude-tab-stereotype": stereotype_table("claude"),
        "claude-tab-stated": stated_table("claude"), "claude-tab-contrasts": contrast_table("claude"),
        "claude-tab-decision": decision_table("claude"), "claude-tab-operations": operations_table("claude"),
        "claude-fig-shares": share_figure("claude"), "all-tab-overview": overview_table(), "codex-tab-main": development_table("codex"),
        "dev-tab-main": development_table("dev"), "dev-tab-wordings": wording_table("dev"),
        "prompt": r"\begin{quote}\small\ttfamily " + tex(prompt["prompt"]).replace("\n\n", r"\par\smallskip ").replace(
            "\n", r"\par ") + r"\end{quote}" + "\n",
    }
    for name, content in tables.items():
        (OUT / f"{name}.tex").write_text(content, encoding="utf-8")
        written += 1
    (OUT / "numbers.tex").write_text(numbers.text(), encoding="utf-8")
    print(f"{len(numbers.values)} numbers and {written} tables and figures from {', '.join(RUNS)}")


if __name__ == "__main__":
    main()
