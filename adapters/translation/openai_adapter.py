# adapters/translation/openai_adapter.py
import openai
from typing import Optional
from adapters.openai_chat import DEFAULT_MODEL, DEFAULT_REASONING_EFFORT, ChatModel
from core.domain.interfaces import TranslationError, TranslationService
from core.domain.models import Translation
import logging

logger = logging.getLogger(__name__)

def translation_prompt(text: str, source_lang: str, target_lang: str, guidance: Optional[str] = None) -> str:
    """The app's translation request text. Without guidance it is the prompt the app has always sent."""
    extra = f"{guidance}\n" if guidance else ""
    return f"""Translate the following text from {source_lang} to {target_lang}.
Provide ONLY the translated text, without any introductory phrases, explanations, or quotation marks.
{extra}
Original ({source_lang}): "{text}"

Translation ({target_lang}):"""


def translation_text(reply: Optional[str]) -> str:
    """The translation inside a model's reply, without the quotation marks some models add."""
    return (reply or "").strip().strip('"').strip()


class OpenAITranslationAdapter(TranslationService):
    """
    TranslationService implementation using OpenAI's GPT models (GPT-6 Luna by default).
    Potentially more context-aware than traditional translation services.
    """

    def __init__(self, api_key: str, model: str = DEFAULT_MODEL, guidance: Optional[str] = None,
                 reasoning_effort: Optional[str] = DEFAULT_REASONING_EFFORT):
        """
        Initializes the OpenAI adapter.

        Args:
            api_key: Your OpenAI API key.
            model: The OpenAI model identifier.
            guidance: Optional extra instruction added to every translation request.
            reasoning_effort: Sent only when set. See adapters/openai_chat.py.
        """
        if not api_key:
            raise ValueError("OpenAI API key is required.")
        # Use AsyncOpenAI for compatibility with async use cases
        self.client = openai.AsyncOpenAI(api_key=api_key)
        self.chat = ChatModel(model, reasoning_effort)
        self.model = self.chat.name
        self.reasoning_effort = self.chat.reasoning_effort
        self.guidance = (guidance or "").strip() or None
        logger.info(f"Using OpenAI translation model: {self.model}")

    def prompt(self, text: str, source_lang: str, target_lang: str) -> str:
        """The full request text for this adapter's guidance setting."""
        return translation_prompt(text, source_lang, target_lang, self.guidance)

    async def translate(
        self,
        text: str,
        source_lang: str,
        target_lang: str
    ) -> Optional[Translation]:
        """
        Translates text using the specified OpenAI model.

        Args:
            text: The text to translate.
            source_lang: The source language code (e.g., 'fr').
            target_lang: The target language code (e.g., 'en').

        Returns:
            A Translation object, or None if translation fails.
        """
        if not text:
            logger.warning("Translate called with empty text.")
            return None

        prompt = self.prompt(text, source_lang, target_lang)

        try:
            response = await self.client.chat.completions.create(
                **self.chat.request_fields(),
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_completion_tokens=int(len(text) * 1.5) + 50,
            )
        except openai.APITimeoutError as error:
            raise TranslationError("The OpenAI translation request timed out. Try again.") from error
        except openai.APIConnectionError as error:
            raise TranslationError(
                "Could not reach OpenAI for translation. Check your network connection."
            ) from error
        except openai.APIStatusError as error:
            if error.status_code == 401:
                hint = "Check OPENAI_API_KEY in the project’s .env file."
            elif error.status_code == 403:
                hint = f"Check that your OpenAI project can use {self.model}."
            elif error.status_code == 429 and error.code == "insufficient_quota":
                hint = "Check billing and API credits for your OpenAI project."
            elif error.status_code == 429:
                hint = "The API rate limit was reached. Wait a moment and try again."
            elif error.status_code == 404:
                hint = f"Model {self.model} is unavailable for this OpenAI project."
            else:
                hint = "Try again or enter a translation manually."
            raise TranslationError(f"OpenAI translation failed (HTTP {error.status_code}). {hint}") from error

        if not response.choices:
            raise TranslationError("OpenAI returned no translation.")
        choice = response.choices[0]
        if choice.finish_reason == "length":
            raise TranslationError("The OpenAI translation was cut off. Try a shorter passage.")
        translated_text = translation_text(choice.message.content)
        if not translated_text:
            raise TranslationError("OpenAI returned no translation.")

        return Translation(text=translated_text, target_language=target_lang, provider=f"openai-{self.model}")
