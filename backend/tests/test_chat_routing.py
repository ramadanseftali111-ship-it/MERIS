"""Offline chat routing and fallback contract."""
import pytest
from models.settings import ChatRequest
from routers import chat


@pytest.mark.asyncio
async def test_chat_tries_next_candidate_and_keeps_context(monkeypatch):
    first = {"id": "one", "name": "first"}
    second = {"id": "two", "name": "second"}
    context = {"cands": [(first, "openai/a", "simple"), (second, "openai/b", "complex")],
               "system": "system", "messages": [{"role": "user", "content": "hello"}], "task": "simple"}
    calls = []
    monkeypatch.setattr(chat.tracker, "is_model_question", lambda _: False)
    async def prepare(*_args):
        return context
    async def complete(doc, model, system, messages, **kwargs):
        calls.append((doc, model, system, messages, kwargs))
        if doc is first:
            raise chat.LlmError("401")
        return "answer", "served"
    async def finish(user, ctx, raw, doc, model, latency, fallback, served):
        return {"reply": raw, "doc": doc, "model": model, "fallback": fallback, "served": served}
    monkeypatch.setattr(chat, "_prepare", prepare)
    monkeypatch.setattr(chat, "complete_ex", complete)
    monkeypatch.setattr(chat, "_finish", finish)
    result = await chat.chat(ChatRequest(message="hello"), {"id": "u"})
    assert result == {"reply": "answer", "doc": second, "model": "openai/b", "fallback": True, "served": "served"}
    assert [call[1] for call in calls] == ["openai/a", "openai/b"]
    assert all(call[2:4] == ("system", context["messages"]) for call in calls)
