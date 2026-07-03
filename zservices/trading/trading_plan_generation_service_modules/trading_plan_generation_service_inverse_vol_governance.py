# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_inverse_vol_governance.py
# 文件: trading_plan_generation_service_inverse_vol_governance.py
# 职责: trading_plan_generation_service 的 inverse-vol 治理（governed artifacts 专用）实现。
#
# 设计要点:
# - 主文件 `zservices.trading.trading_plan_generation_service` 保留同名 thin wrapper，
#   以稳定 import/monkeypatch surface（tests 大量 monkeypatch 该模块内符号）。
# - 本模块只承载实现，不作为对外入口。

from __future__ import annotations

from typing import Any, Protocol, cast


class _InverseVolConfigLike(Protocol):
    @property
    def max_position_size(self) -> float: ...

    @property
    def target_gross_exposure(self) -> float: ...


def _dict_or_empty(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return dict(cast(dict[str, Any], value))


def _float_or_none(value: object) -> float | None:
    try:
        if value is None or value == "":
            return None
        if isinstance(value, (int, float, str, bytes, bytearray)):
            return float(value)
        float_method = getattr(value, "__float__", None)
        if callable(float_method):
            return float(float_method())
        index_method = getattr(value, "__index__", None)
        if callable(index_method):
            return float(index_method())
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def _int_or_none(value: object) -> int | None:
    try:
        if value is None or value == "":
            return None
        if isinstance(value, (int, float, str, bytes, bytearray)):
            return int(value)
        index_method = getattr(value, "__index__", None)
        if callable(index_method):
            return int(index_method())
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def _apply_inverse_vol_governance_to_signals(
    *,
    signals: dict[str, dict[str, Any]],
    vol_evidence: dict[str, Any],
    cfg: _InverseVolConfigLike,
    cap: float,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Apply a deterministic inverse-vol sizing governance to signals (governed artifacts only).

    This must NOT affect canonical output by itself; caller should only use it for governed artifacts.
    """
    try:
        max_pos_after_cap = float(cfg.max_position_size) * float(cap)
    except (TypeError, ValueError, OverflowError):
        max_pos_after_cap = float(cfg.max_position_size)
    try:
        target_exposure_after_cap = float(cfg.target_gross_exposure) * float(cap)
    except (TypeError, ValueError, OverflowError):
        target_exposure_after_cap = float(cfg.target_gross_exposure)

    diag: dict[str, Any] = {
        "status": "skipped",
        "method": "inverse_vol_preserve_total_exposure",
        "cap_factor": float(cap),
        "constraints": {
            "max_position_size": float(cfg.max_position_size),
            "max_position_size_after_cap": float(max_pos_after_cap),
            "target_gross_exposure": float(cfg.target_gross_exposure),
            "target_gross_exposure_after_cap": float(target_exposure_after_cap),
            "no_amplify_above_baseline_after_cap": True,
        },
        "inputs": {
            "signal_symbol_count": int(len(signals or {})),
            "vol_evidence_status": str((vol_evidence or {}).get("status") or ""),
            "vol_evidence_lookback_days": (vol_evidence or {}).get("lookback_days"),
        },
        "annualization": {},
        "original_target_position_by_symbol": {},
        "baseline_target_position_by_symbol": {},
        "final_target_position_by_symbol": {},
        "volatility_by_symbol": {},
        "daily_volatility_by_symbol": {},
        "return_obs_by_symbol": {},
        "max_date_by_symbol": {},
        "weights_by_symbol": {},
        "raw_inverse_vol_score_by_symbol": {},
        "missing_vol_symbols": [],
    }
    if not signals:
        diag["reason"] = "no_signals"
        return {}, diag

    try:
        vols = _dict_or_empty(_dict_or_empty(vol_evidence).get("annualized_volatility_by_symbol"))
    except (TypeError, ValueError):
        vols = {}

    try:
        daily_vols = _dict_or_empty(_dict_or_empty(vol_evidence).get("daily_volatility_by_symbol"))
    except (TypeError, ValueError):
        daily_vols = {}
    try:
        obs = _dict_or_empty(_dict_or_empty(vol_evidence).get("return_obs_by_symbol"))
    except (TypeError, ValueError):
        obs = {}
    try:
        max_dt = _dict_or_empty(_dict_or_empty(vol_evidence).get("max_date_by_symbol"))
    except (TypeError, ValueError):
        max_dt = {}
    try:
        diag["annualization"] = _dict_or_empty(_dict_or_empty(vol_evidence).get("annualization"))
    except (TypeError, ValueError):
        diag["annualization"] = {}

    # Step 1: baseline scaling by cap + per-symbol max cap (existing behavior).
    max_pos = float(max_pos_after_cap)
    baseline: dict[str, float] = {}
    for sym, sig in (signals or {}).items():
        try:
            tp = float((sig or {}).get("target_position") or 0.0)
        except (AttributeError, TypeError, ValueError, OverflowError):
            tp = 0.0
        tp2 = min(float(max_pos), max(0.0, float(tp) * float(cap)))
        if tp2 <= 0.0:
            continue
        baseline[str(sym)] = float(tp2)
        try:
            orig = diag.get("original_target_position_by_symbol")
            if isinstance(orig, dict):
                orig[str(sym)] = float(tp)
        except (TypeError, ValueError, OverflowError):
            pass

    if not baseline:
        diag["reason"] = "no_baseline_signals_after_cap"
        return {}, diag

    diag["baseline_target_position_by_symbol"] = dict(baseline)
    diag["symbol_count_before"] = int(len(baseline))
    try:
        diag["volatility_by_symbol"] = {
            s: vol for s in baseline if (vol := _float_or_none(vols.get(s))) is not None
        }
    except (TypeError, ValueError, OverflowError):
        diag["volatility_by_symbol"] = {}
    try:
        diag["daily_volatility_by_symbol"] = {
            s: vol for s in baseline if (vol := _float_or_none(daily_vols.get(s))) is not None
        }
    except (TypeError, ValueError, OverflowError):
        diag["daily_volatility_by_symbol"] = {}
    try:
        diag["return_obs_by_symbol"] = {
            s: value for s in baseline if (value := _int_or_none(obs.get(s))) is not None
        }
    except (TypeError, ValueError, OverflowError):
        diag["return_obs_by_symbol"] = {}
    try:
        diag["max_date_by_symbol"] = {s: str(max_dt.get(s)) for s in baseline if s in max_dt}
    except (TypeError, ValueError):
        diag["max_date_by_symbol"] = {}

    total_base = float(sum(baseline.values()))
    budget = min(float(target_exposure_after_cap), float(total_base))
    diag["total_exposure_before"] = float(total_base)
    diag["budget"] = float(budget)

    # Step 2: inverse-vol weights. Missing volatility evidence blocks governed artifacts
    # instead of synthesizing equal-weight business results.
    raw_scores: dict[str, float] = {}
    missing_vol: list[str] = []
    for sym, tp2 in baseline.items():
        v = None
        try:
            v = _float_or_none(vols.get(sym))
        except (TypeError, ValueError, OverflowError):
            v = None
        if v is None or not (v > 0.0):
            missing_vol.append(sym)
            continue
        raw_scores[sym] = float(tp2) / float(v)

    diag["missing_vol_symbols"] = list(missing_vol)
    diag["raw_inverse_vol_score_by_symbol"] = dict(raw_scores)
    if missing_vol:
        diag["status"] = "blocked"
        diag["reason"] = "inverse_vol_evidence_missing_no_synthetic_weights"
        diag["vol_mode"] = "blocked_missing_volatility"
        diag["weights_by_symbol"] = {}
        diag["final_target_position_by_symbol"] = {}
        diag["total_exposure_after"] = 0.0
        diag["symbol_count_after"] = 0
        return {}, diag

    weights: dict[str, float] = {}
    if raw_scores and sum(raw_scores.values()) > 0:
        s = float(sum(raw_scores.values()))
        for sym, r in raw_scores.items():
            weights[sym] = float(r) / s
        diag["vol_mode"] = "inverse_vol"
    else:
        diag["status"] = "blocked"
        diag["reason"] = "inverse_vol_evidence_missing_no_synthetic_weights"
        diag["vol_mode"] = "blocked_missing_volatility"
        diag["weights_by_symbol"] = {}
        diag["final_target_position_by_symbol"] = {}
        diag["total_exposure_after"] = 0.0
        diag["symbol_count_after"] = 0
        return {}, diag

    diag["weights_by_symbol"] = dict(weights)

    # Step 3: allocate budget and enforce per-symbol caps with redistribution.
    remaining = float(budget)
    remaining_syms = set(baseline.keys())
    final_tp: dict[str, float] = {}

    # Iterate until no cap violations or no remaining symbols.
    iterations = 0
    for _ in range(10):
        iterations += 1
        if not remaining_syms or remaining <= 0.0:
            break
        wsum = float(sum(weights.get(s, 0.0) for s in remaining_syms))
        if wsum <= 0.0:
            # fallback equal split for remaining
            wsum = float(len(remaining_syms))
            for symbol in remaining_syms:
                weights[symbol] = 1.0 / float(len(remaining_syms))
        capped_this_round: list[str] = []
        for sym in list(remaining_syms):
            w = float(weights.get(sym, 0.0) or 0.0)
            if w <= 0.0:
                continue
            alloc = remaining * (w / wsum)
            alloc = min(float(max_pos), float(alloc))
            # Do not exceed baseline preference after cap (avoid amplifying beyond baseline).
            alloc = min(float(alloc), float(baseline.get(sym, 0.0)))
            final_tp[sym] = float(alloc)
            if float(alloc) >= float(max_pos) - 1e-12 or float(alloc) >= float(baseline.get(sym, 0.0)) - 1e-12:
                capped_this_round.append(sym)

        used = float(sum(final_tp.get(s, 0.0) for s in remaining_syms))
        if used <= 0.0:
            break
        remaining = float(budget) - float(sum(final_tp.values()))
        if not capped_this_round:
            break
        for sym in capped_this_round:
            remaining_syms.discard(sym)

    diag["iterations"] = int(iterations)

    # Build signals dict with evidence fields.
    out_signals: dict[str, dict[str, Any]] = {}
    for sym, tp2 in final_tp.items():
        base = dict((signals or {}).get(sym) or {})
        base["original_target_position"] = float((signals or {}).get(sym, {}).get("target_position", 0.0) or 0.0)
        base["target_position"] = float(tp2)
        base["position_sizing_governed"] = True
        base["position_sizing_method"] = str(diag.get("vol_mode") or "unknown")
        out_signals[str(sym)] = base

    diag["status"] = "success"
    diag["final_target_position_by_symbol"] = dict(final_tp)
    diag["total_exposure_after"] = float(sum(float(v) for v in final_tp.values()))
    diag["symbol_count_after"] = int(len(out_signals))
    return out_signals, diag
