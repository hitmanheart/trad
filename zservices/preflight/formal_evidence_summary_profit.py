"""
文件路径：zservices/preflight/formal_evidence_summary_profit.py
文件名：formal_evidence_summary_profit.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 profit 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _build_profitability_gate_compact(profitability_gate: dict[str, Any]) -> dict[str, Any]:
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
        "min_weeks": int(config.get("min_weeks") or 0),
    }


def _extract_profit_loss_layer_summary(profit_path: dict[str, Any]) -> dict[str, Any]:
    results = _as_dict(profit_path.get("results"))
    summary = results.get("loss_layer_summary")
    return summary if isinstance(summary, dict) else {}


def _extract_dominant_loss_layers(
    profit_path: dict[str, Any],
    loss_layer_summary: dict[str, Any] | None = None,
) -> list[str]:
    summary = loss_layer_summary if isinstance(loss_layer_summary, dict) else _extract_profit_loss_layer_summary(profit_path)
    return [
        str(item or "")
        for item in (
            profit_path.get("dominant_loss_layers")
            or summary.get("dominant_loss_layers")
            or []
        )
        if str(item or "").strip()
    ]


def _build_profit_path_compact(raw: Any) -> dict[str, Any] | None:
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
    profitability_gate: dict[str, Any],
    promotion_rec: dict[str, Any],
) -> dict[str, Any]:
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
    "_build_profitability_gate_compact",
    "_extract_profit_loss_layer_summary",
    "_extract_dominant_loss_layers",
    "_build_profit_path_compact",
    "_build_profitability_soft_gate_readout_fields",
)
