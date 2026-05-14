"""
文件路径：zservices/trading/trading_policy_service.py
文件名：trading_policy_service.py
主要功能/职责：TradingPolicy（赚钱语义基线）——将“现金比例/最大换手/入场阈值/止盈分批卖”等约束统一为可回放、可审计的 policy，
并输出 facts-only 证据到 trading_plan.diagnostics.trading_policy（默认仅对 default/team plan 生效）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from zservices.trading.market_env_behavior_gate import evaluate_market_env_behavior_gate

SSOT_POLICY_CONFIG_PATH = Path("config/system/trading_policy_config.json")


def _safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except Exception:
        return float(default)


def _safe_str(value: Any, default: str = "") -> str:
    if value is None:
        return default
    try:
        s = str(value)
    except Exception:
        return default
    s = s.strip()
    return s if s else default


def _pick_score(meta: dict[str, Any] | None) -> float:
    """Pick a deterministic, comparable score from signal metadata."""
    m = meta or {}
    # Contract: `policy_entry_score` is the canonical score for TradingPolicy entry threshold
    # (expected to be comparable across signals, typically in [0, 1]).
    for k in ("policy_entry_score", "team_score", "score", "selection_score", "signal_strength", "confidence"):
        if k in m:
            v = _safe_float(m.get(k), 0.0)
            return float(max(0.0, v))
    return 0.0


def _default_policy_config() -> dict[str, Any]:
    """In-code fallback (must remain deterministic)."""
    return {
        "schema_version": 1,
        "policy_version": "tp_policy_v1",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {
                "target_cash_ratio": 0.10,
                "max_daily_turnover_buy": 0.20,
                "max_daily_turnover_sell": 0.25,
                "entry_delta_score": 0.05,
            },
            "medium": {
                "target_cash_ratio": 0.20,
                "max_daily_turnover_buy": 0.15,
                "max_daily_turnover_sell": 0.20,
                "entry_delta_score": 0.07,
            },
            "high": {
                "target_cash_ratio": 0.35,
                "max_daily_turnover_buy": 0.10,
                "max_daily_turnover_sell": 0.15,
                "entry_delta_score": 0.10,
            },
        },
        "take_profit_ladder": [
            {"profit_pct": 0.15, "sell_fraction": 1.0 / 3.0},
            {"profit_pct": 0.30, "sell_fraction": 0.5},
        ],
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.15,
            "min_cash_buffer_ratio": 0.10,
            "deployment_fraction": 0.50,
            "max_daily_turnover_buy_cap": 0.50,
            "max_daily_turnover_buy_cap_by_risk": {
                "low": 0.50,
                "medium": 0.50,
                "high": 0.20,
            },
            "max_gross_exposure_by_risk": {
                "low": 0.90,
                "medium": 0.80,
                "high": 0.50,
            },
            "reserve_release_extra_gross_exposure_by_risk": {
                "low": 0.05,
                "medium": 0.00,
                "high": 0.00,
            },
            "reserve_release_min_score": 0.90,
            "reserve_release_min_buy_signals": 3,
            "exposure_entry_score_curve_by_risk": {
                "low": [
                    {"from": 0.00, "to": 0.60, "min_score": 0.00},
                    {"from": 0.60, "to": 0.80, "min_score": 0.70},
                    {"from": 0.80, "to": 0.90, "min_score": 0.85},
                    {"from": 0.90, "to": 0.95, "min_score": 0.90},
                ],
                "medium": [
                    {"from": 0.00, "to": 0.40, "min_score": 0.00},
                    {"from": 0.40, "to": 0.60, "min_score": 0.75},
                    {"from": 0.60, "to": 0.80, "min_score": 0.90},
                ],
                "high": [
                    {"from": 0.00, "to": 0.25, "min_score": 0.00},
                    {"from": 0.25, "to": 0.40, "min_score": 0.85},
                    {"from": 0.40, "to": 0.50, "min_score": 0.95},
                ],
            },
        },
    }


def _load_policy_config() -> tuple[dict[str, Any], dict[str, Any]]:
    """Load policy config from SSOT json. Missing file is allowed (fallback defaults)."""
    diag: dict[str, Any] = {
        "status": "skipped",
        "path": str(SSOT_POLICY_CONFIG_PATH).replace("\\", "/"),
    }
    if not SSOT_POLICY_CONFIG_PATH.exists():
        diag["reason"] = "config_missing"
        return _default_policy_config(), diag
    try:
        raw = json.loads(SSOT_POLICY_CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            diag["reason"] = "invalid_json"
            return _default_policy_config(), diag
        diag["status"] = "success"
        return dict(raw), diag
    except Exception as exc:
        diag["reason"] = f"load_error:{exc}"
        return _default_policy_config(), diag


def _infer_risk_level_from_market_regime(
    market_regime_evidence: dict[str, Any] | None,
) -> tuple[str | None, str | None, dict[str, Any]]:
    evidence = market_regime_evidence if isinstance(market_regime_evidence, dict) else {}
    read = (
        dict(evidence.get("position_cap_4_state_read") or {})
        if isinstance(evidence.get("position_cap_4_state_read"), dict)
        else {}
    )
    bucket_4_state = _safe_str(read.get("bucket_4_state")).lower()
    if bucket_4_state not in {"strong", "normal", "short_risk", "extreme_risk"}:
        return None, None, {}
    risk_level = {
        "strong": "low",
        "normal": "low",
        "short_risk": "medium",
        "extreme_risk": "high",
    }.get(bucket_4_state)
    diag = {
        "bucket_4_state": str(bucket_4_state),
        "risk_floor_state": _safe_str(read.get("risk_floor_state")),
        "cap_if_promoted": _safe_float(read.get("cap_if_promoted"), 0.0),
        "reason": _safe_str(read.get("reason")),
        "used_for_behavior": bool(read.get("used_for_behavior")),
        "source": _safe_str(read.get("source"), "position_cap_4_state_read"),
    }
    return risk_level, "market_regime_4state", diag


def _infer_risk_level(
    market_env: dict[str, Any] | None,
    *,
    behavior_gate: dict[str, Any] | None = None,
    market_regime_evidence: dict[str, Any] | None = None,
) -> tuple[str, str, dict[str, Any]]:
    e = market_env or {}
    gate = behavior_gate if isinstance(behavior_gate, dict) else evaluate_market_env_behavior_gate(e)
    regime_risk_level, regime_source, regime_diag = _infer_risk_level_from_market_regime(market_regime_evidence)
    if regime_risk_level in {"low", "medium", "high"}:
        return str(regime_risk_level), str(regime_source or "market_regime_4state"), dict(regime_diag)
    if gate.get("allowed") is False:
        return "medium", "market_env_behavior_gate_fallback", {}
    return "medium", "market_regime_missing_conservative_default", {}


@dataclass(frozen=True)
class TradingPolicyParams:
    target_cash_ratio: float
    max_daily_turnover_buy: float
    max_daily_turnover_sell: float
    entry_delta_score: float
    take_profit_ladder: list[dict[str, float]]
    risk_level: str
    policy_version: str
    schema_version: int = 1


def derive_policy_params(
    *,
    market_env_evidence: dict[str, Any] | None,
    market_regime_evidence: dict[str, Any] | None = None,
    policy_config_override: dict[str, Any] | None = None,
) -> tuple[TradingPolicyParams, dict[str, Any], dict[str, Any]]:
    if isinstance(policy_config_override, dict) and policy_config_override:
        cfg = dict(policy_config_override)
        cfg_diag = {"status": "success", "reason": "override"}
    else:
        cfg, cfg_diag = _load_policy_config()
    policy_version = _safe_str(cfg.get("policy_version"), "tp_policy_v1")
    behavior_gate = evaluate_market_env_behavior_gate(market_env_evidence)
    risk_level, risk_level_source, market_regime_diag = _infer_risk_level(
        market_env_evidence,
        behavior_gate=behavior_gate,
        market_regime_evidence=market_regime_evidence,
    )

    defaults = cfg.get("risk_level_defaults") if isinstance(cfg.get("risk_level_defaults"), dict) else {}
    bucket = defaults.get(risk_level) if isinstance(defaults, dict) else None
    bucket = bucket if isinstance(bucket, dict) else {}

    ladder_raw = cfg.get("take_profit_ladder")
    ladder: list[dict[str, float]] = []
    if isinstance(ladder_raw, list):
        for row in ladder_raw:
            if not isinstance(row, dict):
                continue
            pp = _safe_float(row.get("profit_pct"), 0.0)
            sf = _safe_float(row.get("sell_fraction"), 0.0)
            if pp > 0.0 and 0.0 < sf <= 1.0:
                ladder.append({"profit_pct": float(pp), "sell_fraction": float(sf)})
    ladder.sort(key=lambda r: float(r.get("profit_pct", 0.0)))

    params = TradingPolicyParams(
        target_cash_ratio=float(min(0.95, max(0.0, _safe_float(bucket.get("target_cash_ratio"), 0.2)))),
        max_daily_turnover_buy=float(min(1.0, max(0.0, _safe_float(bucket.get("max_daily_turnover_buy"), 0.15)))),
        max_daily_turnover_sell=float(min(1.0, max(0.0, _safe_float(bucket.get("max_daily_turnover_sell"), 0.2)))),
        entry_delta_score=float(max(0.0, _safe_float(bucket.get("entry_delta_score"), 0.07))),
        take_profit_ladder=list(ladder),
        risk_level=str(risk_level),
        policy_version=str(policy_version),
        schema_version=int(_safe_float(cfg.get("schema_version"), 1)),
    )

    diag: dict[str, Any] = {
        "status": "success",
        "schema_version": int(params.schema_version),
        "policy_version": str(params.policy_version),
        "risk_level": str(params.risk_level),
        "risk_level_source": str(risk_level_source),
        "market_env_behavior_gate": dict(behavior_gate),
        "market_regime_position": dict(market_regime_diag),
        "turnover_definition": _safe_str(cfg.get("turnover_definition"), ""),
        "config": {
            "source": str(SSOT_POLICY_CONFIG_PATH).replace("\\", "/")
            if cfg_diag.get("status") == "success"
            else "fallback_defaults",
            "load_diag": dict(cfg_diag),
        },
        "budgets": {
            "target_cash_ratio": float(params.target_cash_ratio),
            "max_daily_turnover_buy": float(params.max_daily_turnover_buy),
            "max_daily_turnover_sell": float(params.max_daily_turnover_sell),
        },
        "thresholds": {
            "entry_delta_score": float(params.entry_delta_score),
            "take_profit_ladder": list(params.take_profit_ladder),
        },
    }
    return params, diag, cfg


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except Exception:
        return int(default)


def _compute_trend_evidence(
    closes: list[float] | None,
    *,
    short_ma_days: int,
    long_ma_days: int,
    min_bars: int,
) -> dict[str, Any]:
    """Compute a simple, deterministic downtrend evidence from close series."""
    if not closes:
        return {"status": "missing", "reason": "no_close_series"}
    series = [float(x) for x in closes if x is not None]
    if len(series) < int(min_bars):
        return {"status": "insufficient_history", "n": int(len(series)), "min_bars": int(min_bars)}

    s = int(max(1, short_ma_days))
    long_n = int(max(s + 1, long_ma_days))
    if len(series) < long_n:
        return {"status": "insufficient_history", "n": int(len(series)), "min_bars": int(long_n)}

    short_ma = float(sum(series[-s:])) / float(s)
    long_ma = float(sum(series[-long_n:])) / float(long_n)
    first = float(series[0]) if float(series[0]) > 0.0 else None
    last = float(series[-1])
    slope = float((last / first) - 1.0) if first else 0.0
    return {
        "status": "success",
        "short_ma_days": int(s),
        "long_ma_days": int(long_n),
        "short_ma": float(short_ma),
        "long_ma": float(long_ma),
        "slope": float(slope),
        "downtrend": bool(short_ma < long_ma and slope < 0.0),
    }


def apply_trading_policy(
    *,
    as_of_date: str,
    cfg: Any,
    signals: dict[str, dict[str, Any]],
    market_env_evidence: dict[str, Any] | None,
    market_regime_evidence: dict[str, Any] | None = None,
    portfolio: dict[str, Any],
    shares_by_symbol: dict[str, float],
    cost_price_by_symbol: dict[str, float] | None = None,
    closes_by_symbol: dict[str, list[float]] | None = None,
    plan_context: str = "team",
    per_name_cap: float | None = None,
    policy_config_override: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Apply TradingPolicy to produce adjusted target positions (weights).

    Notes:
    - Deterministic; local-only; facts-only diagnostics.
    - Does not create/execute trades; it only adjusts target weights.
    - Caller decides scope (default/team only vs per-trader).
    """

    out_diag: dict[str, Any] = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "schema_version": 1,
        "policy_version": "tp_policy_v1",
    }

    if not isinstance(signals, dict) or not signals:
        out_diag["reason"] = "no_signals"
        return dict(signals or {}), out_diag

    params, params_diag, raw_cfg = derive_policy_params(
        market_env_evidence=market_env_evidence,
        market_regime_evidence=market_regime_evidence,
        policy_config_override=policy_config_override,
    )
    out_diag.update(params_diag)

    # Current portfolio weights (facts-only).
    cur_w: dict[str, float] = {}
    cur_pos = portfolio.get("positions") if isinstance(portfolio, dict) else None
    if isinstance(cur_pos, dict):
        for sym, w in cur_pos.items():
            s = _safe_str(sym)
            if not s:
                continue
            ww = _safe_float(w, 0.0)
            if ww > 0.0:
                cur_w[s] = float(ww)

    # Price snapshot for take-profit evidence.
    price_by_symbol: dict[str, float] = {}
    md = portfolio.get("market_data") if isinstance(portfolio, dict) else None
    if isinstance(md, dict):
        for sym, row in md.items():
            s = _safe_str(sym)
            if not s or not isinstance(row, dict):
                continue
            p = _safe_float(row.get("last_price", row.get("close")), 0.0)
            if p > 0.0:
                price_by_symbol[s] = float(p)

    scores: dict[str, float] = {str(sym): _pick_score(meta) for sym, meta in (signals or {}).items()}
    held_scores = [scores.get(sym, 0.0) for sym in cur_w.keys()]
    held_scores_sorted = sorted([float(x) for x in held_scores if x is not None])
    if held_scores_sorted:
        q20 = held_scores_sorted[max(0, int(0.2 * (len(held_scores_sorted) - 1)))]
    else:
        q20 = 0.0
    entry_threshold = float(max(0.0, float(q20) + float(params.entry_delta_score)))

    # Pre-policy snapshot for tuning/debugging (small, replayable).
    pre_policy_signals: list[dict[str, Any]] = []
    for sym, meta in (signals or {}).items():
        try:
            pre_policy_signals.append(
                {
                    "symbol": str(sym),
                    "target_position": float(_safe_float((meta or {}).get("target_position"), 0.0)),
                    "score": float(scores.get(str(sym), 0.0)),
                }
            )
        except Exception:
            continue
    out_diag.setdefault("pre_policy_signals", pre_policy_signals[:50])

    # Build desired target weights: hold-by-default for current holdings, overlay accepted targets.
    desired: dict[str, float] = dict(cur_w)
    entry_rejected = 0
    explicit_force_sell_symbols: set[str] = set()
    for sym, meta in (signals or {}).items():
        s = _safe_str(sym)
        if not s:
            continue
        row = meta if isinstance(meta, dict) else {}
        raw_tp = _safe_float((row or {}).get("target_position"), 0.0)
        signal_action = _safe_str((row or {}).get("signal_action"), "").lower()
        is_held = s in cur_w and cur_w.get(s, 0.0) > 0.0
        if signal_action == "sell":
            desired[s] = 0.0
            explicit_force_sell_symbols.add(str(s))
            continue
        if raw_tp <= 0.0:
            continue

        cand_score = float(scores.get(s, 0.0))
        if (not is_held) and cand_score < entry_threshold:
            entry_rejected += 1
            continue

        desired[s] = float(raw_tp)

    out_diag["thresholds"]["entry_threshold_effective"] = float(entry_threshold)
    out_diag["effects"] = {
        "entry_rejected": int(entry_rejected),
        "held_symbols": int(len(cur_w)),
        "signal_symbols": int(len(signals)),
    }

    # Caps.
    max_pos = _safe_float(getattr(cfg, "max_position_size", 0.1), 0.1)
    if per_name_cap is not None and per_name_cap >= 0.0:
        max_pos = float(min(max_pos, float(per_name_cap)))

    for sym in list(desired.keys()):
        desired[sym] = float(min(float(desired.get(sym, 0.0)), float(max_pos)))

    # Take-profit ladder (rule-based).
    missing_cost = 0
    tp_applied = 0
    cp_map = cost_price_by_symbol or {}
    for sym, cur_weight in cur_w.items():
        if not params.take_profit_ladder:
            break
        price = float(price_by_symbol.get(sym, 0.0))
        cost = float(cp_map.get(sym, 0.0) or 0.0)
        if price <= 0.0 or cost <= 0.0:
            missing_cost += 1
            continue
        profit_pct = (price - cost) / cost
        best_sf = 0.0
        for rule in params.take_profit_ladder:
            if profit_pct >= float(rule.get("profit_pct", 0.0)):
                best_sf = max(best_sf, float(rule.get("sell_fraction", 0.0)))
        if best_sf <= 0.0:
            continue
        desired_target = float(desired.get(sym, cur_weight))
        reduced = float(cur_weight) * float(max(0.0, 1.0 - best_sf))
        if reduced < desired_target - 1e-12:
            desired[sym] = float(max(0.0, reduced))
            tp_applied += 1

    out_diag["effects"]["take_profit_applied_symbols"] = int(tp_applied)
    out_diag["effects"]["take_profit_missing_cost_price_symbols"] = int(missing_cost)

    # Stop-loss ladder (rule-based, deterministic). Stop-loss sells are treated as
    # "forced sells" and are NOT limited by the max_daily_turnover_sell budget.
    stop_loss_diag: dict[str, Any] = {"status": "skipped", "reason": "disabled"}
    forced_sell_symbols: set[str] = set(explicit_force_sell_symbols)
    try:
        sl_raw = raw_cfg.get("stop_loss_policy") if isinstance(raw_cfg, dict) else None
        if isinstance(sl_raw, dict) and bool(sl_raw.get("enabled", False)):
            stop_loss_diag = {
                "status": "success",
                "baseline_price": str(sl_raw.get("baseline_price") or "cost_price"),
                "plan_context": str(plan_context or "team"),
                "market_env": _safe_str((market_env_evidence or {}).get("environment"), "unknown"),
                "applied_symbols": [],
                "per_symbol": {},
                "data_warnings": [],
            }

            # Parse knobs.
            lookback_days = _safe_int(sl_raw.get("lookback_days"), 60)
            min_bars = _safe_int(sl_raw.get("min_bars"), 20)
            tw = sl_raw.get("trend_windows") if isinstance(sl_raw.get("trend_windows"), dict) else {}
            short_ma_days = _safe_int(tw.get("short_ma_days"), 5)
            long_ma_days = _safe_int(tw.get("long_ma_days"), 20)

            ladders_raw = sl_raw.get("severity_ladders")
            ladders: list[dict[str, Any]] = []
            if isinstance(ladders_raw, list):
                for row in ladders_raw:
                    if not isinstance(row, dict):
                        continue
                    name = _safe_str(row.get("name"), "")
                    lp = _safe_float(row.get("loss_pct"), 0.0)
                    sf = _safe_float(row.get("sell_fraction"), 0.0)
                    if not name or lp <= 0.0 or not (0.0 < sf <= 1.0):
                        continue
                    ladders.append({"name": name, "loss_pct": float(lp), "sell_fraction": float(sf)})
            ladders.sort(key=lambda r: float(r.get("loss_pct", 0.0)))
            if not ladders:
                stop_loss_diag["status"] = "skipped"
                stop_loss_diag["reason"] = "missing_ladders"
            else:
                env = stop_loss_diag.get("market_env") or "unknown"
                ctx = sl_raw.get("thresholds_by_context") if isinstance(sl_raw.get("thresholds_by_context"), dict) else {}
                ctx2 = ctx.get(str(plan_context or "team")) if isinstance(ctx, dict) else None
                ctx2 = ctx2 if isinstance(ctx2, dict) else {}
                env_cfg = ctx2.get(str(env)) if isinstance(ctx2.get(str(env)), dict) else None
                if env_cfg is None:
                    env_cfg = ctx2.get("default") if isinstance(ctx2.get("default"), dict) else {}
                mult = _safe_float((env_cfg or {}).get("loss_pct_multiplier"), 1.0)
                mult = float(max(0.5, min(2.0, mult)))

                # Apply per holding.
                cp_map = cost_price_by_symbol or {}
                for sym, cur_weight in (cur_w or {}).items():
                    price = float(price_by_symbol.get(sym, 0.0))
                    cost = float(cp_map.get(sym, 0.0) or 0.0)
                    if price <= 0.0 or cost <= 0.0:
                        continue
                    loss_pct = float((price - cost) / cost)
                    if loss_pct >= 0.0:
                        continue

                    trend = _compute_trend_evidence(
                        (closes_by_symbol or {}).get(sym),
                        short_ma_days=short_ma_days,
                        long_ma_days=long_ma_days,
                        min_bars=min_bars,
                    )
                    if trend.get("status") != "success":
                        stop_loss_diag["data_warnings"].append(f"{sym}:{trend.get('status')}")

                    # Determine severity by threshold ladder (scaled by market env multiplier).
                    severity_name = ""
                    sell_fraction = 0.0
                    abs_loss = float(-loss_pct)
                    for rule in ladders:
                        thr = float(rule.get("loss_pct", 0.0)) * float(mult)
                        if abs_loss >= thr:
                            severity_name = _safe_str(rule.get("name"), "")
                            sell_fraction = float(rule.get("sell_fraction", 0.0))

                    if not severity_name or sell_fraction <= 0.0:
                        continue

                    # Require downtrend evidence for stronger reductions; otherwise cap to mild.
                    if severity_name in {"medium", "severe"} and not bool(trend.get("downtrend", False)):
                        # Find mild ladder sell_fraction (fallback to 1/3).
                        severity_name = "mild"
                        sell_fraction = 1.0 / 3.0
                        for rule in ladders:
                            if _safe_str(rule.get("name"), "") == "mild":
                                sell_fraction = float(rule.get("sell_fraction", sell_fraction))
                                break

                    desired_target = float(desired.get(sym, cur_weight))
                    reduced_max = float(cur_weight) * float(max(0.0, 1.0 - float(sell_fraction)))
                    if reduced_max < desired_target - 1e-12:
                        desired[sym] = float(max(0.0, reduced_max))
                        forced_sell_symbols.add(str(sym))

                    stop_loss_diag["applied_symbols"].append(str(sym))
                    stop_loss_diag["per_symbol"][str(sym)] = {
                        "loss_pct": float(loss_pct),
                        "severity": str(severity_name),
                        "sell_fraction": float(sell_fraction),
                        "threshold_multiplier": float(mult),
                        "trend_evidence": dict(trend),
                        "lookback_days": int(lookback_days),
                    }
    except Exception as exc:
        stop_loss_diag = {"status": "error", "reason": f"stop_loss_error:{exc}"}

    out_diag["stop_loss"] = dict(stop_loss_diag)

    idle_cfg_for_budget = raw_cfg.get("idle_cash_deployment") if isinstance(raw_cfg, dict) else None
    if not isinstance(idle_cfg_for_budget, dict):
        idle_cfg_for_budget = (_default_policy_config().get("idle_cash_deployment") or {})

    # Exposure budget derived from target cash ratio and hard safety buffers.
    cfg_target_exposure = _safe_float(getattr(cfg, "target_gross_exposure", 1.0), 1.0)
    min_cash_buffer = float(
        min(0.95, max(0.0, _safe_float(idle_cfg_for_budget.get("min_cash_buffer_ratio"), 0.10)))
    )
    target_cash_ratio_effective = float(max(float(params.target_cash_ratio), float(min_cash_buffer)))
    exposure_caps_raw = (
        idle_cfg_for_budget.get("max_gross_exposure_by_risk")
        if isinstance(idle_cfg_for_budget.get("max_gross_exposure_by_risk"), dict)
        else {}
    )
    exposure_cap_by_risk = float(
        min(1.0, max(0.0, _safe_float((exposure_caps_raw or {}).get(params.risk_level), 1.0)))
    )
    reserve_release_raw = (
        idle_cfg_for_budget.get("reserve_release_extra_gross_exposure_by_risk")
        if isinstance(idle_cfg_for_budget.get("reserve_release_extra_gross_exposure_by_risk"), dict)
        else {}
    )
    reserve_release_extra_cap = float(
        min(1.0, max(0.0, _safe_float((reserve_release_raw or {}).get(params.risk_level), 0.0)))
    )
    reserve_release_min_score = float(
        min(1.0, max(0.0, _safe_float(idle_cfg_for_budget.get("reserve_release_min_score"), 0.90)))
    )
    reserve_release_min_buy_signals = int(
        max(1, _safe_int(idle_cfg_for_budget.get("reserve_release_min_buy_signals"), 3))
    )
    buy_signal_scores = [
        float(scores.get(sym, 0.0))
        for sym, desired_weight in desired.items()
        if float(desired_weight) > float(cur_w.get(sym, 0.0)) + 1e-12
    ]
    qualified_buy_signals = int(sum(1 for score in buy_signal_scores if float(score) >= reserve_release_min_score))
    best_buy_score = float(max(buy_signal_scores)) if buy_signal_scores else 0.0
    reserve_release_extra = 0.0
    reserve_release_diag: dict[str, Any] = {
        "status": "skipped",
        "reason": "not_evaluated",
        "risk_level": str(params.risk_level),
        "extra_gross_exposure_cap": float(reserve_release_extra_cap),
        "extra_gross_exposure_applied": 0.0,
        "min_score": float(reserve_release_min_score),
        "min_buy_signals": int(reserve_release_min_buy_signals),
        "best_buy_score": float(best_buy_score),
        "qualified_buy_signals": int(qualified_buy_signals),
    }
    if reserve_release_extra_cap <= 1e-12:
        reserve_release_diag["reason"] = "risk_level_not_allowed"
    elif qualified_buy_signals < reserve_release_min_buy_signals:
        reserve_release_diag["reason"] = "not_enough_high_quality_buy_signals"
    else:
        reserve_release_extra = float(reserve_release_extra_cap)
        reserve_release_diag["status"] = "applied"
        reserve_release_diag["reason"] = "high_quality_buy_signals_release_cash_buffer"
        reserve_release_diag["extra_gross_exposure_applied"] = float(reserve_release_extra)

    cash_floor_cap = float(max(0.0, 1.0 - float(target_cash_ratio_effective) + float(reserve_release_extra)))
    risk_exposure_cap = float(min(1.0, float(exposure_cap_by_risk) + float(reserve_release_extra)))
    target_exposure = float(
        min(
            cfg_target_exposure,
            cash_floor_cap,
            risk_exposure_cap,
        )
    )
    target_cash_ratio_effective = float(max(0.0, 1.0 - float(target_exposure)))
    out_diag["budgets"]["target_cash_ratio_effective"] = float(target_cash_ratio_effective)
    out_diag["budgets"]["min_cash_buffer_ratio"] = float(min_cash_buffer)
    out_diag["budgets"]["max_gross_exposure_cap_by_risk"] = float(exposure_cap_by_risk)
    out_diag["budgets"]["reserve_release"] = dict(reserve_release_diag)
    out_diag["budgets"]["target_gross_exposure_after_policy_cash"] = float(target_exposure)

    def _reduce_exposure_by_score(weights: dict[str, float], *, cap: float) -> dict[str, float]:
        total = float(sum(float(v) for v in weights.values()))
        if total <= cap + 1e-12:
            return weights
        excess = total - cap
        ranked = sorted(weights.keys(), key=lambda k: float(scores.get(k, 0.0)))
        for sym2 in ranked:
            if excess <= 1e-12:
                break
            w2 = float(weights.get(sym2, 0.0))
            if w2 <= 0.0:
                continue
            cut = min(w2, excess)
            weights[sym2] = float(max(0.0, w2 - cut))
            excess -= cut
        return weights

    def _parse_exposure_entry_score_bands(raw: Any, *, risk_level: str) -> list[dict[str, float]]:
        curves = raw if isinstance(raw, dict) else {}
        rows = curves.get(str(risk_level)) if isinstance(curves.get(str(risk_level)), list) else None
        if rows is None:
            rows = curves.get("medium") if isinstance(curves.get("medium"), list) else []
        bands: list[dict[str, float]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            start = float(min(1.0, max(0.0, _safe_float(row.get("from"), 0.0))))
            end = float(min(1.0, max(0.0, _safe_float(row.get("to"), start))))
            min_score = float(min(1.0, max(0.0, _safe_float(row.get("min_score"), 1.0))))
            if end <= start + 1e-12:
                continue
            bands.append({"from": float(start), "to": float(end), "min_score": float(min_score)})
        bands.sort(key=lambda x: (float(x["from"]), float(x["to"])))
        return bands

    def _apply_exposure_entry_score_curve(
        weights: dict[str, float],
        *,
        cap: float,
    ) -> tuple[dict[str, float], dict[str, Any]]:
        bands = _parse_exposure_entry_score_bands(
            idle_cfg_for_budget.get("exposure_entry_score_curve_by_risk"),
            risk_level=str(params.risk_level),
        )
        diag_curve: dict[str, Any] = {
            "status": "skipped",
            "reason": "missing_bands",
            "risk_level": str(params.risk_level),
            "bands": list(bands),
            "base_exposure_after_sells": None,
            "final_exposure_after_curve": None,
            "requested_buy_delta": 0.0,
            "applied_buy_delta": 0.0,
            "blocked_buy_delta": 0.0,
        }
        if not bands:
            return weights, diag_curve

        union_symbols = set(weights.keys()) | set(cur_w.keys())
        base: dict[str, float] = {}
        buy_requests: list[tuple[str, float, float]] = []
        requested_buy_delta = 0.0
        for sym2 in sorted(union_symbols):
            current_weight = float(cur_w.get(sym2, 0.0))
            desired_weight = float(weights.get(sym2, 0.0))
            if desired_weight > current_weight + 1e-12:
                base[sym2] = float(current_weight)
                delta = float(desired_weight - current_weight)
                requested_buy_delta += delta
                buy_requests.append((sym2, delta, float(scores.get(sym2, 0.0))))
            else:
                base[sym2] = float(max(0.0, desired_weight))

        current_exposure = float(sum(float(v) for v in base.values()))
        base_exposure = float(current_exposure)
        applied_buy_delta = 0.0
        blocked_buy_delta = 0.0

        def _allowed_delta_for_score(*, score: float, exposure: float, requested: float) -> float:
            allowed = 0.0
            remaining = float(requested)
            probe = float(exposure)
            while remaining > 1e-12 and probe < float(cap) - 1e-12:
                band = None
                for item in bands:
                    if float(item["from"]) - 1e-12 <= probe < float(item["to"]) - 1e-12:
                        band = item
                        break
                if band is None:
                    break
                if float(score) < float(band["min_score"]) - 1e-12:
                    break
                room = float(min(float(band["to"]) - probe, float(cap) - probe, remaining))
                if room <= 1e-12:
                    break
                allowed += room
                probe += room
                remaining -= room
            return float(max(0.0, allowed))

        for sym2, requested_delta, score in sorted(buy_requests, key=lambda x: (-float(x[2]), str(x[0]))):
            allowed_delta = _allowed_delta_for_score(
                score=float(score),
                exposure=float(current_exposure),
                requested=float(requested_delta),
            )
            if allowed_delta > 1e-12:
                base[sym2] = float(base.get(sym2, 0.0)) + float(allowed_delta)
                current_exposure += float(allowed_delta)
                applied_buy_delta += float(allowed_delta)
            blocked_buy_delta += float(max(0.0, requested_delta - allowed_delta))

        out_weights = {sym2: float(w) for sym2, w in base.items()}
        diag_curve.update(
            {
                "status": "applied",
                "reason": "score_curve_applied",
                "base_exposure_after_sells": float(base_exposure),
                "final_exposure_after_curve": float(sum(float(v) for v in out_weights.values())),
                "requested_buy_delta": float(requested_buy_delta),
                "applied_buy_delta": float(applied_buy_delta),
                "blocked_buy_delta": float(blocked_buy_delta),
            }
        )
        return out_weights, diag_curve

    desired = _reduce_exposure_by_score(dict(desired), cap=target_exposure)
    desired, exposure_curve_diag = _apply_exposure_entry_score_curve(dict(desired), cap=float(target_exposure))
    out_diag["budgets"]["exposure_entry_score_curve"] = dict(exposure_curve_diag)

    # Turnover budgets vs current weights.
    union = set(desired.keys()) | set(cur_w.keys())
    deltas: dict[str, float] = {}
    buy_turn = 0.0
    sell_turn = 0.0
    forced_sell_turn = 0.0
    for sym in sorted(union):
        d = float(desired.get(sym, 0.0)) - float(cur_w.get(sym, 0.0))
        deltas[sym] = float(d)
        if d > 0.0:
            buy_turn += d
        elif d < 0.0:
            sell_turn += -d
            if sym in forced_sell_symbols:
                forced_sell_turn += -d

    max_buy_base = float(params.max_daily_turnover_buy)
    max_buy = float(max_buy_base)
    cash_deployment_diag: dict[str, Any] = {
        "status": "skipped",
        "reason": "not_evaluated",
        "base_max_daily_turnover_buy": float(max_buy_base),
        "effective_max_daily_turnover_buy": float(max_buy),
    }
    try:
        idle_cfg = dict(idle_cfg_for_budget)
        enabled = bool(idle_cfg.get("enabled", True))
        min_gap = float(min(1.0, max(0.0, _safe_float(idle_cfg.get("min_cash_ratio_above_target"), 0.15))))
        deploy_fraction = float(min(1.0, max(0.0, _safe_float(idle_cfg.get("deployment_fraction"), 0.50))))
        max_buy_cap_by_risk_raw = (
            idle_cfg.get("max_daily_turnover_buy_cap_by_risk")
            if isinstance(idle_cfg.get("max_daily_turnover_buy_cap_by_risk"), dict)
            else {}
        )
        max_buy_cap_default = _safe_float(idle_cfg.get("max_daily_turnover_buy_cap"), 0.50)
        max_buy_cap_raw = _safe_float(
            (max_buy_cap_by_risk_raw or {}).get(params.risk_level),
            max_buy_cap_default,
        )
        max_buy_cap = float(min(1.0, max(max_buy_base, max_buy_cap_raw)))
        cash = _safe_float((portfolio or {}).get("cash"), -1.0) if isinstance(portfolio, dict) else -1.0
        total_value = _safe_float((portfolio or {}).get("total_value"), -1.0) if isinstance(portfolio, dict) else -1.0
        if cash >= 0.0 and total_value > 0.0:
            cash_ratio = float(min(1.0, max(0.0, cash / total_value)))
            cash_ratio_source = "portfolio_cash_over_total_value"
        else:
            cash_ratio = float(max(0.0, min(1.0, 1.0 - float(sum(cur_w.values())))))
            cash_ratio_source = "fallback_one_minus_current_gross_exposure"
        cash_gap = float(max(0.0, cash_ratio - float(params.target_cash_ratio)))
        exposure_room = float(max(0.0, target_exposure - float(sum(cur_w.values()))))
        deployable_gap = float(min(cash_gap, exposure_room))
        if not enabled:
            cash_deployment_diag["reason"] = "disabled"
        elif buy_turn <= max_buy_base + 1e-12:
            cash_deployment_diag["reason"] = "base_buy_budget_sufficient"
        elif deployable_gap <= min_gap + 1e-12:
            cash_deployment_diag["reason"] = "cash_gap_below_threshold"
        else:
            max_buy = float(min(max_buy_cap, buy_turn, max_buy_base + deployable_gap * deploy_fraction))
            cash_deployment_diag["status"] = "applied" if max_buy > max_buy_base + 1e-12 else "skipped"
            cash_deployment_diag["reason"] = (
                "idle_cash_deployment_applied"
                if max_buy > max_buy_base + 1e-12
                else "cap_or_buy_turn_prevented_increase"
            )
        cash_deployment_diag.update(
            {
                "cash_ratio": float(cash_ratio),
                "cash_ratio_source": str(cash_ratio_source),
                "target_cash_ratio": float(params.target_cash_ratio),
                "cash_ratio_above_target": float(cash_gap),
                "deployable_cash_gap": float(deployable_gap),
                "min_cash_ratio_above_target": float(min_gap),
                "deployment_fraction": float(deploy_fraction),
                "max_daily_turnover_buy_cap": float(max_buy_cap),
                "max_daily_turnover_buy_cap_default": float(max_buy_cap_default),
                "max_daily_turnover_buy_cap_risk_level": str(params.risk_level),
                "base_max_daily_turnover_buy": float(max_buy_base),
                "effective_max_daily_turnover_buy": float(max_buy),
            }
        )
    except Exception as exc:
        max_buy = float(max_buy_base)
        cash_deployment_diag = {
            "status": "error",
            "reason": f"cash_deployment_error:{exc}",
            "base_max_daily_turnover_buy": float(max_buy_base),
            "effective_max_daily_turnover_buy": float(max_buy),
        }
    max_sell = float(params.max_daily_turnover_sell)
    scale_buy = float(min(1.0, max_buy / buy_turn)) if buy_turn > 1e-12 else 1.0
    regular_sell_turn = float(max(0.0, sell_turn - forced_sell_turn))
    scale_sell_regular = (
        float(min(1.0, max_sell / regular_sell_turn)) if regular_sell_turn > 1e-12 else 1.0
    )

    target: dict[str, float] = {}
    for sym in sorted(union):
        d = float(deltas.get(sym, 0.0))
        if d > 0.0:
            d *= scale_buy
        elif d < 0.0:
            if sym not in forced_sell_symbols:
                d *= scale_sell_regular
        w = float(cur_w.get(sym, 0.0)) + float(d)
        if w < 0.0:
            w = 0.0
        w = float(min(w, max_pos))
        if w > 0.0:
            target[sym] = float(w)

    total_after = float(sum(float(v) for v in target.values()))
    if total_after > target_exposure + 1e-12 and total_after > 0.0:
        k = float(target_exposure / total_after) if target_exposure > 0.0 else 0.0
        for sym in list(target.keys()):
            target[sym] = float(target[sym]) * k

    out_diag["status"] = "success"
    out_diag["budgets"]["max_daily_turnover_buy_base"] = float(max_buy_base)
    out_diag["budgets"]["max_daily_turnover_buy_effective"] = float(max_buy)
    out_diag["budgets"]["idle_cash_deployment"] = dict(cash_deployment_diag)
    out_diag["effects"]["gross_exposure_before"] = float(sum(cur_w.values()))
    out_diag["effects"]["gross_exposure_after"] = float(sum(target.values()))
    out_diag["effects"]["cash_deployment"] = dict(cash_deployment_diag)
    out_diag["effects"]["turnover_estimated"] = {
        "buy": float(min(buy_turn, max_buy)),
        "sell": float(min(regular_sell_turn, max_sell) + forced_sell_turn),
        "buy_raw": float(buy_turn),
        "sell_raw": float(sell_turn),
        "buy_cap_base": float(max_buy_base),
        "buy_cap_effective": float(max_buy),
        "scale_buy": float(scale_buy),
        "scale_sell_regular": float(scale_sell_regular),
        "sell_forced": float(forced_sell_turn),
    }

    # Emit adjusted signals for all relevant symbols.
    out_signals: dict[str, dict[str, Any]] = {}
    for sym in sorted(set(target.keys()) | set(cur_w.keys()) | set(signals.keys())):
        s2 = _safe_str(sym)
        if not s2:
            continue
        base = dict((signals or {}).get(s2) or {})
        if not base:
            base = {"source_traders": ["policy_hold_carry_forward"]}
        original_target = float(_safe_float(base.get("target_position"), 0.0))
        adjusted_target = float(target.get(s2, desired.get(s2, cur_w.get(s2, 0.0))))
        base["policy_original_target_position"] = float(original_target)
        base["target_position"] = float(adjusted_target)
        base["policy_applied"] = True
        base["policy_version"] = str(params.policy_version)
        existing_scope = _safe_str(base.get("policy_scope"), "").lower()
        changed_by_policy = abs(float(adjusted_target) - float(original_target)) > 1e-12
        if changed_by_policy and existing_scope != "global":
            base["policy_scope"] = "global"
            if not _safe_str(base.get("override_reason"), ""):
                if adjusted_target <= 0.0 < original_target:
                    base["override_reason"] = "trading_policy_target_zeroed"
                elif adjusted_target < original_target:
                    base["override_reason"] = "trading_policy_target_reduced"
                elif adjusted_target > original_target:
                    base["override_reason"] = "trading_policy_target_raised"
        out_signals[s2] = base

    # Satisfy static type checkers (currently unused in this function):
    _ = shares_by_symbol

    return out_signals, out_diag
