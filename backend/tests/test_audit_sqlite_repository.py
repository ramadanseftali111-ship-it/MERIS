import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.audit_sqlite import AuditSQLiteRepository
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema


class AuditSQLiteRepositoryTests(unittest.TestCase):
    def test_roundtrip_filters_counts_and_reopen(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            runtime = SQLiteRuntime(Path(directory) / "audit.sqlite3")
            apply_schema(runtime)
            repository = AuditSQLiteRepository(runtime)
            now = datetime.now(timezone.utc)
            for index in range(3):
                repository.append({
                    "id": str(index), "timestamp": (now + timedelta(seconds=index)).isoformat(),
                    "actor": "owner", "event": "auth.login_failed" if index != 1 else "user.created",
                    "entity_type": "user", "entity_id": str(index % 2), "summary": "Giriş",
                    "details": {"nested": {"index": index}},
                })
            reopened = AuditSQLiteRepository(SQLiteRuntime(runtime.database_path))
            events = reopened.list_events(2, entity_type="user", entity_id="0")
            self.assertEqual([event["id"] for event in events], ["2", "0"])
            self.assertEqual(events[0]["details"], {"nested": {"index": 2}})
            self.assertEqual(reopened.count_events(("auth.login_failed",), now + timedelta(seconds=1)), 1)
            self.assertEqual(reopened.count_events(), 3)
            self.assertEqual(reopened.list_events(10, events=[]), [])
            self.assertEqual(reopened.count_events(()), 0)


if __name__ == "__main__":
    unittest.main()