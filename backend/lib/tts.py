"""Natural speech synthesis through LiteLLM; routing and caching stay with callers."""

import re

from lib.llm import emergent_headers, emergent_proxy_url

_VOICES = {"alloy", "ash", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer"}
_FORMATS = {"mp3", "opus", "aac", "flac", "wav", "pcm"}


async def synthesize(api_key: str, *, text: str, model: str = "tts-1", voice: str = "alloy",
                     speed: float = 1.0, response_format: str = "mp3", emergent: bool = False) -> bytes:
    if not text or not text.strip():
        raise ValueError("Validation error: Text cannot be empty")
    if len(text) > 4096:
        raise ValueError("Validation error: Text must be 4096 characters or less")
    base_model = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", model)
    if base_model in {"tts-1", "tts-1-hd"} and voice not in _VOICES:
        raise ValueError(f"Validation error: Invalid voice: {voice} for model {model}")
    if not 0.25 <= speed <= 4.0:
        raise ValueError("Validation error: Speed must be between 0.25 and 4.0")
    if response_format not in _FORMATS:
        raise ValueError(f"Validation error: Invalid format: {response_format}")

    params = {"model": f"openai/{model}", "input": text, "voice": voice, "api_key": api_key}
    if speed != 1.0:
        params["speed"] = speed
    if response_format != "mp3":
        params["response_format"] = response_format
    headers = {}
    if emergent or api_key.startswith("sk-emergent-"):
        params.update(api_base=emergent_proxy_url(), custom_llm_provider="openai")
        headers = emergent_headers()

    from litellm import aspeech
    if headers:
        # Public LiteLLM 1.80.0 does not forward extra_headers on OpenAI TTS.
        from openai import AsyncOpenAI
        async with AsyncOpenAI(api_key=api_key, base_url=params["api_base"], default_headers=headers) as client:
            response = await aspeech(**params, client=client)
    else:
        response = await aspeech(**params)
    if hasattr(response, "content"):
        return response.content
    if hasattr(response, "read"):
        return response.read()
    return bytes(response)
