"""
文件路径：tests/unit/test_app_entrypoint_logging.py
文件名：test_app_entrypoint_logging.py
文件职责：验证 app.py Web 入口在成功和失败路径下使用正式日志，而不是 logging f-string。
"""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest


def _load_app_entry_module():
    app_path = Path(__file__).resolve().parents[2] / "app.py"
    spec = importlib.util.spec_from_file_location("trad_app_entry_module", app_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load app entry module from {app_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_start_web_interface_logs_command(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    app_entry = _load_app_entry_module()

    class _Result:
        returncode = 0

    class _SubprocessModule:
        CalledProcessError = RuntimeError

        @staticmethod
        def run(cmd, check):  # noqa: ANN001
            assert check is True
            assert cmd[0] == app_entry.sys.executable
            return _Result()

    monkeypatch.setattr(app_entry, "os", SimpleNamespace(getenv=lambda key, default=None: default))
    monkeypatch.setitem(app_entry.sys.modules, "subprocess", _SubprocessModule)
    caplog.set_level(logging.INFO)

    assert app_entry.start_web_interface() == 0
    assert "Executing command:" in caplog.text
    assert "streamlit run web_ui.py" in caplog.text


def test_start_web_interface_logs_failure(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    app_entry = _load_app_entry_module()

    class _CalledProcessError(RuntimeError):
        pass

    class _SubprocessModule:
        CalledProcessError = _CalledProcessError

        @staticmethod
        def run(_cmd, check):  # noqa: ANN001
            assert check is True
            raise _CalledProcessError("boom")

    monkeypatch.setattr(app_entry, "os", SimpleNamespace(getenv=lambda key, default=None: default))
    monkeypatch.setitem(app_entry.sys.modules, "subprocess", _SubprocessModule)
    caplog.set_level(logging.ERROR)

    assert app_entry.start_web_interface() == 1
    assert "Web interface startup failed: boom" in caplog.text
