"""
文件路径：tests/unit/zinfra/test_consumer_registry_initializer_contract.py
文件名：test_consumer_registry_initializer_contract.py
文件职责：验证消费者注册初始化器使用 DataGovernanceManager 契约并保持注册效果。
"""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from typing import get_type_hints

from share.types import DataType
from zinfra.governance.consumer_registry_initializer import (
    ConsumerRegistryInitializer,
    _dt_requirements,
)
from zinfra.governance.data_governance_registry import (
    DataGovernanceManager,
    DataPriority,
    JsonDict,
)


def test_consumer_registry_initializer_uses_governance_manager_contract() -> None:
    signature = inspect.signature(ConsumerRegistryInitializer)
    hints = get_type_hints(ConsumerRegistryInitializer.__init__)

    assert "governance_manager" in signature.parameters
    assert hints["governance_manager"] is DataGovernanceManager


def test_data_governance_manager_readouts_use_json_payload_boundaries() -> None:
    assert (
        get_type_hints(DataGovernanceManager.get_data_governance_summary)["return"] == JsonDict
    )
    assert get_type_hints(DataGovernanceManager.validate_data_coverage)["return"] == JsonDict
    assert get_type_hints(DataGovernanceManager.monitor_data_access_patterns)["return"] == JsonDict
    assert get_type_hints(DataGovernanceManager.get_access_permission_overview)[
        "return"
    ] == JsonDict
    assert get_type_hints(DataGovernanceManager.get_audit_rules)["return"] == JsonDict
    assert get_type_hints(DataGovernanceManager.configure_audit_rule)["rule_config"] == Mapping[
        str, object
    ]


def test_dt_requirements_keeps_priority_payload_contract() -> None:
    hints = get_type_hints(_dt_requirements)

    assert hints["return"] == dict[str, DataPriority]
    assert _dt_requirements({DataType.STOCK: DataPriority.HIGH}) == {
        DataType.STOCK.value: DataPriority.HIGH,
    }


def test_consumer_registry_initializer_registers_predefined_consumers() -> None:
    manager = DataGovernanceManager()
    initializer = ConsumerRegistryInitializer(manager)

    initializer.initialize_all_consumers()

    assert manager.get_all_consumers()
