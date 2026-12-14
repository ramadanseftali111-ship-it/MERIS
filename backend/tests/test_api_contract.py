"""In-process API schema checks; no backend server or network."""
from models.settings import ChatReply, ChatRequest, TtsRequest
from routers import chat, machine


def test_chat_and_tts_routes_and_schemas():
    routes = {(route.path, method) for router in (chat.router, machine.router)
              for route in router.routes for method in (route.methods or set())}
    assert {("/chat", "POST"), ("/chat/stream", "POST"), ("/tts", "POST")} <= routes
    assert set(ChatRequest.model_fields) == {"message"}
    assert {"reply", "provider_name", "model", "served_model", "model_verified", "fallback_used"} <= set(ChatReply.model_fields)
    assert {"text", "engine", "eleven_voice_id", "voice", "model", "speed"} == set(TtsRequest.model_fields)
    reply = ChatReply(reply="ok", provider_name="test", model="requested", latency_ms=0, memories_used=0, history_used=0)
    assert reply.model_dump()["served_model"] is None
    assert reply.model_dump()["model_verified"] is False
