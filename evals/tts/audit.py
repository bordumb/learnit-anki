"""Acoustic checks, an independent machine listener and a listening sheet for rendered clips.

The machine audit is triage. It measures what a script can measure (level,
clipping, silence, joins) and asks a recognizer outside the evaluated arms what
it heard. It never replaces a person listening to the clip.
"""

import html
import json
import wave
from array import array
from math import log10, sqrt
from pathlib import Path
from typing import Literal, Protocol, Self

import httpx
from pydantic import Field, model_validator

from evals.shared.artifacts import write_bytes, write_json
from evals.shared.records import Decision, Identifier, Record, Sha256, Span, Text
from evals.tts.render import SAMPLE_RATE, SAMPLE_WIDTH, frame_peaks, silent_edges

SILENCE_DBFS = -45.0


class Join(Record):
    at_sample: int
    gap_ms: float
    level_jump_db: float
    languages: tuple[str | None, str | None]


class AcousticProfile(Record):
    duration_ms: float
    rms_dbfs: float
    peak_dbfs: float
    clipped_fraction: float
    leading_silence_ms: float
    trailing_silence_ms: float
    longest_internal_silence_ms: float
    joins: tuple[Join, ...] = ()


class AcousticLimits(Record):
    """Hard limits. A clip outside them is unusable whatever was said."""

    min_duration_ms: float = 300
    min_rms_dbfs: float = -50
    max_clipped_fraction: float = 0.01
    max_internal_silence_ms: float = 2000

    def failures(self, profile: AcousticProfile) -> tuple[str, ...]:
        checks = {
            "too_short": profile.duration_ms < self.min_duration_ms,
            "near_silent": profile.rms_dbfs < self.min_rms_dbfs,
            "clipped": profile.clipped_fraction > self.max_clipped_fraction,
            "internal_silence": profile.longest_internal_silence_ms > self.max_internal_silence_ms,
        }
        return tuple(name for name, failed in checks.items() if failed)


class Heard(Record):
    """What the machine listener returned for one clip."""

    text: str
    language_code: str | None = None
    language_probability: float | None = None
    request_id: str | None = None


Pronunciation = Literal["source_like", "frame_like", "between", "not_recorded", "not_applicable"]
Basis = Literal["per_clip", "blanket_statement"]
Issue = Literal["switch_missing", "entity_changed", "misreading", "omission", "insertion",
                "spelling_variant", "join_audible"]
PRONUNCIATIONS = {"source_like": "sounds like its own language", "frame_like": "pronounced like the frame language",
                  "between": "in between"}
ISSUES = {"switch_missing": "no audible switch", "entity_changed": "wrong name", "misreading": "misread word",
          "omission": "words missing", "insertion": "extra words", "spelling_variant": "other valid spelling",
          "join_audible": "audible join"}


class Review(Record):
    """One clip as a person heard it, bound to the audio bytes it describes.

    ``basis`` separates a decision entered for this clip in the listening sheet from one
    that applies a statement the reviewer made about many clips at once.
    """

    audit_id: Identifier
    audio_sha256: Sha256
    reviewer_id: Identifier
    decision: Literal["accept", "exclude"]
    observed_reference: Text | None = None
    pronunciation: Pronunciation = "not_applicable"
    issues: tuple[Issue, ...] = ()
    note: str | None = None
    basis: Basis = "per_clip"

    @model_validator(mode="after")
    def exclusion_is_explained(self) -> Self:
        if self.decision == "exclude" and not (self.issues or (self.note or "").strip()):
            raise ValueError("an exclusion needs an issue or a note")
        return self


class AuditRecord(Record):
    """One row of ``audit.jsonl``. A reviewer, human or machine, completes the decision."""

    audit_id: Identifier
    media: Text
    audio_sha256: Sha256
    intended_reference: Text
    observed_reference: str | None = None
    decision: Decision = "pending"
    reason: str | None = None
    reviewer_id: str | None = None
    listener: str | None = None
    heard: Heard | None = None
    heard_relaxed_cer: float | None = Field(default=None, ge=0)
    entity_realization: dict[str, bool] = {}
    flags: tuple[str, ...] = ()
    acoustic: AcousticProfile | None = None
    requires_human: bool = False
    human: Review | None = None

    def reviewed(self, review: Review) -> "AuditRecord":
        """Return this row decided by a person. The machine triage fields are kept."""
        if review.audio_sha256 != self.audio_sha256:
            raise ValueError(f"The review of {self.audit_id} describes different audio")
        accepted = review.decision == "accept"
        reason = "; ".join(part for part in (", ".join(review.issues), (review.note or "").strip()) if part)
        return self.model_copy(update={
            "decision": review.decision, "reviewer_id": f"human:{review.reviewer_id}", "human": review,
            "observed_reference": (review.observed_reference or self.intended_reference) if accepted else None,
            "reason": reason or "heard as scripted"})

    def accepted_reference(self) -> str | None:
        """Return the audited spoken reference, ``None`` for an exclusion, or raise if unfinished."""
        if self.requires_human and self.human is None:
            raise ValueError(f"Complete the listening audit for {self.audit_id} before freezing: a person must hear it")
        if self.decision == "exclude" and self.reason and self.reviewer_id:
            return None
        if self.decision == "accept" and self.reviewer_id and self.observed_reference and self.observed_reference.strip():
            return self.observed_reference
        raise ValueError(f"Complete the listening audit for {self.audit_id} before freezing")


class Listener(Protocol):
    name: str

    def listen(self, audio: Path, sha256: str) -> Heard: ...


def read_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, SAMPLE_WIDTH, SAMPLE_RATE):
            raise ValueError(f"{path.name} is not 16 kHz mono 16-bit PCM")
        return wav.readframes(wav.getnframes())


def level_dbfs(samples) -> float:
    if not len(samples):
        return -120.0
    power = sum(value * value for value in samples) / len(samples)
    return round(20 * log10(max(sqrt(power), 1e-3) / 32768), 2)


def speech_level_dbfs(samples, limit: float, frame: int) -> float:
    """Level of the frames that carry speech, so pauses do not lower a segment's level."""
    active = array("h")
    for start in range(0, len(samples), frame):
        chunk = samples[start:start + frame]
        if len(chunk) and max(max(chunk), -min(chunk)) >= limit:
            active.extend(chunk)
    return level_dbfs(active)


def acoustic_profile(pcm: bytes, spans: tuple[Span, ...]) -> AcousticProfile:
    """Describe level, clipping, silence and each stitched join."""
    samples = array("h")
    samples.frombytes(pcm)
    total = len(samples)
    peaks, frame = frame_peaks(pcm)
    limit = 32768 * 10 ** (SILENCE_DBFS / 20)
    leading, trailing = silent_edges(pcm, SILENCE_DBFS)
    longest = run = 0
    for peak in peaks[leading // frame:len(peaks) - trailing // frame]:
        run = run + 1 if peak < limit else 0
        longest = max(longest, run)
    joins = []
    for left, right in zip(spans, spans[1:]):
        at = left.end_sample
        gap_before = silent_edges(pcm[left.start_sample * SAMPLE_WIDTH:at * SAMPLE_WIDTH], SILENCE_DBFS)[1]
        gap_after = silent_edges(pcm[at * SAMPLE_WIDTH:right.end_sample * SAMPLE_WIDTH], SILENCE_DBFS)[0]
        levels = [speech_level_dbfs(samples[span.start_sample:span.end_sample], limit, frame) for span in (left, right)]
        joins.append(Join(at_sample=at, gap_ms=round((gap_before + gap_after) * 1000 / SAMPLE_RATE, 1),
                          level_jump_db=round(levels[1] - levels[0], 2),
                          languages=(left.language, right.language)))
    return AcousticProfile(
        duration_ms=round(total * 1000 / SAMPLE_RATE, 3), rms_dbfs=level_dbfs(samples),
        peak_dbfs=round(20 * log10(max(max(peaks, default=0), 1) / 32768), 2),
        clipped_fraction=round(sum(abs(v) >= 32767 for v in samples) / total, 6) if total else 0.0,
        leading_silence_ms=round(leading * 1000 / SAMPLE_RATE, 1),
        trailing_silence_ms=round(trailing * 1000 / SAMPLE_RATE, 1),
        longest_internal_silence_ms=round(longest * frame * 1000 / SAMPLE_RATE, 1),
        joins=tuple(joins),
    )


class ScribeListener:
    """ElevenLabs Scribe, used only to triage renders. It is never an evaluated arm."""

    def __init__(self, api_key: str, model: str, cache: Path):
        self.api_key = api_key
        self.name = f"elevenlabs-{model}"
        self.model = model
        self.cache = cache

    def listen(self, audio: Path, sha256: str) -> Heard:
        cached = self.cache / f"{self.model}-{sha256}.json"
        if cached.is_file():
            return Heard.model_validate(json.loads(cached.read_text(encoding="utf-8")))
        response = httpx.post(
            "https://api.elevenlabs.io/v1/speech-to-text", headers={"xi-api-key": self.api_key},
            data={"model_id": self.model}, files={"file": (audio.name, audio.read_bytes(), "audio/wav")},
            timeout=120,
        )
        response.raise_for_status()
        body = response.json()
        heard = Heard(text=body.get("text") or "", language_code=body.get("language_code"),
                      language_probability=body.get("language_probability"),
                      request_id=response.headers.get("request-id"))
        write_json(cached, heard.row())
        return heard


class FixtureListener:
    """Offline stand-in. Test tones contain no speech, so it hears nothing."""

    name = "fixture-listener"

    def listen(self, audio: Path, sha256: str) -> Heard:
        return Heard(text="")


SHEET_STYLE = (
    "body{font:15px/1.5 system-ui,sans-serif;margin:0 2rem 4rem}"
    "header{position:sticky;top:0;background:#fff;border-bottom:1px solid #999;padding:.6rem 0;z-index:1}"
    "table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ccc;padding:.5rem;vertical-align:top;text-align:left}"
    "small{color:#666}label{margin-right:.7rem;white-space:nowrap}input[type=text]{width:100%;font:inherit}"
    "tr.done{background:#f1f7f1}tr.exclude{background:#fbf1ee}"
)
SHEET_SCRIPT = r"""
const sheet = JSON.parse(document.getElementById('sheet').textContent);
const state = JSON.parse(localStorage.getItem(sheet.key) || '{}');
const rows = [...document.querySelectorAll('tr[data-id]')];
const reviewer = document.getElementById('reviewer');
reviewer.value = state.reviewer || '';
function read(row) {
  const checked = row.querySelector('input[name^=decision]:checked');
  return {
    decision: checked ? checked.value : '',
    observed: row.querySelector('.observed').value,
    pronunciation: (row.querySelector('.pronunciation') || {value: 'not_applicable'}).value,
    issues: [...row.querySelectorAll('.issue:checked')].map(box => box.value),
    note: row.querySelector('.note').value,
  };
}
function complete(row, entry) {
  if (!entry.decision) return false;
  if (entry.decision === 'exclude') return entry.issues.length > 0 || entry.note.trim() !== '';
  return entry.observed.trim() !== '' && entry.pronunciation !== '';
}
function refresh() {
  let done = 0, required = 0;
  for (const row of rows) {
    const entry = read(row), finished = complete(row, entry);
    row.className = finished ? (entry.decision === 'exclude' ? 'exclude' : 'done') : '';
    if (row.dataset.required) { required += 1; done += finished ? 1 : 0; }
  }
  document.getElementById('progress').textContent = done + ' of ' + required + ' required clips decided';
}
function save() {
  state.reviewer = reviewer.value;
  state.clips = Object.fromEntries(rows.map(row => [row.dataset.id, read(row)]));
  localStorage.setItem(sheet.key, JSON.stringify(state));
  refresh();
}
for (const row of rows) {
  const entry = (state.clips || {})[row.dataset.id];
  if (!entry) continue;
  for (const radio of row.querySelectorAll('input[name^=decision]')) radio.checked = radio.value === entry.decision;
  row.querySelector('.observed').value = entry.observed;
  if (row.querySelector('.pronunciation')) row.querySelector('.pronunciation').value = entry.pronunciation;
  for (const box of row.querySelectorAll('.issue')) box.checked = entry.issues.includes(box.value);
  row.querySelector('.note').value = entry.note;
}
document.addEventListener('input', save);
document.addEventListener('play', event => {
  for (const audio of document.querySelectorAll('audio')) if (audio !== event.target) audio.pause();
}, true);
document.getElementById('download').addEventListener('click', () => {
  if (!/^[A-Za-z0-9][A-Za-z0-9_.-]*$/.test(reviewer.value)) { alert('Enter a reviewer ID made of letters, digits, dot, dash or underscore.'); return; }
  const lines = [];
  for (const row of rows) {
    const entry = read(row);
    if (!complete(row, entry)) continue;
    const review = {audit_id: row.dataset.id, audio_sha256: row.dataset.sha, reviewer_id: reviewer.value,
                    decision: entry.decision, pronunciation: entry.pronunciation || 'not_applicable', issues: entry.issues};
    if (entry.decision === 'accept' && entry.observed !== row.dataset.intended) review.observed_reference = entry.observed;
    if (entry.note.trim()) review.note = entry.note.trim();
    lines.push(JSON.stringify(review));
  }
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([lines.join('\n') + '\n'], {type: 'application/jsonl'}));
  link.download = sheet.file;
  link.click();
});
refresh();
"""


def sheet_row(record: AuditRecord, embedded: bool) -> str:
    """One clip: player, editable reference and the decision controls."""
    identifier, intended = html.escape(record.audit_id, quote=True), html.escape(record.intended_reference, quote=True)
    choices = "".join(f"<label><input type='radio' name='decision-{identifier}' value='{value}'> {value}</label>"
                      for value in ("accept", "exclude"))
    pronunciation = (
        "<br><select class='pronunciation'><option value=''>embedded span…</option>"
        + "".join(f"<option value='{value}'>{html.escape(label)}</option>" for value, label in PRONUNCIATIONS.items())
        + "</select>") if embedded else ""
    issues = "".join(f"<label><input type='checkbox' class='issue' value='{value}'> {html.escape(label)}</label>"
                     for value, label in ISSUES.items())
    decided = f"{record.decision} · {record.reviewer_id}" if record.reviewer_id else record.decision
    return (
        f"<tr data-id='{identifier}' data-sha='{record.audio_sha256}' data-intended='{intended}'"
        f"{' data-required=\'1\'' if record.requires_human else ''}>"
        f"<td><code>{identifier}</code><br><small>{html.escape(', '.join(record.flags) or 'no flags')}<br>"
        f"{'required' if record.requires_human else 'optional'} · {html.escape(decided)}</small></td>"
        f"<td><audio controls preload='none' src='{html.escape(record.media, quote=True)}'></audio></td>"
        f"<td>{html.escape(record.intended_reference)}<br><small>what was said, if different:</small>"
        f"<input type='text' class='observed' value='{intended}'></td>"
        f"<td>{choices}{pronunciation}<br><small>{issues}</small><br>"
        f"<input type='text' class='note' placeholder='note'></td>"
        f"<td><details><summary>machine listener</summary>{html.escape(record.heard.text if record.heard else '')}"
        f"</details></td></tr>")


def listening_sheet(records: list[AuditRecord], title: str, embedded: frozenset[str] = frozenset()) -> bytes:
    """Build a static page where a person hears each clip and records a decision.

    Decisions stay in the browser until the reviewer downloads them as ``Review`` rows.
    ``embedded`` names the clips that carry a span in a second language. The page shows
    no output from an evaluated engine.
    """
    ordered = sorted(records, key=lambda r: (not r.requires_human, not r.flags, r.audit_id))
    file_name = "".join(c if c.isalnum() or c in "-_." else "-" for c in title.rsplit(" ", 1)[-1]) + "-review.jsonl"
    data = json.dumps({"key": f"listening-audit:{title}", "file": file_name}).replace("</", "<\\/")
    return (
        "<!doctype html><meta charset='utf-8'><title>" + html.escape(title) + "</title>"
        f"<style>{SHEET_STYLE}</style><header><strong>{html.escape(title)}</strong> · "
        "<label>Reviewer ID <input id='reviewer' size='14'></label> <span id='progress'></span> "
        f"<button id='download'>Download {html.escape(file_name)}</button></header>"
        "<p>Required clips come first, flagged ones at the top. Play a clip and compare it with the script. "
        "Accept it when it says the script, correcting the text for a harmless difference. Exclude it when a name "
        "changes, the language switch is missing or words are lost, and tick why. Progress is saved in this browser. "
        "This page shows no output from an evaluated engine.</p>"
        "<table><tr><th>Clip</th><th>Audio</th><th>Script</th><th>Decision</th><th>Triage</th></tr>"
        + "".join(sheet_row(record, record.audit_id in embedded) for record in ordered) + "</table>"
        f"<script type='application/json' id='sheet'>{data}</script><script>{SHEET_SCRIPT}</script>"
    ).encode("utf-8")
