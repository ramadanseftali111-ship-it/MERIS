import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lib import security
from lib.auth_store import get_auth_repository
from routers import auth, tasks as tasks_router

OWNER_PASSWORD = "Owner-Password-123"
OPERATOR_PASSWORD = "Operator-Password-123"


class PersonalTasksApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {
            "JARVIS_MODE": "desktop", "JARVIS_COOKIE_SECURE": "false",
            "JARVIS_SQLITE_PATH": str(Path(self.tempdir.name) / "db.sqlite3"),
        })
        self.environment.start()
        get_auth_repository.cache_clear()
        self.patches = [
            patch.object(auth, "record", new_callable=AsyncMock),
            patch.object(security, "record", new_callable=AsyncMock),
            patch.object(tasks_router, "record", new_callable=AsyncMock),
        ]
        for item in self.patches:
            item.start()
        app = FastAPI()
        app.include_router(auth.router, prefix="/api")
        # No extra dependency here on purpose: the tasks router must protect itself.
        app.include_router(tasks_router.router, prefix="/api")
        self.client = TestClient(app)
        self.repository = get_auth_repository()

    def tearDown(self) -> None:
        self.client.close()
        for item in self.patches:
            item.stop()
        get_auth_repository.cache_clear()
        self.environment.stop()
        self.tempdir.cleanup()

    # ---------- helpers ----------
    def _csrf(self) -> str:
        return self.client.cookies.get("jarvis_csrf") or ""

    def _headers(self) -> dict:
        return {"X-CSRF-Token": self._csrf()}

    def _setup_owner(self) -> None:
        response = self.client.post("/api/auth/setup", json={"username": "owner", "password": OWNER_PASSWORD})
        self.assertEqual(response.status_code, 201, response.text)

    def _create_user(self, username: str, password: str, role: str = "operator") -> dict:
        return self.repository.create_user(username=username, display_name=username.title(),
                                           password_hash=security.hash_password(password), role=role)

    def _login(self, username: str, password: str) -> None:
        response = self.client.post("/api/auth/login", json={"username": username, "password": password},
                                    headers=self._headers())
        self.assertEqual(response.status_code, 200, response.text)

    def _create_task(self, title: str, **extra) -> dict:
        response = self.client.post("/api/tasks", json={"title": title, **extra}, headers=self._headers())
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    # ---------- tests ----------
    def test_unauthenticated_requests_are_401(self) -> None:
        for method, path in (("get", "/api/tasks"), ("post", "/api/tasks"), ("get", "/api/tasks/x"),
                             ("patch", "/api/tasks/x"), ("delete", "/api/tasks/x"), ("patch", "/api/tasks/x/status")):
            kwargs = {}
            if method in ("post", "patch"):
                kwargs["json"] = {"title": "x", "status": "todo"}
            response = getattr(self.client, method)(path, **kwargs)
            self.assertEqual(response.status_code, 401, f"{method} {path} -> {response.status_code}")

    def test_crud_on_own_tasks(self) -> None:
        self._setup_owner()
        task = self._create_task("alışveriş")
        self.assertEqual(len(self.client.get("/api/tasks").json()), 1)
        self.assertEqual(self.client.get(f"/api/tasks/{task['id']}").json()["title"], "alışveriş")
        edited = self.client.patch(f"/api/tasks/{task['id']}", json={"title": "alışveriş listesi"}, headers=self._headers())
        self.assertEqual(edited.json()["title"], "alışveriş listesi")
        status = self.client.patch(f"/api/tasks/{task['id']}/status", json={"status": "done"}, headers=self._headers())
        self.assertEqual(status.json()["status"], "done")
        self.assertEqual(self.client.delete(f"/api/tasks/{task['id']}", headers=self._headers()).status_code, 204)
        self.assertEqual(self.client.get(f"/api/tasks/{task['id']}").status_code, 404)

    def test_cross_user_isolation(self) -> None:
        self._setup_owner()
        operator = self._create_user("operator", OPERATOR_PASSWORD)
        owner_task = self._create_task("owner gizli görevi")

        self._login("operator", OPERATOR_PASSWORD)
        self.assertEqual(self.client.get("/api/tasks").json(), [])
        self.assertEqual(self.client.get(f"/api/tasks/{owner_task['id']}").status_code, 404)
        self.assertEqual(self.client.patch(f"/api/tasks/{owner_task['id']}", json={"title": "hack"},
                                           headers=self._headers()).status_code, 404)
        self.assertEqual(self.client.patch(f"/api/tasks/{owner_task['id']}/status", json={"status": "done"},
                                           headers=self._headers()).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/tasks/{owner_task['id']}", headers=self._headers()).status_code, 404)
        operator_task = self._create_task("operator görevi")

        self._login("owner", OWNER_PASSWORD)
        titles = [t["title"] for t in self.client.get("/api/tasks").json()]
        self.assertEqual(titles, ["owner gizli görevi"])
        self.assertEqual(self.client.get(f"/api/tasks/{operator_task['id']}").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/tasks/{operator_task['id']}", headers=self._headers()).status_code, 404)

        # both tasks still exist, each for its owner
        self.assertEqual(len(self.repository.runtime and __import__("lib.tasks_sqlite", fromlist=["x"]).TasksSQLiteRepository(self.repository.runtime).list(operator["id"])), 1)

    def test_client_supplied_user_id_is_ignored(self) -> None:
        self._setup_owner()
        owner = self.repository.find_user_by_username("owner")
        other = self._create_user("other", OPERATOR_PASSWORD)
        task = self._create_task("benim görevim", user_id=other["id"])
        self.assertEqual(self.client.get(f"/api/tasks/{task['id']}").status_code, 200)
        self.assertEqual(self.client.get("/api/tasks").json()[0]["id"], task["id"])
        from lib.tasks_sqlite import TasksSQLiteRepository
        repo = TasksSQLiteRepository(self.repository.runtime)
        self.assertIsNotNone(repo.get(task["id"], owner["id"]))
        self.assertIsNone(repo.get(task["id"], other["id"]))

    def test_legacy_unowned_task_is_invisible(self) -> None:
        self._setup_owner()
        self._create_user("operator", OPERATOR_PASSWORD)
        from lib.tasks_sqlite import TasksSQLiteRepository
        legacy = {"id": "legacy", "user_id": None, "title": "eski görev", "description": "", "priority": "low",
                  "due_date": None, "status": "todo", "created_at": "2026-01-01T00:00:00+00:00",
                  "updated_at": "2026-01-01T00:00:00+00:00"}
        TasksSQLiteRepository(self.repository.runtime).create(legacy)
        self.assertEqual(self.client.get("/api/tasks").json(), [])
        self._login("operator", OPERATOR_PASSWORD)
        self.assertEqual(self.client.get("/api/tasks").json(), [])
        self.assertEqual(self.client.get("/api/tasks/legacy").status_code, 404)


if __name__ == "__main__":
    unittest.main()
