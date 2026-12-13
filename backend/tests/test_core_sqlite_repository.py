import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.core_sqlite import (ActionsSQLiteRepository, ChatSQLiteRepository, AIAgentsSQLiteRepository,
                             VoiceProvidersSQLiteRepository, StatusChecksSQLiteRepository, ModelUsageSQLiteRepository)
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema


class CoreSQLiteRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.runtime = SQLiteRuntime(Path(self.tempdir.name) / "jarvis.sqlite3")
        apply_schema(self.runtime)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_status_checks_and_usage_storage(self) -> None:
        now = datetime.now(timezone.utc)
        status = StatusChecksSQLiteRepository(self.runtime)
        status.create({"id": "status-1", "client_name": "Desktop", "timestamp": now})
        self.assertEqual(status.list()[0]["client_name"], "Desktop")
        usage = ModelUsageSQLiteRepository(self.runtime)
        usage.record({"user_id": "user-1", "source": "chat", "task": "simple", "provider_id": "provider-1", "provider_name": "OpenAI", "provider_kind": "openai", "requested_model": "gpt-5", "served_model": "gpt-5", "verified": True, "latency_ms": 42, "at": now})
        self.assertEqual(usage.recent("user-1")[0]["served_model"], "gpt-5")

    def test_actions_chat_ai_profile_and_voice(self) -> None:
        now = datetime.now(timezone.utc)
        actions = ActionsSQLiteRepository(self.runtime)
        action = {"id": "action-1", "agent_id": "agent-1", "agent_name": "PC", "kind": "browser.navigate", "risk": "medium", "target": "https://example.com", "reason": "test", "requested_by": "admin", "status": "pending_approval", "requires_target_confirmation": False, "created_at": now, "expires_at": now + timedelta(minutes=15)}
        actions.create(action)
        self.assertTrue(actions.decide("action-1", "approved", now, "admin", "ok"))
        self.assertEqual(actions.get("action-1")["status"], "approved")

        chat = ChatSQLiteRepository(self.runtime)
        chat.append_many([{"id": "m1", "user_id": "u1", "role": "user", "text": "Merhaba", "provider_name": "", "model": "", "served_model": "", "created_at": now}, {"id": "m2", "user_id": "u1", "role": "assistant", "text": "Merhaba", "provider_name": "AI", "model": "m", "served_model": "m", "created_at": now}])
        self.assertEqual(chat.count("u1"), 2)
        self.assertTrue(chat.delete("m1", "u1"))
        self.assertEqual(chat.count("u1"), 1)

        profiles = AIAgentsSQLiteRepository(self.runtime)
        profile = {"id": "profile-1", "name": "Asistan", "role": "yardımcı", "description": "", "provider_id": None, "model": "", "capabilities": [], "duties": [], "enabled": True, "runtime": "local", "created_at": now, "updated_at": now}
        profiles.create(profile)
        self.assertTrue(profiles.update("profile-1", {"enabled": False, "updated_at": now.isoformat(timespec="seconds")}))
        self.assertFalse(profiles.get("profile-1")["enabled"])

        voice = VoiceProvidersSQLiteRepository(self.runtime)
        doc = voice.load("elevenlabs")
        self.assertEqual(doc["name"], "ElevenLabs")
        self.assertTrue(voice.update("elevenlabs", {"status": "ok", "voices": [{"id": "v1"}]}))
        self.assertEqual(voice.load("elevenlabs")["voices"], [{"id": "v1"}])


if __name__ == "__main__":
    unittest.main()
