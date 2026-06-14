"""
文件路径：tests/unit/zinfra/test_data_implementation_logging.py
文件名：test_data_implementation_logging.py
文件职责：覆盖 zinfra.external.implementations.data 中本轮 G004 日志位点，确保参数化日志替换后数据格式转换成功的可观测语义保持稳定。
"""

from __future__ import annotations

import logging

import pytest

from zinfra.external.implementations.data import DataImplementation


def test_data_implementation_transform_success_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    impl = DataImplementation()
    caplog.set_level(logging.DEBUG)

    monkeypatch.setattr(impl, "_perform_format_transformation", lambda data, target_format: {"ok": True, "format": target_format})

    out = impl.transform_data_format({"value": 1}, "json")

    assert out == {"ok": True, "format": "json"}
    assert "数据格式转换成功: json" in caplog.text
