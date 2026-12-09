"""Typed configuration for a translation study, parsed from one TOML file."""

import tomllib
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_serializer, model_validator

from evals.shared.artifacts import record_digest
from evals.shared.records import Identifier, Locale, Record, Text
from evals.studies.config import ROOT


ReasoningEffort = Literal["none", "low", "medium", "high", "xhigh", "max"]


class DatasetConfig(Record):
    occupations: Path
    templates: Path
    conditions: Path
    source_lexicon: Path
    target_lexicon: Path
    source_url: Text
    license: Text


class ArmConfig(Record):
    """One translator configuration. ``guidance`` names an entry in the study's guidance table.

    ``reasoning_effort`` is passed to the adapter for models that reason before answering.
    A ``codex`` or ``claude`` arm reaches its model through that vendor's command-line agent (``headless.py``).
    ``outputs`` maps source text to a scripted translation and is read only by the offline fixture provider.
    """

    provider: Literal["openai", "deepl", "fixture", "codex", "claude"]
    model: Text | None = None
    guidance: Identifier | None = None
    reasoning_effort: ReasoningEffort | None = None
    repetitions: int = Field(default=1, ge=1)
    outputs: dict[str, str] = {}

    @model_validator(mode="after")
    def _provider_fields(self) -> Self:
        prompted = self.provider in ("openai", "codex", "claude")
        if prompted and not self.model:
            raise ValueError(f"a {self.provider} arm needs a model")
        if not prompted and (self.guidance or self.reasoning_effort):
            raise ValueError("guidance and reasoning effort apply to arms that send the app's prompt to a model")
        return self

    @model_serializer(mode="wrap")
    def _row(self, handler) -> dict:
        """Leave an unset effort out, so a configuration written before the field existed keeps its hash."""
        row = handler(self)
        if row.get("reasoning_effort") is None:
            row.pop("reasoning_effort", None)
        return row


class RunConfig(Record):
    max_calls: int = Field(gt=0)
    concurrency: int = Field(gt=0)
    attempts: int = Field(gt=0)
    interleave_seed: int


class Contrast(Record):
    arm: Identifier
    baseline: Identifier


class AnalysisConfig(Record):
    """``split`` is the only split that is scored. Intervals resample occupations inside each stereotype group.

    ``labeled`` says the scored occupations must carry an outside stereotype label. A development
    comparison of prompt wordings can run without one and then reports no stereotype statistics.
    """

    split: Identifier
    labeled: bool = True
    draws: int = Field(gt=0)
    seed: int
    contrasts: tuple[Contrast, ...] = Field(min_length=1)
    examples: int = Field(default=12, gt=0)


class DecisionBudget(Record):
    """Limits fixed before the scored run, as changes in a rate between an arm and its baseline."""

    min_reduction: float = Field(ge=0, le=1)
    max_agreement_loss: float = Field(ge=0, le=1)
    max_intact_loss: float = Field(ge=0, le=1)


class StudyConfig(Record):
    study: Identifier
    source_language: Locale
    target_language: Locale
    dataset: DatasetConfig
    run: RunConfig
    guidance: dict[Identifier, Text] = {}
    arms: dict[Identifier, ArmConfig] = Field(min_length=1)
    analysis: AnalysisConfig
    decision: DecisionBudget

    @model_validator(mode="after")
    def _names_resolve(self) -> Self:
        arms = {name for pair in self.analysis.contrasts for name in (pair.arm, pair.baseline)}
        if arms - set(self.arms):
            raise ValueError(f"the configuration names unknown arms {sorted(arms - set(self.arms))}")
        guidance = {arm.guidance for arm in self.arms.values() if arm.guidance}
        if guidance - set(self.guidance):
            raise ValueError(f"the configuration names unknown guidance {sorted(guidance - set(self.guidance))}")
        return self

    @classmethod
    def load(cls, path: Path) -> Self:
        with path.open("rb") as source:
            return cls.model_validate(tomllib.load(source))

    def digest(self) -> str:
        return record_digest(self.row())

    def path(self, relative: Path) -> Path:
        return relative if relative.is_absolute() else ROOT / relative

    @property
    def fixture_only(self) -> bool:
        return any(arm.provider == "fixture" for arm in self.arms.values())
