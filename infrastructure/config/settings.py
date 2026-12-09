# infrastructure/config/settings.py
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional, Dict
import json
import os

from adapters.openai_chat import DEFAULT_MODEL, DEFAULT_REASONING_EFFORT

DEFAULT_TTS_VOICES = {
    "fr": "fr-FR-Neural2-A",
    "de": "de-DE-Neural2-B",
    "es": "es-ES-Neural2-A",
    "ca": "ca-ES-Standard-A",
    "ja": "ja-JP-Standard-A",
}


class Settings(BaseSettings):
    # API Keys
    openai_api_key: Optional[str] = None
    openai_transcription_model: str = "gpt-transcribe"
    # The models that write card text. A GPT-6 model needs the reasoning effort "none".
    openai_translation_model: str = DEFAULT_MODEL
    openai_translation_reasoning_effort: Optional[str] = DEFAULT_REASONING_EFFORT
    openai_grammar_model: str = DEFAULT_MODEL
    openai_grammar_reasoning_effort: Optional[str] = DEFAULT_REASONING_EFFORT
    openai_dictionary_model: str = DEFAULT_MODEL
    openai_dictionary_reasoning_effort: Optional[str] = DEFAULT_REASONING_EFFORT
    # Opt-in: a text file with one name per line to favor during speech transcription, and
    # comma-separated codes of further languages those names are written in (for example "en").
    transcription_vocabulary_path: Optional[str] = None
    transcription_vocabulary_languages: str = ""
    deepl_api_key: Optional[str] = None
    google_application_credentials: Optional[str] = None

    # Storage
    storage_type: str = "local"
    storage_path: str = "./storage"
    s3_bucket: Optional[str] = None
    s3_region: str = "us-east-1"

    # Audio
    audio_provider: str = "google"
    # --- New: Dictionary for Language-Specific Voices ---
    # This dictionary maps language codes (e.g., 'fr', 'de') to Google TTS voice names.
    # It can be overridden via an environment variable GOOGLE_TTS_VOICES
    # Example .env entry:
    # GOOGLE_TTS_VOICES='{"fr": "fr-FR-Neural2-A", "de": "de-DE-Neural2-B", "es": "es-ES-Neural2-A"}'
    google_tts_voices: Dict[str, str] = DEFAULT_TTS_VOICES

    @field_validator("google_tts_voices")
    @classmethod
    def apply_voice_overrides(cls, overrides: Dict[str, str]) -> Dict[str, str]:
        return {**DEFAULT_TTS_VOICES, **overrides}
    # --- End New Voice Dictionary ---

    # Translation
    translation_provider: str = "openai"
    # Opt-in: one extra instruction added to every OpenAI translation request, for example how to
    # refer to a person whose gender the source text does not state.
    translation_guidance: Optional[str] = None

    # Dictionary
    dictionary_provider: str = "openai"

    # Language Settings
    default_source_language: str = "fr"
    default_target_language: str = "en"

    # Pydantic V2 configuration using model_config
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        # Allow extra fields (useful if env file has more vars than defined here)
        extra='ignore'
    )

    # Custom validator/parser for the dictionary from env var if needed
    # (Pydantic might handle simple JSON strings automatically, but complex cases might need this)
    # @validator('google_tts_voices', pre=True)
    # def parse_google_tts_voices(cls, v):
    #     if isinstance(v, str):
    #         try:
    #             return json.loads(v)
    #         except json.JSONDecodeError:
    #             raise ValueError("GOOGLE_TTS_VOICES env var is not valid JSON")
    #     return v

