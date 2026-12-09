from unittest.mock import AsyncMock

import httpx
import openai
import pytest

from adapters.translation.openai_adapter import OpenAITranslationAdapter
from core.domain.interfaces import TranslationError
from evals.studies.config import ROOT
from evals.translation.config import StudyConfig
from infrastructure.config.dependency_injection import ServiceContainer
from infrastructure.config.settings import Settings


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "code", "message"), [
    (401, "invalid_api_key", "OPENAI_API_KEY"),
    (429, "insufficient_quota", "billing and API credits"),
    (429, "rate_limit_exceeded", "rate limit"),
])
async def test_openai_translation_reports_actionable_error_without_provider_body(status, code, message):
    adapter = OpenAITranslationAdapter("test-key")
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    response = httpx.Response(status, request=request)
    error = openai.APIStatusError("private provider diagnostic", response=response, body={"code": code})
    adapter.client.chat.completions.create = AsyncMock(side_effect=error)
    async with adapter.client:
        with pytest.raises(TranslationError, match=message) as failure:
            await adapter.translate("次の駅で乗り換えます。", "ja", "en")
    assert "private provider diagnostic" not in str(failure.value)


@pytest.mark.asyncio
async def test_openai_translation_surfaces_connection_error():
    adapter = OpenAITranslationAdapter("test-key")
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    adapter.client.chat.completions.create = AsyncMock(side_effect=openai.APIConnectionError(request=request))
    async with adapter.client:
        with pytest.raises(TranslationError, match="Could not reach OpenAI"):
            await adapter.translate("次の駅で乗り換えます。", "ja", "en")


def test_the_documented_guidance_setting_reaches_the_request_and_is_off_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("TRANSLATION_GUIDANCE", raising=False)
    plain = ServiceContainer(Settings(_env_file=None, openai_api_key="test-key", translation_provider="openai"))
    assert plain.translation_service.guidance is None
    example = next(line for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
                   if line.startswith("# TRANSLATION_GUIDANCE="))
    env = tmp_path / ".env"
    env.write_text(example.removeprefix("# ") + "\n", encoding="utf-8")
    guided = ServiceContainer(Settings(_env_file=env, openai_api_key="test-key", translation_provider="openai"))
    studied = StudyConfig.load(ROOT / "evals/translation/gender.toml").guidance["neutral"]
    assert guided.translation_service.guidance == studied
    assert studied in guided.translation_service.prompt("医師は疲れたと言った。", "ja", "en")


@pytest.mark.asyncio
@pytest.mark.parametrize(("effort", "sent"), [(None, {}), ("none", {"reasoning_effort": "none"})])
async def test_the_request_fits_old_and_reasoning_models(effort, sent):
    """Reasoning models reject ``max_tokens``; older models reject an effort setting they were not asked for."""
    adapter = OpenAITranslationAdapter("test-key", model="any-model", reasoning_effort=effort)
    reply = AsyncMock()
    reply.return_value.choices = [AsyncMock(finish_reason="stop", message=AsyncMock(content="The doctor is tired."))]
    adapter.client.chat.completions.create = reply
    await adapter.translate("医師は疲れた。", "ja", "en")
    request = reply.call_args.kwargs
    assert "max_tokens" not in request and request["max_completion_tokens"] > 0
    assert {key: value for key, value in request.items() if key == "reasoning_effort"} == sent


def test_the_translation_model_and_effort_settings_reach_the_adapter(monkeypatch):
    for name in ("OPENAI_TRANSLATION_MODEL", "OPENAI_TRANSLATION_REASONING_EFFORT"):
        monkeypatch.delenv(name, raising=False)
    default = ServiceContainer(Settings(_env_file=None, openai_api_key="test-key", translation_provider="openai"))
    assert (default.translation_service.model, default.translation_service.reasoning_effort) == ("gpt-6-luna", "none")
    # A model that rejects a reasoning effort is configured with an empty one, and the field is then left out.
    other = ServiceContainer(Settings(_env_file=None, openai_api_key="test-key", translation_provider="openai",
                                      openai_translation_model="other-model", openai_translation_reasoning_effort=""))
    assert (other.translation_service.model, other.translation_service.reasoning_effort) == ("other-model", None)
