"""性能分析器
分析性能数据并提供优化建议
"""

import statistics
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from zinfra.logging import get_logger

from .optimization_strategy_manager import OptimizationType, PerformanceMetrics


class AnalysisType(Enum):
    """分析类型"""

    TREND_ANALYSIS = "trend"  # 趋势分析
    ANOMALY_DETECTION = "anomaly"  # 异常检测
    BOTTLENECK_ANALYSIS = "bottleneck"  # 瓶颈分析
    CORRELATION_ANALYSIS = "correlation"  # 相关性分析
    THRESHOLD_ANALYSIS = "threshold"  # 阈值分析


class PerformanceIssueType(Enum):
    """性能问题类型"""

    HIGH_CPU_USAGE = "high_cpu"
    HIGH_MEMORY_USAGE = "high_memory"
    SLOW_RESPONSE_TIME = "slow_response"
    LOW_THROUGHPUT = "low_throughput"
    HIGH_ERROR_RATE = "high_error_rate"
    LOW_CACHE_HIT_RATE = "low_cache_hit"
    HIGH_NETWORK_LATENCY = "high_network_latency"
    SLOW_DATABASE_QUERY = "slow_database"
    SLOW_UI_RENDERING = "slow_ui_rendering"


class IssueSeverity(Enum):
    """问题严重程度"""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass
class PerformanceIssue:
    """性能问题"""

    issue_type: PerformanceIssueType
    severity: IssueSeverity
    description: str
    current_value: float
    threshold_value: float
    optimization_types: list[OptimizationType]
    timestamp: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AnalysisResult:
    """分析结果"""

    analysis_type: AnalysisType
    issues: list[PerformanceIssue]
    recommendations: list[str]
    confidence: float  # 0.0 - 1.0
    execution_time: float
    timestamp: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class PerformanceTrend:
    """性能趋势"""

    metric_name: str
    trend_direction: str  # "increasing", "decreasing", "stable"
    trend_strength: float  # 0.0 - 1.0
    slope: float
    r_squared: float
    data_points: int
    time_range: tuple[float, float]


class PerformanceAnalyzer:
    """性能分析器"""

    def __init__(self, history_size: int = 1000) -> None:
        self.logger = get_logger(self.__class__.__name__)
        self._lock = threading.RLock()

        # 性能数据历史
        self.history_size = history_size
        self._metrics_history: deque = deque(maxlen=history_size)

        # 分析配置
        self._thresholds = self._init_default_thresholds()
        self._analysis_functions = self._init_analysis_functions()

        # 分析结果缓存
        self._analysis_cache: dict[str, AnalysisResult] = {}
        self._cache_ttl = 60  # 缓存60秒
        # 统计信息
        self._analysis_stats = {
            "total_analyses": 0,
            "cache_hits": 0,
            "analysis_times": deque(maxlen=100),
        }

        self.logger.info("性能分析器初始化完成")

    def add_metrics(self, metrics: PerformanceMetrics) -> None:
        """添加性能指标"""
        with self._lock:
            self._metrics_history.append(metrics)

            # 清理过期的缓存
            self._cleanup_cache()

    def analyze_current_performance(self) -> AnalysisResult:
        """分析当前性能"""
        if not self._metrics_history:
            return AnalysisResult(
                analysis_type=AnalysisType.THRESHOLD_ANALYSIS,
                issues=[],
                recommendations=["暂无性能数据"],
                confidence=0.0,
                execution_time=0.0,
            )

        current_metrics = self._metrics_history[-1]
        return self.analyze_threshold_violations(current_metrics)

    def analyze_threshold_violations(self, metrics: PerformanceMetrics) -> AnalysisResult:
        """分析阈值违反"""
        start_time = time.time()

        issues = []
        recommendations = []

        # CPU使用率检测
        if metrics.cpu_usage > self._thresholds["cpu_usage"]["critical"]:
            issues.append(
                PerformanceIssue(
                    issue_type=PerformanceIssueType.HIGH_CPU_USAGE,
                    severity=IssueSeverity.CRITICAL,
                    description=f"CPU使用率过高: {metrics.cpu_usage:.1f}%",
                    current_value=metrics.cpu_usage,
                    threshold_value=self._thresholds["cpu_usage"]["critical"],
                    optimization_types=[OptimizationType.CPU_USAGE, OptimizationType.CONTAINER],
                )
            )
            recommendations.append("考虑增加CPU资源或优化CPU密集型操作")
        elif metrics.cpu_usage > self._thresholds["cpu_usage"]["high"]:
            issues.append(
                PerformanceIssue(
                    issue_type=PerformanceIssueType.HIGH_CPU_USAGE,
                    severity=IssueSeverity.HIGH,
                    description=f"CPU使用率较高: {metrics.cpu_usage:.1f}%",
                    current_value=metrics.cpu_usage,
                    threshold_value=self._thresholds["cpu_usage"]["high"],
                    optimization_types=[OptimizationType.CPU_USAGE],
                )
            )
            recommendations.append("监控CPU使用情况，考虑优化算法")

        # 内存使用率检测
        if metrics.memory_usage > self._thresholds["memory_usage"]["critical"]:
            issues.append(
                PerformanceIssue(
                    issue_type=PerformanceIssueType.HIGH_MEMORY_USAGE,
                    severity=IssueSeverity.CRITICAL,
                    description=f"内存使用率过高: {metrics.memory_usage:.1f}%",
                    current_value=metrics.memory_usage,
                    threshold_value=self._thresholds["memory_usage"]["critical"],
                    optimization_types=[OptimizationType.MEMORY_USAGE, OptimizationType.CACHE],
                )
            )
            recommendations.append("立即释放内存或增加内存资源")
        elif metrics.memory_usage > self._thresholds["memory_usage"]["high"]:
            issues.append(
                PerformanceIssue(
                    issue_type=PerformanceIssueType.HIGH_MEMORY_USAGE,
                    severity=IssueSeverity.HIGH,
                    description=f"内存使用率较高: {metrics.memory_usage:.1f}%",
                    current_value=metrics.memory_usage,
                    threshold_value=self._thresholds["memory_usage"]["high"],
                    optimization_types=[OptimizationType.MEMORY_USAGE],
                )
            )
            recommendations.append("优化内存使用，清理不必要的缓存")

        # 响应时间检测
        if metrics.response_time > self._thresholds["response_time"]["critical"]:
            issues.append(
                PerformanceIssue(
                    issue_type=PerformanceIssueType.SLOW_RESPONSE_TIME,
                    severity=IssueSeverity.CRITICAL,
                    description=f"响应时间过慢: {metrics.response_time:.0f}ms",
                    current_value=metrics.response_time,
                    threshold_value=self._thresholds["response_time"]["critical"],
                    optimization_types=[
                        OptimizationType.DATA_LOADING,
                        OptimizationType.DATABASE_IO,
                    ],
                )
            )
            recommendations.append("优化数据库查询和网络请求")
        elif metrics.response_time > self._thresholds["response_time"]["high"]:
            issues.append(
                PerformanceIssue(
                    issue_type=PerformanceIssueType.SLOW_RESPONSE_TIME,
                    severity=IssueSeverity.HIGH,
                    description=f"响应时间较慢: {metrics.response_time:.0f}ms",
                    current_value=metrics.response_time,
                    threshold_value=self._thresholds["response_time"]["high"],
                    optimization_types=[OptimizationType.DATA_LOADING],
                )
            )
            recommendations.append("考虑启用缓存或优化数据加载")

        # 吞吐量检测
        if metrics.throughput < self._thresholds["throughput"]["critical"]:
            issues.append(
                PerformanceIssue(
                    issue_type=PerformanceIssueType.LOW_THROUGHPUT,
                    severity=IssueSeverity.CRITICAL,
                    description=f"吞吐量过低: {metrics.throughput:.1f} req/s",
                    current_value=metrics.throughput,
                    threshold_value=self._thresholds["throughput"]["critical"],
                    optimization_types=[OptimizationType.DATA_LOADING, OptimizationType.NETWORK_IO],
                )
            )
            recommendations.append("增加并发处理能力或优化网络配置")

        # 错误率检测
        if metrics.error_rate > self._thresholds["error_rate"]["critical"]:
            issues.append(
                PerformanceIssue(
                    issue_type=PerformanceIssueType.HIGH_ERROR_RATE,
                    severity=IssueSeverity.CRITICAL,
                    description=f"错误率过高: {metrics.error_rate:.2f}%",
                    current_value=metrics.error_rate,
                    threshold_value=self._thresholds["error_rate"]["critical"],
                    optimization_types=[
                        OptimizationType.DATA_LOADING,
                        OptimizationType.DATABASE_IO,
                    ],
                )
            )
            recommendations.append("检查系统稳定性和错误处理机制")

        # 缓存命中率检测
        if metrics.cache_hit_rate < self._thresholds["cache_hit_rate"]["critical"]:
            issues.append(
                PerformanceIssue(
                    issue_type=PerformanceIssueType.LOW_CACHE_HIT_RATE,
                    severity=IssueSeverity.HIGH,
                    description=f"缓存命中率过低: {metrics.cache_hit_rate:.2f}%",
                    current_value=metrics.cache_hit_rate,
                    threshold_value=self._thresholds["cache_hit_rate"]["critical"],
                    optimization_types=[OptimizationType.CACHE],
                )
            )
            recommendations.append("优化缓存策略和缓存键设计")

        # UI渲染时间检测
        if metrics.ui_render_time > self._thresholds["ui_render_time"]["critical"]:
            issues.append(
                PerformanceIssue(
                    issue_type=PerformanceIssueType.SLOW_UI_RENDERING,
                    severity=IssueSeverity.HIGH,
                    description=f"UI渲染时间过长: {metrics.ui_render_time:.0f}ms",
                    current_value=metrics.ui_render_time,
                    threshold_value=self._thresholds["ui_render_time"]["critical"],
                    optimization_types=[OptimizationType.UI_RENDERING],
                )
            )
            recommendations.append("优化UI组件渲染和虚拟化")

        execution_time = time.time() - start_time
        confidence = self._calculate_confidence(issues, len(self._metrics_history))

        return AnalysisResult(
            analysis_type=AnalysisType.THRESHOLD_ANALYSIS,
            issues=issues,
            recommendations=recommendations,
            confidence=confidence,
            execution_time=execution_time,
        )

    def analyze_trends(self, window_size: int = 50) -> AnalysisResult:
        """分析性能趋势"""
        start_time = time.time()

        if len(self._metrics_history) < window_size:
            return AnalysisResult(
                analysis_type=AnalysisType.TREND_ANALYSIS,
                issues=[],
                recommendations=["数据不足，无法进行趋势分析"],
                confidence=0.0,
                execution_time=time.time() - start_time,
            )

        # 获取最近的数据
        recent_metrics = list(self._metrics_history)[-window_size:]

        trends = {}
        issues = []
        recommendations = []

        # 分析各项指标的趋势
        metric_names = [
            "cpu_usage",
            "memory_usage",
            "response_time",
            "throughput",
            "error_rate",
            "cache_hit_rate",
        ]

        for metric_name in metric_names:
            values = [getattr(m, metric_name) for m in recent_metrics]
            trend = self._calculate_trend(values, metric_name)
            trends[metric_name] = trend

            # 检查不良趋势
            if self._is_bad_trend(metric_name, trend):
                severity = self._get_trend_severity(trend)
                issue_type = self._get_issue_type_for_metric(metric_name)

                issues.append(
                    PerformanceIssue(
                        issue_type=issue_type,
                        severity=severity,
                        description=f"{metric_name}呈现{trend.trend_direction}趋势",
                        current_value=values[-1],
                        threshold_value=0.0,  # 趋势分析没有固定阈值
                        optimization_types=self._get_optimization_types_for_metric(metric_name),
                        metadata={"trend": trend},
                    )
                )

                recommendations.append(f"关注{metric_name}的{trend.trend_direction}趋势")

        execution_time = time.time() - start_time
        confidence = self._calculate_trend_confidence(trends)

        return AnalysisResult(
            analysis_type=AnalysisType.TREND_ANALYSIS,
            issues=issues,
            recommendations=recommendations,
            confidence=confidence,
            execution_time=execution_time,
            metadata={"trends": trends},
        )

    def detect_anomalies(self, sensitivity: float = 2.0) -> AnalysisResult:
        """检测性能异常"""
        start_time = time.time()

        if len(self._metrics_history) < 10:
            return AnalysisResult(
                analysis_type=AnalysisType.ANOMALY_DETECTION,
                issues=[],
                recommendations=["数据不足，无法进行异常检测"],
                confidence=0.0,
                execution_time=time.time() - start_time,
            )

        issues = []
        recommendations = []
        anomalies = {}

        # 获取历史数据
        historical_metrics = list(self._metrics_history)[:-1]  # 排除最新的
        current_metrics = self._metrics_history[-1]

        metric_names = [
            "cpu_usage",
            "memory_usage",
            "response_time",
            "throughput",
            "error_rate",
            "cache_hit_rate",
        ]

        for metric_name in metric_names:
            historical_values = [getattr(m, metric_name) for m in historical_metrics]
            current_value = getattr(current_metrics, metric_name)

            # 计算统计信息
            mean_val = statistics.mean(historical_values)
            std_val = statistics.stdev(historical_values) if len(historical_values) > 1 else 0

            # 检测异常
            if std_val > 0:
                z_score = abs(current_value - mean_val) / std_val

                if z_score > sensitivity:
                    anomalies[metric_name] = {
                        "z_score": z_score,
                        "current_value": current_value,
                        "mean_value": mean_val,
                        "std_value": std_val,
                    }

                    severity = IssueSeverity.HIGH if z_score > 3.0 else IssueSeverity.MEDIUM
                    issue_type = self._get_issue_type_for_metric(metric_name)

                    issues.append(
                        PerformanceIssue(
                            issue_type=issue_type,
                            severity=severity,
                            description=(
                                f"{metric_name}出现异常: {current_value:.2f} "
                                f"(Z-score: {z_score:.2f})"
                            ),
                            current_value=current_value,
                            threshold_value=mean_val,
                            optimization_types=self._get_optimization_types_for_metric(metric_name),
                            metadata={"z_score": z_score, "mean": mean_val, "std": std_val},
                        )
                    )

                    recommendations.append(f"调查{metric_name}异常的根本原因")

        execution_time = time.time() - start_time
        confidence = len(anomalies) / len(metric_names) if anomalies else 1.0

        return AnalysisResult(
            analysis_type=AnalysisType.ANOMALY_DETECTION,
            issues=issues,
            recommendations=recommendations,
            confidence=confidence,
            execution_time=execution_time,
            metadata={"anomalies": anomalies},
        )

    def analyze_bottlenecks(self) -> AnalysisResult:
        """分析性能瓶颈"""
        start_time = time.time()

        if not self._metrics_history:
            return AnalysisResult(
                analysis_type=AnalysisType.BOTTLENECK_ANALYSIS,
                issues=[],
                recommendations=["暂无性能数据"],
                confidence=0.0,
                execution_time=time.time() - start_time,
            )

        current_metrics = self._metrics_history[-1]
        issues = []
        recommendations = []
        bottlenecks = {}

        # 计算各项指标的瓶颈分数
        bottleneck_scores = {
            "cpu_usage": current_metrics.cpu_usage / 100.0,
            "memory_usage": current_metrics.memory_usage / 100.0,
            "response_time": min(current_metrics.response_time / 5000.0, 1.0),  # 5秒为满分
            "error_rate": min(current_metrics.error_rate / 10.0, 1.0),  # 10%为满分
            "network_latency": min(current_metrics.network_latency / 1000.0, 1.0),  # 1秒为满分
            "database_query_time": min(
                current_metrics.database_query_time / 2000.0,
                1.0,
            ),  # 2秒为满分
            "ui_render_time": min(current_metrics.ui_render_time / 500.0, 1.0),  # 500ms为满分
        }

        # 找出主要瓶颈
        sorted_bottlenecks = sorted(bottleneck_scores.items(), key=lambda x: x[1], reverse=True)

        for metric_name, score in sorted_bottlenecks[:3]:  # 取前3个瓶颈
            if score > 0.7:  # 瓶颈阈值
                bottlenecks[metric_name] = score

                severity = IssueSeverity.CRITICAL if score > 0.9 else IssueSeverity.HIGH
                issue_type = self._get_issue_type_for_metric(metric_name)

                issues.append(
                    PerformanceIssue(
                        issue_type=issue_type,
                        severity=severity,
                        description=f"{metric_name}是主要性能瓶颈 (分数: {score:.2f})",
                        current_value=getattr(current_metrics, metric_name),
                        threshold_value=0.7,
                        optimization_types=self._get_optimization_types_for_metric(metric_name),
                        metadata={"bottleneck_score": score},
                    )
                )

                recommendations.append(f"优先优化{metric_name}以提升整体性能")

        execution_time = time.time() - start_time
        # Heuristic confidence (monitoring-only): derived from data volume and issue signals.
        # Hard constraint: do not present fabricated certainty; keep it evidence-shaped.
        data_points = len(self._metrics_history)
        confidence = self._calculate_confidence(issues, data_points=data_points)

        return AnalysisResult(
            analysis_type=AnalysisType.BOTTLENECK_ANALYSIS,
            issues=issues,
            recommendations=recommendations,
            confidence=confidence,
            execution_time=execution_time,
            metadata={
                "bottlenecks": bottlenecks,
                "confidence_kind": "heuristic",
                "confidence_inputs": {"data_points": data_points, "issue_count": len(issues)},
            },
        )

    def get_analysis_summary(self) -> dict[str, Any]:
        """获取分析摘要"""
        with self._lock:
            if not self._metrics_history:
                return {"status": "no_data", "message": "暂无性能数据"}

            # 执行所有分析
            current_analysis = self.analyze_current_performance()
            trend_analysis = self.analyze_trends()
            anomaly_analysis = self.detect_anomalies()
            bottleneck_analysis = self.analyze_bottlenecks()

            # 汇总结果
            all_issues = (
                current_analysis.issues
                + trend_analysis.issues
                + anomaly_analysis.issues
                + bottleneck_analysis.issues
            )

            # 按严重程度分类
            issues_by_severity = defaultdict(list)
            for issue in all_issues:
                issues_by_severity[issue.severity].append(issue)

            # 按优化类型分类
            issues_by_type = defaultdict(list)
            for issue in all_issues:
                for opt_type in issue.optimization_types:
                    issues_by_type[opt_type].append(issue)

            return {
                "status": "analyzed",
                "timestamp": time.time(),
                "total_issues": len(all_issues),
                "critical_issues": len(issues_by_severity[IssueSeverity.CRITICAL]),
                "high_issues": len(issues_by_severity[IssueSeverity.HIGH]),
                "medium_issues": len(issues_by_severity[IssueSeverity.MEDIUM]),
                "low_issues": len(issues_by_severity[IssueSeverity.LOW]),
                "optimization_priorities": {
                    opt_type.value: len(issues) for opt_type, issues in issues_by_type.items()
                },
                "analyses": {
                    "current": current_analysis,
                    "trends": trend_analysis,
                    "anomalies": anomaly_analysis,
                    "bottlenecks": bottleneck_analysis,
                },
                "stats": self._analysis_stats.copy(),
            }

    def _init_default_thresholds(self) -> dict[str, dict[str, float]]:
        """初始化默认阈值"""
        return {
            "cpu_usage": {"high": 70.0, "critical": 90.0},
            "memory_usage": {"high": 80.0, "critical": 95.0},
            "response_time": {"high": 1000.0, "critical": 5000.0},  # ms
            "throughput": {"critical": 10.0},  # req/s
            "error_rate": {"high": 1.0, "critical": 5.0},  # %
            "cache_hit_rate": {"critical": 50.0},  # %
            "network_latency": {"high": 200.0, "critical": 1000.0},  # ms
            "database_query_time": {"high": 500.0, "critical": 2000.0},  # ms
            "ui_render_time": {"high": 100.0, "critical": 500.0},  # ms
        }

    def _init_analysis_functions(self) -> dict[AnalysisType, Callable]:
        """初始化分析函数"""
        return {
            AnalysisType.THRESHOLD_ANALYSIS: self.analyze_current_performance,
            AnalysisType.TREND_ANALYSIS: self.analyze_trends,
            AnalysisType.ANOMALY_DETECTION: self.detect_anomalies,
            AnalysisType.BOTTLENECK_ANALYSIS: self.analyze_bottlenecks,
        }

    def _calculate_trend(self, values: list[float], metric_name: str) -> PerformanceTrend:
        """计算趋势"""
        if len(values) < 2:
            return PerformanceTrend(
                metric_name=metric_name,
                trend_direction="stable",
                trend_strength=0.0,
                slope=0.0,
                r_squared=0.0,
                data_points=len(values),
                time_range=(0.0, 0.0),
            )

        # 简单线性回归
        n = len(values)
        x = list(range(n))

        # 计算斜率
        x_mean = sum(x) / n
        y_mean = sum(values) / n

        numerator = sum((x[i] - x_mean) * (values[i] - y_mean) for i in range(n))
        denominator = sum((x[i] - x_mean) ** 2 for i in range(n))

        slope = numerator / denominator if denominator != 0 else 0.0

        # 计算R²
        y_pred = [slope * (i - x_mean) + y_mean for i in x]
        ss_res = sum((values[i] - y_pred[i]) ** 2 for i in range(n))
        ss_tot = sum((values[i] - y_mean) ** 2 for i in range(n))
        r_squared = 1 - (ss_res / ss_tot) if ss_tot != 0 else 0.0

        # 判断趋势方向和强度
        if abs(slope) < 0.01:
            trend_direction = "stable"
            trend_strength = 0.0
        elif slope > 0:
            trend_direction = "increasing"
            trend_strength = min(abs(slope) * 10, 1.0)
        else:
            trend_direction = "decreasing"
            trend_strength = min(abs(slope) * 10, 1.0)

        return PerformanceTrend(
            metric_name=metric_name,
            trend_direction=trend_direction,
            trend_strength=trend_strength,
            slope=slope,
            r_squared=r_squared,
            data_points=n,
            time_range=(0.0, float(n - 1)),
        )

    def _is_bad_trend(self, metric_name: str, trend: PerformanceTrend) -> bool:
        """判断是否为不良趋势"""
        bad_increasing = [
            "cpu_usage",
            "memory_usage",
            "response_time",
            "error_rate",
            "network_latency",
            "database_query_time",
            "ui_render_time",
        ]
        bad_decreasing = ["throughput", "cache_hit_rate"]

        if trend.trend_strength < 0.3:  # 趋势不明朗
            return False

        if metric_name in bad_increasing and trend.trend_direction == "increasing":
            return True

        if metric_name in bad_decreasing and trend.trend_direction == "decreasing":
            return True

        return False

    def _get_trend_severity(self, trend: PerformanceTrend) -> IssueSeverity:
        """获取趋势严重程度"""
        if trend.trend_strength > 0.8:
            return IssueSeverity.HIGH
        if trend.trend_strength > 0.5:
            return IssueSeverity.MEDIUM
        return IssueSeverity.LOW

    def _get_issue_type_for_metric(self, metric_name: str) -> PerformanceIssueType:
        """根据指标名称获取问题类型"""
        mapping = {
            "cpu_usage": PerformanceIssueType.HIGH_CPU_USAGE,
            "memory_usage": PerformanceIssueType.HIGH_MEMORY_USAGE,
            "response_time": PerformanceIssueType.SLOW_RESPONSE_TIME,
            "throughput": PerformanceIssueType.LOW_THROUGHPUT,
            "error_rate": PerformanceIssueType.HIGH_ERROR_RATE,
            "cache_hit_rate": PerformanceIssueType.LOW_CACHE_HIT_RATE,
            "network_latency": PerformanceIssueType.HIGH_NETWORK_LATENCY,
            "database_query_time": PerformanceIssueType.SLOW_DATABASE_QUERY,
            "ui_render_time": PerformanceIssueType.SLOW_UI_RENDERING,
        }
        return mapping.get(metric_name, PerformanceIssueType.HIGH_CPU_USAGE)

    def _get_optimization_types_for_metric(self, metric_name: str) -> list[OptimizationType]:
        """根据指标名称获取优化类型"""
        mapping = {
            "cpu_usage": [OptimizationType.CPU_USAGE, OptimizationType.CONTAINER],
            "memory_usage": [OptimizationType.MEMORY_USAGE, OptimizationType.CACHE],
            "response_time": [OptimizationType.DATA_LOADING, OptimizationType.DATABASE_IO],
            "throughput": [OptimizationType.DATA_LOADING, OptimizationType.NETWORK_IO],
            "error_rate": [OptimizationType.DATA_LOADING, OptimizationType.DATABASE_IO],
            "cache_hit_rate": [OptimizationType.CACHE],
            "network_latency": [OptimizationType.NETWORK_IO],
            "database_query_time": [OptimizationType.DATABASE_IO],
            "ui_render_time": [OptimizationType.UI_RENDERING],
        }
        return mapping.get(metric_name, [OptimizationType.DATA_LOADING])

    def _calculate_confidence(self, issues: list[PerformanceIssue], data_points: int) -> float:
        """计算分析置信度"""
        if data_points < 5:
            return 0.3
        if data_points < 20:
            return 0.6
        # Base confidence grows with evidence (data points), capped to avoid false certainty.
        base_confidence = min(0.9, 0.2 + min(float(data_points) / 50.0, 1.0) * 0.6)

        # 根据问题数量调整置信度
        if len(issues) == 0:
            return base_confidence * 0.7  # 没有问题时置信度稍低
        return min(base_confidence + len(issues) * 0.05, 1.0)

    def _calculate_trend_confidence(self, trends: dict[str, PerformanceTrend]) -> float:
        """计算趋势分析置信度"""
        if not trends:
            return 0.0

        avg_r_squared = sum(t.r_squared for t in trends.values()) / len(trends)
        avg_data_points = sum(t.data_points for t in trends.values()) / len(trends)

        # 基于R²和数据点数量计算置信度
        confidence = avg_r_squared * 0.7 + min(avg_data_points / 50.0, 1.0) * 0.3
        return min(confidence, 1.0)

    def _cleanup_cache(self) -> None:
        """清理过期缓存"""
        current_time = time.time()
        expired_keys = [
            key
            for key, result in self._analysis_cache.items()
            if current_time - result.timestamp > self._cache_ttl
        ]

        for key in expired_keys:
            del self._analysis_cache[key]


class _PerformanceAnalyzerHolder:
    analyzer: PerformanceAnalyzer | None = None


_PERFORMANCE_ANALYZER_HOLDER = _PerformanceAnalyzerHolder()


def get_performance_analyzer() -> PerformanceAnalyzer:
    """获取性能分析器的单例实例"""
    if _PERFORMANCE_ANALYZER_HOLDER.analyzer is None:
        _PERFORMANCE_ANALYZER_HOLDER.analyzer = PerformanceAnalyzer()
    return _PERFORMANCE_ANALYZER_HOLDER.analyzer
