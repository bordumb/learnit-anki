"""The contextual biasing study offline: hints, the correction arm, entity scoring and contrasts."""

import inspect

import pytest
from pydantic import ValidationError

from adapters.transcription.openai_speech import OpenAISpeechTranscriber, TranscriptionHints, Vocabulary
from evals.asr.biasing import EntityMatcher, Reference, outcomes, summarize
from evals.asr.correction import CorrectionSettings, Corrector
from evals.asr.runner import Arm, load_derivations, load_predictions
from evals.asr.scoring import EntityIndex
from evals.shared.artifacts import read_csv
from evals.shared.records import Catalog, Entity, ScriptSet
from evals.studies import asr_benchmark, asr_biasing, corpus
from evals.studies.config import ROOT, StudyConfig
from evals.tts.audit import FixtureListener
from evals.tts.render import FixtureSynthesizer

CONFIG = StudyConfig.load(ROOT / "evals/studies/asr-biasing-fixture.toml")
LIVE = StudyConfig.load(ROOT / "evals/studies/asr-biasing.toml")


def catalogs(config=CONFIG) -> tuple[Catalog, Catalog]:
    return Catalog.load(config.path(config.dataset.catalog)), Catalog.load(config.path(config.biasing.gold))


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    work = tmp_path_factory.mktemp("biasing")
    dataset, folder = corpus.DatasetDir(work / "datasets" / "fx"), asr_benchmark.RunDir(work / "runs" / "r1")
    scripts = ScriptSet.load(CONFIG.path(CONFIG.dataset.scripts)).select("dev")
    voices = CONFIG.tts.resolved_voices({})
    matrix = corpus.build_matrix(scripts, voices, CONFIG.tts)
    corpus.prepare(matrix, FixtureSynthesizer(), dataset, work / "cache", CONFIG.tts, "https://example.test", "fixture")
    runtime, gold = catalogs()
    corpus.machine_audit(dataset, FixtureListener(), EntityIndex.build(runtime.merged(gold)), CONFIG.audit)
    corpus.freeze(dataset, asr_benchmark.describe_freeze(dataset, CONFIG, voices))
    summary = asr_benchmark.execute(folder, dataset, CONFIG, {}, None, set(), False, False)
    asr_biasing.score(folder, work, CONFIG)
    return work, folder, summary


def outcome_rows(folder) -> dict[tuple[str, str], dict]:
    return {(row["script_id"], row["arm"]): row for row in read_csv(folder.entity_scores) if row["source_type"] == "whole"}


def test_only_listed_scripts_get_a_stitched_render(run):
    _, folder, summary = run
    ids = {case_id for case_id, _ in load_predictions(folder.predictions)}
    assert sum(name.endswith("--stitched") for name in ids) == 1 and len(ids) == 7 and summary["planned"] == 21


def test_the_correction_arm_replays_transcripts_without_a_recognizer_call(run):
    _, folder, summary = run
    rows, traces = load_predictions(folder.predictions), load_derivations(folder.derivations)
    assert summary["recognizer_calls"] == 14 and summary["status_counts"]["phonetic"] == {"ok": 6, "provider_error": 1}
    corrected = rows[("fx-001--voice-1--whole", "phonetic")]
    source = rows[("fx-001--voice-1--whole", "auto")]
    assert (corrected.attempt_count, corrected.prediction) == (0, "次はNorah Jonesをかけて。")
    assert traces[corrected.key].source_prediction_sha256 == source.prediction_sha256
    assert {row.input_sha256 for row in rows.values() if row.id == corrected.id} == {source.input_sha256}
    failed = rows[("fx-004--voice-1--whole", "phonetic")]
    assert (failed.status, failed.prediction, traces[failed.key].detail) == ("provider_error", None, None)


def test_resuming_a_finished_run_calls_nothing_and_keeps_derived_rows(run):
    work, folder, _ = run
    before = folder.predictions.read_bytes()
    again = asr_benchmark.execute(folder, corpus.DatasetDir(work / "datasets" / "fx"), CONFIG, {}, None, set(), False, False)
    assert again["recognizer_calls"] == 0 and again["missing"] == 0 and folder.predictions.read_bytes() == before


def test_a_match_an_ambiguity_a_negative_and_a_failure_each_reach_their_stage(run):
    _, folder, _ = run
    stages = {row["id"].split("--")[0]: (row["stage"], row["reason"]) for row in read_csv(folder.figures / "stages.csv")
              if row["source_type"] == "whole"}
    assert stages == {"fx-001": ("corrected", "corrected"), "fx-002": ("abstained", "ambiguous"),
                      "fx-003": ("left_alone", "no_span"), "fx-004": ("source_failed", ""),
                      "fx-005": ("left_alone", "low_confidence"), "fx-006": ("left_alone", "low_confidence")}


def test_controls_and_unknown_names_are_scored_and_a_failure_is_never_safe(run):
    _, folder, _ = run
    rows = outcome_rows(folder)
    assert (rows[("fx-003", "auto")]["target_kind"], rows[("fx-003", "auto")]["correct"]) == ("no_name", "1")
    assert (rows[("fx-003", "keywords")]["unspoken"], rows[("fx-003", "keywords")]["correct"]) == ("1", "0")
    assert (rows[("fx-005", "phonetic")]["target_kind"], rows[("fx-005", "phonetic")]["correct"]) == ("out_of_catalog", "1")
    failed = rows[("fx-004", "auto")]
    assert (failed["correct"], failed["safe"], failed["failed"], failed["unspoken"]) == ("0", "0", "1", "0")


def test_contrasts_pair_arms_on_the_same_clips_and_the_budget_gives_a_verdict(run):
    _, folder, _ = run
    contrasts = {(r["arm"], r["subset"], r["metric"]): r for r in read_csv(folder.figures / "contrasts.csv")}
    gain = contrasts[("phonetic", "main/in_catalog", "entity_accuracy")]
    assert (gain["arm_only"], gain["baseline_only"], gain["n_cases"], round(float(gain["value"]), 3)) == ("1", "0", "3", 0.333)
    harm = contrasts[("keywords", "main/controls", "unspoken_rate")]
    assert (harm["arm_only"], round(float(harm["value"]), 3)) == ("1", 0.333)
    verdicts = {row["arm"]: row["verdict"] for row in read_csv(folder.figures / "decision.csv")}
    assert verdicts == {"phonetic": "opt_in", "keywords": "hold"}


def test_added_latency_is_the_whole_pipeline_on_shared_clips_and_carries_an_interval(run):
    work, folder, _ = run
    settings, runtime, gold, hint_ids = asr_biasing.study_inputs(CONFIG)
    manifest, _, cases = asr_benchmark.load_run(folder, work)
    scores = asr_benchmark.scored_rows(folder, manifest, cases, runtime.merged(gold))
    rows = outcomes(cases, scores, Reference.build(runtime, gold, hint_ids, settings.boundary_scripts, settings.useful_cer))
    timed = [row.model_copy(update={"latency_seconds": {"auto": 1.0, "phonetic": 0.02}.get(row.arm, 1.5)}) for row in rows]
    replayed = asr_biasing.added_p95(timed, {"phonetic": "auto"}, "phonetic", "auto", 200, 7)
    assert [round(value, 6) for value in replayed] == [20.0, 20.0, 20.0]
    assert asr_biasing.added_p95(timed, {}, "keywords", "auto", 200, 7)[0] == pytest.approx(500.0)
    assert asr_biasing.added_p95(timed, {}, "missing", "auto", 200, 7) == (None, None, None)
    decision = read_csv(folder.figures / "decision.csv")
    assert all(float(row["added_p95_low"]) <= float(row["added_p95_high"]) for row in decision)


def test_replay_shows_the_transcript_the_proposal_the_edit_and_the_scores(run):
    work, folder, _ = run
    shown = asr_biasing.replay(folder, work, "fx-002--voice-1--whole")["outputs"]["phonetic"]
    assert shown["prediction"] == "サーラの曲を流して。" and shown["entity"]["correct"] == "0"
    assert shown["correction"]["reason"] == "ambiguous" and shown["correction"]["source_arm"] == "auto"
    assert {c["entity_id"] for c in shown["correction"]["proposal"]["candidates"][:2]} == {"artist-sara", "artist-sarah"}


def test_scoring_only_names_never_reach_the_hint_list_or_the_corrector():
    for config in (CONFIG, LIVE):
        runtime, gold = catalogs(config)
        hidden = {name for entity in gold.entities for name in (entity.display_name, *entity.aliases)}
        keywords = asr_benchmark.hint_keywords(config, runtime)
        arms = [arm for arm in config.asr.arms.values() if arm.provider == "correction"]
        surfaces = {s.text for arm in arms for s in Corrector.build(runtime, arm.settings).surfaces}
        assert keywords and not hidden & set(keywords) and not hidden & surfaces
        scripted = {segment.text for script in ScriptSet.load(config.path(config.dataset.scripts)).scripts
                    for segment in script.segments if segment.entity_id}
        assert set(keywords) - scripted, "the keyword list must hold names no script speaks"
    assert list(inspect.signature(Corrector.correct).parameters) == ["self", "text"]


def test_live_arms_share_one_model_and_differ_only_in_hints():
    requests = {name: arm for name, arm in LIVE.asr.arms.items() if arm.provider == "openai"}
    assert {arm.model for arm in requests.values()} == {"gpt-transcribe"}
    runtime, _ = catalogs(LIVE)
    keywords = asr_benchmark.hint_keywords(LIVE, runtime)
    built = {name: Arm(name, None, arm.language, languages=arm.languages, keywords=keywords if arm.keywords else ())
             for name, arm in requests.items()}
    hints = {name: arm.hints("ja") for name, arm in built.items()}
    assert (hints["auto"].languages, hints["matrix"].languages, hints["bilingual"].languages) == ((), ("ja",), ("ja", "en"))
    assert hints["bilingual_keywords"].languages == ("ja", "en") and len(hints["bilingual_keywords"].keywords) == len(keywords)
    assert not any(hints[name].keywords for name in ("auto", "matrix", "bilingual"))
    assert built["matrix"].hints("ko").languages == ("ko",)


def test_the_adapter_omits_absent_hints_and_keeps_its_default_request():
    modern, older = OpenAISpeechTranscriber("key", "gpt-transcribe"), OpenAISpeechTranscriber("key", "whisper-1")
    assert modern.request_fields(TranscriptionHints()) == {} and older.request_fields(TranscriptionHints()) == {}
    assert modern.request_fields(TranscriptionHints(languages=("ja",))) == {"languages": ["ja"]}
    assert older.request_fields(TranscriptionHints(languages=("ja",))) == {"language": "ja"}
    assert modern.request_fields(TranscriptionHints(("ko", "en"), ("BTS", "뉴진스"))) == {
        "languages": ["ko", "en"], "keywords": ["BTS", "뉴진스"]}
    with pytest.raises(ValueError, match="one language hint"):
        older.request_fields(TranscriptionHints(("ja", "en")))
    with pytest.raises(ValueError, match="one non-empty line"):
        TranscriptionHints(keywords=("Norah\nJones",))


def test_another_language_pair_uses_the_same_matcher_and_corrector():
    catalog = Catalog((Entity(entity_id="artist-newjeans", entity_type="artist", display_name="NewJeans",
                              aliases=("NewJeans", "뉴진스")),
                       Entity(entity_id="artist-iu", entity_type="artist", display_name="아이유", aliases=("아이유", "IU"))))
    matcher = EntityMatcher.build(catalog, ("LATIN",))
    assert [sorted(m.entity_ids) for m in matcher.mentions("뉴진스 노래 틀어줘")] == [["artist-newjeans"]]
    settings = CorrectionSettings(representation="lexical", scripts=("HANGUL", "LATIN"), max_distance=0.2, min_margin=0.1)
    fixed = Corrector.build(catalog, settings).correct("New Jeens 노래 틀어줘")
    assert (fixed.reason, fixed.text) == ("corrected", "NewJeans 노래 틀어줘")


def test_matching_is_whole_alias_longest_first_and_keeps_shared_aliases_unresolved():
    runtime, gold = catalogs()
    matcher = EntityMatcher.build(runtime.merged(gold), ("LATIN", "KATAKANA"))
    assert [sorted(m.entity_ids) for m in matcher.mentions("サラの曲")] == [["artist-sara", "artist-sarah"]]
    assert matcher.mentions("サラダを注文して") == [] and matcher.mentions("Sarahs playlist") == []
    assert [sorted(m.entity_ids) for m in matcher.mentions("次は norah jones。")] == [["artist-norah-jones"]]
    longer = EntityMatcher.build(Catalog((Entity(entity_id="a", entity_type="t", display_name="Queen", aliases=("Queen",)),
                                          Entity(entity_id="b", entity_type="t", display_name="Dancing Queen",
                                                 aliases=("Dancing Queen",)))), ("LATIN",))
    assert [sorted(m.entity_ids) for m in longer.mentions("Dancing Queen をかけて")] == [["b"]]
    assert [sorted(m.entity_ids) for m in longer.mentions("次は Queen")] == [["a"]]


def test_an_ambiguous_alias_fails_the_utterance(run):
    _, folder, _ = run
    work = run[0]
    runtime, gold = catalogs()
    manifest, _, cases = asr_benchmark.load_run(folder, work)
    scores = asr_benchmark.scored_rows(folder, manifest, cases, runtime.merged(gold))
    spoken = next(s for s in scores if s.id.startswith("fx-002") and s.arm == "keywords")
    reference = Reference.build(runtime, gold, [], ("LATIN", "KATAKANA"), 0.2)
    case = next(c for c in cases if c.id == spoken.id)
    shared = outcomes([case], [spoken.model_copy(update={"prediction": "サラの曲を流して。"})], reference)[0]
    assert (shared.correct, shared.ambiguous, shared.found) == (0, 1, ())
    rows = summarize(outcomes(cases, scores, reference), [("phonetic", "auto", True)], 50, 1)
    assert {r.analysis for r in rows} == {"rate", "contrast"}


def test_configuration_rejects_unknown_arms_and_mismatched_language_settings():
    raw = CONFIG.row()
    raw["biasing"]["contrasts"][0]["baseline"] = "missing"
    with pytest.raises(ValidationError, match="unknown arms"):
        StudyConfig.model_validate(raw)
    arm = LIVE.asr.arms["bilingual"].row()
    with pytest.raises(ValidationError, match="exactly when"):
        type(LIVE.asr.arms["bilingual"]).model_validate({**arm, "language": "auto"})


def test_a_vocabulary_is_opt_in_and_sends_the_request_the_study_measured(tmp_path, monkeypatch):
    listed = tmp_path / "names.txt"
    listed.write_text("# favourites\nNorah Jones\n\n久石譲\nNorah Jones\n", encoding="utf-8")
    vocabulary = Vocabulary.load(listed, ("en",))
    assert vocabulary.keywords == ("Norah Jones", "久石譲")
    assert vocabulary.hints("ja") == TranscriptionHints(("ja", "en"), ("Norah Jones", "久石譲"))
    assert Vocabulary.load(listed, ("ja",)).hints("ja").languages == ("ja",)
    empty = tmp_path / "empty.txt"
    empty.write_text("# nothing\n", encoding="utf-8")
    with pytest.raises(ValueError, match="lists no names"):
        Vocabulary.load(empty)

    sent = []

    async def request(self, media, hints):
        sent.append(self.request_fields(hints))
        return type("Response", (), {"text": "ok"})()

    monkeypatch.setattr(OpenAISpeechTranscriber, "request", request)
    import asyncio
    asyncio.run(OpenAISpeechTranscriber("key", "gpt-transcribe").transcribe(listed, "ja"))
    asyncio.run(OpenAISpeechTranscriber("key", "gpt-transcribe", vocabulary).transcribe(listed, "ja"))
    asyncio.run(OpenAISpeechTranscriber("key", "gpt-transcribe", vocabulary).transcribe(listed, "ja", TranscriptionHints()))
    assert sent == [{"languages": ["ja"]}, {"languages": ["ja", "en"], "keywords": ["Norah Jones", "久石譲"]}, {}]


def test_the_transcribe_command_passes_a_vocabulary_only_when_asked(tmp_path, monkeypatch):
    from click.testing import CliRunner

    from core.use_cases.transcribe_media import TranscribeMediaUseCase
    from infrastructure.cli import main
    from infrastructure.config.dependency_injection import ServiceContainer as Container
    from infrastructure.config.settings import Settings

    listed, clip = tmp_path / "names.txt", tmp_path / "clip.wav"
    listed.write_text("Diana Krall\n", encoding="utf-8")
    clip.write_bytes(b"fixture")
    built = []

    class Fixture:
        async def transcribe(self, media, language):
            return "Diana Krall の新しい曲はある?"

    def factory(*arguments):
        built.append(arguments)
        return TranscribeMediaUseCase(Fixture())

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main.container, "create_audio_transcriber", factory)
    runner = CliRunner()
    assert runner.invoke(main.cli, ["transcribe", str(clip)]).exit_code == 0
    result = runner.invoke(main.cli, ["transcribe", "--vocabulary", str(listed), "--also-language", "en", str(clip)])
    assert result.exit_code == 0, result.output
    assert built == [(), (listed, ("en",))]

    configured = Container(Settings(_env_file=None, openai_api_key="key", transcription_vocabulary_path=str(listed),
                                    transcription_vocabulary_languages="en, fr"))
    adapter = configured.create_audio_transcriber().transcriber
    assert adapter.vocabulary == Vocabulary(("Diana Krall",), ("en", "fr"))
    plain = Container(Settings(_env_file=None, openai_api_key="key")).create_audio_transcriber().transcriber
    assert plain.vocabulary is None
