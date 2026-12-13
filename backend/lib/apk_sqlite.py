"""APK metadata and local filesystem repository; large binaries never enter SQLite."""

from __future__ import annotations

import json
from pathlib import Path

from lib.sqlite_runtime import SQLiteRuntime


class APKSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime
        self.files_dir = runtime.database_path.parent / "files" / "apks"
        self.files_dir.mkdir(parents=True, exist_ok=True)

    def create(self, apk: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO apks(id,filename,size,sha256,valid_apk,package_name,version_name,version_code,min_sdk,label,notes,device_status,uploaded_by,uploaded_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (apk["id"], apk["filename"], apk["size"], apk["sha256"], int(apk.get("valid_apk", True)), apk.get("package_name", ""), apk.get("version_name", ""), apk.get("version_code", ""), apk.get("min_sdk", ""), apk.get("label", ""), apk.get("notes", ""), apk.get("device_status", "not_connected"), apk["uploaded_by"], apk["uploaded_at"]),
            )

    def get(self, apk_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM apks WHERE id=?", (apk_id,)).fetchone()
        return dict(row) if row else None

    def get_by_sha256(self, digest: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM apks WHERE sha256=?", (digest,)).fetchone()
        return dict(row) if row else None

    def storage_stats(self) -> dict:
        db_size = self.runtime.database_path.stat().st_size if self.runtime.database_path.exists() else 0
        with self.runtime.connect() as connection:
            apk_count = int(connection.execute("SELECT count(*) FROM apks").fetchone()[0])
            table_count = int(connection.execute("SELECT count(*) FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()[0])
        return {"dataSize": db_size, "storageSize": db_size, "indexSize": 0, "collections": table_count, "apk_count": apk_count}

    def list(self, limit: int = 200) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM apks ORDER BY uploaded_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def update(self, apk_id: str, changes: dict) -> bool:
        allowed = {"filename", "size", "sha256", "valid_apk", "package_name", "version_name", "version_code", "min_sdk", "label", "notes", "device_status", "uploaded_by", "uploaded_at"}
        changes = {key: value for key, value in changes.items() if key in allowed}
        if not changes:
            return False
        assignments, values = [], []
        for key, value in changes.items():
            assignments.append(f"{key}=?")
            values.append(int(value) if key == "valid_apk" else value)
        values.append(apk_id)
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE apks SET " + ",".join(assignments) + " WHERE id=?", values)
            return cursor.rowcount == 1

    def delete(self, apk_id: str) -> bool:
        apk = self.get(apk_id)
        if not apk:
            return False
        path = self.file_path(apk_id)
        if path.exists():
            path.unlink()
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM apks WHERE id=?", (apk_id,))
            return cursor.rowcount == 1

    def file_path(self, apk_id: str) -> Path:
        return self.files_dir / f"{apk_id}.apk"
