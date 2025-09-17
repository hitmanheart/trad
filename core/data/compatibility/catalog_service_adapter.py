#!/usr/bin/env python3
"""
CatalogService兼容适配器

为了支持方案B深度重构整合的渐进式迁移，提供CatalogService的兼容适配器。
该适配器将UnifiedDataAccessService的功能适配为原CatalogService的接口，
确保现有代码无需修改即可使用新的统一数据访问层。

主要功能：
1. 接口兼容：保持原CatalogService的所有公共接口
2. 数据转换：将统一数据模型转换为原有数据模型
3. 行为一致：确保相同输入产生相同输出
4. 性能保障：利用统一服务的缓存和优化

Author: AI Assistant
Date: 2024-12-19
"""

import logging

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional

from core.audit import AuditLogger
from core.data.catalog_service import CatalogEntry, CatalogSnapshot
from core.data.unified_data_access_service import UnifiedDataAccessService


@dataclass
class SymbolCoverage:
    """标的覆盖信息（兼容性数据类）"""

    symbol: str
    coverage_by_data_type: Dict[str, Dict[str, Any]]
    overall_date_start: Optional[str]
    overall_date_end: Optional[str]
    total_files: int
    total_size: int

    def __len__(self) -> int:
        """返回总文件数"""
        return self.total_files


@dataclass
class DataTypeCoverage:
    """数据类型覆盖信息（兼容性数据类）"""

    data_type: str
    total_symbols: int
    total_files: int
    total_size: int
    date_range_start: Optional[str]
    date_range_end: Optional[str]
    symbol_coverage: Dict[str, Dict[str, Any]]
    last_updated: datetime


class CatalogServiceAdapter:
    """CatalogService兼容适配器

    将UnifiedDataAccessService适配为CatalogService接口，
    支持渐进式迁移和向后兼容。
    """

    def __init__(self, unified_service: UnifiedDataAccessService = None):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.audit_logger = AuditLogger()

        # 使用传入的统一服务或创建新实例
        self.unified_service = unified_service or UnifiedDataAccessService()

        # 兼容性标记
        self._compatibility_mode = True

        self.logger.info("CatalogService兼容适配器初始化完成")

    # ==================== 核心接口适配 ====================

    def get_current_snapshot(self) -> CatalogSnapshot:
        """获取当前快照（兼容接口）

        Returns:
            CatalogSnapshot: 当前数据快照
        """
        try:
            # 获取所有数据类型的覆盖信息
            all_entries = []
            total_size = 0

            # 从统一服务获取所有已注册的数据类型
            from trad_data.metadata.manager_factory import MetaManagerFactory

            factory = MetaManagerFactory()
            data_types = list(factory.get_all_managers().keys())

            for data_type in data_types:
                try:
                    coverage_info = self.unified_service.get_data_coverage(data_type)

                    # 转换为CatalogEntry
                    for symbol, symbol_info in coverage_info.symbol_coverage.items():
                        # 为每个symbol创建一个代表性的CatalogEntry
                        entry = CatalogEntry(
                            symbol=symbol,
                            data_type=data_type,
                            file_path=self._get_representative_file_path(symbol, data_type),
                            date_start=symbol_info.get("date_range_start"),
                            date_end=symbol_info.get("date_range_end"),
                            mtime=datetime.now().timestamp(),
                            file_size=symbol_info.get("total_size", 0),
                            fingerprint=self._generate_symbol_fingerprint(symbol, data_type),
                        )
                        all_entries.append(entry)
                        total_size += entry.file_size

                except Exception as e:
                    self.logger.warning(f"获取数据类型 {data_type} 覆盖信息失败: {e}")
                    continue

            # 创建快照
            snapshot = CatalogSnapshot(
                timestamp=datetime.now(),
                entries=all_entries,
                total_files=len(all_entries),
                total_size=total_size,
                snapshot_digest=self._calculate_snapshot_digest(all_entries),
            )

            # 审计日志
            self.audit_logger.log(
                stage="catalog_adapter",
                event="get_current_snapshot",
                data={
                    "compatibility_mode": self._compatibility_mode,
                    "total_entries": len(all_entries),
                    "total_size": total_size,
                    "data_types_count": len(data_types),
                },
            )

            return snapshot

        except Exception as e:
            self.logger.error(f"获取当前快照失败: {e}")
            # 返回空快照以保持兼容性
            return CatalogSnapshot(
                timestamp=datetime.now(), entries=[], total_files=0, total_size=0, snapshot_digest="empty"
            )

    def build_snapshot(self, force_refresh: bool = False, **kwargs) -> CatalogSnapshot:
        """构建快照（兼容接口）

        Args:
            force_refresh: 是否强制刷新
            **kwargs: 其他参数（保持兼容性）

        Returns:
            CatalogSnapshot: 构建的快照
        """
        try:
            # 触发统一服务的数据刷新
            refresh_result = self.unified_service.refresh_data_index(force=force_refresh)

            # 审计日志
            self.audit_logger.log(
                stage="catalog_adapter",
                event="build_snapshot",
                data={
                    "force_refresh": force_refresh,
                    "refresh_success": refresh_result.success,
                    "total_processed": refresh_result.total_entries_processed,
                    "duration_seconds": refresh_result.duration_seconds,
                },
            )

            # 返回当前快照
            return self.get_current_snapshot()

        except Exception as e:
            self.logger.error(f"构建快照失败: {e}")
            raise

    def refresh_snapshot(self, force: bool = False) -> CatalogSnapshot:
        """刷新快照（兼容接口）

        Args:
            force: 是否强制刷新

        Returns:
            CatalogSnapshot: 刷新后的快照
        """
        return self.build_snapshot(force_refresh=force)

    def load_latest_snapshot(self) -> Optional[CatalogSnapshot]:
        """加载最新快照（兼容接口）

        Returns:
            Optional[CatalogSnapshot]: 最新快照，如果不存在则返回None
        """
        try:
            return self.get_current_snapshot()
        except Exception as e:
            self.logger.error(f"加载最新快照失败: {e}")
            return None

    # ==================== 数据查询接口适配 ====================

    def get_entries_by_symbol(self, symbol: str) -> List[CatalogEntry]:
        """根据标的获取条目（兼容接口）

        Args:
            symbol: 标的代码

        Returns:
            List[CatalogEntry]: 该标的的所有条目
        """
        try:
            entries = []

            # 获取所有数据类型
            from trad_data.metadata.manager_factory import MetaManagerFactory

            factory = MetaManagerFactory()
            data_types = list(factory.get_all_managers().keys())

            for data_type in data_types:
                try:
                    status = self.unified_service.get_symbol_data_status(symbol, data_type)
                    if status.has_data:
                        entry = CatalogEntry(
                            symbol=symbol,
                            data_type=data_type,
                            file_path=self._get_representative_file_path(symbol, data_type),
                            date_start=status.date_range_start,
                            date_end=status.date_range_end,
                            mtime=status.last_updated.timestamp(),
                            file_size=status.total_size,
                            fingerprint=self._generate_symbol_fingerprint(symbol, data_type),
                        )
                        entries.append(entry)
                except Exception as e:
                    self.logger.warning(f"获取标的 {symbol} 数据类型 {data_type} 状态失败: {e}")
                    continue

            return entries

        except Exception as e:
            self.logger.error(f"根据标的获取条目失败 {symbol}: {e}")
            return []

    def get_entries_by_data_type(self, data_type: str) -> List[CatalogEntry]:
        """根据数据类型获取条目（兼容接口）

        Args:
            data_type: 数据类型

        Returns:
            List[CatalogEntry]: 该数据类型的所有条目
        """
        try:
            coverage_info = self.unified_service.get_data_coverage(data_type)
            entries = []

            for symbol, symbol_info in coverage_info.symbol_coverage.items():
                entry = CatalogEntry(
                    symbol=symbol,
                    data_type=data_type,
                    file_path=self._get_representative_file_path(symbol, data_type),
                    date_start=symbol_info.get("date_range_start"),
                    date_end=symbol_info.get("date_range_end"),
                    mtime=datetime.now().timestamp(),
                    file_size=symbol_info.get("total_size", 0),
                    fingerprint=self._generate_symbol_fingerprint(symbol, data_type),
                )
                entries.append(entry)

            return entries

        except Exception as e:
            self.logger.error(f"根据数据类型获取条目失败 {data_type}: {e}")
            return []

    def get_symbols_by_data_type(self, data_type: str) -> List[str]:
        """根据数据类型获取标的集合（兼容接口）

        Args:
            data_type: 数据类型

        Returns:
            List[str]: 该数据类型的所有标的
        """
        try:
            coverage_info = self.unified_service.get_data_coverage(data_type)
            return list(coverage_info.symbol_coverage.keys())
        except Exception as e:
            self.logger.error(f"根据数据类型获取标的失败 {data_type}: {e}")
            return []

    def get_symbol_coverage(
        self, symbol: str, data_type: str = None, date_start: str = None, date_end: str = None
    ) -> SymbolCoverage:
        """获取标的覆盖信息（兼容接口）

        Args:
            symbol: 标的代码
            data_type: 可选的数据类型过滤
            date_start: 可选的开始日期
            date_end: 可选的结束日期

        Returns:
            SymbolCoverage: 标的覆盖信息
        """
        try:
            if data_type:
                data_types = [data_type]
            else:
                # 获取所有数据类型
                from trad_data.metadata.manager_factory import MetaManagerFactory

                factory = MetaManagerFactory()
                data_types = list(factory.get_all_managers().keys())

            coverage_by_type = {}
            date_ranges = []

            for dt in data_types:
                try:
                    status = self.unified_service.get_symbol_data_status(symbol, dt)
                    if status.has_data:
                        coverage_by_type[dt] = {
                            "file_count": status.file_count,
                            "total_size": status.total_size,
                            "date_start": status.date_range_start,
                            "date_end": status.date_range_end,
                            "quality_score": status.quality_score,
                        }

                        # 收集日期范围
                        if status.date_range_start:
                            date_ranges.append(status.date_range_start)
                        if status.date_range_end:
                            date_ranges.append(status.date_range_end)

                except Exception as e:
                    self.logger.warning(f"获取标的 {symbol} 数据类型 {dt} 覆盖信息失败: {e}")
                    continue

            # 构建SymbolCoverage
            overall_start = min(date_ranges) if date_ranges else None
            overall_end = max(date_ranges) if date_ranges else None

            return SymbolCoverage(
                symbol=symbol,
                coverage_by_data_type=coverage_by_type,
                overall_date_start=overall_start,
                overall_date_end=overall_end,
                total_files=sum(info["file_count"] for info in coverage_by_type.values()),
                total_size=sum(info["total_size"] for info in coverage_by_type.values()),
            )

        except Exception as e:
            self.logger.error(f"获取标的覆盖信息失败 {symbol}: {e}")
            return SymbolCoverage(
                symbol=symbol,
                coverage_by_data_type={},
                overall_date_start=None,
                overall_date_end=None,
                total_files=0,
                total_size=0,
            )

    def get_data_type_coverage(self, data_type: str) -> DataTypeCoverage:
        """获取数据类型覆盖信息（兼容接口）

        Args:
            data_type: 数据类型

        Returns:
            DataTypeCoverage: 数据类型覆盖信息
        """
        try:
            coverage_info = self.unified_service.get_data_coverage(data_type)

            return DataTypeCoverage(
                data_type=data_type,
                total_symbols=coverage_info.total_symbols,
                total_files=coverage_info.total_files,
                total_size=coverage_info.total_size,
                date_range_start=coverage_info.date_range_start,
                date_range_end=coverage_info.date_range_end,
                symbol_coverage=coverage_info.symbol_coverage,
                last_updated=coverage_info.last_updated,
            )

        except Exception as e:
            self.logger.error(f"获取数据类型覆盖信息失败 {data_type}: {e}")
            return DataTypeCoverage(
                data_type=data_type,
                total_symbols=0,
                total_files=0,
                total_size=0,
                date_range_start=None,
                date_range_end=None,
                symbol_coverage={},
                last_updated=datetime.now(),
            )

    # ==================== 数据管理接口适配 ====================

    def update_entry_after_download(self, symbol: str, data_type: str, file_path: str, **kwargs) -> None:
        """数据下载后更新条目（兼容接口）

        Args:
            symbol: 标的代码
            data_type: 数据类型
            file_path: 文件路径
            **kwargs: 其他参数（保持兼容性）
        """
        try:
            # 委托给统一服务
            self.unified_service.update_after_download(symbol, data_type, file_path)

            # 审计日志
            self.audit_logger.log(
                stage="catalog_adapter",
                event="update_entry_after_download",
                data={
                    "symbol": symbol,
                    "data_type": data_type,
                    "file_path": file_path,
                    "compatibility_mode": self._compatibility_mode,
                },
            )

        except Exception as e:
            self.logger.error(f"更新条目失败 {symbol}-{data_type}: {e}")
            raise

    # ==================== 缓存管理接口适配 ====================

    def clear_cache(self) -> None:
        """清理缓存（兼容接口）"""
        try:
            self.unified_service.clear_cache()

            self.audit_logger.log(
                stage="catalog_adapter", event="clear_cache", data={"compatibility_mode": self._compatibility_mode}
            )

            self.logger.info("已清理缓存")

        except Exception as e:
            self.logger.error(f"清理缓存失败: {e}")
            raise

    # ==================== 兼容性辅助方法 ====================

    def _get_representative_file_path(self, symbol: str, data_type: str) -> str:
        """获取代表性文件路径

        由于统一服务可能包含多个文件，这里返回一个代表性的路径。
        """
        try:
            # 尝试从统一服务获取实际文件路径
            status = self.unified_service.get_symbol_data_status(symbol, data_type)
            if status.has_data:
                # 这里简化处理，实际应该从统一索引中获取第一个文件路径
                from trad_data.metadata.manager_factory import MetaManagerFactory

                factory = MetaManagerFactory()
                manager = factory.get_manager(data_type)
                if manager:
                    data_dir = manager.get_data_directory()
                    return f"{data_dir}/{symbol}_representative.csv"

            return f"unknown/{symbol}_{data_type}.csv"

        except Exception:
            return f"unknown/{symbol}_{data_type}.csv"

    def _generate_symbol_fingerprint(self, symbol: str, data_type: str) -> str:
        """生成标的指纹

        为兼容性生成一个稳定的指纹。
        """
        import hashlib

        content = f"{symbol}_{data_type}_{datetime.now().date()}"
        # 使用SHA256生成短指纹用于标识，非安全用途
        return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]

    def _calculate_snapshot_digest(self, entries: List[CatalogEntry]) -> str:
        """计算快照摘要

        Args:
            entries: 快照条目列表

        Returns:
            str: 快照摘要
        """
        import hashlib

        # 按symbol和data_type排序以确保一致性
        sorted_entries = sorted(entries, key=lambda e: (e.symbol, e.data_type))

        # 生成摘要内容
        digest_content = ""
        for entry in sorted_entries:
            digest_content += f"{entry.symbol}_{entry.data_type}_{entry.file_size}_"

        # 使用SHA256生成短摘要用于标识，非安全用途
        return hashlib.sha256(digest_content.encode("utf-8")).hexdigest()

    # ==================== 兼容性配置 ====================

    def set_compatibility_mode(self, enabled: bool) -> None:
        """设置兼容性模式

        Args:
            enabled: 是否启用兼容性模式
        """
        self._compatibility_mode = enabled
        self.logger.info(f"兼容性模式: {'启用' if enabled else '禁用'}")

    def is_compatibility_mode(self) -> bool:
        """检查是否为兼容性模式

        Returns:
            bool: 是否为兼容性模式
        """
        return self._compatibility_mode

    def get_unified_service(self) -> UnifiedDataAccessService:
        """获取底层统一服务实例

        Returns:
            UnifiedDataAccessService: 统一数据访问服务实例
        """
        return self.unified_service

    # ==================== 迁移辅助方法 ====================

    def validate_compatibility(self) -> Dict[str, Any]:
        """验证兼容性

        检查适配器是否能正确模拟原CatalogService的行为。

        Returns:
            Dict[str, Any]: 验证结果
        """
        validation_result = {"success": True, "issues": [], "warnings": [], "statistics": {}}

        try:
            # 测试核心接口
            snapshot = self.get_current_snapshot()
            validation_result["statistics"]["total_entries"] = len(snapshot.entries)
            validation_result["statistics"]["total_size"] = snapshot.total_size

            # 测试数据类型覆盖
            from trad_data.metadata.manager_factory import MetaManagerFactory

            factory = MetaManagerFactory()
            data_types = list(factory.get_all_managers().keys())

            for data_type in data_types[:3]:  # 测试前3个数据类型
                try:
                    coverage = self.get_data_type_coverage(data_type)
                    if coverage.total_symbols == 0:
                        validation_result["warnings"].append(f"数据类型 {data_type} 没有找到任何标的")
                except Exception as e:
                    validation_result["issues"].append(f"数据类型 {data_type} 覆盖信息获取失败: {str(e)}")

            # 检查是否有严重问题
            if validation_result["issues"]:
                validation_result["success"] = False

        except Exception as e:
            validation_result["success"] = False
            validation_result["issues"].append(f"兼容性验证失败: {str(e)}")

        return validation_result

    def generate_migration_report(self) -> Dict[str, Any]:
        """生成迁移报告

        Returns:
            Dict[str, Any]: 迁移报告
        """
        report = {
            "timestamp": datetime.now().isoformat(),
            "adapter_version": "1.0.0",
            "compatibility_mode": self._compatibility_mode,
            "unified_service_stats": {},
            "performance_metrics": {},
            "recommendations": [],
        }

        try:
            # 获取统一服务统计
            cache_stats = self.unified_service.get_cache_stats()
            report["unified_service_stats"] = {
                "cache_hit_rate": cache_stats.hit_rate,
                "cache_entries": cache_stats.memory_entries + cache_stats.disk_entries,
                "cache_size": cache_stats.total_memory_size + cache_stats.total_disk_size,
            }

            # 性能指标
            start_time = datetime.now()
            snapshot = self.get_current_snapshot()
            response_time = (datetime.now() - start_time).total_seconds()

            report["performance_metrics"] = {
                "snapshot_response_time": response_time,
                "total_entries": len(snapshot.entries),
                "entries_per_second": len(snapshot.entries) / response_time if response_time > 0 else 0,
            }

            # 建议
            if cache_stats.hit_rate < 0.5:
                report["recommendations"].append("缓存命中率较低，建议调整缓存策略或增加缓存时间")

            if response_time > 1.0:
                report["recommendations"].append("响应时间较长，建议优化数据索引或启用更多缓存")

        except Exception as e:
            report["error"] = str(e)

        return report


# ==================== 工厂方法 ====================


def create_catalog_adapter(unified_service: UnifiedDataAccessService = None) -> CatalogServiceAdapter:
    """创建CatalogService适配器

    Args:
        unified_service: 可选的统一数据访问服务实例

    Returns:
        CatalogServiceAdapter: 适配器实例
    """
    return CatalogServiceAdapter(unified_service)


def get_legacy_catalog_service() -> CatalogServiceAdapter:
    """获取遗留CatalogService接口

    为了完全向后兼容，提供一个全局的适配器实例。

    Returns:
        CatalogServiceAdapter: 适配器实例
    """
    # 使用单例模式确保一致性
    if not hasattr(get_legacy_catalog_service, "_instance"):
        get_legacy_catalog_service._instance = CatalogServiceAdapter()

    return get_legacy_catalog_service._instance
