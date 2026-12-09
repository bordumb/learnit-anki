# adapters/openai_chat.py
"""The OpenAI chat model the text adapters call, and the request fields that depend on the model."""
from dataclasses import dataclass
from typing import Optional

DEFAULT_MODEL = "gpt-6-luna"
# GPT-6 models reason by default, and with reasoning on they reject a custom temperature and spend a
# short output limit on reasoning. The adapters set a temperature, so reasoning is switched off.
DEFAULT_REASONING_EFFORT = "none"


@dataclass(frozen=True)
class ChatModel:
    """A model name with its reasoning effort. A blank effort means the field is not sent."""

    name: str = DEFAULT_MODEL
    reasoning_effort: Optional[str] = DEFAULT_REASONING_EFFORT

    def __post_init__(self) -> None:
        object.__setattr__(self, "reasoning_effort", (self.reasoning_effort or "").strip() or None)

    def request_fields(self) -> dict[str, str]:
        """The fields every chat request for this model carries."""
        effort = {"reasoning_effort": self.reasoning_effort} if self.reasoning_effort else {}
        return {"model": self.name, **effort}
