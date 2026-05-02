"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py
文件名：trading_plan_generation_service_rebalance_scheduler.py
文件职责：
- 负责 team/default signals 的分批执行调度。
- 当前提供两种模式：`static_urgency_v1` 与 `learned_urgency_v1`。
- 统一通过单一入口做模式分发，避免 order_builder 侧出现平行分支导致脑裂。

设计约束（来自 DESIGN.md / PROJECT_CONTRACTS）：
- 只做确定性、可回放的调度，并输出 facts-only diagnostics；
- 执行层只负责“把有效目标仓位拆成今天先做多少”，不得发明新的交易意图；
- 当 `learned_urgency_v1` 缺少学习层字段时，必须 fail-closed，显式降级到 `static_urgency_v1`。
"""

from __future__ import annotations

from typing import Any


def _clip01(x: float) -> float:
    try:
        return float(max(0.0, min(1.0, float(x))))
    except Exception:
        return 0.0


def _try_float(v: Any) -> float | None:
    try:
        if v is None:
            return None
        return float(v)
    except Exception:
        return None


def _lookup_nested_float(data: dict[str, Any], paths: list[tuple[str, ...]]) -> float | None:
    for path in paths:
        cur: Any = data
        for key in path:
            if not isinstance(cur, dict):
                cur = None
                break
            cur = cur.get(key)
        value = _try_float(cur)
        if value is not None:
            return float(value)
    return None


_LEARNING_INTENT_TRADER_STYLE_PROFILES: dict[str, dict[str, float]] = {
    "stable": {"target_scale": 0.90, "urgency_scale": 0.85, "target_cap": 0.18},
    "trend": {"target_scale": 1.05, "urgency_scale": 1.05, "target_cap": 0.22},
    "opportunistic": {"target_scale": 1.15, "urgency_scale": 1.10, "target_cap": 0.24},
    "explorer": {"target_scale": 0.80, "urgency_scale": 0.90, "target_cap": 0.14},
}


def _resolve_learning_intent_trader_style(source: dict[str, Any]) -> tuple[str | None, str | None, dict[str, float] | None]:
    candidates: list[tuple[str, Any]] = [
        ("owner_trader", source.get("owner_trader")),
        ("seat_id", source.get("seat_id")),
        ("trader_type", source.get("trader_type")),
    ]
    pre_rl_context = source.get("pre_rl_prediction_context")
    if isinstance(pre_rl_context, dict):
        candidates.extend(
            [
                ("pre_rl_prediction_context.owner_trader", pre_rl_context.get("owner_trader")),
                ("pre_rl_prediction_context.seat_id", pre_rl_context.get("seat_id")),
                ("pre_rl_prediction_context.trader_type", pre_rl_context.get("trader_type")),
            ]
        )
    for field_name, value in candidates:
        trader = str(value or "").strip().lower()
        if trader in _LEARNING_INTENT_TRADER_STYLE_PROFILES:
            return trader, field_name, dict(_LEARNING_INTENT_TRADER_STYLE_PROFILES[trader])
    return None, None, None


def _apply_learning_intent_trader_style(
    *,
    local_target: float | None,
    local_urgency: float | None,
    profile: dict[str, float] | None,
) -> tuple[float | None, float | None]:
    if not profile:
        return local_target, local_urgency
    styled_target = None
    if local_target is not None:
        target_cap = float(profile.get("target_cap", 1.0))
        target_scale = float(profile.get("target_scale", 1.0))
        styled_target = float(round(max(0.0, min(1.0, target_cap, float(local_target) * target_scale)), 12))
    styled_urgency = None
    if local_urgency is not None:
        urgency_scale = float(profile.get("urgency_scale", 1.0))
        styled_urgency = float(round(max(0.0, min(1.0, float(local_urgency) * urgency_scale)), 12))
    return styled_target, styled_urgency


def _learning_intent_independent_shadow_trace_from_signal(sig: dict[str, Any], *, consumer: str) -> dict[str, Any]:
    sample = sig.get("learning_intent_independent_producer_shadow_sample")
    if not isinstance(sample, dict):
        return {
            "status": "missing_independent_producer_shadow_sample",
            "consumer": str(consumer),
            "contract_id": "learning_intent_independent_producer_shadow_v1",
            "release_allowed_now": False,
            "used_for_behavior": False,
    }
    outputs = sample.get("candidate_outputs") if isinstance(sample.get("candidate_outputs"), dict) else {}
    candidate_target = _try_float(outputs.get("local_intended_target_position_before_position_sizing"))
    candidate_urgency = _try_float(outputs.get("local_urgency_before_rebalance_scheduler"))
    current_target = _try_float(
        sig.get("local_intended_target_position_before_position_sizing", sig.get("trader_intended_target_position"))
    )
    current_urgency = _try_float(sig.get("local_urgency_before_rebalance_scheduler", sig.get("urgency")))
    target_delta = (
        float(candidate_target) - float(current_target)
        if candidate_target is not None and current_target is not None
        else None
    )
    urgency_delta = (
        float(candidate_urgency) - float(current_urgency)
        if candidate_urgency is not None and current_urgency is not None
        else None
    )
    delta_detected = (
        (target_delta is not None and abs(float(target_delta)) > 1e-12)
        or (urgency_delta is not None and abs(float(urgency_delta)) > 1e-12)
    )
    return {
        "status": "readable_shadow_not_released",
        "consumer": str(consumer),
        "contract_id": str(sample.get("contract_id") or "learning_intent_independent_producer_shadow_v1"),
        "candidate_sample_complete": bool(sample.get("candidate_sample_complete")),
        "candidate_local_intended_target_position_before_position_sizing": outputs.get(
            "local_intended_target_position_before_position_sizing"
        ),
        "candidate_local_urgency_before_rebalance_scheduler": outputs.get(
            "local_urgency_before_rebalance_scheduler"
        ),
        "candidate_local_action_intent_before_h3_team_gate_orders": outputs.get(
            "local_action_intent_before_h3_team_gate_orders"
        ),
        "current_local_intended_target_position_before_position_sizing": (
            float(current_target) if current_target is not None else None
        ),
        "current_local_urgency_before_rebalance_scheduler": (
            float(current_urgency) if current_urgency is not None else None
        ),
        "current_formal_trader_intended_target_position": (
            float(current_target) if current_target is not None else None
        ),
        "current_formal_urgency": float(current_urgency) if current_urgency is not None else None,
        "behavior_release_precheck": {
            "status": "blocked_shadow_diff_detected" if delta_detected else "passed_shadow_matches_current_behavior_source",
            "behavior_source_switch_allowed_now": False,
            "target_position_delta_vs_current_local_intent": (
                float(target_delta) if target_delta is not None else None
            ),
            "urgency_delta_vs_current_local_intent": (
                float(urgency_delta) if urgency_delta is not None else None
            ),
            "target_position_delta_vs_current_formal_intent": (
                float(target_delta) if target_delta is not None else None
            ),
            "urgency_delta_vs_current_formal_intent": (
                float(urgency_delta) if urgency_delta is not None else None
            ),
            "must_not_change": [
                "target_position",
                "orders",
                "positions",
                "reward",
                "observation",
                "action_space",
                "training_label",
            ],
        },
        "release_allowed_now": False,
        "used_for_behavior": False,
        "safe_action_now": "keep_rl_outputs_do_not_delete_or_rename",
    }


def _strength_explanation_contract_from_signal(sig: dict[str, Any]) -> dict[str, Any]:
    required_fields = [
        "strength_explanation_owner",
        "strength_explanation_owner_status",
        "strength_explanation_source",
        "effective_scores_strength_consumer_source",
        "effective_scores_strength_consumer_status",
    ]
    values = {field: str(sig.get(field) or "").strip() for field in required_fields}
    return {
        **values,
        "status": "owner_source_contract_read_ready" if all(values.values()) else "missing_owner_source_contract",
        "required_owner_source_fields": required_fields,
        "legacy_strength_values_retained": True,
        "consumer": "rebalance_scheduler_policy_entry_fallback",
        "behavior_change_allowed": False,
    }


def _learning_intent_candidate_readonly_trace_from_signal(sig: dict[str, Any]) -> dict[str, Any]:
    sample = sig.get("learning_intent_successor_candidate_readonly_sample")
    if not isinstance(sample, dict):
        return {
            "status": "missing_readonly_candidate_sample",
            "consumer": "rebalance_scheduler",
            "contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
            "release_allowed_now": False,
            "used_for_behavior": False,
        }
    outputs = sample.get("candidate_outputs") if isinstance(sample.get("candidate_outputs"), dict) else {}
    return {
        "status": "readable_not_released",
        "consumer": "rebalance_scheduler",
        "contract_id": str(sample.get("contract_id") or "rebalance_scheduler_intent_adapter_candidate_v1"),
        "candidate_sample_complete": bool(sample.get("candidate_sample_complete")),
        "candidate_local_intended_target_position_before_position_sizing": outputs.get(
            "local_intended_target_position_before_position_sizing"
        ),
        "candidate_local_urgency_before_rebalance_scheduler": outputs.get(
            "local_urgency_before_rebalance_scheduler"
        ),
        "candidate_local_action_intent_before_h3_team_gate_orders": outputs.get(
            "local_action_intent_before_h3_team_gate_orders"
        ),
        "release_allowed_now": False,
        "used_for_behavior": False,
        "safe_action_now": "keep_rl_outputs_do_not_delete_or_rename",
    }


def _learning_intent_successor_outputs_from_signal(sig: dict[str, Any]) -> dict[str, Any]:
    sample = sig.get("learning_intent_independent_producer_shadow_sample")
    outputs = sample.get("candidate_outputs") if isinstance(sample, dict) and isinstance(sample.get("candidate_outputs"), dict) else {}
    out = dict(outputs or {})
    for field in (
        "local_intended_target_position_before_position_sizing",
        "local_urgency_before_rebalance_scheduler",
        "local_action_intent_before_h3_team_gate_orders",
    ):
        if field not in out and field in sig:
            out[field] = sig.get(field)
    return out


def _is_team_plan_signals(signals: dict[str, dict[str, Any]]) -> bool:
    """Best-effort scope guard: only enforce scheduling on team/default fused signals."""
    for row in (signals or {}).values():
        if not isinstance(row, dict):
            continue
        if "score_by_trader" in row or "team_score" in row:
            return True
    return False


def _static_urgency_from_signal(sig: dict[str, Any], *, desired_delta: float) -> tuple[float, str]:
    """静态回退口径：只在 learned 缺字段或显式请求 static 时使用。"""
    if float(desired_delta) > 0.0:
        base = None
        for k in ("policy_entry_score", "confidence", "signal_strength"):
            if k in sig:
                try:
                    base = float(sig.get(k) or 0.0)
                    break
                except Exception:
                    base = None
        if base is None:
            base = 1.0
        return float(max(0.2, min(1.0, float(base)))), "static_urgency_v1_fallback"
    return 0.5, "static_urgency_v1_fallback"


def _policy_entry_fallback_read_source(sig: dict[str, Any], *, desired_delta: float) -> str:
    if float(desired_delta) <= 0.0:
        return "not_used_for_reduce_or_sell"
    for key in ("policy_entry_score", "confidence", "signal_strength"):
        if key in sig:
            return str(key)
    return "default_full_urgency"


def _base_diag(
    *,
    as_of_date: str,
    signals: dict[str, dict[str, Any]],
    current_position_by_symbol: dict[str, float],
    mode_requested: str,
    apply_mode_requested: str,
    max_trade_fraction_per_day: float,
) -> dict[str, Any]:
    max_frac = _clip01(float(max_trade_fraction_per_day))
    apply_req = str(apply_mode_requested or "shadow").strip().lower()
    if apply_req not in {"shadow", "enforce"}:
        apply_req = "shadow"
    return {
        "mode_requested": str(mode_requested or "off").strip().lower(),
        "mode_effective": "off",
        "apply_mode_requested": apply_req,
        "apply_mode_effective": "shadow",
        "status": "disabled",
        "reason": None,
        "degradation_events": [],
        "as_of_date": str(as_of_date),
        "inputs": {
            "signal_symbol_count": int(len(signals or {})),
            "current_position_symbol_count": int(len(current_position_by_symbol or {})),
        },
        "constraints": {
            "max_trade_fraction_per_day": float(max_frac),
        },
        "portfolio": {},
        "per_symbol": {},
        "facts_only": True,
    }


def _build_scheduled_output(
    *,
    signals: dict[str, dict[str, Any]],
    current_position_by_symbol: dict[str, float],
    apply_req: str,
    max_frac: float,
    urgency_resolver: Any,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    out_signals: dict[str, dict[str, Any]] = {}
    per_symbol: dict[str, Any] = {}
    degradation_events: list[str] = []

    for sym, sig in (signals or {}).items():
        if not isinstance(sig, dict):
            continue
        s = str(sym)
        try:
            final_target = float(sig.get("target_position") or 0.0)
        except Exception:
            final_target = 0.0
        final_target = float(max(0.0, final_target))

        try:
            current_pos = float(current_position_by_symbol.get(s, 0.0) or 0.0)
        except Exception:
            current_pos = 0.0
        current_pos = float(max(0.0, current_pos))

        desired_delta_position = float(final_target) - float(current_pos)
        urgency, urgency_source, extra = urgency_resolver(s=s, sig=dict(sig), current_pos=float(current_pos), final_target=float(final_target))
        if isinstance(extra, list) and extra:
            degradation_events.extend([str(x) for x in extra if str(x)])

        signal_action = str(sig.get("signal_action") or "").strip().lower()
        explicit_sell_bypass = signal_action == "sell" and float(final_target) <= float(current_pos)
        move_frac = float(min(1.0, float(max_frac) * float(urgency)))
        if explicit_sell_bypass:
            move_frac = 1.0
            urgency = 1.0
            urgency_source = "explicit_sell_bypass"
        scheduled_target = float(current_pos) + float(move_frac) * (float(final_target) - float(current_pos))

        if final_target >= current_pos:
            scheduled_target = float(min(final_target, max(current_pos, scheduled_target)))
        else:
            scheduled_target = float(max(final_target, min(current_pos, scheduled_target)))

        scheduled_delta = float(scheduled_target) - float(current_pos)

        successor_behavior_enabled = str(sig.get("learning_intent_behavior_source") or "").strip() == "learning_intent_successor_v1"
        successor_outputs = _learning_intent_successor_outputs_from_signal(sig) if successor_behavior_enabled else {}
        successor_target = _try_float(successor_outputs.get("local_intended_target_position_before_position_sizing"))
        legacy_trader_intended_target_position = _try_float(sig.get("trader_intended_target_position"))
        intended_target_for_diag = (
            float(successor_target) if successor_target is not None else legacy_trader_intended_target_position
        )
        intended_delta_position = (
            float(intended_target_for_diag) - float(current_pos)
            if intended_target_for_diag is not None
            else None
        )
        target_position_source = (
            "learning_intent_successor_v1"
            if successor_target is not None
            else ("legacy_learned_trader_intent_fallback" if legacy_trader_intended_target_position is not None else "upstream_final_target_position_fallback")
        )

        per_symbol[s] = {
            "current_position": float(current_pos),
            "legacy_trader_intended_target_position": float(legacy_trader_intended_target_position)
            if legacy_trader_intended_target_position is not None
            else None,
            "learning_intent_successor_target_position": (
                float(successor_target) if successor_target is not None else None
            ),
            "target_position_source": str(target_position_source),
            "final_target_position": float(final_target),
            "intended_delta_position": float(intended_delta_position) if intended_delta_position is not None else None,
            "urgency": float(urgency),
            "urgency_source": str(urgency_source),
            "policy_entry_fallback_read_source": _policy_entry_fallback_read_source(
                sig,
                desired_delta=float(desired_delta_position),
            ),
            "strength_explanation_contract": _strength_explanation_contract_from_signal(sig),
            "learning_intent_successor_candidate_readonly_trace": (
                _learning_intent_candidate_readonly_trace_from_signal(sig)
            ),
            "learning_intent_independent_producer_shadow_trace": (
                _learning_intent_independent_shadow_trace_from_signal(sig, consumer="rebalance_scheduler")
            ),
            "desired_delta_position": float(desired_delta_position),
            "desired_delta": float(desired_delta_position),
            "scheduled_delta_today": float(scheduled_delta),
            "scheduled_target_today": float(scheduled_target),
            "blocked_reasons": [],
            "notes": str(urgency_source),
        }

        row = dict(sig)
        if apply_req == "enforce":
            row["target_position"] = float(scheduled_target)
        out_signals[s] = row

    return out_signals, {"per_symbol": per_symbol, "degradation_events": list(dict.fromkeys(degradation_events))}


def _apply_rebalance_scheduler_static_urgency_v1(
    *,
    as_of_date: str,
    signals: dict[str, dict[str, Any]],
    current_position_by_symbol: dict[str, float],
    mode_requested: str,
    apply_mode_requested: str,
    max_trade_fraction_per_day: float,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    mode_req = str(mode_requested or "off").strip().lower()
    diag = _base_diag(
        as_of_date=str(as_of_date),
        signals=dict(signals or {}),
        current_position_by_symbol=dict(current_position_by_symbol or {}),
        mode_requested=str(mode_req),
        apply_mode_requested=str(apply_mode_requested),
        max_trade_fraction_per_day=float(max_trade_fraction_per_day),
    )
    apply_req = str(diag.get("apply_mode_requested") or "shadow")
    max_frac = float((diag.get("constraints") or {}).get("max_trade_fraction_per_day") or 0.0)

    if not signals:
        diag["reason"] = "no_signals"
        return {}, diag
    if mode_req == "off":
        diag["reason"] = "mode_off"
        return dict(signals), diag
    if mode_req != "static_urgency_v1":
        diag["status"] = "degraded"
        diag["reason"] = f"unsupported_mode:{mode_req}"
        return dict(signals), diag
    if max_frac <= 0.0:
        diag["status"] = "degraded"
        diag["reason"] = "max_trade_fraction_per_day_disabled"
        diag["mode_effective"] = "static_urgency_v1"
        diag["apply_mode_effective"] = "shadow"
        return dict(signals), diag

    is_team = _is_team_plan_signals(signals)
    diag["inputs"]["is_team_plan_signals"] = bool(is_team)
    if not is_team:
        diag["status"] = "disabled"
        diag["reason"] = "not_team_plan_signals"
        diag["mode_effective"] = "static_urgency_v1"
        diag["apply_mode_effective"] = "shadow"
        return dict(signals), diag

    out_signals, extra = _build_scheduled_output(
        signals=dict(signals or {}),
        current_position_by_symbol=dict(current_position_by_symbol or {}),
        apply_req=str(apply_req),
        max_frac=float(max_frac),
        urgency_resolver=lambda **kw: (*_static_urgency_from_signal(kw["sig"], desired_delta=float(kw["final_target"]) - float(kw["current_pos"])), []),
    )
    diag["per_symbol"] = dict(extra.get("per_symbol") or {})
    diag["degradation_events"] = list(extra.get("degradation_events") or [])
    diag["mode_effective"] = "static_urgency_v1"
    diag["apply_mode_effective"] = str(apply_req)
    diag["status"] = "success"
    diag["reason"] = "ok"
    return out_signals, diag


def _apply_rebalance_scheduler_learned_urgency_v1(
    *,
    as_of_date: str,
    signals: dict[str, dict[str, Any]],
    current_position_by_symbol: dict[str, float],
    mode_requested: str,
    apply_mode_requested: str,
    max_trade_fraction_per_day: float,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    mode_req = str(mode_requested or "off").strip().lower()
    diag = _base_diag(
        as_of_date=str(as_of_date),
        signals=dict(signals or {}),
        current_position_by_symbol=dict(current_position_by_symbol or {}),
        mode_requested=str(mode_req),
        apply_mode_requested=str(apply_mode_requested),
        max_trade_fraction_per_day=float(max_trade_fraction_per_day),
    )
    apply_req = str(diag.get("apply_mode_requested") or "shadow")
    max_frac = float((diag.get("constraints") or {}).get("max_trade_fraction_per_day") or 0.0)

    if not signals:
        diag["reason"] = "no_signals"
        return {}, diag
    if mode_req != "learned_urgency_v1":
        diag["status"] = "degraded"
        diag["reason"] = f"unsupported_mode:{mode_req}"
        return dict(signals), diag
    if max_frac <= 0.0:
        diag["status"] = "degraded"
        diag["reason"] = "max_trade_fraction_per_day_disabled"
        diag["mode_effective"] = "learned_urgency_v1"
        diag["apply_mode_effective"] = "shadow"
        return dict(signals), diag

    is_team = _is_team_plan_signals(signals)
    diag["inputs"]["is_team_plan_signals"] = bool(is_team)
    if not is_team:
        diag["status"] = "disabled"
        diag["reason"] = "not_team_plan_signals"
        diag["mode_effective"] = "learned_urgency_v1"
        diag["apply_mode_effective"] = "shadow"
        return dict(signals), diag

    missing_any = False

    def _resolve_learned(**kw: Any) -> tuple[float, str, list[str]]:
        nonlocal missing_any
        sig = kw["sig"]
        extra: list[str] = []
        urgency_raw = _try_float(sig.get("urgency"))
        intended_raw = _try_float(sig.get("trader_intended_target_position"))
        if intended_raw is None:
            missing_any = True
            extra.append("missing_trader_intended_target_position")
        if urgency_raw is None:
            missing_any = True
            extra.append("missing_learned_urgency")
            u2, src2 = _static_urgency_from_signal(sig, desired_delta=float(kw["final_target"]) - float(kw["current_pos"]))
            return u2, src2, extra
        return _clip01(float(urgency_raw)), "learned_urgency_v1", extra

    out_signals, extra = _build_scheduled_output(
        signals=dict(signals or {}),
        current_position_by_symbol=dict(current_position_by_symbol or {}),
        apply_req=str(apply_req),
        max_frac=float(max_frac),
        urgency_resolver=_resolve_learned,
    )
    diag["per_symbol"] = dict(extra.get("per_symbol") or {})
    diag["degradation_events"] = list(extra.get("degradation_events") or [])

    if missing_any:
        diag["mode_effective"] = "static_urgency_v1"
        diag["apply_mode_effective"] = "shadow"
        diag["status"] = "degraded"
        diag["reason"] = "fallback_to_static_urgency_v1_missing_learned_fields"
        return dict(signals), diag

    diag["mode_effective"] = "learned_urgency_v1"
    diag["apply_mode_effective"] = str(apply_req)
    diag["status"] = "success"
    diag["reason"] = "ok"
    return out_signals, diag


def _apply_rebalance_scheduler_learning_intent_successor_v1(
    *,
    as_of_date: str,
    signals: dict[str, dict[str, Any]],
    current_position_by_symbol: dict[str, float],
    mode_requested: str,
    apply_mode_requested: str,
    max_trade_fraction_per_day: float,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    mode_req = str(mode_requested or "off").strip().lower()
    diag = _base_diag(
        as_of_date=str(as_of_date),
        signals=dict(signals or {}),
        current_position_by_symbol=dict(current_position_by_symbol or {}),
        mode_requested=str(mode_req),
        apply_mode_requested=str(apply_mode_requested),
        max_trade_fraction_per_day=float(max_trade_fraction_per_day),
    )
    apply_req = str(diag.get("apply_mode_requested") or "shadow")
    max_frac = float((diag.get("constraints") or {}).get("max_trade_fraction_per_day") or 0.0)

    if not signals:
        diag["reason"] = "no_signals"
        return {}, diag
    if mode_req != "learning_intent_successor_v1":
        diag["status"] = "degraded"
        diag["reason"] = f"unsupported_mode:{mode_req}"
        return dict(signals), diag
    if max_frac <= 0.0:
        diag["status"] = "degraded"
        diag["reason"] = "max_trade_fraction_per_day_disabled"
        diag["mode_effective"] = "learning_intent_successor_v1"
        diag["apply_mode_effective"] = "shadow"
        return dict(signals), diag

    is_team = _is_team_plan_signals(signals)
    diag["inputs"]["is_team_plan_signals"] = bool(is_team)
    if not is_team:
        diag["status"] = "disabled"
        diag["reason"] = "not_team_plan_signals"
        diag["mode_effective"] = "learning_intent_successor_v1"
        diag["apply_mode_effective"] = "shadow"
        return dict(signals), diag

    missing_any = False
    guard_blocked_any = False

    def _resolve_successor(**kw: Any) -> tuple[float, str, list[str]]:
        nonlocal missing_any, guard_blocked_any
        sig = kw["sig"]
        if sig.get("learning_intent_governed_apply_allowed") is False:
            guard_blocked_any = True
            u2, src2 = _static_urgency_from_signal(
                sig,
                desired_delta=float(kw["final_target"]) - float(kw["current_pos"]),
            )
            return u2, src2, ["learning_intent_governed_apply_guard_blocked"]
        outputs = _learning_intent_successor_outputs_from_signal(sig)
        urgency_raw = _try_float(outputs.get("local_urgency_before_rebalance_scheduler"))
        extra: list[str] = []
        if urgency_raw is None:
            missing_any = True
            extra.append("missing_learning_intent_successor_urgency")
            u2, src2 = _static_urgency_from_signal(sig, desired_delta=float(kw["final_target"]) - float(kw["current_pos"]))
            return u2, src2, extra
        return _clip01(float(urgency_raw)), "learning_intent_successor_v1", extra

    out_signals, extra = _build_scheduled_output(
        signals={
            str(sym): {**dict(sig), "learning_intent_behavior_source": "learning_intent_successor_v1"}
            for sym, sig in (signals or {}).items()
            if isinstance(sig, dict)
        },
        current_position_by_symbol=dict(current_position_by_symbol or {}),
        apply_req=str(apply_req),
        max_frac=float(max_frac),
        urgency_resolver=_resolve_successor,
    )
    diag["per_symbol"] = dict(extra.get("per_symbol") or {})
    diag["degradation_events"] = list(extra.get("degradation_events") or [])

    if missing_any:
        diag["mode_effective"] = "static_urgency_v1"
        diag["apply_mode_effective"] = "shadow"
        diag["status"] = "degraded"
        diag["reason"] = "fallback_to_static_urgency_v1_missing_learning_intent_successor_fields"
        return dict(signals), diag

    if guard_blocked_any:
        diag["mode_effective"] = "learning_intent_successor_v1"
        diag["apply_mode_effective"] = "shadow"
        diag["status"] = "degraded"
        diag["reason"] = "learning_intent_governed_apply_guard_blocked"
        diag["degradation_events"] = list(diag.get("degradation_events") or []) + [
            "learning_intent_governed_apply_guard_blocked"
        ]
        return dict(signals), diag

    if apply_req == "enforce":
        for sym, row in out_signals.items():
            if not isinstance(row, dict):
                continue
            outputs = _learning_intent_successor_outputs_from_signal(row)
            action_intent = str(outputs.get("local_action_intent_before_h3_team_gate_orders") or "").strip()
            row["local_urgency_before_rebalance_scheduler"] = float(_clip01(_try_float(outputs.get("local_urgency_before_rebalance_scheduler")) or 0.0))
            row["local_urgency_source"] = "learning_intent_successor_v1"
            row["learning_intent_behavior_source"] = "learning_intent_successor_v1"
            if action_intent:
                row["local_action_intent_before_h3_team_gate_orders"] = str(action_intent)
                row["local_action_intent_source"] = "learning_intent_successor_v1"
            for legacy_field in (
                "urgency",
                "urgency_source",
                "trader_local_action_intent",
                "trader_local_action_intent_source",
            ):
                row.pop(legacy_field, None)
            out_signals[str(sym)] = row

    diag["mode_effective"] = "learning_intent_successor_v1"
    diag["apply_mode_effective"] = str(apply_req)
    diag["status"] = "success"
    diag["reason"] = "ok"
    return out_signals, diag


def apply_rebalance_scheduler(
    *,
    as_of_date: str,
    signals: dict[str, dict[str, Any]],
    current_position_by_symbol: dict[str, float],
    mode_requested: str,
    apply_mode_requested: str,
    max_trade_fraction_per_day: float,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """统一调度入口，避免 order_builder 侧维护多套模式分支。"""
    mode_req = str(mode_requested or "off").strip().lower()
    if mode_req == "learning_intent_successor_v1":
        return _apply_rebalance_scheduler_learning_intent_successor_v1(
            as_of_date=str(as_of_date),
            signals=dict(signals or {}),
            current_position_by_symbol=dict(current_position_by_symbol or {}),
            mode_requested=str(mode_req),
            apply_mode_requested=str(apply_mode_requested),
            max_trade_fraction_per_day=float(max_trade_fraction_per_day),
        )
    if mode_req == "learned_urgency_v1":
        return _apply_rebalance_scheduler_learned_urgency_v1(
            as_of_date=str(as_of_date),
            signals=dict(signals or {}),
            current_position_by_symbol=dict(current_position_by_symbol or {}),
            mode_requested=str(mode_req),
            apply_mode_requested=str(apply_mode_requested),
            max_trade_fraction_per_day=float(max_trade_fraction_per_day),
        )
    return _apply_rebalance_scheduler_static_urgency_v1(
        as_of_date=str(as_of_date),
        signals=dict(signals or {}),
        current_position_by_symbol=dict(current_position_by_symbol or {}),
        mode_requested=str(mode_req),
        apply_mode_requested=str(apply_mode_requested),
        max_trade_fraction_per_day=float(max_trade_fraction_per_day),
    )


def build_rebalance_scheduler_intent_adapter_candidate_contract() -> dict[str, Any]:
    """Return the candidate-only contract for a future learning-intent successor."""
    return {
        "contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
        "status": "candidate_contract_not_released",
        "owner_candidate": "rebalance_scheduler_intent_adapter",
        "candidate_role": "pre_downstream_local_intent_adapter_candidate_only",
        "release_allowed_now": False,
        "current_owner_remains": "rl_incumbent_basket_serving_learning_layer",
        "independent_producer_gap_review": {
            "status": "blocked_no_independent_non_rl_producer",
            "candidate_is_independent_producer": False,
            "current_candidate_source": "derived_from_rl_current_intent_fields",
            "release_decision": "do_not_release_successor_until_non_rl_pre_downstream_intent_producer_exists",
            "minimum_to_unblock": [
                "produce_local_intended_target_position_without_trader_intended_target_position",
                "produce_local_urgency_without_urgency",
                "produce_local_action_intent_without_trader_local_action_intent_or_action_hint",
                "same_change_consumer_migration_for_position_sizing_rebalance_scheduler_training_and_review",
                "reward_observation_action_space_training_label_unchanged",
            ],
        },
        "minimal_independent_producer_source_plan": {
            "status": "shadow_sample_implemented_diagnostics_only_not_released",
            "recommended_source": "canonical_prediction_adapter_learning_fields_hook_v2_shadow_only",
            "source_role": "pre_downstream_local_intent_producer_before_position_sizing_rebalance_h3_team_gate_orders",
            "why_this_source": (
                "reuse_existing_learning_fields_hook_and_training_manifest_path_without_reading_downstream_final_decisions"
            ),
            "allowed_inputs": [
                "training_manifest_path",
                "training_run_id",
                "technical_feature_snapshot",
                "sector_feature_snapshot",
                "portfolio_context_seat_state_snapshot_readonly",
                "pre_rl_prediction_context",
            ],
            "forbidden_inputs": [
                "trader_intended_target_position",
                "urgency",
                "trader_local_action_intent",
                "position_sizing_final_target_position",
                "policy_entry_score",
                "scheduled_target_today",
                "desired_delta_position",
                "orders",
                "positions",
                "h3_final_held_decision",
                "team_gate_final_weight_or_seat_budget",
            ],
            "candidate_outputs": [
                "local_intended_target_position_before_position_sizing",
                "local_urgency_before_rebalance_scheduler",
                "local_action_intent_before_h3_team_gate_orders",
            ],
            "first_consumer_scope": "diagnostics_only_position_sizing_and_rebalance_scheduler_before_any_behavior_use",
            "shadow_sample_builder": "build_learning_intent_independent_producer_shadow_sample",
            "release_allowed_now": False,
        },
        "candidate_may_consume_current_fields": [
            "trader_intended_target_position",
            "urgency",
            "trader_local_action_intent",
        ],
        "candidate_must_not_replace_fields_now": [
            "trader_intended_target_position",
            "urgency",
            "trader_local_action_intent",
        ],
        "allowed_future_output_scope": [
            "local_intended_target_position_before_position_sizing",
            "local_urgency_before_rebalance_scheduler",
            "local_action_intent_before_h3_team_gate_orders",
        ],
        "forbidden_replacement_sources": [
            "position_sizing_final_target_position",
            "policy_entry_score",
            "h3_final_held_decision",
            "team_gate_final_weight_or_seat_budget",
            "orders_or_positions",
            "scheduled_target_today",
            "desired_delta_position",
        ],
        "protected_fields_unchanged_until_separate_signout": [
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
        "required_same_change_consumer_migration": [
            "position_sizing",
            "rebalance_scheduler",
            "independent_producer_shadow_diagnostics_for_position_sizing_and_rebalance_scheduler",
            "policy_entry_context",
            "held_action_evidence",
            "learned_fields_team_summary",
            "held_action_shadow_training_samples",
            "trading_plan_brief_and_review_case_pack",
        ],
        "consumer_migration_plan": {
            "position_sizing": {
                "current_read": "trader_intended_target_position_as_rl_raw_intent_before_final_target",
                "release_required_read": "candidate_local_intended_target_position_before_position_sizing",
                "must_not_read_from": [
                    "position_sizing_final_target_position",
                    "scheduled_target_today",
                    "orders_or_positions",
                ],
                "migration_action_before_release": "replace_raw_intent_source_only_keep_final_target_behavior_separately_signed_out",
            },
            "rebalance_scheduler": {
                "current_read": "trader_intended_target_position_and_urgency_as_upstream_learning_intent",
                "release_required_read": "candidate_local_intended_target_position_and_local_urgency_before_scheduler",
                "must_not_read_from": [
                    "scheduled_target_today",
                    "desired_delta_position",
                    "orders_or_positions",
                ],
                "migration_action_before_release": "replace_learning_intent_source_only_keep_scheduled_target_behavior_separately_signed_out",
            },
            "policy_entry_context": {
                "current_read": "policy_entry_score_is_entry_context_not_learning_intent_successor",
                "release_required_read": "candidate_local_action_intent_before_policy_entry_context",
                "must_not_read_from": [
                    "policy_entry_score",
                    "team_gate_final_weight_or_seat_budget",
                ],
                "migration_action_before_release": "record_candidate_intent_context_without_using_policy_score_as_replacement",
            },
            "held_action_evidence": {
                "current_read": "trader_local_action_intent_and_intended_target_as_held_context",
                "release_required_read": "candidate_local_action_intent_before_h3_final_held_decision",
                "must_not_read_from": [
                    "h3_final_held_decision",
                    "team_gate_final_weight_or_seat_budget",
                ],
                "migration_action_before_release": "replace_held_context_source_only_keep_h3_final_decision_downstream",
            },
            "learned_fields_team_summary": {
                "current_read": "counts_learning_fields_emitted_by_rl_signal_rows",
                "release_required_read": "counts_candidate_learning_intent_fields_without_changing_team_weights",
                "must_not_read_from": [
                    "formal_team_weight",
                    "orders_or_positions",
                ],
                "migration_action_before_release": "update_readonly_counts_only_no_team_gate_weight_change",
            },
            "held_action_shadow_training_samples": {
                "current_read": "rl_learning_intent_fields_as_training_context_not_label_rewrite",
                "release_required_read": "candidate_learning_intent_fields_as_context_with_same_labels",
                "must_not_read_from": [
                    "h3_final_held_decision",
                    "orders_or_positions",
                    "scheduled_target_today",
                ],
                "migration_action_before_release": "replace_context_source_only_reward_observation_action_space_training_label_unchanged",
            },
            "trading_plan_brief_and_review_case_pack": {
                "current_read": "shows_rl_intent_vs_downstream_final_decisions_for_review",
                "release_required_read": "shows_candidate_intent_vs_downstream_final_decisions_for_review",
                "must_not_read_from": [
                    "orders_or_positions",
                    "position_sizing_final_target_position",
                    "team_gate_final_weight_or_seat_budget",
                ],
                "migration_action_before_release": "rename_review_source_only_keep_old_fields_until_all_formal_consumers_migrated",
            },
        },
        "safe_action_now": "keep_rl_outputs_do_not_delete_or_rename",
    }


def build_rebalance_scheduler_intent_adapter_candidate_readonly_sample(
    *,
    signal: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build a readonly sample for the candidate learning-intent adapter."""
    row = signal if isinstance(signal, dict) else {}
    local_target = _try_float(
        row.get("local_intended_target_position_before_position_sizing", row.get("trader_intended_target_position"))
    )
    local_urgency = _try_float(row.get("local_urgency_before_rebalance_scheduler", row.get("urgency")))
    local_action_intent = row.get("local_action_intent_before_h3_team_gate_orders", row.get("trader_local_action_intent"))
    if local_action_intent is None:
        local_action_intent = row.get("action_hint")
    sample = {
        "status": "readonly_candidate_sample_not_released",
        "contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
        "release_allowed_now": False,
        "current_owner_remains": "rl_incumbent_basket_serving_learning_layer",
        "candidate_outputs": {
            "local_intended_target_position_before_position_sizing": (
                float(local_target) if local_target is not None else None
            ),
            "local_urgency_before_rebalance_scheduler": (
                float(local_urgency) if local_urgency is not None else None
            ),
            "local_action_intent_before_h3_team_gate_orders": (
                str(local_action_intent) if local_action_intent is not None else None
            ),
        },
        "source_fields_used": [
            key
            for key in [
                "local_intended_target_position_before_position_sizing"
                if row.get("local_intended_target_position_before_position_sizing") is not None
                else "trader_intended_target_position",
                "local_urgency_before_rebalance_scheduler"
                if row.get("local_urgency_before_rebalance_scheduler") is not None
                else "urgency",
                "local_action_intent_before_h3_team_gate_orders"
                if row.get("local_action_intent_before_h3_team_gate_orders") is not None
                else ("trader_local_action_intent" if row.get("trader_local_action_intent") is not None else "action_hint"),
            ]
            if key in row
        ],
        "forbidden_sources_not_used": [
            "position_sizing_final_target_position",
            "policy_entry_score",
            "h3_final_held_decision",
            "team_gate_final_weight_or_seat_budget",
            "orders_or_positions",
            "scheduled_target_today",
            "desired_delta_position",
        ],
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
        "safe_action_now": "keep_rl_outputs_do_not_delete_or_rename",
    }
    missing = [
        name
        for name, value in sample["candidate_outputs"].items()
        if value is None
    ]
    sample["missing_candidate_output_fields"] = list(missing)
    sample["candidate_sample_complete"] = not missing
    return sample


def build_learning_intent_independent_producer_shadow_sample(
    *,
    source: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build a shadow-only local-intent sample without reading current RL intent fields."""
    src = source if isinstance(source, dict) else {}
    forbidden_present = [
        key
        for key in [
            "trader_intended_target_position",
            "urgency",
            "trader_local_action_intent",
            "position_sizing_final_target_position",
            "policy_entry_score",
            "scheduled_target_today",
            "desired_delta_position",
            "orders",
            "positions",
            "h3_final_held_decision",
            "team_gate_final_weight_or_seat_budget",
        ]
        if key in src
    ]
    local_target = _lookup_nested_float(
        src,
        [
            ("pre_rl_prediction_context", "local_intended_target_position_before_position_sizing"),
            ("pre_rl_prediction_context", "model_target_position"),
            ("pre_rl_prediction_context", "target_position_candidate"),
        ],
    )
    local_urgency = _lookup_nested_float(
        src,
        [
            ("pre_rl_prediction_context", "local_urgency_before_rebalance_scheduler"),
            ("pre_rl_prediction_context", "urgency_candidate"),
            ("technical_feature_snapshot", "trend_strength_0_1"),
        ],
    )
    current_position = _lookup_nested_float(
        src,
        [
            ("portfolio_context_seat_state_snapshot_readonly", "current_position"),
            ("portfolio_context_seat_state_snapshot_readonly", "current_position_ratio"),
        ],
    )
    trader_style, trader_style_source, trader_style_profile = _resolve_learning_intent_trader_style(src)
    styled_local_target, styled_local_urgency = _apply_learning_intent_trader_style(
        local_target=local_target,
        local_urgency=local_urgency,
        profile=trader_style_profile,
    )
    if styled_local_target is not None and current_position is not None:
        if float(styled_local_target) <= 0.0 and float(current_position) > 0.0:
            local_action_intent = "exit"
        elif float(styled_local_target) > float(current_position) + 1e-9:
            local_action_intent = "increase"
        elif float(styled_local_target) < float(current_position) - 1e-9:
            local_action_intent = "reduce"
        else:
            local_action_intent = "keep"
    else:
        local_action_intent = str(
            ((src.get("pre_rl_prediction_context") or {}).get("local_action_intent_before_h3_team_gate_orders"))
            or ""
        ).strip() or None

    allowed_sources_used = [
        key
        for key in [
            "training_manifest_path",
            "training_run_id",
            "technical_feature_snapshot",
            "sector_feature_snapshot",
            "portfolio_context_seat_state_snapshot_readonly",
            "pre_rl_prediction_context",
            "owner_trader",
            "seat_id",
            "trader_type",
        ]
        if key in src
    ]
    sample = {
        "status": "independent_producer_shadow_sample_not_released",
        "contract_id": "learning_intent_independent_producer_shadow_v1",
        "producer_candidate": "canonical_prediction_adapter_learning_fields_hook_v2_shadow_only",
        "release_allowed_now": False,
        "used_for_behavior": False,
        "candidate_outputs": {
            "local_intended_target_position_before_position_sizing": (
                float(max(0.0, min(1.0, styled_local_target))) if styled_local_target is not None else None
            ),
            "local_urgency_before_rebalance_scheduler": (
                float(max(0.0, min(1.0, styled_local_urgency))) if styled_local_urgency is not None else None
            ),
            "local_action_intent_before_h3_team_gate_orders": local_action_intent,
        },
        "trader_style_profile": (
            {
                "trader_type": trader_style,
                "target_scale": float(trader_style_profile.get("target_scale", 1.0)),
                "urgency_scale": float(trader_style_profile.get("urgency_scale", 1.0)),
                "target_cap": float(trader_style_profile.get("target_cap", 1.0)),
            }
            if trader_style_profile
            else None
        ),
        "trader_style_profile_source": trader_style_source,
        "trader_style_profile_applied": bool(trader_style_profile),
        "allowed_sources_used": allowed_sources_used,
        "forbidden_sources_present": forbidden_present,
        "forbidden_sources_used": [],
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
        "safe_action_now": "keep_rl_outputs_do_not_delete_or_rename",
    }
    missing = [
        name
        for name, value in sample["candidate_outputs"].items()
        if value is None
    ]
    sample["missing_candidate_output_fields"] = list(missing)
    sample["candidate_sample_complete"] = not missing and not forbidden_present
    return sample


__all__ = [
    "apply_rebalance_scheduler",
    "_apply_rebalance_scheduler_static_urgency_v1",
    "_apply_rebalance_scheduler_learned_urgency_v1",
    "_apply_rebalance_scheduler_learning_intent_successor_v1",
    "build_rebalance_scheduler_intent_adapter_candidate_contract",
    "build_rebalance_scheduler_intent_adapter_candidate_readonly_sample",
    "build_learning_intent_independent_producer_shadow_sample",
]
