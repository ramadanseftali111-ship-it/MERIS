# ADR-0001 — Desktop shell status (informational, no decision)

- **Status:** Informational — **no decision made**
- **Date:** 2026-12-14
- **Stage:** 1 (baseline documentation)
- **Scope:** records what exists on `main@a4a48c3`. It does not choose a product
  shell, does not deprecate either stack, and must not be cited as a decision.

---

## Why this document exists

Two Windows desktop stacks live in the repository at the same time. The approved
development plan says a Tauri/Electron decision must **not** be invented. This
ADR therefore only captures the current, verifiable state so later stages can make
an informed decision in a dedicated ADR.

## Product context supplied by the owner

These points constrain the product but are **not** a shell decision:

- RAMADAN J.A.R.V.I.S. is a standalone Windows desktop application.
- Web-first and web-GA delivery are out of scope.
- Data stays on local SQLite; no PostgreSQL migration.
- The Windows EXE/Setup target is preserved.
- The Tauri/Electron choice remains open. This ADR does not make it.

Both stacks are reported below as they exist today.

## Fact table

| Area | Tauri 2 stack | Electron stack |
|---|---|---|
| Manifest | `desktop/src-tauri/tauri.conf.json` (product `RAMADAN JARVIS`, version `0.3.0`) | `desktop/electron/package.json` (version `1.0.1`, Electron `33.2.1`) |
| UI source | Bundled `frontend/dist` copied to `desktop/build/frontend`, served by the local core | Remote server URL (`pkg.jarvis.defaultServer`, currently an Emergent preview host) |
| Backend | Bundled `desktop/core/jarvis-core` (PyInstaller) running `JARVIS_MODE=desktop` on `127.0.0.1` | None local; the window opens the remote JARVIS server |
| Data | Local SQLite `%LOCALAPPDATA%\com.ramadan.jarvis\db\jarvis.sqlite3` | Server-side data; local config/cookies in `%APPDATA%\JARVIS` |
| Entry point | `desktop/src-tauri/src/main.rs` (starts core on a free port, splash, then WebView) | `desktop/electron/main.js:47` (`win.loadURL(serverUrl())`) |
| Local core code | `desktop/core/jarvis_core.py:165-171` sets `JARVIS_MODE`, `JARVIS_TRUST_PROXY=false`, SQLite path | — |
| Build | `desktop/scripts/build-windows.ps1` (frontend → PyInstaller → `yarn tauri build`, NSIS) | `desktop/electron/scripts/build-win.sh` (Linux/WSL, downloads Electron, NSIS, own updater) |
| CI | `.github/workflows/desktop-windows.yml` builds only the Tauri/NSIS installer | **No workflow** builds the Electron installer |
| Published artifacts | GitHub release `sqlite-v0.3.0-build.78` → `RAMADAN.JARVIS_0.3.0_x64-setup.exe` (from `5f99c87`) | Installers committed under `desktop/electron/releases/1.0.0` and `1.0.1`; no GitHub release asset |
| Update channel | Installer only today; no Tauri updater configured | `backend/routers/desktop_release.py` reads `desktop/electron/release.json` (`:24-25`) |
| Published desktop manifest | — | Top-level `desktop/electron/release.json` → `1.0.0`; `releases/1.0.1/release.json` has `"published_at": ""` (candidate) |
| Current state | Builds, but last CI run failed before packaging (`docs/audit/CI_FAILURE_2026-12-13.md`) | Installer exists in-tree; built outside CI; points at a preview server URL |

## Observed interactions

1. **Two release identities.** GitHub releases in the `desktop-v1.0.6` /
   `desktop-v1.0.7` tags carry the **Tauri** installer
   (`RAMADAN.JARVIS_0.3.0_x64-setup.exe`), while the Electron stack's own version
   is `1.0.x`. Tag names and artifact names do not describe the same product.
2. **Shared release endpoint.** `backend/routers/desktop_release.py` serves the
   Electron manifest from `desktop/electron/`, but the endpoint is part of the
   single backend that the Tauri core also runs. Any client of
   `/api/desktop/version` receives the Electron release metadata.
3. **Different trust models.** The Tauri shell is local-first
   (`127.0.0.1`, SQLite, no IPC commands); the Electron shell is a thin remote
   client and stores only server address and session locally.
4. **Documentation conflict already recorded.** `memory/SPEC.md` describes
   Electron as the shipped shell, while the newest release artifact is the Tauri
   installer. This ADR records the conflict; it does not resolve it.
5. **Local-data constraint.** The owner requires local SQLite, while the Electron
   stack currently opens a remote server and keeps data server-side. This is a
   status observation, not a decision to keep or drop either stack.

## Explicit non-decisions

This ADR does **not**:

- choose Tauri or Electron as the product shell,
- deprecate, delete, rename or freeze either stack,
- change build workflows or release tags,
- decide whether the Electron preview URL is acceptable for production,
- decide the long-term update channel.

## Questions a future decision ADR must answer

1. Which shell is the supported Windows product, and what happens to the other?
2. Should `/api/desktop/version` serve per-shell manifests (Tauri vs Electron)?
3. Is the remote-server Electron model compatible with the required local
   SQLite data layer?
4. What is the release identity scheme (one version line, or two)?
5. Who signs the installer, and where are artifacts hosted?

Until such an ADR is approved, both shells are reported as-is and no shell code
is modified.
