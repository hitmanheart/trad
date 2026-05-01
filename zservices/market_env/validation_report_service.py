"""
文件路径：zservices/market_env/validation_report_service.py
文件名：validation_report_service.py
文件职责：
- 生成 MarketEnv 验证闭环报告（facts-only）；
- 只读复用 `market_env_daily_facts` 与本地指数日线 SSOT；
- 输出 `runtime_data/market_env_validation_last.json`（+ history）。
"""

from __future__ import annotations

import json
import math
import pickle
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from zservices.market_env.daily_facts_runtime import _sanitize_index_daily_ohlcv_frame
from zservices.market_env.model_feature_contract import (
    MARKET_ENV_ACTIVE_FEATURE_PROFILE,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4,
    get_market_env_model_feature_names,
)

RUNTIME_DIR = Path("runtime_data")
INDEX_DAILY_DIR = Path("trad_data") / "unified" / "raw" / "index" / "daily"
MARKET_ENV_DAILY_FACTS_LAST_PATH = RUNTIME_DIR / "market_env_daily_facts_last.json"
MARKET_ENV_VALIDATION_LAST_PATH = RUNTIME_DIR / "market_env_validation_last.json"
MARKET_ENV_VALIDATION_HISTORY_DIR = RUNTIME_DIR / "market_env_validation_history"
MARKET_ENV_VALIDATION_SCHEMA_VERSION = "market_env_validation_v1"
MARKET_BREADTH_DAILY_LAST_PATH = RUNTIME_DIR / "market_breadth_daily_last.json"
MARKET_BREADTH_DAILY_HISTORY_DIR = RUNTIME_DIR / "market_breadth_daily_history"
FEATURE_SOURCE_VERSION = "market_env_daily_facts_model_features_v1"

_UP_ENVS = {"bull_market", "trend_up"}
_DOWN_ENVS = {"bear_market", "trend_down"}
_HIGH_VOL_ENVS = {"high_volatility", "volatile_sideways"}
_LOW_VOL_ENVS = {"low_volatility", "calm_sideways"}
_NEUTRAL_ENVS = {"neutral", "range_bound"}


@dataclass(frozen=True)
class ValidationConfig:
    future_horizons: tuple[int, ...] = (5, 10, 20)
    low_confidence_threshold: float = 0.35
    calibration_bin_edges: tuple[float, ...] = (0.0, 0.2, 0.4, 0.6, 0.8, 1.000001)
    calibration_gap_tolerance: float = 0.10
    turn_tolerance_days: int = 5
    trend_short_ma: int = 20
    trend_mid_ma: int = 60
    trend_long_ma: int = 120
    trend_slope_days: int = 20
    volatility_window: int = 20
    volatility_rank_window: int = 120
    volatility_rank_min_periods: int = 60
    low_volatility_rank_cap: float = 0.20
    high_volatility_rank_floor: float = 0.80
    calm_return_abs_cap: float = 0.03
    recommendation_semantic_agreement_floor: float = 0.55
    recommendation_turn_capture_floor: float = 0.45
    recommendation_divergence_floor: float = 0.35


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except Exception:
        return None


def _safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        out = float(value)
        if not math.isfinite(out):
            return None
        return out
    except Exception:
        return None


def _normalize_env_label(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw in _UP_ENVS:
        return "trend_up"
    if raw in _DOWN_ENVS:
        return "trend_down"
    if raw in _HIGH_VOL_ENVS:
        return "high_volatility"
    if raw in _LOW_VOL_ENVS:
        return "low_volatility"
    if raw in _NEUTRAL_ENVS:
        return "neutral"
    return raw or "unknown"


def _normalize_trend_sign(env_label: str, trend_direction: Any) -> int:
    if str(trend_direction or "").strip().lower() == "upward":
        return 1
    if str(trend_direction or "").strip().lower() == "downward":
        return -1
    if env_label == "trend_up":
        return 1
    if env_label == "trend_down":
        return -1
    return 0


def _load_pointer_payload(pointer_path: Path = MARKET_ENV_DAILY_FACTS_LAST_PATH) -> dict[str, Any]:
    payload = _load_json(pointer_path)
    return payload if isinstance(payload, dict) else {}


def _load_market_breadth_daily_snapshot(*, as_of_date: str) -> tuple[dict[str, Any] | None, str | None]:
    day = str(as_of_date or "").strip()
    if day and MARKET_BREADTH_DAILY_HISTORY_DIR.exists():
        history_files: list[Path] = []
        for pattern in (f"{day}__*.json", f"{day}_*.json"):
            history_files.extend(sorted(MARKET_BREADTH_DAILY_HISTORY_DIR.glob(pattern)))
        if history_files:
            chosen = sorted(history_files)[-1]
            payload = _load_json(chosen)
            if isinstance(payload, dict):
                return payload, str(chosen).replace("\\", "/")

    payload = _load_json(MARKET_BREADTH_DAILY_LAST_PATH)
    if isinstance(payload, dict):
        return payload, str(MARKET_BREADTH_DAILY_LAST_PATH).replace("\\", "/")
    return None, None


def _build_market_breadth_confirmation(
    *,
    market_breadth: dict[str, Any] | None,
    source_path: str | None,
) -> dict[str, Any]:
    if not isinstance(market_breadth, dict):
        return {
            "status": "missing",
            "reason": "market_breadth_daily_missing",
            "facts_only": True,
            "no_behavior_change": True,
            "usage_boundary": "market_env_validation_readonly_confirmation_only",
        }
    crosscheck = (
        market_breadth.get("market_state_crosscheck")
        if isinstance(market_breadth.get("market_state_crosscheck"), dict)
        else {}
    )
    signal = str(crosscheck.get("signal") or "")
    risk_note = str(crosscheck.get("risk_note") or "")
    return {
        "status": str(crosscheck.get("status") or market_breadth.get("status") or ""),
        "as_of_date": str(market_breadth.get("as_of_date") or ""),
        "source_trade_date": str(market_breadth.get("source_trade_date") or ""),
        "source_path": str(source_path or ""),
        "breadth": market_breadth.get("breadth"),
        "health_state": str(market_breadth.get("health_state") or ""),
        "crosscheck_signal": signal,
        "risk_note": risk_note,
        "index_direction": str(crosscheck.get("index_direction") or ""),
        "sector_direction": str(crosscheck.get("sector_direction") or ""),
        "stock_direction": str(crosscheck.get("stock_direction") or ""),
        "market_env_direction_confirmed": signal in {"GREEN", "DOWN"},
        "market_env_direction_warning": signal in {"YELLOW", "RED", "DIVERGENT"},
        "facts_only": True,
        "no_behavior_change": bool(market_breadth.get("no_behavior_change", True))
        and bool(crosscheck.get("no_behavior_change", True)),
        "usage_boundary": "market_env_validation_readonly_confirmation_only",
        "must_not_read_as": [
            "market_env_model_feature",
            "market_env_active_pointer_change",
            "rl_observation_input",
            "trading_plan_cap_factor",
            "order_or_position_gate",
        ],
    }


def _resolve_scaler_source(model_version_id: str) -> str:
    model_version = str(model_version_id or "").strip()
    if not model_version:
        return "missing_model_version_id"
    model_path = Path("models/registry/models") / f"{model_version}.pkl"
    if not model_path.exists():
        return f"missing:{model_path.as_posix()}"
    try:
        with model_path.open("rb") as fh:
            state = pickle.load(fh)
    except Exception as exc:
        return f"load_failed:{model_path.as_posix()}:{exc}"
    scaler = state.get("scaler") if isinstance(state, dict) else None
    if scaler is None:
        return f"missing_scaler:{model_path.as_posix()}"
    return model_path.as_posix()


def _build_feature_contract(
    *,
    pointer_payload: dict[str, Any],
    symbol_payload: dict[str, Any] | None = None,
    facts_frame: pd.DataFrame | None = None,
) -> dict[str, Any]:
    feature_profile = str(pointer_payload.get("model_feature_profile") or MARKET_ENV_ACTIVE_FEATURE_PROFILE)
    feature_names = list(get_market_env_model_feature_names(profile=feature_profile))
    model_feature_count = int(pointer_payload.get("model_feature_count") or len(feature_names))
    model_version_id = str((symbol_payload or {}).get("model_version_id") or pointer_payload.get("model_version_id") or "")
    missing_feature_names: list[str] = []
    feature_columns_present_count: int | None = None
    feature_columns_ready: bool | None = None
    if facts_frame is not None:
        facts_columns = {str(col) for col in facts_frame.columns}
        missing_feature_names = [str(name) for name in feature_names if str(name) not in facts_columns]
        feature_columns_present_count = int(len(feature_names) - len(missing_feature_names))
        feature_columns_ready = not missing_feature_names

    return {
        "feature_profile": feature_profile,
        "feature_names": feature_names,
        "model_feature_count": model_feature_count,
        "model_version_id": model_version_id,
        "scaler_source": _resolve_scaler_source(model_version_id),
        "feature_source_version": FEATURE_SOURCE_VERSION,
        "feature_columns_ready": feature_columns_ready,
        "feature_columns_present_count": feature_columns_present_count,
        "missing_feature_names": missing_feature_names,
    }


def _load_facts_frame(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    if "trade_date" not in frame.columns:
        raise ValueError(f"market_env_validation_missing_trade_date:{path}")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last")
    frame = frame.sort_values("trade_date").reset_index(drop=True)
    if "market_environment" in frame.columns:
        frame["market_environment"] = frame["market_environment"].map(_normalize_env_label)
    else:
        frame["market_environment"] = "unknown"
    if "market_trend_direction" not in frame.columns:
        frame["market_trend_direction"] = "sideways"
    if "market_env_confidence" in frame.columns:
        frame["market_env_confidence"] = pd.to_numeric(frame["market_env_confidence"], errors="coerce")
    else:
        frame["market_env_confidence"] = np.nan
    return frame


def _load_index_daily_frame(symbol: str) -> pd.DataFrame:
    path = INDEX_DAILY_DIR / f"{symbol}_daily.csv"
    if not path.exists():
        raise FileNotFoundError(f"index_daily_not_found:{path}")
    frame = pd.read_csv(path)
    frame = _sanitize_index_daily_ohlcv_frame(frame, date_column="date")
    frame["trade_date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    return frame


def _rolling_last_rank_pct(series: pd.Series, *, window: int, min_periods: int) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)
    out = np.full(len(values), np.nan, dtype=float)
    for idx, value in enumerate(values):
        if not math.isfinite(value):
            continue
        start = max(0, idx - int(window) + 1)
        window_values = values[start : idx + 1]
        valid = window_values[np.isfinite(window_values)]
        if valid.size < int(min_periods):
            continue
        out[idx] = float(np.sum(valid <= value) / float(valid.size))
    return pd.Series(out, index=series.index)


def _compute_forward_stats(close: pd.Series, *, horizons: tuple[int, ...]) -> pd.DataFrame:
    close_values = pd.to_numeric(close, errors="coerce").to_numpy(dtype=float)
    out: dict[str, list[float | None]] = {}
    for horizon in horizons:
        returns: list[float | None] = []
        max_drawdowns: list[float | None] = []
        volatilities: list[float | None] = []
        for idx, base in enumerate(close_values):
            end_idx = idx + int(horizon)
            if not math.isfinite(base) or end_idx >= len(close_values):
                returns.append(np.nan)
                max_drawdowns.append(np.nan)
                volatilities.append(np.nan)
                continue
            path = close_values[idx : end_idx + 1]
            if np.any(~np.isfinite(path)):
                returns.append(np.nan)
                max_drawdowns.append(np.nan)
                volatilities.append(np.nan)
                continue
            future = path[1:]
            total_return = float(future[-1] / base - 1.0)
            running_max = np.maximum.accumulate(path)
            drawdown = np.min(path / running_max - 1.0)
            ret_series = pd.Series(path).pct_change(fill_method=None).dropna()
            future_vol = float(ret_series.std(ddof=0) * np.sqrt(252.0)) if not ret_series.empty else 0.0
            returns.append(total_return)
            max_drawdowns.append(float(drawdown))
            volatilities.append(future_vol)
        out[f"future_{int(horizon)}d_return"] = returns
        out[f"future_{int(horizon)}d_max_drawdown"] = max_drawdowns
        out[f"future_{int(horizon)}d_volatility"] = volatilities
    return pd.DataFrame(out)


def _build_semantic_proxy(frame: pd.DataFrame, config: ValidationConfig) -> pd.Series:
    close = pd.to_numeric(frame["close"], errors="coerce")
    ma_short = close.rolling(config.trend_short_ma, min_periods=config.trend_short_ma).mean()
    ma_mid = close.rolling(config.trend_mid_ma, min_periods=config.trend_mid_ma).mean()
    ma_long = close.rolling(config.trend_long_ma, min_periods=config.trend_long_ma).mean()
    ma_mid_slope = ma_mid - ma_mid.shift(config.trend_slope_days)

    daily_ret = close.pct_change(fill_method=None)
    vol20 = daily_ret.rolling(config.volatility_window, min_periods=config.volatility_window).std() * np.sqrt(252.0)
    vol_rank = _rolling_last_rank_pct(
        vol20,
        window=config.volatility_rank_window,
        min_periods=config.volatility_rank_min_periods,
    )
    ret20 = close.pct_change(config.trend_short_ma, fill_method=None)
    distance_to_ma_short = close / ma_short - 1.0

    proxy: list[str] = []
    for idx in range(len(frame)):
        vol_rank_val = _safe_float(vol_rank.iloc[idx])
        ret20_val = _safe_float(ret20.iloc[idx]) or 0.0
        ma_short_val = _safe_float(ma_short.iloc[idx])
        ma_mid_val = _safe_float(ma_mid.iloc[idx])
        ma_long_val = _safe_float(ma_long.iloc[idx])
        ma_mid_slope_val = _safe_float(ma_mid_slope.iloc[idx]) or 0.0
        close_val = _safe_float(close.iloc[idx])
        distance_val = _safe_float(distance_to_ma_short.iloc[idx]) or 0.0

        if vol_rank_val is not None and vol_rank_val >= config.high_volatility_rank_floor:
            proxy.append("high_volatility")
            continue
        if (
            vol_rank_val is not None
            and vol_rank_val <= config.low_volatility_rank_cap
            and abs(ret20_val) <= config.calm_return_abs_cap
        ):
            proxy.append("low_volatility")
            continue
        if all(v is not None for v in (ma_short_val, ma_mid_val, ma_long_val, close_val)):
            if (
                ma_short_val > ma_mid_val > ma_long_val
                and close_val >= ma_short_val
                and ma_mid_slope_val > 0.0
            ):
                proxy.append("trend_up")
                continue
            if (
                ma_short_val < ma_mid_val < ma_long_val
                and close_val <= ma_short_val
                and ma_mid_slope_val < 0.0
            ):
                proxy.append("trend_down")
                continue
        if abs(distance_val) <= 0.03 and abs(ret20_val) <= config.calm_return_abs_cap:
            proxy.append("neutral")
            continue
        proxy.append("neutral")
    return pd.Series(proxy, index=frame.index, dtype="object")


def _top_mismatches(predicted: pd.Series, proxy: pd.Series, *, limit: int = 5) -> list[dict[str, Any]]:
    subset = pd.DataFrame({"predicted": predicted, "proxy": proxy})
    subset = subset[(subset["predicted"] != subset["proxy"]) & subset["proxy"].notna()]
    if subset.empty:
        return []
    counts = (
        subset.groupby(["predicted", "proxy"], dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values("count", ascending=False)
        .head(limit)
    )
    return [
        {
            "predicted": str(row["predicted"]),
            "proxy": str(row["proxy"]),
            "count": int(row["count"]),
        }
        for _, row in counts.iterrows()
    ]


def _detect_actual_turn_dates(frame: pd.DataFrame, config: ValidationConfig) -> list[pd.Timestamp]:
    close = pd.to_numeric(frame["close"], errors="coerce")
    ma_short = close.rolling(config.trend_short_ma, min_periods=config.trend_short_ma).mean()
    ma_mid = close.rolling(config.trend_mid_ma, min_periods=config.trend_mid_ma).mean()
    diff = ma_short - ma_mid
    sign = np.sign(diff.to_numpy(dtype=float))
    dates: list[pd.Timestamp] = []
    prev_sign = 0
    for idx, current_sign in enumerate(sign):
        if not math.isfinite(current_sign) or current_sign == 0:
            continue
        current_sign = int(np.sign(current_sign))
        if prev_sign != 0 and current_sign != prev_sign:
            dates.append(pd.Timestamp(frame["trade_date"].iloc[idx]).normalize())
        prev_sign = current_sign
    return dates


def _detect_predicted_turn_dates(frame: pd.DataFrame) -> list[pd.Timestamp]:
    env_signs = [
        _normalize_trend_sign(
            _normalize_env_label(env),
            frame["market_trend_direction"].iloc[idx] if "market_trend_direction" in frame.columns else None,
        )
        for idx, env in enumerate(frame["market_environment"].tolist())
    ]
    dates: list[pd.Timestamp] = []
    prev_sign = 0
    for idx, current_sign in enumerate(env_signs):
        if current_sign == 0:
            continue
        if prev_sign != 0 and current_sign != prev_sign:
            dates.append(pd.Timestamp(frame["trade_date"].iloc[idx]).normalize())
        prev_sign = current_sign
    return dates


def _evaluate_turn_points(
    actual_dates: list[pd.Timestamp],
    predicted_dates: list[pd.Timestamp],
    *,
    tolerance_days: int,
) -> dict[str, Any]:
    actual = [pd.Timestamp(x).normalize() for x in actual_dates]
    predicted = [pd.Timestamp(x).normalize() for x in predicted_dates]
    matched_actual: set[int] = set()
    matched_predicted: set[int] = set()
    tolerance = pd.Timedelta(days=int(tolerance_days))

    for pred_idx, pred_date in enumerate(predicted):
        best_actual_idx: int | None = None
        best_delta: pd.Timedelta | None = None
        for actual_idx, actual_date in enumerate(actual):
            if actual_idx in matched_actual:
                continue
            delta = abs(actual_date - pred_date)
            if delta <= tolerance and (best_delta is None or delta < best_delta):
                best_delta = delta
                best_actual_idx = actual_idx
        if best_actual_idx is not None:
            matched_actual.add(best_actual_idx)
            matched_predicted.add(pred_idx)

    captured_count = int(len(matched_actual))
    actual_count = int(len(actual))
    predicted_count = int(len(predicted))
    false_positive_count = int(max(predicted_count - len(matched_predicted), 0))
    missed_count = int(max(actual_count - captured_count, 0))
    return {
        "actual_count": actual_count,
        "predicted_count": predicted_count,
        "captured_count": captured_count,
        "missed_count": missed_count,
        "false_positive_count": false_positive_count,
        "capture_rate": float(captured_count / actual_count) if actual_count > 0 else None,
        "false_positive_rate": float(false_positive_count / predicted_count) if predicted_count > 0 else None,
        "tolerance_days": int(tolerance_days),
        "actual_dates_sample": [str(x.date()) for x in actual[:10]],
        "predicted_dates_sample": [str(x.date()) for x in predicted[:10]],
    }


def _compute_run_lengths(values: pd.Series) -> list[int]:
    if values.empty:
        return []
    runs: list[int] = []
    last_value = object()
    current_run = 0
    for value in values.tolist():
        if value == last_value:
            current_run += 1
            continue
        if current_run > 0:
            runs.append(current_run)
        last_value = value
        current_run = 1
    if current_run > 0:
        runs.append(current_run)
    return runs


def _summarize_future_by_environment(frame: pd.DataFrame, horizons: tuple[int, ...]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for env, group in frame.groupby("market_environment", dropna=False):
        summary: dict[str, Any] = {"count": int(len(group))}
        for horizon in horizons:
            ret_col = f"future_{int(horizon)}d_return"
            dd_col = f"future_{int(horizon)}d_max_drawdown"
            vol_col = f"future_{int(horizon)}d_volatility"
            ret = pd.to_numeric(group[ret_col], errors="coerce").dropna()
            dd = pd.to_numeric(group[dd_col], errors="coerce").dropna()
            vol = pd.to_numeric(group[vol_col], errors="coerce").dropna()
            summary[f"future_{int(horizon)}d_return_mean"] = float(ret.mean()) if not ret.empty else None
            summary[f"future_{int(horizon)}d_return_median"] = float(ret.median()) if not ret.empty else None
            summary[f"future_{int(horizon)}d_max_drawdown_mean"] = float(dd.mean()) if not dd.empty else None
            summary[f"future_{int(horizon)}d_volatility_mean"] = float(vol.mean()) if not vol.empty else None
        out[str(env)] = summary
    return out


def _rank_environments_by_future_return(
    future_by_environment: dict[str, Any],
    *,
    horizon: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    key = f"future_{int(horizon)}d_return_mean"
    for env, payload in future_by_environment.items():
        if not isinstance(payload, dict):
            continue
        value = _safe_float(payload.get(key))
        if value is None:
            continue
        rows.append({"market_environment": str(env), "value": float(value)})
    return sorted(rows, key=lambda item: item["value"], reverse=True)


def _summarize_low_confidence(
    frame: pd.DataFrame,
    *,
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    conf = pd.to_numeric(frame["market_env_confidence"], errors="coerce")
    mask = conf < float(config.low_confidence_threshold)
    count = int(mask.sum())
    sample_size = int(conf.notna().sum())
    mismatch_mask = frame["market_environment"] != frame["semantic_proxy_environment"]
    turn_overlap_mask = _build_turn_overlap_mask(
        frame,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    turn_overlap = int((mask & turn_overlap_mask).sum()) if count > 0 else 0
    harmful_mask = mask & mismatch_mask & ~turn_overlap_mask
    harmful_count = int(harmful_mask.sum())
    return {
        "threshold": float(config.low_confidence_threshold),
        "sample_count": count,
        "rate": float(count / sample_size) if sample_size > 0 else None,
        "proxy_mismatch_rate": float(mismatch_mask[mask].mean()) if count > 0 else None,
        "turn_overlap_rate": float(turn_overlap / count) if count > 0 else None,
        "harmful_count": harmful_count,
        "harmful_rate": float(harmful_count / sample_size) if sample_size > 0 else None,
        "harmful_share_within_low_confidence": float(harmful_count / count) if count > 0 else None,
    }


def _build_turn_overlap_mask(
    frame: pd.DataFrame,
    *,
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> pd.Series:
    turn_overlap_mask = pd.Series(False, index=frame.index, dtype=bool)
    if not actual_turn_dates:
        return turn_overlap_mask
    tolerance = pd.Timedelta(days=int(config.turn_tolerance_days))
    for idx, trade_date in enumerate(pd.to_datetime(frame["trade_date"], errors="coerce")):
        if pd.isna(trade_date):
            continue
        normalized_trade_date = pd.Timestamp(trade_date).normalize()
        if any(abs(normalized_trade_date - turn_date) <= tolerance for turn_date in actual_turn_dates):
            turn_overlap_mask.iloc[idx] = True
    return turn_overlap_mask


def _build_confidence_summary(frame: pd.DataFrame, config: ValidationConfig) -> dict[str, Any]:
    conf = pd.to_numeric(frame["market_env_confidence"], errors="coerce").dropna()
    if conf.empty:
        return {
            "threshold": float(config.low_confidence_threshold),
            "sample_count": 0,
            "min": None,
            "p10": None,
            "p50": None,
            "p90": None,
            "max": None,
            "lt_threshold_rate": None,
        }
    return {
        "threshold": float(config.low_confidence_threshold),
        "sample_count": int(conf.shape[0]),
        "min": float(conf.min()),
        "p10": float(conf.quantile(0.10)),
        "p50": float(conf.quantile(0.50)),
        "p90": float(conf.quantile(0.90)),
        "max": float(conf.max()),
        "lt_threshold_rate": float((conf < float(config.low_confidence_threshold)).mean()),
    }


def _build_confidence_calibration(
    frame: pd.DataFrame,
    *,
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    conf = pd.to_numeric(frame["market_env_confidence"], errors="coerce").clip(lower=0.0, upper=1.0)
    valid_mask = conf.notna()
    sample_size = int(valid_mask.sum())
    base = {
        "target_definition": "semantic_match_or_turn_overlap",
        "sample_count": sample_size,
        "accuracy_rate": None,
        "ece_proxy": None,
        "brier_proxy": None,
        "calibrated_low_confidence_rate": None,
        "overconfidence_rate": None,
        "underconfidence_rate": None,
        "bins": [],
    }
    if sample_size <= 0:
        return base

    semantic_match = frame["market_environment"] == frame["semantic_proxy_environment"]
    turn_overlap_mask = _build_turn_overlap_mask(
        frame,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    effective_correct = (semantic_match | turn_overlap_mask).astype(float)
    valid_conf = conf.loc[valid_mask].astype(float)
    valid_correct = effective_correct.loc[valid_mask].astype(float)
    calibrated_conf = pd.Series(np.nan, index=valid_conf.index, dtype=float)
    bins: list[dict[str, Any]] = []
    total_abs_gap = 0.0
    edges = tuple(float(value) for value in config.calibration_bin_edges)
    for idx in range(len(edges) - 1):
        low = float(edges[idx])
        high = float(edges[idx + 1])
        if idx == len(edges) - 2:
            bin_mask = (valid_conf >= low) & (valid_conf <= high)
        else:
            bin_mask = (valid_conf >= low) & (valid_conf < high)
        count = int(bin_mask.sum())
        if count <= 0:
            continue
        conf_mean = float(valid_conf.loc[bin_mask].mean())
        empirical_accuracy = float(valid_correct.loc[bin_mask].mean())
        gap = float(conf_mean - empirical_accuracy)
        calibrated_conf.loc[valid_conf.loc[bin_mask].index] = empirical_accuracy
        total_abs_gap += abs(gap) * count
        bins.append(
            {
                "bin_left": low,
                "bin_right": high,
                "sample_count": count,
                "confidence_mean": conf_mean,
                "empirical_accuracy": empirical_accuracy,
                "gap": gap,
            }
        )

    if calibrated_conf.isna().any():
        calibrated_conf = calibrated_conf.fillna(valid_conf)

    calibrated_array = calibrated_conf.to_numpy(dtype=float)
    raw_array = valid_conf.to_numpy(dtype=float)
    correct_array = valid_correct.to_numpy(dtype=float)
    gap_tolerance = float(config.calibration_gap_tolerance)
    return {
        "target_definition": "semantic_match_or_turn_overlap",
        "sample_count": sample_size,
        "accuracy_rate": float(correct_array.mean()),
        "ece_proxy": float(total_abs_gap / sample_size),
        "brier_proxy": float(np.mean((raw_array - correct_array) ** 2)),
        "calibrated_low_confidence_rate": float((calibrated_array < float(config.low_confidence_threshold)).mean()),
        "overconfidence_rate": float(((raw_array - calibrated_array) > gap_tolerance).mean()),
        "underconfidence_rate": float(((calibrated_array - raw_array) > gap_tolerance).mean()),
        "bins": bins,
    }


def _build_symbol_report(
    *,
    symbol: str,
    facts_path: Path,
    index_path: Path,
    pointer_payload: dict[str, Any],
    symbol_payload: dict[str, Any],
    config: ValidationConfig,
) -> tuple[dict[str, Any], pd.DataFrame]:
    facts = _load_facts_frame(facts_path)
    index_df = _load_index_daily_frame(symbol)
    merged = facts.merge(
        index_df[["trade_date", "open", "high", "low", "close", "volume"]],
        on="trade_date",
        how="inner",
    ).sort_values("trade_date").reset_index(drop=True)
    if merged.empty:
        raise ValueError(f"market_env_validation_empty_merge:{symbol}")

    merged = pd.concat(
        [
            merged,
            _compute_forward_stats(
                pd.to_numeric(merged["close"], errors="coerce"),
                horizons=config.future_horizons,
            ),
        ],
        axis=1,
    )
    merged["semantic_proxy_environment"] = _build_semantic_proxy(merged, config)

    actual_turn_dates = _detect_actual_turn_dates(merged, config)
    predicted_turn_dates = _detect_predicted_turn_dates(merged)
    turning = _evaluate_turn_points(
        actual_turn_dates,
        predicted_turn_dates,
        tolerance_days=config.turn_tolerance_days,
    )

    semantic_match = merged["market_environment"] == merged["semantic_proxy_environment"]
    run_lengths = _compute_run_lengths(merged["market_environment"])
    future_by_environment = _summarize_future_by_environment(merged, config.future_horizons)
    low_conf = _summarize_low_confidence(
        merged,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    confidence_summary = _build_confidence_summary(merged, config)
    confidence_calibration = _build_confidence_calibration(
        merged,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    flip_rate = None
    if len(merged) > 1:
        flip_rate = float((merged["market_environment"] != merged["market_environment"].shift(1)).iloc[1:].mean())

    report = {
        "status": "ok",
        "sample_count": int(len(merged)),
        "trade_date_min": str(pd.Timestamp(merged["trade_date"].min()).date()),
        "trade_date_max": str(pd.Timestamp(merged["trade_date"].max()).date()),
        "feature_contract": _build_feature_contract(
            pointer_payload=pointer_payload,
            symbol_payload=symbol_payload,
            facts_frame=facts,
        ),
        "semantic_proxy": {
            "agreement_rate": float(semantic_match.mean()) if len(merged) else None,
            "mismatch_rate": float((~semantic_match).mean()) if len(merged) else None,
            "top_mismatches": _top_mismatches(
                merged["market_environment"],
                merged["semantic_proxy_environment"],
            ),
        },
        "turning_points": dict(turning),
        "stability": {
            "flip_rate": flip_rate,
            "avg_run_length_days": float(np.mean(run_lengths)) if run_lengths else None,
            "median_run_length_days": float(np.median(run_lengths)) if run_lengths else None,
        },
        "low_confidence": dict(low_conf),
        "confidence_summary": dict(confidence_summary),
        "confidence_calibration": dict(confidence_calibration),
        "future_performance_by_environment": future_by_environment,
        "future_20d_return_ranking": _rank_environments_by_future_return(
            future_by_environment,
            horizon=20,
        ),
        "files": {
            "facts_csv": str(facts_path).replace("\\", "/"),
            "index_daily_csv": str(index_path).replace("\\", "/"),
        },
    }
    return report, merged


def _build_multi_index_divergence(frames_by_symbol: dict[str, pd.DataFrame]) -> dict[str, Any]:
    if len(frames_by_symbol) < 2:
        return {
            "status": "not_enough_indices",
            "index_count": int(len(frames_by_symbol)),
            "daily_divergence_rate_mean": None,
            "pairwise_divergence_rate_mean": None,
        }

    aligned_frames: list[pd.DataFrame] = []
    for symbol, frame in frames_by_symbol.items():
        aligned_frames.append(
            frame[["trade_date", "market_environment"]].rename(columns={"market_environment": str(symbol)})
        )
    merged = aligned_frames[0]
    for frame in aligned_frames[1:]:
        merged = merged.merge(frame, on="trade_date", how="inner")
    if merged.empty:
        return {
            "status": "no_common_trade_dates",
            "index_count": int(len(frames_by_symbol)),
            "daily_divergence_rate_mean": None,
            "pairwise_divergence_rate_mean": None,
        }

    symbol_columns = [col for col in merged.columns if col != "trade_date"]
    daily_rates: list[float] = []
    pairwise_rows: list[dict[str, Any]] = []
    for _, row in merged.iterrows():
        values = [str(row[col]) for col in symbol_columns if str(row[col])]
        if len(values) <= 1:
            daily_rates.append(0.0)
            continue
        majority = max(values.count(value) for value in set(values))
        daily_rates.append(float(1.0 - majority / len(values)))

    for idx, left in enumerate(symbol_columns):
        for right in symbol_columns[idx + 1 :]:
            diff_rate = float((merged[left] != merged[right]).mean())
            pairwise_rows.append(
                {
                    "left_index_symbol": str(left),
                    "right_index_symbol": str(right),
                    "divergence_rate": diff_rate,
                }
            )
    pairwise_rows = sorted(pairwise_rows, key=lambda item: item["divergence_rate"], reverse=True)
    top_dates = (
        pd.DataFrame(
            {
                "trade_date": merged["trade_date"].dt.date.astype(str),
                "divergence_rate": daily_rates,
            }
        )
        .sort_values("divergence_rate", ascending=False)
        .head(10)
    )
    return {
        "status": "ok",
        "index_count": int(len(symbol_columns)),
        "common_trade_dates": int(len(merged)),
        "daily_divergence_rate_mean": float(np.mean(daily_rates)) if daily_rates else None,
        "pairwise_divergence_rate_mean": (
            float(np.mean([row["divergence_rate"] for row in pairwise_rows])) if pairwise_rows else None
        ),
        "pairwise_divergence_top": pairwise_rows[:6],
        "top_divergent_dates": [
            {
                "trade_date": str(row["trade_date"]),
                "divergence_rate": float(row["divergence_rate"]),
            }
            for _, row in top_dates.iterrows()
        ],
    }


def _build_recommendations(
    by_symbol_report: dict[str, Any],
    multi_index_divergence: dict[str, Any],
    config: ValidationConfig,
) -> list[dict[str, str]]:
    recommendations: list[dict[str, str]] = []
    feature_profile = str(MARKET_ENV_ACTIVE_FEATURE_PROFILE)
    for payload in by_symbol_report.values():
        if not isinstance(payload, dict):
            continue
        feature_contract = payload.get("feature_contract") or {}
        candidate_profile = str(feature_contract.get("feature_profile") or "").strip()
        if candidate_profile:
            feature_profile = candidate_profile
            break
    semantic_rates = [
        _safe_float((payload.get("semantic_proxy") or {}).get("agreement_rate"))
        for payload in by_symbol_report.values()
        if isinstance(payload, dict) and str(payload.get("status") or "") == "ok"
    ]
    semantic_rates = [value for value in semantic_rates if value is not None]
    turn_capture_rates = [
        _safe_float((payload.get("turning_points") or {}).get("capture_rate"))
        for payload in by_symbol_report.values()
        if isinstance(payload, dict) and str(payload.get("status") or "") == "ok"
    ]
    turn_capture_rates = [value for value in turn_capture_rates if value is not None]
    divergence = _safe_float(multi_index_divergence.get("daily_divergence_rate_mean"))

    if semantic_rates and float(np.mean(semantic_rates)) < config.recommendation_semantic_agreement_floor:
        semantic_reason = (
            "长期 K 线语义一致率偏低，优先补 `ma20_ma60_cross / ma60_slope_20d / 60d高低点距离` 这类低复杂度特征。"
        )
        if feature_profile == MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4:
            semantic_reason = (
                "长期 K 线语义一致率仍偏低，当前已补长周期结构与持续/切换特征；"
                "下一步优先复核标签映射、语义代理口径与长周期窗口边界，别继续重复堆同类特征。"
            )
        recommendations.append(
            {
                "priority": "P1",
                "title": "补长周期趋势特征",
                "reason": semantic_reason,
            }
        )
    if turn_capture_rates and float(np.mean(turn_capture_rates)) < config.recommendation_turn_capture_floor:
        turn_reason = "转折点捕获率偏弱，优先补“环境持续天数 / 最近切换距离 / RSI 5 日变化”，别急着先堆复杂模型。"
        if feature_profile == MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4:
            turn_reason = (
                "转折点捕获率仍偏弱，当前已补持续天数/切换新鲜度；"
                "下一步优先复核聚类标签映射、时间边界与低置信度口径，而不是继续重复堆同类特征。"
            )
        recommendations.append(
            {
                "priority": "P1",
                "title": "补转折点治理特征",
                "reason": turn_reason,
            }
        )
    if divergence is not None and divergence >= config.recommendation_divergence_floor:
        recommendations.append(
            {
                "priority": "P0",
                "title": "扩正式多指数覆盖",
                "reason": "多指数分歧率偏高，单指数视角容易偏，优先把 `000001.SH / 000300.SH / 000905.SH / 000852.SH` 纳入统一消费与验证。",
            }
        )
    if not recommendations:
        recommendations.append(
            {
                "priority": "P0",
                "title": "先持续周度观察",
                "reason": "当前报告未显示明显结构性缺口，先按周积累样本，再决定是否推进特征增强，避免过度设计。",
            }
        )
    return recommendations


def generate_market_env_validation_report(
    *,
    index_symbols: list[str] | None = None,
    write: bool = True,
    config: ValidationConfig | None = None,
    pointer_path: str | Path | None = None,
) -> dict[str, Any]:
    cfg = config or ValidationConfig()
    resolved_pointer_path = Path(pointer_path) if pointer_path is not None else MARKET_ENV_DAILY_FACTS_LAST_PATH
    pointer_payload = _load_pointer_payload(resolved_pointer_path)
    files_by_index_symbol = (
        pointer_payload.get("files_by_index_symbol")
        if isinstance(pointer_payload.get("files_by_index_symbol"), dict)
        else {}
    )
    requested_symbols = [str(symbol).strip() for symbol in (index_symbols or []) if str(symbol).strip()]
    if not requested_symbols:
        requested_symbols = [str(symbol) for symbol in files_by_index_symbol.keys() if str(symbol)]

    report: dict[str, Any] = {
        "schema_version": MARKET_ENV_VALIDATION_SCHEMA_VERSION,
        "generated_at_utc": _utc_now_iso(),
        "run_id": uuid.uuid4().hex[:12],
        "status": "no_data",
        "inputs": {
            "daily_facts_pointer_path": str(resolved_pointer_path).replace("\\", "/"),
            "daily_facts_model_version_id": str(pointer_payload.get("model_version_id") or ""),
            "daily_facts_lookback_days": int(pointer_payload.get("lookback_days") or 0),
            "requested_index_symbols": list(requested_symbols),
            "feature_contract": _build_feature_contract(pointer_payload=pointer_payload),
            "config": asdict(cfg),
        },
        "truth_proxy_definition": {
            "semantic_proxy": {
                "goal": "用长期 K 线结构校验“当天环境判断”是否符合趋势/波动语义，不把它当绝对真理。",
                "rules": [
                    "高波动：20日波动率在过去120日滚动分位 >= 0.80 -> high_volatility",
                    "低波动：20日波动率滚动分位 <= 0.20 且20日收益绝对值 <= 3% -> low_volatility",
                    "趋势上行：MA20 > MA60 > MA120 且 close >= MA20 且 MA60 近20日斜率 > 0 -> trend_up",
                    "趋势下行：MA20 < MA60 < MA120 且 close <= MA20 且 MA60 近20日斜率 < 0 -> trend_down",
                    "其他情况 -> neutral",
                ],
            },
            "turning_points": {
                "actual_rule": "MA20 与 MA60 的符号切换视为真实转折点代理。",
                "predicted_rule": "market_trend_direction 或规范化 market_environment 的方向切换视为系统转折点。",
                "capture_rule": f"若系统切换点落在真实转折点 ±{int(cfg.turn_tolerance_days)} 天内，则记为捕获。",
            },
            "future_stratification": {
                "goal": "验证环境标签对后续 5/10/20 日收益、最大回撤、波动是否有分层价值。",
                "horizons": list(cfg.future_horizons),
            },
        },
        "by_index_symbol": {},
        "multi_index_divergence": {},
        "summary": {},
        "recommendations": [],
    }

    if not requested_symbols:
        if write:
            _safe_write_json(MARKET_ENV_VALIDATION_LAST_PATH, report)
        return report

    frames_by_symbol: dict[str, pd.DataFrame] = {}
    errors: list[dict[str, str]] = []
    by_index_symbol: dict[str, Any] = {}
    for symbol in requested_symbols:
        symbol_payload = files_by_index_symbol.get(str(symbol)) if isinstance(files_by_index_symbol, dict) else None
        if not isinstance(symbol_payload, dict):
            by_index_symbol[str(symbol)] = {"status": "facts_symbol_missing"}
            continue
        facts_path = Path(str(symbol_payload.get("path") or ""))
        index_path = INDEX_DAILY_DIR / f"{symbol}_daily.csv"
        try:
            symbol_report, merged_frame = _build_symbol_report(
                symbol=str(symbol),
                facts_path=facts_path,
                index_path=index_path,
                pointer_payload=pointer_payload,
                symbol_payload=symbol_payload,
                config=cfg,
            )
            by_index_symbol[str(symbol)] = symbol_report
            frames_by_symbol[str(symbol)] = merged_frame
        except Exception as exc:
            by_index_symbol[str(symbol)] = {"status": "failed", "reason": str(exc)}
            errors.append({"index_symbol": str(symbol), "reason": str(exc)})

    multi_index_divergence = _build_multi_index_divergence(frames_by_symbol)
    report["by_index_symbol"] = by_index_symbol
    report["multi_index_divergence"] = multi_index_divergence

    ok_reports = [
        payload for payload in by_index_symbol.values() if isinstance(payload, dict) and str(payload.get("status") or "") == "ok"
    ]
    semantic_rates = [
        _safe_float((payload.get("semantic_proxy") or {}).get("agreement_rate"))
        for payload in ok_reports
    ]
    semantic_rates = [value for value in semantic_rates if value is not None]
    turn_capture_rates = [
        _safe_float((payload.get("turning_points") or {}).get("capture_rate"))
        for payload in ok_reports
    ]
    turn_capture_rates = [value for value in turn_capture_rates if value is not None]
    low_conf_rates = [
        _safe_float((payload.get("low_confidence") or {}).get("rate"))
        for payload in ok_reports
    ]
    low_conf_rates = [value for value in low_conf_rates if value is not None]
    low_conf_harmful_rates = [
        _safe_float((payload.get("low_confidence") or {}).get("harmful_rate"))
        for payload in ok_reports
    ]
    low_conf_harmful_rates = [value for value in low_conf_harmful_rates if value is not None]
    low_conf_turn_overlap_rates = [
        _safe_float((payload.get("low_confidence") or {}).get("turn_overlap_rate"))
        for payload in ok_reports
    ]
    low_conf_turn_overlap_rates = [value for value in low_conf_turn_overlap_rates if value is not None]
    low_conf_proxy_mismatch_rates = [
        _safe_float((payload.get("low_confidence") or {}).get("proxy_mismatch_rate"))
        for payload in ok_reports
    ]
    low_conf_proxy_mismatch_rates = [value for value in low_conf_proxy_mismatch_rates if value is not None]
    calibrated_low_conf_rates = [
        _safe_float((payload.get("confidence_calibration") or {}).get("calibrated_low_confidence_rate"))
        for payload in ok_reports
    ]
    calibrated_low_conf_rates = [value for value in calibrated_low_conf_rates if value is not None]
    confidence_ece_proxies = [
        _safe_float((payload.get("confidence_calibration") or {}).get("ece_proxy"))
        for payload in ok_reports
    ]
    confidence_ece_proxies = [value for value in confidence_ece_proxies if value is not None]
    confidence_overconfidence_rates = [
        _safe_float((payload.get("confidence_calibration") or {}).get("overconfidence_rate"))
        for payload in ok_reports
    ]
    confidence_overconfidence_rates = [value for value in confidence_overconfidence_rates if value is not None]
    confidence_underconfidence_rates = [
        _safe_float((payload.get("confidence_calibration") or {}).get("underconfidence_rate"))
        for payload in ok_reports
    ]
    confidence_underconfidence_rates = [value for value in confidence_underconfidence_rates if value is not None]
    as_of_candidates = [
        str(payload.get("trade_date_max") or "")
        for payload in ok_reports
        if str(payload.get("trade_date_max") or "")
    ]

    report["summary"] = {
        "index_count_requested": int(len(requested_symbols)),
        "index_count_ready": int(len(ok_reports)),
        "index_symbols_ready": [str(symbol) for symbol, payload in by_index_symbol.items() if str(payload.get("status") or "") == "ok"],
        "as_of_date_max": max(as_of_candidates) if as_of_candidates else "",
        "semantic_agreement_rate_mean": float(np.mean(semantic_rates)) if semantic_rates else None,
        "turn_capture_rate_mean": float(np.mean(turn_capture_rates)) if turn_capture_rates else None,
        "low_confidence_rate_mean": float(np.mean(low_conf_rates)) if low_conf_rates else None,
        "low_confidence_harmful_rate_mean": (
            float(np.mean(low_conf_harmful_rates)) if low_conf_harmful_rates else None
        ),
        "low_confidence_turn_overlap_rate_mean": (
            float(np.mean(low_conf_turn_overlap_rates)) if low_conf_turn_overlap_rates else None
        ),
        "low_confidence_proxy_mismatch_rate_mean": (
            float(np.mean(low_conf_proxy_mismatch_rates)) if low_conf_proxy_mismatch_rates else None
        ),
        "calibrated_low_confidence_rate_mean": (
            float(np.mean(calibrated_low_conf_rates)) if calibrated_low_conf_rates else None
        ),
        "confidence_ece_proxy_mean": (
            float(np.mean(confidence_ece_proxies)) if confidence_ece_proxies else None
        ),
        "confidence_overconfidence_rate_mean": (
            float(np.mean(confidence_overconfidence_rates)) if confidence_overconfidence_rates else None
        ),
        "confidence_underconfidence_rate_mean": (
            float(np.mean(confidence_underconfidence_rates)) if confidence_underconfidence_rates else None
        ),
        "multi_index_divergence_rate_mean": _safe_float(multi_index_divergence.get("daily_divergence_rate_mean")),
        "error_count": int(len(errors)),
    }
    market_breadth, market_breadth_path = _load_market_breadth_daily_snapshot(
        as_of_date=str(report["summary"].get("as_of_date_max") or "")
    )
    market_breadth_confirmation = _build_market_breadth_confirmation(
        market_breadth=market_breadth,
        source_path=market_breadth_path,
    )
    report["market_breadth_confirmation"] = market_breadth_confirmation
    report["summary"]["market_breadth_crosscheck_signal"] = market_breadth_confirmation.get("crosscheck_signal")
    report["summary"]["market_breadth_health_state"] = market_breadth_confirmation.get("health_state")
    report["summary"]["market_breadth_direction_warning"] = market_breadth_confirmation.get(
        "market_env_direction_warning"
    )
    report["recommendations"] = _build_recommendations(by_index_symbol, multi_index_divergence, cfg)
    if errors:
        report["errors"] = errors

    if ok_reports and not errors:
        report["status"] = "ok"
    elif ok_reports:
        report["status"] = "attention"
    else:
        report["status"] = "no_data"

    if write:
        MARKET_ENV_VALIDATION_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        history_day = str(report["summary"].get("as_of_date_max") or "unknown")
        history_path = MARKET_ENV_VALIDATION_HISTORY_DIR / f"{history_day}_{report['run_id']}_market_env_validation.json"
        report["artifacts"] = {
            "last": str(MARKET_ENV_VALIDATION_LAST_PATH).replace("\\", "/"),
            "history": str(history_path).replace("\\", "/"),
        }
        _safe_write_json(MARKET_ENV_VALIDATION_LAST_PATH, report)
        _safe_write_json(history_path, report)

    return report


__all__ = [
    "MARKET_ENV_VALIDATION_HISTORY_DIR",
    "MARKET_ENV_VALIDATION_LAST_PATH",
    "MARKET_ENV_VALIDATION_SCHEMA_VERSION",
    "ValidationConfig",
    "generate_market_env_validation_report",
]
