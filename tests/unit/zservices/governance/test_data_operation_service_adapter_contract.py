"""
文件路径：tests/unit/zservices/governance/test_data_operation_service_adapter_contract.py
文件名：test_data_operation_service_adapter_contract.py
文件职责：验证 DataOperationService 治理适配器的轻量类型契约与生命周期行为。
"""

from __future__ import annotations

from typing import cast, get_type_hints

from zcore.rules.governance.service_base import _ConfigManagerLike
from zservices.governance.adapters.data_operation_service_adapter import (
    DataOperationServiceAdapter,
    _DataOperationServiceLike,
)


class _ConfigManager:
    def __init__(self) -> None:
        self.values = {"services.data_operation_service.health_check_interval": 12}

    def get_config(self, key: str, default: object | None = None) -> object:
        return self.values.get(key, default)


class _Service:
    is_initialized = True

    def __init__(self) -> None:
        self.stopped = False

    def check_data_status(self) -> dict[str, object]:
        return {}

    def check_task_status(self) -> dict[str, object]:
        return {"status": "idle"}

    def stop_task_manager(self) -> None:
        self.stopped = True

    def trigger_full_load_async(self, years: int = 3) -> bool:
        return years > 0

    def trigger_incremental_update_async(
        self,
        data_status: dict[str, object] | None = None,
    ) -> bool:
        return data_status is None or isinstance(data_status, dict)

    def trigger_unified_download(self, dry_run: bool, trace_id: str) -> dict[str, object]:
        return {"success": bool(trace_id), "dry_run": dry_run}


def test_data_operation_adapter_lifecycle_methods_use_typed_contracts() -> None:
    init_hints = get_type_hints(DataOperationServiceAdapter.__init__)
    get_config_hints = get_type_hints(DataOperationServiceAdapter.get_config)
    get_service_hints = get_type_hints(DataOperationServiceAdapter._get_service)
    stop_task_hints = get_type_hints(DataOperationServiceAdapter.stop_task_manager)
    shutdown_hints = get_type_hints(DataOperationServiceAdapter.shutdown)
    perform_shutdown_hints = get_type_hints(DataOperationServiceAdapter._perform_shutdown)

    assert init_hints["config_manager"] == _ConfigManagerLike | None
    assert init_hints["return"] is type(None)
    assert get_config_hints["default"] == object | None
    assert get_config_hints["return"] is object
    assert get_service_hints["return"] is _DataOperationServiceLike
    assert stop_task_hints["return"] is type(None)
    assert shutdown_hints["return"] is type(None)
    assert perform_shutdown_hints["return"] is type(None)


def test_data_operation_adapter_config_and_shutdown_preserve_behavior() -> None:
    service = _Service()
    adapter = DataOperationServiceAdapter(
        config_manager=_ConfigManager(),
        service_provider=lambda: cast(_DataOperationServiceLike, service),
    )
    adapter._service = cast(_DataOperationServiceLike, service)  # noqa: SLF001

    assert adapter.get_config("services.data_operation_service.health_check_interval", 300) == 12
    assert adapter.get_config("missing", "fallback") == "fallback"

    adapter.shutdown()

    assert service.stopped is True
