"""ElevenLabs speech synthesis for the research corpus."""

from time import sleep
from urllib.parse import quote

import httpx

from evals.tts.render import SpeechRequest, SynthesizedAudio, decode_mp3

TRANSIENT = {408, 409, 425, 429, 500, 502, 503, 504}


class ElevenLabsSynthesizer:
    name = "elevenlabs"
    output_format = "mp3_44100_128"

    def __init__(self, api_key: str, max_attempts: int = 3, backoff_seconds: float = 2.0):
        self.api_key = api_key
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds

    def synthesize(self, request: SpeechRequest) -> SynthesizedAudio:
        body = {"text": request.text, "model_id": request.model, "seed": request.seed}
        if request.language is not None:
            body["language_code"] = request.language
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = httpx.post(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{quote(request.voice, safe='')}",
                    params={"output_format": self.output_format},
                    headers={"xi-api-key": self.api_key},
                    json=body, timeout=90,
                )
            except httpx.TransportError:
                if attempt == self.max_attempts:
                    raise
            else:
                if response.status_code not in TRANSIENT or attempt == self.max_attempts:
                    break
            sleep(self.backoff_seconds * attempt)
        response.raise_for_status()
        character_cost = response.headers.get("character-cost", "")
        return SynthesizedAudio(
            pcm=decode_mp3(response.content),
            request_id=response.headers.get("request-id"),
            character_cost=int(character_cost) if character_cost.isdecimal() else None,
            original_mp3=response.content,
            attempts=attempt,
        )
