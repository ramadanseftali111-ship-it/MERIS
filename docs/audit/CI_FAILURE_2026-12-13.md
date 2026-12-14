# CI Failure Record — 2026-12-13

**Stage:** 1 (baseline / red-CI investigation)
**Commit under test:** `a4a48c3` — "Fix desktop Turkish TTS packaging and errors" (2026-12-13T10:01:27Z)
**Investigated:** 2026-12-14, read-only. No workflow, production code or database was changed.

---

## 1. Run summary

| Run | Workflow | HEAD | Created (UTC) | Result | Failing step |
|---|---|---|---|---|---|
| [49095965293](https://github.com/ramadanseftali111-ship-it/ramadan-jarvis/actions/runs/49095965293) | Windows masaüstü kurulum dosyası | `a4a48c3` | 2026-12-13 10:02:20 | **failure** | `10 — Build installer` |
| [49095900189](https://github.com/ramadanseftali111-ship-it/ramadan-jarvis/actions/runs/49095900189) | Windows SQLite Smoke Test | `a4a48c3` | 2026-12-13 10:01:40 | **failure** | `5 — Run SQLite runtime and schema unittest suites` |
| [49091064817](https://github.com/ramadanseftali111-ship-it/ramadan-jarvis/actions/runs/49091064817) | Windows SQLite Smoke Test | `d90be15` | 2026-12-13 09:09:56 | **failure** | `5 — Run SQLite runtime and schema unittest suites` |
| [49087724962](https://github.com/ramadanseftali111-ship-it/ramadan-jarvis/actions/runs/49087724962) | Windows masaüstü kurulum dosyası | `5f99c87` | 2026-12-13 08:33:44 | success | — |

Step-level conclusions were read from the GitHub REST API
(`/actions/runs/{id}/jobs`). Log *bodies* are not publicly downloadable
(`/actions/runs/{id}/logs` returns **403** without authentication), so each root
cause below is established from step results plus a local reproduction, not from
a quoted log line. The check-run annotations are not useful here: they only say
`Process completed with exit code 1` and their `start_line` values (`.github:49`
for the smoke run, `.github:72` for the installer run) do not map to the failing
steps reported by the jobs API.

---

## 2. Windows SQLite Smoke Test — root cause

### Evidence

- `.github/workflows/windows-sqlite-smoke.yml:31-34` runs:

  ```yaml
  - name: Run SQLite runtime and schema unittest suites
    working-directory: backend
    run: python -m unittest discover -v -s tests -p "test_sqlite_*.py"
  ```

- The workflow installs **no** Python dependencies. There is no
  `pip install` step between `actions/setup-python` (line 20) and the test step
  (line 34). Only the later PyInstaller step (line 43) installs anything, and it
  is skipped because step 5 already failed.
- The `test_sqlite_*.py` glob also matches
  `backend/tests/test_sqlite_security_integration.py`, which is an **in-process
  FastAPI integration test**, not a runtime/schema unit test:
  - `backend/tests/test_sqlite_security_integration.py:17-19`
    ```python
    from fastapi import Depends, FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from starlette.requests import Request
    ```

### Local reproduction (same command, clean environment)

```
cd backend
python -m unittest tests.test_sqlite_security_integration
...
    from fastapi import Depends, FastAPI, HTTPException
ModuleNotFoundError: No module named 'fastapi'
Ran 1 test in 0.000s
FAILED (errors=1)
```

This matches the CI failure exactly: the `windows-latest` runner has no
`fastapi` installed, and unittest discovery aborts the module import before any
test body runs. Running the workflow command locally gives:

```
ImportError: Failed to import test module: test_sqlite_security_integration
ModuleNotFoundError: No module named 'fastapi'
Ran 18 tests in 1.280s
FAILED (errors=1)
```

The 17 runtime/schema tests pass; only the mis-selected integration module fails.

### Diagnosis

> The smoke workflow runs an integration test module while installing none of
> the backend dependencies. The failure is environmental (missing `fastapi`),
> not a product regression. Commit `a4a48c3` did not touch this workflow; the
> same selection would fail on any commit whose tree contains
> `test_sqlite_security_integration.py`.

### Candidate fixes (not applied — owner approval required)

1. Add `python -m pip install -r backend/requirements.txt` before the test step
   (installs pytest network stack too; slower but complete).
2. Narrow the discovery to the two real unit suites:
   `python -m unittest -v tests/test_sqlite_runtime.py tests/test_sqlite_schema.py`
   (or `-p "test_sqlite_r*.py"`-style patterns). Keeps the smoke job dependency-free.
3. Keep the integration test in the pytest job instead (it is already covered by
   `test_sqlite_security_integration.py` under the full suite).

Recommended: **2 + a separate dependency-installed pytest job**; the smoke job
exists to prove the packaged SQLite runtime, not FastAPI.

---

## 3. Windows masaüstü kurulum dosyası — root cause

### Evidence

- The failing step is `Build installer`
  (`.github/workflows/desktop-windows.yml:37-39`), which runs
  `desktop/scripts/build-windows.ps1`.
- Commit `a4a48c3` changed exactly the desktop build inputs:

  ```
  .github/workflows/desktop-windows.yml   | 46 +++++---
  backend/tests/test_tts.py               | 172 ++++++++++++++++++++
  desktop/core/jarvis-core.spec           |  4 +-
  desktop/core/requirements-desktop.txt   |  1 +
  ```

- `desktop/core/requirements-desktop.txt` gained
  `emergentintegrations==0.2.2` at line 2. The file is consumed by
  `desktop/scripts/build-windows.ps1:61-62`:

  ```powershell
  & "$Build\venv\Scripts\python.exe" -m pip install -r "$Desk\core\requirements-desktop.txt" "pyinstaller>=6.10,<7"
  if ($LASTEXITCODE) { throw "Python bağımlılıkları kurulamadı" }
  ```

- `emergentintegrations` is **not published on public PyPI**:
  - `GET https://pypi.org/pypi/emergentintegrations/json` → **404**
  - `GET https://pypi.org/pypi/emergentintegrations/0.2.2/json` → **404**
  The pinned version therefore cannot resolve on a GitHub-hosted runner.
- The previous successful build at `5f99c87` did **not** contain that line in
  `desktop/core/requirements-desktop.txt` (`git show 5f99c87:...`), which is why
  the same workflow succeeded at 08:33 and fails at 10:02.
- `desktop/core/jarvis-core.spec:27` additionally gained
  `collect_submodules("emergentintegrations")`; even if installation succeeded,
  PyInstaller needs the package in the build venv.

### Diagnosis

> `pip install -r desktop/core/requirements-desktop.txt` fails because
> `emergentintegrations==0.2.2` is not available from PyPI. `build-windows.ps1`
> stops at line 62 (`"Python bağımlılıkları kurulamadı"`), so the Tauri/NSIS
> installer is never produced and all later steps are skipped.

**Confidence:** high. The failing step, the exact commit delta, the install
command, and the package's 404 are all verified. The only unverified element is
the literal console line, because Actions logs require authentication.

### Candidate fixes (not applied — decision required)

1. **If the package is private/internal:** configure an authenticated package
   index (secret) for the build venv so the pin resolves in CI.
2. **If the package is optional:** the TTS import in
   `backend/routers/machine.py:73` and `backend/lib/diagnostics.py:119` is lazy
   (`from emergentintegrations...` inside a function), so the packaged core can
   start without it. Remove the pin from `requirements-desktop.txt` and drop
   `collect_submodules("emergentintegrations")` from the spec. TTS then needs a
   provider fallback, and `backend/tests/test_tts.py` (which imports the package
   at module scope) must be adjusted or marked as requiring the extra.
3. **Replace the TTS integration** with a direct provider call
   (larger change; requires its own approval and tests).

This is an **architectural/product decision** (private dependency vs. direct
provider), so Stage 1 records it and does not choose.

---

## 4. Release / HEAD drift

- Latest release: `sqlite-v0.3.0-build.78`, target commit `5f99c87` (2026-12-13T06:43Z).
- `main` HEAD: `a4a48c3` (2026-12-13T10:01Z) — **not** represented by a release.
- `.github/workflows/desktop-windows.yml:19-23` has a guard that only requires
  `5f99c87` to be an ancestor of `HEAD`; it does not pin the release to HEAD.
- Consequence: the newest installer users can download predates the last commit,
  and the last commit cannot currently be released because of §3.

---

## 5. Document set after the 2026-12-14 correction

- **Present:** this document; `docs/ARCHITECTURE_STATUS.md`;
  `docs/FEATURE_MODULE_MATRIX.md`; `docs/adr/0001-desktop-shell-status.md`;
  `scripts/inventory_modules.py`; `docs/modules.json`; `docs/MODULES.md`.
- **Removed during the 2026-12-14 correction:** `docs/ADR-010-web-first.md`
  (web-first is out of scope) and `backend/tests/test_module_inventory.py`
  (module count is not an architectural requirement).
- **Not changed:** both workflow files, `desktop/scripts/build-windows.ps1`,
  `desktop/core/jarvis-core.spec`, `desktop/core/requirements-desktop.txt`,
  all backend/frontend/desktop production code, the database.

Fix work belongs to a later approved stage. Suggested order: fix the smoke
selection first (cheap, restores one green workflow), then decide the
`emergentintegrations` question, then rebuild the installer from HEAD.
