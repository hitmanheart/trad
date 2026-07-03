"""Background task dispatcher utilities for the UI layer."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from typing import Any, Protocol, TypeVar, cast

import streamlit as st

R = TypeVar("R")
R_co = TypeVar("R_co", covariant=True)


class _SessionStateLike(Protocol):
    def __contains__(self, key: object) -> bool: ...
    def __getitem__(self, key: str) -> Any: ...
    def __setitem__(self, key: str, value: Any) -> None: ...
    def get(self, key: str, default: object = None) -> Any: ...
    def setdefault(self, key: str, default: Any) -> Any: ...


class _CacheDecorator(Protocol):
    def __call__(
        self,
        *_args: object,
        **_kwargs: object,
    ) -> Callable[[Callable[..., R]], Callable[..., R]]: ...


class _ClearableCallable(Protocol[R_co]):
    clear: Callable[[], None]

    def __call__(self, *args: object, **kwargs: object) -> R_co: ...

_cache_resource = getattr(st, "cache_resource", None) or getattr(st, "cache_data", None)


def _noop_cache_decorator(
    *_args: object,
    **_kwargs: object,
) -> Callable[[Callable[..., R]], Callable[..., R]]:
    def decorator(func: Callable[..., R]) -> Callable[..., R]:
        def wrapper(*args: object, **kwargs: object) -> R:
            return func(*args, **kwargs)

        def clear() -> None:
            return None

        clearable_wrapper = cast(_ClearableCallable[R], wrapper)
        clearable_wrapper.clear = clear
        return wrapper

    return decorator


cache_resource = cast(_CacheDecorator, _cache_resource or _noop_cache_decorator)
TASK_DISPATCHER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

def _session_state() -> _SessionStateLike:
    return cast(_SessionStateLike, st.session_state)


@cache_resource(show_spinner=False)
def get_task_executor(max_workers: int = 4) -> ThreadPoolExecutor:
    """Return a process-wide thread pool for background tasks."""
    return ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="ui-task")


def submit_background_task(
    task_key: str,
    func: Callable[..., Any],
    *args: object,
    **kwargs: object,
) -> Future:
    """Submit a background task and keep track of it in session state."""
    executor = get_task_executor()
    future = executor.submit(func, *args, **kwargs)

    tasks = _session_state().setdefault("background_tasks", {})
    tasks[task_key] = {
        "future": future,
        "submitted_at": datetime.now(),
    }
    return future


def get_task_status(task_key: str) -> dict[str, Any] | None:
    """Return the latest status snapshot for a background task."""
    tasks = _session_state().get("background_tasks", {})
    task_info = tasks.get(task_key)
    if not task_info:
        return None

    future: Future = task_info["future"]

    if "state" not in task_info and future.done():
        try:
            task_info["result"] = future.result()
            task_info["state"] = "completed"
        except TASK_DISPATCHER_RECOVERABLE_EXCEPTIONS as exc:
            task_info["error"] = str(exc)
            task_info["state"] = "error"

    if "state" not in task_info:
        task_info["state"] = "running"

    return {
        "state": task_info["state"],
        "submitted_at": task_info["submitted_at"],
        "result": task_info.get("result"),
        "error": task_info.get("error"),
        "future": task_info["future"],
    }


def clear_task(task_key: str) -> None:
    """Remove a finished task from session state."""
    tasks = _session_state().get("background_tasks")
    if not tasks:
        return
    tasks.pop(task_key, None)


def clear_all_tasks() -> None:
    """Clear all task bookkeeping from session state."""
    session_state = _session_state()
    if "background_tasks" in session_state:
        session_state["background_tasks"].clear()
