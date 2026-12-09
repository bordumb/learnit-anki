"""Run a frozen audio manifest through configured recognizers with resume and telemetry."""

import wave
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from time import perf_counter, sleep
from typing import Callable

from evals.asr.engines import Recognition, Recognizer, resolve_language
from evals.shared.artifacts import append_row, digest, record_digest, write_rows
from evals.shared.records import Case, Prediction, parse_rows

RETRYABLE = ("timeout", "provider_error")


@dataclass(frozen=True)
class Arm:
    """A recognizer with the language policy that defines one experimental arm."""

    name: str
    recognizer: Recognizer
    language_policy: str
    max_attempts: int = 1
    min_interval_seconds: float = 0.0

    def config(self) -> dict:
        return {**self.recognizer.settings(), "arm": self.name, "language_policy": self.language_policy}

    def config_digest(self) -> str:
        return record_digest(self.config())


@dataclass(frozen=True)
class RunSummary:
    planned: int
    terminal_rows: int
    recognizer_calls: int
    skipped: int
    status_counts: dict[str, dict[str, int]]

    @property
    def missing(self) -> int:
        return self.planned - self.terminal_rows


def planned_matrix(cases: list[Case], arms: list[Arm]) -> list[tuple[str, str]]:
    return [(case.id, arm.name) for arm in arms for case in cases]


def load_predictions(path: Path) -> dict[tuple[str, str], Prediction]:
    """Read terminal rows. Two rows for one ``(case, arm)`` mean a corrupted run."""
    rows = parse_rows(Prediction, path) if path.exists() else []
    keyed = {row.key: row for row in rows}
    if len(keyed) != len(rows):
        raise ValueError(f"Duplicate terminal rows in {path}")
    return keyed


def checked_audio(case: Case, dataset: Path) -> Path:
    """Return the audio path once its location, hash and PCM format match the manifest."""
    audio = (dataset / case.media).resolve()
    if not audio.is_relative_to(dataset.resolve()):
        raise ValueError("audio path escapes the dataset")
    if digest(audio) != case.sha256:
        raise ValueError("audio hash differs from the frozen manifest")
    with wave.open(str(audio), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 16_000) or not wav.getnframes():
            raise ValueError("expected non-empty 16 kHz mono 16-bit PCM")
    return audio


class MatrixRun:
    """State for one invocation: terminal rows on disk, the attempt log and the call budget."""

    def __init__(self, run_id: str, dataset: Path, run_dir: Path, max_calls: int,
                 progress: Callable[[Prediction], None] | None = None):
        self.run_id = run_id
        self.dataset = dataset
        self.predictions_path = run_dir / "predictions.jsonl"
        self.events_path = run_dir / "events.jsonl"
        self.rows = load_predictions(self.predictions_path)
        self.max_calls = max_calls
        self.calls = 0
        self.skipped = 0
        self.started = perf_counter()
        self.progress = progress

    def log(self, stage: str, case: Case, arm: Arm, status: str, seconds: float, attempt: int,
            retry: bool, cold: bool, result: Recognition | None = None) -> None:
        append_row(self.events_path, {
            "run_id": self.run_id, "id": case.id, "arm": arm.name, "stage": stage,
            "at": datetime.now(timezone.utc).isoformat(),
            "elapsed_ms": round((perf_counter() - self.started) * 1000, 3),
            "duration_ms": round(seconds * 1000, 3), "status": status, "attempt": attempt,
            "retry": retry, "cold": cold, "audio_duration_ms": case.duration_ms,
            "request_id": result.request_id if result else None,
            "usage": result.usage if result else None,
            "error_code": result.error_code if result else None,
            "engine_timings_ms": result.detail.get("timings_ms") if result else None,
        })

    def save(self, row: Prediction) -> None:
        self.rows[row.key] = row
        write_rows(self.predictions_path, (saved.row() for saved in self.rows.values()))
        if self.progress:
            self.progress(row)

    def terminal(self, case: Case, arm: Arm, result: Recognition, attempts: int, cold: bool,
                 language: str | None = None, seconds: float | None = None,
                 preprocess: float | None = None, total: float | None = None) -> Prediction:
        text = result.text if result.status in ("ok", "empty") else None
        rounded = lambda value: None if value is None else round(value, 6)  # noqa: E731
        return Prediction(
            run_id=self.run_id, id=case.id, arm=arm.name, model=arm.recognizer.model,
            provider=arm.recognizer.provider, input_sha256=case.sha256, config_sha256=arm.config_digest(),
            prediction=text, status=result.status, attempt_count=attempts,
            latency_seconds=rounded(seconds), preprocess_seconds=rounded(preprocess),
            end_to_end_seconds=rounded(total), audio_duration_ms=case.duration_ms,
            error_code=result.error_code, request_id=result.request_id, usage=result.usage,
            language_hint=language, cold=cold,
            detected_language=result.detail.get("detected_language"),
            detected_language_probability=result.detail.get("detected_language_probability"),
            engine_timings_ms=result.detail.get("timings_ms"),
            prediction_sha256=sha256(text.encode("utf-8")).hexdigest() if text is not None else None,
        )

    def recognize(self, case: Case, arm: Arm, prior_attempts: int, cold: bool, wait_from: float | None) -> Prediction:
        """Make the attempts for one case and return its terminal row."""
        if arm.recognizer.cloud and not case.audio_eligible_for_cloud:
            result = Recognition("ineligible", error_code="cloud_use_not_permitted")
            self.log("asr", case, arm, result.status, 0.0, prior_attempts, False, False, result)
            return self.terminal(case, arm, result, prior_attempts, False)
        begin = perf_counter()
        try:
            audio = checked_audio(case, self.dataset)
        except (OSError, ValueError, wave.Error, EOFError):
            preprocess = perf_counter() - begin
            self.log("preprocess", case, arm, "invalid_input", preprocess, prior_attempts + 1, False, cold)
            return self.terminal(case, arm, Recognition("invalid_input", error_code="audio_check_failed"),
                                 prior_attempts + 1, cold, preprocess=preprocess, total=preprocess)
        preprocess = perf_counter() - begin
        self.log("preprocess", case, arm, "ok", preprocess, prior_attempts + 1, False, cold)
        language = resolve_language(arm.language_policy, case.language)
        attempts = prior_attempts
        for attempt in range(1, arm.max_attempts + 1):
            if self.calls >= self.max_calls:
                raise RuntimeError(f"Reached the configured cap of {self.max_calls} recognizer calls")
            if wait_from is not None and arm.min_interval_seconds:
                sleep(max(0.0, arm.min_interval_seconds - (perf_counter() - wait_from)))
            self.calls += 1
            attempts += 1
            tick = perf_counter()
            result = arm.recognizer.recognize(audio, language)
            seconds = perf_counter() - tick
            wait_from = perf_counter()
            retry = result.status in RETRYABLE and attempt < arm.max_attempts
            self.log("asr", case, arm, result.status, seconds, attempts, retry, cold, result)
            if not retry:
                break
        return self.terminal(case, arm, result, attempts, cold, language, seconds, preprocess, perf_counter() - begin)

    def run(self, cases: list[Case], arms: list[Arm], only: set[str] | None = None,
            retry_failed: bool = False) -> RunSummary:
        """Fill every missing terminal row for the selected arms, then order the file by the plan."""
        for arm in arms:
            if only and arm.name not in only:
                continue
            config_hash = arm.config_digest()
            cold, last_call = True, None
            for case in cases:
                prior = self.rows.get((case.id, arm.name))
                same = prior is not None and (prior.input_sha256, prior.config_sha256) == (case.sha256, config_hash)
                if same and not (retry_failed and prior.status in RETRYABLE):
                    self.skipped += 1
                    continue
                self.save(self.recognize(case, arm, prior.attempt_count if same else 0, cold, last_call))
                cold, last_call = False, perf_counter()
        planned = planned_matrix(cases, arms)
        ordered = [self.rows[key] for key in planned if key in self.rows]
        write_rows(self.predictions_path, (row.row() for row in ordered))
        counts: dict[str, dict[str, int]] = {}
        for row in ordered:
            counts.setdefault(row.arm, {}).setdefault(row.status, 0)
            counts[row.arm][row.status] += 1
        return RunSummary(len(planned), len(ordered), self.calls, self.skipped, counts)
