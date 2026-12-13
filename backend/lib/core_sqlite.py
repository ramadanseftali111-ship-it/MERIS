"""SQLite repositories for actions, chat, AI agent profiles and voice providers."""

from __future__ import annotations

import json
import re
from datetime import datetime

from lib.sqlite_runtime import SQLiteRuntime


def _text(value) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat(timespec="seconds")
    return str(value)


class ActionsSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def create(self, action: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO actions(id,agent_id,agent_name,kind,risk,target,reason,requested_by,status,requires_target_confirmation,created_at,expires_at,decided_at,decided_by,decision_note,execution_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (action["id"], action["agent_id"], action["agent_name"], action["kind"], action["risk"], action["target"], action["reason"], action["requested_by"], action["status"], int(action["requires_target_confirmation"]), _text(action["created_at"]), _text(action["expires_at"]), None, "", "", "not_executed"))

    def get(self, action_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM actions WHERE id=?", (action_id,)).fetchone()
        return dict(row) if row else None

    def count_pending(self, now: datetime) -> int:
        with self.runtime.connect() as connection:
            return int(connection.execute(
                "SELECT count(*) FROM actions WHERE status='pending_approval' AND expires_at>=?", (_text(now),)
            ).fetchone()[0])

    def list(self, status: str | None = None, limit: int = 500) -> list[dict]:
        with self.runtime.connect() as connection:
            if status:
                rows = connection.execute("SELECT * FROM actions WHERE status=? ORDER BY created_at DESC LIMIT ?", (status, limit)).fetchall()
            else:
                rows = connection.execute("SELECT * FROM actions ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def stats_by_agent(self) -> dict[str, dict]:
        counts: dict[str, dict] = {}
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT agent_id,status,count(*) AS n,max(created_at) AS last FROM actions GROUP BY agent_id,status").fetchall()
        for row in rows:
            agent_id = row["agent_id"]
            c = counts.setdefault(agent_id, {"last": None})
            c[row["status"]] = int(row["n"])
            c["last"] = max(filter(None, [c["last"], row["last"]]), default=None)
        return counts

    def expire(self, now: datetime) -> list[str]:
        with self.runtime.immediate_transaction() as connection:
            rows = connection.execute("SELECT id FROM actions WHERE status='pending_approval' AND expires_at<?", (_text(now),)).fetchall()
            ids = [row["id"] for row in rows]
            if ids:
                connection.execute("UPDATE actions SET status='expired',decided_at=? WHERE status='pending_approval' AND expires_at<?", (_text(now), _text(now)))
            return ids

    def decide(self, action_id: str, status: str, decided_at: datetime, decided_by: str, note: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE actions SET status=?,decided_at=?,decided_by=?,decision_note=? WHERE id=? AND status='pending_approval'",
                                        (status, _text(decided_at), decided_by, note, action_id))
            return cursor.rowcount == 1


class ChatSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def append_many(self, messages: list[dict]) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.executemany("INSERT INTO chat_messages(id,user_id,role,text,provider_name,model,served_model,created_at) VALUES(?,?,?,?,?,?,?,?)",
                [(m["id"], m["user_id"], m["role"], m["text"], m.get("provider_name", ""), m.get("model", ""), m.get("served_model", ""), _text(m["created_at"])) for m in messages])

    def append(self, message: dict) -> None:
        self.append_many([message])

    def recent(self, user_id: str, limit: int) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM chat_messages WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (user_id, limit)).fetchall()
        return [dict(row) for row in rows]

    def search(self, user_id: str, terms: list[str], exclude_ids: set[str], limit: int) -> list[dict]:
        patterns = [re.compile(re.escape(term), re.IGNORECASE) for term in terms]
        matches = []
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM chat_messages WHERE user_id=? ORDER BY created_at DESC", (user_id,))
            for row in rows:
                if row["id"] not in exclude_ids and any(pattern.search(row["text"] or "") for pattern in patterns):
                    matches.append(dict(row))
                    if len(matches) == limit:
                        break
        return matches

    def list(self, user_id: str, limit: int = 100) -> list[dict]:
        return self.recent(user_id, limit)

    def count_all(self) -> int:
        with self.runtime.connect() as connection:
            return int(connection.execute("SELECT count(*) FROM chat_messages").fetchone()[0])

    def count(self, user_id: str) -> int:
        with self.runtime.connect() as connection:
            return int(connection.execute("SELECT count(*) FROM chat_messages WHERE user_id=?", (user_id,)).fetchone()[0])

    def delete(self, message_id: str, user_id: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM chat_messages WHERE id=? AND user_id=?", (message_id, user_id))
            return cursor.rowcount == 1

    def clear(self, user_id: str) -> int:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM chat_messages WHERE user_id=?", (user_id,))
            return cursor.rowcount


class AIAgentsSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def create(self, agent: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO ai_agents(id,name,role,description,provider_id,model,capabilities,duties,enabled,runtime,runs,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (agent["id"], agent["name"], agent["role"], agent["description"], agent.get("provider_id"), agent.get("model"), json.dumps(agent.get("capabilities", [])), json.dumps(agent.get("duties", [])), int(agent["enabled"]), agent.get("runtime", "local"), 0, _text(agent["created_at"]), _text(agent["updated_at"])))

    def get(self, agent_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM ai_agents WHERE id=?", (agent_id,)).fetchone()
        return self._row(row) if row else None

    def list(self) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM ai_agents ORDER BY created_at ASC").fetchall()
        return [self._row(row) for row in rows]

    def update(self, agent_id: str, changes: dict) -> bool:
        allowed = {"name", "role", "description", "provider_id", "model", "capabilities", "duties", "enabled", "runtime", "runs", "updated_at"}
        changes = {key: value for key, value in changes.items() if key in allowed}
        assignments, values = [], []
        for key, value in changes.items():
            assignments.append(f"{key}=?")
            values.append(json.dumps(value) if key in {"capabilities", "duties"} else int(value) if key in {"enabled", "runs"} else value)
        if not assignments:
            return False
        values.append(agent_id)
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE ai_agents SET " + ",".join(assignments) + " WHERE id=?", values)
            return cursor.rowcount == 1

    def delete(self, agent_id: str) -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("DELETE FROM ai_agents WHERE id=?", (agent_id,))
            return cursor.rowcount == 1

    @staticmethod
    def _row(row) -> dict:
        doc = dict(row)
        doc["capabilities"] = json.loads(doc["capabilities"] or "[]")
        doc["duties"] = json.loads(doc["duties"] or "[]")
        doc["enabled"] = bool(doc["enabled"])
        return doc


class StatusChecksSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def create(self, status: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO status_checks(id,client_name,timestamp) VALUES(?,?,?)",
                               (status["id"], status["client_name"], _text(status["timestamp"])))

    def list(self, limit: int = 1000) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM status_checks LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]


class DiagnosticRunsSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def latest(self) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute(
                "SELECT id,actor,results,counts,repairs,pending,summary,duration_ms,created_at "
                "FROM diagnostic_runs ORDER BY created_at DESC LIMIT 1"
            ).fetchone()
        return dict(row) if row else None


class ModelUsageSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def record(self, row: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO model_usage(user_id,source,task,provider_id,provider_name,provider_kind,requested_model,served_model,verified,latency_ms,at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                               (row.get("user_id"), row["source"], row.get("task", ""), row.get("provider_id", ""), row.get("provider_name", ""), row.get("provider_kind", ""), row["requested_model"], row.get("served_model"), int(row.get("verified", False)), row.get("latency_ms", 0), _text(row["at"])))

    def recent(self, user_id: str, limit: int = 10) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT user_id,source,task,provider_id,provider_name,provider_kind,requested_model,served_model,verified,latency_ms,at FROM model_usage WHERE user_id=? OR user_id IS NULL ORDER BY at DESC LIMIT ?", (user_id, limit)).fetchall()
        result = []
        for row in rows:
            doc = dict(row)
            doc["verified"] = bool(doc["verified"])
            result.append(doc)
        return result

    def latest_verified(self, user_id: str) -> dict | None:
        rows = self.recent(user_id, 100)
        return next((row for row in rows if row["verified"]), None)


class AssistantPendingSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def create_many(self, pending: list[dict]) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.executemany("INSERT INTO assistant_pending(id,user_id,summary,level,ops,status,source,result,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                [(p["id"], p["user_id"], p["summary"], p["level"], json.dumps(p.get("ops", [])), p["status"], p.get("source", ""), p.get("result", ""), _text(p["created_at"]), _text(p["expires_at"])) for p in pending])

    def get(self, pending_id: str, user_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM assistant_pending WHERE id=? AND user_id=?", (pending_id, user_id)).fetchone()
        return self._row(row) if row else None

    def list(self, user_id: str, now: datetime) -> list[dict]:
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM assistant_pending WHERE user_id=? AND status='pending' AND expires_at>? ORDER BY created_at DESC LIMIT 20", (user_id, _text(now))).fetchall()
        return [self._row(row) for row in rows]

    def set_status(self, pending_id: str, status: str, result: str = "") -> bool:
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE assistant_pending SET status=?,result=? WHERE id=?", (status, result, pending_id))
            return cursor.rowcount == 1

    @staticmethod
    def _row(row) -> dict:
        doc = dict(row)
        doc["ops"] = json.loads(doc["ops"] or "[]")
        return doc


class VoiceProvidersSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def load(self, slug: str) -> dict:
        with self.runtime.immediate_transaction() as connection:
            row = connection.execute("SELECT * FROM voice_providers WHERE slug=?", (slug,)).fetchone()
            if not row:
                connection.execute("INSERT INTO voice_providers(slug,name,api_key_enc,key_mask,status,last_error,last_tested_at,model_id,default_voice_id,voices) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                   (slug, "ElevenLabs", None, "", "untested", "", None, "eleven_multilingual_v2", "", "[]"))
                row = connection.execute("SELECT * FROM voice_providers WHERE slug=?", (slug,)).fetchone()
        return self._row(row)

    def update(self, slug: str, changes: dict) -> bool:
        if not changes:
            return True
        assignments, values = [], []
        for key, value in changes.items():
            assignments.append(f"{key}=?")
            values.append(json.dumps(value) if key == "voices" else value)
        values.append(slug)
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute("UPDATE voice_providers SET " + ",".join(assignments) + " WHERE slug=?", values)
            return cursor.rowcount == 1

    @staticmethod
    def _row(row) -> dict:
        doc = dict(row)
        doc["voices"] = json.loads(doc["voices"] or "[]")
        return doc
