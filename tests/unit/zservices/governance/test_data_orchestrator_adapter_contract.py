"""
文件路径：tests/unit/zservices/governance/test_data_orchestrator_adapter_contract.py
文件名：test_data_orchestrator_adapter_contract.py
文件职责：验证数据编排器治理适配器的轻量类型契约与默认空实现行为。
"""

from __future__ import annotations

from typing import get_type_hints

from zcore.rules.governance.service_base import _ConfigManagerLike
from zservices.governance.adapters.data_orchestrator_adapter import (
    DataOrchestratorAdapter,
    _DataOrchestratorLike,
)


class _ConfigManager:
    def get_config(self, key: str, default: object | None = None) -> object:
        return default


def test_data_orchestrator_adapter_lifecycle_methods_use_typed_contracts() -> None:
    init_hints = get_type_hints(DataOrchestratorAdapter.__init__)
    get_orchestrator_hints = get_type_hints(DataOrchestratorAdapter.get_orchestrator)

    assert init_hints["config_manager"] == _ConfigManagerLike | None
    assert init_hints["return"] is type(None)
    assert get_orchestrator_hints["return"] == _DataOrchestratorLike | None


def test_data_orchestrator_adapter_preserves_default_empty_behavior() -> None:
    adapter = DataOrchestratorAdapter(
        config_manager=_ConfigManager(),
        service_config={"auto_initialize": False},
    )

    assert adapter.get_orchestrator() is None
    assert adapter.get_supported_data_types()

    assert adapter.stop() is True
    assert adapter.get_orchestrator() is None
