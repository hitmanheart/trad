"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py
文件名：trading_plan_generation_service_position_sizing.py
文件职责：
- Phase 0：对 team/default signals 做 `仓位上限（cap）` 处理（高性价比风险控制）。
- 输出严格 facts-only diagnostics（可回放、可审计），并支持 shadow/enforce 两种应用模式。

设计约束（来自 DESIGN.md / PROJECT_CONTRACTS）：
- 必须 deterministic（同输入同输出），不得引入外部取数/随机性；
- 允许读取 local-only evidence（例如 volatility preview），但缺失时必须显式降级；
- 禁止 silent fallback：降级原因必须在 diagnostics 中可见。
"""

from __future__ import annotations

import csv
import json
import math
import statistics
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from zservices.market_env.market_index_risk_facts_service import build_market_index_risk_facts

if TYPE_CHECKING:  # pragma: no cover
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig


CALIB_LAST = Path("runtime_data") / "score_return_calibration_last.json"
POSTERIOR_LAST = Path("runtime_data") / "position_sizing_posterior_last.json"
MODE_POLICY_LAST = Path("runtime_data") / "position_sizing_mode_policy_last.json"
MARKET_BREADTH_HISTORY_DIR = Path("runtime_data") / "market_breadth_daily_history"
STOCK_DAILY_DIR = Path("trad_data") / "unified" / "raw" / "stock" / "stock_daily" / "daily"
INDEX_DAILY_DIR = Path("trad_data") / "unified" / "raw" / "index" / "daily"
BAYES_KELLY_SIZING_OVERLAY_V0 = "bayes_kelly_sizing_overlay_v0"
MARKET_REGIME_POSITION_OVERLAY_V1 = "market_regime_position_overlay_v1"
MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1 = "market_regime_position_overlay_4state_candidate_v1"
MARKET_REGIME_INDEX_SYMBOL = "399006.SZ"
MARKET_REGIME_DEFAULT_CAP = 0.30
MARKET_REGIME_SHORT_RISK_CAP = 0.20
MARKET_REGIME_EXTREME_RISK_CAP = 0.15
MARKET_REGIME_SHORT_3D_THRESHOLD = 0.0
MARKET_REGIME_SHORT_10D_THRESHOLD = -0.03
MARKET_REGIME_EXTREME_30D_THRESHOLD = -0.10
MARKET_REGIME_EXTREME_60D_THRESHOLD = -0.15

# 与校准层一致的默认下限（便于解释），并避免 `样本太少时乱缩放`
MIN_BUCKET_SAMPLES_FALLBACK = 20
DEFAULT_EDGE_HORIZON_DAYS = 60
EDGE_HORIZON_PREFERENCE = (20, 5, 60)
DEFAULT_TARGET_EDGE = 0.02  # 人话：把 `保守超额收益>=2%/60日` 当作不缩放的参考线（可后续用数据再校准）
LEARNING_INTENT_MAX_SINGLE_TARGET_DELTA = 0.05
LEARNING_INTENT_SCOPED_NEW_BUY_MIN_POLICY_RATIO = 0.50
_RECOVERABLE_POSITION_SIZING_DIAGNOSTIC_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


def _median(vals: list[float]) -> float | None:
    if not vals:
        return None
    xs = sorted([float(x) for x in vals if x is not None])
    if not xs:
        return None
    mid = len(xs) // 2
    if len(xs) % 2 == 1:
        return float(xs[mid])
    return float(xs[mid - 1] + xs[mid]) / 2.0


def _try_float(v: object) -> float | None:
    try:
        if v is None:
            return None
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _score_threshold_for_overlay_exposure(exposure: float) -> float:
    if exposure >= 0.90:
        return 0.90
    if exposure >= 0.80:
        return 0.85
    if exposure >= 0.60:
        return 0.75
    return 0.70


def _load_market_breadth_overlay_fact(as_of_date: str) -> dict[str, Any]:
    matches = sorted(MARKET_BREADTH_HISTORY_DIR.glob(f"{str(as_of_date)}_*_market_breadth_daily.json"))
    if not matches:
        return {"status": "missing", "reason": "market_breadth_history_missing", "bucket": "missing", "breadth": None}
    payload = _load_json_dict(matches[-1]) or {}
    breadth = _try_float(payload.get("breadth"))
    if breadth is None:
        bucket = "missing"
    elif breadth >= 0.60:
        bucket = "strong"
    elif breadth < 0.45:
        bucket = "weak"
    else:
        bucket = "neutral"
    return {
        "status": str(payload.get("status") or "unknown"),
        "reason": str(payload.get("reason") or ""),
        "path": str(matches[-1]).replace("\\", "/"),
        "breadth": breadth,
        "bucket": str(bucket),
        "health_state": payload.get("health_state"),
        "no_behavior_change": payload.get("no_behavior_change"),
    }


def _stock_daily_paths_until(as_of_date: str, *, max_files: int = 70) -> list[Path]:
    ymd = str(as_of_date).replace("-", "")
    paths = [p for p in STOCK_DAILY_DIR.glob("*_stock_daily.csv") if p.name[:8] <= ymd]
    paths.sort(key=lambda p: p.name[:8])
    return paths[-int(max_files):]


def _load_price_overlay_facts(*, as_of_date: str, symbols: set[str]) -> dict[str, dict[str, Any]]:
    if not symbols:
        return {}
    rows_by_symbol: dict[str, list[dict[str, float | str]]] = {str(s): [] for s in symbols}
    for path in _stock_daily_paths_until(str(as_of_date), max_files=70):
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                for row in reader:
                    sym = str(row.get("symbol") or "").strip()
                    if sym not in rows_by_symbol:
                        continue
                    close = _try_float(row.get("close"))
                    if close is None:
                        continue
                    trade_date = str(row.get("trade_date") or "").strip()
                    rows_by_symbol[sym].append(
                        {
                            "trade_date": trade_date,
                            "close": float(close),
                            "high": float(_try_float(row.get("high")) or close),
                            "low": float(_try_float(row.get("low")) or close),
                            "pct_chg": float(_try_float(row.get("pct_chg")) or 0.0),
                            "amount": float(_try_float(row.get("amount")) or 0.0),
                        }
                    )
        except _RECOVERABLE_POSITION_SIZING_DIAGNOSTIC_EXCEPTIONS:
            continue

    def _make_ret(
        rows_snapshot: list[dict[str, float | str]],
        close_snapshot: float,
    ) -> Callable[[int], float | None]:
        def _ret(days: int) -> float | None:
            if len(rows_snapshot) <= days:
                return None
            base = float(rows_snapshot[-days - 1]["close"])
            return float(close_snapshot / base - 1.0) if base > 0 else None

        return _ret

    def _make_vol(rows_snapshot: list[dict[str, float | str]]) -> Callable[[int], float | None]:
        def _vol(days: int) -> float | None:
            if len(rows_snapshot) < days:
                return None
            vals = [float(r.get("pct_chg") or 0.0) / 100.0 for r in rows_snapshot[-days:]]
            if len(vals) < 2:
                return None
            return float(statistics.stdev(vals) * math.sqrt(252.0))

        return _vol

    out: dict[str, dict[str, Any]] = {}
    for sym, rows in rows_by_symbol.items():
        rows = [r for r in rows if str(r.get("trade_date") or "") <= str(as_of_date)]
        rows.sort(key=lambda r: str(r.get("trade_date") or ""))
        if not rows:
            out[sym] = {"status": "missing", "reason": "stock_daily_symbol_history_missing"}
            continue
        close = float(rows[-1]["close"])
        _ret = _make_ret(rows, close)
        _vol = _make_vol(rows)

        sample20 = rows[-20:] if len(rows) >= 20 else rows
        sample60 = rows[-60:] if len(rows) >= 60 else rows
        high60 = max(float(r.get("high") or close) for r in sample60)
        low20 = min(float(r.get("low") or close) for r in sample20)
        ma20 = statistics.mean(float(r.get("close") or close) for r in sample20) if sample20 else close
        out[sym] = {
            "status": "ready",
            "observations": int(len(rows)),
            "close": float(close),
            "ret_20d": _ret(20),
            "rebound_20d": float(close / low20 - 1.0) if low20 > 0 else None,
            "drawdown_60d": float(close / high60 - 1.0) if high60 > 0 else None,
            "vol_20d_ann": _vol(20),
            "ma20_deviation": float(close / ma20 - 1.0) if ma20 > 0 else None,
            "avg_amount_20d": float(statistics.mean(float(r.get("amount") or 0.0) for r in sample20)) if sample20 else None,
        }
    return out


def _price_overlay_flags(*, facts: dict[str, Any], breadth_bucket: str) -> list[str]:
    if str(facts.get("status") or "") != "ready":
        return ["price_missing"]
    flags: list[str] = []
    ret20 = _try_float(facts.get("ret_20d"))
    rebound20 = _try_float(facts.get("rebound_20d"))
    dd60 = _try_float(facts.get("drawdown_60d"))
    vol20 = _try_float(facts.get("vol_20d_ann"))
    avg_amount20 = _try_float(facts.get("avg_amount_20d"))
    ma20_dev = _try_float(facts.get("ma20_deviation"))
    if ret20 is not None and ret20 > 0.30:
        flags.append("short_term_overheat")
    if rebound20 is not None and rebound20 > 0.45:
        flags.append("take_profit_watch_rebound")
    if dd60 is not None and dd60 < -0.20:
        flags.append("deep_drawdown_or_trend_broken")
    if vol20 is not None and vol20 > 0.80:
        flags.append("high_volatility")
    if avg_amount20 is not None and avg_amount20 < 50000.0:
        flags.append("low_liquidity")
    if str(breadth_bucket) == "weak" and ma20_dev is not None and ma20_dev < 0:
        flags.append("weak_market_below_ma20")
    return flags


def _apply_sizing_overlay_v0(
    *,
    base_target_position: float,
    bayes_target_position: float,
    policy_entry_score: float | None,
    exposure_after_bayes: float,
    breadth_fact: dict[str, Any],
    price_fact: dict[str, Any],
) -> tuple[str, float, list[str], list[str]]:
    breadth = _try_float(breadth_fact.get("breadth"))
    breadth_bucket = str(breadth_fact.get("bucket") or "missing")
    if str(breadth_fact.get("status") or "") in {"missing", ""} or breadth is None:
        return "watch_only", float(bayes_target_position), ["sizing_overlay_skipped:market_breadth_missing"], []
    flags = _price_overlay_flags(facts=dict(price_fact or {}), breadth_bucket=str(breadth_bucket))
    if "price_missing" in flags:
        return "watch_only", float(bayes_target_position), ["sizing_overlay_skipped:price_missing"], list(flags)

    threshold = _score_threshold_for_overlay_exposure(float(exposure_after_bayes))
    score_ok = policy_entry_score is not None and float(policy_entry_score) >= float(threshold)
    reasons: list[str] = []
    if policy_entry_score is None:
        reasons.append("score_missing")
    elif not score_ok:
        reasons.append(f"score_below_exposure_threshold:{float(policy_entry_score):.4f}<{float(threshold):.2f}")
    reasons.extend(flags)

    boost = float(bayes_target_position) > float(base_target_position) + 1e-12
    shrink = float(bayes_target_position) + 1e-12 < float(base_target_position)
    risk_off = breadth is not None and float(breadth) < 0.35
    if risk_off and any(x in flags for x in ("deep_drawdown_or_trend_broken", "high_volatility", "weak_market_below_ma20")):
        return "cash_cap", 0.0, reasons + ["breadth_risk_off"], list(flags)
    if shrink:
        return "scale_down", float(bayes_target_position), reasons + ["bayes_kelly_already_shrinks"], list(flags)
    if any(x in flags for x in ("deep_drawdown_or_trend_broken", "high_volatility", "weak_market_below_ma20")):
        return "scale_down", float(min(float(bayes_target_position), max(float(base_target_position) * 0.80, 0.0))), reasons, list(flags)
    if any(x in flags for x in ("short_term_overheat", "take_profit_watch_rebound")):
        if boost:
            return "keep_or_cap", float(min(float(bayes_target_position), float(base_target_position))), reasons, list(flags)
        return "watch_only", float(bayes_target_position), reasons, list(flags)
    if boost:
        if score_ok and breadth_bucket in {"strong", "neutral"} and not flags:
            return "scale_up", float(bayes_target_position), reasons or ["boost_conditions_met"], list(flags)
        return "keep_or_cap", float(min(float(bayes_target_position), float(base_target_position))), reasons, list(flags)
    return "watch_only", float(bayes_target_position), reasons or ["no_bayes_target_increase"], list(flags)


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
        "consumer": "position_sizing_confidence_fallback",
        "behavior_change_allowed": False,
    }


def _learning_intent_candidate_readonly_trace_from_signal(sig: dict[str, Any]) -> dict[str, Any]:
    sample = sig.get("learning_intent_successor_candidate_readonly_sample")
    if not isinstance(sample, dict):
        return {
            "status": "missing_readonly_candidate_sample",
            "consumer": "position_sizing",
            "contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
            "release_allowed_now": False,
            "used_for_behavior": False,
        }
    outputs = sample.get("candidate_outputs") if isinstance(sample.get("candidate_outputs"), dict) else {}
    return {
        "status": "readable_not_released",
        "consumer": "position_sizing",
        "contract_id": str(sample.get("contract_id") or "rebalance_scheduler_intent_adapter_candidate_v1"),
        "candidate_sample_complete": bool(sample.get("candidate_sample_complete")),
        "candidate_local_intended_target_position_before_position_sizing": outputs.get(
            "local_intended_target_position_before_position_sizing"
        ),
        "release_allowed_now": False,
        "used_for_behavior": False,
        "safe_action_now": "keep_rl_outputs_do_not_delete_or_rename",
    }


def _learning_intent_independent_shadow_trace_from_signal(sig: dict[str, Any]) -> dict[str, Any]:
    sample = sig.get("learning_intent_independent_producer_shadow_sample")
    if not isinstance(sample, dict):
        return {
            "status": "missing_independent_producer_shadow_sample",
            "consumer": "position_sizing",
            "contract_id": "learning_intent_independent_producer_shadow_v1",
            "release_allowed_now": False,
            "used_for_behavior": False,
    }
    outputs = sample.get("candidate_outputs") if isinstance(sample.get("candidate_outputs"), dict) else {}
    candidate_target = _try_float(outputs.get("local_intended_target_position_before_position_sizing"))
    candidate_urgency = _try_float(outputs.get("local_urgency_before_rebalance_scheduler"))
    current_target = _try_float(sig.get("local_intended_target_position_before_position_sizing"))
    current_urgency = _try_float(sig.get("local_urgency_before_rebalance_scheduler"))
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
        "consumer": "position_sizing",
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
        "current_formal_local_intended_target_position_before_position_sizing": (
            float(current_target) if current_target is not None else None
        ),
        "current_formal_local_urgency_before_rebalance_scheduler": float(current_urgency) if current_urgency is not None else None,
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


def _clamp01(x: float) -> float:
    return float(max(0.0, min(1.0, float(x))))


def _learning_intent_governed_apply_guard(
    *,
    base_target_position: float,
    candidate_target_position: float | None,
    candidate_target_position_after_cap: float | None = None,
    guard_reference_source: str = "target_position",
    max_single_target_delta: float = LEARNING_INTENT_MAX_SINGLE_TARGET_DELTA,
) -> dict[str, Any]:
    blocked_reasons: list[str] = []
    candidate_for_delta: float | None = None
    if candidate_target_position is None:
        blocked_reasons.append("missing_learning_intent_successor_target")
    else:
        try:
            candidate = float(candidate_target_position)
        except (TypeError, ValueError, OverflowError):
            candidate = None
            blocked_reasons.append("invalid_learning_intent_successor_target")
        if candidate is not None:
            if candidate < 0.0 or candidate > 1.0:
                blocked_reasons.append("candidate_target_out_of_range")
            else:
                candidate_for_delta = float(candidate_target_position_after_cap) if candidate_target_position_after_cap is not None else float(candidate)
                delta = float(candidate_for_delta) - float(base_target_position)
                if abs(float(delta)) > float(max_single_target_delta) + 1e-12:
                    blocked_reasons.append("single_target_delta_exceeds_guard")
    delta_value = (
        float(candidate_for_delta) - float(base_target_position)
        if candidate_for_delta is not None
        else None
    )
    return {
        "status": "passed" if not blocked_reasons else "blocked",
        "apply_allowed": not blocked_reasons,
        "blocked_reasons": list(blocked_reasons),
        "baseline_preserved_on_block": bool(blocked_reasons),
        "baseline_target_position": float(base_target_position),
        "baseline_source": str(guard_reference_source or "target_position"),
        "candidate_target_position": (
            float(candidate_target_position) if candidate_target_position is not None else None
        ),
        "candidate_target_position_raw": (
            float(candidate_target_position) if candidate_target_position is not None else None
        ),
        "candidate_target_position_after_cap": (
            float(candidate_target_position_after_cap) if candidate_target_position_after_cap is not None else None
        ),
        "target_delta": float(delta_value) if delta_value is not None else None,
        "max_single_target_delta": float(max_single_target_delta),
        "hard_guard_version": "learning_intent_successor_rules_v2_policy_reference",
        "advanced_technology_policy": "future_diagnostics_only_not_current_hard_gate",
    }


def _should_allow_scoped_new_buy_entry_guard_relaxation(
    *,
    signal: dict[str, Any],
    candidate_action: str,
    base_target_position: float,
    policy_original_target_position: float | None,
    candidate_target_position_after_cap: float | None,
    min_policy_ratio: float = LEARNING_INTENT_SCOPED_NEW_BUY_MIN_POLICY_RATIO,
) -> bool:
    if str(candidate_action or "").strip() not in {"increase", "active_buy"}:
        return False
    current_position = _try_float(signal.get("current_position"))
    if current_position is None or abs(float(current_position)) > 1e-12:
        return False
    if abs(float(base_target_position)) > 1e-12:
        return False
    policy_original = _try_float(policy_original_target_position)
    candidate = _try_float(candidate_target_position_after_cap)
    if policy_original is None or candidate is None:
        return False
    if policy_original <= 0.0 or candidate <= 0.0:
        return False
    return float(candidate) + 1e-12 >= float(policy_original) * float(min_policy_ratio)


def _load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except _RECOVERABLE_POSITION_SIZING_DIAGNOSTIC_EXCEPTIONS:
        return None


def _load_index_close_rows(symbol: str) -> list[tuple[str, float]]:
    path = INDEX_DAILY_DIR / f"{str(symbol)}_daily.csv"
    rows: list[tuple[str, float]] = []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                date_raw = str(row.get("date") or row.get("trade_date") or "").strip()[:10]
                close = _try_float(row.get("close"))
                if not date_raw or close is None or close <= 0.0:
                    continue
                rows.append((date_raw, float(close)))
    except _RECOVERABLE_POSITION_SIZING_DIAGNOSTIC_EXCEPTIONS:
        return []
    rows.sort(key=lambda x: x[0])
    return rows


def _market_regime_return_before_asof(*, rows: list[tuple[str, float]], as_of_date: str, days: int) -> float | None:
    eligible = [(d, c) for d, c in rows if str(d) < str(as_of_date)]
    if len(eligible) < int(days):
        return None
    start_close = float(eligible[-int(days)][1])
    end_close = float(eligible[-1][1])
    if start_close <= 0.0:
        return None
    return float(end_close / start_close - 1.0)


def _resolve_market_regime_position_cap(as_of_date: str) -> dict[str, Any]:
    source_path = INDEX_DAILY_DIR / f"{MARKET_REGIME_INDEX_SYMBOL}_daily.csv"
    market_index_facts = build_market_index_risk_facts(as_of_date=str(as_of_date), index_daily_dir=INDEX_DAILY_DIR)
    risk_floor = (
        dict(market_index_facts.get("risk_floor_read") or {})
        if isinstance(market_index_facts.get("risk_floor_read"), dict)
        else {}
    )
    index_facts = (
        dict((market_index_facts.get("index_facts") or {}).get(MARKET_REGIME_INDEX_SYMBOL) or {})
        if isinstance(market_index_facts.get("index_facts"), dict)
        else {}
    )
    multi_index_read = (
        dict(market_index_facts.get("multi_index_read") or {})
        if isinstance(market_index_facts.get("multi_index_read"), dict)
        else {}
    )
    risk_floor_bucket = str(risk_floor.get("bucket") or "normal")
    risk_floor_cap = float(risk_floor.get("cap") or MARKET_REGIME_DEFAULT_CAP)
    bucket_4_state = str(multi_index_read.get("bucket_4_state") or "unknown")
    cap_4_state = _try_float(multi_index_read.get("cap_if_promoted"))
    position_cap_4_status = str(multi_index_read.get("status") or "degraded")
    position_cap_4_reason = str(multi_index_read.get("reason") or "multi_index_read_unavailable")
    multi_index_ready = bool(
        position_cap_4_status == "ready"
        and bucket_4_state != "unknown"
        and cap_4_state is not None
    )
    if not multi_index_ready:
        bucket_4_state = "unknown"
        cap_4_state = None
        position_cap_4_status = "blocked_multi_index_unavailable"
        position_cap_4_reason = str(position_cap_4_reason or "multi_index_read_unavailable")
    position_cap_4_state_read = {
        "schema_version": "position_cap_4_state_read_v1",
        "status": position_cap_4_status,
        "source": "market_index_risk_facts.multi_index_read",
        "bucket_4_state": str(bucket_4_state),
        "risk_floor_state": str(multi_index_read.get("risk_floor_state") or risk_floor_bucket),
        "risk_floor_cap": float(risk_floor_cap),
        "cap_if_promoted": float(cap_4_state) if cap_4_state is not None else None,
        "cap_policy": str(multi_index_read.get("cap_policy") or "strong_equals_normal_30pct_no_auto_boost"),
        "reason": position_cap_4_reason,
        "strong_confirmations": (
            dict(multi_index_read.get("strong_confirmations") or {})
            if isinstance(multi_index_read.get("strong_confirmations"), dict)
            else {}
        ),
        "used_for_behavior": False,
        "facts_only": True,
        "no_behavior_change": True,
    }
    facts: dict[str, Any] = {
        "mode": MARKET_REGIME_POSITION_OVERLAY_V1,
        "index_symbol": MARKET_REGIME_INDEX_SYMBOL,
        "source_path": str(index_facts.get("source_path") or source_path).replace("\\", "/"),
        "as_of_date": str(as_of_date),
        "default_cap": float(MARKET_REGIME_DEFAULT_CAP),
        "short_risk_cap": float(MARKET_REGIME_SHORT_RISK_CAP),
        "extreme_risk_cap": float(MARKET_REGIME_EXTREME_RISK_CAP),
        "thresholds": {
            "short_risk_ret_3d_lte": float(MARKET_REGIME_SHORT_3D_THRESHOLD),
            "short_risk_ret_10d_lte": float(MARKET_REGIME_SHORT_10D_THRESHOLD),
            "extreme_risk_ret_30d_lte": float(MARKET_REGIME_EXTREME_30D_THRESHOLD),
            "extreme_risk_ret_60d_lte": float(MARKET_REGIME_EXTREME_60D_THRESHOLD),
        },
        "not_rl_action_source": True,
        "no_bayes_kelly_auto_override": True,
        "market_index_risk_facts_schema_version": str(market_index_facts.get("schema_version") or ""),
        "market_index_risk_facts_no_behavior_change": bool(market_index_facts.get("no_behavior_change", True)),
        "multi_index_readonly_state": dict(multi_index_read),
        "position_cap_4_state_read": dict(position_cap_4_state_read),
        "formal_bucket_source": "position_cap_4_state_read.bucket_4_state",
        "risk_floor_state": str(risk_floor_bucket),
        "risk_floor_cap": float(risk_floor_cap),
    }
    data_quality = dict(index_facts.get("data_quality") or {}) if isinstance(index_facts.get("data_quality"), dict) else {}
    if str(data_quality.get("status") or "") in {"missing", "empty"}:
        facts.update(
            {
                "status": "degraded",
                "reason": "market_regime_index_daily_missing_or_empty",
                "cap": float(MARKET_REGIME_DEFAULT_CAP),
                "bucket": "unknown",
                "returns": {},
            }
        )
        return facts

    returns = dict(risk_floor.get("returns") or {})
    facts["returns"] = dict(returns)
    if any(v is None for v in returns.values()):
        facts.update(
            {
                "status": "degraded",
                "reason": "insufficient_market_regime_index_history",
                "cap": float(MARKET_REGIME_DEFAULT_CAP),
                "bucket": "unknown",
                "available_observations_before_asof": int(data_quality.get("valid_rows") or 0),
            }
        )
        return facts
    if not multi_index_ready:
        facts.update(
            {
                "status": "degraded",
                "reason": str(position_cap_4_reason or "multi_index_read_unavailable"),
                "cap": float(MARKET_REGIME_DEFAULT_CAP),
                "bucket": "unknown",
                "available_observations_before_asof": int(data_quality.get("valid_rows") or 0),
            }
        )
        return facts
    facts.update(
        {
            "status": "success",
            "reason": str(position_cap_4_reason or risk_floor.get("reason") or "default_30pct"),
            "cap": float(cap_4_state),
            "bucket": str(bucket_4_state),
            "latest_index_date_before_asof": str(index_facts.get("latest_index_date_before_asof") or ""),
        }
    )
    return facts


def resolve_market_regime_position_cap_for_trading_policy(as_of_date: str) -> dict[str, Any]:
    """Public thin helper for TradingPolicy consumers.

    人话：在不触发 PositionSizing 正式行为的前提下，复用同一份正式四档市场事实，
    让 TradingPolicy 可以在更早的调用时序里拿到一致口径。
    """
    return _resolve_market_regime_position_cap(str(as_of_date))


def _bucket_id(lo: float, hi: float, *, is_last: bool) -> str:
    return f"[{lo:.2f},{hi:.2f}]" if is_last else f"[{lo:.2f},{hi:.2f})"


def _find_bucket(*, score: float, edges: list[float]) -> tuple[str, float, float] | None:
    if not edges or len(edges) < 2:
        return None
    s = _clamp01(float(score))
    for i in range(len(edges) - 1):
        lo = float(edges[i])
        hi = float(edges[i + 1])
        is_last = i == (len(edges) - 2)
        ok = (lo <= s <= hi) if is_last else (lo <= s < hi)
        if ok:
            return _bucket_id(lo, hi, is_last=is_last), lo, hi
    return None


def _bucket_shrink_from_expected_p10(*, expected_net_return_p10: float | None, target_edge: float) -> float | None:
    """
    Convert calibration bucket conservative estimate (p10) into a shrink factor in [0.70, 1.0].

    人话：如果 `这个分桶里最差的 10% 情况（p10）都可能亏钱`，就少买一点，减少 `扣费后小亏反复折腾`。
    """
    if expected_net_return_p10 is None:
        return None
    try:
        lcb = float(expected_net_return_p10)
    except (TypeError, ValueError, OverflowError):
        return None

    te = float(abs(target_edge)) if float(target_edge) != 0 else 0.02
    if lcb <= -float(te):
        return 0.70
    if lcb <= 0.0:
        # (-te, 0] -> [0.70, 0.90]
        x = float(max(0.0, min(1.0, (lcb + float(te)) / float(te))))
        return float(0.70 + 0.20 * x)
    if lcb < float(te):
        # (0, te) -> [0.90, 1.0]
        x = float(max(0.0, min(1.0, float(lcb) / float(te))))
        return float(0.90 + 0.10 * x)
    return 1.0


def _select_bayes_edge_horizon(*, calibration: dict[str, Any], posterior: dict[str, Any]) -> int:
    cal_diag = calibration.get("diagnostics") if isinstance(calibration.get("diagnostics"), dict) else {}
    post_gov = posterior.get("governed") if isinstance(posterior.get("governed"), dict) else {}
    post_diag = post_gov.get("diagnostics") if isinstance(post_gov.get("diagnostics"), dict) else {}
    cal_ready = {
        int(x)
        for x in (cal_diag.get("ready_horizons") or [])
        if str(x).strip().lstrip("-").isdigit()
    }
    post_ready = {
        int(x)
        for x in (post_diag.get("ready_horizons") or [])
        if str(x).strip().lstrip("-").isdigit()
    }
    common = set(cal_ready).intersection(post_ready)
    for horizon in EDGE_HORIZON_PREFERENCE:
        if int(horizon) in common:
            return int(horizon)
    if common:
        return int(sorted(common)[0])
    return int(DEFAULT_EDGE_HORIZON_DAYS)


def _apply_position_sizing_to_signals(
    *,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    signals: dict[str, dict[str, Any]],
    vol_evidence: dict[str, Any] | None,
    mode_requested: str,
    apply_mode_requested: str,
    calibration_evidence: dict[str, Any] | None = None,
    posterior_evidence: dict[str, Any] | None = None,
    mode_policy_evidence: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """
    Apply position sizing caps to signals.

    Modes:
    - off: no behavior change, diagnostics record disabled
    - kelly_cap_only: volatility-based cap only (no Bayes/calibration dependency)
    - bayes_kelly: reserved for Phase 0.5+ (not implemented here; will degrade)
    """
    mode_req = str(mode_requested or "off").strip().lower()
    mode_req0 = str(mode_req)  # keep original request for diagnostics (e.g., "auto")
    apply_req = str(apply_mode_requested or "shadow").strip().lower()
    if apply_req not in {"shadow", "enforce"}:
        apply_req = "shadow"
    candidate_behavior_allowed = bool(
        getattr(cfg, "position_sizing_candidate_behavior_allowed_override", False)
    )

    diag: dict[str, Any] = {
        "mode_requested": mode_req0,
        "mode_effective": "off",
        "apply_mode_requested": apply_req,
        "apply_mode_effective": "shadow",
        "status": "disabled",
        "reason": None,
        "as_of_date": str(as_of_date),
        "inputs": {
            "signal_symbol_count": int(len(signals or {})),
            "vol_evidence_status": str((vol_evidence or {}).get("status") or ""),
            "vol_evidence_lookback_days": (vol_evidence or {}).get("lookback_days"),
            "calibration_status": None,
            "posterior_status": None,
            "mode_policy_status": None,
            "mode_policy_mode_selected": None,
            "mode_policy_reason": None,
            "mode_policy_age_days_vs_as_of": None,
            "mode_policy_ready_for_governed_enforce": None,
        },
        "constraints": {
            "max_position_size": float(getattr(cfg, "max_position_size", 0.0) or 0.0),
            "target_gross_exposure": float(getattr(cfg, "target_gross_exposure", 0.0) or 0.0),
            "no_amplify_above_baseline": True,
        },
        "formal_boundary": {
            "status": "active",
            "target_owner_effective": "upstream_target_position",
            "behavior_scope_effective": "cap_shrink_fail_closed_only",
            "allowed_effects": ["cap", "shrink", "fail_closed"],
            "blocked_effects": ["scale_up", "target_owner_handoff", "new_buy_creation"],
            "no_amplify_above_baseline": True,
            "target_owner_handoff_retired": True,
            "posterior_scale_up_retired": True,
            "current_formal_default_mode": MARKET_REGIME_POSITION_OVERLAY_V1,
            "successor_target_candidate_used_for_behavior": None,
            "successor_target_candidate_role": None,
            "candidate_behavior_allowed": bool(candidate_behavior_allowed),
            "candidate_behavior_scope": (
                "research_compare_only"
                if candidate_behavior_allowed
                else "formal_mainline_blocked"
            ),
            "candidate_mode_requested": None,
            "candidate_mode_blocked": False,
            "candidate_mode_blocked_reason": None,
            "candidate_mode_blocked_output_policy": None,
        },
        "cap_method": None,
        "cap_reference": {},
        "per_symbol": {},
        "facts_only": True,
        "auto_mode_resolution": {
            "status": "not_applicable",
            "selected_mode_by_policy": None,
            "selected_mode_applied": None,
            "reason": None,
            "policy_ready_for_governed_enforce": None,
            "policy_window_end_max": None,
            "policy_age_days_vs_as_of": None,
        },
        "bayes_gate": {
            "status": "not_applicable",
            "selected_mode": None,
            "reason": None,
            "selected_horizon_days": None,
            "calibration": {
                "status": None,
                "reason": None,
                "ready_for_governed_enforce": None,
                "n_samples_total": None,
                "samples_by_horizon": None,
                "ready_horizons": None,
                "skipped": None,
            },
            "posterior": {
                "status": None,
                "reason": None,
                "ready_for_governed_enforce": None,
                "window_end_latest": None,
                "ready_horizons": None,
            },
        },
    }

    if not signals:
        diag["reason"] = "no_signals"
        return {}, diag

    if mode_req == "off":
        diag["reason"] = "mode_off"
        return dict(signals), diag

    # Auto mode: resolve to a concrete mode via policy SSOT.
    #
    # 关键约束（防 `历史回放/回测偷看未来`）：
    # - policy 的证据窗口(end)若晚于当前 as_of_date，则属于 `来自未来` 的结论，必须 fail-closed；
    # - policy 若过旧（age_days > max_age_days），也必须 fail-closed；
    # - policy 若未 ready_for_governed_enforce，也必须 fail-closed。
    if mode_req == "auto":
        auto_res = diag.get("auto_mode_resolution") if isinstance(diag.get("auto_mode_resolution"), dict) else {}
        auto_res["status"] = "resolving"
        pol = mode_policy_evidence if isinstance(mode_policy_evidence, dict) else _load_json_dict(MODE_POLICY_LAST)
        if isinstance(pol, dict):
            dec = pol.get("decision") if isinstance(pol.get("decision"), dict) else {}
            msel = str(dec.get("mode_selected") or "").strip().lower()
            diag["inputs"]["mode_policy_status"] = str(pol.get("status") or "")
            diag["inputs"]["mode_policy_mode_selected"] = msel or None
            diag["inputs"]["mode_policy_reason"] = str(dec.get("reason_human") or dec.get("reason") or "") or None
            auto_res["selected_mode_by_policy"] = msel or None
            auto_res["reason"] = str(dec.get("reason_human") or dec.get("reason") or "") or None
            try:
                ready = bool((pol.get("diagnostics") or {}).get("ready_for_governed_enforce"))
            except AttributeError:
                ready = False
            diag["inputs"]["mode_policy_ready_for_governed_enforce"] = bool(ready)
            auto_res["policy_ready_for_governed_enforce"] = bool(ready)
            try:
                we = str((pol.get("evidence") or {}).get("window_end_max") or "").strip()
                if we:
                    auto_res["policy_window_end_max"] = str(we)
                    from datetime import date as _date

                    age = int((_date.fromisoformat(str(as_of_date)) - _date.fromisoformat(we)).days)
                    diag["inputs"]["mode_policy_age_days_vs_as_of"] = int(age)
                    auto_res["policy_age_days_vs_as_of"] = int(age)
                    # Guard 1: from future vs as_of_date -> do not use it.
                    if age < 0:
                        mode_req = "kelly_cap_only"
                        diag["status"] = "degraded"
                        diag["reason"] = "auto_policy_from_future_default_kelly_cap_only"
                        auto_res["status"] = "degraded"
                        auto_res["selected_mode_applied"] = "kelly_cap_only"
                        auto_res["reason"] = "auto_policy_from_future_default_kelly_cap_only"
                    else:
                        # Guard 2: stale vs as_of_date -> do not use it.
                        try:
                            max_age = int(((pol.get("inputs") or {}).get("max_age_days")) or 21)
                        except (AttributeError, TypeError, ValueError, OverflowError):
                            max_age = 21
                        if int(age) > int(max_age):
                            mode_req = "kelly_cap_only"
                            diag["status"] = "degraded"
                            diag["reason"] = f"auto_policy_stale_default_kelly_cap_only:age_days={age}>max_age_days={max_age}"
                            auto_res["status"] = "degraded"
                            auto_res["selected_mode_applied"] = "kelly_cap_only"
                            auto_res["reason"] = str(diag["reason"])
            except _RECOVERABLE_POSITION_SIZING_DIAGNOSTIC_EXCEPTIONS:
                pass
            # Guard 3: policy not ready -> do not use it.
            if str(diag.get("status") or "") != "degraded" and not bool(diag["inputs"]["mode_policy_ready_for_governed_enforce"]):
                mode_req = "kelly_cap_only"
                diag["status"] = "degraded"
                diag["reason"] = "auto_policy_not_ready_default_kelly_cap_only"
                auto_res["status"] = "degraded"
                auto_res["selected_mode_applied"] = "kelly_cap_only"
                auto_res["reason"] = "auto_policy_not_ready_default_kelly_cap_only"

            if str(diag.get("status") or "") != "degraded":
                if msel in {"kelly_cap_only", "bayes_kelly"}:
                    mode_req = msel
                    auto_res["status"] = "success"
                    auto_res["selected_mode_applied"] = str(mode_req)
                else:
                    # Policy exists but doesn't give a usable selection; default to safe baseline.
                    mode_req = "kelly_cap_only"
                    diag["status"] = "degraded"
                    diag["reason"] = "auto_policy_invalid_default_kelly_cap_only"
                    auto_res["status"] = "degraded"
                    auto_res["selected_mode_applied"] = "kelly_cap_only"
                    auto_res["reason"] = "auto_policy_invalid_default_kelly_cap_only"
        else:
            mode_req = "kelly_cap_only"
            diag["status"] = "degraded"
            diag["reason"] = "auto_policy_missing_default_kelly_cap_only"
            auto_res["status"] = "degraded"
            auto_res["selected_mode_applied"] = "kelly_cap_only"
            auto_res["reason"] = "auto_policy_missing_default_kelly_cap_only"

    candidate_modes = {
        "bayes_kelly",
        BAYES_KELLY_SIZING_OVERLAY_V0,
        MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1,
    }
    if mode_req in candidate_modes and not candidate_behavior_allowed:
        blocked_reason = "candidate_mode_blocked_formal_mainline_no_synthetic_result"
        formal_boundary = diag.get("formal_boundary") if isinstance(diag.get("formal_boundary"), dict) else {}
        formal_boundary["candidate_mode_requested"] = str(mode_req)
        formal_boundary["candidate_mode_blocked"] = True
        formal_boundary["candidate_mode_blocked_reason"] = str(blocked_reason)
        formal_boundary["candidate_mode_blocked_output_policy"] = "return_original_signals"
        diag["formal_boundary"] = formal_boundary
        if mode_req in {"bayes_kelly", BAYES_KELLY_SIZING_OVERLAY_V0}:
            bayes_gate = diag.get("bayes_gate") if isinstance(diag.get("bayes_gate"), dict) else {}
            bayes_gate["status"] = "blocked_formal_mainline_candidate"
            bayes_gate["selected_mode"] = str(mode_req)
            bayes_gate["reason"] = str(blocked_reason)
            diag["bayes_gate"] = bayes_gate
        if mode_req0 == "auto":
            auto_res = diag.get("auto_mode_resolution") if isinstance(diag.get("auto_mode_resolution"), dict) else {}
            auto_res["status"] = "blocked_formal_mainline_candidate"
            auto_res["selected_mode_applied"] = None
            auto_res["reason"] = str(blocked_reason)
            diag["auto_mode_resolution"] = auto_res
        diag["mode_effective"] = str(mode_req)
        diag["apply_mode_effective"] = "shadow"
        diag["status"] = "blocked"
        diag["reason"] = str(blocked_reason)
        return dict(signals), diag

    if mode_req not in {
        "kelly_cap_only",
        "bayes_kelly",
        BAYES_KELLY_SIZING_OVERLAY_V0,
        "learning_intent_successor_v1",
        MARKET_REGIME_POSITION_OVERLAY_V1,
        MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1,
    }:
        diag["status"] = "degraded"
        diag["reason"] = f"unsupported_mode:{mode_req}"
        # Degrade to shadow: no behavior change.
        diag["mode_effective"] = "off"
        diag["apply_mode_effective"] = "shadow"
        return dict(signals), diag

    if mode_req in {
        "learning_intent_successor_v1",
        MARKET_REGIME_POSITION_OVERLAY_V1,
        MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1,
    }:
        out_signals: dict[str, dict[str, Any]] = {}
        per_symbol_out: dict[str, Any] = {}
        candidate_missing_count = 0
        candidate_guard_blocked_count = 0
        candidate_raise_retired_count = 0
        candidate_reduce_retired_count = 0
        cfg_max_pos = float(max(0.0, min(1.0, float(getattr(cfg, "max_position_size", 0.0) or 0.0))))
        max_pos = float(cfg_max_pos)
        market_regime_cap: float | None = None
        market_regime: dict[str, Any] | None = None
        market_regime_uses_4_state_behavior = mode_req in {
            MARKET_REGIME_POSITION_OVERLAY_V1,
            MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1,
        }
        market_regime_candidate_mode = mode_req == MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1
        if mode_req in {MARKET_REGIME_POSITION_OVERLAY_V1, MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1}:
            market_regime = _resolve_market_regime_position_cap(str(as_of_date))
            diag["market_regime_position_overlay_v1"] = dict(market_regime)
            cap_4_read_for_diag = dict(market_regime.get("position_cap_4_state_read") or {})
            market_regime_cap_4_state_used_for_behavior = bool(
                market_regime_uses_4_state_behavior
                and str(cap_4_read_for_diag.get("status") or "") == "ready"
                and _try_float(cap_4_read_for_diag.get("cap_if_promoted")) is not None
            )
            cap_4_read_for_diag["used_for_behavior"] = market_regime_cap_4_state_used_for_behavior
            cap_4_read_for_diag["formal_default_mode"] = MARKET_REGIME_POSITION_OVERLAY_V1
            diag["position_cap_4_state_read"] = dict(cap_4_read_for_diag)
            if market_regime_candidate_mode:
                cap_4_candidate = dict(market_regime.get("position_cap_4_state_read") or {})
                cap_4_candidate["used_for_behavior"] = market_regime_cap_4_state_used_for_behavior
                cap_4_candidate["candidate_mode"] = MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1
                cap_4_candidate["claim_boundary"] = "legacy_isolated_compare_alias_same_split_only_cap_as_formal"
                diag["position_cap_4_state_candidate"] = dict(cap_4_candidate)
                diag[MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1] = {
                    "status": str(market_regime.get("status") or ""),
                    "candidate_mode": MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1,
                    "formal_default_mode": MARKET_REGIME_POSITION_OVERLAY_V1,
                    "uses_4_state_cap_for_behavior": True,
                    "formal_default_allowed": False,
                    "facts_only_compare_candidate": True,
                    "same_cap_as_formal_4state": True,
                }
            diag["constraints"]["market_regime_cap"] = (
                _try_float((market_regime.get("position_cap_4_state_read") or {}).get("cap_if_promoted"))
                if market_regime_cap_4_state_used_for_behavior
                and isinstance(market_regime.get("position_cap_4_state_read"), dict)
                else market_regime.get("cap")
            )
            if str(market_regime.get("status") or "") != "success":
                cap_4_read = (
                    dict(market_regime.get("position_cap_4_state_read") or {})
                    if isinstance(market_regime.get("position_cap_4_state_read"), dict)
                    else {}
                )
                diag["status"] = "degraded"
                diag["reason"] = str(market_regime.get("reason") or "market_regime_unavailable")
                diag["mode_effective"] = str(mode_req)
                diag["apply_mode_effective"] = "shadow"
                diag["cap_method"] = str(mode_req)
                diag["per_symbol"] = {
                    str(sym): {
                        "base_target_position": float(max(0.0, _try_float((sig or {}).get("target_position")) or 0.0)),
                        "final_target_position": float(max(0.0, _try_float((sig or {}).get("target_position")) or 0.0)),
                        "market_regime": dict(market_regime),
                        "market_regime_position_bucket_4_state": str(cap_4_read.get("bucket_4_state") or "unknown"),
                        "market_regime_position_cap_4_state": _try_float(cap_4_read.get("cap_if_promoted")),
                        "market_regime_position_cap_4_state_used_for_behavior": False,
                        "reasons": [str(market_regime.get("reason") or "market_regime_unavailable")],
                        "protected_fields_unchanged": [
                            "orders",
                            "positions",
                            "reward",
                            "observation",
                            "action_space",
                            "training_label",
                        ],
                    }
                    for sym, sig in (signals or {}).items()
                    if isinstance(sig, dict)
                }
                return dict(signals), diag
            behavior_market_cap = (
                _try_float((market_regime.get("position_cap_4_state_read") or {}).get("cap_if_promoted"))
                if market_regime_cap_4_state_used_for_behavior
                and isinstance(market_regime.get("position_cap_4_state_read"), dict)
                else _try_float(market_regime.get("cap"))
            )
            market_regime_uses_4_state_behavior = market_regime_cap_4_state_used_for_behavior
            if behavior_market_cap is None:
                behavior_market_cap = float(MARKET_REGIME_DEFAULT_CAP)
            market_regime_cap = float(
                min(
                    float(cfg_max_pos if cfg_max_pos > 0.0 else MARKET_REGIME_DEFAULT_CAP),
                    float(behavior_market_cap),
                )
            )
        market_regime_4_state = (
            dict((market_regime or {}).get("position_cap_4_state_read") or {})
            if isinstance((market_regime or {}).get("position_cap_4_state_read"), dict)
            else {}
        )
        market_regime_cap_4_state = _try_float(market_regime_4_state.get("cap_if_promoted"))
        formal_boundary = diag.get("formal_boundary") if isinstance(diag.get("formal_boundary"), dict) else {}
        if mode_req == "learning_intent_successor_v1":
            formal_boundary["successor_target_candidate_used_for_behavior"] = False
            formal_boundary["successor_target_candidate_role"] = "diagnostic_only"
        elif mode_req in {MARKET_REGIME_POSITION_OVERLAY_V1, MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1}:
            formal_boundary["successor_target_candidate_used_for_behavior"] = None
            formal_boundary["successor_target_candidate_role"] = "not_requested"
        for sym, sig in (signals or {}).items():
            if not isinstance(sig, dict):
                continue
            s = str(sym)
            try:
                base_tp = float(sig.get("target_position") or 0.0)
            except (TypeError, ValueError, OverflowError):
                base_tp = 0.0
            base_tp = float(max(0.0, min(1.0, base_tp)))
            outputs = _learning_intent_successor_outputs_from_signal(sig)
            candidate_target = _try_float(outputs.get("local_intended_target_position_before_position_sizing"))
            candidate_action = str(outputs.get("local_action_intent_before_h3_team_gate_orders") or "").strip()
            policy_original_target = _try_float(sig.get("policy_original_target_position"))
            if policy_original_target is not None:
                guard_reference_target = float(max(0.0, min(1.0, float(policy_original_target))))
                guard_reference_source = "policy_original_target_position"
            else:
                guard_reference_target = float(base_tp)
                guard_reference_source = "target_position"
            candidate_target_after_cap = candidate_target
            if candidate_target_after_cap is not None and 0.0 <= float(candidate_target_after_cap) <= 1.0 and max_pos > 0.0:
                candidate_target_after_cap = float(min(float(candidate_target_after_cap), float(max_pos)))
            guard = _learning_intent_governed_apply_guard(
                base_target_position=float(guard_reference_target),
                candidate_target_position=candidate_target,
                candidate_target_position_after_cap=candidate_target_after_cap,
                guard_reference_source=str(guard_reference_source),
            )
            scoped_new_buy_entry_relaxation_applied = False
            if (
                not bool(guard.get("apply_allowed"))
                and "single_target_delta_exceeds_guard" in list(guard.get("blocked_reasons") or [])
                and _should_allow_scoped_new_buy_entry_guard_relaxation(
                    signal=sig,
                    candidate_action=str(candidate_action),
                    base_target_position=float(base_tp),
                    policy_original_target_position=policy_original_target,
                    candidate_target_position_after_cap=candidate_target_after_cap,
                )
            ):
                scoped_new_buy_entry_relaxation_applied = True
                guard = {
                    **dict(guard),
                    "status": "passed",
                    "apply_allowed": True,
                    "blocked_reasons": [],
                    "baseline_preserved_on_block": False,
                    "scoped_new_buy_entry_relaxation_applied": True,
                    "scoped_new_buy_entry_relaxation_reason": (
                        "candidate_target_at_least_half_of_policy_original_target_position"
                    ),
                }
            reasons: list[str] = []
            if candidate_target is None:
                candidate_missing_count += 1
                reasons.append("missing_learning_intent_successor_target_candidate")
            elif not bool(guard.get("apply_allowed")):
                candidate_guard_blocked_count += 1
                reasons.extend(list(guard.get("blocked_reasons") or []))
                reasons.append("learning_intent_successor_target_candidate_blocked_readonly")
            else:
                candidate_after_cap = float(max(0.0, min(1.0, float(candidate_target_after_cap or 0.0))))
                if candidate_after_cap > float(base_tp) + 1e-12:
                    candidate_raise_retired_count += 1
                    reasons.append("candidate_target_raise_retired_formal_behavior")
                elif candidate_after_cap + 1e-12 < float(base_tp):
                    candidate_reduce_retired_count += 1
                    reasons.append("candidate_target_reduce_retired_formal_behavior")
                else:
                    reasons.append("candidate_target_matches_baseline_readonly")

            final_tp = float(base_tp)
            if max_pos > 0.0 and final_tp > max_pos:
                final_tp = float(max_pos)
                reasons.append("cap_by_max_position_size")
            if market_regime_cap is not None and final_tp > float(market_regime_cap):
                final_tp = float(market_regime_cap)
                reasons.append(
                    "cap_by_market_regime_position_overlay_4state_candidate_v1"
                    if market_regime_candidate_mode
                    else "cap_by_market_regime_position_overlay_v1"
                )

            per_symbol_out[s] = {
                "base_target_position": float(base_tp),
                "guard_reference_target_position": float(guard_reference_target),
                "guard_reference_source": str(guard_reference_source),
                "policy_adjusted_target_position": float(base_tp) if bool(sig.get("policy_applied")) else None,
                "policy_original_target_position": (
                    float(policy_original_target) if policy_original_target is not None else None
                ),
                "learning_intent_successor_target_position": (
                    float(candidate_target) if candidate_target is not None else None
                ),
                "learning_intent_successor_target_position_after_cap": (
                    float(candidate_target_after_cap) if candidate_target_after_cap is not None else None
                ),
                "learning_intent_governed_apply_guard": dict(guard),
                "learning_intent_successor_action_intent": str(candidate_action) or None,
                "learning_intent_successor_target_behavior": {
                    "status": "diagnostic_only",
                    "reason": "formal_behavior_retired",
                    "used_for_behavior": False,
                    "no_behavior_change": True,
                },
                "formal_target_owner_effective": "upstream_target_position",
                "formal_behavior_scope_effective": "cap_shrink_fail_closed_only",
                "kelly_cap": float(max_pos),
                "market_regime_position_bucket_4_state": (
                    str(market_regime_4_state.get("bucket_4_state") or "")
                    if mode_req in {MARKET_REGIME_POSITION_OVERLAY_V1, MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1}
                    else ""
                ),
                "market_regime_position_cap_4_state": (
                    float(market_regime_cap_4_state) if market_regime_cap_4_state is not None else None
                ),
                "market_regime_position_cap_4_state_used_for_behavior": (
                    bool(market_regime_uses_4_state_behavior)
                    if mode_req in {MARKET_REGIME_POSITION_OVERLAY_V1, MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1}
                    else None
                ),
                "market_regime_position_overlay": (
                    dict(market_regime or {})
                    if mode_req in {MARKET_REGIME_POSITION_OVERLAY_V1, MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1}
                    else None
                ),
                "scoped_new_buy_entry_guard_relaxation_applied": bool(scoped_new_buy_entry_relaxation_applied),
                "bayes_edge": None,
                "final_target_position": float(final_tp),
                "volatility_annualized": None,
                "cap_multiplier": None,
                "posterior_scale": None,
                "posterior_shrink": None,
                "bucket_shrink": None,
                "reasons": list(reasons),
                "strength_explanation_contract": _strength_explanation_contract_from_signal(sig),
                "learning_intent_successor_candidate_readonly_trace": (
                    _learning_intent_candidate_readonly_trace_from_signal(sig)
                ),
                "learning_intent_independent_producer_shadow_trace": (
                    _learning_intent_independent_shadow_trace_from_signal(sig)
                ),
                "behavior_source": str(mode_req),
                "protected_fields_unchanged": [
                    "orders",
                    "positions",
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
            }

            row = dict(sig)
            row["learning_intent_governed_apply_allowed"] = bool(guard.get("apply_allowed"))
            row["learning_intent_governed_apply_guard_status"] = str(guard.get("status") or "")
            if apply_req == "enforce":
                row["target_position"] = float(final_tp)
                if mode_req in {MARKET_REGIME_POSITION_OVERLAY_V1, MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1}:
                    row["market_regime_position_overlay_mode"] = str(mode_req)
                    row["market_regime_position_cap_4_state"] = (
                        float(market_regime_cap_4_state) if market_regime_cap_4_state is not None else None
                    )
                    row["market_regime_position_bucket_4_state"] = str(
                        market_regime_4_state.get("bucket_4_state") or ""
                    )
                    row["market_regime_position_cap_4_state_used_for_behavior"] = bool(
                        market_regime_uses_4_state_behavior
                    )
                    row["position_sizing_behavior_chain"] = (
                        "baseline_target_then_market_regime_position_overlay_4state_candidate_v1"
                        if market_regime_candidate_mode
                        else "baseline_target_then_market_regime_position_overlay_v1"
                    )
                for legacy_field in (
                    "trader_intended_target_position",
                    "trader_intended_target_position_semantic",
                    "trader_intended_target_position_role",
                    "trader_local_action_intent",
                    "trader_local_action_intent_source",
                ):
                    row.pop(legacy_field, None)
            out_signals[s] = row

        diag["per_symbol"] = per_symbol_out
        diag["learning_intent_successor_target_behavior"] = {
            "status": "diagnostic_only",
            "reason": "formal_behavior_retired",
            "used_for_behavior": False,
            "no_behavior_change": True,
            "candidate_missing_count": int(candidate_missing_count),
            "candidate_guard_blocked_count": int(candidate_guard_blocked_count),
            "candidate_raise_retired_count": int(candidate_raise_retired_count),
            "candidate_reduce_retired_count": int(candidate_reduce_retired_count),
        }

        if mode_req in {MARKET_REGIME_POSITION_OVERLAY_V1, MARKET_REGIME_POSITION_OVERLAY_4STATE_CANDIDATE_V1}:
            blocked_reason = None
            formal_boundary = diag.get("formal_boundary") if isinstance(diag.get("formal_boundary"), dict) else {}
            if bool(formal_boundary.get("candidate_mode_blocked")):
                blocked_reason = str(formal_boundary.get("candidate_mode_blocked_reason") or "").strip() or None
            diag["status"] = "degraded" if blocked_reason else "success"
            diag["reason"] = str(blocked_reason or "ok")
            diag["mode_effective"] = str(mode_req)
            diag["apply_mode_effective"] = str(apply_req)
            diag["cap_method"] = (
                "baseline_target+market_regime_position_cap_4state_candidate_v1"
                if market_regime_candidate_mode
                else "baseline_target+market_regime_position_cap_4state_v1"
            )
            diag["bayes_kelly_overlay"] = {
                "status": "not_used",
                "reason": (
                    "market_regime_position_overlay_4state_candidate_v1_is_isolated_compare_candidate"
                    if market_regime_candidate_mode
                    else "market_regime_position_overlay_v1_is_current_formal_4state_mode"
                ),
                "research_compare_only": True,
            }
            return out_signals, diag

        diag["status"] = "success"
        diag["reason"] = "formal_behavior_retired_baseline_cap_only"
        diag["mode_effective"] = "learning_intent_successor_v1"
        diag["apply_mode_effective"] = str(apply_req)
        diag["cap_method"] = "baseline_target_cap_only_successor_target_diagnostic_only"
        diag["bayes_kelly_overlay"] = {
            "status": "not_used",
            "reason": "successor_target_owner_retired_no_bayes_chain",
            "research_compare_only": True,
        }
        return out_signals, diag

    # --- bayes_kelly readiness (may degrade to kelly_cap_only) ---
    bayes_ready = False
    bayes_degrade_reason: str | None = None
    calib = calibration_evidence if isinstance(calibration_evidence, dict) else None
    post = posterior_evidence if isinstance(posterior_evidence, dict) else None
    bayes_family_requested = mode_req in {"bayes_kelly", BAYES_KELLY_SIZING_OVERLAY_V0}

    if bayes_family_requested:
        bayes_gate = diag.get("bayes_gate") if isinstance(diag.get("bayes_gate"), dict) else {}
        bayes_gate["selected_mode"] = str(mode_req)
        bayes_gate["status"] = "checking"
        calib = calib if calib is not None else _load_json_dict(CALIB_LAST)
        post = post if post is not None else _load_json_dict(POSTERIOR_LAST)

        calib_diag = (calib or {}).get("diagnostics") if isinstance((calib or {}).get("diagnostics"), dict) else {}
        post_diag = (post or {}).get("diagnostics") if isinstance((post or {}).get("diagnostics"), dict) else {}
        diag["inputs"]["calibration_status"] = str(calib_diag.get("status") or "missing")
        diag["inputs"]["posterior_status"] = str(post_diag.get("status") or "missing")
        cal_gate = bayes_gate.get("calibration") if isinstance(bayes_gate.get("calibration"), dict) else {}
        post_gate = bayes_gate.get("posterior") if isinstance(bayes_gate.get("posterior"), dict) else {}
        cal_gate["status"] = str(calib_diag.get("status") or "missing")
        cal_gate["reason"] = str(calib_diag.get("reason") or "") or None
        cal_gate["n_samples_total"] = (calib_diag.get("n_samples_total") if isinstance(calib_diag, dict) else None)
        cal_gate["samples_by_horizon"] = (
            dict(calib_diag.get("samples_by_horizon")) if isinstance(calib_diag.get("samples_by_horizon"), dict) else None
        )
        cal_gate["ready_horizons"] = list(calib_diag.get("ready_horizons") or [])
        cal_gate["skipped"] = dict(calib_diag.get("skipped")) if isinstance(calib_diag.get("skipped"), dict) else None
        post_gate["status"] = str(post_diag.get("status") or "missing")
        post_gate["reason"] = str(post_diag.get("reason") or "") or None
        post_gate["ready_horizons"] = list(
            ((post or {}).get("governed") or {}).get("diagnostics", {}).get("ready_horizons") or []
        )
        try:
            post_gate["window_end_latest"] = str(((post or {}).get("governed") or {}).get("window_end_latest") or "") or None
        except _RECOVERABLE_POSITION_SIZING_DIAGNOSTIC_EXCEPTIONS:
            post_gate["window_end_latest"] = None

        calib_ready = bool(calib_diag.get("ready_for_governed_enforce")) if isinstance(calib_diag, dict) else False
        post_ready = bool(post_diag.get("ready_for_governed_enforce")) if isinstance(post_diag, dict) else False
        cal_gate["ready_for_governed_enforce"] = bool(calib_ready)
        post_gate["ready_for_governed_enforce"] = bool(post_ready)

        if calib is None:
            bayes_degrade_reason = "missing_score_return_calibration"
        elif not calib_ready:
            bayes_degrade_reason = f"insufficient_calibration_data:{calib_diag.get('reason')}"
        elif post is None:
            bayes_degrade_reason = "missing_position_sizing_posterior"
        elif not post_ready:
            bayes_degrade_reason = f"insufficient_posterior_data:{post_diag.get('reason')}"
        else:
            # Extra stale guard vs as_of_date (consumer-side safety net):
            # - Even if the posterior file was "ready" when generated, it must not influence a later as_of_date.
            try:
                asof_d = datetime.strptime(str(as_of_date), "%Y-%m-%d").date()
            except ValueError:
                asof_d = None

            stale_reason = None
            if asof_d is not None and isinstance(post, dict):
                try:
                    we = str(((post.get("governed") or {}).get("window_end_latest")) or "").strip()
                    max_age = int(((post.get("inputs") or {}).get("max_age_days")) or 21)
                    if we:
                        we_d = datetime.strptime(we, "%Y-%m-%d").date()
                        age = int((asof_d - we_d).days)
                        diag["inputs"]["posterior_age_days_vs_as_of"] = int(age)
                        if age > max_age:
                            stale_reason = f"stale_posterior_by_as_of_date:age_days={age}>max_age_days={max_age}"
                except (AttributeError, TypeError, ValueError, OverflowError):
                    pass

            if asof_d is not None and isinstance(calib, dict) and stale_reason is None:
                try:
                    we = str(((calib.get("inputs") or {}).get("window_end_latest")) or "").strip()
                    max_age = int(((calib.get("inputs") or {}).get("max_age_days")) or 21)
                    if we:
                        we_d = datetime.strptime(we, "%Y-%m-%d").date()
                        age = int((asof_d - we_d).days)
                        diag["inputs"]["calibration_age_days_vs_as_of"] = int(age)
                        if age > max_age:
                            stale_reason = f"stale_calibration_by_as_of_date:age_days={age}>max_age_days={max_age}"
                except (AttributeError, TypeError, ValueError, OverflowError):
                    pass

            if stale_reason:
                bayes_degrade_reason = str(stale_reason)
            else:
                bayes_ready = True

        bayes_gate["status"] = "success" if bayes_ready else "degraded"
        bayes_gate["reason"] = "ok" if bayes_ready else str(bayes_degrade_reason or "bayes_kelly_not_ready")

    # --- kelly_cap_only (volatility-based cap; bayes_kelly uses this cap + posterior shrink) ---
    diag["cap_method"] = "volatility_cap_v1" if not (bayes_family_requested and bayes_ready) else "volatility_cap_v1+posterior_shrink_v1"
    if mode_req == BAYES_KELLY_SIZING_OVERLAY_V0 and bayes_ready:
        diag["cap_method"] = "volatility_cap_v1+posterior_shrink_v1+sizing_overlay_v0"

    vols_raw = (vol_evidence or {}).get("annualized_volatility_by_symbol")
    vols: dict[str, float] = {}
    if isinstance(vols_raw, dict):
        for k, v in vols_raw.items():
            try:
                vv = float(v)
            except (TypeError, ValueError, OverflowError):
                continue
            if vv > 0.0:
                vols[str(k)] = float(vv)

    if not vols:
        # Evidence missing -> explicit degrade. Still return shadow result (no behavior change).
        diag["status"] = "degraded"
        diag["reason"] = "insufficient_vol_evidence"
        diag["mode_effective"] = "kelly_cap_only" if bayes_family_requested else str(mode_req)
        diag["apply_mode_effective"] = "shadow"
        # Provide a minimal per_symbol view (baseline == final) so UI still has something to show.
        per_symbol: dict[str, Any] = {}
        for sym, sig in (signals or {}).items():
            try:
                base_tp = float((sig or {}).get("target_position") or 0.0)
            except (AttributeError, TypeError, ValueError, OverflowError):
                base_tp = 0.0
            per_symbol[str(sym)] = {
                "base_target_position": float(base_tp),
                "kelly_cap": float(getattr(cfg, "max_position_size", 0.0) or 0.0),
                "bayes_edge": None,
                "final_target_position": float(base_tp),
                "volatility_annualized": None,
                "cap_multiplier": None,
                "posterior_shrink": None,
                "reasons": ["insufficient_vol_evidence"],
                "learning_intent_successor_candidate_readonly_trace": (
                    _learning_intent_candidate_readonly_trace_from_signal(sig or {})
                ),
                "learning_intent_independent_producer_shadow_trace": (
                    _learning_intent_independent_shadow_trace_from_signal(sig or {})
                ),
            }
        diag["per_symbol"] = per_symbol
        return dict(signals), diag

    vol_ref = _median(list(vols.values()))
    diag["cap_reference"] = {
        "method": "median_annualized_volatility",
        "median_annualized_volatility": float(vol_ref) if vol_ref is not None else None,
        "covered_count": int(len(vols)),
    }

    try:
        max_pos = float(getattr(cfg, "max_position_size", 0.0) or 0.0)
    except (TypeError, ValueError, OverflowError):
        max_pos = 0.0
    max_pos = float(max(0.0, min(1.0, max_pos)))

    out_signals: dict[str, dict[str, Any]] = {}
    per_symbol_out: dict[str, Any] = {}
    any_capped = False
    any_shrunk = False

    edge_horizon_days = int(DEFAULT_EDGE_HORIZON_DAYS)
    if bayes_family_requested and bayes_ready and isinstance(calib, dict) and isinstance(post, dict):
        edge_horizon_days = _select_bayes_edge_horizon(calibration=calib, posterior=post)
        bayes_gate = diag.get("bayes_gate") if isinstance(diag.get("bayes_gate"), dict) else {}
        bayes_gate["selected_horizon_days"] = int(edge_horizon_days)

    # Calibration lookup (default trader_type; selected mature horizon).
    calib_edges: list[float] = []
    calib_buckets_by_id: dict[str, dict[str, Any]] = {}
    if bayes_family_requested and bayes_ready and isinstance(calib, dict):
        try:
            calib_edges = [float(x) for x in ((calib.get("inputs") or {}).get("bucket_edges") or [])]
        except (TypeError, ValueError, OverflowError):
            calib_edges = []
        try:
            d = (calib.get("results") or {}).get("default") if isinstance((calib.get("results") or {}).get("default"), dict) else {}
            h = d.get(str(edge_horizon_days)) if isinstance(d.get(str(edge_horizon_days)), dict) else {}
            bb = h.get("buckets") if isinstance(h.get("buckets"), list) else []
            for b in bb:
                if not isinstance(b, dict):
                    continue
                bid = str(b.get("bucket_id") or "").strip()
                if bid:
                    calib_buckets_by_id[str(bid)] = dict(b)
        except _RECOVERABLE_POSITION_SIZING_DIAGNOSTIC_EXCEPTIONS:
            calib_buckets_by_id = {}

    # Posterior lookup (governed posteriors; selected mature horizon).
    post_by_trader: dict[str, dict[str, Any]] = {}
    if bayes_family_requested and bayes_ready and isinstance(post, dict):
        try:
            gov = post.get("governed") if isinstance(post.get("governed"), dict) else {}
            posteriors = gov.get("posteriors") if isinstance(gov.get("posteriors"), dict) else {}
            for t, t_out in posteriors.items():
                if not isinstance(t_out, dict):
                    continue
                h_out = t_out.get(str(edge_horizon_days)) if isinstance(t_out.get(str(edge_horizon_days)), dict) else {}
                edge = h_out.get("edge") if isinstance(h_out.get("edge"), dict) else {}
                if edge:
                    post_by_trader[str(t)] = dict(edge)
        except _RECOVERABLE_POSITION_SIZING_DIAGNOSTIC_EXCEPTIONS:
            post_by_trader = {}

    overlay_breadth_fact: dict[str, Any] | None = None
    overlay_price_facts: dict[str, dict[str, Any]] = {}
    overlay_base_exposure = 0.0
    for _sym, _sig in (signals or {}).items():
        if isinstance(_sig, dict):
            overlay_base_exposure += float(max(0.0, _try_float(_sig.get("target_position")) or 0.0))
    if mode_req == BAYES_KELLY_SIZING_OVERLAY_V0 and bayes_ready:
        overlay_breadth_fact = _load_market_breadth_overlay_fact(str(as_of_date))
        overlay_price_facts = _load_price_overlay_facts(
            as_of_date=str(as_of_date),
            symbols={str(s) for s in (signals or {}).keys()},
        )
        diag["sizing_overlay_v0"] = {
            "status": "checking",
            "mode": BAYES_KELLY_SIZING_OVERLAY_V0,
            "claim_boundary": "position_sizing_overlay_not_trader_action_source",
            "market_breadth": dict(overlay_breadth_fact),
            "stock_daily_dir": str(STOCK_DAILY_DIR).replace("\\", "/"),
            "base_exposure_for_score_threshold": float(overlay_base_exposure),
            "formal_action_source_changed": False,
        }

    for sym, sig in (signals or {}).items():
        if not isinstance(sig, dict):
            continue
        try:
            base_tp = float(sig.get("target_position") or 0.0)
        except (TypeError, ValueError, OverflowError):
            base_tp = 0.0
        base_tp = float(max(0.0, base_tp))
        base_tp0 = float(base_tp)  # keep the true baseline for diagnostics
        effective_tp = float(base_tp0)  # may be shrunk by posterior (bayes_kelly)

        v = vols.get(str(sym))
        cap_mult: float | None = None
        cap: float = float(max_pos)
        reasons: list[str] = []
        if v is not None and v > 0.0 and vol_ref is not None and vol_ref > 0.0:
            try:
                cap_mult = float(min(1.0, float(vol_ref) / float(v)))
            except (TypeError, ValueError, OverflowError, ZeroDivisionError):
                cap_mult = None
            if cap_mult is not None:
                cap = float(max_pos) * float(max(0.0, min(1.0, cap_mult)))
        else:
            reasons.append("missing_volatility")

        bayes_edge: dict[str, Any] | None = None
        posterior_scale: float | None = None
        posterior_shrink: float | None = None
        bucket_shrink: float | None = None

        if bayes_family_requested and bayes_ready:
            # (A) per-symbol edge (score bucket -> net return distribution)
            score = _try_float(sig.get("policy_entry_score"))
            score_src = "policy_entry_score"
            if score is None:
                score = _try_float(sig.get("confidence"))
                score_src = "confidence"
            strength_contract = _strength_explanation_contract_from_signal(sig)
            if score is not None and calib_edges:
                binfo = _find_bucket(score=float(score), edges=list(calib_edges))
                if binfo is not None:
                    bid, lo, hi = binfo
                    b = calib_buckets_by_id.get(str(bid))
                    n_b = int((b or {}).get("n_samples") or 0) if isinstance(b, dict) else 0
                    bayes_edge = {
                        "horizon_days": int(edge_horizon_days),
                        "score": float(_clamp01(float(score))),
                        "score_source": str(score_src),
                        "score_source_strength_contract_status": str(strength_contract.get("status") or ""),
                        "score_source_strength_owner": str(strength_contract.get("strength_explanation_owner") or ""),
                        "bucket_id": str(bid),
                        "bucket_score_min": float(lo),
                        "bucket_score_max": float(hi),
                        "n_samples": int(n_b),
                        "expected_net_return_mean": _try_float((b or {}).get("expected_net_return_mean")) if isinstance(b, dict) else None,
                        "expected_net_return_p10": _try_float((b or {}).get("expected_net_return_p10")) if isinstance(b, dict) else None,
                        "expected_net_return_p90": _try_float((b or {}).get("expected_net_return_p90")) if isinstance(b, dict) else None,
                        "uncertainty_se": _try_float((b or {}).get("uncertainty_se")) if isinstance(b, dict) else None,
                        "uncertainty_std": _try_float((b or {}).get("uncertainty_std")) if isinstance(b, dict) else None,
                        "status": "ok" if n_b >= int(MIN_BUCKET_SAMPLES_FALLBACK) else "low_samples",
                    }
                    if bayes_edge.get("status") == "ok":
                        bucket_shrink = _bucket_shrink_from_expected_p10(
                            expected_net_return_p10=_try_float(bayes_edge.get("expected_net_return_p10")),
                            target_edge=float(DEFAULT_TARGET_EDGE),
                        )
                        if bucket_shrink is not None and bucket_shrink + 1e-12 < 1.0:
                            reasons.append("shrink_by_low_bucket_p10")

            # (B) per-trader posterior shrink (weighted by contribution)
            tw_raw = sig.get("trader_weights") if isinstance(sig.get("trader_weights"), dict) else {}
            wsum = 0.0
            lcb_wsum = 0.0
            for t, w in (tw_raw or {}).items():
                ww = _try_float(w)
                if ww is None or ww <= 0:
                    continue
                edge = post_by_trader.get(str(t))
                lcb = _try_float((edge or {}).get("lcb")) if isinstance(edge, dict) else None
                if lcb is None:
                    continue
                wsum += float(ww)
                lcb_wsum += float(ww) * float(lcb)

            lcb_avg = float(lcb_wsum / wsum) if wsum > 0 else None
            from zcore.position_sizing.bayes_posterior import scale_factor_from_edge_lcb

            posterior_scale = float(
                scale_factor_from_edge_lcb(edge_lcb=lcb_avg, target_edge=float(DEFAULT_TARGET_EDGE))
            )
            posterior_shrink = float(min(1.0, float(posterior_scale)))
            scale_effective = float(posterior_scale)
            if bucket_shrink is not None and float(bucket_shrink) + 1e-12 < 1.0:
                # Do NOT double-punish by multiplying two conservative scalars; take the stricter one.
                # If bucket_shrink==1.0, it should not disable a posterior boost.
                scale_effective = float(min(scale_effective, float(bucket_shrink)))
            # Apply shrink to the baseline target itself (not only the cap),
            # otherwise bayes_kelly would almost never change behavior when base targets are already far below caps.
            #
            # 人话：后验差时 `整体更保守`，即便没碰到单票上限也会少买一点，减少回撤风险。
            effective_scale = float(max(0.0, min(1.0, scale_effective)))
            effective_tp = float(base_tp0) * float(effective_scale)
            if effective_tp + 1e-12 < float(base_tp0):
                any_shrunk = True
                if posterior_shrink is not None and posterior_shrink + 1e-12 < 1.0:
                    reasons.append("shrink_by_low_posterior")
            elif posterior_scale is not None and posterior_scale > 1.0 + 1e-12:
                reasons.append("boost_by_high_posterior_candidate_retired")

        elif bayes_family_requested and not bayes_ready:
            # 请求了 Bayes，但证据未就绪：按 kelly_cap_only 继续（仍可 enforce），并把原因写清楚。
            reasons.append(str(bayes_degrade_reason or "bayes_kelly_not_ready"))

        final_tp = float(min(effective_tp, cap))
        if final_tp + 1e-12 < effective_tp:
            any_capped = True
            reasons.append("cap_by_volatility")

        overlay_decision = None
        overlay_flags: list[str] = []
        overlay_reasons: list[str] = []
        overlay_price_fact: dict[str, Any] | None = None
        overlay_target_before = float(final_tp)
        if mode_req == BAYES_KELLY_SIZING_OVERLAY_V0 and bayes_ready:
            score_for_overlay = _try_float(sig.get("policy_entry_score"))
            if score_for_overlay is None:
                score_for_overlay = _try_float(sig.get("confidence"))
            overlay_price_fact = dict(overlay_price_facts.get(str(sym)) or {})
            overlay_decision, overlay_target, overlay_reasons, overlay_flags = _apply_sizing_overlay_v0(
                base_target_position=float(base_tp0),
                bayes_target_position=float(final_tp),
                policy_entry_score=score_for_overlay,
                exposure_after_bayes=float(overlay_base_exposure),
                breadth_fact=dict(overlay_breadth_fact or {}),
                price_fact=dict(overlay_price_fact),
            )
            final_tp = float(max(0.0, min(float(final_tp), float(overlay_target))))
            if final_tp + 1e-12 < float(overlay_target_before):
                any_shrunk = True
            reasons.extend([r for r in overlay_reasons if r not in reasons])

        per_symbol_payload = {
            "base_target_position": float(base_tp0),
            "kelly_cap": float(cap),
            "bayes_edge": dict(bayes_edge) if isinstance(bayes_edge, dict) else None,
            "final_target_position": float(final_tp),
            "volatility_annualized": float(v) if v is not None else None,
            "cap_multiplier": float(cap_mult) if cap_mult is not None else None,
            "posterior_scale": float(posterior_scale) if posterior_scale is not None else None,
            "posterior_shrink": float(posterior_shrink) if posterior_shrink is not None else None,
            "bucket_shrink": float(bucket_shrink) if bucket_shrink is not None else None,
            "reasons": list(reasons),
            "strength_explanation_contract": _strength_explanation_contract_from_signal(sig),
            "learning_intent_successor_candidate_readonly_trace": (
                _learning_intent_candidate_readonly_trace_from_signal(sig)
            ),
            "learning_intent_independent_producer_shadow_trace": (
                _learning_intent_independent_shadow_trace_from_signal(sig)
            ),
        }
        if mode_req == BAYES_KELLY_SIZING_OVERLAY_V0:
            per_symbol_payload["sizing_overlay_v0"] = {
                "decision": overlay_decision or "not_applicable",
                "target_before_overlay": float(overlay_target_before),
                "target_after_overlay": float(final_tp),
                "reasons": list(overlay_reasons),
                "price_flags": list(overlay_flags),
                "price_facts": dict(overlay_price_fact or {}),
                "not_trader_action_source": True,
            }
        per_symbol_out[str(sym)] = per_symbol_payload

        row = dict(sig)
        if apply_req == "enforce":
            row["target_position"] = float(final_tp)
        out_signals[str(sym)] = row

    diag["per_symbol"] = per_symbol_out
    if bayes_family_requested:
        if bayes_ready:
            diag["mode_effective"] = str(mode_req)
            diag["apply_mode_effective"] = apply_req
            diag["status"] = "success"
            diag["reason"] = "ok" if (any_capped or any_shrunk) else "ok_no_cap_triggered"
            if mode_req == BAYES_KELLY_SIZING_OVERLAY_V0 and isinstance(diag.get("sizing_overlay_v0"), dict):
                decisions: dict[str, int] = {}
                for row in per_symbol_out.values():
                    ov = row.get("sizing_overlay_v0") if isinstance(row, dict) else {}
                    dec = str((ov or {}).get("decision") or "unknown")
                    decisions[dec] = int(decisions.get(dec, 0)) + 1
                diag["sizing_overlay_v0"]["status"] = "success"
                diag["sizing_overlay_v0"]["decision_counts"] = dict(sorted(decisions.items()))
        else:
            diag["mode_effective"] = "kelly_cap_only"
            diag["apply_mode_effective"] = apply_req
            diag["status"] = "degraded"
            diag["reason"] = str(bayes_degrade_reason or "bayes_kelly_not_ready")
    else:
        diag["mode_effective"] = "kelly_cap_only"
        diag["apply_mode_effective"] = apply_req
        base_reason = "ok" if any_capped else "ok_no_cap_triggered"
        if str(diag.get("status") or "") == "degraded" and diag.get("reason"):
            # Preserve explicit auto-policy degradation reason (禁止 silent fallback) while still
            # reporting whether cap triggered.
            diag["reason"] = f"{diag['reason']}; {base_reason}"
        else:
            diag["status"] = "success"
            diag["reason"] = base_reason
    return out_signals, diag


__all__ = ["_apply_position_sizing_to_signals"]
