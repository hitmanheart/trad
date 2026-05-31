"""Unit tests for ui.services.task_dispatcher.

Important: do not mutate sys.modules["streamlit"] at import time.
That leaks a minimal stub into the whole pytest process and breaks other tests
that patch streamlit APIs (subheader/columns/metric/...). We only stub the
streamlit handle used by task_dispatcher within this module.
"""

import types
from collections.abc import Callable
from datetime import datetime
from typing import Any, Protocol, cast

import pytest

from zui.services import task_dispatcher


class _StreamlitHandle(Protocol):
    session_state: dict[str, Any]


def _st() -> _StreamlitHandle:
    return cast(_StreamlitHandle, task_dispatcher.__dict__["st"])


@pytest.fixture(autouse=True)
def stub_task_dispatcher_streamlit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide a minimal streamlit-like object for task_dispatcher only."""

    def _cache_resource(*_args: object, **_kwargs: object) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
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

    def __init__(self, *, result: object = None, error: Exception | None = None, done: bool = True) -> None:
        self._result = result
        self._error = error
        self._done = done

    def done(self) -> bool:
        return self._done

    def result(self) -> object:
        if self._error is not None:
            raise self._error
        return self._result


@pytest.fixture(autouse=True)
def reset_session_state(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_st(), "session_state", {})


def test_submit_background_task_records_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, tuple[Callable[..., object], tuple[object, ...], dict[str, object]]] = {}

    class DummyExecutor:
        def submit(self, func: Callable[..., object], *args: object, **kwargs: object) -> ImmediateFuture:
            captured["called"] = (func, args, kwargs)
            return ImmediateFuture(result=func(*args, **kwargs))

    monkeypatch.setattr(task_dispatcher, "get_task_executor", lambda: DummyExecutor())

    def sample_job(x: int) -> int:
        return x * 2

    future = task_dispatcher.submit_background_task("job", sample_job, 21)

    assert future.result() == 42
    assert captured["called"][0] is sample_job

    entry = _st().session_state["background_tasks"]["job"]
    assert entry["future"] is future
    assert isinstance(entry["submitted_at"], datetime)


def test_get_task_status_running(monkeypatch: pytest.MonkeyPatch) -> None:
    future = ImmediateFuture(done=False)
    _st().session_state["background_tasks"] = {
        "job": {"future": future, "submitted_at": datetime.now()},
    }

    status = task_dispatcher.get_task_status("job")

    assert status is not None
    assert status["state"] == "running"
    assert status["result"] is None


def test_get_task_status_completed(monkeypatch: pytest.MonkeyPatch) -> None:
    future = ImmediateFuture(result="done")
    _st().session_state["background_tasks"] = {
        "job": {"future": future, "submitted_at": datetime.now()},
    }

    status = task_dispatcher.get_task_status("job")

    assert status is not None
    assert status["state"] == "completed"
    assert status["result"] == "done"

    # Calling again should retain cached status
    status_repeat = task_dispatcher.get_task_status("job")
    assert status_repeat is not None
    assert status_repeat["state"] == "completed"


def test_get_task_status_error(monkeypatch: pytest.MonkeyPatch) -> None:
    future = ImmediateFuture(error=RuntimeError("boom"))
    _st().session_state["background_tasks"] = {
        "job": {"future": future, "submitted_at": datetime.now()},
    }

    status = task_dispatcher.get_task_status("job")

    assert status is not None
    assert status["state"] == "error"
    assert status["error"] == "boom"


def test_clear_task_removes_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    future = ImmediateFuture(result=1)
    _st().session_state["background_tasks"] = {
        "job": {"future": future, "submitted_at": datetime.now()},
    }

    task_dispatcher.clear_task("job")

    assert "job" not in _st().session_state["background_tasks"]


def test_clear_all_tasks(monkeypatch: pytest.MonkeyPatch) -> None:
    _st().session_state["background_tasks"] = {
        "job1": {"future": ImmediateFuture(result=1), "submitted_at": datetime.now()},
        "job2": {"future": ImmediateFuture(result=2), "submitted_at": datetime.now()},
    }

    task_dispatcher.clear_all_tasks()

    assert _st().session_state["background_tasks"] == {}
