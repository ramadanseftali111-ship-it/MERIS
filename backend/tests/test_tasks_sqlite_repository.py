import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema
from lib.tasks_sqlite import TasksSQLiteRepository


class TasksSQLiteRepositoryTests(unittest.TestCase):
    def test_create_update_counts_search_and_reopen(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            runtime = SQLiteRuntime(Path(directory) / "tasks.sqlite3")
            apply_schema(runtime)
            repository = TasksSQLiteRepository(runtime)
            for task_id, status, due in (("1", "todo", "2026-01-01"), ("2", "done", None)):
                repository.create({"id": task_id, "title": "Görev [1]", "description": "açıklama", "priority": "high",
                                   "due_date": due, "status": status, "created_at": f"2026-01-0{task_id}T00:00:00+00:00",
                                   "updated_at": f"2026-01-0{task_id}T00:00:00+00:00"})
            self.assertEqual(repository.count(), 2)
            self.assertEqual(repository.count(statuses=("todo", "in_progress")), 1)
            self.assertEqual(repository.count(exclude=("done", "cancelled"), due_before="2026-01-02"), 1)
            self.assertEqual(len(repository.search("GÖREV [1]")), 2)
            self.assertEqual(repository.search("[2]"), [])
            self.assertTrue(repository.update("1", {"due_date": None, "status": "done"}))
            self.assertFalse(repository.update("missing", {"status": "done"}))
            reopened = TasksSQLiteRepository(SQLiteRuntime(runtime.database_path))
            self.assertIsNone(reopened.get("1")["due_date"])
            self.assertEqual(len(reopened.list(status="done")), 2)
            with self.assertRaises(ValueError):
                repository.update("1", {"id=1; DROP TABLE users;--": "x"})


if __name__ == "__main__":
    unittest.main()