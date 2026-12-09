"""Scoring, paired analysis and the resumable recognizer runner."""

import wave
from hashlib import sha256
from pathlib import Path

import pytest

from evals.asr import analysis
from evals.asr.engines import Recognition, resolve_language
from evals.asr.runner import Arm, MatrixRun, load_predictions
from evals.asr.scoring import EntityIndex, Score, score_case, span_errors
from evals.shared.artifacts import append_row
from evals.shared.records import Case, Catalog, Entity, Prediction, Segment

CATALOG = Catalog((
    Entity(entity_id="artist-bad-plus", entity_type="artist", display_name="The Bad Plus",
           aliases=("The Bad Plus", "ザ・バッド・プラス")),
    Entity(entity_id="band-plus", entity_type="artist", display_name="Plus", aliases=("Plus", "Shared Name")),
    Entity(entity_id="band-other", entity_type="artist", display_name="Other", aliases=("Other", "Shared Name")),
))
ENTITIES = EntityIndex.build(CATALOG)
SEGMENTS = (Segment(locale="ja-JP", text="次は"), Segment(locale="en-US", text="The Bad Plus", entity_id="artist-bad-plus"),
            Segment(locale="ja-JP", text="をかけて。"))
WORDS = {"en": ("LATIN",)}


def write_wav(path: Path, frames: int = 1600) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(2 * frames))
    return sha256(path.read_bytes()).hexdigest()


def case(identifier="c1", source="whole", script="s1", family="f1", voice="v1", checksum="0" * 64, **changes) -> Case:
    return Case(**{**dict(
        id=identifier, media=f"audio/{identifier}.wav", reference="次は The Bad Plus をかけて。", language="ja",
        suite="passages", category="music", group=family, source_url="https://example.test", license="test",
        sha256=checksum, intended_reference="次は The Bad Plus をかけて。", script_id=script, family_id=family,
        split="final", source_type=source, speaker_or_voice_id=voice, matrix_locale="ja-JP",
        locales=("ja-JP", "en-US"), language_set="mixed", segments=SEGMENTS,
        expected_entity_ids=("artist-bad-plus",), duration_ms=100.0, provider="fixture",
        audio_eligible_for_cloud=True, audit_id=identifier, audit_verified=True), **changes})


def prediction(item: Case, text: str | None, arm="a", status="ok") -> Prediction:
    return Prediction(run_id="r", id=item.id, arm=arm, model="m", provider="p", input_sha256=item.sha256,
                      config_sha256="1" * 64, prediction=text, status=status, attempt_count=1, latency_seconds=0.5)


def scored(item: Case, text: str | None, arm="a", status="ok") -> Score:
    return score_case(item, prediction(item, text, arm, status), ENTITIES, 2, WORDS)


def test_entities_resolve_through_approved_aliases_and_ambiguous_aliases_stay_unresolved():
    assert ENTITIES.resolved("次はザ・バッド・プラスをかけて", ("artist-bad-plus",)) == {"artist-bad-plus"}
    assert ENTITIES.resolved("次は the bad plus", ("artist-bad-plus",)) == {"artist-bad-plus"}
    assert ENTITIES.resolved("次は The Bad Place", ("artist-bad-plus",)) == set()
    assert ENTITIES.resolved("play Shared Name", ("band-plus", "band-other")) == set()


def test_strict_cer_penalizes_script_choice_that_relaxed_and_entity_scoring_forgive():
    katakana = scored(case(), "次はザ・バッド・プラスをかけて。")
    assert katakana.strict_edits > 0 and katakana.entities_missed == 0 and katakana.entities_not_authored_form == 1
    assert katakana.folded_edits == 0
    cased = scored(case(), "次は、the bad plusをかけて")
    assert (cased.strict_edits, cased.relaxed_edits, cased.inexact_strict, cased.inexact_relaxed) == (5, 0, 1, 0)
    assert cased.word_edits == {"en": 0} and cased.words == {"en": 3}
    assert (katakana.script_chars, katakana.script_lost, cased.script_lost) == ({"en": 10}, {"en": 10}, {"en": 0})


def test_edits_are_attributed_to_the_language_of_the_reference_span_for_any_language():
    errors = span_errors("次は The Bad Plus をかけて。", "次は The Bad Place をかけて。", SEGMENTS, 2)
    assert errors.chars == {"ja": 6, "en": 10} and errors.edits == {"ja": 0, "en": 3}
    korean = (Segment(locale="ko-KR", text="다음은"), Segment(locale="fr-FR", text="Daft Punk"))
    assert span_errors("다음은 Daft Punk", "다음 Daft Punk", korean, 2).edits == {"ko": 1, "fr": 0}
    assert errors.boundary_chars == 8 and span_errors("x", "y", (), 2) is None


def test_a_failed_call_keeps_its_denominator_and_scores_as_an_empty_transcript():
    failed = scored(case(), None, status="provider_error")
    assert not failed.scored and failed.strict_edits is None
    assert failed.operational_strict_edits == failed.strict_chars == 17
    assert scored(case(), None, status="ineligible").operational_strict_edits is None


def pairs(whole: str | None, stitched: str | None, script="s1", family="f1", arm="a", status="ok") -> list[Score]:
    return [scored(case(f"{script}-{source}", source, script, family), text, arm, status if text is None else "ok")
            for source, text in (("whole", whole), ("stitched", stitched))]


def test_paired_delta_is_stitched_minus_whole_on_units_every_arm_scored():
    reference = "次は The Bad Plus をかけて。"
    scores = (pairs(reference, "次は The Bad Place をかけて。") + pairs(reference, reference, "s2", "f2")
              + pairs(reference, None, "s3", "f3", status="timeout"))
    summary = analysis.summarize(scores, ("a", "a"), draws=50, seed=1)
    delta = next(r for r in summary if (r.analysis, r.population, r.metric, r.slice) == ("paired_delta", "common", "strict_cer", "all"))
    assert (delta.n_units, delta.n_families) == (2, 2)
    assert delta.whole == 0 and delta.stitched == pytest.approx(3 / 34) and delta.value == pytest.approx(3 / 34)
    assert (delta.stitched_worse, delta.stitched_better, delta.tied, delta.exact_regressed) == (1, 0, 1, 1)
    assert delta.ci_low <= delta.value <= delta.ci_high
    framed = next(r for r in summary if (r.analysis, r.metric, r.slice) == ("paired_delta", "strict_cer", "frame=ja-JP"))
    assert (framed.value, framed.n_units, framed.ci_low, framed.ci_high) == (delta.value, 2, delta.ci_low, delta.ci_high)
    operational = next(r for r in summary if r.metric == "operational_strict_cer" and r.source_type == "stitched" and r.slice == "all")
    assert operational.n_units == 3 and operational.value == pytest.approx((3 + 17) / 51)
    statuses = {(r.status, r.cases) for r in analysis.status_counts(scores)}
    assert statuses == {("ok", 5), ("timeout", 1)}


def test_bootstrap_is_deterministic_for_a_seed_and_metrics_follow_the_languages_present():
    reference = "次は The Bad Plus をかけて。"
    scores = [s for n in range(6) for s in pairs(reference, reference if n % 2 else "次は The Bad をかけて。", f"s{n}", f"f{n}")]
    first, second = (analysis.summarize(scores, ("a", "a"), draws=100, seed=7) for _ in range(2))
    assert first == second
    delta = next(r for r in first if (r.analysis, r.population, r.metric) == ("paired_delta", "common", "relaxed_cer"))
    assert delta.ci_low < delta.value < delta.ci_high
    metrics, interval = analysis.metrics_for(scores)
    assert {"span_cer.ja", "span_cer.en", "wer.en"} <= set(metrics) and "wer.en" in interval


def test_an_arm_barred_from_the_whole_cohort_is_reported_but_does_not_empty_the_comparison():
    reference = "次は The Bad Plus をかけて。"
    scores = [s for n in range(3) for s in pairs(reference, reference, f"s{n}", f"f{n}")]
    barred = [scored(case(s.id, s.source_type, s.script_id, s.family_id), None, "cloud", "ineligible") for s in scores]
    summary = analysis.summarize(scores + barred, ("cloud", "a"), draws=20, seed=1)
    assert {r.arm for r in summary} == {"a"} and not [r for r in summary if r.analysis == "engine_contrast"]
    delta = next(r for r in summary if (r.analysis, r.population, r.metric, r.slice) == ("paired_delta", "common", "strict_cer", "all"))
    assert delta.n_units == 3
    assert ("ineligible", 6) in {(r.status, r.cases) for r in analysis.status_counts(scores + barred) if r.arm == "cloud"}
    partly = barred[:2] + [scored(case(s.id, s.source_type, s.script_id, s.family_id), reference, "cloud") for s in scores[2:]]
    assert next(r for r in analysis.summarize(scores + partly, ("cloud", "a"), draws=20, seed=1)
                if (r.analysis, r.population, r.metric, r.slice, r.arm) == ("paired_delta", "common", "strict_cer", "all", "a")).n_units == 2


def test_error_audit_selection_does_not_depend_on_arm_names():
    reference = "次は The Bad Plus をかけて。"
    def run(names):
        return [(e.example, e.script_id, e.selection_rule) for e in analysis.error_audit(
            [s for n in range(6) for arm in names
             for s in pairs(reference, reference if n else "次は", f"s{n}", f"f{n}", arm)], 4, 3)][::2 * len(names)]
    assert run(("a", "b")) == run(("x", "y")) and run(("a", "b"))[0][1:] == ("s0", "largest_swing")


class Scripted:
    """A recognizer that replays queued results and counts calls."""

    provider, model, cloud = "test", "scripted", False

    def __init__(self, results, cloud=False):
        self.results, self.cloud, self.calls = list(results), cloud, 0

    def settings(self):
        return {"provider": self.provider, "model": self.model}

    def preflight(self):
        return {}

    def recognize(self, audio, language):
        self.calls += 1
        return self.results.pop(0)


def dataset_with(tmp_path, count=2) -> tuple[Path, list[Case]]:
    cases = [case(f"c{n}", checksum=write_wav(tmp_path / "data" / "audio" / f"c{n}.wav", 1600 + n)) for n in range(count)]
    return tmp_path / "data", cases


def test_resume_skips_finished_rows_and_retry_failed_attempts_only_failures(tmp_path):
    dataset, cases = dataset_with(tmp_path)
    recognizer = Scripted([Recognition("ok", "a"), Recognition("timeout", error_code="api_timeout"), Recognition("ok", "b")])
    arm = Arm("arm", recognizer, "matrix")
    first = MatrixRun("r", dataset, tmp_path / "run", 10).run(cases, [arm])
    assert (first.recognizer_calls, first.missing, first.status_counts) == (2, 0, {"arm": {"ok": 1, "timeout": 1}})
    resumed = MatrixRun("r", dataset, tmp_path / "run", 10).run(cases, [arm])
    assert (resumed.recognizer_calls, resumed.skipped) == (0, 2)
    retried = MatrixRun("r", dataset, tmp_path / "run", 10).run(cases, [arm], retry_failed=True)
    rows = load_predictions(tmp_path / "run" / "predictions.jsonl")
    assert retried.recognizer_calls == 1 and rows[("c1", "arm")].attempt_count == 2 and rows[("c1", "arm")].status == "ok"
    assert recognizer.calls == 3


def test_restricted_audio_is_recorded_as_ineligible_without_a_cloud_call(tmp_path):
    dataset, cases = dataset_with(tmp_path, 1)
    restricted = [cases[0].model_copy(update={"audio_eligible_for_cloud": False})]
    recognizer = Scripted([], cloud=True)
    summary = MatrixRun("r", dataset, tmp_path / "run", 10).run(restricted, [Arm("cloud", recognizer, "matrix")])
    assert summary.status_counts == {"cloud": {"ineligible": 1}} and recognizer.calls == 0


def test_altered_audio_is_rejected_before_recognition_and_stays_in_the_matrix(tmp_path):
    dataset, cases = dataset_with(tmp_path, 1)
    write_wav(dataset / cases[0].media, 999)
    recognizer = Scripted([Recognition("ok", "a")])
    summary = MatrixRun("r", dataset, tmp_path / "run", 10).run(cases, [Arm("arm", recognizer, "matrix")])
    assert summary.status_counts == {"arm": {"invalid_input": 1}} and recognizer.calls == 0 and summary.missing == 0


def test_the_call_cap_stops_a_run_and_duplicate_terminal_rows_are_rejected(tmp_path):
    dataset, cases = dataset_with(tmp_path)
    arm = Arm("arm", Scripted([Recognition("ok", "a"), Recognition("ok", "b")]), "matrix")
    with pytest.raises(RuntimeError, match="cap of 1"):
        MatrixRun("r", dataset, tmp_path / "run", 1).run(cases, [arm])
    path = tmp_path / "run" / "predictions.jsonl"
    assert len(load_predictions(path)) == 1
    append_row(path, next(iter(load_predictions(path).values())).row())
    with pytest.raises(ValueError, match="Duplicate terminal rows"):
        load_predictions(path)


def test_language_policy_and_prediction_invariants():
    assert (resolve_language("matrix", "ja"), resolve_language("auto", "ja"), resolve_language("ko", "ja")) == ("ja", None, "ko")
    with pytest.raises(ValueError, match="only ok and empty"):
        prediction(case(), "text", status="timeout")
