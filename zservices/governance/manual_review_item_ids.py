"""
文件路径：zservices/governance/manual_review_item_ids.py
文件名：manual_review_item_ids.py
主要功能/职责：
- 统一定义人工审核条目的 item_id 生成口径（Contract First）。
- 目标：避免 zui/zservices 各自拼接 item_id 导致口径漂移，造成"无法 ack/误 ack"的隐患。

约束：
- 仅做纯函数计算；不得触发 I/O；不得引入 zui 依赖。
"""

from __future__ import annotations

from typing import Any


def _report_id_from_payload(payload: dict[str, Any]) -> str:
    """Stable report_id rule used across UI + services."""
    return (
        str(payload.get("run_id") or "").strip()
        or str(payload.get("generated_at") or "").strip()
        or "last"
    )


def promotion_evidence_item_id(payload: dict[str, Any]) -> str:
    """Main promotion evidence manual review item."""
    return f"promotion_evidence:{_report_id_from_payload(payload)}"


def stock_selector_auto_promotion_item_id(payload: dict[str, Any]) -> str:
    """LGBM stock selector auto-promotion notice item."""
    decision = payload.get("decision") if isinstance(payload.get("decision"), dict) else {}
    current_after = payload.get("current_after") if isinstance(payload.get("current_after"), dict) else {}
    version_id = (
        str(decision.get("version_id_after") or "").strip()
        or str(current_after.get("version_id") or "").strip()
        or _report_id_from_payload(payload)
    )
    return f"stock_selector_auto_promotion:{version_id}"


def stock_selector_quality_repair_item_id(payload: dict[str, Any]) -> str:
    """Selector quality repair recommendation item."""
    return f"stock_selector_quality_repair:{_report_id_from_payload(payload)}"


def paper_auto_evolution_item_id(*, window_end: str) -> str:
    """Paper lane auto evolution (TradingPolicy) manual review item."""
    we = str(window_end or "").strip() or "unknown"
    return f"paper_auto_evolution:{we}"


def paper_risk_management_promotion_item_id(*, window_end: str) -> str:
    """Paper lane risk-management overrides promotion manual review item."""
    we = str(window_end or "").strip() or "unknown"
    return f"paper_risk_management_promotion:{we}"


def rl_step_c_bounded_transfer_item_id(payload: dict[str, Any]) -> str:
    """Step C bounded responsibility transfer manual review item."""
    field = str(payload.get("field") or "").strip() or "unknown"
    return f"rl_step_c_bounded_transfer:{field}:{_report_id_from_payload(payload)}"


def distribution_t_track_formal_pre_review_item_id(payload: dict[str, Any]) -> str:
    """T-track formal pre-review manual signoff item."""
    return f"distribution_t_track_formal_pre_review:{_report_id_from_payload(payload)}"


def distribution_d_track_formal_pre_review_item_id(payload: dict[str, Any]) -> str:
    """D-track formal pre-review explanation review item."""
    return f"distribution_d_track_formal_pre_review:{_report_id_from_payload(payload)}"


def distribution_phase5_track_manual_review_item_id(*, payload: dict[str, Any], track_id: str) -> str:
    """Phase 5 track-level manual review item."""
    normalized_track = str(track_id or "").strip() or "unknown"
    return f"distribution_phase5_track_manual_review:{normalized_track}:{_report_id_from_payload(payload)}"


def distribution_r_track_isolated_training_result_item_id(payload: dict[str, Any]) -> str:
    """R-track isolated training result readout review item."""
    return f"distribution_r_track_isolated_training_result:{_report_id_from_payload(payload)}"


__all__ = [
    "promotion_evidence_item_id",
    "stock_selector_auto_promotion_item_id",
    "stock_selector_quality_repair_item_id",
    "paper_auto_evolution_item_id",
    "paper_risk_management_promotion_item_id",
    "rl_step_c_bounded_transfer_item_id",
    "distribution_t_track_formal_pre_review_item_id",
    "distribution_d_track_formal_pre_review_item_id",
    "distribution_phase5_track_manual_review_item_id",
    "distribution_r_track_isolated_training_result_item_id",
]
