"""Times the command the app starts when Transcribe is clicked, with no app window.

The desktop app runs the project's ``transcribe`` command for the chosen clip and shows the ``text`` of the
JSON it prints. This module starts the same command the same way, in blocks that turn the optional
vocabulary on and off, and writes one record per run.

    uv run python -m evals.asr.product_path --clip clip.wav --language ja \\
        --vocabulary names.txt --also-language en --blocks off,on,on,off --repetitions 5 --out records.jsonl
"""

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from evals.studies.config import ROOT

VOCABULARY_PATH, VOCABULARY_LANGUAGES = "TRANSCRIPTION_VOCABULARY_PATH", "TRANSCRIPTION_VOCABULARY_LANGUAGES"
Setting = Literal["off", "on"]


@dataclass(frozen=True)
class Vocabulary:
    """The app's opt-in vocabulary: a file of names and the further languages they are written in."""

    path: Path
    languages: tuple[str, ...] = ()

    def environment(self) -> dict[str, str]:
        return {VOCABULARY_PATH: str(self.path), VOCABULARY_LANGUAGES: ",".join(self.languages)}


@dataclass(frozen=True)
class Draft:
    """One run of the command: how long it took and the draft text it returned, or why it returned none."""

    measure: str
    block: int
    repetition: int
    vocabulary: bool
    status: Literal["ok", "failed"]
    command_to_draft_ms: int
    draft: str
    error: str | None = None


def app_command(clip: Path, language: str) -> list[str]:
    """The command line the app builds for a clip (AppCLI.draftText in the desktop app)."""
    return [str(ROOT / ".venv/bin/python"), str(ROOT / "infrastructure/cli/main.py"), "transcribe",
            "--language", language, "--", str(clip)]


def draft_text(output: str) -> str:
    """The draft inside the command's output: the last line that is a JSON object with text, as the app reads it."""
    for line in reversed(output.strip().splitlines()):
        try:
            reply = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(reply, dict) and isinstance(reply.get("text"), str):
            return reply["text"]
    raise ValueError("The command did not return a draft.")


def run_once(command: list[str], vocabulary: Vocabulary | None, block: int, repetition: int,
             timeout_seconds: float = 120) -> Draft:
    environment = {name: value for name, value in os.environ.items()
                   if name not in (VOCABULARY_PATH, VOCABULARY_LANGUAGES)}
    environment.update(vocabulary.environment() if vocabulary else {})
    started = time.monotonic()
    error, text = None, ""
    try:
        finished = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, text=True,
                                  timeout=timeout_seconds, check=False)
        if finished.returncode != 0:
            error = f"exit {finished.returncode}"
        else:
            text = draft_text(finished.stdout)
    except subprocess.TimeoutExpired:
        error = "timeout"
    except ValueError as problem:
        error = str(problem)
    waited = round((time.monotonic() - started) * 1000)
    return Draft("command_to_draft", block, repetition, vocabulary is not None, "failed" if error else "ok",
                 waited, text, error)


def run_blocks(command: list[str], vocabulary: Vocabulary, blocks: list[Setting], repetitions: int) -> list[Draft]:
    return [run_once(command, vocabulary if setting == "on" else None, block, repetition)
            for block, setting in enumerate(blocks, start=1) for repetition in range(1, repetitions + 1)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clip", type=Path, required=True)
    parser.add_argument("--language", required=True, help="Language code of the clip, as the app passes it.")
    parser.add_argument("--vocabulary", type=Path, required=True)
    parser.add_argument("--also-language", action="append", default=[])
    parser.add_argument("--blocks", default="off,on,on,off", help="Vocabulary setting of each block, in order.")
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    blocks = args.blocks.split(",")
    if set(blocks) - {"off", "on"} or args.out.exists():
        print("Blocks are 'off' or 'on', and the output file must be new.", file=sys.stderr)
        return 1
    drafts = run_blocks(app_command(args.clip.resolve(), args.language),
                        Vocabulary(args.vocabulary.resolve(), tuple(args.also_language)), blocks, args.repetitions)
    args.out.write_text("".join(json.dumps(asdict(draft), ensure_ascii=False, sort_keys=True) + "\n" for draft in drafts),
                        encoding="utf-8")
    print(json.dumps({"runs": len(drafts), "failed": sum(draft.status == "failed" for draft in drafts)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
