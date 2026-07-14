"""
文件路径：tests/unit/zservices/governance/test_unified_data_downloader_adapter_contract.py
文件名：test_unified_data_downloader_adapter_contract.py
文件职责：验证统一数据下载器治理适配器的轻量类型契约与配置读取行为。
"""

from __future__ import annotations

from typing import get_type_hints

from zcore.rules.governance.service_base import _ConfigManagerLike
from zservices.governance.adapters.unified_data_downloader_adapter import (
    UnifiedDataDownloaderAdapter,
)


class _ConfigManager:
    def __init__(self) -> None:
        self.values = {"services.unified_data_downloader.health_check_interval": 15}

    def get_config(self, key: str, default: object | None = None) -> object:
        return self.values.get(key, default)


def test_downloader_adapter_lifecycle_methods_use_typed_contracts() -> None:
    init_hints = get_type_hints(UnifiedDataDownloaderAdapter.__init__)
    get_config_hints = get_type_hints(UnifiedDataDownloaderAdapter.get_config)
    shutdown_hints = get_type_hints(UnifiedDataDownloaderAdapter.shutdown)
    perform_shutdown_hints = get_type_hints(UnifiedDataDownloaderAdapter._perform_shutdown)

    assert init_hints["config_manager"] == _ConfigManagerLike | None
    assert init_hints["return"] is type(None)
    assert get_config_hints["default"] == object | None
    assert get_config_hints["return"] is object
    assert shutdown_hints["return"] is type(None)
    assert perform_shutdown_hints["return"] is type(None)


def test_downloader_adapter_config_and_shutdown_preserve_behavior() -> None:
    adapter = UnifiedDataDownloaderAdapter(config_manager=_ConfigManager())

    assert adapter.get_config("services.unified_data_downloader.health_check_interval", 300) == 15
    assert adapter.get_config("missing", "fallback") == "fallback"

    adapter.shutdown()

    assert adapter.get_metrics()["total_downloads"] == 0
