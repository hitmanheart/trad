"""
文件路径：zservices/preflight/formal_evidence_summary_profit.py
文件名：formal_evidence_summary_profit.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 profit 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TypedDict

JsonObject = dict[str, object]


def _as_dict(value: object) -> JsonObject:
    return value if isinstance(value, dict) else {}


def _clean_string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item or "") for item in value if str(item or "").strip()]


class ProfitabilityGateCompact(TypedDict):
    status: str
    reason: str
    decision_level: str
    attribution_status: str
    advisory_level: str
    release_mode_guidance: str
    blocks_formal_capital_action: bool
    blocks_readonly_diagnostics: bool
    core_horizons: list[str]
    min_weeks: int


class ProfitLossLayerSummary(TypedDict, total=False):
    dominant_loss_layers: list[str]
    aggregate: JsonObject


class ProfitPathCompact(TypedDict):
    generated_at: str
    scene_type: str
    window_end: str
    headline: str
    loss_layer_status: str
    aggregate: JsonObject
    dominant_loss_layers: list[str]


class ProfitabilitySoftGateReadoutFields(TypedDict):
    profitability_decision_level: str
    profitability_blocks_formal_capital_action: bool
    profitability_soft_advisory: bool
    legacy_profitability_pause_softened: bool


def _build_profitability_gate_compact(
    profitability_gate: Mapping[str, object],
) -> ProfitabilityGateCompact:
    by_horizon = _as_dict(profitability_gate.get("by_horizon"))
    config = _as_dict(profitability_gate.get("config"))
    return {
        "status": str(profitability_gate.get("status") or ""),
        "reason": str(profitability_gate.get("reason") or ""),
        "decision_level": str(profitability_gate.get("decision_level") or ""),
        "attribution_status": str(profitability_gate.get("attribution_status") or ""),
        "advisory_level": str(profitability_gate.get("advisory_level") or ""),
        "release_mode_guidance": str(profitability_gate.get("release_mode_guidance") or ""),
        "blocks_formal_capital_action": False,
        "blocks_readonly_diagnostics": bool(profitability_gate.get("blocks_readonly_diagnostics")),
        "core_horizons": sorted([str(key) for key in list(by_horizon)]),
        "min_weeks": _int_value(config.get("min_weeks")),
    }


def _int_value(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return 0
    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def _extract_profit_loss_layer_summary(profit_path: Mapping[str, object]) -> ProfitLossLayerSummary:
    results = _as_dict(profit_path.get("results"))
    summary = results.get("loss_layer_summary")
    if not isinstance(summary, dict):
        return {}
    out: ProfitLossLayerSummary = {
        "dominant_loss_layers": _clean_string_list(summary.get("dominant_loss_layers")),
    }
    aggregate = summary.get("aggregate")
    if isinstance(aggregate, dict):
        out["aggregate"] = dict(aggregate)
    return out


def _extract_dominant_loss_layers(
    profit_path: Mapping[str, object],
    loss_layer_summary: Mapping[str, object] | None = None,
) -> list[str]:
    summary = loss_layer_summary if isinstance(loss_layer_summary, dict) else _extract_profit_loss_layer_summary(profit_path)
    direct_layers = _clean_string_list(profit_path.get("dominant_loss_layers"))
    if direct_layers:
        return direct_layers
    return _clean_string_list(summary.get("dominant_loss_layers"))


def _build_profit_path_compact(raw: object) -> ProfitPathCompact | None:
    if not isinstance(raw, dict):
        return None
    summary = _as_dict(raw.get("summary"))
    aggregate = _as_dict(raw.get("aggregate"))
    loss_layer_summary = _extract_profit_loss_layer_summary(raw)
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "scene_type": str(raw.get("scene_type") or ""),
        "window_end": str(raw.get("window_end") or ""),
        "headline": str(summary.get("headline") or ""),
        "loss_layer_status": str(summary.get("loss_layer_status") or ""),
        "aggregate": dict(aggregate),
        "dominant_loss_layers": _extract_dominant_loss_layers(raw, loss_layer_summary),
    }


def _build_profitability_soft_gate_readout_fields(
    *,
    profitability_gate: Mapping[str, object],
    promotion_rec: Mapping[str, object],
) -> ProfitabilitySoftGateReadoutFields:
    profitability_decision_level = str(profitability_gate.get("decision_level") or "")
    profitability_soft_advisory = bool(
        str(profitability_gate.get("status") or "") == "fail"
        and profitability_decision_level == "advisory"
        and not bool(profitability_gate.get("blocks_formal_capital_action"))
    )
    legacy_profitability_pause_softened = bool(
        str(promotion_rec.get("decision") or "") == "propose_pause_and_investigate"
        and str(promotion_rec.get("reason") or "") == "profitability_gate_failed"
        and (
            profitability_soft_advisory
            or not bool(profitability_gate.get("blocks_formal_capital_action"))
        )
    )
    return {
        "profitability_decision_level": profitability_decision_level,
        "profitability_blocks_formal_capital_action": False,
        "profitability_soft_advisory": profitability_soft_advisory,
        "legacy_profitability_pause_softened": legacy_profitability_pause_softened,
    }


SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_as_dict",
    "_clean_string_list",
    "_int_value",
    "_build_profitability_gate_compact",
    "_extract_profit_loss_layer_summary",
    "_extract_dominant_loss_layers",
    "_build_profit_path_compact",
    "_build_profitability_soft_gate_readout_fields",
)
