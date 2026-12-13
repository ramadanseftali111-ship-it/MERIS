"""SQLite access for append-only audit events."""

import json
from datetime import datetime

from lib.sqlite_runtime import SQLiteRuntime


class AuditSQLiteRepository:
    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def append(self, event: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO audit_events(id,timestamp,actor,event,entity_type,entity_id,summary,details) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (event["id"], event["timestamp"], event["actor"], event["event"], event["entity_type"],
                 event["entity_id"], event["summary"], json.dumps(event["details"], ensure_ascii=False)),
            )

    def list_events(self, limit: int, entity_type: str | None = None, entity_id: str | None = None,
                    events: list[str] | None = None) -> list[dict]:
        clauses = []
        values = []
        if entity_type:
            clauses.append("entity_type=?")
            values.append(entity_type)
        if entity_id:
            clauses.append("entity_id=?")
            values.append(entity_id)
        if events is not None:
            if not events:
                return []
            clauses.append("event IN (" + ",".join("?" for _ in events) + ")")
            values.extend(events)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.runtime.connect() as connection:
            rows = connection.execute(
                "SELECT id,timestamp,actor,event,entity_type,entity_id,summary,details FROM audit_events"
                + where + " ORDER BY timestamp DESC LIMIT ?", (*values, limit),
            ).fetchall()
        result = [dict(row) for row in rows]
        for event in result:
            event["details"] = json.loads(event["details"]) if event["details"] is not None else {}
        return result

    def count_events(self, events: tuple[str, ...] | None = None, since: datetime | None = None) -> int:
        if events is not None and not events:
            return 0
        clauses = []
        values = []
        if events is not None:
            clauses.append("event IN (" + ",".join("?" for _ in events) + ")")
            values.extend(events)
        if since is not None:
            clauses.append("timestamp>=?")
            values.append(since.isoformat())
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.runtime.connect() as connection:
            return int(connection.execute("SELECT count(*) FROM audit_events" + where, values).fetchone()[0])