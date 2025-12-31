#!/usr/bin/env python3
"""
文件路径: zservices/validation/validation/validation_service_factory.py
文件名: validation_service_factory.py
主要功能:
- 兼容性 shim：历史路径保留，但实现统一委托到 `zservices.validation.validation_service_factory`。

说明:
- 该目录（`zservices/validation/validation/`）的旧实现曾依赖已迁移/不存在的基础设施（ThreadSafeFactory、cache/perf 组件）。
- 为避免重复实现与契约漂移，本文件仅做薄委托，不引入新业务规则。
"""

from __future__ import annotations

from typing import Any

from share.interfaces import IUnifiedDataValidationService
from zservices.validation.validation_service_factory import (
    validation_service_factory as _canonical_factory,
)


class ValidationServiceFactory:
    """兼容性工厂：委托到 canonical factory。"""

    def create_validation_service(
        self,
        config: dict[str, Any] | None = None,
    ) -> IUnifiedDataValidationService:
        return _canonical_factory.create_validation_service(config)

    def create_default_service(self) -> IUnifiedDataValidationService:
        return _canonical_factory.create_default_service()

    def create_stock_service(self) -> IUnifiedDataValidationService:
        return _canonical_factory.create_stock_service()

    def create_fund_service(self) -> IUnifiedDataValidationService:
        return _canonical_factory.create_fund_service()

    def create_index_service(self) -> IUnifiedDataValidationService:
        return _canonical_factory.create_index_service()

    # 兼容旧 API（如被调用则尽量给出真实信号）
    def get_cache_stats(self) -> dict[str, Any]:
        try:
            return _canonical_factory.create_default_service().get_cache_stats()
        except Exception:
            return {}

    def get_performance_report(self) -> dict[str, Any]:
        try:
            return _canonical_factory.create_default_service().get_performance_metrics()
        except Exception:
            return {}

    def reset_metrics(self) -> None:
        # canonical factory 当前无 reset 语义：保持 no-op
        return None

    def is_healthy(self) -> bool:
        try:
            status = _canonical_factory.create_default_service().health_check().get('status')
            if status is None:
                return True
            return str(status).lower() in {'healthy', 'ok', 'true'}
        except Exception:
            return False

    def get_slow_queries(self, slow_ms: int = 1000, very_slow_ms: int = 5000) -> dict[str, Any]:
        # canonical 实现未提供慢查询枚举：保持空结果
        return {}

    def clear_cache(self) -> None:
        _canonical_factory.create_default_service().clear_cache()


_validation_service_factory_instance: ValidationServiceFactory | None = None


def get_validation_service_factory() -> ValidationServiceFactory:
    global _validation_service_factory_instance
    if _validation_service_factory_instance is None:
        _validation_service_factory_instance = ValidationServiceFactory()
    return _validation_service_factory_instance


def reset_validation_service_factory() -> None:
    global _validation_service_factory_instance
    _validation_service_factory_instance = None
