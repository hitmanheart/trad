"""
文件路径：tests/unit/zservices/test_config_and_integrity_type_boundaries.py
文件名：test_config_and_integrity_type_boundaries.py
文件职责：验证轻量配置与数据完整性适配器的 JSON-like 类型边界。
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import cast, get_type_hints

from share.interfaces import IDataIntegrityService, IntegrityReport
from zinfra.persistence.data_integrity_service import DataIntegrityService
from zservices.adapters.data_integrity_service_impl import DataIntegrityServiceImpl
from zservices.utils.strategy_config_manager import StrategyConfigManager


def test_strategy_config_manager_normalizes_mapping_keys(tmp_path) -> None:
    config_path = tmp_path / "strategies.yml"
    manager = StrategyConfigManager(str(config_path))

    manager.update_strategy_config({1: {"enabled": True}, "alpha": {"window": 20}})

    loaded = manager.load_strategy_config()

    assert loaded["1"] == {"enabled": True}
    assert loaded["alpha"] == {"window": 20}


def test_data_integrity_adapter_rule_and_schema_payload_boundaries() -> None:
    service = DataIntegrityServiceImpl(integrity_service=cast(DataIntegrityService, object()))
    report_hints = get_type_hints(IntegrityReport)
    get_rule_hints = get_type_hints(IDataIntegrityService.get_rule)

    assert service.register_rule(
        "required_columns",
        MappingProxyType({"columns": ["open", "close"]}),
    ) is True
    assert service.get_rule("required_columns") == {"columns": ["open", "close"]}

    report = service.validate_data_schema(data={"open": 1.0}, schema={"type": "object"})

    assert report_hints["metadata"] == Mapping[str, object]
    assert get_rule_hints["return"] == Mapping[str, object] | None
    assert report.metadata["schema_keys"] == ["type"]
    assert report.total_checks == 1
