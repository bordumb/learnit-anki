"""Rendering, stitched joins and the acoustic side of the render audit."""

from array import array

import pytest

from evals.shared.records import Script, Span
from evals.tts.audit import AcousticLimits, AuditRecord, acoustic_profile, read_pcm
from evals.tts.render import (SAMPLE_RATE, FixtureSynthesizer, NoJoin, SpeechRequest, SynthesizedAudio,
                              TrimSilence, join_parts, render_clip, silent_edges, speech_requests)

SCRIPT = Script.model_validate({
    "script_id": "s1", "family_id": "f1", "split": "dev", "scenario": "music", "matrix_locale": "ja-JP",
    "segments": [{"locale": "ja-JP", "text": "次は"}, {"locale": "en-US", "text": "Blue Train"},
                 {"locale": "ja-JP", "text": "をかけて。"}],
    "reference": "次は Blue Train をかけて。",
})


def tone(milliseconds: int, amplitude: int = 8000) -> bytes:
    return array("h", [amplitude, -amplitude] * (SAMPLE_RATE * milliseconds // 2000)).tobytes()


def silence(milliseconds: int) -> bytes:
    return bytes(2 * SAMPLE_RATE * milliseconds // 1000)


def test_whole_mode_sends_one_request_and_forces_a_language_only_when_monolingual():
    whole = speech_requests(SCRIPT, "voice", "model", 7, "whole")
    assert [(r.text, r.language) for r in whole] == [("次は Blue Train をかけて。", None)]
    mono = SCRIPT.model_copy(update={"segments": SCRIPT.segments[:1]})
    assert speech_requests(mono, "voice", "model", 7, "whole")[0].language == "ja"


def test_stitched_mode_sends_each_segment_with_its_own_language():
    stitched = speech_requests(SCRIPT, "voice", "model", 7, "stitched")
    assert [(r.text, r.language) for r in stitched] == [("次は", "ja"), ("Blue Train", "en"), ("をかけて。", "ja")]


def test_stitched_spans_tile_the_clip_and_account_for_every_sample(tmp_path):
    requests = speech_requests(SCRIPT, "voice", "tone-v1", 7, "stitched")
    audio = render_clip(FixtureSynthesizer(), requests, "stitched", tmp_path / "clip.wav", tmp_path / "cache",
                        tmp_path / "events.jsonl", NoJoin())
    assert audio.spans[0].start_sample == 0
    assert all(a.end_sample == b.start_sample for a, b in zip(audio.spans, audio.spans[1:]))
    samples = len(read_pcm(tmp_path / "clip.wav")) // 2
    assert audio.spans[-1].end_sample == samples == round(audio.duration_ms * SAMPLE_RATE / 1000)


def test_a_cached_request_is_not_sent_to_the_provider_again(tmp_path):
    class Counting(FixtureSynthesizer):
        calls = 0

        def synthesize(self, request: SpeechRequest) -> SynthesizedAudio:
            Counting.calls += 1
            return super().synthesize(request)

    requests = speech_requests(SCRIPT, "voice", "tone-v1", 7, "stitched")
    for name in ("a.wav", "b.wav"):
        render_clip(Counting(), requests, "stitched", tmp_path / name, tmp_path / "cache", tmp_path / "events.jsonl", NoJoin())
    assert Counting.calls == 3
    assert (tmp_path / "a.wav").read_bytes() == (tmp_path / "b.wav").read_bytes()
    changed = speech_requests(SCRIPT, "other-voice", "tone-v1", 7, "stitched")
    render_clip(Counting(), changed, "stitched", tmp_path / "c.wav", tmp_path / "cache", tmp_path / "events.jsonl", NoJoin())
    assert Counting.calls == 6


def test_trimming_bounds_silence_at_internal_joins_and_never_cuts_speech():
    parts = [tone(100) + silence(300), silence(200) + tone(100) + silence(250)]
    assert silent_edges(parts[0], -45) == (0, SAMPLE_RATE * 300 // 1000)
    joined, removed = join_parts(parts, TrimSilence(policy="trim_silence", threshold_dbfs=-45, keep_ms=50))
    keep = SAMPLE_RATE * 50 // 1000
    assert removed == [(0, SAMPLE_RATE * 300 // 1000 - keep), (SAMPLE_RATE * 200 // 1000 - keep, 0)]
    assert joined[0] == tone(100) + silence(50) and joined[1] == silence(50) + tone(100) + silence(250)
    assert join_parts(parts, NoJoin()) == (parts, [(0, 0), (0, 0)])


def test_acoustic_profile_measures_the_gap_and_level_change_at_a_join():
    left, right = tone(200, 8000) + silence(100), silence(60) + tone(200, 2000)
    spans = (Span(start_sample=0, end_sample=len(left) // 2, language="ja"),
             Span(start_sample=len(left) // 2, end_sample=(len(left) + len(right)) // 2, language="en"))
    profile = acoustic_profile(left + right, spans)
    assert profile.duration_ms == 560 and profile.joins[0].gap_ms == 160
    assert profile.joins[0].level_jump_db == pytest.approx(-12.04, abs=0.05)
    assert profile.longest_internal_silence_ms == 160 and profile.clipped_fraction == 0


def test_acoustic_limits_reject_silent_clipped_or_gapped_audio():
    limits = AcousticLimits()
    assert limits.failures(acoustic_profile(tone(1000), ())) == ()
    assert "near_silent" in limits.failures(acoustic_profile(silence(1000), ()))
    assert "too_short" in limits.failures(acoustic_profile(tone(100), ()))
    assert "clipped" in limits.failures(acoustic_profile(tone(1000, 32767), ()))
    assert "internal_silence" in limits.failures(acoustic_profile(tone(300) + silence(2500) + tone(300), ()))


def test_an_audit_row_yields_a_reference_only_after_a_complete_decision():
    record = AuditRecord(audit_id="a", media="audio/a.wav", audio_sha256="0" * 64, intended_reference="次は")
    with pytest.raises(ValueError, match="Complete the listening audit"):
        record.accepted_reference()
    accepted = record.model_copy(update={"decision": "accept", "observed_reference": "次わ", "reviewer_id": "r1"})
    assert accepted.accepted_reference() == "次わ"
    excluded = record.model_copy(update={"decision": "exclude", "reason": "wrong entity", "reviewer_id": "r1"})
    assert excluded.accepted_reference() is None
    with pytest.raises(ValueError):
        record.model_copy(update={"decision": "exclude", "reviewer_id": "r1"}).accepted_reference()
