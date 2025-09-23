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
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

import pandas as pd


class EvaluatorType(Enum):
    """评估器类型枚举"""

    SSOT = "ssot_evaluator"
    BACKTEST = "backtest_engine"
    AUTOGEN = "autogen_evaluator"


class EvaluationMode(Enum):
    """评估模式枚举"""

    TRAINING = "training"  # 训练期评估
    VALIDATION = "validation"  # 验证期评估
    TESTING = "testing"  # 测试期评估
    PRODUCTION = "production"  # 生产环境评估


@dataclass
class BasePerformanceMetrics:
    """基础性能指标"""

    # 收益指标
    total_return: float = 0.0
    annual_return: float = 0.0

    # 风险指标
    max_drawdown: float = 0.0
    volatility: float = 0.0

    # 风险调整收益指标
    sharpe_ratio: float = 0.0
    calmar_ratio: float = 0.0

    # 交易统计
    win_rate: float = 0.0
    profit_factor: float = 0.0
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0


@dataclass
class ContextualPerformanceMetrics:
    """情境性能指标"""

    # 市场适应性
    alpha: float = 0.0  # 超额收益
    beta: float = 1.0  # 市场敏感度

    # 环境适应性
    volatility_adaptation: float = 0.5  # 波动率适应性
    trend_adaptation: float = 0.5  # 趋势适应性

    # 交易效率
    trade_efficiency: float = 0.5
    position_efficiency: float = 0.5

    # 稳定性指标
    consistency_score: float = 0.5
    stability_score: float = 0.5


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
    """统一评估结果"""

    # 基础信息
    evaluator_type: EvaluatorType
    evaluation_mode: EvaluationMode
    success: bool = True
    error_message: str | None = None

    # 性能指标
    base_metrics: BasePerformanceMetrics = field(default_factory=BasePerformanceMetrics)
    contextual_metrics: ContextualPerformanceMetrics = field(
        default_factory=ContextualPerformanceMetrics
    )
    novelty_metrics: NoveltyMetrics = field(default_factory=NoveltyMetrics)

    # 综合评分
    overall_fitness: float = 0.0
    fitness_components: dict[str, float] = field(default_factory=dict)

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

    # ==================== 业务系统兼容性字段（计算属性） ====================
    # 为EvolutionMonitor、StrategySelector等业务系统提供扁平化字段访问

    @property
    def fitness(self) -> float:
        """兼容字段：适应度分数（映射到overall_fitness）"""
        return self.overall_fitness

    @property
    def sharpe_ratio(self) -> float:
        """兼容字段：夏普比率（映射到base_metrics.sharpe_ratio）"""
        return self.base_metrics.sharpe_ratio

    @property
    def total_return(self) -> float:
        """兼容字段：总收益率（映射到base_metrics.total_return）"""
        return self.base_metrics.total_return

    @property
    def max_drawdown(self) -> float:
        """兼容字段：最大回撤（映射到base_metrics.max_drawdown）"""
        return self.base_metrics.max_drawdown

    @property
    def win_rate(self) -> float:
        """兼容字段：胜率（映射到base_metrics.win_rate）"""
        return self.base_metrics.win_rate

    @property
    def trader_fitness(self) -> dict[str, float]:
        """兼容字段：交易者适应度（基于现有指标计算）"""
        return {
            "fitness": self.overall_fitness,
            "total_return": self.base_metrics.total_return,
            "sharpe_ratio": self.base_metrics.sharpe_ratio,
            "max_drawdown": self.base_metrics.max_drawdown,
            "win_rate": self.base_metrics.win_rate,
            "calmar_ratio": self.base_metrics.calmar_ratio,
            "profit_factor": self.base_metrics.profit_factor,
            "total_trades": self.base_metrics.total_trades,
        }

    @property
    def general_performance(self) -> dict[str, float]:
        """兼容字段：基础性能指标（映射到base_metrics的字典形式）"""
        return {
            "total_return": self.base_metrics.total_return,
            "annual_return": self.base_metrics.annual_return,
            "max_drawdown": self.base_metrics.max_drawdown,
            "volatility": self.base_metrics.volatility,
            "sharpe_ratio": self.base_metrics.sharpe_ratio,
            "calmar_ratio": self.base_metrics.calmar_ratio,
            "win_rate": self.base_metrics.win_rate,
            "profit_factor": self.base_metrics.profit_factor,
            "total_trades": self.base_metrics.total_trades,
            "winning_trades": self.base_metrics.winning_trades,
            "losing_trades": self.base_metrics.losing_trades,
        }

    @property
    def contextual_performance(self) -> dict[str, float]:
        """兼容字段：情境性能指标（映射到contextual_metrics的字典形式）"""
        return {
            "alpha": self.contextual_metrics.alpha,
            "beta": self.contextual_metrics.beta,
            "volatility_adaptation": self.contextual_metrics.volatility_adaptation,
            "trend_adaptation": self.contextual_metrics.trend_adaptation,
            "trade_efficiency": self.contextual_metrics.trade_efficiency,
            "position_efficiency": self.contextual_metrics.position_efficiency,
            "consistency_score": self.contextual_metrics.consistency_score,
            "stability_score": self.contextual_metrics.stability_score,
        }

    @property
    def novelty_score(self) -> float:
        """兼容字段：新颖性分数（映射到novelty_metrics.novelty_score）"""
        return self.novelty_metrics.novelty_score

    @property
    def diversity_score(self) -> float:
        """兼容字段：多样性分数（映射到novelty_metrics.diversity_score）"""
        return self.novelty_metrics.diversity_score

    # ==================== 原有方法保持不变 ====================

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "evaluator_type": self.evaluator_type.value,
            "evaluation_mode": self.evaluation_mode.value,
            "success": self.success,
            "error_message": self.error_message,
            "base_metrics": {
                "total_return": self.base_metrics.total_return,
                "annual_return": self.base_metrics.annual_return,
                "max_drawdown": self.base_metrics.max_drawdown,
                "volatility": self.base_metrics.volatility,
                "sharpe_ratio": self.base_metrics.sharpe_ratio,
                "calmar_ratio": self.base_metrics.calmar_ratio,
                "win_rate": self.base_metrics.win_rate,
                "profit_factor": self.base_metrics.profit_factor,
                "total_trades": self.base_metrics.total_trades,
                "winning_trades": self.base_metrics.winning_trades,
                "losing_trades": self.base_metrics.losing_trades,
            },
            "contextual_metrics": {
                "alpha": self.contextual_metrics.alpha,
                "beta": self.contextual_metrics.beta,
                "volatility_adaptation": self.contextual_metrics.volatility_adaptation,
                "trend_adaptation": self.contextual_metrics.trend_adaptation,
                "trade_efficiency": self.contextual_metrics.trade_efficiency,
                "position_efficiency": self.contextual_metrics.position_efficiency,
                "consistency_score": self.contextual_metrics.consistency_score,
                "stability_score": self.contextual_metrics.stability_score,
            },
            "novelty_metrics": {
                "novelty_score": self.novelty_metrics.novelty_score,
                "diversity_score": self.novelty_metrics.diversity_score,
                "innovation_index": self.novelty_metrics.innovation_index,
            },
            "overall_fitness": self.overall_fitness,
            "fitness_components": self.fitness_components,
            "portfolio_history": self.portfolio_history,
            "trade_history": self.trade_history,
            "evaluation_start_time": (
                self.evaluation_start_time.isoformat() if self.evaluation_start_time else None
            ),
            "evaluation_end_time": (
                self.evaluation_end_time.isoformat() if self.evaluation_end_time else None
            ),
            "evaluation_duration_seconds": self.evaluation_duration_seconds,
            "metadata": self.metadata,
            "debug_info": self.debug_info,
        }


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
