"""Diagnostics use the same TTS adapter without leaking keys."""
from types import SimpleNamespace
import pytest
from lib import diagnostics
from models.settings import SystemSettings, UserSettings
from routers import chat, machine


@pytest.mark.asyncio
async def test_tts_diagnostics_scrubs_error_and_repairs_voice(monkeypatch):
    secret = "sk-emergent-fixture-secret"
    prefs = UserSettings()
    runtime = SimpleNamespace(check_runtime=lambda: None)
    empty = SimpleNamespace(list=lambda: [])
    memory = SimpleNamespace(create=lambda _data: None, delete_probe=lambda **_kwargs: None)
    repairs = []
    monkeypatch.setattr(diagnostics, "emergent_key", lambda: secret)
    monkeypatch.setattr(diagnostics, "get_auth_repository", lambda: SimpleNamespace(runtime=runtime))
    monkeypatch.setattr(diagnostics, "AIProvidersSQLiteRepository", lambda _runtime: empty)
    monkeypatch.setattr(diagnostics, "AutomationSQLiteRepository", lambda _runtime: empty)
    monkeypatch.setattr(diagnostics, "MemorySQLiteRepository", lambda _runtime: memory)
    monkeypatch.setattr(diagnostics, "encryption_ready", lambda: True)
    async def get_system():
        return SystemSettings()
    async def get_user(_id):
        return prefs
    async def recall(*_args):
        return [], []
    async def repair(*args):
        repairs.append(args)
    async def fail(api_key, **kwargs):
        assert api_key == secret and kwargs["emergent"] is True
        raise RuntimeError(f"provider rejected {secret}")
    monkeypatch.setattr(diagnostics, "get_system", get_system)
    monkeypatch.setattr(diagnostics, "get_user", get_user)
    monkeypatch.setattr(diagnostics, "set_user_section", repair)
    monkeypatch.setattr(diagnostics, "synthesize_natural", fail)
    monkeypatch.setattr(chat, "recall", recall)
    monkeypatch.setattr(machine, "_hardware", lambda: SimpleNamespace(cpu_model="fake", cpu_logical=1, ram_percent=1, gpus=[]))
    monkeypatch.setattr(machine, "_disks", lambda: [])
    results, _pending = await diagnostics.run_checks({"id": "u", "role": "user"})
    result = next(item for item in results if item.id == "tts")
    assert result.status == "connection_error"
    assert secret not in result.cause
    assert result.repaired and repairs[0][2]["engine"] == "browser"
