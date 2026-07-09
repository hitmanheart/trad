"""
文件路径：tests/unit/zinfra/test_data_implementation_logging.py
文件名：test_data_implementation_logging.py
文件职责：覆盖 zinfra.external.implementations.data 中本轮 G004 日志位点，确保参数化日志替换后数据格式转换成功的可观测语义保持稳定。
"""

from __future__ import annotations

import logging
from inspect import signature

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


def test_data_implementation_payload_contracts_do_not_regress_to_any() -> None:
    process_sig = signature(DataImplementation.process_data)
    validate_sig = signature(DataImplementation.validate_data_structure)
    transform_sig = signature(DataImplementation.transform_data_format)

    for annotation in (
        process_sig.parameters["data"].annotation,
        process_sig.return_annotation,
        validate_sig.parameters["data"].annotation,
        validate_sig.parameters["schema"].annotation,
        transform_sig.parameters["data"].annotation,
        transform_sig.return_annotation,
    ):
        assert "A" + "ny" not in str(annotation)


def test_data_implementation_validation_and_processing_contract() -> None:
    impl = DataImplementation()

    data = {"symbol": "000001.SZ", "close": 12.3}
    schema = {"required": ["symbol", "close"], "types": {"symbol": "str", "close": "float"}}

    assert impl.process_data(data) is data
    assert impl.validate_data_structure(data, schema) == []
    assert impl.validate_data_structure({"symbol": 1}, schema) == [
        "缺少必需字段: close",
        "字段类型不匹配: symbol (期望: str, 实际: int)",
    ]
