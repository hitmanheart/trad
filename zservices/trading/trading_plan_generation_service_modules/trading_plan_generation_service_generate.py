# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py
# 文件: trading_plan_generation_service_generate.py
# 职责: trading_plan_generation_service 的主入口 generate_trading_plan_for_date 实现下沉（主文件保留 thin wrapper 稳定 import/patch surface）。

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
)

_REENTRY_L1_PROBE_POSITION_LIMIT = 0.05
_HELD_ACTION_FORMAL_CANDIDATE_EVIDENCE_LAST = (
    Path("runtime_data") / "tmp" / "held_action_formal_candidate_evidence_last.json"
)
_HELD_ACTION_SAME_DIRECTION_ASSIST_APPLY_CANDIDATE_COMPARE_LAST = (
    Path("runtime_data") / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_last.json"
)
_HELD_ACTION_H3_INDEPENDENT_OVERRIDE_READINESS_LAST = (
    Path("runtime_data") / "tmp" / "held_action_h3_independent_override_readiness_last.json"
)
_PROMOTION_EVIDENCE_LAST = Path("runtime_data") / "promotion_evidence_last.json"
_HELD_ACTION_SIGNAL_ACTION_MODES = {"held_keep", "held_reduce", "held_exit", "held_add"}

if TYPE_CHECKING:  # pragma: no cover
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig


def _plan_inputs() -> Any:
    return import_module(
        "zservices.trading.trading_plan_generation_service_modules."
        "trading_plan_generation_service_generate_plan_inputs"
    )


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _get_runtime_trading_plan_generation_config(
    key_path: str,
    default: Any,
    cfg: TradingPlanGenerationConfig | None = None,
) -> Any:
    # Explicit invocation overrides stay verification-friendly and do not persist SSOT.
    kp = str(key_path or "").strip()
    if kp == "position_sizing.mode_requested":
        v = getattr(cfg, "position_sizing_mode_requested_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "position_sizing.apply_mode_requested":
        v = getattr(cfg, "position_sizing_apply_mode_requested_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "rebalance_scheduler.mode_requested":
        v = getattr(cfg, "rebalance_scheduler_mode_requested_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "rebalance_scheduler.apply_mode_requested":
        v = getattr(cfg, "rebalance_scheduler_apply_mode_requested_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "rebalance_scheduler.max_trade_fraction_per_day":
        v = getattr(cfg, "rebalance_scheduler_max_trade_fraction_per_day_override", None)
        if v is not None:
            return float(v)
    if kp == "exit_policy.apply_mode_requested":
        v = getattr(cfg, "exit_policy_apply_mode_requested_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "exit_policy.horizon_days":
        v = getattr(cfg, "exit_policy_horizon_days_override", None)
        if v is not None:
            return int(v)
    if kp == "exit_policy.require_ack":
        v = getattr(cfg, "exit_policy_require_ack_override", None)
        if v is not None:
            return bool(v)
    if kp == "exit_policy.calibration_path":
        v = getattr(cfg, "exit_policy_calibration_path_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()

    from config.unified_config_v2 import get_config_value

    v = get_config_value(key_path, None)
    if v is not None:
        return v
    return get_config_value(f"trading_plan_generation.{key_path}", default)


def _try_read_json_dict(path: str | Path) -> dict[str, Any] | None:
    try:
        p = Path(path)
        if not p.exists():
            return None
        raw = p.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _norm_path(value: Any) -> str | None:
    s = str(value or "").strip()
    return s.replace("\\", "/") if s else None


def _default_held_action_same_direction_assist_compare_summary() -> dict[str, Any]:
    return {
        "generated_at": "",
        "status": "missing",
        "field": "same_direction_assist_apply_candidate",
        "system_review_status": "missing",
        "formal_apply_candidate_allowed": False,
        "blocking_reason": "same_direction_assist_apply_candidate_compare_missing",
        "headline": "",
        "rollback_plan": "",
        "hard_blockers": [],
        "compare_failures": [],
        "pending_reasons": ["same_direction_assist_apply_candidate_compare_missing"],
        "soft_warnings": ["same_direction_assist_apply_candidate_compare_missing"],
        "candidate_compare": {
            "status": "missing",
            "compare_scope": "same_direction_assist_apply_candidate",
            "structural_contract_ok": False,
            "mainline_semantics_ok": False,
            "attribution_explained": False,
            "new_execution_failures": False,
            "new_drawdown_regression": False,
            "new_turnover_cost_regression": False,
            "new_dominant_loss_layers": [],
            "warning_flags": [],
        },
        "evidence_refs": {},
        "artifacts": {
            "last_path": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json",
            "history_dir": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_history",
        },
    }


def _load_formal_capital_action_control() -> dict[str, Any]:
    promotion = _try_read_json_dict(_PROMOTION_EVIDENCE_LAST)
    if not isinstance(promotion, dict) or not promotion:
        return {
            "status": "missing",
            "formal_capital_action_allowed": False,
            "capital_action_blockers": ["promotion_evidence_missing"],
            "warnings": [],
            "profitability_gate_status": "unknown",
            "profitability_gate_decision_level": "unknown",
            "profitability_gate_attribution_status": "unknown",
            "source_ref": _norm_path(_PROMOTION_EVIDENCE_LAST),
        }
    rec = promotion.get("recommendation") if isinstance(promotion.get("recommendation"), dict) else {}
    gate = promotion.get("profitability_gate") if isinstance(promotion.get("profitability_gate"), dict) else {}
    capital_action_blockers = [
        str(item or "")
        for item in (rec.get("capital_action_blockers") or [])
        if str(item or "").strip()
        and str(item or "").strip()
        not in {"profitability_gate_capital_block", "profitability_gate_failed"}
    ]
    warnings = [str(item or "") for item in (rec.get("warnings") or []) if str(item or "").strip()]
    gate_status = str(gate.get("status") or "unknown")
    gate_decision_level = str(gate.get("decision_level") or ("advisory" if gate_status == "fail" else "unknown"))
    legacy_profitability_only_block = (
        str(rec.get("decision") or "") == "propose_pause_and_investigate"
        and str(rec.get("reason") or "") == "profitability_gate_failed"
    )
    rec_allows_capital = (
        True
        if legacy_profitability_only_block
        else bool(rec.get("formal_capital_action_allowed"))
        if "formal_capital_action_allowed" in rec
        else True
    )
    formal_capital_action_allowed = bool(rec_allows_capital and not capital_action_blockers)
    return {
        "status": "ready",
        "formal_capital_action_allowed": bool(formal_capital_action_allowed),
        "capital_action_blockers": capital_action_blockers,
        "warnings": warnings,
        "profitability_gate_status": gate_status,
        "profitability_gate_decision_level": gate_decision_level,
        "profitability_gate_attribution_status": str(gate.get("attribution_status") or "unknown"),
        "profitability_gate_advisory_level": str(gate.get("advisory_level") or "unknown"),
        "profitability_gate_release_mode_guidance": str(gate.get("release_mode_guidance") or "unknown"),
        "source_ref": _norm_path(_PROMOTION_EVIDENCE_LAST),
    }


def _load_held_action_same_direction_assist_runtime_summary(*, trader_type: str) -> dict[str, Any]:
    try:
        from zservices.preflight.formal_evidence_summary_service import (
            build_held_action_same_direction_assist_apply_candidate_compare_summary,
            build_held_action_same_direction_assist_gate_summary,
        )
        from zservices.preflight.held_action_formal_candidate_evidence_service import (
            build_same_direction_assist_consumer_summary,
        )
    except Exception:
        build_held_action_same_direction_assist_apply_candidate_compare_summary = None
        build_held_action_same_direction_assist_gate_summary = None
        build_same_direction_assist_consumer_summary = None

    evidence_raw = _try_read_json_dict(_HELD_ACTION_FORMAL_CANDIDATE_EVIDENCE_LAST) or {}
    compare_raw = _try_read_json_dict(_HELD_ACTION_SAME_DIRECTION_ASSIST_APPLY_CANDIDATE_COMPARE_LAST) or {}
    offline_eval_raw = _try_read_json_dict(Path("runtime_data") / "trading_plan_offline_eval_last.json") or {}
    promotion_raw = _try_read_json_dict(_PROMOTION_EVIDENCE_LAST) or {}
    profit_path_raw = _try_read_json_dict(Path("runtime_data") / "profit_path_diagnostics_last.json") or {}
    capital_action_control = _load_formal_capital_action_control()

    assist_summary = (
        build_same_direction_assist_consumer_summary(evidence_raw)
        if callable(build_same_direction_assist_consumer_summary)
        else {"status": "missing", "by_trader": {}}
    )
    compare_summary = (
        build_held_action_same_direction_assist_apply_candidate_compare_summary(compare_raw)
        if compare_raw and callable(build_held_action_same_direction_assist_apply_candidate_compare_summary)
        else None
    ) or _default_held_action_same_direction_assist_compare_summary()
    gate_summary = (
        build_held_action_same_direction_assist_gate_summary(
            held_action_formal_candidate_evidence=evidence_raw,
            offline_eval=offline_eval_raw,
            promotion_evidence=promotion_raw,
            profit_path=profit_path_raw,
            held_action_same_direction_assist_apply_candidate_compare=compare_summary,
        )
        if callable(build_held_action_same_direction_assist_gate_summary)
        else None
    ) or {
        "status": "missing",
        "reason": "same_direction_assist_gate_summary_missing",
        "formal_apply_candidate_allowed": False,
        "formal_capital_action_allowed": bool(capital_action_control.get("formal_capital_action_allowed")),
        "system_blockers": [],
        "system_capital_action_blockers": list(capital_action_control.get("capital_action_blockers") or []),
        "system_review_gate": {
            "profitability_gate_status": str(capital_action_control.get("profitability_gate_status") or "unknown"),
            "profitability_gate_decision_level": str(
                capital_action_control.get("profitability_gate_decision_level") or "unknown"
            ),
        },
    }

    by_trader = assist_summary.get("by_trader") if isinstance(assist_summary.get("by_trader"), dict) else {}
    trader_row = by_trader.get(str(trader_type or "").strip()) if isinstance(by_trader.get(str(trader_type or "").strip()), dict) else {}
    eligible_traders = [
        str(item or "") for item in (assist_summary.get("eligible_traders") or []) if str(item or "").strip()
    ]
    blocked_traders = [
        str(item or "") for item in (assist_summary.get("blocked_traders") or []) if str(item or "").strip()
    ]
    compare_formal_apply_candidate_allowed = bool(compare_summary.get("formal_apply_candidate_allowed"))
    gate_formal_apply_candidate_allowed = bool(gate_summary.get("formal_apply_candidate_allowed"))
    formal_capital_action_allowed = bool(gate_summary.get("formal_capital_action_allowed"))
    formal_apply_candidate_allowed = bool(gate_formal_apply_candidate_allowed)
    gate_status = str(gate_summary.get("status") or "missing")
    gate_reason = str(gate_summary.get("reason") or "")
    gate_system_review = gate_summary.get("system_review_gate") if isinstance(gate_summary.get("system_review_gate"), dict) else {}
    effective_system_review_status = (
        "passed"
        if formal_apply_candidate_allowed and gate_status == "passed"
        else str(compare_summary.get("system_review_status") or "missing")
    )
    effective_blocking_reason = (
        ""
        if formal_apply_candidate_allowed and gate_status == "passed"
        else str(
            gate_reason
            or compare_summary.get("blocking_reason")
            or (",".join(gate_summary.get("system_capital_action_blockers") or []) if not formal_capital_action_allowed else "")
            or ""
        )
    )

    return {
        "assist_summary": dict(assist_summary or {}),
        "compare_summary": dict(compare_summary or {}),
        "gate_summary": dict(gate_summary or {}),
        "capital_action_control": dict(capital_action_control or {}),
        "current_stage": str(
            assist_summary.get("current_stage") or assist_summary.get("same_direction_assist_stage") or "h1_formal_candidate"
        ),
        "trader_type": str(trader_type or ""),
        "trader_stage": str(trader_row.get("same_direction_assist_stage") or "h1_formal_candidate"),
        "trader_h2_candidate": bool(trader_row.get("h2_candidate")),
        "trader_block_reason": str(trader_row.get("formal_disabled_with_reason") or ""),
        "compare_formal_apply_candidate_allowed": bool(compare_formal_apply_candidate_allowed),
        "gate_formal_apply_candidate_allowed": bool(gate_formal_apply_candidate_allowed),
        "gate_status": gate_status,
        "formal_capital_action_allowed": bool(formal_capital_action_allowed),
        "formal_apply_candidate_allowed": bool(formal_apply_candidate_allowed),
        "system_review_status": effective_system_review_status,
        "blocking_reason": effective_blocking_reason,
        "eligible_traders": eligible_traders,
        "blocked_traders": blocked_traders,
        "status": str(assist_summary.get("status") or "missing"),
        "source_refs": {
            "formal_candidate_evidence_last": _norm_path(_HELD_ACTION_FORMAL_CANDIDATE_EVIDENCE_LAST),
            "apply_candidate_compare_last": _norm_path(_HELD_ACTION_SAME_DIRECTION_ASSIST_APPLY_CANDIDATE_COMPARE_LAST),
            "promotion_evidence_last": _norm_path(_PROMOTION_EVIDENCE_LAST),
        },
        "profitability_gate_status": str(gate_system_review.get("profitability_gate_status") or "unknown"),
        "profitability_gate_decision_level": str(gate_system_review.get("profitability_gate_decision_level") or "unknown"),
    }


def _is_held_action_signal(signal_row: dict[str, Any] | None) -> bool:
    row = signal_row if isinstance(signal_row, dict) else {}
    seat_action_mode = str(row.get("seat_action_mode") or "").strip().lower()
    if seat_action_mode in _HELD_ACTION_SIGNAL_ACTION_MODES:
        return True
    return isinstance(row.get("held_reasoning_snapshot"), dict)


def _attach_held_action_same_direction_assist_to_signals(
    *,
    signals_list: list[dict[str, Any]],
    trader_type: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    runtime_summary = _load_held_action_same_direction_assist_runtime_summary(trader_type=str(trader_type or "default"))
    compare_summary = runtime_summary.get("compare_summary") if isinstance(runtime_summary.get("compare_summary"), dict) else {}
    gate_summary = runtime_summary.get("gate_summary") if isinstance(runtime_summary.get("gate_summary"), dict) else {}
    trader_h2_candidate = bool(runtime_summary.get("trader_h2_candidate"))
    compare_formal_apply_candidate_allowed = bool(runtime_summary.get("compare_formal_apply_candidate_allowed"))
    gate_formal_apply_candidate_allowed = bool(runtime_summary.get("gate_formal_apply_candidate_allowed"))
    formal_capital_action_allowed = bool(runtime_summary.get("formal_capital_action_allowed"))
    formal_apply_candidate_allowed = bool(runtime_summary.get("formal_apply_candidate_allowed"))
    system_review_status = str(runtime_summary.get("system_review_status") or "missing")
    gate_status = str(runtime_summary.get("gate_status") or "missing")
    blocking_reason = str(runtime_summary.get("blocking_reason") or "")
    trader_block_reason = str(runtime_summary.get("trader_block_reason") or "")
    capital_action_control = (
        runtime_summary.get("capital_action_control") if isinstance(runtime_summary.get("capital_action_control"), dict) else {}
    )

    attached_rows: list[dict[str, Any]] = []
    held_signal_count = 0
    attached_count = 0
    applied_count = 0
    for row in signals_list:
        if not isinstance(row, dict):
            attached_rows.append(row)
            continue
        if not _is_held_action_signal(row):
            attached_rows.append(dict(row))
            continue
        held_signal_count += 1
        applied_to_signal = bool(gate_status == "passed" and formal_apply_candidate_allowed and trader_h2_candidate)
        if not formal_apply_candidate_allowed:
            reason = blocking_reason or "same_direction_assist_apply_candidate_not_allowed"
        elif not trader_h2_candidate:
            reason = f"trader_not_h2_candidate:{trader_block_reason or 'insufficient_trader_readiness'}"
        else:
            reason = "same_direction_assist_ready"
        row_out = dict(row)
        row_out["held_action_same_direction_assist"] = {
            "stage": "h2_same_direction_assist",
            "mode": "same_direction_only",
            "current_stage": str(runtime_summary.get("current_stage") or "h1_formal_candidate"),
            "trader_stage": str(runtime_summary.get("trader_stage") or "h1_formal_candidate"),
            "system_review_status": system_review_status,
            "gate_status": gate_status,
            "compare_formal_apply_candidate_allowed": bool(compare_formal_apply_candidate_allowed),
            "gate_formal_apply_candidate_allowed": bool(gate_formal_apply_candidate_allowed),
            "formal_capital_action_allowed": bool(formal_capital_action_allowed),
            "formal_apply_candidate_allowed": bool(formal_apply_candidate_allowed),
            "trader_h2_candidate": bool(trader_h2_candidate),
            "applied_to_signal": bool(applied_to_signal),
            "reason": str(reason),
            "source_refs": dict(runtime_summary.get("source_refs") or {}),
        }
        attached_rows.append(row_out)
        attached_count += 1
        if applied_to_signal:
            applied_count += 1

    summary = {
        "status": "ready" if attached_count > 0 else str(runtime_summary.get("status") or "missing"),
        "stage": "h2_same_direction_assist",
        "mode": "same_direction_only",
        "behavior_changed": False,
        "formal_holding_decision_override": False,
        "current_stage": str(runtime_summary.get("current_stage") or "h1_formal_candidate"),
        "system_review_status": system_review_status,
        "gate_status": gate_status,
        "compare_formal_apply_candidate_allowed": bool(compare_formal_apply_candidate_allowed),
        "gate_formal_apply_candidate_allowed": bool(gate_formal_apply_candidate_allowed),
        "formal_capital_action_allowed": bool(formal_capital_action_allowed),
        "formal_apply_candidate_allowed": bool(formal_apply_candidate_allowed),
        "blocking_reason": blocking_reason or None,
        "capital_action_blockers": list(gate_summary.get("system_capital_action_blockers") or capital_action_control.get("capital_action_blockers") or []),
        "system_blockers": list(gate_summary.get("system_blockers") or []),
        "profitability_gate_status": str(runtime_summary.get("profitability_gate_status") or "unknown"),
        "profitability_gate_decision_level": str(runtime_summary.get("profitability_gate_decision_level") or "unknown"),
        "trader_type": str(trader_type or "default"),
        "trader_stage": str(runtime_summary.get("trader_stage") or "h1_formal_candidate"),
        "trader_h2_candidate": bool(trader_h2_candidate),
        "trader_block_reason": trader_block_reason or None,
        "eligible_traders": list(runtime_summary.get("eligible_traders") or []),
        "blocked_traders": list(runtime_summary.get("blocked_traders") or []),
        "held_signal_count": int(held_signal_count),
        "signal_assist_attached_count": int(attached_count),
        "signal_assist_applied_count": int(applied_count),
        "compare_status": str(compare_summary.get("status") or "missing"),
        "source_refs": dict(runtime_summary.get("source_refs") or {}),
    }
    return attached_rows, summary


def _load_held_action_h3_formal_owner_handoff_runtime_summary() -> dict[str, Any]:
    try:
        from zservices.preflight.held_action_h3_independent_override_readiness_service import (
            build_h3_independent_override_readiness_summary,
        )
    except Exception:
        build_h3_independent_override_readiness_summary = None

    raw = _try_read_json_dict(_HELD_ACTION_H3_INDEPENDENT_OVERRIDE_READINESS_LAST) or {}
    readiness = (
        build_h3_independent_override_readiness_summary(raw)
        if callable(build_h3_independent_override_readiness_summary)
        else raw
    )
    admission = (
        readiness.get("responsibility_handoff_admission_review")
        if isinstance(readiness.get("responsibility_handoff_admission_review"), dict)
        else {}
    )
    precheck = (
        admission.get("formal_apply_precheck_minimal_checklist")
        if isinstance(admission.get("formal_apply_precheck_minimal_checklist"), dict)
        else {}
    )
    open_items = [str(item) for item in list(precheck.get("open_items") or []) if str(item).strip()]
    all_required_items_closed = bool(precheck.get("all_required_items_closed"))
    checklist_status = str(precheck.get("status") or "")
    h3_formal_owner_handoff_allowed = bool(
        all_required_items_closed
        and not open_items
        and checklist_status == "complete_h3_responsibility_handoff_checklist_formal_apply_still_frozen"
    )
    return {
        "status": "ready" if h3_formal_owner_handoff_allowed else "blocked",
        "stage": "h3_formal_owner_handoff_no_behavior_delta",
        "mode": "formal_owner_handoff_no_change",
        "h3_formal_owner_handoff_allowed": bool(h3_formal_owner_handoff_allowed),
        "formal_behavior_delta_allowed": False,
        "behavior_changed": False,
        "formal_holding_decision_override": False,
        "checklist_status": checklist_status,
        "all_required_items_closed": bool(all_required_items_closed),
        "closed_item_count": int(precheck.get("closed_item_count") or 0),
        "open_items": open_items,
        "manual_recovery_policy": "user_manual_project_backup_restore",
        "source_refs": {
            "held_action_h3_independent_override_readiness_last": _norm_path(
                _HELD_ACTION_H3_INDEPENDENT_OVERRIDE_READINESS_LAST
            ),
        },
    }


def _infer_held_action_mode(row: dict[str, Any]) -> str:
    seat_action_mode = str(row.get("seat_action_mode") or "").strip()
    if seat_action_mode in _HELD_ACTION_SIGNAL_ACTION_MODES:
        return seat_action_mode
    action = str(row.get("signal_action") or row.get("action_hint") or "").strip().lower()
    if action in {"sell", "exit"}:
        return "held_exit"
    if action == "reduce":
        return "held_reduce"
    if action in {"hold", "keep"}:
        return "held_keep"
    if action == "buy" and bool(row.get("has_position")):
        return "held_add"
    return ""


def _infer_h3_candidate_held_action(row: dict[str, Any]) -> str:
    candidate = str(
        row.get("h3_candidate_held_action")
        or row.get("h3_held_action_candidate")
        or row.get("held_action_h3_candidate")
        or ""
    ).strip()
    return candidate if candidate in _HELD_ACTION_SIGNAL_ACTION_MODES else ""


def _infer_h3_candidate_target_position(row: dict[str, Any]) -> float | None:
    if "h3_candidate_target_position" not in row:
        return None
    try:
        value = float(row.get("h3_candidate_target_position"))
    except Exception:
        return None
    return max(0.0, min(1.0, value))


def _learning_intent_successor_outputs_for_h3(row: dict[str, Any]) -> dict[str, Any]:
    sample = row.get("learning_intent_independent_producer_shadow_sample")
    if not isinstance(sample, dict):
        return {}
    outputs = sample.get("candidate_outputs") if isinstance(sample.get("candidate_outputs"), dict) else {}
    return outputs if isinstance(outputs, dict) else {}


def _candidate_held_action_from_local_intent(intent: str) -> str:
    raw = str(intent or "").strip().lower()
    if raw in {"sell", "exit", "held_exit"}:
        return "held_exit"
    if raw in {"reduce", "decrease", "trim", "held_reduce"}:
        return "held_reduce"
    if raw in {"buy", "increase", "add", "held_add"}:
        return "held_add"
    if raw in {"hold", "keep", "held_keep"}:
        return "held_keep"
    return ""


def _try_float01(value: Any) -> float | None:
    try:
        return max(0.0, min(1.0, float(value)))
    except Exception:
        return None


def _ensure_h3_candidate_fields(row: dict[str, Any], *, held_action: str) -> tuple[dict[str, Any], dict[str, Any]]:
    row_out = dict(row)
    existing_action = _infer_h3_candidate_held_action(row_out)
    existing_target = _infer_h3_candidate_target_position(row_out)
    generated: dict[str, Any] = {
        "generated": False,
        "source": "",
        "reason": "",
        "candidate_held_action": existing_action,
        "candidate_target_position": existing_target,
    }
    if existing_action and existing_target is not None:
        generated["source"] = "explicit_h3_candidate_fields"
        return row_out, generated

    outputs = _learning_intent_successor_outputs_for_h3(row_out)
    local_action = _candidate_held_action_from_local_intent(
        str(outputs.get("local_action_intent_before_h3_team_gate_orders") or "")
    )
    local_target = _try_float01(outputs.get("local_intended_target_position_before_position_sizing"))
    if not local_action:
        generated["reason"] = "missing_learning_intent_local_action_intent"
        return row_out, generated
    if local_target is None:
        local_target = _try_float01(row_out.get("target_position"))
    if local_action == "held_exit":
        local_target = 0.0
    if local_target is None:
        generated["reason"] = "missing_learning_intent_or_target_position"
        return row_out, generated

    if not existing_action:
        row_out["h3_candidate_held_action"] = str(local_action)
    if existing_target is None:
        row_out["h3_candidate_target_position"] = float(local_target)
    row_out["h3_candidate_source"] = "learning_intent_successor_v1"
    row_out["h3_candidate_reason"] = "auto_generated_from_learning_intent_successor"
    row_out["h3_candidate_confidence"] = float(
        max(0.0, min(1.0, float(row_out.get("confidence") or row_out.get("policy_entry_score") or 0.0)))
    )
    generated.update(
        {
            "generated": True,
            "source": "learning_intent_successor_v1",
            "reason": "auto_generated_from_learning_intent_successor",
            "candidate_held_action": _infer_h3_candidate_held_action(row_out),
            "candidate_target_position": _infer_h3_candidate_target_position(row_out),
            "current_held_action": str(held_action),
        }
    )
    return row_out, generated


def _action_hint_for_h3_candidate(candidate_held_action: str) -> str:
    if candidate_held_action == "held_exit":
        return "sell"
    if candidate_held_action == "held_reduce":
        return "reduce"
    if candidate_held_action == "held_add":
        return "buy"
    if candidate_held_action == "held_keep":
        return "hold"
    return ""


def _attach_held_action_h3_formal_owner_handoff_to_signals(
    *,
    signals_list: list[dict[str, Any]],
    h3_formal_apply_mode: str = "off",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    runtime_summary = _load_held_action_h3_formal_owner_handoff_runtime_summary()
    allowed = bool(runtime_summary.get("h3_formal_owner_handoff_allowed"))
    apply_mode = str(h3_formal_apply_mode or "off").strip().lower()
    if apply_mode not in {"off", "single_stable_signal", "stable_held_signals", "all_held_signals"}:
        apply_mode = "off"
    attached_rows: list[dict[str, Any]] = []
    held_signal_count = 0
    applied_count = 0
    dry_run_candidate_count = 0
    dry_run_changed_candidate_count = 0
    formal_apply_count = 0
    formal_apply_blockers: list[str] = []
    auto_candidate_generated_count = 0
    auto_candidate_missing_reasons: list[str] = []

    for row in signals_list:
        if not isinstance(row, dict):
            attached_rows.append(row)
            continue
        if not _is_held_action_signal(row):
            attached_rows.append(dict(row))
            continue
        held_signal_count += 1
        row_out = dict(row)
        held_action = _infer_held_action_mode(row_out)
        if allowed:
            row_out["held_main_decision_owner"] = "h3_independent_override"
            row_out["held_main_decision_source"] = "h3_formal_owner_handoff_no_behavior_delta"
            row_out["held_action_family_output_decision"] = "successor_takes_output_fields_retained"
            row_out["held_action_family_field_retention"] = "shared_contract_keep_no_behavior_delta"
            row_out["held_action_family_delete_or_stop_allowed"] = False
            row_out["held_action_family_stop_condition"] = (
                "new_held_contract_or_h3_behavior_delta_then_migrate_all_formal_consumers_same_change"
            )
            row_out, auto_candidate = _ensure_h3_candidate_fields(row_out, held_action=held_action)
            if bool(auto_candidate.get("generated")):
                auto_candidate_generated_count += 1
            elif str(auto_candidate.get("reason") or ""):
                auto_candidate_missing_reasons.append(str(auto_candidate.get("reason") or ""))
            h3_candidate_held_action = _infer_h3_candidate_held_action(row_out)
            h3_behavior_delta_candidate_detected = bool(
                h3_candidate_held_action and h3_candidate_held_action != held_action
            )
            if h3_candidate_held_action:
                dry_run_candidate_count += 1
            if h3_behavior_delta_candidate_detected:
                dry_run_changed_candidate_count += 1
            formal_apply_applied = False
            formal_apply_contract: dict[str, Any] = {}
            if h3_behavior_delta_candidate_detected and apply_mode in {
                "single_stable_signal",
                "stable_held_signals",
                "all_held_signals",
            }:
                trader = str(
                    row_out.get("trader_type")
                    or row_out.get("trader")
                    or row_out.get("owner_trader")
                    or ""
                ).strip()
                candidate_target_position = _infer_h3_candidate_target_position(row_out)
                if apply_mode == "single_stable_signal" and formal_apply_count >= 1:
                    formal_apply_blockers.append("max_one_signal_already_applied")
                elif apply_mode != "all_held_signals" and trader != "stable":
                    formal_apply_blockers.append("candidate_not_stable_trader")
                elif candidate_target_position is None:
                    formal_apply_blockers.append("missing_h3_candidate_target_position")
                else:
                    before = {
                        "seat_action_mode": row_out.get("seat_action_mode"),
                        "signal_action": row_out.get("signal_action"),
                        "action_hint": row_out.get("action_hint"),
                        "target_position": row_out.get("target_position"),
                        "target_pct": row_out.get("target_pct"),
                        "projection": row_out.get("projection"),
                    }
                    candidate_action_hint = _action_hint_for_h3_candidate(h3_candidate_held_action)
                    row_out["seat_action_mode"] = h3_candidate_held_action
                    row_out["signal_action"] = candidate_action_hint
                    row_out["action_hint"] = candidate_action_hint
                    row_out["target_position"] = float(candidate_target_position)
                    row_out["target_pct"] = float(candidate_target_position)
                    row_out["projection"] = {
                        **(row_out.get("projection") if isinstance(row_out.get("projection"), dict) else {}),
                        "next_action": candidate_action_hint,
                    }
                    formal_apply_status = (
                        "applied_held_signal_all_traders"
                        if apply_mode == "all_held_signals"
                        else "applied_single_stable_signal"
                    )
                    formal_apply_contract = {
                        "status": formal_apply_status,
                        "owner": "h3_independent_override",
                        "mode": str(apply_mode),
                        "trader": trader,
                        "current_held_action": held_action,
                        "candidate_held_action": h3_candidate_held_action,
                        "explained_signal_fields": [
                            "seat_action_mode",
                            "signal_action",
                            "target_position",
                            "target_pct",
                            "action_hint",
                            "projection",
                        ],
                        "before": before,
                        "after": {
                            "seat_action_mode": row_out.get("seat_action_mode"),
                            "signal_action": row_out.get("signal_action"),
                            "action_hint": row_out.get("action_hint"),
                            "target_position": row_out.get("target_position"),
                            "target_pct": row_out.get("target_pct"),
                            "projection": row_out.get("projection"),
                        },
                        "forbidden_fields_unchanged": [
                            "reward",
                            "observation",
                            "action_space",
                            "training_label",
                            "serving_default_inputs",
                        ],
                    }
                    row_out["h3_formal_apply_contract"] = dict(formal_apply_contract)
                    formal_apply_count += 1
                    formal_apply_applied = True
            row_out["h3_held_main_decision"] = {
                "stage": "h3_formal_owner_handoff",
                "mode": f"{apply_mode}_formal_apply" if formal_apply_applied else "no_behavior_delta_owner_handoff",
                "owner": "h3_independent_override",
                "previous_owner": "rl_or_existing_adapter_held_mainline",
                "held_action": held_action,
                "h3_candidate_held_action": h3_candidate_held_action,
                "formal_owner_handoff_applied": True,
                "formal_behavior_delta_allowed": bool(formal_apply_applied),
                "behavior_changed": bool(formal_apply_applied),
                "output_decision": "successor_takes_output",
                "field_retention": "shared_contract_keep_no_behavior_delta",
                "delete_or_stop_allowed": False,
                "stop_condition": (
                    "new_held_contract_or_h3_behavior_delta_then_migrate_all_formal_consumers_same_change"
                ),
                "manual_recovery_policy": "user_manual_project_backup_restore",
                "h3_formal_apply_contract": dict(formal_apply_contract),
                "auto_candidate": dict(auto_candidate),
                "source_refs": dict(runtime_summary.get("source_refs") or {}),
            }
            allowed_formal_apply_fields = [
                "seat_action_mode",
                "signal_action",
                "target_position",
                "target_pct",
                "action_hint",
                "projection",
            ]
            protected_fields_unchanged = [
                "reward",
                "observation",
                "action_space",
                "training_label",
                "serving_default_inputs",
            ]
            if not formal_apply_applied:
                protected_fields_unchanged = [
                    "orders",
                    "positions",
                    "target_position",
                    "action_hint",
                    "seat_action_mode",
                    *protected_fields_unchanged,
                ]
            row_out["h3_held_behavior_delta_dry_run"] = {
                "status": (
                    f"candidate_detected_formal_behavior_delta_applied_{apply_mode}"
                    if formal_apply_applied
                    else "candidate_detected_formal_behavior_delta_still_frozen"
                    if h3_behavior_delta_candidate_detected
                    else "no_candidate_behavior_delta"
                ),
                "stage": "h3_behavior_delta_dry_run",
                "current_held_action": held_action,
                "candidate_held_action": h3_candidate_held_action,
                "behavior_delta_candidate_detected": bool(h3_behavior_delta_candidate_detected),
                "formal_behavior_delta_allowed": bool(formal_apply_applied),
                "behavior_changed": bool(formal_apply_applied),
                "runtime_apply_mode": str(apply_mode),
                "runtime_apply_applied": bool(formal_apply_applied),
                "auto_candidate": dict(auto_candidate),
                "allowed_formal_apply_fields": list(allowed_formal_apply_fields) if formal_apply_applied else [],
                "protected_behavior_fields_unchanged": list(protected_fields_unchanged),
                "next_required_before_apply": [
                    "formal_h3_behavior_delta_contract_signed_out",
                    "plan_or_fixture_diff_explains_target_position_action_hint_orders_positions_delta",
                    "downstream_consumers_read_h3_behavior_delta_source_in_same_change",
                    "reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
                ],
            }
            row_out["held_action_family_consumer_source"] = "h3_held_main_decision"
            row_out["held_action_family_consumer_action"] = held_action
            applied_count += 1
        attached_rows.append(row_out)

    summary = {
        "status": "ready" if allowed and applied_count > 0 else str(runtime_summary.get("status") or "blocked"),
        "stage": "h3_formal_owner_handoff",
        "mode": "no_behavior_delta_owner_handoff",
        "h3_formal_owner_handoff_allowed": bool(allowed),
        "h3_formal_apply_mode": str(apply_mode),
        "behavior_changed": bool(formal_apply_count > 0),
        "formal_holding_decision_override": False,
        "formal_behavior_delta_allowed": bool(formal_apply_count > 0),
        "h3_formal_apply_applied_count": int(formal_apply_count),
        "h3_formal_apply_blockers": list(dict.fromkeys(formal_apply_blockers)),
        "h3_auto_candidate_generated_count": int(auto_candidate_generated_count),
        "h3_auto_candidate_missing_reasons": list(dict.fromkeys(auto_candidate_missing_reasons)),
        "held_signal_count": int(held_signal_count),
        "formal_owner_handoff_applied_count": int(applied_count),
        "h3_behavior_delta_dry_run": {
            "status": (
                "candidate_dry_run_visible_formal_behavior_delta_still_frozen"
                if dry_run_candidate_count > 0
                else "no_candidate_dry_run_inputs"
            ),
            "candidate_count": int(dry_run_candidate_count),
            "changed_candidate_count": int(dry_run_changed_candidate_count),
            "formal_behavior_delta_allowed": bool(formal_apply_count > 0),
            "behavior_changed": bool(formal_apply_count > 0),
            "current_apply_decision": (
                f"{apply_mode}_applied" if formal_apply_count > 0 else "dry_run_only_do_not_apply_to_formal_actions"
            ),
            "allowed_future_delta_scope_requires_signout": [
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
            "allowed_formal_apply_fields": [
                "seat_action_mode",
                "signal_action",
                "target_position",
                "target_pct",
                "action_hint",
                "projection",
            ]
            if formal_apply_count > 0
            else [],
            "protected_behavior_fields": [
                *(
                    []
                    if formal_apply_count > 0
                    else [
                        "orders",
                        "positions",
                        "target_position",
                        "action_hint",
                        "seat_action_mode",
                    ]
                ),
                "reward",
                "observation",
                "action_space",
                "training_label",
                "serving_default_inputs",
            ],
            "next_required_before_apply": [
                "formal_h3_behavior_delta_contract_signed_out",
                "plan_or_fixture_diff_explains_target_position_action_hint_orders_positions_delta",
                "downstream_consumers_read_h3_behavior_delta_source_in_same_change",
                "reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
            ],
        },
        "consumer_migration_source": "h3_held_main_decision" if allowed and applied_count > 0 else "",
        "consumer_migration_applied": bool(allowed and applied_count > 0),
        "held_action_family_output_decision": (
            "successor_takes_output_fields_retained" if allowed and applied_count > 0 else "not_applied"
        ),
        "held_action_family_field_retention": (
            "shared_contract_keep_no_behavior_delta" if allowed and applied_count > 0 else "not_applied"
        ),
        "delete_or_stop_output_allowed": False,
        "held_action_family_stop_condition": (
            "new_held_contract_or_h3_behavior_delta_then_migrate_all_formal_consumers_same_change"
        ),
        "rename_allowed": False,
        "checklist_status": str(runtime_summary.get("checklist_status") or ""),
        "all_required_items_closed": bool(runtime_summary.get("all_required_items_closed")),
        "closed_item_count": int(runtime_summary.get("closed_item_count") or 0),
        "open_items": list(runtime_summary.get("open_items") or []),
        "manual_recovery_policy": "user_manual_project_backup_restore",
        "source_refs": dict(runtime_summary.get("source_refs") or {}),
    }
    return attached_rows, summary


def _extract_plan_input_seat_state_snapshot(
    plan_inputs_payload: dict[str, Any] | None,
    trader_type: str,
) -> dict[str, Any] | None:
    payload = plan_inputs_payload if isinstance(plan_inputs_payload, dict) else {}
    trader_keys = [str(trader_type or "").strip(), "default"]
    for key in trader_keys:
        if not key:
            continue
        node = payload.get(key) if isinstance(payload.get(key), dict) else {}
        portfolio_context = node.get("portfolio_context") if isinstance(node.get("portfolio_context"), dict) else {}
        snapshot = portfolio_context.get("seat_state_snapshot")
        if isinstance(snapshot, dict):
            return dict(snapshot)
    return None


def _build_order_builder_seat_state_snapshot(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    as_of_date: str,
    trader_type: str,
    account_config: dict[str, Any] | None,
    diagnostics: dict[str, Any] | None,
    load_json,
) -> dict[str, Any] | None:
    enriched = _plan_inputs().with_plan_input_seat_state_snapshot(
        plan_inputs=plan_inputs_payload,
        as_of_date=str(as_of_date),
        trader_type=str(trader_type or "default"),
        account_config=account_config,
        diagnostics=diagnostics,
        load_json=load_json,
    )
    return _extract_plan_input_seat_state_snapshot(enriched, str(trader_type or "default"))


def _build_default_order_builder_plan_inputs_with_live_team_budget(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    as_of_date: str,
    trader_types: list[str] | None,
    signals: dict[str, dict[str, Any]] | None,
    account_config: dict[str, Any] | None,
    cfg: Any,
    risk_hard_limits: dict[str, Any] | None,
    load_json,
) -> dict[str, Any] | None:
    if not isinstance(account_config, dict):
        return plan_inputs_payload
    signals_list = [
        {"symbol": str(sym), **(row if isinstance(row, dict) else {})}
        for sym, row in list((signals or {}).items())
        if str(sym or "").strip()
    ]
    if not signals_list:
        return plan_inputs_payload
    try:
        from zservices.trading.team_account_exposure_service import (
            build_team_account_exposure_snapshot,
        )
        from zservices.trading.team_seat_budget_snapshot_service import (
            build_team_seat_budget_snapshot,
        )
    except Exception:
        return plan_inputs_payload

    budget_trader_types = [str(x) for x in (trader_types or []) if str(x).strip()]
    if not budget_trader_types:
        budget_trader_types = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)

    try:
        live_account_exposure = build_team_account_exposure_snapshot(
            as_of_date=str(as_of_date),
            account_config=account_config,
            signals_list=list(signals_list),
        )
        live_team_budget = build_team_seat_budget_snapshot(
            as_of_date=str(as_of_date),
            trader_types=list(budget_trader_types),
            signals_list=list(signals_list),
            account_config=account_config,
            cfg=cfg,
            risk_hard_limits=dict(risk_hard_limits or {}),
            account_exposure=dict(live_account_exposure or {}),
        )
        return _plan_inputs().with_plan_input_seat_state_snapshot(
            plan_inputs=plan_inputs_payload,
            as_of_date=str(as_of_date),
            trader_type="default",
            account_config=account_config,
            diagnostics={
                "team_account_exposure": dict(live_account_exposure or {}),
                "team_seat_budget": dict(live_team_budget or {}),
            },
            load_json=load_json,
        )
    except Exception:
        return plan_inputs_payload


def _maybe_preseed_plan_inputs_with_preview_seat_state_snapshot(
    *,
    plan_inputs_payload: dict[str, Any] | None,
    as_of_date: str,
    trader_type: str | None,
    trader_types: list[str] | None,
    snapshot: dict[str, Any] | None,
    account_config: dict[str, Any] | None,
    cfg: Any,
    risk_hard_limits: dict[str, Any] | None,
    load_json,
) -> dict[str, Any] | None:
    target_label = str(trader_type or "default")
    if not isinstance(account_config, dict):
        return plan_inputs_payload
    if isinstance(_extract_plan_input_seat_state_snapshot(plan_inputs_payload, target_label), dict):
        return plan_inputs_payload

    preview_trader_types: list[str] = []
    by_trader = snapshot.get("stock_selection_by_trader") if isinstance(snapshot, dict) else {}
    if isinstance(by_trader, dict):
        preview_trader_types.extend(sorted(str(k) for k in by_trader.keys() if str(k).strip()))
    if isinstance(trader_types, list):
        preview_trader_types.extend(
            str(x) for x in trader_types if str(x).strip() and str(x).strip() != "default"
        )
    if target_label != "default":
        preview_trader_types.append(target_label)
    if not preview_trader_types:
        preview_trader_types = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    preview_trader_types = list(dict.fromkeys(preview_trader_types))

    try:
        from zservices.trading.team_seat_budget_snapshot_service import (
            build_team_seat_budget_snapshot,
        )

        preview_budget = build_team_seat_budget_snapshot(
            as_of_date=str(as_of_date),
            trader_types=list(preview_trader_types),
            signals_list=[],
            account_config=account_config,
            cfg=cfg,
            risk_hard_limits=dict(risk_hard_limits or {}),
            account_exposure={},
        )
        return _plan_inputs().with_plan_input_seat_state_snapshot(
            plan_inputs=plan_inputs_payload,
            as_of_date=str(as_of_date),
            trader_type=str(target_label),
            account_config=account_config,
            diagnostics={"team_seat_budget": dict(preview_budget or {})},
            load_json=load_json,
        )
    except Exception:
        return plan_inputs_payload


def _load_market_env_plan_metadata(*, market_env_evidence: dict[str, Any] | None) -> dict[str, Any]:
    pointer_path = Path("runtime_data") / "market_env_daily_facts_last.json"
    pointer = _try_read_json_dict(pointer_path) or {}
    evidence = dict(market_env_evidence or {})
    cache_diag = evidence.get("cache_diag") if isinstance(evidence.get("cache_diag"), dict) else {}
    feature_profile = (
        str(pointer.get("model_feature_profile") or "").strip()
        or str(cache_diag.get("feature_profile") or "").strip()
        or "unknown"
    )
    model_version = (
        str(pointer.get("model_version_id") or "").strip()
        or str(cache_diag.get("model_version_id") or "").strip()
        or str(evidence.get("model_version") or "").strip()
        or "unknown"
    )
    status = "ready" if pointer else ("partial" if evidence else "missing")
    return {
        "status": status,
        "source": "runtime_data/market_env_daily_facts_last.json",
        "feature_profile": feature_profile,
        "model_version": model_version,
        "pointer_generated_at": str(pointer.get("generated_at_utc") or "").strip() or None,
        "pointer_path": _norm_path(pointer_path),
        "pointer_status": str(pointer.get("status") or "").strip() or None,
        "as_of_date": str(evidence.get("as_of_date") or "").strip() or None,
    }


def _risk_trade_permissions(risk_hard_limits: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(risk_hard_limits, dict) or not risk_hard_limits:
        return {
            "allow_new_buy": True,
            "allow_reduce_sell": True,
            "allow_hold": True,
            "permission_mode": "normal",
        }
    risk = risk_hard_limits
    status = str(risk.get("status") or "").strip().lower()
    raw = risk.get("trade_permissions") if isinstance(risk.get("trade_permissions"), dict) else {}
    permission_mode = str(raw.get("permission_mode") or "").strip().lower()
    allow_new_buy = raw.get("allow_new_buy")
    allow_reduce_sell = raw.get("allow_reduce_sell")
    allow_hold = raw.get("allow_hold")

    if allow_new_buy is None:
        allow_new_buy = status in {"ok", "risk_capped"}
    if allow_reduce_sell is None:
        allow_reduce_sell = status in {"ok", "risk_blocked", "risk_capped"}
    if allow_hold is None:
        allow_hold = status in {"ok", "risk_blocked", "risk_capped"}
    if not permission_mode:
        if status == "risk_blocked":
            permission_mode = "sell_only"
        elif status == "risk_capped":
            permission_mode = "capped_reentry"
        elif status == "ok":
            permission_mode = "normal"
        else:
            permission_mode = "halted"

    return {
        "allow_new_buy": bool(allow_new_buy),
        "allow_reduce_sell": bool(allow_reduce_sell),
        "allow_hold": bool(allow_hold),
        "permission_mode": str(permission_mode),
    }


def _risk_blocks_all_order_building(risk_hard_limits: dict[str, Any] | None) -> bool:
    permissions = _risk_trade_permissions(risk_hard_limits)
    return not bool(permissions.get("allow_new_buy") or permissions.get("allow_reduce_sell"))


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return float(default)


def _positive_min(*values: Any) -> float:
    parsed = [float(v) for v in values if _safe_float(v, 0.0) > 0.0]
    return float(min(parsed)) if parsed else 0.0


def _snapshot_positions_symbol_count(snapshot: dict[str, Any] | None) -> int | None:
    if not isinstance(snapshot, dict):
        return None
    positions = snapshot.get("positions")
    if isinstance(positions, dict):
        count = 0
        for value in positions.values():
            numeric = _safe_float(value, float("nan"))
            if numeric == numeric:
                if numeric > 0.0:
                    count += 1
            else:
                count += 1
        return int(count)
    explicit = snapshot.get("positions_symbol_count")
    try:
        return int(explicit) if explicit is not None else None
    except Exception:
        return None


def _load_recent_account_recovery_evidence(
    *,
    as_of_date: str,
    account_config: dict[str, Any] | None,
    base_risk_hard_limits: dict[str, Any] | None,
    lookback_days: int = 5,
    max_calendar_gap_days: int = 10,
) -> dict[str, Any]:
    history_dir = Path("runtime_data") / "accounting" / "account_snapshot_history"
    try:
        cutoff_date = datetime.fromisoformat(str(as_of_date)).date() - timedelta(days=max(1, int(max_calendar_gap_days)))
    except Exception:
        cutoff_date = None
    rows: list[dict[str, Any]] = []
    if history_dir.exists():
        history_files = sorted(history_dir.glob("*_account_snapshot.json"))
        for path in history_files:
            date_part = path.name.replace("_account_snapshot.json", "")
            if not date_part or date_part > str(as_of_date):
                continue
            if cutoff_date is not None:
                try:
                    if datetime.fromisoformat(str(date_part)).date() < cutoff_date:
                        continue
                except Exception:
                    continue
            snap = _try_read_json_dict(path)
            if not isinstance(snap, dict):
                continue
            current_value = _safe_float(snap.get("current_portfolio_value"), 0.0)
            if current_value <= 0.0:
                continue
            rows.append(
                {
                    "as_of_date": str(date_part),
                    "current_portfolio_value": float(current_value),
                    "source": str(path).replace("\\", "/"),
                    "positions_symbol_count": _snapshot_positions_symbol_count(snap),
                }
            )
    current_inputs = (
        account_config.get("risk_inputs")
        if isinstance(account_config, dict) and isinstance(account_config.get("risk_inputs"), dict)
        else {}
    )
    current_value = _safe_float(current_inputs.get("current_portfolio_value"), 0.0)
    if current_value > 0.0:
        existing_same_day = next((row for row in rows if str(row.get("as_of_date") or "") == str(as_of_date)), None)
        explicit_positions_symbol_count = current_inputs.get("positions_symbol_count")
        try:
            current_positions_symbol_count = (
                int(explicit_positions_symbol_count)
                if explicit_positions_symbol_count is not None
                else existing_same_day.get("positions_symbol_count") if isinstance(existing_same_day, dict) else None
            )
        except Exception:
            current_positions_symbol_count = (
                existing_same_day.get("positions_symbol_count") if isinstance(existing_same_day, dict) else None
            )
        rows = [row for row in rows if str(row.get("as_of_date") or "") != str(as_of_date)]
        rows.append(
            {
                "as_of_date": str(as_of_date),
                "current_portfolio_value": float(current_value),
                "source": "account_config.risk_inputs",
                "positions_symbol_count": current_positions_symbol_count,
            }
        )
    rows = sorted(rows, key=lambda row: str(row.get("as_of_date") or ""))[-max(1, int(lookback_days)) :]
    if not rows:
        return {
            "status": "missing",
            "tier": "weak",
            "reason": "account_snapshot_history_missing",
            "rows_used": 0,
        }

    current_row = rows[-1]
    current_value = _safe_float(current_row.get("current_portfolio_value"), 0.0)
    recent_low = min(_safe_float(row.get("current_portfolio_value"), 0.0) for row in rows if _safe_float(row.get("current_portfolio_value"), 0.0) > 0.0)
    prev_row = rows[-2] if len(rows) >= 2 else None
    prev_value = _safe_float((prev_row or {}).get("current_portfolio_value"), 0.0)
    rebound_from_recent_low = (
        float((current_value - recent_low) / recent_low)
        if recent_low > 0.0 and current_value >= recent_low
        else 0.0
    )
    vs_prev_change = (
        float((current_value - prev_value) / prev_value)
        if prev_value > 0.0
        else None
    )
    evidence = (
        base_risk_hard_limits.get("evidence")
        if isinstance(base_risk_hard_limits, dict) and isinstance(base_risk_hard_limits.get("evidence"), dict)
        else {}
    )
    thresholds = evidence.get("thresholds") if isinstance(evidence.get("thresholds"), dict) else {}
    peak_drawdown = _safe_float(evidence.get("peak_drawdown"), 0.0)
    peak_drawdown_limit = _safe_float(thresholds.get("max_peak_drawdown"), 0.0)
    peak_drawdown_multiple = (
        float(peak_drawdown / peak_drawdown_limit)
        if peak_drawdown_limit > 0.0
        else None
    )
    trailing_rows = list(rows)
    trailing_flat_days = 0
    all_rows_have_position_facts = True
    for row in reversed(trailing_rows):
        count = row.get("positions_symbol_count")
        if count is None:
            all_rows_have_position_facts = False
            break
        if int(count) != 0:
            break
        trailing_flat_days += 1
    empty_account_probe_ready = bool(
        all_rows_have_position_facts and trailing_flat_days >= min(3, len(trailing_rows))
    )

    tier = "weak"
    reason = "rebound_not_confirmed"
    if len(rows) < 2:
        tier = "weak"
        reason = "insufficient_history"
    elif peak_drawdown_limit > 0.0 and peak_drawdown > peak_drawdown_limit * 2.5:
        tier = "weak"
        reason = "peak_drawdown_extremely_deep"
    elif rebound_from_recent_low >= 0.03 and (vs_prev_change is None or vs_prev_change >= -0.002):
        tier = "strong"
        reason = "account_rebounded_from_recent_low"
    elif rebound_from_recent_low >= 0.01 and (vs_prev_change is None or vs_prev_change >= -0.01):
        tier = "healing"
        reason = "account_stopped_making_new_lows"
    elif empty_account_probe_ready and peak_drawdown_limit > 0.0 and peak_drawdown >= peak_drawdown_limit:
        tier = "healing"
        reason = "account_flat_after_derisking_ready_for_probe"
    elif peak_drawdown_limit > 0.0 and peak_drawdown > peak_drawdown_limit * 2.0 and (vs_prev_change is None or vs_prev_change >= -0.002):
        tier = "healing"
        reason = "deep_drawdown_but_stabilizing"

    return {
        "status": "success",
        "tier": str(tier),
        "reason": str(reason),
        "rows_used": int(len(rows)),
        "current_portfolio_value": float(current_value),
        "recent_low_portfolio_value": float(recent_low),
        "rebound_from_recent_low": float(rebound_from_recent_low),
        "vs_prev_change": float(vs_prev_change) if vs_prev_change is not None else None,
        "latest_as_of_date": str(current_row.get("as_of_date") or ""),
        "positions_symbol_count": (
            int(current_row.get("positions_symbol_count"))
            if current_row.get("positions_symbol_count") is not None
            else None
        ),
        "trailing_flat_days": int(trailing_flat_days),
        "empty_account_probe_ready": bool(empty_account_probe_ready),
        "peak_drawdown_multiple": float(peak_drawdown_multiple) if peak_drawdown_multiple is not None else None,
        "max_calendar_gap_days": int(max_calendar_gap_days),
        "sources": [str(row.get("source") or "") for row in rows],
    }


def _load_sector_reentry_evidence_from_snapshot(
    *,
    snapshot: dict[str, Any] | None,
    trader_type: str,
) -> dict[str, Any]:
    if not isinstance(snapshot, dict):
        return {
            "status": "missing",
            "tier": "unknown",
            "reason": "stock_selection_snapshot_missing",
        }
    root = snapshot.get("stock_selection_by_trader") if isinstance(snapshot.get("stock_selection_by_trader"), dict) else {}
    trader_keys = (
        ["stable", "trend", "opportunistic", "explorer"]
        if str(trader_type or "default") == "default"
        else [str(trader_type or "").strip()]
    )
    ratios: list[dict[str, float]] = []
    for key in trader_keys:
        node = root.get(key) if isinstance(root.get(key), dict) else {}
        diag = node.get("diagnostics") if isinstance(node.get("diagnostics"), dict) else {}
        sector_features = diag.get("sector_features") if isinstance(diag.get("sector_features"), dict) else {}
        selection_count = int(node.get("selection_count") or diag.get("candidate_count") or 0)
        if selection_count <= 0:
            continue
        ratios.append(
            {
                "coverage_ratio": float(_safe_float(sector_features.get("sector_pct_nonnull"), 0.0) / float(selection_count)),
                "turnover_ratio": float(_safe_float(sector_features.get("sector_turnover_nonnull"), 0.0) / float(selection_count)),
                "nonzero_ratio": float(_safe_float(sector_features.get("sector_count_nonzero"), 0.0) / float(selection_count)),
            }
        )
    if not ratios:
        return {
            "status": "missing",
            "tier": "unknown",
            "reason": "sector_features_missing",
        }
    coverage_ratio = sum(item["coverage_ratio"] for item in ratios) / float(len(ratios))
    turnover_ratio = sum(item["turnover_ratio"] for item in ratios) / float(len(ratios))
    nonzero_ratio = sum(item["nonzero_ratio"] for item in ratios) / float(len(ratios))

    if coverage_ratio >= 0.85 and turnover_ratio >= 0.85 and nonzero_ratio >= 0.60:
        tier = "strong"
        reason = "sector_features_well_covered"
    elif coverage_ratio >= 0.60 and turnover_ratio >= 0.60 and nonzero_ratio >= 0.35:
        tier = "available"
        reason = "sector_features_partially_available"
    else:
        tier = "weak"
        reason = "sector_features_too_sparse"

    return {
        "status": "success",
        "tier": str(tier),
        "reason": str(reason),
        "coverage_ratio": float(coverage_ratio),
        "turnover_ratio": float(turnover_ratio),
        "nonzero_ratio": float(nonzero_ratio),
        "traders_checked": list(trader_keys),
    }


def _evaluate_market_recovery_evidence(
    *,
    market_env_evidence: dict[str, Any] | None,
) -> dict[str, Any]:
    evidence = dict(market_env_evidence or {})
    status = str(evidence.get("status") or "").strip().lower()
    risk_level = str(evidence.get("risk_level") or "").strip().lower()
    environment = str(evidence.get("environment") or "").strip().lower()
    trend_direction = str(evidence.get("trend_direction") or "").strip().lower()
    confidence = _safe_float(evidence.get("confidence"), 0.0)
    trend_strength = _safe_float(evidence.get("trend_strength"), 0.0)
    if status != "success":
        return {
            "status": "missing",
            "tier": "weak",
            "reason": "market_env_missing_or_failed",
            "risk_level": risk_level or None,
            "environment": environment or None,
            "trend_direction": trend_direction or None,
        }

    hard_env_risk_off = (
        environment in {"trend_down", "panic", "crash"}
        and confidence >= 0.35
        and trend_strength >= 0.03
    )
    hard_trend_risk_off = (
        trend_direction in {"down", "downward"}
        and confidence >= 0.30
        and trend_strength >= 0.10
    )
    severe_down = (
        risk_level == "high"
        or hard_env_risk_off
        or hard_trend_risk_off
    )
    if severe_down:
        tier = "weak"
        reason = "market_still_risk_off"
    elif environment in {"trend_down", "panic", "crash"} or trend_direction in {"down", "downward"}:
        tier = "healing"
        reason = "risk_off_signal_low_confidence"
    elif risk_level == "low" and environment not in {"trend_down", "panic", "crash"} and trend_direction not in {"down", "downward"} and confidence >= 0.35:
        tier = "strong"
        reason = "market_recovery_confirmed"
    else:
        tier = "healing"
        reason = "market_not_worsening"

    return {
        "status": "success",
        "tier": str(tier),
        "reason": str(reason),
        "risk_level": risk_level or None,
        "environment": environment or None,
        "trend_direction": trend_direction or None,
        "confidence": float(confidence),
        "trend_strength": float(trend_strength),
        "hard_risk_off_thresholds": {
            "env_confidence_floor": 0.35,
            "env_trend_strength_floor": 0.03,
            "trend_confidence_floor": 0.30,
            "trend_trend_strength_floor": 0.10,
        },
    }


def _apply_reentry_governance_to_risk_hard_limits(
    *,
    as_of_date: str,
    cfg: Any,
    base_risk_hard_limits: dict[str, Any] | None,
    market_env_evidence: dict[str, Any] | None,
    account_config: dict[str, Any] | None,
    snapshot: dict[str, Any] | None,
    trader_type: str,
) -> dict[str, Any] | None:
    if not isinstance(base_risk_hard_limits, dict):
        return base_risk_hard_limits
    status = str(base_risk_hard_limits.get("status") or "").strip().lower()
    if status != "risk_capped":
        return dict(base_risk_hard_limits)

    out = dict(base_risk_hard_limits)
    out["trade_permissions"] = dict(base_risk_hard_limits.get("trade_permissions") or {})
    out["evidence"] = dict(base_risk_hard_limits.get("evidence") or {})
    reasons = [str(x) for x in (base_risk_hard_limits.get("reasons") or []) if str(x)]
    reasons = [item for item in reasons if not item.startswith("reentry_governance:")]

    market_recovery = _evaluate_market_recovery_evidence(market_env_evidence=market_env_evidence)
    account_recovery = _load_recent_account_recovery_evidence(
        as_of_date=str(as_of_date),
        account_config=account_config,
        base_risk_hard_limits=base_risk_hard_limits,
    )
    sector_recovery = _load_sector_reentry_evidence_from_snapshot(
        snapshot=snapshot,
        trader_type=str(trader_type or "default"),
    )

    existing_cap = _safe_float(base_risk_hard_limits.get("effective_position_limit"), 0.0)
    cfg_max_position_size = _safe_float(getattr(cfg, "max_position_size", 0.0), 0.0)
    l1_cap = _positive_min(existing_cap, _REENTRY_L1_PROBE_POSITION_LIMIT) or existing_cap
    l2_cap = _positive_min(existing_cap, cfg_max_position_size * 0.50) or existing_cap

    market_tier = str(market_recovery.get("tier") or "weak")
    account_tier = str(account_recovery.get("tier") or "weak")
    sector_tier = str(sector_recovery.get("tier") or "unknown")

    if market_tier == "weak" or account_tier == "weak":
        stage = "wait"
        permission_mode = "sell_only"
        allow_new_buy = False
        effective_limit = 0.0
        reason = "recovery_evidence_not_ready"
    elif market_tier == "strong" and account_tier == "strong" and sector_tier != "weak":
        stage = "l2"
        permission_mode = "capped_reentry_l2"
        allow_new_buy = True
        effective_limit = float(max(0.0, l2_cap))
        reason = "market_and_account_recovery_confirmed"
    else:
        stage = "l1"
        permission_mode = "capped_reentry_l1"
        allow_new_buy = True
        effective_limit = float(max(0.0, l1_cap))
        reason = "partial_recovery_confirmed"

    if allow_new_buy and effective_limit <= 0.0:
        stage = "wait"
        permission_mode = "sell_only"
        allow_new_buy = False
        effective_limit = 0.0
        reason = "effective_limit_not_positive"

    reasons.append(f"reentry_governance:{stage}")
    out["reasons"] = reasons
    out["max_position_size"] = float(effective_limit)
    out["effective_position_limit"] = float(max(0.01, effective_limit)) if effective_limit > 0.0 else 0.0
    out["trade_permissions"] = {
        "allow_new_buy": bool(allow_new_buy),
        "allow_reduce_sell": True,
        "allow_hold": True,
        "permission_mode": str(permission_mode),
    }
    out["evidence"]["reentry_governance"] = {
        "status": "applied",
        "as_of_date": str(as_of_date),
        "stage": str(stage),
        "reason": str(reason),
        "base_status": str(status),
        "base_permission_mode": str((_risk_trade_permissions(base_risk_hard_limits) or {}).get("permission_mode") or ""),
        "base_effective_position_limit": float(existing_cap),
        "adjusted_effective_position_limit": float(out.get("effective_position_limit") or 0.0),
        "cfg_max_position_size": float(cfg_max_position_size),
        "l1_probe_position_limit": float(_REENTRY_L1_PROBE_POSITION_LIMIT),
        "market_recovery": dict(market_recovery),
        "account_recovery": dict(account_recovery),
        "sector_recovery": dict(sector_recovery),
    }
    return out


def _find_stock_selector_registry_entry(
    *,
    registry_payload: dict[str, Any],
    version_id: str | None,
) -> dict[str, Any] | None:
    target = str(version_id or "").strip()
    if not target:
        return None
    current = registry_payload.get("current") if isinstance(registry_payload.get("current"), dict) else None
    if isinstance(current, dict) and str(current.get("version_id") or "").strip() == target:
        return dict(current)
    history = registry_payload.get("history") if isinstance(registry_payload.get("history"), list) else []
    for item in history:
        if isinstance(item, dict) and str(item.get("version_id") or "").strip() == target:
            return dict(item)
    return None


def _load_stock_selection_plan_metadata(
    *,
    snapshot: dict[str, Any] | None,
    snapshot_path: str | None,
) -> dict[str, Any]:
    registry_path = Path("runtime_data") / "stock_selector_registry__global.json"
    registry_payload = _try_read_json_dict(registry_path) or {}
    snapshot_obj = dict(snapshot or {})
    current_entry = registry_payload.get("current") if isinstance(registry_payload.get("current"), dict) else {}
    current_version_id = str(current_entry.get("version_id") or "").strip()
    snapshot_version_id = str(snapshot_obj.get("stock_selector_version_id") or "").strip()
    resolved_version_id = snapshot_version_id or current_version_id or "unknown"
    matched_entry = _find_stock_selector_registry_entry(
        registry_payload=registry_payload,
        version_id=resolved_version_id if resolved_version_id != "unknown" else None,
    ) or {}
    matched_meta = matched_entry.get("metadata") if isinstance(matched_entry.get("metadata"), dict) else {}
    feature_scope_by_trader = {
        str(trader_type): (
            str((matched_meta.get("feature_scope_by_trader") or {}).get(trader_type) or "").strip()
            if isinstance(matched_meta.get("feature_scope_by_trader"), dict)
            else ""
        )
        or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
        for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
    }
    feature_scope_signature_by_trader = {
        str(trader_type): (
            str((matched_meta.get("feature_scope_signature_by_trader") or {}).get(trader_type) or "").strip()
            if isinstance(matched_meta.get("feature_scope_signature_by_trader"), dict)
            else ""
        )
        or str(feature_scope_by_trader.get(trader_type) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
        for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
    }
    status = "ready" if matched_entry else ("snapshot_only" if snapshot_obj else "missing")
    return {
        "status": status,
        "snapshot_path": _norm_path(snapshot_path),
        "snapshot_as_of_date": str(snapshot_obj.get("as_of_date") or "").strip() or None,
        "candidate_generation_version_id": str(snapshot_obj.get("candidate_generation_version_id") or "").strip() or None,
        "snapshot_stock_selector_version_id": snapshot_version_id or None,
        "stock_selector_version_id": resolved_version_id,
        "manifest_path": _norm_path(matched_meta.get("manifest_path")),
        "design_version": str(matched_meta.get("design_version") or "").strip() or "unknown",
        "feature_set_version": str(matched_meta.get("feature_set_version") or "").strip() or "unknown",
        "label_family_version": str(matched_meta.get("label_family_version") or "").strip() or "unknown",
        "training_profile_id": str(matched_meta.get("training_profile_id") or "").strip() or "unknown",
        "feature_scope_by_trader": dict(feature_scope_by_trader),
        "feature_scope_signature_by_trader": dict(feature_scope_signature_by_trader),
        "registry_current_version_id": current_version_id or None,
        "registry_updated_at": str(current_entry.get("updated_at") or "").strip() or None,
        "registry_path": _norm_path(registry_path),
    }


def _load_rl_runtime_plan_metadata(*, trader_type: str | None) -> dict[str, Any]:
    registry_path = Path("runtime_data") / "trader_rl_incumbent_registry.json"
    registry_payload = _try_read_json_dict(registry_path) or {}
    incumbents = registry_payload.get("incumbents") if isinstance(registry_payload.get("incumbents"), dict) else {}
    wanted_traders = (
        ["stable", "trend", "opportunistic", "explorer"]
        if str(trader_type or "default") == "default"
        else [str(trader_type or "").strip()]
    )
    by_trader: dict[str, Any] = {}
    observation_versions: list[str] = []
    for trader_name in wanted_traders:
        node = incumbents.get(trader_name) if isinstance(incumbents.get(trader_name), dict) else {}
        signature = node.get("signature") if isinstance(node.get("signature"), dict) else {}
        obs = str(signature.get("observation_schema_version") or "").strip()
        if obs:
            observation_versions.append(obs)
        by_trader[str(trader_name)] = {
            "artifact_id": str(node.get("artifact_id") or "").strip() or "unknown",
            "manifest_path": _norm_path(node.get("manifest_path")) or "unknown",
            "observation_schema_version": obs or "unknown",
            "feature_set_id": str(signature.get("feature_set_id") or "").strip() or "unknown",
            "action_space_family": str(signature.get("action_space_family") or "").strip() or "unknown",
            "action_space_version": str(signature.get("action_space_version") or "").strip() or "unknown",
            "action_space_projection_mode": str(signature.get("action_space_projection_mode") or "").strip() or "unknown",
        }
    unique_obs = sorted({x for x in observation_versions if x})
    return {
        "status": "ready" if registry_payload else "missing",
        "source": "runtime_data/trader_rl_incumbent_registry.json",
        "registry_path": _norm_path(registry_path),
        "registry_updated_at": str(registry_payload.get("updated_at_utc") or "").strip() or None,
        "observation_schema_version": unique_obs[0] if len(unique_obs) == 1 else ("mixed" if unique_obs else "unknown"),
        "incumbents_by_trader": by_trader,
    }


def _build_plan_metadata(
    *,
    as_of_date: str,
    trader_type: str,
    generator_id: str,
    cfg: Any,
    plan_type: str,
    generated_at: str,
    market_env_metadata: dict[str, Any],
    stock_selection_metadata: dict[str, Any],
    rl_runtime_metadata: dict[str, Any],
    governed: bool = False,
    held_add_experiment: bool = False,
) -> dict[str, Any]:
    import zservices.trading.trading_plan_generation_service as svc

    out = {
        "as_of_date": str(as_of_date),
        "trader_type": str(trader_type),
        "generated_at": str(generated_at),
        "plan_type": str(plan_type),
        "generator_id": str(generator_id),
        "cost_model": svc._build_cost_model_snapshot(cfg),
        "market_env": dict(market_env_metadata or {}),
        "stock_selection": dict(stock_selection_metadata or {}),
        "rl_runtime": dict(rl_runtime_metadata or {}),
    }
    if governed:
        out["governed"] = True
    if held_add_experiment:
        out["held_add_experiment"] = True
    return out


def _resolve_generation_service_runtime_helpers(svc: Any) -> tuple[Any, ...]:
    return (
        svc.TradingPlanGenerationConfig,
        svc.TeamDecisionCoordinator,
        svc._apply_inverse_vol_governance_to_signals,
        svc._apply_position_sizing_to_signals,
        svc._attach_contract_validation,
        svc._attach_snapshot_universe_exclusions_to_plan_diagnostics,
        svc._baseline_plan_path_for,
        svc._build_cost_model_snapshot,
        svc._build_executable_orders_from_signals,
        svc._build_executable_orders_summary,
        svc._build_plan_summary,
        svc._build_portfolio_snapshot,
        svc._build_signals_summary,
        svc._build_trade_gate_fact,
        svc._build_trader_evidence_snapshot,
        svc._build_trader_signals_from_stock_selection_snapshot,
        svc._compute_auto_exclusions_for_snapshot,
        svc._compute_effective_generation_config_for_day,
        svc._compute_local_ohlcv_freshness,
        svc._compute_local_volatility_evidence,
        svc._date_minus_days,
        svc._dedup_keep_order,
        svc._derive_market_env_trader_suggestions_from_evidence,
        svc._ensure_dir,
        svc._extract_candidate_symbols_from_stock_selection_snapshot,
        svc._extract_excluded_symbols_from_plan_inputs_payload,
        svc._extract_stock_selection_snapshot_path,
        svc._filter_stock_selection_snapshot_excluding_symbols,
        svc._get_unified_data_manager,
        svc._governed_plan_path_for,
        svc._held_add_experiment_plan_path_for,
        svc._merge_cap_factor,
        svc._plan_path_for,
        svc._risk_thresholds_from_ssot,
        svc._suggest_cap_factor_from_market_env_evidence,
        svc._to_jsonable,
        svc._try_build_trading_plan_generation_config_from_ssot,
        svc._try_get_market_env_evidence,
        svc._try_load_json,
        svc._try_load_local_ohlcv,
        svc._try_load_paper_active_trading_policy_override,
    )


def _resolve_plan_generation_targets(trader_types: list[str] | None) -> list[str | None]:
    raw_targets: list[str | None] = trader_types if trader_types else [None]
    targets: list[str | None] = []
    seen_target_labels: set[str] = set()
    for raw_target in raw_targets:
        target_text = str(raw_target or "").strip()
        normalized_target: str | None = None if target_text in {"", "default"} else target_text
        target_label = str(normalized_target or "default")
        if target_label in seen_target_labels:
            continue
        seen_target_labels.add(target_label)
        targets.append(normalized_target)
    return targets


def _resolve_base_risk_hard_limits(
    *,
    account_config: Any | None,
    portfolio_diag: dict[str, Any],
) -> dict[str, Any] | None:
    if not isinstance(account_config, dict):
        return None
    ri = account_config.get("risk_inputs")
    if not isinstance(ri, dict) or not ri:
        return None
    try:
        from strategies.risk.risk_manager import RiskManager

        base_risk_hard_limits = RiskManager().get_hard_risk_limits(dict(ri))
        portfolio_diag["risk_hard_limits"] = base_risk_hard_limits
        return base_risk_hard_limits
    except Exception as exc:
        portfolio_diag["risk_hard_limits"] = {
            "status": "error",
            "reasons": [f"risk_manager_error:{exc}"],
        }
        return None


def generate_trading_plan_for_date(
    *,
    as_of_date: str,
    trader_types: list[str] | None,
    account_config: Any | None,
    output_dir: str,
    plan_inputs: dict[str, Any] | None,
    config: TradingPlanGenerationConfig | None = None,
    prefer_governed_output: bool = False,
) -> None:
    """生成/更新指定日期的交易计划文件。

    Contract（供 scheduler_trader_plan_export 调用）：
    - 输出：在 output_dir 下写入 `trading_plan_{trader_type}.json`（或 default）
    - full_plan 结构（最小稳定口径）：
      - plan_metadata: {as_of_date, trader_type, generator_id}
      - trading_plan: 可执行订单输出（SignalConverter long-only + 一手规则），至少包含 {orders, total_value, status}
    """
    import zservices.trading.trading_plan_generation_service as svc
    (
        TradingPlanGenerationConfig,
        TeamDecisionCoordinator,
        _apply_inverse_vol_governance_to_signals,
        _apply_position_sizing_to_signals,
        _attach_contract_validation,
        _attach_snapshot_universe_exclusions_to_plan_diagnostics,
        _baseline_plan_path_for,
        _build_cost_model_snapshot,
        _build_executable_orders_from_signals,
        _build_executable_orders_summary,
        _build_plan_summary,
        _build_portfolio_snapshot,
        _build_signals_summary,
        _build_trade_gate_fact,
        _build_trader_evidence_snapshot,
        _build_trader_signals_from_stock_selection_snapshot,
        _compute_auto_exclusions_for_snapshot,
        _compute_effective_generation_config_for_day,
        _compute_local_ohlcv_freshness,
        _compute_local_volatility_evidence,
        _date_minus_days,
        _dedup_keep_order,
        _derive_market_env_trader_suggestions_from_evidence,
        _ensure_dir,
        _extract_candidate_symbols_from_stock_selection_snapshot,
        _extract_excluded_symbols_from_plan_inputs_payload,
        _extract_stock_selection_snapshot_path,
        _filter_stock_selection_snapshot_excluding_symbols,
        _get_unified_data_manager,
        _governed_plan_path_for,
        _held_add_experiment_plan_path_for,
        _merge_cap_factor,
        _plan_path_for,
        _risk_thresholds_from_ssot,
        _suggest_cap_factor_from_market_env_evidence,
        _to_jsonable,
        _try_build_trading_plan_generation_config_from_ssot,
        _try_get_market_env_evidence,
        _try_load_json,
        _try_load_local_ohlcv,
        _try_load_paper_active_trading_policy_override,
    ) = _resolve_generation_service_runtime_helpers(svc)

    if not as_of_date:
        raise ValueError("as_of_date is required")
    if not output_dir:
        raise ValueError("output_dir is required")

    _ensure_dir(output_dir)
    cfg = config if config is not None else _try_build_trading_plan_generation_config_from_ssot()

    # account_config 暂作为占位输入：当前阶段以可验证闭环为主，避免引入不确定依赖。
    portfolio_snapshot, shares_by_symbol, portfolio_diag = _build_portfolio_snapshot(
        cfg=cfg,
        as_of_date=str(as_of_date),
        account_config=account_config,
    )

    # Risk hard limits (optional): only when upstream provides explicit risk_inputs
    # derived from SSOT account snapshot (avoid faking risk inputs when missing).
    base_risk_hard_limits = _resolve_base_risk_hard_limits(
        account_config=account_config,
        portfolio_diag=portfolio_diag,
    )

    # 生成计划的对象集合：若提供 trader_types，则逐一输出；否则输出 default。
    # 注意：传入字符串 "default" 时，正式语义仍是 canonical team/default plan，
    # 不能误当成第 5 个 trader 走 per-trader RL serving。
    targets = _resolve_plan_generation_targets(trader_types)

    # Evidence computed once per date (local SSOT only); reused across artifacts.
    market_env_evidence = _try_get_market_env_evidence(as_of_date=str(as_of_date))
    market_env_cap_factor = _suggest_cap_factor_from_market_env_evidence(market_env_evidence)
    if isinstance(market_env_evidence, dict):
        market_env_evidence = dict(market_env_evidence)
        market_env_evidence["suggested_cap_factor"] = float(market_env_cap_factor)
    market_env_trader_suggestions = _derive_market_env_trader_suggestions_from_evidence(
        as_of_date=str(as_of_date),
        evidence=dict(market_env_evidence or {}),
        traders=["stable", "trend", "opportunistic", "explorer"],
    )

    # Dynamic generation limits (long-term B): keep plans fully observable, and avoid chronic under-exposure.
    policy_override_cfg, policy_override_src = _try_load_paper_active_trading_policy_override()
    cfg_effective, generation_limits_diag = _compute_effective_generation_config_for_day(
        cfg=cfg,
        as_of_date=str(as_of_date),
        market_env_evidence=dict(market_env_evidence or {}),
        market_env_cap_factor=float(market_env_cap_factor),
        policy_config_override=dict(policy_override_cfg) if isinstance(policy_override_cfg, dict) else None,
        policy_config_override_source=str(policy_override_src or "") if policy_override_cfg is not None else None,
    )
    try:
        dm_for_fresh = _get_unified_data_manager()
    except Exception:
        dm_for_fresh = None

    # Cache auto-exclusions per snapshot_path to avoid repeated local IO across per-trader artifacts.
    snapshot_auto_exclusions_cache: dict[str, tuple[set[str], dict[str, Any]]] = {}

    for tr_type in targets:
        risk_hard_limits = dict(base_risk_hard_limits) if isinstance(base_risk_hard_limits, dict) else base_risk_hard_limits
        payload: dict[str, Any] = {}
        symbols_for_orders: list[str] = []
        team_signals: dict[str, dict[str, Any]] = {}
        team_diagnostics: dict[str, Any] | None = None
        governance: dict[str, Any] | None = None
        excluded_symbols: set[str] = set()
        excluded_info: dict[str, Any] | None = None
        snapshot_path: str = ""
        snapshot: dict[str, Any] | None = None
        snapshot_universe_exclusions: dict[str, Any] | None = None
        # Facts-only: local SSOT preflight summary for UI/ops explainability.
        local_market_data_preflight_diag: dict[str, Any] | None = None
        if plan_inputs:
            if tr_type is None:
                payload = plan_inputs.get("default") or {}
            else:
                default_payload = plan_inputs.get("default") if isinstance(plan_inputs.get("default"), dict) else {}
                trader_payload = plan_inputs.get(tr_type) if isinstance(plan_inputs.get(tr_type), dict) else {}
                payload = dict(default_payload)
                for nested_key in ("candidate_pool", "portfolio_context"):
                    if isinstance(default_payload.get(nested_key), dict) or isinstance(trader_payload.get(nested_key), dict):
                        payload[nested_key] = {
                            **(default_payload.get(nested_key) if isinstance(default_payload.get(nested_key), dict) else {}),
                            **(trader_payload.get(nested_key) if isinstance(trader_payload.get(nested_key), dict) else {}),
                        }
                payload.update(trader_payload)
            if isinstance(payload, dict):
                excluded_symbols = _extract_excluded_symbols_from_plan_inputs_payload(payload)
                team_signals_plan_inputs = None
                if excluded_symbols:
                    cp = payload.get("candidate_pool") or {}
                    excluded_info = {
                        "count": int(len(excluded_symbols)),
                        "preview": sorted(list(excluded_symbols))[:10],
                        "reason": (cp.get("excluded_reason") if isinstance(cp, dict) else None),
                    }

                snapshot_path = _extract_stock_selection_snapshot_path(payload)
                snapshot = _try_load_json(snapshot_path)
                if snapshot is not None:
                    try:
                        ue = snapshot.get("universe_exclusions")
                        snapshot_universe_exclusions = dict(ue) if isinstance(ue, dict) else None
                    except Exception:
                        snapshot_universe_exclusions = None
                    # Apply both user-provided exclusions and local-only auto-exclusions (facts-only).
                    if excluded_symbols:
                        snapshot = _filter_stock_selection_snapshot_excluding_symbols(
                            snapshot,
                            excluded_symbols=excluded_symbols,
                        )
                    if snapshot_path and bool(getattr(cfg, "enable_local_market_data_preflight", True)):
                        cached = snapshot_auto_exclusions_cache.get(str(snapshot_path))
                        if cached is None:
                            auto_excluded, auto_diag = _compute_auto_exclusions_for_snapshot(
                                snapshot=snapshot,
                                as_of_date=str(as_of_date),
                                cfg=cfg,
                                data_manager=dm_for_fresh,
                            )
                            snapshot_auto_exclusions_cache[str(snapshot_path)] = (set(auto_excluded), dict(auto_diag))
                            cached = snapshot_auto_exclusions_cache.get(str(snapshot_path))
                        auto_excluded, auto_diag = cached if cached is not None else (set(), {})
                        if isinstance(auto_diag, dict) and auto_diag:
                            local_market_data_preflight_diag = dict(auto_diag)
                        if isinstance(auto_diag, dict) and str(auto_diag.get("status") or "") == "error":
                            # Fail-fast: block plan export rather than emitting misleading artifacts.
                            reason = str(auto_diag.get("reason") or "local_market_data_preflight_failed")
                            detail = ""
                            pf = auto_diag.get("preflight_error")
                            if isinstance(pf, dict):
                                # Keep the exception message small but actionable for UI/logs.
                                for k in ("error", "reason", "message"):
                                    if pf.get(k):
                                        detail = str(pf.get(k))
                                        break
                            if detail:
                                raise RuntimeError(f"local_market_data_preflight_failed: {reason}: {detail}")
                            raise RuntimeError(f"local_market_data_preflight_failed: {reason}")
                        if auto_excluded:
                            excluded_symbols |= set(auto_excluded)
                            snapshot = _filter_stock_selection_snapshot_excluding_symbols(
                                snapshot,
                                excluded_symbols=excluded_symbols,
                            )
                            # Merge explainability (do not overwrite manual exclusion info).
                            if excluded_info is None:
                                excluded_info = {"count": 0, "preview": [], "reason": None}
                            excluded_info = dict(excluded_info)
                            excluded_info["auto_exclusions"] = {
                                "count": int(len(auto_excluded)),
                                "preview": sorted(list(auto_excluded))[:10],
                                "diagnostics": dict(auto_diag),
                            }
                team_generation_risk_hard_limits = _apply_reentry_governance_to_risk_hard_limits(
                    as_of_date=str(as_of_date),
                    cfg=cfg_effective,
                    base_risk_hard_limits=risk_hard_limits,
                    market_env_evidence=dict(market_env_evidence or {}),
                    account_config=account_config if isinstance(account_config, dict) else None,
                    snapshot=snapshot,
                    trader_type=str(tr_type or "default"),
                )
                team_signals_plan_inputs = _plan_inputs().without_held_add_experiment_flag_for_trader(
                    plan_inputs=plan_inputs if isinstance(plan_inputs, dict) else None,
                    trader_type=str(tr_type) if tr_type else None,
                )
                team_signals_plan_inputs = _maybe_preseed_plan_inputs_with_preview_seat_state_snapshot(
                    plan_inputs_payload=team_signals_plan_inputs,
                    as_of_date=str(as_of_date),
                    trader_type=str(tr_type) if tr_type else None,
                    trader_types=list(trader_types) if isinstance(trader_types, list) else None,
                    snapshot=snapshot if isinstance(snapshot, dict) else None,
                    account_config=account_config if isinstance(account_config, dict) else None,
                    cfg=cfg_effective,
                    risk_hard_limits=dict(team_generation_risk_hard_limits or {}),
                    load_json=_try_load_json,
                )

                if tr_type is None:
                    if snapshot is not None:
                        coordinator = TeamDecisionCoordinator(cfg=cfg_effective)
                        team_signals, team_diagnostics = coordinator.build_team_signals(
                            snapshot,
                            as_of_date=str(as_of_date),
                            market_env_trader_suggestions=market_env_trader_suggestions,
                            plan_inputs=team_signals_plan_inputs,
                            account_config=account_config,
                        )
                        if local_market_data_preflight_diag and isinstance(team_diagnostics, dict):
                            pf = (
                                local_market_data_preflight_diag.get("preflight")
                                if isinstance(local_market_data_preflight_diag.get("preflight"), dict)
                                else {}
                            )
                            pfe_obj = local_market_data_preflight_diag.get("preflight_error")
                            pfe: dict[str, Any] | None = dict(pfe_obj) if isinstance(pfe_obj, dict) else None
                            pfe_out: dict[str, Any] | None = None
                            if isinstance(pfe, dict):
                                pfe_out = {
                                    k: pfe.get(k)
                                    for k in (
                                        "status",
                                        "reason",
                                        "error",
                                        "missing_files",
                                        "behind_count",
                                        "insufficient_history",
                                    )
                                    if k in pfe
                                }
                            team_diagnostics["local_market_data_preflight"] = {
                                "status": local_market_data_preflight_diag.get("status"),
                                "reason": local_market_data_preflight_diag.get("reason"),
                                "as_of_date": local_market_data_preflight_diag.get("as_of_date"),
                                "candidate_symbols_checked": local_market_data_preflight_diag.get(
                                    "candidate_symbols_checked"
                                ),
                                "excluded": {
                                    "total": local_market_data_preflight_diag.get("excluded_total"),
                                    "behind": local_market_data_preflight_diag.get("excluded_behind"),
                                    "insufficient_history": local_market_data_preflight_diag.get(
                                        "excluded_insufficient_history"
                                    ),
                                    "not_tradable_as_of": local_market_data_preflight_diag.get(
                                        "excluded_not_tradable_as_of"
                                    ),
                                    "preview": list(
                                        (local_market_data_preflight_diag.get("excluded_preview") or [])[:10]
                                    ),
                                },
                                "preflight": {
                                    k: pf.get(k)
                                    for k in (
                                        "status",
                                        "need_start_yyyymmdd",
                                        "need_end_yyyymmdd",
                                        "window_start",
                                        "window_end_iso",
                                        "checked",
                                        "missing_files",
                                        "behind_count",
                                        "insufficient_history",
                                        "excluded_symbols_count",
                                        "max_date_global",
                                        "min_date_global",
                                        "degraded",
                                        "cache_hit",
                                    )
                                    if k in pf
                                },
                                "preflight_error": pfe_out,
                            }
                            team_diagnostics["local_market_data_preflight_artifacts"] = {
                                "last": "runtime_data/local_market_data_preflight_last.json"
                            }
                        if excluded_info:
                            if team_diagnostics is None:
                                team_diagnostics = {}
                            if isinstance(team_diagnostics, dict):
                                team_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
                    else:
                        team_signals = {}
                        team_diagnostics = {"reason": "missing_stock_selection_snapshot"}
                        if excluded_info and isinstance(team_diagnostics, dict):
                            team_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
                else:
                    # Prefer deriving candidates from the already-loaded snapshot to avoid double IO.
                    if snapshot is not None:
                        symbols_for_orders = _extract_candidate_symbols_from_stock_selection_snapshot(
                            snapshot,
                            trader_type=str(tr_type),
                        )
            gov = payload.get("governance")
            if isinstance(gov, dict) and gov:
                governance = dict(gov)

        risk_hard_limits = _apply_reentry_governance_to_risk_hard_limits(
            as_of_date=str(as_of_date),
            cfg=cfg_effective,
            base_risk_hard_limits=risk_hard_limits,
            market_env_evidence=dict(market_env_evidence or {}),
            account_config=account_config if isinstance(account_config, dict) else None,
            snapshot=snapshot,
            trader_type=str(tr_type or "default"),
        )

        portfolio = dict(portfolio_snapshot)
        canonical_plan_inputs = _plan_inputs().without_held_add_experiment_flag_for_trader(
            plan_inputs=plan_inputs if isinstance(plan_inputs, dict) else None,
            trader_type=str(tr_type) if tr_type else None,
        )
        canonical_plan_inputs = _maybe_preseed_plan_inputs_with_preview_seat_state_snapshot(
            plan_inputs_payload=canonical_plan_inputs,
            as_of_date=str(as_of_date),
            trader_type=str(tr_type) if tr_type else None,
            trader_types=list(trader_types) if isinstance(trader_types, list) else None,
            snapshot=snapshot if isinstance(snapshot, dict) else None,
            account_config=account_config if isinstance(account_config, dict) else None,
            cfg=cfg_effective,
            risk_hard_limits=dict(risk_hard_limits or {}),
            load_json=_try_load_json,
        )

        # Phase B: CandidatePool is NOT an order list.
        # - Per-trader plan: bounded and derived from that trader's scores.
        # - Default plan: fused team plan (Phase B1 deterministic baseline).
        if tr_type is None:
            signals = dict(team_signals or {})
            plan_diagnostics: dict[str, Any] | None = team_diagnostics
            if snapshot_universe_exclusions and isinstance(plan_diagnostics, dict):
                plan_diagnostics.setdefault(
                    "universe_exclusions",
                    dict(snapshot_universe_exclusions),
                )
            if not signals:
                team_reason = (
                    (team_diagnostics or {}).get("reason") if isinstance(team_diagnostics, dict) else None
                )
                reason = str(team_reason or "no_team_signals")
                trading_plan = {
                    "orders": [],
                    "total_value": float(cfg_effective.total_value_default),
                    "status": "no_signals",
                    "reason": f"{reason} (tp_v2_team_pipeline)",
                }
                exec_diag = {"status": "skipped", "reason": "no_signals"}
            else:
                if isinstance(plan_diagnostics, dict) and isinstance(risk_hard_limits, dict):
                    plan_diagnostics["risk_hard_limits"] = dict(risk_hard_limits)
                    plan_diagnostics["risk_trade_permissions"] = _risk_trade_permissions(risk_hard_limits)
                if _risk_blocks_all_order_building(risk_hard_limits):
                    if isinstance(plan_diagnostics, dict):
                        plan_diagnostics["risk_hard_limits_blocked_all_orders"] = True
                    trading_plan = {
                        "orders": [],
                        "total_value": float(cfg_effective.total_value_default),
                        "status": "risk_blocked",
                        "reason": f"risk_hard_limits:{risk_hard_limits.get('status')}",
                    }
                    exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    order_builder_plan_inputs = _build_default_order_builder_plan_inputs_with_live_team_budget(
                        plan_inputs_payload=canonical_plan_inputs,
                        as_of_date=str(as_of_date),
                        trader_types=list(trader_types) if isinstance(trader_types, list) else None,
                        signals=dict(signals or {}),
                        account_config=account_config if isinstance(account_config, dict) else None,
                        cfg=cfg_effective,
                        risk_hard_limits=dict(risk_hard_limits or {}),
                        load_json=_try_load_json,
                    )
                    # TradingPolicy (赚钱语义基线): apply to default/team plan only.
                    # - Deterministic, local-only, and fully observable in diagnostics.
                    # - Avoid mechanical liquidation: holdings can be carried forward unless budgets require selling.
                    try:
                        from zservices.trading.trading_policy_service import apply_trading_policy

                        policy_override = policy_override_cfg
                        policy_override_source = policy_override_src

                        cost_price_by_symbol: dict[str, float] = {}
                        if isinstance(account_config, dict):
                            pos = account_config.get("positions")
                            if isinstance(pos, dict):
                                for _sym, row in pos.items():
                                    if not _sym or not isinstance(row, dict):
                                        continue
                                    if "cost_price" in row:
                                        try:
                                            cp = float(row.get("cost_price") or 0.0)
                                        except Exception:
                                            cp = 0.0
                                        if cp > 0.0:
                                            cost_price_by_symbol[str(_sym)] = float(cp)

                        # Stop-loss trend evidence input: best-effort recent close series for current holdings.
                        closes_by_symbol: dict[str, list[float]] = {}
                        try:
                            dm2 = _get_unified_data_manager()
                        except Exception:
                            dm2 = None
                        if dm2 is not None:
                            try:
                                # Keep this bounded: only load history for current holdings.
                                lookback_days = 120
                                start_date = _date_minus_days(str(as_of_date), days=int(lookback_days))
                                for _sym in list((shares_by_symbol or {}).keys()):
                                    if not _sym:
                                        continue
                                    df = _try_load_local_ohlcv(
                                        data_manager=dm2,
                                        symbol=str(_sym),
                                        start_date=str(start_date),
                                        end_date=str(as_of_date),
                                    )
                                    if df is None or getattr(df, "empty", True) or "close" not in df.columns:
                                        continue
                                    try:
                                        series = [float(x) for x in df["close"].dropna().astype(float).tolist()]
                                    except Exception:
                                        continue
                                    if series:
                                        closes_by_symbol[str(_sym)] = series
                            except Exception:
                                closes_by_symbol = {}

                        per_name_cap: float | None = None
                        if isinstance(risk_hard_limits, dict) and bool(
                            _risk_trade_permissions(risk_hard_limits).get("allow_new_buy")
                        ):
                            try:
                                per_name_cap = float(
                                    risk_hard_limits.get("effective_position_limit")
                                )
                            except Exception:
                                per_name_cap = None
                            if per_name_cap is not None and per_name_cap < 0.0:
                                per_name_cap = None

                        signals, policy_diag = apply_trading_policy(
                            as_of_date=str(as_of_date),
                            cfg=cfg_effective,
                            signals=dict(signals or {}),
                            market_env_evidence=dict(market_env_evidence or {}),
                            portfolio=dict(portfolio),
                            shares_by_symbol=dict(shares_by_symbol),
                            cost_price_by_symbol=dict(cost_price_by_symbol),
                            closes_by_symbol=dict(closes_by_symbol),
                            plan_context="team",
                            per_name_cap=per_name_cap,
                            policy_config_override=policy_override,
                        )
                        if plan_diagnostics is None:
                            plan_diagnostics = {}
                        if isinstance(plan_diagnostics, dict):
                            plan_diagnostics["trading_policy"] = dict(policy_diag)
                            if policy_override_source:
                                plan_diagnostics["trading_policy_active_source"] = {
                                    "status": "success",
                                    "path": str(policy_override_source),
                                }
                    except Exception as exc:
                        if plan_diagnostics is None:
                            plan_diagnostics = {}
                        if isinstance(plan_diagnostics, dict):
                            plan_diagnostics["trading_policy"] = {
                                "status": "error",
                                "reason": f"policy_error:{exc}",
                            }

                    # Phase 0/1: 默认(team)计划的“仓位上限 + 卖出/减仓证据”
                    # 目标（贴近赚钱）：把“仓位是否被 cap / 是否建议减仓”变成可回放证据，并且能通过开关回滚。
                    #
                    # 注意：这些模块只作用于 default/team 计划（tr_type is None），不影响 per-trader 计划（避免重复换手）。

                    # Phase 0: PositionSizer（仓位上限层）
                    try:
                        ps_mode_req = str(
                            _get_runtime_trading_plan_generation_config(
                                "position_sizing.mode_requested", "kelly_cap_only", cfg_effective
                            )
                            or ""
                        ).strip()
                        ps_apply_req = str(
                            _get_runtime_trading_plan_generation_config(
                                "position_sizing.apply_mode_requested", "enforce", cfg_effective
                            )
                            or ""
                        ).strip()
                    except Exception:
                        ps_mode_req = "off"
                        ps_apply_req = "shadow"

                    if str(ps_mode_req or "").strip().lower() != "off":
                        vol_evidence_for_ps: dict[str, Any] | None = None
                        try:
                            dm_ps = _get_unified_data_manager()
                        except Exception:
                            dm_ps = None
                        if dm_ps is not None:
                            try:
                                vol_evidence_for_ps = _compute_local_volatility_evidence(
                                    data_manager=dm_ps,
                                    symbols=list((signals or {}).keys()),
                                    as_of_date=str(as_of_date),
                                    lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                                )
                                if isinstance(plan_diagnostics, dict) and "position_sizing_preview" not in plan_diagnostics:
                                    plan_diagnostics["position_sizing_preview"] = dict(vol_evidence_for_ps or {})
                            except Exception:
                                vol_evidence_for_ps = None

                        try:
                            signals, ps_diag = _apply_position_sizing_to_signals(
                                as_of_date=str(as_of_date),
                                cfg=cfg_effective,
                                signals=dict(signals or {}),
                                vol_evidence=vol_evidence_for_ps,
                                mode_requested=str(ps_mode_req),
                                apply_mode_requested=str(ps_apply_req),
                            )
                        except Exception as exc:
                            ps_diag = {
                                "status": "error",
                                "reason": f"position_sizing_error:{exc}",
                                "mode_requested": str(ps_mode_req),
                                "apply_mode_requested": str(ps_apply_req),
                                "facts_only": True,
                            }

                        if plan_diagnostics is None:
                            plan_diagnostics = {}
                        if isinstance(plan_diagnostics, dict):
                            plan_diagnostics["position_sizing"] = dict(ps_diag or {})
                            # 禁止 silent fallback：只有在“请求 enforce 但未生效”时才算降级事件
                            try:
                                req = str((ps_diag or {}).get("apply_mode_requested") or "")
                                eff = str((ps_diag or {}).get("apply_mode_effective") or "")
                                if req == "enforce" and eff != "enforce":
                                    plan_diagnostics.setdefault("degradation_events", [])
                                    if isinstance(plan_diagnostics.get("degradation_events"), list):
                                        plan_diagnostics["degradation_events"].append(
                                            f"position_sizing:{(ps_diag or {}).get('reason') or 'degraded'}"
                                        )
                            except Exception:
                                pass

                    # Phase 1: ExitPolicy（卖出/减仓证据；cap-down only）
                    try:
                        try:
                            ep_apply_req = str(
                                _get_runtime_trading_plan_generation_config(
                                    "exit_policy.apply_mode_requested", "enforce", cfg_effective
                                )
                                or ""
                            ).strip()
                            ep_horizon = int(
                                _get_runtime_trading_plan_generation_config(
                                    "exit_policy.horizon_days", 5, cfg_effective
                                )
                                or 5
                            )
                            ep_require_ack = bool(
                                _get_runtime_trading_plan_generation_config(
                                    "exit_policy.require_ack", True, cfg_effective
                                )
                            )
                            ep_calib_path = _get_runtime_trading_plan_generation_config(
                                "exit_policy.calibration_path", None, cfg_effective
                            )
                            ep_calib_path = str(ep_calib_path).strip() if ep_calib_path is not None else ""
                        except Exception:
                            ep_apply_req = "shadow"
                            ep_horizon = 5
                            ep_require_ack = True
                            ep_calib_path = ""

                        from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_exit_policy import (
                            apply_exit_policy_to_signals,
                        )

                        signals2, ep_diag = apply_exit_policy_to_signals(
                            as_of_date=str(as_of_date),
                            signals=dict(signals or {}),
                            apply_mode_requested=str(ep_apply_req),
                            horizon_days=int(ep_horizon),
                            calibration_path=(str(ep_calib_path) if str(ep_calib_path).strip() else None),
                            require_ack=bool(ep_require_ack),
                            ack_item_id=None,
                        )
                        if plan_diagnostics is None:
                            plan_diagnostics = {}
                        if isinstance(plan_diagnostics, dict):
                            plan_diagnostics["exit_policy"] = dict(ep_diag or {})

                            req = str((ep_diag or {}).get("apply_mode_requested") or "")
                            eff = str((ep_diag or {}).get("apply_mode_effective") or "")
                            if req == "enforce" and eff != "enforce":
                                plan_diagnostics.setdefault("degradation_events", [])
                                if isinstance(plan_diagnostics.get("degradation_events"), list):
                                    plan_diagnostics["degradation_events"].append(
                                        f"exit_policy:{(ep_diag or {}).get('reason') or 'degraded'}"
                                    )
                            # Apply only when effective enforce; cap-down only.
                            if str((ep_diag or {}).get("apply_mode_effective") or "") == "enforce":
                                signals = dict(signals2 or {})
                    except Exception as exc:
                        if plan_diagnostics is None:
                            plan_diagnostics = {}
                        if isinstance(plan_diagnostics, dict):
                            plan_diagnostics["exit_policy"] = {
                                "facts_only": True,
                                "apply_mode_requested": "enforce",
                                "apply_mode_effective": "shadow",
                                "status": "error",
                                "reason": f"exit_policy_error:{exc}",
                            }

                    orders, exec_diag = _build_executable_orders_from_signals(
                        as_of_date=str(as_of_date),
                        cfg=cfg_effective,
                        portfolio=portfolio,
                        shares_by_symbol=dict(shares_by_symbol),
                        signals=dict(signals or {}),
                        seat_state_snapshot=_build_order_builder_seat_state_snapshot(
                            plan_inputs_payload=order_builder_plan_inputs,
                            as_of_date=str(as_of_date),
                            trader_type=str(tr_type) if tr_type else "default",
                            account_config=account_config if isinstance(account_config, dict) else None,
                            diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
                            load_json=_try_load_json,
                        ),
                        risk_hard_limits=risk_hard_limits,
                        enable_rebalance=True,
                    )
                    # Surface a stable summary bucket at the plan diagnostics level for UI/governance.
                    if isinstance(plan_diagnostics, dict):
                        try:
                            rs = (exec_diag or {}).get("rebalance_scheduler") if isinstance(exec_diag, dict) else None
                            if isinstance(rs, dict):
                                plan_diagnostics["rebalance_scheduler"] = dict(rs)
                                req = str(rs.get("apply_mode_requested") or "")
                                eff = str(rs.get("apply_mode_effective") or "")
                                if req == "enforce" and eff != "enforce":
                                    plan_diagnostics.setdefault("degradation_events", [])
                                    if isinstance(plan_diagnostics.get("degradation_events"), list):
                                        plan_diagnostics["degradation_events"].append(
                                            f"rebalance_scheduler:{rs.get('reason') or 'degraded'}"
                                        )
                        except Exception:
                            pass
                    if not orders:
                        risk_status = str((risk_hard_limits or {}).get("status") or "").strip().lower()
                        if risk_status == "risk_blocked":
                            trading_plan = {
                                "orders": [],
                                "total_value": float(cfg_effective.total_value_default),
                                "status": "risk_blocked",
                                "reason": "risk_sell_only_no_executable_orders (tp_v2_team_pipeline)",
                            }
                        else:
                            trading_plan = {
                                "orders": [],
                                "total_value": float(cfg_effective.total_value_default),
                                "status": "no_signals",
                                "reason": "no_executable_orders (tp_v2_team_pipeline)",
                            }
                    else:
                        trading_plan = {
                            "orders": list(orders),
                            "total_value": float(sum(float(o.get("value") or 0.0) for o in orders)),
                            "status": "success",
                            "source": "signal_converter",
                        }
        else:
            plan_diagnostics = None
            # Phase B3-2: per-trader evidence must be derivable from local SSOT snapshot paths.
            # Important: even if symbols_for_orders is empty (plan_inputs missing candidates), we still try
            # to build per-trader signals from the stock selection snapshot; this enables offline eval.
            trader_diag: dict[str, Any] | None = None
            signals = {}
            dm = None
            history_cache: dict[str, Any] = {}
            if snapshot is not None:
                try:
                    dm = _get_unified_data_manager()
                    dm_reason: str | None = "ok"
                except Exception as exc:
                    dm = None
                    dm_reason = f"data_manager_load_error: {exc}"
                signals, trader_diag = _build_trader_signals_from_stock_selection_snapshot(
                    snapshot,
                    trader_type=str(tr_type),
                    as_of_date=str(as_of_date),
                    cfg=cfg_effective,
                    data_manager=dm,
                    history_cache=history_cache,
                    plan_inputs=canonical_plan_inputs,
                    account_config=account_config if isinstance(account_config, dict) else None,
                )
                plan_diagnostics = {"data_manager": {"reason": dm_reason}, "trader": trader_diag}
                if excluded_info and isinstance(plan_diagnostics, dict):
                    plan_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
                if snapshot_universe_exclusions and isinstance(plan_diagnostics, dict):
                    plan_diagnostics.setdefault(
                        "universe_exclusions",
                        dict(snapshot_universe_exclusions),
                    )
            else:
                plan_diagnostics = {
                    "reason": "missing_stock_selection_snapshot" if snapshot_path else "missing_stock_selection_snapshot_path"
                }
                if excluded_info and isinstance(plan_diagnostics, dict):
                    plan_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)

            # C1 fail-fast: do NOT synthesize signals from candidate scores.
            # If we cannot derive trader signals from local SSOT (snapshot + local OHLCV),
            # output `no_signals`/`error` and record diagnostics; avoid generating tradable-looking plans.
            if plan_diagnostics is None:
                plan_diagnostics = {}
            plan_diagnostics["fail_fast"] = True

            if not signals:
                # Prefer a precise, stable reason code from diagnostics when we fail-fast
                # (C1): avoid emitting tradable-looking outputs without evidence.
                base_reason = "no_trader_signals"
                try:
                    if not symbols_for_orders and not str(snapshot_path or ""):
                        base_reason = "no_candidates"

                    diag_reason: str | None = None
                    if isinstance(plan_diagnostics, dict):
                        trader_diag = plan_diagnostics.get("trader")
                        if isinstance(trader_diag, dict):
                            diag_reason = str(trader_diag.get("reason") or "") or None
                        if diag_reason is None:
                            diag_reason = str(plan_diagnostics.get("reason") or "") or None
                    if diag_reason:
                        base_reason = diag_reason
                except Exception:
                    pass
                trading_plan = {
                    "orders": [],
                    "total_value": float(cfg_effective.total_value_default),
                    "status": "no_signals",
                    "reason": f"{base_reason} (tp_v2_team_pipeline)",
                }
                exec_diag = {"status": "skipped", "reason": "no_signals"}
            else:
                if isinstance(plan_diagnostics, dict) and isinstance(risk_hard_limits, dict):
                    plan_diagnostics["risk_hard_limits"] = dict(risk_hard_limits)
                    plan_diagnostics["risk_trade_permissions"] = _risk_trade_permissions(risk_hard_limits)
                if _risk_blocks_all_order_building(risk_hard_limits):
                    if isinstance(plan_diagnostics, dict):
                        plan_diagnostics["risk_hard_limits_blocked_all_orders"] = True
                    trading_plan = {
                        "orders": [],
                        "total_value": float(cfg_effective.total_value_default),
                        "status": "risk_blocked",
                        "reason": f"risk_hard_limits:{risk_hard_limits.get('status')}",
                    }
                    exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    # TradingPolicy apply for the canonical default plan even when we are in the
                    # per-trader snapshot branch (e.g., default derived from snapshot paths).
                    # This ensures paper auto-evolution (runtime_data/paper_active) has an effect.
                    if str(tr_type) == "default":
                        try:
                            from zservices.trading.trading_policy_service import (
                                apply_trading_policy,
                            )

                            policy_override = policy_override_cfg
                            policy_override_source = policy_override_src

                            cost_price_by_symbol: dict[str, float] = {}
                            if isinstance(account_config, dict):
                                pos = account_config.get("positions")
                                if isinstance(pos, dict):
                                    for _sym, row in pos.items():
                                        if not _sym or not isinstance(row, dict):
                                            continue
                                        if "cost_price" in row:
                                            try:
                                                cp = float(row.get("cost_price") or 0.0)
                                            except Exception:
                                                cp = 0.0
                                            if cp > 0.0:
                                                cost_price_by_symbol[str(_sym)] = float(cp)

                            per_name_cap: float | None = None
                            if isinstance(risk_hard_limits, dict) and bool(
                                _risk_trade_permissions(risk_hard_limits).get("allow_new_buy")
                            ):
                                try:
                                    per_name_cap = float(
                                        risk_hard_limits.get("effective_position_limit")
                                    )
                                except Exception:
                                    per_name_cap = None
                                if per_name_cap is not None and per_name_cap < 0.0:
                                    per_name_cap = None

                            signals, policy_diag = apply_trading_policy(
                                as_of_date=str(as_of_date),
                                cfg=cfg_effective,
                                signals=dict(signals or {}),
                                market_env_evidence=dict(market_env_evidence or {}),
                                portfolio=dict(portfolio),
                                shares_by_symbol=dict(shares_by_symbol),
                                cost_price_by_symbol=dict(cost_price_by_symbol),
                                per_name_cap=per_name_cap,
                                policy_config_override=policy_override,
                            )
                            if plan_diagnostics is None:
                                plan_diagnostics = {}
                            if isinstance(plan_diagnostics, dict):
                                plan_diagnostics["trading_policy"] = dict(policy_diag)
                                if policy_override_source:
                                    plan_diagnostics["trading_policy_active_source"] = {
                                        "status": "success",
                                        "path": str(policy_override_source),
                                    }
                        except Exception as exc:
                            if plan_diagnostics is None:
                                plan_diagnostics = {}
                            if isinstance(plan_diagnostics, dict):
                                plan_diagnostics["trading_policy"] = {
                                    "status": "error",
                                    "reason": f"policy_error:{exc}",
                                }

                    # Phase 0/1: default/team 计划的“仓位上限 + 卖出/减仓证据”
                    # 说明（防脑裂）：
                    # - 这里虽然处于 per-trader snapshot 分支，但 tr_type==default 仍是 canonical team/default 计划产物；
                    # - 因此 PositionSizer/ExitPolicy/RebalanceScheduler 需要与 tp_v2_team_pipeline 保持一致，否则“默认计划”会出现能力缺失。
                    if str(tr_type) == "default":
                        # Phase 0: PositionSizer（仓位上限层）
                        try:
                            ps_mode_req = str(
                                _get_runtime_trading_plan_generation_config(
                                    "position_sizing.mode_requested", "kelly_cap_only", cfg_effective
                                )
                                or ""
                            ).strip()
                            ps_apply_req = str(
                                _get_runtime_trading_plan_generation_config(
                                    "position_sizing.apply_mode_requested", "enforce", cfg_effective
                                )
                                or ""
                            ).strip()
                        except Exception:
                            ps_mode_req = "off"
                            ps_apply_req = "shadow"

                        if str(ps_mode_req or "").strip().lower() != "off":
                            vol_evidence_for_ps: dict[str, Any] | None = None
                            try:
                                dm_ps = _get_unified_data_manager()
                            except Exception:
                                dm_ps = None
                            if dm_ps is not None:
                                try:
                                    vol_evidence_for_ps = _compute_local_volatility_evidence(
                                        data_manager=dm_ps,
                                        symbols=list((signals or {}).keys()),
                                        as_of_date=str(as_of_date),
                                        lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                                    )
                                    if isinstance(plan_diagnostics, dict) and "position_sizing_preview" not in plan_diagnostics:
                                        plan_diagnostics["position_sizing_preview"] = dict(vol_evidence_for_ps or {})
                                except Exception:
                                    vol_evidence_for_ps = None

                            try:
                                signals, ps_diag = _apply_position_sizing_to_signals(
                                    as_of_date=str(as_of_date),
                                    cfg=cfg_effective,
                                    signals=dict(signals or {}),
                                    vol_evidence=vol_evidence_for_ps,
                                    mode_requested=str(ps_mode_req),
                                    apply_mode_requested=str(ps_apply_req),
                                )
                            except Exception as exc:
                                ps_diag = {
                                    "status": "error",
                                    "reason": f"position_sizing_error:{exc}",
                                    "mode_requested": str(ps_mode_req),
                                    "apply_mode_requested": str(ps_apply_req),
                                    "facts_only": True,
                                }

                            if plan_diagnostics is None:
                                plan_diagnostics = {}
                            if isinstance(plan_diagnostics, dict):
                                plan_diagnostics["position_sizing"] = dict(ps_diag or {})
                                try:
                                    req = str((ps_diag or {}).get("apply_mode_requested") or "")
                                    eff = str((ps_diag or {}).get("apply_mode_effective") or "")
                                    if req == "enforce" and eff != "enforce":
                                        plan_diagnostics.setdefault("degradation_events", [])
                                        if isinstance(plan_diagnostics.get("degradation_events"), list):
                                            plan_diagnostics["degradation_events"].append(
                                                f"position_sizing:{(ps_diag or {}).get('reason') or 'degraded'}"
                                            )
                                except Exception:
                                    pass

                        # Phase 1: ExitPolicy（卖出/减仓证据；cap-down only）
                        try:
                            try:
                                ep_apply_req = str(
                                    _get_runtime_trading_plan_generation_config(
                                        "exit_policy.apply_mode_requested", "enforce", cfg_effective
                                    )
                                    or ""
                                ).strip()
                                ep_horizon = int(
                                    _get_runtime_trading_plan_generation_config(
                                        "exit_policy.horizon_days", 5, cfg_effective
                                    )
                                    or 5
                                )
                                ep_require_ack = bool(
                                    _get_runtime_trading_plan_generation_config(
                                        "exit_policy.require_ack", True, cfg_effective
                                    )
                                )
                                ep_calib_path = _get_runtime_trading_plan_generation_config(
                                    "exit_policy.calibration_path", None, cfg_effective
                                )
                                ep_calib_path = str(ep_calib_path).strip() if ep_calib_path is not None else ""
                            except Exception:
                                ep_apply_req = "shadow"
                                ep_horizon = 5
                                ep_require_ack = True
                                ep_calib_path = ""

                            from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_exit_policy import (
                                apply_exit_policy_to_signals,
                            )

                            signals2, ep_diag = apply_exit_policy_to_signals(
                                as_of_date=str(as_of_date),
                                signals=dict(signals or {}),
                                apply_mode_requested=str(ep_apply_req),
                                horizon_days=int(ep_horizon),
                                calibration_path=(str(ep_calib_path) if str(ep_calib_path).strip() else None),
                                require_ack=bool(ep_require_ack),
                                ack_item_id=None,
                            )
                            if plan_diagnostics is None:
                                plan_diagnostics = {}
                            if isinstance(plan_diagnostics, dict):
                                plan_diagnostics["exit_policy"] = dict(ep_diag or {})

                                req = str((ep_diag or {}).get("apply_mode_requested") or "")
                                eff = str((ep_diag or {}).get("apply_mode_effective") or "")
                                if req == "enforce" and eff != "enforce":
                                    plan_diagnostics.setdefault("degradation_events", [])
                                    if isinstance(plan_diagnostics.get("degradation_events"), list):
                                        plan_diagnostics["degradation_events"].append(
                                            f"exit_policy:{(ep_diag or {}).get('reason') or 'degraded'}"
                                        )
                                # Apply only when effective enforce; cap-down only.
                                if str((ep_diag or {}).get("apply_mode_effective") or "") == "enforce":
                                    signals = dict(signals2 or {})
                        except Exception as exc:
                            if plan_diagnostics is None:
                                plan_diagnostics = {}
                            if isinstance(plan_diagnostics, dict):
                                plan_diagnostics["exit_policy"] = {
                                    "facts_only": True,
                                    "apply_mode_requested": "enforce",
                                    "apply_mode_effective": "shadow",
                                    "status": "error",
                                    "reason": f"exit_policy_error:{exc}",
                                }

                    orders, exec_diag = _build_executable_orders_from_signals(
                        as_of_date=str(as_of_date),
                        cfg=cfg_effective,
                        portfolio=portfolio,
                        shares_by_symbol=dict(shares_by_symbol),
                        signals=dict(signals or {}),
                        seat_state_snapshot=_build_order_builder_seat_state_snapshot(
                            plan_inputs_payload=canonical_plan_inputs,
                            as_of_date=str(as_of_date),
                            trader_type=str(tr_type) if tr_type else "default",
                            account_config=account_config if isinstance(account_config, dict) else None,
                            diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
                            load_json=_try_load_json,
                        ),
                        risk_hard_limits=risk_hard_limits,
                        enable_rebalance=(str(tr_type) == "default"),
                    )
                    # Phase 0: RebalanceScheduler diagnostics lives inside executable_orders (impl detail).
                    # Surface a stable summary bucket at the plan diagnostics level for UI/governance.
                    if isinstance(plan_diagnostics, dict):
                        try:
                            rs = (exec_diag or {}).get("rebalance_scheduler") if isinstance(exec_diag, dict) else None
                            if isinstance(rs, dict):
                                plan_diagnostics["rebalance_scheduler"] = dict(rs)
                                req = str(rs.get("apply_mode_requested") or "")
                                eff = str(rs.get("apply_mode_effective") or "")
                                if req == "enforce" and eff != "enforce":
                                    plan_diagnostics.setdefault("degradation_events", [])
                                    if isinstance(plan_diagnostics.get("degradation_events"), list):
                                        plan_diagnostics["degradation_events"].append(
                                            f"rebalance_scheduler:{rs.get('reason') or 'degraded'}"
                                        )
                        except Exception:
                            pass
                    if not orders:
                        risk_status = str((risk_hard_limits or {}).get("status") or "").strip().lower()
                        if risk_status == "risk_blocked":
                            trading_plan = {
                                "orders": [],
                                "total_value": float(cfg_effective.total_value_default),
                                "status": "risk_blocked",
                                "reason": "risk_sell_only_no_executable_orders (tp_v2_team_pipeline)",
                            }
                        else:
                            trading_plan = {
                                "orders": [],
                                "total_value": float(cfg_effective.total_value_default),
                                "status": "no_signals",
                                "reason": "no_executable_orders (tp_v2_team_pipeline)",
                            }
                    else:
                        trading_plan = {
                            "orders": list(orders),
                            "total_value": float(sum(float(o.get("value") or 0.0) for o in orders)),
                            "status": "success",
                            "source": "signal_converter",
                        }

        # Evidence: portfolio snapshot used for planning (facts-only).
        if plan_diagnostics is None:
            plan_diagnostics = {}
        # Evidence: snapshot-level universe_exclusions (non-tradable/stale) for explainability.
        # Attach it at a late point so it cannot be accidentally skipped when early diagnostics is None.
        if isinstance(plan_diagnostics, dict):
            plan_diagnostics = _attach_snapshot_universe_exclusions_to_plan_diagnostics(
                plan_diagnostics=dict(plan_diagnostics),
                snapshot_universe_exclusions=dict(snapshot_universe_exclusions)
                if isinstance(snapshot_universe_exclusions, dict)
                else None,
            )
        if isinstance(plan_diagnostics, dict) and "portfolio" not in plan_diagnostics:
            plan_diagnostics["portfolio"] = dict(portfolio_diag)
        if isinstance(plan_diagnostics, dict) and isinstance(risk_hard_limits, dict):
            reentry_diag = (
                (risk_hard_limits.get("evidence") or {}).get("reentry_governance")
                if isinstance(risk_hard_limits.get("evidence"), dict)
                else None
            )
            if isinstance(reentry_diag, dict):
                plan_diagnostics["risk_reentry_governance"] = dict(reentry_diag)

        # Evidence: executable order conversion result (A-share 100-share lots).
        try:
            eo = dict(exec_diag or {})
            # Keep a stable summary bucket even when conversion is skipped/error.
            # This is facts-only and MUST NOT affect behavior.
            if isinstance(eo, dict) and "summary" not in eo:
                try:
                    eo["summary"] = _build_executable_orders_summary(eo)
                except Exception:
                    pass
            plan_diagnostics["executable_orders"] = eo
        except Exception:
            plan_diagnostics["executable_orders"] = {"status": "skipped", "reason": "exec_diag_error"}

        signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (signals or {}).items()]
        signals_list, held_action_same_direction_assist_summary = _attach_held_action_same_direction_assist_to_signals(
            signals_list=list(signals_list),
            trader_type=str(tr_type) if tr_type else "default",
        )
        signals_list, held_action_h3_formal_owner_handoff_summary = (
            _attach_held_action_h3_formal_owner_handoff_to_signals(
                signals_list=list(signals_list),
                h3_formal_apply_mode=str(getattr(cfg_effective, "h3_formal_apply_mode", "off") or "off"),
            )
        )
        if isinstance(plan_diagnostics, dict):
            plan_diagnostics["held_action_same_direction_assist"] = dict(held_action_same_direction_assist_summary)
            plan_diagnostics["held_action_h3_formal_owner_handoff"] = dict(
                held_action_h3_formal_owner_handoff_summary
            )
        if isinstance(plan_diagnostics, dict) and "seat_ownership_summary" not in plan_diagnostics:
            seat_summary = _plan_inputs().build_seat_ownership_summary_from_signals_list(signals_list)
            if isinstance(seat_summary, dict) and seat_summary:
                plan_diagnostics["seat_ownership_summary"] = dict(seat_summary)

        if isinstance(plan_diagnostics, dict) and isinstance(account_config, dict) and (tr_type is None or str(tr_type) == "default"):
            account_exposure_snapshot: dict[str, Any] | None = None
            try:
                from zservices.trading.team_account_exposure_service import (
                    build_and_persist_team_account_exposure_snapshot,
                )

                account_exposure_snapshot = build_and_persist_team_account_exposure_snapshot(
                    as_of_date=str(as_of_date),
                    account_config=account_config,
                    signals_list=list(signals_list),
                )
                plan_diagnostics["team_account_exposure"] = dict(account_exposure_snapshot)
            except Exception as exc:
                plan_diagnostics["team_account_exposure"] = {
                    "facts_only": True,
                    "status": "error",
                    "reason": f"team_account_exposure_error:{exc}",
                    "exposure_version": "team_account_exposure_v1",
                    "inputs": {},
                    "same_symbol": {},
                    "industry_exposure": {},
                    "theme_exposure": {},
                    "summary": {},
                }
                account_exposure_snapshot = None

            try:
                budget_trader_types: list[str] = []
                per_trader_node = plan_diagnostics.get("per_trader")
                if isinstance(per_trader_node, dict):
                    budget_trader_types = [
                        str(k) for k in per_trader_node.keys() if str(k) and str(k) != "data_manager"
                    ]
                if not budget_trader_types and isinstance(trader_types, list):
                    budget_trader_types = [str(x) for x in trader_types if str(x)]
                from zservices.trading.team_seat_budget_snapshot_service import (
                    build_and_persist_team_seat_budget_snapshot,
                )

                plan_diagnostics["team_seat_budget"] = build_and_persist_team_seat_budget_snapshot(
                    as_of_date=str(as_of_date),
                    trader_types=list(budget_trader_types),
                    signals_list=list(signals_list),
                    account_config=account_config,
                    cfg=cfg_effective,
                    risk_hard_limits=dict(risk_hard_limits or {}),
                    account_exposure=dict(account_exposure_snapshot or {}),
                )
                per_trader_node = plan_diagnostics.get("per_trader")
                if isinstance(per_trader_node, dict):
                    budget_payload = plan_diagnostics.get("team_seat_budget") if isinstance(plan_diagnostics.get("team_seat_budget"), dict) else {}
                    for trader_key, trader_diag_row in list(per_trader_node.items()):
                        trader_name = str(trader_key or "").strip()
                        if not trader_name or trader_name == "data_manager":
                            continue
                        row = dict(trader_diag_row) if isinstance(trader_diag_row, dict) else {}
                        row["team_seat_budget_feedback"] = _plan_inputs().build_team_seat_budget_feedback(
                            team_budget=dict(budget_payload),
                            trader_type=trader_name,
                        )
                        per_trader_node[trader_name] = row
            except Exception as exc:
                plan_diagnostics["team_seat_budget"] = {
                    "facts_only": True,
                    "status": "error",
                    "reason": f"team_seat_budget_error:{exc}",
                    "budget_version": "team_seat_budget_v1",
                    "mode": "equal_weight_hard_limits_v1",
                    "apply_mode_effective": "preview",
                    "inputs": {},
                    "global_budget": {},
                    "seats": {},
                }

        trade_gate = _build_trade_gate_fact(
            as_of_date=str(as_of_date),
            trader_type=str(tr_type) if tr_type else "default",
            selected_symbols=list((signals or {}).keys()),
            signals_summary=_build_signals_summary(signals),
            plan_summary=_build_plan_summary(trading_plan),
        )
        if trade_gate is not None and plan_diagnostics is not None:
            plan_diagnostics = dict(plan_diagnostics)
            plan_diagnostics["trade_gate"] = dict(trade_gate)

        # Evidence: MarketEnvJudge output (local SSOT only). Does not change execution.
        if plan_diagnostics is None:
            plan_diagnostics = {}
        try:
            plan_diagnostics = dict(plan_diagnostics)
            plan_diagnostics["generation_limits"] = dict(generation_limits_diag or {})
            plan_diagnostics["market_env"] = dict(market_env_evidence or {})
            plan_diagnostics["market_env_trader_suggestion"] = dict(
                market_env_trader_suggestions or {}
            )
            # Facts-only: surface risk baseline and conservative suggestions without
            # changing canonical orders. Governed artifacts may choose to consume them.
            rh = risk_hard_limits if isinstance(risk_hard_limits, dict) else None
            ev = (rh or {}).get("evidence") if isinstance((rh or {}).get("evidence"), dict) else {}
            th = ev.get("thresholds") if isinstance(ev.get("thresholds"), dict) else {}

            ssot_th = _risk_thresholds_from_ssot()
            base_thresholds = dict(th) if th else dict(ssot_th)
            base_src = "risk_hard_limits" if th else ("ssot(config.risk_management)" if ssot_th else "missing")
            base_max_pos = float(base_thresholds.get("max_position_size", 0.0) or 0.0)
            eff_max_pos = float(base_max_pos) * float(market_env_cap_factor)

            plan_diagnostics["risk_recommendations"] = {
                "mode": "facts_only",
                "market_env_cap_factor": float(market_env_cap_factor),
                "base_thresholds_source": str(base_src),
                "base_thresholds": dict(base_thresholds),
                "base_max_position_size": float(base_max_pos),
                "effective_max_position_size_after_cap": float(eff_max_pos),
                "suggested_thresholds_after_cap": {
                    # Only suggest scaling exposure-related limits; drawdown thresholds
                    # generally should stay as absolute risk guardrails.
                    "max_position_size": float(eff_max_pos),
                },
                "note": "facts_only; canonical orders unchanged",
            }
        except Exception as exc:
            plan_diagnostics["market_env"] = {
                "status": "skipped",
                "reason": f"market_env_evidence_error: {exc}",
                "as_of_date": str(as_of_date),
            }
            plan_diagnostics["market_env_trader_suggestion"] = {
                "status": "skipped",
                "reason": f"market_env_trader_suggestion_error: {exc}",
                "as_of_date": str(as_of_date),
            }
            plan_diagnostics["risk_recommendations"] = {
                "status": "skipped",
                "reason": f"risk_recommendations_error: {exc}",
                "as_of_date": str(as_of_date),
            }

        # Phase B3: MarketEnv may suggest a conservative cap_factor for governed artifacts.
        # IMPORTANT: do not override canonical output; only generate governed artifacts.
        if tr_type is None and market_env_cap_factor < 1.0:
            if governance is None:
                governance = {
                    "cap_factor": float(market_env_cap_factor),
                    "source": "market_env",
                    "as_of_date": str(as_of_date),
                    "market_env": dict(market_env_evidence or {}),
                }
            else:
                try:
                    base_cap = float(governance.get("cap_factor", 1.0) or 1.0)
                except Exception:
                    base_cap = 1.0
                merged_cap = _merge_cap_factor(base=base_cap, extra=float(market_env_cap_factor))
                governance = dict(governance)
                governance["cap_factor"] = float(merged_cap)
                governance["market_env_cap_factor"] = float(market_env_cap_factor)
                governance.setdefault("sources", [])
                if isinstance(governance.get("sources"), list):
                    governance["sources"].append("market_env")

        # Evidence: local OHLCV freshness for order symbols (local SSOT only).
        order_symbols: list[str] = []
        try:
            orders = (trading_plan or {}).get("orders") or []
            if isinstance(orders, list):
                order_symbols = _dedup_keep_order(
                    [str(o.get("symbol") or "") for o in orders if isinstance(o, dict) and str(o.get("symbol") or "")]
                )
        except Exception:
            order_symbols = []
        # Strengthen evidence coverage: include symbols from signals / candidate pool / holdings,
        # so "no_orders/no_signals" cases still surface local SSOT freshness deterministically.
        fresh_symbols = _dedup_keep_order(
            [str(s) for s in (order_symbols or []) if str(s)]
            + [str(s) for s in list((signals or {}).keys()) if str(s)]
            + [str(s) for s in list((shares_by_symbol or {}).keys()) if str(s)]
            + [str(s) for s in list(symbols_for_orders or []) if str(s)]
        )
        try:
            df = _compute_local_ohlcv_freshness(
                data_manager=dm_for_fresh,
                symbols=fresh_symbols,
                as_of_date=str(as_of_date),
                lookback_days=int(cfg.candidate_ohlcv_lookback_days),
            )
            df = dict(df)
            df["symbols_source"] = {
                "orders": int(len(order_symbols)),
                "signals": int(len(list((signals or {}).keys()))),
                "holdings": int(len(list((shares_by_symbol or {}).keys()))),
                "candidates": int(len(list(symbols_for_orders or []))),
                "total_deduped": int(len(fresh_symbols)),
            }
            plan_diagnostics["data_freshness"] = df
        except Exception as exc:
            plan_diagnostics["data_freshness"] = {
                "status": "skipped",
                "reason": f"data_freshness_error: {exc}",
                "as_of_date": str(as_of_date),
                "symbol_count": int(len(fresh_symbols)),
            }

        # Evidence: local volatility preview for selected symbols (local SSOT only).
        try:
            # Avoid double IO: Phase 0 PositionSizer may already attach this evidence earlier.
            if "position_sizing_preview" not in plan_diagnostics:
                plan_diagnostics["position_sizing_preview"] = _compute_local_volatility_evidence(
                    data_manager=dm_for_fresh,
                    symbols=list((signals or {}).keys()),
                    as_of_date=str(as_of_date),
                    lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                )
        except Exception as exc:
            plan_diagnostics["position_sizing_preview"] = {
                "status": "skipped",
                "reason": f"position_sizing_preview_error: {exc}",
                "as_of_date": str(as_of_date),
            }

        plan_inputs_effective = _plan_inputs().with_plan_input_seat_state_snapshot(
            plan_inputs=canonical_plan_inputs,
            as_of_date=str(as_of_date),
            trader_type=str(tr_type) if tr_type else "default",
            account_config=account_config if isinstance(account_config, dict) else None,
            diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
            load_json=_try_load_json,
        )
        plan_generated_at = _utc_now_iso()
        trader_type_label = str(tr_type) if tr_type else "default"
        market_env_metadata = _load_market_env_plan_metadata(market_env_evidence=market_env_evidence)
        stock_selection_metadata = _load_stock_selection_plan_metadata(
            snapshot=snapshot if isinstance(snapshot, dict) else None,
            snapshot_path=snapshot_path,
        )
        rl_runtime_metadata = _load_rl_runtime_plan_metadata(trader_type=trader_type_label)

        full_plan = {
            "plan_metadata": _build_plan_metadata(
                as_of_date=str(as_of_date),
                trader_type=trader_type_label,
                generator_id="zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline",
                cfg=cfg,
                plan_type="official",
                generated_at=plan_generated_at,
                market_env_metadata=market_env_metadata,
                stock_selection_metadata=stock_selection_metadata,
                rl_runtime_metadata=rl_runtime_metadata,
            ),
            "trading_plan": trading_plan,
            # Evidence: persist replayable signals used to generate orders (does not change execution).
            "signals": signals_list,
            # Evidence: stable per-trader snapshot (facts-only).
            "trader_evidence": _build_trader_evidence_snapshot(
                as_of_date=str(as_of_date),
                trader_type=str(tr_type) if tr_type else "default",
                plan_inputs=plan_inputs_effective if isinstance(plan_inputs_effective, dict) else None,
                diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
                signals_list=list(signals_list),
                trading_plan=trading_plan if isinstance(trading_plan, dict) else None,
                governance=governance if isinstance(governance, dict) else None,
            ),
            # Facts-only gate decision; does not change execution behavior.
            "trade_gate": trade_gate,
            "diagnostics": plan_diagnostics,
            "plan_inputs": plan_inputs_effective,
        }
        full_plan = _to_jsonable(full_plan)
        _attach_contract_validation(full_plan)

        label = tr_type if tr_type else "default"
        canonical_path = _plan_path_for(output_dir, label)
        baseline_backup_path = _baseline_plan_path_for(output_dir, tr_type)
        governed_path = _governed_plan_path_for(output_dir, tr_type)

        cap: float = 1.0
        if governance is not None:
            try:
                cap = float(governance.get("cap_factor", 1.0) or 1.0)
            except Exception:
                cap = 1.0

        should_govern = bool(governance is not None and cap > 0.0 and cap < 1.0)

        held_add_experiment_full_plan: dict[str, Any] | None = None
        held_add_experiment_path: str | None = None
        tr_type_label = str(tr_type or "").strip()
        default_payload = plan_inputs.get("default") if isinstance(plan_inputs, dict) and isinstance(plan_inputs.get("default"), dict) else {}
        portfolio_context = default_payload.get("portfolio_context") if isinstance(default_payload.get("portfolio_context"), dict) else {}
        experiment_flags = portfolio_context.get("experiment_flags") if isinstance(portfolio_context.get("experiment_flags"), dict) else {}
        held_add_experiment_flag = f"{tr_type_label}_held_add" if tr_type_label else ""
        should_build_held_add_experiment = bool(
            tr_type_label
            and (
                tr_type_label == "explorer"
                or bool(experiment_flags.get(held_add_experiment_flag))
            )
        )
        if should_build_held_add_experiment and snapshot is not None and dm is not None:
            held_add_experiment_path = _held_add_experiment_plan_path_for(output_dir, tr_type_label)
            exp_plan_inputs = dict(canonical_plan_inputs) if isinstance(canonical_plan_inputs, dict) else {}
            exp_default = dict(exp_plan_inputs.get("default") or {}) if isinstance(exp_plan_inputs.get("default"), dict) else {}
            exp_portfolio_context = dict(exp_default.get("portfolio_context") or {}) if isinstance(exp_default.get("portfolio_context"), dict) else {}
            exp_flags = dict(exp_portfolio_context.get("experiment_flags") or {}) if isinstance(exp_portfolio_context.get("experiment_flags"), dict) else {}
            if held_add_experiment_flag:
                exp_flags[held_add_experiment_flag] = True
            exp_portfolio_context["experiment_flags"] = exp_flags
            exp_default["portfolio_context"] = exp_portfolio_context
            exp_plan_inputs["default"] = exp_default
            exp_signals, exp_trader_diag = _build_trader_signals_from_stock_selection_snapshot(
                snapshot,
                trader_type=tr_type_label,
                as_of_date=str(as_of_date),
                cfg=cfg_effective,
                data_manager=dm,
                history_cache=history_cache,
                plan_inputs=exp_plan_inputs,
                account_config=account_config if isinstance(account_config, dict) else None,
            )
            exp_plan_diagnostics: dict[str, Any] = {"data_manager": {"reason": "ok"}, "trader": exp_trader_diag}
            if excluded_info and isinstance(exp_plan_diagnostics, dict):
                exp_plan_diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
            if snapshot_universe_exclusions and isinstance(exp_plan_diagnostics, dict):
                exp_plan_diagnostics.setdefault("universe_exclusions", dict(snapshot_universe_exclusions))
            exp_plan_diagnostics["fail_fast"] = True
            exp_plan_diagnostics["held_add_experiment"] = {
                "enabled": True,
                "scope": f"{tr_type_label}_minimal_held_add",
                "baseline_plan_path": str(canonical_path).replace("\\", "/"),
                "purpose": "offline_eval_and_promotion_evidence_only",
                "production_execution_allowed": False,
            }
            exp_orders: list[dict[str, Any]] = []
            exp_exec_diag: dict[str, Any] = {"status": "skipped", "reason": "no_signals"}
            exp_trading_plan: dict[str, Any]
            if not exp_signals:
                exp_trading_plan = {
                    "orders": [],
                    "total_value": float(cfg_effective.total_value_default),
                    "status": "no_signals",
                    "reason": f"no_executable_orders ({tr_type_label}_held_add_experiment)",
                }
            else:
                exp_orders, exp_exec_diag = _build_executable_orders_from_signals(
                    as_of_date=str(as_of_date),
                    cfg=cfg_effective,
                    portfolio=portfolio,
                    shares_by_symbol=dict(shares_by_symbol),
                    signals=dict(exp_signals or {}),
                    seat_state_snapshot=_build_order_builder_seat_state_snapshot(
                        plan_inputs_payload=exp_plan_inputs,
                        as_of_date=str(as_of_date),
                        trader_type=str(tr_type_label or "default"),
                        account_config=account_config if isinstance(account_config, dict) else None,
                        diagnostics=exp_plan_diagnostics if isinstance(exp_plan_diagnostics, dict) else None,
                        load_json=_try_load_json,
                    ),
                    risk_hard_limits=risk_hard_limits,
                    enable_rebalance=False,
                )
                if not exp_orders:
                    exp_trading_plan = {
                        "orders": [],
                        "total_value": float(cfg_effective.total_value_default),
                        "status": "no_signals",
                        "reason": f"no_executable_orders ({tr_type_label}_held_add_experiment)",
                    }
                else:
                    exp_trading_plan = {
                        "orders": list(exp_orders),
                        "total_value": float(sum(float(o.get("value") or 0.0) for o in exp_orders)),
                        "status": "success",
                        "source": "signal_converter",
                    }
            exp_signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (exp_signals or {}).items()]
            baseline_signal_by_symbol = {
                str((row or {}).get("symbol") or ""): dict(row or {})
                for row in signals_list
                if isinstance(row, dict) and str((row or {}).get("symbol") or "")
            }
            experiment_signal_by_symbol = {
                str((row or {}).get("symbol") or ""): dict(row or {})
                for row in exp_signals_list
                if isinstance(row, dict) and str((row or {}).get("symbol") or "")
            }
            compare_preview: list[dict[str, Any]] = []
            preview_symbols: list[str] = []
            for symbol in list(experiment_signal_by_symbol.keys()) + list(baseline_signal_by_symbol.keys()):
                if not symbol or symbol in preview_symbols:
                    continue
                preview_symbols.append(symbol)
                baseline_row = baseline_signal_by_symbol.get(symbol) or {}
                experiment_row = experiment_signal_by_symbol.get(symbol) or {}
                try:
                    baseline_target = float(baseline_row.get("target_position") or 0.0)
                except Exception:
                    baseline_target = 0.0
                try:
                    experiment_target = float(experiment_row.get("target_position") or 0.0)
                except Exception:
                    experiment_target = 0.0
                baseline_mode = str(baseline_row.get("seat_action_mode") or "").strip()
                experiment_mode = str(experiment_row.get("seat_action_mode") or "").strip()
                baseline_action = str(baseline_row.get("action") or "").strip()
                experiment_action = str(experiment_row.get("action") or "").strip()
                if not baseline_action:
                    if baseline_mode in {"active_buy", "limited_buy"}:
                        baseline_action = "buy"
                    elif baseline_mode in {"held_reduce", "held_exit"}:
                        baseline_action = "sell"
                    else:
                        baseline_action = "hold"
                if not experiment_action:
                    if experiment_mode in {"active_buy", "limited_buy"}:
                        experiment_action = "buy"
                    elif experiment_mode in {"held_reduce", "held_exit"}:
                        experiment_action = "sell"
                    else:
                        experiment_action = "hold"
                compare_preview.append(
                    {
                        "symbol": str(symbol),
                        "baseline_action": str(baseline_action),
                        "experiment_action": str(experiment_action),
                        "baseline_target_position": float(baseline_target),
                        "experiment_target_position": float(experiment_target),
                        "delta_target_position": float(experiment_target - baseline_target),
                    }
                )
                if len(compare_preview) >= 5:
                    break
            exp_plan_diagnostics["held_add_experiment"]["target_position_compare_preview"] = list(compare_preview)
            try:
                exp_plan_diagnostics["executable_orders"] = dict(exp_exec_diag or {})
            except Exception:
                pass
            held_add_experiment_full_plan = {
                "plan_metadata": _build_plan_metadata(
                    as_of_date=str(as_of_date),
                    trader_type=tr_type_label,
                    generator_id=f"zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline:{tr_type_label}_held_add_experiment_v1",
                    cfg=cfg_effective,
                    plan_type="held_add_experiment",
                    generated_at=plan_generated_at,
                    market_env_metadata=market_env_metadata,
                    stock_selection_metadata=stock_selection_metadata,
                    rl_runtime_metadata=_load_rl_runtime_plan_metadata(trader_type=tr_type_label),
                    held_add_experiment=True,
                ),
                "trading_plan": exp_trading_plan,
                "signals": exp_signals_list,
                "trader_evidence": _build_trader_evidence_snapshot(
                    as_of_date=str(as_of_date),
                    trader_type=tr_type_label,
                    plan_inputs=exp_plan_inputs if isinstance(exp_plan_inputs, dict) else None,
                    diagnostics=exp_plan_diagnostics if isinstance(exp_plan_diagnostics, dict) else None,
                    signals_list=list(exp_signals_list),
                    trading_plan=exp_trading_plan if isinstance(exp_trading_plan, dict) else None,
                    governance=governance if isinstance(governance, dict) else None,
                ),
                "trade_gate": _build_trade_gate_fact(
                    as_of_date=str(as_of_date),
                    trader_type=tr_type_label,
                    selected_symbols=list((exp_signals or {}).keys()),
                    signals_summary=_build_signals_summary(exp_signals),
                    plan_summary=_build_plan_summary(exp_trading_plan),
                ),
                "diagnostics": exp_plan_diagnostics,
                "plan_inputs": exp_plan_inputs,
            }
            held_add_experiment_full_plan = _to_jsonable(held_add_experiment_full_plan)
            _attach_contract_validation(held_add_experiment_full_plan)

        governed_full_plan: dict[str, Any] | None = None
        if should_govern:
            gov_cfg = TradingPlanGenerationConfig(
                total_value_default=float(cfg.total_value_default),
                max_position_size=float(cfg.max_position_size) * float(cap),
                target_gross_exposure=float(cfg.target_gross_exposure) * float(cap),
                max_orders_per_trader=int(cfg.max_orders_per_trader),
                max_candidate_eval_per_trader=int(cfg.max_candidate_eval_per_trader),
                candidate_ohlcv_lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                enable_offline_eval_weights=bool(cfg.enable_offline_eval_weights),
                offline_eval_report_path=str(cfg.offline_eval_report_path),
                offline_eval_horizon=int(cfg.offline_eval_horizon),
                offline_eval_max_staleness_trading_days=int(cfg.offline_eval_max_staleness_trading_days),
                commission=cfg.commission,
                slippage=cfg.slippage,
                cost_model_id=str(cfg.cost_model_id),
            )

            if tr_type is None:
                vol_evidence: dict[str, Any] = {}
                try:
                    vol_evidence = dict((plan_diagnostics or {}).get("position_sizing_preview") or {})
                except Exception:
                    vol_evidence = {}
                gov_signals, ps_diag = _apply_inverse_vol_governance_to_signals(
                    signals=dict(signals or {}),
                    vol_evidence=dict(vol_evidence),
                    cfg=cfg,
                    cap=float(cap),
                )
                try:
                    governance = dict(governance or {})
                    governance["position_sizing"] = dict(ps_diag)
                    governance.setdefault("sources", [])
                    if isinstance(governance.get("sources"), list):
                        governance["sources"].append("position_sizing")
                except Exception:
                    pass
            else:
                # Per-trader governed artifacts: scale existing signals by cap.
                gov_signals = {}
                for sym, sig in (signals or {}).items():
                    if not isinstance(sig, dict):
                        continue
                    try:
                        tp = float(sig.get("target_position") or 0.0)
                    except Exception:
                        tp = 0.0
                    if tp <= 0.0:
                        continue
                    capped_tp = min(float(gov_cfg.max_position_size), float(tp) * float(cap))
                    if capped_tp <= 0.0:
                        continue
                    row = dict(sig)
                    row["target_position"] = float(capped_tp)
                    gov_signals[str(sym)] = row

            if not gov_signals:
                gov_plan = {
                    "orders": [],
                    "total_value": float(cfg.total_value_default),
                    "status": "no_signals",
                    "reason": "no_governed_signals (tp_v2_team_pipeline)",
                }
                gov_exec_diag = {"status": "skipped", "reason": "no_signals"}
            else:
                if isinstance(plan_diagnostics, dict) and isinstance(risk_hard_limits, dict):
                    plan_diagnostics["risk_hard_limits"] = dict(risk_hard_limits)
                    plan_diagnostics["risk_trade_permissions"] = _risk_trade_permissions(risk_hard_limits)
                if _risk_blocks_all_order_building(risk_hard_limits):
                    gov_plan = {
                        "orders": [],
                        "total_value": float(cfg.total_value_default),
                        "status": "risk_blocked",
                        "reason": f"risk_hard_limits:{risk_hard_limits.get('status')}",
                    }
                    gov_exec_diag = {"status": "skipped", "reason": "risk_hard_limits_blocked"}
                else:
                    gov_orders, gov_exec_diag = _build_executable_orders_from_signals(
                        as_of_date=str(as_of_date),
                        cfg=gov_cfg,
                        portfolio=portfolio,
                        shares_by_symbol=dict(shares_by_symbol),
                        signals=dict(gov_signals or {}),
                        seat_state_snapshot=_build_order_builder_seat_state_snapshot(
                            plan_inputs_payload=plan_inputs_effective,
                            as_of_date=str(as_of_date),
                            trader_type=str(tr_type) if tr_type else "default",
                            account_config=account_config if isinstance(account_config, dict) else None,
                            diagnostics=plan_diagnostics if isinstance(plan_diagnostics, dict) else None,
                            load_json=_try_load_json,
                        ),
                        risk_hard_limits=risk_hard_limits,
                        enable_rebalance=(tr_type is None),
                    )
                    if not gov_orders:
                        risk_status = str((risk_hard_limits or {}).get("status") or "").strip().lower()
                        if risk_status == "risk_blocked":
                            gov_plan = {
                                "orders": [],
                                "total_value": float(cfg.total_value_default),
                                "status": "risk_blocked",
                                "reason": "risk_sell_only_no_executable_orders (tp_v2_team_pipeline:governed)",
                            }
                        else:
                            gov_plan = {
                                "orders": [],
                                "total_value": float(cfg.total_value_default),
                                "status": "no_signals",
                                "reason": "no_executable_orders (tp_v2_team_pipeline:governed)",
                            }
                    else:
                        gov_plan = {
                            "orders": list(gov_orders),
                            "total_value": float(sum(float(o.get("value") or 0.0) for o in gov_orders)),
                            "status": "success",
                            "source": "signal_converter",
                        }

            gov_signals_list = [{"symbol": sym, **(sig or {})} for sym, sig in (gov_signals or {}).items()]
            gov_plan_diagnostics: dict[str, Any] = dict(plan_diagnostics or {})
            gov_signals_list, gov_held_action_same_direction_assist_summary = _attach_held_action_same_direction_assist_to_signals(
                signals_list=list(gov_signals_list),
                trader_type=str(tr_type) if tr_type else "default",
            )
            gov_signals_list, gov_held_action_h3_formal_owner_handoff_summary = (
                _attach_held_action_h3_formal_owner_handoff_to_signals(
                    signals_list=list(gov_signals_list),
                    h3_formal_apply_mode=str(getattr(gov_cfg, "h3_formal_apply_mode", "off") or "off"),
                )
            )
            gov_plan_diagnostics["held_action_same_direction_assist"] = dict(
                gov_held_action_same_direction_assist_summary
            )
            gov_plan_diagnostics["held_action_h3_formal_owner_handoff"] = dict(
                gov_held_action_h3_formal_owner_handoff_summary
            )
            if "seat_ownership_summary" not in gov_plan_diagnostics:
                gov_seat_summary = _plan_inputs().build_seat_ownership_summary_from_signals_list(gov_signals_list)
                if isinstance(gov_seat_summary, dict) and gov_seat_summary:
                    gov_plan_diagnostics["seat_ownership_summary"] = dict(gov_seat_summary)
            try:
                gov_plan_diagnostics["executable_orders"] = dict(gov_exec_diag or {})
                gov_plan_diagnostics["governed"] = True
            except Exception:
                pass

            governed_full_plan = {
                "plan_metadata": _build_plan_metadata(
                    as_of_date=str(as_of_date),
                    trader_type=str(tr_type) if tr_type else "default",
                    generator_id="zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline:tp_v1_governed",
                    cfg=gov_cfg,
                    plan_type="governed",
                    generated_at=plan_generated_at,
                    market_env_metadata=market_env_metadata,
                    stock_selection_metadata=stock_selection_metadata,
                    rl_runtime_metadata=_load_rl_runtime_plan_metadata(trader_type=str(tr_type) if tr_type else "default"),
                    governed=True,
                ),
                "trading_plan": gov_plan,
                "signals": gov_signals_list,
                "trader_evidence": _build_trader_evidence_snapshot(
                    as_of_date=str(as_of_date),
                    trader_type=str(tr_type) if tr_type else "default",
                    plan_inputs=plan_inputs_effective if isinstance(plan_inputs_effective, dict) else None,
                    diagnostics=gov_plan_diagnostics if isinstance(gov_plan_diagnostics, dict) else None,
                    signals_list=list(gov_signals_list),
                    trading_plan=gov_plan if isinstance(gov_plan, dict) else None,
                    governance=governance if isinstance(governance, dict) else None,
                ),
                "trade_gate": _build_trade_gate_fact(
                    as_of_date=str(as_of_date),
                    trader_type=str(tr_type) if tr_type else "default",
                    selected_symbols=list((gov_signals or {}).keys()),
                    signals_summary=_build_signals_summary(gov_signals),
                    plan_summary=_build_plan_summary(gov_plan),
                ),
                "diagnostics": gov_plan_diagnostics,
                "governance": governance,
                "plan_inputs": plan_inputs_effective,
            }
            governed_full_plan = _to_jsonable(governed_full_plan)
            _attach_contract_validation(governed_full_plan)
            with open(governed_path, "w", encoding="utf-8") as f:
                json.dump(governed_full_plan, f, ensure_ascii=False, indent=2)

        if bool(prefer_governed_output) and governed_full_plan is not None:
            # Preserve baseline as evidence artifact, but make canonical output governed.
            with open(baseline_backup_path, "w", encoding="utf-8") as f:
                json.dump(full_plan, f, ensure_ascii=False, indent=2)
            with open(canonical_path, "w", encoding="utf-8") as f:
                json.dump(governed_full_plan, f, ensure_ascii=False, indent=2)
        else:
            with open(canonical_path, "w", encoding="utf-8") as f:
                json.dump(full_plan, f, ensure_ascii=False, indent=2)

        if held_add_experiment_full_plan is not None and held_add_experiment_path:
            with open(held_add_experiment_path, "w", encoding="utf-8") as f:
                json.dump(held_add_experiment_full_plan, f, ensure_ascii=False, indent=2)
