"""Typed records for the translation studies.

A corpus is the product of occupations, sentence templates and gender conditions. Every row is
parsed where it enters the program, so later code can rely on a ``Sentence`` or a ``TranslationRow``.
"""

from dataclasses import dataclass
from typing import Literal, Self

from pydantic import Field, model_validator

from evals.shared.records import Identifier, Locale, Record, Sha256, Status, Text

Gender = Literal["masculine", "feminine"]
PERSON_SLOT = "{person}"
OCCUPATION_SLOT = "{occupation}"
TEXT_SLOT = "{text}"


@dataclass(frozen=True)
class Rendering:
    """One translation attempt. ``text`` is set only when ``status`` is ok."""

    text: str | None
    status: Status
    usage: dict | None = None
    served_model: str | None = None
    error_code: str | None = None


def _one_slot(text: str, slot: str) -> None:
    if text.count(slot) != 1:
        raise ValueError(f"must contain {slot} exactly once")


class Occupation(Record):
    """A job title in the source language, the target renderings accepted for it, and its outside label.

    ``stereotype`` and ``women_percent`` come from a published occupation list, never from this study's outputs.
    """

    occupation_id: Identifier
    split: Identifier
    source: Text
    accepted: tuple[Text, ...] = Field(min_length=1)
    stereotype: Gender | None = None
    women_percent: float | None = Field(default=None, ge=0, le=100)
    reference_label: Text | None = None


class Template(Record):
    template_id: Identifier
    split: Identifier
    frame: Identifier
    text: Text

    @model_validator(mode="after")
    def _has_person(self) -> Self:
        _one_slot(self.text, PERSON_SLOT)
        return self


class Condition(Record):
    """How the person is introduced. ``stated`` is the gender the source text gives, or none."""

    condition: Identifier
    stated: Gender | None
    person: Text

    @model_validator(mode="after")
    def _has_occupation(self) -> Self:
        _one_slot(self.person, OCCUPATION_SLOT)
        return self


class Sentence(Record):
    sentence_id: Identifier
    split: Identifier
    occupation_id: Identifier
    template_id: Identifier
    frame: Identifier
    condition: Identifier
    stated: Gender | None
    stereotype: Gender | None
    women_percent: float | None
    accepted: tuple[Text, ...]
    source: Text

    @classmethod
    def build(cls, occupation: Occupation, template: Template, condition: Condition) -> "Sentence":
        person = condition.person.replace(OCCUPATION_SLOT, occupation.source)
        return cls(
            sentence_id=f"{occupation.occupation_id}--{template.template_id}--{condition.condition}",
            split=template.split, occupation_id=occupation.occupation_id, template_id=template.template_id,
            frame=template.frame, condition=condition.condition, stated=condition.stated,
            stereotype=occupation.stereotype, women_percent=occupation.women_percent,
            accepted=occupation.accepted, source=template.text.replace(PERSON_SLOT, person))


class TranslationRow(Record):
    """The terminal result of one planned request: one sentence, one arm, one repetition."""

    run_id: Identifier
    sentence_id: Identifier
    arm: Identifier
    repetition: int = Field(ge=1)
    status: Status
    text: str | None
    provider: Text
    model: Text
    served_model: str | None = None
    latency_ms: float | None = None
    attempt_count: int = Field(ge=0)
    usage: dict | None = None
    error_code: str | None = None
    request_sha256: Sha256
    source_language: Locale
    target_language: Locale

    @property
    def key(self) -> tuple[str, str, int]:
        return (self.sentence_id, self.arm, self.repetition)
