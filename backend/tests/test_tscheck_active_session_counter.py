"""Active session counts exclude idle-expired sessions with a future expiry."""

from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lib.auth_store import get_auth_repository
from lib.security import sha256
from routers import auth, security


def test_stale_session_not_counted_as_active(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_SQLITE_PATH", str(tmp_path / "jarvis.sqlite3"))
    monkeypatch.setenv("JARVIS_MODE", "desktop")
    monkeypatch.setenv("JARVIS_COOKIE_SECURE", "false")
    monkeypatch.setenv("SESSION_IDLE_MINUTES", "30")
    get_auth_repository.cache_clear()
    app = FastAPI()
    app.include_router(auth.router, prefix="/api")
    app.include_router(security.router, prefix="/api")
    try:
        with TestClient(app) as admin, TestClient(app) as operator:
            setup = admin.post("/api/auth/setup", json={"username": "owner", "password": "Owner-Password-123"})
            assert setup.status_code == 201
            admin.headers["X-CSRF-Token"] = admin.cookies["jarvis_csrf"]
            created = admin.post("/api/users", json={"username": "operator", "password": "Operator-Password-123"})
            assert created.status_code == 201
            login = operator.post("/api/auth/login", json={"username": "operator", "password": "Operator-Password-123"})
            assert login.status_code == 200
            repository = get_auth_repository()
            session = repository.find_session_by_token_hash(sha256(operator.cookies["jarvis_session"]))
            assert session is not None
            assert admin.get("/api/security/events").json()["counts_24h"]["active_sessions"] == 2
            assert repository.touch_session(session["id"], datetime.now(timezone.utc) - timedelta(minutes=35))
            assert datetime.fromisoformat(session["expires_at"]) > datetime.now(timezone.utc)
            response = admin.get("/api/security/events")
            assert response.status_code == 200
            assert response.json()["counts_24h"]["active_sessions"] == 1
    finally:
        get_auth_repository.cache_clear()
