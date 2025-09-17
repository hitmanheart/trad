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
from typing import Any

from core.config.unified_data_type_manager import unified_data_type_manager
from core.data.catalog_service import CatalogService
from core.data.unified_data_access_service import UnifiedDataAccessService
from core.logging.log_config import get_logger
from services.gap_analysis_service import GapAnalysisResult, GapAnalysisService
from trad_data.data_type_definitions import DataType
from ui.models.catalog_ui_data_model import (
    CatalogUIDataModel,
    DataCoverageInfo,
    DataStatusLevel,
    DataTypeStatistics,
    FundDataStatistics,
    create_empty_ui_data_model,
)


class CatalogUIDataService:
    """Catalog UI数据服务

    Phase 4迁移：逐步使用UnifiedDataAccessService替换CatalogService
    保持向后兼容性，支持渐进式迁移
    """

    def __init__(
        self,
        catalog_service: CatalogService = None,
        gap_analysis_service: GapAnalysisService = None,
        unified_data_service: "UnifiedDataAccessService" = None,
        cache_ttl_seconds: int = 300,
    ):
        """初始化UI数据服务

        Args:
            catalog_service: Catalog服务（向后兼容，逐步废弃）
            gap_analysis_service: Gap分析服务
            unified_data_service: 统一数据访问服务（新接口）
            cache_ttl_seconds: 缓存TTL（秒），默认5分钟
        """
        # 向后兼容：优先使用统一服务，回退到catalog服务
        if unified_data_service is not None:
            self.unified_data_service = unified_data_service
            self.catalog_service = None  # 标记为已迁移
            self._migration_mode = "unified"
        else:
            # 兼容模式：使用传统catalog服务
            self.catalog_service = catalog_service
            self.unified_data_service = None
            self._migration_mode = "legacy"

        self.gap_analysis_service = gap_analysis_service
        self.logger = get_logger(__name__)

        # 缓存配置
        self._cache_ttl_seconds = cache_ttl_seconds
        self._cache: dict[str, tuple[datetime, CatalogUIDataModel]] = {}
        self._cache_metadata: dict[str, dict[str, Any]] = {}  # 缓存元数据
        self._cache_hit_count = 0
        self._cache_miss_count = 0

        # 使用统一数据类型管理器，消除字符串映射层
        self.logger.info(f"CatalogUIDataService初始化完成，迁移模式: {self._migration_mode}")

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
                f"成功构建UI数据模型，包含详细覆盖: {include_detailed_coverage}, 构建耗时: {build_duration:.2f}秒"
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

    # 移除_map_ui_type_to_backend方法，UI层直接使用DataType枚举

    # 移除_get_backend_types_for_ui_types方法，UI层直接传递DataType枚举

    def _get_catalog_version(self) -> str:
        """获取Catalog版本信息

        Phase 4迁移：支持统一数据访问服务和传统catalog服务
        """
        try:
            if self._migration_mode == "unified" and self.unified_data_service:
                # 使用统一数据访问服务获取版本信息
                # 可以基于数据索引的最后更新时间生成版本
                return f"unified_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            else:
                # 兼容模式：使用传统catalog服务
                return getattr(self.catalog_service, "get_catalog_fingerprint", lambda: "unknown")()
        except Exception as e:
            self.logger.warning(f"获取Catalog版本失败: {e}")
            return f"error_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    def _build_stock_statistics(self) -> DataTypeStatistics:
        """构建股票数据统计

        Phase 4迁移：支持统一数据访问服务和传统catalog服务
        """
        try:
            stats = DataTypeStatistics(data_type=DataType.STOCK)

            if self._migration_mode == "unified" and self.unified_data_service:
                # 使用统一数据访问服务
                storage_key = unified_data_type_manager.get_storage_key(DataType.STOCK)
                coverage_info = self.unified_data_service.get_data_coverage(storage_key)

                stats.covered_symbols = coverage_info.total_symbols
                stats.actual_records = sum(
                    symbol_info.get("file_count", 0)
                    for symbol_info in coverage_info.symbol_coverage.values()
                )
                stats.total_file_size = coverage_info.total_size
                stats.date_range_start = coverage_info.date_range_start
                stats.date_range_end = coverage_info.date_range_end

                self.logger.debug(f"使用统一数据服务获取股票统计: {stats.covered_symbols}个标的")

            else:
                # 兼容模式：使用传统catalog服务
                catalog_string = unified_data_type_manager.get_catalog_string(DataType.STOCK)
                coverage_info = self.catalog_service.get_data_type_coverage(
                    catalog_string,
                    start_date=None,  # 获取全部范围
                    end_date=None,
                )

                if coverage_info:
                    # coverage_info是字典格式，包含symbol_coverage字段
                    stats.covered_symbols = coverage_info.get("symbols_count", 0)
                    stats.total_file_size = (
                        coverage_info.get("total_size_mb", 0) * 1024 * 1024
                    )  # 转换为字节

                    # 从symbol_coverage中统计记录数和日期范围
                    symbol_coverage = coverage_info.get("symbol_coverage", {})
                    total_records = 0
                    date_starts = []
                    date_ends = []

                    for _symbol, symbol_info in symbol_coverage.items():
                        total_records += symbol_info.get("total_records", 0)

                        # 处理日期范围
                        covered_ranges = symbol_info.get("covered_ranges", [])
                        for range_info in covered_ranges:
                            if range_info.get("start_date"):
                                date_starts.append(range_info["start_date"])
                            if range_info.get("end_date"):
                                date_ends.append(range_info["end_date"])

                    stats.actual_records = total_records

                    if date_starts:
                        stats.date_range_start = min(date_starts)
                    if date_ends:
                        stats.date_range_end = max(date_ends)

                self.logger.debug(f"使用传统catalog服务获取股票统计: {stats.covered_symbols}个标的")

            # 获取预期数量（两种模式通用）
            stats.total_symbols = self._get_expected_stock_count()
            stats.total_expected_records = self._calculate_expected_records(
                DataType.STOCK,
                stats.total_symbols,
                stats.date_range_start,
                stats.date_range_end,
            )

            return stats

        except Exception as e:
            self.logger.error(f"构建股票统计失败: {e}", exc_info=True)
            return DataTypeStatistics(data_type=DataType.STOCK)

    def _build_fund_statistics(self) -> FundDataStatistics:
        """构建资金数据统计"""
        fund_stats = FundDataStatistics()

        # 使用统一的基金数据类型
        try:
            fund_data_stats = self._build_single_fund_type_statistics(DataType.FUND_DATA)
            fund_stats.fund_data = fund_data_stats
        except Exception as e:
            self.logger.error(f"构建基金数据统计失败: {e}", exc_info=True)
            fund_stats.fund_data = DataTypeStatistics(data_type=DataType.FUND_DATA)

        return fund_stats

    def _build_single_fund_type_statistics(self, data_type: DataType) -> DataTypeStatistics:
        """构建单个资金类型统计

        Phase 4迁移：支持统一数据访问服务和传统catalog服务
        """
        stats = DataTypeStatistics(data_type=data_type)

        try:
            if self._migration_mode == "unified" and self.unified_data_service:
                # 使用统一数据访问服务
                storage_key = unified_data_type_manager.get_storage_key(data_type)
                coverage_info = self.unified_data_service.get_data_coverage(storage_key)

                stats.covered_symbols = coverage_info.total_symbols
                stats.actual_records = sum(
                    symbol_info.get("file_count", 0)
                    for symbol_info in coverage_info.symbol_coverage.values()
                )
                stats.total_file_size = coverage_info.total_size
                stats.date_range_start = coverage_info.date_range_start
                stats.date_range_end = coverage_info.date_range_end

                self.logger.debug(
                    f"使用统一数据服务获取{data_type.value}统计: {stats.covered_symbols}个标的"
                )

            else:
                # 兼容模式：使用传统catalog服务
                catalog_string = unified_data_type_manager.get_catalog_string(data_type)
                entries = self.catalog_service.get_entries_by_data_type(catalog_string)

                if entries:
                    symbols = set()
                    total_records = 0
                    total_size = 0
                    date_starts = []
                    date_ends = []

                    for entry in entries:
                        symbols.add(entry.symbol)
                        total_records += entry.records or 0
                        total_size += entry.file_size or 0
                        if entry.date_start:
                            date_starts.append(entry.date_start)
                        if entry.date_end:
                            date_ends.append(entry.date_end)

                    stats.covered_symbols = len(symbols)
                    stats.actual_records = total_records
                    stats.total_file_size = total_size

                    if date_starts:
                        stats.date_range_start = min(date_starts)
                    if date_ends:
                        stats.date_range_end = max(date_ends)

                self.logger.debug(
                    f"使用传统catalog服务获取{data_type.value}统计: {stats.covered_symbols}个标的"
                )

            # 获取预期数量（两种模式通用）
            stats.total_symbols = self._get_expected_fund_count(data_type)
            stats.total_expected_records = self._calculate_expected_records(
                data_type, stats.total_symbols, stats.date_range_start, stats.date_range_end
            )

        except Exception as e:
            self.logger.error(f"构建{data_type.value}统计失败: {e}", exc_info=True)

        return stats

    def _build_index_statistics(self) -> DataTypeStatistics:
        """构建指数数据统计

        Phase 4迁移：支持统一数据访问服务和传统catalog服务
        """
        try:
            stats = DataTypeStatistics(data_type=DataType.INDEX_DAILY)

            if self._migration_mode == "unified" and self.unified_data_service:
                # 使用统一数据访问服务
                storage_key = unified_data_type_manager.get_storage_key(DataType.INDEX_DAILY)
                coverage_info = self.unified_data_service.get_data_coverage(storage_key)

                stats.covered_symbols = coverage_info.total_symbols
                stats.actual_records = sum(
                    symbol_info.get("file_count", 0)
                    for symbol_info in coverage_info.symbol_coverage.values()
                )
                stats.total_file_size = coverage_info.total_size
                stats.date_range_start = coverage_info.date_range_start
                stats.date_range_end = coverage_info.date_range_end

                self.logger.debug(f"使用统一数据服务获取指数统计: {stats.covered_symbols}个标的")

            else:
                # 兼容模式：使用传统catalog服务
                catalog_string = unified_data_type_manager.get_catalog_string(DataType.INDEX_DAILY)
                coverage_info = self.catalog_service.get_data_type_coverage(
                    catalog_string, start_date=None, end_date=None
                )

                if coverage_info:
                    # coverage_info是字典格式，包含symbol_coverage字段
                    stats.covered_symbols = coverage_info.get("symbols_count", 0)
                    stats.total_file_size = (
                        coverage_info.get("total_size_mb", 0) * 1024 * 1024
                    )  # 转换为字节

                    # 从symbol_coverage中统计记录数和日期范围
                    symbol_coverage = coverage_info.get("symbol_coverage", {})
                    total_records = 0
                    date_starts = []
                    date_ends = []

                    for _symbol, symbol_info in symbol_coverage.items():
                        total_records += symbol_info.get("total_records", 0)

                        # 处理日期范围
                        covered_ranges = symbol_info.get("covered_ranges", [])
                        for range_info in covered_ranges:
                            if range_info.get("start_date"):
                                date_starts.append(range_info["start_date"])
                            if range_info.get("end_date"):
                                date_ends.append(range_info["end_date"])

                    stats.actual_records = total_records

                    if date_starts:
                        stats.date_range_start = min(date_starts)
                    if date_ends:
                        stats.date_range_end = max(date_ends)

                self.logger.debug(f"使用传统catalog服务获取指数统计: {stats.covered_symbols}个标的")

            # 获取预期数量（两种模式通用）
            stats.total_symbols = self._get_expected_index_count()
            stats.total_expected_records = self._calculate_expected_records(
                DataType.INDEX_DAILY,
                stats.total_symbols,
                stats.date_range_start,
                stats.date_range_end,
            )

            return stats

        except Exception as e:
            self.logger.error(f"构建指数统计失败: {e}", exc_info=True)
            return DataTypeStatistics(data_type=DataType.INDEX_DAILY)

        except Exception as e:
            self.logger.error(f"构建指数统计失败: {e}", exc_info=True)
            return DataTypeStatistics(data_type=DataType.INDEX_DAILY)

    def _get_gap_analysis_summary(
        self, data_types: list[DataType] | None = None
    ) -> GapAnalysisResult | None:
        """获取Gap分析汇总

        Args:
            data_types: 数据类型列表，None时使用默认类型
        """
        try:
            # 如果未指定数据类型，使用默认的服务层支持类型
            if data_types is None:
                # 使用统一数据类型管理器获取主要数据类型
                primary_types = unified_data_type_manager.get_primary_types()
                # 过滤出当前支持的数据类型
                data_types = [
                    dt
                    for dt in primary_types
                    if dt in [DataType.STOCK, DataType.FUND_DATA, DataType.INDEX_DAILY]
                ]

            self.logger.info(f"Gap分析数据类型: {[t.value for t in data_types]}")

            # 直接调用批量分析方法
            results = self.gap_analysis_service.analyze_all_data_types(
                data_types=data_types, use_full_market=True, force_refresh=False
            )

            # analyze_all_data_types返回Dict[str, GapAnalysisResult]
            # 这里需要合并多个结果或选择主要结果
            if results and len(results) > 0:
                # 返回第一个结果作为汇总，或者可以实现更复杂的合并逻辑
                return list(results.values())[0]
            else:
                return None

        except AttributeError as e:
            self.logger.error(f"Gap分析服务方法不存在: {e}", exc_info=True)
            return None
        except Exception as e:
            self.logger.error(f"获取Gap分析汇总失败: {e}", exc_info=True)
            return None

    def _build_detailed_coverage(self) -> dict[DataType, list[DataCoverageInfo]]:
        """构建详细覆盖信息"""
        detailed_coverage = {}

        # 使用统一数据类型管理器获取支持的数据类型
        primary_types = unified_data_type_manager.get_primary_types()
        all_data_types = [
            dt
            for dt in primary_types
            if dt in [DataType.STOCK, DataType.FUND_DATA, DataType.INDEX_DAILY]
        ]

        for data_type in all_data_types:
            try:
                coverage_list = []
                catalog_string = unified_data_type_manager.get_catalog_string(data_type)
                coverage_data = self.catalog_service.get_data_type_coverage(
                    catalog_string, start_date=None, end_date=None
                )

                # coverage_data是字典格式，包含symbol_coverage字段
                if coverage_data and "symbol_coverage" in coverage_data:
                    symbol_coverage = coverage_data["symbol_coverage"]

                    for symbol, symbol_info in symbol_coverage.items():
                        # 从covered_ranges中提取信息
                        covered_ranges = symbol_info.get("covered_ranges", [])

                        # 如果有多个范围，为每个范围创建一个条目
                        if covered_ranges:
                            for range_info in covered_ranges:
                                coverage_info = DataCoverageInfo(
                                    data_type=data_type,
                                    symbol=symbol,
                                    date_start=range_info.get("start_date"),
                                    date_end=range_info.get("end_date"),
                                    record_count=range_info.get("record_count", 0),
                                    file_size=range_info.get("file_size", 0),
                                    last_updated=range_info.get("last_updated"),
                                    status=self._determine_coverage_status_from_dict(range_info),
                                )
                                coverage_list.append(coverage_info)
                        else:
                            # 如果没有范围信息，创建一个基本条目
                            coverage_info = DataCoverageInfo(
                                data_type=data_type,
                                symbol=symbol,
                                record_count=symbol_info.get("total_records", 0),
                                file_size=symbol_info.get("file_size_mb", 0) * 1024 * 1024,
                                status=DataStatusLevel.NORMAL,
                            )
                            coverage_list.append(coverage_info)

                detailed_coverage[data_type] = coverage_list

            except Exception as e:
                self.logger.error(f"构建{data_type}详细覆盖失败: {e}", exc_info=True)
                detailed_coverage[data_type] = []

        return detailed_coverage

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

    def clear_cache(self, cache_key_pattern: str | None = None) -> None:
        """清空缓存

        Args:
            cache_key_pattern: 缓存键模式，None时清空所有缓存
        """
        try:
            if cache_key_pattern is None:
                cleared_count = len(self._cache)
                self._cache.clear()
                self._cache_metadata.clear()
                self._cache_hit_count = 0
                self._cache_miss_count = 0
                self.logger.info(f"UI数据服务缓存已全部清空，清理了{cleared_count}个缓存项")
            else:
                # 按模式清理缓存
                keys_to_remove = [key for key in self._cache.keys() if cache_key_pattern in key]
                for key in keys_to_remove:
                    del self._cache[key]
                    if key in self._cache_metadata:
                        del self._cache_metadata[key]
                self.logger.info(f"按模式'{cache_key_pattern}'清理了{len(keys_to_remove)}个缓存项")
        except Exception as e:
            self.logger.error(f"清空缓存失败: {e}", exc_info=True)

    def get_cache_info(self) -> dict[str, Any]:
        """获取详细缓存信息"""
        try:
            cache_info = {
                "cache_count": len(self._cache),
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

            # 移除匹配的缓存项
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
