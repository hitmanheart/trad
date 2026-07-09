"""策略监控页面契约定义。

定义策略监控只读链的数据模型、接口规范和 I/O 对齐矩阵。
正式实现已收口到 `zservices.governance.evolution_monitor_service.EvolutionMonitorService`；
本文件中的历史 `EvolutionMonitor` 命名仅表示兼容字段语义，不代表仍存在第二套正式实现。
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, EnumMeta, FlagBoundary
from typing import NoReturn, Protocol, overload

import pandas as pd

from share.types.business_types import TraderType

JsonDict = dict[str, object]


@dataclass
class EvolutionCustomTimeRange:
    """自定义进化时间范围载体，用于兼容带起止参数的调用。"""

    start_generation: int | None = None
    end_generation: int | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    value: str = "custom"
    label: str = "custom_range"

    @property
    def is_custom(self) -> bool:
        return True


class EvolutionTimeRangeMeta(EnumMeta):
    """扩展枚举元类，允许通过关键字参数创建自定义时间范围对象。"""

    @overload
    def __call__(cls, value: object, names: None = None) -> NoReturn: ...

    @overload
    def __call__(
        cls,
        value: str,
        names: str | Iterable[str] | Iterable[Iterable[str | object]] | Mapping[str, object],
        *,
        module: str | None = None,
        qualname: str | None = None,
        type: type | None = None,
        start: int = 1,
        boundary: FlagBoundary | None = None,
    ) -> type[Enum]: ...

    @overload
    def __call__(
        cls,
        *,
        start_generation: int | None = None,
        end_generation: int | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> EvolutionCustomTimeRange: ...

    def __call__(cls, value: object = None, names: object = None, **kwargs: object) -> object:
        if kwargs:
            return EvolutionCustomTimeRange(
                start_generation=_optional_int(kwargs.get("start_generation")),
                end_generation=_optional_int(kwargs.get("end_generation")),
                start_time=_optional_datetime(kwargs.get("start_time")),
                end_time=_optional_datetime(kwargs.get("end_time")),
                value="custom",
                label="custom_range",
            )
        if names is None:
            return super().__call__(value)
        if isinstance(value, str) and isinstance(names, str):
            return super().__call__(value, names)
        return super().__call__(value)


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) else None


def _optional_datetime(value: object) -> datetime | None:
    return value if isinstance(value, datetime) else None


class EvolutionVisualizationType(Enum):
    """进化可视化类型"""

    FITNESS_TREND = "fitness_trend"  # 适应度趋势图
    GENERATION_COMPARISON = "generation_comparison"  # 代际对比
    TRIBE_PERFORMANCE = "tribe_performance"  # Trader 性能对比
    CONVERGENCE_ANALYSIS = "convergence_analysis"  # 收敛分析


class EvolutionTimeRange(Enum, metaclass=EvolutionTimeRangeMeta):
    """进化时间范围"""

    LAST_10_GENERATIONS = "last_10"
    LAST_50_GENERATIONS = "last_50"
    LAST_100_GENERATIONS = "last_100"
    ALL_GENERATIONS = "all"
    LAST_24H = "last_24h"
    LAST_7D = "last_7d"
    CUSTOM_RANGE = "custom"

    def __init__(self, value: str):
        # 兼容自定义调用时的起止参数占位
        self.start_generation: int | None = None
        self.end_generation: int | None = None
        self.start_time: datetime | None = None
        self.end_time: datetime | None = None

    def with_range(
        self,
        start_generation: int | None = None,
        end_generation: int | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> EvolutionCustomTimeRange:
        """生成携带具体范围参数的自定义时间范围对象。"""
        return EvolutionCustomTimeRange(
            start_generation=start_generation,
            end_generation=end_generation,
            start_time=start_time,
            end_time=end_time,
            value=self.value if self is not EvolutionTimeRange.CUSTOM_RANGE else "custom",
            label="custom_range",
        )


@dataclass
class EvolutionGenerationRecord:
    """单代进化记录"""

    generation: int
    strategy_name: str
    trader_type: str
    fitness: float
    total_return: float
    sharpe_ratio: float
    win_rate: float
    max_drawdown: float
    profit_factor: float
    alpha: float
    beta: float
    volatility: float
    novelty_score: float
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class EvolutionTribeKPI:
    """Trader KPI 数据"""

    trader_type: str
    avg_fitness: float
    best_fitness: float
    worst_fitness: float
    fitness_std: float
    generations_tracked: int
    improvement_rate: float
    stability_score: float


@dataclass
class EvolutionSummaryStats:
    """进化汇总统计"""

    total_generations: int = 0
    active_tribes: list[str] | int = field(default_factory=list)
    best_fitness: float | None = None
    average_fitness: float | None = None
    best_overall_fitness: float | None = None
    best_tribe: str | None = None
    convergence_status: str | None = None
    convergence_rate: float | None = None
    convergence_generation: int | None = None
    diversity_index: float | None = None
    last_update: datetime | None = None
    last_updated: datetime | None = None
    current_generation: int | None = None
    metadata: JsonDict = field(default_factory=dict)

    def __post_init__(self) -> None:
        # 兼容 active_tribes 传入整数或列表两种形态
        if isinstance(self.active_tribes, int):
            self.active_tribes = ["unknown"] * self.active_tribes if self.active_tribes > 0 else []
        self.active_tribes_count = (
            len(self.active_tribes) if isinstance(self.active_tribes, list) else 0
        )

        # 对齐 best_fitness / best_overall_fitness 双口径
        if self.best_overall_fitness is None and self.best_fitness is not None:
            self.best_overall_fitness = self.best_fitness
        if self.best_fitness is None and self.best_overall_fitness is not None:
            self.best_fitness = self.best_overall_fitness

        # 对齐 last_update / last_updated 双口径
        if self.last_update is None and self.last_updated is not None:
            self.last_update = self.last_updated
        if self.last_updated is None and self.last_update is not None:
            self.last_updated = self.last_update


@dataclass
class EvolutionVisualizationRequest:
    """进化可视化请求"""

    visualization_type: EvolutionVisualizationType
    time_range: EvolutionTimeRange
    trader_types: list[TraderType] | None = None
    start_generation: int | None = None
    end_generation: int | None = None
    metrics_filter: list[str] | None = None
    show_annotations: bool = True
    interactive: bool = True


@dataclass
class EvolutionVisualizationResponse:
    """进化可视化响应"""

    chart_data: JsonDict
    chart_config: JsonDict
    summary_stats: EvolutionSummaryStats
    metadata: JsonDict
    generation_count: int
    data_quality_score: float


class EvolutionDataAdapterProtocol(Protocol):
    """进化数据适配器协议"""

    def get_generation_records(
        self,
        time_range: EvolutionTimeRange,
        trader_types: list[TraderType] | None = None,
        start_generation: int | None = None,
        end_generation: int | None = None,
    ) -> list[EvolutionGenerationRecord]:
        """获取代际记录"""
        ...

    def get_tribe_kpis(self) -> list[EvolutionTribeKPI]:
        """获取 Trader KPI"""
        ...

    def get_summary_stats(self) -> EvolutionSummaryStats:
        """获取汇总统计"""
        ...

    def get_fitness_trend_data(
        self,
        trader_types: list[TraderType] | None = None,
        generations: int = 50,
    ) -> pd.DataFrame:
        """获取适应度趋势数据"""
        ...


class EvolutionVisualizationComponentProtocol(Protocol):
    """进化可视化组件协议"""

    def render_fitness_trend_chart(
        self,
        data: pd.DataFrame,
        config: dict[str, object],
    ) -> object:
        """渲染适应度趋势图"""
        ...

    def render_generation_comparison(
        self,
        records: list[EvolutionGenerationRecord],
        config: dict[str, object],
    ) -> object:
        """渲染代际对比图"""
        ...

    def render_tribe_performance_radar(
        self,
        kpis: list[EvolutionTribeKPI],
        config: dict[str, object],
    ) -> object:
        """渲染 Trader 性能雷达图"""
        ...

    def render_convergence_analysis(
        self,
        data: pd.DataFrame,
        config: dict[str, object],
    ) -> object:
        """渲染收敛分析图"""
        ...


class EvolutionMonitoringPageProtocol(Protocol):
    """进化监控页面协议"""

    def render_overview_dashboard(self) -> None:
        """渲染概览仪表盘"""
        ...

    def render_detailed_analysis(self) -> None:
        """渲染详细分析"""
        ...

    def render_tribe_comparison(self) -> None:
        """渲染 Trader 对比"""
        ...

    def render_historical_trends(self) -> None:
        """渲染历史趋势"""
        ...


# I/O 对齐矩阵
EVOLUTION_MONITOR_IO_MATRIX = {
    "EvolutionMonitorService.performance_archive": {
        "input_fields": ["trader_type", "generation"],
        "output_fields": [
            "generation",
            "strategy_name",
            "trader_type",
            "fitness",
            "total_return",
            "sharpe_ratio",
            "win_rate",
            "max_drawdown",
            "profit_factor",
            "alpha",
            "beta",
            "volatility",
            "novelty_score",
        ],
        "data_type": "Dict[str, Dict[int, List[Dict]]]",
        "nullable_fields": [],
        "constraints": {
            "fitness": {"min": 0.0, "max": 1.0},
            "generation": {"min": 0},
            "sharpe_ratio": {"min": -10.0, "max": 10.0},
            "win_rate": {"min": 0.0, "max": 1.0},
        },
    },
    "EvolutionMonitorService.tribe_kpis": {
        "input_fields": [],
        "output_fields": [
            "trader_type",
            "avg_fitness",
            "best_fitness",
            "worst_fitness",
            "fitness_std",
            "generations_tracked",
            "improvement_rate",
            "stability_score",
        ],
        "data_type": "pd.DataFrame",
        "nullable_fields": ["improvement_rate", "stability_score"],
        "constraints": {
            "avg_fitness": {"min": 0.0, "max": 1.0},
            "generations_tracked": {"min": 1},
        },
    },
    "EvolutionVisualizationRequest": {
        "input_fields": [
            "visualization_type",
            "time_range",
            "trader_types",
            "start_generation",
            "end_generation",
            "metrics_filter",
            "show_annotations",
            "interactive",
        ],
        "output_fields": [],
        "data_type": "EvolutionVisualizationRequest",
        "nullable_fields": [
            "trader_types",
            "start_generation",
            "end_generation",
            "metrics_filter",
        ],
        "constraints": {
            "start_generation": {"min": 0},
            "end_generation": {"min": 0},
        },
    },
    "EvolutionVisualizationResponse": {
        "input_fields": [],
        "output_fields": [
            "chart_data",
            "chart_config",
            "summary_stats",
            "metadata",
            "generation_count",
            "data_quality_score",
        ],
        "data_type": "EvolutionVisualizationResponse",
        "nullable_fields": [],
        "constraints": {
            "generation_count": {"min": 0},
            "data_quality_score": {"min": 0.0, "max": 1.0},
        },
    },
}

# 数据转换映射
EVOLUTION_DATA_MAPPING = {
    "EvolutionMonitorService_to_WebDisplay": {
        "performance_archive": "EvolutionGenerationRecord",
        "tribe_kpis": "EvolutionTribeKPI",
        "field_mappings": {
            "trader_type.value": "trader_type",
            "performance_metrics.total_return": "total_return",
            "performance_metrics.sharpe_ratio": "sharpe_ratio",
            "performance_metrics.win_rate": "win_rate",
            "performance_metrics.max_drawdown": "max_drawdown",
            "performance_metrics.profit_factor": "profit_factor",
            "performance_metrics.alpha": "alpha",
            "performance_metrics.beta": "beta",
            "performance_metrics.volatility": "volatility",
        },
    },
}

# 历史兼容别名：仅用于平滑测试/文档迁移，不代表仍保留旧正式实现。
EVOLUTION_MONITOR_IO_MATRIX["EvolutionMonitor.performance_archive"] = (
    EVOLUTION_MONITOR_IO_MATRIX["EvolutionMonitorService.performance_archive"]
)
EVOLUTION_MONITOR_IO_MATRIX["EvolutionMonitor.tribe_kpis"] = (
    EVOLUTION_MONITOR_IO_MATRIX["EvolutionMonitorService.tribe_kpis"]
)
EVOLUTION_DATA_MAPPING["EvolutionMonitor_to_WebDisplay"] = (
    EVOLUTION_DATA_MAPPING["EvolutionMonitorService_to_WebDisplay"]
)

# 可视化配置模板
EVOLUTION_VISUALIZATION_CONFIGS = {
    EvolutionVisualizationType.FITNESS_TREND: {
        "chart_type": "line",
        "x_axis": "generation",
        "y_axis": "fitness",
        "color_by": "trader_type",
        "show_markers": True,
        "smooth_line": True,
        "annotations": ["best_fitness", "convergence_points"],
    },
    EvolutionVisualizationType.GENERATION_COMPARISON: {
        "chart_type": "bar",
        "x_axis": "trader_type",
        "y_axis": "fitness",
        "color_scheme": "viridis",
        "show_values": True,
        "sort_by": "fitness",
    },
    EvolutionVisualizationType.TRIBE_PERFORMANCE: {
        "chart_type": "radar",
        "metrics": ["avg_fitness", "stability_score", "improvement_rate"],
        "normalize": True,
        "fill_area": True,
        "show_legend": True,
    },
    EvolutionVisualizationType.CONVERGENCE_ANALYSIS: {
        "chart_type": "multi_line",
        "primary_metric": "fitness",
        "secondary_metrics": ["diversity_index", "novelty_score"],
        "dual_y_axis": True,
        "trend_lines": True,
    },
}
