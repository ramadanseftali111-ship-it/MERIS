-- Reconstructed from backend Pydantic models and MongoDB write/read sources.
-- No source-unsupported foreign keys, CHECK constraints, or defaults are added.
-- MongoDB-only apks.grid_id is intentionally omitted.

PRAGMA foreign_keys=OFF;

CREATE TABLE status_checks (
  id TEXT PRIMARY KEY NOT NULL,
  client_name TEXT,
  timestamp TEXT
);

CREATE TABLE tasks (
  id TEXT PRIMARY KEY NOT NULL,
  title TEXT,
  description TEXT,
  priority TEXT,
  due_date TEXT,
  status TEXT,
  created_at TEXT,
  updated_at TEXT
);

CREATE TABLE agents (
  id TEXT PRIMARY KEY NOT NULL,
  name TEXT,
  hostname TEXT,
  os_version TEXT,
  agent_version TEXT,
  registered_at TEXT,
  last_heartbeat_at TEXT,
  heartbeat_count INTEGER,
  control_enabled INTEGER,
  revoked INTEGER,
  revoked_at TEXT,
  token_hash TEXT,
  enrollment_id TEXT,
  hub_last_poll_at TEXT
);

CREATE TABLE actions (
  id TEXT PRIMARY KEY NOT NULL,
  agent_id TEXT,
  agent_name TEXT,
  kind TEXT,
  risk TEXT,
  target TEXT,
  reason TEXT,
  requested_by TEXT,
  status TEXT,
  requires_target_confirmation INTEGER,
  created_at TEXT,
  expires_at TEXT,
  decided_at TEXT,
  decided_by TEXT,
  decision_note TEXT,
  execution_status TEXT
);

CREATE TABLE audit_events (
  id TEXT PRIMARY KEY NOT NULL,
  timestamp TEXT,
  actor TEXT,
  event TEXT,
  entity_type TEXT,
  entity_id TEXT,
  summary TEXT,
  details TEXT
);

CREATE TABLE users (
  id TEXT PRIMARY KEY NOT NULL,
  username TEXT,
  display_name TEXT,
  password_hash TEXT,
  role TEXT,
  disabled INTEGER,
  created_at TEXT,
  must_change_password INTEGER,
  updated_at TEXT
);
CREATE UNIQUE INDEX uq_users_username ON users(username);

CREATE TABLE sessions (
  id TEXT PRIMARY KEY NOT NULL,
  token_hash TEXT,
  csrf TEXT,
  user_id TEXT,
  created_at TEXT,
  last_seen_at TEXT,
  expires_at TEXT,
  ip TEXT,
  user_agent TEXT
);
CREATE UNIQUE INDEX uq_sessions_token_hash ON sessions(token_hash);

CREATE TABLE login_attempts (
  id INTEGER PRIMARY KEY,
  username TEXT,
  ip TEXT,
  at TEXT
);

CREATE TABLE agent_enrollments (
  id TEXT PRIMARY KEY NOT NULL,
  label TEXT,
  code_hash TEXT,
  used INTEGER,
  used_at TEXT,
  agent_id TEXT,
  created_by TEXT,
  created_at TEXT,
  expires_at TEXT
);
CREATE UNIQUE INDEX uq_agent_enrollments_code_hash ON agent_enrollments(code_hash);

CREATE TABLE plugins (
  id TEXT PRIMARY KEY NOT NULL,
  slug TEXT,
  name TEXT,
  version TEXT,
  description TEXT,
  category TEXT,
  capabilities TEXT,
  enabled INTEGER,
  connection_status TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE UNIQUE INDEX uq_plugins_slug ON plugins(slug);

CREATE TABLE user_settings (
  user_id TEXT PRIMARY KEY NOT NULL,
  general TEXT,
  voice TEXT,
  conversation TEXT,
  updated_at TEXT
);

CREATE TABLE ai_providers (
  id TEXT PRIMARY KEY NOT NULL,
  slug TEXT,
  name TEXT,
  kind TEXT,
  endpoint_url TEXT,
  model TEXT,
  models TEXT,
  has_key INTEGER,
  key_mask TEXT,
  api_key_enc TEXT,
  enabled INTEGER,
  builtin INTEGER,
  status TEXT,
  last_tested_at TEXT,
  last_latency_ms INTEGER,
  last_error TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE UNIQUE INDEX uq_ai_providers_slug ON ai_providers(slug);

CREATE TABLE memory_entries (
  id TEXT PRIMARY KEY NOT NULL,
  user_id TEXT,
  kind TEXT,
  content TEXT,
  tags TEXT,
  source TEXT,
  created_at TEXT,
  updated_at TEXT
);

CREATE TABLE ai_agents (
  id TEXT PRIMARY KEY NOT NULL,
  name TEXT,
  role TEXT,
  description TEXT,
  provider_id TEXT,
  model TEXT,
  capabilities TEXT,
  duties TEXT,
  enabled INTEGER,
  runtime TEXT,
  runs INTEGER,
  created_at TEXT,
  updated_at TEXT
);

CREATE TABLE automations (
  id TEXT PRIMARY KEY NOT NULL,
  title TEXT,
  task_title TEXT,
  task_description TEXT,
  task_priority TEXT,
  schedule_type TEXT,
  time TEXT,
  weekdays TEXT,
  day_of_month INTEGER,
  run_date TEXT,
  timezone TEXT,
  enabled INTEGER,
  next_run_at TEXT,
  last_run_at TEXT,
  run_count INTEGER,
  created_by TEXT,
  created_at TEXT,
  updated_at TEXT
);

CREATE TABLE automation_runs (
  id TEXT PRIMARY KEY NOT NULL,
  automation_id TEXT,
  automation_title TEXT,
  run_at TEXT,
  trigger TEXT,
  status TEXT,
  task_id TEXT,
  task_title TEXT,
  error TEXT
);

CREATE TABLE cron_runs (
  run_id TEXT PRIMARY KEY NOT NULL,
  at TEXT
);

CREATE TABLE chat_messages (
  id TEXT PRIMARY KEY NOT NULL,
  user_id TEXT,
  role TEXT,
  text TEXT,
  provider_name TEXT,
  model TEXT,
  served_model TEXT,
  created_at TEXT
);

CREATE TABLE assistant_pending (
  id TEXT PRIMARY KEY NOT NULL,
  user_id TEXT,
  summary TEXT,
  level TEXT,
  ops TEXT,
  status TEXT,
  source TEXT,
  result TEXT,
  created_at TEXT,
  expires_at TEXT
);

CREATE TABLE diagnostic_runs (
  id TEXT PRIMARY KEY NOT NULL,
  actor TEXT,
  results TEXT,
  counts TEXT,
  repairs INTEGER,
  pending TEXT,
  summary TEXT,
  duration_ms INTEGER,
  created_at TEXT
);

CREATE TABLE apks (
  id TEXT PRIMARY KEY NOT NULL,
  filename TEXT,
  size INTEGER,
  sha256 TEXT,
  valid_apk INTEGER,
  package_name TEXT,
  version_name TEXT,
  version_code TEXT,
  min_sdk TEXT,
  label TEXT,
  notes TEXT,
  device_status TEXT,
  uploaded_by TEXT,
  uploaded_at TEXT
);

CREATE TABLE hub_connections (
  platform_slug TEXT PRIMARY KEY NOT NULL,
  status TEXT,
  status_note TEXT,
  config TEXT,
  secret_masks TEXT,
  creds_enc TEXT,
  oauth_connected INTEGER,
  granted_scopes TEXT,
  webhook_token_enc TEXT,
  browser_allowed INTEGER,
  last_error TEXT,
  last_tested_at TEXT,
  method TEXT,
  created_at TEXT,
  updated_at TEXT
);

CREATE TABLE hub_agents (
  slug TEXT PRIMARY KEY NOT NULL,
  name TEXT,
  platform_slug TEXT,
  category TEXT,
  expertise TEXT,
  instructions TEXT,
  enabled INTEGER,
  state TEXT,
  permissions TEXT,
  schedule TEXT,
  stats TEXT,
  handoff_to TEXT,
  ops TEXT,
  data_mode TEXT,
  created_at TEXT,
  updated_at TEXT
);

CREATE TABLE hub_tasks (
  id TEXT PRIMARY KEY NOT NULL,
  agent_slug TEXT,
  op TEXT,
  op_name TEXT,
  input TEXT,
  status TEXT,
  progress INTEGER,
  progress_note TEXT,
  method TEXT,
  environment TEXT,
  data_mode TEXT,
  result TEXT,
  error TEXT,
  requires_approval INTEGER,
  approved INTEGER,
  approval_id TEXT,
  parent_id TEXT,
  run_id TEXT,
  origin TEXT,
  created_by TEXT,
  attempts INTEGER,
  active_key TEXT,
  desktop_agent_id TEXT,
  created_at TEXT,
  started_at TEXT,
  finished_at TEXT,
  duration_ms INTEGER
);
CREATE UNIQUE INDEX uq_hub_tasks_active_key
  ON hub_tasks(active_key)
  WHERE typeof(active_key) = 'text';

CREATE TABLE hub_approvals (
  id TEXT PRIMARY KEY NOT NULL,
  task_id TEXT,
  agent_slug TEXT,
  op TEXT,
  title TEXT,
  summary TEXT,
  risk TEXT,
  payload TEXT,
  data_mode TEXT,
  status TEXT,
  created_at TEXT,
  expires_at TEXT,
  decided_by TEXT,
  decided_at TEXT,
  note TEXT
);

CREATE TABLE hub_activity (
  id TEXT PRIMARY KEY NOT NULL,
  agent_slug TEXT,
  platform_slug TEXT,
  task_id TEXT,
  level TEXT,
  event TEXT,
  message TEXT,
  at TEXT,
  sensitive INTEGER
);

CREATE TABLE hub_errors (
  id TEXT PRIMARY KEY NOT NULL,
  agent_slug TEXT,
  platform_slug TEXT,
  task_id TEXT,
  level TEXT,
  event TEXT,
  message TEXT,
  at TEXT,
  sensitive INTEGER
);

CREATE TABLE hub_messages (
  id TEXT PRIMARY KEY NOT NULL,
  from_agent TEXT,
  to_agent TEXT,
  kind TEXT,
  task_id TEXT,
  child_task_id TEXT,
  summary TEXT,
  at TEXT
);

CREATE TABLE hub_events (
  id TEXT PRIMARY KEY NOT NULL,
  platform_slug TEXT,
  topic TEXT,
  verified INTEGER,
  payload_preview TEXT,
  task_ids TEXT,
  received_at TEXT,
  message TEXT,
  processed INTEGER,
  body_hash TEXT
);

CREATE TABLE model_usage (
  id INTEGER PRIMARY KEY,
  user_id TEXT,
  source TEXT,
  task TEXT,
  provider_id TEXT,
  provider_name TEXT,
  provider_kind TEXT,
  requested_model TEXT,
  served_model TEXT,
  verified INTEGER,
  latency_ms INTEGER,
  at TEXT
);

CREATE TABLE hub_webhook_seen (
  key TEXT PRIMARY KEY NOT NULL,
  seen_at TEXT,
  expires_at TEXT
);

CREATE TABLE hub_agent_memory (
  id TEXT PRIMARY KEY NOT NULL,
  agent_slug TEXT,
  kind TEXT,
  content TEXT,
  task_id TEXT,
  created_at TEXT
);

CREATE TABLE hub_runs (
  id TEXT PRIMARY KEY NOT NULL,
  message TEXT,
  planner TEXT,
  plan TEXT,
  task_ids TEXT,
  status TEXT,
  summary TEXT,
  created_by TEXT,
  created_at TEXT
);

CREATE TABLE hub_oauth_states (
  state_hash TEXT PRIMARY KEY NOT NULL,
  slug TEXT,
  redirect_uri TEXT,
  actor TEXT,
  created_at TEXT,
  expires_at TEXT
);

CREATE TABLE instance (
  _id TEXT PRIMARY KEY NOT NULL,
  instance_id TEXT,
  created_at TEXT,
  setup_done INTEGER,
  setup_at TEXT,
  until TEXT
);

CREATE TABLE system_settings (
  _id TEXT PRIMARY KEY NOT NULL,
  permissions TEXT,
  internet TEXT,
  security TEXT,
  ai_default TEXT,
  ai_routing TEXT,
  updated_at TEXT
);

CREATE TABLE voice_providers (
  slug TEXT PRIMARY KEY NOT NULL,
  name TEXT,
  api_key_enc TEXT,
  key_mask TEXT,
  status TEXT,
  last_error TEXT,
  last_tested_at TEXT,
  model_id TEXT,
  default_voice_id TEXT,
  voices TEXT
);
