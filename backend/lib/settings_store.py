"""Read/write helpers for user + system settings. Missing fields fall back to the model defaults."""

from typing import Any

from lib.auth_store import get_auth_repository
from lib.settings_sqlite import SettingsSQLiteRepository
from models.core import utcnow
from models.settings import SystemSettings, UserSettings

SYSTEM_ID = "global"


async def get_system() -> SystemSettings:
    doc = SettingsSQLiteRepository(get_auth_repository().runtime).get_system()
    return SystemSettings(**{k: v for k, v in doc.items() if k in SystemSettings.model_fields})


async def set_system_section(section: str, value: dict[str, Any]) -> None:
    SettingsSQLiteRepository(get_auth_repository().runtime).set_system(section, value)


async def get_user(user_id: str) -> UserSettings:
    doc = SettingsSQLiteRepository(get_auth_repository().runtime).get_user(user_id)
    return UserSettings(**{k: v for k, v in doc.items() if k in UserSettings.model_fields})


async def set_user_section(user_id: str, section: str, value: dict[str, Any]) -> None:
    SettingsSQLiteRepository(get_auth_repository().runtime).set_user(user_id, section, value)
