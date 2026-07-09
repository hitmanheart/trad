"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_access_service_object_contract.py
文件名：test_unified_data_access_service_object_contract.py
文件职责：验证统一数据访问服务保留 cache_manager 开放对象注入契约。
"""

from __future__ import annotations

import inspect
from typing import get_type_hints

from zinfra.persistence.unified_data_access_service import (
    JsonDict,
    SymbolDataStatus,
    UnifiedDataAccessService,
    UnifiedDataEntry,
)


def test_unified_data_access_service_uses_object_cache_manager_contract() -> None:
    init_signature = inspect.signature(UnifiedDataAccessService)
    cache = object()

    service = UnifiedDataAccessService(cache_manager=cache)

    assert init_signature.parameters["cache_manager"].annotation == object | None
    assert service.cache_manager is cache


def test_unified_data_access_service_readout_annotations_do_not_regress() -> None:
    assert get_type_hints(SymbolDataStatus.to_dict)["return"] == JsonDict
    assert get_type_hints(UnifiedDataEntry.to_dict)["return"] == JsonDict
    assert get_type_hints(UnifiedDataAccessService.get_coverage_info)["return"] == JsonDict
    assert get_type_hints(UnifiedDataAccessService.get_data_coverage_info)["return"] == JsonDict
    assert get_type_hints(UnifiedDataAccessService.initialize_governance_system)["return"] == JsonDict
    assert get_type_hints(UnifiedDataAccessService.get_governance_summary)["return"] == JsonDict


def test_unified_data_access_simple_payloads_are_json_like() -> None:
    status = SymbolDataStatus(
        success=True,
        data_type="stock",
        refreshed_files=1,
        total_files=2,
    )
    entry = UnifiedDataEntry(
        symbol="000001.SZ",
        date_start="2026-01-01",
        date_end="2026-01-02",
        records=2,
        file_path="/tmp/demo.csv",
        file_size=12,
    )
    service = UnifiedDataAccessService()

    assert status.to_dict()["success"] is True
    assert entry.to_dict()["symbol"] == "000001.SZ"
    assert service.get_coverage_info("stock") == {"total_entries": 0, "coverage_symbols": 0}
