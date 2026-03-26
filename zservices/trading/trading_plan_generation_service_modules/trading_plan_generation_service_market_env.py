# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py
# 文件: trading_plan_generation_service_market_env.py
# 职责: MarketEnv evidence + cap_factor + trader suggestions（facts-only）实现下沉。

from __future__ import annotations

from typing import Any

import pandas as pd

from zservices.market_env.daily_facts_runtime import load_active_market_env_daily_fact


def _try_get_market_env_evidence(
    *,
    as_of_date: str,
    index_symbol: str = "000001.SH",
    lookback_days: int = 120,
) -> dict[str, Any]:
    """Get MarketEnvJudge evidence using local index SSOT only (facts/evidence only)."""
    import zservices.trading.trading_plan_generation_service as svc

    _get_unified_data_manager = svc._get_unified_data_manager
    _date_minus_days = svc._date_minus_days
    _try_extract_df_max_date_yyyymmdd = svc._try_extract_df_max_date_yyyymmdd

    out: dict[str, Any] = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "index_symbol": str(index_symbol),
        "lookback_days": int(lookback_days),
    }
    cached_row, cache_diag = load_active_market_env_daily_fact(
        as_of_date=str(as_of_date),
        index_symbol=str(index_symbol),
        lookback_days=int(lookback_days),
    )
    if cached_row:
        out.update(
            {
                "status": "success",
                "as_of_date": str(as_of_date),
                "index_symbol": str(index_symbol),
                "start_date": str(as_of_date),
                "end_date": str(cached_row.get("trade_date") or as_of_date),
                "environment": str(cached_row.get("market_environment") or ""),
                "confidence": float(cached_row.get("market_env_confidence") or 0.0),
                "probability_distribution": {},
                "volatility_state": str(cached_row.get("market_volatility_state") or ""),
                "trend_direction": str(cached_row.get("market_trend_direction") or ""),
                "trend_strength": float(cached_row.get("market_trend_strength") or 0.0),
                "model_version": str(cached_row.get("market_env_model_version_id") or cache_diag.get("model_version_id") or ""),
                "processing_time_ms": 0.0,
                "risk_level": str(cached_row.get("market_risk_level") or ""),
                "source": "market_env_daily_facts",
                "cache_diag": dict(cache_diag),
            }
        )
        return out
    try:
        data_manager = _get_unified_data_manager()
    except Exception as exc:
        out["reason"] = f"data_manager_load_error: {exc}"
        out["cache_diag"] = dict(cache_diag)
        return out

    start_date = _date_minus_days(str(as_of_date), days=int(lookback_days))
    out["start_date"] = str(start_date)

    try:
        idx = data_manager.load_index_data(
            str(index_symbol),
            start_date=str(start_date),
            end_date=str(as_of_date),
            with_indicators=False,
        )
    except Exception as exc:
        out["reason"] = f"load_index_data_error: {exc}"
        out["cache_diag"] = dict(cache_diag)
        return out

    if idx is None or getattr(idx, "empty", True):
        out["reason"] = "index_data_missing"
        out["cache_diag"] = dict(cache_diag)
        return out

    # Contract expects trade_date; UnifiedDataManager provides `date` as Timestamp.
    try:
        df = idx.copy()
        if "trade_date" not in df.columns:
            if "date" in df.columns:
                df["trade_date"] = pd.to_datetime(df["date"]).dt.strftime("%Y%m%d")
            else:
                mx = _try_extract_df_max_date_yyyymmdd(df)
                if mx is not None:
                    df["trade_date"] = str(mx)
        # Ensure minimal required columns exist.
        required = ["trade_date", "close", "open", "high", "low", "volume"]
        if any(c not in df.columns for c in required):
            out["reason"] = f"index_data_missing_columns:{[c for c in required if c not in df.columns]}"
            return out
        # Observability/fail-fast: distinguish 'neutral' vs 'no/short data' explicitly.
        try:
            out['input_rows'] = int(len(df))
            td = df['trade_date'].dropna().astype(str)
            out['input_trade_date_min'] = str(td.min()) if len(td) else None
            out['input_trade_date_max'] = str(td.max()) if len(td) else None
            min_bars = 20
            warn_bars = 60
            out['min_required_bars'] = int(min_bars)
            out['warn_short_history_bars'] = int(warn_bars)
            if int(len(df)) < int(min_bars):
                out['status'] = 'failed'
                out['reason'] = f"index_data_too_short:{len(df)}<{min_bars}"
                out["cache_diag"] = dict(cache_diag)
                return out
            warnings = []
            if int(len(df)) < int(warn_bars):
                warnings.append(f"short_history:{len(df)}<{warn_bars}")
            if warnings:
                out['warnings'] = warnings
        except Exception:
            # Never block plan generation on observability-only fields.
            pass

    except Exception as exc:
        out["reason"] = f"index_data_prepare_error: {exc}"
        out["cache_diag"] = dict(cache_diag)
        return out

    try:
        from zservices.market_env.market_env_judge_service import (
            MarketEnvJudgeService,
            ServiceConfig,
        )

        svc = MarketEnvJudgeService(config=ServiceConfig())
        state = svc.judge_market_state(index_data=df)
        risk_level = None
        try:
            risk_level = svc._assess_risk_level(state)  # noqa: SLF001
        except Exception:
            risk_level = None

        prob = {}
        try:
            for env, p in (state.probability_distribution or {}).items():
                key = getattr(env, "value", None) or str(env)
                prob[str(key)] = float(p)
        except Exception:
            prob = {}

        out.update({
            "status": "success",
            "as_of_date": str(as_of_date),
            "index_symbol": str(index_symbol),
            "start_date": str(start_date),
            "end_date": str(as_of_date),
            "environment": getattr(state.environment, "value", str(state.environment)),
            "confidence": float(state.confidence),
            "probability_distribution": prob,
            "volatility_state": getattr(state.volatility_state, "value", str(state.volatility_state)),
            "trend_direction": getattr(state.trend_direction, "value", str(state.trend_direction)),
            "trend_strength": float(state.trend_strength),
            "model_version": getattr(state, "model_version", None),
            "processing_time_ms": getattr(state, "processing_time_ms", None),
            "risk_level": risk_level,
            "source": "recomputed_runtime",
            "cache_diag": dict(cache_diag),
        })
        return out
    except Exception as exc:
        out["reason"] = f"market_env_judge_error: {exc}"
        out["cache_diag"] = dict(cache_diag)
        return out




def _suggest_cap_factor_from_market_env_evidence(evidence: dict[str, Any] | None) -> float:
    """Suggest a conservative cap_factor from MarketEnv evidence (governed artifacts only).

    IMPORTANT: This must not change default consumer behavior by itself. It is only used
    to emit optional governed artifacts / diagnostics.
    """
    e = evidence or {}
    if str(e.get("status") or "").lower() != "success":
        return 1.0
    risk = str(e.get("risk_level") or "").lower()
    if risk == "high":
        return 0.6
    if risk == "medium":
        return 0.85
    if risk == "low":
        return 1.0
    return 1.0




def _merge_cap_factor(*, base: float, extra: float) -> float:
    try:
        b = float(base)
    except Exception:
        b = 1.0
    try:
        x = float(extra)
    except Exception:
        x = 1.0
    if b <= 0.0:
        b = 1.0
    if x <= 0.0:
        x = 1.0
    return float(min(b, x))




def _derive_market_env_trader_suggestions_from_evidence(
    *,
    as_of_date: str,
    evidence: dict[str, Any] | None,
    traders: list[str],
) -> dict[str, Any]:
    """Evidence-only: per-trader adaptation suggestions derived from MarketEnv evidence.

    Design:
    - No additional MarketEnv “trader style” mapping to avoid brainsplit.
    - Deterministic, local-only, and fully observable in diagnostics.
    """
    import zservices.trading.trading_plan_generation_service as svc

    _dedup_keep_order = svc._dedup_keep_order

    out: dict[str, Any] = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "mapping_version": "local_prob_matrix_v1",
        "suggestions": {},
    }
    e = evidence or {}
    if str(e.get("status") or "").lower() != "success":
        # Propagate the underlying reason (e.g., index_data_missing) for observability.
        out["reason"] = str(e.get("reason") or "market_env_evidence_missing_or_failed")
        return out
    # Preserve the canonical environment label so downstream consumers (e.g., arbitration weights)
    # do not need to reload MarketEnv evidence (avoid duplicate IO / brainsplit).
    if e.get("environment"):
        out["environment"] = str(e.get("environment"))
    if e.get("confidence") is not None:
        try:
            out["confidence"] = float(e.get("confidence"))
        except Exception:
            pass
    prob_raw = e.get("probability_distribution")
    prob = prob_raw if isinstance(prob_raw, dict) else {}

    def _p(key: str) -> float:
        try:
            return float(prob.get(key, 0.0) or 0.0)
        except Exception:
            return 0.0

    # Preference weights (business-owned, minimal, deterministic):
    # - stable: prefer low volatility / range-bound / neutral
    # - trend: prefer trend up/down
    # - opportunistic: prefer high volatility
    # - explorer: prefer high volatility + trend (exploration-friendly)
    prefs: dict[str, dict[str, float]] = {
        "stable": {
            "low_volatility": 1.0,
            "calm_sideways": 0.8,
            "range_bound": 0.8,
            "neutral": 0.6,
        },
        "trend": {
            "trend_up": 1.0,
            "trend_down": 1.0,
            "bull_market": 0.6,
            "bear_market": 0.6,
        },
        "opportunistic": {"high_volatility": 1.0, "volatile_sideways": 0.6},
        "explorer": {"high_volatility": 0.8, "trend_up": 0.6, "trend_down": 0.6},
    }

    suggestions: dict[str, Any] = {}
    for tr in _dedup_keep_order([str(t) for t in traders if str(t)]):
        key = str(tr).strip().lower()
        w = prefs.get(key, {})
        if not w:
            continue
        num = 0.0
        den = 0.0
        for env_key, weight in w.items():
            num += float(max(0.0, float(weight))) * float(_p(str(env_key)))
            den += float(max(0.0, float(weight)))
        adap = float(num / den) if den > 0 else 0.0
        adap = float(max(0.0, min(1.0, adap)))
        suggestions[key] = {
            "adaptation_score": float(adap),
            "recommended_position_size": float(0.5 + 0.5 * adap),
        }

    out["status"] = "success"
    out["suggestions"] = suggestions
    out["trader_count"] = int(len(traders or []))
    out["market_env"] = {
        "environment": str(e.get("environment") or ""),
        "confidence": e.get("confidence"),
        "risk_level": str(e.get("risk_level") or ""),
    }
    return out
