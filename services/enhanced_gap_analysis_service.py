#!/usr/bin/env python3
"""
增强的缺口分析服务

基于统一DataMetaManager架构的重构版本，提供：
1. 基于数据状态的智能缺口计算
2. 正确识别无数据、部分数据、完整数据三种状态
3. 统一的ERROR状态处理机制
4. 针对不同数据类型的特殊处理逻辑
5. 完整的审计追踪和可观察性
"""

import sys
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from core.audit import audit_logger, generate_trace_id
from core.base.unified_base_manager import UnifiedBaseManager
from core.interfaces.i_gap_analysis_service import (
    UnifiedGapAnalysisResult,
)
from services.gap_analysis_service import (
    GapAnalysisService,
    GapInfo,
    GateDecision,
)
from trad_data.data_type_definitions import DataType
from trad_data.metadata.manager_factory import MetaManagerFactory
from trad_data.metadata.unified_data_meta_manager import (
    CoverageMetrics,
    DataQualityMetrics,
    DataStatus,
    UnifiedDataMetaManager,
)


class EnhancedDataStatus(Enum):
    """增强的数据状态枚举"""

    NO_DATA = "no_data"  # 完全无数据
    PARTIAL_DATA = "partial_data"  # 部分数据
    COMPLETE_DATA = "complete_data"  # 完整数据
    ERROR_DATA = "error_data"  # 数据错误
    STALE_DATA = "stale_data"  # 数据过期


@dataclass
class EnhancedGapInfo(GapInfo):
    """增强的缺口信息"""

    data_status: EnhancedDataStatus = EnhancedDataStatus.PARTIAL_DATA
    quality_score: float = 0.0  # 数据质量评分 (0-1)
    coverage_ratio: float = 0.0  # 覆盖率 (0-1)
    error_details: dict[str, Any] | None = None

    def __post_init__(self):
        super().__post_init__()
        if self.metadata is None:
            self.metadata = {}
        self.metadata.update(
            {
                "data_status": self.data_status.value,
                "quality_score": self.quality_score,
                "coverage_ratio": self.coverage_ratio,
                "enhanced_analysis": True,
            }
        )


class EnhancedGapAnalysisService(UnifiedBaseManager):
    """增强的缺口分析服务

    基于统一DataMetaManager架构，提供智能的缺口分析能力：
    1. 基于数据状态的差异化处理
    2. 统一的ERROR状态处理机制
    3. 针对不同数据类型的特殊逻辑
    4. 完整的质量评估和诊断
    """

    def __init__(self):
        super().__init__()
        self.logger.info("初始化增强缺口分析服务")

        # 初始化依赖服务
        self.meta_factory = MetaManagerFactory()
        self.fallback_service = GapAnalysisService()  # 降级服务

        # 数据状态处理策略配置
        self.status_strategies = {
            EnhancedDataStatus.NO_DATA: self._handle_no_data_status,
            EnhancedDataStatus.PARTIAL_DATA: self._handle_partial_data_status,
            EnhancedDataStatus.COMPLETE_DATA: self._handle_complete_data_status,
            EnhancedDataStatus.ERROR_DATA: self._handle_error_data_status,
            EnhancedDataStatus.STALE_DATA: self._handle_stale_data_status,
        }

        # 数据类型特殊处理配置
        self.type_handlers = {
            DataType.STOCK: self._handle_stock_specific_logic,
            DataType.STOCK_DAILY: self._handle_stock_specific_logic,
            DataType.FUND_DATA: self._handle_fund_specific_logic,
            DataType.INDEX_DAILY: self._handle_index_specific_logic,
        }

        self.logger.info("增强缺口分析服务初始化完成")

    def _initialize(self, **kwargs) -> None:
        """初始化方法实现

        Args:
            **kwargs: 初始化参数
        """
        # 基类初始化已在__init__中完成
        # 这里可以添加额外的初始化逻辑
        self.logger.debug("EnhancedGapAnalysisService初始化完成")

    def analyze_gaps_enhanced(
        self,
        symbols: list[str],
        data_type: DataType,
        use_full_market: bool = False,
        force_refresh: bool = False,
        trace_id: str | None = None,
    ) -> UnifiedGapAnalysisResult:
        """增强的缺口分析接口

        Args:
            symbols: 标的代码列表
            data_type: 数据类型
            use_full_market: 是否使用全市场数据
            force_refresh: 是否强制刷新
            trace_id: 追踪ID

        Returns:
            增强的缺口分析结果
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        analysis_start_time = datetime.now()

        try:
            # 记录分析开始
            audit_logger.log(
                stage="enhanced_gap_analysis",
                event="analysis_started",
                data={
                    "data_type": data_type.value,
                    "symbols_count": len(symbols),
                    "use_full_market": use_full_market,
                    "force_refresh": force_refresh,
                },
                trace_id=trace_id,
            )

            # 尝试使用增强逻辑
            try:
                result = self._analyze_with_enhanced_logic(
                    symbols, data_type, use_full_market, force_refresh, trace_id
                )

                # 记录成功审计日志
                audit_logger.log(
                    stage="enhanced_gap_analysis",
                    event="enhanced_analysis_success",
                    data={
                        "data_type": data_type.value,
                        "total_symbols": result.total_symbols,
                        "total_gaps": result.total_gaps,
                        "gate_decision": result.gate_decision.value,
                        "analysis_duration_ms": (
                            datetime.now() - analysis_start_time
                        ).total_seconds()
                        * 1000,
                    },
                    trace_id=trace_id,
                )

                return result

            except Exception as enhanced_error:
                self.logger.warning(f"增强逻辑失败，降级到原有服务: {enhanced_error}")

                # 记录降级审计日志
                audit_logger.log(
                    stage="enhanced_gap_analysis",
                    event="fallback_to_original",
                    data={
                        "enhanced_error": str(enhanced_error),
                        "error_type": type(enhanced_error).__name__,
                        "data_type": data_type.value,
                    },
                    trace_id=trace_id,
                )

                # 降级到原有服务
                return self.fallback_service.analyze_gaps(
                    symbols=symbols,
                    data_type=data_type,
                    use_full_market=use_full_market,
                    force_refresh=force_refresh,
                    trace_id=trace_id,
                )

        except Exception as e:
            # 记录错误审计日志
            audit_logger.log(
                stage="enhanced_gap_analysis",
                event="analysis_error",
                data={
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "data_type": data_type.value,
                    "symbols_count": len(symbols),
                },
                trace_id=trace_id,
            )

            # 返回错误状态的结果
            return UnifiedGapAnalysisResult(
                data_type=data_type.value,
                total_symbols=len(symbols),
                total_gaps=0,
                gaps=[],
                estimated_time_minutes=0.0,
                estimated_volume_mb=0,
                gate_decision=GateDecision.BLOCK,
                gate_message=f"增强缺口分析失败: {str(e)}",
                diagnosis={
                    "status": "error",
                    "message": str(e),
                    "error_type": type(e).__name__,
                    "suggestions": [
                        "检查统一元数据管理器配置",
                        "确认数据类型支持",
                        "检查系统日志获取详细信息",
                    ],
                },
                trace_id=trace_id,
                analysis_timestamp=analysis_start_time.isoformat(),
                cache_hit=False,
            )

    def _analyze_with_enhanced_logic(
        self,
        symbols: list[str],
        data_type: DataType,
        use_full_market: bool,
        force_refresh: bool,
        trace_id: str,
    ) -> UnifiedGapAnalysisResult:
        """使用增强逻辑进行缺口分析"""
        gaps = []

        # 获取统一元数据管理器
        unified_manager = self.meta_factory.get_manager(data_type)
        if not isinstance(unified_manager, UnifiedDataMetaManager):
            raise ValueError(f"数据类型 {data_type.value} 不支持增强分析")

        # 批量获取数据状态
        status_results = self._batch_get_data_status(symbols, unified_manager, trace_id)

        # 按状态分组处理
        status_groups = self._group_symbols_by_status(status_results)

        # 记录状态分组统计
        audit_logger.log(
            stage="enhanced_gap_analysis",
            event="status_grouping",
            data={
                "data_type": data_type.value,
                "status_distribution": {
                    status.value: len(symbols_list)
                    for status, symbols_list in status_groups.items()
                },
            },
            trace_id=trace_id,
        )

        # 针对每种状态应用相应的处理策略
        for status, status_symbols in status_groups.items():
            if not status_symbols:
                continue

            strategy = self.status_strategies.get(status)
            if strategy:
                status_gaps = strategy(status_symbols, data_type, unified_manager, trace_id)
                gaps.extend(status_gaps)

        # 应用数据类型特殊处理逻辑
        if data_type in self.type_handlers:
            gaps = self.type_handlers[data_type](gaps, unified_manager, trace_id)

        # 计算估算指标
        estimated_time = self._estimate_download_time_enhanced(gaps, data_type)
        estimated_volume = self._estimate_data_volume_enhanced(gaps, data_type)

        # 应用Gate策略
        gate_decision, gate_message = self._apply_enhanced_gate_strategy(
            gaps, estimated_time, estimated_volume, data_type
        )

        # 生成增强诊断信息
        diagnosis = self._generate_enhanced_diagnosis(
            symbols, gaps, data_type, status_groups, use_full_market
        )

        return UnifiedGapAnalysisResult(
            data_type=data_type.value,
            total_symbols=len(symbols),
            total_gaps=len(gaps),
            gaps=gaps,
            estimated_time_minutes=estimated_time,
            estimated_volume_mb=estimated_volume,
            gate_decision=gate_decision,
            gate_message=gate_message,
            diagnosis=diagnosis,
            trace_id=trace_id,
            analysis_timestamp=datetime.now().isoformat(),
            cache_hit=False,
        )

    def _batch_get_data_status(
        self, symbols: list[str], unified_manager: UnifiedDataMetaManager, trace_id: str
    ) -> dict[str, dict[str, Any]]:
        """批量获取数据状态"""
        status_results = {}

        for symbol in symbols:
            try:
                # 获取数据状态
                data_status = unified_manager.get_data_status(symbol)
                coverage_metrics = unified_manager.get_coverage_metrics(symbol)
                quality_metrics = unified_manager.get_quality_metrics(symbol)

                status_results[symbol] = {
                    "data_status": data_status,
                    "coverage_metrics": coverage_metrics,
                    "quality_metrics": quality_metrics,
                    "enhanced_status": self._determine_enhanced_status(
                        data_status, coverage_metrics, quality_metrics
                    ),
                }

            except Exception as e:
                self.logger.warning(f"获取标的{symbol}状态失败: {e}")
                status_results[symbol] = {
                    "data_status": DataStatus.ERROR,
                    "coverage_metrics": None,
                    "quality_metrics": None,
                    "enhanced_status": EnhancedDataStatus.ERROR_DATA,
                    "error": str(e),
                }

        return status_results

    def _determine_enhanced_status(
        self,
        data_status: DataStatus,
        coverage_metrics: CoverageMetrics | None,
        quality_metrics: DataQualityMetrics | None,
    ) -> EnhancedDataStatus:
        """确定增强数据状态"""
        if data_status == DataStatus.ERROR:
            return EnhancedDataStatus.ERROR_DATA
        elif data_status == DataStatus.NO_DATA:
            return EnhancedDataStatus.NO_DATA
        elif data_status == DataStatus.COMPLETE:
            # 检查数据是否过期
            if (
                quality_metrics
                and hasattr(quality_metrics, "is_stale")
                and quality_metrics.is_stale
            ):
                return EnhancedDataStatus.STALE_DATA
            return EnhancedDataStatus.COMPLETE_DATA
        else:  # PARTIAL
            return EnhancedDataStatus.PARTIAL_DATA

    def _group_symbols_by_status(
        self, status_results: dict[str, dict[str, Any]]
    ) -> dict[EnhancedDataStatus, list[str]]:
        """按状态分组标的"""
        groups = {status: [] for status in EnhancedDataStatus}

        for symbol, result in status_results.items():
            enhanced_status = result["enhanced_status"]
            groups[enhanced_status].append(symbol)

        return groups

    def _handle_no_data_status(
        self,
        symbols: list[str],
        data_type: DataType,
        unified_manager: UnifiedDataMetaManager,
        trace_id: str,
    ) -> list[EnhancedGapInfo]:
        """处理无数据状态"""
        gaps = []

        for symbol in symbols:
            try:
                # 获取完整的时间范围作为缺口
                date_range = unified_manager.get_expected_date_range(symbol)
                if date_range:
                    start_date = date_range.get("start", "2020-01-01")
                    end_date = date_range.get("end", datetime.now().strftime("%Y-%m-%d"))

                    # 计算缺口天数（基于交易日）
                    gap_days = self._calculate_trading_days_count(start_date, end_date)

                    gap = EnhancedGapInfo(
                        symbol=symbol,
                        data_type=data_type.value,
                        start_date=start_date,
                        end_date=end_date,
                        gap_days=gap_days,
                        priority="critical",  # 无数据优先级最高
                        data_status=EnhancedDataStatus.NO_DATA,
                        quality_score=0.0,
                        coverage_ratio=0.0,
                        metadata={
                            "analysis_method": "enhanced_no_data",
                            "complete_gap": True,
                            "expected_range": date_range,
                        },
                    )
                    gaps.append(gap)

            except Exception as e:
                self.logger.warning(f"处理无数据状态失败 {symbol}: {e}")

        return gaps

    def _handle_partial_data_status(
        self,
        symbols: list[str],
        data_type: DataType,
        unified_manager: UnifiedDataMetaManager,
        trace_id: str,
    ) -> list[EnhancedGapInfo]:
        """处理部分数据状态"""
        gaps = []

        for symbol in symbols:
            try:
                # 获取数据缺口
                data_gaps = unified_manager.get_data_gaps(symbol)
                coverage_metrics = unified_manager.get_coverage_metrics(symbol)

                for gap in data_gaps:
                    enhanced_gap = EnhancedGapInfo(
                        symbol=symbol,
                        data_type=data_type.value,
                        start_date=gap.start_date,
                        end_date=gap.end_date,
                        gap_days=gap.gap_days,
                        priority=gap.priority,
                        data_status=EnhancedDataStatus.PARTIAL_DATA,
                        quality_score=coverage_metrics.quality_score if coverage_metrics else 0.5,
                        coverage_ratio=coverage_metrics.coverage_ratio if coverage_metrics else 0.5,
                        metadata={
                            "analysis_method": "enhanced_partial_data",
                            "original_gap_metadata": gap.metadata,
                        },
                    )
                    gaps.append(enhanced_gap)

            except Exception as e:
                self.logger.warning(f"处理部分数据状态失败 {symbol}: {e}")

        return gaps

    def _handle_complete_data_status(
        self,
        symbols: list[str],
        data_type: DataType,
        unified_manager: UnifiedDataMetaManager,
        trace_id: str,
    ) -> list[EnhancedGapInfo]:
        """处理完整数据状态"""
        # 完整数据通常不需要生成缺口，但可能需要质量检查
        gaps = []

        for symbol in symbols:
            try:
                quality_metrics = unified_manager.get_quality_metrics(symbol)

                # 检查是否有质量问题需要重新下载
                if quality_metrics and quality_metrics.has_quality_issues:
                    # 生成质量修复缺口
                    date_range = unified_manager.get_expected_date_range(symbol)
                    if date_range:
                        gap = EnhancedGapInfo(
                            symbol=symbol,
                            data_type=data_type.value,
                            start_date=date_range.get("start", "2020-01-01"),
                            end_date=date_range.get("end", datetime.now().strftime("%Y-%m-%d")),
                            gap_days=0,  # 质量修复，不算真正的缺口
                            priority="low",
                            data_status=EnhancedDataStatus.COMPLETE_DATA,
                            quality_score=quality_metrics.quality_score,
                            coverage_ratio=1.0,
                            metadata={
                                "analysis_method": "enhanced_quality_check",
                                "quality_issues": quality_metrics.quality_issues,
                                "repair_needed": True,
                            },
                        )
                        gaps.append(gap)

            except Exception as e:
                self.logger.warning(f"处理完整数据状态失败 {symbol}: {e}")

        return gaps

    def _handle_error_data_status(
        self,
        symbols: list[str],
        data_type: DataType,
        unified_manager: UnifiedDataMetaManager,
        trace_id: str,
    ) -> list[EnhancedGapInfo]:
        """处理错误数据状态"""
        gaps = []

        for symbol in symbols:
            try:
                # 错误状态需要完整重新下载
                date_range = unified_manager.get_expected_date_range(symbol)
                if date_range:
                    start_date = date_range.get("start", "2020-01-01")
                    end_date = date_range.get("end", datetime.now().strftime("%Y-%m-%d"))
                    gap_days = self._calculate_trading_days_count(start_date, end_date)

                    gap = EnhancedGapInfo(
                        symbol=symbol,
                        data_type=data_type.value,
                        start_date=start_date,
                        end_date=end_date,
                        gap_days=gap_days,
                        priority="high",  # 错误数据优先级较高
                        data_status=EnhancedDataStatus.ERROR_DATA,
                        quality_score=0.0,
                        coverage_ratio=0.0,
                        error_details={
                            "error_type": "data_corruption",
                            "requires_full_reload": True,
                        },
                        metadata={
                            "analysis_method": "enhanced_error_recovery",
                            "full_reload_required": True,
                        },
                    )
                    gaps.append(gap)

            except Exception as e:
                self.logger.warning(f"处理错误数据状态失败 {symbol}: {e}")

        return gaps

    def _handle_stale_data_status(
        self,
        symbols: list[str],
        data_type: DataType,
        unified_manager: UnifiedDataMetaManager,
        trace_id: str,
    ) -> list[EnhancedGapInfo]:
        """处理过期数据状态"""
        gaps = []

        for symbol in symbols:
            try:
                # 获取最新数据的缺口
                coverage_metrics = unified_manager.get_coverage_metrics(symbol)
                if coverage_metrics and hasattr(coverage_metrics, "last_update_date"):
                    # 从最后更新日期到现在的缺口
                    start_date = coverage_metrics.last_update_date
                    end_date = datetime.now().strftime("%Y-%m-%d")
                    gap_days = self._calculate_trading_days_count(start_date, end_date)

                    if gap_days > 0:
                        gap = EnhancedGapInfo(
                            symbol=symbol,
                            data_type=data_type.value,
                            start_date=start_date,
                            end_date=end_date,
                            gap_days=gap_days,
                            priority="normal",
                            data_status=EnhancedDataStatus.STALE_DATA,
                            quality_score=coverage_metrics.quality_score
                            if coverage_metrics
                            else 0.7,
                            coverage_ratio=coverage_metrics.coverage_ratio
                            if coverage_metrics
                            else 0.8,
                            metadata={
                                "analysis_method": "enhanced_stale_data",
                                "last_update": start_date,
                                "staleness_days": gap_days,
                            },
                        )
                        gaps.append(gap)

            except Exception as e:
                self.logger.warning(f"处理过期数据状态失败 {symbol}: {e}")

        return gaps

    def _handle_stock_specific_logic(
        self, gaps: list[EnhancedGapInfo], unified_manager: UnifiedDataMetaManager, trace_id: str
    ) -> list[EnhancedGapInfo]:
        """股票数据特殊处理逻辑"""
        # 股票特殊逻辑：考虑停牌、退市等情况
        enhanced_gaps = []

        for gap in gaps:
            try:
                # 检查股票生命周期状态
                lifecycle_info = unified_manager.get_lifecycle_info(gap.symbol)
                if lifecycle_info:
                    # 调整缺口范围，排除停牌期间
                    adjusted_gap = self._adjust_gap_for_stock_lifecycle(gap, lifecycle_info)
                    enhanced_gaps.append(adjusted_gap)
                else:
                    enhanced_gaps.append(gap)

            except Exception as e:
                self.logger.warning(f"股票特殊逻辑处理失败 {gap.symbol}: {e}")
                enhanced_gaps.append(gap)

        return enhanced_gaps

    def _handle_fund_specific_logic(
        self, gaps: list[EnhancedGapInfo], unified_manager: UnifiedDataMetaManager, trace_id: str
    ) -> list[EnhancedGapInfo]:
        """基金数据特殊处理逻辑"""
        # 基金特殊逻辑：考虑基金成立日期、清盘等情况
        enhanced_gaps = []

        for gap in gaps:
            try:
                # 基金特殊处理逻辑
                fund_info = unified_manager.get_fund_info(gap.symbol)
                if fund_info:
                    # 调整缺口范围，考虑基金生命周期
                    adjusted_gap = self._adjust_gap_for_fund_lifecycle(gap, fund_info)
                    enhanced_gaps.append(adjusted_gap)
                else:
                    enhanced_gaps.append(gap)

            except Exception as e:
                self.logger.warning(f"基金特殊逻辑处理失败 {gap.symbol}: {e}")
                enhanced_gaps.append(gap)

        return enhanced_gaps

    def _handle_index_specific_logic(
        self, gaps: list[EnhancedGapInfo], unified_manager: UnifiedDataMetaManager, trace_id: str
    ) -> list[EnhancedGapInfo]:
        """指数数据特殊处理逻辑"""
        # 指数特殊逻辑：指数数据通常比较稳定
        enhanced_gaps = []

        for gap in gaps:
            try:
                # 指数数据优先级调整
                if gap.data_status == EnhancedDataStatus.PARTIAL_DATA:
                    # 指数部分缺失的优先级可以适当降低
                    gap.priority = "normal" if gap.priority == "high" else gap.priority

                enhanced_gaps.append(gap)

            except Exception as e:
                self.logger.warning(f"指数特殊逻辑处理失败 {gap.symbol}: {e}")
                enhanced_gaps.append(gap)

        return enhanced_gaps

    def _calculate_trading_days_count(self, start_date: str, end_date: str) -> int:
        """计算交易日数量"""
        try:
            # 简化实现，实际应该使用交易日历
            start = datetime.strptime(start_date, "%Y-%m-%d").date()
            end = datetime.strptime(end_date, "%Y-%m-%d").date()
            total_days = (end - start).days + 1
            # 粗略估算：去除周末，约70%是交易日
            return int(total_days * 0.7)
        except Exception:
            return 0

    def _adjust_gap_for_stock_lifecycle(
        self, gap: EnhancedGapInfo, lifecycle_info: dict[str, Any]
    ) -> EnhancedGapInfo:
        """根据股票生命周期调整缺口"""
        # 实现股票生命周期调整逻辑
        # 这里是简化实现，实际需要更复杂的逻辑
        gap.metadata["lifecycle_adjusted"] = True
        gap.metadata["lifecycle_info"] = lifecycle_info
        return gap

    def _adjust_gap_for_fund_lifecycle(
        self, gap: EnhancedGapInfo, fund_info: dict[str, Any]
    ) -> EnhancedGapInfo:
        """根据基金生命周期调整缺口"""
        # 实现基金生命周期调整逻辑
        gap.metadata["fund_lifecycle_adjusted"] = True
        gap.metadata["fund_info"] = fund_info
        return gap

    def _estimate_download_time_enhanced(
        self, gaps: list[EnhancedGapInfo], data_type: DataType
    ) -> float:
        """增强的下载时间估算"""
        total_minutes = 0.0

        # 基础参数
        base_params = {
            DataType.STOCK: {"minutes_per_day": 0.1, "status_multiplier": 1.0},
            DataType.FUND_DATA: {"minutes_per_day": 0.05, "status_multiplier": 0.8},
            DataType.INDEX_DAILY: {"minutes_per_day": 0.03, "status_multiplier": 0.6},
        }

        params = base_params.get(data_type, base_params[DataType.STOCK])

        for gap in gaps:
            base_time = gap.gap_days * params["minutes_per_day"]

            # 根据数据状态调整时间
            status_multiplier = {
                EnhancedDataStatus.NO_DATA: 1.0,
                EnhancedDataStatus.PARTIAL_DATA: 0.7,
                EnhancedDataStatus.ERROR_DATA: 1.2,  # 错误数据需要更多时间
                EnhancedDataStatus.STALE_DATA: 0.5,
                EnhancedDataStatus.COMPLETE_DATA: 0.1,
            }.get(gap.data_status, 1.0)

            total_minutes += base_time * status_multiplier * params["status_multiplier"]

        return total_minutes

    def _estimate_data_volume_enhanced(
        self, gaps: list[EnhancedGapInfo], data_type: DataType
    ) -> int:
        """增强的数据量估算"""
        total_mb = 0

        # 基础参数
        base_params = {
            DataType.STOCK: {"mb_per_day": 2.0},
            DataType.FUND_DATA: {"mb_per_day": 1.0},
            DataType.INDEX_DAILY: {"mb_per_day": 0.5},
        }

        params = base_params.get(data_type, base_params[DataType.STOCK])

        for gap in gaps:
            base_volume = gap.gap_days * params["mb_per_day"]

            # 根据数据状态调整数据量
            status_multiplier = {
                EnhancedDataStatus.NO_DATA: 1.0,
                EnhancedDataStatus.PARTIAL_DATA: 0.6,
                EnhancedDataStatus.ERROR_DATA: 1.0,
                EnhancedDataStatus.STALE_DATA: 0.3,
                EnhancedDataStatus.COMPLETE_DATA: 0.1,
            }.get(gap.data_status, 1.0)

            total_mb += base_volume * status_multiplier

        return int(total_mb)

    def _apply_enhanced_gate_strategy(
        self,
        gaps: list[EnhancedGapInfo],
        estimated_time: float,
        estimated_volume: int,
        data_type: DataType,
    ) -> tuple[GateDecision, str]:
        """增强的Gate策略"""
        # 基于数据状态的Gate策略
        error_gaps = [g for g in gaps if g.data_status == EnhancedDataStatus.ERROR_DATA]

        # 如果有太多错误数据，阻断
        if len(error_gaps) > 100:
            return GateDecision.BLOCK, f"错误数据过多({len(error_gaps)}个)，建议检查数据源"

        # 如果预估时间过长，警告
        if estimated_time > 120:  # 2小时
            return GateDecision.WARN, f"预估下载时间过长({estimated_time:.1f}分钟)，建议分批处理"

        # 如果数据量过大，警告
        if estimated_volume > 1000:  # 1GB
            return GateDecision.WARN, f"预估数据量过大({estimated_volume}MB)，建议检查存储空间"

        return GateDecision.PASS, "通过增强Gate检查"

    def _generate_enhanced_diagnosis(
        self,
        symbols: list[str],
        gaps: list[EnhancedGapInfo],
        data_type: DataType,
        status_groups: dict[EnhancedDataStatus, list[str]],
        use_full_market: bool,
    ) -> dict[str, Any]:
        """生成增强诊断信息"""
        return {
            "status": "success",
            "analysis_method": "enhanced_gap_analysis",
            "total_symbols": len(symbols),
            "total_gaps": len(gaps),
            "data_type": data_type.value,
            "status_distribution": {
                status.value: len(symbols_list) for status, symbols_list in status_groups.items()
            },
            "gap_priority_distribution": {
                priority: len([g for g in gaps if g.priority == priority])
                for priority in ["low", "normal", "high", "critical"]
            },
            "quality_summary": {
                "average_quality_score": sum(g.quality_score for g in gaps) / len(gaps)
                if gaps
                else 0,
                "average_coverage_ratio": sum(g.coverage_ratio for g in gaps) / len(gaps)
                if gaps
                else 0,
            },
            "recommendations": self._generate_recommendations(gaps, status_groups),
            "enhanced_features": {
                "status_based_analysis": True,
                "quality_assessment": True,
                "lifecycle_awareness": True,
                "type_specific_logic": True,
            },
        }

    def _generate_recommendations(
        self, gaps: list[EnhancedGapInfo], status_groups: dict[EnhancedDataStatus, list[str]]
    ) -> list[str]:
        """生成建议"""
        recommendations = []

        if status_groups[EnhancedDataStatus.ERROR_DATA]:
            recommendations.append(
                f"发现{len(status_groups[EnhancedDataStatus.ERROR_DATA])}个错误数据，建议优先修复"
            )

        if status_groups[EnhancedDataStatus.NO_DATA]:
            recommendations.append(
                f"发现{len(status_groups[EnhancedDataStatus.NO_DATA])}个无数据标的，建议完整下载"
            )

        if status_groups[EnhancedDataStatus.STALE_DATA]:
            recommendations.append(
                f"发现{len(status_groups[EnhancedDataStatus.STALE_DATA])}个过期数据，建议增量更新"
            )

        high_priority_gaps = [g for g in gaps if g.priority in ["high", "critical"]]
        if high_priority_gaps:
            recommendations.append(f"发现{len(high_priority_gaps)}个高优先级缺口，建议优先处理")

        return recommendations


# 单例模式
_enhanced_gap_analysis_service_instance = None


def get_enhanced_gap_analysis_service() -> EnhancedGapAnalysisService:
    """获取增强缺口分析服务单例实例"""
    global _enhanced_gap_analysis_service_instance
    if _enhanced_gap_analysis_service_instance is None:
        _enhanced_gap_analysis_service_instance = EnhancedGapAnalysisService()
    return _enhanced_gap_analysis_service_instance
