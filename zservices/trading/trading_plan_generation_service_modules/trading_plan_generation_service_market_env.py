# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py
# 文件: trading_plan_generation_service_market_env.py
# 职责: MarketEnv evidence + cap_factor + trader suggestions（facts-only）实现下沉。

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Protocol, cast

import pandas as pd

from share.contracts.market_env_contracts import build_market_env_axis_probability_read
from zservices.trading.market_env_behavior_gate import evaluate_market_env_behavior_gate

READONLY_MARKET_ENV_PLAN_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    json.JSONDecodeError,
    RuntimeError,
    TypeError,
    ValueError,
    OverflowError,
    AttributeError,
    KeyError,
)

JsonDict = dict[str, object]


class _UnifiedDataManagerGetter(Protocol):
    def __call__(self) -> _UnifiedDataManagerLike: ...


class _UnifiedDataManagerLike(Protocol):
    def load_index_data(
        self,
        symbol: str,
        *,
        start_date: str,
        end_date: str,
        with_indicators: bool,
    ) -> pd.DataFrame | None: ...


class _MarketEnvJudge(Protocol):
    def judge_market_state(self, *, index_data: pd.DataFrame) -> _MarketEnvStateLike: ...


class _MarketEnvEnumLike(Protocol):
    @property
    def value(self) -> object: ...


class _MarketEnvStateLike(Protocol):
    probability_distribution: Mapping[object, object]
    volatility_state: _MarketEnvEnumLike
    trend_direction: _MarketEnvEnumLike
    trend_strength: object
    legacy_cross_axis_confidence: object
    model_version: object
    processing_time_ms: object


def _dict_or_empty(value: object) -> JsonDict:
    return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else {}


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
    except (TypeError, ValueError, OverflowError):
        return float(default)
    return float(default)


def _try_read_json_dict(path: str | Path) -> JsonDict | None:
    try:
        p = Path(path)
        if not p.exists():
            return None
        raw = p.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return _dict_or_empty(obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _norm_path(value: object) -> str | None:
    s = str(value or "").strip()
    return s.replace("\\", "/") if s else None


def load_market_env_plan_metadata(*, market_env_evidence: Mapping[str, object] | None) -> JsonDict:
    evidence = _dict_or_empty(market_env_evidence)
    cache_diag = _dict_or_empty(evidence.get("cache_diag"))
    override_bound = evidence.get("replay_bound") is True
    pointer_path = Path(
        str(
            evidence.get("pointer_path")
            or cache_diag.get("pointer_path")
            or "runtime_data/market_env_daily_facts_last.json"
        )
    )
    pointer = {} if override_bound else (_try_read_json_dict(pointer_path) or {})
    feature_profile = (
        str(pointer.get("model_feature_profile") or "").strip()
        or str(cache_diag.get("feature_profile") or "").strip()
        or "unknown"
    )
    model_version = (
        str(pointer.get("model_version_id") or "").strip()
        or str(cache_diag.get("model_version_id") or "").strip()
        or str(evidence.get("model_version") or "").strip()
        or "unknown"
    )
    status = "ready" if (pointer or str(evidence.get("status") or "").lower() in {"success", "ready"}) else ("partial" if evidence else "missing")
    return {
        "status": status,
        "source": str(evidence.get("source") or "runtime_data/market_env_daily_facts_last.json"),
        "binding_scope": "replay_bound_evidence" if override_bound else "plan_generation_current_pointer_diagnostic",
        "binding_semantics": "not_rl_or_selector_observation_binding",
        "feature_profile": feature_profile,
        "model_version": model_version,
        "pointer_generated_at": str(
            pointer.get("generated_at_utc")
            or evidence.get("pointer_generated_at")
            or cache_diag.get("pointer_generated_at")
            or ""
        ).strip() or None,
        "pointer_path": _norm_path(pointer_path),
        "pointer_status": str(pointer.get("status") or "").strip() or None,
        "as_of_date": str(evidence.get("as_of_date") or "").strip() or None,
    }


def _parse_probability_distribution(value: object) -> dict[str, float]:
    raw = value
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = None
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for key, item in raw.items():
        try:
            val = float(item)
        except (TypeError, ValueError, OverflowError):
            continue
        if pd.notna(val):
            out[str(key)] = float(max(0.0, min(1.0, val)))
    return out


def _try_get_market_env_evidence(
    *,
    as_of_date: str,
    index_symbol: str = "000001.SH",
    lookback_days: int = 120,
    market_env_judge: object | None = None,
) -> JsonDict:
    """Get MarketEnvJudge evidence using local index SSOT only (facts/evidence only)."""
    import zservices.trading.trading_plan_generation_service as svc

    _get_unified_data_manager = cast(_UnifiedDataManagerGetter, svc.get_unified_data_manager)
    _date_minus_days = svc.date_minus_days
    _load_active_market_env_daily_fact = svc.load_active_market_env_daily_fact
    _try_extract_df_max_date_yyyymmdd = svc.try_extract_df_max_date_yyyymmdd

    out: JsonDict = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "index_symbol": str(index_symbol),
        "lookback_days": int(lookback_days),
    }
    cached_row, cache_diag = _load_active_market_env_daily_fact(
        as_of_date=str(as_of_date),
        index_symbol=str(index_symbol),
        lookback_days=int(lookback_days),
    )
    if cached_row:
        probability_distribution = _parse_probability_distribution(
            cached_row.get("market_env_probability_distribution_json")
            or cached_row.get("market_env_probability_distribution")
            or cached_row.get("probability_distribution")
        )
        axis_read = build_market_env_axis_probability_read(cast(Mapping[object, object], probability_distribution))
        out.update(
            {
                "status": "success",
                "as_of_date": str(as_of_date),
                "index_symbol": str(index_symbol),
                "start_date": str(as_of_date),
                "end_date": str(cached_row.get("trade_date") or as_of_date),
                "probability_market_top1": str(axis_read.get("probability_market_top1") or ""),
                "probability_market_top1_probability": _float_or_default(
                    axis_read.get("probability_market_top1_probability"), 0.0
                ),
                "probability_market_top2_margin": _float_or_default(
                    axis_read.get("probability_market_top2_margin"), 0.0
                ),
                "probability_market_top2_margin_scope": str(
                    axis_read.get("probability_market_top2_margin_scope") or ""
                ),
                "probability_direction_top1": str(axis_read.get("probability_direction_top1") or ""),
                "probability_direction_top1_probability": _float_or_default(
                    axis_read.get("probability_direction_top1_probability"), 0.0
                ),
                "probability_direction_confidence": _float_or_default(
                    axis_read.get("probability_direction_confidence"), 0.0
                ),
                "probability_direction_top2_margin": _float_or_default(
                    axis_read.get("probability_direction_top2_margin"), 0.0
                ),
                "probability_volatility_top1": str(axis_read.get("probability_volatility_top1") or ""),
                "probability_volatility_top1_probability": _float_or_default(
                    axis_read.get("probability_volatility_top1_probability"), 0.0
                ),
                "probability_volatility_confidence": _float_or_default(
                    axis_read.get("probability_volatility_confidence"), 0.0
                ),
                "probability_volatility_top2_margin": _float_or_default(
                    axis_read.get("probability_volatility_top2_margin"), 0.0
                ),
                "probability_combined_state": str(axis_read.get("probability_combined_state") or ""),
                "probability_combined_confidence": _float_or_default(
                    axis_read.get("probability_combined_confidence"), 0.0
                ),
                "probability_combined_margin": _float_or_default(
                    axis_read.get("probability_combined_margin"), 0.0
                ),
                "probability_axis_uncertain": bool(axis_read.get("probability_axis_uncertain")),
                "confidence": _float_or_default(axis_read.get("probability_combined_confidence"), 0.0),
                "confidence_semantics": "direction_volatility_axis_combined",
                "legacy_cross_axis_confidence": _float_or_default(
                    cached_row.get("market_env_legacy_cross_axis_confidence")
                    or cached_row.get("market_env_confidence"),
                    0.0,
                ),
                "probability_distribution": probability_distribution,
                "volatility_state": str(cached_row.get("market_volatility_state") or ""),
                "trend_direction": str(cached_row.get("market_trend_direction") or ""),
                "trend_strength": _float_or_default(cached_row.get("market_trend_strength"), 0.0),
                "model_version": str(cached_row.get("market_env_model_version_id") or cache_diag.get("model_version_id") or ""),
                "processing_time_ms": 0.0,
                "source": "market_env_daily_facts",
                "cache_diag": _dict_or_empty(cache_diag),
            }
        )
        return out
    try:
        data_manager = _get_unified_data_manager()
    except READONLY_MARKET_ENV_PLAN_EXCEPTIONS as exc:
        out["reason"] = f"data_manager_load_error: {exc}"
        out["cache_diag"] = _dict_or_empty(cache_diag)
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
    except READONLY_MARKET_ENV_PLAN_EXCEPTIONS as exc:
        out["reason"] = f"load_index_data_error: {exc}"
        out["cache_diag"] = _dict_or_empty(cache_diag)
        return out

    if idx is None or getattr(idx, "empty", True):
        out["reason"] = "index_data_missing"
        out["cache_diag"] = _dict_or_empty(cache_diag)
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
                out["cache_diag"] = _dict_or_empty(cache_diag)
                return out
            warnings: list[str] = []
            if int(len(df)) < int(warn_bars):
                warnings.append(f"short_history:{len(df)}<{warn_bars}")
            if warnings:
                out['warnings'] = warnings
        except (KeyError, TypeError, ValueError):
            # Never block plan generation on observability-only fields.
            pass

    except READONLY_MARKET_ENV_PLAN_EXCEPTIONS as exc:
        out["reason"] = f"index_data_prepare_error: {exc}"
        out["cache_diag"] = dict(cache_diag)
        return out

    if market_env_judge is None:
        out["reason"] = "market_env_judge_not_injected"
        out["cache_diag"] = _dict_or_empty(cache_diag)
        return out

    try:
        judge_service = cast(_MarketEnvJudge, market_env_judge)
        state = judge_service.judge_market_state(index_data=df)
        prob: dict[str, float] = {}
        try:
            for env, p in (state.probability_distribution or {}).items():
                key = getattr(env, "value", None) or str(env)
                prob[str(key)] = _float_or_default(p, 0.0)
        except (AttributeError, TypeError, ValueError, OverflowError):
            prob = {}
        top1_label = ""
        top1_probability = 0.0
        if prob:
            axis_read = build_market_env_axis_probability_read(cast(Mapping[object, object], prob))
            top1_label = str(axis_read.get("probability_market_top1") or "")
            top1_probability = _float_or_default(axis_read.get("probability_market_top1_probability"), 0.0)
        else:
            axis_read = build_market_env_axis_probability_read({})

        out.update({
            "status": "success",
            "as_of_date": str(as_of_date),
            "index_symbol": str(index_symbol),
            "start_date": str(start_date),
            "end_date": str(as_of_date),
            "probability_market_top1": str(top1_label),
            "probability_market_top1_probability": _float_or_default(top1_probability, 0.0),
            "probability_market_top2_margin": _float_or_default(axis_read.get("probability_market_top2_margin"), 0.0),
            "probability_market_top2_margin_scope": str(
                axis_read.get("probability_market_top2_margin_scope") or ""
            ),
            "probability_direction_top1": str(axis_read.get("probability_direction_top1") or ""),
            "probability_direction_top1_probability": _float_or_default(
                axis_read.get("probability_direction_top1_probability"), 0.0
            ),
            "probability_direction_confidence": _float_or_default(axis_read.get("probability_direction_confidence"), 0.0),
            "probability_direction_top2_margin": _float_or_default(axis_read.get("probability_direction_top2_margin"), 0.0),
            "probability_volatility_top1": str(axis_read.get("probability_volatility_top1") or ""),
            "probability_volatility_top1_probability": _float_or_default(
                axis_read.get("probability_volatility_top1_probability"), 0.0
            ),
            "probability_volatility_confidence": _float_or_default(axis_read.get("probability_volatility_confidence"), 0.0),
            "probability_volatility_top2_margin": _float_or_default(axis_read.get("probability_volatility_top2_margin"), 0.0),
            "probability_combined_state": str(axis_read.get("probability_combined_state") or ""),
            "probability_combined_confidence": _float_or_default(axis_read.get("probability_combined_confidence"), 0.0),
            "probability_combined_margin": _float_or_default(axis_read.get("probability_combined_margin"), 0.0),
            "probability_axis_uncertain": bool(axis_read.get("probability_axis_uncertain")),
            "confidence": _float_or_default(axis_read.get("probability_combined_confidence"), 0.0),
            "confidence_semantics": "direction_volatility_axis_combined",
            "legacy_cross_axis_confidence": _float_or_default(
                getattr(state, "legacy_cross_axis_confidence", None)
                or axis_read.get("probability_market_top1_probability"),
                0.0,
            ),
            "probability_distribution": prob,
            "volatility_state": getattr(state.volatility_state, "value", str(state.volatility_state)),
            "trend_direction": getattr(state.trend_direction, "value", str(state.trend_direction)),
            "trend_strength": _float_or_default(state.trend_strength, 0.0),
            "model_version": getattr(state, "model_version", None),
            "processing_time_ms": getattr(state, "processing_time_ms", None),
            "source": "recomputed_runtime",
            "cache_diag": _dict_or_empty(cache_diag),
        })
        return out
    except READONLY_MARKET_ENV_PLAN_EXCEPTIONS as exc:
        out["reason"] = f"market_env_judge_error: {exc}"
        out["cache_diag"] = _dict_or_empty(cache_diag)
        return out




def _suggest_cap_factor_from_market_env_evidence(evidence: Mapping[str, object] | None) -> float:
    """Suggest a conservative cap_factor from MarketEnv evidence (governed artifacts only).

    IMPORTANT: This must not change default consumer behavior by itself. It is only used
    to emit optional governed artifacts / diagnostics.
    """
    e = _dict_or_empty(evidence)
    if str(e.get("status") or "").lower() != "success":
        return 1.0
    gate = evaluate_market_env_behavior_gate(e)
    if gate.get("allowed") is False:
        return 1.0
    return 1.0




def _merge_cap_factor(*, base: float, extra: float) -> float:
    try:
        b = float(base)
    except (TypeError, ValueError, OverflowError):
        b = 1.0
    try:
        x = float(extra)
    except (TypeError, ValueError, OverflowError):
        x = 1.0
    if b <= 0.0:
        b = 1.0
    if x <= 0.0:
        x = 1.0
    return float(min(b, x))




def _derive_market_env_trader_suggestions_from_evidence(
    *,
    as_of_date: str,
    evidence: Mapping[str, object] | None,
    traders: list[str],
) -> JsonDict:
    """Evidence-only: per-trader adaptation suggestions derived from MarketEnv evidence.

    Design:
    - No additional MarketEnv “trader style” mapping to avoid brainsplit.
    - Deterministic, local-only, and fully observable in diagnostics.
    """
    import zservices.trading.trading_plan_generation_service as svc

    _dedup_keep_order = svc.dedup_keep_order

    out: JsonDict = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "mapping_version": "local_prob_matrix_v1",
        "suggestions": {},
    }
    e = _dict_or_empty(evidence)
    if str(e.get("status") or "").lower() != "success":
        # Propagate the underlying reason (e.g., index_data_missing) for observability.
        out["reason"] = str(e.get("reason") or "market_env_evidence_missing_or_failed")
        return out
    if e.get("probability_market_top1"):
        out["probability_market_top1"] = str(e.get("probability_market_top1"))
    if e.get("confidence") is not None:
        try:
            out["confidence"] = _float_or_default(e.get("confidence"), 0.0)
        except (TypeError, ValueError, OverflowError):
            pass
    prob_raw = e.get("probability_distribution")
    prob = _dict_or_empty(prob_raw)

    def _p(key: str) -> float:
        return _float_or_default(prob.get(key), 0.0)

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

    suggestions: JsonDict = {}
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
        "probability_market_top1": str(e.get("probability_market_top1") or ""),
        "probability_market_top1_probability": e.get("probability_market_top1_probability"),
        "probability_market_top2_margin_scope": e.get("probability_market_top2_margin_scope"),
        "probability_direction_top1": e.get("probability_direction_top1"),
        "probability_direction_top2_margin": e.get("probability_direction_top2_margin"),
        "probability_volatility_top1": e.get("probability_volatility_top1"),
        "probability_volatility_top2_margin": e.get("probability_volatility_top2_margin"),
        "probability_combined_state": e.get("probability_combined_state"),
        "confidence": e.get("confidence"),
    }
    return out
