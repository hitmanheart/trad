"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py
文件名：trading_plan_generation_service_trader_rl_serving.py
文件职责：
- 把训练侧 RL incumbent serving 结果映射为交易计划正式 per-trader signals；
- 保持 `team fusion -> order builder` 所需字段稳定；
- 不在模块顶层依赖 trading canonical，避免破坏边界守卫。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from importlib import import_module
from pathlib import Path
from types import ModuleType

from zservices.training.rl_serving_runtime import (
    TraderRlServingRuntimeError,
    build_effective_scores_rank_based_shadow_summary,
    build_effective_scores_shadow_summary,
    build_ranked_symbols_shadow_summary,
    build_selection_scores_raw_shadow_summary,
    derive_effective_scores_rank_based_candidate_scores,
    derive_ranked_symbols_candidate_order,
    sanitize_portfolio_context_for_rl,
)

_CANDIDATE_PAYLOAD_SIGNAL_FORBIDDEN_KEYS = {
    "candidate_effective_scores",
    "candidate_effective_score_count",
    "effective_scores_rank_based_candidate_adapter_payload",
    "effective_scores_rank_based_candidate_preview",
    "rl_candidate_adapter_payload",
    "rl_rank_based_effective_scores_preview",
}

_TARGET_POSITION_SIGNAL_SEMANTIC = "stable_signal_field_from_rl_intent_pre_position_sizing"
_TARGET_POSITION_SIGNAL_ROLE = "compat_signal_field_pre_sizing_not_final_capital_decision"
_LOCAL_INTENT_SEMANTIC = "rl_local_intent_candidate_before_downstream_sizing"
_LOCAL_INTENT_ROLE = "local_intent_for_position_sizing_rebalance_scheduler_h3"
_ACTION_HINT_RUNTIME_ROLE = "runtime_row_hint_for_signal_action_mapping_not_final_order_decision"
_SHARED_SIGNAL_STOP_CONDITION = (
    "module_specific_order_position_behavior_contract_then_update_all_formal_consumers_same_change"
)
_RL_LEARNING_INTENT_STOP_CONDITION = (
    "runtime_outputs_migrated_to_local_learning_intent_fields"
)
READONLY_RL_SERVING_PLAN_EXCEPTIONS = (TypeError, ValueError, OverflowError)
_INDEPENDENT_LEARNING_INTENT_BEHAVIOR_SOURCE = "learning_intent_independent_producer_shadow_v1"
JsonDict = dict[str, object]
JsonRows = list[JsonDict]
SignalsBySymbol = dict[str, JsonDict]


def _as_json_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _float_or_default(value: object, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return float(default)
        if isinstance(value, (int, float, str, bytes, bytearray)):
            return float(value)
        float_method = getattr(value, "__float__", None)
        if callable(float_method):
            return float(float_method())
        index_method = getattr(value, "__index__", None)
        if callable(index_method):
            return float(index_method())
    except READONLY_RL_SERVING_PLAN_EXCEPTIONS:
        return float(default)
    return float(default)


def _int_or_none(value: object) -> int | None:
    try:
        if value is None or value == "":
            return None
        if isinstance(value, (int, float, str, bytes, bytearray)):
            return int(value)
        index_method = getattr(value, "__index__", None)
        if callable(index_method):
            return int(index_method())
    except READONLY_RL_SERVING_PLAN_EXCEPTIONS:
        return None
    return None


def _rebalance_scheduler() -> ModuleType:
    return import_module(
        "zservices.trading.trading_plan_generation_service_modules."
        "trading_plan_generation_service_rebalance_scheduler"
    )


def _build_empty_learned_fields_summary() -> JsonDict:
    return {
        "hook_present": False,
        "learning_fields_emitted_symbol_count": 0,
        "local_intended_target_position_before_position_sizing_count": 0,
        "local_urgency_before_rebalance_scheduler_count": 0,
        "training_reference_count": 0,
        "training_evidence_ready_count": 0,
        "shadow_symbol_count": 0,
    }


def _clamp01(value: object) -> float:
    try:
        numeric = _float_or_default(value, 0.0)
        return float(max(0.0, min(1.0, numeric)))
    except READONLY_RL_SERVING_PLAN_EXCEPTIONS:
        return 0.0


def _compute_policy_entry_score(row: JsonDict) -> float:
    confidence = float(_clamp01(row.get("confidence")))
    urgency = float(_clamp01(row.get("local_urgency_before_rebalance_scheduler")))
    action_hint = str(row.get("action_hint") or "").strip().lower()
    selection_component = (
        float(_clamp01(row.get("effective_selection_score")))
        if action_hint == "buy"
        else confidence
    )
    return float(_clamp01(0.50 * confidence + 0.30 * selection_component + 0.20 * urgency))


def _resolve_readonly_candidate_shadow_field(cfg: object) -> str:
    raw = getattr(cfg, "rl_serving_readonly_candidate_shadow_field", None)
    if raw in {None, ""}:
        raw = getattr(cfg, "rl_serving_selection_scores_raw_shadow_mode", "off")
    text = str(raw or "").strip().lower()
    return text if text in {"off", "selection_scores_raw", "effective_scores", "effective_scores_rank_based", "ranked_symbols"} else "off"


def _build_candidate_payload_signal_pollution_check(
    *,
    signals: Mapping[str, Mapping[str, object]],
) -> JsonDict:
    polluted_symbols: list[str] = []
    polluted_keys_by_symbol: dict[str, list[str]] = {}
    for symbol, row in dict(signals or {}).items():
        if not isinstance(row, dict):
            continue
        polluted_keys = sorted(str(key) for key in _CANDIDATE_PAYLOAD_SIGNAL_FORBIDDEN_KEYS if key in row)
        if not polluted_keys:
            continue
        polluted_symbols.append(str(symbol))
        polluted_keys_by_symbol[str(symbol)] = list(polluted_keys)
    return {
        "status": "pass" if not polluted_symbols else "blocked_candidate_payload_leaked_into_formal_signal",
        "diagnostics_only": not polluted_symbols,
        "checked_signal_count": int(len(dict(signals or {}))),
        "forbidden_signal_keys": sorted(_CANDIDATE_PAYLOAD_SIGNAL_FORBIDDEN_KEYS),
        "polluted_symbols": list(polluted_symbols),
        "polluted_keys_by_symbol": dict(polluted_keys_by_symbol),
    }


def _apply_effective_scores_rank_based_formal_wiring(
    *,
    signals: SignalsBySymbol,
    candidate_effective_scores: dict[str, float],
) -> JsonDict:
    applied_symbols: list[str] = []
    for symbol, row in dict(signals or {}).items():
        if not isinstance(row, dict) or symbol not in candidate_effective_scores:
            continue
        score = float(_clamp01(candidate_effective_scores.get(symbol)))
        row["team_behavior_confidence"] = float(_clamp01(row.get("confidence")))
        row["team_behavior_strength"] = float(max(0.0, _float_or_default(row.get("raw_strength"))))
        row["confidence"] = float(score)
        row["raw_strength"] = float(score)
        row["effective_selection_score"] = float(score)
        row["effective_selection_score_source"] = "rank_based_effective_score_v1"
        row["effective_scores_strength_consumer_source"] = "effective_scores_rank_based_strength_fields_only"
        row["effective_scores_strength_consumer_status"] = "rank_based_strength_fields_applied"
        row["strength_explanation_owner"] = "effective_scores_rank_based_strength_supplier"
        row["strength_explanation_owner_status"] = "replacement_strength_supplier_fields_retained"
        row["strength_explanation_source"] = "rank_based_effective_score_v1"
        applied_symbols.append(str(symbol))
    return {
        "status": "applied_formal_wiring" if applied_symbols else "no_matching_formal_signals",
        "replacement_policy": "rank_based_effective_score_v1",
        "applied_fields": [
            "confidence",
            "raw_strength",
            "effective_selection_score",
        ],
        "behavior_backing_fields": [
            "team_behavior_confidence",
            "team_behavior_strength",
        ],
        "consumer_read_fields": [
            "effective_scores_strength_consumer_source",
            "effective_scores_strength_consumer_status",
        ],
        "owner_read_fields": [
            "strength_explanation_owner",
            "strength_explanation_owner_status",
            "strength_explanation_source",
        ],
        "consumer_migration_scope": "strength_explanation_fields_only",
        "field_owner_migration": "confidence_raw_strength_effective_selection_score_replacement_strength_supplier_fields_retained",
        "applied_symbols": list(applied_symbols),
        "applied_symbol_count": int(len(applied_symbols)),
        "kept_unchanged": [
            "target_position",
            "action_hint",
            "projection",
            "seat_action_mode",
            "policy_entry_score",
            "signal_strength",
            "orders",
            "positions",
            "reward",
            "observation",
            "action_space",
            "training_label",
        ],
    }


def predict_trader_rl_target_rows(**kwargs: object) -> JsonDict:
    import zservices.trading.trading_plan_generation_service as svc

    predict_rows = svc.predict_trader_rl_target_rows
    result = predict_rows(**kwargs)
    return dict(result) if isinstance(result, Mapping) else {}


def build_trader_signals_from_rl_serving(
    *,
    trader_type: str,
    as_of_date: str,
    cfg: object,
    ranked_symbols: list[str],
    selection_scores_raw: dict[str, float],
    effective_scores: dict[str, float],
    symbol_to_df: Mapping[str, object],
    portfolio_context: Mapping[str, object] | None,
    owned_symbol_positions: Mapping[str, Mapping[str, object]] | None,
    research_experiment_flags: Mapping[str, object] | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
    safe_portfolio_context = sanitize_portfolio_context_for_rl(portfolio_context)
    original_selection_scores_raw = dict(selection_scores_raw or {})
    original_ranked_symbols = list(ranked_symbols or [])
    shadow_field = _resolve_readonly_candidate_shadow_field(cfg)
    ranked_symbols_candidate_order = (
        derive_ranked_symbols_candidate_order(
            effective_scores=dict(effective_scores or {}),
            selection_scores_raw=dict(original_selection_scores_raw),
            symbol_to_df=dict(symbol_to_df or {}),
        )
        if shadow_field == "ranked_symbols"
        else list(original_ranked_symbols)
    )
    ranked_symbols_formal_owner_handoff_applied = bool(shadow_field == "ranked_symbols")
    runtime_selection_scores_raw: dict[str, float] = {}
    result = predict_trader_rl_target_rows(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        ranked_symbols=list(ranked_symbols_candidate_order),
        effective_scores=dict(effective_scores or {}),
        selection_scores_raw=dict(runtime_selection_scores_raw),
        symbol_to_df=dict(symbol_to_df or {}),
        portfolio_context=dict(safe_portfolio_context),
        owned_symbol_positions=dict(owned_symbol_positions or {}),
        research_experiment_flags=(
            dict(research_experiment_flags) if isinstance(research_experiment_flags, Mapping) else None
        ),
        registry_path=str(getattr(cfg, "trader_rl_serving_registry_path", "runtime_data/trader_rl_incumbent_registry.json")),
    )
    rows_raw = result.get("rows")
    row_items = rows_raw if isinstance(rows_raw, list) else []
    rows = [
        dict(item)
        for item in row_items
        if isinstance(item, Mapping)
    ]
    diag = _as_json_dict(result.get("diagnostics"))
    training_run_id = str(diag.get("training_run_id") or "").strip()
    training_manifest_path = str(diag.get("manifest_path") or "").strip()
    rl_manifest_path = str(diag.get("rl_manifest_path") or training_manifest_path or "").strip()
    artifact_id = str(diag.get("artifact_id") or "").strip()
    rl_artifact_id = str(diag.get("rl_artifact_id") or artifact_id or "").strip()
    signature_summary = _as_json_dict(diag.get("signature_summary"))
    rl_signature_summary = (
        _as_json_dict(diag.get("rl_signature_summary"))
        if isinstance(diag.get("rl_signature_summary"), Mapping)
        else dict(signature_summary)
    )

    sells: JsonRows = []
    held_keeps: JsonRows = []
    held_buys: JsonRows = []
    new_buys: JsonRows = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        row_payload = dict(row)
        action_hint = str(row.get("action_hint") or "hold").strip().lower()
        has_position = bool(row.get("has_position"))
        if action_hint in {"sell", "reduce"}:
            sells.append(row_payload)
        elif action_hint in {"hold", "keep"} and has_position:
            held_keeps.append(row_payload)
        elif action_hint == "buy" and has_position:
            held_buys.append(row_payload)
        elif action_hint == "buy":
            new_buys.append(row_payload)

    new_buys.sort(
        key=lambda row: (
            -_float_or_default(row.get("raw_strength"), 0.0),
            -_float_or_default(row.get("target_position"), 0.0),
            str(row.get("symbol") or ""),
        )
    )
    buy_cap = int(max(0, int(getattr(cfg, "max_orders_per_trader", 0))))
    if buy_cap > 0:
        new_buys = list(new_buys[:buy_cap])
    selected_rows = list(sells) + list(held_keeps) + list(held_buys) + list(new_buys)

    signals: SignalsBySymbol = {}
    learning_intent_candidate_samples: dict[str, JsonDict] = {}
    learning_intent_independent_shadow_samples: dict[str, JsonDict] = {}
    for row in selected_rows:
        sym = str(row.get("symbol") or "").strip()
        if not sym:
            continue
        action_hint = str(row.get("action_hint") or "hold").strip().lower()
        rl_intended_target_position = float(max(0.0, _float_or_default(row.get("target_position"), 0.0)))
        signal_action = "buy"
        if action_hint in {"sell", "reduce"}:
            signal_action = "reduce" if rl_intended_target_position > 0.0 else "sell"
        elif action_hint in {"hold", "keep"}:
            signal_action = "hold"
        policy_entry_score = _compute_policy_entry_score(row)
        selection_score_raw = (
            float(original_selection_scores_raw.get(sym, 0.0) or 0.0)
            if sym in original_selection_scores_raw
            else _float_or_default(row.get("selection_score_raw"), 0.0)
        )
        raw_strength = float(max(0.0, _float_or_default(row.get("raw_strength"), 0.0)))
        confidence = float(_clamp01(row.get("confidence")))
        effective_selection_score = _float_or_default(row.get("effective_selection_score"), 0.0)
        signals[sym] = {
            "target_position": float(rl_intended_target_position),
            "target_position_semantic": _TARGET_POSITION_SIGNAL_SEMANTIC,
            "target_position_role": _TARGET_POSITION_SIGNAL_ROLE,
            "target_position_action_hint_delete_or_stop_allowed": False,
            "target_position_action_hint_stop_condition": _SHARED_SIGNAL_STOP_CONDITION,
            "signal_strength": raw_strength,
            "confidence": confidence,
            "policy_entry_score": float(policy_entry_score),
            "policy_entry_score_source": "trader_rl_serving_composite_v1",
            "source_traders": [str(trader_type)],
            "owner_trader": str(trader_type),
            "seat_id": str(trader_type),
            "raw_strength": raw_strength,
            "selection_score": effective_selection_score,
            "selection_score_raw": float(selection_score_raw),
            "effective_selection_score": effective_selection_score,
            "rank_reason": "rl_incumbent_target_position",
            "signal_action": str(signal_action),
            "seat_action_mode": str(row.get("seat_action_mode") or ""),
            "seat_state_applied": bool(row.get("seat_state_applied")),
            "seat_budget_ok": bool(row.get("seat_budget_ok")),
            "budget_block_reason": str(row.get("budget_block_reason") or "") or None,
            "approved_buying_power": _float_or_default(row.get("approved_buying_power"), 0.0),
            "deployable_cash": _float_or_default(row.get("deployable_cash"), 0.0),
            "cash_reserve_ratio_hint": _clamp01(row.get("cash_reserve_ratio_hint")),
            "rl_target_position_seat_local": _float_or_default(row.get("rl_target_position_seat_local"), 0.0),
            "rl_target_position_seat_local_after_budget": _float_or_default(
                row.get("rl_target_position_seat_local_after_budget"), 0.0
            ),
            "rl_current_position_seat_local": _float_or_default(row.get("rl_current_position_seat_local"), 0.0),
            "seat_to_account_position_scale": _float_or_default(row.get("seat_to_account_position_scale"), 1.0),
            "seat_to_account_position_scale_source": str(
                row.get("seat_to_account_position_scale_source") or ""
            ),
            "seat_account_total_capital_estimate": _float_or_default(
                row.get("seat_account_total_capital_estimate"), 0.0
            ),
            "seat_buy_delta_scale": _float_or_default(row.get("seat_buy_delta_scale"), 1.0),
            "seat_status": str(row.get("seat_status") or ""),
            "current_position": _float_or_default(row.get("current_position"), 0.0),
            "delta_target_position": _float_or_default(row.get("delta_target_position"), 0.0),
            "sellable_shares": _float_or_default(row.get("sellable_shares"), 0.0),
            "locked_shares_today": _float_or_default(row.get("locked_shares_today"), 0.0),
            "avg_cost": _float_or_default(row.get("avg_cost"), 0.0),
            "has_position": bool(row.get("has_position")),
            "reasoning": str(row.get("reasoning") or "") or None,
            "decision_source": "trader_rl_incumbent_serving",
            "local_intended_target_position_before_position_sizing": float(rl_intended_target_position),
            "local_intended_target_position_source": _INDEPENDENT_LEARNING_INTENT_BEHAVIOR_SOURCE,
            "local_intended_target_position_semantic": _LOCAL_INTENT_SEMANTIC,
            "local_intended_target_position_role": _LOCAL_INTENT_ROLE,
            "local_urgency_before_rebalance_scheduler": _float_or_default(
                row.get("local_urgency_before_rebalance_scheduler"), 0.0
            ),
            "local_urgency_source": _INDEPENDENT_LEARNING_INTENT_BEHAVIOR_SOURCE,
            "local_action_intent_before_h3_team_gate_orders": str(action_hint),
            "local_action_intent_source": _INDEPENDENT_LEARNING_INTENT_BEHAVIOR_SOURCE,
            "learning_intent_behavior_source": _INDEPENDENT_LEARNING_INTENT_BEHAVIOR_SOURCE,
            "legacy_learning_intent_fields_stopped": True,
            "rl_learning_intent_delete_or_stop_allowed": True,
            "rl_learning_intent_stop_condition": "runtime_outputs_migrated_to_local_learning_intent_fields",
            "training_run_id": str(row.get("training_run_id") or training_run_id or ""),
            "training_manifest_path": str(row.get("training_manifest_path") or training_manifest_path or ""),
            "rl_manifest_path": str(row.get("rl_manifest_path") or rl_manifest_path or ""),
            "rl_artifact_id": str(row.get("rl_artifact_id") or rl_artifact_id or ""),
        }
        owned_position = (owned_symbol_positions or {}).get(sym)
        if isinstance(owned_position, Mapping):
            # The seat ledger is the canonical owner of held-share facts. Preserve it
            # verbatim for downstream T+1 and ownership validation; do not infer it
            # from the RL action row when the ledger has no matching position.
            signals[sym]["current_symbol_position"] = dict(owned_position)
        learning_intent_sample = _rebalance_scheduler().build_rebalance_scheduler_intent_adapter_candidate_readonly_sample(
            signal={
                "local_intended_target_position_before_position_sizing": float(rl_intended_target_position),
                "local_urgency_before_rebalance_scheduler": _float_or_default(
                    row.get("local_urgency_before_rebalance_scheduler"), 0.0
                ),
                "local_action_intent_before_h3_team_gate_orders": str(action_hint),
                "action_hint": str(action_hint),
                "target_position": float(rl_intended_target_position),
                "policy_entry_score": float(policy_entry_score),
            }
        )
        signals[sym]["learning_intent_successor_candidate_readonly_sample"] = dict(learning_intent_sample)
        learning_intent_candidate_samples[str(sym)] = dict(learning_intent_sample)
        independent_shadow_sample = _rebalance_scheduler().build_learning_intent_independent_producer_shadow_sample(
            source={
                "owner_trader": str(trader_type),
                "seat_id": str(trader_type),
                "trader_type": str(trader_type),
                "training_manifest_path": str(row.get("training_manifest_path") or training_manifest_path or ""),
                "training_run_id": str(row.get("training_run_id") or training_run_id or ""),
                "technical_feature_snapshot": _as_json_dict(row.get("technical_feature_snapshot")),
                "sector_feature_snapshot": _as_json_dict(row.get("sector_feature_snapshot")),
                "portfolio_context_seat_state_snapshot_readonly": {
                    "current_position": _float_or_default(row.get("current_position"), 0.0),
                },
                "pre_rl_prediction_context": {
                    "owner_trader": str(trader_type),
                    "seat_id": str(trader_type),
                    "trader_type": str(trader_type),
                    "model_target_position": float(
                        min(0.20, 0.05 + 0.15 * _clamp01(row.get("effective_selection_score")))
                    ),
                    "urgency_candidate": float(_clamp01(row.get("confidence"))),
                },
            }
        )
        signals[sym]["learning_intent_independent_producer_shadow_sample"] = dict(independent_shadow_sample)
        learning_intent_independent_shadow_samples[str(sym)] = dict(independent_shadow_sample)
        independent_outputs = _as_json_dict(independent_shadow_sample.get("candidate_outputs"))
        successor_target = independent_outputs.get("local_intended_target_position_before_position_sizing")
        successor_urgency = independent_outputs.get("local_urgency_before_rebalance_scheduler")
        successor_action_intent = str(
            independent_outputs.get("local_action_intent_before_h3_team_gate_orders") or ""
        ).strip()
        if independent_shadow_sample.get("candidate_sample_complete") is True:
            if successor_target is not None:
                signals[sym]["local_intended_target_position_before_position_sizing"] = float(_clamp01(successor_target))
                signals[sym]["local_intended_target_position_source"] = _INDEPENDENT_LEARNING_INTENT_BEHAVIOR_SOURCE
                signals[sym]["local_intended_target_position_semantic"] = _LOCAL_INTENT_SEMANTIC
                signals[sym]["local_intended_target_position_role"] = _LOCAL_INTENT_ROLE
            if successor_urgency is not None:
                signals[sym]["local_urgency_before_rebalance_scheduler"] = float(_clamp01(successor_urgency))
                signals[sym]["local_urgency_source"] = _INDEPENDENT_LEARNING_INTENT_BEHAVIOR_SOURCE
            if successor_action_intent:
                signals[sym]["local_action_intent_before_h3_team_gate_orders"] = str(successor_action_intent)
                signals[sym]["local_action_intent_source"] = _INDEPENDENT_LEARNING_INTENT_BEHAVIOR_SOURCE
            signals[sym]["learning_intent_behavior_source"] = _INDEPENDENT_LEARNING_INTENT_BEHAVIOR_SOURCE
        if row.get("target_position_ratio_raw") is not None:
            signals[sym]["rl_target_position_ratio_raw"] = _float_or_default(
                row.get("target_position_ratio_raw"), 0.0
            )
        target_bucket_id = _int_or_none(row.get("target_bucket_id"))
        if target_bucket_id is not None:
            signals[sym]["rl_target_bucket_id"] = int(target_bucket_id)
        if rl_signature_summary:
            signals[sym]["rl_signature_summary"] = dict(rl_signature_summary)

    diag.update(
        {
            "selected_signal_count": int(len(signals)),
            "selected_sell_count": int(len(sells)),
            "selected_held_buy_count": int(len(held_buys)),
            "selected_new_buy_count": int(len(new_buys)),
            "buy_cap": int(buy_cap),
            "decision_source": "trader_rl_incumbent_serving",
            "artifact_id": str(artifact_id or ""),
            "rl_artifact_id": str(rl_artifact_id or ""),
            "training_run_id": str(training_run_id or (Path(training_manifest_path).parent.name if training_manifest_path else "")),
            "manifest_path": str(training_manifest_path or ""),
            "rl_manifest_path": str(rl_manifest_path or ""),
            "signature_summary": dict(signature_summary),
            "rl_signature_summary": dict(rl_signature_summary),
            "zero_behavior_cleaned_input_fields": ["selection_scores_raw"],
            "selection_scores_raw_runtime_input_symbol_count": int(len(runtime_selection_scores_raw)),
            "selection_scores_raw_output_preserved_symbol_count": int(len(original_selection_scores_raw)),
            "effective_scores_runtime_input_contract": {
                "status": "shared_contract_keep_for_runtime_candidate_context",
                "runtime_input_symbol_count": int(len(dict(effective_scores or {}))),
                "responsibility_owner_for_strength_explanation": "effective_scores_rank_based_strength_supplier",
                "runtime_input_role": "candidate_context_and_fallback_not_rl_strength_owner",
                "delete_or_stop_allowed_now": False,
                "formal_behavior_change_allowed": False,
                "must_not_read_as": "rl_retains_strength_explanation_owner",
            },
            "ranked_symbols_candidate_order_owner": (
                "deterministic_candidate_order_successor"
                if ranked_symbols_formal_owner_handoff_applied
                else "rl_serving_formal_runtime_input"
            ),
            "ranked_symbols_candidate_order_owner_status": (
                "formal_owner_handoff_applied_zero_behavior_guarded"
                if ranked_symbols_formal_owner_handoff_applied
                else "formal_runtime_input_retained_shadow_only_not_owner_handoff"
            ),
            "ranked_symbols_formal_owner_handoff_applied": bool(ranked_symbols_formal_owner_handoff_applied),
            "ranked_symbols_successor_order_source": (
                "effective_scores_then_selection_scores_raw_then_symbol"
                if ranked_symbols_formal_owner_handoff_applied
                else ""
            ),
            "ranked_symbols_original_runtime_input_symbol_count": int(len(original_ranked_symbols)),
            "ranked_symbols_runtime_input_symbol_count": int(len(list(ranked_symbols_candidate_order))),
            "ranked_symbols_runtime_input_contract": {
                "status": "shared_contract_keep_for_candidate_order_context",
                "runtime_input_symbol_count": int(len(list(ranked_symbols_candidate_order))),
                "original_input_symbol_count": int(len(original_ranked_symbols)),
                "responsibility_owner_for_candidate_order": (
                    "deterministic_candidate_order_successor"
                    if ranked_symbols_formal_owner_handoff_applied
                    else "rl_serving_formal_runtime_input"
                ),
                "responsibility_owner_status": (
                    "formal_owner_handoff_applied_zero_behavior_guarded"
                    if ranked_symbols_formal_owner_handoff_applied
                    else "formal_runtime_input_retained_shadow_only_not_owner_handoff"
                ),
                "runtime_input_role": "candidate_order_context_and_trace_not_deletable_field",
                "delete_or_stop_allowed_now": False,
                "formal_behavior_change_allowed": False,
                "must_not_read_as": "field_can_be_deleted_or_blank",
            },
            "target_position_action_hint_shared_signal_contract": {
                "status": "shared_signal_contract_not_rl_only_output",
                "target_position_semantic": _TARGET_POSITION_SIGNAL_SEMANTIC,
                "target_position_role": _TARGET_POSITION_SIGNAL_ROLE,
                "local_intended_target_position_semantic": _LOCAL_INTENT_SEMANTIC,
                "local_intended_target_position_role": _LOCAL_INTENT_ROLE,
                "action_hint_runtime_role": _ACTION_HINT_RUNTIME_ROLE,
                "signal_action_role": "stable_signal_action_mapped_from_runtime_action_hint",
                "delete_or_stop_allowed_now": False,
                "stop_condition": _SHARED_SIGNAL_STOP_CONDITION,
                "delete_or_rename_allowed_now": False,
                "formal_behavior_change_allowed": False,
            },
            "rl_learning_intent_output_contract": {
                "status": "runtime_outputs_migrated_to_local_fields_legacy_names_stopped",
                "fields": [
                    "local_intended_target_position_before_position_sizing",
                    "local_urgency_before_rebalance_scheduler",
                    "local_action_intent_before_h3_team_gate_orders",
                ],
                "owner_now": "learning_intent_independent_producer_shadow_v1_behavior_source",
                "legacy_field_names_retained_for_consumers": False,
                "rl_source_stop_allowed_now": True,
                "successor_contract_available_now": True,
                "delete_or_stop_allowed_now": True,
                "stop_condition": _RL_LEARNING_INTENT_STOP_CONDITION,
                "must_not_read_as": "local_field_name_means_downstream_final_decision",
            },
            "learning_intent_successor_candidate_readonly_trace": {
                "status": "legacy_adapter_readonly_candidate_behavior_superseded_by_independent_producer",
                "contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
                "sample_count": int(len(learning_intent_candidate_samples)),
                "complete_sample_count": int(
                    sum(
                        1
                        for sample in learning_intent_candidate_samples.values()
                        if bool(sample.get("candidate_sample_complete"))
                    )
                ),
                "release_allowed_now": False,
                "used_for_behavior": False,
                "superseded_by": "learning_intent_independent_producer_shadow_v1",
                "safe_action_now": "use_local_learning_intent_fields_mark_legacy_readout_unsupported",
                "protected_fields_unchanged": [
                    "target_position",
                    "action_hint",
                    "signal_action",
                    "orders",
                    "positions",
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
            },
            "learning_intent_independent_producer_shadow_trace": {
                "status": "independent_producer_shadow_released_governed_behavior_source",
                "contract_id": "learning_intent_independent_producer_shadow_v1",
                "sample_count": int(len(learning_intent_independent_shadow_samples)),
                "complete_sample_count": int(
                    sum(
                        1
                        for sample in learning_intent_independent_shadow_samples.values()
                        if bool(sample.get("candidate_sample_complete"))
                    )
                ),
                "release_allowed_now": True,
                "used_for_behavior": True,
                "release_scope": "local_learning_intent_fields_for_position_sizing_rebalance_scheduler_h3_candidates",
                "legacy_field_names_retained_for_consumers": False,
                "rl_source_stop_allowed_now": True,
                "safe_action_now": "use_local_learning_intent_fields_mark_legacy_readout_unsupported",
            },
        }
    )
    shadow_summary: JsonDict | None = None
    candidate_preview_payload: JsonDict | None = None
    candidate_payload_signal_pollution_check: JsonDict | None = None
    formal_wiring_apply_result: JsonDict | None = None
    if shadow_field in {"selection_scores_raw", "effective_scores", "effective_scores_rank_based", "ranked_symbols"} and str(result.get("status") or "") == "ready":
        shadow_builder: Callable[..., JsonDict] = {
            "selection_scores_raw": build_selection_scores_raw_shadow_summary,
            "effective_scores": build_effective_scores_shadow_summary,
            "effective_scores_rank_based": build_effective_scores_rank_based_shadow_summary,
            "ranked_symbols": build_ranked_symbols_shadow_summary,
        }[shadow_field]
        shadow_summary = shadow_builder(
            trader_type=str(trader_type),
            as_of_date=str(as_of_date),
            ranked_symbols=list(original_ranked_symbols),
            effective_scores=dict(effective_scores or {}),
            selection_scores_raw=dict(runtime_selection_scores_raw),
            symbol_to_df=dict(symbol_to_df or {}),
            portfolio_context=dict(safe_portfolio_context),
            owned_symbol_positions=dict(owned_symbol_positions or {}),
            registry_path=str(getattr(cfg, "trader_rl_serving_registry_path", "runtime_data/trader_rl_incumbent_registry.json")),
            baseline_result=dict(result),
        )
        diag["step_c_shadow_summary"] = dict(shadow_summary)
        if shadow_field == "effective_scores_rank_based":
            candidate_effective_scores = derive_effective_scores_rank_based_candidate_scores(
                ranked_symbols=list(ranked_symbols or [])
            )
            candidate_payload_signal_pollution_check = _build_candidate_payload_signal_pollution_check(
                signals=dict(signals)
            )
            formal_wiring_apply_result = _apply_effective_scores_rank_based_formal_wiring(
                signals=signals,
                candidate_effective_scores=dict(candidate_effective_scores),
            )
            candidate_preview_payload = {
                "status": "applied_rank_based_effective_scores_formal_wiring",
                "replacement_policy": "rank_based_effective_score_v1",
                "formal_apply_allowed": True,
                "formal_behavior_apply": "applied_allowed_strength_fields_only",
                "candidate_effective_scores": dict(candidate_effective_scores),
                "candidate_effective_score_count": int(len(candidate_effective_scores)),
                "adapter_required_for_serving": False,
                "legacy_adapter_payload_retired_from_serving_path": True,
                "signal_pollution_check": dict(candidate_payload_signal_pollution_check),
                "formal_wiring_apply_result": dict(formal_wiring_apply_result),
            }
            diag["effective_scores_rank_based_candidate_preview"] = dict(candidate_preview_payload)
            diag["candidate_payload_signal_pollution_check"] = dict(candidate_payload_signal_pollution_check)
            diag["effective_scores_rank_based_formal_wiring"] = dict(formal_wiring_apply_result)
    out_diag: JsonDict = {
        "reason": "ok" if signals else "rl_serving_no_actionable_signals",
        "decision_source": "trader_rl_incumbent_serving",
        "training_run_id": str(training_run_id or ""),
        "rl_manifest_path": str(rl_manifest_path or ""),
        "rl_artifact_id": str(rl_artifact_id or ""),
        "rl_serving_summary": dict(diag),
        "learned_fields_summary": _build_empty_learned_fields_summary(),
    }
    if isinstance(shadow_summary, dict) and shadow_summary:
        out_diag["rl_step_c_shadow_summary"] = dict(shadow_summary)
    if isinstance(candidate_preview_payload, dict) and candidate_preview_payload:
        out_diag["rl_rank_based_effective_scores_preview"] = dict(candidate_preview_payload)
    if isinstance(candidate_payload_signal_pollution_check, dict) and candidate_payload_signal_pollution_check:
        out_diag["candidate_payload_signal_pollution_check"] = dict(candidate_payload_signal_pollution_check)
    if isinstance(formal_wiring_apply_result, dict) and formal_wiring_apply_result:
        out_diag["effective_scores_rank_based_formal_wiring"] = dict(formal_wiring_apply_result)
    return signals, out_diag


def try_build_trader_signals_from_rl_serving(
    *,
    trader_type: str,
    as_of_date: str,
    cfg: object,
    ranked_symbols: list[str],
    selection_scores_raw: dict[str, float],
    effective_scores: dict[str, float],
    symbol_to_df: Mapping[str, object],
    portfolio_context: Mapping[str, object] | None,
    owned_symbol_positions: Mapping[str, Mapping[str, object]] | None,
    research_experiment_flags: Mapping[str, object] | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
    try:
        return build_trader_signals_from_rl_serving(
            trader_type=str(trader_type),
            as_of_date=str(as_of_date),
            cfg=cfg,
            ranked_symbols=list(ranked_symbols),
            selection_scores_raw=dict(selection_scores_raw),
            effective_scores=dict(effective_scores),
            symbol_to_df=dict(symbol_to_df),
            portfolio_context=dict(portfolio_context) if isinstance(portfolio_context, Mapping) else None,
            owned_symbol_positions=(
                {str(symbol): dict(row) for symbol, row in owned_symbol_positions.items()}
                if isinstance(owned_symbol_positions, Mapping)
                else None
            ),
            research_experiment_flags=(
                dict(research_experiment_flags) if isinstance(research_experiment_flags, Mapping) else None
            ),
        )
    except TraderRlServingRuntimeError as exc:
        return {}, {
            "reason": "rl_serving_error",
            "fallback_blocked": True,
            "decision_source": "rl_error",
            "error": str(exc),
            "rl_serving_summary": {
                "status": "error",
                "error": str(exc),
            },
            "learned_fields_summary": _build_empty_learned_fields_summary(),
        }
