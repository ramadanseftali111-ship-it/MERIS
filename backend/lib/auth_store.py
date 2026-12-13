"""Opt-in SQLite auth store during the desktop database transition."""

import asyncio
import logging
import os
import threading
from datetime import datetime, timezone
from functools import lru_cache

from lib.auth_sqlite import AuthSQLiteRepository
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema, apply_source_indexes


@lru_cache(maxsize=1)
def _cached_auth_repository() -> AuthSQLiteRepository:
    runtime = SQLiteRuntime()
    runtime.check_runtime()
    apply_schema(runtime)
    apply_source_indexes(runtime)
    return AuthSQLiteRepository(runtime)


_initialization_lock = threading.Lock()


def get_auth_repository() -> AuthSQLiteRepository:
    with _initialization_lock:
        return _cached_auth_repository()


get_auth_repository.cache_clear = _cached_auth_repository.cache_clear


async def cleanup_auth_loop() -> None:
    from lib.security import idle_minutes

    while True:
        try:
            await asyncio.to_thread(get_auth_repository().cleanup_expired_auth, datetime.now(timezone.utc), idle_minutes())
        except Exception:
            logging.getLogger(__name__).exception("SQLite auth TTL cleanup failed")
        await asyncio.sleep(60)