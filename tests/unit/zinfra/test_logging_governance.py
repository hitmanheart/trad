"""
文件路径：tests/unit/zinfra/test_logging_governance.py
文件名：test_logging_governance.py
文件职责：验证正式统一日志入口、审计日志与过期日志清理口径。
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Mapping
from pathlib import Path
from typing import get_type_hints

import pytest

from zinfra.base.audit import AuditAction, AuditLogger
from zinfra.logging import log_config


def test_log_config_payload_annotations_do_not_regress() -> None:
    configure_hints = get_type_hints(log_config.LogConfig.configure)
    load_config_hints = get_type_hints(log_config.LogConfig._load_config_file)
    get_config_hints = get_type_hints(log_config.LogConfig.get_config)
    configure_logging_hints = get_type_hints(log_config.configure_logging)
    get_logging_config_hints = get_type_hints(log_config.get_logging_config)

    assert configure_hints["config_dict"] == Mapping[str, object] | None
    assert configure_logging_hints["config_dict"] == Mapping[str, object] | None
    assert load_config_hints["return"] == dict[str, object]
    assert get_config_hints["return"] == dict[str, object]
    assert get_logging_config_hints["return"] == dict[str, object]


def test_pytest_log_root_only_applies_at_project_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRAD_PYTEST_LOG_ROOT", str(tmp_path / "pytest_logs"))
    monkeypatch.chdir(log_config._PROJECT_ROOT)  # noqa: SLF001

    assert log_config.get_app_log_path() == tmp_path / "pytest_logs" / "app" / "app.log"
    assert log_config.get_audit_log_path() == tmp_path / "pytest_logs" / "audit" / "governance_audit.log"

    monkeypatch.chdir(tmp_path)

    assert log_config.get_app_log_path() == log_config.APP_LOG_PATH
    assert log_config.get_audit_log_path() == log_config.AUDIT_LOG_PATH


def _reset_logging_state() -> None:
    root_logger = logging.getLogger()
    for handler in list(root_logger.handlers):
        try:
            root_logger.removeHandler(handler)
        finally:
            try:
                handler.close()
            except OSError:
                pass

    for logger_name in ["governance_audit", "test_logging_governance.audit"]:
        logger = logging.getLogger(logger_name)
        for handler in list(logger.handlers):
            try:
                logger.removeHandler(handler)
            finally:
                try:
                    handler.close()
                except OSError:
                    pass
        logger.propagate = True

    log_config._default_log_config._configured_level_name = ""  # noqa: SLF001


def test_get_logger_writes_into_formal_app_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    _reset_logging_state()

    assert log_config.configure_logging(force=True, log_level="INFO")
    logger = log_config.get_logger("test_logging_governance.app")
    logger.info("formal app logging works")

    app_log = tmp_path / "logs" / "app" / "app.log"
    assert app_log.exists()
    content = app_log.read_text(encoding="utf-8")
    assert "formal app logging works" in content


def test_get_audit_logger_is_idempotent_and_writes_audit_log(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _reset_logging_state()

    assert log_config.configure_logging(force=True, log_level="INFO")
    audit_logger = log_config.get_audit_logger("test_logging_governance.audit")
    audit_logger.info("audit trail works")
    second_logger = log_config.get_audit_logger("test_logging_governance.audit")

    assert audit_logger is second_logger
    managed_handlers = [
        handler
        for handler in second_logger.handlers
        if getattr(handler, log_config._MANAGED_HANDLER_NAME, "") == "audit_file"  # noqa: SLF001
    ]
    assert len(managed_handlers) == 1

    audit_log = tmp_path / "logs" / "audit" / "governance_audit.log"
    assert audit_log.exists()
    content = audit_log.read_text(encoding="utf-8")
    assert "audit trail works" in content


def test_configure_logging_does_not_duplicate_root_handlers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _reset_logging_state()

    assert log_config.configure_logging(force=True, log_level="INFO")
    assert log_config.configure_logging(force=False, log_level="INFO")

    root_logger = logging.getLogger()
    managed_handler_names = sorted(
        str(getattr(handler, log_config._MANAGED_HANDLER_NAME, ""))  # noqa: SLF001
        for handler in root_logger.handlers
        if getattr(handler, log_config._MANAGED_HANDLER_TAG, False)  # noqa: SLF001
    )
    assert managed_handler_names == ["app_file", "console"]


def test_purge_log_artifacts_only_removes_expired_derived_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _reset_logging_state()

    active_app_log = tmp_path / "logs" / "app" / "app.log"
    active_app_log.parent.mkdir(parents=True, exist_ok=True)
    active_app_log.write_text("active", encoding="utf-8")

    old_temp_log = tmp_path / "temp" / "old.log"
    old_temp_log.parent.mkdir(parents=True, exist_ok=True)
    old_temp_log.write_text("old temp", encoding="utf-8")

    old_runtime_log = tmp_path / "runtime_data" / "tmp" / "sub" / "old_runtime.log"
    old_runtime_log.parent.mkdir(parents=True, exist_ok=True)
    old_runtime_log.write_text("old runtime", encoding="utf-8")

    old_report_log = tmp_path / "reports" / "batch_latest.log"
    old_report_log.parent.mkdir(parents=True, exist_ok=True)
    old_report_log.write_text("old report", encoding="utf-8")

    old_ts = time.time() - 15 * 86400
    for path in [old_temp_log, old_runtime_log, old_report_log]:
        os.utime(path, (old_ts, old_ts))

    stats = log_config.purge_log_artifacts(tmp_path)

    assert stats["removed_files"] == 3
    assert not old_temp_log.exists()
    assert not old_runtime_log.exists()
    assert not old_report_log.exists()
    assert active_app_log.exists()


def test_legacy_audit_logger_defaults_to_formal_audit_log(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _reset_logging_state()

    assert log_config.configure_logging(force=True, log_level="INFO")
    legacy_audit_logger = AuditLogger(logger_name="test_logging_governance.legacy_audit")
    legacy_audit_logger.log(action=AuditAction.EXECUTE, resource="legacy_audit_bridge")

    audit_log = tmp_path / "logs" / "audit" / "governance_audit.log"
    assert audit_log.exists()
    content = audit_log.read_text(encoding="utf-8")
    assert "legacy_audit_bridge" in content


def test_configure_logging_logs_failure(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    caplog.set_level(logging.ERROR)
    cfg = log_config.LogConfig()
    monkeypatch.setattr(log_config, "_ensure_dir", lambda path: (_ for _ in ()).throw(OSError("mkdir boom")))

    ok = cfg.configure(force=True, log_level="INFO")

    assert ok is False
    assert "日志配置失败: mkdir boom" in caplog.text


def test_set_log_level_logs_failure(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    caplog.set_level(logging.ERROR)
    cfg = log_config.LogConfig()
    monkeypatch.setattr(cfg, "ensure_configured", lambda level=None: True)
    broken_logger = logging.getLogger("demo.logger")
    monkeypatch.setattr(broken_logger, "setLevel", lambda level: (_ for _ in ()).throw(TypeError("level boom")))

    ok = cfg.set_log_level("demo.logger", "INFO")

    assert ok is False
    assert "设置日志级别失败: demo.logger -> INFO: level boom" in caplog.text


def test_add_file_handler_logs_failure(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    caplog.set_level(logging.ERROR)
    cfg = log_config.LogConfig()
    monkeypatch.setattr(cfg, "ensure_configured", lambda level=None: True)
    monkeypatch.setattr(logging, "FileHandler", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("file boom")))

    ok = cfg.add_file_handler("demo.logger", "demo.log")

    assert ok is False
    assert "添加文件处理器失败: demo.logger -> demo.log: file boom" in caplog.text


def test_add_console_handler_logs_failure(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.ERROR)
    cfg = log_config.LogConfig()
    monkeypatch.setattr(cfg, "ensure_configured", lambda level=None: True)
    broken_logger = logging.getLogger("demo.logger")
    monkeypatch.setattr(
        broken_logger,
        "addHandler",
        lambda handler: (_ for _ in ()).throw(OSError("console boom")),
    )

    ok = cfg.add_console_handler("demo.logger")

    assert ok is False
    assert "添加控制台处理器失败: demo.logger: console boom" in caplog.text
