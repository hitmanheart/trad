"""
文件路径: tests/ui/test_web_ui_service_init.py
文件名: test_web_ui_service_init.py
文件职责: 验证 Web UI 后台初始化线程的进程级幂等、失败重试与 session 状态同步契约。
"""

from __future__ import annotations

import logging
import threading
import time
from types import SimpleNamespace

import pytest

import web_ui


class _SessionState(dict):
    def __getattr__(self, key):  # noqa: ANN001, ANN204
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc

    def __setattr__(self, key, value) -> None:  # noqa: ANN001
        self[key] = value


class _ThreadGuardedSessionState(_SessionState):
    def __setitem__(self, key, value) -> None:  # noqa: ANN001
        if threading.current_thread().name == "service-init":
            raise AssertionError("background thread must not mutate session_state")
        super().__setitem__(key, value)


@pytest.fixture(autouse=True)
def _reset_web_ui_state(monkeypatch):
    web_ui._WEB_SERVICE_INIT_STATE.clear()
    web_ui._WEB_SERVICE_INIT_STATE.update(
        {
            "init_started": False,
            "init_completed": False,
            "di_initialized": False,
            "last_error": None,
        }
    )
    monkeypatch.setattr(web_ui, "_WEB_SERVICE_INIT_THREAD", None, raising=True)


def test_initialize_services_uses_process_guard_and_avoids_double_start(monkeypatch) -> None:
    state = _SessionState()
    monkeypatch.setattr(web_ui, "st", SimpleNamespace(session_state=state), raising=True)

    class _DummyThread:
        start_count = 0

        def __init__(self, *, target, daemon, name):  # noqa: ANN001
            self._target = target
            self.daemon = daemon
            self.name = name
            self._alive = False

        def start(self) -> None:
            type(self).start_count += 1
            self._alive = True

        def is_alive(self) -> bool:
            return self._alive

    class _AppConfig:
        def get_container(self):  # noqa: ANN201
            return object()

    monkeypatch.setattr(web_ui.threading, "Thread", _DummyThread, raising=True)
    import bootstrap_app_services
    import zinfra.app_config

    monkeypatch.setattr(
        bootstrap_app_services,
        "register_zservices_adapters",
        lambda container: None,
        raising=True,
    )
    monkeypatch.setattr(
        zinfra.app_config,
        "initialize_app",
        lambda: _AppConfig(),
        raising=True,
    )

    assert web_ui.initialize_services() is True
    assert web_ui.initialize_services() is False
    assert _DummyThread.start_count == 1
    assert state["services_init_started"] is True
    assert state["services_initialized"] is False
    assert state["di_initialized"] is True


def test_initialize_services_retries_after_async_failure(
    monkeypatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    state = _SessionState()
    monkeypatch.setattr(web_ui, "st", SimpleNamespace(session_state=state), raising=True)

    class _ImmediateThread:
        def __init__(self, *, target, daemon, name):  # noqa: ANN001
            self._target = target
            self.daemon = daemon
            self.name = name
            self._alive = False

        def start(self) -> None:
            self._alive = True
            try:
                self._target()
            finally:
                self._alive = False

        def is_alive(self) -> bool:
            return self._alive

    class _AppConfig:
        def get_container(self):  # noqa: ANN201
            return object()

    attempts = {"count": 0}

    class _ServiceManager:
        def start_all_auto_services(self) -> None:
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise RuntimeError("boom")

    class _Processor:
        def is_running(self) -> bool:
            return False

        def start(self) -> None:
            return None

    monkeypatch.setattr(web_ui.threading, "Thread", _ImmediateThread, raising=True)
    monkeypatch.setattr(web_ui, "get_service_manager", lambda: _ServiceManager(), raising=True)

    import bootstrap_app_services
    import zinfra.app_config
    from zservices.events.unified_queue_processor import UnifiedQueueProcessor

    monkeypatch.setattr(
        bootstrap_app_services,
        "register_zservices_adapters",
        lambda container: None,
        raising=True,
    )
    monkeypatch.setattr(
        zinfra.app_config,
        "initialize_app",
        lambda: _AppConfig(),
        raising=True,
    )
    monkeypatch.setattr(
        UnifiedQueueProcessor,
        "get_instance",
        classmethod(lambda cls: _Processor()),
        raising=True,
    )

    caplog.set_level(logging.ERROR)

    assert web_ui.initialize_services() is True
    snap1 = web_ui._get_web_service_init_state()
    assert snap1["init_started"] is False
    assert snap1["init_completed"] is False
    assert "异步启动后台服务失败" in str(snap1["last_error"])
    assert "异步启动后台服务失败: boom" in caplog.text

    assert web_ui.initialize_services() is True
    snap2 = web_ui._get_web_service_init_state()
    assert snap2["init_started"] is True
    assert snap2["init_completed"] is True
    assert attempts["count"] == 2


def test_initialize_services_logs_di_failure(
    monkeypatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    state = _SessionState()
    monkeypatch.setattr(web_ui, "st", SimpleNamespace(session_state=state), raising=True)

    class _DummyThread:
        def __init__(self, *, target, daemon, name):  # noqa: ANN001
            self._target = target
            self.daemon = daemon
            self.name = name
            self._alive = False

        def start(self) -> None:
            self._alive = True

        def is_alive(self) -> bool:
            return self._alive

    monkeypatch.setattr(web_ui.threading, "Thread", _DummyThread, raising=True)

    import zinfra.app_config

    monkeypatch.setattr(
        zinfra.app_config,
        "initialize_app",
        lambda: (_ for _ in ()).throw(RuntimeError("di-boom")),
        raising=True,
    )

    caplog.set_level(logging.ERROR)

    assert web_ui.initialize_services() is True
    snap = web_ui._get_web_service_init_state()
    assert snap["di_initialized"] is False
    assert "DI 初始化/跨层注册失败: di-boom" in str(snap["last_error"])
    assert "DI 初始化/跨层注册失败: di-boom" in caplog.text


def test_initialize_services_background_thread_does_not_write_session_state(monkeypatch) -> None:
    state = _ThreadGuardedSessionState()
    monkeypatch.setattr(web_ui, "st", SimpleNamespace(session_state=state), raising=True)

    class _AppConfig:
        def get_container(self):  # noqa: ANN201
            return object()

    class _ServiceManager:
        def start_all_auto_services(self) -> None:
            return None

    class _Processor:
        def is_running(self) -> bool:
            return False

        def start(self) -> None:
            return None

    import bootstrap_app_services
    import zinfra.app_config
    from zservices.events.unified_queue_processor import UnifiedQueueProcessor

    monkeypatch.setattr(web_ui, "get_service_manager", lambda: _ServiceManager(), raising=True)
    monkeypatch.setattr(
        bootstrap_app_services,
        "register_zservices_adapters",
        lambda container: None,
        raising=True,
    )
    monkeypatch.setattr(
        zinfra.app_config,
        "initialize_app",
        lambda: _AppConfig(),
        raising=True,
    )
    monkeypatch.setattr(
        UnifiedQueueProcessor,
        "get_instance",
        classmethod(lambda cls: _Processor()),
        raising=True,
    )

    assert web_ui.initialize_services() is True

    deadline = time.time() + 2.0
    while time.time() < deadline:
        snap = web_ui._get_web_service_init_state()
        if snap["init_completed"]:
            break
        time.sleep(0.01)

    snap = web_ui._get_web_service_init_state()
    assert snap["init_completed"] is True
    assert snap["last_error"] is None
    assert state["services_init_started"] is True
    assert state["services_initialized"] is False


def test_main_sets_browser_title_to_quant_self_evolving(monkeypatch) -> None:
    recorded: dict[str, str] = {}

    monkeypatch.setattr(web_ui, "initialize_services", lambda: True, raising=True)
    monkeypatch.setattr(
        web_ui,
        "page_factory",
        SimpleNamespace(
            render_navigation=lambda: None,
            render_current_page=lambda: None,
        ),
        raising=True,
    )
    monkeypatch.setattr(
        web_ui,
        "st",
        SimpleNamespace(
            set_page_config=lambda **kwargs: recorded.update(kwargs),
            markdown=lambda *_args, **_kwargs: None,
        ),
        raising=True,
    )

    web_ui.main()

    assert recorded["page_title"] == "自进化交易决策系统"
