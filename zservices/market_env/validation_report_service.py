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
    candidate_lookback_trade_days: tuple[int, ...] = (60, 120, 252)
    candidate_min_window_samples: int = 40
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


def _detect_candidate_label_turn_dates(frame: pd.DataFrame, labels: pd.Series) -> list[pd.Timestamp]:
    env_signs = [_normalize_trend_sign(_normalize_candidate_semantic_label(env), None) for env in labels.tolist()]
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
    missed_samples: list[dict[str, Any]] = []
    for actual_idx, actual_date in enumerate(actual):
        if actual_idx in matched_actual:
            continue
        nearest_predicted: pd.Timestamp | None = None
        nearest_delta_days: int | None = None
        if predicted:
            nearest_predicted = min(predicted, key=lambda pred_date: abs(pred_date - actual_date))
            nearest_delta_days = int(abs(nearest_predicted - actual_date).days)
        missed_samples.append(
            {
                "actual_turn_date": str(actual_date.date()),
                "nearest_predicted_turn_date": (
                    str(nearest_predicted.date()) if nearest_predicted is not None else None
                ),
                "nearest_delta_days": nearest_delta_days,
            }
        )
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
        "missed_turn_samples": missed_samples[:10],
    }


def _build_turning_delta(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    left_turning = left.get("turning_points") if isinstance(left.get("turning_points"), dict) else {}
    right_turning = right.get("turning_points") if isinstance(right.get("turning_points"), dict) else {}
    left_missed_samples = left_turning.get("missed_turn_samples") or []
    right_missed_samples = right_turning.get("missed_turn_samples") or []
    left_missed_dates = {
        str(item.get("actual_turn_date") or "")
        for item in left_missed_samples
        if isinstance(item, dict) and item.get("actual_turn_date")
    }
    right_missed_dates = {
        str(item.get("actual_turn_date") or "")
        for item in right_missed_samples
        if isinstance(item, dict) and item.get("actual_turn_date")
    }
    return {
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "left_candidate_id": left.get("candidate_id"),
        "right_candidate_id": right.get("candidate_id"),
        "meaning": "right_minus_left; positive missed_count_delta means smoothing lost extra actual turns",
        "capture_rate_delta": (
            float(_safe_float(right_turning.get("capture_rate")) - _safe_float(left_turning.get("capture_rate")))
            if _safe_float(right_turning.get("capture_rate")) is not None
            and _safe_float(left_turning.get("capture_rate")) is not None
            else None
        ),
        "captured_count_delta": int((right_turning.get("captured_count") or 0) - (left_turning.get("captured_count") or 0)),
        "missed_count_delta": int((right_turning.get("missed_count") or 0) - (left_turning.get("missed_count") or 0)),
        "predicted_count_delta": int(
            (right_turning.get("predicted_count") or 0) - (left_turning.get("predicted_count") or 0)
        ),
        "false_positive_rate_delta": (
            float(
                _safe_float(right_turning.get("false_positive_rate"))
                - _safe_float(left_turning.get("false_positive_rate"))
            )
            if _safe_float(right_turning.get("false_positive_rate")) is not None
            and _safe_float(left_turning.get("false_positive_rate")) is not None
            else None
        ),
        "newly_missed_turn_samples": [
            item
            for item in right_missed_samples
            if isinstance(item, dict) and str(item.get("actual_turn_date") or "") not in left_missed_dates
        ][:10],
        "newly_recovered_turn_samples": [
            item
            for item in left_missed_samples
            if isinstance(item, dict) and str(item.get("actual_turn_date") or "") not in right_missed_dates
        ][:10],
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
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


def _summarize_run_lengths(values: pd.Series) -> dict[str, Any]:
    runs = _compute_run_lengths(values)
    if not runs:
        return {
            "run_count": 0,
            "avg_run_length_days": None,
            "median_run_length_days": None,
            "short_run_le_2d_rate": None,
            "max_run_length_days": None,
        }
    return {
        "run_count": int(len(runs)),
        "avg_run_length_days": float(np.mean(runs)),
        "median_run_length_days": float(np.median(runs)),
        "short_run_le_2d_rate": float(sum(1 for run in runs if run <= 2) / len(runs)),
        "max_run_length_days": int(max(runs)),
    }


def _compute_flip_rate(values: pd.Series) -> float | None:
    if len(values) <= 1:
        return None
    return float((values != values.shift(1)).iloc[1:].mean())


def _trailing_majority_smooth(values: pd.Series, *, window: int = 3) -> pd.Series:
    labels = [str(value) for value in values.tolist()]
    smoothed: list[str] = []
    for idx, label in enumerate(labels):
        start = max(0, idx - int(window) + 1)
        trailing = labels[start : idx + 1]
        counts = {item: trailing.count(item) for item in set(trailing)}
        best_count = max(counts.values()) if counts else 0
        winners = [item for item, count in counts.items() if count == best_count]
        if len(winners) == 1 and best_count >= 2:
            smoothed.append(str(winners[0]))
        else:
            smoothed.append(label)
    return pd.Series(smoothed, index=values.index, dtype="object")


def _is_trend_turn_risk(labels: pd.Series) -> pd.Series:
    normalized = labels.map(_normalize_candidate_semantic_label)
    signs = pd.Series(
        [_normalize_trend_sign(str(label), None) for label in normalized.tolist()],
        index=labels.index,
        dtype="int64",
    )
    previous = signs.shift(1).fillna(0).astype("int64")
    return (signs != previous) & ((signs != 0) | (previous != 0))


def _numeric_abs_change_exceeds(frame: pd.DataFrame, column: str, threshold: float) -> pd.Series:
    if column not in frame.columns:
        return pd.Series(False, index=frame.index, dtype="bool")
    values = pd.to_numeric(frame[column], errors="coerce")
    return values.diff().abs().ge(float(threshold)).fillna(False)


def _is_60d_position_switch_risk(frame: pd.DataFrame) -> pd.Series:
    if "drawdown_from_60d_high" not in frame.columns or "rally_from_60d_low" not in frame.columns:
        return pd.Series(False, index=frame.index, dtype="bool")
    drawdown = pd.to_numeric(frame["drawdown_from_60d_high"], errors="coerce")
    rally = pd.to_numeric(frame["rally_from_60d_low"], errors="coerce")
    near_high = drawdown.ge(-0.03)
    near_low = rally.le(0.03)
    previous_near_high = near_high.shift(1, fill_value=False).astype("bool")
    previous_near_low = near_low.shift(1, fill_value=False).astype("bool")
    edge_switch = (near_high & previous_near_low) | (near_low & previous_near_high)
    fast_distance_change = drawdown.diff().abs().ge(0.08) | rally.diff().abs().ge(0.08)
    return (edge_switch | fast_distance_change).fillna(False)


def _turn_guard_mask(frame: pd.DataFrame, labels: pd.Series, config: ValidationConfig) -> tuple[pd.Series, dict[str, Any]]:
    trend_direction_change = _is_trend_turn_risk(labels)
    rsi_shock = _numeric_abs_change_exceeds(frame, "rsi_5d_change", 12.0)
    position_switch = _is_60d_position_switch_risk(frame)
    low_confidence = (
        pd.to_numeric(frame["market_env_confidence"], errors="coerce").lt(float(config.low_confidence_threshold)).fillna(False)
        if "market_env_confidence" in frame.columns
        else pd.Series(False, index=frame.index, dtype="bool")
    )
    volatility_state_change = (
        frame["market_volatility_state"].astype(str).ne(frame["market_volatility_state"].astype(str).shift(1)).fillna(False)
        if "market_volatility_state" in frame.columns
        else pd.Series(False, index=frame.index, dtype="bool")
    )
    turn_context = trend_direction_change | rsi_shock | position_switch | volatility_state_change
    low_confidence_turn_context = low_confidence & turn_context
    guard_mask = turn_context
    return guard_mask.astype("bool"), {
        "trend_direction_change_count": int(trend_direction_change.sum()),
        "rsi_shock_count": int(rsi_shock.sum()),
        "sixty_day_position_switch_count": int(position_switch.sum()),
        "low_confidence_count": int(low_confidence.sum()),
        "low_confidence_turn_context_count": int(low_confidence_turn_context.sum()),
        "volatility_state_change_count": int(volatility_state_change.sum()),
        "guarded_sample_count": int(guard_mask.sum()),
        "guarded_sample_rate": float(guard_mask.mean()) if len(guard_mask) else None,
        "rsi_abs_change_threshold": 12.0,
        "sixty_day_near_high_drawdown_floor": -0.03,
        "sixty_day_near_low_rally_cap": 0.03,
        "sixty_day_fast_distance_change_threshold": 0.08,
        "low_confidence_threshold": float(config.low_confidence_threshold),
    }


def _turn_guarded_trailing_majority_smooth(
    frame: pd.DataFrame,
    values: pd.Series,
    *,
    config: ValidationConfig,
    window: int = 3,
) -> tuple[pd.Series, dict[str, Any]]:
    smoothed = _trailing_majority_smooth(values, window=window)
    guard_mask, guard_summary = _turn_guard_mask(frame, values, config)
    guarded = smoothed.copy()
    guarded.loc[guard_mask] = values.loc[guard_mask]
    guard_summary.update(
        {
            "method": "trailing_3_day_majority_with_turn_guard_without_lookahead",
            "base_candidate": "low_volatility_boundary_expression_readonly",
            "changed_label_count": int((guarded != values).sum()),
            "changed_label_rate": float((guarded != values).mean()) if len(values) else None,
            "prevented_smoothing_count": int(((smoothed != values) & guard_mask).sum()),
        }
    )
    return guarded.astype("object"), guard_summary


def _low_volatility_proxy_remap_candidate(
    predicted: pd.Series,
    proxy: pd.Series,
) -> pd.Series:
    labels = predicted.astype("object").copy()
    known_proxy = proxy.isin(["trend_up", "trend_down", "high_volatility", "low_volatility", "neutral"])
    remap_mask = (predicted == "low_volatility") & (proxy != "low_volatility") & known_proxy
    labels.loc[remap_mask] = proxy.loc[remap_mask]
    return labels


def _low_volatility_boundary_expression_candidate(
    predicted: pd.Series,
    proxy: pd.Series,
) -> pd.Series:
    labels = predicted.astype("object").copy()
    low_vol_mask = predicted == "low_volatility"
    labels.loc[low_vol_mask & (proxy == "neutral")] = "calm_neutral"
    labels.loc[low_vol_mask & (proxy == "trend_up")] = "low_volatility_trend_up"
    labels.loc[low_vol_mask & (proxy == "trend_down")] = "low_volatility_trend_down"
    labels.loc[low_vol_mask & (proxy == "low_volatility")] = "low_volatility_range"
    labels.loc[low_vol_mask & (proxy == "high_volatility")] = "high_volatility"
    return labels


def _normalize_candidate_semantic_label(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw == "calm_neutral":
        return "neutral"
    if raw == "low_volatility_trend_up":
        return "trend_up"
    if raw == "low_volatility_trend_down":
        return "trend_down"
    if raw == "low_volatility_range":
        return "low_volatility"
    return _normalize_env_label(raw)


def _distribution(series: pd.Series, *, limit: int = 8) -> dict[str, int]:
    if series.empty:
        return {}
    counts = series.astype(str).replace({"nan": "unknown"}).value_counts(dropna=False).head(limit)
    return {str(key): int(value) for key, value in counts.to_dict().items()}


def _rate_level(value: float | None) -> str:
    if value is None:
        return "unknown"
    if value >= 0.80:
        return "severe"
    if value >= 0.55:
        return "high"
    if value >= 0.35:
        return "medium"
    return "low"


def _short_run_context_mask(labels: pd.Series, *, max_run_length: int = 2) -> pd.Series:
    if labels.empty:
        return pd.Series(False, index=labels.index, dtype=bool)
    out = pd.Series(False, index=labels.index, dtype=bool)
    values = labels.tolist()
    start = 0
    for idx in range(1, len(values) + 1):
        if idx < len(values) and values[idx] == values[start]:
            continue
        if idx - start <= int(max_run_length):
            out.iloc[start:idx] = True
        start = idx
    return out


def _build_axis_driver_breakdown(
    *,
    frame_window: pd.DataFrame,
    labels: pd.Series,
    proxy: pd.Series,
    low_confidence: pd.Series,
    semantic_mismatch: pd.Series,
    guard_mask: pd.Series,
    short_run_le_2d_rate: float | None,
) -> dict[str, Any]:
    sample_count = int(len(frame_window))
    volatility_state = (
        frame_window["market_volatility_state"].astype(str).str.lower()
        if "market_volatility_state" in frame_window.columns
        else pd.Series("", index=frame_window.index, dtype=object)
    )
    low_volatility_label = labels == "low_volatility"
    high_volatility_label = labels == "high_volatility"
    volatility_label_conflict = (low_volatility_label & (volatility_state != "low")) | (
        high_volatility_label & (volatility_state != "high")
    )
    low_volatility_conflict = low_volatility_label & (volatility_state != "low")
    short_run_context = _short_run_context_mask(labels)
    driver_rows = [
        {
            "axis": "semantic_mismatch_axis",
            "rate": float(semantic_mismatch.mean()) if sample_count else None,
            "meaning": "正式标签与语义代理不一致，人话：系统说的市场状态和K线事实侧画像对不上。",
        },
        {
            "axis": "low_confidence_axis",
            "rate": float(low_confidence.mean()) if sample_count else None,
            "meaning": "置信度偏低，人话：系统自己也不确定当前判断。",
        },
        {
            "axis": "short_run_axis",
            "rate": short_run_le_2d_rate,
            "meaning": "短状态段比例偏高，人话：状态切得太碎，容易带来噪音。",
        },
        {
            "axis": "turn_risk_axis",
            "rate": float(guard_mask.mean()) if sample_count else None,
            "meaning": "转折上下文较多，人话：处在容易变盘或标签切换的区域。",
        },
        {
            "axis": "volatility_label_conflict_axis",
            "rate": float(volatility_label_conflict.mean()) if sample_count else None,
            "meaning": "波动标签和波动事实不一致，人话：标签说低波/高波，但波动状态不支持。",
        },
        {
            "axis": "low_volatility_conflict_axis",
            "rate": float(low_volatility_conflict.mean()) if sample_count else None,
            "meaning": "`low_volatility` 与波动事实冲突，人话：低波标签桶仍可能吸收了非低波样本。",
        },
    ]
    driver_rows = sorted(
        driver_rows,
        key=lambda item: -1.0 if item.get("rate") is None else -float(item.get("rate") or 0.0),
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "driver_priorities": [
            {
                **item,
                "severity": _rate_level(_safe_float(item.get("rate"))),
            }
            for item in driver_rows
        ],
        "top_driver_axis": str(driver_rows[0].get("axis") or "") if driver_rows else "",
        "uncertainty_reason_breakdown": {
            "low_confidence_count": int(low_confidence.sum()),
            "semantic_mismatch_count": int(semantic_mismatch.sum()),
            "turn_context_guard_count": int(guard_mask.sum()),
            "short_run_context_count": int(short_run_context.sum()),
            "low_confidence_and_semantic_mismatch_count": int((low_confidence & semantic_mismatch).sum()),
            "low_confidence_and_turn_context_count": int((low_confidence & guard_mask).sum()),
            "semantic_mismatch_and_turn_context_count": int((semantic_mismatch & guard_mask).sum()),
        },
        "semantic_mismatch_breakdown": _top_mismatches(labels, proxy),
        "volatility_label_conflict_review": {
            "conflict_rate": float(volatility_label_conflict.mean()) if sample_count else None,
            "low_volatility_non_low_vol_state_rate": (
                float(low_volatility_conflict.sum() / max(int(low_volatility_label.sum()), 1))
                if int(low_volatility_label.sum()) > 0
                else None
            ),
            "market_environment_distribution_when_conflict": _distribution(labels[volatility_label_conflict]),
            "market_volatility_state_distribution_when_conflict": _distribution(
                volatility_state[volatility_label_conflict]
            ),
        },
        "candidate_future_use_boundary": {
            "bounded_responsibility_transfer_candidate": [
                "uncertainty_reason_breakdown",
                "semantic_mismatch_breakdown",
                "volatility_label_conflict_review",
            ],
            "diagnostic_only_until_proven": [
                "driver_priorities",
                "top_driver_axis",
            ],
            "human_read": "这些字段未来最多先申请进入有界职责迁移评审；当前只能解释问题，不能直接当交易信号。",
        },
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_semantic_mismatch_fact_profile(
    *,
    frame: pd.DataFrame,
    labels: pd.Series,
    proxy: pd.Series,
    low_confidence: pd.Series,
    guard_mask: pd.Series,
    limit: int = 8,
) -> dict[str, Any]:
    aligned = pd.DataFrame(
        {
            "predicted": labels.map(_normalize_env_label),
            "proxy": proxy.map(_normalize_env_label),
            "low_confidence": low_confidence.astype(bool),
            "turn_context_guard": guard_mask.astype(bool),
            "short_run_context": _short_run_context_mask(labels).astype(bool),
        },
        index=frame.index,
    )
    aligned = aligned[aligned["predicted"] != aligned["proxy"]]
    if aligned.empty:
        pairs: list[dict[str, Any]] = []
    else:
        profile_frame = frame.join(aligned, how="inner")
        pairs = []
        grouped = (
            profile_frame.groupby(["predicted", "proxy"], dropna=False)
            .size()
            .reset_index(name="sample_count")
            .sort_values("sample_count", ascending=False)
            .head(limit)
        )
        for _, row in grouped.iterrows():
            predicted = str(row["predicted"])
            proxy_label = str(row["proxy"])
            group = profile_frame[
                (profile_frame["predicted"] == predicted) & (profile_frame["proxy"] == proxy_label)
            ]
            sample_count = int(len(group))
            neutral_boundary_fact_classification = _build_neutral_boundary_fact_classification(
                group=group,
                predicted=predicted,
                proxy=proxy_label,
            )
            pairs.append(
                {
                    "predicted": predicted,
                    "proxy": proxy_label,
                    "sample_count": sample_count,
                    "market_trend_strength_mean": _mean_if_present(group, "market_trend_strength"),
                    "market_trend_strength_median": _median_if_present(group, "market_trend_strength"),
                    "market_env_confidence_mean": _mean_if_present(group, "market_env_confidence"),
                    "market_env_confidence_median": _median_if_present(group, "market_env_confidence"),
                    "low_confidence_rate": (
                        float(group["low_confidence"].mean()) if sample_count else None
                    ),
                    "market_volatility_state_distribution": _distribution(
                        group["market_volatility_state"]
                        if "market_volatility_state" in group.columns
                        else pd.Series(dtype=object)
                    ),
                    "drawdown_from_60d_high_mean": _mean_if_present(group, "drawdown_from_60d_high"),
                    "drawdown_from_60d_high_median": _median_if_present(group, "drawdown_from_60d_high"),
                    "rally_from_60d_low_mean": _mean_if_present(group, "rally_from_60d_low"),
                    "rally_from_60d_low_median": _median_if_present(group, "rally_from_60d_low"),
                    "turn_context_guard_rate": (
                        float(group["turn_context_guard"].mean()) if sample_count else None
                    ),
                    "short_run_context_rate": (
                        float(group["short_run_context"].mean()) if sample_count else None
                    ),
                    "neutral_boundary_fact_classification": neutral_boundary_fact_classification,
                    "human_read": (
                        f"MarketEnv 当前把 `{proxy_label}` 事实画像说成 `{predicted}`；"
                        "这些均值和分布只用于解释错配样本共同特征。"
                    ),
                }
            )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(len(aligned)),
        "pair_count": int(len(pairs)),
        "pairs": pairs,
        "business_question": "高频语义错配样本有哪些共同事实特征，避免只知道错配数量、不知道错在哪里。",
        "human_read": "只读画像：看错配样本的趋势强度、置信度、波动状态、60日位置、转折上下文和短状态段是否集中。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_neutral_boundary_fact_classification(
    *,
    group: pd.DataFrame,
    predicted: str,
    proxy: str,
) -> dict[str, Any] | None:
    if predicted != "low_volatility" or proxy != "neutral":
        return None
    sample_count = int(len(group))
    if sample_count <= 0:
        return {
            "status": "not_enough_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": 0,
            "classification_mode": "multi_label_not_exclusive",
            "classification_counts": {},
            "classification_rates": {},
            "dominant_boundary_type": None,
            "candidate_read": None,
            "must_not_read_as": [
                "formal_label_mapping_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }
    volatility_state = (
        group["market_volatility_state"].astype(str).str.lower()
        if "market_volatility_state" in group.columns
        else pd.Series("", index=group.index, dtype=object)
    )
    low_confidence = (
        group["low_confidence"].astype(bool)
        if "low_confidence" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    turn_context = (
        group["turn_context_guard"].astype(bool)
        if "turn_context_guard" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    short_run_context = (
        group["short_run_context"].astype(bool)
        if "short_run_context" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    low_volatility_like = (
        volatility_state.eq("low") & ~low_confidence & ~turn_context & ~short_run_context
    )
    low_confidence_detail = _build_low_confidence_neutral_boundary_detail(
        group=group,
        volatility_state=volatility_state,
        low_confidence=low_confidence,
        turn_context=turn_context,
        short_run_context=short_run_context,
    )
    medium_volatility_detail = _build_medium_volatility_neutral_boundary_detail(
        group=group,
        volatility_state=volatility_state,
        low_confidence=low_confidence,
        turn_context=turn_context,
        short_run_context=short_run_context,
    )
    classification_counts = {
        "medium_volatility_neutral_boundary": int(volatility_state.eq("medium").sum()),
        "low_confidence_neutral_boundary": int(low_confidence.sum()),
        "turn_context_neutral_boundary": int(turn_context.sum()),
        "short_run_neutral_boundary": int(short_run_context.sum()),
        "calm_neutral_low_volatility_like": int(low_volatility_like.sum()),
    }
    dominant_boundary_type = max(
        classification_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    candidate_read_by_type = {
        "medium_volatility_neutral_boundary": (
            "low_confidence_neutral_boundary"
            if classification_counts["low_confidence_neutral_boundary"]
            > classification_counts["medium_volatility_neutral_boundary"]
            else "low_confidence_neutral_boundary_or_medium_volatility_neutral_boundary"
        ),
        "low_confidence_neutral_boundary": "low_confidence_neutral_boundary",
        "turn_context_neutral_boundary": "turn_risk_neutral_boundary",
        "short_run_neutral_boundary": "short_run_neutral_boundary",
        "calm_neutral_low_volatility_like": "calm_neutral_low_volatility_like",
    }
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "classification_mode": "multi_label_not_exclusive",
        "classification_counts": classification_counts,
        "classification_rates": {
            key: float(value / sample_count) for key, value in classification_counts.items()
        },
        "low_confidence_detail": low_confidence_detail,
        "medium_volatility_detail": medium_volatility_detail,
        "dominant_boundary_type": dominant_boundary_type,
        "candidate_read": candidate_read_by_type.get(dominant_boundary_type),
        "business_question": "low_volatility -> neutral 到底更像中性震荡、低置信边界、临近转折，还是 medium 波动导致边界不清。",
        "human_read": "这是只读分类，一条样本可能同时属于低置信和转折上下文；它只解释错配来源，不改正式标签。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_medium_volatility_neutral_boundary_detail(
    *,
    group: pd.DataFrame,
    volatility_state: pd.Series,
    low_confidence: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
) -> dict[str, Any]:
    sample_count = int(len(group))
    medium_mask = volatility_state.eq("medium")
    medium_count = int(medium_mask.sum())
    if medium_count <= 0:
        return {
            "status": "not_enough_medium_volatility_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": sample_count,
            "medium_volatility_count": 0,
            "breakdown_counts": {},
            "breakdown_rates_within_medium_volatility": {},
            "dominant_medium_volatility_subreason": None,
            "must_not_read_as": [
                "formal_label_mapping_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }
    near_high = (
        pd.to_numeric(group["drawdown_from_60d_high"], errors="coerce").ge(-0.03).fillna(False)
        if "drawdown_from_60d_high" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    near_low = (
        pd.to_numeric(group["rally_from_60d_low"], errors="coerce").le(0.03).fillna(False)
        if "rally_from_60d_low" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    rsi_move = (
        pd.to_numeric(group["rsi_5d_change"], errors="coerce").abs().ge(8.0).fillna(False)
        if "rsi_5d_change" in group.columns
        else pd.Series(False, index=group.index, dtype=bool)
    )
    isolated_medium = medium_mask & ~low_confidence & ~turn_context & ~short_run_context & ~near_high & ~near_low
    high_position_medium_detail = _build_high_position_medium_neutral_detail(
        group=group,
        medium_mask=medium_mask,
        near_high=near_high,
        low_confidence=low_confidence,
        turn_context=turn_context,
        short_run_context=short_run_context,
        rsi_move=rsi_move,
    )
    breakdown_counts = {
        "medium_volatility_with_low_confidence": int((medium_mask & low_confidence).sum()),
        "medium_volatility_with_turn_context": int((medium_mask & turn_context).sum()),
        "medium_volatility_with_short_run_context": int((medium_mask & short_run_context).sum()),
        "medium_volatility_near_60d_high": int((medium_mask & near_high).sum()),
        "medium_volatility_near_60d_low": int((medium_mask & near_low).sum()),
        "medium_volatility_with_rsi_move": int((medium_mask & rsi_move).sum()),
        "isolated_medium_volatility_neutral": int(isolated_medium.sum()),
    }
    dominant_medium_volatility_subreason = max(
        breakdown_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    medium_group = group.loc[medium_mask]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "medium_volatility_count": medium_count,
        "market_trend_strength_mean_within_medium_volatility": _mean_if_present(
            medium_group,
            "market_trend_strength",
        ),
        "market_env_confidence_mean_within_medium_volatility": _mean_if_present(
            medium_group,
            "market_env_confidence",
        ),
        "drawdown_from_60d_high_mean_within_medium_volatility": _mean_if_present(
            medium_group,
            "drawdown_from_60d_high",
        ),
        "rally_from_60d_low_mean_within_medium_volatility": _mean_if_present(
            medium_group,
            "rally_from_60d_low",
        ),
        "rsi_5d_change_mean_within_medium_volatility": _mean_if_present(
            medium_group,
            "rsi_5d_change",
        ),
        "high_position_medium_neutral_detail": high_position_medium_detail,
        "breakdown_counts": breakdown_counts,
        "breakdown_rates_within_medium_volatility": {
            key: float(value / medium_count) for key, value in breakdown_counts.items()
        },
        "dominant_medium_volatility_subreason": dominant_medium_volatility_subreason,
        "rsi_abs_move_threshold": 8.0,
        "near_60d_high_drawdown_floor": -0.03,
        "near_60d_low_rally_cap": 0.03,
        "human_read": "medium 波动样本内部拆解：看它是否主要叠加低置信、转折上下文、60日位置边界或 RSI 变化。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_high_position_medium_neutral_detail(
    *,
    group: pd.DataFrame,
    medium_mask: pd.Series,
    near_high: pd.Series,
    low_confidence: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
    rsi_move: pd.Series,
) -> dict[str, Any]:
    sample_count = int(len(group))
    high_position_medium = medium_mask & near_high
    high_position_medium_count = int(high_position_medium.sum())
    if high_position_medium_count <= 0:
        return {
            "status": "not_enough_high_position_medium_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": sample_count,
            "high_position_medium_count": 0,
            "breakdown_counts": {},
            "breakdown_rates_within_high_position_medium": {},
            "candidate_expression_counts": {},
            "dominant_high_position_read": None,
            "must_not_read_as": [
                "formal_label_mapping_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    low_confidence_high_position = high_position_medium & low_confidence
    turn_risk_high_position = high_position_medium & turn_context
    rsi_move_high_position = high_position_medium & rsi_move
    low_confidence_high_position_detail = _build_low_confidence_high_position_detail(
        group=group,
        low_confidence_high_position=low_confidence_high_position,
        turn_context=turn_context,
        short_run_context=short_run_context,
        rsi_move=rsi_move,
    )
    calm_high_position = (
        high_position_medium
        & ~low_confidence
        & ~turn_context
        & ~short_run_context
        & ~rsi_move
    )
    breakdown_counts = {
        "high_position_medium_with_low_confidence": int(low_confidence_high_position.sum()),
        "high_position_medium_with_turn_context": int(turn_risk_high_position.sum()),
        "high_position_medium_with_short_run_context": int(
            (high_position_medium & short_run_context).sum()
        ),
        "high_position_medium_with_rsi_move": int(rsi_move_high_position.sum()),
        "high_position_medium_with_low_confidence_and_rsi_move": int(
            (high_position_medium & low_confidence & rsi_move).sum()
        ),
        "high_position_medium_with_low_confidence_and_turn_context": int(
            (high_position_medium & low_confidence & turn_context).sum()
        ),
        "isolated_high_position_medium_without_low_confidence_turn_short_or_rsi": int(
            calm_high_position.sum()
        ),
    }
    candidate_expression_counts = {
        "low_confidence_high_position_boundary": int(low_confidence_high_position.sum()),
        "high_position_turn_risk_neutral": int(turn_risk_high_position.sum()),
        "high_position_rsi_move_neutral_boundary": int(rsi_move_high_position.sum()),
        "high_position_calm_neutral": int(calm_high_position.sum()),
    }
    dominant_high_position_read = max(
        candidate_expression_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    high_position_group = group.loc[high_position_medium]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "high_position_medium_count": high_position_medium_count,
        "drawdown_from_60d_high_floor": -0.03,
        "rsi_abs_move_threshold": 8.0,
        "market_env_confidence_mean_within_high_position_medium": _mean_if_present(
            high_position_group,
            "market_env_confidence",
        ),
        "drawdown_from_60d_high_mean_within_high_position_medium": _mean_if_present(
            high_position_group,
            "drawdown_from_60d_high",
        ),
        "rsi_5d_change_mean_within_high_position_medium": _mean_if_present(
            high_position_group,
            "rsi_5d_change",
        ),
        "breakdown_counts": breakdown_counts,
        "breakdown_rates_within_high_position_medium": {
            key: float(value / high_position_medium_count) for key, value in breakdown_counts.items()
        },
        "low_confidence_high_position_detail": low_confidence_high_position_detail,
        "candidate_expression_counts": candidate_expression_counts,
        "candidate_expression_rates_within_high_position_medium": {
            key: float(value / high_position_medium_count)
            for key, value in candidate_expression_counts.items()
        },
        "dominant_high_position_read": dominant_high_position_read,
        "business_question": "60日高位附近的 medium 波动 neutral 为什么被 low_volatility 吸收。",
        "human_read": (
            "高位 medium neutral 子画像：判断它更像低置信高位边界、变盘前震荡、"
            "RSI 变化边界，还是单纯高位平静中性。"
        ),
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_confidence_high_position_detail(
    *,
    group: pd.DataFrame,
    low_confidence_high_position: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
    rsi_move: pd.Series,
) -> dict[str, Any]:
    sample_count = int(len(group))
    low_confidence_high_position_count = int(low_confidence_high_position.sum())
    if low_confidence_high_position_count <= 0:
        return {
            "status": "not_enough_low_confidence_high_position_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": sample_count,
            "low_confidence_high_position_count": 0,
            "breakdown_counts": {},
            "breakdown_rates_within_low_confidence_high_position": {},
            "candidate_read_counts": {},
            "dominant_low_confidence_high_position_read": None,
            "must_not_read_as": [
                "formal_label_mapping_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }
    transition_risk = low_confidence_high_position & (turn_context | rsi_move)
    consolidation_like = (
        low_confidence_high_position
        & ~turn_context
        & ~short_run_context
        & ~rsi_move
    )
    breakdown_counts = {
        "low_confidence_high_position_with_turn_context": int(
            (low_confidence_high_position & turn_context).sum()
        ),
        "low_confidence_high_position_with_rsi_move": int(
            (low_confidence_high_position & rsi_move).sum()
        ),
        "low_confidence_high_position_with_turn_context_and_rsi_move": int(
            (low_confidence_high_position & turn_context & rsi_move).sum()
        ),
        "low_confidence_high_position_with_short_run_context": int(
            (low_confidence_high_position & short_run_context).sum()
        ),
        "low_confidence_high_position_transition_risk_like": int(transition_risk.sum()),
        "low_confidence_high_position_consolidation_like": int(consolidation_like.sum()),
    }
    candidate_read_counts = {
        "low_confidence_high_position_transition_risk_neutral": int(transition_risk.sum()),
        "low_confidence_high_position_turn_risk_neutral": int(
            (low_confidence_high_position & turn_context).sum()
        ),
        "low_confidence_high_position_momentum_shift_neutral": int(
            (low_confidence_high_position & rsi_move).sum()
        ),
        "low_confidence_high_position_consolidation_neutral": int(consolidation_like.sum()),
    }
    dominant_read = max(
        candidate_read_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    detail_group = group.loc[low_confidence_high_position]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "low_confidence_high_position_count": low_confidence_high_position_count,
        "market_env_confidence_mean_within_low_confidence_high_position": _mean_if_present(
            detail_group,
            "market_env_confidence",
        ),
        "rsi_5d_change_mean_within_low_confidence_high_position": _mean_if_present(
            detail_group,
            "rsi_5d_change",
        ),
        "drawdown_from_60d_high_mean_within_low_confidence_high_position": _mean_if_present(
            detail_group,
            "drawdown_from_60d_high",
        ),
        "breakdown_counts": breakdown_counts,
        "breakdown_rates_within_low_confidence_high_position": {
            key: float(value / low_confidence_high_position_count)
            for key, value in breakdown_counts.items()
        },
        "candidate_read_counts": candidate_read_counts,
        "candidate_read_rates_within_low_confidence_high_position": {
            key: float(value / low_confidence_high_position_count)
            for key, value in candidate_read_counts.items()
        },
        "dominant_low_confidence_high_position_read": dominant_read,
        "business_question": "低置信高位 medium neutral 更像高位盘整，还是变盘前震荡。",
        "human_read": (
            "低置信高位子画像：若 transition_risk_like 高，更像变盘前震荡；"
            "若 consolidation_like 高，才更像高位盘整。"
        ),
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_confidence_neutral_boundary_detail(
    *,
    group: pd.DataFrame,
    volatility_state: pd.Series,
    low_confidence: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
) -> dict[str, Any]:
    sample_count = int(len(group))
    low_confidence_count = int(low_confidence.sum())
    if low_confidence_count <= 0:
        return {
            "status": "not_enough_low_confidence_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": sample_count,
            "low_confidence_count": 0,
            "breakdown_counts": {},
            "breakdown_rates_within_low_confidence": {},
            "dominant_low_confidence_subreason": None,
            "must_not_read_as": [
                "formal_label_mapping_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }
    medium_volatility = volatility_state.eq("medium")
    low_volatility = volatility_state.eq("low")
    isolated_low_confidence = low_confidence & ~medium_volatility & ~turn_context & ~short_run_context
    breakdown_counts = {
        "low_confidence_with_medium_volatility": int((low_confidence & medium_volatility).sum()),
        "low_confidence_with_low_volatility_state": int((low_confidence & low_volatility).sum()),
        "low_confidence_with_turn_context": int((low_confidence & turn_context).sum()),
        "low_confidence_with_short_run_context": int((low_confidence & short_run_context).sum()),
        "low_confidence_with_medium_volatility_and_turn_context": int(
            (low_confidence & medium_volatility & turn_context).sum()
        ),
        "isolated_low_confidence_without_medium_turn_or_short_run": int(isolated_low_confidence.sum()),
    }
    dominant_low_confidence_subreason = max(
        breakdown_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    confidence = (
        pd.to_numeric(group.loc[low_confidence, "market_env_confidence"], errors="coerce").dropna()
        if "market_env_confidence" in group.columns
        else pd.Series(dtype=float)
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "low_confidence_count": low_confidence_count,
        "market_env_confidence_mean_within_low_confidence": (
            float(confidence.mean()) if not confidence.empty else None
        ),
        "market_env_confidence_median_within_low_confidence": (
            float(confidence.median()) if not confidence.empty else None
        ),
        "breakdown_counts": breakdown_counts,
        "breakdown_rates_within_low_confidence": {
            key: float(value / low_confidence_count) for key, value in breakdown_counts.items()
        },
        "dominant_low_confidence_subreason": dominant_low_confidence_subreason,
        "human_read": "低置信样本内部拆解：看它是不是主要叠加 medium 波动、转折上下文或短状态段。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _merge_neutral_boundary_fact_classifications(
    pair_rows: list[dict[str, Any]],
    *,
    total_count: int,
) -> dict[str, Any] | None:
    merged_counts: dict[str, int] = {}
    merged_low_confidence_detail_counts: dict[str, int] = {}
    merged_medium_volatility_detail_counts: dict[str, int] = {}
    merged_high_position_medium_detail_counts: dict[str, int] = {}
    merged_high_position_medium_expression_counts: dict[str, int] = {}
    merged_low_confidence_high_position_counts: dict[str, int] = {}
    merged_low_confidence_high_position_read_counts: dict[str, int] = {}
    low_confidence_detail_count = 0
    medium_volatility_detail_count = 0
    high_position_medium_detail_count = 0
    low_confidence_high_position_detail_count = 0
    weighted_confidence_sum = 0.0
    weighted_confidence_weight = 0
    weighted_medium_confidence_sum = 0.0
    weighted_medium_confidence_weight = 0
    weighted_high_position_confidence_sum = 0.0
    weighted_high_position_confidence_weight = 0
    for row in pair_rows:
        classification = row.get("neutral_boundary_fact_classification")
        if not isinstance(classification, dict):
            continue
        counts = classification.get("classification_counts")
        if not isinstance(counts, dict):
            continue
        for key, value in counts.items():
            merged_counts[str(key)] = int(merged_counts.get(str(key), 0) + int(value or 0))
        detail = classification.get("low_confidence_detail")
        if not isinstance(detail, dict):
            continue
        low_confidence_detail_count += int(detail.get("low_confidence_count") or 0)
        detail_counts = detail.get("breakdown_counts") if isinstance(detail.get("breakdown_counts"), dict) else {}
        for key, value in detail_counts.items():
            merged_low_confidence_detail_counts[str(key)] = int(
                merged_low_confidence_detail_counts.get(str(key), 0) + int(value or 0)
            )
        mean_confidence = _safe_float(detail.get("market_env_confidence_mean_within_low_confidence"))
        detail_weight = int(detail.get("low_confidence_count") or 0)
        if mean_confidence is not None and detail_weight > 0:
            weighted_confidence_sum += float(mean_confidence) * detail_weight
            weighted_confidence_weight += detail_weight
        medium_detail = classification.get("medium_volatility_detail")
        if not isinstance(medium_detail, dict):
            continue
        medium_volatility_detail_count += int(medium_detail.get("medium_volatility_count") or 0)
        medium_counts = (
            medium_detail.get("breakdown_counts")
            if isinstance(medium_detail.get("breakdown_counts"), dict)
            else {}
        )
        for key, value in medium_counts.items():
            merged_medium_volatility_detail_counts[str(key)] = int(
                merged_medium_volatility_detail_counts.get(str(key), 0) + int(value or 0)
            )
        medium_mean_confidence = _safe_float(
            medium_detail.get("market_env_confidence_mean_within_medium_volatility")
        )
        medium_detail_weight = int(medium_detail.get("medium_volatility_count") or 0)
        if medium_mean_confidence is not None and medium_detail_weight > 0:
            weighted_medium_confidence_sum += float(medium_mean_confidence) * medium_detail_weight
            weighted_medium_confidence_weight += medium_detail_weight
        high_position_detail = medium_detail.get("high_position_medium_neutral_detail")
        if not isinstance(high_position_detail, dict):
            continue
        high_position_medium_detail_count += int(high_position_detail.get("high_position_medium_count") or 0)
        low_confidence_high_position_detail = high_position_detail.get(
            "low_confidence_high_position_detail"
        )
        high_position_counts = (
            high_position_detail.get("breakdown_counts")
            if isinstance(high_position_detail.get("breakdown_counts"), dict)
            else {}
        )
        for key, value in high_position_counts.items():
            merged_high_position_medium_detail_counts[str(key)] = int(
                merged_high_position_medium_detail_counts.get(str(key), 0) + int(value or 0)
            )
        expression_counts = (
            high_position_detail.get("candidate_expression_counts")
            if isinstance(high_position_detail.get("candidate_expression_counts"), dict)
            else {}
        )
        for key, value in expression_counts.items():
            merged_high_position_medium_expression_counts[str(key)] = int(
                merged_high_position_medium_expression_counts.get(str(key), 0) + int(value or 0)
            )
        high_position_mean_confidence = _safe_float(
            high_position_detail.get("market_env_confidence_mean_within_high_position_medium")
        )
        high_position_weight = int(high_position_detail.get("high_position_medium_count") or 0)
        if high_position_mean_confidence is not None and high_position_weight > 0:
            weighted_high_position_confidence_sum += float(high_position_mean_confidence) * high_position_weight
            weighted_high_position_confidence_weight += high_position_weight
        if isinstance(low_confidence_high_position_detail, dict):
            low_confidence_high_position_detail_count += int(
                low_confidence_high_position_detail.get("low_confidence_high_position_count") or 0
            )
            low_confidence_counts = (
                low_confidence_high_position_detail.get("breakdown_counts")
                if isinstance(low_confidence_high_position_detail.get("breakdown_counts"), dict)
                else {}
            )
            low_confidence_read_counts = (
                low_confidence_high_position_detail.get("candidate_read_counts")
                if isinstance(low_confidence_high_position_detail.get("candidate_read_counts"), dict)
                else {}
            )
            for key, value in low_confidence_counts.items():
                merged_low_confidence_high_position_counts[str(key)] = int(
                    merged_low_confidence_high_position_counts.get(str(key), 0) + int(value or 0)
                )
            for key, value in low_confidence_read_counts.items():
                merged_low_confidence_high_position_read_counts[str(key)] = int(
                    merged_low_confidence_high_position_read_counts.get(str(key), 0) + int(value or 0)
                )
    if not merged_counts:
        return None
    denominator = int(total_count)
    dominant_boundary_type = max(
        merged_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    candidate_read_by_type = {
        "medium_volatility_neutral_boundary": "low_confidence_neutral_boundary_or_medium_volatility_neutral_boundary",
        "low_confidence_neutral_boundary": "low_confidence_neutral_boundary",
        "turn_context_neutral_boundary": "turn_risk_neutral_boundary",
        "short_run_neutral_boundary": "short_run_neutral_boundary",
        "calm_neutral_low_volatility_like": "calm_neutral_low_volatility_like",
    }
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": denominator,
        "classification_mode": "multi_label_not_exclusive",
        "classification_counts": dict(
            sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "classification_rates": {
            key: (float(value / denominator) if denominator > 0 else None)
            for key, value in sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        },
        "low_confidence_detail": _merge_low_confidence_neutral_boundary_detail(
            merged_low_confidence_detail_counts,
            low_confidence_count=low_confidence_detail_count,
            weighted_confidence_sum=weighted_confidence_sum,
            weighted_confidence_weight=weighted_confidence_weight,
            sample_count=denominator,
        ),
        "medium_volatility_detail": _merge_medium_volatility_neutral_boundary_detail(
            merged_medium_volatility_detail_counts,
            medium_volatility_count=medium_volatility_detail_count,
            weighted_medium_confidence_sum=weighted_medium_confidence_sum,
            weighted_medium_confidence_weight=weighted_medium_confidence_weight,
            high_position_medium_detail=_merge_high_position_medium_neutral_detail(
                merged_high_position_medium_detail_counts,
                merged_expression_counts=merged_high_position_medium_expression_counts,
                low_confidence_high_position_detail=_merge_low_confidence_high_position_detail(
                    merged_low_confidence_high_position_counts,
                    merged_read_counts=merged_low_confidence_high_position_read_counts,
                    low_confidence_high_position_count=low_confidence_high_position_detail_count,
                    sample_count=denominator,
                ),
                high_position_medium_count=high_position_medium_detail_count,
                weighted_high_position_confidence_sum=weighted_high_position_confidence_sum,
                weighted_high_position_confidence_weight=weighted_high_position_confidence_weight,
                sample_count=denominator,
            ),
            sample_count=denominator,
        ),
        "dominant_boundary_type": dominant_boundary_type,
        "candidate_read": candidate_read_by_type.get(dominant_boundary_type),
        "human_read": "跨指数汇总 low_volatility -> neutral 的只读边界分类，用于决定下一轮先修哪类事实表达。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _merge_medium_volatility_neutral_boundary_detail(
    merged_counts: dict[str, int],
    *,
    medium_volatility_count: int,
    weighted_medium_confidence_sum: float,
    weighted_medium_confidence_weight: int,
    high_position_medium_detail: dict[str, Any] | None,
    sample_count: int,
) -> dict[str, Any] | None:
    if not merged_counts and medium_volatility_count <= 0:
        return None
    dominant_medium_volatility_subreason = (
        max(merged_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
        if merged_counts
        else None
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(sample_count),
        "medium_volatility_count": int(medium_volatility_count),
        "market_env_confidence_mean_within_medium_volatility": (
            float(weighted_medium_confidence_sum / weighted_medium_confidence_weight)
            if weighted_medium_confidence_weight > 0
            else None
        ),
        "high_position_medium_neutral_detail": high_position_medium_detail,
        "breakdown_counts": dict(
            sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "breakdown_rates_within_medium_volatility": {
            key: (float(value / medium_volatility_count) if medium_volatility_count > 0 else None)
            for key, value in sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        },
        "dominant_medium_volatility_subreason": dominant_medium_volatility_subreason,
        "human_read": "跨指数 medium 波动子画像：判断 medium 波动主要和低置信、转折上下文、60日位置或 RSI 变化哪个叠加。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _merge_high_position_medium_neutral_detail(
    merged_counts: dict[str, int],
    *,
    merged_expression_counts: dict[str, int],
    low_confidence_high_position_detail: dict[str, Any] | None,
    high_position_medium_count: int,
    weighted_high_position_confidence_sum: float,
    weighted_high_position_confidence_weight: int,
    sample_count: int,
) -> dict[str, Any] | None:
    if not merged_counts and high_position_medium_count <= 0:
        return None
    dominant_high_position_read = (
        max(merged_expression_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
        if merged_expression_counts
        else None
    )
    sorted_counts = dict(sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0])))
    sorted_expression_counts = dict(
        sorted(merged_expression_counts.items(), key=lambda item: (-int(item[1]), item[0]))
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(sample_count),
        "high_position_medium_count": int(high_position_medium_count),
        "market_env_confidence_mean_within_high_position_medium": (
            float(weighted_high_position_confidence_sum / weighted_high_position_confidence_weight)
            if weighted_high_position_confidence_weight > 0
            else None
        ),
        "breakdown_counts": sorted_counts,
        "breakdown_rates_within_high_position_medium": {
            key: (float(value / high_position_medium_count) if high_position_medium_count > 0 else None)
            for key, value in sorted_counts.items()
        },
        "candidate_expression_counts": sorted_expression_counts,
        "candidate_expression_rates_within_high_position_medium": {
            key: (float(value / high_position_medium_count) if high_position_medium_count > 0 else None)
            for key, value in sorted_expression_counts.items()
        },
        "low_confidence_high_position_detail": low_confidence_high_position_detail,
        "dominant_high_position_read": dominant_high_position_read,
        "human_read": "跨指数高位 medium neutral 子画像：判断高位附近样本主要叠加低置信、RSI 变化还是转折风险。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _merge_low_confidence_high_position_detail(
    merged_counts: dict[str, int],
    *,
    merged_read_counts: dict[str, int],
    low_confidence_high_position_count: int,
    sample_count: int,
) -> dict[str, Any] | None:
    if not merged_counts and low_confidence_high_position_count <= 0:
        return None
    sorted_counts = dict(sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0])))
    sorted_read_counts = dict(
        sorted(merged_read_counts.items(), key=lambda item: (-int(item[1]), item[0]))
    )
    dominant_read = (
        max(sorted_read_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
        if sorted_read_counts
        else None
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(sample_count),
        "low_confidence_high_position_count": int(low_confidence_high_position_count),
        "breakdown_counts": sorted_counts,
        "breakdown_rates_within_low_confidence_high_position": {
            key: (
                float(value / low_confidence_high_position_count)
                if low_confidence_high_position_count > 0
                else None
            )
            for key, value in sorted_counts.items()
        },
        "candidate_read_counts": sorted_read_counts,
        "candidate_read_rates_within_low_confidence_high_position": {
            key: (
                float(value / low_confidence_high_position_count)
                if low_confidence_high_position_count > 0
                else None
            )
            for key, value in sorted_read_counts.items()
        },
        "dominant_low_confidence_high_position_read": dominant_read,
        "human_read": "跨指数低置信高位子画像：transition_risk_like 高则偏变盘前震荡，consolidation_like 高才偏高位盘整。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _merge_low_confidence_neutral_boundary_detail(
    merged_counts: dict[str, int],
    *,
    low_confidence_count: int,
    weighted_confidence_sum: float,
    weighted_confidence_weight: int,
    sample_count: int,
) -> dict[str, Any] | None:
    if not merged_counts and low_confidence_count <= 0:
        return None
    dominant_low_confidence_subreason = (
        max(merged_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
        if merged_counts
        else None
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(sample_count),
        "low_confidence_count": int(low_confidence_count),
        "market_env_confidence_mean_within_low_confidence": (
            float(weighted_confidence_sum / weighted_confidence_weight)
            if weighted_confidence_weight > 0
            else None
        ),
        "breakdown_counts": dict(
            sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "breakdown_rates_within_low_confidence": {
            key: (float(value / low_confidence_count) if low_confidence_count > 0 else None)
            for key, value in sorted(merged_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        },
        "dominant_low_confidence_subreason": dominant_low_confidence_subreason,
        "human_read": "跨指数低置信子画像：判断低置信主要和 medium 波动、转折上下文、短状态段哪个叠加。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _axis_driver_row_by_axis(axis_driver: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = axis_driver.get("driver_priorities") if isinstance(axis_driver.get("driver_priorities"), list) else []
    return {
        str(row.get("axis") or ""): row
        for row in rows
        if isinstance(row, dict) and str(row.get("axis") or "")
    }


def _build_multi_window_axis_driver_summary(windows: list[dict[str, Any]]) -> dict[str, Any]:
    top_axis_counts: dict[str, int] = {}
    axis_rates: dict[str, list[float]] = {}
    axis_high_or_severe_counts: dict[str, int] = {}
    window_top_drivers: list[dict[str, Any]] = []
    mismatch_pair_counts: dict[tuple[str, str], int] = {}
    mismatch_pair_windows: dict[tuple[str, str], set[int]] = {}
    mismatch_window_rows: list[dict[str, Any]] = []
    for window in windows:
        axis_driver = (
            window.get("axis_driver_breakdown")
            if isinstance(window.get("axis_driver_breakdown"), dict)
            else {}
        )
        top_axis = str(axis_driver.get("top_driver_axis") or "")
        if top_axis:
            top_axis_counts[top_axis] = int(top_axis_counts.get(top_axis, 0) + 1)
        lookback = int(window.get("lookback_trade_days") or 0)
        window_top_drivers.append(
            {
                "lookback_trade_days": lookback,
                "top_driver_axis": top_axis,
                "top_driver_rate": _safe_float(
                    _axis_driver_row_by_axis(axis_driver).get(top_axis, {}).get("rate")
                ),
                "top_driver_severity": str(
                    _axis_driver_row_by_axis(axis_driver).get(top_axis, {}).get("severity") or ""
                ),
            }
        )
        for axis, row in _axis_driver_row_by_axis(axis_driver).items():
            rate = _safe_float(row.get("rate"))
            if rate is not None:
                axis_rates.setdefault(axis, []).append(float(rate))
            if str(row.get("severity") or "") in {"high", "severe"}:
                axis_high_or_severe_counts[axis] = int(axis_high_or_severe_counts.get(axis, 0) + 1)
        mismatches = (
            axis_driver.get("semantic_mismatch_breakdown")
            if isinstance(axis_driver.get("semantic_mismatch_breakdown"), list)
            else []
        )
        mismatch_window_rows.append(
            {
                "lookback_trade_days": lookback,
                "semantic_mismatch_rate": window.get("semantic_proxy_mismatch_rate"),
                "top_mismatches": mismatches,
            }
        )
        for mismatch in mismatches:
            if not isinstance(mismatch, dict):
                continue
            key = (str(mismatch.get("predicted") or ""), str(mismatch.get("proxy") or ""))
            mismatch_pair_counts[key] = int(mismatch_pair_counts.get(key, 0) + int(mismatch.get("count") or 0))
            mismatch_pair_windows.setdefault(key, set()).add(lookback)

    axis_mean_rates = {
        axis: float(np.mean(values))
        for axis, values in sorted(axis_rates.items())
        if values
    }
    persistent_axes = [
        {
            "axis": axis,
            "high_or_severe_window_count": int(count),
            "window_count": int(len(windows)),
            "mean_rate": axis_mean_rates.get(axis),
        }
        for axis, count in sorted(
            axis_high_or_severe_counts.items(),
            key=lambda item: (-int(item[1]), -float(axis_mean_rates.get(item[0]) or 0.0), str(item[0])),
        )
    ]
    mismatch_rows = [
        {
            "predicted": predicted,
            "proxy": proxy,
            "count": int(count),
        }
        for (predicted, proxy), count in sorted(
            mismatch_pair_counts.items(),
            key=lambda item: (-int(item[1]), item[0][0], item[0][1]),
        )[:8]
    ]
    mismatch_pair_summary = [
        {
            "predicted": predicted,
            "proxy": proxy,
            "total_count": int(count),
            "window_count": int(len(mismatch_pair_windows.get((predicted, proxy), set()))),
            "lookback_trade_days": sorted(int(value) for value in mismatch_pair_windows.get((predicted, proxy), set())),
        }
        for (predicted, proxy), count in sorted(
            mismatch_pair_counts.items(),
            key=lambda item: (
                -len(mismatch_pair_windows.get(item[0], set())),
                -int(item[1]),
                item[0][0],
                item[0][1],
            ),
        )[:8]
    ]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "window_count": int(len(windows)),
        "top_driver_axis_counts": top_axis_counts,
        "axis_mean_rates": axis_mean_rates,
        "persistent_high_or_severe_axes": persistent_axes,
        "window_top_drivers": window_top_drivers,
        "semantic_mismatch_breakdown_by_window": mismatch_rows,
        "semantic_mismatch_window_rows": mismatch_window_rows,
        "semantic_mismatch_pair_summary": mismatch_pair_summary,
        "human_read": "跨 60/120/252 日窗口看主因是否稳定，避免只拿单一窗口下结论。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_multi_index_axis_consensus_review(by_index_symbol: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    axis_index_counts: dict[str, int] = {}
    axis_window_counts: dict[str, int] = {}
    mismatch_pair_counts: dict[tuple[str, str], int] = {}
    mismatch_pair_index_symbols: dict[tuple[str, str], set[str]] = {}
    mismatch_pair_window_counts: dict[tuple[str, str], int] = {}
    mismatch_fact_profile_rows: list[dict[str, Any]] = []
    for symbol, payload in by_index_symbol.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        state_axis = (
            payload.get("market_state_axis_review")
            if isinstance(payload.get("market_state_axis_review"), dict)
            else {}
        )
        window_summary = (
            (state_axis.get("historical_window_stability") or {}).get("multi_window_axis_driver_summary")
            if isinstance(state_axis.get("historical_window_stability"), dict)
            else {}
        )
        if not isinstance(window_summary, dict):
            continue
        top_counts = (
            window_summary.get("top_driver_axis_counts")
            if isinstance(window_summary.get("top_driver_axis_counts"), dict)
            else {}
        )
        dominant_axis = ""
        if top_counts:
            dominant_axis = max(
                top_counts.items(),
                key=lambda item: (int(item[1] or 0), str(item[0])),
            )[0]
        if dominant_axis:
            axis_index_counts[dominant_axis] = int(axis_index_counts.get(dominant_axis, 0) + 1)
        for axis, count in top_counts.items():
            axis_window_counts[str(axis)] = int(axis_window_counts.get(str(axis), 0) + int(count or 0))
        mismatch_pairs = (
            window_summary.get("semantic_mismatch_pair_summary")
            if isinstance(window_summary.get("semantic_mismatch_pair_summary"), list)
            else []
        )
        for pair in mismatch_pairs:
            if not isinstance(pair, dict):
                continue
            key = (str(pair.get("predicted") or ""), str(pair.get("proxy") or ""))
            mismatch_pair_counts[key] = int(mismatch_pair_counts.get(key, 0) + int(pair.get("total_count") or 0))
            mismatch_pair_window_counts[key] = int(
                mismatch_pair_window_counts.get(key, 0) + int(pair.get("window_count") or 0)
            )
            mismatch_pair_index_symbols.setdefault(key, set()).add(str(symbol))
        fact_profile = (
            (state_axis.get("historical_window_stability") or {}).get("semantic_mismatch_fact_profile")
            if isinstance(state_axis.get("historical_window_stability"), dict)
            else {}
        )
        fact_pairs = fact_profile.get("pairs") if isinstance(fact_profile.get("pairs"), list) else []
        for pair in fact_pairs:
            if not isinstance(pair, dict):
                continue
            mismatch_fact_profile_rows.append(
                {
                    "index_symbol": str(symbol),
                    **pair,
                }
            )
        rows.append(
            {
                "index_symbol": str(symbol),
                "dominant_axis": dominant_axis,
                "top_driver_axis_counts": top_counts,
                "persistent_high_or_severe_axes": window_summary.get("persistent_high_or_severe_axes"),
                "top_semantic_mismatch_pairs": mismatch_pairs[:5],
                "top_semantic_mismatch_fact_profile": fact_pairs[:5],
            }
        )

    consensus_axis = ""
    if axis_index_counts:
        consensus_axis = max(
            axis_index_counts.items(),
            key=lambda item: (int(item[1] or 0), int(axis_window_counts.get(item[0], 0)), str(item[0])),
        )[0]
    semantic_mismatch_pair_consensus = [
        {
            "predicted": predicted,
            "proxy": proxy,
            "total_count": int(mismatch_pair_counts.get((predicted, proxy), 0)),
            "index_count": int(len(mismatch_pair_index_symbols.get((predicted, proxy), set()))),
            "index_symbols": sorted(mismatch_pair_index_symbols.get((predicted, proxy), set())),
            "window_count_sum": int(mismatch_pair_window_counts.get((predicted, proxy), 0)),
        }
        for (predicted, proxy), _count in sorted(
            mismatch_pair_counts.items(),
            key=lambda item: (
                -len(mismatch_pair_index_symbols.get(item[0], set())),
                -int(mismatch_pair_window_counts.get(item[0], 0)),
                -int(item[1]),
                item[0][0],
                item[0][1],
            ),
        )[:10]
    ]
    fact_profile_by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in mismatch_fact_profile_rows:
        key = (str(row.get("predicted") or ""), str(row.get("proxy") or ""))
        if key[0] and key[1]:
            fact_profile_by_pair.setdefault(key, []).append(row)

    fact_profile_pair_summary: list[dict[str, Any]] = []
    weighted_metric_keys = (
        "market_trend_strength_mean",
        "market_env_confidence_mean",
        "low_confidence_rate",
        "drawdown_from_60d_high_mean",
        "rally_from_60d_low_mean",
        "turn_context_guard_rate",
        "short_run_context_rate",
    )
    for (predicted, proxy), pair_rows in fact_profile_by_pair.items():
        total_count = int(sum(int(row.get("sample_count") or 0) for row in pair_rows))
        merged_distribution: dict[str, int] = {}
        for row in pair_rows:
            distribution = (
                row.get("market_volatility_state_distribution")
                if isinstance(row.get("market_volatility_state_distribution"), dict)
                else {}
            )
            for state, count in distribution.items():
                merged_distribution[str(state)] = int(
                    merged_distribution.get(str(state), 0) + int(count or 0)
                )
        summary_row: dict[str, Any] = {
            "predicted": predicted,
            "proxy": proxy,
            "sample_count": total_count,
            "index_count": int(len({str(row.get("index_symbol") or "") for row in pair_rows})),
            "index_symbols": sorted({str(row.get("index_symbol") or "") for row in pair_rows}),
            "market_volatility_state_distribution": dict(
                sorted(merged_distribution.items(), key=lambda item: (-int(item[1]), item[0]))
            ),
            "human_read": (
                f"跨指数汇总：MarketEnv 把 `{proxy}` 事实画像说成 `{predicted}`；"
                "用于判断下一步优先修哪类只读边界表达。"
            ),
        }
        for metric in weighted_metric_keys:
            numerator = 0.0
            denominator = 0
            for row in pair_rows:
                value = _safe_float(row.get(metric))
                weight = int(row.get("sample_count") or 0)
                if value is None or weight <= 0:
                    continue
                numerator += float(value) * weight
                denominator += weight
            summary_row[metric] = float(numerator / denominator) if denominator else None
        summary_row["neutral_boundary_fact_classification"] = _merge_neutral_boundary_fact_classifications(
            pair_rows,
            total_count=total_count,
        )
        fact_profile_pair_summary.append(summary_row)
    fact_profile_pair_summary = sorted(
        fact_profile_pair_summary,
        key=lambda item: (
            -int(item.get("index_count") or 0),
            -int(item.get("sample_count") or 0),
            str(item.get("predicted") or ""),
            str(item.get("proxy") or ""),
        ),
    )[:12]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "index_count": int(len(rows)),
        "consensus_top_driver_axis": consensus_axis,
        "dominant_axis_index_counts": axis_index_counts,
        "top_driver_axis_window_counts": axis_window_counts,
        "semantic_mismatch_pair_consensus": semantic_mismatch_pair_consensus,
        "semantic_mismatch_fact_profile": {
            "status": "candidate_observing",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "pair_summary": fact_profile_pair_summary,
            "pairs": sorted(
                mismatch_fact_profile_rows,
                key=lambda item: (-int(item.get("sample_count") or 0), str(item.get("index_symbol") or "")),
            )[:20],
            "human_read": "跨指数保留高频错配画像明细，便于看同一错配在不同指数上是否有类似事实特征。",
            "must_not_read_as": [
                "formal_label_mapping_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "by_index": rows,
        "human_read": "跨指数看主因是否一致；只用于定位 MarketEnv 准确性短板，不用于交易裁决。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _mean_if_present(frame: pd.DataFrame, column: str) -> float | None:
    if column not in frame.columns:
        return None
    values = pd.to_numeric(frame[column], errors="coerce").dropna()
    return float(values.mean()) if not values.empty else None


def _median_if_present(frame: pd.DataFrame, column: str) -> float | None:
    if column not in frame.columns:
        return None
    values = pd.to_numeric(frame[column], errors="coerce").dropna()
    return float(values.median()) if not values.empty else None


def _numeric_profile_delta(
    *,
    left: dict[str, Any] | None,
    right: dict[str, Any] | None,
    keys: tuple[str, ...],
) -> dict[str, Any]:
    if not isinstance(left, dict) or not isinstance(right, dict):
        return {}
    out: dict[str, Any] = {}
    for key in keys:
        left_value = _safe_float(left.get(key))
        right_value = _safe_float(right.get(key))
        out[key] = {
            "left": left_value,
            "right": right_value,
            "delta_left_minus_right": (
                float(left_value - right_value) if left_value is not None and right_value is not None else None
            ),
        }
    return out


def _build_low_volatility_mapping_review(
    *,
    merged: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
) -> dict[str, Any]:
    low_vol = merged.loc[predicted == "low_volatility"].copy()
    total_low_vol = int(len(low_vol))
    if total_low_vol <= 0:
        return {
            "status": "not_enough_low_volatility_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": 0,
            "absorbed_non_low_volatility_count": 0,
            "absorbed_non_low_volatility_rate": None,
            "dominant_absorbed_proxy": None,
            "by_semantic_proxy": [],
            "low_volatility_vs_neutral_boundary_review": {
                "status": "not_enough_low_volatility_samples",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "business_question": "当前 low_volatility 大量吸收 neutral 时，二者边界是否应先作为只读表达候选复核。",
                "neutral_absorption_profile": None,
                "true_low_volatility_profile": None,
                "neutral_vs_true_low_volatility_delta": {},
                "candidate_expression_options": [
                    {
                        "candidate_expression": "calm_neutral",
                        "human_read": "样本不足时只保留候选名称，不得推导正式标签。",
                        "source_hint": "not_enough_low_volatility_samples",
                    },
                    {
                        "candidate_expression": "low_volatility_trend_up",
                        "human_read": "样本不足时只保留候选名称，不得推导正式标签。",
                        "source_hint": "not_enough_low_volatility_samples",
                    },
                    {
                        "candidate_expression": "low_volatility_trend_down",
                        "human_read": "样本不足时只保留候选名称，不得推导正式标签。",
                        "source_hint": "not_enough_low_volatility_samples",
                    },
                    {
                        "candidate_expression": "low_volatility_range",
                        "human_read": "样本不足时只保留候选名称，不得推导正式标签。",
                        "source_hint": "not_enough_low_volatility_samples",
                    },
                ],
                "candidate_verdict": "样本不足，不能判断低波 vs 中性震荡边界，也不能修改正式标签映射。",
                "must_not_read_as": [
                    "formal_label_mapping_change",
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            },
            "candidate_interpretation": (
                "当前样本没有 predicted low_volatility，无法复核低波吸收；"
                "这不能直接作为正式标签规则，也不代表正式标签映射已可变更。"
            ),
            "next_action": "等待或扩大样本后再复核 low_volatility 标签映射。",
            "must_not_read_as": [
                "formal_label_mapping_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    proxy_low_vol = proxy.loc[low_vol.index]
    rows: list[dict[str, Any]] = []
    for proxy_label, group in low_vol.groupby(proxy_low_vol, dropna=False):
        proxy_key = str(proxy_label)
        sample_count = int(len(group))
        rows.append(
            {
                "proxy_environment": proxy_key,
                "sample_count": sample_count,
                "share_within_predicted_low_volatility": float(sample_count / total_low_vol),
                "market_trend_direction_distribution": _distribution(
                    group["market_trend_direction"] if "market_trend_direction" in group.columns else pd.Series(dtype=object)
                ),
                "market_volatility_state_distribution": _distribution(
                    group["market_volatility_state"] if "market_volatility_state" in group.columns else pd.Series(dtype=object)
                ),
                "market_trend_strength_mean": _mean_if_present(group, "market_trend_strength"),
                "market_env_confidence_mean": _mean_if_present(group, "market_env_confidence"),
                "drawdown_from_60d_high_mean": _mean_if_present(group, "drawdown_from_60d_high"),
                "rally_from_60d_low_mean": _mean_if_present(group, "rally_from_60d_low"),
                "rsi_5d_change_mean": _mean_if_present(group, "rsi_5d_change"),
            }
        )
    rows = sorted(rows, key=lambda item: int(item.get("sample_count") or 0), reverse=True)
    absorbed = [item for item in rows if str(item.get("proxy_environment") or "") != "low_volatility"]
    absorbed_count = int(sum(int(item.get("sample_count") or 0) for item in absorbed))
    row_by_proxy = {str(item.get("proxy_environment") or ""): item for item in rows}
    neutral_row = row_by_proxy.get("neutral")
    low_volatility_row = row_by_proxy.get("low_volatility")
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "low_volatility 是否是过宽表达桶，吸收了趋势、高波或中性市场状态。",
        "sample_count": total_low_vol,
        "absorbed_non_low_volatility_count": absorbed_count,
        "absorbed_non_low_volatility_rate": float(absorbed_count / total_low_vol),
        "dominant_absorbed_proxy": absorbed[0] if absorbed else None,
        "by_semantic_proxy": rows,
        "low_volatility_vs_neutral_boundary_review": {
            "status": "candidate_observing" if neutral_row else "neutral_absorption_not_dominant",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "business_question": "当前 low_volatility 大量吸收 neutral 时，二者边界是否应先作为只读表达候选复核。",
            "neutral_absorption_profile": neutral_row,
            "true_low_volatility_profile": low_volatility_row,
            "neutral_vs_true_low_volatility_delta": _numeric_profile_delta(
                left=neutral_row,
                right=low_volatility_row,
                keys=(
                    "market_trend_strength_mean",
                    "market_env_confidence_mean",
                    "drawdown_from_60d_high_mean",
                    "rally_from_60d_low_mean",
                    "rsi_5d_change_mean",
                ),
            ),
            "candidate_expression_options": [
                {
                    "candidate_expression": "calm_neutral",
                    "human_read": "低波桶里方向不强、趋势不连续的中性震荡，只能先作为解释字段观察。",
                    "source_hint": "predicted_low_volatility_with_neutral_semantic_proxy",
                },
                {
                    "candidate_expression": "low_volatility_trend_up",
                    "human_read": "低波桶里仍有上行趋势结构的样本，优先看趋势方向、60日高位距离和RSI变化。",
                    "source_hint": "predicted_low_volatility_with_trend_up_semantic_proxy",
                },
                {
                    "candidate_expression": "low_volatility_trend_down",
                    "human_read": "低波桶里仍有下行趋势结构的样本，优先看趋势方向、60日回撤和反弹力度。",
                    "source_hint": "predicted_low_volatility_with_trend_down_semantic_proxy",
                },
                {
                    "candidate_expression": "low_volatility_range",
                    "human_read": "真正低波但方向未分明的窄幅震荡，可继续和 calm_neutral 做只读边界对照。",
                    "source_hint": "predicted_low_volatility_with_low_volatility_semantic_proxy",
                },
            ],
            "candidate_verdict": (
                "当前只支持把 low_volatility 拆成更清晰的只读候选表达；"
                "不支持直接修改正式标签映射。若后续候选能提升语义一致率、降低低波吸收错配、减少短状态段，"
                "仍需先进入 bounded_responsibility_transfer 评审。"
            ),
            "must_not_read_as": [
                "formal_label_mapping_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "candidate_interpretation": (
            "`low_volatility_proxy_remap_readonly` 只能证明当前标签桶过宽；"
            "因为它使用语义代理做诊断重映射，不能直接作为正式标签规则。"
        ),
        "next_action": (
            "若吸收主要来自 trend_up/trend_down，应优先补趋势持续/MA结构字段；"
            "若吸收主要来自 high_volatility，应优先复核波动分位或阈值映射。"
        ),
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _summarize_future_by_label(
    frame: pd.DataFrame,
    labels: pd.Series,
    horizons: tuple[int, ...],
) -> dict[str, Any]:
    labeled = frame.copy()
    labeled["candidate_environment"] = labels.reindex(frame.index).astype("object")
    out: dict[str, Any] = {}
    for env, group in labeled.groupby("candidate_environment", dropna=False):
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


def _summarize_label_candidate(
    *,
    candidate_id: str,
    label_source: str,
    labels: pd.Series,
    proxy: pd.Series,
    frame: pd.DataFrame,
    horizons: tuple[int, ...],
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    normalized = labels.map(_normalize_candidate_semantic_label)
    semantic_rate = float((normalized == proxy).mean()) if len(frame) else None
    run_summary = _summarize_run_lengths(normalized)
    low_vol_mask = normalized == "low_volatility"
    low_vol_count = int(low_vol_mask.sum())
    candidate_frame = frame.copy()
    candidate_frame["market_environment"] = normalized.reindex(frame.index).astype("object")
    predicted_turn_dates = _detect_candidate_label_turn_dates(candidate_frame, normalized)
    return {
        "candidate_id": str(candidate_id),
        "label_source": str(label_source),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "usage_boundary": "market_env_label_candidate_readonly_diagnostic",
        "sample_count": int(len(frame)),
        "semantic_agreement_rate": semantic_rate,
        "flip_rate": _compute_flip_rate(normalized),
        "low_volatility_absorption_mismatch_rate": (
            float((proxy[low_vol_mask] != "low_volatility").mean()) if low_vol_count > 0 else None
        ),
        "run_lengths": run_summary,
        "turning_points": _evaluate_turn_points(
            actual_turn_dates,
            predicted_turn_dates,
            tolerance_days=config.turn_tolerance_days,
        ),
        "low_confidence_boundary_review": _summarize_low_confidence(
            candidate_frame,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        "future_performance_by_environment": _summarize_future_by_label(frame, normalized, horizons),
        "candidate_expression_distribution": _distribution(labels),
        "must_not_read_as": [
            "formal_market_env_label",
            "rl_observation_change",
            "reward_or_action_label_change",
            "order_or_position_change",
            "team_gate_decision_change",
        ],
    }


def _build_candidate_comparison_rows(
    *,
    frame: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
    smoothed: pd.Series,
    low_vol_remapped: pd.Series,
    low_vol_boundary_expression: pd.Series,
    low_vol_boundary_expression_smoothed: pd.Series,
    low_vol_boundary_expression_turn_guarded: pd.Series,
    horizons: tuple[int, ...],
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> list[dict[str, Any]]:
    return [
        _summarize_label_candidate(
            candidate_id="current_market_env_label",
            label_source="market_environment",
            labels=predicted,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="trailing_3_day_majority_without_lookahead",
            label_source="candidate_smoothing",
            labels=smoothed,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_proxy_remap_readonly",
            label_source="diagnostic_semantic_proxy_remap",
            labels=low_vol_remapped,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_readonly",
            label_source="diagnostic_boundary_expression_candidate",
            labels=low_vol_boundary_expression,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_trailing_3d_readonly",
            label_source="diagnostic_boundary_expression_trailing_3d_candidate",
            labels=low_vol_boundary_expression_smoothed,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_turn_guarded_smoothing_readonly",
            label_source="diagnostic_boundary_expression_turn_guarded_smoothing_candidate",
            labels=low_vol_boundary_expression_turn_guarded,
            proxy=proxy,
            frame=frame,
            horizons=horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
    ]


def _build_candidate_window_comparison(
    *,
    merged: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
    smoothed: pd.Series,
    low_vol_remapped: pd.Series,
    low_vol_boundary_expression: pd.Series,
    low_vol_boundary_expression_smoothed: pd.Series,
    low_vol_boundary_expression_turn_guarded: pd.Series,
    config: ValidationConfig,
) -> list[dict[str, Any]]:
    windows: list[dict[str, Any]] = []
    total = int(len(merged))
    for lookback in config.candidate_lookback_trade_days:
        window_size = int(lookback)
        if window_size <= 0 or total < max(window_size, int(config.candidate_min_window_samples)):
            continue
        start = total - window_size
        frame_window = merged.iloc[start:].copy()
        predicted_window = predicted.iloc[start:]
        proxy_window = proxy.iloc[start:]
        smoothed_window = smoothed.iloc[start:]
        remapped_window = low_vol_remapped.iloc[start:]
        boundary_window = low_vol_boundary_expression.iloc[start:]
        boundary_smoothed_window = low_vol_boundary_expression_smoothed.iloc[start:]
        boundary_turn_guarded_window = low_vol_boundary_expression_turn_guarded.iloc[start:]
        actual_turn_dates = _detect_actual_turn_dates(frame_window, config)
        current_summary = _summarize_label_candidate(
            candidate_id="current_market_env_label",
            label_source="market_environment",
            labels=predicted_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        smoothed_summary = _summarize_label_candidate(
            candidate_id="trailing_3_day_majority_without_lookahead",
            label_source="candidate_smoothing",
            labels=smoothed_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        remapped_summary = _summarize_label_candidate(
            candidate_id="low_volatility_proxy_remap_readonly",
            label_source="diagnostic_semantic_proxy_remap",
            labels=remapped_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        boundary_summary = _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_readonly",
            label_source="diagnostic_boundary_expression_candidate",
            labels=boundary_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        boundary_smoothed_summary = _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_trailing_3d_readonly",
            label_source="diagnostic_boundary_expression_trailing_3d_candidate",
            labels=boundary_smoothed_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        boundary_turn_guarded_summary = _summarize_label_candidate(
            candidate_id="low_volatility_boundary_expression_turn_guarded_smoothing_readonly",
            label_source="diagnostic_boundary_expression_turn_guarded_smoothing_candidate",
            labels=boundary_turn_guarded_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        current_flip = _safe_float(current_summary.get("flip_rate"))
        smoothed_flip = _safe_float(smoothed_summary.get("flip_rate"))
        current_short = _safe_float((current_summary.get("run_lengths") or {}).get("short_run_le_2d_rate"))
        smoothed_short = _safe_float((smoothed_summary.get("run_lengths") or {}).get("short_run_le_2d_rate"))
        current_semantic = _safe_float(current_summary.get("semantic_agreement_rate"))
        smoothed_semantic = _safe_float(smoothed_summary.get("semantic_agreement_rate"))
        boundary_semantic = _safe_float(boundary_summary.get("semantic_agreement_rate"))
        boundary_smoothed_semantic = _safe_float(boundary_smoothed_summary.get("semantic_agreement_rate"))
        boundary_flip = _safe_float(boundary_summary.get("flip_rate"))
        boundary_smoothed_flip = _safe_float(boundary_smoothed_summary.get("flip_rate"))
        boundary_short = _safe_float((boundary_summary.get("run_lengths") or {}).get("short_run_le_2d_rate"))
        boundary_smoothed_short = _safe_float(
            (boundary_smoothed_summary.get("run_lengths") or {}).get("short_run_le_2d_rate")
        )
        boundary_low_vol_mismatch = _safe_float(boundary_summary.get("low_volatility_absorption_mismatch_rate"))
        boundary_smoothed_low_vol_mismatch = _safe_float(
            boundary_smoothed_summary.get("low_volatility_absorption_mismatch_rate")
        )
        boundary_turn_guarded_semantic = _safe_float(boundary_turn_guarded_summary.get("semantic_agreement_rate"))
        boundary_turn_guarded_flip = _safe_float(boundary_turn_guarded_summary.get("flip_rate"))
        boundary_turn_guarded_short = _safe_float(
            (boundary_turn_guarded_summary.get("run_lengths") or {}).get("short_run_le_2d_rate")
        )
        boundary_turn_guarded_low_vol_mismatch = _safe_float(
            boundary_turn_guarded_summary.get("low_volatility_absorption_mismatch_rate")
        )
        windows.append(
            {
                "lookback_trade_days": window_size,
                "sample_count": int(len(frame_window)),
                "trade_date_min": str(pd.Timestamp(frame_window["trade_date"].min()).date()),
                "trade_date_max": str(pd.Timestamp(frame_window["trade_date"].max()).date()),
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "smoothing_delta_vs_current": {
                    "semantic_agreement_delta": (
                        float(smoothed_semantic - current_semantic)
                        if smoothed_semantic is not None and current_semantic is not None
                        else None
                    ),
                    "flip_rate_delta": (
                        float(smoothed_flip - current_flip)
                        if smoothed_flip is not None and current_flip is not None
                        else None
                    ),
                    "short_run_le_2d_rate_delta": (
                        float(smoothed_short - current_short)
                        if smoothed_short is not None and current_short is not None
                        else None
                    ),
                },
                "boundary_expression_trailing_3d_delta_vs_boundary_expression": {
                    "semantic_agreement_delta": (
                        float(boundary_smoothed_semantic - boundary_semantic)
                        if boundary_smoothed_semantic is not None and boundary_semantic is not None
                        else None
                    ),
                    "flip_rate_delta": (
                        float(boundary_smoothed_flip - boundary_flip)
                        if boundary_smoothed_flip is not None and boundary_flip is not None
                        else None
                    ),
                    "short_run_le_2d_rate_delta": (
                        float(boundary_smoothed_short - boundary_short)
                        if boundary_smoothed_short is not None and boundary_short is not None
                        else None
                    ),
                    "low_volatility_absorption_mismatch_rate_delta": (
                        float(boundary_smoothed_low_vol_mismatch - boundary_low_vol_mismatch)
                        if boundary_smoothed_low_vol_mismatch is not None and boundary_low_vol_mismatch is not None
                        else None
                    ),
                },
                "boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression": {
                    "semantic_agreement_delta": (
                        float(boundary_turn_guarded_semantic - boundary_semantic)
                        if boundary_turn_guarded_semantic is not None and boundary_semantic is not None
                        else None
                    ),
                    "flip_rate_delta": (
                        float(boundary_turn_guarded_flip - boundary_flip)
                        if boundary_turn_guarded_flip is not None and boundary_flip is not None
                        else None
                    ),
                    "short_run_le_2d_rate_delta": (
                        float(boundary_turn_guarded_short - boundary_short)
                        if boundary_turn_guarded_short is not None and boundary_short is not None
                        else None
                    ),
                    "low_volatility_absorption_mismatch_rate_delta": (
                        float(boundary_turn_guarded_low_vol_mismatch - boundary_low_vol_mismatch)
                        if boundary_turn_guarded_low_vol_mismatch is not None
                        and boundary_low_vol_mismatch is not None
                        else None
                    ),
                },
                "candidates": [
                    current_summary,
                    smoothed_summary,
                    remapped_summary,
                    boundary_summary,
                    boundary_smoothed_summary,
                    boundary_turn_guarded_summary,
                ],
                "must_not_read_as": [
                    "formal_label_mapping_change",
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        )
    return windows


def _build_label_quality_candidate_review(merged: pd.DataFrame, config: ValidationConfig) -> dict[str, Any]:
    predicted = merged["market_environment"].map(_normalize_env_label)
    proxy = merged["semantic_proxy_environment"].map(_normalize_env_label)
    actual_turn_dates = _detect_actual_turn_dates(merged, config)
    semantic_before = float((predicted == proxy).mean()) if len(merged) else None
    run_summary = _summarize_run_lengths(predicted)
    flip_before = _compute_flip_rate(predicted)

    low_vol_mask = predicted == "low_volatility"
    low_vol_proxy_counts = proxy[low_vol_mask].value_counts(dropna=False).to_dict()
    low_vol_count = int(low_vol_mask.sum())
    low_vol_mismatch_rate = (
        float((proxy[low_vol_mask] != "low_volatility").mean()) if low_vol_count > 0 else None
    )

    smoothed = _trailing_majority_smooth(predicted, window=3)
    low_vol_remapped = _low_volatility_proxy_remap_candidate(predicted, proxy)
    low_vol_boundary_expression = _low_volatility_boundary_expression_candidate(predicted, proxy)
    low_vol_boundary_expression_smoothed = _trailing_majority_smooth(low_vol_boundary_expression, window=3)
    (
        low_vol_boundary_expression_turn_guarded,
        turn_guarded_smoothing_summary,
    ) = _turn_guarded_trailing_majority_smooth(
        merged,
        low_vol_boundary_expression,
        config=config,
        window=3,
    )
    semantic_after = float((smoothed == proxy).mean()) if len(merged) else None
    flip_after = _compute_flip_rate(smoothed)
    changed_rate = float((smoothed != predicted).mean()) if len(merged) else None
    smoothing_candidate = {
        "status": "candidate_only",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "method": "trailing_3_day_majority_without_lookahead",
        "semantic_agreement_before": semantic_before,
        "semantic_agreement_after": semantic_after,
        "semantic_agreement_delta": (
            float(semantic_after - semantic_before)
            if semantic_before is not None and semantic_after is not None
            else None
        ),
        "flip_rate_before": flip_before,
        "flip_rate_after": flip_after,
        "flip_rate_delta": float(flip_after - flip_before)
        if flip_before is not None and flip_after is not None
        else None,
        "changed_label_rate": changed_rate,
        "must_not_read_as": [
            "formal_market_env_label",
            "rl_observation_change",
            "trading_decision_change",
        ],
    }
    candidate_rows = _build_candidate_comparison_rows(
        frame=merged,
        predicted=predicted,
        proxy=proxy,
        smoothed=smoothed,
        low_vol_remapped=low_vol_remapped,
        low_vol_boundary_expression=low_vol_boundary_expression,
        low_vol_boundary_expression_smoothed=low_vol_boundary_expression_smoothed,
        low_vol_boundary_expression_turn_guarded=low_vol_boundary_expression_turn_guarded,
        horizons=config.future_horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    candidate_by_id = {str(item.get("candidate_id") or ""): item for item in candidate_rows}
    candidate_comparison = {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "walk_forward_style": "same_index_history_forward_5_10_20d_no_formal_write",
        "boundary_expression_trailing_3d_turning_delta_vs_boundary_expression": _build_turning_delta(
            candidate_by_id.get("low_volatility_boundary_expression_readonly") or {},
            candidate_by_id.get("low_volatility_boundary_expression_trailing_3d_readonly") or {},
        ),
        "boundary_expression_turn_guarded_smoothing_delta_vs_boundary_expression": _build_turning_delta(
            candidate_by_id.get("low_volatility_boundary_expression_readonly") or {},
            candidate_by_id.get("low_volatility_boundary_expression_turn_guarded_smoothing_readonly") or {},
        ),
        "turn_guarded_smoothing_summary": {
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            **turn_guarded_smoothing_summary,
            "must_not_read_as": [
                "formal_label_mapping_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "candidates": candidate_rows,
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }

    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "business_question": "当前 MarketEnv 标签是否存在低波吸收、短状态段过多或可由轻量平滑降低噪声的问题。",
        "low_volatility_absorption": {
            "predicted_low_volatility_count": low_vol_count,
            "predicted_low_volatility_rate": float(low_vol_count / len(merged)) if len(merged) else None,
            "proxy_distribution_within_predicted_low_volatility": {
                str(key): int(value) for key, value in low_vol_proxy_counts.items()
            },
            "proxy_mismatch_rate_within_predicted_low_volatility": low_vol_mismatch_rate,
        },
        "state_persistence": {
            "flip_rate": flip_before,
            **run_summary,
        },
        "low_volatility_mapping_review": _build_low_volatility_mapping_review(
            merged=merged,
            predicted=predicted,
            proxy=proxy,
        ),
        "smoothing_candidate": smoothing_candidate,
        "candidate_comparison": candidate_comparison,
        "historical_window_comparison": {
            "status": "candidate_observing",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "window_axis": "trailing_trade_days_within_same_index_history",
            "windows": _build_candidate_window_comparison(
                merged=merged,
                predicted=predicted,
                proxy=proxy,
                smoothed=smoothed,
                low_vol_remapped=low_vol_remapped,
                low_vol_boundary_expression=low_vol_boundary_expression,
                low_vol_boundary_expression_smoothed=low_vol_boundary_expression_smoothed,
                low_vol_boundary_expression_turn_guarded=low_vol_boundary_expression_turn_guarded,
                config=config,
            ),
            "must_not_read_as": [
                "formal_label_mapping_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "next_action": (
            "若 low_volatility 吸收明显或短状态段比例高，下一步只做候选标签映射/平滑对照；"
            "禁止直接改正式 RL observation 或交易裁决。"
        ),
        "facts_only": True,
    }


def _build_primary_judgment_review(
    *,
    semantic_proxy: dict[str, Any],
    turning_points: dict[str, Any],
    label_review: dict[str, Any],
) -> dict[str, Any]:
    """Summarize MarketEnv's own job: accurate, clear, and stable environment judgment."""

    low_vol = label_review.get("low_volatility_absorption") or {}
    state = label_review.get("state_persistence") or {}
    smoothing = label_review.get("smoothing_candidate") or {}
    blockers: list[dict[str, Any]] = []
    agreement = _safe_float(semantic_proxy.get("agreement_rate"))
    turn_capture = _safe_float(turning_points.get("capture_rate"))
    low_vol_mismatch = _safe_float(low_vol.get("proxy_mismatch_rate_within_predicted_low_volatility"))
    short_run_rate = _safe_float(state.get("short_run_le_2d_rate"))
    smoothing_flip_delta = _safe_float(smoothing.get("flip_rate_delta"))

    if agreement is not None and agreement < 0.35:
        blockers.append(
            {
                "issue": "semantic_agreement_low",
                "value": agreement,
                "meaning": "环境标签与长期K线语义代理一致率偏低，主责准确性仍不足。",
            }
        )
    if turn_capture is not None and turn_capture < 0.20:
        blockers.append(
            {
                "issue": "turn_capture_weak",
                "value": turn_capture,
                "meaning": "市场阶段转折捕获偏弱，容易晚识别或漏识别趋势切换。",
            }
        )
    if low_vol_mismatch is not None and low_vol_mismatch > 0.50:
        blockers.append(
            {
                "issue": "low_volatility_absorption",
                "value": low_vol_mismatch,
                "meaning": "`low_volatility` 吸收了大量其他语义状态，表达不够清晰。",
            }
        )
    if short_run_rate is not None and short_run_rate > 0.40:
        blockers.append(
            {
                "issue": "short_state_runs",
                "value": short_run_rate,
                "meaning": "短状态段比例偏高，环境表达仍有碎片化噪声。",
            }
        )

    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "primary_role": "judge_market_environment_accuracy_clarity_stability",
        "primary_metrics": [
            "semantic_agreement_rate",
            "turn_capture_rate",
            "low_confidence_rate",
            "low_volatility_absorption_mismatch_rate",
            "short_run_le_2d_rate",
        ],
        "auxiliary_metrics_only": [
            "future_return",
            "future_max_drawdown",
            "future_volatility",
        ],
        "main_blockers": blockers,
        "candidate_next_actions": [
            "复核 low_volatility 标签映射，避免把趋势/高波/中性状态吸收到低波表达。",
            "补转折表达字段，例如环境持续天数、最近切换距离、MA结构持续性。",
            "继续只读观察 3 日无前视平滑，先证明降噪稳定，再讨论是否进入候选生成侧。",
        ],
        "smoothing_flip_rate_delta": smoothing_flip_delta,
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
        "facts_only": True,
    }


def _current_run_length(values: pd.Series) -> int:
    if values.empty:
        return 0
    last_value = values.iloc[-1]
    count = 0
    for value in reversed(values.tolist()):
        if value != last_value:
            break
        count += 1
    return int(count)


def _latest_value(frame: pd.DataFrame, column: str) -> Any:
    if frame.empty or column not in frame.columns:
        return None
    value = frame[column].iloc[-1]
    if pd.isna(value):
        return None
    return value


def _days_since_latest(dates: list[pd.Timestamp], latest: pd.Timestamp) -> int | None:
    if not dates:
        return None
    past = [pd.Timestamp(item).normalize() for item in dates if pd.Timestamp(item).normalize() <= latest]
    if not past:
        return None
    return int((latest - max(past)).days)


def _build_market_state_axis_window_stability(merged: pd.DataFrame, config: ValidationConfig) -> dict[str, Any]:
    windows: list[dict[str, Any]] = []
    total = int(len(merged))
    all_labels = merged["market_environment"].map(_normalize_env_label)
    all_proxy = merged["semantic_proxy_environment"].map(_normalize_env_label)
    all_confidence = pd.to_numeric(merged["market_env_confidence"], errors="coerce")
    all_guard_mask, _ = _turn_guard_mask(merged, all_labels, config)
    all_low_confidence = all_confidence.lt(float(config.low_confidence_threshold)).fillna(False)
    for lookback in config.candidate_lookback_trade_days:
        window_size = int(lookback)
        if window_size <= 0 or total < max(window_size, int(config.candidate_min_window_samples)):
            continue
        frame_window = merged.iloc[total - window_size :].copy()
        labels = frame_window["market_environment"].map(_normalize_env_label)
        proxy = frame_window["semantic_proxy_environment"].map(_normalize_env_label)
        confidence = pd.to_numeric(frame_window["market_env_confidence"], errors="coerce")
        guard_mask, guard_summary = _turn_guard_mask(frame_window, labels, config)
        semantic_mismatch = labels != proxy
        low_confidence = confidence.lt(float(config.low_confidence_threshold)).fillna(False)
        short_run_le_2d_rate = _safe_float(_summarize_run_lengths(labels).get("short_run_le_2d_rate"))
        windows.append(
            {
                "lookback_trade_days": window_size,
                "sample_count": int(len(frame_window)),
                "trade_date_min": str(pd.Timestamp(frame_window["trade_date"].min()).date()),
                "trade_date_max": str(pd.Timestamp(frame_window["trade_date"].max()).date()),
                "low_confidence_rate": float(low_confidence.mean()) if len(frame_window) else None,
                "semantic_proxy_mismatch_rate": float(semantic_mismatch.mean()) if len(frame_window) else None,
                "turn_context_guard_rate": _safe_float(guard_summary.get("guarded_sample_rate")),
                "short_run_le_2d_rate": short_run_le_2d_rate,
                "market_environment_distribution": _distribution(labels),
                "semantic_proxy_distribution": _distribution(proxy),
                "market_volatility_state_distribution": _distribution(
                    frame_window["market_volatility_state"]
                    if "market_volatility_state" in frame_window.columns
                    else pd.Series(dtype=object)
                ),
                "market_env_confidence_mean": float(confidence.dropna().mean())
                if not confidence.dropna().empty
                else None,
                "turn_context_guard_summary": guard_summary,
                "axis_driver_breakdown": _build_axis_driver_breakdown(
                    frame_window=frame_window,
                    labels=labels,
                    proxy=proxy,
                    low_confidence=low_confidence,
                    semantic_mismatch=semantic_mismatch,
                    guard_mask=guard_mask,
                    short_run_le_2d_rate=short_run_le_2d_rate,
                ),
                "must_not_read_as": [
                    "formal_label_mapping_change",
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "window_axis": "trailing_trade_days_within_same_index_history",
        "windows": windows,
        "semantic_mismatch_fact_profile": _build_semantic_mismatch_fact_profile(
            frame=merged,
            labels=all_labels,
            proxy=all_proxy,
            low_confidence=all_low_confidence,
            guard_mask=all_guard_mask,
        ),
        "multi_window_axis_driver_summary": _build_multi_window_axis_driver_summary(windows),
        "human_read": "看多轴识别在不同历史窗口里是否长期低置信、长期错配或长期临近转折风险。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_state_axis_review(
    *,
    merged: pd.DataFrame,
    actual_turn_dates: list[pd.Timestamp],
    predicted_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    latest_date = pd.Timestamp(merged["trade_date"].iloc[-1]).normalize()
    labels = merged["market_environment"].map(_normalize_env_label)
    guard_mask, guard_summary = _turn_guard_mask(merged, labels, config)
    latest_guarded = bool(guard_mask.iloc[-1]) if len(guard_mask) else False
    latest_proxy = _normalize_env_label(_latest_value(merged, "semantic_proxy_environment"))
    latest_env = _normalize_env_label(_latest_value(merged, "market_environment"))
    latest_confidence = _safe_float(_latest_value(merged, "market_env_confidence"))
    risk_reasons: list[str] = []
    if latest_guarded:
        risk_reasons.append("turn_context_guard_active")
    if latest_confidence is not None and latest_confidence < float(config.low_confidence_threshold):
        risk_reasons.append("low_confidence")
    if latest_env != latest_proxy:
        risk_reasons.append("semantic_proxy_mismatch")

    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "把市场状态拆成趋势、波动、位置、转折风险、置信度多轴识别，避免单一标签吸收过多含义。",
        "as_of_date": str(latest_date.date()),
        "state_axes": {
            "trend_direction_axis": {
                "market_environment": latest_env,
                "market_trend_direction": str(_latest_value(merged, "market_trend_direction") or ""),
                "semantic_proxy_environment": latest_proxy,
                "current_label_run_length_days": _current_run_length(labels),
                "days_since_latest_predicted_turn": _days_since_latest(predicted_turn_dates, latest_date),
            },
            "trend_quality_axis": {
                "market_trend_strength": _safe_float(_latest_value(merged, "market_trend_strength")),
                "market_env_confidence": latest_confidence,
                "semantic_proxy_matches_current_label": bool(latest_env == latest_proxy),
            },
            "volatility_axis": {
                "market_volatility_state": str(_latest_value(merged, "market_volatility_state") or ""),
                "normalized_environment_volatility_bucket": (
                    "high_volatility"
                    if latest_env == "high_volatility"
                    else "low_volatility"
                    if latest_env == "low_volatility"
                    else "not_primary_volatility_label"
                ),
            },
            "location_axis": {
                "drawdown_from_60d_high": _safe_float(_latest_value(merged, "drawdown_from_60d_high")),
                "rally_from_60d_low": _safe_float(_latest_value(merged, "rally_from_60d_low")),
            },
            "turn_risk_axis": {
                "turn_risk_nearby": bool(latest_guarded or "low_confidence" in risk_reasons or latest_env != latest_proxy),
                "risk_reasons": risk_reasons,
                "days_since_latest_actual_turn_proxy": _days_since_latest(actual_turn_dates, latest_date),
                "turn_context_guard_summary": guard_summary,
            },
            "confidence_axis": {
                "low_confidence_threshold": float(config.low_confidence_threshold),
                "is_low_confidence": (
                    bool(latest_confidence < float(config.low_confidence_threshold))
                    if latest_confidence is not None
                    else None
                ),
                "must_treat_as_uncertain_when_low": True,
            },
        },
        "recommended_reading_order": [
            "trend_direction_axis",
            "trend_quality_axis",
            "volatility_axis",
            "location_axis",
            "turn_risk_axis",
            "confidence_axis",
        ],
        "historical_window_stability": _build_market_state_axis_window_stability(merged, config),
        "human_read": (
            "先看方向，再看趋势质量和波动，再看60日高低位位置；"
            "如果转折风险或低置信度亮起，只能当不确定事实，不能直接放大仓位。"
        ),
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_sector_state_framework_review(
    *,
    by_index_symbol: dict[str, Any],
    market_breadth_confirmation: dict[str, Any],
) -> dict[str, Any]:
    axis_rows: list[dict[str, Any]] = []
    for symbol, payload in by_index_symbol.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        axis = payload.get("market_state_axis_review") if isinstance(payload.get("market_state_axis_review"), dict) else {}
        state_axes = axis.get("state_axes") if isinstance(axis.get("state_axes"), dict) else {}
        turn_axis = state_axes.get("turn_risk_axis") if isinstance(state_axes.get("turn_risk_axis"), dict) else {}
        trend_axis = state_axes.get("trend_direction_axis") if isinstance(state_axes.get("trend_direction_axis"), dict) else {}
        volatility_axis = state_axes.get("volatility_axis") if isinstance(state_axes.get("volatility_axis"), dict) else {}
        confidence_axis = state_axes.get("confidence_axis") if isinstance(state_axes.get("confidence_axis"), dict) else {}
        axis_rows.append(
            {
                "index_symbol": str(symbol),
                "market_environment": trend_axis.get("market_environment"),
                "semantic_proxy_environment": trend_axis.get("semantic_proxy_environment"),
                "market_volatility_state": volatility_axis.get("market_volatility_state"),
                "turn_risk_nearby": turn_axis.get("turn_risk_nearby"),
                "risk_reasons": turn_axis.get("risk_reasons"),
                "is_low_confidence": confidence_axis.get("is_low_confidence"),
            }
        )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "市场和板块状态应按多轴事实识别，而不是靠单一标签或最终收益倒推。",
        "market_state_axes_by_index": axis_rows,
        "sector_breadth_crosscheck": {
            "status": market_breadth_confirmation.get("status"),
            "crosscheck_signal": market_breadth_confirmation.get("crosscheck_signal"),
            "health_state": market_breadth_confirmation.get("health_state"),
            "index_direction": market_breadth_confirmation.get("index_direction"),
            "sector_direction": market_breadth_confirmation.get("sector_direction"),
            "stock_direction": market_breadth_confirmation.get("stock_direction"),
            "risk_note": market_breadth_confirmation.get("risk_note"),
            "source_path": market_breadth_confirmation.get("source_path"),
        },
        "axis_design": [
            "trend_direction: 先判断上行/下行/震荡方向",
            "trend_quality: 再判断趋势强弱和置信度",
            "volatility_state: 单独表达高波/低波/常态波动",
            "location: 单独表达距离60日高低位的位置",
            "turn_risk: 单独表达是否接近变盘或状态切换",
            "breadth_sector: 用市场宽度和板块方向做旁证，不替代 MarketEnv 标签",
        ],
        "next_action": (
            "先用这些只读轴复核 MarketEnv；只有当多轴事实稳定后，"
            "再评估是否为 SectorEnv 做独立候选对照。"
        ),
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _summarize_future_by_environment(frame: pd.DataFrame, horizons: tuple[int, ...]) -> dict[str, Any]:
    return _summarize_future_by_label(frame, frame["market_environment"], horizons)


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


def _rate_for_mask(mask: pd.Series, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return float(mask.fillna(False).sum() / denominator)


def _build_confidence_bucket_rows(
    *,
    frame: pd.DataFrame,
    conf: pd.Series,
    effective_correct: pd.Series,
    low_confidence: pd.Series,
    semantic_mismatch: pd.Series,
    turn_overlap: pd.Series,
) -> list[dict[str, Any]]:
    bucket_specs = [
        ("very_low", 0.0, 0.4),
        ("low", 0.4, 0.6),
        ("medium", 0.6, 0.8),
        ("high", 0.8, 0.9),
        ("very_high", 0.9, 1.000001),
    ]
    rows: list[dict[str, Any]] = []
    for idx, (bucket, low, high) in enumerate(bucket_specs):
        if idx == len(bucket_specs) - 1:
            mask = conf.ge(low) & conf.le(high)
        else:
            mask = conf.ge(low) & conf.lt(high)
        count = int(mask.fillna(False).sum())
        if count <= 0:
            rows.append(
                {
                    "bucket": bucket,
                    "left": float(low),
                    "right": float(high),
                    "sample_count": 0,
                    "confidence_mean": None,
                    "empirical_accuracy": None,
                    "semantic_mismatch_rate": None,
                    "turn_overlap_rate": None,
                    "low_confidence_rate": None,
                    "market_environment_distribution": {},
                    "semantic_proxy_distribution": {},
                    "market_volatility_state_distribution": {},
                }
            )
            continue
        rows.append(
            {
                "bucket": bucket,
                "left": float(low),
                "right": float(high),
                "sample_count": count,
                "confidence_mean": float(conf.loc[mask].mean()),
                "empirical_accuracy": float(effective_correct.loc[mask].mean()),
                "semantic_mismatch_rate": float(semantic_mismatch.loc[mask].mean()),
                "turn_overlap_rate": float(turn_overlap.loc[mask].mean()),
                "low_confidence_rate": float(low_confidence.loc[mask].mean()),
                "market_environment_distribution": _distribution(frame.loc[mask, "market_environment"]),
                "semantic_proxy_distribution": _distribution(frame.loc[mask, "semantic_proxy_environment"]),
                "market_volatility_state_distribution": _distribution(
                    frame.loc[mask, "market_volatility_state"]
                    if "market_volatility_state" in frame.columns
                    else pd.Series(dtype=object)
                ),
            }
        )
    return rows


def _build_confidence_traceability_review(frame: pd.DataFrame) -> dict[str, Any]:
    source_candidates = [
        "market_env_prediction_source",
        "prediction_source",
        "confidence_source",
    ]
    probability_candidates = [
        "market_env_probability_distribution",
        "market_env_probability_distribution_json",
        "probability_distribution",
    ]
    present_source_columns = [column for column in source_candidates if column in frame.columns]
    present_probability_columns = [column for column in probability_candidates if column in frame.columns]
    source_distribution: dict[str, int] = {}
    if present_source_columns:
        source_distribution = _distribution(frame[present_source_columns[0]])
    probability_available_rate: float | None = None
    if present_probability_columns:
        probability_column = present_probability_columns[0]
        probability_available_rate = float(frame[probability_column].notna().mean()) if len(frame) else None
    status = "complete"
    missing: list[str] = []
    if not present_source_columns:
        missing.append("per_row_prediction_source")
    if not present_probability_columns:
        missing.append("per_row_probability_distribution")
    if missing:
        status = "source_trace_missing"
    return {
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(len(frame)),
        "persisted_confidence_column": "market_env_confidence" in frame.columns,
        "present_source_columns": present_source_columns,
        "present_probability_columns": present_probability_columns,
        "missing_trace_columns": missing,
        "prediction_source_distribution": source_distribution,
        "probability_distribution_available_rate": probability_available_rate,
        "current_limitation": (
            "daily facts can audit persisted confidence values, but cannot split rows by model/fallback "
            "or inspect per-row probability vectors until source/probability columns are persisted."
            if missing
            else "daily facts include enough source/probability columns for per-row confidence source review."
        ),
        "next_minimal_action": (
            "If deeper source audit is needed, add facts-only provenance columns to daily facts in a separate "
            "zero-behavior patch after consumer impact review."
            if missing
            else "Use source/probability columns to compare model rows vs fallback rows."
        ),
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_confidence_system_review(
    *,
    frame: pd.DataFrame,
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
    confidence_summary: dict[str, Any],
    confidence_calibration: dict[str, Any],
) -> dict[str, Any]:
    conf = pd.to_numeric(frame["market_env_confidence"], errors="coerce").clip(lower=0.0, upper=1.0)
    valid = conf.notna()
    sample_size = int(valid.sum())
    semantic_match = frame["market_environment"] == frame["semantic_proxy_environment"]
    semantic_mismatch = (~semantic_match).fillna(False)
    turn_overlap = _build_turn_overlap_mask(
        frame,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    effective_correct = (semantic_match | turn_overlap).astype(float)
    low_confidence = conf.lt(float(config.low_confidence_threshold)).fillna(False)
    medium_volatility = (
        frame["market_volatility_state"].astype(str).str.lower().eq("medium")
        if "market_volatility_state" in frame.columns
        else pd.Series(False, index=frame.index)
    )
    high_position = (
        pd.to_numeric(frame["drawdown_from_60d_high"], errors="coerce").ge(-0.05).fillna(False)
        if "drawdown_from_60d_high" in frame.columns
        else pd.Series(False, index=frame.index)
    )
    short_run = _short_run_context_mask(frame["market_environment"], max_run_length=2)
    low_conf_count = int(low_confidence.sum())
    traceability_review = _build_confidence_traceability_review(frame)
    p90 = _safe_float(confidence_summary.get("p90"))
    raw_low_rate = _safe_float(confidence_summary.get("lt_threshold_rate"))
    calibrated_low_rate = _safe_float(confidence_calibration.get("calibrated_low_confidence_rate"))
    over_rate = _safe_float(confidence_calibration.get("overconfidence_rate"))
    under_rate = _safe_float(confidence_calibration.get("underconfidence_rate"))
    main_driver = "insufficient_samples"
    if sample_size > 0:
        if p90 is not None and p90 < 0.4:
            main_driver = "compressed_low_confidence_distribution"
        elif calibrated_low_rate is not None and raw_low_rate is not None and calibrated_low_rate < raw_low_rate - 0.10:
            main_driver = "raw_confidence_underestimated_after_calibration"
        elif over_rate is not None and under_rate is not None and over_rate > under_rate + 0.10:
            main_driver = "raw_confidence_overestimated_in_some_bins"
        elif low_conf_count > 0 and float(semantic_mismatch.loc[low_confidence].mean()) >= 0.5:
            main_driver = "low_confidence_semantic_mismatch"
        else:
            main_driver = "mixed_or_weak_separation"

    low_confidence_profile = {
        "sample_count": low_conf_count,
        "semantic_mismatch_rate": (
            float(semantic_mismatch.loc[low_confidence].mean()) if low_conf_count > 0 else None
        ),
        "turn_overlap_rate": (
            float(turn_overlap.loc[low_confidence].mean()) if low_conf_count > 0 else None
        ),
        "medium_volatility_rate": (
            float(medium_volatility.loc[low_confidence].mean()) if low_conf_count > 0 else None
        ),
        "high_position_rate": (
            float(high_position.loc[low_confidence].mean()) if low_conf_count > 0 else None
        ),
        "short_run_context_rate": (
            float(short_run.loc[low_confidence].mean()) if low_conf_count > 0 else None
        ),
        "isolated_low_confidence_rate": (
            float(
                (
                    low_confidence
                    & ~semantic_mismatch
                    & ~turn_overlap
                    & ~medium_volatility
                    & ~high_position
                    & ~short_run
                ).sum()
                / low_conf_count
            )
            if low_conf_count > 0
            else None
        ),
        "market_environment_distribution": _distribution(frame.loc[low_confidence, "market_environment"]),
        "semantic_proxy_distribution": _distribution(frame.loc[low_confidence, "semantic_proxy_environment"]),
        "market_volatility_state_distribution": _distribution(
            frame.loc[low_confidence, "market_volatility_state"]
            if "market_volatility_state" in frame.columns
            else pd.Series(dtype=object)
        ),
    }
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "置信度是否真能区分 MarketEnv 什么时候可信、什么时候不可信。",
        "confidence_source_review": {
            "runtime_source": (
                "daily_facts_runtime uses _predict_with_model when a trained model is loaded; "
                "otherwise it uses _fallback_prediction."
            ),
            "model_confidence_source": "max environment probability from transformer predict_proba after cluster-to-environment mapping",
            "fallback_confidence_source": "configured fallback_confidence_threshold with one-hot normalized probability_distribution",
            "traceability_status": traceability_review.get("status"),
            "report_limitation": traceability_review.get("current_limitation"),
        },
        "confidence_traceability_review": traceability_review,
        "threshold_review": {
            "validation_low_confidence_threshold": float(config.low_confidence_threshold),
            "threshold_interpretation": "practice_threshold_not_theoretical_calibration_rule",
            "legacy_monitor_bucket_definition": {
                "very_low": "<0.4",
                "low": "0.4-0.6",
                "medium": "0.6-0.8",
                "high": "0.8-0.9",
                "very_high": ">=0.9",
            },
        },
        "distribution_review": dict(confidence_summary),
        "calibration_review": dict(confidence_calibration),
        "bucket_review": _build_confidence_bucket_rows(
            frame=frame,
            conf=conf,
            effective_correct=effective_correct,
            low_confidence=low_confidence,
            semantic_mismatch=semantic_mismatch,
            turn_overlap=turn_overlap,
        ),
        "low_confidence_profile": low_confidence_profile,
        "diagnosis": {
            "main_driver": main_driver,
            "confidence_range_compressed_below_0_4": bool(p90 is not None and p90 < 0.4),
            "raw_vs_calibrated_low_confidence_delta": (
                float(raw_low_rate - calibrated_low_rate)
                if raw_low_rate is not None and calibrated_low_rate is not None
                else None
            ),
            "needs_probability_source_audit": True,
            "source_traceability_status": traceability_review.get("status"),
            "human_read": (
                "先看分布是否整体挤在低位，再看分箱准确率是否跟置信度同向，"
                "最后看低置信是否主要叠加错配、转折、medium波动或高位位置。"
            ),
        },
        "candidate_future_use_boundary": {
            "can_support": [
                "confidence_calibration_readonly_review",
                "label_semantic_boundary_review",
                "feature_expression_gap_review",
            ],
            "cannot_support": [
                "formal_label_mapping_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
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
    label_quality_candidate_review = _build_label_quality_candidate_review(merged, config)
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

    semantic_proxy = {
        "agreement_rate": float(semantic_match.mean()) if len(merged) else None,
        "mismatch_rate": float((~semantic_match).mean()) if len(merged) else None,
        "top_mismatches": _top_mismatches(
            merged["market_environment"],
            merged["semantic_proxy_environment"],
        ),
    }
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
        "semantic_proxy": dict(semantic_proxy),
        "turning_points": dict(turning),
        "stability": {
            "flip_rate": flip_rate,
            "avg_run_length_days": float(np.mean(run_lengths)) if run_lengths else None,
            "median_run_length_days": float(np.median(run_lengths)) if run_lengths else None,
        },
        "primary_judgment_review": _build_primary_judgment_review(
            semantic_proxy=semantic_proxy,
            turning_points=turning,
            label_review=label_quality_candidate_review,
        ),
        "market_state_axis_review": _build_market_state_axis_review(
            merged=merged,
            actual_turn_dates=actual_turn_dates,
            predicted_turn_dates=predicted_turn_dates,
            config=config,
        ),
        "label_quality_candidate_review": dict(label_quality_candidate_review),
        "low_confidence": dict(low_conf),
        "confidence_summary": dict(confidence_summary),
        "confidence_calibration": dict(confidence_calibration),
        "confidence_system_review": _build_confidence_system_review(
            frame=merged,
            actual_turn_dates=actual_turn_dates,
            config=config,
            confidence_summary=confidence_summary,
            confidence_calibration=confidence_calibration,
        ),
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


def _build_multi_index_confidence_system_review(by_symbol_report: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    driver_counts: dict[str, int] = {}
    p50_values: list[float] = []
    p90_values: list[float] = []
    raw_low_rates: list[float] = []
    calibrated_low_rates: list[float] = []
    ece_values: list[float] = []
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        review = payload.get("confidence_system_review")
        if not isinstance(review, dict):
            continue
        distribution = review.get("distribution_review") if isinstance(review.get("distribution_review"), dict) else {}
        calibration = review.get("calibration_review") if isinstance(review.get("calibration_review"), dict) else {}
        profile = review.get("low_confidence_profile") if isinstance(review.get("low_confidence_profile"), dict) else {}
        diagnosis = review.get("diagnosis") if isinstance(review.get("diagnosis"), dict) else {}
        driver = str(diagnosis.get("main_driver") or "unknown")
        driver_counts[driver] = int(driver_counts.get(driver, 0) + 1)
        for target, value in (
            (p50_values, distribution.get("p50")),
            (p90_values, distribution.get("p90")),
            (raw_low_rates, distribution.get("lt_threshold_rate")),
            (calibrated_low_rates, calibration.get("calibrated_low_confidence_rate")),
            (ece_values, calibration.get("ece_proxy")),
        ):
            parsed = _safe_float(value)
            if parsed is not None:
                target.append(float(parsed))
        rows.append(
            {
                "index_symbol": str(symbol),
                "sample_count": distribution.get("sample_count"),
                "p50": distribution.get("p50"),
                "p90": distribution.get("p90"),
                "lt_validation_threshold_rate": distribution.get("lt_threshold_rate"),
                "calibrated_low_confidence_rate": calibration.get("calibrated_low_confidence_rate"),
                "ece_proxy": calibration.get("ece_proxy"),
                "overconfidence_rate": calibration.get("overconfidence_rate"),
                "underconfidence_rate": calibration.get("underconfidence_rate"),
                "main_driver": driver,
                "low_confidence_semantic_mismatch_rate": profile.get("semantic_mismatch_rate"),
                "low_confidence_turn_overlap_rate": profile.get("turn_overlap_rate"),
                "low_confidence_medium_volatility_rate": profile.get("medium_volatility_rate"),
                "low_confidence_high_position_rate": profile.get("high_position_rate"),
                "low_confidence_short_run_context_rate": profile.get("short_run_context_rate"),
                "isolated_low_confidence_rate": profile.get("isolated_low_confidence_rate"),
            }
        )
    return {
        "status": "candidate_observing" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "index_count": int(len(rows)),
        "by_index": rows,
        "driver_counts": driver_counts,
        "p50_mean": float(np.mean(p50_values)) if p50_values else None,
        "p90_mean": float(np.mean(p90_values)) if p90_values else None,
        "lt_validation_threshold_rate_mean": float(np.mean(raw_low_rates)) if raw_low_rates else None,
        "calibrated_low_confidence_rate_mean": (
            float(np.mean(calibrated_low_rates)) if calibrated_low_rates else None
        ),
        "confidence_ece_proxy_mean": float(np.mean(ece_values)) if ece_values else None,
        "human_read": "跨指数看置信度是否整体挤在低位，以及低置信主因是否集中在同一类错配/转折/波动画像。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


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
    low_vol_absorption_rates = [
        _safe_float(
            ((payload.get("label_quality_candidate_review") or {}).get("low_volatility_absorption") or {}).get(
                "proxy_mismatch_rate_within_predicted_low_volatility"
            )
        )
        for payload in ok_reports
    ]
    low_vol_absorption_rates = [value for value in low_vol_absorption_rates if value is not None]
    short_run_rates = [
        _safe_float(
            ((payload.get("label_quality_candidate_review") or {}).get("state_persistence") or {}).get(
                "short_run_le_2d_rate"
            )
        )
        for payload in ok_reports
    ]
    short_run_rates = [value for value in short_run_rates if value is not None]
    smoothing_semantic_deltas = [
        _safe_float(
            ((payload.get("label_quality_candidate_review") or {}).get("smoothing_candidate") or {}).get(
                "semantic_agreement_delta"
            )
        )
        for payload in ok_reports
    ]
    smoothing_semantic_deltas = [value for value in smoothing_semantic_deltas if value is not None]
    smoothing_flip_deltas = [
        _safe_float(
            ((payload.get("label_quality_candidate_review") or {}).get("smoothing_candidate") or {}).get(
                "flip_rate_delta"
            )
        )
        for payload in ok_reports
    ]
    smoothing_flip_deltas = [value for value in smoothing_flip_deltas if value is not None]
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
        "label_quality_low_volatility_absorption_mismatch_rate_mean": (
            float(np.mean(low_vol_absorption_rates)) if low_vol_absorption_rates else None
        ),
        "label_quality_short_run_le_2d_rate_mean": (
            float(np.mean(short_run_rates)) if short_run_rates else None
        ),
        "label_quality_smoothing_semantic_delta_mean": (
            float(np.mean(smoothing_semantic_deltas)) if smoothing_semantic_deltas else None
        ),
        "label_quality_smoothing_flip_rate_delta_mean": (
            float(np.mean(smoothing_flip_deltas)) if smoothing_flip_deltas else None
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
    report["market_sector_state_framework_review"] = _build_market_sector_state_framework_review(
        by_index_symbol=by_index_symbol,
        market_breadth_confirmation=market_breadth_confirmation,
    )
    report["multi_index_axis_consensus_review"] = _build_multi_index_axis_consensus_review(by_index_symbol)
    report["confidence_system_review"] = _build_multi_index_confidence_system_review(by_index_symbol)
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
