"""进化监控页面契约定义

定义进化监控系统的数据模型、接口规范和I/O对齐矩阵
确保Web展示层与EvolutionMonitor的数据契约一致性
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Protocol

import pandas as pd

from share.types.business_types import TraderType


class EvolutionVisualizationType(Enum):
    """进化可视化类型"""

    FITNESS_TREND = "fitness_trend"           # 适应度趋势图
    GENERATION_COMPARISON = "generation_comparison"  # 代际对比
    TRIBE_PERFORMANCE = "tribe_performance"   # 部落性能对比
    CONVERGENCE_ANALYSIS = "convergence_analysis"  # 收敛分析
    DIVERSITY_TRACKING = "diversity_tracking"  # 多样性追踪


class EvolutionTimeRange(Enum):
    """进化时间范围"""

    LAST_10_GENERATIONS = "last_10"
    LAST_50_GENERATIONS = "last_50"
    LAST_100_GENERATIONS = "last_100"
    ALL_GENERATIONS = "all"
    CUSTOM_RANGE = "custom"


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
    """部落KPI数据"""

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

    total_generations: int
    active_tribes: list[str]
    best_overall_fitness: float
    best_tribe: str
    convergence_status: str
    diversity_index: float
    last_update: datetime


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

    chart_data: dict[str, Any]
    chart_config: dict[str, Any]
    summary_stats: EvolutionSummaryStats
    metadata: dict[str, Any]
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
        """获取部落KPI"""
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

    def get_diversity_tracking_data(
        self,
        generations: int = 50,
        trader_types: list[TraderType] | None = None,
    ) -> pd.DataFrame:
        """获取多样性追踪数据"""
        ...


class EvolutionVisualizationComponentProtocol(Protocol):
    """进化可视化组件协议"""

    def render_fitness_trend_chart(
        self,
        data: pd.DataFrame,
        config: dict[str, Any],
    ) -> Any:
        """渲染适应度趋势图"""
        ...

    def render_generation_comparison(
        self,
        records: list[EvolutionGenerationRecord],
        config: dict[str, Any],
    ) -> Any:
        """渲染代际对比图"""
        ...

    def render_tribe_performance_radar(
        self,
        kpis: list[EvolutionTribeKPI],
        config: dict[str, Any],
    ) -> Any:
        """渲染部落性能雷达图"""
        ...

    def render_convergence_analysis(
        self,
        data: pd.DataFrame,
        config: dict[str, Any],
    ) -> Any:
        """渲染收敛分析图"""
        ...

    def render_diversity_tracking(
        self,
        data: pd.DataFrame,
        config: dict[str, Any],
    ) -> Any:
        """渲染多样性追踪图"""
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
        """渲染部落对比"""
        ...

    def render_historical_trends(self) -> None:
        """渲染历史趋势"""
        ...


# I/O 对齐矩阵
EVOLUTION_MONITOR_IO_MATRIX = {
    "EvolutionMonitor.performance_archive": {
        "input_fields": ["trader_type", "generation"],
        "output_fields": [
            "generation", "strategy_name", "trader_type", "fitness",
            "total_return", "sharpe_ratio", "win_rate", "max_drawdown",
            "profit_factor", "alpha", "beta", "volatility", "novelty_score",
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
    "EvolutionMonitor.tribe_kpis": {
        "input_fields": [],
        "output_fields": [
            "trader_type", "avg_fitness", "best_fitness", "worst_fitness",
            "fitness_std", "generations_tracked", "improvement_rate", "stability_score",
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
            "visualization_type", "time_range", "trader_types",
            "start_generation", "end_generation", "metrics_filter",
            "show_annotations", "interactive",
        ],
        "output_fields": [],
        "data_type": "EvolutionVisualizationRequest",
        "nullable_fields": [
            "trader_types", "start_generation", "end_generation", "metrics_filter",
        ],
        "constraints": {
            "start_generation": {"min": 0},
            "end_generation": {"min": 0},
        },
    },
    "EvolutionVisualizationResponse": {
        "input_fields": [],
        "output_fields": [
            "chart_data", "chart_config", "summary_stats", "metadata",
            "generation_count", "data_quality_score",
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
    "EvolutionMonitor_to_WebDisplay": {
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
    EvolutionVisualizationType.DIVERSITY_TRACKING: {
        "chart_type": "multi_line",
        "x_axis": "generation",
        "y_axis": ["diversity_index", "novelty_score", "population_variance"],
        "color_scheme": "plasma",
        "show_markers": True,
        "smooth_line": True,
        "annotations": ["diversity_peaks", "convergence_warnings"],
        "dual_y_axis": False,
        "normalize_metrics": True,
    },
}
