"""Translators that reach a model through its vendor's command-line agent, on a subscription and with no API key.

The request text is the app's own translation prompt. Everything else differs from the product path: the
command-line agent adds instructions of its own, fixes the sampling settings, and takes seconds to start. An arm
run this way measures the model inside that agent, which is why its settings record the exact command.
"""

import asyncio
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Protocol

from adapters.translation.openai_adapter import translation_prompt, translation_text
from evals.translation.records import TEXT_SLOT, Rendering

# A key in the environment would move the call from the subscription to metered API billing, and the
# session markers would make a command-line agent refuse to start inside another agent's shell.
WITHHELD = ("OPENAI_API_KEY", "OPENAI_KEY", "OPENAI_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL",
            "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")
MODEL_SLOT, EFFORT_SLOT, FOLDER_SLOT, REPLY_SLOT = "{model}", "{effort}", "{folder}", "{reply}"


@dataclass(frozen=True)
class Reply:
    text: str
    usage: dict
    served_model: str | None


class Cli(Protocol):
    """One vendor's agent command. ``command`` is a template; the slots are filled for each call."""

    executable: ClassVar[str]
    command: ClassVar[tuple[str, ...]]
    effort: ClassVar[tuple[str, ...]]

    def read(self, output: str, reply: Path) -> Reply: ...


class CodexCli:
    """OpenAI's Codex agent in its non-interactive mode, sandboxed read-only in an empty folder."""

    executable = "codex"
    command = ("exec", "-m", MODEL_SLOT, "-s", "read-only", "--skip-git-repo-check", "--ephemeral",
               "-C", FOLDER_SLOT, "-o", REPLY_SLOT, "-")
    effort = ("-c", f'model_reasoning_effort="{EFFORT_SLOT}"')

    def read(self, output: str, reply: Path) -> Reply:
        if not reply.exists():
            raise ValueError(_first_error(output))
        used = re.search(r"tokens used\s*\n\s*([\d,]+)", output)
        model = re.search(r"^model: (\S+)", output, re.MULTILINE)
        return Reply(reply.read_text(encoding="utf-8"), {"total_tokens": int(used[1].replace(",", ""))} if used else {},
                     model[1] if model else None)


class ClaudeCli:
    """Anthropic's Claude Code in print mode, with its tools, settings and skills switched off.

    Print mode needs a system prompt and rejects an empty one, so it gets a single full stop.
    """

    executable = "claude"
    command = ("-p", "--model", MODEL_SLOT, "--output-format", "json", "--system-prompt", ".", "--tools", "",
               "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence")
    effort = ("--effort", EFFORT_SLOT)

    def read(self, output: str, reply: Path) -> Reply:
        result = json.loads(output)
        if result.get("is_error"):
            raise ValueError(str(result.get("result"))[:200])
        usage = result.get("usage") or {}
        sent = sum(usage.get(name, 0) for name in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        served = sorted(result.get("modelUsage") or {})
        return Reply(str(result.get("result") or ""), {"prompt_tokens": sent, "completion_tokens": usage.get("output_tokens", 0)},
                     ",".join(served) or None)


CLIS: dict[str, type[Cli]] = {"codex": CodexCli, "claude": ClaudeCli}


def _first_error(output: str) -> str:
    return next((line.strip()[:200] for line in output.splitlines() if "error" in line.casefold()), "no reply")


class HeadlessTranslator:
    """Sends the app's translation prompt to a model through a command-line agent."""

    def __init__(self, provider: str, model: str, guidance: str | None, reasoning_effort: str | None,
                 timeout_seconds: float = 180.0):
        self.provider = provider
        self.model = model
        self.guidance = (guidance or "").strip() or None
        self.reasoning_effort = reasoning_effort
        self.timeout_seconds = timeout_seconds
        self.cli = CLIS[provider]()
        self.version = subprocess.run([self.cli.executable, "--version"], capture_output=True, text=True,
                                      check=True, env=self._environment()).stdout.strip()

    @staticmethod
    def _environment() -> dict[str, str]:
        return {name: value for name, value in os.environ.items() if name not in WITHHELD}

    def _template(self) -> list[str]:
        return [self.cli.executable, *self.cli.command, *(self.cli.effort if self.reasoning_effort else ())]

    def settings(self, source: str, target: str) -> dict:
        effort = {"reasoning_effort": self.reasoning_effort} if self.reasoning_effort else {}
        return {"provider": self.provider, "model": self.model, "guidance": self.guidance, **effort,
                "adapter": type(self.cli).__name__, "cli_version": self.version, "command": self._template(),
                "prompt": translation_prompt(TEXT_SLOT, source, target, self.guidance)}

    async def translate(self, text: str, source: str, target: str) -> Rendering:
        with tempfile.TemporaryDirectory(prefix="headless-") as folder:
            reply = Path(folder) / "reply.txt"
            slots = {MODEL_SLOT: self.model, EFFORT_SLOT: self.reasoning_effort or "", FOLDER_SLOT: folder,
                     REPLY_SLOT: str(reply)}
            command = [_fill(part, slots) for part in self._template()]
            process = await asyncio.create_subprocess_exec(
                *command, cwd=folder, env=self._environment(), stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            prompt = translation_prompt(text, source, target, self.guidance)
            try:
                output, _ = await asyncio.wait_for(process.communicate(prompt.encode("utf-8")), self.timeout_seconds)
            except TimeoutError:
                process.kill()
                await process.wait()
                return Rendering(None, "timeout", error_code="cli_timeout")
            try:
                answer = self.cli.read(output.decode("utf-8", errors="replace"), reply)
            except (ValueError, json.JSONDecodeError) as error:
                return Rendering(None, "provider_error", error_code=f"cli:{process.returncode}:{error}"[:200])
        translated = translation_text(answer.text)
        if not translated:
            return Rendering(None, "empty", answer.usage, answer.served_model, "empty_reply")
        return Rendering(translated, "ok", answer.usage, answer.served_model)


def _fill(part: str, slots: dict[str, str]) -> str:
    for slot, value in slots.items():
        part = part.replace(slot, value)
    return part
