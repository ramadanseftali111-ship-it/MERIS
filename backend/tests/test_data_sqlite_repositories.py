import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.data_sqlite import AutomationSQLiteRepository, MemorySQLiteRepository, AIProvidersSQLiteRepository
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema


class DataSQLiteRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.runtime = SQLiteRuntime(Path(self.tempdir.name) / "jarvis.sqlite3")
        apply_schema(self.runtime)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_automation_atomic_claim_and_run(self) -> None:
        repo = AutomationSQLiteRepository(self.runtime)
        now = datetime.now(timezone.utc)
        automation = {"id": "auto-1", "title": "Günlük", "task_title": "Rapor", "task_description": "", "task_priority": "medium",
                      "schedule_type": "daily", "time": "09:00", "weekdays": [], "day_of_month": None, "run_date": None,
                      "timezone": "UTC", "enabled": True, "next_run_at": now - timedelta(minutes=1), "last_run_at": None,
                      "run_count": 0, "created_by": "admin", "created_at": now, "updated_at": now}
        repo.create(automation)
        due = repo.list_due(now)
        self.assertEqual(len(due), 1)
        self.assertTrue(repo.claim("auto-1", due[0]["next_run_at"], (now + timedelta(days=1)).isoformat(timespec="seconds"), now))
        replacement = repo.get("auto-1")
        replacement["title"] = "Günlük güncellendi"
        self.assertTrue(repo.replace(replacement))
        self.assertEqual(repo.get("auto-1")["title"], "Günlük güncellendi")
        repo.append_run({"id": "run-1", "automation_id": "auto-1", "automation_title": "Günlük", "run_at": now,
                         "trigger": "schedule", "status": "created", "task_id": "task-1", "task_title": "Rapor", "error": None})
        with self.runtime.connect() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM automation_runs").fetchone()[0], 1)

    def test_memory_isolation_search_update_delete_and_reopen(self) -> None:
        repo = MemorySQLiteRepository(self.runtime)
        now = datetime.now(timezone.utc)
        entry = {"id": "memory-1", "user_id": "user-1", "kind": "fact", "content": "Test kahve notu", "tags": ["not"],
                 "source": "manual", "created_at": now, "updated_at": now}
        repo.create(entry)
        repo.create({**entry, "id": "memory-2", "user_id": "user-2", "content": "Başka kullanıcı"})
        self.assertEqual(len(repo.search("user-1", "kahve")), 1)
        self.assertTrue(repo.update("memory-1", "user-1", {"content": "Test çay notu"}, now + timedelta(minutes=1)))
        self.assertEqual(repo.get("memory-1", "user-1")["content"], "Test çay notu")
        self.assertIsNone(repo.get("memory-1", "user-2"))
        self.assertTrue(repo.delete("memory-1", "user-1"))
        reopened = MemorySQLiteRepository(self.runtime)
        self.assertEqual(len(reopened.list("user-2")), 1)

    def test_memory_counts_are_user_scoped_and_not_limited(self) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.executemany(
                "INSERT INTO memory_entries(id,user_id,kind) VALUES(?,?,?)",
                [(f"entry-{index}", "user-1", "fact") for index in range(501)]
                + [("other", "user-2", "note")],
            )
        repository = MemorySQLiteRepository(self.runtime)
        self.assertEqual(repository.count_by_kind("user-1"), {"fact": 501})
        self.assertEqual(repository.count_by_kind("user-2"), {"note": 1})
        self.assertEqual(repository.count_by_kind("missing"), {})

    def test_ai_provider_seed_deduplication_and_reopen(self) -> None:
        repo = AIProvidersSQLiteRepository(self.runtime)
        now = datetime.now(timezone.utc)
        provider = {"id": "provider-1", "slug": "openai", "name": "OpenAI", "kind": "openai", "endpoint_url": "https://api.openai.com/v1/chat/completions",
                    "model": "gpt-5", "models": ["gpt-5"], "api_key_enc": None, "key_mask": "", "enabled": True, "builtin": True,
                    "status": "untested", "last_tested_at": None, "last_latency_ms": None, "last_error": "", "created_at": now, "updated_at": now}
        self.assertTrue(repo.upsert_seed(provider))
        self.assertFalse(repo.upsert_seed(provider))
        reopened = AIProvidersSQLiteRepository(self.runtime)
        self.assertEqual(reopened.get_slug("openai")["model"], "gpt-5")


if __name__ == "__main__":
    unittest.main()
