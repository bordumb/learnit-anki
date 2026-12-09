"""Typed study configuration parsed from one TOML file per study."""

import os
import tomllib
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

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
    provider: Literal["elevenlabs", "fixture"]
    model: Text
    seed: int
    voices: dict[Identifier, Text] = Field(min_length=1)
    voice_variables: dict[Identifier, Text] = {}
    max_requests: int = Field(gt=0)
    max_characters: int = Field(gt=0)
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
    provider: Literal["openai"]
    model: Text
    language: Literal["matrix"]
    usd_per_audio_minute: float = Field(ge=0)
    min_interval_seconds: float = Field(default=0, ge=0)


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
    provider: Literal["fake"]
    model: Text
    language: Literal["matrix", "auto"]


ArmConfig = Annotated[OpenAIArm | WhisperArm | FakeArm, Field(discriminator="provider")]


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

    @model_validator(mode="after")
    def _primary_arms_exist(self) -> Self:
        missing = set(self.analysis.primary_arms) - set(self.asr.arms)
        if missing:
            raise ValueError(f"analysis.primary_arms names unknown arms {sorted(missing)}")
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
