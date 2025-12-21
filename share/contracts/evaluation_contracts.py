"""评估契约数据类定义

定义UnifiedTrainingEvaluator的标准化配置和结果格式，
确保3种评估器（SSOTEvaluator、BacktestEngine、autogen/evaluator.py）
的接口统一和结果格式一致。

设计原则：
1. 向后兼容 - 保持现有评估器接口不变
2. 类型安全 - 使用严格的类型注解
3. 可扩展性 - 支持新增指标和配置项
4. 契约先行 - 明确输入输出格式

注意：本文件已完成指标体系统一，移除了BasePerformanceMetrics和ContextualPerformanceMetrics
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pandas as pd

from .evaluation_enums import EvaluatorType, EvaluationMode, MetricType

# 移除TYPE_CHECKING导入以避免循环依赖
# PerformanceMetrics将在需要时延迟导入
@dataclass
class NoveltyMetrics:
    """新颖性指标"""

    novelty_score: float = 0.5  # 新颖性得分
    diversity_score: float = 0.5  # 多样性得分
    innovation_index: float = 0.5  # 创新指数


@dataclass
class EvaluationConfig:
    """统一评估配置"""

    # 基础配置
    evaluator_type: EvaluatorType
    evaluation_mode: EvaluationMode

    # 数据配置
    symbol: str
    start_date: str
    end_date: str
    initial_capital: float = 100000.0

    # Execution control (legacy contracts)
    timeout_threshold: int = 300
    max_retries: int = 3

    # 评估参数
    benchmark_symbol: str | None = None
    risk_free_rate: float = 0.03

    # 回测配置
    commission: float = 0.001
    slippage: float = 0.001

    # 策略配置
    strategy_config: dict[str, Any] = field(default_factory=dict)

    # 评估器特定配置
    evaluator_specific_config: dict[str, Any] = field(default_factory=dict)

    # 输出配置
    save_portfolio_history: bool = True
    save_trade_history: bool = True
    generate_report: bool = True

    # 元数据
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        """后处理验证"""
        if not self.strategy_config:
            self.strategy_config = {}
        if not self.evaluator_specific_config:
            self.evaluator_specific_config = {}
        if not self.metadata:
            self.metadata = {}


@dataclass
class EvaluationResult:
    """统一评估结果 - 重构版本（仅使用22字段PerformanceMetrics）"""

    # 基础信息
    evaluator_type: EvaluatorType
    evaluation_mode: EvaluationMode
    success: bool = True
    error_message: str | None = None

    # 性能指标（统一使用PerformanceMetrics）
    performance_metrics: Any | None = None

    # 综合评分组件（保留用于向后兼容）
    fitness_components: dict[str, float] = field(default_factory=dict)

    # 兼容字段：部分调用方/测试会直接传入 overall_fitness
    overall_fitness: float = 0.0

    # 历史数据
    portfolio_history: list[dict[str, Any]] = field(default_factory=list)
    trade_history: list[dict[str, Any]] = field(default_factory=list)

    # 时间信息
    evaluation_start_time: datetime | None = None
    evaluation_end_time: datetime | None = None
    evaluation_duration_seconds: float = 0.0

    # 元数据和调试信息
    metadata: dict[str, Any] = field(default_factory=dict)
    debug_info: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        """后处理计算"""
        if not self.fitness_components:
            self.fitness_components = {}
        if not self.metadata:
            self.metadata = {}
        if not self.debug_info:
            self.debug_info = {}

        # 兼容：如果未显式提供 overall_fitness，但 performance_metrics 携带该字段，则同步
        try:
            if (self.overall_fitness == 0.0) and self.performance_metrics and hasattr(self.performance_metrics, "overall_fitness"):
                self.overall_fitness = float(getattr(self.performance_metrics, "overall_fitness"))
        except Exception:
            pass

        # 如果performance_metrics为None，创建默认实例
        if self.performance_metrics is None:
            # 延迟导入避免循环依赖
            from share.contracts.unified_evaluator_schema import PerformanceMetrics

            self.performance_metrics = PerformanceMetrics()

    # ==================== 原有方法保持不变 ====================

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        metrics_payload = None
        categorized_metrics = None
        category_scores = None
        if self.performance_metrics:
            metrics_payload = self.performance_metrics.to_dict()
            categorized_metrics = self.performance_metrics.to_categorized_dict()
            category_scores = {
                metric_type.value: score
                for metric_type, score in self.performance_metrics
                .aggregate_by_metric_type().items()
            }

        return {
            "evaluator_type": self.evaluator_type.value,
            "evaluation_mode": self.evaluation_mode.value,
            "success": self.success,
            "error_message": self.error_message,
            "performance_metrics": metrics_payload,
            "metric_categories": categorized_metrics,
            "metric_category_scores": category_scores,
            "overall_fitness": self.overall_fitness,
            "fitness_components": self.fitness_components,
            "portfolio_history": self.portfolio_history,
            "trade_history": self.trade_history,
            "evaluation_start_time": (
                self.evaluation_start_time.isoformat()
                if self.evaluation_start_time else None
            ),
            "evaluation_end_time": (
                self.evaluation_end_time.isoformat()
                if self.evaluation_end_time else None
            ),
            "evaluation_duration_seconds": self.evaluation_duration_seconds,
            "metadata": self.metadata,
            "debug_info": self.debug_info,
            # 增强的MetricType驱动存储信息
            "metric_type_summary": (
                self.performance_metrics.get_category_summary() if self.performance_metrics else {}
            ),
        }

    def get_metrics_by_type(self, metric_type: MetricType) -> dict[str, Any]:
        """按指标类型获取指标字典。"""
        if not self.performance_metrics:
            return {}
        categorized = self.performance_metrics.to_categorized_dict(serialize_keys=False)
        return categorized.get(metric_type, {})

    def get_metric_category_scores(self) -> dict[MetricType, float]:
        """获取各指标类型的聚合得分。"""
        if not self.performance_metrics:
            return {}
        return self.performance_metrics.aggregate_by_metric_type()


@dataclass
class EvaluationRequest:
    """评估请求"""

    config: EvaluationConfig
    strategy_instance: Any | None = None
    market_data: pd.DataFrame | None = None
    population_phenotypes: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self):
        if not self.population_phenotypes:
            self.population_phenotypes = []


@dataclass
class EvaluationResponse:
    """评估响应"""

    result: EvaluationResult
    request_id: str | None = None
    processing_time_ms: float = 0.0

    def is_success(self) -> bool:
        """检查评估是否成功"""
        return self.result.success and self.result.error_message is None


# I/O 对齐矩阵类型定义
EvaluationInput = EvaluationRequest | dict[str, Any]
EvaluationOutput = EvaluationResponse | dict[str, Any]

# 兼容性类型别名（保持向后兼容）
TrainingEvaluationConfig = EvaluationConfig
TrainingEvaluationResult = EvaluationResult
