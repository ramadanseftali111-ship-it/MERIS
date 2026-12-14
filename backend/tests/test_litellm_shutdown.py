"""LiteLLM's exit cleanup still runs after pytest closes its current loop."""
import asyncio
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from tests.conftest import _clear_closed_event_loop, pytest_unconfigure

BACKEND = Path(__file__).resolve().parents[1]


def test_pytest_shutdown_keeps_open_loop(monkeypatch):
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace())
    loop = SimpleNamespace(is_closed=lambda: False)
    calls = []
    monkeypatch.setattr(asyncio, "get_event_loop", lambda: loop)
    monkeypatch.setattr(asyncio, "set_event_loop", calls.append)
    _clear_closed_event_loop()
    assert calls == []


def test_pending_callbacks_preserve_an_open_loop(monkeypatch):
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace())
    flushed, set_calls = [], []

    async def clear_queue():
        flushed.append(True)

    class OpenLoop:
        def is_closed(self):
            return False

        def is_running(self):
            return False

        def run_until_complete(self, coro):
            try:
                coro.send(None)
            except StopIteration:
                return
            raise AssertionError("unexpected asynchronous suspension")

    worker = SimpleNamespace(_queue=SimpleNamespace(empty=lambda: False), clear_queue=clear_queue)
    monkeypatch.setitem(sys.modules, "litellm.litellm_core_utils.logging_worker", SimpleNamespace(GLOBAL_LOGGING_WORKER=worker))
    loop = OpenLoop()
    monkeypatch.setattr(asyncio, "get_event_loop", lambda: loop)
    monkeypatch.setattr(asyncio, "set_event_loop", set_calls.append)
    pytest_unconfigure(None)
    assert flushed == [True]
    assert asyncio.get_event_loop() is loop and not set_calls


@pytest.mark.asyncio
async def test_running_host_loop_is_untouched(monkeypatch):
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace())
    async def clear_queue():
        raise AssertionError("must not take over a running host loop")
    worker = SimpleNamespace(_queue=SimpleNamespace(empty=lambda: False), clear_queue=clear_queue)
    monkeypatch.setitem(sys.modules, "litellm.litellm_core_utils.logging_worker", SimpleNamespace(GLOBAL_LOGGING_WORKER=worker))
    loop = asyncio.get_running_loop()
    pytest_unconfigure(None)
    assert asyncio.get_running_loop() is loop


def test_closed_loop_is_unregistered_and_litellm_client_is_closed():
    code = '''
import asyncio
import contextvars
import faulthandler
faulthandler.dump_traceback_later(180, exit=True)
import litellm
from litellm.litellm_core_utils.logging_worker import GLOBAL_LOGGING_WORKER
from tests.conftest import pytest_unconfigure
class Probe:
    async def aclose(self):
        print("async client cleanup completed")
async def pending_callback():
    print("queued logging callback completed")
litellm.in_memory_llm_clients_cache.cache_dict["test-probe"] = Probe()
GLOBAL_LOGGING_WORKER._queue = asyncio.Queue()
GLOBAL_LOGGING_WORKER._queue.put_nowait({"coroutine": pending_callback(), "context": contextvars.copy_context()})
loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)
loop.close()
pytest_unconfigure(None)
print("test shutdown completed")
'''
    env = os.environ.copy()
    env.update(LITELLM_LOCAL_MODEL_COST_MAP="True", DO_NOT_TRACK="1", PYTHONIOENCODING="utf-8")
    for key in ("OPENAI_API_KEY", "EMERGENT_LLM_KEY"):
        env.pop(key, None)
    result = subprocess.run([sys.executable, "-W", "always", "-c", code], cwd=BACKEND,
                            env=env, capture_output=True, text=True, encoding="utf-8", timeout=240)
    assert result.returncode == 0, result.stderr
    assert "test shutdown completed" in result.stdout
    assert "queued logging callback completed" in result.stdout
    assert "async client cleanup completed" in result.stdout
    assert "was never awaited" not in result.stderr
