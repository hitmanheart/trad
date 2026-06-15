"""
文件路径：tests/unit/zinfra/test_consumer_registry_initializer_contract.py
文件名：test_consumer_registry_initializer_contract.py
文件职责：验证消费者注册初始化器使用 DataGovernanceManager 契约并保持注册效果。
"""

from __future__ import annotations

import inspect
from typing import get_type_hints

from zinfra.governance.consumer_registry_initializer import ConsumerRegistryInitializer
from zinfra.governance.data_governance_registry import DataGovernanceManager


def test_consumer_registry_initializer_uses_governance_manager_contract() -> None:
    signature = inspect.signature(ConsumerRegistryInitializer)
    hints = get_type_hints(ConsumerRegistryInitializer.__init__)

    assert "governance_manager" in signature.parameters
    assert hints["governance_manager"] is DataGovernanceManager


def test_consumer_registry_initializer_registers_predefined_consumers() -> None:
    manager = DataGovernanceManager()
    initializer = ConsumerRegistryInitializer(manager)

    initializer.initialize_all_consumers()

    assert manager.get_all_consumers()
