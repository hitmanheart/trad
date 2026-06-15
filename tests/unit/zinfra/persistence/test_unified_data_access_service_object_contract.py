"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_access_service_object_contract.py
文件名：test_unified_data_access_service_object_contract.py
文件职责：验证统一数据访问服务保留 cache_manager 开放对象注入契约。
"""

from __future__ import annotations

import inspect

from zinfra.persistence.unified_data_access_service import UnifiedDataAccessService


def test_unified_data_access_service_uses_object_cache_manager_contract() -> None:
    init_signature = inspect.signature(UnifiedDataAccessService)
    cache = object()

    service = UnifiedDataAccessService(cache_manager=cache)

    assert init_signature.parameters["cache_manager"].annotation == object | None
    assert service.cache_manager is cache
