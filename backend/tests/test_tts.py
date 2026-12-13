import builtins
import types
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from emergentintegrations.llm.openai import OpenAITextToSpeech
import litellm

from models.settings import TtsRequest
from routers import machine, voice_providers
from lib import elevenlabs


def _voice(engine: str = "openai"):
    return SimpleNamespace(engine=engine, openai_voice="nova", tts_model="tts-1", rate=1.0,
                           eleven_voice_id="", volume=0.8)


def _mock_tts_import(monkeypatch, generate_speech=None, error=None):
    original_import = builtins.__import__
    module = types.ModuleType("emergentintegrations.llm.openai")
    instances = []

    class OpenAITextToSpeech:
        def __init__(self, api_key):
            self.api_key = api_key
            instances.append(self)

        async def generate_speech(self, **kwargs):
            if error:
                raise error
            return await generate_speech(**kwargs)

    module.OpenAITextToSpeech = OpenAITextToSpeech

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "emergentintegrations.llm.openai":
            if error is not None and isinstance(error, ImportError):
                raise error
            return module
        return original_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    return instances


@pytest.mark.asyncio
async def test_openai_tts_returns_audio(monkeypatch):
    monkeypatch.setattr(machine, "emergent_key", lambda: "test-key")
    monkeypatch.setattr(machine, "get_user", lambda _user_id: _resolved(SimpleNamespace(voice=_voice())))

    async def synthesize(**_kwargs):
        return b"ID3" + (b"\0" * 256)

    _mock_tts_import(monkeypatch, generate_speech=synthesize)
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

    monkeypatch.setattr(litellm, "aspeech", fake_aspeech)
    audio = await OpenAITextToSpeech(api_key="sk-emergent-test-only").generate_speech(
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

    _mock_tts_import(monkeypatch, generate_speech=synthesize)
    response = await machine.tts(TtsRequest(text="Türkçe OpenAI sesi."), {"id": "user-1"})
    assert response.status_code == 200
    assert response.body.startswith(b"ID3")


@pytest.mark.asyncio
async def test_openai_tts_exposes_scrubbed_provider_error(monkeypatch):
    secret = "test-secret-key"
    monkeypatch.setattr(machine, "emergent_key", lambda: secret)
    monkeypatch.setattr(machine, "get_user", lambda _user_id: _resolved(SimpleNamespace(voice=_voice())))
    _mock_tts_import(monkeypatch, error=RuntimeError(f"HTTP 401: rejected {secret}"))

    with pytest.raises(HTTPException) as raised:
        await machine.tts(TtsRequest(text="Merhaba."), {"id": "user-1"})
    assert raised.value.status_code == 502
    assert "HTTP 401" in raised.value.detail
    assert secret not in raised.value.detail


@pytest.mark.asyncio
async def test_missing_tts_dependency_is_actionable(monkeypatch):
    monkeypatch.setattr(machine, "emergent_key", lambda: "test-key")
    monkeypatch.setattr(machine, "get_user", lambda _user_id: _resolved(SimpleNamespace(voice=_voice())))
    _mock_tts_import(monkeypatch, error=ModuleNotFoundError("missing TTS package"))

    with pytest.raises(HTTPException) as raised:
        await machine.tts(TtsRequest(text="Merhaba."), {"id": "user-1"})
    assert raised.value.status_code == 503
    assert "ses motoru" in raised.value.detail.lower()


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
    instances = _mock_tts_import(monkeypatch, generate_speech=synthesize)
    response = await machine.tts(TtsRequest(text="Türkçe yedek ses.", engine="elevenlabs", eleven_voice_id="tr-voice"),
                                 {"id": "user-1"})
    assert response.status_code == 200
    assert response.headers["X-Tts-Engine"] == "openai"
    assert instances[0].api_key == "openai-test-key"


async def _resolved(value):
    return value