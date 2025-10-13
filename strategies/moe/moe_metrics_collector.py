"""MoE性能指标采集器

该模块负责采集MoE系统运行过程中的关键性能指标，
为灰度发布决策提供数据支持。
"""

import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from threading import Lock
from typing import Any

import pandas as pd

from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


@dataclass
class MoEMetrics:
    """MoE性能指标数据结构"""

    timestamp: datetime
    trace_id: str

    # 选股准确率相关
    selected_stocks: list[str]
    actual_performance: float | None = None
    accuracy_score: float | None = None

    # 系统性能相关
    response_time_ms: float = 0.0
    memory_usage_mb: float = 0.0
    cpu_usage_percent: float = 0.0

    # 专家预测相关
    expert_predictions: dict[str, float] = None
    consensus_score: float = 0.0
    diversity_score: float = 0.0

    # 错误统计
    error_count: int = 0
    error_details: list[str] = None

    # 业务指标
    moe_mode_used: str = ""
    fallback_triggered: bool = False

    def __post_init__(self):
        if self.expert_predictions is None:
            self.expert_predictions = {}
        if self.error_details is None:
            self.error_details = []


class MoEMetricsCollector:
    """MoE性能指标采集器
    
    负责收集、存储和分析MoE系统的运行指标，
    支持实时监控和历史数据分析。
    """

    def __init__(self, config: dict[str, Any] = None):
        self.config = config or {}
        self._metrics_buffer: list[MoEMetrics] = []
        self._buffer_lock = Lock()

        # 配置参数
        self.buffer_size = self.config.get("buffer_size", 1000)
        self.flush_interval_seconds = self.config.get("flush_interval_seconds", 300)  # 5分钟
        self.enable_real_time_analysis = self.config.get("enable_real_time_analysis", True)

        # 统计缓存
        self._stats_cache = {}
        self._last_flush_time = datetime.now()

        logger.info(f"MoE指标采集器初始化完成，缓冲区大小: {self.buffer_size}")

    def record_selection_start(self, trace_id: str) -> dict[str, Any]:
        """记录选股开始时间点
        
        Args:
            trace_id: 请求追踪ID
            
        Returns:
            包含开始时间的上下文信息

        """
        context = {
            "trace_id": trace_id,
            "start_time": time.time(),
            "start_timestamp": datetime.now(),
        }

        logger.debug(f"开始记录MoE选股指标 - trace_id: {trace_id}")
        return context

    def record_selection_complete(
        self,
        context: dict[str, Any],
        selected_stocks: list[str],
        expert_predictions: dict[str, float],
        moe_mode: str,
        consensus_score: float = 0.0,
        diversity_score: float = 0.0,
        fallback_triggered: bool = False,
        error_details: list[str] = None,
    ) -> None:
        """记录选股完成指标
        
        Args:
            context: record_selection_start返回的上下文
            selected_stocks: 选中的股票列表
            expert_predictions: 专家预测结果
            moe_mode: 使用的MoE模式
            consensus_score: 专家一致性得分
            diversity_score: 多样性得分
            fallback_triggered: 是否触发了回退机制
            error_details: 错误详情列表

        """
        end_time = time.time()
        response_time_ms = (end_time - context["start_time"]) * 1000

        metrics = MoEMetrics(
            timestamp=datetime.now(),
            trace_id=context["trace_id"],
            selected_stocks=selected_stocks,
            response_time_ms=response_time_ms,
            expert_predictions=expert_predictions,
            consensus_score=consensus_score,
            diversity_score=diversity_score,
            moe_mode_used=moe_mode,
            fallback_triggered=fallback_triggered,
            error_count=len(error_details) if error_details else 0,
            error_details=error_details or [],
        )

        self._add_metrics(metrics)

        logger.debug(
            f"MoE选股指标记录完成 - trace_id: {context['trace_id']}, "
            f"响应时间: {response_time_ms:.2f}ms, 选股数量: {len(selected_stocks)}",
        )

    def record_performance_feedback(
        self,
        trace_id: str,
        actual_performance: float,
        accuracy_score: float,
    ) -> None:
        """记录实际表现反馈
        
        Args:
            trace_id: 请求追踪ID
            actual_performance: 实际表现
            accuracy_score: 准确率得分

        """
        with self._buffer_lock:
            # 查找对应的指标记录并更新
            for metrics in reversed(self._metrics_buffer):
                if metrics.trace_id == trace_id:
                    metrics.actual_performance = actual_performance
                    metrics.accuracy_score = accuracy_score
                    logger.debug(
                        f"更新MoE表现反馈 - trace_id: {trace_id}, "
                        f"准确率: {accuracy_score}",
                    )
                    break
            else:
                logger.warning(f"未找到对应的指标记录 - trace_id: {trace_id}")

    def get_recent_metrics(
        self,
        hours: int = 24,
        include_incomplete: bool = False,
    ) -> pd.DataFrame:
        """获取最近的指标数据
        
        Args:
            hours: 获取最近多少小时的数据
            include_incomplete: 是否包含不完整的数据（缺少反馈的）
            
        Returns:
            包含指标数据的DataFrame

        """
        cutoff_time = datetime.now() - timedelta(hours=hours)

        with self._buffer_lock:
            filtered_metrics = []
            for metrics in self._metrics_buffer:
                if metrics.timestamp >= cutoff_time:
                    if include_incomplete or metrics.actual_performance is not None:
                        filtered_metrics.append(metrics)

        if not filtered_metrics:
            return pd.DataFrame()

        # 转换为DataFrame
        data = [asdict(m) for m in filtered_metrics]
        df = pd.DataFrame(data)

        # 处理复杂字段
        if not df.empty:
            df["expert_predictions_json"] = df["expert_predictions"].apply(json.dumps)
            df["error_details_json"] = df["error_details"].apply(json.dumps)

        return df

    def get_performance_summary(self, hours: int = 24) -> dict[str, Any]:
        """获取性能摘要统计
        
        Args:
            hours: 统计最近多少小时的数据
            
        Returns:
            性能摘要字典

        """
        df = self.get_recent_metrics(hours, include_incomplete=False)

        if df.empty:
            return {
                "period_hours": hours,
                "total_requests": 0,
                "avg_response_time_ms": 0.0,
                "avg_accuracy_score": 0.0,
                "avg_consensus_score": 0.0,
                "error_rate": 0.0,
                "fallback_rate": 0.0,
            }

        summary = {
            "period_hours": hours,
            "total_requests": len(df),
            "avg_response_time_ms": df["response_time_ms"].mean(),
            "p95_response_time_ms": df["response_time_ms"].quantile(0.95),
            "avg_accuracy_score": df["accuracy_score"].mean(),
            "avg_consensus_score": df["consensus_score"].mean(),
            "avg_diversity_score": df["diversity_score"].mean(),
            "error_rate": df["error_count"].sum() / len(df),
            "fallback_rate": df["fallback_triggered"].sum() / len(df),
            "mode_distribution": df["moe_mode_used"].value_counts().to_dict(),
        }

        return summary

    def compare_with_baseline(
        self,
        baseline_metrics: pd.DataFrame,
        current_hours: int = 24,
    ) -> dict[str, Any]:
        """与基线指标进行对比
        
        Args:
            baseline_metrics: 基线指标数据
            current_hours: 当前数据的时间范围
            
        Returns:
            对比结果字典

        """
        current_df = self.get_recent_metrics(current_hours, include_incomplete=False)

        if current_df.empty or baseline_metrics.empty:
            return {"error": "Insufficient data for comparison"}

        # 计算关键指标的对比
        comparison = {}

        # 响应时间对比
        current_response_time = current_df["response_time_ms"].mean()
        baseline_response_time = baseline_metrics["response_time_ms"].mean()
        comparison["response_time"] = {
            "current": current_response_time,
            "baseline": baseline_response_time,
            "improvement_ratio": (
                baseline_response_time / current_response_time
                if current_response_time > 0 else 1.0
            ),
        }

        # 准确率对比
        current_accuracy = current_df["accuracy_score"].mean()
        baseline_accuracy = baseline_metrics.get("accuracy", pd.Series()).mean()
        comparison["accuracy"] = {
            "current": current_accuracy,
            "baseline": baseline_accuracy,
            "improvement": current_accuracy - baseline_accuracy,
        }

        # 错误率对比
        current_error_rate = current_df["error_count"].sum() / len(current_df)
        baseline_error_rate = (
            baseline_metrics.get("error_count", pd.Series()).sum() / len(baseline_metrics)
        )
        comparison["error_rate"] = {
            "current": current_error_rate,
            "baseline": baseline_error_rate,
            "improvement": baseline_error_rate - current_error_rate,
        }

        # 一致性得分对比
        current_consensus = current_df["consensus_score"].mean()
        baseline_consensus = baseline_metrics.get("consensus_score", pd.Series()).mean()
        comparison["consensus_score"] = {
            "current": current_consensus,
            "baseline": baseline_consensus,
            "improvement": current_consensus - baseline_consensus,
        }

        return comparison

    def _add_metrics(self, metrics: MoEMetrics) -> None:
        """添加指标到缓冲区"""
        with self._buffer_lock:
            self._metrics_buffer.append(metrics)

            # 检查缓冲区大小
            if len(self._metrics_buffer) > self.buffer_size:
                # 移除最旧的指标
                self._metrics_buffer.pop(0)

            # 检查是否需要刷新统计缓存
            if self._should_flush_cache():
                self._flush_stats_cache()

    def _should_flush_cache(self) -> bool:
        """检查是否应该刷新统计缓存"""
        return (
            (datetime.now() - self._last_flush_time).total_seconds()
            > self.flush_interval_seconds
        )

    def _flush_stats_cache(self) -> None:
        """刷新统计缓存"""
        self._stats_cache.clear()
        self._last_flush_time = datetime.now()
        logger.debug("MoE指标统计缓存已刷新")

    def export_metrics(
        self,
        hours: int = 24,
        format: str = "json",
    ) -> str:
        """导出指标数据
        
        Args:
            hours: 导出最近多少小时的数据
            format: 导出格式 ('json' 或 'csv')
            
        Returns:
            导出的数据字符串

        """
        df = self.get_recent_metrics(hours, include_incomplete=True)

        if df.empty:
            return ""

        if format.lower() == "csv":
            return df.to_csv(index=False)
        # 转换为JSON格式
        data = df.to_dict(orient="records")
        return json.dumps(data, default=str, indent=2, ensure_ascii=False)


# 全局指标采集器实例
_global_metrics_collector: MoEMetricsCollector | None = None


def get_moe_metrics_collector(config: dict[str, Any] = None) -> MoEMetricsCollector:
    """获取全局MoE指标采集器实例"""
    global _global_metrics_collector

    if _global_metrics_collector is None:
        _global_metrics_collector = MoEMetricsCollector(config)

    return _global_metrics_collector


def reset_moe_metrics_collector() -> None:
    """重置全局指标采集器（主要用于测试）"""
    global _global_metrics_collector
    _global_metrics_collector = None
