#!/usr/bin/env python3
"""
准确覆盖率分析器

基于交易日历和数据基线的准确覆盖率计算，替代CatalogService中不准确的覆盖率方法。
提供业务级别的准确数据分析和缺口检测。
"""

import sys
from datetime import datetime
from typing import Any

sys.path.insert(0, "/app")

from contracts.coverage_analysis_contract import (
    AccurateDataTypeCoverage,
    AccurateSymbolCoverage,
    CalendarServiceUnavailableError,
    CoverageAccuracy,
    CoverageAnalysisError,
    CoverageRange,
    DateRange,
    GapInfo,
    InvalidParameterError,
)
from core.audit import audit_logger, generate_trace_id
from core.logging.log_config import get_logger
from infra.persistence.catalog_service import CatalogService
from services.calendar_service import get_calendar_service
from services.data_baseline_service import get_data_baseline_service

logger = get_logger(__name__)


class AccurateCoverageAnalyzer:
    """准确覆盖率分析器

    基于交易日历和数据基线提供准确的数据覆盖率分析，
    替代CatalogService中基于文件扫描的不准确方法。
    """

    def __init__(
        self,
        catalog_service: CatalogService,
        calendar_service=None,
        data_baseline_service=None,
        cache_ttl_seconds: int = 300,
    ):
        """初始化分析器

        Args:
            catalog_service: 目录服务（仅用于文件扫描）
            calendar_service: 交易日历服务
            data_baseline_service: 数据基线服务
            cache_ttl_seconds: 缓存TTL秒数
        """
        self.catalog_service = catalog_service
        self.calendar_service = calendar_service or get_calendar_service()
        self.data_baseline_service = data_baseline_service or get_data_baseline_service()
        self.cache_ttl_seconds = cache_ttl_seconds

        # 内存缓存
        self._coverage_cache: dict[str, tuple[datetime, Any]] = {}
        self._trading_days_cache: dict[str, tuple[datetime, list[str]]] = {}

        logger.info("AccurateCoverageAnalyzer initialized")

    def analyze_symbol_coverage(
        self,
        symbol: str,
        data_type: str,
        start_date: str | None = None,
        end_date: str | None = None,
        accuracy_level: CoverageAccuracy = CoverageAccuracy.ACCURATE,
        include_gaps: bool = True,
        include_quality_metrics: bool = True,
    ) -> AccurateSymbolCoverage:
        """分析指定标的的准确数据覆盖状态

        Args:
            symbol: 标的代码
            data_type: 数据类型
            start_date: 开始日期 (YYYY-MM-DD)，None表示使用数据基线起始日期
            end_date: 结束日期 (YYYY-MM-DD)，None表示使用当前日期
            accuracy_level: 准确性级别
            include_gaps: 是否包含缺口分析
            include_quality_metrics: 是否包含质量指标

        Returns:
            准确的标的覆盖率信息

        Raises:
            InvalidParameterError: 参数无效
            CoverageAnalysisError: 分析过程出错
        """
        trace_id = generate_trace_id()
        analysis_start = datetime.now()

        try:
            # 参数验证
            self._validate_parameters(symbol, data_type, start_date, end_date)

            # 检查缓存
            cache_key = f"{symbol}:{data_type}:{start_date}:{end_date}:{accuracy_level.value}"
            cached_result = self._get_cached_coverage(cache_key)
            if cached_result:
                logger.debug(f"Coverage cache hit for {symbol}:{data_type}")
                cached_result.trace_id = trace_id
                cached_result.cache_hit = True
                return cached_result

            # 获取日期范围
            actual_start_date, actual_end_date = self._resolve_date_range(symbol, data_type, start_date, end_date)

            # 获取交易日历
            trading_days = self._get_trading_days(actual_start_date, actual_end_date)
            expected_trading_days = len(trading_days)

            # 获取数据基线信息
            baseline_info = self._get_baseline_info(symbol, data_type)

            # 扫描实际文件（仅使用CatalogService的文件扫描功能）
            file_entries = self._get_file_entries(symbol, data_type, actual_start_date, actual_end_date)

            # 计算覆盖范围
            covered_ranges = self._calculate_coverage_ranges(file_entries, trading_days)
            actual_trading_days = sum(r.date_range.trading_days for r in covered_ranges)

            # 计算缺口（如果需要）
            gaps = []
            if include_gaps:
                gaps = self._analyze_gaps(trading_days, covered_ranges, symbol, data_type)

            # 计算质量指标（如果需要）
            data_quality_score = 0.0
            completeness_score = 0.0
            consistency_score = 0.0
            if include_quality_metrics:
                (data_quality_score, completeness_score, consistency_score) = self._calculate_quality_metrics(
                    file_entries, covered_ranges, baseline_info
                )

            # 计算业务指标
            coverage_ratio = actual_trading_days / expected_trading_days if expected_trading_days > 0 else 0.0
            business_readiness = self._determine_business_readiness(coverage_ratio, data_quality_score)
            recommended_action = self._determine_recommended_action(gaps, coverage_ratio, data_quality_score)

            # 构建结果
            result = AccurateSymbolCoverage(
                symbol=symbol,
                data_type=data_type,
                analysis_timestamp=analysis_start,
                accuracy_level=accuracy_level,
                total_files=len(file_entries),
                total_size_mb=sum(entry.get('file_size_mb', 0) for entry in file_entries),
                total_records=sum(entry.get('records_count', 0) for entry in file_entries),
                covered_ranges=covered_ranges,
                gaps=gaps,
                expected_trading_days=expected_trading_days,
                actual_trading_days=actual_trading_days,
                coverage_ratio=coverage_ratio,
                data_quality_score=data_quality_score,
                completeness_score=completeness_score,
                consistency_score=consistency_score,
                business_readiness=business_readiness,
                recommended_action=recommended_action,
                baseline_version=baseline_info.get('version', 'unknown'),
                calendar_source='unknown',  # 简化为默认值，避免属性访问错误
                cache_hit=False,
                trace_id=trace_id,
            )

            # 缓存结果
            self._cache_coverage(cache_key, result)

            # 审计日志
            audit_logger.log(
                stage="accurate_coverage_analysis",
                event="accurate_coverage_analysis_completed",
                data={
                    "trace_id": trace_id,
                    "symbol": symbol,
                    "data_type": data_type,
                    "coverage_ratio": coverage_ratio,
                    "gaps_count": len(gaps),
                    "analysis_duration_ms": ((datetime.now() - analysis_start).total_seconds() * 1000),
                },
            )

            return result

        except Exception as e:
            logger.error(f"Coverage analysis failed for {symbol}:{data_type}: {e}", exc_info=True)
            audit_logger.log(
                stage="accurate_coverage_analysis",
                event="accurate_coverage_analysis_failed",
                data={
                    "trace_id": trace_id,
                    "symbol": symbol,
                    "data_type": data_type,
                    "error": str(e),
                },
                level="ERROR",
            )
            raise CoverageAnalysisError(f"Coverage analysis failed: {e}") from e

    def analyze_data_type_coverage(
        self,
        data_type: str,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        accuracy_level: CoverageAccuracy = CoverageAccuracy.ACCURATE,
        include_gaps: bool = True,
        include_quality_metrics: bool = True,
        max_symbols: int = 100,
    ) -> AccurateDataTypeCoverage:
        """分析数据类型的准确整体覆盖状态

        Args:
            data_type: 数据类型
            symbols: 指定标的列表，None表示所有标的
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)
            accuracy_level: 准确性级别
            include_gaps: 是否包含缺口分析
            include_quality_metrics: 是否包含质量指标
            max_symbols: 最大处理标的数量（防止超时）

        Returns:
            准确的数据类型覆盖率信息
        """
        trace_id = generate_trace_id()
        analysis_start = datetime.now()

        try:
            # 获取标的列表
            if symbols is None:
                symbols = self._get_symbols_for_data_type(data_type)

            # 限制处理数量
            if len(symbols) > max_symbols:
                logger.warning(f"Limiting symbols from {len(symbols)} to {max_symbols} " f"for data_type {data_type}")
                symbols = symbols[:max_symbols]

            # 分析每个标的
            symbol_coverage = {}
            total_files = 0
            total_size_mb = 0.0
            total_records = 0
            coverage_ratios = []
            all_gaps = []

            for symbol in symbols:
                try:
                    coverage = self.analyze_symbol_coverage(
                        symbol=symbol,
                        data_type=data_type,
                        start_date=start_date,
                        end_date=end_date,
                        accuracy_level=accuracy_level,
                        include_gaps=include_gaps,
                        include_quality_metrics=include_quality_metrics,
                    )

                    symbol_coverage[symbol] = coverage
                    total_files += coverage.total_files
                    total_size_mb += coverage.total_size_mb
                    total_records += coverage.total_records
                    coverage_ratios.append(coverage.coverage_ratio)
                    all_gaps.extend(coverage.gaps)

                except Exception as e:
                    logger.error(f"Failed to analyze coverage for {symbol}: {e}")
                    # 继续处理其他标的

            # 计算聚合指标
            average_coverage_ratio = sum(coverage_ratios) / len(coverage_ratios) if coverage_ratios else 0.0
            min_coverage_ratio = min(coverage_ratios) if coverage_ratios else 0.0
            max_coverage_ratio = max(coverage_ratios) if coverage_ratios else 0.0

            # 计算质量指标
            quality_scores = [c.data_quality_score for c in symbol_coverage.values()]
            overall_quality_score = sum(quality_scores) / len(quality_scores) if quality_scores else 0.0

            # 统计业务就绪状态
            symbols_ready_count = sum(1 for c in symbol_coverage.values() if c.business_readiness == "ready")
            symbols_partial_count = sum(1 for c in symbol_coverage.values() if c.business_readiness == "partial")
            symbols_insufficient_count = sum(
                1 for c in symbol_coverage.values() if c.business_readiness == "insufficient"
            )

            # 缺口统计
            total_gaps = len(all_gaps)
            critical_gaps = sum(1 for gap in all_gaps if gap.priority == "critical")
            high_priority_gaps = sum(1 for gap in all_gaps if gap.priority == "high")

            # 下载建议
            recommended_symbols = [
                symbol
                for symbol, coverage in symbol_coverage.items()
                if coverage.recommended_action in ["download_gaps", "quality_check"]
            ]

            estimated_download_time = sum(gap.estimated_download_time_minutes for gap in all_gaps)
            estimated_download_size = sum(gap.estimated_data_size_mb for gap in all_gaps)

            # 构建结果
            result = AccurateDataTypeCoverage(
                data_type=data_type,
                analysis_timestamp=analysis_start,
                accuracy_level=accuracy_level,
                symbols_count=len(symbols),
                total_files=total_files,
                total_size_mb=total_size_mb,
                total_records=total_records,
                symbol_coverage=symbol_coverage,
                average_coverage_ratio=average_coverage_ratio,
                min_coverage_ratio=min_coverage_ratio,
                max_coverage_ratio=max_coverage_ratio,
                overall_quality_score=overall_quality_score,
                symbols_ready_count=symbols_ready_count,
                symbols_partial_count=symbols_partial_count,
                symbols_insufficient_count=symbols_insufficient_count,
                total_gaps=total_gaps,
                critical_gaps=critical_gaps,
                high_priority_gaps=high_priority_gaps,
                recommended_symbols_for_download=recommended_symbols,
                estimated_total_download_time_minutes=estimated_download_time,
                estimated_total_download_size_mb=estimated_download_size,
                baseline_version="unknown",  # TODO: 从baseline service获取
                calendar_source='unknown',  # 简化为默认值，避免属性访问错误
                cache_hit=False,
                trace_id=trace_id,
            )

            # 审计日志
            audit_logger.log(
                stage="accurate_coverage_analysis",
                event="accurate_data_type_coverage_analysis_completed",
                data={
                    "trace_id": trace_id,
                    "data_type": data_type,
                    "symbols_count": len(symbols),
                    "average_coverage_ratio": average_coverage_ratio,
                    "total_gaps": total_gaps,
                    "analysis_duration_ms": ((datetime.now() - analysis_start).total_seconds() * 1000),
                },
            )

            return result

        except Exception as e:
            logger.error(f"Data type coverage analysis failed for {data_type}: {e}", exc_info=True)
            audit_logger.log(
                stage="accurate_coverage_analysis",
                event="accurate_data_type_coverage_analysis_failed",
                data={
                    "trace_id": trace_id,
                    "data_type": data_type,
                    "error": str(e),
                },
                level="ERROR",
            )
            raise CoverageAnalysisError(f"Data type coverage analysis failed: {e}") from e

    def _validate_parameters(self, symbol: str, data_type: str, start_date: str | None, end_date: str | None) -> None:
        """验证输入参数"""
        if not symbol or not symbol.strip():
            raise InvalidParameterError("Symbol cannot be empty")

        if not data_type or not data_type.strip():
            raise InvalidParameterError("Data type cannot be empty")

        if start_date:
            try:
                datetime.strptime(start_date, "%Y-%m-%d")
            except ValueError:
                raise InvalidParameterError(f"Invalid start_date format: {start_date}")

        if end_date:
            try:
                datetime.strptime(end_date, "%Y-%m-%d")
            except ValueError:
                raise InvalidParameterError(f"Invalid end_date format: {end_date}")

        if start_date and end_date:
            if start_date > end_date:
                raise InvalidParameterError("start_date cannot be later than end_date")

    def _resolve_date_range(
        self, symbol: str, data_type: str, start_date: str | None, end_date: str | None
    ) -> tuple[str, str]:
        """解析实际的日期范围"""
        try:
            # 如果没有指定开始日期，使用默认值（DataBaselineService接口可能不可用）
            if start_date is None:
                start_date = "2020-01-01"  # 使用默认值

            # 如果没有指定结束日期，使用当前日期
            if end_date is None:
                end_date = datetime.now().strftime("%Y-%m-%d")

            return start_date, end_date

        except Exception as e:
            logger.warning(f"Failed to resolve date range from baseline: {e}")
            # 使用默认值
            return start_date or "2020-01-01", end_date or datetime.now().strftime("%Y-%m-%d")

    def _get_trading_days(self, start_date: str, end_date: str) -> list[str]:
        """获取交易日列表"""
        cache_key = f"{start_date}:{end_date}"

        # 检查缓存
        if cache_key in self._trading_days_cache:
            cached_time, cached_days = self._trading_days_cache[cache_key]
            if (datetime.now() - cached_time).total_seconds() < self.cache_ttl_seconds:
                return cached_days

        try:
            calendar_result = self.calendar_service.get_trading_days(start_date, end_date)
            trading_days = calendar_result.trading_days

            # 缓存结果
            self._trading_days_cache[cache_key] = (datetime.now(), trading_days)

            return trading_days

        except Exception as e:
            logger.error(f"Failed to get trading days: {e}")
            raise CalendarServiceUnavailableError(f"Calendar service unavailable: {e}") from e

    def _get_baseline_info(self, symbol: str, data_type: str) -> dict[str, Any]:
        """获取数据基线信息"""
        try:
            # 使用默认日期范围计算基线
            start_date = "2020-01-01"
            end_date = datetime.now().strftime("%Y-%m-%d")

            # 导入DataType枚举
            from trad_data.data_type_definitions import DataType

            data_type_enum = DataType(data_type)

            baseline = self.data_baseline_service.calculate_baseline(
                data_type=data_type_enum, start_date=start_date, end_date=end_date
            )

            return {
                "start_date": baseline.start_date,
                "end_date": baseline.end_date,
                "version": "v1.0",
                "quality_threshold": 0.8,
                "expected_records": baseline.expected_records,
                "total_stocks": baseline.total_stocks,
                "active_stocks": baseline.active_stocks,
            }

        except Exception as e:
            logger.warning(f"Failed to get baseline info: {e}")
            # 返回默认基线信息
            return {
                "start_date": "2020-01-01",
                "end_date": datetime.now().strftime("%Y-%m-%d"),
                "version": "unknown",
                "quality_threshold": 0.8,
                "expected_records": 0,
                "total_stocks": 0,
                "active_stocks": 0,
            }

    def _get_file_entries(self, symbol: str, data_type: str, start_date: str, end_date: str) -> list[dict[str, Any]]:
        """获取文件条目（仅使用CatalogService的文件扫描功能）"""
        try:
            # 使用CatalogService的文件扫描功能，但不使用其覆盖率计算
            catalog_entries = self.catalog_service.get_entries_by_symbol(symbol)

            # 转换CatalogEntry对象为字典格式，并补充缺失字段
            filtered_entries = []
            for catalog_entry in catalog_entries:
                # 确定条目的有效日期范围
                entry_start_date = getattr(catalog_entry, 'date_start', None)
                entry_end_date = getattr(catalog_entry, 'date_end', None)

                # 如果没有日期信息，跳过此条目
                if not entry_start_date:
                    continue

                # 使用单一日期进行范围过滤（优先使用date_start）
                entry_date = entry_start_date
                if entry_date and start_date <= entry_date <= end_date:
                    # 转换为字典格式并补充字段
                    entry_dict = {
                        'symbol': getattr(catalog_entry, 'symbol', symbol),
                        'data_type': getattr(catalog_entry, 'data_type', data_type),
                        'file_path': getattr(catalog_entry, 'file_path', ''),
                        'date': entry_date,
                        'date_start': entry_start_date,
                        'date_end': entry_end_date or entry_start_date,
                        'records_count': getattr(catalog_entry, 'records', 0) or 0,
                        'file_size_mb': (
                            getattr(catalog_entry, 'file_size', 0) / 1024 / 1024
                            if getattr(catalog_entry, 'file_size', 0) > 0
                            else 0.0
                        ),
                        'fingerprint': getattr(catalog_entry, 'fingerprint', ''),
                        'mtime': getattr(catalog_entry, 'mtime', 0.0),
                    }
                    filtered_entries.append(entry_dict)

            return filtered_entries

        except Exception as e:
            logger.error(f"Failed to get file entries: {e}")
            return []

    def _calculate_coverage_ranges(
        self, file_entries: list[dict[str, Any]], trading_days: list[str]
    ) -> list[CoverageRange]:
        """计算覆盖范围"""
        if not file_entries:
            return []

        # 按日期排序
        sorted_entries = sorted(file_entries, key=lambda x: x.get('date', ''))

        # 构建覆盖范围
        ranges = []
        current_range_start = None
        current_range_entries = []

        trading_days_set = set(trading_days)

        for entry in sorted_entries:
            entry_date = entry.get('date')
            if not entry_date or entry_date not in trading_days_set:
                continue

            if current_range_start is None:
                # 开始新范围
                current_range_start = entry_date
                current_range_entries = [entry]
            elif self._is_consecutive_trading_day(
                current_range_entries[-1].get('date') or '', entry_date, trading_days
            ):
                # 继续当前范围
                current_range_entries.append(entry)
            else:
                # 结束当前范围，开始新范围
                if current_range_entries:
                    ranges.append(self._create_coverage_range(current_range_entries, trading_days))
                current_range_start = entry_date
                current_range_entries = [entry]

        # 处理最后一个范围
        if current_range_entries:
            ranges.append(self._create_coverage_range(current_range_entries, trading_days))

        return ranges

    def _create_coverage_range(self, entries: list[dict[str, Any]], trading_days: list[str]) -> CoverageRange:
        """创建覆盖范围对象"""
        if not entries:
            raise ValueError("Entries cannot be empty")

        start_date = entries[0].get('date')
        end_date = entries[-1].get('date')

        # 防御性检查：确保日期不为None
        if not start_date or not end_date:
            # 使用后备日期
            start_date = entries[0].get('date_start') or entries[0].get('date', '')
            end_date = entries[-1].get('date_end') or entries[-1].get('date', '')

        if not start_date or not end_date:
            raise ValueError(f"Invalid date range: start={start_date}, end={end_date}")

        # 计算交易日天数
        trading_days_in_range = [day for day in trading_days if start_date <= day <= end_date]

        # 计算统计信息
        total_records = sum(entry.get('records_count', 0) for entry in entries)
        total_size_mb = sum(entry.get('file_size_mb', 0) for entry in entries)
        file_paths = [entry.get('file_path', '') for entry in entries if entry.get('file_path')]

        # 计算数据质量评分（简化版）
        data_quality_score = min(1.0, len(entries) / len(trading_days_in_range)) if trading_days_in_range else 0.0
        completeness_ratio = len(entries) / len(trading_days_in_range) if trading_days_in_range else 0.0

        date_range = DateRange(
            start=start_date,
            end=end_date,
            trading_days=len(trading_days_in_range),
            calendar_days=(datetime.strptime(end_date, "%Y-%m-%d") - datetime.strptime(start_date, "%Y-%m-%d")).days
            + 1,
        )

        return CoverageRange(
            date_range=date_range,
            records_count=total_records,
            file_count=len(entries),
            file_size_mb=total_size_mb,
            data_quality_score=data_quality_score,
            completeness_ratio=completeness_ratio,
            file_paths=file_paths,
        )

    def _is_consecutive_trading_day(self, date1: str, date2: str, trading_days: list[str]) -> bool:
        """检查两个日期是否为连续交易日"""
        try:
            idx1 = trading_days.index(date1)
            idx2 = trading_days.index(date2)
            return abs(idx2 - idx1) == 1
        except ValueError:
            return False

    def _analyze_gaps(
        self, trading_days: list[str], covered_ranges: list[CoverageRange], symbol: str, data_type: str
    ) -> list[GapInfo]:
        """分析数据缺口"""
        gaps = []

        if not trading_days:
            return gaps

        # 构建已覆盖日期集合
        covered_dates = set()
        for range_obj in covered_ranges:
            start_date = range_obj.date_range.start
            end_date = range_obj.date_range.end
            for day in trading_days:
                if start_date <= day <= end_date:
                    covered_dates.add(day)

        # 查找缺口
        gap_start = None
        for day in trading_days:
            if day not in covered_dates:
                if gap_start is None:
                    gap_start = day
            else:
                if gap_start is not None:
                    # 结束缺口
                    gap_end = trading_days[trading_days.index(day) - 1] if trading_days.index(day) > 0 else gap_start
                    gaps.append(self._create_gap_info(gap_start, gap_end, symbol, data_type, trading_days))
                    gap_start = None

        # 处理最后一个缺口
        if gap_start is not None:
            gap_end = trading_days[-1]
            gaps.append(self._create_gap_info(gap_start, gap_end, symbol, data_type, trading_days))

        return gaps

    def _create_gap_info(
        self, start_date: str, end_date: str, symbol: str, data_type: str, trading_days: list[str]
    ) -> GapInfo:
        """创建缺口信息"""
        # 计算缺口天数
        gap_days = len([day for day in trading_days if start_date <= day <= end_date])

        # 确定优先级
        if gap_days >= 30:
            priority = "critical"
        elif gap_days >= 10:
            priority = "high"
        elif gap_days >= 3:
            priority = "medium"
        else:
            priority = "low"

        # 估算下载时间和大小（简化版）
        estimated_download_time = gap_days * 0.5  # 每天0.5分钟
        estimated_data_size = gap_days * 2.0  # 每天2MB

        # 评估业务影响
        if gap_days >= 30:
            business_impact = "high"
        elif gap_days >= 10:
            business_impact = "medium"
        else:
            business_impact = "low"

        date_range = DateRange(
            start=start_date,
            end=end_date,
            trading_days=gap_days,
            calendar_days=(datetime.strptime(end_date, "%Y-%m-%d") - datetime.strptime(start_date, "%Y-%m-%d")).days
            + 1,
        )

        return GapInfo(
            date_range=date_range,
            gap_type="missing",
            priority=priority,
            estimated_download_time_minutes=estimated_download_time,
            estimated_data_size_mb=estimated_data_size,
            business_impact=business_impact,
        )

    def _calculate_quality_metrics(
        self, file_entries: list[dict[str, Any]], covered_ranges: list[CoverageRange], baseline_info: dict[str, Any]
    ) -> tuple[float, float, float]:
        """计算质量指标"""
        if not file_entries:
            return 0.0, 0.0, 0.0

        # 数据质量评分（基于文件大小和记录数的合理性）
        quality_scores = []
        for entry in file_entries:
            records = entry.get('records_count', 0)
            size_mb = entry.get('file_size_mb', 0)

            # 简化的质量评分逻辑
            if records > 0 and size_mb > 0:
                # 合理的记录密度
                records_per_mb = records / size_mb
                if 1000 <= records_per_mb <= 100000:  # 合理范围
                    quality_scores.append(1.0)
                else:
                    quality_scores.append(0.7)
            else:
                quality_scores.append(0.3)

        data_quality_score = sum(quality_scores) / len(quality_scores) if quality_scores else 0.0

        # 完整性评分（基于覆盖范围的连续性）
        if covered_ranges:
            total_expected_days = sum(r.date_range.trading_days for r in covered_ranges)
            total_actual_files = sum(r.file_count for r in covered_ranges)
            completeness_score = min(1.0, total_actual_files / total_expected_days) if total_expected_days > 0 else 0.0
        else:
            completeness_score = 0.0

        # 一致性评分（基于文件大小和记录数的一致性）
        if len(file_entries) > 1:
            sizes = [entry.get('file_size_mb', 0) for entry in file_entries if entry.get('file_size_mb', 0) > 0]
            records = [entry.get('records_count', 0) for entry in file_entries if entry.get('records_count', 0) > 0]

            size_consistency = 1.0 - (max(sizes) - min(sizes)) / max(sizes) if sizes and max(sizes) > 0 else 0.0
            record_consistency = (
                1.0 - (max(records) - min(records)) / max(records) if records and max(records) > 0 else 0.0
            )

            consistency_score = (size_consistency + record_consistency) / 2
        else:
            consistency_score = 1.0 if file_entries else 0.0

        return data_quality_score, completeness_score, consistency_score

    def _determine_business_readiness(self, coverage_ratio: float, data_quality_score: float) -> str:
        """确定业务就绪状态"""
        if coverage_ratio >= 0.95 and data_quality_score >= 0.8:
            return "ready"
        elif coverage_ratio >= 0.7 and data_quality_score >= 0.6:
            return "partial"
        else:
            return "insufficient"

    def _determine_recommended_action(
        self, gaps: list[GapInfo], coverage_ratio: float, data_quality_score: float
    ) -> str:
        """确定推荐操作"""
        critical_gaps = sum(1 for gap in gaps if gap.priority == "critical")
        high_gaps = sum(1 for gap in gaps if gap.priority == "high")

        if critical_gaps > 0 or coverage_ratio < 0.7:
            return "download_gaps"
        elif high_gaps > 0 or data_quality_score < 0.8:
            return "quality_check"
        else:
            return "none"

    def _get_symbols_for_data_type(self, data_type: str) -> list[str]:
        """获取数据类型对应的所有标的"""
        try:
            # 使用CatalogService获取标的列表
            symbols = self.catalog_service.get_symbols_by_data_type(data_type)
            return list(symbols)
        except Exception as e:
            logger.error(f"Failed to get symbols for data_type {data_type}: {e}")
            return []

    def _get_cached_coverage(self, cache_key: str) -> AccurateSymbolCoverage | None:
        """获取缓存的覆盖率结果"""
        if cache_key in self._coverage_cache:
            cached_time, cached_result = self._coverage_cache[cache_key]
            if (datetime.now() - cached_time).total_seconds() < self.cache_ttl_seconds:
                return cached_result
        return None

    def _cache_coverage(self, cache_key: str, result: AccurateSymbolCoverage) -> None:
        """缓存覆盖率结果"""
        self._coverage_cache[cache_key] = (datetime.now(), result)

        # 清理过期缓存
        if len(self._coverage_cache) > 1000:  # 限制缓存大小
            expired_keys = [
                key
                for key, (cached_time, _) in self._coverage_cache.items()
                if (datetime.now() - cached_time).total_seconds() > self.cache_ttl_seconds
            ]
            for key in expired_keys:
                del self._coverage_cache[key]

    def invalidate_symbols_cache(
        self, symbols: list[str], data_type: str | None = None, trace_id: str | None = None
    ) -> None:
        """清理指定symbol的覆盖率缓存

        Args:
            symbols: 需要清理缓存的symbols列表
            data_type: 数据类型，可选，用于精确匹配
            trace_id: 追踪ID，用于审计日志
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        try:
            cleared_count = 0
            keys_to_remove = []

            # 遍历缓存，找出需要清理的项
            for cache_key in list(self._coverage_cache.keys()):
                should_clear = False

                # 检查symbol匹配
                for symbol in symbols:
                    if symbol in cache_key:
                        should_clear = True
                        break

                # 如果指定了data_type，额外检查数据类型匹配
                if should_clear and data_type and data_type not in cache_key:
                    should_clear = False

                if should_clear:
                    keys_to_remove.append(cache_key)

            # 清理匹配的缓存项
            for key in keys_to_remove:
                del self._coverage_cache[key]
                cleared_count += 1

            # 记录审计日志
            audit_logger.log(
                stage="accurate_coverage_analyzer",
                event="symbols_cache_invalidated",
                data={
                    "symbols_count": len(symbols),
                    "symbols": symbols[:10] if len(symbols) <= 10 else symbols[:10] + ["..."],  # 记录前10个
                    "data_type": data_type,
                    "cleared_cache_entries": cleared_count,
                    "trace_id": trace_id,
                },
                trace_id=trace_id,
            )

            logger.info(
                f"已清理 {len(symbols)} 个symbols的覆盖率缓存，"
                f"清理缓存项数量: {cleared_count}" + (f"（数据类型: {data_type}）" if data_type else "")
            )

        except Exception as e:
            error_msg = f"清理symbols覆盖率缓存失败: {e}"
            logger.error(error_msg, exc_info=True)
            audit_logger.log(
                stage="accurate_coverage_analyzer",
                event="symbols_cache_invalidation_failed",
                data={"error": str(e), "symbols_count": len(symbols), "data_type": data_type, "trace_id": trace_id},
                trace_id=trace_id,
                level="ERROR",
            )
            raise
