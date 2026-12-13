"""SQLite repositories for automation, memory and AI model data."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from lib.sqlite_runtime import SQLiteRuntime


def text(value) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat(timespec="seconds")
    return str(value)


class AutomationSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def create(self, automation: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO automations(id,title,task_title,task_description,task_priority,schedule_type,time,weekdays,day_of_month,run_date,timezone,enabled,next_run_at,last_run_at,run_count,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (automation["id"], automation["title"], automation["task_title"], automation["task_description"], automation["task_priority"], automation["schedule_type"], automation["time"],
                 json.dumps(automation.get("weekdays", [])), automation.get("day_of_month"), automation.get("run_date"), automation["timezone"], int(automation["enabled"]),
                 text(automation["next_run_at"]) if automation.get("next_run_at") else None,
                 text(automation["last_run_at"]) if automation.get("last_run_at") else None,
                 automation.get("run_count", 0), automation.get("created_by", ""), text(automation["created_at"]), text(automation["updated_at"])),
            )

    def list_due(self, now: datetime) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM automations WHERE enabled=1 AND next_run_at<=?", (text(now),)).fetchall()
        return [self._automation(row) for row in rows]

    def claim(self, automation_id: str, expected_next: str, next_run: str | None, now: datetime) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE automations SET next_run_at=?,last_run_at=?,run_count=run_count+1,updated_at=? WHERE id=? AND next_run_at=?",
                (text(next_run) if next_run else None, text(now), text(now), automation_id, expected_next),
            )
            return cursor.rowcount == 1

    def get(self, automation_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM automations WHERE id=?", (automation_id,)).fetchone()
        return self._automation(row) if row else None

    def list(self) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM automations ORDER BY created_at ASC").fetchall()
        return [self._automation(row) for row in rows]

    def replace(self, automation: dict) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(
                "UPDATE automations SET title=?,task_title=?,task_description=?,task_priority=?,schedule_type=?,time=?,weekdays=?,day_of_month=?,run_date=?,timezone=?,enabled=?,next_run_at=?,last_run_at=?,run_count=?,created_by=?,updated_at=? WHERE id=?",
                (automation["title"], automation["task_title"], automation["task_description"], automation["task_priority"], automation["schedule_type"], automation["time"], json.dumps(automation.get("weekdays", [])), automation.get("day_of_month"), automation.get("run_date"), automation["timezone"], int(automation["enabled"]),
                 text(automation["next_run_at"]) if automation.get("next_run_at") else None,
                 text(automation["last_run_at"]) if automation.get("last_run_at") else None,
                 automation.get("run_count", 0), automation.get("created_by", ""), text(automation["updated_at"]), automation["id"]),
            )
            return cursor.rowcount == 1

    def set_enabled(self, automation_id: str, enabled: bool, next_run: str | None, now: datetime) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE automations SET enabled=?,next_run_at=?,updated_at=? WHERE id=?", (int(enabled), text(next_run) if next_run else None, text(now), automation_id))
            return cursor.rowcount == 1

    def touch_run(self, automation_id: str, run_at: datetime) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE automations SET last_run_at=?,run_count=run_count+1,updated_at=? WHERE id=?", (text(run_at), text(run_at), automation_id))
            return cursor.rowcount == 1

    def delete(self, automation_id: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM automations WHERE id=?", (automation_id,))
            return cursor.rowcount == 1

    def count_enabled(self) -> int:
        with self.runtime.connect() as connection:
            return int(connection.execute("SELECT count(*) FROM automations WHERE enabled=1").fetchone()[0])

    def note_cron(self, run_id: str, at: datetime) -> bool:
        with self.runtime.immediate_transaction() as connection:
            try:
                connection.execute("INSERT INTO cron_runs(run_id,at) VALUES(?,?)", (run_id, text(at)))
                return True
            except Exception:
                return False

    def list_runs(self, limit: int = 30) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM automation_runs ORDER BY run_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def append_run(self, run: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO automation_runs(id,automation_id,automation_title,run_at,trigger,status,task_id,task_title,error) VALUES(?,?,?,?,?,?,?,?,?)",
                (run["id"], run["automation_id"], run["automation_title"], text(run["run_at"]), run["trigger"], run["status"], run.get("task_id"), run.get("task_title"), run.get("error")),
            )

    def _automation(self, row) -> dict:
        doc = dict(row)
        doc["enabled"] = bool(doc["enabled"])
        doc["weekdays"] = json.loads(doc["weekdays"] or "[]")
        for field in ("next_run_at", "last_run_at"):
            if doc[field] == "":
                doc[field] = None
        return doc


class MemorySQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def create(self, entry: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO memory_entries(id,user_id,kind,content,tags,source,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                               (entry["id"], entry["user_id"], entry["kind"], entry["content"], json.dumps(entry.get("tags", []), ensure_ascii=False), entry.get("source", "manual"), text(entry["created_at"]), text(entry["updated_at"])))

    def list(self, user_id: str, kind: str | None = None, limit: int = 500) -> list[dict]:
        if kind:
            sql, values = "SELECT * FROM memory_entries WHERE user_id=? AND kind=? ORDER BY created_at DESC LIMIT ?", (user_id, kind, limit)
        else:
            sql, values = "SELECT * FROM memory_entries WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (user_id, limit)
        with self.runtime.connect() as connection:
            rows = connection.execute(sql, values).fetchall()
        return [self._entry(row) for row in rows]

    def get(self, entry_id: str, user_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM memory_entries WHERE id=? AND user_id=?", (entry_id, user_id)).fetchone()
        return self._entry(row) if row else None

    def update(self, entry_id: str, user_id: str, changes: dict, now: datetime) -> bool:
        allowed = {"kind", "content", "tags", "source"}
        changes = {key: value for key, value in changes.items() if key in allowed}
        if not changes:
            return False
        assignments, values = [], []
        for key, value in changes.items():
            assignments.append(f"{key}=?")
            values.append(json.dumps(value, ensure_ascii=False) if key == "tags" else value)
        assignments.append("updated_at=?")
        values.extend((text(now), entry_id, user_id))
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE memory_entries SET " + ",".join(assignments) + " WHERE id=? AND user_id=?", values)
            return cursor.rowcount == 1

    def delete(self, entry_id: str, user_id: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM memory_entries WHERE id=? AND user_id=?", (entry_id, user_id))
            return cursor.rowcount == 1

    def count_all(self) -> int:
        with self.runtime.connect() as connection:
            return int(connection.execute("SELECT count(*) FROM memory_entries").fetchone()[0])

    def count_by_kind(self, user_id: str) -> dict[str, int]:
        with self.runtime.connect() as connection:
            rows = connection.execute(
                "SELECT kind,count(*) AS total FROM memory_entries WHERE user_id=? GROUP BY kind", (user_id,)
            ).fetchall()
        return {row["kind"]: row["total"] for row in rows}

    def clear(self, user_id: str) -> int:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM memory_entries WHERE user_id=?", (user_id,))
            return cursor.rowcount

    def delete_probe(self, user_id: str, probe: str) -> int:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM memory_entries WHERE user_id=? AND content LIKE ?", (user_id, f"%{probe}%"))
            return cursor.rowcount

    def search(self, user_id: str, query: str, limit: int = 50) -> list[dict]:
        needle = query.lower()
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM memory_entries WHERE user_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
        return [self._entry(row) for row in rows if needle in (row["content"] or "").lower() or needle in (row["tags"] or "").lower()][:limit]

    def search_content_terms(self, user_id: str, terms: list[str], limit: int) -> list[dict]:
        patterns = [re.compile(re.escape(term), re.IGNORECASE) for term in terms]
        matches = []
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM memory_entries WHERE user_id=? ORDER BY created_at DESC", (user_id,))
            for row in rows:
                if any(pattern.search(row["content"] or "") for pattern in patterns):
                    matches.append(self._entry(row))
                    if len(matches) == limit:
                        break
        return matches

    def _entry(self, row) -> dict:
        doc = dict(row)
        doc["tags"] = json.loads(doc["tags"] or "[]")
        return doc


class AIProvidersSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def list(self) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM ai_providers ORDER BY created_at DESC").fetchall()
        return [self._provider(row) for row in rows]

    def get_slug(self, slug: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM ai_providers WHERE slug=?", (slug,)).fetchone()
        return self._provider(row) if row else None

    def get_id(self, provider_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM ai_providers WHERE id=?", (provider_id,)).fetchone()
        return self._provider(row) if row else None

    def update(self, provider_id: str, changes: dict) -> bool:
        allowed = {"name", "endpoint_url", "model", "models", "api_key_enc", "key_mask", "enabled", "builtin", "status", "last_tested_at", "last_latency_ms", "last_error", "updated_at"}
        changes = {key: value for key, value in changes.items() if key in allowed}
        if not changes:
            return True
        assignments, values = [], []
        for key, value in changes.items():
            assignments.append(f"{key}=?")
            if key == "models":
                values.append(json.dumps(value, ensure_ascii=False))
            elif key == "last_tested_at" or key == "updated_at":
                values.append(text(value) if value else None)
            else:
                values.append(value)
        values.append(provider_id)
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE ai_providers SET " + ",".join(assignments) + " WHERE id=?", values)
            return cursor.rowcount == 1

    def add_models(self, slug: str, models: list[str]) -> bool:
        provider = self.get_slug(slug)
        if not provider:
            return False
        merged = list(dict.fromkeys([*provider["models"], *models]))
        return self.update(provider["id"], {"models": merged, "updated_at": datetime.now(timezone.utc)})

    def delete(self, provider_id: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM ai_providers WHERE id=?", (provider_id,))
            return cursor.rowcount == 1

    def upsert_seed(self, provider: dict) -> bool:
        with self.runtime.immediate_transaction() as connection:
            existing = connection.execute("SELECT id FROM ai_providers WHERE slug=?", (provider["slug"],)).fetchone()
            if existing:
                return False
            connection.execute(
                "INSERT INTO ai_providers(id,slug,name,kind,endpoint_url,model,models,has_key,key_mask,api_key_enc,enabled,builtin,status,last_tested_at,last_latency_ms,last_error,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (provider["id"], provider["slug"], provider["name"], provider["kind"], provider["endpoint_url"], provider["model"], json.dumps(provider.get("models", []), ensure_ascii=False),
                 int(bool(provider.get("api_key_enc"))), provider.get("key_mask", ""), provider.get("api_key_enc"), int(provider.get("enabled", True)), int(provider.get("builtin", False)), provider.get("status", "untested"),
                 text(provider["last_tested_at"]) if provider.get("last_tested_at") else None,
                 provider.get("last_latency_ms"), provider.get("last_error", ""), text(provider["created_at"]), text(provider["updated_at"])),
            )
            return True

    def _provider(self, row) -> dict:
        doc = dict(row)
        doc["models"] = json.loads(doc["models"] or "[]")
        doc["enabled"] = bool(doc["enabled"])
        doc["builtin"] = bool(doc["builtin"])
        for field in ("last_tested_at", "created_at", "updated_at"):
            value = doc.get(field)
            if value:
                parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                doc[field] = parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            else:
                doc[field] = None
        return doc
