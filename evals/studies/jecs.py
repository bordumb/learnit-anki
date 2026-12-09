"""Build an external-cohort manifest from a local copy of the JECS corpus.

JECS audio may be used for research but not redistributed, so the archive stays
outside the repository and only a seeded sample is unpacked next to the manifest.

    uv run python -m evals.studies.jecs --archive output/speech/external/jecs/jecs_ver1.zip
"""

import argparse
import json
import random
import zipfile
from pathlib import Path

from evals.shared.artifacts import write_rows

SOURCE_URL = "https://sites.google.com/site/shinnosuketakamichi/research-topics/jecs_corpus"
LICENSE = "JECS research-only audio terms"
STYLE = "neutral"
# Variant suffix in the corpus -> the languages of its marked and unmarked text.
VARIANTS = {"CS": ("ja", "en"), "JA": ("ja", "ja"), "EN": ("en", "en")}


def transcripts(archive: zipfile.ZipFile, variant: str) -> dict[str, str]:
    text = archive.read(f"jecs_ver1/{STYLE}/transcripts_{variant.lower()}.txt").decode("utf-8")
    return dict(line.split(": ", 1) for line in text.splitlines() if line.strip())


def segments(marked: str, frame: str, emphasized: str, locales: dict[str, str]) -> list[dict]:
    """Asterisks delimit the emphasized span, which is the switched span in code-switched lines."""
    parts = [(frame, part) if index % 2 == 0 else (emphasized, part) for index, part in enumerate(marked.split("*"))]
    return [{"locale": locales[language], "text": part.strip()} for language, part in parts if part.strip()]


def build(archive_path: Path, sample: int, seed: int, locales: dict[str, str]) -> Path:
    root = archive_path.parent
    with zipfile.ZipFile(archive_path) as archive:
        text = {variant: transcripts(archive, variant) for variant in VARIANTS}
        sentences = sorted(key.split("_")[0] for key in text["CS"])
        rows = []
        for sentence in sorted(random.Random(seed).sample(sentences, sample)):
            for variant, (frame, emphasized) in VARIANTS.items():
                name = f"{sentence}_{variant}"
                media = f"jecs_ver1/{STYLE}/wav24kHz16bit/{name}.wav"
                archive.extract(media, root)
                parts = segments(text[variant][name], frame, emphasized, locales)
                rows.append({
                    "id": name.lower().replace("_", "-"), "kind": "audio", "media": media,
                    "reference": " ".join(part["text"] for part in parts), "language": frame,
                    "segments": parts, "group": "jecs", "family": sentence.lower(), "speaker": "jecs-speaker",
                    "category": f"jecs_{variant.lower()}", "source_url": SOURCE_URL, "license": LICENSE,
                })
    manifest = root / "cases.jsonl"
    write_rows(manifest, rows)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--sample", type=int, default=80, help="Sentences to draw; each has three variants.")
    parser.add_argument("--seed", type=int, default=20261209)
    parser.add_argument("--locale", action="append", default=[], metavar="LANGUAGE=LOCALE")
    args = parser.parse_args()
    locales = dict(item.split("=", 1) for item in args.locale) or {"ja": "ja-JP", "en": "en-US"}
    manifest = build(args.archive, args.sample, args.seed, locales)
    print(json.dumps({"manifest": str(manifest), "cases": sum(1 for _ in manifest.open(encoding="utf-8"))}))


if __name__ == "__main__":
    main()
