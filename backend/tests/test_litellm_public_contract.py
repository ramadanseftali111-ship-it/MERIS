"""Public LiteLLM/OpenAI integration against an in-memory HTTP transport only."""
import asyncio
import json
import sys

import httpx
import litellm
import openai
import pytest
import pytest_asyncio
from openai import AsyncOpenAI

from lib import llm, tts


async def _cleanup_litellm_worker(timeout: float = 15.0):
    """Drain and stop this test's SDK logging worker before its loop closes."""
    loop = asyncio.get_running_loop()
    current = asyncio.current_task()
    async with asyncio.timeout(timeout):
        # LiteLLM schedules success logging separately before enqueueing it.
        helpers = []
        for task in asyncio.all_tasks(loop):
            coro = task.get_coro()
            code = getattr(coro, "cr_code", None)
            frame = getattr(coro, "cr_frame", None)
            if (task is not current and code is not None and frame is not None
                    and code.co_name == "_client_async_logging_helper"
                    and frame.f_globals.get("__name__") == "litellm.utils"):
                helpers.append(task)
        if helpers:
            await asyncio.gather(*helpers)

        module = sys.modules.get("litellm.litellm_core_utils.logging_worker")
        worker = getattr(module, "GLOBAL_LOGGING_WORKER", None)
        if worker is None:
            return
        queue = worker._queue
        task = worker._worker_task
        if task is not None and not task.done() and task.get_loop() is not loop:
            raise AssertionError("LiteLLM logging worker belongs to a different event loop")
        if queue is not None:
            await queue.join()
        if task is not None:
            if task.done() and not task.cancelled():
                task.result()  # Propagate an unexpected worker failure.
            await worker.stop()
            if not task.done():
                raise AssertionError("LiteLLM logging worker did not stop")
        if queue is not None:
            if not queue.empty():
                raise AssertionError("LiteLLM logging queue was not drained")
            # The next test runs on a different loop; this is not the HTTP client cache.
            worker._queue = None


@pytest_asyncio.fixture(autouse=True, loop_scope="function")
async def cleanup_litellm_worker():
    yield
    try:
        await _cleanup_litellm_worker()
    except TimeoutError as exc:
        raise AssertionError("LiteLLM logging worker cleanup exceeded 15 seconds") from exc


@pytest.mark.asyncio
@pytest.mark.parametrize("reported", ["provider-model", None])
async def test_real_litellm_stream_preserves_provider_model(monkeypatch, reported):
    seen = []
    async def proxy(request):
        seen.append((request.headers, json.loads(request.content)))
        chunk = {"id": "fixture", "object": "chat.completion.chunk", "created": 1,
                 "choices": [{"index": 0, "delta": {"content": "Merhaba"}, "finish_reason": None}]}
        if reported is not None:
            chunk["model"] = reported
        usage = {"id": "fixture", "object": "chat.completion.chunk", "created": 1,
                 "choices": [], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
        body = f"data: {json.dumps(chunk)}\n\ndata: {json.dumps(usage)}\n\ndata: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())

    monkeypatch.setenv("EMERGENT_LLM_KEY", "sk-emergent-fixture")
    monkeypatch.setenv("APP_URL", "https://app.example")
    original = litellm.acompletion
    async with AsyncOpenAI(api_key="sk-emergent-fixture", base_url="https://integrations.emergentagent.com/llm",
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(proxy))) as client:
        async def completion(**kwargs):
            return await original(**kwargs, client=client)
        monkeypatch.setattr(litellm, "acompletion", completion)
        meta = {}
        text = "".join([part async for part in llm.stream_complete({"kind": "emergent"}, "openai/requested",
                       "system", [{"role": "user", "content": "hi"}], meta=meta)])
    assert client.is_closed()
    assert text == "Merhaba"
    assert meta["served_model"] == reported
    assert seen[0][0]["X-App-ID"] == "https://app.example"
    assert seen[0][1]["model"] == "requested"


@pytest.mark.asyncio
async def test_real_litellm_completion_tracks_provider_model(monkeypatch):
    seen, records = [], []
    async def proxy(request):
        seen.append((request.headers, json.loads(request.content)))
        return httpx.Response(200, json={"id": "fixture", "object": "chat.completion", "created": 1,
            "model": "actual-model", "choices": [{"index": 0, "finish_reason": "stop",
                       "message": {"role": "assistant", "content": "Merhaba"}}]})
    async def record(*args, **kwargs):
        records.append((args, kwargs))
    monkeypatch.setenv("EMERGENT_LLM_KEY", "sk-emergent-fixture")
    monkeypatch.setenv("APP_URL", "https://app.example")
    monkeypatch.setattr(llm.tracker, "record", record)
    original = litellm.acompletion
    async with AsyncOpenAI(api_key="sk-emergent-fixture", base_url="https://integrations.emergentagent.com/llm",
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(proxy))) as client:
        async def completion(**kwargs):
            return await original(**kwargs, client=client)
        monkeypatch.setattr(litellm, "acompletion", completion)
        text, model = await llm.complete_ex({"kind": "emergent"}, "openai/requested", "s", [{"role": "user", "content": "hi"}], source="chat", user_id="u")
    assert client.is_closed()
    assert (text, model) == ("Merhaba", "actual-model")
    assert records[0][0][1:3] == ("openai/requested", "actual-model")
    assert seen[0][0]["X-App-ID"] == "https://app.example"
    assert seen[0][1]["model"] == "requested"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 404, 429, 500])
async def test_real_litellm_http_errors_are_scrubbed(monkeypatch, status, caplog):
    secret = "sk-emergent-fixture-secret"
    async def proxy(request):
        return httpx.Response(status, json={"error": {"message": f"rejected {secret}", "type": "error"}})
    monkeypatch.setenv("EMERGENT_LLM_KEY", secret)
    original = litellm.acompletion
    async def record(*_args, **_kwargs):
        raise AssertionError("failed requests must not be recorded")
    monkeypatch.setattr(llm.tracker, "record", record)
    async with AsyncOpenAI(api_key=secret, base_url="https://integrations.emergentagent.com/llm", max_retries=0,
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(proxy))) as client:
        async def completion(**kwargs):
            return await original(**kwargs, client=client, max_retries=0)
        monkeypatch.setattr(litellm, "acompletion", completion)
        with pytest.raises(llm.LlmError) as raised:
            await llm.complete_ex({"kind": "emergent"}, "openai/requested", "s", [{"role": "user", "content": "x"}])
    assert client.is_closed()
    assert str(status) in str(raised.value)
    assert secret not in str(raised.value)
    assert secret not in caplog.text


@pytest.mark.asyncio
async def test_real_litellm_tts_delivers_app_header(monkeypatch):
    seen = []
    async def proxy(request):
        seen.append((request.headers, json.loads(request.content)))
        return httpx.Response(200, headers={"content-type": "audio/mpeg"}, content=b"ID3" + b"x" * 256)
    original = openai.AsyncOpenAI
    clients = []
    def client_factory(**kwargs):
        client = original(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(proxy)))
        clients.append(client)
        return client
    monkeypatch.setattr(openai, "AsyncOpenAI", client_factory)
    monkeypatch.setenv("APP_URL", "https://app.example")
    result = await tts.synthesize("sk-emergent-fixture", text="Merhaba", voice="nova", speed=1.2, emergent=True)
    assert len(clients) == 1 and clients[0].is_closed()
    assert result.startswith(b"ID3")
    assert seen[0][0]["X-App-ID"] == "https://app.example"
    assert seen[0][1]["model"] == "tts-1"
    assert seen[0][1]["speed"] == 1.2
