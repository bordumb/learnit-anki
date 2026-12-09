"""Render whole scripts or same-voice segments to normalized PCM audio."""

import io
import subprocess
import wave
from array import array
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
from math import pi, sin
from pathlib import Path
from time import perf_counter
from typing import Annotated, Literal, Protocol

from pydantic import Field

from evals.shared.artifacts import append_row, digest, record_digest, write_bytes
from evals.shared.records import Record, Script, Sha256, Span

SAMPLE_RATE = 16_000
SAMPLE_WIDTH = 2
RenderMode = Literal["whole", "stitched"]
RENDER_MODES: tuple[RenderMode, ...] = ("whole", "stitched")


@dataclass(frozen=True)
class SpeechRequest:
    text: str
    language: str | None
    voice: str
    model: str
    seed: int


@dataclass(frozen=True)
class SynthesizedAudio:
    pcm: bytes
    request_id: str | None = None
    character_cost: int | None = None
    original_mp3: bytes | None = None
    attempts: int = 1


class Synthesizer(Protocol):
    name: str
    output_format: str

    def synthesize(self, request: SpeechRequest) -> SynthesizedAudio: ...


class NoJoin(Record):
    """Concatenate segments exactly as the provider returned them."""

    policy: Literal["none"] = "none"


class TrimSilence(Record):
    """Bound the silence on each side of an internal join. Speech samples are untouched."""

    policy: Literal["trim_silence"]
    threshold_dbfs: float = Field(lt=0)
    keep_ms: int = Field(ge=0)


JoinPolicy = Annotated[NoJoin | TrimSilence, Field(discriminator="policy")]


class RenderEvent(Record):
    """One provider request or cache read. Holds hashes and settings, never audio or text."""

    audio_id: str
    at: str
    stage: Literal["tts"] = "tts"
    strategy: RenderMode
    provider: str
    model: str
    voice: str
    language: str | None
    seed: int
    output_format: str
    request_hash: Sha256
    cache_hit: bool
    status: str
    attempts: int
    elapsed_ms: float
    characters: int
    request_id: str | None
    character_cost: int | None
    pcm_sha256: Sha256 | None


class RenderedAudio(Record):
    sha256: Sha256
    duration_ms: float
    spans: tuple[Span, ...]


class FixtureSynthesizer:
    """Generate deterministic test tones. These fixtures contain no speech."""

    name = "fixture"
    output_format = "tone-pcm-v1"

    def synthesize(self, request: SpeechRequest) -> SynthesizedAudio:
        frequency = 200 + int(record_digest(asdict(request))[:4], 16) % 500
        length = SAMPLE_RATE // 8
        samples = array("h", (int(1200 * sin(2 * pi * frequency * i / SAMPLE_RATE)) for i in range(length)))
        return SynthesizedAudio(samples.tobytes())


def speech_requests(script: Script, voice: str, model: str, seed: int, mode: RenderMode) -> list[SpeechRequest]:
    """Whole mode sends one request and forces a language only for monolingual scripts."""
    if mode == "whole":
        language = script.languages[0] if len(script.languages) == 1 else None
        return [SpeechRequest(script.spoken, language, voice, model, seed)]
    return [SpeechRequest(segment.spoken, segment.language, voice, model, seed) for segment in script.segments]


def decode_mp3(data: bytes) -> bytes:
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "mp3", "-i", "pipe:0",
         "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1"],
        input=data, capture_output=True, check=True, timeout=30,
    )
    return result.stdout


def wav_bytes(pcm: bytes) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, SAMPLE_WIDTH, SAMPLE_RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return buffer.getvalue()


def frame_peaks(pcm: bytes, frame_ms: int = 5) -> tuple[list[int], int]:
    """Peak magnitude of each short frame, with the frame length in samples."""
    samples = array("h")
    samples.frombytes(pcm)
    frame = SAMPLE_RATE * frame_ms // 1000
    return [max(max(chunk), -min(chunk)) for chunk in
            (samples[i:i + frame] for i in range(0, len(samples), frame))], frame


def silent_edges(pcm: bytes, threshold_dbfs: float) -> tuple[int, int]:
    """Count leading and trailing samples whose frame peak stays below the threshold."""
    peaks, frame = frame_peaks(pcm)
    total = len(pcm) // SAMPLE_WIDTH
    limit = 32768 * 10 ** (threshold_dbfs / 20)
    loud = [index for index, peak in enumerate(peaks) if peak >= limit]
    if not loud:
        return total, total
    return loud[0] * frame, max(0, total - (loud[-1] + 1) * frame)


def join_parts(parts: list[bytes], policy: NoJoin | TrimSilence) -> tuple[list[bytes], list[tuple[int, int]]]:
    """Apply the join policy and report samples removed from each part's start and end."""
    if isinstance(policy, NoJoin) or len(parts) < 2:
        return parts, [(0, 0)] * len(parts)
    keep = SAMPLE_RATE * policy.keep_ms // 1000
    joined, removed = [], []
    for index, pcm in enumerate(parts):
        leading, trailing = silent_edges(pcm, policy.threshold_dbfs)
        total = len(pcm) // SAMPLE_WIDTH
        cut_start = max(0, leading - keep) if index else 0
        cut_end = max(0, trailing - keep) if index < len(parts) - 1 else 0
        if cut_start + cut_end >= total:
            cut_start = cut_end = 0
        joined.append(pcm[cut_start * SAMPLE_WIDTH:(total - cut_end) * SAMPLE_WIDTH])
        removed.append((cut_start, cut_end))
    return joined, removed


def request_digest(provider: Synthesizer, request: SpeechRequest) -> str:
    """Cache key over the provider, output format and every request setting."""
    return record_digest({"provider": provider.name, "format": provider.output_format, **asdict(request)})


def cached_pcm(provider: Synthesizer, request: SpeechRequest, key: str, cache: Path) -> tuple[bytes, SynthesizedAudio | None]:
    """Return PCM for a request, calling the provider only when the cache has no match."""
    cached = cache / f"{key}.pcm"
    result = None
    if not cached.is_file():
        result = provider.synthesize(request)
        if not result.pcm or len(result.pcm) % SAMPLE_WIDTH:
            raise ValueError("Provider audio is empty or has a partial PCM sample")
        if result.original_mp3:
            write_bytes(cached.with_suffix(".mp3"), result.original_mp3)
        write_bytes(cached, result.pcm)
    pcm = cached.read_bytes()
    if not pcm or len(pcm) % SAMPLE_WIDTH:
        raise ValueError(f"Invalid cached PCM for render {key}")
    return pcm, result


def render_clip(provider: Synthesizer, requests: list[SpeechRequest], mode: RenderMode, target: Path,
                cache: Path, ledger: Path, policy: NoJoin | TrimSilence) -> RenderedAudio:
    """Render matching requests once and append each request to the local ledger."""
    parts, keys = [], []
    for request in requests:
        key = request_digest(provider, request)
        start = perf_counter()
        pcm, result, status = b"", None, "ok"
        try:
            pcm, result = cached_pcm(provider, request, key, cache)
        except Exception as error:
            status = type(error).__name__
            raise
        finally:
            append_row(ledger, RenderEvent(
                audio_id=target.stem, at=datetime.now(timezone.utc).isoformat(), strategy=mode,
                provider=provider.name, model=request.model, voice=request.voice, language=request.language,
                seed=request.seed, output_format=provider.output_format, request_hash=key,
                cache_hit=status == "ok" and result is None, status=status,
                attempts=result.attempts if result else int(status != "ok"),
                elapsed_ms=round((perf_counter() - start) * 1000, 3), characters=len(request.text),
                request_id=result.request_id if result else None,
                character_cost=result.character_cost if result else None,
                pcm_sha256=sha256(pcm).hexdigest() if pcm else None,
            ).row())
        parts.append(pcm)
        keys.append(key)
    parts, removed = join_parts(parts, policy)
    spans = []
    offset = 0
    for request, key, pcm, (cut_start, cut_end) in zip(requests, keys, parts, removed):
        end = offset + len(pcm) // SAMPLE_WIDTH
        spans.append(Span(start_sample=offset, end_sample=end, language=request.language,
                          request_hash=key, trimmed_start=cut_start, trimmed_end=cut_end))
        offset = end
    write_bytes(target, wav_bytes(b"".join(parts)))
    return RenderedAudio(sha256=digest(target), duration_ms=round(offset * 1000 / SAMPLE_RATE, 3), spans=tuple(spans))
