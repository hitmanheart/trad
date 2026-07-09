"""
文件路径：tests/unit/zinfra/persistence/test_data_consistency_manager_logging.py
文件名：test_data_consistency_manager_logging.py
文件职责：覆盖 data_consistency_manager 中本轮 G004 日志位点，确保注册数据标准后的可观测语义保持稳定。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from types import SimpleNamespace
from typing import get_type_hints
from unittest.mock import Mock

import pytest

from zinfra.persistence.data_consistency_manager import (
    ConsistencyReport,
    DataConsistencyManager,
    DataStandard,
    DataType,
    JsonDict,
    get_data_consistency_manager,
    resolve_data_consistency_manager,
)


def test_data_consistency_manager_register_standard_logs_data_type(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    manager = DataConsistencyManager()
    standard = DataStandard(
        data_type=DataType.STOCK_DATA,
        required_columns=["ts_code", "trade_date"],
        validation_rules={"non_empty": True},
    )

    manager.register_data_standard(standard)

    assert manager._get_data_standard(DataType.STOCK_DATA) == standard
    assert "注册数据标准: stock_data" in caplog.text


def test_data_consistency_manager_annotations_do_not_regress() -> None:
    assert get_type_hints(DataStandard)["validation_rules"] == JsonDict
    assert get_type_hints(DataConsistencyManager.check_consistency)["data_samples"] == Mapping[str, object]
    assert get_type_hints(DataConsistencyManager.get_consistency_report)["return"] is ConsistencyReport


def test_data_consistency_report_keeps_detail_payload() -> None:
    manager = DataConsistencyManager()
    manager.register_data_standard(
        DataStandard(
            data_type=DataType.STOCK_DATA,
            required_columns=["ts_code", "trade_date"],
            validation_rules={"non_empty": True},
        ),
    )

    report = manager.get_consistency_report(
        data_types=[DataType.STOCK_DATA],
        trace_id="trace-1",
    )

    assert report["trace_id"] == "trace-1"
    assert report["registered_standards"] == 1
    assert report["details"]["stock_data"] == {
        "required_columns": ["ts_code", "trade_date"],
        "consistency_level": "standard",
        "validation_rules_count": 1,
    }


def test_resolve_data_consistency_manager_prefers_explicit_manager() -> None:
    explicit_manager = Mock()
    owner_manager = Mock()
    owner = SimpleNamespace(data_consistency_manager=owner_manager)

    resolved = resolve_data_consistency_manager(explicit_manager, owner=owner)

    assert resolved is explicit_manager


def test_resolve_data_consistency_manager_uses_owner_public_manager() -> None:
    owner_manager = Mock()
    owner = SimpleNamespace(data_consistency_manager=owner_manager)

    resolved = resolve_data_consistency_manager(owner=owner)

    assert resolved is owner_manager


def test_resolve_data_consistency_manager_uses_owner_private_manager() -> None:
    owner_manager = Mock()
    owner = SimpleNamespace(_data_consistency_manager=owner_manager)

    resolved = resolve_data_consistency_manager(owner=owner)

    assert resolved is owner_manager


def test_resolve_data_consistency_manager_falls_back_to_global_manager() -> None:
    resolved = resolve_data_consistency_manager()

    assert resolved is get_data_consistency_manager()
