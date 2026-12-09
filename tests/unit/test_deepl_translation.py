import httpx
import pytest

from adapters.translation.deepl_adapter import DeepLTranslationAdapter


@pytest.mark.asyncio
async def test_deepl_sends_the_key_in_the_authorization_header_and_not_in_the_body(monkeypatch):
    seen = {}

    def answer(request: httpx.Request) -> httpx.Response:
        seen["authorization"] = request.headers.get("Authorization")
        seen["body"] = request.content.decode()
        return httpx.Response(200, json={"translations": [{"text": "I change trains at the next station."}]})

    transport = httpx.MockTransport(answer)
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **options: client(transport=transport, **options))
    translation = await DeepLTranslationAdapter("test-key:fx").translate("次の駅で乗り換えます。", "ja", "en")
    assert translation.text == "I change trains at the next station." and translation.provider == "deepl"
    assert seen["authorization"] == "DeepL-Auth-Key test-key:fx"
    assert "test-key" not in seen["body"] and "target_lang=EN" in seen["body"]
