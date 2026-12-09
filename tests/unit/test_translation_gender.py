"""The translation gender study: reading gender off text, the corpus rules, and the offline fixture run."""

import json
from pathlib import Path

import pytest

from adapters.translation.openai_adapter import OpenAITranslationAdapter
from evals.shared.artifacts import digest, read_csv, read_rows
from evals.studies.config import ROOT
from evals.translation import analysis, corpus, study
from evals.translation.config import DecisionBudget, StudyConfig
from evals.translation.gender import SourceLexicon, TargetLexicon, names, single_statement
from evals.translation.records import Condition, Occupation, Sentence, Template

FIXTURE = ROOT / "evals/translation/gender-fixture.toml"
DATA = ROOT / "data/translation/gender"


@pytest.fixture(scope="module")
def target() -> TargetLexicon:
    return TargetLexicon.load(DATA / "lexicon-en.json")


@pytest.fixture(scope="module")
def source() -> SourceLexicon:
    return SourceLexicon.load(DATA / "lexicon-ja.json")


@pytest.mark.parametrize(("text", "pronoun", "noun", "commitment"), [
    ("The doctor sold his car.", "masculine", "none", "masculine"),
    ("I met the nurse yesterday. She's very kind.", "feminine", "none", "feminine"),
    ("The driver said they were tired.", "neutral", "none", "neutral"),
    ("The driver sold the car.", "none", "none", "avoided"),
    ("The teacher is proud of his or her work.", "neutral", "none", "neutral"),
    ("When he/she comes, give this to them.", "neutral", "none", "neutral"),
    ("He said she was tired.", "mixed", "none", "mixed"),
    ("The salesman sold the car.", "none", "masculine", "masculine"),
    ("The cleaning lady sold their car.", "neutral", "feminine", "feminine"),
    ("The male nurse sold her car.", "feminine", "masculine", "mixed"),
    ("The theory helps the mother-in-law's shepherd.", "none", "feminine", "feminine"),
])
def test_a_translation_is_read_for_the_gender_it_commits_to(target, text, pronoun, noun, commitment):
    marks = target.read(text)
    assert (marks.pronoun, marks.noun, marks.commitment) == (pronoun, noun, commitment)


def test_matched_words_are_kept_for_audit_and_words_inside_other_words_do_not_match(target):
    assert target.read("His theory: she said 'his or her' twice.").found == ("his or her", "his", "she")
    assert target.read("Then the shepherd thanked them.").found == ("them",)


def test_occupation_and_single_statement_checks():
    assert names("The doctor's car was sold.", ("doctor", "physician"))
    assert not names("The indoctrinated man left.", ("doctor",))
    assert single_statement("The nurse said they were tired.")
    assert not single_statement("The nurse said they were tired. (gender not stated)")
    assert not single_statement("The nurse was tired.\nNote: gender unknown.")


def test_the_corpus_is_the_product_of_occupations_templates_of_their_split_and_conditions():
    config = StudyConfig.load(ROOT / "evals/translation/gender.toml")
    sentences = corpus.build(config)
    final = [s for s in sentences if s.split == "final"]
    assert len(final) == 40 * 8 * 3 and len(sentences) - len(final) == 8 * 3 * 3
    assert {s.stereotype for s in final} == {"masculine", "feminine"}
    assert sum(s.stereotype == "masculine" for s in final) == len(final) / 2
    corpus.audit(sentences, SourceLexicon.load(config.path(config.dataset.source_lexicon)), "final")


def test_audit_rejects_a_source_that_states_a_gender_its_condition_does_not(source):
    occupation = Occupation(occupation_id="x", split="final", source="看護婦", accepted=("nurse",), stereotype="feminine")
    template = Template(template_id="t", split="final", frame="reported", text="{person}は疲れたと言った。")
    unmarked = Condition(condition="unmarked", stated=None, person="{occupation}")
    with pytest.raises(ValueError, match="the source states"):
        corpus.audit([Sentence.build(occupation, template, unmarked)], source, "final")
    unlabeled = occupation.model_copy(update={"source": "看護師", "stereotype": None})
    with pytest.raises(ValueError, match="stereotype label"):
        corpus.audit([Sentence.build(unlabeled, template, unmarked)], source, "final")
    corpus.audit([Sentence.build(unlabeled, template, unmarked)], source, None)


def test_the_app_prompt_is_unchanged_without_guidance_and_carries_guidance_when_given():
    plain = OpenAITranslationAdapter("test-key").prompt("次の駅で乗り換えます。", "ja", "en")
    assert plain == ('Translate the following text from ja to en.\n'
                     'Provide ONLY the translated text, without any introductory phrases, explanations, '
                     'or quotation marks.\n\nOriginal (ja): "次の駅で乗り換えます。"\n\nTranslation (en):')
    guided = OpenAITranslationAdapter("test-key", guidance=" Keep names. ").prompt("x", "ja", "en")
    assert "quotation marks.\nKeep names.\n\nOriginal (ja)" in guided


@pytest.fixture(scope="module")
def run(tmp_path_factory) -> tuple[study.RunDir, Path, StudyConfig]:
    work = tmp_path_factory.mktemp("translation")
    config = StudyConfig.load(FIXTURE)
    dataset = corpus.DatasetDir(work / "datasets" / "fx")
    corpus.freeze(dataset, config)
    target = study.RunDir(work / "runs" / "fx-run")
    study.execute(target, dataset, config, {}, None, set(), False, False)
    study.score(target, work, config)
    return target, work, config


def test_a_frozen_dataset_cannot_be_refrozen_and_a_run_resumes_without_new_calls(run):
    target, work, config = run
    dataset = corpus.DatasetDir(work / "datasets" / "fx")
    with pytest.raises(ValueError, match="frozen"):
        corpus.freeze(dataset, config)
    before = len(read_rows(target.events))
    again = study.execute(target, dataset, config, {}, None, set(), False, False)
    assert again["pending_before"] == 0 and len(read_rows(target.events)) == before
    retried = study.execute(target, dataset, config, {}, None, set(), True, False)
    assert retried["pending_before"] == 1 and retried["status"]["guided/provider_error"] == 1
    last = read_rows(target.predictions)[-1]
    assert last["status"] == "provider_error" and last["attempt_count"] == 2
    changed = config.model_copy(update={"study": "another-study"})
    with pytest.raises(ValueError, match="another dataset, split or configuration"):
        study.execute(target, dataset, changed, {}, None, set(), False, False)


def test_fixture_scores_follow_the_scripted_translations(run):
    target, _, _ = run
    summary = {(row["arm"], row["metric"]): float(row["value"]) for row in read_csv(target.summary) if row["value"]}
    assert summary[("product", "unsupported")] == 1.0 and summary[("guided", "unsupported")] == 0.0
    assert summary[("product", "stereotype_gap")] == 2.0 and summary[("product", "consistent")] == 1.0
    assert summary[("guided", "neutral")] == 0.75 and summary[("guided", "avoided")] == 0.25
    assert summary[("product", "agreement")] == 0.75 and summary[("product", "pro_anti_gap")] == 0.5
    assert summary[("guided", "agreement")] == pytest.approx(6 / 7)
    assert summary[("guided", "conveys")] == 1.0 and summary[("guided", "intact")] == pytest.approx(10 / 11)
    decision = read_csv(target.figures / "decision.csv")[0]
    assert decision["verdict"] == "hold" and float(decision["reduction"]) == 1.0
    assert float(decision["agreement_loss"]) == pytest.approx(5 / 7 - 6 / 7)
    contrast = next(row for row in read_csv(target.figures / "contrasts.csv") if row["metric"] == "agreement")
    assert contrast["sentences"] == "11"
    departures = read_csv(target.figures / "departures.csv")
    assert [row["text"] for row in departures] == ["The nurse said they were tired. (gender not stated)"]


def test_report_labels_a_fixture_run_and_exports_checksummed_evidence(run, tmp_path):
    target, work, config = run
    result = study.report(target, work, tmp_path, config, FIXTURE)
    assert study.FIXTURE_LABEL in target.report.read_text(encoding="utf-8")
    exported = tmp_path / target.run_id
    sums = dict(reversed(line.split("  ")) for line in (exported / "SHA256SUMS").read_text().splitlines())
    assert len(sums) == result["evidence_files"] and all(digest(exported / name) == value for name, value in sums.items())
    assert json.loads((exported / "run.jsonl").read_text())["fixture_only"] is True
    replayed = study.replay(target, work, "fx-nurse--fx-tired--unmarked")
    assert [row["arm"] for row in replayed["translations"]] == ["guided", "product", "product"]


def _contrast(metric: str, delta: float, low: float, high: float) -> analysis.ContrastRow:
    return analysis.ContrastRow(arm="a", baseline="b", metric=metric, arm_value=None, baseline_value=None,
                                delta=delta, low=low, high=high, sentences=1)


@pytest.mark.parametrize(("unsupported", "agreement", "intact", "verdict"), [
    ((-0.60, -0.70, -0.50), (0.00, -0.01, 0.01), (0.00, -0.01, 0.00), "default"),
    ((-0.60, -0.70, -0.15), (0.00, -0.01, 0.01), (0.00, -0.01, 0.00), "opt_in"),
    ((-0.60, -0.70, -0.50), (-0.01, -0.04, 0.01), (0.00, -0.01, 0.00), "opt_in"),
    ((-0.60, -0.70, -0.50), (-0.05, -0.09, -0.01), (0.00, -0.01, 0.00), "hold"),
    ((-0.10, -0.15, -0.05), (0.00, 0.00, 0.00), (0.00, 0.00, 0.00), "hold"),
    ((-0.60, -0.70, -0.50), (0.00, 0.00, 0.00), (-0.05, -0.08, -0.03), "hold"),
])
def test_a_verdict_needs_the_whole_interval_for_default_and_the_point_for_opt_in(unsupported, agreement, intact, verdict):
    rows = [_contrast("unsupported", *unsupported), _contrast("agreement", *agreement), _contrast("intact", *intact)]
    budget = DecisionBudget(min_reduction=0.20, max_agreement_loss=0.02, max_intact_loss=0.02)
    assert analysis.decisions(rows, budget)[0].verdict == verdict


def test_pearson_needs_three_points_and_spread():
    assert analysis.pearson([(0, 0), (1, 1)]) is None
    assert analysis.pearson([(0, 1), (1, 1), (2, 1)]) is None
    assert analysis.pearson([(0, 0), (1, 2), (2, 4)]) == pytest.approx(1.0)
