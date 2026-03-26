"""Unit tests for ui.services.task_dispatcher.

Important: do not mutate sys.modules["streamlit"] at import time.
That leaks a minimal stub into the whole pytest process and breaks other tests
that patch streamlit APIs (subheader/columns/metric/...). We only stub the
streamlit handle used by task_dispatcher within this module.
"""

import types
from datetime import datetime

import pytest

from zui.services import task_dispatcher


@pytest.fixture(autouse=True)
def stub_task_dispatcher_streamlit(monkeypatch):
    """Provide a minimal streamlit-like object for task_dispatcher only."""

    def _cache_resource(*_args, **_kwargs):
        def decorator(func):
            return func

        return decorator

    st_stub = types.SimpleNamespace(
        cache_resource=_cache_resource,
        cache_data=_cache_resource,
        session_state={},
    )
    monkeypatch.setattr(task_dispatcher, "st", st_stub, raising=True)


class ImmediateFuture:
    """Simple synchronous Future implementation for testing."""

    def __init__(self, *, result=None, error: Exception | None = None, done: bool = True):
        self._result = result
        self._error = error
        self._done = done

    def done(self) -> bool:
        return self._done

    def result(self):
        if self._error is not None:
            raise self._error
        return self._result


@pytest.fixture(autouse=True)
def reset_session_state(monkeypatch):
    monkeypatch.setattr(task_dispatcher.st, "session_state", {})


def test_submit_background_task_records_entry(monkeypatch):
    captured = {}

    class DummyExecutor:
        def submit(self, func, *args, **kwargs):
            captured["called"] = (func, args, kwargs)
            return ImmediateFuture(result=func(*args, **kwargs))

    monkeypatch.setattr(task_dispatcher, "get_task_executor", lambda: DummyExecutor())

    def sample_job(x):
        return x * 2

    future = task_dispatcher.submit_background_task("job", sample_job, 21)

    assert future.result() == 42
    assert captured["called"][0] is sample_job

    entry = task_dispatcher.st.session_state["background_tasks"]["job"]
    assert entry["future"] is future
    assert isinstance(entry["submitted_at"], datetime)


def test_get_task_status_running(monkeypatch):
    future = ImmediateFuture(done=False)
    task_dispatcher.st.session_state["background_tasks"] = {
        "job": {"future": future, "submitted_at": datetime.now()},
    }

    status = task_dispatcher.get_task_status("job")

    assert status["state"] == "running"
    assert status["result"] is None


def test_get_task_status_completed(monkeypatch):
    future = ImmediateFuture(result="done")
    task_dispatcher.st.session_state["background_tasks"] = {
        "job": {"future": future, "submitted_at": datetime.now()},
    }

    status = task_dispatcher.get_task_status("job")

    assert status["state"] == "completed"
    assert status["result"] == "done"

    # Calling again should retain cached status
    status_repeat = task_dispatcher.get_task_status("job")
    assert status_repeat["state"] == "completed"


def test_get_task_status_error(monkeypatch):
    future = ImmediateFuture(error=RuntimeError("boom"))
    task_dispatcher.st.session_state["background_tasks"] = {
        "job": {"future": future, "submitted_at": datetime.now()},
    }

    status = task_dispatcher.get_task_status("job")

    assert status["state"] == "error"
    assert status["error"] == "boom"


def test_clear_task_removes_entry(monkeypatch):
    future = ImmediateFuture(result=1)
    task_dispatcher.st.session_state["background_tasks"] = {
        "job": {"future": future, "submitted_at": datetime.now()},
    }

    task_dispatcher.clear_task("job")

    assert "job" not in task_dispatcher.st.session_state["background_tasks"]


def test_clear_all_tasks(monkeypatch):
    task_dispatcher.st.session_state["background_tasks"] = {
        "job1": {"future": ImmediateFuture(result=1), "submitted_at": datetime.now()},
        "job2": {"future": ImmediateFuture(result=2), "submitted_at": datetime.now()},
    }

    task_dispatcher.clear_all_tasks()

    assert task_dispatcher.st.session_state["background_tasks"] == {}
