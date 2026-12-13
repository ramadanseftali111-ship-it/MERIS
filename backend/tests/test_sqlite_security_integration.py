import os
import io
import sys
import tempfile
import threading
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request
from lib import security
from lib.auth_store import get_auth_repository
from routers import auth
from routers import agents
from routers import automations
from routers import apks
from routers import ai
from routers import chat
from routers import machine
from routers import audit as audit_router, security as security_router
from routers import tasks as tasks_router
from routers import voice_providers
from routers import system as system_router
from routers import hub


def request_with_cookie(token: str, method: str = "GET", csrf: str = "") -> Request:
    headers = [(b"cookie", f"jarvis_session={token}".encode())]
    if csrf:
        headers.append((b"x-csrf-token", csrf.encode()))
    return Request({"type": "http", "method": method, "path": "/api/auth/me", "headers": headers,
                    "client": ("127.0.0.1", 1234), "server": ("localhost", 80), "scheme": "http",
                    "query_string": b""})


class SQLiteSecurityIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {"JARVIS_SQLITE_PATH": str(Path(self.tempdir.name) / "db.sqlite3")})
        self.environment.start()
        get_auth_repository.cache_clear()
        self.repository = get_auth_repository()
        self.audit = patch.object(security, "record", new_callable=AsyncMock)
        self.record = self.audit.start()

    def tearDown(self) -> None:
        self.audit.stop()
        get_auth_repository.cache_clear()
        self.environment.stop()
        self.tempdir.cleanup()

    async def test_session_hash_csrf_and_expiry_audit(self) -> None:
        user = self.repository.create_user(username="owner", display_name="Owner", password_hash=security.hash_password("password-123456"))
        token, csrf, _ = await security.create_session(user, request_with_cookie(""))
        session = self.repository.find_session_by_token_hash(security.sha256(token))
        self.assertIsNotNone(session)
        self.assertNotEqual(session["token_hash"], token)
        self.assertEqual((await security.load_session(request_with_cookie(token)))[1]["id"], user["id"])
        with self.assertRaises(HTTPException) as error:
            await security.require_session(request_with_cookie(token, "POST"))
        self.assertEqual(error.exception.status_code, 403)
        self.assertEqual((await security.require_session(request_with_cookie(token, "POST", csrf)))[1]["id"], user["id"])
        now = datetime.now(timezone.utc)
        self.repository.touch_session(session["id"], now - timedelta(minutes=31))
        self.assertIsNone(await security.load_session(request_with_cookie(token)))
        self.assertEqual(self.record.await_args.kwargs["event"], "auth.session_expired")
        self.assertEqual(self.record.await_args.kwargs["entity_id"], session["id"])

    async def test_failure_limits_and_clear(self) -> None:
        for _ in range(5):
            await security.note_failure("owner", "127.0.0.1")
        self.assertTrue(await security.login_locked("owner", "127.0.0.2"))
        await security.clear_failures("owner")
        self.assertFalse(await security.login_locked("owner", "127.0.0.2"))
        for index in range(20):
            await security.note_failure(f"user-{index}", "127.0.0.1")
        self.assertTrue(await security.login_locked("other", "127.0.0.1"))


class SQLiteAuthApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {
            "JARVIS_MODE": "desktop", "JARVIS_COOKIE_SECURE": "false",
            "JARVIS_SQLITE_PATH": str(Path(self.tempdir.name) / "db.sqlite3"),
        })
        self.environment.start()
        get_auth_repository.cache_clear()
        self.auth_audit = patch.object(auth, "record", new_callable=AsyncMock)
        self.security_audit = patch.object(security, "record", new_callable=AsyncMock)
        self.auth_audit.start()
        self.security_audit.start()
        app = FastAPI()
        app.include_router(auth.router, prefix="/api")
        app.include_router(audit_router.router, prefix="/api")
        app.include_router(security_router.router, prefix="/api")
        app.include_router(tasks_router.router, prefix="/api", dependencies=[Depends(security.require_user)])
        app.include_router(voice_providers.router, prefix="/api")
        app.include_router(agents.router, prefix="/api")
        app.include_router(system_router.router, prefix="/api", dependencies=[Depends(security.require_user)])
        app.include_router(hub.router, prefix="/api", dependencies=[Depends(security.require_user)])
        app.include_router(machine.router, prefix="/api", dependencies=[Depends(security.require_user)])
        app.include_router(automations.router, prefix="/api", dependencies=[Depends(security.require_user)])
        app.include_router(apks.router, prefix="/api", dependencies=[Depends(security.require_user)])
        app.include_router(chat.router, prefix="/api", dependencies=[Depends(security.require_user)])
        app.include_router(ai.router, prefix="/api", dependencies=[Depends(security.require_user)])
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        self.security_audit.stop()
        self.auth_audit.stop()
        get_auth_repository.cache_clear()
        self.environment.stop()
        self.tempdir.cleanup()

    def setup_owner(self) -> None:
        self.assertEqual(self.client.get("/api/auth/setup").json(), {"needs_setup": True, "mode": "desktop"})
        response = self.client.post("/api/auth/setup", json={"username": "owner", "password": "Owner-Password-123"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["user"]["role"], "admin")
        self.assertIn("HttpOnly", response.headers.get_list("set-cookie")[0])
        self.client.headers["X-CSRF-Token"] = self.client.cookies["jarvis_csrf"]

    def test_voice_settings_and_connection_test_use_sqlite(self) -> None:
        self.setup_owner()
        with patch.object(voice_providers, "encrypt", return_value="encrypted-key"), \
             patch.object(voice_providers, "decrypt", return_value="secret-key-value"), \
             patch.object(voice_providers, "list_voices", new_callable=AsyncMock) as list_voices:
            list_voices.return_value = [{"id": "voice-1", "name": "Test"}]
            updated = self.client.put("/api/voice-providers/elevenlabs", json={"api_key": "secret-key-value"})
            self.assertEqual(updated.status_code, 200)
            self.assertTrue(updated.json()["configured"])
            self.assertNotIn("secret-key-value", updated.text)
            tested = self.client.post("/api/voice-providers/elevenlabs/test")
            self.assertEqual(tested.status_code, 200)
            self.assertEqual(tested.json()["status"], "ok")
            self.assertEqual(tested.json()["default_voice_id"], "voice-1")
            get_auth_repository.cache_clear()
            self.assertEqual(self.client.get("/api/voice-providers").json()[0]["voices"][0]["id"], "voice-1")

    def test_system_status_counts_sqlite_data(self) -> None:
        self.setup_owner()
        self.assertEqual(self.client.post("/api/tasks", json={"title": "SQLite task"}).status_code, 201)
        response = self.client.get("/api/system/status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["database"], "connected")
        self.assertEqual(response.json()["tasks_total"], 1)
        self.assertEqual(response.json()["tasks_open"], 1)
        self.assertEqual(response.json()["agents_total"], 0)

    def test_ai_provider_crud_and_duplicate_use_sqlite(self) -> None:
        self.setup_owner()
        created = self.client.post("/api/ai/providers", json={
            "slug": "custom-test", "name": "Custom", "kind": "custom",
            "endpoint_url": "https://example.com/v1/chat/completions", "model": "test-model",
            "models": ["test-model"]})
        self.assertEqual(created.status_code, 201)
        provider_id = created.json()["id"]
        duplicate = self.client.post("/api/ai/providers", json={
            "slug": "custom-test", "name": "Duplicate", "kind": "custom",
            "endpoint_url": "https://example.com/v1/chat/completions", "model": "test-model",
            "models": ["test-model"]})
        self.assertEqual(duplicate.status_code, 409)
        updated = self.client.patch(f"/api/ai/providers/{provider_id}", json={"name": "Custom Updated", "enabled": False})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["name"], "Custom Updated")
        overview = self.client.get("/api/ai/overview")
        self.assertEqual(overview.status_code, 200)
        self.assertTrue(any(provider["id"] == provider_id for provider in overview.json()["providers"]))

    def test_machine_storage_uses_sqlite_counts(self) -> None:
        self.setup_owner()
        response = self.client.get("/api/machine/storage")
        self.assertEqual(response.status_code, 200)
        jarvis = response.json()["jarvis"]
        self.assertEqual(jarvis["apk_count"], 0)
        self.assertEqual(jarvis["apk_bytes"], 0)
        self.assertGreaterEqual(jarvis["collections"], 30)

    def test_hub_agent_list_and_detail_use_sqlite(self) -> None:
        self.setup_owner()
        response = self.client.get("/api/hub/agents")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json())
        agent = response.json()[0]
        detail = self.client.get(f"/api/hub/agents/{agent['slug']}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["slug"], agent["slug"])

    def test_hub_task_enqueue_deduplicates_through_api(self) -> None:
        self.setup_owner()
        payload = {"agent_slug": "crm", "op": "customers.summary", "input": {}}
        first = self.client.post("/api/hub/tasks", json=payload)
        self.assertEqual(first.status_code, 201)
        second = self.client.post("/api/hub/tasks", json=payload)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(first.json()["id"], second.json()["id"])
        detail = self.client.get("/api/hub/agents/crm")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["queued"], 1)

    def test_automation_create_list_run_and_disable(self) -> None:
        self.setup_owner()
        created = self.client.post("/api/automations", json={"title": "Daily", "task_title": "Check",
                                   "schedule_type": "daily", "time": "09:00", "timezone": "UTC"})
        self.assertEqual(created.status_code, 201)
        automation_id = created.json()["id"]
        listed = self.client.get("/api/automations")
        self.assertEqual(listed.status_code, 200)
        self.assertIsNone(listed.json()[0]["last_run_at"])
        run = self.client.post(f"/api/automations/{automation_id}/run")
        self.assertEqual(run.status_code, 200)
        self.assertEqual(run.json()["status"], "created")
        disabled = self.client.patch(f"/api/automations/{automation_id}/enabled", json={"enabled": False})
        self.assertEqual(disabled.status_code, 200)
        self.assertIsNone(disabled.json()["next_run_at"])

    def test_apk_upload_download_and_delete(self) -> None:
        self.setup_owner()
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr("AndroidManifest.xml", b"manifest")
            archive.writestr("classes.dex", b"dex")
        uploaded = self.client.post("/api/apks", files={"file": ("test.apk", payload.getvalue(), "application/octet-stream")})
        self.assertEqual(uploaded.status_code, 201)
        apk_id = uploaded.json()["id"]
        downloaded = self.client.get(f"/api/apks/{apk_id}/download")
        self.assertEqual(downloaded.status_code, 200)
        self.assertEqual(downloaded.content, payload.getvalue())
        self.assertEqual(self.client.delete(f"/api/apks/{apk_id}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/apks/{apk_id}/download").status_code, 404)

    def test_chat_greeting_and_history_survive_reopen(self) -> None:
        self.setup_owner()
        first = self.client.post("/api/chat/greeting")
        self.assertEqual(first.status_code, 200)
        second = self.client.post("/api/chat/greeting")
        self.assertEqual(second.status_code, 200)
        get_auth_repository.cache_clear()
        history = self.client.get("/api/chat/history")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.json()), 2)
        self.assertEqual(history.json()[0]["text"], first.json()["text"])

    def test_chat_search_and_recall_find_older_messages(self) -> None:
        from lib.core_sqlite import ChatSQLiteRepository
        from lib.data_sqlite import MemorySQLiteRepository

        self.setup_owner()
        user_id = self.client.get("/api/auth/me").json()["user"]["id"]
        runtime = get_auth_repository().runtime
        now = datetime.now(timezone.utc)
        messages = [{"id": f"message-{index}", "user_id": user_id, "role": "user",
                     "text": "important keyword" if index == 0 else "unrelated",
                     "created_at": now + timedelta(seconds=index)} for index in range(105)]
        ChatSQLiteRepository(runtime).append_many(messages)
        MemorySQLiteRepository(runtime).create({"id": "memory", "user_id": user_id, "kind": "fact",
                                               "content": "Important fact", "tags": [], "source": "manual",
                                               "created_at": now, "updated_at": now})
        history = self.client.get("/api/chat/history", params={"q": "keyword", "limit": 1})
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json()[0]["id"], "message-0")
        recalled = self.client.get("/api/chat/recall", params={"q": "important keyword"})
        self.assertEqual(recalled.status_code, 200)
        self.assertEqual(recalled.json()["messages"][0]["id"], "message-0")
        self.assertEqual(recalled.json()["entries"][0]["id"], "memory")

    def test_capability_catalog_reads_sqlite_plugins(self) -> None:
        from lib.agents_sqlite import PluginsSQLiteRepository
        from lib.capabilities import catalog
        import asyncio

        self.setup_owner()
        now = datetime.now(timezone.utc)
        PluginsSQLiteRepository(get_auth_repository().runtime).create({
            "id": "plugin", "slug": "demo", "name": "Demo", "version": "1.0.0", "description": "",
            "category": "general", "capabilities": [{"key": "read", "name": "Read", "description": ""}],
            "enabled": True, "connection_status": "disconnected", "created_at": now, "updated_at": now,
        })
        user = self.client.get("/api/auth/me").json()["user"]
        result = asyncio.run(catalog(user))
        self.assertIn("plugin:demo:read", [entry.id for entry in result])

    def test_application_lifespan_and_worker_start(self) -> None:
        import server

        async def startup_state():
            await server.app.state.index_task
            worker = server.app.state.hub_worker
            return worker.done(), worker.exception() if worker.done() and not worker.cancelled() else None

        with patch.dict(os.environ, {"ADMIN_USERNAME": "", "ADMIN_PASSWORD": ""}):
            with TestClient(server.app) as client:
                self.assertEqual(client.get("/api/meta").status_code, 200)
                done, error = client.portal.call(startup_state)
                self.assertFalse(done, str(error))
                response = client.post("/api/auth/setup", json={"username": "owner", "password": "Owner-Password-123"})
                self.assertEqual(response.status_code, 201)

    def test_agent_enrollment_heartbeat_rotate_and_revoke(self) -> None:
        self.setup_owner()
        enrollment = self.client.post("/api/agents/enrollments", json={"label": "PC"})
        self.assertEqual(enrollment.status_code, 201)
        code = enrollment.json()["code"]
        registered = self.client.post("/api/agents/register", json={"name": "PC", "hostname": "localhost"},
                                      headers={"X-Enrollment-Key": code})
        self.assertEqual(registered.status_code, 201)
        agent_id = registered.json()["agent"]["id"]
        token = registered.json()["agent_token"]
        duplicate = self.client.post("/api/agents/register", json={"name": "PC", "hostname": "localhost"},
                                     headers={"X-Enrollment-Key": code})
        self.assertEqual(duplicate.status_code, 401)
        heartbeat = self.client.post(f"/api/agents/{agent_id}/heartbeat", json={}, headers={"X-Agent-Token": token})
        self.assertEqual(heartbeat.status_code, 200)
        self.assertEqual(heartbeat.json()["heartbeat_count"], 1)
        rotated = self.client.post(f"/api/agents/{agent_id}/rotate-token")
        self.assertEqual(rotated.status_code, 200)
        self.assertEqual(self.client.post(f"/api/agents/{agent_id}/heartbeat", json={},
                                          headers={"X-Agent-Token": token}).status_code, 401)
        self.assertEqual(self.client.post(f"/api/agents/{agent_id}/revoke").status_code, 200)
        self.assertEqual(self.client.post(f"/api/agents/{agent_id}/heartbeat", json={},
                                          headers={"X-Agent-Token": rotated.json()["agent_token"]}).status_code, 401)

    def test_setup_user_management_and_logout(self) -> None:
        self.setup_owner()
        self.assertEqual(self.client.get("/api/auth/setup").json()["needs_setup"], False)
        self.assertEqual(self.client.post("/api/auth/setup", json={"username": "another", "password": "Owner-Password-123"}).status_code, 409)
        response = self.client.post("/api/users", json={"username": "operator", "password": "Operator-Password-123"})
        self.assertEqual(response.status_code, 201)
        user_id = response.json()["id"]
        self.assertNotIn("password_hash", response.json())
        self.assertEqual(self.client.post("/api/users", json={"username": "operator", "password": "Operator-Password-123"}).status_code, 409)
        self.assertEqual(len(self.client.get("/api/users").json()), 2)
        self.assertEqual(self.client.patch(f"/api/users/{user_id}", json={"disabled": True}).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/login", json={"username": "operator", "password": "Operator-Password-123"}).status_code, 401)
        self.assertEqual(self.client.patch(f"/api/users/{user_id}", json={"disabled": False}).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_password_change_revokes_other_session_and_reopen(self) -> None:
        self.setup_owner()
        other = TestClient(self.client.app)
        try:
            self.assertEqual(other.post("/api/auth/login", json={"username": "owner", "password": "wrong"}).status_code, 401)
            self.assertEqual(other.post("/api/auth/login", json={"username": "owner", "password": "Owner-Password-123"}).status_code, 200)
            response = self.client.post("/api/auth/password", json={"current_password": "Owner-Password-123", "new_password": "New-Owner-Password-123"})
            self.assertEqual(response.status_code, 204)
            self.assertEqual(other.get("/api/auth/me").status_code, 401)
            self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
            get_auth_repository.cache_clear()
            self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
            self.assertEqual(other.post("/api/auth/login", json={"username": "owner", "password": "New-Owner-Password-123"}).status_code, 200)
        finally:
            other.close()

    def test_real_audit_and_security_feed_use_sqlite(self) -> None:
        self.auth_audit.stop()
        self.security_audit.stop()
        self.setup_owner()
        self.assertEqual(self.client.post("/api/auth/login", json={"username": "missing", "password": "wrong"}).status_code, 401)
        audit = self.client.get("/api/audit", params={"entity_type": "user", "entity_id": "missing"})
        self.assertEqual(audit.status_code, 200)
        self.assertEqual(audit.json()[0]["event"], "auth.login_failed")
        feed = self.client.get("/api/security/events")
        self.assertEqual(feed.status_code, 200)
        self.assertEqual(feed.json()["counts_24h"]["failed_logins"], 1)
        self.assertEqual(feed.json()["counts_24h"]["active_sessions"], 1)

    def test_task_api_persists_and_filters(self) -> None:
        self.setup_owner()
        created = self.client.post("/api/tasks", json={"title": "Görev", "due_date": "2026-01-01"})
        self.assertEqual(created.status_code, 201)
        task_id = created.json()["id"]
        changed = self.client.patch(f"/api/tasks/{task_id}/status", json={"status": "done"})
        self.assertEqual(changed.json()["status"], "done")
        self.assertEqual(len(self.client.get("/api/tasks", params={"status": "todo"}).json()), 0)
        self.assertEqual(self.client.patch(f"/api/tasks/{task_id}", json={"clear_due_date": True}).json()["due_date"], None)
        get_auth_repository.cache_clear()
        self.assertEqual(self.client.get(f"/api/tasks/{task_id}").json()["title"], "Görev")
        self.assertEqual(self.client.get("/api/tasks/missing").status_code, 404)

    def test_api_csrf_expiry_and_lockout(self) -> None:
        self.setup_owner()
        self.client.headers.pop("X-CSRF-Token")
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 403)
        token = self.client.cookies["jarvis_session"]
        repository = get_auth_repository()
        session = repository.find_session_by_token_hash(security.sha256(token))
        repository.touch_session(session["id"], datetime.now(timezone.utc) - timedelta(minutes=31))
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        responses = [self.client.post("/api/auth/login", json={"username": "ghost", "password": "wrong"}).status_code for _ in range(6)]
        self.assertEqual(responses, [401, 401, 401, 401, 401, 429])

    def test_concurrent_first_setup_has_one_winner(self) -> None:
        barrier = threading.Barrier(2)

        def setup(index: int) -> int:
            with TestClient(self.client.app) as client:
                barrier.wait()
                return client.post("/api/auth/setup", json={"username": f"owner{index}", "password": "Owner-Password-123"}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(setup, range(2)))
        self.assertEqual(sorted(statuses), [201, 409])
        self.assertEqual(len(get_auth_repository().list_users()), 1)

    def test_concurrent_user_creation_has_one_winner(self) -> None:
        self.setup_owner()
        token = self.client.cookies["jarvis_session"]
        csrf = self.client.cookies["jarvis_csrf"]
        barrier = threading.Barrier(2)

        def create(index: int) -> int:
            with TestClient(self.client.app) as client:
                client.cookies.set("jarvis_session", token)
                client.headers["X-CSRF-Token"] = csrf
                barrier.wait()
                return client.post("/api/users", json={"username": "same-user", "password": "Operator-Password-123"}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(create, range(2)))
        self.assertEqual(sorted(statuses), [201, 409])
        self.assertEqual(len(get_auth_repository().list_users()), 2)


if __name__ == "__main__":
    unittest.main()