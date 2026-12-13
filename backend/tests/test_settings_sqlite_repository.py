import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.settings_sqlite import SettingsSQLiteRepository
from lib.settings_store import get_system, get_user, set_system_section, set_user_section
from lib.auth_store import get_auth_repository
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema


class SettingsSQLiteRepositoryTests(unittest.TestCase):
    def test_isolation_updates_and_reopen(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            runtime = SQLiteRuntime(Path(directory) / "settings.sqlite3")
            apply_schema(runtime)
            repository = SettingsSQLiteRepository(runtime)
            self.assertEqual(repository.get_user("missing"), {})
            self.assertEqual(repository.get_system(), {})
            repository.set_user("one", "general", {"accent": "cyan"})
            repository.set_user("one", "voice", {"voice_name": "Türkçe"})
            repository.set_user("two", "general", {"accent": "ice"})
            repository.set_system("permissions", {"file_read": False})
            repository.set_system("ai_routing", {"enabled": False})
            repository.set_system("permissions", {"file_read": True})
            reopened = SettingsSQLiteRepository(SQLiteRuntime(runtime.database_path))
            self.assertEqual(reopened.get_user("one"), {"general": {"accent": "cyan"}, "voice": {"voice_name": "Türkçe"}})
            self.assertEqual(reopened.get_user("two"), {"general": {"accent": "ice"}})
            self.assertEqual(reopened.get_system(), {"permissions": {"file_read": True}, "ai_routing": {"enabled": False}})
            with self.assertRaises(ValueError):
                repository.set_user("one", "general=1; DROP TABLE users;--", {})


class SettingsStoreIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_store_defaults_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict("os.environ", {"JARVIS_SQLITE_PATH": str(Path(directory) / "settings.sqlite3")}):
                get_auth_repository.cache_clear()
                self.assertEqual((await get_user("one")).general.accent, "blue")
                await set_user_section("one", "general", {"accent": "cyan"})
                await set_system_section("permissions", {"file_read": False})
                get_auth_repository.cache_clear()
                self.assertEqual((await get_user("one")).general.accent, "cyan")
                self.assertFalse((await get_system()).permissions.file_read)
                self.assertTrue((await get_system()).permissions.file_write)
                get_auth_repository.cache_clear()


if __name__ == "__main__":
    unittest.main()