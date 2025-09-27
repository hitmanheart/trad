#!/usr/bin/env python3

"""
CoverageFormatAdapter - 覆盖率格式适配器

提供新旧覆盖率格式之间的转换，确保向后兼容性。
将AccurateCoverageAnalyzer的结果转换为CatalogService的旧格式。

核心功能:
1. 新格式到旧格式的转换
2. 旧格式到新格式的转换  
3. 批量转换支持
4. 格式验证和错误处理
5. 性能优化和缓存

作者: AI Assistant
创建时间: 2024-01-XX
"""

import sys
from datetime import datetime
from typing import Any

# 添加 sys.path 配置
sys.path.insert(0, "/app")

from contracts.coverage_analysis_contract import (
    AccurateDataTypeCoverage,
    AccurateSymbolCoverage,
    CoverageAccuracy,
    CoverageRange,
    DateRange,
    GapInfo,
)
from core.audit import audit_logger, generate_trace_id
from core.exceptions import ValidationError


class CoverageFormatAdapter:
    """覆盖率格式适配器
    
    负责在新的准确覆盖率格式和旧的CatalogService格式之间进行转换。
    确保向后兼容性，同时提供升级路径。
    """
    
    def __init__(self):
        """初始化适配器"""
        self._conversion_cache = {}
        self._cache_max_size = 1000
        
    def accurate_to_legacy_symbol_coverage(
        self, 
        coverage: AccurateSymbolCoverage,
        trace_id: str | None = None
    ) -> dict[str, Any]:
        """将准确符号覆盖率转换为旧格式
        
        Args:
            coverage: 准确符号覆盖率对象
            trace_id: 追踪ID
            
        Returns:
            Dict[str, Any]: 兼容旧格式的字典
        """
        if trace_id is None:
            trace_id = generate_trace_id()
            
        # 从covered_ranges中获取日期范围
        start_date = None
        end_date = None
        if coverage.covered_ranges:
            # 获取最早和最晚的日期
            all_dates = []
            for range_info in coverage.covered_ranges:
                all_dates.append(range_info.date_range.start)
                all_dates.append(range_info.date_range.end)
            if all_dates:
                start_date = min(all_dates)
                end_date = max(all_dates)
        
        # 如果没有covered_ranges，使用默认值
        if start_date is None or end_date is None:
            start_date = "1900-01-01"
            end_date = "1900-01-01"
            
        # 检查缓存
        cache_key = f"symbol_{coverage.symbol}_{coverage.data_type}_{start_date}_{end_date}"
        if cache_key in self._conversion_cache:
            return self._conversion_cache[cache_key]
            
        try:
            # 转换覆盖范围
            covered_ranges = []
            for range_info in coverage.covered_ranges:
                covered_ranges.append({
                    "start_date": range_info.date_range.start,
                    "end_date": range_info.date_range.end,
                    "trading_days": range_info.date_range.trading_days,
                    "file_count": range_info.file_count,
                    "total_size_bytes": int(range_info.file_size_mb * 1024 * 1024),  # 转换为字节
                    "record_count": range_info.records_count,
                    # 旧格式兼容字段
                    "days": range_info.date_range.trading_days,
                    "files": range_info.file_count,
                    "size": int(range_info.file_size_mb * 1024 * 1024)
                })
            
            # 构建旧格式结果
            legacy_format = {
                # 基本信息
                "symbol": coverage.symbol,
                "data_type": coverage.data_type,
                "date_range": {
                    "start_date": start_date,
                    "end_date": end_date
                },
                
                # 覆盖范围
                "covered_ranges": covered_ranges,
                
                # 统计信息
                "total_files": coverage.total_files,
                "total_size_bytes": int(coverage.total_size_mb * 1024 * 1024),  # 转换为字节
                "total_records": coverage.total_records,
                "coverage_ratio": coverage.coverage_ratio,
                
                # 质量信息
                "quality_score": coverage.data_quality_score,
                "completeness_score": coverage.completeness_score,
                "consistency_score": coverage.consistency_score,
                
                # 业务状态
                "business_ready": coverage.business_readiness == "ready",
                "recommended_action": coverage.recommended_action,
                
                # 元数据
                "last_updated": coverage.analysis_timestamp.isoformat(),
                "analysis_timestamp": coverage.analysis_timestamp.isoformat(),
                "accuracy_level": coverage.accuracy_level.value,
                
                # 旧格式兼容字段
                "file_count": coverage.total_files,
                "record_count": coverage.total_records,
                "size_bytes": int(coverage.total_size_mb * 1024 * 1024),
                "coverage_percentage": coverage.coverage_ratio * 100,
                
                # 缺口信息
                "gaps": [self._convert_gap_to_legacy(gap) for gap in coverage.gaps],
                "gap_count": len(coverage.gaps),
                
                # 格式标识
                "_format_version": "legacy_compatible",
                "_source": "accurate_coverage_analyzer"
            }
            
            # 缓存结果
            self._cache_result(cache_key, legacy_format)
            
            audit_logger.log(
                stage="coverage_format_adapter",
                event="symbol_coverage_converted",
                data={
                    "symbol": coverage.symbol,
                    "data_type": coverage.data_type,
                    "total_files": coverage.total_files,
                    "coverage_ratio": coverage.coverage_ratio
                },
                trace_id=trace_id
            )
            
            return legacy_format
            
        except Exception as exc:
            audit_logger.log(
                stage="coverage_format_adapter",
                event="symbol_conversion_error",
                data={"error": str(exc), "symbol": coverage.symbol},
                trace_id=trace_id
            )
            raise ValidationError(f"符号覆盖率格式转换失败: {exc}") from exc
    
    def accurate_to_legacy_data_type_coverage(
        self,
        coverage: AccurateDataTypeCoverage,
        trace_id: str | None = None
    ) -> dict[str, Any]:
        """将准确数据类型覆盖率转换为旧格式
        
        Args:
            coverage: 准确数据类型覆盖率对象
            trace_id: 追踪ID
            
        Returns:
            Dict[str, Any]: 兼容旧格式的字典
        """
        if trace_id is None:
            trace_id = generate_trace_id()
            
        try:
            # 转换符号覆盖率
            symbols_coverage = {}
            for symbol_coverage in coverage.symbol_coverage.values():
                symbols_coverage[symbol_coverage.symbol] = self.accurate_to_legacy_symbol_coverage(
                    symbol_coverage, trace_id
                )
            
            # 从符号覆盖率中获取整体日期范围
            start_date = None
            end_date = None
            if symbols_coverage:
                all_dates = []
                for symbol_data in symbols_coverage.values():
                    if "date_range" in symbol_data:
                        all_dates.append(symbol_data["date_range"]["start_date"])
                        all_dates.append(symbol_data["date_range"]["end_date"])
                if all_dates:
                    start_date = min(all_dates)
                    end_date = max(all_dates)
            
            # 如果没有符号覆盖率，使用默认值
            if start_date is None or end_date is None:
                start_date = "1900-01-01"
                end_date = "1900-01-01"
            
            # 构建旧格式结果
            legacy_format = {
                # 基本信息
                "data_type": coverage.data_type,
                "analysis_period": {
                    "start_date": start_date,
                    "end_date": end_date
                },
                
                # 符号覆盖率
                "symbols": symbols_coverage,
                "symbols_count": len(symbols_coverage),
                
                # 统计信息
                "total_files": coverage.total_files,
                "total_size_bytes": int(coverage.total_size_mb * 1024 * 1024),  # 转换为字节
                "total_records": coverage.total_records,
                "average_coverage_ratio": coverage.average_coverage_ratio,
                
                # 质量信息
                "overall_quality_score": coverage.overall_quality_score,
                "business_ready_symbols": coverage.symbols_ready_count,
                "business_ready_ratio": (
                    coverage.symbols_ready_count / coverage.symbols_count 
                    if coverage.symbols_count > 0 else 0.0
                ),
                
                # 缺口统计
                "total_gaps": coverage.total_gaps,
                "critical_gaps": coverage.critical_gaps,
                "high_priority_gaps": coverage.high_priority_gaps,
                
                # 推荐操作
                "recommended_actions": coverage.recommended_actions,
                
                # 元数据
                "analysis_timestamp": coverage.analysis_timestamp,
                "accuracy_level": coverage.accuracy_level.value,
                
                # 旧格式兼容字段
                "file_count": coverage.total_files,
                "record_count": coverage.total_records,
                "size_bytes": coverage.total_size_bytes,
                "coverage_percentage": coverage.average_coverage_ratio * 100,
                
                # 格式标识
                "_format_version": "legacy_compatible",
                "_source": "accurate_coverage_analyzer"
            }
            
            audit_logger.log(
                stage="coverage_format_adapter",
                event="data_type_coverage_converted",
                data={
                    "data_type": coverage.data_type,
                    "symbols_count": len(symbols_coverage),
                    "total_files": coverage.total_files,
                    "average_coverage_ratio": coverage.average_coverage_ratio
                },
                trace_id=trace_id
            )
            
            return legacy_format
            
        except Exception as exc:
            audit_logger.log(
                stage="coverage_format_adapter",
                event="data_type_conversion_error",
                data={"error": str(exc), "data_type": coverage.data_type},
                trace_id=trace_id
            )
            raise ValidationError(f"数据类型覆盖率格式转换失败: {exc}") from exc
    
    def legacy_to_accurate_symbol_coverage(
        self,
        legacy_data: dict[str, Any],
        trace_id: str | None = None
    ) -> AccurateSymbolCoverage:
        """将旧格式转换为准确符号覆盖率
        
        Args:
            legacy_data: 旧格式数据字典
            trace_id: 追踪ID
            
        Returns:
            AccurateSymbolCoverage: 准确符号覆盖率对象
        """
        if trace_id is None:
            trace_id = generate_trace_id()
            
        try:
            # 验证必需字段
            required_fields = ["symbol", "data_type", "date_range"]
            for field in required_fields:
                if field not in legacy_data:
                    raise ValidationError(f"旧格式缺少必需字段: {field}")
            
            # 转换覆盖范围
            coverage_ranges = []
            for range_data in legacy_data.get("covered_ranges", []):
                coverage_ranges.append(CoverageRange(
                    start_date=range_data["start_date"],
                    end_date=range_data["end_date"],
                    trading_days=range_data.get("trading_days", range_data.get("days", 0)),
                    file_count=range_data.get("file_count", range_data.get("files", 0)),
                    total_size_bytes=range_data.get("total_size_bytes", range_data.get("size", 0)),
                    record_count=range_data.get("record_count", 0)
                ))
            
            # 转换缺口信息
            gaps = []
            for gap_data in legacy_data.get("gaps", []):
                gaps.append(GapInfo(
                    start_date=gap_data["start_date"],
                    end_date=gap_data["end_date"],
                    trading_days=gap_data.get("trading_days", gap_data.get("days", 0)),
                    priority=gap_data.get("priority", "normal"),
                    impact_score=gap_data.get("impact_score", 0.0),
                    recommended_action=gap_data.get("recommended_action", "download")
                ))
            
            # 构建准确覆盖率对象（移除QualityMetrics，直接使用字段）
            accurate_coverage = AccurateSymbolCoverage(
                symbol=legacy_data["symbol"],
                data_type=legacy_data["data_type"],
                analysis_period=DateRange(
                    start_date=legacy_data["date_range"]["start_date"],
                    end_date=legacy_data["date_range"]["end_date"]
                ),
                coverage_ranges=coverage_ranges,
                total_files=legacy_data.get("total_files", legacy_data.get("file_count", 0)),
                total_size_bytes=legacy_data.get(
                    "total_size_bytes", legacy_data.get("size_bytes", 0)
                ),
                total_records=legacy_data.get(
                    "total_records", legacy_data.get("record_count", 0)
                ),
                coverage_ratio=legacy_data.get(
                    "coverage_ratio", legacy_data.get("coverage_percentage", 0) / 100
                ),
                quality_metrics=quality_metrics,
                gaps=gaps,
                business_ready=legacy_data.get("business_ready", False),
                recommended_action=legacy_data.get("recommended_action", "analyze"),
                last_updated=legacy_data.get("last_updated", datetime.now().isoformat()),
                analysis_timestamp=legacy_data.get(
                    "analysis_timestamp", datetime.now().isoformat()
                ),
                accuracy_level=CoverageAccuracy(legacy_data.get("accuracy_level", "basic"))
            )
            
            audit_logger.log(
                stage="coverage_format_adapter",
                event="legacy_to_accurate_converted",
                data={
                    "symbol": accurate_coverage.symbol,
                    "data_type": accurate_coverage.data_type,
                    "total_files": accurate_coverage.total_files
                },
                trace_id=trace_id
            )
            
            return accurate_coverage
            
        except Exception as exc:
            audit_logger.log(
                stage="coverage_format_adapter",
                event="legacy_conversion_error",
                data={"error": str(exc)},
                trace_id=trace_id
            )
            raise ValidationError(f"旧格式转换失败: {exc}") from exc
    
    def _convert_gap_to_legacy(self, gap: GapInfo) -> dict[str, Any]:
        """将缺口信息转换为旧格式
        
        Args:
            gap: 缺口信息对象
            
        Returns:
            Dict[str, Any]: 旧格式缺口信息
        """
        return {
            "start_date": gap.date_range.start,
            "end_date": gap.date_range.end,
            "trading_days": gap.date_range.trading_days,
            "days": gap.date_range.trading_days,  # 兼容字段
            "priority": gap.priority,
            "impact_score": gap.estimated_download_time_minutes,  # 使用估计下载时间作为影响分数
            "recommended_action": "download"  # 默认推荐下载
        }
    
    def _cache_result(self, key: str, result: dict[str, Any]) -> None:
        """缓存转换结果
        
        Args:
            key: 缓存键
            result: 转换结果
        """
        # 简单的LRU缓存实现
        if len(self._conversion_cache) >= self._cache_max_size:
            # 移除最旧的条目
            oldest_key = next(iter(self._conversion_cache))
            del self._conversion_cache[oldest_key]
        
        self._conversion_cache[key] = result
    
    def clear_cache(self) -> None:
        """清空缓存"""
        self._conversion_cache.clear()
    
    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息
        
        Returns:
            Dict[str, Any]: 缓存统计信息
        """
        return {
            "cache_size": len(self._conversion_cache),
            "cache_max_size": self._cache_max_size,
            "cache_usage_ratio": len(self._conversion_cache) / self._cache_max_size
        }


# 全局实例
_coverage_format_adapter = None


def get_coverage_format_adapter() -> CoverageFormatAdapter:
    """获取覆盖率格式适配器实例
    
    Returns:
        CoverageFormatAdapter: 适配器实例
    """
    global _coverage_format_adapter
    if _coverage_format_adapter is None:
        _coverage_format_adapter = CoverageFormatAdapter()
    return _coverage_format_adapter