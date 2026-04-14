"""
文件路径：share/contracts/stock_selection_quality_contracts.py
文件名：stock_selection_quality_contracts.py
文件职责：
- 定义 IC/IR 选股质量快照的共享契约；
- 统一训练、UI、索引、云 AI 只读输入使用的数据结构；
- 避免后续 stock_selection_quality 结果字段各写各的。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypedDict

from share.contracts.model_version_contracts import STOCK_SELECTION_QUALITY_SCHEMA_VERSION


class CandidatePoolStatsDict(TypedDict, total=False):
    avg_candidate_count: float
    min_candidate_count: int
    max_candidate_count: int
    coverage_days: int
    total_window_days: int


class HorizonICSummaryDict(TypedDict, total=False):
    horizon_days: int
    rank_ic_mean: float
    rank_ic_std: float
    ic_ir: float
    positive_rate: float
    coverage: float
    sample_days: int


class DecileSpreadSummaryDict(TypedDict, total=False):
    horizon_days: int
    top_decile_avg_return: float
    bottom_decile_avg_return: float
    spread: float
    monotonicity: float


class TopKQualitySummaryDict(TypedDict, total=False):
    horizon_days: int
    k: int
    avg_return: float
    positive_rate: float
    q10_return: float
    max_loss: float
    avg_max_drawdown: float
    worst_max_drawdown: float


class FeatureGroupICSummaryDict(TypedDict, total=False):
    group_name: str
    horizon_days: int
    feature_count: int
    rank_ic_mean: float
    ic_ir: float
    positive_rate: float


class TraderQualitySnapshotDict(TypedDict, total=False):
    trader_type: str
    candidate_pool_stats: CandidatePoolStatsDict
    rank_ic_by_horizon: dict[str, HorizonICSummaryDict]
    decile_spread_by_horizon: dict[str, DecileSpreadSummaryDict]
    topk_quality_by_horizon: dict[str, TopKQualitySummaryDict]
    feature_group_ic_by_horizon: dict[str, dict[str, FeatureGroupICSummaryDict]]
    ic_decay_summary: str
    diagnostics: dict[str, Any]


class StockSelectionQualitySnapshotDict(TypedDict, total=False):
    schema_version: str
    quality_run_id: str
    generated_at: str
    as_of_date: str
    window_start: str
    window_end: str
    design_version: str
    feature_set_version: str
    label_family_version: str
    training_profile_id: str
    canonical_horizons_days: list[int]
    execution_mode: str
    source: str
    by_trader: dict[str, TraderQualitySnapshotDict]
    metadata: dict[str, Any]


@dataclass
class CandidatePoolStats:
    avg_candidate_count: float = 0.0
    min_candidate_count: int = 0
    max_candidate_count: int = 0
    coverage_days: int = 0
    total_window_days: int = 0

    def to_dict(self) -> CandidatePoolStatsDict:
        return {
            "avg_candidate_count": float(self.avg_candidate_count),
            "min_candidate_count": int(self.min_candidate_count),
            "max_candidate_count": int(self.max_candidate_count),
            "coverage_days": int(self.coverage_days),
            "total_window_days": int(self.total_window_days),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "CandidatePoolStats":
        payload = dict(data or {})
        return cls(
            avg_candidate_count=float(payload.get("avg_candidate_count", 0.0) or 0.0),
            min_candidate_count=int(payload.get("min_candidate_count", 0) or 0),
            max_candidate_count=int(payload.get("max_candidate_count", 0) or 0),
            coverage_days=int(payload.get("coverage_days", 0) or 0),
            total_window_days=int(payload.get("total_window_days", 0) or 0),
        )


@dataclass
class HorizonICSummary:
    horizon_days: int
    rank_ic_mean: float = 0.0
    rank_ic_std: float = 0.0
    ic_ir: float = 0.0
    positive_rate: float = 0.0
    coverage: float = 0.0
    sample_days: int = 0

    def to_dict(self) -> HorizonICSummaryDict:
        return {
            "horizon_days": int(self.horizon_days),
            "rank_ic_mean": float(self.rank_ic_mean),
            "rank_ic_std": float(self.rank_ic_std),
            "ic_ir": float(self.ic_ir),
            "positive_rate": float(self.positive_rate),
            "coverage": float(self.coverage),
            "sample_days": int(self.sample_days),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "HorizonICSummary":
        payload = dict(data or {})
        return cls(
            horizon_days=int(payload.get("horizon_days", 0) or 0),
            rank_ic_mean=float(payload.get("rank_ic_mean", 0.0) or 0.0),
            rank_ic_std=float(payload.get("rank_ic_std", 0.0) or 0.0),
            ic_ir=float(payload.get("ic_ir", 0.0) or 0.0),
            positive_rate=float(payload.get("positive_rate", 0.0) or 0.0),
            coverage=float(payload.get("coverage", 0.0) or 0.0),
            sample_days=int(payload.get("sample_days", 0) or 0),
        )


@dataclass
class DecileSpreadSummary:
    horizon_days: int
    top_decile_avg_return: float = 0.0
    bottom_decile_avg_return: float = 0.0
    spread: float = 0.0
    monotonicity: float = 0.0

    def to_dict(self) -> DecileSpreadSummaryDict:
        return {
            "horizon_days": int(self.horizon_days),
            "top_decile_avg_return": float(self.top_decile_avg_return),
            "bottom_decile_avg_return": float(self.bottom_decile_avg_return),
            "spread": float(self.spread),
            "monotonicity": float(self.monotonicity),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "DecileSpreadSummary":
        payload = dict(data or {})
        return cls(
            horizon_days=int(payload.get("horizon_days", 0) or 0),
            top_decile_avg_return=float(payload.get("top_decile_avg_return", 0.0) or 0.0),
            bottom_decile_avg_return=float(payload.get("bottom_decile_avg_return", 0.0) or 0.0),
            spread=float(payload.get("spread", 0.0) or 0.0),
            monotonicity=float(payload.get("monotonicity", 0.0) or 0.0),
        )


@dataclass
class TopKQualitySummary:
    horizon_days: int
    k: int = 10
    avg_return: float = 0.0
    positive_rate: float = 0.0
    q10_return: float = 0.0
    max_loss: float = 0.0
    avg_max_drawdown: float = 0.0
    worst_max_drawdown: float = 0.0

    def to_dict(self) -> TopKQualitySummaryDict:
        return {
            "horizon_days": int(self.horizon_days),
            "k": int(self.k),
            "avg_return": float(self.avg_return),
            "positive_rate": float(self.positive_rate),
            "q10_return": float(self.q10_return),
            "max_loss": float(self.max_loss),
            "avg_max_drawdown": float(self.avg_max_drawdown),
            "worst_max_drawdown": float(self.worst_max_drawdown),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "TopKQualitySummary":
        payload = dict(data or {})
        return cls(
            horizon_days=int(payload.get("horizon_days", 0) or 0),
            k=int(payload.get("k", 10) or 10),
            avg_return=float(payload.get("avg_return", 0.0) or 0.0),
            positive_rate=float(payload.get("positive_rate", 0.0) or 0.0),
            q10_return=float(payload.get("q10_return", 0.0) or 0.0),
            max_loss=float(payload.get("max_loss", 0.0) or 0.0),
            avg_max_drawdown=float(payload.get("avg_max_drawdown", 0.0) or 0.0),
            worst_max_drawdown=float(payload.get("worst_max_drawdown", 0.0) or 0.0),
        )


@dataclass
class FeatureGroupICSummary:
    group_name: str
    horizon_days: int
    feature_count: int = 0
    rank_ic_mean: float = 0.0
    ic_ir: float = 0.0
    positive_rate: float = 0.0

    def to_dict(self) -> FeatureGroupICSummaryDict:
        return {
            "group_name": str(self.group_name),
            "horizon_days": int(self.horizon_days),
            "feature_count": int(self.feature_count),
            "rank_ic_mean": float(self.rank_ic_mean),
            "ic_ir": float(self.ic_ir),
            "positive_rate": float(self.positive_rate),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "FeatureGroupICSummary":
        payload = dict(data or {})
        return cls(
            group_name=str(payload.get("group_name", "") or ""),
            horizon_days=int(payload.get("horizon_days", 0) or 0),
            feature_count=int(payload.get("feature_count", 0) or 0),
            rank_ic_mean=float(payload.get("rank_ic_mean", 0.0) or 0.0),
            ic_ir=float(payload.get("ic_ir", 0.0) or 0.0),
            positive_rate=float(payload.get("positive_rate", 0.0) or 0.0),
        )


@dataclass
class TraderQualitySnapshot:
    trader_type: str
    candidate_pool_stats: CandidatePoolStats = field(default_factory=CandidatePoolStats)
    rank_ic_by_horizon: dict[str, HorizonICSummary] = field(default_factory=dict)
    decile_spread_by_horizon: dict[str, DecileSpreadSummary] = field(default_factory=dict)
    topk_quality_by_horizon: dict[str, TopKQualitySummary] = field(default_factory=dict)
    feature_group_ic_by_horizon: dict[str, dict[str, FeatureGroupICSummary]] = field(default_factory=dict)
    ic_decay_summary: str = ""
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> TraderQualitySnapshotDict:
        return {
            "trader_type": str(self.trader_type),
            "candidate_pool_stats": self.candidate_pool_stats.to_dict(),
            "rank_ic_by_horizon": {str(k): v.to_dict() for k, v in self.rank_ic_by_horizon.items()},
            "decile_spread_by_horizon": {str(k): v.to_dict() for k, v in self.decile_spread_by_horizon.items()},
            "topk_quality_by_horizon": {str(k): v.to_dict() for k, v in self.topk_quality_by_horizon.items()},
            "feature_group_ic_by_horizon": {
                str(horizon_key): {str(group_name): summary.to_dict() for group_name, summary in group_map.items()}
                for horizon_key, group_map in self.feature_group_ic_by_horizon.items()
            },
            "ic_decay_summary": str(self.ic_decay_summary),
            "diagnostics": dict(self.diagnostics),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "TraderQualitySnapshot":
        payload = dict(data or {})
        rank_ic_payload = payload.get("rank_ic_by_horizon") if isinstance(payload.get("rank_ic_by_horizon"), dict) else {}
        decile_payload = payload.get("decile_spread_by_horizon") if isinstance(payload.get("decile_spread_by_horizon"), dict) else {}
        topk_payload = payload.get("topk_quality_by_horizon") if isinstance(payload.get("topk_quality_by_horizon"), dict) else {}
        feature_group_payload = (
            payload.get("feature_group_ic_by_horizon")
            if isinstance(payload.get("feature_group_ic_by_horizon"), dict)
            else {}
        )
        return cls(
            trader_type=str(payload.get("trader_type", "") or ""),
            candidate_pool_stats=CandidatePoolStats.from_dict(
                payload.get("candidate_pool_stats") if isinstance(payload.get("candidate_pool_stats"), dict) else {}
            ),
            rank_ic_by_horizon={
                str(key): HorizonICSummary.from_dict(value if isinstance(value, dict) else {})
                for key, value in rank_ic_payload.items()
            },
            decile_spread_by_horizon={
                str(key): DecileSpreadSummary.from_dict(value if isinstance(value, dict) else {})
                for key, value in decile_payload.items()
            },
            topk_quality_by_horizon={
                str(key): TopKQualitySummary.from_dict(value if isinstance(value, dict) else {})
                for key, value in topk_payload.items()
            },
            feature_group_ic_by_horizon={
                str(horizon_key): {
                    str(group_name): FeatureGroupICSummary.from_dict(group_value if isinstance(group_value, dict) else {})
                    for group_name, group_value in (group_payload.items() if isinstance(group_payload, dict) else [])
                }
                for horizon_key, group_payload in feature_group_payload.items()
            },
            ic_decay_summary=str(payload.get("ic_decay_summary", "") or ""),
            diagnostics=dict(payload.get("diagnostics") or {}),
        )


@dataclass
class StockSelectionQualitySnapshot:
    quality_run_id: str
    generated_at: str
    as_of_date: str
    window_start: str
    window_end: str
    design_version: str
    feature_set_version: str
    label_family_version: str
    training_profile_id: str
    canonical_horizons_days: list[int] = field(default_factory=list)
    execution_mode: str = "manual"
    source: str = "ssot_cross_section_ranker_groups"
    by_trader: dict[str, TraderQualitySnapshot] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    schema_version: str = STOCK_SELECTION_QUALITY_SCHEMA_VERSION

    def to_dict(self) -> StockSelectionQualitySnapshotDict:
        return {
            "schema_version": str(self.schema_version),
            "quality_run_id": str(self.quality_run_id),
            "generated_at": str(self.generated_at),
            "as_of_date": str(self.as_of_date),
            "window_start": str(self.window_start),
            "window_end": str(self.window_end),
            "design_version": str(self.design_version),
            "feature_set_version": str(self.feature_set_version),
            "label_family_version": str(self.label_family_version),
            "training_profile_id": str(self.training_profile_id),
            "canonical_horizons_days": [int(x) for x in self.canonical_horizons_days],
            "execution_mode": str(self.execution_mode),
            "source": str(self.source),
            "by_trader": {str(key): value.to_dict() for key, value in self.by_trader.items()},
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "StockSelectionQualitySnapshot":
        payload = dict(data or {})
        by_trader_payload = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
        return cls(
            schema_version=str(payload.get("schema_version") or STOCK_SELECTION_QUALITY_SCHEMA_VERSION),
            quality_run_id=str(payload.get("quality_run_id", "") or ""),
            generated_at=str(payload.get("generated_at", "") or ""),
            as_of_date=str(payload.get("as_of_date", "") or ""),
            window_start=str(payload.get("window_start", "") or ""),
            window_end=str(payload.get("window_end", "") or ""),
            design_version=str(payload.get("design_version", "") or ""),
            feature_set_version=str(payload.get("feature_set_version", "") or ""),
            label_family_version=str(payload.get("label_family_version", "") or ""),
            training_profile_id=str(payload.get("training_profile_id", "") or ""),
            canonical_horizons_days=[int(x) for x in list(payload.get("canonical_horizons_days") or [])],
            execution_mode=str(payload.get("execution_mode", "manual") or "manual"),
            source=str(payload.get("source", "ssot_cross_section_ranker_groups") or "ssot_cross_section_ranker_groups"),
            by_trader={
                str(trader_type): TraderQualitySnapshot.from_dict(node if isinstance(node, dict) else {})
                for trader_type, node in by_trader_payload.items()
            },
            metadata=dict(payload.get("metadata") or {}),
        )


__all__ = [
    "CandidatePoolStats",
    "CandidatePoolStatsDict",
    "DecileSpreadSummary",
    "DecileSpreadSummaryDict",
    "FeatureGroupICSummary",
    "FeatureGroupICSummaryDict",
    "HorizonICSummary",
    "HorizonICSummaryDict",
    "STOCK_SELECTION_QUALITY_SCHEMA_VERSION",
    "StockSelectionQualitySnapshot",
    "StockSelectionQualitySnapshotDict",
    "TopKQualitySummary",
    "TopKQualitySummaryDict",
    "TraderQualitySnapshot",
    "TraderQualitySnapshotDict",
]
