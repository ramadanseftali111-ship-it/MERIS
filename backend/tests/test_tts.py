import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from models.settings import TtsRequest
from routers import machine, voice_providers
from lib import elevenlabs, tts as natural_tts


@pytest.fixture(autouse=True)
def clear_tts_cache():
    machine._CACHE.clear()
    yield
    machine._CACHE.clear()


def _voice(engine: str = "openai"):
    return SimpleNamespace(engine=engine, openai_voice="nova", tts_model="tts-1", rate=1.0,
                           eleven_voice_id="", volume=0.8)


def _mock_natural_tts(monkeypatch, generate_speech=None, error=None):
    instances = []

    async def synthesize(api_key, **kwargs):
        instances.append(SimpleNamespace(api_key=api_key, kwargs=kwargs))
        if error:
            raise error
        return await generate_speech(**kwargs)

    monkeypatch.setattr(machine, "synthesize_natural", synthesize)
    return instances


@pytest.mark.asyncio
async def test_openai_tts_returns_audio(monkeypatch):
    monkeypatch.setattr(machine, "emergent_key", lambda: "test-key")
    monkeypatch.setattr(machine, "get_user", lambda _user_id: _resolved(SimpleNamespace(voice=_voice())))

    async def synthesize(**_kwargs):
        return b"ID3" + (b"\0" * 256)

    _mock_natural_tts(monkeypatch, generate_speech=synthesize)
    response = await machine.tts(TtsRequest(text="Merhaba, bugün hava güzel."), {"id": "user-1"})
    assert response.status_code == 200
    assert response.media_type == "audio/mpeg"
    assert response.body.startswith(b"ID3")


@pytest.mark.asyncio
async def test_emergent_tts_client_sends_turkish_audio_request(monkeypatch):
    calls = []
    payload = b"ID3" + (b"\0" * 256)

    async def fake_aspeech(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(content=payload)

    monkeypatch.delenv("APP_URL", raising=False)
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(aspeech=fake_aspeech))
    audio = await natural_tts.synthesize("sk-emergent-test-only", emergent=True,
        text="Merhaba, bugün nasılsın?", model="tts-1", voice="nova", speed=1.0)
    assert audio == payload
    assert calls[0]["model"] == "openai/tts-1"
    assert calls[0]["input"] == "Merhaba, bugün nasılsın?"
    assert calls[0]["voice"] == "nova"
    assert calls[0]["api_base"].endswith("/llm")
    assert calls[0]["custom_llm_provider"] == "openai"


@pytest.mark.asyncio
async def test_openai_tts_uses_configured_openai_provider_key(monkeypatch):
    monkeypatch.setattr(machine, "emergent_key", lambda: "")
    monkeypatch.setattr(machine, "get_user", lambda _user_id: _resolved(SimpleNamespace(voice=_voice())))
    monkeypatch.setattr(machine, "get_auth_repository", lambda: SimpleNamespace(runtime=object()))
    monkeypatch.setattr(machine, "AIProvidersSQLiteRepository", lambda _runtime: SimpleNamespace(
        get_slug=lambda slug: {"slug": slug, "enabled": True, "kind": "openai"}))
    monkeypatch.setattr(machine, "provider_key", lambda _provider: "configured-openai-key")

    async def synthesize(**_kwargs):
        return b"ID3" + (b"\0" * 256)

    _mock_natural_tts(monkeypatch, generate_speech=synthesize)
    response = await machine.tts(TtsRequest(text="Türkçe OpenAI sesi."), {"id": "user-1"})
    assert response.status_code == 200
    assert response.body.startswith(b"ID3")


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 404, 429, 500])
async def test_openai_tts_exposes_scrubbed_provider_error(monkeypatch, caplog, status):
    secret = "test-secret-key"
    monkeypatch.setattr(machine, "emergent_key", lambda: secret)
    monkeypatch.setattr(machine, "get_user", lambda _user_id: _resolved(SimpleNamespace(voice=_voice())))
    _mock_natural_tts(monkeypatch, error=RuntimeError(f"HTTP {status}: rejected {secret}"))

    with pytest.raises(HTTPException) as raised:
        await machine.tts(TtsRequest(text="Merhaba."), {"id": "user-1"})
    assert raised.value.status_code == 502
    assert f"HTTP {status}" in raised.value.detail
    assert secret not in raised.value.detail
    assert secret not in caplog.text
    assert raised.value.__suppress_context__


@pytest.mark.asyncio
async def test_tts_timeout_is_a_scrubbed_error(monkeypatch, caplog):
    secret = "test-secret-key"
    monkeypatch.setattr(machine, "emergent_key", lambda: secret)
    monkeypatch.setattr(machine, "get_user", lambda _id: _resolved(SimpleNamespace(voice=_voice())))
    _mock_natural_tts(monkeypatch, error=TimeoutError(f"timeout {secret}"))
    with pytest.raises(HTTPException) as raised:
        await machine.tts(TtsRequest(text="Merhaba."), {"id": "u"})
    assert raised.value.status_code == 502
    assert secret not in raised.value.detail and secret not in caplog.text


@pytest.mark.asyncio
async def test_missing_tts_dependency_is_actionable(monkeypatch, caplog):
    monkeypatch.setattr(machine, "emergent_key", lambda: "test-key")
    monkeypatch.setattr(machine, "get_user", lambda _user_id: _resolved(SimpleNamespace(voice=_voice())))
    _mock_natural_tts(monkeypatch, error=ModuleNotFoundError("missing TTS package test-key"))

    with pytest.raises(HTTPException) as raised:
        await machine.tts(TtsRequest(text="Merhaba."), {"id": "user-1"})
    assert raised.value.status_code == 503
    assert "ses motoru" in raised.value.detail.lower()
    assert "test-key" not in caplog.text


@pytest.mark.asyncio
async def test_elevenlabs_runs_without_emergent_key(monkeypatch):
    monkeypatch.setattr(machine, "emergent_key", lambda: "")
    monkeypatch.setattr(machine, "get_user", lambda _user_id: _resolved(SimpleNamespace(voice=_voice("elevenlabs"))))
    monkeypatch.setattr(voice_providers, "load", lambda: _resolved({"model_id": "eleven_multilingual_v2", "default_voice_id": ""}))
    monkeypatch.setattr(voice_providers, "eleven_key", lambda _doc: "eleven-test-key")

    async def synthesize(*_args, **_kwargs):
        return b"ID3" + (b"\0" * 256)

    monkeypatch.setattr(elevenlabs, "synthesize", synthesize)
    response = await machine.tts(TtsRequest(text="Türkçe ses denemesi.", engine="elevenlabs", eleven_voice_id="tr-voice"),
                                 {"id": "user-1"})
    assert response.status_code == 200
    assert response.headers["X-Tts-Engine"] == "elevenlabs"
    assert response.body.startswith(b"ID3")


@pytest.mark.asyncio
async def test_elevenlabs_failure_falls_back_with_openai_key(monkeypatch):
    monkeypatch.setattr(machine, "emergent_key", lambda: "")
    monkeypatch.setattr(machine, "get_user", lambda _user_id: _resolved(SimpleNamespace(voice=_voice("elevenlabs"))))
    monkeypatch.setattr(machine, "get_auth_repository", lambda: SimpleNamespace(runtime=object()))
    monkeypatch.setattr(machine, "AIProvidersSQLiteRepository", lambda _runtime: SimpleNamespace(
        get_slug=lambda slug: {"slug": slug, "enabled": True, "kind": "openai"}))
    monkeypatch.setattr(machine, "provider_key", lambda _provider: "openai-test-key")
    monkeypatch.setattr(voice_providers, "load", lambda: _resolved({"model_id": "eleven_multilingual_v2", "default_voice_id": ""}))
    monkeypatch.setattr(voice_providers, "eleven_key", lambda _doc: "eleven-test-key")

    async def fail_elevenlabs(*_args, **_kwargs):
        raise RuntimeError("ElevenLabs unavailable")

    async def synthesize(**_kwargs):
        return b"ID3" + (b"\0" * 256)

    monkeypatch.setattr(elevenlabs, "synthesize", fail_elevenlabs)
    instances = _mock_natural_tts(monkeypatch, generate_speech=synthesize)
    response = await machine.tts(TtsRequest(text="Türkçe yedek ses.", engine="elevenlabs", eleven_voice_id="tr-voice"),
                                 {"id": "user-1"})
    assert response.status_code == 200
    assert response.headers["X-Tts-Engine"] == "openai"
    assert instances[0].api_key == "openai-test-key"


@pytest.mark.asyncio
async def test_cache_and_response_headers(monkeypatch):
    monkeypatch.setattr(machine, "emergent_key", lambda: "sk-emergent-fixture")
    monkeypatch.setattr(machine, "get_user", lambda _id: _resolved(SimpleNamespace(voice=_voice())))
    async def synthesize(**_kwargs):
        return b"ID3" + b"x" * 256
    calls = _mock_natural_tts(monkeypatch, generate_speech=synthesize)
    request = TtsRequest(text="Önbellek denemesi")
    first = await machine.tts(request, {"id": "u"})
    second = await machine.tts(request, {"id": "u"})
    assert first.body == second.body and len(calls) == 1
    assert first.headers["Cache-Control"] == "no-store"
    assert first.headers["X-Tts-Engine"] == "openai"
    assert first.headers["X-Tts-Voice"] == "nova"
    assert calls[0].kwargs["emergent"] is True


@pytest.mark.asyncio
async def test_elevenlabs_failure_scrubs_fallback_header(monkeypatch):
    eleven_secret = "eleven-fixture-secret"
    monkeypatch.setattr(machine, "emergent_key", lambda: "sk-emergent-fixture")
    monkeypatch.setattr(machine, "get_user", lambda _id: _resolved(SimpleNamespace(voice=_voice("elevenlabs"))))
    monkeypatch.setattr(voice_providers, "load", lambda: _resolved({"default_voice_id": "voice"}))
    monkeypatch.setattr(voice_providers, "eleven_key", lambda _doc: eleven_secret)
    async def fail(*_args, **_kwargs):
        raise RuntimeError(f"Üretim başarısız {eleven_secret}")
    async def synthesize(**_kwargs):
        return b"ID3" + b"x" * 256
    monkeypatch.setattr(elevenlabs, "synthesize", fail)
    _mock_natural_tts(monkeypatch, generate_speech=synthesize)
    response = await machine.tts(TtsRequest(text="Yedek ses", engine="elevenlabs"), {"id": "u"})
    assert response.headers["X-Tts-Engine"] == "openai"
    assert "X-Tts-Fallback" in response.headers
    assert eleven_secret not in response.headers["X-Tts-Fallback"]


async def _resolved(value):
    return value