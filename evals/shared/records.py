"""Typed records shared by the speech packages.

Rows are parsed into these frozen models where they enter the program. Code past
that boundary receives a ``Script`` or a ``Case`` and can rely on its invariants.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from evals.shared.artifacts import read_rows, record_digest

SCHEMA_VERSION = 2


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must contain text")
    return value


Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]
Locale = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Text = Annotated[str, AfterValidator(_not_blank)]
SourceType = Literal["whole", "stitched", "human", "external"]
Decision = Literal["pending", "accept", "exclude"]
Status = Literal["ok", "empty", "timeout", "provider_error", "invalid_input", "ineligible"]


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    def row(self) -> dict:
        return self.model_dump(mode="json")


def parse_rows[R: Record](model: type[R], path: Path) -> list[R]:
    """Parse a JSONL file, naming the file and line of the first invalid row."""
    parsed = []
    for number, row in enumerate(read_rows(path), 1):
        try:
            parsed.append(model.model_validate(row))
        except ValidationError as error:
            first = error.errors()[0]
            where = ".".join(str(part) for part in first["loc"])
            raise ValueError(f"{path}:{number}: {where}: {first['msg']}") from error
    return parsed


def base_language(locale: str) -> str:
    return locale.split("-", 1)[0].lower()


class Segment(Record):
    """A contiguous span in one language.

    ``loanword`` marks a span borrowed from another language that is meant to be
    spoken in this segment's own phonology, so its script alone signals no switch.
    """

    locale: Locale
    text: Text
    synthesis_text: Text | None = None
    entity_id: Identifier | None = None
    loanword: bool = False

    @property
    def language(self) -> str:
        return base_language(self.locale)

    @property
    def spoken(self) -> str:
        return self.synthesis_text or self.text


class Script(Record):
    script_id: Identifier
    family_id: Identifier
    split: Identifier
    scenario: Identifier
    matrix_locale: Locale
    segments: tuple[Segment, ...] = Field(min_length=1)
    reference: Text
    synthesis_text: Text | None = None
    expected_entity_ids: tuple[Identifier, ...] = ()

    @model_validator(mode="after")
    def _entities_match_segments(self) -> Self:
        labeled = {segment.entity_id for segment in self.segments if segment.entity_id}
        if labeled != set(self.expected_entity_ids):
            raise ValueError("expected_entity_ids must equal the entity IDs labeled on segments")
        return self

    @property
    def languages(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(segment.language for segment in self.segments))

    @property
    def language_set(self) -> str:
        return "mixed" if len(self.languages) > 1 else f"mono-{self.languages[0]}"

    @property
    def switch_count(self) -> int:
        return sum(a.language != b.language for a, b in zip(self.segments, self.segments[1:]))

    @property
    def spoken(self) -> str:
        return self.synthesis_text or self.reference


class Entity(Record):
    entity_id: Identifier
    entity_type: Identifier
    display_name: Text
    aliases: tuple[Text, ...] = Field(min_length=1)
    readings: dict[Locale, Text] = {}
    stratum: Identifier | None = None
    source: Text | None = None


@dataclass(frozen=True)
class ScriptSet:
    """Scripts whose IDs are unique and whose families and entities stay inside one split."""

    scripts: tuple[Script, ...]

    @classmethod
    def parse(cls, scripts: list[Script]) -> Self:
        seen: set[str] = set()
        owners: dict[tuple[str, str], str] = {}
        for script in scripts:
            if script.script_id in seen:
                raise ValueError(f"Duplicate script ID {script.script_id}")
            seen.add(script.script_id)
            keys = [("family", script.family_id), *(("entity", e) for e in script.expected_entity_ids)]
            for key in keys:
                if owners.setdefault(key, script.split) != script.split:
                    raise ValueError(f"{key[0]} {key[1]!r} crosses dataset splits")
        return cls(tuple(scripts))

    @classmethod
    def load(cls, path: Path) -> Self:
        return cls.parse(parse_rows(Script, path))

    def select(self, split: str, script_ids: list[str] | None = None) -> tuple[Script, ...]:
        chosen = tuple(s for s in self.scripts if s.split == split and (not script_ids or s.script_id in script_ids))
        unknown = set(script_ids or ()) - {script.script_id for script in chosen}
        if not chosen or unknown:
            raise ValueError(f"No scripts in split {split!r}" + (f" named {sorted(unknown)}" if unknown else ""))
        return chosen

    def digest(self) -> str:
        return record_digest([script.row() for script in self.scripts])


@dataclass(frozen=True)
class Catalog:
    """Entities with unique IDs. Lookups by alias live in the ASR scorer."""

    entities: tuple[Entity, ...]

    @classmethod
    def load(cls, path: Path) -> Self:
        entities = parse_rows(Entity, path)
        ids = [entity.entity_id for entity in entities]
        if len(set(ids)) != len(ids):
            raise ValueError(f"Duplicate entity ID in {path}")
        return cls(tuple(entities))

    def merged(self, other: "Catalog") -> "Catalog":
        """Both catalogs as one. An entity ID may live in only one of them."""
        shared = {e.entity_id for e in self.entities} & {e.entity_id for e in other.entities}
        if shared:
            raise ValueError(f"Entity IDs appear in both catalogs: {sorted(shared)}")
        return Catalog((*self.entities, *other.entities))

    def require(self, scripts: ScriptSet) -> None:
        known = {entity.entity_id for entity in self.entities}
        for script in scripts.scripts:
            missing = set(script.expected_entity_ids) - known
            if missing:
                raise ValueError(f"{script.script_id} names entities missing from the catalog: {sorted(missing)}")

    def digest(self) -> str:
        return record_digest([entity.row() for entity in self.entities])


class Span(Record):
    """One rendered segment inside a clip, in integer samples."""

    start_sample: int = Field(ge=0)
    end_sample: int = Field(ge=0)
    language: str | None
    request_hash: Sha256 | None = None
    trimmed_start: int = Field(default=0, ge=0)
    trimmed_end: int = Field(default=0, ge=0)


class Case(Record):
    """One audio asset in a prepared or frozen manifest.

    The first block stays compatible with ``evals.transcription.load_cases``.
    """

    id: Identifier
    kind: Literal["audio"] = "audio"
    media: Text
    reference: Text
    language: Text
    suite: Literal["smoke", "passages"]
    category: Text
    group: Text
    source_url: Text
    license: Text
    sha256: Sha256

    schema_version: int = SCHEMA_VERSION
    intended_reference: Text
    script_id: Identifier
    family_id: Identifier
    split: Identifier
    source_type: SourceType
    speaker_or_voice_id: Text
    matrix_locale: Locale
    locales: tuple[Locale, ...] = Field(min_length=1)
    language_set: Text
    segments: tuple[Segment, ...] = ()
    expected_entity_ids: tuple[Identifier, ...] = ()
    duration_ms: float = Field(gt=0)
    spans: tuple[Span, ...] = ()
    provider: Text
    audio_eligible_for_cloud: bool
    audit_id: Identifier
    audit_flags: tuple[str, ...] = ()
    audit_verified: bool | None = None

    @property
    def pair_key(self) -> tuple[str, str]:
        """Renders of one script by one voice share this key across source types."""
        return self.script_id, self.speaker_or_voice_id


class Prediction(Record):
    """The terminal result for one planned ``(case, arm)``."""

    run_id: Identifier
    id: Identifier
    arm: Identifier
    model: Text
    provider: Text
    input_sha256: Sha256
    config_sha256: Sha256
    prediction: str | None
    status: Status
    attempt_count: int = Field(ge=0)
    latency_seconds: float | None = None
    preprocess_seconds: float | None = None
    end_to_end_seconds: float | None = None
    audio_duration_ms: float | None = None
    error_code: str | None = None
    request_id: str | None = None
    usage: dict | None = None
    language_hint: str | None = None
    cold: bool = False
    detected_language: str | None = None
    detected_language_probability: float | None = None
    engine_timings_ms: dict[str, float] | None = None
    prediction_sha256: Sha256 | None = None

    @model_validator(mode="after")
    def _text_only_when_returned(self) -> Self:
        if (self.prediction is not None) != (self.status in ("ok", "empty")):
            raise ValueError("only ok and empty results carry a prediction")
        return self

    @property
    def key(self) -> tuple[str, str]:
        return self.id, self.arm
