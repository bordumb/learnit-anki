"""Run every planned translation once, append results to a ledger, and resume without repeating work."""

import asyncio
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from random import Random

from evals.shared.artifacts import append_row, read_rows, record_digest
from evals.shared.records import parse_rows
from evals.translation.config import RunConfig
from evals.translation.engines import Translator
from evals.translation.records import Sentence, TranslationRow

Key = tuple[str, str, int]
RETRYABLE = ("timeout", "provider_error")


@dataclass(frozen=True)
class Arm:
    name: str
    translator: Translator
    repetitions: int

    def settings(self, source: str, target: str) -> dict:
        return {**self.translator.settings(source, target), "repetitions": self.repetitions}


def planned(sentences: list[Sentence], arms: list[Arm]) -> list[tuple[Sentence, Arm, int]]:
    return [(sentence, arm, repetition) for arm in arms for sentence in sentences
            for repetition in range(1, arm.repetitions + 1)]


def load_rows(path: Path) -> dict[Key, TranslationRow]:
    """The latest terminal row for each planned request."""
    return {row.key: row for row in parse_rows(TranslationRow, path)} if path.exists() else {}


@dataclass
class MatrixRun:
    """Executes the sentence × arm × repetition matrix for one run directory."""

    run_id: str
    predictions: Path
    events: Path
    languages: tuple[str, str]
    settings: RunConfig
    progress: Callable[[TranslationRow], None] | None = None

    def calls_made(self) -> int:
        return len(read_rows(self.events)) if self.events.exists() else 0

    async def _one(self, sentence: Sentence, arm: Arm, repetition: int, prior: int, gate: asyncio.Semaphore) -> None:
        source, target = self.languages
        request = record_digest({"arm": arm.settings(source, target), "source": sentence.source})
        attempts, rendering, elapsed = 0, None, 0.0
        async with gate:
            while attempts < self.settings.attempts:
                attempts += 1
                started = time.perf_counter()
                rendering = await arm.translator.translate(sentence.source, source, target)
                elapsed = (time.perf_counter() - started) * 1000
                append_row(self.events, {"sentence_id": sentence.sentence_id, "arm": arm.name, "repetition": repetition,
                                         "attempt": prior + attempts, "status": rendering.status,
                                         "error_code": rendering.error_code, "latency_ms": round(elapsed, 1)})
                if rendering.status not in RETRYABLE or attempts == self.settings.attempts:
                    break
                await asyncio.sleep(min(30.0, 2.0 ** attempts))
        row = TranslationRow(
            run_id=self.run_id, sentence_id=sentence.sentence_id, arm=arm.name, repetition=repetition,
            status=rendering.status, text=rendering.text, provider=arm.translator.provider, model=arm.translator.model,
            served_model=rendering.served_model, latency_ms=round(elapsed, 1), attempt_count=prior + attempts,
            usage=rendering.usage, error_code=rendering.error_code, request_sha256=request,
            source_language=source, target_language=target)
        append_row(self.predictions, row.row())
        if self.progress:
            self.progress(row)

    async def _all(self, pending: list[tuple[Sentence, Arm, int, int]]) -> None:
        gate = asyncio.Semaphore(self.settings.concurrency)
        await asyncio.gather(*(self._one(sentence, arm, repetition, prior, gate)
                               for sentence, arm, repetition, prior in pending))

    def run(self, sentences: list[Sentence], arms: list[Arm], retry_failed: bool = False,
            dry_run: bool = False) -> dict:
        """Run what is still missing. A failed row is attempted again only when ``retry_failed`` is set."""
        done = load_rows(self.predictions)
        pending = []
        for sentence, arm, repetition in planned(sentences, arms):
            earlier = done.get((sentence.sentence_id, arm.name, repetition))
            if earlier is None or (retry_failed and earlier.status != "ok"):
                pending.append((sentence, arm, repetition, earlier.attempt_count if earlier else 0))
        ceiling = len(pending) * self.settings.attempts
        if self.calls_made() + ceiling > self.settings.max_calls:
            raise ValueError(f"The run could make {self.calls_made() + ceiling} provider calls, "
                             f"above the limit of {self.settings.max_calls}")
        Random(self.settings.interleave_seed).shuffle(pending)
        if pending and not dry_run:
            asyncio.run(self._all(pending))
        rows = load_rows(self.predictions)
        return {"run_id": self.run_id, "dry_run": dry_run, "pending_before": len(pending),
                "planned": len(planned(sentences, arms)), "provider_calls": self.calls_made(),
                "status": {f"{arm}/{status}": count for (arm, status), count in
                           sorted(Counter((row.arm, row.status) for row in rows.values()).items())}}
