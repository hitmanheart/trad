"""
文件路径：share/contracts/distribution_risk_contracts.py
文件名：distribution_risk_contracts.py
文件职责：
- 定义出货风险 research-only 共享契约；
- 固定 distribution_risk_fact / distribution_plan_adjustment 的字段与最小校验；
- 避免 T/S/R/D 四轨后续各写各的第二套字段名。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal, TypedDict, cast

from share.contracts.model_version_contracts import (
    DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION,
    DISTRIBUTION_RISK_FACT_SCHEMA_VERSION,
)

DistributionRiskLevel = Literal["low", "medium", "high", "critical"]
DistributionConfidenceLevel = Literal["low", "medium", "high"]
DistributionUsageBoundary = Literal["facts_only", "research_only", "formal_candidate", "formal_active"]
DistributionAdjustmentStatus = Literal[
    "baseline_only",
    "final_generated_research_only",
    "final_applied_formal",
    "failed_closed_to_baseline",
]

_RISK_LEVELS = {"low", "medium", "high", "critical"}
_CONFIDENCE_LEVELS = {"low", "medium", "high"}
_USAGE_BOUNDARIES = {"facts_only", "research_only", "formal_candidate", "formal_active"}
_ADJUSTMENT_STATUSES = {
    "baseline_only",
    "final_generated_research_only",
    "final_applied_formal",
    "failed_closed_to_baseline",
}
JsonDict = dict[str, object]

_RISK_LEVEL_BY_VALUE: dict[str, DistributionRiskLevel] = {
    "low": "low",
    "medium": "medium",
    "high": "high",
    "critical": "critical",
}
_CONFIDENCE_LEVEL_BY_VALUE: dict[str, DistributionConfidenceLevel] = {
    "low": "low",
    "medium": "medium",
    "high": "high",
}
_USAGE_BOUNDARY_BY_VALUE: dict[str, DistributionUsageBoundary] = {
    "facts_only": "facts_only",
    "research_only": "research_only",
    "formal_candidate": "formal_candidate",
    "formal_active": "formal_active",
}
_ADJUSTMENT_STATUS_BY_VALUE: dict[str, DistributionAdjustmentStatus] = {
    "baseline_only": "baseline_only",
    "final_generated_research_only": "final_generated_research_only",
    "final_applied_formal": "final_applied_formal",
    "failed_closed_to_baseline": "failed_closed_to_baseline",
}

DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS: tuple[str, ...] = (
    "distribution_risk_score",
    "confidence_score",
    "rolling_3d_distribution_risk_score_mean",
    "rolling_3d_distribution_risk_score_max",
    "rolling_3d_confidence_score_mean",
    "rolling_3d_high_or_critical_days",
)


class DistributionRiskSourceDatesDict(TypedDict, total=False):
    structure_trade_date: str | None
    dragon_tiger_trade_date: str | None
    market_trade_date: str | None
    market_intraday_confirmation_trade_date: str | None
    fact_generated_at: str | None


class DistributionRiskFactDict(TypedDict, total=False):
    schema_version: str
    producer_version: str
    as_of_date: str
    ts_code: str
    symbol: str
    risk_score: float | None
    risk_level: DistributionRiskLevel
    confidence_score: float
    confidence_level: DistributionConfidenceLevel
    structure_distribution_risk_score: float | None
    dragon_tiger_sell_pressure_score: float | None
    market_confirmation_score: float | None
    market_intraday_confirmation_score: float | None
    hit_reasons: list[str]
    source_dates: DistributionRiskSourceDatesDict
    data_freshness: int | None
    research_only: bool
    formal_use_allowed: bool
    usage_boundary: DistributionUsageBoundary
    metadata: JsonDict
    diagnostics: JsonDict


class DistributionPlanAdjustmentDict(TypedDict, total=False):
    schema_version: str
    as_of_date: str
    baseline_plan_path: str
    final_plan_path: str
    adopted_formal_plan_path: str
    adjustment_status: DistributionAdjustmentStatus
    generated_at: str
    dragon_tiger_data_ready: bool
    adjusted_symbols: list[str]
    blocked_symbols: list[str]
    diff_summary: JsonDict
    reason_summary: list[str]
    risk_snapshot: JsonDict
    usage_boundary: DistributionUsageBoundary
    metadata: JsonDict


def _object_dict(value: object) -> JsonDict:
    if isinstance(value, Mapping):
        return {str(key): item for key, item in value.items()}
    return {}


def _object_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _coerce_optional_float(value: object) -> float | None:
    try:
        if value is None or value == "":
            return None
        if not isinstance(value, str | int | float):
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _coerce_float(value: object, *, default: float = 0.0) -> float:
    parsed = _coerce_optional_float(value)
    return float(parsed if parsed is not None else default)


def _coerce_int(value: object) -> int | None:
    try:
        if value is None or value == "":
            return None
        if not isinstance(value, str | int | float):
            return None
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _coerce_risk_level(value: object) -> DistributionRiskLevel:
    return _RISK_LEVEL_BY_VALUE.get(str(value or "low"), "low")


def _coerce_confidence_level(value: object) -> DistributionConfidenceLevel:
    return _CONFIDENCE_LEVEL_BY_VALUE.get(str(value or "low"), "low")


def _coerce_usage_boundary(
    value: object,
    *,
    default: DistributionUsageBoundary,
) -> DistributionUsageBoundary:
    return _USAGE_BOUNDARY_BY_VALUE.get(str(value or default), default)


def _coerce_adjustment_status(value: object) -> DistributionAdjustmentStatus:
    return _ADJUSTMENT_STATUS_BY_VALUE.get(str(value or "baseline_only"), "baseline_only")


def _coerce_source_dates(value: object) -> DistributionRiskSourceDatesDict:
    if not isinstance(value, Mapping):
        return {}
    return cast(DistributionRiskSourceDatesDict, _object_dict(value))


def _empty_source_dates() -> DistributionRiskSourceDatesDict:
    return {}


@dataclass(frozen=True)
class DistributionRiskFact:
    """研究型出货风险事实；`validate_minimal` 返回可持久化的字段问题码。"""
    as_of_date: str
    ts_code: str
    risk_score: float | None = None
    risk_level: DistributionRiskLevel = "low"
    confidence_score: float = 0.0
    confidence_level: DistributionConfidenceLevel = "low"
    structure_distribution_risk_score: float | None = None
    dragon_tiger_sell_pressure_score: float | None = None
    market_confirmation_score: float | None = None
    hit_reasons: list[str] = field(default_factory=list)
    source_dates: DistributionRiskSourceDatesDict = field(default_factory=_empty_source_dates)
    data_freshness: int | None = None
    usage_boundary: DistributionUsageBoundary = "facts_only"
    metadata: JsonDict = field(default_factory=dict)
    schema_version: str = DISTRIBUTION_RISK_FACT_SCHEMA_VERSION

    def to_dict(self) -> DistributionRiskFactDict:
        return {
            "schema_version": str(self.schema_version),
            "as_of_date": str(self.as_of_date),
            "ts_code": str(self.ts_code),
            "risk_score": self.risk_score,
            "risk_level": self.risk_level,
            "confidence_score": float(self.confidence_score),
            "confidence_level": self.confidence_level,
            "structure_distribution_risk_score": self.structure_distribution_risk_score,
            "dragon_tiger_sell_pressure_score": self.dragon_tiger_sell_pressure_score,
            "market_confirmation_score": self.market_confirmation_score,
            "hit_reasons": [str(item) for item in self.hit_reasons],
            "source_dates": cast(DistributionRiskSourceDatesDict, dict(self.source_dates)),
            "data_freshness": self.data_freshness,
            "usage_boundary": self.usage_boundary,
            "metadata": _object_dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, object] | None) -> DistributionRiskFact:
        data = _object_dict(payload)
        return cls(
            schema_version=str(data.get("schema_version") or DISTRIBUTION_RISK_FACT_SCHEMA_VERSION),
            as_of_date=str(data.get("as_of_date") or ""),
            ts_code=str(data.get("ts_code") or ""),
            risk_score=_coerce_optional_float(data.get("risk_score")),
            risk_level=_coerce_risk_level(data.get("risk_level")),
            confidence_score=_coerce_float(data.get("confidence_score"), default=0.0),
            confidence_level=_coerce_confidence_level(data.get("confidence_level")),
            structure_distribution_risk_score=_coerce_optional_float(data.get("structure_distribution_risk_score")),
            dragon_tiger_sell_pressure_score=_coerce_optional_float(data.get("dragon_tiger_sell_pressure_score")),
            market_confirmation_score=_coerce_optional_float(data.get("market_confirmation_score")),
            hit_reasons=[str(item) for item in _object_list(data.get("hit_reasons")) if str(item).strip()],
            source_dates=_coerce_source_dates(data.get("source_dates")),
            data_freshness=_coerce_int(data.get("data_freshness")),
            usage_boundary=_coerce_usage_boundary(
                data.get("usage_boundary"),
                default="facts_only",
            ),
            metadata=_object_dict(data.get("metadata")),
        )

    def validate_minimal(self) -> list[str]:
        issues: list[str] = []
        if not str(self.schema_version or "").strip():
            issues.append("missing_schema_version")
        if not str(self.as_of_date or "").strip():
            issues.append("missing_as_of_date")
        if not str(self.ts_code or "").strip():
            issues.append("missing_ts_code")
        if self.risk_level not in _RISK_LEVELS:
            issues.append("invalid_risk_level")
        if self.confidence_level not in _CONFIDENCE_LEVELS:
            issues.append("invalid_confidence_level")
        if self.usage_boundary not in _USAGE_BOUNDARIES:
            issues.append("invalid_usage_boundary")
        if not isinstance(self.source_dates, dict):
            issues.append("source_dates_not_dict")
        elif "fact_generated_at" not in self.source_dates:
            issues.append("source_dates_missing:fact_generated_at")
        if self.risk_score is not None and not (0.0 <= float(self.risk_score) <= 100.0):
            issues.append("risk_score_out_of_range")
        if not (0.0 <= float(self.confidence_score) <= 1.0):
            issues.append("confidence_score_out_of_range")
        for field_name, value in (
            ("structure_distribution_risk_score", self.structure_distribution_risk_score),
            ("dragon_tiger_sell_pressure_score", self.dragon_tiger_sell_pressure_score),
            ("market_confirmation_score", self.market_confirmation_score),
        ):
            if value is not None and not (0.0 <= float(value) <= 100.0):
                issues.append(f"{field_name}_out_of_range")
        return issues


@dataclass(frozen=True)
class DistributionPlanAdjustment:
    """研究型计划调整快照；序列化保留基线、最终与正式采纳路径。"""
    as_of_date: str
    baseline_plan_path: str
    adopted_formal_plan_path: str
    adjustment_status: DistributionAdjustmentStatus
    generated_at: str
    dragon_tiger_data_ready: bool
    final_plan_path: str = ""
    adjusted_symbols: list[str] = field(default_factory=list)
    blocked_symbols: list[str] = field(default_factory=list)
    diff_summary: JsonDict = field(default_factory=dict)
    reason_summary: list[str] = field(default_factory=list)
    risk_snapshot: JsonDict = field(default_factory=dict)
    usage_boundary: DistributionUsageBoundary = "research_only"
    metadata: JsonDict = field(default_factory=dict)
    schema_version: str = DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION

    def to_dict(self) -> DistributionPlanAdjustmentDict:
        return {
            "schema_version": str(self.schema_version),
            "as_of_date": str(self.as_of_date),
            "baseline_plan_path": str(self.baseline_plan_path),
            "final_plan_path": str(self.final_plan_path),
            "adopted_formal_plan_path": str(self.adopted_formal_plan_path),
            "adjustment_status": self.adjustment_status,
            "generated_at": str(self.generated_at),
            "dragon_tiger_data_ready": bool(self.dragon_tiger_data_ready),
            "adjusted_symbols": [str(item) for item in self.adjusted_symbols],
            "blocked_symbols": [str(item) for item in self.blocked_symbols],
            "diff_summary": _object_dict(self.diff_summary),
            "reason_summary": [str(item) for item in self.reason_summary],
            "risk_snapshot": _object_dict(self.risk_snapshot),
            "usage_boundary": self.usage_boundary,
            "metadata": _object_dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, object] | None) -> DistributionPlanAdjustment:
        data = _object_dict(payload)
        return cls(
            schema_version=str(data.get("schema_version") or DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION),
            as_of_date=str(data.get("as_of_date") or ""),
            baseline_plan_path=str(data.get("baseline_plan_path") or ""),
            final_plan_path=str(data.get("final_plan_path") or ""),
            adopted_formal_plan_path=str(
                data.get("adopted_formal_plan_path")
                or data.get("default_plan_path_after_apply")
                or ""
            ),
            adjustment_status=_coerce_adjustment_status(data.get("adjustment_status")),
            generated_at=str(data.get("generated_at") or ""),
            dragon_tiger_data_ready=bool(data.get("dragon_tiger_data_ready")),
            adjusted_symbols=[str(item) for item in _object_list(data.get("adjusted_symbols")) if str(item).strip()],
            blocked_symbols=[str(item) for item in _object_list(data.get("blocked_symbols")) if str(item).strip()],
            diff_summary=_object_dict(data.get("diff_summary")),
            reason_summary=[str(item) for item in _object_list(data.get("reason_summary")) if str(item).strip()],
            risk_snapshot=_object_dict(data.get("risk_snapshot")),
            usage_boundary=_coerce_usage_boundary(
                data.get("usage_boundary"),
                default="research_only",
            ),
            metadata=_object_dict(data.get("metadata")),
        )

    def validate_minimal(self) -> list[str]:
        issues: list[str] = []
        if not str(self.schema_version or "").strip():
            issues.append("missing_schema_version")
        if not str(self.as_of_date or "").strip():
            issues.append("missing_as_of_date")
        if not str(self.baseline_plan_path or "").strip():
            issues.append("missing_baseline_plan_path")
        if not str(self.adopted_formal_plan_path or "").strip():
            issues.append("missing_adopted_formal_plan_path")
        if not str(self.generated_at or "").strip():
            issues.append("missing_generated_at")
        if self.adjustment_status not in _ADJUSTMENT_STATUSES:
            issues.append("invalid_adjustment_status")
        if self.usage_boundary not in _USAGE_BOUNDARIES:
            issues.append("invalid_usage_boundary")
        if not isinstance(self.diff_summary, dict):
            issues.append("diff_summary_not_dict")
        if not isinstance(self.risk_snapshot, dict):
            issues.append("risk_snapshot_not_dict")
        return issues


__all__ = [
    "DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION",
    "DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS",
    "DISTRIBUTION_RISK_FACT_SCHEMA_VERSION",
    "DistributionAdjustmentStatus",
    "DistributionConfidenceLevel",
    "DistributionPlanAdjustment",
    "DistributionPlanAdjustmentDict",
    "DistributionRiskFact",
    "DistributionRiskFactDict",
    "DistributionRiskLevel",
    "DistributionRiskSourceDatesDict",
    "DistributionUsageBoundary",
]
