import asyncio
import sqlite3
import sys
import threading
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.auth_sqlite import AuthSQLiteRepository
from lib.auth_store import cleanup_auth_loop, get_auth_repository
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema, default_schema_path


class AuthSQLiteRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.tempdir.name) / "jarvis.sqlite3"
        self.runtime = SQLiteRuntime(self.database_path)
        apply_schema(self.runtime)
        self.repo = AuthSQLiteRepository(self.runtime)

    def tearDown(self) -> None:
        get_auth_repository.cache_clear()
        self.tempdir.cleanup()

    def test_opt_in_store_initializes_and_reopens_same_database(self) -> None:
        with patch.dict("os.environ", {"JARVIS_SQLITE_PATH": str(self.database_path)}):
            repository = get_auth_repository()
            repository.create_user(username="persisted", display_name="", password_hash="hash")
            get_auth_repository.cache_clear()
            self.assertIsNotNone(get_auth_repository().find_user_by_username("persisted"))

    def test_concurrent_first_access_initializes_store_once(self) -> None:
        get_auth_repository.cache_clear()
        barrier = threading.Barrier(4)

        def initialize(_index: int) -> AuthSQLiteRepository:
            barrier.wait()
            return get_auth_repository()

        with patch.dict("os.environ", {"JARVIS_SQLITE_PATH": str(self.database_path)}), \
             patch("lib.auth_store.apply_schema", wraps=apply_schema) as schema:
            with ThreadPoolExecutor(max_workers=4) as pool:
                repositories = list(pool.map(initialize, range(4)))
            self.assertTrue(all(repository is repositories[0] for repository in repositories))
            self.assertEqual(schema.call_count, 1)

    def test_frozen_schema_path_uses_packaged_data_directory(self) -> None:
        with patch.object(sys, "frozen", True, create=True), patch.object(sys, "_MEIPASS", self.tempdir.name, create=True):
            self.assertEqual(default_schema_path(), Path(self.tempdir.name) / "architecture" / "sqlite_validation" / "source_schema.sql")

    def test_ensure_instance_id_is_stable_and_preserves_setup_marker(self) -> None:
        first = self.repo.ensure_instance_id()
        second = self.repo.ensure_instance_id()
        self.assertEqual(first, second)
        self.repo.create_first_admin(username="owner", display_name="Owner", password_hash="hash")
        self.assertEqual(self.repo.ensure_instance_id(), first)

    def test_cleanup_expired_auth_removes_only_expired_records(self) -> None:
        now = datetime.now(timezone.utc)
        user = self.repo.create_user(username="ttl", display_name="TTL", password_hash="hash")
        self.repo.create_session(token_hash="expired", csrf="csrf", user_id=user["id"], created_at=now - timedelta(minutes=31), expires_at=now + timedelta(hours=1))
        self.repo.create_session(token_hash="live", csrf="csrf", user_id=user["id"], created_at=now, expires_at=now + timedelta(hours=1))
        self.repo.note_login_failure("old", "127.0.0.1", now - timedelta(hours=2))
        self.repo.note_login_failure("new", "127.0.0.1", now)
        deleted = self.repo.cleanup_expired_auth(now)
        self.assertEqual(deleted["sessions"], 1)
        self.assertEqual(deleted["login_attempts"], 1)
        self.assertIsNone(self.repo.find_session_by_token_hash("expired"))
        self.assertIsNotNone(self.repo.find_session_by_token_hash("live"))

    def test_cleanup_loop_uses_configured_idle_timeout(self) -> None:
        now = datetime.now(timezone.utc)
        user = self.repo.create_user(username="configured", display_name="", password_hash="hash")
        self.repo.create_session(token_hash="configured", csrf="csrf", user_id=user["id"],
                                 created_at=now - timedelta(minutes=45), expires_at=now + timedelta(hours=1))
        with patch.dict("os.environ", {"SESSION_IDLE_MINUTES": "60"}), \
             patch("lib.auth_store.get_auth_repository", return_value=self.repo), \
             patch("lib.auth_store.asyncio.sleep", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(cleanup_auth_loop())
        self.assertIsNotNone(self.repo.find_session_by_token_hash("configured"))

    def test_needs_first_admin_reflects_admin_and_setup_marker(self) -> None:
        self.assertTrue(self.repo.needs_first_admin())
        admin = self.repo.create_first_admin(username="admin", display_name="", password_hash="hash")
        self.assertIsNotNone(admin)
        self.assertFalse(self.repo.needs_first_admin())
        with self.runtime.immediate_transaction() as connection:
            connection.execute("DELETE FROM users")
        self.assertFalse(self.repo.needs_first_admin())

    def test_instance_id_after_first_admin_preserves_setup(self) -> None:
        self.repo.create_first_admin(username="admin", display_name="", password_hash="hash")
        instance_id = self.repo.ensure_instance_id()
        self.assertTrue(instance_id)
        self.assertEqual(self.repo.ensure_instance_id(), instance_id)
        self.assertFalse(self.repo.needs_first_admin())

    def test_instance_id_before_first_admin_is_preserved(self) -> None:
        instance_id = self.repo.ensure_instance_id()
        self.assertIsNotNone(self.repo.create_first_admin(username="admin", display_name="", password_hash="hash"))
        self.assertEqual(self.repo.ensure_instance_id(), instance_id)
        self.assertFalse(self.repo.needs_first_admin())

    def test_create_first_admin_atomic_and_permanent(self) -> None:
        barrier = threading.Barrier(2)
        outcomes = []

        def create(index: int) -> None:
            barrier.wait()
            outcomes.append(self.repo.create_first_admin(
                username=f"admin{index}", display_name="Admin", password_hash="hash"
            ))

        threads = [threading.Thread(target=create, args=(index,)) for index in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(outcomes), 2)
        self.assertEqual(sum(user is not None for user in outcomes), 1)
        self.assertEqual(len(self.repo.list_users()), 1)
        with self.runtime.immediate_transaction() as connection:
            connection.execute("DELETE FROM users")
        self.assertIsNone(self.repo.create_first_admin(username="another", display_name="", password_hash="hash"))

    def test_create_first_admin_rolls_back_claim_on_insert_failure(self) -> None:
        self.repo.create_user(username="taken", display_name="", password_hash="hash")
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.create_first_admin(username="taken", display_name="", password_hash="hash")
        admin = self.repo.create_first_admin(username="newadmin", display_name="", password_hash="hash")
        self.assertEqual(admin["role"], "admin")

    def test_create_first_admin_rejects_existing_admin(self) -> None:
        self.repo.create_user(username="admin", display_name="", password_hash="hash", role="admin", disabled=True)
        self.assertIsNone(self.repo.create_first_admin(username="another", display_name="", password_hash="hash"))

    def test_create_first_admin_preserves_existing_instance(self) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO instance(_id,instance_id,setup_done) VALUES('self','instance-1',0)")
        admin = self.repo.create_first_admin(username="admin", display_name="", password_hash="hash")
        self.assertEqual(admin["display_name"], "admin")
        with self.runtime.connect() as connection:
            instance = connection.execute("SELECT instance_id,setup_done,setup_at FROM instance WHERE _id='self'").fetchone()
        self.assertEqual(instance["instance_id"], "instance-1")
        self.assertEqual(instance["setup_done"], 1)
        self.assertIsNotNone(instance["setup_at"])

    def test_create_first_admin_rejects_closed_setup_without_admin(self) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO instance(_id,setup_done) VALUES('self',1)")
        self.assertIsNone(self.repo.create_first_admin(username="admin", display_name="", password_hash="hash"))
        self.assertEqual(self.repo.list_users(), [])

    def test_create_first_admin_validates_required_fields(self) -> None:
        for username, password_hash in (("  ", "hash"), ("admin", "")):
            with self.subTest(username=username), self.assertRaises(ValueError):
                self.repo.create_first_admin(username=username, display_name="", password_hash=password_hash)
        with self.runtime.connect() as connection:
            self.assertIsNone(connection.execute("SELECT * FROM instance WHERE _id='self'").fetchone())

    def test_create_and_find_user(self) -> None:
        user = self.repo.create_user(
            username=" Owner ",
            display_name="Owner",
            password_hash="argon2-test-hash",
            role="admin",
        )

        self.assertEqual(user["username"], "owner")
        self.assertEqual(self.repo.find_user_by_id(user["id"])["username"], "owner")
        self.assertEqual(self.repo.find_user_by_username("OWNER")["id"], user["id"])

    def test_duplicate_username_and_missing_fields(self) -> None:
        self.repo.create_user(username="alice", display_name="Alice", password_hash="hash-a")

        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.create_user(username="alice", display_name="Alice", password_hash="hash-b")

        with self.assertRaises(ValueError):
            self.repo.create_user(username="", display_name="No Name", password_hash="hash")

        with self.assertRaises(ValueError):
            self.repo.create_user(username="missinghash", display_name="Missing", password_hash="")

    def test_password_update_disabled_and_session_cleanup(self) -> None:
        user = self.repo.create_user(username="bob", display_name="Bob", password_hash="old-hash")
        now = datetime.now(timezone.utc)

        self.assertTrue(self.repo.update_password(user["id"], "new-hash", must_change_password=True))
        updated = self.repo.find_user_by_id(user["id"])
        self.assertEqual(updated["password_hash"], "new-hash")
        self.assertEqual(updated["must_change_password"], 1)

        self.repo.create_session(token_hash="hash1", csrf="csrf1", user_id=user["id"], expires_at=now + timedelta(hours=1))
        self.repo.create_session(token_hash="hash2", csrf="csrf2", user_id=user["id"], expires_at=now + timedelta(hours=1))

        self.assertTrue(self.repo.set_disabled(user["id"], True))
        disabled = self.repo.find_user_by_id(user["id"])
        self.assertEqual(disabled["disabled"], 1)

        with self.runtime.connect() as connection:
            session_count = connection.execute("SELECT count(*) FROM sessions WHERE user_id=?", (user["id"],)).fetchone()[0]
        self.assertEqual(session_count, 0)

    def test_set_must_change_password_preserves_hash_and_sessions(self) -> None:
        user = self.repo.create_user(username="flag", display_name="Flag", password_hash="original")
        session = self.repo.create_session(
            token_hash="flag-session", csrf="csrf", user_id=user["id"],
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        self.assertTrue(self.repo.set_must_change_password(user["id"], True))
        updated = self.repo.find_user_by_id(user["id"])
        self.assertEqual(updated["must_change_password"], 1)
        self.assertEqual(updated["password_hash"], "original")
        self.assertIsNotNone(self.repo.find_session_by_id(session["id"]))
        self.assertTrue(self.repo.set_must_change_password(user["id"], False))
        self.assertEqual(self.repo.find_user_by_id(user["id"])["must_change_password"], 0)
        self.assertFalse(self.repo.set_must_change_password("missing", True))

    def test_validate_session_valid_and_missing(self) -> None:
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        user = self.repo.create_user(username="valid", display_name="Valid", password_hash="hash")
        session = self.repo.create_session(
            token_hash="valid", csrf="csrf", user_id=user["id"],
            created_at=now - timedelta(minutes=1), expires_at=now + timedelta(hours=1),
        )
        result = self.repo.validate_session("valid", now, 30)
        self.assertEqual(result.status, "valid")
        self.assertEqual(result.user["id"], user["id"])
        self.assertEqual(result.session["id"], session["id"])
        self.assertEqual(self.repo.find_session_by_id(session["id"])["last_seen_at"], now.isoformat(timespec="seconds"))
        for token in ("", "unknown"):
            result = self.repo.validate_session(token, now, 30)
            self.assertEqual((result.status, result.session, result.user), ("session_missing", None, None))
        with self.assertRaises(ValueError):
            self.repo.validate_session("", now, -1)

    def test_validate_session_expired_preserves_audit_identity(self) -> None:
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        for reason in ("idle", "absolute"):
            with self.subTest(reason=reason):
                session = self.repo.create_session(
                    token_hash=reason, csrf="csrf", user_id="missing-user",
                    created_at=now - timedelta(minutes=30) if reason == "idle" else now,
                    expires_at=now if reason == "absolute" else now + timedelta(hours=1),
                )
                result = self.repo.validate_session(reason, now, 30)
                self.assertEqual(result.status, "expired")
                self.assertEqual((result.session["id"], result.session["user_id"]), (session["id"], "missing-user"))
                self.assertIsNone(result.user)
                self.assertIsNone(self.repo.find_session_by_id(session["id"]))
                self.assertEqual(self.repo.validate_session(reason, now, 30).status, "session_missing")

    def test_validate_session_missing_and_disabled_users(self) -> None:
        now = datetime.now(timezone.utc)
        user = self.repo.create_user(username="disabled", display_name="", password_hash="hash", disabled=True)
        for status, user_id in (("user_missing", "missing"), ("user_disabled", user["id"])):
            with self.subTest(status=status):
                session = self.repo.create_session(
                    token_hash=status, csrf="csrf", user_id=user_id,
                    created_at=now, expires_at=now + timedelta(hours=1),
                )
                result = self.repo.validate_session(status, now, 30)
                self.assertEqual(result.status, status)
                self.assertEqual(result.session["id"], session["id"])
                self.assertEqual(result.user["id"] if result.user else None, user_id if status == "user_disabled" else None)
                self.assertIsNone(self.repo.find_session_by_id(session["id"]))

    def test_count_active_sessions_expiry_idle_and_boundaries(self) -> None:
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        user = self.repo.create_user(username="count", display_name="", password_hash="hash")
        for token, seen, expiry in (
            ("active", now - timedelta(minutes=29), now + timedelta(hours=1)),
            ("idle-boundary", now - timedelta(minutes=30), now + timedelta(hours=1)),
            ("absolute-boundary", now, now),
            ("absolute-expired", now, now - timedelta(seconds=1)),
            ("idle-expired", now - timedelta(minutes=31), now + timedelta(hours=1)),
        ):
            self.repo.create_session(token_hash=token, csrf="csrf", user_id=user["id"], created_at=seen, expires_at=expiry)
        self.assertEqual(self.repo.count_active_sessions(now, 30), 1)
        self.assertEqual(self.repo.count_active_sessions(now.astimezone(timezone(timedelta(hours=3))), 30), 1)
        self.assertEqual(self.repo.count_active_sessions(now + timedelta(minutes=1, microseconds=1), 30), 0)
        self.assertIsNotNone(self.repo.find_session_by_token_hash("idle-expired"))
        with self.assertRaises(ValueError):
            self.repo.count_active_sessions(now, -1)

    def test_session_create_find_touch_delete_and_expiry(self) -> None:
        user = self.repo.create_user(username="carol", display_name="Carol", password_hash="hash")
        now = datetime.now(timezone.utc)

        session = self.repo.create_session(
            token_hash="session-token-hash",
            csrf="session-csrf",
            user_id=user["id"],
            expires_at=now + timedelta(hours=1),
            ip="127.0.0.1",
            user_agent="unittest",
        )

        found = self.repo.find_session_by_token_hash("session-token-hash")
        self.assertEqual(found["id"], session["id"])

        future = now + timedelta(minutes=5)
        self.assertTrue(self.repo.touch_session(session["id"], future))

        deleted_expired = self.repo.delete_expired_sessions(now + timedelta(hours=2))
        self.assertEqual(deleted_expired, 1)
        self.assertIsNone(self.repo.find_session_by_id(session["id"]))

    def test_delete_other_user_sessions(self) -> None:
        user = self.repo.create_user(username="dave", display_name="Dave", password_hash="hash")
        now = datetime.now(timezone.utc)

        keep = self.repo.create_session(token_hash="keep", csrf="keep", user_id=user["id"], expires_at=now + timedelta(hours=1))
        self.repo.create_session(token_hash="other", csrf="other", user_id=user["id"], expires_at=now + timedelta(hours=1))

        deleted = self.repo.delete_sessions_for_user(user["id"], except_session_id=keep["id"])
        self.assertEqual(deleted, 1)
        self.assertIsNotNone(self.repo.find_session_by_id(keep["id"]))

    def test_login_failure_limit_and_clear(self) -> None:
        now = datetime.now(timezone.utc)

        for index in range(5):
            self.repo.note_login_failure("baduser", "127.0.0.1", now - timedelta(minutes=index))

        counts = self.repo.count_login_failures("baduser", "127.0.0.1", now - timedelta(minutes=15))
        self.assertEqual(counts["by_username"], 5)
        self.assertEqual(counts["by_ip"], 5)

        cleared = self.repo.clear_login_failures("baduser")
        self.assertEqual(cleared, 5)

        counts_after = self.repo.count_login_failures("baduser", "127.0.0.1", now - timedelta(minutes=15))
        self.assertEqual(counts_after["by_username"], 0)

    def test_login_attempt_ttl_cleanup(self) -> None:
        now = datetime.now(timezone.utc)
        self.repo.note_login_failure("old", "127.0.0.1", now - timedelta(hours=2))
        self.repo.note_login_failure("new", "127.0.0.1", now)

        deleted = self.repo.purge_login_attempts_before(now - timedelta(hours=1))
        self.assertEqual(deleted, 1)

    def test_auth_ttl_cleanup_removes_only_expired_records(self) -> None:
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        user = self.repo.create_user(username="ttl", display_name="", password_hash="hash")
        self.repo.create_session(token_hash="expired", csrf="csrf", user_id=user["id"], created_at=now,
                                 expires_at=now)
        self.repo.create_session(token_hash="active", csrf="csrf", user_id=user["id"], created_at=now,
                                 expires_at=now + timedelta(seconds=1))
        self.repo.note_login_failure("old", "ip", now - timedelta(hours=1))
        self.repo.note_login_failure("new", "ip", now - timedelta(minutes=59))
        self.assertEqual(self.repo.cleanup_expired_auth(now), {"sessions": 1, "login_attempts": 1})
        self.assertIsNone(self.repo.find_session_by_token_hash("expired"))
        self.assertIsNotNone(self.repo.find_session_by_token_hash("active"))
        self.assertEqual(self.repo.count_login_failures("new", "ip", now - timedelta(hours=1))["by_ip"], 1)

    def test_login_failure_timestamps_normalize_to_utc(self) -> None:
        instant = datetime(2026, 5, 1, 23, 30, tzinfo=timezone.utc)
        offset_time = instant.astimezone(timezone(timedelta(hours=2)))

        failure = self.repo.note_login_failure("offset-user", "127.0.0.1", offset_time)

        self.assertEqual(failure["at"], instant.isoformat(timespec="seconds"))

    def test_password_update_revokes_other_sessions_but_keeps_current(self) -> None:
        user = self.repo.create_user(username="pwchange", display_name="PW", password_hash="old")
        now = datetime.now(timezone.utc)
        current = self.repo.create_session(token_hash="current", csrf="csrf-current", user_id=user["id"], expires_at=now + timedelta(hours=1))
        self.repo.create_session(token_hash="other", csrf="csrf-other", user_id=user["id"], expires_at=now + timedelta(hours=1))

        updated = self.repo.update_password_and_revoke_sessions(
            user["id"], "new-password-hash", except_session_id=current["id"], must_change_password=True
        )
        self.assertTrue(updated)
        self.assertIsNotNone(self.repo.find_session_by_id(current["id"]))
        self.assertIsNone(self.repo.find_session_by_token_hash("other"))

    def test_password_update_revokes_every_session_when_requested(self) -> None:
        user = self.repo.create_user(username="pwrevoke", display_name="PW", password_hash="old")
        now = datetime.now(timezone.utc)
        self.repo.create_session(token_hash="one", csrf="csrf-one", user_id=user["id"], expires_at=now + timedelta(hours=1))
        self.repo.create_session(token_hash="two", csrf="csrf-two", user_id=user["id"], expires_at=now + timedelta(hours=1))

        self.assertTrue(self.repo.update_password_and_revoke_sessions(user["id"], "new-hash"))
        with self.runtime.connect() as connection:
            count = connection.execute("SELECT count(*) FROM sessions WHERE user_id=?", (user["id"],)).fetchone()[0]
        self.assertEqual(count, 0)

    def test_idle_and_absolute_expiry_are_independent(self) -> None:
        user = self.repo.create_user(username="expiry", display_name="Expiry", password_hash="hash")
        now = datetime.now(timezone.utc)

        idle_only = self.repo.create_session(token_hash="idle", csrf="csrf-idle", user_id=user["id"], expires_at=now + timedelta(hours=8), created_at=now - timedelta(minutes=31))
        absolute_only = self.repo.create_session(token_hash="absolute", csrf="csrf-absolute", user_id=user["id"], expires_at=now - timedelta(seconds=1), created_at=now)

        self.assertIsNone(self.repo.find_usable_session("idle", now, idle_minutes=30))
        self.assertIsNone(self.repo.find_usable_session("absolute", now, idle_minutes=30))
        self.assertIsNone(self.repo.find_session_by_id(idle_only["id"]))
        self.assertIsNone(self.repo.find_session_by_id(absolute_only["id"]))

    def test_idle_expiry_only_when_absolute_expiry_is_future(self) -> None:
        user = self.repo.create_user(username="idleonly", display_name="Idle", password_hash="hash")
        now = datetime.now(timezone.utc)
        session = self.repo.create_session(
            token_hash="idle-only-token",
            csrf="idle-only-csrf",
            user_id=user["id"],
            expires_at=now + timedelta(hours=8),
            created_at=now - timedelta(minutes=31),
        )

        self.assertIsNone(self.repo.find_usable_session("idle-only-token", now, idle_minutes=30))
        self.assertIsNone(self.repo.find_session_by_id(session["id"]))

    def test_missing_user_session_is_deleted_during_validation(self) -> None:
        now = datetime.now(timezone.utc)
        session = self.repo.create_session(
            token_hash="missing-user-token",
            csrf="missing-user-csrf",
            user_id="missing-user",
            expires_at=now + timedelta(hours=1),
        )

        self.assertIsNone(self.repo.find_usable_session("missing-user-token", now, idle_minutes=30))
        self.assertIsNone(self.repo.find_session_by_id(session["id"]))

    def test_absolute_expiry_only_when_idle_window_is_fresh(self) -> None:
        user = self.repo.create_user(username="absoluteonly", display_name="Absolute", password_hash="hash")
        now = datetime.now(timezone.utc)
        session = self.repo.create_session(
            token_hash="absolute-only-token",
            csrf="absolute-only-csrf",
            user_id=user["id"],
            expires_at=now - timedelta(seconds=1),
            created_at=now,
        )

        self.assertIsNone(self.repo.find_usable_session("absolute-only-token", now, idle_minutes=30))
        self.assertIsNone(self.repo.find_session_by_id(session["id"]))

    def test_concurrent_duplicate_username(self) -> None:
        barrier = threading.Barrier(2)
        outcomes = {}

        def create(index: int) -> None:
            barrier.wait()
            try:
                user = self.repo.create_user(username="concurrent", display_name=f"User {index}", password_hash=f"hash-{index}")
                outcomes[index] = ("created", user["id"])
            except sqlite3.IntegrityError:
                outcomes[index] = ("duplicate", None)

        threads = [threading.Thread(target=create, args=(index,)) for index in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(sorted(value[0] for value in outcomes.values()), ["created", "duplicate"])
        with self.runtime.connect() as connection:
            count = connection.execute("SELECT count(*) FROM users WHERE username='concurrent'").fetchone()[0]
        self.assertEqual(count, 1)

    def test_disabling_missing_user_does_not_delete_orphan_sessions(self) -> None:
        now = datetime.now(timezone.utc)
        self.repo.create_session(
            token_hash="orphan-token",
            csrf="orphan-csrf",
            user_id="missing-user",
            expires_at=now + timedelta(hours=1),
        )

        self.assertFalse(self.repo.set_disabled("missing-user", True))
        self.assertIsNotNone(self.repo.find_session_by_token_hash("orphan-token"))


if __name__ == "__main__":
    unittest.main()
