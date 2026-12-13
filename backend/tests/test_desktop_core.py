"""Desktop mode: launches desktop/core/jarvis_core.py with SQLite on 127.0.0.1 and checks
first-run setup, loopback-only host policy, proxy-header distrust and same-origin UI serving.
The cloud backend under test (localhost:8001) must keep first-run setup closed."""

import importlib.util
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest
from cryptography.fernet import Fernet

from tests.conftest import api_url

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "frontend" / "dist"


@pytest.fixture
def desktop_core(monkeypatch):
    monkeypatch.delenv("SETTINGS_ENCRYPTION_KEY", raising=False)
    spec = importlib.util.spec_from_file_location("jarvis_core", ROOT / "desktop/core/jarvis_core.py")
    core = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(core)
    return core


def test_desktop_encryption_key_persists_and_rejects_invalid_file(tmp_path, desktop_core):
    key = desktop_core.ensure_encryption_key(tmp_path)
    assert desktop_core.ensure_encryption_key(tmp_path) == key
    key_file = tmp_path / "config" / "secrets.key"
    key_file.write_text("")
    with pytest.raises(ValueError):
        desktop_core.ensure_encryption_key(tmp_path)
    assert key_file.read_text() == ""


def test_desktop_preserves_configured_key_and_rejects_conflict(tmp_path, desktop_core, monkeypatch):
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("SETTINGS_ENCRYPTION_KEY", key)
    assert desktop_core.ensure_encryption_key(tmp_path) == key
    assert os.environ["SETTINGS_ENCRYPTION_KEY"] == key
    key_file = tmp_path / "config" / "secrets.key"
    monkeypatch.setenv("SETTINGS_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    with pytest.raises(ValueError, match="eslesmiyor"):
        desktop_core.ensure_encryption_key(tmp_path)
    assert key_file.read_text() == key


@pytest.mark.parametrize("table,column", [("ai_providers", "api_key_enc"), ("voice_providers", "api_key_enc"),
                                          ("hub_connections", "creds_enc"), ("hub_connections", "webhook_token_enc")])
def test_desktop_encrypted_data_requires_compatible_key(tmp_path, desktop_core, monkeypatch, table, column):
    key = Fernet.generate_key().decode("ascii")
    token = Fernet(key.encode()).encrypt(b"existing secret").decode()
    database = tmp_path / "db" / "jarvis.sqlite3"
    database.parent.mkdir()
    with sqlite3.connect(database) as connection:
        connection.execute(f'CREATE TABLE "{table}" ("{column}" TEXT' +
                           (', "webhook_token_enc" TEXT' if table == "hub_connections" and column == "creds_enc" else
                            ', "creds_enc" TEXT' if table == "hub_connections" else '') + ')')
        connection.execute(f'INSERT INTO "{table}" ("{column}") VALUES (?)', (token,))
    key_file = tmp_path / "config" / "secrets.key"
    with pytest.raises(ValueError, match="orijinal"):
        desktop_core.ensure_encryption_key(tmp_path)
    assert not key_file.exists()
    monkeypatch.setenv("SETTINGS_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    with pytest.raises(ValueError, match="uyumsuz"):
        desktop_core.ensure_encryption_key(tmp_path)
    assert not key_file.exists()
    monkeypatch.setenv("SETTINGS_ENCRYPTION_KEY", key)
    assert desktop_core.ensure_encryption_key(tmp_path) == key
    assert Fernet(key.encode()).decrypt(token.encode()) == b"existing secret"
    with sqlite3.connect(database) as connection:
        assert connection.execute(f'SELECT "{column}" FROM "{table}"').fetchone()[0] == token
    monkeypatch.delenv("SETTINGS_ENCRYPTION_KEY")
    assert desktop_core.ensure_encryption_key(tmp_path) == key
    key_file.write_text(Fernet.generate_key().decode("ascii"))
    with pytest.raises(ValueError, match="uyumsuz"):
        desktop_core.ensure_encryption_key(tmp_path)


def test_desktop_invalid_environment_key_fails_startup_and_logs_error(tmp_path):
    environment = os.environ.copy()
    environment["SETTINGS_ENCRYPTION_KEY"] = "invalid"
    result = subprocess.run([sys.executable, str(ROOT / "desktop/core/jarvis_core.py"), "--port", "0",
                             "--data-dir", str(tmp_path), "--frontend", str(DIST)],
                            capture_output=True, text=True, timeout=30, env=environment)
    assert result.returncode != 0
    assert "Sifreleme anahtari gecersiz" in result.stderr
    assert "Sifreleme anahtari gecersiz" in (tmp_path / "logs" / "core.log").read_text(encoding="utf-8")
    assert not (tmp_path / "config" / "secrets.key").exists()


def test_desktop_concurrent_first_run_uses_one_key(tmp_path, desktop_core):
    script = ("import importlib.util, pathlib, sys; "
              "spec=importlib.util.spec_from_file_location('core',sys.argv[1]); "
              "core=importlib.util.module_from_spec(spec); spec.loader.exec_module(core); "
              "print(core.ensure_encryption_key(pathlib.Path(sys.argv[2])))")
    environment = os.environ.copy()
    environment.pop("SETTINGS_ENCRYPTION_KEY", None)
    processes = [subprocess.Popen([sys.executable, "-c", script, str(ROOT / "desktop/core/jarvis_core.py"), str(tmp_path)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=environment)
                 for _ in range(8)]
    results = [process.communicate(timeout=30) for process in processes]
    assert all(process.returncode == 0 for process in processes), results
    keys = {output.strip() for output, _ in results}
    assert keys == {(tmp_path / "config" / "secrets.key").read_text()}


def test_build_script_clears_nsis_output_and_checks_fresh_nonempty_installer():
    script = (ROOT / "desktop/scripts/build-windows.ps1").read_text(encoding="utf-8")
    assert "Clear-InstallerDirectory $NsisDir" in script
    assert "Clear-InstallerOutput $InstallerPath" not in script
    assert "Get-FreshInstaller $InstallerPath $BuildStartedAt" in script
    assert "Get-FreshInstaller" in script and "$item.Length -le 0" in script


def test_windows_installer_output_must_be_fresh_and_nonempty(tmp_path):
    powershell = os.environ.get("JARVIS_TEST_PWSH") or shutil.which("pwsh") or shutil.which("powershell")
    if not powershell:
        pytest.skip("PowerShell is required for build-script tests")
    script = r'''
$ErrorActionPreference = "Stop"
$tokens = $null; $errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($env:BUILD_SCRIPT, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw $errors[0] }
$functions = $ast.FindAll({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -in @("Clear-InstallerOutput", "Get-FreshInstaller") }, $true)
if ($functions.Count -ne 2) { throw "Installer validation functions not found" }
foreach ($function in $functions) { . ([scriptblock]::Create($function.Extent.Text)) }
$path = $env:INSTALLER_PATH
[System.IO.File]::WriteAllText($path, "old")
Clear-InstallerOutput $path
if (Test-Path -LiteralPath $path) { throw "Old installer remains" }
$started = [datetime]::UtcNow.AddSeconds(-5)
try { $null = Get-FreshInstaller $path $started; throw "Missing installer accepted" } catch { if ($_.Exception.Message -eq "Missing installer accepted") { throw } }
[System.IO.File]::WriteAllText($path, "")
try { $null = Get-FreshInstaller $path $started; throw "Empty installer accepted" } catch { if ($_.Exception.Message -eq "Empty installer accepted") { throw } }
[System.IO.File]::WriteAllText($path, "old")
(Get-Item -LiteralPath $path).LastWriteTimeUtc = $started.AddMinutes(-1)
try { $null = Get-FreshInstaller $path $started; throw "Old installer accepted" } catch { if ($_.Exception.Message -eq "Old installer accepted") { throw } }
[System.IO.File]::WriteAllText($path, "new")
$item = Get-FreshInstaller $path $started
if ($item.Length -ne 3) { throw "Fresh installer rejected" }
'''
    environment = os.environ.copy()
    environment.update(BUILD_SCRIPT=str(ROOT / "desktop/scripts/build-windows.ps1"), INSTALLER_PATH=str(tmp_path / "installer.bin"))
    result = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", script], env=environment,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def desktop():
    if not (DIST / "index.html").is_file():
        pytest.skip("needs a frontend build (cd frontend && yarn build)")
    port, data = _free_port(), tempfile.mkdtemp(prefix="jarvis-desktop-test-")
    proc = subprocess.Popen([sys.executable, str(ROOT / "desktop/core/jarvis_core.py"), "--port", str(port), "--data-dir", data,
                             "--frontend", str(DIST), "--watch-stdin"],
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(f"{base}/api/meta", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.25)
    else:
        proc.kill()
        pytest.fail("desktop core did not start")
    yield base
    proc.stdin.write(b"shutdown\n")
    proc.stdin.flush()
    proc.wait(timeout=30)
    shutil.rmtree(data, ignore_errors=True)


def test_desktop_meta_and_first_run_setup(desktop):
    meta = httpx.get(f"{desktop}/api/meta").json()
    assert meta["mode"] == "desktop" and meta["api_version"] == 1 and meta["instance_id"]
    assert httpx.get(f"{desktop}/api/auth/setup").json() == {"needs_setup": True, "mode": "desktop"}
    assert httpx.get(f"{desktop}/api/tasks").status_code == 401
    weak = httpx.post(f"{desktop}/api/auth/setup", json={"username": "owner", "password": "short"})
    assert weak.status_code == 422
    with httpx.Client(base_url=desktop) as c:
        r = c.post("/api/auth/setup", json={"username": "owner", "display_name": "Owner", "password": "Desktop-Owner-2026!"})
        assert r.status_code == 201 and r.json()["user"]["role"] == "admin"
        assert "httponly" in r.headers.get_list("set-cookie")[0].lower()
    again = httpx.post(f"{desktop}/api/auth/setup", json={"username": "intruder", "password": "Intruder-Pass-2026!"})
    assert again.status_code == 409
    assert httpx.get(f"{desktop}/api/auth/setup").json()["needs_setup"] is False


def test_desktop_rejects_foreign_hosts_and_spoofed_proxy_headers(desktop):
    assert httpx.get(f"{desktop}/api/meta", headers={"Host": "evil.example"}).status_code == 400  # DNS rebinding
    spoof = httpx.get(f"{desktop}/api/auth/me", headers={"Origin": "http://evil.example", "X-Forwarded-Host": "evil.example"})
    assert spoof.status_code == 403


def test_desktop_serves_ui_same_origin(desktop):
    assert "<div id=\"root\">" in httpx.get(f"{desktop}/").text
    assert httpx.get(f"{desktop}/panel").status_code == 200  # SPA fallback for client routes
    assert httpx.get(f"{desktop}/api/does-not-exist").status_code == 404  # API paths never fall back to the UI


def test_cloud_setup_stays_closed(client):
    assert client.get("/auth/setup").json()["needs_setup"] is False
    assert client.post("/auth/setup", json={"username": "intruder", "password": "Intruder-Pass-2026!"}).status_code == 409
    meta = httpx.get(api_url("/meta")).json()
    assert meta["mode"] == "cloud" and meta["api_version"] == 1
