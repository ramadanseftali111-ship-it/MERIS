import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.sqlite_runtime import SQLiteRuntime


class SQLiteRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.tempdir.name) / "jarvis.sqlite3"
        self.runtime = SQLiteRuntime(self.database_path)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_database_file_creation(self) -> None:
        with self.runtime.connect() as connection:
            connection.execute("CREATE TABLE sample(id INTEGER PRIMARY KEY, value TEXT)")
            connection.execute("INSERT INTO sample(value) VALUES ('ok')")

        self.assertTrue(self.database_path.is_file())
        self.assertGreater(self.database_path.stat().st_size, 0)

    def test_connection_open_and_close(self) -> None:
        with self.runtime.connect() as connection:
            self.assertEqual(connection.execute("SELECT 1").fetchone()[0], 1)

        with self.runtime.connect() as connection:
            self.assertEqual(connection.execute("SELECT 1").fetchone()[0], 1)

    def test_wal_and_busy_timeout(self) -> None:
        health = self.runtime.health_check()
        self.assertEqual(health["journal_mode"].lower(), "wal")
        self.assertEqual(health["busy_timeout_ms"], 5000)

    def test_foreign_keys(self) -> None:
        with self.runtime.connect() as connection:
            connection.executescript("""
                CREATE TABLE parent(id INTEGER PRIMARY KEY);
                CREATE TABLE child(id INTEGER PRIMARY KEY, parent_id INTEGER,
                    FOREIGN KEY(parent_id) REFERENCES parent(id));
            """)
            connection.execute("INSERT INTO parent(id) VALUES (1)")

        with self.runtime.connect() as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("INSERT INTO child(id,parent_id) VALUES (1,99)")

    def test_transaction_rollback(self) -> None:
        with self.runtime.connect() as connection:
            connection.execute("CREATE TABLE tx(id INTEGER PRIMARY KEY, value TEXT)")

        try:
            with self.runtime.immediate_transaction() as connection:
                connection.execute("INSERT INTO tx(value) VALUES ('kept')")
                raise RuntimeError("force rollback")
        except RuntimeError:
            pass

        with self.runtime.connect() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM tx").fetchone()[0], 0)

    def test_begin_immediate(self) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS immediate(id INTEGER PRIMARY KEY)")
            connection.execute("INSERT INTO immediate(id) VALUES (1)")

        with self.runtime.connect() as connection:
            self.assertEqual(connection.execute("SELECT id FROM immediate").fetchone()[0], 1)

    def test_json_query(self) -> None:
        with self.runtime.connect() as connection:
            connection.execute("CREATE TABLE json_data(id INTEGER PRIMARY KEY, payload TEXT)")
            connection.execute("INSERT INTO json_data(payload) VALUES (?)", ('{"ok":true}',))
            result = connection.execute("SELECT json_extract(payload, '$.ok') FROM json_data").fetchone()[0]

        self.assertEqual(result, 1)

    def test_returning(self) -> None:
        with self.runtime.connect() as connection:
            connection.execute("CREATE TABLE returning_test(id INTEGER PRIMARY KEY, value TEXT)")
            row = connection.execute(
                "INSERT INTO returning_test(value) VALUES ('ok') RETURNING id, value"
            ).fetchone()

        self.assertEqual(row["id"], 1)
        self.assertEqual(row["value"], "ok")

    def test_backup_and_restore(self) -> None:
        with self.runtime.connect() as connection:
            connection.execute("CREATE TABLE backup_test(id INTEGER PRIMARY KEY, value TEXT)")
            connection.execute("INSERT INTO backup_test(value) VALUES ('before')")

        backup_path = Path(self.tempdir.name) / "jarvis-backup.sqlite3"
        returned_backup = self.runtime.backup_to(backup_path)
        self.assertEqual(returned_backup, backup_path)

        with self.runtime.connect() as connection:
            connection.execute("INSERT INTO backup_test(value) VALUES ('after')")

        self.runtime.restore_from(backup_path)

        with self.runtime.connect() as connection:
            values = [row[0] for row in connection.execute("SELECT value FROM backup_test ORDER BY id")]

        self.assertEqual(values, ["before"])

    def test_runtime_features(self) -> None:
        result = self.runtime.check_runtime()
        self.assertEqual(result["json_supported"], True)
        self.assertEqual(result["returning_supported"], True)
        self.assertEqual(result["foreign_keys_supported"], True)
        self.assertEqual(result["begin_immediate_supported"], True)
        self.assertEqual(result["backup_supported"], True)


if __name__ == "__main__":
    unittest.main()
