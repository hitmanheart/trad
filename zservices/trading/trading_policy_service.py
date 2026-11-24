"""
文件路径：zservices/trading/trading_policy_service.py
文件名：trading_policy_service.py
主要功能/职责：TradingPolicy（赚钱语义基线）--将"现金比例/最大换手/止损分级减仓"等正式约束，
以及 entry_threshold / take_profit / continuation 等 diagnostics-only 候选证据统一为可回放、可审计的 policy，
并输出 facts-only 证据到 trading_plan.diagnostics.trading_policy（默认仅对 default/team plan 生效）。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from share.contracts.trading_signal_contracts import get_buy_quantity_rule
from zservices.trading.market_env_behavior_gate import evaluate_market_env_behavior_gate

SSOT_POLICY_CONFIG_PATH = Path("config/system/trading_policy_config.json")
STRUCTURE_INTENT_FULLSCOPE_LAST_PATH = (
    Path("runtime_data") / "tmp" / "structure_intent_fullscope" / "structure_intent_report_last.json"
)
MARKET_BREADTH_LAST_PATH = Path("runtime_data") / "market_breadth_daily_last.json"
TRADING_POLICY_READONLY_EXCEPTIONS = (
    OSError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
POLICY_ENTRY_SCORE_CEILING = 1.0
CONTINUATION_POLICY_DIAGNOSTIC_KEY = "continuation_policy_v1"
CONTINUATION_POLICY_LEGACY_DIAGNOSTIC_KEY = "continuation_shadow_v1"
CONTINUATION_POLICY_SCHEMA_VERSION = "trading_policy_continuation_policy_v1"
CONTINUATION_POLICY_FORMAL_USE_SCOPE = "strong_confirmed_continuation_take_profit_slowdown_only"
CONTINUATION_POLICY_STRONG_TIER = "strong_confirmed_continuation"
CONTINUATION_POLICY_WATCH_TIER = "normal_watch_continuation"
CONTINUATION_POLICY_STRONG_TIER_LABEL = "strong_confirmed"
CONTINUATION_POLICY_WATCH_TIER_LABEL = "normal_watch"
CONTINUATION_POLICY_TAKE_PROFIT_SCOPE = "take_profit_slowdown_only"
CONTINUATION_POLICY_DIAGNOSTIC_ONLY_SCOPE = "diagnostic_only"
_FORMAL_TRADING_POLICY_PLAN_CONTEXT_ALIASES = {
    "team": "team",
    "default": "team",
    "default/team": "team",
    "default_team": "team",
    "default_team_canonical": "team",
    "canonical_default_team": "team",
}

JsonDict = dict[str, object]
SignalsBySymbol = dict[str, JsonDict]


def _safe_float(value: object, default: float) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _safe_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _copy_signals(value: Mapping[str, Mapping[str, object]] | None) -> SignalsBySymbol:
    return {str(symbol): dict(row) for symbol, row in (value or {}).items() if isinstance(row, Mapping)}


def _safe_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _safe_str(value: object, default: str = "") -> str:
    if value is None:
        return default
    try:
        s = str(value)
    except (TypeError, ValueError):
        return default
    s = s.strip()
    return s if s else default
def _safe_float_or_none(value: object) -> float | None:
    try:
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return None
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if out != out:
        return None
    return float(out)


def _safe_int(value: object, default: int) -> int:
    try:
        if not isinstance(value, (str, bytes, bytearray, int, float)):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _canonical_formal_plan_context(value: object) -> str:
    text = _safe_str(value, "team").lower().replace("-", "_").replace(" ", "_")
    return str(_FORMAL_TRADING_POLICY_PLAN_CONTEXT_ALIASES.get(text, ""))
def _parse_iso_day(value: object) -> str | None:
    text = _safe_str(value, "")
    if not text:
        return None
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        return None
    return text
@lru_cache(maxsize=4096)
def _trading_day_gap(start_day: str, end_day: str) -> int | None:
    start_text = _parse_iso_day(start_day)
    end_text = _parse_iso_day(end_day)
    if start_text is None or end_text is None:
        return None
    if start_text > end_text:
        return 0
    try:
        from zservices.trading.calendar_service import get_calendar_service
        result = get_calendar_service().get_trading_days(start_date=start_text, end_date=end_text)
        trading_days = [str(day).strip() for day in (result.trading_days or []) if str(day).strip()]
        if trading_days:
            return max(0, int(len(trading_days) - 1))
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        pass
    try:
        start_dt = datetime.strptime(start_text, "%Y-%m-%d")
        end_dt = datetime.strptime(end_text, "%Y-%m-%d")
    except ValueError:
        return None
    return max(0, int((end_dt - start_dt).days))
def _quantile(sorted_values: list[int], p: float) -> int | None:
    if not sorted_values:
        return None
    idx = int(round((len(sorted_values) - 1) * float(p)))
    idx = max(0, min(len(sorted_values) - 1, idx))
    return int(sorted_values[idx])
def _summarize_int_distribution(values: list[int]) -> JsonDict:
    ordered = sorted(int(v) for v in values)
    if not ordered:
        return {"count": 0}
    return {
        "count": int(len(ordered)),
        "min": int(ordered[0]),
        "p50": _quantile(ordered, 0.50),
        "p80": _quantile(ordered, 0.80),
        "p90": _quantile(ordered, 0.90),
        "max": int(ordered[-1]),
        "mean": float(sum(ordered) / len(ordered)),
    }
def _collect_purchase_lots_from_position_detail(
    position_detail: Mapping[str, object] | None,
) -> list[JsonDict]:
    row = _safe_dict(position_detail)
    out: list[JsonDict] = []
    purchase_lots = _safe_list(row.get("purchase_lots"))
    for lot in purchase_lots:
        if isinstance(lot, dict):
            out.append(dict(lot))
    current_symbol_position = _safe_dict(row.get("current_symbol_position"))
    nested_lots = _safe_list(current_symbol_position.get("purchase_lots"))
    for lot in nested_lots:
        if isinstance(lot, dict):
            out.append(dict(lot))
    return out
def _estimate_min_executable_buy_delta(
    *,
    symbol: str,
    total_value: float,
    price_by_symbol: dict[str, float],
) -> float | None:
    if total_value <= 0.0:
        return None
    latest_price = float(price_by_symbol.get(str(symbol), 0.0))
    if latest_price <= 0.0:
        return None
    min_trade_value = 200.0
    try:
        from zcore.signal_to_order import SignalConverter
        probe_converter = SignalConverter(min_trade_value=200.0)
        min_trade_value = float(getattr(probe_converter, "min_trade_value", 200.0) or 200.0)
    except (ImportError, AttributeError, TypeError, ValueError):
        min_trade_value = 200.0
    min_notional = float(max(float(latest_price) * get_buy_quantity_rule(symbol).minimum, float(min_trade_value)))
    if min_notional <= 0.0:
        return None
    return float(min_notional / float(total_value))
def _build_carry_forward_age_detail(
    *,
    as_of_date: str,
    symbol: str,
    position_detail: Mapping[str, object] | None,
) -> JsonDict:
    lots = _collect_purchase_lots_from_position_detail(position_detail)
    if not lots:
        return {
            "symbol": str(symbol),
            "status": "missing_purchase_lots",
        }
    buy_dates = sorted(
        {
            str(day)
            for day in (
                _parse_iso_day((lot or {}).get("buy_date"))
                for lot in lots
                if isinstance(lot, dict)
            )
            if str(day or "").strip()
        }
    )
    if not buy_dates:
        return {
            "symbol": str(symbol),
            "status": "missing_buy_dates",
        }
    oldest_buy_date = str(buy_dates[0])
    latest_buy_date = str(buy_dates[-1])
    oldest_age = _trading_day_gap(oldest_buy_date, as_of_date)
    latest_age = _trading_day_gap(latest_buy_date, as_of_date)
    return {
        "symbol": str(symbol),
        "status": "ok",
        "oldest_buy_date": oldest_buy_date,
        "latest_buy_date": latest_buy_date,
        "oldest_lot_trading_day_age": oldest_age,
        "latest_buy_trading_day_age": latest_age,
        "purchase_lot_count": int(len(lots)),
        "shares_total": float(
            sum(_safe_float((lot or {}).get("quantity"), 0.0) for lot in lots if isinstance(lot, dict))
        ),
    }
def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except TRADING_POLICY_READONLY_EXCEPTIONS:
        return None
def _pick_score(meta: Mapping[str, object] | None) -> float:
    """Pick a deterministic, comparable score from signal metadata."""
    picked = _pick_score_or_none(meta)
    return float(picked) if picked is not None else 0.0
def _pick_score_or_none(meta: Mapping[str, object] | None) -> float | None:
    """Pick a comparable score when the signal explicitly provides one."""
    m = meta or {}
    # Contract: `policy_entry_score` is the canonical score for TradingPolicy entry threshold
    # (expected to be comparable across signals, typically in [0, 1]).
    for k in ("policy_entry_score", "team_score", "score", "selection_score", "signal_strength", "confidence"):
        if k in m:
            v = _safe_float_or_none(m.get(k))
            if v is None:
                return None
            return float(max(0.0, v))
    return None
def _is_continuation_take_profit_slowdown_eligible(
    *,
    tier: str,
    take_profit_slowdown_signal: bool,
) -> bool:
    return str(tier) == CONTINUATION_POLICY_STRONG_TIER and bool(take_profit_slowdown_signal)
def _default_policy_config() -> JsonDict:
    """Built-in deterministic baseline used when no override is supplied."""
    return {
        "schema_version": 1,
        "policy_version": "tp_policy_v1_formal_20260522",
        "turnover_definition": "daily_turnover = trade_value / nav",
        "risk_level_defaults": {
            "low": {
                "target_cash_ratio": 0.0,
                "max_daily_turnover_buy": 0.20,
                "max_daily_turnover_sell": 0.25,
                "entry_delta_score": 0.0,
            },
            "medium": {
                "target_cash_ratio": 0.10,
                "max_daily_turnover_buy": 0.15,
                "max_daily_turnover_sell": 0.20,
                "entry_delta_score": 0.01,
            },
            "high": {
                "target_cash_ratio": 0.25,
                "max_daily_turnover_buy": 0.10,
                "max_daily_turnover_sell": 0.15,
                "entry_delta_score": 0.04,
            },
        },
        "take_profit_ladder": [
            {"profit_pct": 0.15, "sell_fraction": 1.0 / 3.0},
            {"profit_pct": 0.30, "sell_fraction": 0.5},
        ],
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.10,
            "min_cash_buffer_ratio": 0.10,
            "deployment_fraction": 0.70,
            "max_daily_turnover_buy_cap": 0.60,
            "max_daily_turnover_buy_cap_by_risk": {
                "low": 0.60,
                "medium": 0.60,
                "high": 0.20,
            },
            "max_gross_exposure_by_risk": {
                "low": 0.90,
                "medium": 0.80,
                "high": 0.50,
            },
        },
    }
def _load_policy_config() -> tuple[JsonDict, JsonDict]:
    """Load policy config from SSOT json. Missing file uses built-in baseline defaults."""
    diag: JsonDict = {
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
    except TRADING_POLICY_READONLY_EXCEPTIONS as exc:
        diag["reason"] = f"load_error:{exc}"
        return _default_policy_config(), diag


def load_policy_config_snapshot() -> tuple[JsonDict, JsonDict]:
    """Return the policy SSOT and read-only provenance without deriving trading limits."""
    config, load_diag = _load_policy_config()
    source = (
        str(SSOT_POLICY_CONFIG_PATH).replace("\\", "/")
        if load_diag.get("status") == "success"
        else "built_in_baseline_defaults"
    )
    return dict(config), {
        "source": source,
        "load_diag": dict(load_diag),
    }


def _infer_risk_level_from_market_regime(
    market_regime_evidence: Mapping[str, object] | None,
) -> tuple[str | None, str | None, JsonDict]:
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
    market_env: Mapping[str, object] | None,
    *,
    behavior_gate: Mapping[str, object] | None = None,
    market_regime_evidence: Mapping[str, object] | None = None,
) -> tuple[str, str, JsonDict]:
    e = market_env or {}
    gate = behavior_gate if isinstance(behavior_gate, dict) else evaluate_market_env_behavior_gate(e)
    regime_risk_level, regime_source, regime_diag = _infer_risk_level_from_market_regime(market_regime_evidence)
    if regime_risk_level in {"low", "medium", "high"}:
        return str(regime_risk_level), str(regime_source or "market_regime_4state"), dict(regime_diag)
    if gate.get("allowed") is False:
        return "medium", "market_env_behavior_gate_conservative_default", {}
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


class TradingPolicyExecutionConfig(Protocol):
    max_position_size: float
    target_gross_exposure: float


def _build_market_fact_shadow_advice(
    *,
    market_regime_evidence: Mapping[str, object] | None,
    params: TradingPolicyParams,
) -> JsonDict:
    evidence = _safe_dict(market_regime_evidence)
    multi = _safe_dict(evidence.get("multi_index_readonly_state"))
    if not multi and isinstance(evidence.get("multi_index_read"), dict):
        multi = _safe_dict(evidence.get("multi_index_read"))
    base: JsonDict = {
        "schema_version": "trading_policy_market_fact_shadow_advice_v1",
        "status": "skipped",
        "reason": "market_index_risk_facts_missing",
        "source": "market_regime_evidence.multi_index_readonly_state",
        "facts_only": True,
        "used_for_behavior": False,
        "no_behavior_change": True,
        "forbidden_uses": ["orders", "positions", "rl_observation", "selector_registry"],
    }
    if not multi:
        return base
    avg_returns = _safe_dict(multi.get("avg_returns"))
    avg_drawdowns = _safe_dict(multi.get("avg_drawdowns"))
    avg_volatility = _safe_dict(multi.get("avg_volatility"))
    avg_amount_percentiles = _safe_dict(multi.get("avg_amount_percentiles"))
    fact_values: JsonDict = {
        "ret_3d": _safe_float_or_none(avg_returns.get("ret_3d")),
        "ret_10d": _safe_float_or_none(avg_returns.get("ret_10d")),
        "ret_20d": _safe_float_or_none(avg_returns.get("ret_20d")),
        "ret_60d": _safe_float_or_none(avg_returns.get("ret_60d")),
        "drawdown_20d": _safe_float_or_none(avg_drawdowns.get("drawdown_20d")),
        "drawdown_60d": _safe_float_or_none(avg_drawdowns.get("drawdown_60d")),
        "volatility_20d": _safe_float_or_none(avg_volatility.get("volatility_20d")),
        "volatility_60d": _safe_float_or_none(avg_volatility.get("volatility_60d")),
        "amount_percentile_20d": _safe_float_or_none(avg_amount_percentiles.get("amount_percentile_20d")),
        "amount_percentile_60d": _safe_float_or_none(avg_amount_percentiles.get("amount_percentile_60d")),
    }
    missing = sorted([key for key, value in fact_values.items() if value is None])
    if missing:
        base.update(
            {
                "status": "degraded",
                "reason": "required_market_fact_missing",
                "missing_fields": missing,
                "input_facts": fact_values,
            }
        )
        return base
    risk_score = 0
    risk_reasons: list[str] = []
    recovery_reasons: list[str] = []
    ret3 = _safe_float(fact_values["ret_3d"], 0.0)
    ret10 = _safe_float(fact_values["ret_10d"], 0.0)
    ret20 = _safe_float(fact_values["ret_20d"], 0.0)
    ret60 = _safe_float(fact_values["ret_60d"], 0.0)
    drawdown20 = _safe_float(fact_values["drawdown_20d"], 0.0)
    drawdown60 = _safe_float(fact_values["drawdown_60d"], 0.0)
    volatility20 = _safe_float(fact_values["volatility_20d"], 0.0)
    volatility60 = _safe_float(fact_values["volatility_60d"], 0.0)
    amount20 = _safe_float(fact_values["amount_percentile_20d"], 0.0)
    if ret3 <= 0.0 and ret10 <= -0.02:
        risk_score += 2
        risk_reasons.append("multi_index_short_term_weak")
    elif ret20 <= -0.03 or ret60 <= -0.05:
        risk_score += 1
        risk_reasons.append("multi_index_medium_term_weak")
    if drawdown20 <= -0.05 or drawdown60 <= -0.08:
        risk_score += 1
        risk_reasons.append("multi_index_drawdown_pressure")
    if volatility20 >= 0.018 or volatility60 >= 0.020:
        risk_score += 1
        risk_reasons.append("multi_index_high_volatility")
    if amount20 <= 0.25 and ret20 <= 0.0:
        risk_score += 1
        risk_reasons.append("weak_return_with_low_amount_percentile")
    if ret20 >= 0.03 and drawdown20 >= -0.02 and amount20 >= 0.60:
        recovery_reasons.append("multi_index_recovery_with_amount_support")
    if risk_score >= 3:
        advice_level = "risk_reduce_shadow"
        shadow_cash = max(float(params.target_cash_ratio), 0.35)
        shadow_buy = min(float(params.max_daily_turnover_buy), 0.10)
        shadow_exposure = 0.65
        shadow_entry_delta_add = 0.05
    elif risk_score >= 2:
        advice_level = "caution_shadow"
        shadow_cash = max(float(params.target_cash_ratio), 0.25)
        shadow_buy = min(float(params.max_daily_turnover_buy), 0.12)
        shadow_exposure = 0.75
        shadow_entry_delta_add = 0.03
    elif risk_score == 1:
        advice_level = "watch_shadow"
        shadow_cash = float(params.target_cash_ratio)
        shadow_buy = float(params.max_daily_turnover_buy)
        shadow_exposure = None
        shadow_entry_delta_add = 0.01
    elif recovery_reasons:
        advice_level = "recovery_support_shadow"
        shadow_cash = float(params.target_cash_ratio)
        shadow_buy = float(params.max_daily_turnover_buy)
        shadow_exposure = None
        shadow_entry_delta_add = 0.0
    else:
        advice_level = "neutral_shadow"
        shadow_cash = float(params.target_cash_ratio)
        shadow_buy = float(params.max_daily_turnover_buy)
        shadow_exposure = None
        shadow_entry_delta_add = 0.0
    return {
        **base,
        "status": "ready",
        "reason": advice_level,
        "advice_level": advice_level,
        "risk_score": int(risk_score),
        "risk_reasons": risk_reasons,
        "recovery_reasons": recovery_reasons,
        "input_facts": fact_values,
        "current_policy_params": {
            "risk_level": str(params.risk_level),
            "target_cash_ratio": float(params.target_cash_ratio),
            "max_daily_turnover_buy": float(params.max_daily_turnover_buy),
            "entry_delta_score": float(params.entry_delta_score),
        },
        "shadow_suggestions": {
            "target_cash_ratio_shadow": float(shadow_cash),
            "max_daily_turnover_buy_shadow": float(shadow_buy),
            "max_gross_exposure_shadow": None if shadow_exposure is None else float(shadow_exposure),
            "entry_delta_score_add_shadow": float(shadow_entry_delta_add),
            "actions": {
                "raise_target_cash_ratio_shadow": bool(shadow_cash > float(params.target_cash_ratio) + 1e-12),
                "reduce_buy_budget_shadow": bool(shadow_buy < float(params.max_daily_turnover_buy) - 1e-12),
                "cap_total_position_shadow": shadow_exposure is not None,
                "raise_high_position_score_threshold_shadow": bool(shadow_entry_delta_add > 0.0),
            },
        },
        "evaluation_required": {
            "must_compare_before_formal_use": True,
            "primary_metrics": ["max_drawdown", "return_drawdown_ratio", "wrong_add_in_weak_market_count"],
            "stop_condition": "shadow_cannot_reduce_drawdown_or_wrong_adds_without_unacceptable_return_loss",
        },
    }
def _build_market_fact_shadow_advice_v2(
    *,
    market_fact_shadow_advice_v1: Mapping[str, object] | None,
    params: TradingPolicyParams,
) -> JsonDict:
    v1 = _safe_dict(market_fact_shadow_advice_v1)
    base: JsonDict = {
        "schema_version": "trading_policy_market_fact_shadow_advice_v2",
        "status": "skipped",
        "reason": "market_index_risk_facts_missing",
        "source": "diagnostics.trading_policy.market_fact_shadow_advice.input_facts",
        "facts_only": True,
        "used_for_behavior": False,
        "no_behavior_change": True,
        "forbidden_uses": ["orders", "positions", "rl_observation", "selector_registry"],
        "design_goal": "reduce_v1_return_drag_by_demoting_caution_and_requiring_extreme_risk_confluence",
    }
    if v1.get("status") != "ready":
        base.update(
            {
                "status": _safe_str(v1.get("status"), "skipped"),
                "reason": _safe_str(v1.get("reason"), "market_index_risk_facts_missing"),
            }
        )
        if isinstance(v1.get("missing_fields"), list):
            base["missing_fields"] = _safe_list(v1.get("missing_fields"))
        if isinstance(v1.get("input_facts"), dict):
            base["input_facts"] = _safe_dict(v1.get("input_facts"))
        return base
    fact_values = _safe_dict(v1.get("input_facts"))
    required = {
        "ret_3d",
        "ret_10d",
        "ret_20d",
        "ret_60d",
        "drawdown_20d",
        "drawdown_60d",
        "volatility_20d",
        "volatility_60d",
        "amount_percentile_20d",
        "amount_percentile_60d",
    }
    missing = sorted([key for key in required if _safe_float_or_none(fact_values.get(key)) is None])
    if missing:
        base.update(
            {
                "status": "degraded",
                "reason": "required_market_fact_missing",
                "missing_fields": missing,
                "input_facts": fact_values,
            }
        )
        return base
    ret3 = _safe_float(fact_values.get("ret_3d"), 0.0)
    ret10 = _safe_float(fact_values.get("ret_10d"), 0.0)
    ret20 = _safe_float(fact_values.get("ret_20d"), 0.0)
    ret60 = _safe_float(fact_values.get("ret_60d"), 0.0)
    drawdown20 = _safe_float(fact_values.get("drawdown_20d"), 0.0)
    drawdown60 = _safe_float(fact_values.get("drawdown_60d"), 0.0)
    volatility20 = _safe_float(fact_values.get("volatility_20d"), 0.0)
    volatility60 = _safe_float(fact_values.get("volatility_60d"), 0.0)
    amount20 = _safe_float(fact_values.get("amount_percentile_20d"), 0.0)
    amount60 = _safe_float(fact_values.get("amount_percentile_60d"), 0.0)
    recovery_support = bool(ret20 >= 0.03 and drawdown20 >= -0.02 and amount20 >= 0.60)
    repair_guard = bool(recovery_support or (ret60 > 0.03 and volatility20 < 0.018 and volatility60 < 0.020))
    severe_trend = bool(ret3 <= -0.01 and ret10 <= -0.03 and ret20 <= -0.04 and ret60 <= 0.0)
    severe_drawdown = bool(drawdown20 <= -0.06 or drawdown60 <= -0.10)
    high_stress = bool(volatility20 >= 0.022 or volatility60 >= 0.024)
    liquidity_weak = bool(amount20 <= 0.20 and amount60 <= 0.35 and ret20 <= -0.02)
    caution_diagnostic = bool((ret10 <= -0.025 and ret20 <= -0.03 and drawdown20 <= -0.05) or liquidity_weak)
    v1_level = _safe_str(v1.get("advice_level"), _safe_str(v1.get("reason"), "unknown"))
    reasons: list[str] = []
    if repair_guard:
        advice_level = "recovery_support_shadow_v2"
        reasons.append("repair_guard_blocks_risk_reduction")
    elif severe_trend and severe_drawdown and (high_stress or liquidity_weak):
        advice_level = "risk_reduce_shadow_v2_action"
        reasons.extend(["multi_index_severe_trend_confirmed", "drawdown_confirmed"])
        if high_stress:
            reasons.append("high_volatility_confirmed")
        if liquidity_weak:
            reasons.append("low_amount_confirmed")
    elif caution_diagnostic:
        advice_level = "caution_shadow_v2_diagnostic"
        reasons.append("caution_demoted_to_diagnostic")
    elif v1_level in {"watch_shadow", "caution_shadow", "risk_reduce_shadow"}:
        advice_level = "watch_shadow_v2_diagnostic"
        reasons.append("v1_risk_signal_not_confirmed_for_action")
    else:
        advice_level = "neutral_shadow_v2"
        reasons.append("no_confirmed_market_fact_risk")
    action_enabled = advice_level == "risk_reduce_shadow_v2_action"
    shadow_buy = float(params.max_daily_turnover_buy)
    if action_enabled:
        shadow_buy = float(max(0.0, min(float(params.max_daily_turnover_buy), float(params.max_daily_turnover_buy) * 0.80)))
    return {
        **base,
        "status": "ready",
        "reason": advice_level,
        "advice_level": advice_level,
        "v1_advice_level": v1_level,
        "risk_reasons": reasons,
        "input_facts": fact_values,
        "condition_readout": {
            "repair_guard": repair_guard,
            "recovery_support": recovery_support,
            "severe_trend": severe_trend,
            "severe_drawdown": severe_drawdown,
            "high_stress": high_stress,
            "liquidity_weak": liquidity_weak,
            "caution_diagnostic": caution_diagnostic,
        },
        "current_policy_params": {
            "risk_level": str(params.risk_level),
            "target_cash_ratio": float(params.target_cash_ratio),
            "max_daily_turnover_buy": float(params.max_daily_turnover_buy),
            "entry_delta_score": float(params.entry_delta_score),
        },
        "shadow_suggestions": {
            "target_cash_ratio_shadow": float(params.target_cash_ratio),
            "max_daily_turnover_buy_shadow": float(shadow_buy),
            "max_gross_exposure_shadow": None,
            "entry_delta_score_add_shadow": 0.0,
            "actions": {
                "raise_target_cash_ratio_shadow": False,
                "reduce_buy_budget_shadow": bool(action_enabled and shadow_buy < float(params.max_daily_turnover_buy) - 1e-12),
                "cap_total_position_shadow": False,
                "raise_high_position_score_threshold_shadow": False,
            },
        },
        "evaluation_required": {
            "must_compare_before_formal_use": True,
            "primary_metrics": ["total_return", "max_drawdown", "return_drawdown_ratio", "turnover"],
            "stop_condition": "v2_must_not_repeat_v1_return_drag",
        },
    }
def _build_market_fact_attack_quality_shadow_v3(
    *,
    market_regime_evidence: Mapping[str, object] | None,
    market_fact_shadow_advice_v1: Mapping[str, object] | None,
    params: TradingPolicyParams,
) -> JsonDict:
    evidence = _safe_dict(market_regime_evidence)
    v1 = _safe_dict(market_fact_shadow_advice_v1)
    base: JsonDict = {
        "schema_version": "trading_policy_market_fact_attack_quality_shadow_v3",
        "status": "skipped",
        "reason": "market_index_risk_facts_missing",
        "source": "diagnostics.trading_policy.market_fact_shadow_advice.input_facts",
        "facts_only": True,
        "used_for_behavior": False,
        "no_behavior_change": True,
        "forbidden_uses": ["orders", "positions", "rl_observation", "selector_registry"],
        "design_goal": "evaluate_attack_quality_permission_without_reducing_existing_positions",
    }
    if v1.get("status") != "ready":
        base.update(
            {
                "status": _safe_str(v1.get("status"), "skipped"),
                "reason": _safe_str(v1.get("reason"), "market_index_risk_facts_missing"),
            }
        )
        if isinstance(v1.get("missing_fields"), list):
            base["missing_fields"] = _safe_list(v1.get("missing_fields"))
        if isinstance(v1.get("input_facts"), dict):
            base["input_facts"] = _safe_dict(v1.get("input_facts"))
        return base
    fact_values = _safe_dict(v1.get("input_facts"))
    required = {
        "ret_3d",
        "ret_10d",
        "ret_20d",
        "ret_60d",
        "drawdown_20d",
        "volatility_20d",
        "amount_percentile_20d",
        "amount_percentile_60d",
    }
    missing = sorted([key for key in required if _safe_float_or_none(fact_values.get(key)) is None])
    if missing:
        base.update(
            {
                "status": "degraded",
                "reason": "required_market_fact_missing",
                "missing_fields": missing,
                "input_facts": fact_values,
            }
        )
        return base
    position_read = _safe_dict(evidence.get("position_cap_4_state_read"))
    multi = _safe_dict(evidence.get("multi_index_readonly_state"))
    if not multi and isinstance(evidence.get("multi_index_read"), dict):
        multi = _safe_dict(evidence.get("multi_index_read"))
    bucket_4_state = _safe_str(position_read.get("bucket_4_state"), _safe_str(multi.get("bucket_4_state"), "unknown")).lower()
    if bucket_4_state not in {"strong", "normal", "short_risk", "extreme_risk"}:
        bucket_4_state = "unknown"
    ret3 = _safe_float(fact_values.get("ret_3d"), 0.0)
    ret10 = _safe_float(fact_values.get("ret_10d"), 0.0)
    ret20 = _safe_float(fact_values.get("ret_20d"), 0.0)
    ret60 = _safe_float(fact_values.get("ret_60d"), 0.0)
    drawdown20 = _safe_float(fact_values.get("drawdown_20d"), 0.0)
    volatility20 = _safe_float(fact_values.get("volatility_20d"), 0.0)
    amount20 = _safe_float(fact_values.get("amount_percentile_20d"), 0.0)
    amount60 = _safe_float(fact_values.get("amount_percentile_60d"), 0.0)
    amount_best = float(max(amount20, amount60))
    attack_support = bool(
        bucket_4_state in {"strong", "normal"}
        and ret20 > 0.0
        and amount_best >= 0.80
        and volatility20 <= 0.018
    )
    attack_probe = bool(
        not attack_support
        and bucket_4_state in {"strong", "normal"}
        and ret20 > 0.0
        and amount_best >= 0.70
        and volatility20 <= 0.014
    )
    recovery_support = bool(ret20 >= 0.03 and drawdown20 >= -0.02 and amount20 >= 0.60)
    pullback_in_uptrend = bool(ret60 > 0.03 and ret20 < -0.02 and drawdown20 > -0.07 and volatility20 < 0.018)
    weak_no_accelerate = bool(bucket_4_state == "short_risk" and ret10 <= 0.0 and ret20 <= 0.0 and amount20 <= 0.35)
    extreme_repair_probe = bool(
        bucket_4_state == "extreme_risk"
        and amount20 >= 0.60
        and (ret3 > 0.0 or volatility20 > 0.014)
    )
    extreme_observe = bool(bucket_4_state == "extreme_risk" and not extreme_repair_probe)
    reasons: list[str] = []
    if attack_support:
        advice_level = "attack_support_v3"
        reasons.extend(["positive_ret20", "high_amount_percentile", "volatility_not_excessive"])
    elif attack_probe:
        advice_level = "attack_probe_v3_diagnostic"
        reasons.extend(["positive_ret20", "moderate_high_amount_with_low_volatility"])
    elif weak_no_accelerate:
        advice_level = "weak_no_accelerate_v3"
        reasons.extend(["short_risk_weak_trend", "low_amount_percentile"])
    elif extreme_repair_probe:
        advice_level = "extreme_repair_probe_v3"
        reasons.extend(
            [
                "extreme_risk_default_observe",
                "repair_probe_only_after_amount_repair",
            ]
        )
    elif extreme_observe:
        advice_level = "extreme_observe_v3"
        reasons.extend(
            [
                "extreme_risk_default_observe",
                "not_enough_repair_evidence",
            ]
        )
    elif pullback_in_uptrend:
        advice_level = "pullback_in_uptrend_v3_diagnostic"
        reasons.extend(["uptrend_pullback_not_a_reduce_risk_signal"])
    elif recovery_support:
        advice_level = "recovery_support_v3_diagnostic"
        reasons.extend(["recovery_support_demoted_to_diagnostic"])
    else:
        advice_level = "neutral_shadow_v3"
        reasons.extend(["no_attack_quality_permission"])
    max_buy_shadow = float(params.max_daily_turnover_buy)
    extra_buy_budget_add = 0.0
    if attack_support:
        max_buy_shadow = float(min(1.0, max_buy_shadow + min(0.03, max_buy_shadow * 0.15)))
        extra_buy_budget_add = float(max(0.0, max_buy_shadow - float(params.max_daily_turnover_buy)))
    return {
        **base,
        "status": "ready",
        "reason": advice_level,
        "advice_level": advice_level,
        "risk_reasons": reasons,
        "input_facts": fact_values,
        "condition_readout": {
            "bucket_4_state": str(bucket_4_state),
            "amount_percentile_best": float(amount_best),
            "attack_support": bool(attack_support),
            "attack_probe": bool(attack_probe),
            "recovery_support_diagnostic": bool(recovery_support),
            "pullback_in_uptrend_diagnostic": bool(pullback_in_uptrend),
            "weak_no_accelerate": bool(weak_no_accelerate),
            "extreme_repair_probe": bool(extreme_repair_probe),
            "extreme_observe": bool(extreme_observe),
            "extreme_risk_default_mode": "observe_only_until_repair_evidence",
        },
        "current_policy_params": {
            "risk_level": str(params.risk_level),
            "target_cash_ratio": float(params.target_cash_ratio),
            "max_daily_turnover_buy": float(params.max_daily_turnover_buy),
            "entry_delta_score": float(params.entry_delta_score),
        },
        "shadow_suggestions": {
            "target_cash_ratio_shadow": float(params.target_cash_ratio),
            "max_daily_turnover_buy_shadow": float(max_buy_shadow),
            "max_daily_turnover_buy_add_shadow": float(extra_buy_budget_add),
            "max_gross_exposure_shadow": None,
            "entry_delta_score_add_shadow": 0.0,
            "actions": {
                "allow_extra_buy_acceleration_shadow": bool(attack_support),
                "release_idle_cash_buffer_shadow": bool(attack_support),
                "block_extra_buy_acceleration_shadow": bool(weak_no_accelerate),
                "probe_extreme_repair_shadow": bool(extreme_repair_probe),
                "reduce_existing_position_shadow": False,
                "raise_target_cash_ratio_shadow": False,
                "reduce_buy_budget_shadow": False,
                "cap_total_position_shadow": False,
                "raise_high_position_score_threshold_shadow": False,
            },
            "extreme_risk_semantics": {
                "default_mode": "observe_only",
                "formal_buy_acceleration_allowed": False,
                "requires_repair_evidence_for_probe": True,
            },
        },
        "evaluation_required": {
            "must_compare_before_formal_use": True,
            "primary_metrics": [
                "total_return",
                "max_drawdown",
                "idle_cash",
                "buy_budget_usage",
                "turnover",
                "wrong_accelerated_buy_count",
            ],
            "stop_condition": "v3_must_improve_cash_deployment_without_material_drawdown_or_turnover_harm",
        },
    }
def _load_structure_intent_fullscope_map() -> tuple[dict[str, JsonDict], JsonDict]:
    payload = _try_read_json(STRUCTURE_INTENT_FULLSCOPE_LAST_PATH)
    if not isinstance(payload, dict):
        return {}, {
            "status": "missing",
            "reason": "structure_intent_fullscope_missing",
            "source_path": str(STRUCTURE_INTENT_FULLSCOPE_LAST_PATH).replace("\\", "/"),
        }
    results = _safe_dict(payload.get("results"))
    windows = _safe_list(results.get("windows"))
    if not windows:
        return {}, {
            "status": "missing",
            "reason": "structure_intent_fullscope_windows_missing",
            "source_path": str(STRUCTURE_INTENT_FULLSCOPE_LAST_PATH).replace("\\", "/"),
        }
    latest = _safe_dict(windows[-1])
    symbol_map = _safe_dict(latest.get("symbol_readout_map"))
    return (
        {str(sym): _safe_dict(row) for sym, row in symbol_map.items() if isinstance(row, dict)},
        {
            "status": str(latest.get("status") or payload.get("status") or ""),
            "trade_date": str(latest.get("trade_date") or ""),
            "symbol_scope": "stock_daily_symbols",
            "source_path": str(STRUCTURE_INTENT_FULLSCOPE_LAST_PATH).replace("\\", "/"),
            "research_only": bool(payload.get("research_only", True)),
            "formal_use_allowed": bool(payload.get("formal_use_allowed", False)),
        },
    )
def _load_market_breadth_read() -> JsonDict:
    payload = _try_read_json(MARKET_BREADTH_LAST_PATH)
    if not isinstance(payload, dict):
        return {
            "status": "missing",
            "reason": "market_breadth_missing",
            "source_path": str(MARKET_BREADTH_LAST_PATH).replace("\\", "/"),
            "breadth": None,
        }
    return {
        "status": str(payload.get("status") or ""),
        "reason": str(payload.get("reason") or ""),
        "source_trade_date": str(payload.get("source_trade_date") or ""),
        "source_path": str(MARKET_BREADTH_LAST_PATH).replace("\\", "/"),
        "breadth": _safe_float_or_none(payload.get("breadth")),
        "health_state": str(payload.get("health_state") or ""),
        "no_behavior_change": bool(payload.get("no_behavior_change", True)),
    }
def _build_continuation_policy_v1(
    *,
    as_of_date: str,
    signals: Mapping[str, Mapping[str, object]],
    shares_by_symbol: Mapping[str, float],
    market_regime_evidence: Mapping[str, object] | None,
) -> JsonDict:
    structure_map, structure_meta = _load_structure_intent_fullscope_map()
    breadth_read = _load_market_breadth_read()
    market_regime_payload: Mapping[str, object] = market_regime_evidence or {}
    bucket_read = _safe_dict(market_regime_payload.get("position_cap_4_state_read"))
    breadth_value = _safe_float_or_none(breadth_read.get("breadth"))
    held_symbols = {str(sym) for sym, qty in (shares_by_symbol or {}).items() if _safe_float(qty, 0.0) > 0.0}
    per_symbol: JsonDict = {}
    out: JsonDict = {
        "schema_version": CONTINUATION_POLICY_SCHEMA_VERSION,
        "business_strategy_version": "v3.2",
        "business_strategy_definition": (
            "v3.1 高置信字段从买入加速重定向到仓位管理 / 持仓续航 / 止盈节奏的收敛版"
        ),
        "history_read_compatibility": {
            "legacy_top_level_alias": CONTINUATION_POLICY_LEGACY_DIAGNOSTIC_KEY,
            "legacy_top_level_alias_new_write_stopped": True,
            "legacy_per_symbol_shadow_fields_retained": True,
            "history_read_scope": "historical_plan_readback_only",
        },
        "status": "ready",
        "as_of_date": str(as_of_date or ""),
        "used_for_behavior": False,
        "no_behavior_change": True,
        "research_only": False,
        "formal_use_allowed": False,
        "formal_use_scope": CONTINUATION_POLICY_DIAGNOSTIC_ONLY_SCOPE,
        "protected_behavior_scope": {
            "allowed": [],
            "forbidden": [
                "new_buy",
                "increase_position",
                "override_explicit_sell",
                "override_stop_loss",
                "override_risk_hard_limits",
                "selector_registry",
                "rl_observation",
                "rl_reward",
                "rl_training_label",
            ],
        },
        "design_mode": "stable_dual_threshold_watch_version",
        "parameterization_mode": "stable_not_market_4state_specific",
        "thresholds": {
            "strong_confirmed_continuation": {
                "pullback_quality_gte": 0.45,
                "distribution_risk_score_lte": 0.30,
                "breadth_gte": 0.72,
            },
            "normal_watch_continuation": {
                "pullback_quality_gte": 0.45,
                "distribution_risk_score_lte": 0.30,
                "breadth_gte": 0.70,
            },
        },
        "market_regime_4state_context": {
            "bucket_4_state": _safe_str(bucket_read.get("bucket_4_state"), "unknown"),
            "risk_floor_state": _safe_str(bucket_read.get("risk_floor_state"), ""),
            "source": _safe_str(bucket_read.get("source"), "position_cap_4_state_read"),
            "used_for_behavior": bool(bucket_read.get("used_for_behavior")),
            "parameter_override_applied": False,
        },
        "market_breadth_read": dict(breadth_read),
        "structure_source": dict(structure_meta),
        "per_symbol": per_symbol,
    }
    if structure_meta.get("status") not in {"ready", "partial"}:
        out["status"] = "degraded"
        out["reason"] = "structure_intent_fullscope_unavailable"
    if breadth_value is None:
        out["status"] = "degraded"
        out["reason"] = "market_breadth_unavailable"
    strong_confirmed_count = 0
    candidate_watch_count = 0
    hold_extension_count = 0
    take_profit_slowdown_count = 0
    reduce_slowdown_count = 0
    strong_confirmed_symbols: list[str] = []
    candidate_watch_symbols: list[str] = []
    for sym in held_symbols:
        structure_row = _safe_dict(structure_map.get(sym))
        scores = _safe_dict(structure_row.get("structure_scores"))
        pullback = _safe_float_or_none(scores.get("pullback_quality"))
        distribution = _safe_float_or_none(scores.get("distribution_risk_score"))
        reasons: list[str] = []
        status = "blocked"
        hold_extension = False
        take_profit_slowdown = False
        reduce_slowdown = False
        tier = "not_ready"
        tier_label = "not_ready"
        tier_thresholds: dict[str, float] | None = None
        if pullback is None or distribution is None or breadth_value is None:
            status = "insufficient_evidence"
            reasons.append("missing_structure_or_market_fact")
        else:
            if pullback >= 0.45:
                reasons.append("pullback_quality_strong")
            else:
                reasons.append("pullback_quality_not_enough")
            if distribution <= 0.30:
                reasons.append("distribution_risk_low")
            else:
                reasons.append("distribution_risk_too_high")
            if breadth_value >= 0.72:
                reasons.append("market_breadth_strong_confirmed")
            elif breadth_value >= 0.70:
                reasons.append("market_breadth_candidate_watch")
            else:
                reasons.append("market_breadth_not_supportive")
            if pullback >= 0.45 and distribution <= 0.30 and breadth_value >= 0.72:
                status = "ready"
                hold_extension = True
                take_profit_slowdown = True
                reduce_slowdown = True
                tier = CONTINUATION_POLICY_STRONG_TIER
                tier_label = CONTINUATION_POLICY_STRONG_TIER_LABEL
                tier_thresholds = {
                    "pullback_quality_gte": 0.45,
                    "distribution_risk_score_lte": 0.30,
                    "breadth_gte": 0.72,
                }
                reasons.append("continuation_strong_confirmed")
                strong_confirmed_count += 1
                hold_extension_count += 1
                take_profit_slowdown_count += 1
                reduce_slowdown_count += 1
                strong_confirmed_symbols.append(str(sym))
            elif pullback >= 0.45 and distribution <= 0.30 and breadth_value >= 0.70:
                status = "watch"
                take_profit_slowdown = True
                reduce_slowdown = True
                tier = CONTINUATION_POLICY_WATCH_TIER
                tier_label = CONTINUATION_POLICY_WATCH_TIER_LABEL
                tier_thresholds = {
                    "pullback_quality_gte": 0.45,
                    "distribution_risk_score_lte": 0.30,
                    "breadth_gte": 0.70,
                }
                reasons.append("continuation_normal_watch")
                candidate_watch_count += 1
                take_profit_slowdown_count += 1
                reduce_slowdown_count += 1
                candidate_watch_symbols.append(str(sym))
        formal_behavior_eligible = _is_continuation_take_profit_slowdown_eligible(
            tier=tier,
            take_profit_slowdown_signal=take_profit_slowdown,
        )
        candidate_formal_behavior_eligible = bool(formal_behavior_eligible)
        per_symbol[str(sym)] = {
            "symbol": str(sym),
            "hold_extension_policy_signal": bool(hold_extension),
            "take_profit_slowdown_policy_signal": bool(take_profit_slowdown),
            "reduce_slowdown_policy_signal": bool(reduce_slowdown),
            "continuation_policy_status": str(status),
            "policy_reason_codes": reasons,
            "continuation_policy_tier": str(tier),
            "continuation_policy_tier_label": str(tier_label),
            "continuation_policy_tier_thresholds": dict(tier_thresholds or {}),
            "formal_behavior_eligible": False,
            "formal_behavior_scope": CONTINUATION_POLICY_DIAGNOSTIC_ONLY_SCOPE,
            "candidate_formal_behavior_eligible": bool(candidate_formal_behavior_eligible),
            "candidate_formal_behavior_scope": (
                CONTINUATION_POLICY_TAKE_PROFIT_SCOPE
                if candidate_formal_behavior_eligible
                else CONTINUATION_POLICY_DIAGNOSTIC_ONLY_SCOPE
            ),
            # Legacy names retained for existing UI/research consumers.
            "hold_extension_shadow": bool(hold_extension),
            "take_profit_slowdown_shadow": bool(take_profit_slowdown),
            "reduce_slowdown_shadow": bool(reduce_slowdown),
            "continuation_shadow_status": str(status),
            "shadow_reason_codes": reasons,
            "continuation_shadow_tier": str(tier),
            "continuation_shadow_tier_label": str(tier_label),
            "continuation_shadow_tier_thresholds": dict(tier_thresholds or {}),
            "structure_readout": {
                "pullback_quality": pullback,
                "distribution_risk_score": distribution,
                "source_trade_date": str(structure_row.get("trade_date") or structure_meta.get("trade_date") or ""),
            },
            "current_signal_score": _pick_score(signals.get(sym)),
        }
    out["summary"] = {
        "held_symbol_count": int(len(held_symbols)),
        "continuation_ready_count": int(strong_confirmed_count),
        "strong_confirmed_count": int(strong_confirmed_count),
        "candidate_watch_count": int(candidate_watch_count),
        "hold_extension_ready_count": int(hold_extension_count),
        "take_profit_slowdown_count": int(take_profit_slowdown_count),
        "reduce_slowdown_count": int(reduce_slowdown_count),
        "strong_confirmed_symbols": sorted(strong_confirmed_symbols),
        "candidate_watch_symbols": sorted(candidate_watch_symbols),
    }
    return out
def derive_policy_params(
    *,
    market_env_evidence: Mapping[str, object] | None,
    market_regime_evidence: Mapping[str, object] | None = None,
    policy_config_override: Mapping[str, object] | None = None,
) -> tuple[TradingPolicyParams, JsonDict, JsonDict]:
    if isinstance(policy_config_override, Mapping) and policy_config_override:
        cfg = _safe_dict(policy_config_override)
        cfg_diag: JsonDict = {"status": "success", "reason": "override"}
    else:
        cfg, cfg_diag = _load_policy_config()
    policy_version = _safe_str(cfg.get("policy_version"), "tp_policy_v1_formal_20260522")
    behavior_gate = evaluate_market_env_behavior_gate(market_env_evidence)
    risk_level, risk_level_source, market_regime_diag = _infer_risk_level(
        market_env_evidence,
        behavior_gate=behavior_gate,
        market_regime_evidence=market_regime_evidence,
    )
    defaults = _safe_dict(cfg.get("risk_level_defaults"))
    bucket = _safe_dict(defaults.get(risk_level))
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
    diag: JsonDict = {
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
            else "built_in_baseline_defaults",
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
    market_fact_shadow_advice = _build_market_fact_shadow_advice(
        market_regime_evidence=market_regime_evidence,
        params=params,
    )
    diag["market_fact_shadow_advice"] = market_fact_shadow_advice
    diag["market_fact_shadow_advice_v2"] = _build_market_fact_shadow_advice_v2(
        market_fact_shadow_advice_v1=market_fact_shadow_advice,
        params=params,
    )
    diag["market_fact_attack_quality_shadow_v3"] = _build_market_fact_attack_quality_shadow_v3(
        market_regime_evidence=market_regime_evidence,
        market_fact_shadow_advice_v1=market_fact_shadow_advice,
        params=params,
    )
    return params, diag, cfg
def _compute_trend_evidence(
    closes: list[float] | None,
    *,
    short_ma_days: int,
    long_ma_days: int,
    min_bars: int,
) -> JsonDict:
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


def evaluate_stop_loss_signal(
    *,
    symbol: str,
    cost_price: float,
    current_price: float,
    market_env: str | None = None,
    closes: list[float] | None = None,
    plan_context: str = "team",
    policy_config_override: Mapping[str, object] | None = None,
) -> JsonDict:
    """Return a single-symbol, read-only TradingPolicy stop-loss fact."""
    out: JsonDict = {
        "status": "skipped",
        "signal": "hold",
        "baseline_price": "cost_price",
        "symbol": str(symbol),
        "plan_context": str(plan_context or "team"),
    }
    try:
        cost = _safe_float(cost_price, 0.0)
        price = _safe_float(current_price, 0.0)
        if cost <= 0.0 or price <= 0.0:
            out["reason"] = "invalid_price"
            return out
        effective_plan_context = _canonical_formal_plan_context(_safe_str(plan_context, "team"))
        if effective_plan_context != "team":
            out["reason"] = "unsupported_plan_context_formal_boundary"
            return out
        # RL supplies an immutable per-run policy snapshot. Stop-loss evaluation only
        # consumes that raw configuration, not the derived portfolio policy diagnostics.
        if isinstance(policy_config_override, Mapping) and policy_config_override:
            raw_cfg = _safe_dict(policy_config_override)
        else:
            _params, _params_diag, raw_cfg = derive_policy_params(
                market_env_evidence={"environment": str(market_env or "unknown")},
                policy_config_override=None,
            )
        sl_raw = raw_cfg.get("stop_loss_policy") if isinstance(raw_cfg, dict) else None
        if not isinstance(sl_raw, dict) or not bool(sl_raw.get("enabled", False)):
            out["reason"] = "disabled"
            return out
        lookback_days = _safe_int(sl_raw.get("lookback_days"), 60)
        min_bars = _safe_int(sl_raw.get("min_bars"), 20)
        tw = _safe_dict(sl_raw.get("trend_windows"))
        short_ma_days = _safe_int(tw.get("short_ma_days"), 5)
        long_ma_days = _safe_int(tw.get("long_ma_days"), 20)
        ladders_raw = sl_raw.get("severity_ladders")
        ladders: list[JsonDict] = []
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
        ladders.sort(key=lambda r: _safe_float(r.get("loss_pct"), 0.0))
        if not ladders:
            out["reason"] = "missing_ladders"
            return out
        env = _safe_str(market_env, "unknown")
        ctx = _safe_dict(sl_raw.get("thresholds_by_context"))
        ctx2 = _safe_dict(ctx.get(str(effective_plan_context or "team")))
        env_cfg = _safe_dict(ctx2.get(str(env)))
        if not env_cfg:
            env_cfg = _safe_dict(ctx2.get("default"))
        mult = _safe_float(env_cfg.get("loss_pct_multiplier"), 1.0)
        mult = float(max(0.5, min(2.0, mult)))
        loss_pct = float((price - cost) / cost)
        out.update(
            {
                "status": "success",
                "loss_pct": float(loss_pct),
                "market_env": str(env),
                "threshold_multiplier": float(mult),
                "lookback_days": int(lookback_days),
            }
        )
        if loss_pct >= 0.0:
            out["reason"] = "not_loss"
            return out
        trend = _compute_trend_evidence(
            closes,
            short_ma_days=short_ma_days,
            long_ma_days=long_ma_days,
            min_bars=min_bars,
        )
        severity_name = ""
        sell_fraction = 0.0
        abs_loss = float(-loss_pct)
        for rule in ladders:
            thr = _safe_float(rule.get("loss_pct"), 0.0) * float(mult)
            if abs_loss >= thr:
                severity_name = _safe_str(rule.get("name"), "")
                sell_fraction = _safe_float(rule.get("sell_fraction"), 0.0)
        if not severity_name or sell_fraction <= 0.0:
            out["reason"] = "below_threshold"
            out["trend_evidence"] = dict(trend)
            return out
        if severity_name in {"medium", "severe"} and not bool(trend.get("downtrend", False)):
            severity_name = "mild"
            sell_fraction = 1.0 / 3.0
            for rule in ladders:
                if _safe_str(rule.get("name"), "") == "mild":
                    sell_fraction = _safe_float(rule.get("sell_fraction"), sell_fraction)
                    break
        out.update(
            {
                "signal": "stop_loss",
                "reason": "triggered",
                "severity": str(severity_name),
                "sell_fraction": float(sell_fraction),
                "trend_evidence": dict(trend),
            }
        )
        return out
    except TRADING_POLICY_READONLY_EXCEPTIONS as exc:
        out["status"] = "error"
        out["reason"] = f"stop_loss_error:{exc}"
        return out


def apply_trading_policy(
    *,
    as_of_date: str,
    cfg: TradingPolicyExecutionConfig,
    signals: Mapping[str, Mapping[str, object]],
    market_env_evidence: Mapping[str, object] | None,
    market_regime_evidence: Mapping[str, object] | None = None,
    portfolio: Mapping[str, object],
    shares_by_symbol: dict[str, float],
    cost_price_by_symbol: dict[str, float] | None = None,
    closes_by_symbol: dict[str, list[float]] | None = None,
    plan_context: str = "team",
    per_name_cap: float | None = None,
    policy_config_override: Mapping[str, object] | None = None,
    explicit_seat_exit_weight: Mapping[str, float] | None = None,
) -> tuple[SignalsBySymbol, JsonDict]:
    """Apply TradingPolicy to produce adjusted target positions (weights).
    Notes:
    - Deterministic; local-only; facts-only diagnostics.
    - Does not create/execute trades; it only adjusts target weights.
    - Formal behavior is locked to the canonical default/team plan boundary.
      Non-default/team callers must fail closed and keep their evidence-only rows unchanged.
    """
    out_diag: JsonDict = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "schema_version": 1,
        "policy_version": "tp_policy_v1_formal_20260522",
    }
    requested_plan_context = _safe_str(plan_context, "team")
    effective_plan_context = _canonical_formal_plan_context(requested_plan_context)
    formal_boundary: JsonDict = {
        "requested_plan_context": str(requested_plan_context),
        "effective_plan_context": str(effective_plan_context or "unsupported"),
        "allowed_plan_contexts": sorted(_FORMAL_TRADING_POLICY_PLAN_CONTEXT_ALIASES.keys()),
    }
    out_diag["formal_boundary"] = formal_boundary
    if effective_plan_context != "team":
        out_diag["reason"] = "unsupported_plan_context_formal_boundary"
        out_diag["no_behavior_change"] = True
        formal_boundary["behavior_applied"] = False
        return _copy_signals(signals), out_diag
    if not isinstance(signals, Mapping) or not signals:
        out_diag["reason"] = "no_signals"
        formal_boundary["behavior_applied"] = False
        return _copy_signals(signals), out_diag
    formal_boundary["behavior_applied"] = True
    params, params_diag, raw_cfg = derive_policy_params(
        market_env_evidence=market_env_evidence,
        market_regime_evidence=market_regime_evidence,
        policy_config_override=policy_config_override,
    )
    out_diag.update(params_diag)
    thresholds = _safe_dict(out_diag.get("thresholds"))
    budgets = _safe_dict(out_diag.get("budgets"))
    out_diag["thresholds"] = thresholds
    out_diag["budgets"] = budgets
    continuation_policy_v1 = _build_continuation_policy_v1(
        as_of_date=str(as_of_date),
        signals=signals,
        shares_by_symbol=shares_by_symbol,
        market_regime_evidence=market_regime_evidence,
    )
    out_diag[CONTINUATION_POLICY_DIAGNOSTIC_KEY] = dict(continuation_policy_v1)
    continuation_diag = _safe_dict(out_diag.get(CONTINUATION_POLICY_DIAGNOSTIC_KEY))
    continuation_per_symbol = _safe_dict(continuation_diag.get("per_symbol"))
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
    held_scores: list[float] = []
    for sym in cur_w.keys():
        picked = _pick_score_or_none((signals or {}).get(str(sym)))
        if picked is None:
            continue
        held_scores.append(float(picked))
    held_scores_sorted = sorted([float(x) for x in held_scores if x is not None])
    if held_scores_sorted:
        q20 = held_scores_sorted[max(0, int(0.2 * (len(held_scores_sorted) - 1)))]
    else:
        q20 = 0.0
    entry_threshold_raw = float(max(0.0, float(q20) + float(params.entry_delta_score)))
    entry_threshold = float(min(float(POLICY_ENTRY_SCORE_CEILING), float(entry_threshold_raw)))
    # Pre-policy snapshot for tuning/debugging (small, replayable).
    pre_policy_signals: list[JsonDict] = []
    for sym, meta in (signals or {}).items():
        try:
            pre_policy_signals.append(
                {
                    "symbol": str(sym),
                    "target_position": float(_safe_float((meta or {}).get("target_position"), 0.0)),
                    "score": float(scores.get(str(sym), 0.0)),
                }
            )
        except TRADING_POLICY_READONLY_EXCEPTIONS:
            continue
    out_diag.setdefault("pre_policy_signals", pre_policy_signals[:50])
    # Build desired target weights:
    # - explicit upstream exits (sell or target_position=0) must not be re-grown;
    # - explicit held keep/reduce rows without a repeated numeric target still reference current weight;
    # - missing held rows remain soft carry-forward candidates so current holdings do not disappear
    #   before gross-cap / turnover logic can decide whether they survive;
    # - entry threshold remains diagnostics-only so formal behavior preserves upstream new-buy intent.
    desired: dict[str, float] = {}
    missing_signal_carry_forward_soft_symbols: set[str] = set()
    entry_threshold_candidate_reject_symbols: list[str] = []
    explicit_force_sell_symbols: set[str] = set()
    for sym, meta in (signals or {}).items():
        s = _safe_str(sym)
        if not s:
            continue
        row = meta if isinstance(meta, dict) else {}
        raw_tp = _safe_float((row or {}).get("target_position"), 0.0)
        signal_action = _safe_str((row or {}).get("signal_action"), "").lower()
        seat_action_mode = _safe_str((row or {}).get("seat_action_mode"), "").lower()
        is_held = s in cur_w and cur_w.get(s, 0.0) > 0.0
        explicit_target_zero = bool("target_position" in row and raw_tp <= 0.0)
        explicit_held_reference_target = bool(
            is_held
            and "target_position" not in row
            and (
                signal_action in {"hold", "keep", "held_keep", "reduce", "held_reduce"}
                or seat_action_mode in {"held_keep", "held_reduce"}
            )
        )
        if signal_action == "sell" or (is_held and explicit_target_zero):
            desired[s] = 0.0
            explicit_force_sell_symbols.add(str(s))
            continue
        if explicit_held_reference_target:
            desired[s] = float(cur_w.get(s, 0.0))
            continue
        if raw_tp <= 0.0:
            continue
        cand_score = float(scores.get(s, 0.0))
        if (not is_held) and cand_score < entry_threshold:
            entry_threshold_candidate_reject_symbols.append(str(s))
        desired[s] = float(raw_tp)
    for sym, current_weight in cur_w.items():
        if sym in desired or sym in signals:
            continue
        if float(current_weight) <= 0.0:
            continue
        desired[str(sym)] = float(current_weight)
        missing_signal_carry_forward_soft_symbols.add(str(sym))
    thresholds["entry_threshold_raw_before_ceiling"] = float(entry_threshold_raw)
    thresholds["entry_threshold_ceiling"] = float(POLICY_ENTRY_SCORE_CEILING)
    thresholds["entry_threshold_ceiling_applied"] = bool(
        float(entry_threshold_raw) > float(POLICY_ENTRY_SCORE_CEILING) + 1e-12
    )
    thresholds["entry_threshold_effective"] = float(entry_threshold)
    thresholds["entry_threshold_behavior"] = {
        "status": "diagnostic_only",
        "reason": "formal_behavior_retired",
        "used_for_behavior": False,
        "no_behavior_change": True,
        "candidate_reject_count": int(len(entry_threshold_candidate_reject_symbols)),
        "candidate_reject_symbols": sorted(entry_threshold_candidate_reject_symbols),
    }
    effects: JsonDict = {
        "entry_rejected": 0,
        "entry_threshold_candidate_rejected": int(len(entry_threshold_candidate_reject_symbols)),
        "entry_threshold_candidate_reject_symbols": sorted(entry_threshold_candidate_reject_symbols),
        "held_symbols": int(len(cur_w)),
        "signal_symbols": int(len(signals)),
    }
    out_diag["effects"] = effects
    # Caps.
    max_pos = _safe_float(getattr(cfg, "max_position_size", 0.1), 0.1)
    if per_name_cap is not None and per_name_cap >= 0.0:
        max_pos = float(min(max_pos, float(per_name_cap)))
    max_position_capped_symbols: set[str] = set()
    for sym in list(desired.keys()):
        desired_weight_before_cap = float(desired.get(sym, 0.0))
        if desired_weight_before_cap > float(max_pos) + 1e-12:
            max_position_capped_symbols.add(str(sym))
        desired[sym] = float(min(desired_weight_before_cap, float(max_pos)))
    # Take-profit ladder is diagnostics-only: preserve candidate readback, but do
    # not let the account layer rewrite held winners via a generic sell-wins rule.
    missing_cost = 0
    tp_candidate_reduce_symbols: list[str] = []
    tp_candidate_slowdown_symbols: list[str] = []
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
        continuation_row = _safe_dict(continuation_per_symbol.get(sym))
        continuation_tier = _safe_str(
            continuation_row.get("continuation_policy_tier")
            or continuation_row.get("continuation_shadow_tier"),
            "not_ready",
        )
        take_profit_slowdown_signal = bool(
            continuation_row.get(
                "take_profit_slowdown_policy_signal",
                continuation_row.get("take_profit_slowdown_shadow"),
            )
        )
        candidate_formal_behavior_eligible = bool(
            continuation_row.get(
                "candidate_formal_behavior_eligible",
                continuation_row.get(
                    "formal_behavior_eligible",
                    _is_continuation_take_profit_slowdown_eligible(
                        tier=continuation_tier,
                        take_profit_slowdown_signal=take_profit_slowdown_signal,
                    ),
                ),
            )
        )
        best_sf_effective = float(best_sf)
        if (
            continuation_tier == CONTINUATION_POLICY_STRONG_TIER
            and take_profit_slowdown_signal
            and candidate_formal_behavior_eligible
        ):
            best_sf_effective = float(max(0.0, min(best_sf, best_sf * 0.5)))
        desired_target = float(desired.get(sym, cur_weight))
        reduced = float(cur_weight) * float(max(0.0, 1.0 - best_sf_effective))
        if reduced < desired_target - 1e-12:
            tp_candidate_reduce_symbols.append(str(sym))
            if best_sf_effective < best_sf - 1e-12:
                tp_candidate_slowdown_symbols.append(str(sym))
    thresholds["take_profit_ladder_behavior"] = {
        "status": "diagnostic_only",
        "reason": "formal_behavior_retired",
        "used_for_behavior": False,
        "no_behavior_change": True,
        "candidate_reduce_symbols": sorted(tp_candidate_reduce_symbols),
        "candidate_reduce_count": int(len(tp_candidate_reduce_symbols)),
        "candidate_slowdown_symbols": sorted(tp_candidate_slowdown_symbols),
        "candidate_slowdown_count": int(len(tp_candidate_slowdown_symbols)),
    }
    effects["take_profit_applied_symbols"] = 0
    effects["take_profit_missing_cost_price_symbols"] = int(missing_cost)
    effects["take_profit_candidate_reduced_symbols"] = sorted(tp_candidate_reduce_symbols)
    effects["take_profit_candidate_reduced_count"] = int(len(tp_candidate_reduce_symbols))
    effects["take_profit_slowdown_applied_symbols"] = 0
    effects["take_profit_slowdown_symbol_list"] = []
    effects["take_profit_slowdown_candidate_symbols"] = sorted(tp_candidate_slowdown_symbols)
    effects["take_profit_slowdown_candidate_count"] = int(len(tp_candidate_slowdown_symbols))
    # Stop-loss ladder (rule-based, deterministic). Stop-loss sells are treated as
    # "forced sells" and are NOT limited by the max_daily_turnover_sell budget.
    stop_loss_diag: JsonDict = {"status": "skipped", "reason": "disabled"}
    forced_sell_symbols: set[str] = set(explicit_force_sell_symbols)
    try:
        sl_raw = raw_cfg.get("stop_loss_policy") if isinstance(raw_cfg, dict) else None
        if isinstance(sl_raw, dict) and bool(sl_raw.get("enabled", False)):
            stop_loss_diag_applied_symbols: list[str] = []
            stop_loss_diag_per_symbol: JsonDict = {}
            stop_loss_diag_data_warnings: list[str] = []
            stop_loss_diag = {
                "status": "success",
                "baseline_price": str(sl_raw.get("baseline_price") or "cost_price"),
                "plan_context": str(effective_plan_context or "team"),
                "market_env": _safe_str(_safe_dict(market_env_evidence).get("environment"), "unknown"),
                "applied_symbols": stop_loss_diag_applied_symbols,
                "per_symbol": stop_loss_diag_per_symbol,
                "data_warnings": stop_loss_diag_data_warnings,
            }
            # Parse knobs.
            lookback_days = _safe_int(sl_raw.get("lookback_days"), 60)
            min_bars = _safe_int(sl_raw.get("min_bars"), 20)
            tw = _safe_dict(sl_raw.get("trend_windows"))
            short_ma_days = _safe_int(tw.get("short_ma_days"), 5)
            long_ma_days = _safe_int(tw.get("long_ma_days"), 20)
            ladders_raw = sl_raw.get("severity_ladders")
            ladders: list[JsonDict] = []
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
            ladders.sort(key=lambda r: _safe_float(r.get("loss_pct"), 0.0))
            if not ladders:
                stop_loss_diag["status"] = "skipped"
                stop_loss_diag["reason"] = "missing_ladders"
            else:
                env = stop_loss_diag.get("market_env") or "unknown"
                ctx = _safe_dict(sl_raw.get("thresholds_by_context"))
                ctx2 = _safe_dict(ctx.get(str(effective_plan_context or "team")))
                env_cfg_raw = ctx2.get(str(env))
                env_cfg = _safe_dict(env_cfg_raw)
                if not env_cfg:
                    env_cfg = _safe_dict(ctx2.get("default"))
                mult = _safe_float(env_cfg.get("loss_pct_multiplier"), 1.0)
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
                        stop_loss_diag_data_warnings.append(f"{sym}:{trend.get('status')}")
                    # Determine severity by threshold ladder (scaled by market env multiplier).
                    severity_name = ""
                    sell_fraction = 0.0
                    abs_loss = float(-loss_pct)
                    for ladder_rule in ladders:
                        thr = _safe_float(ladder_rule.get("loss_pct"), 0.0) * float(mult)
                        if abs_loss >= thr:
                            severity_name = _safe_str(ladder_rule.get("name"), "")
                            sell_fraction = _safe_float(ladder_rule.get("sell_fraction"), 0.0)
                    if not severity_name or sell_fraction <= 0.0:
                        continue
                    # Require downtrend evidence for stronger reductions; otherwise cap to mild.
                    if severity_name in {"medium", "severe"} and not bool(trend.get("downtrend", False)):
                        # Find mild ladder sell_fraction (fallback to 1/3).
                        severity_name = "mild"
                        sell_fraction = 1.0 / 3.0
                        for ladder_rule in ladders:
                            if _safe_str(ladder_rule.get("name"), "") == "mild":
                                sell_fraction = _safe_float(ladder_rule.get("sell_fraction"), sell_fraction)
                                break
                    desired_target = float(desired.get(sym, cur_weight))
                    reduced_max = float(cur_weight) * float(max(0.0, 1.0 - float(sell_fraction)))
                    if reduced_max < desired_target - 1e-12:
                        desired[sym] = float(max(0.0, reduced_max))
                        forced_sell_symbols.add(str(sym))
                    stop_loss_diag_applied_symbols.append(str(sym))
                    stop_loss_diag_per_symbol[str(sym)] = {
                        "loss_pct": float(loss_pct),
                        "severity": str(severity_name),
                        "sell_fraction": float(sell_fraction),
                        "threshold_multiplier": float(mult),
                        "trend_evidence": dict(trend),
                        "lookback_days": int(lookback_days),
                    }
    except TRADING_POLICY_READONLY_EXCEPTIONS as exc:
        stop_loss_diag = {"status": "error", "reason": f"stop_loss_error:{exc}"}
    out_diag["stop_loss"] = dict(stop_loss_diag)
    stop_loss_applied_raw = stop_loss_diag.get("applied_symbols")
    stop_loss_applied_symbols = {
        str(sym).strip()
        for sym in (stop_loss_applied_raw if isinstance(stop_loss_applied_raw, list) else [])
        if str(sym).strip()
    }
    idle_cfg_raw = raw_cfg.get("idle_cash_deployment") if isinstance(raw_cfg, dict) else None
    idle_cfg_for_budget: JsonDict = (
        _safe_dict(idle_cfg_raw)
        if isinstance(idle_cfg_raw, dict)
        else _safe_dict(_default_policy_config().get("idle_cash_deployment"))
    )
    # Exposure budget derived from target cash ratio and hard safety buffers.
    cfg_target_exposure = _safe_float(getattr(cfg, "target_gross_exposure", 1.0), 1.0)
    min_cash_buffer = float(
        min(0.95, max(0.0, _safe_float(idle_cfg_for_budget.get("min_cash_buffer_ratio"), 0.10)))
    )
    target_cash_ratio_effective = float(max(float(params.target_cash_ratio), float(min_cash_buffer)))
    exposure_caps_raw = _safe_dict(idle_cfg_for_budget.get("max_gross_exposure_by_risk"))
    exposure_cap_by_risk = float(
        min(1.0, max(0.0, _safe_float((exposure_caps_raw or {}).get(params.risk_level), 1.0)))
    )
    reserve_release_raw = _safe_dict(
        idle_cfg_for_budget.get("reserve_release_extra_gross_exposure_by_risk")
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
    reserve_release_diag: JsonDict = {
        "status": "skipped",
        "reason": "not_evaluated",
        "risk_level": str(params.risk_level),
        "extra_gross_exposure_cap": float(reserve_release_extra_cap),
        "extra_gross_exposure_applied": 0.0,
        "extra_gross_exposure_candidate": 0.0,
        "min_score": float(reserve_release_min_score),
        "min_buy_signals": int(reserve_release_min_buy_signals),
        "best_buy_score": float(best_buy_score),
        "qualified_buy_signals": int(qualified_buy_signals),
        "used_for_behavior": False,
        "no_behavior_change": True,
    }
    if reserve_release_extra_cap <= 1e-12:
        reserve_release_diag["reason"] = "risk_level_not_allowed"
    elif qualified_buy_signals < reserve_release_min_buy_signals:
        reserve_release_diag["reason"] = "not_enough_high_quality_buy_signals"
    else:
        reserve_release_diag["status"] = "diagnostic_only"
        reserve_release_diag["reason"] = "formal_behavior_retired"
        reserve_release_diag["extra_gross_exposure_candidate"] = float(reserve_release_extra_cap)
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
    budgets["target_cash_ratio_effective"] = float(target_cash_ratio_effective)
    budgets["min_cash_buffer_ratio"] = float(min_cash_buffer)
    budgets["max_gross_exposure_cap_by_risk"] = float(exposure_cap_by_risk)
    budgets["reserve_release"] = dict(reserve_release_diag)
    budgets["target_gross_exposure_after_policy_cash"] = float(target_exposure)
    def _apply_hard_gross_exposure_cap(
        weights: dict[str, float],
        *,
        current_weights: dict[str, float],
        cap: float,
        carry_forward_soft_symbols: set[str] | None = None,
    ) -> tuple[dict[str, float], JsonDict]:
        cleaned_weights = {
            str(sym): float(max(0.0, float(w)))
            for sym, w in (weights or {}).items()
            if float(max(0.0, float(w))) > 0.0
        }
        current_clean = {
            str(sym): float(max(0.0, float(w)))
            for sym, w in (current_weights or {}).items()
            if float(max(0.0, float(w))) > 0.0
        }
        symbols = sorted(set(cleaned_weights.keys()) | set(current_clean.keys()))
        soft_symbols = {str(sym).strip() for sym in list(carry_forward_soft_symbols or set()) if str(sym).strip()}
        base_after_sells_hard: dict[str, float] = {}
        base_after_sells_soft: dict[str, float] = {}
        requested_buy_deltas: dict[str, float] = {}
        for sym2 in symbols:
            desired_weight = float(cleaned_weights.get(sym2, 0.0))
            current_weight = float(current_clean.get(sym2, 0.0))
            base_weight = float(min(desired_weight, current_weight))
            if base_weight > 0.0:
                if sym2 in soft_symbols:
                    base_after_sells_soft[sym2] = float(base_weight)
                else:
                    base_after_sells_hard[sym2] = float(base_weight)
            buy_delta = float(max(0.0, desired_weight - base_weight))
            if buy_delta > 0.0:
                requested_buy_deltas[sym2] = float(buy_delta)
        hard_base_total = float(sum(base_after_sells_hard.values()))
        soft_base_total = float(sum(base_after_sells_soft.values()))
        requested_buy_total = float(sum(requested_buy_deltas.values()))
        cap_binding_with_explicit_targets = bool(
            requested_buy_total > 1e-12
            and float(hard_base_total + soft_base_total + requested_buy_total) > float(cap) + 1e-12
        )
        diag_cap: JsonDict = {
            "status": "success",
            "reason": "within_cap",
            "mode": "within_cap",
            "base_exposure_after_sells": float(hard_base_total + soft_base_total),
            "hard_base_exposure_after_sells": float(hard_base_total),
            "soft_carry_forward_exposure_after_sells": float(soft_base_total),
            "requested_buy_delta_total": float(requested_buy_total),
            "applied_buy_delta_total": float(requested_buy_total),
            "applied_soft_carry_forward_total": float(soft_base_total),
            "cap": float(cap),
            "carry_forward_soft_symbols": sorted(base_after_sells_soft.keys()),
            "cap_binding_with_explicit_targets": bool(cap_binding_with_explicit_targets),
        }
        if hard_base_total > float(cap) + 1e-12:
            scale = float(float(cap) / float(hard_base_total)) if float(cap) > 0.0 else 0.0
            out_weights: dict[str, float] = {}
            for sym2, weight in base_after_sells_hard.items():
                scaled_weight = float(weight) * float(scale)
                if scaled_weight > 0.0:
                    out_weights[sym2] = float(scaled_weight)
            diag_cap.update(
                {
                    "reason": (
                        "hard_base_after_soft_carry_drop_above_cap"
                        if soft_base_total > 1e-12
                        else "base_after_sells_above_cap"
                    ),
                    "mode": (
                        "drop_soft_carry_forward_then_rescale_hard_base"
                        if soft_base_total > 1e-12
                        else "proportional_rescale_after_sells_base"
                    ),
                    "applied_buy_delta_total": 0.0,
                    "applied_soft_carry_forward_total": 0.0,
                }
            )
            return out_weights, diag_cap
        buy_room = float(max(0.0, float(cap) - float(hard_base_total)))
        scale = float(min(1.0, buy_room / requested_buy_total)) if requested_buy_total > 1e-12 else 0.0
        out_weights = dict(base_after_sells_hard)
        applied_buy_total = 0.0
        for sym2, buy_delta in requested_buy_deltas.items():
            applied_buy_delta = float(buy_delta) * float(scale)
            applied_buy_total += float(applied_buy_delta)
            final_weight = float(base_after_sells_hard.get(sym2, 0.0)) + float(applied_buy_delta)
            if final_weight > 0.0:
                out_weights[sym2] = float(final_weight)
        remaining_room_after_explicit_targets = float(
            max(0.0, float(cap) - float(hard_base_total) - float(applied_buy_total))
        )
        applied_soft_total = 0.0
        soft_scale = (
            0.0
            if cap_binding_with_explicit_targets
            else float(min(1.0, remaining_room_after_explicit_targets / soft_base_total))
            if soft_base_total > 1e-12
            else 0.0
        )
        for sym2, base_weight in base_after_sells_soft.items():
            applied_soft_weight = float(base_weight) * float(soft_scale)
            applied_soft_total += float(applied_soft_weight)
            if applied_soft_weight > 0.0:
                out_weights[sym2] = float(applied_soft_weight)
        if abs(float(applied_buy_total) - float(requested_buy_total)) <= 1e-12:
            if abs(float(applied_soft_total) - float(soft_base_total)) <= 1e-12:
                diag_cap.update(
                    {
                        "applied_buy_delta_total": float(applied_buy_total),
                        "applied_soft_carry_forward_total": float(applied_soft_total),
                    }
                )
            elif cap_binding_with_explicit_targets and soft_base_total > 1e-12:
                diag_cap.update(
                    {
                        "reason": "drop_soft_carry_forward_to_preserve_explicit_targets",
                        "mode": "explicit_targets_first_drop_soft_carry_forward",
                        "applied_buy_delta_total": float(applied_buy_total),
                        "applied_soft_carry_forward_total": float(applied_soft_total),
                    }
                )
            else:
                diag_cap.update(
                    {
                        "reason": "soft_carry_forward_trimmed_after_explicit_targets",
                        "mode": "trim_soft_carry_forward_after_explicit_targets",
                        "applied_buy_delta_total": float(applied_buy_total),
                        "applied_soft_carry_forward_total": float(applied_soft_total),
                    }
                )
        else:
            diag_cap.update(
                {
                    "reason": (
                        "buy_deltas_compressed_to_cap_after_soft_carry_drop"
                        if soft_base_total > 1e-12
                        else "buy_deltas_compressed_to_cap"
                    ),
                    "mode": (
                        "drop_soft_carry_forward_then_compress_buy_deltas"
                        if soft_base_total > 1e-12
                        else "proportional_buy_delta_compress"
                    ),
                    "applied_buy_delta_total": float(applied_buy_total),
                    "applied_soft_carry_forward_total": float(applied_soft_total),
                }
            )
        return out_weights, diag_cap
    def _parse_exposure_entry_score_bands(raw: object, *, risk_level: str) -> list[dict[str, float]]:
        curves = _safe_dict(raw)
        rows_raw = curves.get(str(risk_level))
        rows = _safe_list(rows_raw)
        if not isinstance(rows_raw, list):
            rows = _safe_list(curves.get("medium"))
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
        apply_behavior: bool,
    ) -> tuple[dict[str, float], JsonDict]:
        bands = _parse_exposure_entry_score_bands(
            idle_cfg_for_budget.get("exposure_entry_score_curve_by_risk"),
            risk_level=str(params.risk_level),
        )
        diag_curve: JsonDict = {
            "status": "skipped",
            "reason": "missing_bands",
            "risk_level": str(params.risk_level),
            "bands": list(bands),
            "used_for_behavior": bool(apply_behavior),
            "no_behavior_change": bool(not apply_behavior),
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
                "status": "applied" if apply_behavior else "diagnostic_only",
                "reason": "score_curve_applied" if apply_behavior else "formal_behavior_retired",
                "base_exposure_after_sells": float(base_exposure),
                "final_exposure_after_curve": float(sum(float(v) for v in out_weights.values())),
                "requested_buy_delta": float(requested_buy_delta),
                "applied_buy_delta": float(applied_buy_delta),
                "blocked_buy_delta": float(blocked_buy_delta),
            }
        )
        if not apply_behavior:
            return weights, diag_curve
        return out_weights, diag_curve
    desired_before_gross_exposure_cap = dict(desired)
    desired, gross_exposure_cap_diag = _apply_hard_gross_exposure_cap(
        dict(desired),
        current_weights=dict(cur_w),
        cap=float(target_exposure),
        carry_forward_soft_symbols=set(missing_signal_carry_forward_soft_symbols),
    )
    gross_exposure_capped_symbols: set[str] = {
        str(sym)
        for sym in sorted(set(desired_before_gross_exposure_cap.keys()) | set(desired.keys()))
        if float(desired.get(sym, 0.0)) + 1e-12 < float(desired_before_gross_exposure_cap.get(sym, 0.0))
    }
    budgets["gross_exposure_cap_strategy"] = dict(gross_exposure_cap_diag)
    gross_exposure_priority_forced_sell_symbols: set[str] = {
        str(sym)
        for sym in sorted(missing_signal_carry_forward_soft_symbols)
        if (
            str(gross_exposure_cap_diag.get("reason") or "within_cap") != "within_cap"
            and float(desired.get(sym, 0.0)) + 1e-12 < float(cur_w.get(sym, 0.0))
            and str(sym) in gross_exposure_capped_symbols
        )
    }
    forced_sell_symbols.update(gross_exposure_priority_forced_sell_symbols)
    # `exposure_entry_score_curve_by_risk` has been retired from the formal behavior path.
    # Keep the preview diagnostics for readback, but do not let it rewrite formal targets.
    desired, exposure_curve_diag = _apply_exposure_entry_score_curve(
        dict(desired),
        cap=float(target_exposure),
        apply_behavior=False,
    )
    budgets["exposure_entry_score_curve"] = dict(exposure_curve_diag)
    # Turnover budgets vs current weights.
    union = set(desired.keys()) | set(cur_w.keys())
    deltas: dict[str, float] = {}
    buy_request_symbols: set[str] = set()
    regular_sell_request_symbols: set[str] = set()
    forced_sell_by_symbol: dict[str, float] = {}
    exit_weights = explicit_seat_exit_weight or {}
    buy_turn = 0.0
    sell_turn = 0.0
    forced_sell_turn = 0.0
    for sym in sorted(union):
        d = float(desired.get(sym, 0.0)) - float(cur_w.get(sym, 0.0))
        deltas[sym] = float(d)
        if d > 0.0:
            buy_turn += d
            buy_request_symbols.add(str(sym))
        elif d < 0.0:
            sell_turn += -d
            # A named seat may exit while the account retains the other seats.
            # Only the exit portion bypasses ordinary sell pacing.
            forced = -d if sym in forced_sell_symbols else min(-d, max(0.0, exit_weights.get(sym, 0.0)))
            forced_sell_by_symbol[sym] = forced
            forced_sell_turn += forced
            if -d - forced > 1e-12:
                regular_sell_request_symbols.add(str(sym))
    max_buy_base = float(params.max_daily_turnover_buy)
    max_buy = float(max_buy_base)
    cash_deployment_diag: JsonDict = {
        "status": "skipped",
        "reason": "not_evaluated",
        "base_max_daily_turnover_buy": float(max_buy_base),
        "effective_max_daily_turnover_buy": float(max_buy),
        "buy_request_symbol_count": int(len(buy_request_symbols)),
        "buy_request_symbols_preview": sorted(buy_request_symbols)[:10],
    }
    try:
        idle_cfg = dict(idle_cfg_for_budget)
        enabled = bool(idle_cfg.get("enabled", True))
        min_gap = float(min(1.0, max(0.0, _safe_float(idle_cfg.get("min_cash_ratio_above_target"), 0.15))))
        deploy_fraction = float(min(1.0, max(0.0, _safe_float(idle_cfg.get("deployment_fraction"), 0.50))))
        max_buy_cap_by_risk_raw = _safe_dict(idle_cfg.get("max_daily_turnover_buy_cap_by_risk"))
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
            cash_ratio = float(params.target_cash_ratio)
            cash_ratio_source = "portfolio_cash_missing_no_idle_cash_deployment"
        cash_gap = float(max(0.0, cash_ratio - float(params.target_cash_ratio)))
        exposure_room = float(max(0.0, target_exposure - float(sum(cur_w.values()))))
        deployable_gap = float(min(cash_gap, exposure_room))
        if not enabled:
            cash_deployment_diag["reason"] = "disabled"
        elif buy_turn <= 1e-12:
            cash_deployment_diag["reason"] = "no_upstream_buy_intent"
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
    except TRADING_POLICY_READONLY_EXCEPTIONS as exc:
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
    total_value_for_execution = _safe_float((portfolio or {}).get("total_value"), 0.0) if isinstance(portfolio, dict) else 0.0
    gross_cap_binding = str(gross_exposure_cap_diag.get("reason") or "within_cap") != "within_cap"
    turnover_buy_budget_capped_symbols: set[str] = set()
    turnover_buy_micro_blocked_symbols: set[str] = set()
    turnover_sell_budget_capped_symbols: set[str] = set()
    unclassified_override_reason_symbols: set[str] = set()
    carry_forward_without_exit_signal_symbols: set[str] = set()
    carry_forward_age_details: list[JsonDict] = []
    target: dict[str, float] = {}
    for sym in sorted(union):
        d = float(deltas.get(sym, 0.0))
        diagnostic_target_weight = float(desired.get(sym, cur_w.get(sym, 0.0)))
        if d > 0.0:
            diagnostic_delta = float(d) * float(scale_buy)
            min_buy_delta = _estimate_min_executable_buy_delta(
                symbol=str(sym),
                total_value=float(total_value_for_execution),
                price_by_symbol=price_by_symbol,
            )
            if (
                float(scale_buy) < 1.0 - 1e-12
                and min_buy_delta is not None
                and float(diagnostic_delta) > 1e-12
                and float(diagnostic_delta) + 1e-12 < float(min_buy_delta)
            ):
                turnover_buy_micro_blocked_symbols.add(str(sym))
                diagnostic_delta = 0.0
        elif d < 0.0 and sym in regular_sell_request_symbols:
            forced = forced_sell_by_symbol.get(sym, 0.0)
            d = (d + forced) * scale_sell_regular - forced
        w = float(cur_w.get(sym, 0.0)) + float(d)
        if w < 0.0:
            w = 0.0
        w = float(min(w, max_pos))
        if (
            float(deltas.get(sym, 0.0)) > 1e-12
            and float(scale_buy) < 1.0 - 1e-12
            and float(cur_w.get(sym, 0.0)) + float(diagnostic_delta) + 1e-12 < float(diagnostic_target_weight)
        ):
            turnover_buy_budget_capped_symbols.add(str(sym))
        elif (
            float(deltas.get(sym, 0.0)) < -1e-12
            and sym in regular_sell_request_symbols
            and float(scale_sell_regular) < 1.0 - 1e-12
            and float(w) > float(diagnostic_target_weight) + 1e-12
        ):
            turnover_sell_budget_capped_symbols.add(str(sym))
        if w > 0.0:
            target[sym] = float(w)
    carry_forward_max_pos_dropped_symbols: set[str] = set()
    buy_side_pressure_active = bool(
        buy_request_symbols
        and bool(gross_cap_binding)
    )
    if buy_side_pressure_active:
        for sym in sorted(missing_signal_carry_forward_soft_symbols):
            current_weight = float(cur_w.get(sym, 0.0))
            if current_weight <= float(max_pos) + 1e-12:
                continue
            if float(target.get(sym, 0.0)) <= 1e-12:
                continue
            target.pop(sym, None)
            carry_forward_max_pos_dropped_symbols.add(str(sym))
    target_before_gross_exposure_rescale = dict(target)
    total_after = float(sum(float(v) for v in target.values()))
    if total_after > target_exposure + 1e-12 and total_after > 0.0:
        k = float(target_exposure / total_after) if target_exposure > 0.0 else 0.0
        for sym in list(target.keys()):
            target[sym] = float(target[sym]) * k
        for sym in sorted(set(target_before_gross_exposure_rescale.keys()) | set(target.keys())):
            if float(target.get(sym, 0.0)) + 1e-12 < float(target_before_gross_exposure_rescale.get(sym, 0.0)):
                gross_exposure_capped_symbols.add(str(sym))
    out_diag["status"] = "success"
    budgets["max_daily_turnover_buy_base"] = float(max_buy_base)
    budgets["max_daily_turnover_buy_effective"] = float(max_buy)
    budgets["turnover_buy_budget_behavior_boundary"] = {
        "status": "diagnostic_only",
        "used_for_behavior": False,
        "no_behavior_change": True,
        "reason": "formal_target_rewrite_retired_keep_raw_target_owner",
        "formal_target_owner": "upstream_raw_target_position",
        "today_execution_owner": "rebalance_scheduler_and_order_builder",
    }
    budgets["turnover_sell_budget_behavior_boundary"] = {
        "status": "behavior_active",
        "used_for_behavior": True,
        "no_behavior_change": False,
        "reason": "ordinary_non_forced_reduce_pacing_only",
        "formal_target_owner": "upstream_raw_target_position",
        "today_execution_owner": "trading_policy_before_rebalance_scheduler_handoff",
        "forced_sell_budget_bypassed": True,
        "behavior_scope": "ordinary_non_forced_reductions_only",
    }
    budgets["idle_cash_deployment"] = dict(cash_deployment_diag)
    effects["gross_exposure_before"] = float(sum(cur_w.values()))
    effects["gross_exposure_after"] = float(sum(target.values()))
    effects["cash_deployment"] = dict(cash_deployment_diag)
    effects["turnover_estimated"] = {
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
    effects["gross_exposure_capped_symbols"] = sorted(gross_exposure_capped_symbols)
    effects["gross_exposure_capped_count"] = int(len(gross_exposure_capped_symbols))
    effects["gross_exposure_priority_forced_sell_symbols"] = sorted(
        gross_exposure_priority_forced_sell_symbols
    )
    effects["gross_exposure_priority_forced_sell_count"] = int(
        len(gross_exposure_priority_forced_sell_symbols)
    )
    effects["turnover_buy_budget_capped_symbols"] = sorted(turnover_buy_budget_capped_symbols)
    effects["turnover_buy_budget_capped_count"] = int(len(turnover_buy_budget_capped_symbols))
    effects["turnover_buy_micro_blocked_symbols"] = sorted(turnover_buy_micro_blocked_symbols)
    effects["turnover_buy_micro_blocked_count"] = int(len(turnover_buy_micro_blocked_symbols))
    effects["turnover_sell_budget_capped_symbols"] = sorted(turnover_sell_budget_capped_symbols)
    effects["turnover_sell_budget_capped_count"] = int(len(turnover_sell_budget_capped_symbols))
    effects["carry_forward_max_position_dropped_symbols"] = sorted(carry_forward_max_pos_dropped_symbols)
    effects["carry_forward_max_position_dropped_count"] = int(len(carry_forward_max_pos_dropped_symbols))
    # Emit adjusted signals for all relevant symbols.
    out_signals: SignalsBySymbol = {}
    for sym in sorted(set(target.keys()) | set(signals.keys())):
        s2 = _safe_str(sym)
        if not s2:
            continue
        base = dict((signals or {}).get(s2) or {})
        current_weight = float(cur_w.get(s2, 0.0))
        if not base:
            if s2 not in missing_signal_carry_forward_soft_symbols:
                continue
            if float(target.get(s2, 0.0)) <= 1e-12:
                continue
            base = {"target_position": float(current_weight)}
        had_upstream_target_position = "target_position" in base
        original_target = float(_safe_float(base.get("target_position"), 0.0))
        adjusted_target = float(target.get(s2, 0.0))
        base["policy_original_target_position"] = float(original_target)
        base["target_position"] = float(adjusted_target)
        base["policy_applied"] = True
        base["policy_version"] = str(params.policy_version)
        existing_scope = _safe_str(base.get("policy_scope"), "").lower()
        existing_override_reason = _safe_str(base.get("override_reason"), "")
        signal_action = _safe_str(base.get("signal_action"), "").lower()
        seat_action_mode = _safe_str(base.get("seat_action_mode"), "").lower()
        upstream_explicit_non_exit_held_semantic_without_target = bool(
            current_weight > 0.0
            and not had_upstream_target_position
            and (
                signal_action in {"hold", "keep", "held_keep", "reduce", "held_reduce"}
                or seat_action_mode in {"held_keep", "held_reduce"}
            )
        )
        upstream_explicit_exit = bool(
            signal_action == "sell"
            or (current_weight > 0.0 and had_upstream_target_position and float(original_target) <= 0.0)
        )
        policy_reason_reference_target = (
            float(current_weight)
            if upstream_explicit_non_exit_held_semantic_without_target
            else (0.0 if upstream_explicit_exit else float(original_target))
        )
        changed_by_policy = abs(float(adjusted_target) - float(policy_reason_reference_target)) > 1e-12
        carry_forward_without_exit_signal = False
        policy_event_applied = bool(changed_by_policy)
        stale_trading_policy_readout_without_current_event = bool(
            not policy_event_applied
            and existing_scope == "global"
            and (not existing_override_reason or existing_override_reason.startswith("trading_policy_"))
        )
        gross_exposure_cap_reduced_target = (
            s2 in gross_exposure_capped_symbols
            and adjusted_target < float(policy_reason_reference_target) - 1e-12
        )
        if not carry_forward_without_exit_signal:
            base.pop("carry_forward_age_detail", None)
        if stale_trading_policy_readout_without_current_event:
            base.pop("policy_scope", None)
            base.pop("override_reason", None)
        if policy_event_applied:
            base["policy_scope"] = "global"
            # If TradingPolicy rewrites the final target, the final human-readable
            # reason must also come from TradingPolicy itself instead of inheriting
            # a stale upstream/global reason from an earlier stage.
            if s2 in stop_loss_applied_symbols and adjusted_target < float(policy_reason_reference_target) - 1e-12:
                base["override_reason"] = "trading_policy_stop_loss_enforced"
            elif s2 in max_position_capped_symbols and adjusted_target < float(policy_reason_reference_target) - 1e-12:
                base["override_reason"] = "trading_policy_max_position_size_cap"
            elif gross_exposure_cap_reduced_target:
                base["override_reason"] = "trading_policy_target_gross_exposure_cap"
            elif s2 in turnover_buy_budget_capped_symbols and adjusted_target < float(policy_reason_reference_target) - 1e-12:
                base["override_reason"] = "trading_policy_turnover_buy_budget_cap"
            elif s2 in turnover_sell_budget_capped_symbols and adjusted_target > float(policy_reason_reference_target) + 1e-12:
                base["override_reason"] = "trading_policy_turnover_sell_budget_cap"
            elif adjusted_target < float(policy_reason_reference_target) and s2 in buy_request_symbols:
                base["override_reason"] = "trading_policy_turnover_buy_budget_cap"
            elif adjusted_target > float(policy_reason_reference_target) and s2 in regular_sell_request_symbols:
                base["override_reason"] = "trading_policy_turnover_sell_budget_cap"
            # Current formal paths should prefer dedicated business-readable reasons above.
            # If we still land here, treat it as an explicit invariant gap instead of silently
            # falling back to old generic target_raised/target_reduced codes or the old
            # catch-all `target_zeroed` wording.
            elif adjusted_target < float(policy_reason_reference_target):
                base["override_reason"] = "trading_policy_reason_unclassified_reduced"
                unclassified_override_reason_symbols.add(str(s2))
            elif adjusted_target > float(policy_reason_reference_target):
                base["override_reason"] = "trading_policy_reason_unclassified_raised"
                unclassified_override_reason_symbols.add(str(s2))
        out_signals[s2] = base
    effects["unclassified_override_reason_symbols"] = sorted(unclassified_override_reason_symbols)
    effects["unclassified_override_reason_count"] = int(len(unclassified_override_reason_symbols))
    effects["carry_forward_without_exit_signal_symbols"] = sorted(carry_forward_without_exit_signal_symbols)
    effects["carry_forward_without_exit_signal_count"] = int(len(carry_forward_without_exit_signal_symbols))
    carry_forward_ok = [
        row for row in carry_forward_age_details if str((row or {}).get("status") or "") == "ok"
    ]
    latest_buy_ages = [
        _safe_int(value, 0)
        for row in carry_forward_ok
        for value in [row.get("latest_buy_trading_day_age")]
        if isinstance(value, int)
    ]
    oldest_lot_ages = [
        _safe_int(value, 0)
        for row in carry_forward_ok
        for value in [row.get("oldest_lot_trading_day_age")]
        if isinstance(value, int)
    ]
    effects["carry_forward_aging"] = {
        "status": "diagnostic_only",
        "used_for_behavior": False,
        "no_behavior_change": True,
        "sample_count": int(len(carry_forward_age_details)),
        "lot_metadata_ready_count": int(len(carry_forward_ok)),
        "lot_metadata_missing_count": int(len(carry_forward_age_details) - len(carry_forward_ok)),
        "diagnostic_priority": "secondary",
        "not_primary_optimization_target": True,
        "latest_buy_trading_day_age": _summarize_int_distribution(latest_buy_ages),
        "oldest_lot_trading_day_age": _summarize_int_distribution(oldest_lot_ages),
        "latest_buy_threshold_counts": {
            "gt_5": int(sum(1 for value in latest_buy_ages if value > 5)),
            "gt_10": int(sum(1 for value in latest_buy_ages if value > 10)),
            "gt_20": int(sum(1 for value in latest_buy_ages if value > 20)),
        },
        "sample": carry_forward_age_details[:20],
    }
    # Satisfy static type checkers (currently unused in this function):
    _ = shares_by_symbol
    return out_signals, out_diag
