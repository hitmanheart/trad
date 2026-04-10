"""
文件路径：tests/unit/test_zservices_interfaces_surface.py
文件名：test_zservices_interfaces_surface.py
主要功能/职责：约束 zservices/interfaces 只保留当前正式主链仍在消费的最小接口面，防止历史空壳回流。
"""

from __future__ import annotations

from pathlib import Path

from zservices.interfaces.i_data_orchestrator import IDataService, IDataValidationService
from zservices.interfaces.i_unified_service_registry import (
    IUnifiedServiceRegistry,
    ServiceLifecycleState,
    ServiceRegistration,
    ServiceType,
)


def test_zservices_interfaces_keep_current_formal_minimum_surfaces() -> None:
    assert IDataService is not None
    assert IDataValidationService is not None
    assert IUnifiedServiceRegistry is not None
    assert ServiceLifecycleState is not None
    assert ServiceRegistration is not None
    assert ServiceType is not None


def test_zservices_interfaces_retired_zero_consumer_files_do_not_return() -> None:
    retired_paths = [
        "zservices/interfaces/i_data_operation_service.py",
        "zservices/interfaces/i_data_orchestration_service.py",
        "zservices/interfaces/i_data_service_coordinator.py",
        "zservices/interfaces/i_data_service_registry.py",
        "zservices/interfaces/i_service_adapter.py",
    ]
    for path in retired_paths:
        assert not Path(path).exists(), f"{path} 不应回流到 zservices/interfaces"
