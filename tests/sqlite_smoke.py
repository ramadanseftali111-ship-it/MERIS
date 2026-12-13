from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path


def main() -> int:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if sys.platform == "win32" and local_app_data:
        db_path = Path(local_app_data) / "com.ramadan.jarvis.sqlite-smoke" / "db" / "jarvis.sqlite3"
    else:
        db_path = Path(os.environ.get("JARVIS_SMOKE_PATH", "/tmp/com.ramadan.jarvis.sqlite-smoke/db/jarvis.sqlite3"))

    db_path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(db_path, isolation_level=None)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=5000")
    connection.execute("CREATE TABLE IF NOT EXISTS smoke(id INTEGER PRIMARY KEY, value TEXT)")
    connection.execute("INSERT INTO smoke(value) VALUES ('persisted')")
    connection.commit()
    connection.close()

    reopened = sqlite3.connect(db_path)
    values = [row[0] for row in reopened.execute("SELECT value FROM smoke ORDER BY id")]
    integrity = reopened.execute("PRAGMA integrity_check").fetchone()[0]
    reopened.close()

    returning_connection = sqlite3.connect(':memory:')
    returning_connection.execute('CREATE TABLE return_test(id INTEGER PRIMARY KEY, value TEXT)')
    returned_row = returning_connection.execute("INSERT INTO return_test(value) VALUES ('ok') RETURNING id, value").fetchone()
    returning_connection.close()

    result = {
        "python_version": sys.version.split()[0],
        "sqlite_version": sqlite3.sqlite_version,
        "backup_supported": hasattr(sqlite3.Connection, "backup"),
        "json_supported": bool(sqlite3.connect(':memory:').execute("SELECT json_valid('{\"ok\":true}')").fetchone()[0]),
        "returning_supported": returned_row is not None,
        "database_path": str(db_path),
        "values": values,
        "integrity_check": integrity,
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0 if values and integrity == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
