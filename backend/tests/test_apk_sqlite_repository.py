import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.apk_sqlite import APKSQLiteRepository
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema


class APKSQLiteRepositoryTests(unittest.TestCase):
    def test_metadata_and_file_storage_are_separate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            runtime = SQLiteRuntime(Path(directory) / "jarvis.sqlite3")
            apply_schema(runtime)
            repository = APKSQLiteRepository(runtime)
            apk = {"id": "apk-1", "filename": "demo.apk", "size": 4, "sha256": "abc", "valid_apk": True,
                   "package_name": "com.demo", "version_name": "1.0", "version_code": "1", "min_sdk": "21",
                   "label": "Demo", "notes": "", "device_status": "not_connected", "uploaded_by": "admin",
                   "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            repository.create(apk)
            data = b"APK!"
            repository.file_path("apk-1").write_bytes(data)
            self.assertEqual(repository.get_by_sha256("abc")["filename"], "demo.apk")
            self.assertEqual(repository.file_path("apk-1").read_bytes(), data)
            reopened = APKSQLiteRepository(runtime)
            self.assertEqual(reopened.list()[0]["id"], "apk-1")
            self.assertTrue(reopened.delete("apk-1"))
            self.assertFalse(reopened.file_path("apk-1").exists())
            self.assertIsNone(reopened.get("apk-1"))


if __name__ == "__main__":
    unittest.main()
