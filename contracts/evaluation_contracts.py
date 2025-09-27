"""
评估契约数据类定义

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
from enum import Enum
from typing import TYPE_CHECKING, Any

import pandas as pd

if TYPE_CHECKING:
    from contracts.unified_evaluator_schema import PerformanceMetrics


class EvaluatorType(Enum):
    """评估器类型枚举"""

    SSOT = "ssot_evaluator"
    BACKTEST = "backtest_engine"
    AUTOGEN = "autogen_evaluator"
    UNIFIED = "unified_evaluator"  # 统一评估器
    RL_UNIFIED = "rl_unified_evaluator"  # RL统一评估器
    SUPERVISED_UNIFIED = "supervised_unified_evaluator"  # 监督学习统一评估器


class EvaluationMode(Enum):
    """评估模式枚举 - 完整统一版本（整合111目录标准）

    包含所有评估模式，支持监督学习、强化学习和量化策略的全生命周期评估。
    设计参考111目录的成熟实现，确保功能完整性和向后兼容性。
    """

    # 基础评估模式（监督学习标准）
    TRAINING = "training"  # 训练期评估 - 用于模型训练过程中的性能评估
    VALIDATION = "validation"  # 验证期评估 - 用于模型验证和超参数调优
    TESTING = "testing"  # 测试期评估 - 用于最终模型性能测试
    PRODUCTION = "production"  # 生产环境评估 - 用于实时交易环境的性能监控

    # 强化学习评估模式（111目录标准）
    BACKTEST = "backtest"  # 回测评估 - 基于历史数据的策略回测
    FORWARD_TEST = "forward_test"  # 前向测试 - 基于未来数据的策略验证
    CROSS_VALIDATION = "cross_validation"  # 交叉验证 - K折交叉验证评估
    MONTE_CARLO = "monte_carlo"  # 蒙特卡洛模拟 - 随机模拟评估

    # 扩展评估模式（111目录高级功能）
    LIVE_TRADING = "live_trading"  # 实盘交易评估 - 真实市场环境评估
    PAPER_TRADING = "paper_trading"  # 模拟交易评估 - 模拟交易环境评估
    WALK_FORWARD = "walk_forward"  # 滚动窗口评估 - 时间序列滚动验证
    BOOTSTRAP = "bootstrap"  # 自助法评估 - 统计重采样评估


class MetricType(Enum):
    """指标类型枚举（整合111目录标准）

    定义性能指标的分类体系，支持多维度的策略评估。
    设计参考111目录的成熟分类，确保指标体系的完整性和科学性。
    """

    # 核心指标类型（111目录标准）
    RETURN = "return"  # 收益指标 - 总收益、年化收益、超额收益等
    RISK = "risk"  # 风险指标 - 波动率、最大回撤、VaR等
    EFFICIENCY = "efficiency"  # 效率指标 - 夏普比率、信息比率、卡尔马比率等
    STABILITY = "stability"  # 稳定性指标 - 胜率、盈亏比、连续亏损等
    BEHAVIORAL = "behavioral"  # 行为指标 - 交易频率、持仓时间、换手率等

    # 扩展指标类型（111目录高级功能）
    DRAWDOWN = "drawdown"  # 回撤指标 - 最大回撤、平均回撤、回撤恢复时间等
    CORRELATION = "correlation"  # 相关性指标 - 与基准相关性、Beta系数等
    TIMING = "timing"  # 择时指标 - 择时能力、市场时机把握等
    DIVERSIFICATION = "diversification"  # 分散化指标 - 持仓分散度、行业分布等
    LIQUIDITY = "liquidity"  # 流动性指标 - 成交量、流动性风险等

    # 综合指标类型
    OVERALL = "overall"  # 综合指标 - 整体适应度、综合评分等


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
    performance_metrics: "PerformanceMetrics | None" = None

    # 综合评分组件（保留用于向后兼容）
    fitness_components: dict[str, float] = field(default_factory=dict)

    # 历史数据
    portfolio_history: list[dict[str, Any]] = field(default_factory=list)
    trade_history: list[dict[str, Any]] = field(default_factory=list)

    @property
    def overall_fitness(self) -> float:
        """获取整体适应度，优先从PerformanceMetrics获取，保持向后兼容性"""
        if self.performance_metrics and hasattr(self.performance_metrics, 'overall_fitness'):
            return self.performance_metrics.overall_fitness
        return 0.0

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

        # 如果performance_metrics为None，创建默认实例
        if self.performance_metrics is None:
            # 延迟导入避免循环依赖
            from contracts.unified_evaluator_schema import PerformanceMetrics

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
