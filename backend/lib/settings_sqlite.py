"""SQLite storage for user and system settings sections."""

import json
from datetime import datetime, timezone

from lib.sqlite_runtime import SQLiteRuntime


class SettingsSQLiteRepository:
    USER_SECTIONS = frozenset({"general", "voice", "conversation"})
    SYSTEM_SECTIONS = frozenset({"permissions", "internet", "security", "ai_default", "ai_routing"})

    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def _get(self, table: str, key: str, value: str, sections: frozenset[str]) -> dict:
        with self.runtime.connect() as connection:
            row = connection.execute(f"SELECT * FROM {table} WHERE {key}=?", (value,)).fetchone()
        return {section: json.loads(row[section]) for section in sections if row and row[section] is not None}

    def get_user(self, user_id: str) -> dict:
        return self._get("user_settings", "user_id", user_id, self.USER_SECTIONS)

    def get_system(self) -> dict:
        return self._get("system_settings", "_id", "global", self.SYSTEM_SECTIONS)

    def _set(self, table: str, key: str, identity: str, section: str, value: dict, allowed: frozenset[str]) -> None:
        if section not in allowed:
            raise ValueError("unsupported settings section")
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                f"INSERT INTO {table}({key},{section},updated_at) VALUES(?,?,?) "
                f"ON CONFLICT({key}) DO UPDATE SET {section}=excluded.{section},updated_at=excluded.updated_at",
                (identity, json.dumps(value, ensure_ascii=False), datetime.now(timezone.utc).isoformat()),
            )

    def set_user(self, user_id: str, section: str, value: dict) -> None:
        self._set("user_settings", "user_id", user_id, section, value, self.USER_SECTIONS)

    def set_system(self, section: str, value: dict) -> None:
        self._set("system_settings", "_id", "global", section, value, self.SYSTEM_SECTIONS)