"""The command-line translators: reply parsing, and one call through a stand-in executable."""

import json
import stat
import sys

import pytest

from adapters.translation.openai_adapter import translation_prompt
from evals.studies.config import ROOT
from evals.translation import headless
from evals.translation.config import StudyConfig
from evals.translation.headless import ClaudeCli, CodexCli, HeadlessTranslator


def test_a_claude_reply_gives_text_usage_and_the_model_that_answered(tmp_path):
    output = json.dumps({"is_error": False, "result": "The doctor said they were tired.",
                         "usage": {"input_tokens": 200, "cache_read_input_tokens": 9, "output_tokens": 12},
                         "modelUsage": {"claude-haiku-5-5": {}}})
    reply = ClaudeCli().read(output, tmp_path / "unused")
    assert reply.text == "The doctor said they were tired."
    assert reply.usage == {"prompt_tokens": 209, "completion_tokens": 12}
    assert reply.served_model == "claude-haiku-5-5"
    with pytest.raises(ValueError, match="API Error"):
        ClaudeCli().read(json.dumps({"is_error": True, "result": "API Error: 400"}), tmp_path / "unused")


def test_a_codex_reply_is_read_from_the_reply_file_and_a_missing_one_is_an_error(tmp_path):
    log = "model: gpt-6-luna\nprovider: openai\ntokens used\n8,968\nThe doctor said they were tired.\n"
    with pytest.raises(ValueError, match="Unsupported value"):
        CodexCli().read('ERROR: {"message":"Unsupported value: minimal"}\n', tmp_path / "reply.txt")
    (tmp_path / "reply.txt").write_text("The doctor said they were tired.", encoding="utf-8")
    reply = CodexCli().read(log, tmp_path / "reply.txt")
    assert (reply.text, reply.usage, reply.served_model) == ("The doctor said they were tired.",
                                                             {"total_tokens": 8968}, "gpt-6-luna")


@pytest.mark.asyncio
async def test_a_headless_call_sends_the_app_prompt_and_no_api_key(tmp_path, monkeypatch):
    """A stand-in executable echoes what it was given, in the shape of a Claude reply."""
    stand_in = tmp_path / "agent"
    stand_in.write_text(f"""#!{sys.executable}
import json, os, sys
if "--version" in sys.argv:
    print("stand-in 1.0"); sys.exit()
keys = sorted(name for name in os.environ if name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"))
print(json.dumps({{"is_error": False, "result": json.dumps({{"prompt": sys.stdin.read(), "keys": keys, "argv": sys.argv[1:]}}),
                  "usage": {{"input_tokens": 5, "output_tokens": 2}}, "modelUsage": {{"stand-in-model": {{}}}}}}))
""", encoding="utf-8")
    stand_in.chmod(stand_in.stat().st_mode | stat.S_IEXEC)

    class StandIn(ClaudeCli):
        executable = str(stand_in)

    monkeypatch.setitem(headless.CLIS, "claude", StandIn)
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-reach-the-agent")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-reach-the-agent")
    translator = HeadlessTranslator("claude", "some-model", "Use they.", None)
    rendering = await translator.translate("医師は疲れた。", "ja", "en")
    seen = json.loads(rendering.text)
    assert rendering.status == "ok" and rendering.served_model == "stand-in-model"
    assert seen["prompt"] == translation_prompt("医師は疲れた。", "ja", "en", "Use they.")
    assert seen["keys"] == [] and "some-model" in seen["argv"] and "--effort" not in seen["argv"]
    settings = translator.settings("ja", "en")
    assert settings["cli_version"] == "stand-in 1.0" and "{model}" in settings["command"]


def test_the_headless_studies_reuse_the_frozen_corpus_guidance_and_budget():
    frozen = StudyConfig.load(ROOT / "evals/translation/gender.toml")
    providers = set()
    for name in ("gender-headless.toml", "gender-codex-check.toml"):
        config = StudyConfig.load(ROOT / "evals/translation" / name)
        providers |= {arm.provider for arm in config.arms.values()}
        assert (config.dataset, config.guidance, config.decision) == (frozen.dataset, frozen.guidance, frozen.decision)
    assert providers == {"openai", "codex", "claude"}
