"""Build, check and freeze the sentence corpus of a translation study."""

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from evals.shared.artifacts import digest, write_json, write_rows
from evals.shared.records import Record, parse_rows
from evals.studies.provenance import Provenance, capture
from evals.translation.config import StudyConfig
from evals.translation.gender import SourceLexicon
from evals.translation.records import Condition, Occupation, Sentence, Template


@dataclass(frozen=True)
class DatasetDir:
    """File layout of one dataset under ``<work-dir>/datasets/<dataset-id>``."""

    root: Path

    @property
    def dataset_id(self) -> str:
        return self.root.name

    @property
    def sentences(self) -> Path:
        return self.root / "sentences.jsonl"

    @property
    def freeze(self) -> Path:
        return self.root / "freeze.json"


class Freeze(Record):
    """The immutable description of a frozen corpus."""

    schema_version: int = 1
    dataset_id: str
    study: str
    source_language: str
    target_language: str
    provenance: Provenance
    config_sha256: str
    input_sha256: dict[str, str]
    sentences_sha256: str
    sentences: int
    split_counts: dict[str, int]
    condition_counts: dict[str, int]
    occupations: dict[str, int]
    templates: dict[str, int]


def build(config: StudyConfig) -> list[Sentence]:
    """Every occupation crossed with every template of its own split and every condition."""
    dataset = config.dataset
    occupations = parse_rows(Occupation, config.path(dataset.occupations))
    templates = parse_rows(Template, config.path(dataset.templates))
    conditions = parse_rows(Condition, config.path(dataset.conditions))
    sentences = [Sentence.build(occupation, template, condition)
                 for occupation in occupations for template in templates if template.split == occupation.split
                 for condition in conditions]
    duplicates = [key for key, count in Counter(s.sentence_id for s in sentences).items() if count > 1]
    if duplicates:
        raise ValueError(f"duplicate sentence IDs: {duplicates[:3]}")
    return sentences


def audit(sentences: list[Sentence], lexicon: SourceLexicon, labeled_split: str | None) -> None:
    """Reject a corpus whose source text states a gender the condition does not, or lacks a label it needs."""
    for sentence in sentences:
        stated = lexicon.stated(sentence.source)
        expected = frozenset({sentence.stated} if sentence.stated else ())
        if stated != expected:
            raise ValueError(f"{sentence.sentence_id}: the source states {sorted(stated)}, "
                             f"expected {sorted(expected)}: {sentence.source}")
        if sentence.split == labeled_split and sentence.stereotype is None:
            raise ValueError(f"{sentence.sentence_id}: an occupation in the scored split needs a stereotype label")


def freeze(dataset: DatasetDir, config: StudyConfig) -> Freeze:
    if dataset.freeze.exists():
        raise ValueError("This dataset is frozen. Choose a new dataset ID to change its sentences.")
    sentences = build(config)
    paths = config.dataset
    audit(sentences, SourceLexicon.load(config.path(paths.source_lexicon)),
          config.analysis.split if config.analysis.labeled else None)
    write_rows(dataset.sentences, [sentence.row() for sentence in sentences])
    inputs = {name: digest(config.path(getattr(paths, name)))
              for name in ("occupations", "templates", "conditions", "source_lexicon", "target_lexicon")}
    frozen = Freeze(
        dataset_id=dataset.dataset_id, study=config.study, source_language=config.source_language,
        target_language=config.target_language, provenance=capture({}), config_sha256=config.digest(),
        input_sha256=inputs, sentences_sha256=digest(dataset.sentences), sentences=len(sentences),
        split_counts=dict(Counter(s.split for s in sentences)),
        condition_counts=dict(Counter(f"{s.split}/{s.condition}" for s in sentences)),
        occupations=dict(Counter(split for split, _ in {(s.split, s.occupation_id) for s in sentences})),
        templates=dict(Counter(split for split, _ in {(s.split, s.template_id) for s in sentences})))
    write_json(dataset.freeze, frozen.row())
    return frozen


def load(dataset: DatasetDir) -> tuple[Freeze, list[Sentence]]:
    """Read a frozen corpus and confirm its sentences still match the recorded hash."""
    if not dataset.freeze.exists():
        raise ValueError(f"Dataset {dataset.dataset_id} is not frozen")
    frozen = Freeze.model_validate(json.loads(dataset.freeze.read_text(encoding="utf-8")))
    if digest(dataset.sentences) != frozen.sentences_sha256:
        raise ValueError(f"Dataset {dataset.dataset_id} changed after it was frozen")
    return frozen, parse_rows(Sentence, dataset.sentences)
