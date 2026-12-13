"""Pre-scaffolded pytest fixtures for the FastAPI backend.

Tests hit the live uvicorn process managed by supervisor (not an in-process ASGI app), so
the app under test is the same one the frontend and Playwright see. Do NOT re-create this
file — add app-specific fixtures below the marker at the bottom.
"""

import os

import httpx
import pytest
import pytest_asyncio

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8001")
API_URL = f"{BACKEND_URL}/api"


def api_url(path: str = "") -> str:
    """Absolute URL for an /api route: api_url("/status") -> http://localhost:8001/api/status."""
    return f"{API_URL}{path}"


@pytest.fixture(scope="session")
def backend_url() -> str:
    return BACKEND_URL


@pytest.fixture
def client():
    """Sync httpx client rooted at /api — the default for endpoint tests.

    Example:
        def test_status(client):
            assert client.get("/status").status_code == 200
    """
    with httpx.Client(base_url=API_URL, timeout=30.0) as c:
        yield c


@pytest_asyncio.fixture
async def aclient():
    """Async variant, for tests that also await motor/backend helpers directly."""
    async with httpx.AsyncClient(base_url=API_URL, timeout=30.0) as c:
        yield c


# --- app-specific fixtures below this line ---


# ---- app-specific fixtures (phase 2 security) ----
from dotenv import dotenv_values  # noqa: E402

_ENV = dotenv_values(os.path.join(os.path.dirname(__file__), "..", ".env"))


def login_headers(username: str, password: str) -> dict:
    """Log in over plain-http localhost and return headers carrying the session + CSRF token.
    Secure cookies are not replayed by httpx over http, so the Cookie header is set explicitly."""
    r = httpx.post(api_url("/auth/login"), json={"username": username, "password": password}, timeout=30.0)
    assert r.status_code == 200, r.text
    session, csrf = r.cookies.get("jarvis_session"), r.cookies.get("jarvis_csrf")
    return {"Cookie": f"jarvis_session={session}; jarvis_csrf={csrf}", "X-CSRF-Token": csrf}


@pytest.fixture
def admin_headers() -> dict:
    return login_headers(_ENV["ADMIN_USERNAME"], _ENV["ADMIN_PASSWORD"])


@pytest.fixture
def client(admin_headers):  # noqa: F811 — overrides the anonymous client: every data route now needs a session
    with httpx.Client(base_url=API_URL, timeout=30.0, headers=admin_headers) as c:
        yield c


@pytest.fixture
def anon_client():
    with httpx.Client(base_url=API_URL, timeout=30.0) as c:
        yield c


# ---- automatic cleanup of everything the test session created (never real accounts) ----
import re  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

TEST_USER_RE = re.compile(r"^(tscheck-|op[0-9a-f]{8}$|secop|liveop|ghost)")
TEST_AGENT_RE = re.compile(r"^(TEST-PC|X|tscheck-|LIVE-VERIFY|SECOND)")
TEST_TITLE_RE = re.compile(r"^(TEST_|tscheck-)")


def protected_usernames() -> set[str]:
    return {"ramazan", "ramadan", (_ENV.get("ADMIN_USERNAME") or "").strip()} - {""}


def is_test_user(u: dict, since: datetime) -> bool:
    created = u.get("created_at")
    if created is not None and created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return bool(created and created >= since and TEST_USER_RE.match(u.get("username", "")) and u["username"] not in protected_usernames())


def cleanup_test_records(since: datetime) -> dict:
    """Legacy Mongo cleanup is disabled after the SQLite migration."""
    return {}


def pytest_sessionstart(session):
    session.config._cleanup_since = datetime.now(timezone.utc)


def pytest_sessionfinish(session, exitstatus):
    if hasattr(session.config, "workerinput"):  # xdist worker: the controller cleans once, after every worker finished
        return
    since = getattr(session.config, "_cleanup_since", None)
    if since is not None:
        print(f"\n[test-cleanup] {cleanup_test_records(since)}")
