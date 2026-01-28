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

SSOT_POLICY_CONFIG_PATH = Path("config/system/trading_policy_config.json")


def _safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except Exception:
        return float(default)


def _safe_str(value: Any, default: str = "") -> str:
    try:
        s = str(value)
    except Exception:
        return default
    s = s.strip()
    return s if s else default


def _pick_score(meta: dict[str, Any] | None) -> float:
    """Pick a deterministic, comparable score from signal metadata."""
    m = meta or {}
    for k in ("team_score", "score", "selection_score", "signal_strength", "confidence"):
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


def _infer_risk_level(market_env: dict[str, Any] | None) -> str:
    e = market_env or {}
    rl = _safe_str(e.get("risk_level"))
    if rl in {"low", "medium", "high"}:
        return rl

    env = _safe_str(e.get("environment"))
    trend = _safe_str(e.get("trend_direction"))
    vol = _safe_str(e.get("volatility_state"))

    if env in {"bear_market", "trend_down", "high_volatility", "volatile_sideways"}:
        return "high"
    if trend in {"downward"} or vol in {"high", "extreme"}:
        return "high"
    if env in {"bull_market", "trend_up", "low_volatility", "calm_sideways"}:
        return "low"
    if trend in {"upward"} or vol in {"low"}:
        return "low"
    return "medium"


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
    policy_config_override: dict[str, Any] | None = None,
) -> tuple[TradingPolicyParams, dict[str, Any]]:
    if isinstance(policy_config_override, dict) and policy_config_override:
        cfg = dict(policy_config_override)
        cfg_diag = {"status": "success", "reason": "override"}
    else:
        cfg, cfg_diag = _load_policy_config()
    policy_version = _safe_str(cfg.get("policy_version"), "tp_policy_v1")
    risk_level = _infer_risk_level(market_env_evidence)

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
    return params, diag


def apply_trading_policy(
    *,
    as_of_date: str,
    cfg: Any,
    signals: dict[str, dict[str, Any]],
    market_env_evidence: dict[str, Any] | None,
    portfolio: dict[str, Any],
    shares_by_symbol: dict[str, float],
    cost_price_by_symbol: dict[str, float] | None = None,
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

    params, params_diag = derive_policy_params(
        market_env_evidence=market_env_evidence,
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
    for sym, meta in (signals or {}).items():
        s = _safe_str(sym)
        if not s:
            continue
        raw_tp = _safe_float((meta or {}).get("target_position"), 0.0)
        if raw_tp <= 0.0:
            continue

        cand_score = float(scores.get(s, 0.0))
        is_held = s in cur_w and cur_w.get(s, 0.0) > 0.0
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

    # Exposure budget derived from target cash ratio.
    cfg_target_exposure = _safe_float(getattr(cfg, "target_gross_exposure", 1.0), 1.0)
    target_exposure = float(min(cfg_target_exposure, max(0.0, 1.0 - float(params.target_cash_ratio))))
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

    desired = _reduce_exposure_by_score(dict(desired), cap=target_exposure)

    # Turnover budgets vs current weights.
    union = set(desired.keys()) | set(cur_w.keys())
    deltas: dict[str, float] = {}
    buy_turn = 0.0
    sell_turn = 0.0
    for sym in sorted(union):
        d = float(desired.get(sym, 0.0)) - float(cur_w.get(sym, 0.0))
        deltas[sym] = float(d)
        if d > 0.0:
            buy_turn += d
        elif d < 0.0:
            sell_turn += -d

    max_buy = float(params.max_daily_turnover_buy)
    max_sell = float(params.max_daily_turnover_sell)
    scale_buy = float(min(1.0, max_buy / buy_turn)) if buy_turn > 1e-12 else 1.0
    scale_sell = float(min(1.0, max_sell / sell_turn)) if sell_turn > 1e-12 else 1.0

    target: dict[str, float] = {}
    for sym in sorted(union):
        d = float(deltas.get(sym, 0.0))
        if d > 0.0:
            d *= scale_buy
        elif d < 0.0:
            d *= scale_sell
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
    out_diag["effects"]["gross_exposure_before"] = float(sum(cur_w.values()))
    out_diag["effects"]["gross_exposure_after"] = float(sum(target.values()))
    out_diag["effects"]["turnover_estimated"] = {
        "buy": float(min(buy_turn, max_buy)),
        "sell": float(min(sell_turn, max_sell)),
        "buy_raw": float(buy_turn),
        "sell_raw": float(sell_turn),
        "scale_buy": float(scale_buy),
        "scale_sell": float(scale_sell),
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
        base["policy_original_target_position"] = float(_safe_float(base.get("target_position"), 0.0))
        base["target_position"] = float(target.get(s2, cur_w.get(s2, 0.0)))
        base["policy_applied"] = True
        base["policy_version"] = str(params.policy_version)
        out_signals[s2] = base

    # Satisfy static type checkers (currently unused in this function):
    _ = shares_by_symbol

    return out_signals, out_diag
