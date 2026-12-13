import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.agents_sqlite import AgentsSQLiteRepository, PluginsSQLiteRepository
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema


class AgentsPluginsSQLiteRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.runtime = SQLiteRuntime(Path(self.tempdir.name) / "jarvis.sqlite3")
        apply_schema(self.runtime)
        self.agents = AgentsSQLiteRepository(self.runtime)
        self.plugins = PluginsSQLiteRepository(self.runtime)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_enrollment_claim_is_single_use_and_binding_is_atomic(self) -> None:
        now = datetime.now(timezone.utc)
        enrollment = {"id": "enroll-1", "label": "Laptop", "code_hash": "hash", "used": False,
                      "created_by": "admin", "created_at": now, "expires_at": now + timedelta(hours=24)}
        self.agents.create_enrollment(enrollment)
        claimed = self.agents.claim_enrollment("hash", now.isoformat(timespec="seconds"))
        self.assertIsNotNone(claimed)
        self.assertIsNone(self.agents.claim_enrollment("hash", now.isoformat(timespec="seconds")))
        self.agents.create_agent({"id": "agent-1", "name": "PC", "hostname": "pc", "os_version": "",
                                 "agent_version": "1.0", "registered_at": now, "last_heartbeat_at": None,
                                 "heartbeat_count": 0, "control_enabled": False, "revoked": False,
                                 "revoked_at": None, "token_hash": "token-hash", "enrollment_id": "enroll-1"})
        self.agents.bind_agent("enroll-1", "agent-1")
        self.assertEqual(self.agents.get_agent("agent-1")["enrollment_id"], "enroll-1")

    def test_heartbeat_revoke_rotate_and_count(self) -> None:
        now = datetime.now(timezone.utc)
        self.agents.create_agent({"id": "agent-1", "name": "PC", "hostname": "pc", "os_version": "",
                                 "agent_version": "1.0", "registered_at": now, "last_heartbeat_at": None,
                                 "heartbeat_count": 0, "control_enabled": False, "revoked": False,
                                 "revoked_at": None, "token_hash": "old", "enrollment_id": None})
        self.assertTrue(self.agents.heartbeat("agent-1", now.isoformat(timespec="seconds"), "2.0"))
        agent = self.agents.get_agent("agent-1")
        self.assertEqual(agent["heartbeat_count"], 1)
        self.assertEqual(agent["agent_version"], "2.0")
        self.assertTrue(self.agents.rotate_token("agent-1", "new"))
        self.assertEqual(self.agents.get_agent("agent-1")["token_hash"], "new")
        self.assertTrue(self.agents.revoke("agent-1", now.isoformat(timespec="seconds")))
        self.assertTrue(self.agents.get_agent("agent-1")["revoked"])
        self.assertEqual(self.agents.count(), 1)

    def test_plugin_crud_capabilities_and_slug_unique_data(self) -> None:
        now = datetime.now(timezone.utc)
        plugin = {"id": "plugin-1", "slug": "demo", "name": "Demo", "version": "1.0.0", "description": "",
                  "category": "general", "capabilities": [{"key": "read", "name": "Read", "description": "", "risk": "low", "requires_approval": False}],
                  "enabled": True, "connection_status": "", "created_at": now, "updated_at": now}
        self.plugins.create(plugin)
        self.assertEqual(self.plugins.get_by_slug("demo")["id"], "plugin-1")
        self.assertTrue(self.plugins.set_enabled("plugin-1", False, now.isoformat(timespec="seconds")))
        self.assertFalse(self.plugins.get_by_id("plugin-1")["enabled"])
        remaining = [{"key": "write", "name": "Write", "description": "", "risk": "high", "requires_approval": True}]
        self.assertTrue(self.plugins.set_capabilities("plugin-1", remaining, now.isoformat(timespec="seconds")))
        self.assertEqual(self.plugins.get_by_id("plugin-1")["capabilities"], remaining)
        reopened = PluginsSQLiteRepository(self.runtime)
        self.assertEqual(reopened.list()[0]["slug"], "demo")
        self.assertTrue(reopened.delete("plugin-1"))
        self.assertIsNone(reopened.get_by_id("plugin-1"))


if __name__ == "__main__":
    unittest.main()
