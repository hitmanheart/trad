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

        trader_intended_target_position = _try_float(sig.get("trader_intended_target_position"))
        intended_delta_position = (
            float(trader_intended_target_position) - float(current_pos)
            if trader_intended_target_position is not None
            else None
        )
        target_position_source = (
            "learned_trader_intent" if trader_intended_target_position is not None else "upstream_final_target_position_fallback"
        )

        per_symbol[s] = {
            "current_position": float(current_pos),
            "trader_intended_target_position": float(trader_intended_target_position)
            if trader_intended_target_position is not None
            else None,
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


__all__ = [
    "apply_rebalance_scheduler",
    "_apply_rebalance_scheduler_static_urgency_v1",
    "_apply_rebalance_scheduler_learned_urgency_v1",
]
