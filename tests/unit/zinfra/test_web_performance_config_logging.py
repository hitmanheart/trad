"""
文件路径：tests/unit/zinfra/test_web_performance_config_logging.py
文件名：test_web_performance_config_logging.py
文件职责：覆盖 zinfra.web_performance.core_engine.web_performance_config 中本轮 T201 替换后的失败路径日志，确保配置读写异常时保留可观测语义。
"""

from __future__ import annotations

import logging
from inspect import signature
from pathlib import Path

import pytest

from zinfra.web_performance.core_engine.web_performance_config import WebPerformanceConfig


def test_web_performance_config_payload_annotations_do_not_regress_to_dynamic_any() -> None:
    for annotation in (
        signature(WebPerformanceConfig.from_dict).parameters["config_dict"].annotation,
        signature(WebPerformanceConfig.to_dict).return_annotation,
        signature(WebPerformanceConfig.get_effective_config).return_annotation,
    ):
        annotation_text = str(annotation)
        assert "A" + "ny" not in annotation_text
        assert "object" in annotation_text or annotation_text == "JsonDict"


def test_web_performance_config_from_dict_keeps_typed_json_boundary() -> None:
    config = WebPerformanceConfig.from_dict(
        {
            "refresh": {"min_interval": "2.5", "max_interval": 30.0},
            "cache": {"memory_cache_size": "250", "persistent_cache_enabled": "true"},
            "optimization": {"level": "aggressive", "optimization_interval": "120"},
            "monitoring": {"collect_interval": "15", "detailed_metrics": True},
            "debug_mode": "true",
            "log_level": "debug",
        }
    )

    payload = config.to_dict()

    assert config.refresh.min_interval == 2.5
    assert config.cache.memory_cache_size == 250
    assert config.optimization.level.value == "aggressive"
    assert config.monitoring.collect_interval == 15
    assert payload["log_level"] == "debug"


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
