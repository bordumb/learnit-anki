"""The OpenAI text adapters share one model setting, and each sends it with every request."""
import json
from unittest.mock import AsyncMock

import pytest

from adapters.dictionary.openai_dictionary_adapter import OpenAIDictionaryAdapter
from adapters.grammar.openai_grammar_adapter import OpenAIGrammarAdapter
from adapters.openai_chat import DEFAULT_MODEL, DEFAULT_REASONING_EFFORT, ChatModel
from infrastructure.config.dependency_injection import ServiceContainer
from infrastructure.config.settings import Settings

TASKS = ("translation", "grammar", "dictionary")


def scripted(adapter, reply: dict) -> AsyncMock:
    """Replace the adapter's provider call with one that returns ``reply`` and records the request."""
    create = AsyncMock()
    create.return_value.choices = [AsyncMock(message=AsyncMock(content=json.dumps(reply)))]
    adapter.client.chat.completions.create = create
    return create


def test_a_blank_effort_is_not_sent():
    assert ChatModel().request_fields() == {"model": DEFAULT_MODEL, "reasoning_effort": DEFAULT_REASONING_EFFORT}
    for blank in (None, "", "  "):
        assert ChatModel("other-model", blank).request_fields() == {"model": "other-model"}


def test_the_default_model_is_current():
    """gpt-4o-mini is withdrawn by OpenAI on 14 January 2027 and must not come back as a default."""
    assert DEFAULT_MODEL == "gpt-6-luna" and DEFAULT_REASONING_EFFORT == "none"


def test_every_text_service_gets_its_model_from_settings(monkeypatch):
    for task in TASKS:
        monkeypatch.delenv(f"OPENAI_{task.upper()}_MODEL", raising=False)
        monkeypatch.delenv(f"OPENAI_{task.upper()}_REASONING_EFFORT", raising=False)
    default = ServiceContainer(Settings(_env_file=None, openai_api_key="test-key", translation_provider="openai"))
    chosen = ServiceContainer(Settings(_env_file=None, openai_api_key="test-key", translation_provider="openai",
                                       **{f"openai_{task}_model": f"{task}-model" for task in TASKS},
                                       **{f"openai_{task}_reasoning_effort": "" for task in TASKS}))
    for task in TASKS:
        assert getattr(default, f"{task}_service").chat == ChatModel()
        assert getattr(chosen, f"{task}_service").chat == ChatModel(f"{task}-model", None)


@pytest.mark.asyncio
async def test_grammar_requests_carry_the_model_fields():
    adapter = OpenAIGrammarAdapter("test-key")
    create = scripted(adapter, {"notes": [{"title": "Particle は", "explanation": "Marks the topic."}]})
    notes = await adapter.explain_grammar("医師は疲れた。", "ja")
    assert [note.title for note in notes] == ["Particle は"]
    request = create.call_args.kwargs
    assert (request["model"], request["reasoning_effort"]) == (DEFAULT_MODEL, DEFAULT_REASONING_EFFORT)


@pytest.mark.asyncio
async def test_dictionary_requests_carry_the_model_fields():
    adapter = OpenAIDictionaryAdapter("test-key", model="other-model", reasoning_effort=None)
    create = scripted(adapter, {"words": [{"text": "医師", "lemma": "医師", "pos": "noun", "definition": "doctor"}]})
    breakdown = await adapter.analyze_sentence("医師は疲れた。", "ja", "en")
    assert [word.text for word in breakdown.words] == ["医師"]
    assert create.call_args.kwargs["model"] == "other-model" and "reasoning_effort" not in create.call_args.kwargs
    create = scripted(adapter, {"lemma": "医師", "pos": "noun", "definition": "doctor"})
    assert (await adapter.lookup_word("医師", "ja", "en")).definition == "doctor"
    assert create.call_args.kwargs["model"] == "other-model"
