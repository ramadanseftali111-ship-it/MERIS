import ast
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import (
    SCHEMA_TABLES,
    SOURCE_INDEXES,
    TTL_COLUMNS,
    apply_schema,
    apply_source_indexes,
    cleanup_ttl,
    table_names,
    verify_schema,
    verify_source_indexes,
)


class SQLiteSchemaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.tempdir.name) / "jarvis.sqlite3"
        self.runtime = SQLiteRuntime(self.database_path)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_schema_applies_once_and_twice(self) -> None:
        first = apply_schema(self.runtime)
        second = apply_schema(self.runtime)

        self.assertEqual(first["table_count"], 37)
        self.assertEqual(second["table_count"], 37)
        self.assertEqual(table_names(self.runtime), sorted(SCHEMA_TABLES))
        self.assertEqual(verify_schema(self.runtime)["missing_tables"], [])
        self.assertEqual(verify_schema(self.runtime)["extra_tables"], [])

    def test_source_index_inventory(self) -> None:
        db_path = BACKEND_DIR / "lib" / "db.py"
        tree = ast.parse(db_path.read_text(encoding="utf-8"))
        node = next(
            node.value
            for node in tree.body
            if isinstance(node, ast.AnnAssign)
            and getattr(node.target, "id", None) == "INDEXES"
        )

        def ast_seconds(expression: ast.AST) -> int:
            if isinstance(expression, ast.Constant):
                return int(expression.value)
            if isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Mult):
                return ast_seconds(expression.left) * ast_seconds(expression.right)
            return ast.literal_eval(expression)

        source_rows = []
        for key, group in zip(node.keys, node.values):
            for call in group.elts:
                options = {option.arg: option.value for option in call.keywords}
                kind = "unique" if any(
                    key.arg == "unique"
                    and isinstance(key.value, ast.Constant)
                    and key.value.value is True
                    for key in call.keywords
                ) else ("ttl" if "expireAfterSeconds" in options else "normal")
                fields = tuple(
                    (
                        field.elts[0].value,
                        "DESC" if field.elts[1].id == "DESCENDING" else "ASC",
                    )
                    for field in call.args[0].elts
                )
                ttl = None
                for option in call.keywords:
                    if option.arg == "expireAfterSeconds":
                        ttl = ast_seconds(option.value)
                partial = next(
                    (
                        ast.literal_eval(option.value)
                        for option in call.keywords
                        if option.arg == "partialFilterExpression"
                    ),
                    None,
                )
                source_rows.append((key.value, ast.literal_eval(next(option.value for option in call.keywords if option.arg == "name")), fields, kind, ttl, partial))

        implemented = {
            (
                item[0],
                item[1],
                item[2],
                item[3],
                item[4],
                json.dumps(item[5], sort_keys=True) if item[5] else None,
            )
            for item in SOURCE_INDEXES
        }
        source = {
            (
                item[0],
                item[1],
                item[2],
                item[3],
                item[4],
                json.dumps(item[5], sort_keys=True) if item[5] else None,
            )
            for item in source_rows
        }

        self.assertEqual(len(source_rows), 79)
        self.assertEqual(len(implemented), 79)
        self.assertEqual(source, implemented)

    def test_source_indexes_apply_once_and_twice(self) -> None:
        apply_schema(self.runtime)
        first = apply_source_indexes(self.runtime)
        second = apply_source_indexes(self.runtime)

        self.assertEqual(first["source_index_count"], 79)
        self.assertEqual(second["source_index_count"], 79)
        self.assertEqual(first["distinct_managed_name_count"], 79)

        verification = verify_source_indexes(self.runtime)
        self.assertEqual(verification["source_index_count"], 79)
        self.assertEqual(verification["missing_managed_indexes"], [])

    def test_unique_indexes_and_partial_unique(self) -> None:
        apply_schema(self.runtime)
        apply_source_indexes(self.runtime)

        with self.runtime.connect() as connection:
            connection.execute("INSERT INTO users(id,username) VALUES ('u1','alice')")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("INSERT INTO users(id,username) VALUES ('u2','alice')")

            connection.execute("INSERT INTO users(id,username) VALUES ('u3',NULL)")
            connection.execute("INSERT INTO users(id,username) VALUES ('u4',NULL)")

            connection.execute("INSERT INTO hub_tasks(id,active_key,status,environment) VALUES ('t1','same','queued','desktop')")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("INSERT INTO hub_tasks(id,active_key,status,environment) VALUES ('t2','same','queued','desktop')")

            connection.execute("INSERT INTO hub_tasks(id,active_key,status,environment) VALUES ('n1',NULL,'queued','desktop')")
            connection.execute("INSERT INTO hub_tasks(id,active_key,status,environment) VALUES ('n2',NULL,'queued','desktop')")

    def test_primary_key_and_foreign_key_status(self) -> None:
        apply_schema(self.runtime)

        with self.runtime.connect() as connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("INSERT INTO users(id,username) VALUES (NULL,'pk-null')")

            connection.execute("INSERT INTO users(id,username) VALUES ('u1','first')")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("INSERT INTO users(id,username) VALUES ('u1','second')")

            orphan_count = 0
            # Source DDL intentionally declares no FK for sessions.user_id.
            connection.execute("INSERT INTO sessions(id,user_id) VALUES ('s1','missing')")
            orphan_count = connection.execute("SELECT count(*) FROM sessions WHERE user_id='missing'").fetchone()[0]

        self.assertEqual(orphan_count, 1)

    def test_ttl_cleanup(self) -> None:
        apply_schema(self.runtime)
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

        with self.runtime.connect() as connection:
            for table, column, seconds in TTL_COLUMNS:
                cutoff = now - timedelta(seconds=seconds)
                before = cutoff - timedelta(seconds=1)
                equal = cutoff
                after = cutoff + timedelta(seconds=1)

                connection.execute(
                    f'INSERT INTO "{table}" (id, "{column}") VALUES (?,?)',
                    (f"{table}-before", before.isoformat(timespec="seconds")),
                ) if table not in {"sessions", "login_attempts", "agent_enrollments", "cron_runs", "hub_activity", "model_usage", "hub_webhook_seen", "hub_oauth_states"} else None

        # Use explicit minimal fixture columns for each TTL table.
        with self.runtime.connect() as connection:
            connection.execute("INSERT INTO sessions(id,expires_at) VALUES ('expired','2025-12-31T11:59:59Z')")
            connection.execute("INSERT INTO sessions(id,expires_at) VALUES ('alive','2026-01-02T12:00:00Z')")

            connection.execute("INSERT INTO login_attempts(username,at) VALUES ('old','2025-12-31T10:59:59Z')")
            connection.execute("INSERT INTO login_attempts(username,at) VALUES ('alive','2026-01-01T11:00:01Z')")

            connection.execute("INSERT INTO agent_enrollments(id,expires_at) VALUES ('old','2025-12-25T11:59:59Z')")
            connection.execute("INSERT INTO agent_enrollments(id,expires_at) VALUES ('alive','2026-01-09T12:00:00Z')")

            connection.execute("INSERT INTO cron_runs(run_id,at) VALUES ('old','2025-12-25T11:59:59Z')")
            connection.execute("INSERT INTO cron_runs(run_id,at) VALUES ('alive','2026-01-09T12:00:00Z')")

            connection.execute("INSERT INTO hub_activity(id,at,event) VALUES ('old','2025-10-31T11:59:59Z','old')")
            connection.execute("INSERT INTO hub_activity(id,at,event) VALUES ('alive','2026-01-02T12:00:00Z','alive')")

            connection.execute("INSERT INTO model_usage(source,requested_model,at) VALUES ('old','m','2025-10-01T11:59:59Z')")
            connection.execute("INSERT INTO model_usage(source,requested_model,at) VALUES ('alive','m','2026-02-01T12:00:00Z')")

            connection.execute("INSERT INTO hub_webhook_seen(key,seen_at,expires_at) VALUES ('old','2025-12-31T11:59:59Z','2025-12-31T11:59:59Z')")
            connection.execute("INSERT INTO hub_webhook_seen(key,seen_at,expires_at) VALUES ('alive','2026-01-01T12:00:00Z','2026-01-02T12:00:00Z')")

            connection.execute("INSERT INTO hub_oauth_states(state_hash,expires_at) VALUES ('old','2025-12-31T11:59:59Z')")
            connection.execute("INSERT INTO hub_oauth_states(state_hash,expires_at) VALUES ('alive','2026-01-02T12:00:00Z')")

        deleted = cleanup_ttl(self.runtime, now)

        self.assertEqual(deleted, {
            "sessions": 1,
            "login_attempts": 1,
            "agent_enrollments": 1,
            "cron_runs": 1,
            "hub_activity": 1,
            "model_usage": 1,
            "hub_webhook_seen": 1,
            "hub_oauth_states": 1,
        })

        with self.runtime.connect() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM sessions").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT count(*) FROM hub_webhook_seen").fetchone()[0], 1)

    def test_integrity_and_foreign_key_check(self) -> None:
        apply_schema(self.runtime)
        apply_source_indexes(self.runtime)

        with self.runtime.connect() as connection:
            self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
