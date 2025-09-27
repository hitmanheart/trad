#!/usr/bin/env python3
"""
Catalog UI数据服务

负责从CatalogService和GapAnalysisService获取数据，
转换为统一的UI数据模型，供数据状态页面使用。

设计原则：
1. 作为UI层与业务服务层的适配器
2. 统一数据获取和转换逻辑
3. 缓存优化，避免重复查询
4. 异常处理和降级策略
"""

from datetime import date, datetime
from itertools import islice
from typing import Any

from core.config.unified_data_type_manager import unified_data_type_manager
from core.logging.log_config import get_logger
from core.services.gap_analysis_service import GapAnalysisService
from infra.persistence.catalog_service import CatalogService
from trad_data.data_type_definitions import DataType
from ui.models.catalog_ui_data_model import (
    CatalogUIDataModel,
    DataCoverageInfo,
    DataStatusLevel,
    DataTypeStatistics,
    FundDataStatistics,
    create_empty_ui_data_model,
)

MAX_SYMBOL_SAMPLE = 500
MAX_DETAILED_ITEMS = 50


class CatalogUIDataService:
    """Catalog UI数据服务"""

    def __init__(
        self,
        catalog_service: CatalogService,
        gap_analysis_service: GapAnalysisService,
        cache_ttl_seconds: int = 300,
    ):
        """初始化UI数据服务

        Args:
            catalog_service: Catalog服务
            gap_analysis_service: Gap分析服务
            cache_ttl_seconds: 缓存TTL（秒），默认5分钟
        """
        self.catalog_service = catalog_service
        self.gap_analysis_service = gap_analysis_service
        self.logger = get_logger(__name__)

        # 缓存配置
        self._cache_ttl_seconds = cache_ttl_seconds
        self._cache: dict[str, tuple[datetime, CatalogUIDataModel]] = {}
        self._cache_metadata: dict[str, dict[str, Any]] = {}  # 缓存元数据
        self._cache_hit_count = 0
        self._cache_miss_count = 0
        self._coverage_cache: dict[str, tuple[datetime, dict[str, Any]]] = {}

        # 使用统一数据类型管理器，消除字符串映射层

    def get_ui_data_model(
        self,
        include_detailed_coverage: bool = False,
        force_refresh: bool = False,
        cache_key_suffix: str | None = None,
    ) -> CatalogUIDataModel:
        """获取UI数据模型

        Args:
            include_detailed_coverage: 是否包含详细覆盖信息
            force_refresh: 是否强制刷新缓存
            cache_key_suffix: 缓存键后缀，用于区分不同的请求

        Returns:
            CatalogUIDataModel: 统一的UI数据模型
        """
        cache_key = self._generate_cache_key(include_detailed_coverage, cache_key_suffix)

        # 检查缓存
        if not force_refresh and self._is_cache_valid(cache_key):
            cached_time, cached_model = self._cache[cache_key]
            self._cache_hit_count += 1
            self.logger.debug(f"缓存命中: {cache_key}, 缓存时间: {cached_time}")
            return cached_model

        self._cache_miss_count += 1

        try:
            # 构建新的数据模型
            build_start_time = datetime.now()
            model = self._build_ui_data_model(include_detailed_coverage)
            build_duration = (datetime.now() - build_start_time).total_seconds()

            # 更新缓存和元数据
            cache_time = datetime.now()
            self._cache[cache_key] = (cache_time, model)
            self._cache_metadata[cache_key] = {
                "build_duration": build_duration,
                "include_detailed_coverage": include_detailed_coverage,
                "cache_key_suffix": cache_key_suffix,
                "created_at": cache_time.isoformat(),
                "access_count": 0,
            }

            self.logger.info(
                f"成功构建UI数据模型，包含详细覆盖: {include_detailed_coverage}, "
                f"构建耗时: {build_duration:.2f}秒"
            )
            return model

        except Exception as e:
            self.logger.error(f"构建UI数据模型失败: {e}", exc_info=True)
            # 返回降级模型作为容错策略
            return self._create_fallback_ui_data_model(e)

    def _build_ui_data_model(self, include_detailed_coverage: bool) -> CatalogUIDataModel:
        """构建UI数据模型"""
        model = create_empty_ui_data_model()

        # 设置基础信息
        model.catalog_version = self._get_catalog_version()

        # 构建各数据类型统计
        model.stock_statistics = self._build_stock_statistics()
        model.fund_statistics = self._build_fund_statistics()
        model.index_statistics = self._build_index_statistics()

        # 获取Gap分析结果
        model.gap_analysis_summary = self._get_gap_analysis_summary()

        # 如果需要详细覆盖信息
        if include_detailed_coverage:
            model.detailed_coverage = self._build_detailed_coverage()

        # 获取活跃下载任务
        model.active_download_tasks = self._get_active_download_tasks()

        return model

    # Legacy mapping helpers removed; the UI now provides DataType enums directly.

    def _get_catalog_version(self) -> str:
        """Return a fingerprint or version string for the catalog if available."""
        try:
            return getattr(self.catalog_service, "get_catalog_fingerprint", lambda: "unknown")()
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("Failed to fetch catalog version: %s", exc)
            return f"error_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    def _build_stock_statistics(self) -> DataTypeStatistics:
        """Aggregate coverage statistics for stock data."""
        stats = DataTypeStatistics(data_type=DataType.STOCK)

        coverage_info = self._get_coverage_info(DataType.STOCK)
        if not coverage_info:
            return stats

        summary = coverage_info.get("summary") or coverage_info.get("statistics") or {}
        stats.total_symbols = (
            summary.get("total_symbols") or summary.get("symbols_count") or stats.total_symbols
        )
        stats.covered_symbols = summary.get("covered_symbols") or stats.total_symbols
        stats.total_file_size = int(
            summary.get("total_size_bytes") or (summary.get("total_size_mb") or 0) * 1024 * 1024
        )
        stats.actual_records = summary.get("total_records", stats.actual_records)

        if summary.get("date_range_start"):
            stats.date_range_start = self._parse_date(summary.get("date_range_start"))
        if summary.get("date_range_end"):
            stats.date_range_end = self._parse_date(summary.get("date_range_end"))

        symbol_coverage = coverage_info.get("symbol_coverage", {}) or {}
        if symbol_coverage:
            total_records, starts, ends = self._summarize_symbol_coverage(symbol_coverage)
            if not stats.actual_records:
                stats.actual_records = total_records
            if not stats.date_range_start and starts:
                stats.date_range_start = self._parse_date(min(starts))
            if not stats.date_range_end and ends:
                stats.date_range_end = self._parse_date(max(ends))
            if not stats.total_symbols:
                stats.total_symbols = len(symbol_coverage)
            if not stats.covered_symbols:
                stats.covered_symbols = len(
                    [info for info in symbol_coverage.values() if info.get("total_records")]
                )

        stats.total_expected_records = self._calculate_expected_records(
            DataType.STOCK, stats.total_symbols, stats.date_range_start, stats.date_range_end
        )

        return stats

    def _build_fund_statistics(self) -> FundDataStatistics:
        """Aggregate coverage information for fund related datasets."""
        fund_stats = FundDataStatistics()

        try:
            fund_stats.fund_data = self._build_single_fund_type_statistics(DataType.FUND_DATA)
        except Exception:  # noqa: BLE001
            self.logger.error("Failed to build fund data statistics", exc_info=True)
            fund_stats.fund_data = DataTypeStatistics(data_type=DataType.FUND_DATA)

        return fund_stats

    def _build_single_fund_type_statistics(self, data_type: DataType) -> DataTypeStatistics:
        """Aggregate coverage information for a single fund-oriented data type."""
        stats = DataTypeStatistics(data_type=data_type)

        coverage_info = self._get_coverage_info(data_type)
        if coverage_info:
            summary = coverage_info.get("summary") or coverage_info.get("statistics") or {}
            stats.total_symbols = (
                summary.get("total_symbols") or summary.get("symbols_count") or stats.total_symbols
            )
            stats.covered_symbols = summary.get("covered_symbols") or stats.total_symbols
            stats.actual_records = summary.get("total_records", stats.actual_records)
            stats.total_file_size = int(
                summary.get("total_size_bytes") or (summary.get("total_size_mb") or 0) * 1024 * 1024
            )

            if summary.get("date_range_start"):
                stats.date_range_start = self._parse_date(summary.get("date_range_start"))
            if summary.get("date_range_end"):
                stats.date_range_end = self._parse_date(summary.get("date_range_end"))

            symbol_coverage = coverage_info.get("symbol_coverage", {}) or {}
            if symbol_coverage:
                total_records, starts, ends = self._summarize_symbol_coverage(symbol_coverage)
                if not stats.actual_records:
                    stats.actual_records = total_records
                if not stats.date_range_start and starts:
                    stats.date_range_start = self._parse_date(min(starts))
                if not stats.date_range_end and ends:
                    stats.date_range_end = self._parse_date(max(ends))

        stats.total_expected_records = self._calculate_expected_records(
            data_type, stats.total_symbols, stats.date_range_start, stats.date_range_end
        )
        return stats

    def _build_detailed_coverage(self) -> dict[DataType, list[DataCoverageInfo]]:
        """Return detailed coverage entries for a subset of data types."""
        detailed: dict[DataType, list[DataCoverageInfo]] = {}

        primary_types = unified_data_type_manager.get_primary_types()
        supported_types = [
            data_type
            for data_type in primary_types
            if data_type in (DataType.STOCK, DataType.FUND_DATA, DataType.INDEX_DAILY)
        ]

        for data_type in supported_types:
            coverage_info = self._get_coverage_info(data_type)
            if not coverage_info:
                continue
            entries = self._build_detailed_entries(
                data_type, coverage_info, limit=MAX_DETAILED_ITEMS
            )
            if entries:
                detailed[data_type] = entries

        return detailed

    def _determine_coverage_status(self, catalog_entry) -> DataStatusLevel:
        """根据Catalog条目确定覆盖状态"""
        # 简单的状态判断逻辑，可以根据实际需求调整
        if not catalog_entry.records or catalog_entry.records == 0:
            return DataStatusLevel.MISSING

        # 检查数据是否过期（超过7天未更新）
        if catalog_entry.mtime:
            days_old = (datetime.now() - catalog_entry.mtime).days
            if days_old > 7:
                return DataStatusLevel.PARTIAL

        # 检查记录数是否合理（这里需要根据业务逻辑调整）
        expected_min_records = self._get_expected_min_records(catalog_entry.data_type)
        if catalog_entry.records < expected_min_records:
            return DataStatusLevel.PARTIAL

        return DataStatusLevel.COMPLETE

    def _determine_coverage_status_from_dict(self, range_info: dict) -> DataStatusLevel:
        """根据字典格式的范围信息确定覆盖状态"""
        # 检查记录数
        record_count = range_info.get("record_count", 0)
        if record_count == 0:
            return DataStatusLevel.MISSING

        # 检查数据是否过期（超过7天未更新）
        last_updated = range_info.get("last_updated")
        if last_updated:
            try:
                if isinstance(last_updated, str):
                    from datetime import datetime

                    last_updated = datetime.fromisoformat(last_updated.replace("Z", "+00:00"))

                days_old = (datetime.now() - last_updated.replace(tzinfo=None)).days
                if days_old > 7:
                    return DataStatusLevel.PARTIAL
            except Exception as e:
                # 如果日期解析失败，记录日志并忽略时间检查
                self.logger.warning(f"日期解析失败: {e}")
                pass

        # 简单的记录数检查（可以根据业务逻辑调整）
        if record_count < 100:  # 假设最少需要100条记录
            return DataStatusLevel.PARTIAL

        return DataStatusLevel.COMPLETE

    def _get_active_download_tasks(self) -> list[str]:
        """获取活跃的下载任务"""
        try:
            # 这里需要从下载服务获取当前正在进行的任务
            # 暂时返回空列表，后续需要集成实际的下载状态查询
            return []
        except Exception as e:
            self.logger.error(f"获取活跃下载任务失败: {e}", exc_info=True)
            return []

    # 辅助方法 - 这些方法需要根据实际业务逻辑实现
    def _get_expected_stock_count(self) -> int:
        """获取预期股票数量"""
        # 这里需要从配置或股票池服务获取
        # 暂时返回一个估算值
        return 5000

    def _get_expected_fund_count(self, data_type: DataType) -> int:
        """获取预期基金数量"""
        # 检查是否为基金相关类型
        catalog_string = unified_data_type_manager.get_catalog_string(data_type)
        if catalog_string == "fund_data":
            return 15000  # 所有基金相关类型统一使用相同的预期数量

        # 向后兼容：如果不是基金类型但调用了此方法，返回默认值
        self.logger.warning(f"非基金类型{data_type}调用了_get_expected_fund_count方法")
        return 15000

    def _get_expected_index_count(self) -> int:
        """获取预期指数数量"""
        return 500

    def _calculate_expected_records(
        self,
        data_type: DataType,
        symbol_count: int,
        start_date: date | None,
        end_date: date | None,
    ) -> int:
        """计算预期记录数"""
        if not start_date or not end_date or symbol_count == 0:
            return 0

        # 计算交易日数量（简化计算，实际应该排除节假日）
        total_days = (end_date - start_date).days + 1
        trading_days = int(total_days * 0.7)  # 假设70%是交易日

        return symbol_count * trading_days

    def _get_expected_min_records(self, data_type: DataType) -> int:
        """获取数据类型的最小预期记录数

        使用统一数据类型管理器获取配置，如果没有配置则使用默认值
        """
        # 尝试从统一数据类型管理器获取配置
        core_info = unified_data_type_manager.get_core_type_info(data_type)

        # 根据数据类型类别设置默认最小记录数
        if core_info:
            if core_info.category == "stock":
                return 100
            elif core_info.category == "fund":
                return 50
            elif core_info.category == "index":
                return 100

        # 默认值
        return 10

    def _create_fallback_ui_data_model(self, error: Exception) -> CatalogUIDataModel:
        """创建降级UI数据模型

        Args:
            error: 导致降级的异常

        Returns:
            包含错误信息的基础UI数据模型
        """
        try:
            model = create_empty_ui_data_model()
            model.catalog_version = f"error_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

            # 尝试获取部分基础信息
            try:
                model.stock_statistics = self._build_stock_statistics()
            except Exception as e:
                self.logger.warning(f"降级模式下构建股票统计失败: {e}")

            try:
                model.fund_statistics = self._build_fund_statistics()
            except Exception as e:
                self.logger.warning(f"降级模式下构建基金统计失败: {e}")

            try:
                model.index_statistics = self._build_index_statistics()
            except Exception as e:
                self.logger.warning(f"降级模式下构建指数统计失败: {e}")

            self.logger.info(f"已创建降级UI数据模型，原始错误: {error}")
            return model

        except Exception as fallback_error:
            self.logger.error(f"创建降级模型也失败: {fallback_error}", exc_info=True)
            return create_empty_ui_data_model()

    def _create_fallback_gap_analysis(
        self, error_message: str, start_time: datetime
    ) -> dict[str, Any]:
        """创建Gap分析的降级结果

        Args:
            error_message: 错误信息
            start_time: 分析开始时间

        Returns:
            包含错误信息的Gap分析结果
        """
        analysis_duration = (datetime.now() - start_time).total_seconds()

        return {
            "total_gaps": 0,
            "gaps_by_type": {},
            "analysis_timestamp": start_time.isoformat(),
            "analysis_duration_seconds": analysis_duration,
            "analyzed_types": [],
            "ui_types_count": 0,
            "backend_types_count": 0,
            "error": error_message,
            "fallback_mode": True,
            "error_timestamp": datetime.now().isoformat(),
        }

    def _generate_cache_key(
        self, include_detailed_coverage: bool, cache_key_suffix: str | None = None
    ) -> str:
        """生成智能缓存键

        Args:
            include_detailed_coverage: 是否包含详细覆盖信息
            cache_key_suffix: 缓存键后缀

        Returns:
            生成的缓存键
        """
        base_key = f"ui_data_model_{include_detailed_coverage}"
        if cache_key_suffix:
            base_key += f"_{cache_key_suffix}"
        return base_key

    def _is_cache_valid(self, cache_key: str) -> bool:
        """检查缓存是否有效

        Args:
            cache_key: 缓存键

        Returns:
            缓存是否有效
        """
        if cache_key not in self._cache:
            return False

        cached_time, _ = self._cache[cache_key]
        age_seconds = (datetime.now() - cached_time).total_seconds()

        # 基础TTL检查
        if age_seconds >= self._cache_ttl_seconds:
            self.logger.debug(f"缓存过期: {cache_key}, 年龄: {age_seconds:.1f}秒")
            return False

        # 智能失效检查 - 如果catalog版本发生变化，缓存失效
        try:
            current_version = self._get_catalog_version()
            if cache_key in self._cache_metadata:
                metadata = self._cache_metadata[cache_key]
                if "catalog_version" in metadata and metadata["catalog_version"] != current_version:
                    self.logger.debug(f"Catalog版本变化，缓存失效: {cache_key}")
                    return False
        except Exception as e:
            self.logger.warning(f"检查catalog版本失败: {e}")

        return True

    def _get_coverage_info(self, data_type: DataType) -> dict[str, Any] | None:
        """Return catalog coverage info with TTL-based caching."""

        cache_key = data_type.value
        cached = self._coverage_cache.get(cache_key)
        if cached:
            cached_time, payload = cached
            if (datetime.now() - cached_time).total_seconds() < self._cache_ttl_seconds:
                return payload

        try:
            catalog_string = unified_data_type_manager.get_catalog_string(data_type)
            # 使用GapAnalysisService的数据类型级别覆盖率接口
            from contracts.coverage_analysis_contract import CoverageAccuracy
            
            coverage_result = self.gap_analysis_service.get_accurate_data_type_coverage(
                data_type=catalog_string,
                symbols=None,  # 全市场分析
                date_range=None,  # 使用默认日期范围
                accuracy_level=CoverageAccuracy.ENHANCED
            )
            
            # 转换为兼容格式
            coverage = {
                "symbol": "ALL",  # 数据类型级别
                "data_type": catalog_string,
                "coverage_percentage": coverage_result.overall_coverage_percentage,
                "file_count": coverage_result.total_files,
                "total_size_mb": coverage_result.total_size_mb,
                "covered_symbols": coverage_result.covered_symbols_count,
                "total_symbols": coverage_result.total_symbols_count,
                "date_range_start": coverage_result.date_range.start.isoformat() if coverage_result.date_range else None,
                "date_range_end": coverage_result.date_range.end.isoformat() if coverage_result.date_range else None,
                "last_updated": coverage_result.analysis_timestamp.isoformat(),
                "quality_score": coverage_result.data_quality_score
            }
            
            if coverage is not None:
                self._coverage_cache[cache_key] = (datetime.now(), coverage)
            return coverage
        except Exception as exc:  # noqa: BLE001
            self.logger.error(f"获取 {data_type} 覆盖信息失败: {exc}", exc_info=True)
            # 降级到GapAnalysisService的告警降级方法
            try:
                coverage = self.gap_analysis_service._fallback_data_type_coverage_with_warning(
                    data_type=catalog_string,
                    symbols=None,
                    start_date=None,
                    end_date=None
                )
                if coverage is not None:
                    self._coverage_cache[cache_key] = (datetime.now(), coverage)
                return coverage
            except Exception as fallback_exc:  # noqa: BLE001
                self.logger.error(f"降级获取 {data_type} 覆盖信息也失败: {fallback_exc}", exc_info=True)
                return None

    def _summarize_symbol_coverage(
        self,
        symbol_coverage: dict[str, Any],
        limit: int = MAX_SYMBOL_SAMPLE,
    ) -> tuple[int, list[str], list[str]]:
        """Aggregate record counts and date ranges with optional sampling."""

        if not symbol_coverage:
            return 0, [], []

        items = list(symbol_coverage.items())
        items.sort(key=lambda kv: kv[1].get("total_records", 0), reverse=True)

        total_records = 0
        date_starts: list[str] = []
        date_ends: list[str] = []

        for _index, (_symbol, info) in enumerate(islice(items, limit)):
            total_records += info.get("total_records", 0)
            for range_info in info.get("covered_ranges", []) or []:
                if range_info.get("start_date"):
                    date_starts.append(range_info["start_date"])
                if range_info.get("end_date"):
                    date_ends.append(range_info["end_date"])

        return total_records, date_starts, date_ends

    def _build_detailed_entries(
        self,
        data_type: DataType,
        coverage_info: dict[str, Any],
        *,
        limit: int = MAX_DETAILED_ITEMS,
    ) -> list[DataCoverageInfo]:
        """Create detailed coverage entries from raw coverage info."""

        symbol_coverage: dict[str, Any] = coverage_info.get("symbol_coverage", {}) or {}
        if not symbol_coverage:
            return []

        items = list(symbol_coverage.items())
        items.sort(key=lambda kv: kv[1].get("total_records", 0), reverse=True)

        entries: list[DataCoverageInfo] = []
        for symbol, info in islice(items, limit):
            entry = DataCoverageInfo(
                data_type=data_type,
                symbol=symbol,
                date_start=self._parse_date(info.get("start_date")),
                date_end=self._parse_date(info.get("end_date")),
                record_count=info.get("total_records", 0),
                file_size=int(info.get("total_size_bytes", 0)),
                last_updated=self._parse_datetime(info.get("last_updated")),
                status=self._map_status(info.get("status")),
            )
            entries.append(entry)
        return entries

    @staticmethod
    def _parse_date(value: Any) -> date | None:
        if not value:
            return None
        if isinstance(value, date):
            return value
        try:
            return datetime.fromisoformat(value).date()
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _parse_datetime(value: Any) -> datetime | None:
        if not value:
            return None
        if isinstance(value, datetime):
            return value
        try:
            return datetime.fromisoformat(value)
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _map_status(status: Any) -> DataStatusLevel:
        if isinstance(status, DataStatusLevel):
            return status
        mapping = {
            "complete": DataStatusLevel.COMPLETE,
            "partial": DataStatusLevel.PARTIAL,
            "missing": DataStatusLevel.MISSING,
            "error": DataStatusLevel.ERROR,
        }
        if isinstance(status, str):
            return mapping.get(status.lower(), DataStatusLevel.MISSING)
        return DataStatusLevel.MISSING

    def clear_cache(self, cache_key_pattern: str | None = None) -> None:
        """清空缓存"""
        try:
            if cache_key_pattern is None:
                cleared_count = len(self._cache)
                self._cache.clear()
                self._cache_metadata.clear()
                self._cache_hit_count = 0
                self._cache_miss_count = 0
                self._coverage_cache.clear()
                self.logger.info(f"UI数据服务缓存已全部清空，共清理{cleared_count}条记录")
            else:
                keys_to_remove = [
                    key for key in list(self._cache.keys()) if cache_key_pattern in key
                ]
                for key in keys_to_remove:
                    del self._cache[key]
                    if key in self._cache_metadata:
                        del self._cache_metadata[key]
                coverage_keys = [
                    key for key in list(self._coverage_cache.keys()) if cache_key_pattern in key
                ]
                for key in coverage_keys:
                    self._coverage_cache.pop(key, None)
                self.logger.info(
                    f"按模式'{cache_key_pattern}'清理了{len(keys_to_remove)}条缓存记录，覆盖缓存:{len(coverage_keys)}条"
                )
        except Exception as e:
            self.logger.error(f"清理缓存失败: {e}", exc_info=True)

    def get_data_type_coverage(self, data_type: DataType) -> dict[str, Any] | None:
        """获取数据类型覆盖率信息
        
        Args:
            data_type: 数据类型枚举
            
        Returns:
            dict: 覆盖率信息字典，如果获取失败则返回None
        """
        return self._get_coverage_info(data_type)

    def get_cache_info(self) -> dict[str, Any]:
        """获取详细缓存信息"""
        try:
            cache_info = {
                "cache_count": len(self._cache),
                "coverage_cache_count": len(self._coverage_cache),
                "cache_hit_count": self._cache_hit_count,
                "cache_miss_count": self._cache_miss_count,
                "hit_rate": self._cache_hit_count
                / max(self._cache_hit_count + self._cache_miss_count, 1),
                "ttl_seconds": self._cache_ttl_seconds,
                "entries": {},
            }

            current_time = datetime.now()
            for key, (cached_time, model) in self._cache.items():
                age_seconds = (current_time - cached_time).total_seconds()
                entry_info = {
                    "cached_time": cached_time.isoformat(),
                    "age_seconds": age_seconds,
                    "is_expired": age_seconds >= self._cache_ttl_seconds,
                    "model_size_estimate": len(str(model)) if model else 0,
                }

                # 添加元数据信息
                if key in self._cache_metadata:
                    entry_info.update(self._cache_metadata[key])

                cache_info["entries"][key] = entry_info

            return cache_info
        except Exception as e:
            self.logger.error(f"获取缓存信息失败: {e}", exc_info=True)
            return {"error": str(e)}

    def invalidate_cache_by_data_type(self, data_types: list[str]) -> int:
        """按数据类型失效缓存

        Args:
            data_types: 要失效的数据类型列表

        Returns:
            int: 失效的缓存项数量
        """
        try:
            invalidated_count = 0
            keys_to_remove = []

            for cache_key in list(self._cache.keys()):
                # 检查缓存键是否包含指定的数据类型
                for data_type in data_types:
                    if data_type.lower() in cache_key.lower():
                        keys_to_remove.append(cache_key)
                        break

            for key in keys_to_remove:
                if key in self._cache:
                    del self._cache[key]
                    invalidated_count += 1
                    self.logger.debug(f"已失效缓存: {key}")

            if invalidated_count > 0:
                self.logger.info(f"按数据类型失效缓存完成，共失效 {invalidated_count} 项")

            return invalidated_count

        except Exception as e:
            self.logger.error(f"按数据类型失效缓存失败: {e}")
            return 0

    def trigger_catalog_refresh(self, refresh_type: str = "incremental") -> bool:
        """触发Catalog刷新

        Args:
            refresh_type: 刷新类型，可选值: 'incremental', 'full'

        Returns:
            bool: 是否成功触发刷新
        """
        try:
            # 尝试获取CatalogRefreshService并触发刷新
            from core.services.background_service_manager import get_service_manager

            service_manager = get_service_manager()
            if service_manager:
                refresh_service = service_manager.get_service_instance("catalog_refresh_service")
                if refresh_service:
                    if refresh_type == "full":
                        refresh_service.trigger_full_refresh()
                    else:
                        refresh_service.trigger_incremental_refresh()

                    self.logger.info(f"已触发{refresh_type}类型的Catalog刷新")
                    return True
                else:
                    self.logger.warning("CatalogRefreshService未找到")
            else:
                self.logger.warning("BackgroundServiceManager未找到")

            # 如果后台服务不可用，直接刷新CatalogService
            if hasattr(self.catalog_service, "refresh_snapshot"):
                force_refresh = refresh_type == "full"
                self.catalog_service.refresh_snapshot(force=force_refresh)
                self.logger.info(f"已直接触发CatalogService刷新 (force={force_refresh})")
                return True

            return False

        except Exception as e:
            self.logger.error(f"触发Catalog刷新失败: {e}")
            return False
