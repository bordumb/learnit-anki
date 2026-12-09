"""Dataset stages: plan a render matrix, prepare audio, audit it by machine and by ear, and freeze the corpus."""

import json
import re
import subprocess
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

from evals.asr.scoring import EntityIndex
from evals.shared.artifacts import digest, read_rows, record_digest, write_bytes, write_json, write_rows
from evals.shared.records import Case, Record, Script, Segment, base_language, parse_rows
from evals.shared.text import edit_distance, relaxed
from evals.studies.config import AnalysisConfig, AuditConfig, ExternalSource, TtsConfig
from evals.studies.provenance import Provenance
from evals.tts.audit import AuditRecord, Listener, Review, acoustic_profile, listening_sheet, read_pcm
from evals.tts.render import RENDER_MODES, RenderMode, SpeechRequest, Synthesizer, render_clip, speech_requests


CONTROLS_PER_STRATUM = 2


@dataclass(frozen=True)
class DatasetDir:
    """File layout of one dataset under ``<work-dir>/datasets/<dataset-id>``."""

    root: Path

    @property
    def dataset_id(self) -> str:
        return self.root.name

    def __getattr__(self, name: str) -> Path:
        files = {"prepared": "prepared.jsonl", "audit": "audit.jsonl", "cases": "cases.jsonl",
                 "freeze": "freeze.json", "signature": "prepare.json", "render_events": "render_events.jsonl",
                 "sheet": "audit.html", "audio": "audio", "listener_cache": "listener-cache"}
        if name not in files:
            raise AttributeError(name)
        return self.root / files[name]

    def require_unfrozen(self) -> None:
        if self.freeze.exists():
            raise ValueError("This dataset is frozen. Choose a new dataset ID to change its audio or audit.")


@dataclass(frozen=True)
class Clip:
    script: Script
    voice_label: str
    mode: RenderMode
    requests: tuple[SpeechRequest, ...]

    @property
    def case_id(self) -> str:
        return f"{self.script.script_id}--{self.voice_label}--{self.mode}"


class RenderPlan(Record):
    scripts: int
    voices: int
    planned_clips: int
    max_uncached_requests: int
    max_uncached_characters: int
    estimated_audio_seconds: float
    provider: str
    model: str


class Freeze(Record):
    """The immutable description of a frozen corpus and the analysis fixed with it."""

    schema_version: int = 2
    dataset_id: str
    study: str
    provenance: Provenance
    config_sha256: str
    scripts_sha256: str
    catalog_sha256: str
    manifest_sha256: str
    audit_sha256: str
    accepted: int
    excluded: int
    verified: int
    split_counts: dict[str, int]
    source_counts: dict[str, int]
    language_set_counts: dict[str, int]
    voices: dict[str, str]
    render_settings: dict
    allowed_arms: tuple[str, ...]
    analysis: AnalysisConfig
    planned_matrix: tuple[tuple[str, str], ...]
    fixture_only: bool


class ReviewSummary(Record):
    """Where a human listening audit stands for one dataset."""

    dataset_id: str
    required: int
    awaiting: int
    reviewed: int
    accepted: int
    excluded: int
    corrected_references: int
    basis: dict[str, int]
    pronunciation: dict[str, int]
    issues: dict[str, int]


class FlowRow(Record):
    """Corpus production counts for one source type and language set."""

    source_type: str
    language_set: str
    prepared: int
    excluded: int
    accepted: int
    flagged: int
    verified: int


def build_matrix(scripts: tuple[Script, ...], voices: dict[str, str], tts: TtsConfig) -> list[Clip]:
    paired = tts.paired_scripts
    return [
        Clip(script, label, mode, tuple(speech_requests(script, voice, tts.model, tts.seed, mode)))
        for script in scripts for label, voice in voices.items() for mode in RENDER_MODES
        if mode == RENDER_MODES[0] or paired is None or script.script_id in paired
    ]


def plan(matrix: list[Clip], tts: TtsConfig) -> RenderPlan:
    """Summarize the work and refuse a matrix that exceeds the configured spend caps."""
    requests = {request for clip in matrix for request in clip.requests}
    characters = sum(len(request.text) for request in requests)
    if len(requests) > tts.max_requests or characters > tts.max_characters:
        raise ValueError(f"Render plan exceeds configured caps ({len(requests)} requests, {characters} characters)")
    seconds = sum(len(segment.spoken) * tts.seconds_per_character.get(segment.language, tts.default_seconds_per_character)
                  for clip in matrix for segment in clip.script.segments)
    return RenderPlan(
        scripts=len({clip.script.script_id for clip in matrix}), voices=len({clip.voice_label for clip in matrix}),
        planned_clips=len(matrix), max_uncached_requests=len(requests), max_uncached_characters=characters,
        estimated_audio_seconds=round(seconds, 1), provider=tts.provider, model=tts.model,
    )


def pending_audit(cases: list[Case], dataset: DatasetDir) -> list[AuditRecord]:
    """Keep finished audit rows whose audio is unchanged and open a pending row for the rest."""
    previous = {row.audit_id: row for row in parse_rows(AuditRecord, dataset.audit)} if dataset.audit.exists() else {}
    records = []
    for case in cases:
        prior = previous.get(case.audit_id)
        records.append(prior if prior and prior.audio_sha256 == case.sha256 else AuditRecord(
            audit_id=case.audit_id, media=case.media, audio_sha256=case.sha256, intended_reference=case.reference))
    return records


def save_audit(records: list[AuditRecord], dataset: DatasetDir) -> None:
    write_rows(dataset.audit, (record.row() for record in records))
    embedded = frozenset(case.audit_id for case in parse_rows(Case, dataset.prepared) if len(case.locales) > 1)
    write_bytes(dataset.sheet, listening_sheet(records, f"Listening audit: {dataset.dataset_id}", embedded))


def prepare(matrix: list[Clip], provider: Synthesizer, dataset: DatasetDir, cache: Path, tts: TtsConfig,
            source_url: str, license: str, progress=None) -> list[Case]:
    """Render every clip that is missing or altered, then open its audit row."""
    dataset.require_unfrozen()
    signature = {
        "provider": provider.name, "output_format": provider.output_format, "join": tts.join.row(),
        "plan_sha256": record_digest([{"case": clip.case_id, "requests": [asdict(r) for r in clip.requests]} for clip in matrix]),
    }
    if dataset.signature.exists() and json.loads(dataset.signature.read_text(encoding="utf-8")) != signature:
        raise ValueError("Render settings changed. Choose a new dataset ID.")
    write_json(dataset.signature, signature)
    cases = {case.id: case for case in parse_rows(Case, dataset.prepared)} if dataset.prepared.exists() else {}
    for clip in matrix:
        target = dataset.audio / f"{clip.case_id}.wav"
        known = cases.get(clip.case_id)
        if known and target.exists() and digest(target) == known.sha256:
            continue
        audio = render_clip(provider, list(clip.requests), clip.mode, target, cache, dataset.render_events, tts.join)
        script = clip.script
        cases[clip.case_id] = Case(
            id=clip.case_id, media=str(target.relative_to(dataset.root)), reference=script.reference,
            intended_reference=script.reference, language=base_language(script.matrix_locale),
            suite="passages", category=script.scenario, group=script.family_id, source_url=source_url,
            license=license, sha256=audio.sha256, script_id=script.script_id, family_id=script.family_id,
            split=script.split, source_type=clip.mode, speaker_or_voice_id=clip.voice_label,
            matrix_locale=script.matrix_locale, locales=tuple(dict.fromkeys(s.locale for s in script.segments)),
            language_set=script.language_set, segments=script.segments,
            expected_entity_ids=script.expected_entity_ids, duration_ms=audio.duration_ms, spans=audio.spans,
            provider=provider.name, audio_eligible_for_cloud=provider.name != "fixture", audit_id=clip.case_id,
        )
        write_rows(dataset.prepared, (case.row() for case in cases.values()))
        if progress:
            progress(clip.case_id)
    ordered = [cases[clip.case_id] for clip in matrix]
    write_rows(dataset.prepared, (case.row() for case in ordered))
    save_audit(pending_audit(ordered, dataset), dataset)
    return ordered


def import_external(name: str, source: ExternalSource, manifest: Path, dataset: DatasetDir) -> list[Case]:
    """Convert a published case manifest to prepared WAVs with their published references accepted."""
    from evals.transcription import load_cases

    dataset.require_unfrozen()
    validated = {case.id: case for case in load_cases([manifest]) if case.kind == "audio"}
    cases, records = [], []
    for row in read_rows(manifest):
        if row["id"] not in validated:
            continue
        target = dataset.audio / f"{row['id']}.wav"
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(validated[row["id"]].media),
                        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-bitexact", str(target)],
                       check=True, capture_output=True, timeout=300)
        language = row["language"]
        locale = row.get("locale") or source.locales.get(language, language)
        segments = tuple(Segment.model_validate(segment) for segment in row.get("segments", ()))
        locales = tuple(dict.fromkeys(segment.locale for segment in segments)) or (locale,)
        languages = tuple(dict.fromkeys(base_language(item) for item in locales))
        case = Case(
            id=row["id"], media=str(target.relative_to(dataset.root)), reference=row["reference"],
            intended_reference=row["reference"], language=language, suite=row.get("suite", "smoke"),
            category=row.get("category", "audio"), group=row["group"], source_url=row["source_url"],
            license=row["license"], sha256=digest(target), script_id=row["id"],
            family_id=re.sub(r"[^A-Za-z0-9_.-]+", "-", row.get("family", row["group"])).strip("-"), split=name,
            source_type=source.source_type, speaker_or_voice_id=row.get("speaker", row["group"]),
            matrix_locale=locale, locales=locales, segments=segments,
            language_set="mixed" if len(languages) > 1 else f"mono-{languages[0]}", duration_ms=len(read_pcm(target)) / 32, provider=name,
            audio_eligible_for_cloud=row["license"] not in source.cloud_ineligible_licenses, audit_id=row["id"],
        )
        cases.append(case)
        records.append(AuditRecord(
            audit_id=case.audit_id, media=case.media, audio_sha256=case.sha256, intended_reference=case.reference,
            observed_reference=case.reference, decision="accept", reviewer_id="published-reference",
            reason="reference published with the source recording"))
    write_rows(dataset.prepared, (case.row() for case in cases))
    save_audit(records, dataset)
    return cases


def triage(case: Case, record: AuditRecord, dataset: DatasetDir, listener: Listener, entities: EntityIndex,
           settings: AuditConfig) -> AuditRecord:
    """Measure one clip, ask the machine listener what it heard and record a decision with flags."""
    audio = dataset.root / case.media
    profile = acoustic_profile(read_pcm(audio), case.spans)
    heard = listener.listen(audio, case.sha256)
    expected = entities.fold(case.intended_reference, case.expected_entity_ids)
    disagreement = edit_distance(expected, entities.fold(heard.text, case.expected_entity_ids)) / max(1, len(expected))
    realized = entities.resolved(heard.text, case.expected_entity_ids)
    flags = {
        "listener_mismatch": disagreement > settings.verify_threshold,
        "entity_unconfirmed": len(realized) < len(case.expected_entity_ids),
        "join_gap": any(join.gap_ms > settings.max_join_gap_ms for join in profile.joins),
        "level_jump": any(abs(join.level_jump_db) > settings.max_level_jump_db for join in profile.joins),
    }
    failures = settings.limits.failures(profile)
    return record.model_copy(update={
        "decision": "exclude" if failures else "accept",
        "observed_reference": None if failures else case.intended_reference,
        "reason": "acoustic: " + ", ".join(failures) if failures else
                  "machine triage; intended script kept as the reference pending human listening",
        "reviewer_id": f"machine:{listener.name}+acoustic-v1", "listener": listener.name, "heard": heard,
        "heard_relaxed_cer": round(disagreement, 6),
        "entity_realization": {entity: entity in realized for entity in case.expected_entity_ids},
        "flags": tuple(name for name, raised in flags.items() if raised), "acoustic": profile,
    })


def machine_audit(dataset: DatasetDir, listener: Listener, entities: EntityIndex, settings: AuditConfig,
                  progress=None) -> Counter:
    """Complete every pending audit row. Rows a reviewer already decided are left alone."""
    dataset.require_unfrozen()
    cases = {case.audit_id: case for case in parse_rows(Case, dataset.prepared)}
    records = parse_rows(AuditRecord, dataset.audit)
    for index, record in enumerate(records):
        if record.decision == "pending" and not record.requires_human:
            records[index] = triage(cases[record.audit_id], record, dataset, listener, entities, settings)
            save_audit(records, dataset)
            if progress:
                progress(records[index])
    return Counter(record.decision for record in records)


def review_scope(cases: list[Case], records: list[AuditRecord]) -> set[str]:
    """Name the clips a person must hear.

    Every clip with more than one language, every flagged clip, and a fixed sample of the
    remaining controls from each language set, source type and voice.
    """
    scope = {case.audit_id for case in cases if len(case.locales) > 1} | {r.audit_id for r in records if r.flags}
    strata = defaultdict(list)
    for case in cases:
        if case.audit_id not in scope:
            strata[(case.language_set, case.source_type, case.speaker_or_voice_id)].append(case)
    for members in strata.values():
        scope.update(case.audit_id for case in sorted(members, key=lambda c: c.sha256)[:CONTROLS_PER_STRATUM])
    return scope


def revise(source: DatasetDir, dataset: DatasetDir) -> ReviewSummary:
    """Open a new revision of an audited dataset for human listening.

    Audio, render provenance and machine triage are carried over unchanged. Accepted
    clips in the review scope go back to pending until a person decides them.
    """
    if dataset.root.exists() and any(dataset.root.iterdir()):
        raise ValueError(f"Dataset {dataset.dataset_id} already exists. Choose a new dataset ID for the revision.")
    cases, records = parse_rows(Case, source.prepared), parse_rows(AuditRecord, source.audit)
    if any(record.decision == "pending" for record in records):
        raise ValueError(f"Finish the machine audit of {source.dataset_id} before opening it for listening")
    for case in cases:
        target = dataset.root / case.media
        write_bytes(target, (source.root / case.media).read_bytes())
        if digest(target) != case.sha256:
            raise ValueError(f"Audio of {case.id} no longer matches its prepared hash")
    for name in ("prepared", "signature", "render_events"):
        if getattr(source, name).exists():
            write_bytes(getattr(dataset, name), getattr(source, name).read_bytes())
    scope = review_scope(cases, records)
    save_audit([record.model_copy(update={
        "requires_human": True, "decision": "pending", "observed_reference": None, "reviewer_id": None,
        "reason": f"machine triage carried from {source.dataset_id}; awaiting human listening",
    }) if record.audit_id in scope and record.decision == "accept" else record for record in records], dataset)
    return review_summary(dataset)


def apply_reviews(dataset: DatasetDir, reviews: list[Review]) -> ReviewSummary:
    """Record what a person heard. Clips that span languages need a pronunciation label when accepted."""
    dataset.require_unfrozen()
    records = parse_rows(AuditRecord, dataset.audit)
    embedded = {case.audit_id for case in parse_rows(Case, dataset.prepared) if len(case.locales) > 1}
    heard = {review.audit_id: review for review in reviews}
    if len(heard) != len(reviews):
        raise ValueError("The review file decides a clip more than once")
    if unknown := sorted(set(heard) - {record.audit_id for record in records}):
        raise ValueError(f"The review file names clips outside this dataset, starting with {unknown[0]}")
    if unlabeled := sorted(audit_id for audit_id, review in heard.items() if audit_id in embedded
                           and review.decision == "accept" and review.pronunciation == "not_applicable"):
        raise ValueError(f"Accepted clips that span languages need a pronunciation label, starting with {unlabeled[0]}")
    save_audit([record.reviewed(heard[record.audit_id]) if record.audit_id in heard else record for record in records],
               dataset)
    return review_summary(dataset)


def review_summary(dataset: DatasetDir) -> ReviewSummary:
    records = parse_rows(AuditRecord, dataset.audit)
    reviews = [record.human for record in records if record.human]
    return ReviewSummary(
        dataset_id=dataset.dataset_id, required=sum(record.requires_human for record in records),
        awaiting=sum(record.requires_human and record.human is None for record in records), reviewed=len(reviews),
        accepted=sum(review.decision == "accept" for review in reviews),
        excluded=sum(review.decision == "exclude" for review in reviews),
        corrected_references=sum(bool(review.observed_reference) for review in reviews),
        basis=dict(sorted(Counter(review.basis for review in reviews).items())),
        pronunciation=dict(sorted(Counter(review.pronunciation for review in reviews).items())),
        issues=dict(sorted(Counter(issue for review in reviews for issue in review.issues).items())))


def audited_cases(dataset: DatasetDir) -> tuple[list[Case], list[AuditRecord]]:
    """Return accepted cases carrying their audited reference. Raises while any audit row is unfinished."""
    prepared = parse_rows(Case, dataset.prepared)
    records = parse_rows(AuditRecord, dataset.audit)
    audits = {record.audit_id: record for record in records}
    if not prepared:
        raise ValueError("No prepared audio to freeze")
    if len(audits) != len(records) or set(audits) != {case.audit_id for case in prepared}:
        raise ValueError("Audit IDs must match the prepared cases exactly")
    accepted = []
    for case in prepared:
        record = audits[case.audit_id]
        audio = (dataset.root / case.media).resolve()
        if not audio.is_relative_to(dataset.root.resolve()):
            raise ValueError(f"Audio path escapes the dataset for {case.id}")
        if digest(audio) != case.sha256 or record.audio_sha256 != case.sha256:
            raise ValueError(f"Audit or audio hash mismatch for {case.id}")
        reference = record.accepted_reference()
        if reference is not None:
            verified = not {"listener_mismatch", "entity_unconfirmed"} & set(record.flags) if record.listener else None
            accepted.append(case.model_copy(update={
                "reference": reference, "audit_flags": record.flags, "audit_verified": verified}))
    if not accepted:
        raise ValueError("No accepted audio to freeze")
    return accepted, records


def corpus_flow(dataset: DatasetDir) -> list[FlowRow]:
    """Count prepared, excluded, accepted, flagged and listener-verified clips by source and language set."""
    prepared = parse_rows(Case, dataset.prepared)
    audits = {record.audit_id: record for record in parse_rows(AuditRecord, dataset.audit)}
    rows = []
    for source, language_set in sorted({(case.source_type, case.language_set) for case in prepared}):
        records = [audits[c.audit_id] for c in prepared if (c.source_type, c.language_set) == (source, language_set)]
        accepted = [r for r in records if r.decision == "accept"]
        rows.append(FlowRow(
            source_type=source, language_set=language_set, prepared=len(records),
            excluded=sum(r.decision == "exclude" for r in records), accepted=len(accepted),
            flagged=sum(bool(r.flags) for r in accepted),
            verified=sum(not {"listener_mismatch", "entity_unconfirmed"} & set(r.flags) for r in accepted)))
    return rows


def freeze(dataset: DatasetDir, describe) -> Freeze:
    """Write the immutable manifest once. A later call must find the same audit and audio."""
    accepted, records = audited_cases(dataset)
    if dataset.freeze.exists():
        frozen = Freeze.model_validate(json.loads(dataset.freeze.read_text(encoding="utf-8")))
        if (digest(dataset.cases) != frozen.manifest_sha256 or parse_rows(Case, dataset.cases) != accepted
                or digest(dataset.audit) != frozen.audit_sha256):
            raise ValueError("Frozen data or audit changed. Use a new dataset ID.")
        return frozen
    write_rows(dataset.cases, (case.row() for case in accepted))
    frozen = describe(accepted, len(records) - len(accepted))
    write_json(dataset.freeze, frozen.row())
    return frozen
