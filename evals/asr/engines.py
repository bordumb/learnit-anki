"""Recognizers for the speech studies: the production cloud adapter, whisper.cpp and an offline fake."""

import asyncio
import subprocess
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Protocol

from evals.asr import whisper

STATUSES = ("ok", "empty", "timeout", "provider_error", "invalid_input", "ineligible")


@dataclass(frozen=True)
class Recognition:
    status: str
    text: str | None = None
    error_code: str | None = None
    request_id: str | None = None
    usage: dict | None = None
    detail: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Hints:
    """What one request tells a recognizer about the audio. No languages means automatic detection."""

    languages: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()


class Recognizer(Protocol):
    provider: str
    model: str
    cloud: bool

    def settings(self) -> dict: ...
    def preflight(self) -> dict: ...
    def recognize(self, audio: Path, hints: Hints) -> Recognition: ...


class Postprocessor(Protocol):
    """An arm that rewrites another arm's saved transcript. It has no access to audio."""

    provider: str
    model: str
    cloud: bool

    def settings(self) -> dict: ...
    def preflight(self) -> dict: ...
    def apply(self, text: str) -> tuple[str, dict]: ...


def resolve_language(policy: str, matrix_language: str) -> str | None:
    """``matrix`` sends the case's matrix language, ``auto`` lets the engine decide."""
    if policy == "matrix":
        return matrix_language
    if policy == "auto":
        return None
    return policy


class OpenAIRecognizer:
    """The app's own transcription adapter. The SDK inside it performs the only retries."""

    provider = "openai"
    cloud = True

    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model

    def settings(self) -> dict:
        import openai

        return {"provider": self.provider, "model": self.model, "adapter": "adapters.transcription.openai_speech",
                "sdk": f"openai-{openai.__version__}", "sdk_max_retries": openai.DEFAULT_MAX_RETRIES,
                "timeout_seconds": 90, "response_format": "default"}

    def preflight(self) -> dict:
        from openai import OpenAI

        with OpenAI(api_key=self.api_key, timeout=30) as client:
            found = client.models.retrieve(self.model)
        return {"model": found.id, "owned_by": getattr(found, "owned_by", None)}

    def recognize(self, audio: Path, hints: Hints) -> Recognition:
        import openai
        from adapters.transcription.openai_speech import OpenAISpeechTranscriber, TranscriptionHints

        try:
            request = TranscriptionHints(hints.languages, hints.keywords)
            result = asyncio.run(OpenAISpeechTranscriber(self.api_key, self.model).request(audio, request))
        except ValueError:
            return Recognition("invalid_input", error_code="unsupported_hints")
        except openai.APITimeoutError:
            return Recognition("timeout", error_code="api_timeout")
        except openai.APIStatusError as error:
            return Recognition("provider_error", error_code=f"http_{error.status_code}",
                               request_id=error.request_id)
        except openai.APIConnectionError:
            return Recognition("provider_error", error_code="connection")
        usage = getattr(result, "usage", None)
        detected = getattr(result, "languages", None)
        codes = [item["code"] if isinstance(item, dict) else item.code for item in detected or ()]
        return Recognition("ok" if result.text.strip() else "empty", text=result.text,
                           request_id=getattr(result, "_request_id", None),
                           usage=usage.model_dump(mode="json") if hasattr(usage, "model_dump") else usage,
                           detail={} if detected is None else {"detected_language": ",".join(codes) or "undetermined"})


class WhisperCppRecognizer:
    provider = "whisper.cpp"
    cloud = False

    def __init__(self, binary: str, model_file: Path, model_sha256: str, threads: int, gpu: bool,
                 timeout_seconds: float):
        self.binary = binary
        self.model_file = model_file
        self.model = model_file.name
        self.model_sha256 = model_sha256
        self.threads = threads
        self.gpu = gpu
        self.timeout_seconds = timeout_seconds

    def settings(self) -> dict:
        return {"provider": self.provider, "model": self.model, "model_sha256": self.model_sha256,
                "threads": self.threads, "gpu": self.gpu, "timeout_seconds": self.timeout_seconds,
                "flags": ["--no-timestamps", "--output-txt"], "binary_version": whisper.binary_version(self.binary)}

    def preflight(self) -> dict:
        from evals.shared.artifacts import digest

        if not self.model_file.is_file():
            raise ValueError(f"Whisper model not found at {self.model_file}")
        actual = digest(self.model_file)
        if actual != self.model_sha256:
            raise ValueError(f"Whisper model hash {actual} does not match the pinned {self.model_sha256}")
        return {"binary_version": whisper.binary_version(self.binary), "model_sha256": actual}

    def recognize(self, audio: Path, hints: Hints) -> Recognition:
        if len(hints.languages) > 1 or hints.keywords:
            return Recognition("invalid_input", error_code="unsupported_hints")
        try:
            heard = whisper.transcribe(self.binary, self.model_file, audio, (*hints.languages, "auto")[0],
                                       self.threads, self.gpu, self.timeout_seconds)
        except subprocess.TimeoutExpired:
            return Recognition("timeout", error_code="process_timeout")
        except subprocess.CalledProcessError as error:
            return Recognition("provider_error", error_code=f"exit_{error.returncode}")
        except OSError:
            return Recognition("provider_error", error_code="process_failed")
        text = heard.pop("text")
        return Recognition("ok" if text else "empty", text=text, detail=heard)


class FakeRecognizer:
    """Offline stand-in for wiring tests. It returns scripted labels with fixed faults.

    The study layer hands it a table from audio hash to label because test tones
    contain no speech. A scripted fake returns exactly those labels and fails only
    the listed clips. Output from this class is never experimental evidence.
    """

    provider = "fake"
    cloud = False

    def __init__(self, model: str, labels: dict[str, str], failures: frozenset[str] = frozenset(),
                 scripted: bool = False):
        self.model = model
        self.labels = labels
        self.failures = failures
        self.scripted = scripted

    def settings(self) -> dict:
        return {"provider": self.provider, "model": self.model, "fixture_only": True,
                **({"scripted": True} if self.scripted else {})}

    def preflight(self) -> dict:
        return {"fixture_only": True}

    def recognize(self, audio: Path, hints: Hints) -> Recognition:
        key = sha256(audio.read_bytes()).hexdigest()
        label = self.labels.get(key)
        if label is None:
            return Recognition("invalid_input", error_code="unknown_fixture")
        if key in self.failures:
            return Recognition("provider_error", error_code="simulated_http_500")
        if self.scripted:
            return Recognition("ok", text=label)
        fault = int(sha256(f"{self.model}:{key}".encode()).hexdigest()[:8], 16) % 12
        if fault == 0:
            return Recognition("provider_error", error_code="simulated_http_500")
        if fault == 1:
            return Recognition("empty", text="")
        if fault == 2:
            return Recognition("timeout", error_code="simulated_timeout")
        if fault < 6:
            return Recognition("ok", text=label[:-1] if len(label) > 1 else label)
        return Recognition("ok", text=label)
