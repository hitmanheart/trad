"""统一评估器接口Schema

定义UnifiedTrainingEvaluator的完整接口契约，确保向后兼容性。
注意：EvaluationMode和MetricType已迁移到contracts/evaluation_share.contracts.py统一管理
"""

import datetime
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass
from typing import ClassVar, Literal, TypedDict, overload

import pandas as pd

# 从统一的evaluation_contracts导入枚举
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType, MetricType

MetricValue = int | float
JsonDict = dict[str, object]


class MetricFieldMappingValidation(TypedDict):
    total_fields: int
    expected_fields: int
    duplicate_fields: list[str]
    mapping_consistent: bool
    categories_count: int
    categories: list[str]


class MetricCategorySummary(TypedDict):
    count: int
    sum: MetricValue
    average: float
    min: MetricValue
    max: MetricValue
    fields: list[str]

# === MetricType to PerformanceMetrics field mapping ===
# Enables grouping metrics by MetricType during generation, persistence, and visualization.
METRIC_TYPE_FIELD_MAP: dict[MetricType, tuple[str, ...]] = {
    MetricType.RETURN: (
        "total_return",
        "annualized_return",
        "cumulative_return",
        "profitability_after_fee",
        "offline_eval_window_average_return_20d",
        "alpha",
    ),
    MetricType.RISK: (
        "volatility",
        "var_95",
        "cvar_95",
        "downside_deviation",
        "volatility_adaptation",
    ),
    MetricType.EFFICIENCY: (
        "sharpe_ratio",
        "sortino_ratio",
        "calmar_ratio",
        "information_ratio",
        "trade_efficiency",
        "position_efficiency",
        "mean_reward",
        "value_loss",
        "policy_loss",
    ),
    MetricType.STABILITY: (
        "win_rate",
        "profit_factor",
        "profitable_month_ratio_20d",
        "stability_score",
        "consistency_score",
        "std_reward",
    ),
    MetricType.BEHAVIORAL: (
        "trade_frequency",
        "avg_holding_period",
        "policy_entropy",
        "total_trades",
        "winning_trades",
        "losing_trades",
        "avg_trade_duration",
    ),
    MetricType.DRAWDOWN: (
        "max_drawdown",
        "recovery_factor",
    ),
    MetricType.CORRELATION: (
        "beta",
        "tracking_error",
    ),
    MetricType.TIMING: ("trend_adaptation",),
    MetricType.DIVERSIFICATION: (
        "novelty_score",
        "diversity_score",
        "innovation_index",
    ),
    MetricType.LIQUIDITY: ("turnover_rate", "turnover_cost_ratio"),
    MetricType.OVERALL: ("overall_fitness",),
}

PERFORMANCE_METRIC_FIELDS: tuple[str, ...] = tuple(
    field_name for metric_fields in METRIC_TYPE_FIELD_MAP.values() for field_name in metric_fields
)

FIELD_TO_METRIC_TYPE: dict[str, MetricType] = {
    field_name: metric_type
    for metric_type, metric_fields in METRIC_TYPE_FIELD_MAP.items()
    for field_name in metric_fields
}

if len(set(PERFORMANCE_METRIC_FIELDS)) != len(PERFORMANCE_METRIC_FIELDS):
    raise ValueError("Performance metric fields must be unique across MetricType mapping")


@dataclass
class EvaluationConfig:
    """评估配置Schema"""

    mode: EvaluationMode = EvaluationMode.BACKTEST
    start_date: datetime.datetime | None = None
    end_date: datetime.datetime | None = None
    n_episodes: int = 10
    n_folds: int = 5
    n_simulations: int = 1000
    confidence_level: float = 0.95
    benchmark_symbol: str = "SPY"
    risk_free_rate: float = 0.02
    enable_detailed_analysis: bool = True
    save_results: bool = True
    results_dir: str = "data_cache/evaluation_results"


@dataclass
class PerformanceMetrics:
    """44-field performance metrics schema shared across evaluators.

    The schema encapsulates traditional quant metrics, AI-evolution signals, and RL-specific
    diagnostics. Class-level helpers expose MetricType-based groupings so downstream code can
    generate, persist, and visualise metrics via semantic categories instead of hard-coded lists.
    """

    # Return metrics (3 fields)
    total_return: float = 0.0
    annualized_return: float = 0.0
    cumulative_return: float = 0.0
    profitability_after_fee: float = 0.0
    offline_eval_window_average_return_20d: float = 0.0

    # Risk metrics (5 fields)
    volatility: float = 0.0
    max_drawdown: float = 0.0
    var_95: float = 0.0
    cvar_95: float = 0.0
    downside_deviation: float = 0.0

    # Efficiency metrics (4 fields)
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0
    information_ratio: float = 0.0

    # Stability metrics (5 fields)
    win_rate: float = 0.0
    profit_factor: float = 0.0
    profitable_month_ratio_20d: float = 0.0
    recovery_factor: float = 0.0
    stability_score: float = 0.0
    consistency_score: float = 0.0

    # Behaviour metrics (3 fields)
    trade_frequency: float = 0.0
    avg_holding_period: float = 0.0
    turnover_rate: float = 0.0
    turnover_cost_ratio: float = 0.0

    # Relative metrics (3 fields)
    alpha: float = 0.0
    beta: float = 0.0
    tracking_error: float = 0.0

    # Trade statistics (4 fields)
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    avg_trade_duration: float = 0.0

    # Adaptation metrics (4 fields)
    volatility_adaptation: float = 0.0
    trend_adaptation: float = 0.0
    trade_efficiency: float = 0.0
    position_efficiency: float = 0.0

    # Novelty metrics (3 fields)
    novelty_score: float = 0.0
    diversity_score: float = 0.0
    innovation_index: float = 0.0

    # RL metrics (5 fields)
    mean_reward: float = 0.0
    std_reward: float = 0.0
    policy_entropy: float = 0.0
    value_loss: float = 0.0
    policy_loss: float = 0.0

    # Overall fitness (1 field)
    overall_fitness: float = 0.0

    _FIELD_ORDER: ClassVar[tuple[str, ...]] = PERFORMANCE_METRIC_FIELDS
    _FIELD_TO_METRIC_TYPE: ClassVar[dict[str, MetricType]] = FIELD_TO_METRIC_TYPE
    _METRIC_TYPE_FIELD_MAP: ClassVar[dict[MetricType, tuple[str, ...]]] = METRIC_TYPE_FIELD_MAP

    @classmethod
    def field_names(cls) -> tuple[str, ...]:
        """Return the canonical field order."""
        return cls._FIELD_ORDER

    @classmethod
    def fields_for_metric_type(cls, metric_type: MetricType) -> tuple[str, ...]:
        """Return all fields that belong to the given MetricType."""
        return cls._METRIC_TYPE_FIELD_MAP.get(metric_type, ())

    @classmethod
    def metric_type_for_field(cls, field_name: str) -> MetricType | None:
        """Return the MetricType associated with a field, if any."""
        return cls._FIELD_TO_METRIC_TYPE.get(field_name)

    @classmethod
    def get_metric_types_list(cls) -> list[MetricType]:
        """Get list of all available MetricType categories."""
        return list(cls._METRIC_TYPE_FIELD_MAP.keys())

    @classmethod
    def validate_field_mapping(cls) -> MetricFieldMappingValidation:
        """Validate the field mapping integrity and return diagnostic info."""
        all_fields: set[str] = set()
        duplicate_fields: set[str] = set()

        for _metric_type, fields in cls._METRIC_TYPE_FIELD_MAP.items():
            for field in fields:
                if field in all_fields:
                    duplicate_fields.add(field)
                all_fields.add(field)

        return {
            "total_fields": len(all_fields),
            "expected_fields": len(cls._FIELD_ORDER),
            "duplicate_fields": list(duplicate_fields),
            "mapping_consistent": len(all_fields) == len(cls._FIELD_ORDER),
            "categories_count": len(cls._METRIC_TYPE_FIELD_MAP),
            "categories": [mt.value for mt in cls._METRIC_TYPE_FIELD_MAP.keys()],
        }

    def _get_metric_value(self, field_name: str) -> MetricValue:
        value = getattr(self, field_name)
        if isinstance(value, int | float):
            return value
        raise TypeError(f"Performance metric field must be numeric: {field_name}")

    def iter_metrics(self) -> Iterator[tuple[str, MetricValue]]:
        """Iterate over (field_name, value) pairs in canonical order."""
        for field_name in self._FIELD_ORDER:
            yield field_name, self._get_metric_value(field_name)

    def to_dict(self) -> dict[str, MetricValue]:
        """Serialize metrics as a flat dictionary keyed by field name."""
        return {field_name: self._get_metric_value(field_name) for field_name in self._FIELD_ORDER}

    @overload
    def to_categorized_dict(self, serialize_keys: Literal[True] = True) -> dict[str, dict[str, MetricValue]]: ...

    @overload
    def to_categorized_dict(self, serialize_keys: Literal[False]) -> dict[MetricType, dict[str, MetricValue]]: ...

    def to_categorized_dict(
        self,
        serialize_keys: bool = True,
    ) -> dict[str, dict[str, MetricValue]] | dict[MetricType, dict[str, MetricValue]]:
        """Serialize metrics grouped by MetricType for category-aware consumers."""
        if serialize_keys:
            result_by_name: dict[str, dict[str, MetricValue]] = {}
            for metric_type, field_names in self._METRIC_TYPE_FIELD_MAP.items():
                result_by_name[metric_type.value] = {
                    field_name: self._get_metric_value(field_name) for field_name in field_names
                }
            return result_by_name

        result_by_type: dict[MetricType, dict[str, MetricValue]] = {}
        for metric_type, field_names in self._METRIC_TYPE_FIELD_MAP.items():
            result_by_type[metric_type] = {
                field_name: self._get_metric_value(field_name) for field_name in field_names
            }
        return result_by_type

    def aggregate_by_metric_type(self) -> dict[MetricType, float]:
        """Aggregate numeric values per MetricType (simple sum as default policy)."""
        aggregated: dict[MetricType, float] = {}
        for metric_type, field_names in self._METRIC_TYPE_FIELD_MAP.items():
            values = [getattr(self, field_name) for field_name in field_names]
            numeric_values = [float(value) for value in values if value is not None]
            aggregated[metric_type] = sum(numeric_values) if numeric_values else 0.0
        return aggregated

    def get_metrics_by_category(
        self,
        categories: list[MetricType] | None = None,
    ) -> dict[str, dict[str, MetricValue]]:
        """Get metrics filtered by specific categories.

        Args:
            categories: List of MetricType to filter by. If None, returns all categories.

        Returns:
            Dictionary with category names as keys and their metrics as values.

        """
        if categories is None:
            categories = list(MetricType)

        result: dict[str, dict[str, MetricValue]] = {}
        categorized = self.to_categorized_dict(serialize_keys=True)
        for category in categories:
            category_key = category.value
            if category_key in categorized:
                result[category_key] = categorized[category_key]
        return result

    def get_top_metrics_by_type(self, metric_type: MetricType, top_n: int = 3) -> dict[str, float]:
        """Get top N metrics within a specific MetricType category by absolute value.

        Args:
            metric_type: The MetricType category to filter by
            top_n: Number of top metrics to return

        Returns:
            Dictionary of field names and their values, sorted by absolute value

        """
        field_names = self.fields_for_metric_type(metric_type)
        metrics = {}

        for field_name in field_names:
            value = getattr(self, field_name)
            if value is not None and isinstance(value, (int, float)):
                metrics[field_name] = value

        # Sort by absolute value, descending
        sorted_metrics = sorted(metrics.items(), key=lambda x: abs(x[1]), reverse=True)
        return dict(sorted_metrics[:top_n])

    def get_category_summary(self) -> dict[str, MetricCategorySummary]:
        """Get a comprehensive summary of all metric categories.

        Returns:
            Dictionary with category summaries including count, sum, average, etc.

        """
        summary: dict[str, MetricCategorySummary] = {}

        for metric_type, field_names in self._METRIC_TYPE_FIELD_MAP.items():
            values: list[MetricValue] = []
            for field_name in field_names:
                value = getattr(self, field_name)
                if value is not None and isinstance(value, (int, float)):
                    values.append(value)

            if values:
                summary[metric_type.value] = {
                    "count": len(values),
                    "sum": sum(values),
                    "average": sum(values) / len(values),
                    "min": min(values),
                    "max": max(values),
                    "fields": list(field_names),
                }
            else:
                summary[metric_type.value] = {
                    "count": 0,
                    "sum": 0.0,
                    "average": 0.0,
                    "min": 0.0,
                    "max": 0.0,
                    "fields": list(field_names),
                }

        return summary


@dataclass
class EvaluationResult:
    """评估结果Schema"""

    model_name: str
    evaluation_mode: EvaluationMode
    start_date: datetime.datetime
    end_date: datetime.datetime
    duration_days: int

    # 性能指标
    metrics: PerformanceMetrics

    # 详细数据
    portfolio_history: pd.DataFrame | None = None
    trade_history: list[JsonDict] | None = None
    daily_returns: pd.Series | None = None
    benchmark_returns: pd.Series | None = None

    # 统计信息
    confidence_intervals: dict[str, tuple[float, float]] | None = None
    statistical_tests: JsonDict | None = None

    # 元数据
    evaluation_timestamp: datetime.datetime | None = None
    evaluation_config: EvaluationConfig | None = None

    def __post_init__(self) -> None:
        if self.evaluation_timestamp is None:
            self.evaluation_timestamp = datetime.datetime.now()


class IEvaluator(ABC):
    """统一评估器接口契约（重构后的标准接口）"""

    @abstractmethod
    def evaluate(
        self,
        model_or_engine: object,
        test_data: object,
        config: EvaluationConfig | None = None,
        model_type: str = "auto",
    ) -> EvaluationResult:
        """统一评估接口

        Args:
            model_or_engine: 模型或训练引擎
            test_data: 测试数据
            config: 评估配置
            model_type: 模型类型 ("rl", "supervised", "auto")

        Returns:
            EvaluationResult: 评估结果

        """

    @abstractmethod
    def get_supported_evaluators(self) -> list[EvaluatorType]:
        """获取支持的评估器类型

        Returns:
            List[EvaluatorType]: 支持的评估器类型列表

        """

    @abstractmethod
    def health_check(self) -> JsonDict:
        """健康检查

        Returns:
            dict[str, object]: 健康状态信息

        """

    def get_evaluator_type(self) -> str:
        """非抽象辅助接口，便于调用方识别评估器类型。"""
        return "ievaluator"


# I/O对齐矩阵
IO_ALIGNMENT_MATRIX = {
    "evaluate": {
        "input": {
            "model_or_engine": "object - 模型实例或训练引擎",
            "test_data": "object - 测试数据（gym.Env或Dict）",
            "config": "Optional[EvaluationConfig] - 评估配置",
            "model_type": "str - 模型类型标识",
        },
        "output": {
            "type": "EvaluationResult",
            "fields": {
                "model_name": "str - 模型名称",
                "evaluation_mode": "EvaluationMode - 评估模式",
                "metrics": "PerformanceMetrics - 完整性能指标",
                "portfolio_history": "Optional[pd.DataFrame] - 投资组合历史",
                "trade_history": "Optional[List[Dict]] - 交易历史",
            },
        },
    },
    "get_supported_evaluators": {
        "input": {},
        "output": {"type": "List[EvaluatorType]", "description": "支持的评估器类型列表"},
    },
    "health_check": {
        "input": {},
        "output": {
            "type": "dict[str, object]",
            "description": "健康状态信息",
        },
    },
}
