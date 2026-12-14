"""Offline SSE event, fallback and model-tracking contract."""
import json
from types import SimpleNamespace
import pytest
from models.settings import ChatRequest
from routers import chat


def events(data):
    out = []
    for block in data.split("\n\n"):
        if block:
            event, payload = block.split("\n", 1)
            out.append((event.removeprefix("event: "), json.loads(payload.removeprefix("data: "))))
    return out


@pytest.mark.asyncio
async def test_stream_fallback_events_and_usage(monkeypatch):
    first, second = {"name": "first"}, {"name": "second"}
    context = {"cands": [(first, "a", "simple"), (second, "b", "simple")], "task": "simple",
               "task_reason": "reason", "system": "system", "messages": [{"role": "user", "content": "Hi"}]}
    records = []
    monkeypatch.setattr(chat.tracker, "is_model_question", lambda _: False)
    async def prepare(*_args):
        return context
    async def stream(doc, model, system, messages, timeout, meta):
        if doc is first:
            raise chat.LlmError("failed")
        meta["served_model"] = None
        yield "Mer"
        yield "haba"
    async def record(*args, **kwargs):
        records.append((args, kwargs))
    async def finish(user, ctx, raw, doc, model, latency, fallback, served):
        return SimpleNamespace(model_dump=lambda: {"reply": raw, "fallback_used": fallback,
                                                   "served_model": served, "model_verified": served is not None})
    monkeypatch.setattr(chat, "_prepare", prepare)
    monkeypatch.setattr(chat, "stream_complete", stream)
    monkeypatch.setattr(chat.tracker, "record", record)
    monkeypatch.setattr(chat, "_finish", finish)
    response = await chat.chat_stream(ChatRequest(message="Hi"), {"id": "u"})
    body = "".join([part async for part in response.body_iterator])
    result = events(body)
    assert [name for name, _ in result] == ["route", "delta", "delta", "done"]
    assert result[0][1]["fallback"] is True
    assert "".join(payload["text"] for name, payload in result if name == "delta") == "Merhaba"
    assert result[-1][1] == {"reply": "Merhaba", "fallback_used": True, "served_model": None, "model_verified": False}
    assert records[0][0][1:3] == ("b", None)
    assert response.media_type == "text/event-stream"
    assert response.headers["cache-control"] == "no-cache"
