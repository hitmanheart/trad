"""Catalog UI数据服务

设计原则：
1. 作为UI层与业务服务层的适配器
2. 统一数据转换逻辑
3. 缓存优化，避免重复查询
4. 异常处理，降级策略
"""

import time
from typing import Any

from zinfra.logging import get_logger
from zui.models.all_fund_type_stats import AllFundTypeStats
from zui.models.catalog_ui_data_model import (
    CatalogUIDataModel,
    DataCoverageInfo,
)
from zui.models.data_type_stats import DataTypeStats, FundTypeStats

logger = get_logger(__name__)


class CatalogUIDataService:
    """Catalog UI数据服务"""

    def __init__(
        self,
        cache_ttl_seconds: int = 300,  # 默认5分钟缓存
        enable_cache: bool = True,
    ):
        """初始化Catalog UI数据服务

        Args:
            cache_ttl_seconds: 缓存TTL秒数，默认5分钟
            enable_cache: 是否启用缓存

        """
        self.logger = logger
        self.cache_ttl_seconds = cache_ttl_seconds
        self.enable_cache = enable_cache
        self._cache: dict[str, Any] = {}
        self._cache_metadata: dict[str, dict[str, Any]] = {}  # 缓存元数据

    def get_catalog_data(self, force_refresh: bool = False) -> CatalogUIDataModel:
        """获取Catalog UI数据模型

        # 使用统一数据类型管理，消除字符串映射
        """
        cache_key = "catalog_data"

        # 检查缓存
        if not force_refresh and self.enable_cache:
            cached_data = self._get_from_cache(cache_key)
            if cached_data is not None:
                return cached_data

        try:
            start_time = time.time()

            # 构建数据模型
            catalog_data = self._build_catalog_data()

            # 缓存结果
            if self.enable_cache:
                self._set_cache(cache_key, catalog_data)

            build_duration = time.time() - start_time
            self.logger.info(
                f"构建耗时: {build_duration:.2f}秒",
                extra={
                    "build_duration": build_duration,
                    "cache_enabled": self.enable_cache,
                },
            )

            return catalog_data

        except Exception as e:
            self.logger.error(f"获取Catalog数据失败: {e}")
            # 返回空数据模型作为降级策略
            return self._get_empty_catalog_data()

    def _build_catalog_data(self) -> CatalogUIDataModel:
        """构建Catalog数据模型"""
        try:
            # 获取数据覆盖信息
            coverage_info = self._get_data_coverage_info()

            # 获取数据类型统计
            data_type_stats = self._get_data_type_stats()

            # 获取基金类型统计
            fund_type_stats = self._get_fund_type_stats()

            # 获取所有基金类型统计
            all_fund_stats = self._get_all_fund_type_stats()

            return CatalogUIDataModel(
                coverage_info=coverage_info,
                data_type_stats=data_type_stats,
                fund_type_stats=fund_type_stats,
                all_fund_type_stats=all_fund_stats,
            )

        except Exception as e:
            self.logger.error(f"构建Catalog数据模型失败: {e}")
            return self._get_empty_catalog_data()

    def _get_data_coverage_info(self) -> DataCoverageInfo:
        """获取数据覆盖信息"""
        try:
            # 模拟数据覆盖信息
            return DataCoverageInfo(
                total_stocks=4856,
                covered_stocks=4823,
                coverage_percentage=99.3,
                last_update="2024-01-15 14:30:00",
                data_sources=["Wind", "同花顺", "东方财富", "Tushare"],
            )
        except Exception as e:
            self.logger.error(f"获取数据覆盖信息失败: {e}")
            return DataCoverageInfo()

    def _get_data_type_stats(self) -> list[DataTypeStats]:
        """获取数据类型统计"""
        try:
            # 模拟数据类型统计
            return [
                DataTypeStats(name="股票行情", count=4856, percentage=45.2),
                DataTypeStats(name="财务数据", count=3245, percentage=30.1),
                DataTypeStats(name="指数数据", count=1523, percentage=14.2),
                DataTypeStats(name="基金数据", count=856, percentage=8.0),
                DataTypeStats(name="其他", count=267, percentage=2.5),
            ]
        except Exception as e:
            self.logger.error(f"获取数据类型统计失败: {e}")
            return []

    def _get_fund_type_stats(self) -> FundTypeStats:
        """获取基金类型统计"""
        try:
            # 模拟基金类型统计
            return FundTypeStats(
                equity_funds=245,
                bond_funds=156,
                mixed_funds=89,
                money_market_funds=67,
                index_funds=123,
                other_funds=34,
            )
        except Exception as e:
            self.logger.error(f"获取基金类型统计失败: {e}")
            return FundTypeStats()

    def _get_all_fund_type_stats(self) -> AllFundTypeStats:
        """获取所有基金类型统计"""
        try:
            # 模拟所有基金类型统计
            return AllFundTypeStats(
                total_funds=714,
                active_funds=689,
                inactive_funds=25,
                new_funds_this_month=12,
                fund_companies=89,
                average_fund_size=2.5,  # 亿元
            )
        except Exception as e:
            self.logger.error(f"获取所有基金类型统计失败: {e}")
            return AllFundTypeStats()

    def _get_empty_catalog_data(self) -> CatalogUIDataModel:
        """获取空的Catalog数据模型（降级策略）"""
        return CatalogUIDataModel(
            coverage_info=DataCoverageInfo(),
            data_type_stats=[],
            fund_type_stats=FundTypeStats(),
            all_fund_type_stats=AllFundTypeStats(),
        )

    def _get_from_cache(self, cache_key: str) -> Any | None:
        """从缓存获取数据"""
        if cache_key not in self._cache:
            return None

        # 检查缓存是否过期
        cache_time = self._cache_metadata.get(cache_key, {}).get("timestamp", 0)
        if time.time() - cache_time > self.cache_ttl_seconds:
            # 清理过期缓存
            self._remove_from_cache(cache_key)
            return None

        return self._cache[cache_key]

    def _set_cache(self, cache_key: str, data: Any) -> None:
        """设置缓存"""
        self._cache[cache_key] = data
        self._cache_metadata[cache_key] = {
            "timestamp": time.time(),
            "size": len(str(data)),
        }

    def _remove_from_cache(self, cache_key: str) -> None:
        """从缓存中移除数据"""
        self._cache.pop(cache_key, None)
        self._cache_metadata.pop(cache_key, None)

    def clear_cache(self) -> None:
        """清理所有缓存"""
        self._cache.clear()
        self._cache_metadata.clear()
        self.logger.info("Catalog UI数据服务缓存已清理")

    def get_cache_info(self) -> dict[str, Any]:
        """获取缓存信息"""
        return {
            "cache_size": len(self._cache),
            "cache_keys": list(self._cache.keys()),
            "cache_metadata": self._cache_metadata.copy(),
            "ttl_seconds": self.cache_ttl_seconds,
            "enabled": self.enable_cache,
        }


# 全局Catalog UI数据服务实例
catalog_ui_data_service = CatalogUIDataService()

# 便捷函数
def get_catalog_data(force_refresh: bool = False) -> CatalogUIDataModel:
    """便捷的获取Catalog数据函数"""
    return catalog_ui_data_service.get_catalog_data(force_refresh)

def clear_catalog_cache() -> None:
    """便捷的清理缓存函数"""
    return catalog_ui_data_service.clear_cache()


__all__ = [
    "CatalogUIDataService",
    "catalog_ui_data_service",
    "clear_catalog_cache",
    "get_catalog_data",
]
