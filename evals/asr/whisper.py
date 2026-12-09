"""Invoke a local whisper.cpp binary on prepared 16 kHz mono WAV audio."""

import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

DETECTED = re.compile(r"auto-detected language: (\w+) \(p = ([0-9.]+)\)")
TIMING = re.compile(r"whisper_print_timings:\s+(load|mel|encode|decode|batchd|total) time =\s+([0-9.]+) ms")


def binary_version(binary: str) -> str:
    result = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30)
    return (result.stdout + result.stderr).strip().splitlines()[0]


def command(binary: str, model: Path, audio: Path, prefix: Path, language: str, threads: int, gpu: bool) -> list[str]:
    flags = [binary, "--threads", str(threads), "--language", language, "--model", str(model),
             "--no-timestamps", "--output-txt", "--output-file", str(prefix)]
    if not gpu:
        flags.insert(1, "--no-gpu")
    return [*flags, str(audio)]


def transcribe(binary: str, model: Path, audio: Path, language: str, threads: int = 4,
               gpu: bool = False, timeout: float | None = None) -> dict:
    """Return the transcript with the language Whisper detected and its own timings."""
    with TemporaryDirectory() as folder:
        prefix = Path(folder) / "prediction"
        result = subprocess.run(command(binary, model, audio, prefix, language, threads, gpu),
                                check=True, capture_output=True, text=True, timeout=timeout)
        text = prefix.with_suffix(".txt").read_text(encoding="utf-8")
    detected = DETECTED.search(result.stderr)
    return {
        "text": text.strip(),
        "detected_language": detected.group(1) if detected else None,
        "detected_language_probability": float(detected.group(2)) if detected else None,
        "timings_ms": {name: float(value) for name, value in TIMING.findall(result.stderr)},
    }
