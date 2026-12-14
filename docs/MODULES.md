# RAMADAN J.A.R.V.I.S. — Module Inventory (informational snapshot)

Generated from `main@a4a48c3` by `scripts/inventory_modules.py`.

**Modules observed:** 66
**Layers:** lib 28 · lib/hub 7 · routers 23 · models 8

This is a descriptive snapshot for navigation and coverage review. The module
count is **not** a target, requirement or change-control gate; modules may be
added, removed or renamed as the product evolves. Refresh the snapshot with
`python scripts/inventory_modules.py --write` when convenient.

| # | Module | Layer | Summary | Public API | Tests |
|---:|---|---|---|---|---|
| 1 | `backend/lib/agents_sqlite.py` | lib | SQLite repositories for Windows agents and plugin manifests. | 2 | test_agents_plugins_sqlite_repository.py, test_sqlite_security_integration.py |
| 2 | `backend/lib/apk.py` | lib | Reads basic facts from an APK with no extra dependencies: zip sanity + the binary AndroidManifest.xml. | 2 | — |
| 3 | `backend/lib/apk_sqlite.py` | lib | APK metadata and local filesystem repository; large binaries never enter SQLite. | 1 | test_apk_sqlite_repository.py |
| 4 | `backend/lib/audit.py` | lib | Append-only audit trail. Every mutating route calls record(); there is no update/delete API for events. | 1 | — |
| 5 | `backend/lib/audit_sqlite.py` | lib | SQLite access for append-only audit events. | 1 | test_audit_sqlite_repository.py |
| 6 | `backend/lib/auth_sqlite.py` | lib | Standalone SQLite repository for auth data. | 2 | test_auth_sqlite_repository.py |
| 7 | `backend/lib/auth_store.py` | lib | Opt-in SQLite auth store during the desktop database transition. | 2 | test_auth_sqlite_repository.py, test_model_tracking.py, test_settings_sqlite_repository.py, test_sqlite_security_integration.py, test_tscheck_active_session_counter.py |
| 8 | `backend/lib/automation.py` | lib | Recurring automations: compute the next run and turn due automations into real tasks. | 4 | — |
| 9 | `backend/lib/capabilities.py` | lib | Central capability registry. Every module registers what it can do with a resolver that reads the REAL state | 6 | test_sqlite_security_integration.py |
| 10 | `backend/lib/config.py` | lib | Runtime settings shared by every deployment of the same code base. | 4 | — |
| 11 | `backend/lib/core_sqlite.py` | lib | SQLite repositories for actions, chat, AI agent profiles and voice providers. | 8 | test_core_sqlite_repository.py, test_model_tracking.py, test_sqlite_security_integration.py |
| 12 | `backend/lib/data_sqlite.py` | lib | SQLite repositories for automation, memory and AI model data. | 4 | test_data_sqlite_repositories.py, test_sqlite_security_integration.py |
| 13 | `backend/lib/dates.py` | lib | Server-side date helpers. The pod clock is UTC — anchor "today" here, never in the browser. | 1 | — |
| 14 | `backend/lib/desktop.py` | lib | Desktop-only wiring, applied by desktop/core/jarvis_core.py before the server starts. | 2 | — |
| 15 | `backend/lib/diagnostics.py` | lib | Real self-checks for JARVIS. Every check performs an actual operation (LLM call, TTS synthesis, DB round-trip, | 1 | — |
| 16 | `backend/lib/elevenlabs.py` | lib | ElevenLabs over plain REST (httpx). The key is the admin's, stored Fernet-encrypted in Mongo (never returned). | 3 | test_tts.py |
| 17 | `backend/lib/hub_sqlite.py` | lib | SQLite repository for Hub state, queues and audit-like activity records. | 1 | test_hub_sqlite_repository.py |
| 18 | `backend/lib/llm.py` | lib | One completion call for every provider kind (Emergent universal key, OpenAI, RouteLLM, custom OpenAI-compat... | 6 | test_model_tracking.py |
| 19 | `backend/lib/model_router.py` | lib | Central AI model router: every chat message is classified into a task and answered by that task's model. | 3 | test_model_tracking.py |
| 20 | `backend/lib/model_tracker.py` | lib | Live model tracking: which AI model REALLY produced each answer, as reported by the provider's own response. | 5 | test_model_tracking.py |
| 21 | `backend/lib/redact.py` | lib | Detects passwords / API keys typed into the command bar and masks them BEFORE any external model call or st... | 1 | — |
| 22 | `backend/lib/secrets_box.py` | lib | Encryption for API keys entered in the Settings Center. | 5 | — |
| 23 | `backend/lib/security.py` | lib | Sessions, password hashing, CSRF, origin policy, brute-force throttling and role checks. | 19 | test_sqlite_security_integration.py, test_tscheck_active_session_counter.py |
| 24 | `backend/lib/settings_sqlite.py` | lib | SQLite storage for user and system settings sections. | 1 | test_settings_sqlite_repository.py |
| 25 | `backend/lib/settings_store.py` | lib | Read/write helpers for user + system settings. Missing fields fall back to the model defaults. | 4 | test_settings_sqlite_repository.py |
| 26 | `backend/lib/sqlite_runtime.py` | lib | Standalone SQLite runtime for the Windows desktop migration. | 4 | test_agents_plugins_sqlite_repository.py, test_apk_sqlite_repository.py, test_audit_sqlite_repository.py, test_auth_sqlite_repository.py, test_core_sqlite_repository.py, test_data_sqlite_repositories.py, test_hub_sqlite_repository.py, test_settings_sqlite_repository.py, test_sqlite_runtime.py, test_sqlite_schema.py, test_tasks_sqlite_repository.py |
| 27 | `backend/lib/sqlite_schema.py` | lib | SQLite schema migration and TTL cleanup for the desktop migration. | 10 | test_agents_plugins_sqlite_repository.py, test_apk_sqlite_repository.py, test_audit_sqlite_repository.py, test_auth_sqlite_repository.py, test_core_sqlite_repository.py, test_data_sqlite_repositories.py, test_hub_sqlite_repository.py, test_settings_sqlite_repository.py, test_sqlite_schema.py, test_tasks_sqlite_repository.py |
| 28 | `backend/lib/tasks_sqlite.py` | lib | SQLite access for application tasks. | 1 | test_tasks_sqlite_repository.py |
| 29 | `backend/lib/hub/catalog.py` | lib/hub | Static registry of platforms (cards), their connection fields, and the expert agents with their operations. | 5 | test_hub_sqlite_repository.py |
| 30 | `backend/lib/hub/connectors.py` | lib/hub | Connection engine: API connector (httpx), platform connectors, OAuth 2.0 manager, browser automation worker. | 45 | test_hub_security.py |
| 31 | `backend/lib/hub/engine.py` | lib/hub | Hub engine: Agent Registry/Manager, Connection Manager, Credential Vault, Permission Manager, Task Queue + ... | 29 | test_hub_sqlite_repository.py |
| 32 | `backend/lib/hub/handlers.py` | lib/hub | Expert agent handlers: what each operation REALLY does, using live connectors, peer agents and the AI model. | 22 | test_hub_sqlite_repository.py |
| 33 | `backend/lib/hub/netguard.py` | lib/hub | SSRF guard for every server-side fetch made by the App Hub (API connector, webhooks' follow-ups, Playwright). | 9 | test_hub_security.py |
| 34 | `backend/lib/hub/orchestrator.py` | lib/hub | Main JARVIS as orchestrator: understands the request, picks expert agents + operations, dispatches them thr... | 5 | — |
| 35 | `backend/lib/hub/webhook_guard.py` | lib/hub | Webhook freshness + replay guard. Runs only AFTER the platform's own HMAC signature has been verified. | 5 | test_hub_security.py |
| 36 | `backend/routers/actions.py` | router | Safe action proposals + explicit user approval. | 7 | test_tscheck_audit_and_approval_identity.py |
| 37 | `backend/routers/agents.py` | router | Windows agent registry + heartbeat. Phase 1 only tracks presence; it never sends commands to a machine. | 10 | test_security_phase2.py, test_sqlite_security_integration.py, test_tscheck_audit_and_approval_identity.py |
| 38 | `backend/routers/ai.py` | router | AI provider registry (OpenAI, Abacus RouteLLM, Emergent universal key, custom OpenAI-compatible APIs). | 12 | test_sqlite_security_integration.py |
| 39 | `backend/routers/ai_agents.py` | router | AI agent profiles (definitions only — no execution engine yet) + live stats for registered Windows agents. | 5 | test_security_phase2.py, test_sqlite_security_integration.py |
| 40 | `backend/routers/apks.py` | router | APK file library stored in SQLite metadata and local files outside SQLite. | 5 | test_sqlite_security_integration.py |
| 41 | `backend/routers/assistant.py` | router | JARVIS manages its own settings from natural language, with server-side authorization, and audits itself. | 10 | test_model_tracking.py |
| 42 | `backend/routers/audit.py` | router | — | 1 | test_sqlite_security_integration.py |
| 43 | `backend/routers/auth.py` | router | Login / logout / session info / password change, plus admin user management. | 9 | test_desktop_core.py, test_hub_security.py, test_security_phase2.py, test_sqlite_security_integration.py, test_tscheck_active_session_counter.py, test_tscheck_audit_and_approval_identity.py, test_tscheck_password_change.py, test_tscheck_security_feed.py, test_tscheck_user_management.py |
| 44 | `backend/routers/automations.py` | router | Recurring automations that add tasks to the task list when due, plus the platform cron webhook. | 8 | test_hub_security.py, test_sqlite_security_integration.py |
| 45 | `backend/routers/capabilities.py` | router | GET /api/capability-registry — the live capability catalog for the signed-in user (role-aware). | 2 | — |
| 46 | `backend/routers/chat.py` | router | Real JARVIS chat on the default model, with persistent conversation history and automatic long-term memory. | 14 | test_model_tracking.py, test_sqlite_security_integration.py |
| 47 | `backend/routers/desktop_release.py` | router | Windows desktop app release channel (public, no session: the app checks before anyone signs in). | 3 | test_desktop_release.py, test_sqlite_security_integration.py |
| 48 | `backend/routers/hub.py` | router | Uygulama Merkezi + Uzman Ajan Yönetim Merkezi API. | 34 | test_desktop_core.py, test_hub_security.py, test_security_phase2.py, test_sqlite_security_integration.py, test_tscheck_active_session_counter.py, test_tscheck_audit_and_approval_identity.py, test_tscheck_security_feed.py |
| 49 | `backend/routers/machine.py` | router | Natural Turkish speech via OpenAI TTS (Emergent universal key) + machine hardware/storage readings. | 3 | test_sqlite_security_integration.py, test_tts.py |
| 50 | `backend/routers/memory.py` | router | Long-term memory entries (per user) + memory overview/search over entries and tasks. | 7 | test_sqlite_security_integration.py |
| 51 | `backend/routers/meta.py` | router | Public instance identity: used by the desktop shell (readiness), and later by the cloud bridge / mobile app. | 2 | test_desktop_core.py, test_hub_security.py, test_sqlite_security_integration.py |
| 52 | `backend/routers/plugins.py` | router | Plugin registry. Registering/enabling a plugin records its manifest; it does NOT connect any third-party se... | 10 | test_security_phase2.py |
| 53 | `backend/routers/report.py` | router | — | 2 | — |
| 54 | `backend/routers/security.py` | router | Live security feed for admins: recent security-relevant audit events + 24 h counters. | 3 | test_hub_security.py, test_sqlite_security_integration.py, test_tscheck_active_session_counter.py, test_tscheck_security_feed.py |
| 55 | `backend/routers/settings.py` | router | Settings Center: per-user (general, voice, profile) and system-wide (permissions, internet, security) setti... | 8 | test_hub_security.py, test_sqlite_security_integration.py, test_tscheck_active_session_counter.py, test_tscheck_security_feed.py |
| 56 | `backend/routers/system.py` | router | Live system summary computed from SQLite. External services are reported as not connected — never active. | 1 | test_sqlite_security_integration.py |
| 57 | `backend/routers/tasks.py` | router | — | 5 | test_sqlite_security_integration.py |
| 58 | `backend/routers/voice_providers.py` | router | External voice providers (ElevenLabs). Admin manages the key (Fernet-encrypted, only a mask is ever returned); | 6 | test_sqlite_security_integration.py, test_tts.py |
| 59 | `backend/models/assistant.py` | model | Assistant-driven settings management + system diagnostics. TS mirror: frontend/src/lib/assistant.ts. | 7 | — |
| 60 | `backend/models/auth.py` | model | Auth models. Mirrored by hand in frontend/src/lib/auth.ts. | 11 | — |
| 61 | `backend/models/core.py` | model | Persistent Phase-1 models: tasks, agents, safe actions, audit events, plugins, system status. | 24 | test_hub_security.py |
| 62 | `backend/models/desktop_release.py` | model | — | 1 | — |
| 63 | `backend/models/hub.py` | model | Uygulama Merkezi + Uzman Ajanlar (App Hub) models. | 28 | test_hub_sqlite_repository.py |
| 64 | `backend/models/meta.py` | model | Instance meta model. Mirrored by hand in frontend/src/lib/auth.ts (AppMeta). | 1 | — |
| 65 | `backend/models/report.py` | model | — | 7 | — |
| 66 | `backend/models/settings.py` | model | Settings Center models (Ayarlar Merkezi). | 56 | test_tts.py |

## Machine-readable snapshot

`docs/modules.json` holds the same data plus public symbol names, endpoints,
reverse dependencies (`required_by`) and test mappings.
