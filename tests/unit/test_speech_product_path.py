"""The headless product-path check starts a command the way the app does and reads its draft the same way."""
import sys

import pytest

from evals.asr.product_path import VOCABULARY_LANGUAGES, VOCABULARY_PATH, Vocabulary, app_command, draft_text, run_blocks

# A stand-in for the app's command: it prints a log line, then the draft, which names the vocabulary it was given.
STAND_IN = [sys.executable, "-c", "import json, os; print('starting'); "
            f"print(json.dumps({{'text': os.environ.get('{VOCABULARY_PATH}', 'none') + '|' "
            f"+ os.environ.get('{VOCABULARY_LANGUAGES}', 'none')}}))"]


def test_the_command_is_the_one_the_app_builds(tmp_path):
    command = app_command(tmp_path / "clip.wav", "ja")
    assert command[1].endswith("infrastructure/cli/main.py")
    assert command[2:] == ["transcribe", "--language", "ja", "--", str(tmp_path / "clip.wav")]


def test_the_draft_is_the_last_json_line_with_text():
    assert draft_text('log line\n{"other": 1}\n{"text": "松任谷由実を流して。"}\n') == "松任谷由実を流して。"
    with pytest.raises(ValueError):
        draft_text("no draft here")


def test_blocks_switch_the_vocabulary_through_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv(VOCABULARY_PATH, "left-over")  # a setting in the caller's shell must not reach an "off" run
    drafts = run_blocks(STAND_IN, Vocabulary(tmp_path / "names.txt", ("en",)), ["off", "on"], repetitions=2)
    assert [(d.block, d.repetition, d.vocabulary, d.status) for d in drafts] == [
        (1, 1, False, "ok"), (1, 2, False, "ok"), (2, 1, True, "ok"), (2, 2, True, "ok")]
    assert [d.draft for d in drafts] == ["none|none"] * 2 + [f"{tmp_path / 'names.txt'}|en"] * 2


def test_a_failed_command_is_recorded_and_not_raised(tmp_path):
    (draft,) = run_blocks([sys.executable, "-c", "raise SystemExit(3)"], Vocabulary(tmp_path / "names.txt"), ["off"], 1)
    assert (draft.status, draft.error, draft.draft) == ("failed", "exit 3", "")
