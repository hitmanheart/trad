# 文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_held_action_helpers.py
# 文件名：trading_plan_generation_service_held_action_helpers.py
# 文件职责：承接 trading_plan_generation_service_generate 中 held-action / H3 handoff 的只读与低行为风险辅助逻辑，供主生成流程复用。

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, cast

from zservices.trading.trading_plan_generation_shared import (
    AttachContractValidation,
    JsonDict,
    build_plan_metadata,
    safe_float,
)

if TYPE_CHECKING:  # pragma: no cover
    from zservices.trading.trading_plan_generation_shared import _CostModelConfigLike

_RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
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
JsonRows = list[JsonDict]
SignalsBySymbol = dict[str, JsonDict]

__all__ = [
    '_try_read_json_dict',
    '_norm_path',
    '_default_held_action_same_direction_assist_compare_summary',
    '_load_formal_capital_action_control',
    '_load_held_action_same_direction_assist_runtime_summary',
    '_is_held_action_signal',
    '_attach_held_action_same_direction_assist_to_signals',
    '_load_held_action_h3_formal_owner_handoff_runtime_summary',
    '_infer_held_action_mode',
    '_infer_h3_candidate_held_action',
    '_infer_h3_candidate_target_position',
    '_learning_intent_successor_outputs_for_h3',
    '_candidate_held_action_from_local_intent',
    '_try_float01',
    '_ensure_h3_candidate_fields',
    '_action_hint_for_h3_candidate',
    '_attach_held_action_h3_formal_owner_handoff_to_signals',
    '_build_held_add_experiment_compare_preview',
    '_resolve_held_add_experiment_context',
    '_should_build_held_add_experiment',
    '_build_held_add_experiment_plan_inputs',
    '_build_held_add_experiment_diagnostics',
    '_attach_held_add_experiment_runtime_diagnostics',
    '_build_held_add_experiment_full_plan',
]


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _string_items(value: object) -> list[str]:
    return [str(item or "") for item in _list_or_empty(value) if str(item or "").strip()]


def _int_or_zero(value: object) -> int:
    try:
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        if isinstance(value, str):
            return int(value.strip() or "0")
        return 0
    except (TypeError, ValueError):
        return 0


def configure_main_module(main_module: object) -> None:
    for name in [
        '_RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS',
    '_HELD_ACTION_FORMAL_CANDIDATE_EVIDENCE_LAST',
    '_HELD_ACTION_SAME_DIRECTION_ASSIST_APPLY_CANDIDATE_COMPARE_LAST',
    '_HELD_ACTION_H3_INDEPENDENT_OVERRIDE_READINESS_LAST',
    '_PROMOTION_EVIDENCE_LAST',
    '_HELD_ACTION_SIGNAL_ACTION_MODES',
    ]:
        globals()[name] = getattr(main_module, name)


def _try_read_json_dict(path: str | Path) -> JsonDict | None:
    try:
        p = Path(path)
        if not p.exists():
            return None
        raw = p.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _norm_path(value: object) -> str | None:
    s = str(value or "").strip()
    return s.replace("\\", "/") if s else None


def _default_held_action_same_direction_assist_compare_summary() -> JsonDict:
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


def _load_formal_capital_action_control() -> JsonDict:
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
    rec = _dict_or_empty(promotion.get("recommendation"))
    gate = _dict_or_empty(promotion.get("profitability_gate"))
    capital_action_blockers = [
        item
        for item in _string_items(rec.get("capital_action_blockers"))
        if item not in {"profitability_gate_capital_block", "profitability_gate_failed"}
    ]
    warnings = _string_items(rec.get("warnings"))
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


def _load_held_action_same_direction_assist_runtime_summary(*, trader_type: str) -> JsonDict:
    build_held_action_same_direction_assist_apply_candidate_compare_summary: Callable[..., object] | None
    build_held_action_same_direction_assist_gate_summary: Callable[..., object] | None
    build_same_direction_assist_consumer_summary: Callable[..., object] | None
    try:
        from zservices.preflight.formal_evidence_summary_service import (
            build_held_action_same_direction_assist_apply_candidate_compare_summary,
            build_held_action_same_direction_assist_gate_summary,
        )
        from zservices.preflight.held_action_formal_candidate_evidence_service import (
            build_same_direction_assist_consumer_summary,
        )
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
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
        "system_capital_action_blockers": _string_items(capital_action_control.get("capital_action_blockers")),
        "system_review_gate": {
            "profitability_gate_status": str(capital_action_control.get("profitability_gate_status") or "unknown"),
            "profitability_gate_decision_level": str(
                capital_action_control.get("profitability_gate_decision_level") or "unknown"
            ),
        },
    }

    assist_summary = _dict_or_empty(assist_summary)
    compare_summary = _dict_or_empty(compare_summary)
    gate_summary = _dict_or_empty(gate_summary)
    by_trader = _dict_or_empty(assist_summary.get("by_trader"))
    trader_key = str(trader_type or "").strip()
    trader_row = _dict_or_empty(by_trader.get(trader_key))
    eligible_traders = _string_items(assist_summary.get("eligible_traders"))
    blocked_traders = _string_items(assist_summary.get("blocked_traders"))
    compare_formal_apply_candidate_allowed = bool(compare_summary.get("formal_apply_candidate_allowed"))
    gate_formal_apply_candidate_allowed = bool(gate_summary.get("formal_apply_candidate_allowed"))
    formal_capital_action_allowed = bool(gate_summary.get("formal_capital_action_allowed"))
    formal_apply_candidate_allowed = bool(gate_formal_apply_candidate_allowed)
    gate_status = str(gate_summary.get("status") or "missing")
    gate_reason = str(gate_summary.get("reason") or "")
    gate_system_review = _dict_or_empty(gate_summary.get("system_review_gate"))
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
            or (
                ",".join(_string_items(gate_summary.get("system_capital_action_blockers")))
                if not formal_capital_action_allowed
                else ""
            )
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


def _is_held_action_signal(signal_row: Mapping[str, object] | None) -> bool:
    row = signal_row if isinstance(signal_row, dict) else {}
    seat_action_mode = str(row.get("seat_action_mode") or "").strip().lower()
    if seat_action_mode in _HELD_ACTION_SIGNAL_ACTION_MODES:
        return True
    return isinstance(row.get("held_reasoning_snapshot"), dict)


def _attach_held_action_same_direction_assist_to_signals(
    *,
    signals_list: JsonRows,
    trader_type: str,
) -> tuple[JsonRows, JsonDict]:
    runtime_summary = _load_held_action_same_direction_assist_runtime_summary(trader_type=str(trader_type or "default"))
    compare_summary = runtime_summary.get("compare_summary") if isinstance(runtime_summary.get("compare_summary"), dict) else {}
    gate_summary = runtime_summary.get("gate_summary") if isinstance(runtime_summary.get("gate_summary"), dict) else {}
    gate_summary = _dict_or_empty(gate_summary)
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
    capital_action_control = _dict_or_empty(capital_action_control)

    attached_rows: JsonRows = []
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
            "source_refs": _dict_or_empty(runtime_summary.get("source_refs")),
        }
        attached_rows.append(row_out)
        attached_count += 1
        if applied_to_signal:
            applied_count += 1

    summary: JsonDict = {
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
        "capital_action_blockers": _string_items(
            gate_summary.get("system_capital_action_blockers") or capital_action_control.get("capital_action_blockers")
        ),
        "system_blockers": _string_items(gate_summary.get("system_blockers")),
        "profitability_gate_status": str(runtime_summary.get("profitability_gate_status") or "unknown"),
        "profitability_gate_decision_level": str(runtime_summary.get("profitability_gate_decision_level") or "unknown"),
        "trader_type": str(trader_type or "default"),
        "trader_stage": str(runtime_summary.get("trader_stage") or "h1_formal_candidate"),
        "trader_h2_candidate": bool(trader_h2_candidate),
        "trader_block_reason": trader_block_reason or None,
        "eligible_traders": _string_items(runtime_summary.get("eligible_traders")),
        "blocked_traders": _string_items(runtime_summary.get("blocked_traders")),
        "held_signal_count": int(held_signal_count),
        "signal_assist_attached_count": int(attached_count),
        "signal_assist_applied_count": int(applied_count),
        "compare_status": str(_dict_or_empty(compare_summary).get("status") or "missing"),
        "source_refs": _dict_or_empty(runtime_summary.get("source_refs")),
    }
    return attached_rows, summary


def _build_held_add_experiment_compare_preview(
    *,
    baseline_signals_list: Sequence[Mapping[str, object]],
    experiment_signals_list: Sequence[Mapping[str, object]],
) -> JsonRows:
    baseline_signal_by_symbol = {
        str((row or {}).get("symbol") or ""): dict(row or {})
        for row in baseline_signals_list
        if isinstance(row, dict) and str((row or {}).get("symbol") or "")
    }
    experiment_signal_by_symbol = {
        str((row or {}).get("symbol") or ""): dict(row or {})
        for row in experiment_signals_list
        if isinstance(row, dict) and str((row or {}).get("symbol") or "")
    }
    compare_preview: JsonRows = []
    preview_symbols: list[str] = []
    for symbol in list(experiment_signal_by_symbol.keys()) + list(baseline_signal_by_symbol.keys()):
        if not symbol or symbol in preview_symbols:
            continue
        preview_symbols.append(symbol)
        baseline_row = baseline_signal_by_symbol.get(symbol) or {}
        experiment_row = experiment_signal_by_symbol.get(symbol) or {}
        try:
            baseline_target = float(baseline_row.get("target_position") or 0.0)
        except (TypeError, ValueError, OverflowError):
            baseline_target = 0.0
        try:
            experiment_target = float(experiment_row.get("target_position") or 0.0)
        except (TypeError, ValueError, OverflowError):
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
    return compare_preview


def _should_build_held_add_experiment(
    *,
    trader_type_label: str,
    experiment_flags: Mapping[str, object],
    held_add_experiment_flag: str,
) -> bool:
    return bool(
        trader_type_label
        and (
            trader_type_label == "explorer"
            or bool(experiment_flags.get(held_add_experiment_flag))
        )
    )


def _resolve_held_add_experiment_context(
    *,
    plan_inputs: Mapping[str, object] | None,
    trader_type: object,
) -> JsonDict:
    tr_type_label = str(trader_type or "").strip()
    default_payload = _dict_or_empty(plan_inputs.get("default")) if isinstance(plan_inputs, dict) else {}
    portfolio_context = _dict_or_empty(default_payload.get("portfolio_context"))
    experiment_flags = _dict_or_empty(portfolio_context.get("experiment_flags"))
    held_add_experiment_flag = f"{tr_type_label}_held_add" if tr_type_label else ""
    return {
        "trader_type_label": tr_type_label,
        "experiment_flags": dict(experiment_flags),
        "held_add_experiment_flag": held_add_experiment_flag,
        "should_build": _should_build_held_add_experiment(
            trader_type_label=tr_type_label,
            experiment_flags=dict(experiment_flags),
            held_add_experiment_flag=held_add_experiment_flag,
        ),
    }


def _build_held_add_experiment_plan_inputs(
    *,
    canonical_plan_inputs: Mapping[str, object] | None,
    held_add_experiment_flag: str,
) -> JsonDict:
    exp_plan_inputs = dict(canonical_plan_inputs) if isinstance(canonical_plan_inputs, dict) else {}
    exp_default = dict(exp_plan_inputs.get("default") or {}) if isinstance(exp_plan_inputs.get("default"), dict) else {}
    exp_portfolio_context = (
        dict(exp_default.get("portfolio_context") or {})
        if isinstance(exp_default.get("portfolio_context"), dict)
        else {}
    )
    exp_flags = (
        dict(exp_portfolio_context.get("experiment_flags") or {})
        if isinstance(exp_portfolio_context.get("experiment_flags"), dict)
        else {}
    )
    if held_add_experiment_flag:
        exp_flags[held_add_experiment_flag] = True
    exp_portfolio_context["experiment_flags"] = exp_flags
    exp_default["portfolio_context"] = exp_portfolio_context
    exp_plan_inputs["default"] = exp_default
    return exp_plan_inputs


def _build_held_add_experiment_diagnostics(
    *,
    trader_type_label: str,
    exp_trader_diag: object,
    excluded_info: object | None,
    snapshot_universe_exclusions: object | None,
    canonical_path: str | Path,
) -> JsonDict:
    diagnostics: JsonDict = {"data_manager": {"reason": "ok"}, "trader": exp_trader_diag}
    if isinstance(excluded_info, dict) and excluded_info:
        diagnostics["candidate_pool_exclusions"] = dict(excluded_info)
    if isinstance(snapshot_universe_exclusions, dict) and snapshot_universe_exclusions:
        diagnostics.setdefault("universe_exclusions", dict(snapshot_universe_exclusions))
    diagnostics["fail_fast"] = True
    diagnostics["held_add_experiment"] = {
        "enabled": True,
        "scope": f"{trader_type_label}_minimal_held_add",
        "baseline_plan_path": str(canonical_path).replace("\\", "/"),
        "purpose": "offline_eval_and_promotion_evidence_only",
        "production_execution_allowed": False,
    }
    return diagnostics


def _attach_held_add_experiment_runtime_diagnostics(
    *,
    exp_plan_diagnostics: JsonDict,
    baseline_signals_list: Sequence[Mapping[str, object]],
    experiment_signals_list: Sequence[Mapping[str, object]],
    exp_exec_diag: Mapping[str, object] | None,
) -> JsonDict:
    compare_preview = _build_held_add_experiment_compare_preview(
        baseline_signals_list=list(baseline_signals_list),
        experiment_signals_list=list(experiment_signals_list),
    )
    held_add_diag = _dict_or_empty(exp_plan_diagnostics.get("held_add_experiment"))
    held_add_diag["target_position_compare_preview"] = list(compare_preview)
    exp_plan_diagnostics["held_add_experiment"] = held_add_diag
    try:
        exp_plan_diagnostics["executable_orders"] = dict(exp_exec_diag or {})
    except (AttributeError, ImportError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        pass
    return exp_plan_diagnostics


def _build_held_add_experiment_full_plan(
    *,
    as_of_date: str,
    trader_type_label: str,
    cfg: object,
    generated_at: str,
    market_env_metadata: Mapping[str, object],
    stock_selection_metadata: Mapping[str, object],
    rl_runtime_metadata: Mapping[str, object],
    exp_trading_plan: JsonDict,
    exp_signals: SignalsBySymbol,
    exp_signals_list: JsonRows,
    exp_plan_diagnostics: JsonDict,
    exp_plan_inputs: JsonDict,
    governance: JsonDict | None,
    build_trader_evidence_snapshot: Callable[..., object],
    build_trade_gate_fact: Callable[..., object],
    build_signals_summary_func: Callable[..., object],
    build_plan_summary_func: Callable[..., object],
    to_jsonable_func: Callable[[object], object],
    attach_contract_validation_func: AttachContractValidation,
) -> JsonDict:
    held_add_experiment_full_plan: JsonDict = {
        "plan_metadata": build_plan_metadata(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type_label),
            generator_id=(
                "zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline:"
                f"{trader_type_label}_held_add_experiment_v1"
            ),
            cfg=cast("_CostModelConfigLike", cfg),
            plan_type="held_add_experiment",
            generated_at=str(generated_at),
            market_env_metadata=market_env_metadata,
            stock_selection_metadata=stock_selection_metadata,
            rl_runtime_metadata=rl_runtime_metadata,
            held_add_experiment=True,
        ),
        "trading_plan": exp_trading_plan,
        "signals": exp_signals_list,
        "trader_evidence": build_trader_evidence_snapshot(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type_label),
            plan_inputs=exp_plan_inputs if isinstance(exp_plan_inputs, dict) else None,
            diagnostics=exp_plan_diagnostics if isinstance(exp_plan_diagnostics, dict) else None,
            signals_list=list(exp_signals_list),
            trading_plan=exp_trading_plan if isinstance(exp_trading_plan, dict) else None,
            governance=governance if isinstance(governance, dict) else None,
        ),
        "trade_gate": build_trade_gate_fact(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type_label),
            selected_symbols=list((exp_signals or {}).keys()),
            signals_summary=build_signals_summary_func(exp_signals),
            plan_summary=build_plan_summary_func(exp_trading_plan),
        ),
        "diagnostics": exp_plan_diagnostics,
        "plan_inputs": exp_plan_inputs,
    }
    jsonable_plan = to_jsonable_func(held_add_experiment_full_plan)
    if isinstance(jsonable_plan, dict):
        held_add_experiment_full_plan = dict(jsonable_plan)
    attach_contract_validation_func(held_add_experiment_full_plan)
    return held_add_experiment_full_plan


def _load_held_action_h3_formal_owner_handoff_runtime_summary() -> JsonDict:
    build_h3_independent_override_readiness_summary: Callable[[JsonDict | None], JsonDict] | None
    try:
        from zservices.preflight.held_action_h3_independent_override_readiness_service import (
            build_h3_independent_override_readiness_summary,
        )
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        build_h3_independent_override_readiness_summary = None

    raw = _try_read_json_dict(_HELD_ACTION_H3_INDEPENDENT_OVERRIDE_READINESS_LAST) or {}
    readiness = (
        build_h3_independent_override_readiness_summary(raw)
        if callable(build_h3_independent_override_readiness_summary)
        else raw
    )
    readiness = _dict_or_empty(readiness)
    admission = _dict_or_empty(readiness.get("responsibility_handoff_admission_review"))
    precheck = _dict_or_empty(admission.get("formal_apply_precheck_minimal_checklist"))
    open_items = _string_items(precheck.get("open_items"))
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
        "closed_item_count": _int_or_zero(precheck.get("closed_item_count")),
        "open_items": open_items,
        "manual_recovery_policy": "user_manual_project_backup_restore",
        "source_refs": {
            "held_action_h3_independent_override_readiness_last": _norm_path(
                _HELD_ACTION_H3_INDEPENDENT_OVERRIDE_READINESS_LAST
            ),
        },
    }


def _infer_held_action_mode(row: Mapping[str, object]) -> str:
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


def _infer_h3_candidate_held_action(row: Mapping[str, object]) -> str:
    candidate = str(
        row.get("h3_candidate_held_action")
        or row.get("h3_held_action_candidate")
        or row.get("held_action_h3_candidate")
        or ""
    ).strip()
    return candidate if candidate in _HELD_ACTION_SIGNAL_ACTION_MODES else ""


def _infer_h3_candidate_target_position(row: Mapping[str, object]) -> float | None:
    if "h3_candidate_target_position" not in row:
        return None
    raw_value = row.get("h3_candidate_target_position")
    if raw_value is None:
        return None
    value = _try_float01(raw_value)
    if value is None:
        return None
    return max(0.0, min(1.0, value))


def _learning_intent_successor_outputs_for_h3(row: Mapping[str, object]) -> JsonDict:
    sample = row.get("learning_intent_independent_producer_shadow_sample")
    if not isinstance(sample, dict):
        return {}
    outputs = sample.get("candidate_outputs") if isinstance(sample.get("candidate_outputs"), dict) else {}
    return dict(outputs) if isinstance(outputs, dict) else {}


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


def _try_float01(value: object) -> float | None:
    if value is None:
        return None
    parsed = safe_float(value, float("nan"))
    if parsed != parsed:
        return None
    return max(0.0, min(1.0, float(parsed)))


def _ensure_h3_candidate_fields(row: Mapping[str, object], *, held_action: str) -> tuple[JsonDict, JsonDict]:
    row_out: JsonDict = dict(row)
    existing_action = _infer_h3_candidate_held_action(row_out)
    existing_target = _infer_h3_candidate_target_position(row_out)
    generated: JsonDict = {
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
    row_out["h3_candidate_source"] = "learning_intent_independent_producer_shadow_v1"
    row_out["h3_candidate_reason"] = "auto_generated_from_learning_intent_independent_producer_shadow"
    row_out["h3_candidate_confidence"] = float(
        _try_float01(row_out.get("confidence")) or _try_float01(row_out.get("policy_entry_score")) or 0.0
    )
    generated.update(
        {
            "generated": True,
            "source": "learning_intent_independent_producer_shadow_v1",
            "reason": "auto_generated_from_learning_intent_independent_producer_shadow",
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
    signals_list: JsonRows,
    h3_formal_apply_mode: str = "off",
) -> tuple[JsonRows, JsonDict]:
    runtime_summary = _load_held_action_h3_formal_owner_handoff_runtime_summary()
    allowed = bool(runtime_summary.get("h3_formal_owner_handoff_allowed"))
    apply_mode = str(h3_formal_apply_mode or "off").strip().lower()
    if apply_mode not in {"off", "single_stable_signal", "stable_held_signals", "all_held_signals"}:
        apply_mode = "off"
    attached_rows: JsonRows = []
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
            row_out["held_action_family_output_decision"] = "h3_independent_override_output_fields_retained"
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
            formal_apply_contract: JsonDict = {}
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
                    projection = _dict_or_empty(row_out.get("projection"))
                    projection["next_action"] = candidate_action_hint
                    row_out["projection"] = projection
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
                "output_decision": "h3_independent_override_takes_output",
                "field_retention": "shared_contract_keep_no_behavior_delta",
                "delete_or_stop_allowed": False,
                "stop_condition": (
                    "new_held_contract_or_h3_behavior_delta_then_migrate_all_formal_consumers_same_change"
                ),
                "manual_recovery_policy": "user_manual_project_backup_restore",
                "h3_formal_apply_contract": dict(formal_apply_contract),
                "auto_candidate": dict(auto_candidate),
                "source_refs": _dict_or_empty(runtime_summary.get("source_refs")),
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
            "h3_independent_override_output_fields_retained" if allowed and applied_count > 0 else "not_applied"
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
        "closed_item_count": _int_or_zero(runtime_summary.get("closed_item_count")),
        "open_items": _list_or_empty(runtime_summary.get("open_items")),
        "manual_recovery_policy": "user_manual_project_backup_restore",
        "source_refs": _dict_or_empty(runtime_summary.get("source_refs")),
    }
    return attached_rows, summary


