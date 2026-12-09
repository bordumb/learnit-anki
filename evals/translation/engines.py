"""Translators under test. They drive the adapter the app itself uses, so a study measures the product path.

The command-line translators in ``headless.py`` are the exception and say so in their settings.
"""

from contextvars import ContextVar
from typing import Protocol

import openai

from adapters.translation.deepl_adapter import DeepLTranslationAdapter
from adapters.translation.openai_adapter import OpenAITranslationAdapter
from core.domain.interfaces import TranslationError
from evals.shared.records import Status
from evals.translation.config import ArmConfig, StudyConfig
from evals.translation.headless import HeadlessTranslator
from evals.translation.records import TEXT_SLOT, Rendering


class Translator(Protocol):
    provider: str
    model: str

    def settings(self, source: str, target: str) -> dict: ...
    async def translate(self, text: str, source: str, target: str) -> Rendering: ...


class OpenAITranslator:
    """The app's OpenAI translation adapter, with the provider response observed for usage and served model."""

    provider = "openai"

    def __init__(self, api_key: str, model: str, guidance: str | None, reasoning_effort: str | None = None):
        self.model = model
        self.adapter = OpenAITranslationAdapter(api_key, model, guidance, reasoning_effort)
        self._seen: ContextVar[dict | None] = ContextVar("seen", default=None)
        create = self.adapter.client.chat.completions.create

        async def observed(**request):
            response = await create(**request)
            holder = self._seen.get()
            if holder is not None:
                holder["response"] = response
            return response

        self.adapter.client.chat.completions.create = observed

    def settings(self, source: str, target: str) -> dict:
        effort = {"reasoning_effort": self.adapter.reasoning_effort} if self.adapter.reasoning_effort else {}
        return {"provider": self.provider, "model": self.model, "guidance": self.adapter.guidance, **effort,
                "adapter": type(self.adapter).__name__, "prompt": self.adapter.prompt(TEXT_SLOT, source, target)}

    async def translate(self, text: str, source: str, target: str) -> Rendering:
        holder: dict = {}
        token = self._seen.set(holder)
        try:
            translation = await self.adapter.translate(text, source, target)
        except TranslationError as error:
            return self._failure(error.__cause__, holder.get("response"))
        finally:
            self._seen.reset(token)
        response = holder["response"]
        usage = {"prompt_tokens": response.usage.prompt_tokens,
                 "completion_tokens": response.usage.completion_tokens} if response.usage else None
        return Rendering(translation.text, "ok", usage, response.model)

    @staticmethod
    def _failure(cause: BaseException | None, response) -> Rendering:
        if cause is None:  # The provider answered, but with nothing usable.
            reason = response.choices[0].finish_reason if response is not None and response.choices else "no_choice"
            return Rendering(None, "empty", served_model=getattr(response, "model", None), error_code=f"finish:{reason}")
        status: Status = "timeout" if isinstance(cause, openai.APITimeoutError) else "provider_error"
        code = getattr(cause, "status_code", None)
        return Rendering(None, status, error_code=type(cause).__name__ + (f":{code}" if code else ""))


class DeepLTranslator:
    """The app's DeepL adapter. It reports any failure as no translation, so the error carries no code."""

    provider = "deepl"
    model = "deepl-v2"

    def __init__(self, api_key: str):
        self.adapter = DeepLTranslationAdapter(api_key)

    def settings(self, source: str, target: str) -> dict:
        return {"provider": self.provider, "model": self.model, "adapter": type(self.adapter).__name__,
                "endpoint": self.adapter.base_url}

    async def translate(self, text: str, source: str, target: str) -> Rendering:
        translation = await self.adapter.translate(text, source, target)
        if translation is None or not translation.text.strip():
            return Rendering(None, "provider_error", error_code="no_translation")
        return Rendering(translation.text.strip(), "ok", {"characters": len(text)}, self.model)


class FixtureTranslator:
    """Scripted output for offline wiring checks. A source text with no script fails like a provider error."""

    provider = "fixture"

    def __init__(self, model: str, outputs: dict[str, str]):
        self.model = model
        self.outputs = outputs

    def settings(self, source: str, target: str) -> dict:
        return {"provider": self.provider, "model": self.model, "scripted": len(self.outputs)}

    async def translate(self, text: str, source: str, target: str) -> Rendering:
        if text not in self.outputs:
            return Rendering(None, "provider_error", error_code="unscripted")
        return Rendering(self.outputs[text], "ok", {"characters": len(text)}, self.model)


def build(name: str, arm: ArmConfig, config: StudyConfig, secrets: dict[str, str]) -> Translator:
    """Construct the translator for one arm. Keys come from the caller and are never logged."""
    if arm.provider == "fixture":
        return FixtureTranslator(arm.model or f"scripted-{name}", arm.outputs)
    guidance = config.guidance[arm.guidance] if arm.guidance else None
    if arm.provider in ("codex", "claude"):
        return HeadlessTranslator(arm.provider, arm.model, guidance, arm.reasoning_effort)
    variable = {"openai": "OPENAI_API_KEY", "deepl": "DEEPL_API_KEY"}[arm.provider]
    if not secrets.get(variable):
        raise ValueError(f"Set {variable} in the local .env before running the {name} arm")
    if arm.provider == "deepl":
        return DeepLTranslator(secrets[variable])
    return OpenAITranslator(secrets[variable], arm.model, guidance, arm.reasoning_effort)
