from dataclasses import dataclass
from pathlib import Path
from typing import Self

from openai import AsyncOpenAI

# Models that take a list of candidate languages and a keyword list.
MULTILINGUAL_MODELS = frozenset({"gpt-transcribe"})
FORBIDDEN_IN_KEYWORD = frozenset("<>\r\n")


@dataclass(frozen=True)
class TranscriptionHints:
    """Explicit request hints. With no languages the field is left out and the model detects the language."""

    languages: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()

    def __post_init__(self):
        if any(not keyword.strip() or FORBIDDEN_IN_KEYWORD & set(keyword) for keyword in self.keywords):
            raise ValueError("a keyword must be one non-empty line without angle brackets")


@dataclass(frozen=True)
class Vocabulary:
    """Opt-in names to favor, and any languages they are written in besides the clip's own."""

    keywords: tuple[str, ...]
    languages: tuple[str, ...] = ()

    @classmethod
    def load(cls, path: Path, languages: tuple[str, ...] = ()) -> Self:
        """One name per line. Blank lines and lines starting with ``#`` are skipped; repeats are dropped."""
        lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
        names = tuple(dict.fromkeys(line for line in lines if line and not line.startswith("#")))
        if not names:
            raise ValueError(f"{path} lists no names")
        return cls(names, languages)

    def hints(self, language: str) -> TranscriptionHints:
        return TranscriptionHints(tuple(dict.fromkeys((language, *self.languages))), self.keywords)


class OpenAISpeechTranscriber:
    """Transcribe an audio clip into its source language."""

    def __init__(self, api_key: str, model: str, vocabulary: Vocabulary | None = None):
        self.api_key = api_key
        self.model = model
        self.vocabulary = vocabulary

    def request_fields(self, hints: TranscriptionHints) -> dict:
        """The hint fields this model accepts. GPT-Transcribe takes lists, older models one language."""
        if self.model in MULTILINGUAL_MODELS:
            return {**({"languages": list(hints.languages)} if hints.languages else {}),
                    **({"keywords": list(hints.keywords)} if hints.keywords else {})}
        if len(hints.languages) > 1 or hints.keywords:
            raise ValueError(f"{self.model} accepts one language hint and no keywords")
        return {"language": hints.languages[0]} if hints.languages else {}

    async def request(self, media: Path, hints: TranscriptionHints):
        """Send one transcription request and return the provider's response object."""
        fields = self.request_fields(hints)
        async with AsyncOpenAI(api_key=self.api_key, timeout=90) as client:
            with media.open("rb") as audio:
                return await client.audio.transcriptions.create(model=self.model, file=audio, extra_body=fields)

    async def transcribe(self, media: Path, language: str, hints: TranscriptionHints | None = None) -> str:
        """Hint one language by default, plus a configured vocabulary. Explicit ``hints`` replace both."""
        default = self.vocabulary.hints(language) if self.vocabulary else TranscriptionHints(languages=(language,))
        result = await self.request(media, hints or default)
        return result.text
