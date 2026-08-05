"""评估契约数据类定义（SSOT）

定义 UnifiedTrainingEvaluator 的标准化输入/输出契约，确保：
- 不同评估来源（SSOT evaluator / BACKTEST / UNIFIED / RL_UNIFIED）对外暴露同一套 I/O；
- 所有业务/证据模块都通过 `UnifiedTrainingEvaluator.evaluate(EvaluationRequest)` 进入评估（单入口，防脑裂）。

设计原则：
1. 接口稳定（迁移期）- 以契约为准，避免隐式“兼容逻辑”长期堆积
2. 类型安全 - 使用严格的类型注解
3. 可扩展性 - 支持新增指标和配置项
4. 契约先行 - 明确输入输出格式

注意：本文件已完成指标体系统一，移除了BasePerformanceMetrics和ContextualPerformanceMetrics
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone

import pandas as pd

from share.utils.json_mapping import as_json_dict as _json_dict
from share.utils.utc_time import utc_now

from .evaluation_enums import EvaluationMode, EvaluatorType, MetricType
from .unified_evaluator_schema import MetricValue, PerformanceMetrics

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
FORMAL_CURRENT_ORDER_REPLAY_MODE = "formal_current_order_based_v1"
POLICY_RAW_ORDER_REPLAY_MODE = "policy_raw_order_based_v1"


def _coerce_performance_metrics(value: object) -> PerformanceMetrics | None:
    if value is None or isinstance(value, PerformanceMetrics):
        return value
    if isinstance(value, Mapping):
        metric_values = {
            field_name: value[field_name]
            for field_name in PerformanceMetrics.field_names()
            if field_name in value
        }
        return PerformanceMetrics(**metric_values)
    raise TypeError("performance_metrics must be PerformanceMetrics, mapping, or None")




def _str_or_default(value: object, default: str) -> str:
    return str(value) if isinstance(value, str) else default


def _float_or_default(value: object, default: float) -> float:
    try:
        return float(value) if isinstance(value, (str, int, float)) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _int_or_default(value: object, default: int) -> int:
    try:
        return int(value) if isinstance(value, (str, int, float)) else default
    except (TypeError, ValueError, OverflowError):
        return default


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
    symbol: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    initial_capital: float = 100000.0

    # Execution control (legacy contracts)
    timeout_threshold: int = 300
    max_retries: int = 3

    # 评估参数
    benchmark_symbol: str | None = None
    risk_free_rate: float = 0.03

    # 回测配置
    # 说明：
    # - 本字段默认值仅作为“契约兜底”，长期 SSOT 在 config.backtest.{commission, slippage}。
    # - 本仓库用户已明确佣金口径：万分之 1.2 = 0.00012（请勿再用旧默认值覆盖）。
    # - 滑点按 2bp 近似：0.0002（如需调整请改 config/config.json）。
    commission: float = 0.00012
    slippage: float = 0.0002

    # 策略配置
    strategy_config: JsonDict = field(default_factory=dict)

    # 评估器特定配置
    evaluator_specific_config: JsonDict = field(default_factory=dict)

    # 输出配置
    save_portfolio_history: bool = True
    save_trade_history: bool = True
    generate_report: bool = True

    # 元数据
    metadata: JsonDict = field(default_factory=dict)

    def __post_init__(self) -> None:
        """后处理验证"""
        if not self.strategy_config:
            self.strategy_config = {}
        if not self.evaluator_specific_config:
            self.evaluator_specific_config = {}
        if not self.metadata:
            self.metadata = {}


@dataclass
class EvaluationResult:
    """统一评估结果（PerformanceMetrics 由 unified_evaluator_schema 定义）。"""

    # 基础信息
    evaluator_type: EvaluatorType
    evaluation_mode: EvaluationMode
    symbol: str = ""
    start_date: str = ""
    end_date: str = ""
    success: bool = True
    error_message: str = ""

    # 性能指标（统一使用 PerformanceMetrics；__post_init__ 兼容历史 dict 输入）
    performance_metrics: PerformanceMetrics | None = None
    execution_time: float = 0.0
    memory_usage: float = 0.0
    warnings: list[str] = field(default_factory=list)

    # 综合评分组件（保留用于向后兼容）
    fitness_components: dict[str, float] = field(default_factory=dict)

    # 兼容字段：部分调用方/测试会直接传入 overall_fitness
    overall_fitness: float = 0.0

    # 历史数据
    portfolio_history: JsonRows = field(default_factory=list)
    trade_history: JsonRows = field(default_factory=list)

    # 时间信息
    timestamp: datetime | None = None
    evaluation_start_time: datetime | None = None
    evaluation_end_time: datetime | None = None
    evaluation_duration_seconds: float = 0.0

    # 元数据和调试信息
    metadata: JsonDict = field(default_factory=dict)
    debug_info: JsonDict = field(default_factory=dict)

    def __post_init__(self) -> None:
        """后处理计算"""
        if not self.fitness_components:
            self.fitness_components = {}
        if not self.metadata:
            self.metadata = {}
        if not self.debug_info:
            self.debug_info = {}
        if not self.warnings:
            self.warnings = []

        self.performance_metrics = _coerce_performance_metrics(self.performance_metrics)

        # 兼容：如果未显式提供 overall_fitness，但 performance_metrics 携带该字段，则同步
        try:
            if (
                (self.overall_fitness == 0.0)
                and self.performance_metrics
                and hasattr(self.performance_metrics, "overall_fitness")
            ):
                self.overall_fitness = float(self.performance_metrics.overall_fitness)
        except (TypeError, ValueError, OverflowError):
            pass

        # 追踪时间戳：兼容 str/缺省
        if isinstance(self.timestamp, str):
            try:
                self.timestamp = datetime.fromisoformat(self.timestamp)
            except (TypeError, ValueError):
                self.timestamp = None
        if isinstance(self.timestamp, datetime) and self.timestamp.tzinfo is None:
            self.timestamp = self.timestamp.replace(tzinfo=timezone.utc)
        if self.timestamp is None:
            self.timestamp = utc_now()

        # 确保错误信息为字符串（契约期望空字符串表示无错误）
        if self.error_message is None:
            if not self.success:
                self.error_message = ""
        elif not isinstance(self.error_message, str):
            self.error_message = str(self.error_message)

        # 如果performance_metrics为None，创建默认实例
        if self.performance_metrics is None:
            self.performance_metrics = PerformanceMetrics()

    # ==================== 原有方法保持不变 ====================

    def to_dict(self) -> JsonDict:
        """转换为字典格式"""
        metrics_payload = None
        categorized_metrics = None
        category_scores = None
        if self.performance_metrics:
            metrics_payload = self.performance_metrics.to_dict()
            categorized_metrics = self.performance_metrics.to_categorized_dict()
            aggregate = self.performance_metrics.aggregate_by_metric_type()
            category_scores = {
                metric_type.value: score for metric_type, score in aggregate.items()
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
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "evaluation_start_time": (
                self.evaluation_start_time.isoformat() if self.evaluation_start_time else None
            ),
            "evaluation_end_time": (
                self.evaluation_end_time.isoformat() if self.evaluation_end_time else None
            ),
            "evaluation_duration_seconds": self.evaluation_duration_seconds,
            "metadata": self.metadata,
            "debug_info": self.debug_info,
            # 增强的MetricType驱动存储信息
            "metric_type_summary": (
                self.performance_metrics.get_category_summary() if self.performance_metrics else {}
            ),
        }

    def get_metrics_by_type(self, metric_type: MetricType) -> dict[str, MetricValue]:
        """按指标类型获取指标字典。"""
        if not self.performance_metrics:
            return {}
        categorized = self.performance_metrics.to_categorized_dict(serialize_keys=False)
        metrics = categorized.get(metric_type)
        return metrics if metrics is not None else {}

    def get_metric_category_scores(self) -> dict[MetricType, float]:
        """获取各指标类型的聚合得分。"""
        if not self.performance_metrics:
            return {}
        return self.performance_metrics.aggregate_by_metric_type()

    # 兼容别名：部分调用方使用 result.metrics 访问性能指标
    @property
    def metrics(self) -> object:
        return self.performance_metrics

    @metrics.setter
    def metrics(self, value: PerformanceMetrics | Mapping[str, object] | None) -> None:
        self.performance_metrics = _coerce_performance_metrics(value)


@dataclass
class EvaluationRequest:
    """评估请求"""

    config: EvaluationConfig
    request_id: str | None = None
    timestamp: datetime | None = None
    strategy_instance: object | None = None
    market_data: pd.DataFrame | None = None
    population_phenotypes: JsonRows = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.population_phenotypes:
            self.population_phenotypes = []
        if self.timestamp is None:
            self.timestamp = utc_now()


@dataclass
class EvaluationResponse:
    """评估响应"""

    result: EvaluationResult
    request_id: str | None = None
    timestamp: datetime | None = None
    processing_time: float = 0.0
    status: str = "completed"
    metadata: JsonDict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.timestamp is None:
            self.timestamp = utc_now()
        if not self.metadata:
            self.metadata = {}
        # 当存在错误消息时自动标记为失败
        if self.result and self.result.error_message:
            self.status = "failed"

    def is_success(self) -> bool:
        """检查评估是否成功"""
        return bool(self.result and self.result.success and not self.result.error_message)

    # 兼容旧字段：processing_time_ms
    @property
    def processing_time_ms(self) -> float:
        return self.processing_time * 1000.0

    @processing_time_ms.setter
    def processing_time_ms(self, value: float) -> None:
        # 允许调用方继续设置毫秒字段
        try:
            self.processing_time = float(value) / 1000.0
        except (TypeError, ValueError, OverflowError):
            self.processing_time = 0.0


# I/O 对齐矩阵类型定义
EvaluationInput = EvaluationRequest | JsonDict
EvaluationOutput = EvaluationResponse | JsonDict


@dataclass
class RLEvaluationConfig(EvaluationConfig):
    """RL 评估专用配置。"""

    n_eval_episodes: int = 10
    deterministic: bool = True
    render: bool = False
    callback: object | None = None
    reward_threshold: float | None = None
    return_episode_rewards: bool = True

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.n_eval_episodes <= 0:
            raise ValueError(f"评估轮数必须大于0，当前值: {self.n_eval_episodes}")


@dataclass
class EnhancedIndividualConfig:
    """增强版个体配置契约。"""

    model_type: str = "PPO"
    learning_rate: float = 3e-4
    batch_size: int = 64
    policy_kwargs: JsonDict = field(
        default_factory=lambda: {
            "net_arch": [64, 64],
            "activation_fn": "tanh",
            "features_extractor_class": None,
            "features_extractor_kwargs": {},
            "normalize_images": True,
            "optimizer_class": None,
            "optimizer_kwargs": {},
        }
    )
    algorithm_kwargs: JsonDict = field(
        default_factory=lambda: {
            "gamma": 0.99,
            "gae_lambda": 0.95,
            "clip_range": 0.2,
            "ent_coef": 0.0,
            "vf_coef": 0.5,
            "max_grad_norm": 0.5,
            "target_kl": None,
            "n_epochs": 10,
            "n_steps": 2048,
        }
    )
    network_arch: JsonDict = field(
        default_factory=lambda: {
            "hidden_sizes": [64, 64],
            "activation": "tanh",
            "dropout_rate": 0.0,
            "layer_norm": False,
            "shared_layers": True,
        }
    )
    hyperparams: JsonDict = field(default_factory=dict)

    def __post_init__(self) -> None:
        valid_models = ["PPO", "A2C", "DQN", "TD3", "DDPG"]
        if self.model_type.upper() not in valid_models:
            raise ValueError(f"不支持的模型类型: {self.model_type}，支持的类型: {valid_models}")
        self.model_type = self.model_type.upper()

        if self.learning_rate <= 0:
            raise ValueError(f"学习率必须大于0，当前值: {self.learning_rate}")
        if self.batch_size <= 0:
            raise ValueError(f"批次大小必须大于0，当前值: {self.batch_size}")

        if self.hyperparams:
            for key, value in self.hyperparams.items():
                if key in ["gamma", "gae_lambda", "clip_range", "ent_coef", "vf_coef"]:
                    self.algorithm_kwargs[key] = value
                elif key in ["net_arch", "activation_fn"]:
                    self.policy_kwargs[key] = value
                elif key in ["hidden_sizes", "activation", "dropout_rate"]:
                    self.network_arch[key] = value

    def to_dict(self) -> JsonDict:
        return {
            "model_type": self.model_type,
            "learning_rate": self.learning_rate,
            "batch_size": self.batch_size,
            "policy_kwargs": self.policy_kwargs,
            "algorithm_kwargs": self.algorithm_kwargs,
            "network_arch": self.network_arch,
            "hyperparams": self.hyperparams,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> "EnhancedIndividualConfig":
        hyperparams = _json_dict(data.get("hyperparams"))

        learning_rate = data.get("learning_rate")
        if learning_rate is None:
            learning_rate = hyperparams.get("learning_rate", 3e-4)

        batch_size = data.get("batch_size")
        if batch_size is None:
            batch_size = hyperparams.get("batch_size", 64)

        return cls(
            model_type=_str_or_default(data.get("model_type"), "PPO"),
            learning_rate=_float_or_default(learning_rate, 3e-4),
            batch_size=_int_or_default(batch_size, 64),
            policy_kwargs=_json_dict(data.get("policy_kwargs")),
            algorithm_kwargs=_json_dict(data.get("algorithm_kwargs")),
            network_arch=_json_dict(data.get("network_arch")),
            hyperparams=hyperparams,
        )


__all__ = [
    "EnhancedIndividualConfig",
    "EvaluationConfig",
    "EvaluationMode",
    "EvaluationRequest",
    "EvaluationResponse",
    "EvaluationResult",
    "EvaluatorType",
    "MetricType",
    "NoveltyMetrics",
    "FORMAL_CURRENT_ORDER_REPLAY_MODE",
    "POLICY_RAW_ORDER_REPLAY_MODE",
    "RLEvaluationConfig",
]
