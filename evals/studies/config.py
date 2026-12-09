"""Typed study configuration parsed from one TOML file per study."""

import os
import tomllib
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from evals.asr.correction import CorrectionSettings
from evals.shared.artifacts import record_digest
from evals.shared.records import Identifier, Locale, Record, Sha256, Text
from evals.tts.audit import AcousticLimits
from evals.tts.render import JoinPolicy, NoJoin

ROOT = Path(__file__).resolve().parents[2]


class DatasetConfig(Record):
    scripts: Path
    catalog: Path
    source_url: Text
    license: Text


class TtsConfig(Record):
    """Every script is rendered whole. ``paired_scripts`` limits the stitched render to the listed scripts."""

    provider: Literal["elevenlabs", "fixture"]
    model: Text
    seed: int
    voices: dict[Identifier, Text] = Field(min_length=1)
    voice_variables: dict[Identifier, Text] = {}
    max_requests: int = Field(gt=0)
    max_characters: int = Field(gt=0)
    paired_scripts: tuple[Identifier, ...] | None = None
    join: JoinPolicy = NoJoin()
    seconds_per_character: dict[str, float] = {}
    default_seconds_per_character: float = Field(default=0.1, gt=0)

    @model_validator(mode="after")
    def _distinct_voices(self) -> Self:
        if len(set(self.voices.values())) != len(self.voices):
            raise ValueError("paired rendering requires distinct voice IDs")
        return self

    def resolved_voices(self, secrets: dict[str, str], count: int | None = None) -> dict[str, str]:
        """Apply optional environment overrides, then keep the first ``count`` voices."""
        voices = {label: secrets.get(self.voice_variables.get(label, "")) or voice
                  for label, voice in self.voices.items()}
        if count is not None and not 1 <= count <= len(voices):
            raise ValueError(f"--voice-count must be between 1 and {len(voices)}")
        return dict(list(voices.items())[:count])


class AuditConfig(Record):
    """Machine triage settings. ``verify_threshold`` bounds listener disagreement for a verified clip."""

    listener: Literal["elevenlabs-scribe", "fixture"]
    model: Text
    verify_threshold: float = Field(ge=0, le=1)
    max_join_gap_ms: float = Field(gt=0)
    max_level_jump_db: float = Field(gt=0)
    limits: AcousticLimits = AcousticLimits()


class OpenAIArm(Record):
    """``language`` is ``matrix`` for the case's own language, ``auto`` to send no hint, or ``configured`` for ``languages``."""

    provider: Literal["openai"]
    model: Text
    language: Literal["matrix", "auto", "configured"]
    languages: tuple[Text, ...] = ()
    keywords: bool = False
    usd_per_audio_minute: float = Field(ge=0)
    min_interval_seconds: float = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _languages_match_policy(self) -> Self:
        if (self.language == "configured") != bool(self.languages):
            raise ValueError("languages are given exactly when language is 'configured'")
        return self


class WhisperArm(Record):
    provider: Literal["whisper.cpp"]
    binary: Text = "whisper-cli"
    model_file: Path
    model_sha256: Sha256
    model_url: Text
    language: Literal["matrix", "auto"]
    threads: int = Field(gt=0)
    gpu: bool
    timeout_seconds: float = Field(gt=0)

    @property
    def model_path(self) -> Path:
        return Path(os.path.expanduser(str(self.model_file)))


class FakeArm(Record):
    """A scripted fake returns ``outputs`` by script ID, the reference otherwise, and fails only ``failures``."""

    provider: Literal["fake"]
    model: Text
    language: Literal["matrix", "auto"]
    scripted: bool = False
    outputs: dict[Identifier, Text] = {}
    failures: tuple[Identifier, ...] = ()


class CorrectionArm(Record):
    """Rewrites ``source_arm``'s saved transcripts with the runtime catalog. It makes no recognizer call."""

    provider: Literal["correction"]
    source_arm: Identifier
    settings: CorrectionSettings


ArmConfig = Annotated[OpenAIArm | WhisperArm | FakeArm | CorrectionArm, Field(discriminator="provider")]


class AsrConfig(Record):
    arms: dict[Identifier, ArmConfig] = Field(min_length=1)
    max_calls: int = Field(gt=0)


class AnalysisConfig(Record):
    """Frozen with the dataset so the estimand cannot move after outputs are read."""

    seed: int
    draws: int = Field(gt=0)
    boundary_window: int = Field(ge=0)
    primary_arms: tuple[Identifier, Identifier]
    error_audit_size: int = Field(ge=0)
    word_scripts: dict[str, tuple[Text, ...]] = {}


class Contrast(Record):
    """One prespecified comparison: ``arm`` minus ``baseline`` on the same clips."""

    arm: Identifier
    baseline: Identifier
    primary: bool = True


class DecisionBudget(Record):
    """What an intervention must show before it is offered to users. Fractions are absolute differences."""

    min_accuracy_gain: float = Field(ge=0, le=1)
    max_unspoken_increase: float = Field(ge=0, le=1)
    max_added_p95_ms: float = Field(ge=0)


class BiasingConfig(Record):
    """Study 2 inputs that sit beside the runtime catalog.

    ``gold`` holds names the catalog does not know and is read only by the scorer.
    ``hints`` lists the catalog entities whose display names form the keyword list.
    """

    gold: Path
    hints: Path
    hint_limit: int = Field(gt=0)
    interleave_seed: int
    boundary_scripts: tuple[Text, ...] = ()
    useful_cer: float = Field(ge=0, le=1)
    contrasts: tuple[Contrast, ...] = Field(min_length=1)
    budget: DecisionBudget


class ExternalSource(Record):
    """Third-party or human audio imported through an existing case manifest."""

    manifest: Path
    source_type: Literal["human", "external"]
    locales: dict[str, Locale] = {}
    cloud_ineligible_licenses: tuple[Text, ...] = ()


class StudyConfig(Record):
    study: Identifier
    dataset: DatasetConfig
    tts: TtsConfig
    audit: AuditConfig
    asr: AsrConfig
    analysis: AnalysisConfig
    external: dict[Identifier, ExternalSource] = {}
    biasing: BiasingConfig | None = None

    @model_validator(mode="after")
    def _named_arms_exist(self) -> Self:
        contrasts = self.biasing.contrasts if self.biasing else ()
        named = {*self.analysis.primary_arms, *(name for pair in contrasts for name in (pair.arm, pair.baseline)),
                 *(arm.source_arm for arm in self.asr.arms.values() if isinstance(arm, CorrectionArm))}
        if named - set(self.asr.arms):
            raise ValueError(f"the configuration names unknown arms {sorted(named - set(self.asr.arms))}")
        return self

    @classmethod
    def load(cls, path: Path) -> Self:
        with path.open("rb") as source:
            return cls.model_validate(tomllib.load(source))

    def digest(self) -> str:
        return record_digest(self.row())

    def path(self, relative: Path) -> Path:
        return relative if relative.is_absolute() else ROOT / relative


def secret_settings() -> dict[str, str]:
    """Read secrets, preferring the repo's ignored ``.env`` over the shell. Values are never logged.

    A stale key exported in a shell profile would otherwise shadow the project key.
    """
    from dotenv import dotenv_values

    return {key: value for key, value in {**os.environ, **dotenv_values(ROOT / ".env")}.items() if value}
