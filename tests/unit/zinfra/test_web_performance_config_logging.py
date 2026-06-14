"""
文件路径：tests/unit/zinfra/test_web_performance_config_logging.py
文件名：test_web_performance_config_logging.py
文件职责：覆盖 zinfra.web_performance.core_engine.web_performance_config 中本轮 T201 替换后的失败路径日志，确保配置读写异常时保留可观测语义。
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from zinfra.web_performance.core_engine.web_performance_config import WebPerformanceConfig


def test_load_from_file_logs_error_and_returns_default_config(
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    caplog.set_level(logging.ERROR)
    config_path = tmp_path / "broken.json"
    config_path.write_text("{broken json", encoding="utf-8")

    config = WebPerformanceConfig.load_from_file(str(config_path))

    assert isinstance(config, WebPerformanceConfig)
    assert config.log_level == "INFO"
    assert "加载配置文件失败:" in caplog.text


def test_save_to_file_logs_error_and_returns_false(
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    caplog.set_level(logging.ERROR)
    config = WebPerformanceConfig()
    config_path = tmp_path / "nested" / "web_performance.json"

    def _raise_mkdir(self: Path, *args: object, **kwargs: object) -> None:
        raise OSError("mkdir boom")

    monkeypatch.setattr(Path, "mkdir", _raise_mkdir)

    ok = config.save_to_file(str(config_path))

    assert ok is False
    assert "保存配置文件失败: mkdir boom" in caplog.text
