import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from lib.hub_sqlite import HubSQLiteRepository
from lib.sqlite_runtime import SQLiteRuntime
from lib.sqlite_schema import apply_schema


class HubSQLiteRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.runtime = SQLiteRuntime(Path(self.tempdir.name) / "jarvis.sqlite3")
        apply_schema(self.runtime)
        self.repo = HubSQLiteRepository(self.runtime)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_cloud_claim_is_atomic_and_excludes_stopped_agents(self) -> None:
        now = datetime.now(timezone.utc)
        self.repo.ensure_hub_agent("stopped", {"state": "stopped"})
        for task_id, agent in (("blocked", "stopped"), ("ready", "active")):
            self.repo.upsert_task({"id": task_id, "agent_slug": agent, "status": "queued", "environment": "cloud",
                                   "input": {"value": 7}, "created_at": now})
        barrier = threading.Barrier(2)

        def claim() -> dict | None:
            barrier.wait()
            return self.repo.claim_cloud_task(now)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: claim(), range(2)))
        claimed = [result for result in results if result is not None]
        self.assertEqual(len(claimed), 1)
        self.assertEqual(claimed[0]["id"], "ready")
        self.assertEqual(claimed[0]["input"], {"value": 7})
        self.assertEqual(claimed[0]["attempts"], 1)
        self.assertEqual(self.repo.get_task("blocked")["status"], "queued")

    def test_recover_requeues_and_fails_exhausted_cloud_tasks(self) -> None:
        now = datetime.now(timezone.utc)
        self.repo.ensure_hub_agent("retry", {"state": "running", "stats": {}})
        self.repo.ensure_hub_agent("failed", {"state": "running", "stats": {}})
        for task_id, attempts in (("retry", 2), ("failed", 3)):
            self.repo.upsert_task({"id": task_id, "agent_slug": task_id, "status": "running", "environment": "cloud",
                                   "op": "test", "created_at": now, "started_at": now, "attempts": attempts,
                                   "active_key": task_id})
        failures = self.repo.recover_cloud_tasks(now)
        self.assertEqual([task["id"] for task in failures], ["failed"])
        self.assertEqual(self.repo.get_task("retry")["status"], "queued")
        failed = self.repo.get_task("failed")
        self.assertEqual(failed["status"], "failed")
        self.assertIsNone(failed["active_key"])
        self.assertEqual(self.repo.get_hub_agent("retry")["state"], "idle")
        failed_agent = self.repo.get_hub_agent("failed")
        self.assertEqual(failed_agent["state"], "error")
        self.assertEqual(failed_agent["stats"]["failed"], 1)

    def test_expired_approval_cancels_task_and_releases_key(self) -> None:
        now = datetime.now(timezone.utc)
        self.repo.upsert_task({"id": "task", "agent_slug": "crm", "status": "awaiting_approval",
                               "environment": "cloud", "created_at": now, "active_key": "key"})
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO hub_approvals(id,task_id,status,expires_at) VALUES(?,?,?,?)",
                               ("approval", "task", "pending", now.isoformat(timespec="seconds")))
        self.assertEqual(self.repo.expire_approvals(now), 1)
        self.assertEqual(self.repo.expire_approvals(now), 0)
        task = self.repo.get_task("task")
        self.assertEqual(task["status"], "cancelled")
        self.assertIsNone(task["active_key"])
        with self.runtime.connect() as connection:
            self.assertEqual(connection.execute("SELECT status FROM hub_approvals WHERE id='approval'").fetchone()[0], "expired")

    def test_agent_nested_schedule_update_and_restart_requeue(self) -> None:
        now = datetime.now(timezone.utc)
        self.repo.ensure_hub_agent("crm", {"schedule": {"enabled": False, "every_minutes": 60, "ops": []}})
        self.assertTrue(self.repo.update_hub_agent("crm", {"schedule.every_minutes": 30, "schedule.ops": ["customers.summary"], "schedule.enabled": True}))
        schedule = self.repo.get_hub_agent("crm")["schedule"]
        self.assertEqual(schedule["every_minutes"], 30)
        self.assertEqual(schedule["ops"], ["customers.summary"])
        self.assertTrue(schedule["enabled"])
        self.repo.upsert_task({"id": "running-task", "agent_slug": "crm", "status": "running", "environment": "cloud", "created_at": now})
        self.assertEqual(self.repo.restart_agent_tasks("crm"), 1)
        task = self.repo.get_task("running-task")
        self.assertEqual(task["status"], "queued")
        self.assertEqual(task["progress_note"], "Ajan yeniden başlatıldı")

    def test_due_schedule_is_claimed_only_once(self) -> None:
        now = datetime.now(timezone.utc)
        self.repo.ensure_hub_agent("scheduled", {"schedule": {"enabled": True, "every_minutes": 60, "ops": []}})
        self.repo.ensure_hub_agent("stopped", {"state": "stopped", "schedule": {"enabled": True, "ops": []}})
        barrier = threading.Barrier(2)

        def claim() -> list[dict]:
            barrier.wait()
            return self.repo.claim_due_schedules(now)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: claim(), range(2)))
        self.assertEqual([agent["slug"] for result in results for agent in result], ["scheduled"])
        self.assertGreater(datetime.fromisoformat(self.repo.get_hub_agent("scheduled")["schedule"]["next_run_at"]), now)

    def test_enqueue_task_and_approval_are_atomic(self) -> None:
        from models.hub import Approval, HubTask

        now = datetime.now(timezone.utc)
        task = HubTask(agent_slug="crm", op="test", status="awaiting_approval", requires_approval=True)
        approval = Approval(task_id=task.id, agent_slug="crm", op="test", title="Test", summary="Test",
                            risk="high", expires_at=now)
        task.approval_id = approval.id
        record = {**task.model_dump(), "active_key": "same"}
        self.assertIsNone(self.repo.enqueue_task(record, approval.model_dump()))
        self.assertEqual(self.repo.enqueue_task(record, approval.model_dump())["id"], task.id)
        with self.runtime.connect() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM hub_tasks").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT count(*) FROM hub_approvals").fetchone()[0], 1)
        invalid = {**record, "id": "second", "active_key": "other"}
        with self.assertRaises(Exception):
            self.repo.enqueue_task(invalid, approval.model_dump())
        self.assertIsNone(self.repo.get_task("second"))

    def test_approval_decision_has_one_winner(self) -> None:
        from models.hub import Approval, HubTask

        now = datetime.now(timezone.utc)
        task = HubTask(agent_slug="crm", op="test", status="awaiting_approval", requires_approval=True)
        approval = Approval(task_id=task.id, agent_slug="crm", op="test", title="Test", summary="Test",
                            risk="high", expires_at=now + timedelta(hours=1))
        task.approval_id = approval.id
        self.repo.enqueue_task({**task.model_dump(), "active_key": "same"}, approval.model_dump())
        barrier = threading.Barrier(2)

        def decide(decision: str) -> str:
            barrier.wait()
            return self.repo.decide_approval(approval.id, decision, "owner", "", now)[0]

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(decide, ("approved", "rejected")))
        self.assertEqual(sorted(outcomes), ["conflict", "decided"])
        self.assertIn(self.repo.get_task(task.id)["status"], ("queued", "rejected"))
        self.assertEqual(self.repo.decide_approval("missing", "approved", "owner", "", now)[0], "missing")

    def test_expired_approval_with_offset_cannot_be_decided(self) -> None:
        now = datetime.now(timezone.utc)
        expired = (now - timedelta(minutes=1)).astimezone(timezone(timedelta(hours=3)))
        with self.runtime.immediate_transaction() as connection:
            connection.execute("INSERT INTO hub_approvals(id,status,expires_at) VALUES(?,?,?)",
                               ("expired", "pending", expired.isoformat()))
        self.assertEqual(self.repo.decide_approval("expired", "approved", "owner", "", now)[0], "conflict")

    def test_connection_agent_task_activity_lifecycle(self) -> None:
        now = datetime.now(timezone.utc)
        self.repo.upsert_connection("custom_site", {"status": "configured", "config": {"base_url": "https://example.com"}, "secret_masks": {"token": "***"}})
        connection = self.repo.get_connection("custom_site")
        self.assertEqual(connection["config"]["base_url"], "https://example.com")

        agent = self.repo.ensure_hub_agent("crm", {"name": "CRM", "enabled": True, "state": "idle", "instructions": "yardımcı", "permissions": {"read": True}, "schedule": {"enabled": False}, "stats": {}, "created_at": now})
        self.assertEqual(agent["permissions"]["read"], True)

        task = {"id": "task-1", "agent_slug": "crm", "op": "customers.summary", "op_name": "Müşteri özeti", "input": {"period": "30d"},
                "status": "queued", "progress": 0, "progress_note": "", "method": "internal", "environment": "cloud", "data_mode": "real",
                "result": None, "error": "", "requires_approval": 0, "approved": 0, "approval_id": None, "parent_id": None,
                "run_id": None, "origin": "user", "created_by": "admin", "attempts": 0, "active_key": "crm:summary",
                "desktop_agent_id": None, "created_at": now, "started_at": None, "finished_at": None, "duration_ms": 0}
        self.assertTrue(self.repo.upsert_task(task))
        self.assertFalse(self.repo.upsert_task(task))
        self.assertEqual(self.repo.get_task("task-1")["input"], {"period": "30d"})
        self.assertIsNone(self.repo.get_task("task-1")["started_at"])
        self.assertIsNone(self.repo.get_task("task-1")["result"])
        updated = self.repo.update_task("task-1", {"status": "running", "progress": 20, "started_at": now})
        self.assertEqual(updated["status"], "running")
        self.assertEqual(updated["progress"], 20)

        entry = {"id": "activity-1", "agent_slug": "crm", "platform_slug": "crm", "task_id": "task-1", "level": "info",
                 "event": "task.started", "message": "Başladı", "at": now, "sensitive": False}
        self.repo.append_activity("hub_activity", entry)
        with self.runtime.connect() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM hub_activity").fetchone()[0], 1)

        self.repo.append_message({"id": "message-1", "from_agent": "crm", "to_agent": "support", "kind": "handoff", "task_id": "task-1", "child_task_id": None, "summary": "Teslim", "at": now})
        self.repo.append_agent_memory({"id": "memory-1", "agent_slug": "crm", "kind": "fact", "content": "Müşteri tercih etti", "task_id": "task-1", "created_at": now})

        reopened = HubSQLiteRepository(self.runtime)
        self.assertEqual(reopened.get_connection("custom_site")["status"], "configured")
        self.assertEqual(reopened.get_task("task-1")["status"], "running")
        self.assertEqual(reopened.get_hub_agent("crm")["instructions"], "yardımcı")
        self.assertTrue(reopened.delete_connection("custom_site"))

    def test_webhook_event_insert_and_desktop_claim(self) -> None:
        now = datetime.now(timezone.utc)
        event = {"id": "event-1", "platform_slug": "custom_site", "topic": "message", "verified": True,
                 "payload_preview": "Merhaba", "processed": False, "body_hash": "hash", "message": {"text": "Merhaba"}}
        self.repo.insert_events([event])
        listed = self.repo.list_events("custom_site", 10)
        self.assertEqual(listed[0]["id"], "event-1")
        self.assertIsNotNone(listed[0]["received_at"])
        self.repo.upsert_task({"id": "desktop-task", "agent_slug": "windows_pc", "status": "queued", "environment": "desktop",
                               "input": {"path": "C:/tmp"}, "created_at": now, "desktop_agent_id": None,
                               "active_key": "desktop:test", "attempts": 0})
        claimed = self.repo.claim_desktop_task("agent-1", [], now)
        self.assertEqual(claimed["id"], "desktop-task")
        self.assertTrue(self.repo.update_desktop_progress("desktop-task", "agent-1", 42, "İşleniyor"))
        running = self.repo.get_desktop_task("desktop-task", "agent-1")
        self.assertEqual(running["progress"], 42)
        self.assertEqual(running["input"], {"path": "C:/tmp"})


class HubWorkerSQLiteTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_customer_summary_handler_uses_sqlite(self) -> None:
        from lib.hub import engine, handlers

        with tempfile.TemporaryDirectory() as directory:
            runtime = SQLiteRuntime(Path(directory) / "jarvis.sqlite3")
            apply_schema(runtime)
            repository = HubSQLiteRepository(runtime)
            repository.ensure_hub_agent("crm", {"state": "idle", "stats": {}})
            repository.upsert_task({"id": "summary", "agent_slug": "crm", "op": "customers.summary",
                                    "status": "queued", "environment": "cloud", "created_at": datetime.now(timezone.utc)})
            task = repository.claim_cloud_task(datetime.now(timezone.utc))
            with patch.object(engine, "get_auth_repository", return_value=SimpleNamespace(runtime=runtime)), \
                 patch.object(handlers, "get_auth_repository", return_value=SimpleNamespace(runtime=runtime)):
                await engine.run_task(task)
            result = repository.get_task("summary")
            self.assertEqual(result["status"], "succeeded")
            self.assertEqual(result["result"]["metrics"], {"bugun_soru": 0, "onay_bekleyen_yanit": 0})

    async def test_claimed_task_runs_and_records_result(self) -> None:
        from lib.hub import engine
        from lib.hub.catalog import AGENTS

        with tempfile.TemporaryDirectory() as directory:
            runtime = SQLiteRuntime(Path(directory) / "jarvis.sqlite3")
            apply_schema(runtime)
            repository = HubSQLiteRepository(runtime)
            slug = next(iter(AGENTS))
            operation = AGENTS[slug]["ops"][0].key
            now = datetime.now(timezone.utc)
            repository.ensure_hub_agent(slug, {"state": "idle", "stats": {}})
            repository.upsert_task({"id": "worker-task", "agent_slug": slug, "op": operation,
                                    "op_name": "Test", "status": "queued", "environment": "cloud",
                                    "input": {"example": True}, "created_at": now, "active_key": "key"})
            task = repository.claim_cloud_task(now)
            with patch.object(engine, "get_auth_repository", return_value=SimpleNamespace(runtime=runtime)), \
                 patch("lib.hub.handlers.execute", new_callable=AsyncMock, return_value={"summary": "Completed"}):
                await engine.run_task(task)
            finished = repository.get_task("worker-task")
            self.assertEqual(finished["status"], "succeeded")
            self.assertEqual(finished["result"], {"summary": "Completed"})
            self.assertIsNone(finished["active_key"])
            self.assertEqual(repository.get_hub_agent(slug)["stats"]["succeeded"], 1)
            with runtime.connect() as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM hub_agent_memory").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT count(*) FROM hub_activity WHERE event='task.succeeded'").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
