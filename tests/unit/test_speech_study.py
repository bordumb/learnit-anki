"""The offline study pipeline from plan to replay, using fixture tones and fake recognizers."""

import json
import shutil
from pathlib import Path

import pytest

from evals.asr.runner import load_predictions
from evals.shared.artifacts import digest, read_csv, read_rows, write_rows
from evals.shared.records import Case, Catalog, ScriptSet, parse_rows
from evals.asr.scoring import EntityIndex
from evals.studies import asr_benchmark, corpus
from evals.studies.config import ROOT, ExternalSource, StudyConfig
from evals.studies.jecs import segments
from evals.tts.audit import AuditRecord, FixtureListener, Review, listening_sheet
from evals.tts.render import FixtureSynthesizer, wav_bytes

CONFIG = StudyConfig.load(ROOT / "evals/studies/asr-benchmark-fixture.toml")


def prepared(work: Path, name="d1") -> corpus.DatasetDir:
    scripts = ScriptSet.load(CONFIG.path(CONFIG.dataset.scripts)).select("dev")
    dataset = corpus.DatasetDir(work / "datasets" / name)
    matrix = corpus.build_matrix(scripts, CONFIG.tts.resolved_voices({}), CONFIG.tts)
    corpus.prepare(matrix, FixtureSynthesizer(), dataset, work / "cache", CONFIG.tts, "https://example.test", "fixture")
    return dataset


def frozen(work: Path, name="d1") -> corpus.DatasetDir:
    dataset = prepared(work, name)
    entities = EntityIndex.build(Catalog.load(CONFIG.path(CONFIG.dataset.catalog)))
    corpus.machine_audit(dataset, FixtureListener(), entities, CONFIG.audit)
    corpus.freeze(dataset, asr_benchmark.describe_freeze(dataset, CONFIG, CONFIG.tts.resolved_voices({})))
    return dataset


def executed(work: Path, run_id="r1") -> tuple[corpus.DatasetDir, asr_benchmark.RunDir]:
    dataset, run = frozen(work), asr_benchmark.RunDir(work / "runs" / run_id)
    asr_benchmark.execute(run, dataset, CONFIG, {}, None, set(), False, False)
    return dataset, run


def test_plan_counts_the_matrix_and_refuses_work_beyond_the_spend_caps():
    scripts = ScriptSet.load(CONFIG.path(CONFIG.dataset.scripts)).select("dev")
    matrix = corpus.build_matrix(scripts, CONFIG.tts.resolved_voices({}), CONFIG.tts)
    plan = corpus.plan(matrix, CONFIG.tts)
    assert (plan.scripts, plan.voices, plan.planned_clips) == (12, 2, 48)
    with pytest.raises(ValueError, match="exceeds configured caps"):
        corpus.plan(matrix, CONFIG.tts.model_copy(update={"max_requests": 3}))


def test_freeze_requires_a_finished_audit_and_then_rejects_changed_audit_or_audio(tmp_path):
    dataset = prepared(tmp_path)
    describe = asr_benchmark.describe_freeze(dataset, CONFIG, CONFIG.tts.resolved_voices({}))
    with pytest.raises(ValueError, match="Complete the listening audit"):
        corpus.freeze(dataset, describe)
    dataset = frozen(tmp_path)
    first = corpus.freeze(dataset, describe)
    assert first == corpus.freeze(dataset, describe) and first.accepted == 48 and len(first.planned_matrix) == 96
    with pytest.raises(ValueError, match="frozen"):
        dataset.require_unfrozen()
    records = parse_rows(AuditRecord, dataset.audit)
    write_rows(dataset.audit, [records[0].model_copy(update={"observed_reference": "changed"}).row(),
                               *(r.row() for r in records[1:])])
    with pytest.raises(ValueError, match="Frozen data or audit changed"):
        corpus.freeze(dataset, describe)


def test_a_human_exclusion_removes_the_clip_and_its_pair_from_paired_analysis(tmp_path):
    dataset = prepared(tmp_path)
    entities = EntityIndex.build(Catalog.load(CONFIG.path(CONFIG.dataset.catalog)))
    records = parse_rows(AuditRecord, dataset.audit)
    records[0] = records[0].model_copy(update={"decision": "exclude", "reason": "wrong entity", "reviewer_id": "human-1"})
    corpus.save_audit(records, dataset)
    corpus.machine_audit(dataset, FixtureListener(), entities, CONFIG.audit)
    freeze = corpus.freeze(dataset, asr_benchmark.describe_freeze(dataset, CONFIG, CONFIG.tts.resolved_voices({})))
    assert (freeze.accepted, freeze.excluded) == (47, 1)
    run = asr_benchmark.RunDir(tmp_path / "runs" / "r1")
    asr_benchmark.execute(run, dataset, CONFIG, {}, None, set(), False, False)
    asr_benchmark.score(run, tmp_path, CONFIG)
    flow = {(r["source_type"], r["language_set"]): r for r in read_csv(run.figures / "corpus_flow.csv")}
    assert flow[("whole", "mixed")]["excluded"] == "1"
    assert records[0].audit_id not in {row["id"] for row in read_csv(run.scores)}


def reviews_for(records: list[AuditRecord], embedded: set[str], **changes) -> list[Review]:
    return [Review(audit_id=r.audit_id, audio_sha256=r.audio_sha256, reviewer_id="rev-1", decision="accept",
                   pronunciation="frame_like" if r.audit_id in embedded else "not_applicable", **changes)
            for r in records]


def test_a_revision_waits_for_a_person_and_freezes_with_what_they_heard(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "CONTROLS_PER_STRATUM", 1)
    source = frozen(tmp_path)
    source_audit = digest(source.audit)
    revision = corpus.DatasetDir(tmp_path / "datasets" / "d2")
    opened = corpus.revise(source, revision)
    cases = parse_rows(Case, revision.prepared)
    embedded = {case.audit_id for case in cases if len(case.locales) > 1}
    records = parse_rows(AuditRecord, revision.audit)
    waiting = [record for record in records if record.requires_human]
    assert embedded and embedded <= {record.audit_id for record in waiting}
    unflagged = corpus.review_scope(cases, [record.model_copy(update={"flags": ()}) for record in records])
    strata = {(case.language_set, case.source_type, case.speaker_or_voice_id) for case in cases if len(case.locales) == 1}
    assert len(unflagged - embedded) == len(strata) < len(cases) - len(embedded)
    assert (opened.required, opened.awaiting, opened.reviewed) == (len(waiting), len(waiting), 0)
    assert digest(source.audit) == source_audit and all(record.heard for record in waiting)
    with pytest.raises(ValueError, match="already exists"):
        corpus.revise(source, revision)

    entities = EntityIndex.build(Catalog.load(CONFIG.path(CONFIG.dataset.catalog)))
    assert corpus.machine_audit(revision, FixtureListener(), entities, CONFIG.audit)["pending"] == len(waiting)
    describe = asr_benchmark.describe_freeze(revision, CONFIG, CONFIG.tts.resolved_voices({}))
    with pytest.raises(ValueError, match="a person must hear it"):
        corpus.freeze(revision, describe)

    mixed = [record for record in waiting if record.audit_id in embedded]
    rest = [record for record in waiting if record.audit_id not in embedded]
    excluded, corrected = mixed[0], mixed[1]
    heard = [
        Review(audit_id=excluded.audit_id, audio_sha256=excluded.audio_sha256, reviewer_id="rev-1", decision="exclude",
               issues=("entity_changed",)),
        *reviews_for([corrected], embedded, observed_reference="what was said"),
        *reviews_for(mixed[2:], embedded),
    ]
    partial = corpus.apply_reviews(revision, heard)
    assert (partial.awaiting, partial.excluded, partial.corrected_references) == (len(rest), 1, 1)
    with pytest.raises(ValueError, match="a person must hear it"):
        corpus.freeze(revision, describe)
    done = corpus.apply_reviews(revision, reviews_for(rest, embedded))
    assert done.awaiting == 0 and done.pronunciation["frame_like"] == len(mixed) - 1 and done.issues == {"entity_changed": 1}

    freeze = corpus.freeze(revision, describe)
    kept = {case.id: case for case in parse_rows(Case, revision.cases)}
    assert (freeze.accepted, freeze.excluded) == (len(cases) - 1, 1) and excluded.audit_id not in kept
    assert kept[corrected.audit_id].reference == "what was said"
    assert kept[corrected.audit_id].intended_reference == corrected.intended_reference
    decided = {record.audit_id: record for record in parse_rows(AuditRecord, revision.audit)}
    assert decided[corrected.audit_id].reviewer_id == "human:rev-1" and decided[corrected.audit_id].heard


def test_reviews_are_bound_to_their_audio_and_must_explain_themselves(tmp_path):
    source = frozen(tmp_path)
    revision = corpus.DatasetDir(tmp_path / "datasets" / "d2")
    corpus.revise(source, revision)
    cases = parse_rows(Case, revision.prepared)
    embedded = {case.audit_id for case in cases if len(case.locales) > 1}
    record = next(r for r in parse_rows(AuditRecord, revision.audit) if r.audit_id in embedded)
    review = reviews_for([record], embedded)[0]
    with pytest.raises(ValueError, match="needs an issue or a note"):
        Review(audit_id=record.audit_id, audio_sha256=record.audio_sha256, reviewer_id="rev-1", decision="exclude")
    with pytest.raises(ValueError, match="different audio"):
        corpus.apply_reviews(revision, [review.model_copy(update={"audio_sha256": "0" * 64})])
    with pytest.raises(ValueError, match="pronunciation label"):
        corpus.apply_reviews(revision, [review.model_copy(update={"pronunciation": "not_applicable"})])
    with pytest.raises(ValueError, match="more than once"):
        corpus.apply_reviews(revision, [review, review])
    with pytest.raises(ValueError, match="outside this dataset"):
        corpus.apply_reviews(revision, [review.model_copy(update={"audit_id": "no-such-clip"})])
    assert corpus.review_summary(revision).reviewed == 0
    blanket = review.model_copy(update={"pronunciation": "not_recorded", "basis": "blanket_statement"})
    assert corpus.apply_reviews(revision, [blanket]).basis == {"blanket_statement": 1}


def test_the_listening_sheet_escapes_script_text_and_marks_required_clips(tmp_path):
    source = frozen(tmp_path)
    record = parse_rows(AuditRecord, source.audit)[0].model_copy(update={
        "intended_reference": "<script>alert('x')</script>", "requires_human": True})
    page = listening_sheet([record], "Listening audit: d1", frozenset({record.audit_id})).decode("utf-8")
    assert "<script>alert" not in page and "&lt;script&gt;alert(&#x27;x&#x27;)" in page
    assert "data-required='1'" in page and "class='pronunciation'" in page and "d1-review.jsonl" in page
    assert "data-required" not in source.sheet.read_text(encoding="utf-8").split("<script", 1)[0]


def test_altered_audio_is_caught_at_freeze(tmp_path):
    dataset = prepared(tmp_path)
    case = parse_rows(Case, dataset.prepared)[0]
    (dataset.root / case.media).write_bytes(b"RIFF tampered")
    records = [r.model_copy(update={"decision": "accept", "observed_reference": "x", "reviewer_id": "r"})
               for r in parse_rows(AuditRecord, dataset.audit)]
    corpus.save_audit(records, dataset)
    with pytest.raises(ValueError, match="hash mismatch"):
        corpus.audited_cases(dataset)


def test_run_resumes_and_scoring_twice_reproduces_every_output_byte(tmp_path):
    dataset, run = executed(tmp_path)
    again = asr_benchmark.execute(run, dataset, CONFIG, {}, None, set(), False, False)
    assert (again["recognizer_calls"], again["skipped"], again["missing"]) == (0, 96, 0)
    asr_benchmark.score(run, tmp_path, CONFIG)
    first = {path.name: digest(path) for path in [run.scores, run.summary, *sorted(run.figures.glob("*.csv"))]}
    asr_benchmark.score(run, tmp_path, CONFIG)
    assert first == {path.name: digest(path) for path in [run.scores, run.summary, *sorted(run.figures.glob("*.csv"))]}
    statuses = {r["status"] for r in read_csv(run.figures / "status_counts.csv")}
    assert {"ok", "provider_error", "empty", "timeout"} <= statuses
    planned = {r["arm"]: int(r["planned"]) for r in read_csv(run.figures / "status_counts.csv")}
    assert planned == {"fake-a": 48, "fake-b": 48}


def test_a_missing_terminal_row_blocks_scoring_and_changed_inputs_need_a_new_run(tmp_path):
    dataset, run = executed(tmp_path)
    rows = read_rows(run.predictions)
    write_rows(run.predictions, rows[:-1])
    with pytest.raises(ValueError, match="no terminal result"):
        asr_benchmark.score(run, tmp_path, CONFIG)
    changed = CONFIG.model_copy(update={"asr": CONFIG.asr.model_copy(update={"arms": {
        **CONFIG.asr.arms, "fake-a": CONFIG.asr.arms["fake-a"].model_copy(update={"model": "fake-c"})}})})
    with pytest.raises(ValueError, match="Choose a new run ID"):
        asr_benchmark.execute(run, dataset, changed, {}, None, set(), False, False)


def test_report_exports_checksummed_evidence_and_replay_shows_one_case(tmp_path):
    dataset, run = executed(tmp_path)
    asr_benchmark.score(run, tmp_path, CONFIG)
    result = asr_benchmark.report(run, tmp_path, tmp_path / "evidence")
    assert "FIXTURE WIRING CHECK, NOT EVIDENCE" in run.report.read_text(encoding="utf-8")
    exported = tmp_path / "evidence" / "r1"
    sums = dict(line.split("  ")[::-1] for line in (exported / "SHA256SUMS").read_text().splitlines())
    assert result["evidence_files"] == len(sums) and all(digest(exported / name) == value for name, value in sums.items())
    assert json.loads((exported / "run.jsonl").read_text())["fixture_only"] is True
    case_id = "music-01--voice-1--stitched"
    shown = asr_benchmark.replay(run, tmp_path, case_id)
    saved = load_predictions(run.predictions)
    assert shown["reference"] == "次は The Bad Plus をかけて。" and Path(shown["audio"]).is_file()
    assert shown["outputs"]["fake-a"]["status"] == saved[(case_id, "fake-a")].status
    with pytest.raises(ValueError, match="not part of run"):
        asr_benchmark.replay(run, tmp_path, "unknown-case")


def test_dry_run_reports_the_plan_without_creating_a_run(tmp_path):
    dataset = frozen(tmp_path)
    run = asr_benchmark.RunDir(tmp_path / "runs" / "dry")
    plan = asr_benchmark.execute(run, dataset, CONFIG, {}, None, set(), False, True)
    assert plan["planned"] == 96 and not run.root.exists()


def test_jecs_markup_becomes_language_tagged_segments():
    locales = {"ja": "ja-JP", "en": "en-US"}
    assert segments("彼が*sauce*を作る", "ja", "en", locales) == [
        {"locale": "ja-JP", "text": "彼が"}, {"locale": "en-US", "text": "sauce"}, {"locale": "ja-JP", "text": "を作る"}]
    assert segments("*Open* now", "en", "en", locales) == [{"locale": "en-US", "text": "Open"}, {"locale": "en-US", "text": "now"}]


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg converts imported audio")
def test_external_audio_keeps_its_segments_and_restricted_licenses_stay_off_cloud_arms(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "a.wav").write_bytes(wav_bytes(bytes(3200)))
    row = {"id": "x-cs", "kind": "audio", "media": "a.wav", "reference": "彼が sauce を作る", "language": "ja",
           "group": "corpus", "family": "x", "speaker": "speaker-1", "source_url": "https://example.test",
           "license": "research only", "segments": segments("彼が*sauce*を作る", "ja", "en", {"ja": "ja-JP", "en": "en-US"})}
    write_rows(source / "cases.jsonl", [row, {**row, "id": "x-ja", "reference": "彼がソースを作る", "license": "open",
                                              "segments": []}])
    settings = ExternalSource(manifest=source / "cases.jsonl", source_type="human", locales={"ja": "ja-JP"},
                              cloud_ineligible_licenses=("research only",))
    dataset = corpus.DatasetDir(tmp_path / "datasets" / "external")
    mixed, mono = corpus.import_external("corpus", settings, source / "cases.jsonl", dataset)
    assert (mixed.language_set, mixed.locales, mixed.family_id, mixed.speaker_or_voice_id) == (
        "mixed", ("ja-JP", "en-US"), "x", "speaker-1")
    assert (mono.language_set, mono.locales, mono.source_type) == ("mono-ja", ("ja-JP",), "human")
    assert (mixed.audio_eligible_for_cloud, mono.audio_eligible_for_cloud) == (False, True)
    accepted, _ = corpus.audited_cases(dataset)
    assert [case.reference for case in accepted] == ["彼が sauce を作る", "彼がソースを作る"]
