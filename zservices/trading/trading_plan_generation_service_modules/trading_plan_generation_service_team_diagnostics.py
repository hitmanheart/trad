# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_diagnostics.py
# 文件: trading_plan_generation_service_team_diagnostics.py
# 职责: team signals 的诊断指标（facts-only）实现下沉。

from __future__ import annotations

from collections.abc import Callable
from typing import Any

_RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


def _build_team_account_exposure_error_diagnostic(exc: object) -> dict[str, Any]:
    return {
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


def _build_team_seat_budget_error_diagnostic(exc: object) -> dict[str, Any]:
    return {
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


def _build_market_env_error_diagnostics(*, exc: object, as_of_date: str) -> dict[str, dict[str, Any]]:
    return {
        "market_env": {
            "status": "skipped",
            "reason": f"market_env_evidence_error: {exc}",
            "as_of_date": str(as_of_date),
        },
        "market_env_trader_suggestion": {
            "status": "skipped",
            "reason": f"market_env_trader_suggestion_error: {exc}",
            "as_of_date": str(as_of_date),
        },
        "risk_recommendations": {
            "status": "skipped",
            "reason": f"risk_recommendations_error: {exc}",
            "as_of_date": str(as_of_date),
        },
    }


def _build_data_freshness_error_diagnostic(
    *,
    exc: object,
    as_of_date: str,
    symbol_count: int,
) -> dict[str, Any]:
    return {
        "status": "skipped",
        "reason": f"data_freshness_error: {exc}",
        "as_of_date": str(as_of_date),
        "symbol_count": int(symbol_count),
    }


def _build_data_freshness_symbols_source(
    *,
    order_symbols: list[str],
    signals: object,
    shares_by_symbol: object,
    symbols_for_orders: object,
    fresh_symbols: list[str],
) -> dict[str, int]:
    return {
        "orders": int(len(order_symbols)),
        "signals": int(len(list((signals or {}).keys()))),
        "holdings": int(len(list((shares_by_symbol or {}).keys()))),
        "candidates": int(len(list(symbols_for_orders or []))),
        "total_deduped": int(len(fresh_symbols)),
    }


def _build_position_sizing_preview_error_diagnostic(*, exc: object, as_of_date: str) -> dict[str, Any]:
    return {
        "status": "skipped",
        "reason": f"position_sizing_preview_error: {exc}",
        "as_of_date": str(as_of_date),
    }


def _attach_trade_gate_diagnostic(
    *,
    plan_diagnostics: object,
    trade_gate: object,
) -> object:
    if trade_gate is not None and plan_diagnostics is not None:
        out = dict(plan_diagnostics)
        out["trade_gate"] = dict(trade_gate)
        return out
    return plan_diagnostics


def _ensure_plan_diagnostics_dict(plan_diagnostics: dict[str, Any] | None) -> dict[str, Any]:
    return plan_diagnostics if isinstance(plan_diagnostics, dict) else {}


def _attach_apply_mode_diagnostics(
    *,
    plan_diagnostics: dict[str, Any] | None,
    bucket: str,
    diag: dict[str, Any] | None,
    degradation_prefix: str,
    active_source_path: str | None = None,
) -> dict[str, Any]:
    out = _ensure_plan_diagnostics_dict(plan_diagnostics)
    out[bucket] = dict(diag or {})
    if active_source_path:
        out[f"{bucket}_active_source"] = {
            "status": "success",
            "path": str(active_source_path),
        }
    try:
        req = str((diag or {}).get("apply_mode_requested") or "")
        eff = str((diag or {}).get("apply_mode_effective") or "")
        if req == "enforce" and eff != "enforce":
            out.setdefault("degradation_events", [])
            if isinstance(out.get("degradation_events"), list):
                out["degradation_events"].append(
                    f"{degradation_prefix}:{(diag or {}).get('reason') or 'degraded'}"
                )
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        pass
    return out


def _build_risk_recommendations_diagnostic(
    *,
    risk_hard_limits: object,
    market_env_cap_factor: float,
) -> dict[str, Any]:
    rh = risk_hard_limits if isinstance(risk_hard_limits, dict) else None
    ev = (rh or {}).get("evidence") if isinstance((rh or {}).get("evidence"), dict) else {}
    th = ev.get("thresholds") if isinstance(ev.get("thresholds"), dict) else {}

    base_thresholds = dict(th) if th else {}
    base_src = "risk_hard_limits" if th else "missing"
    base_max_pos = float(base_thresholds.get("max_position_size", 0.0) or 0.0)
    eff_max_pos = float(base_max_pos) * float(market_env_cap_factor)

    return {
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


def _build_executable_orders_diagnostic(
    *,
    exec_diag: object,
    build_executable_orders_summary: Callable[..., Any],
) -> dict[str, Any]:
    try:
        eo = dict(exec_diag or {})
        # Keep a stable summary bucket even when conversion is skipped/error.
        # This is facts-only and MUST NOT affect behavior.
        if isinstance(eo, dict) and "summary" not in eo:
            try:
                eo["summary"] = build_executable_orders_summary(eo)
            except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
                pass
        return eo
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        return {"status": "skipped", "reason": "exec_diag_error"}


def _attach_base_plan_diagnostics(
    *,
    plan_diagnostics: dict[str, Any] | None,
    snapshot_universe_exclusions: object,
    portfolio_diag: object,
    risk_hard_limits: object,
    exec_diag: object,
    attach_snapshot_universe_exclusions_to_plan_diagnostics: Callable[..., Any],
    build_executable_orders_summary: Callable[..., Any],
) -> dict[str, Any]:
    out = dict(plan_diagnostics or {}) if isinstance(plan_diagnostics, dict) else {}
    out = attach_snapshot_universe_exclusions_to_plan_diagnostics(
        plan_diagnostics=dict(out),
        snapshot_universe_exclusions=(
            dict(snapshot_universe_exclusions) if isinstance(snapshot_universe_exclusions, dict) else None
        ),
    )
    out = dict(out or {}) if isinstance(out, dict) else {}
    if isinstance(portfolio_diag, dict) and "portfolio" not in out:
        out["portfolio"] = dict(portfolio_diag)
    if isinstance(risk_hard_limits, dict):
        evidence = risk_hard_limits.get("evidence") if isinstance(risk_hard_limits.get("evidence"), dict) else {}
        reentry_diag = evidence.get("reentry_governance") if isinstance(evidence.get("reentry_governance"), dict) else None
        if isinstance(reentry_diag, dict):
            out["risk_reentry_governance"] = dict(reentry_diag)
    out["executable_orders"] = _build_executable_orders_diagnostic(
        exec_diag=exec_diag,
        build_executable_orders_summary=build_executable_orders_summary,
    )
    return out


def _attach_held_action_summary_diagnostics(
    *,
    plan_diagnostics: object,
    held_action_same_direction_assist_summary: object,
    held_action_h3_formal_owner_handoff_summary: object,
) -> None:
    if isinstance(plan_diagnostics, dict):
        plan_diagnostics["held_action_same_direction_assist"] = dict(held_action_same_direction_assist_summary)
        plan_diagnostics["held_action_h3_formal_owner_handoff"] = dict(
            held_action_h3_formal_owner_handoff_summary
        )


def _attach_seat_ownership_summary_diagnostic(
    *,
    plan_diagnostics: object,
    signals_list: list[dict[str, Any]],
    build_seat_ownership_summary_from_signals_list: Callable[..., Any],
) -> None:
    if isinstance(plan_diagnostics, dict) and "seat_ownership_summary" not in plan_diagnostics:
        seat_summary = build_seat_ownership_summary_from_signals_list(signals_list)
        if isinstance(seat_summary, dict) and seat_summary:
            plan_diagnostics["seat_ownership_summary"] = dict(seat_summary)


def _surface_rebalance_scheduler_diagnostics(
    *,
    plan_diagnostics: dict[str, Any] | None,
    exec_diag: dict[str, Any] | None,
) -> dict[str, Any]:
    out = dict(plan_diagnostics or {}) if isinstance(plan_diagnostics, dict) else {}
    try:
        rs = (exec_diag or {}).get("rebalance_scheduler") if isinstance(exec_diag, dict) else None
        if isinstance(rs, dict):
            out["rebalance_scheduler"] = dict(rs)
            req = str(rs.get("apply_mode_requested") or "")
            eff = str(rs.get("apply_mode_effective") or "")
            if req == "enforce" and eff != "enforce":
                out.setdefault("degradation_events", [])
                if isinstance(out.get("degradation_events"), list):
                    out["degradation_events"].append(
                        f"rebalance_scheduler:{rs.get('reason') or 'degraded'}"
                    )
    except _RECOVERABLE_FACTS_ONLY_DIAGNOSTIC_EXCEPTIONS:
        pass
    return out


def _attach_mainline_execution_diagnostics(
    *,
    plan_diagnostics: dict[str, Any] | None,
    seat_state_snapshot: dict[str, Any] | None,
    enable_rebalance: bool,
) -> dict[str, Any]:
    out = dict(plan_diagnostics or {}) if isinstance(plan_diagnostics, dict) else {}
    seats = seat_state_snapshot.get("seats") if isinstance(seat_state_snapshot, dict) else {}
    seat_count = len(seats) if isinstance(seats, dict) else 0
    behavior_layers = [
        "team_gate",
        "trading_policy",
        "position_sizing",
        "exit_policy",
        "order_builder_seat_budget_constraint",
    ]
    if enable_rebalance:
        behavior_layers.append("rebalance_scheduler")
    out["mainline_behavior_pipeline"] = {
        "status": "active",
        "formal_plan_context": "default_team_canonical",
        "order_affecting_layers": behavior_layers,
        "seat_state_snapshot_consumed": bool(isinstance(seat_state_snapshot, dict)),
        "rebalance_scheduler_enabled": bool(enable_rebalance),
    }
    out["execution_constraint_layer"] = {
        "status": "active" if seat_count > 0 else "missing",
        "consumer": "order_builder",
        "constraint_input": "seat_state_snapshot" if seat_count > 0 else "missing",
        "seat_count": int(seat_count),
        "team_seat_budget_semantics": (
            "facts_only_snapshot_until_order_builder_consumes_seat_state_snapshot_then_execution_constraint_input"
        ),
    }
    return out


def _compute_team_signal_homogeneity(
    *,
    per_trader_signals: dict[str, dict[str, dict[str, Any]]],
    ranked: list[tuple[str, float, int, float]],
    chosen: list[str],
) -> dict[str, Any]:
    """Compute lightweight homogeneity metrics for team signals (facts-only).

    Design:
    - Use *final per-trader buy signals* (already capped) to keep it cheap and directly
      relevant to today's plan.
    - Diagnostics-only; MUST NOT affect trading decisions.
    """
    traders = sorted(str(k) for k in per_trader_signals.keys())
    sym_sets: dict[str, set[str]] = {
        str(tr): {str(s) for s in (per_trader_signals.get(tr) or {}).keys() if str(s)}
        for tr in traders
    }

    pairs: list[dict[str, Any]] = []
    j_vals: list[float] = []
    max_pair: dict[str, Any] | None = None
    for i, a in enumerate(traders):
        for b in traders[i + 1 :]:
            sa = sym_sets.get(a) or set()
            sb = sym_sets.get(b) or set()
            inter = len(sa & sb)
            uni = len(sa | sb)
            j = float(inter) / float(uni) if uni > 0 else None
            row = {
                "a": str(a),
                "b": str(b),
                "intersection": int(inter),
                "union": int(uni),
                "jaccard": float(j) if j is not None else None,
            }
            pairs.append(row)
            if j is not None:
                j_vals.append(float(j))
                if max_pair is None or float(j) > float(max_pair.get("jaccard") or 0.0):
                    max_pair = dict(row)

    # Consensus stats from ranked list (how many traders agree on each candidate).
    chosen_set = {str(s) for s in chosen if str(s)}
    consensus: list[int] = []
    if ranked:
        for sym, _mx, cnt, _sm in ranked:
            if chosen_set and str(sym) not in chosen_set:
                continue
            consensus.append(int(cnt))

    return {
        "facts_only": True,
        "trader_count": int(len(traders)),
        "symbol_count_by_trader": {tr: int(len(sym_sets.get(tr) or set())) for tr in traders},
        "pairwise_jaccard": pairs,
        "avg_pairwise_jaccard": float(sum(j_vals) / len(j_vals)) if j_vals else None,
        "max_pairwise_jaccard": max_pair,
        "consensus_count_stats": {
            "scope": "chosen" if chosen_set else "ranked",
            "count": int(len(consensus)),
            "min": int(min(consensus)) if consensus else None,
            "max": int(max(consensus)) if consensus else None,
            "avg": float(sum(consensus) / len(consensus)) if consensus else None,
        },
    }


def _compute_team_contribution_summary(
    *,
    contribs: dict[str, list[tuple[str, float, float]]],
    chosen: list[str],
    weights_by_trader: dict[str, float],
) -> dict[str, Any]:
    """Summarize which trader contributes how much to today's chosen symbols (facts-only)."""
    chosen_set = {str(s) for s in chosen if str(s)}
    if not chosen_set:
        return {"facts_only": True, "reason": "no_chosen_symbols"}

    score_by_trader: dict[str, float] = {}
    symbols_by_trader: dict[str, set[str]] = {}
    total = 0.0
    for sym in sorted(chosen_set):
        for tr, rs, tw in (contribs.get(sym) or []):
            try:
                sc = float(max(0.0, float(rs))) * float(max(0.0, float(tw)))
            except (TypeError, ValueError, OverflowError):
                continue
            if sc <= 0.0:
                continue
            t = str(tr)
            score_by_trader[t] = float(score_by_trader.get(t, 0.0) + sc)
            symbols_by_trader.setdefault(t, set()).add(str(sym))
            total += float(sc)

    rows: list[dict[str, Any]] = []
    for tr in sorted({str(k) for k in weights_by_trader.keys()} | {str(k) for k in score_by_trader.keys()}):
        sc = float(score_by_trader.get(tr, 0.0))
        pct = float(sc) / float(total) if total > 0 else 0.0
        rows.append(
            {
                "trader": str(tr),
                "weight_used": float(weights_by_trader.get(tr, 0.0) or 0.0),
                "contribution_score": float(sc),
                "contribution_pct": float(pct),
                "symbol_count": int(len(symbols_by_trader.get(tr) or set())),
            }
        )
    rows.sort(
        key=lambda x: (float(x.get("contribution_pct") or 0.0), float(x.get("contribution_score") or 0.0)),
        reverse=True,
    )
    return {
        "facts_only": True,
        "scope": "chosen_symbols",
        "chosen_symbol_count": int(len(chosen_set)),
        "method": "sum(raw_strength*trader_weight) over chosen symbols, then normalize",
        "total_weighted_score": float(total),
        "by_trader": rows,
    }
