"""SQLite access for application tasks."""

from __future__ import annotations

import re

from lib.sqlite_runtime import SQLiteRuntime


class TasksSQLiteRepository:
    COLUMNS = ("id", "title", "description", "priority", "due_date", "status", "created_at", "updated_at")
    UPDATABLE = frozenset({"title", "priority", "due_date", "status", "updated_at"})

    def __init__(self, runtime: SQLiteRuntime) -> None:
        self.runtime = runtime

    def create(self, task: dict) -> None:
        with self.runtime.immediate_transaction() as connection:
            connection.execute(
                "INSERT INTO tasks(id,title,description,priority,due_date,status,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)", tuple(task[name] for name in self.COLUMNS),
            )

    def get(self, task_id: str) -> dict | None:
        with self.runtime.connect() as connection:
            row = connection.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return dict(row) if row else None

    def list(self, status: str | None = None, limit: int = 500) -> list[dict]:
        with self.runtime.connect() as connection:
            if status is None:
                rows = connection.execute("SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
            else:
                rows = connection.execute("SELECT * FROM tasks WHERE status=? ORDER BY created_at DESC LIMIT ?", (status, limit)).fetchall()
        return [dict(row) for row in rows]

    def update(self, task_id: str, changes: dict) -> bool:
        if not changes or not set(changes).issubset(self.UPDATABLE):
            raise ValueError("unsupported task update")
        fields = ",".join(f"{field}=?" for field in changes)
        with self.runtime.immediate_transaction() as connection:
            cursor = connection.execute(f"UPDATE tasks SET {fields} WHERE id=?", (*changes.values(), task_id))
        return cursor.rowcount == 1

    def count(self, statuses: tuple[str, ...] | None = None, exclude: tuple[str, ...] = (),
              due_before: str | None = None) -> int:
        clauses = []
        values = []
        if statuses is not None:
            if not statuses:
                return 0
            clauses.append("status IN (" + ",".join("?" for _ in statuses) + ")")
            values.extend(statuses)
        if exclude:
            clauses.append("(status IS NULL OR status NOT IN (" + ",".join("?" for _ in exclude) + "))")
            values.extend(exclude)
        if due_before is not None:
            clauses.append("due_date<?")
            values.append(due_before)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.runtime.connect() as connection:
            return int(connection.execute("SELECT count(*) FROM tasks" + where, values).fetchone()[0])

    def search(self, text: str, limit: int = 50) -> list[dict]:
        pattern = re.compile(re.escape(text.strip()), re.IGNORECASE)
        with self.runtime.connect() as connection:
            rows = connection.execute("SELECT * FROM tasks ORDER BY created_at DESC")
            found = []
            for row in rows:
                if pattern.search(row["title"] or "") or pattern.search(row["description"] or ""):
                    found.append(dict(row))
                    if len(found) == limit:
                        break
        return found