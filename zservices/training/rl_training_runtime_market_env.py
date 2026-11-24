"""
文件路径：zservices/training/rl_training_runtime_market_env.py
文件名：rl_training_runtime_market_env.py
文件职责：
- 收口 `rl_training_runtime.py` 中 market_env 特征帧构建/挂接相关纯 helper；
- 保持 `zservices/training/rl_training_runtime.py` 作为正式训练入口；
- 只承载 market_env 事实特征整理逻辑，不直接执行训练。

正式优先读取的 market_env 日级事实缓存：
- 最新指针：`runtime_data/market_env_daily_facts_last.json`
- 数据目录：`runtime_data/market_env_daily_facts/`
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex, SupportsInt, cast

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import RL_TRAINING_CALENDAR_VERSION
from zservices.market_env.daily_facts_runtime import (
    MARKET_ENV_DAILY_FACTS_LAST_PATH,
    _validate_market_env_trade_date_coverage,
    build_market_env_daily_facts_frame_for_model_version,
    is_bound_market_env_coverage_missing_tail,
    load_bound_market_env_daily_facts_frame,
    load_market_env_daily_facts_frame,
    resolve_active_market_env_model_context,
    resolve_market_env_model_context,
    resolve_market_env_model_context_for_as_of,
)

READONLY_MARKET_ENV_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    json.JSONDecodeError,
    RuntimeError,
    TypeError,
    ValueError,
    OverflowError,
    AttributeError,
    KeyError,
    IndexError,
)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]
_BOUND_RAW_MARKET_INDEX: ContextVar[Mapping[str, pd.DataFrame] | None] = ContextVar(
    "bound_raw_market_index", default=None,
)


def resolve_market_env_feature_range_start(
    min_trade_date: object,
    lookback_days: int,
) -> pd.Timestamp:
    """Return the earliest date required by the serving MarketEnv feature builder."""
    return pd.Timestamp(str(min_trade_date)).normalize() - pd.Timedelta(
        days=max(90, int(lookback_days) * 2)
    )


class _MarketEnvDataManagerLike(Protocol):
    def load_index_data(
        self,
        symbol: str,
        *,
        start_date: str,
        end_date: str,
        with_indicators: bool,
    ) -> pd.DataFrame | None: ...


class _MarketEnvServiceLike(Protocol):
    config: object
    _is_model_loaded: bool

    def load_model(self, model_path: str, *, version: str) -> None: ...
    def extract_market_features(self, *, index_data: pd.DataFrame, timestamp: datetime) -> object: ...
    def is_model_trained(self) -> bool: ...
    def _predict_with_model(self, features: object) -> object: ...
    def _normalize_probability_distribution(self, value: object, *, preferred_env: object = None) -> object: ...


def _int_or_default(value: object, default: int = 0) -> int:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsInt, SupportsIndex)):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _float_or_default(value: object, default: float = 0.0) -> float:
    try:
        if not isinstance(value, str | bytes | bytearray | SupportsFloat | SupportsIndex):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _coerce_trade_date_series(df: pd.DataFrame) -> pd.Series:
    if "trade_date" in df.columns:
        return pd.to_datetime(df["trade_date"], errors="coerce").dt.normalize()
    if "date" in df.columns:
        return pd.to_datetime(df["date"], errors="coerce").dt.normalize()
    if isinstance(df.index, pd.DatetimeIndex):
        return pd.Series(pd.to_datetime(df.index, errors="coerce").normalize(), index=df.index)
    return pd.Series(pd.NaT, index=df.index)


def _symbol_map_trade_date_bounds(
    symbol_map: Mapping[str, pd.DataFrame] | None,
) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """Resolve symbol-map bounds from explicit date fields before the index."""
    bounds: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    for frame in (symbol_map or {}).values():
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            continue
        dates = _coerce_trade_date_series(frame).dropna()
        if dates.empty:
            continue
        bounds.append((pd.Timestamp(dates.min()), pd.Timestamp(dates.max())))
    if not bounds:
        return None
    return min(start for start, _ in bounds), max(end for _, end in bounds)


def _build_market_env_default_feature_row() -> dict[str, float]:
    from share.contracts.market_env_contracts import (
        D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
        build_market_env_probability_observation_features,
    )

    values = build_market_env_probability_observation_features(
        probability_distribution=None,
        market_env_confidence=0.0,
        market_trend_direction="sideways",
        market_volatility_state="medium",
    )
    return {
        str(name): float(values[idx])
        for idx, name in enumerate(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES)
    }


def _resolve_active_market_env_version_id(*, as_of_date: str = "") -> str:
    if str(as_of_date or "").strip():
        try:
            pit_context = resolve_market_env_model_context_for_as_of(str(as_of_date))
            if str(pit_context.get("status") or "") != "ready":
                return ""
            return str(pit_context.get("model_version_id") or "")
        except READONLY_MARKET_ENV_EXCEPTIONS:
            return ""
    try:
        from zservices.market_env.daily_facts_runtime import resolve_active_market_env_model_context

        current = resolve_active_market_env_model_context()
        if str(current.get("status") or "") != "ready":
            return ""
        return str(current.get("model_version_id") or "")
    except READONLY_MARKET_ENV_EXCEPTIONS:
        return ""


def _load_market_env_service_for_version(
    *,
    version_id: str | None,
    cache: dict[str, _MarketEnvServiceLike],
) -> _MarketEnvServiceLike:
    cache_key = str(version_id or "__missing_active_model__")
    if cache_key in cache:
        return cache[cache_key]
    from zservices.market_env.market_env_judge_service import MarketEnvJudgeFactory

    service = MarketEnvJudgeFactory().create_market_env_judge(
        config={"model_version": str(version_id or "missing_active_model")}
    )
    if version_id:
        model_path = f"models/registry/models/{version_id}.pkl"
        try:
            service.load_model(model_path, version=str(version_id))
        except READONLY_MARKET_ENV_EXCEPTIONS:
            pass
    service_typed = cast(_MarketEnvServiceLike, service)
    cache[cache_key] = service_typed
    return service_typed


def _build_market_env_preflight_summary(
    *,
    symbol_map: dict[str, pd.DataFrame],
    index_symbol: str,
    lookback_days: int,
    model_version_id: str | None = None,
) -> JsonDict:
    pointer_path = str(MARKET_ENV_DAILY_FACTS_LAST_PATH).replace("\\", "/")
    summary: JsonDict = {
        "ready": False,
        "status": "symbol_map_empty",
        "reason": "symbol_map_empty",
        "index_symbol": str(index_symbol),
        "lookback_days": int(lookback_days),
        "pointer_path": str(pointer_path),
        "data_path": "",
        "schema_version": "",
        "model_version_id": "",
        "feature_profile": "",
        "feature_count": 0,
        "model_training_sample_start_date": "",
        "model_training_sample_end_date": "",
        "model_training_sample_dates_source": "",
        "cache_trade_date_max": "",
        "required_range_start": "",
        "required_range_end": "",
    }
    if not any(isinstance(df, pd.DataFrame) and not df.empty for df in (symbol_map or {}).values()):
        return summary
    bounds = _symbol_map_trade_date_bounds(symbol_map)
    if bounds is None:
        summary["status"] = "symbol_map_trade_date_missing"
        summary["reason"] = "symbol_map_trade_date_missing"
        return summary
    min_dt, max_dt = bounds
    start_date = resolve_market_env_feature_range_start(
        min_dt, int(lookback_days)
    ).strftime("%Y-%m-%d")
    end_date = pd.Timestamp(max_dt).normalize().strftime("%Y-%m-%d")
    summary["required_range_start"] = str(start_date)
    summary["required_range_end"] = str(end_date)

    bound_version_id = str(model_version_id or "").strip()
    ctx = (
        resolve_market_env_model_context(bound_version_id)
        if bound_version_id
        else resolve_active_market_env_model_context()
    )
    summary["status"] = str(ctx.get("status") or "missing_active_model")
    summary["reason"] = str(ctx.get("reason") or summary["status"])
    summary["model_version_id"] = str(ctx.get("model_version_id") or "")
    summary["feature_profile"] = str(ctx.get("model_feature_profile") or "")
    summary["feature_count"] = _int_or_default(ctx.get("model_feature_count"), 0)
    summary["model_training_sample_start_date"] = str(ctx.get("model_training_sample_start_date") or "")
    summary["model_training_sample_end_date"] = str(ctx.get("model_training_sample_end_date") or "")
    summary["model_training_sample_dates_source"] = str(ctx.get("model_training_sample_dates_source") or "")
    if str(ctx.get("status") or "") != "ready":
        return summary

    if bound_version_id:
        _, diag = load_bound_market_env_daily_facts_frame(
            index_symbol=str(index_symbol),
            model_version_id=str(ctx.get("model_version_id") or ""),
            required_start_date=str(start_date),
            required_end_date=str(end_date),
            validate_trade_date_coverage=True,
        )
    else:
        _, diag = load_market_env_daily_facts_frame(
            index_symbol=str(index_symbol),
            model_version_id=str(ctx.get("model_version_id") or ""),
            lookback_days=int(lookback_days),
            required_start_date=str(start_date),
            required_end_date=str(end_date),
        )
    status = str(diag.get("status") or "missing_cache")
    summary.update(
        {
            "ready": bool(status == "ready"),
            "status": str(status),
            "reason": str(diag.get("reason") or ("" if status == "ready" else status)),
            "schema_version": str(diag.get("schema_version") or ""),
            "pointer_path": str(diag.get("pointer_path") or pointer_path),
            "data_path": str(diag.get("path") or ""),
            "cache_trade_date_max": str(diag.get("trade_date_max") or ""),
        }
    )
    return summary


def _reconcile_market_env_preflight_effective_state(
    *,
    preflight: Mapping[str, object] | None,
    frame_diag: Mapping[str, object] | None,
) -> JsonDict:
    out = dict(preflight or {})
    diag = frame_diag if isinstance(frame_diag, dict) else {}

    cache_ready = bool(out.get("ready"))
    cache_status = str(out.get("status") or "")
    cache_reason = str(out.get("reason") or "")
    out["cache_ready"] = bool(cache_ready)
    out["cache_status"] = str(cache_status)
    out["cache_reason"] = str(cache_reason)

    effective_source = str(diag.get("cache_source") or "").strip()
    effective_trade_date_min = str(diag.get("feature_trade_date_min") or "").strip()
    effective_trade_date_max = str(diag.get("feature_trade_date_max") or "").strip()
    required_range_start = str(out.get("required_range_start") or "").strip()
    required_range_end = str(out.get("required_range_end") or "").strip()

    def _covers(lower: str, upper: str, req_lower: str, req_upper: str) -> bool:
        if not lower or not upper or not req_lower or not req_upper:
            return False
        return bool(lower <= req_lower and upper >= req_upper)

    if effective_source == "bound_market_env_daily_facts":
        model_version_id = str(out.get("model_version_id") or "").strip()
        # The bound loader checks the full source before slicing trading rows.
        effective_ready = bool(
            cache_ready
            and cache_status == "ready"
            and diag.get("status") == "ready"
            and model_version_id
            and diag.get("model_version_id") == model_version_id
            and required_range_start
            and required_range_end
            and diag.get("requested_start_date") == required_range_start
            and diag.get("requested_end_date") == required_range_end
            and _int_or_default(diag.get("feature_rows_built")) > 0
            and effective_trade_date_min
            and effective_trade_date_max
            and required_range_start
            <= effective_trade_date_min
            <= effective_trade_date_max
            <= required_range_end
        )
    elif effective_source == "bound_market_env_run_local_rebuild":
        model_version_id = str(out.get("model_version_id") or "").strip()
        source_min = str(diag.get("source_trade_date_min") or "").strip()
        source_max = str(diag.get("source_trade_date_max") or "").strip()
        effective_ready = bool(
            diag.get("status") == "ready"
            and model_version_id
            and diag.get("model_version_id") == model_version_id
            and diag.get("requested_start_date") == required_range_start
            and diag.get("requested_end_date") == required_range_end
            and source_min
            and source_max
            and source_min <= required_range_start
            and source_max >= required_range_end
            and _int_or_default(diag.get("feature_rows_built")) > 0
            and effective_trade_date_min
            and effective_trade_date_max
            and required_range_start <= effective_trade_date_min
            and effective_trade_date_min <= effective_trade_date_max <= required_range_end
        )
    else:
        effective_ready = bool(
            effective_source
            and _covers(
                effective_trade_date_min,
                effective_trade_date_max,
                required_range_start,
                required_range_end,
            )
        )
    failure_status = str(diag.get("status") or cache_status or "attention")
    if failure_status == "ready":
        failure_status = "effective_range_not_covered"
    out["effective_source"] = str(effective_source)
    out["effective_trade_date_min"] = str(effective_trade_date_min)
    out["effective_trade_date_max"] = str(effective_trade_date_max)
    out["effective_ready"] = bool(effective_ready)
    out["effective_status"] = "ready" if effective_ready else failure_status
    out["effective_reason"] = "" if effective_ready else str(diag.get("reason") or cache_reason or failure_status)
    return out


def _resolve_fine_market_env_feature_frame(
    *,
    fine_map: dict[str, pd.DataFrame],
    broad_market_env_frame: pd.DataFrame | None,
    market_env_data_manager: object,
    market_env_service: object,
    market_env_index_symbol: str,
    market_env_lookback_days: int,
    market_env_model_version_id: str = "",
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    allow_bound_facts_tail_rebuild: bool = False,
) -> tuple[pd.DataFrame | None, JsonDict]:
    fine_frame = broad_market_env_frame
    fine_frame_diag: JsonDict = {"reused_broad_frame": False}
    fine_bounds = _symbol_map_trade_date_bounds(fine_map)
    fine_min_dt = fine_bounds[0].normalize() if fine_bounds is not None else None
    fine_max_dt = fine_bounds[1].normalize() if fine_bounds is not None else None
    if (
        fine_frame is not None
        and not fine_frame.empty
        and fine_min_dt is not None
        and fine_max_dt is not None
        and pd.Timestamp(fine_frame.index.min()).normalize() <= fine_min_dt
        and pd.Timestamp(fine_frame.index.max()).normalize() >= fine_max_dt
    ):
        fine_frame_diag["reused_broad_frame"] = True
        return fine_frame, fine_frame_diag
    return _build_market_env_feature_frame_for_symbol_map(
        symbol_map=fine_map,
        data_manager=cast(_MarketEnvDataManagerLike, market_env_data_manager),
        market_env_service=cast(_MarketEnvServiceLike, market_env_service),
        index_symbol=str(market_env_index_symbol),
        lookback_days=int(market_env_lookback_days),
        market_env_model_version_id=str(market_env_model_version_id),
        enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
        enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
        allow_bound_facts_tail_rebuild=allow_bound_facts_tail_rebuild,
    )


def _predict_market_env_feature_row(
    *,
    market_env_service: _MarketEnvServiceLike,
    index_window: pd.DataFrame,
    timestamp: datetime,
) -> dict[str, float]:
    from share.contracts.market_env_contracts import (
        D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
        MarketEnvJudgeOutputContract,
        build_market_env_axis_probability_read,
        build_market_env_probability_observation_features,
    )
    from share.types.market_environment_types import MarketEnvironment, TrendDirection, VolatilityState

    default_row = _build_market_env_default_feature_row()
    try:
        features = market_env_service.extract_market_features(
            index_data=index_window,
            timestamp=timestamp,
        )
        if not (
            bool(getattr(market_env_service, "_is_model_loaded", False))
            and bool(market_env_service.is_model_trained())
        ):
            return dict(default_row)
        prediction_result = _dict_or_empty(market_env_service._predict_with_model(features))  # noqa: SLF001
        probability_distribution = cast(
            dict[MarketEnvironment, float],
            market_env_service._normalize_probability_distribution(  # noqa: SLF001
                prediction_result.get("probability_distribution"),
                preferred_env=prediction_result.get("environment"),
            ),
        )
        probability_distribution_payload = {
            str(getattr(env, "value", env)): float(prob)
            for env, prob in dict(probability_distribution or {}).items()
        }
        axis_read = build_market_env_axis_probability_read(cast(Mapping[object, object], probability_distribution_payload))
        state = MarketEnvJudgeOutputContract(
            environment=cast(MarketEnvironment, prediction_result["environment"]),
            confidence=_float_or_default(axis_read.get("probability_combined_confidence"), 0.0),
            probability_distribution=probability_distribution,
            volatility_state=cast(VolatilityState, prediction_result["volatility_state"]),
            trend_direction=cast(TrendDirection, prediction_result["trend_direction"]),
            trend_strength=_float_or_default(prediction_result.get("trend_strength"), 0.0),
            timestamp=timestamp,
            processing_time_ms=_float_or_default(prediction_result.get("processing_time_ms"), 0.0),
            model_version=getattr(getattr(market_env_service, "config", None), "model_version", None),
        )
        values = build_market_env_probability_observation_features(
            probability_distribution=cast(Mapping[object, object], probability_distribution_payload),
            market_env_confidence=float(state.confidence),
            market_trend_direction=getattr(state.trend_direction, "value", str(state.trend_direction)),
            market_volatility_state=getattr(state.volatility_state, "value", str(state.volatility_state)),
        )
        return {
            str(name): float(values[idx])
            for idx, name in enumerate(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES)
        }
    except READONLY_MARKET_ENV_EXCEPTIONS:
        return dict(default_row)


def _parse_market_env_probability_distribution(value: object) -> dict[str, float] | None:
    raw = value
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (json.JSONDecodeError, TypeError, ValueError):
            return None
    if not isinstance(raw, dict):
        return None
    out: dict[str, float] = {}
    for key, item in raw.items():
        try:
            val = float(item)
        except (TypeError, ValueError, OverflowError):
            continue
        if pd.notna(val):
            out[str(key)] = float(val)
    return out or None


def _ensure_market_env_probability_feature_columns(frame: pd.DataFrame) -> pd.DataFrame:
    from share.contracts.market_env_contracts import (
        D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
        build_market_env_probability_observation_features,
    )

    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return frame
    if set(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES).issubset(set(frame.columns)):
        return frame
    out = frame.copy()
    rows: list[dict[str, float]] = []
    probability_column = next(
        (
            col
            for col in (
                "market_env_probability_distribution_json",
                "market_env_probability_distribution",
                "probability_distribution",
            )
            if col in out.columns
        ),
        "",
    )
    for _, row in out.iterrows():
        distribution = (
            _parse_market_env_probability_distribution(row.get(probability_column))
            if probability_column
            else None
        )
        values = build_market_env_probability_observation_features(
            probability_distribution=cast(Mapping[object, object] | None, distribution),
            market_env_confidence=row.get("market_env_confidence"),
            market_trend_direction=row.get("market_trend_direction"),
            market_volatility_state=row.get("market_volatility_state"),
            drawdown_from_60d_high=row.get("drawdown_from_60d_high"),
            rally_from_60d_low=row.get("rally_from_60d_low"),
        )
        rows.append(
            {
                str(name): float(values[idx])
                for idx, name in enumerate(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES)
            }
        )
    feature_frame = pd.DataFrame(rows, index=out.index)
    for col in D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES:
        out[str(col)] = pd.to_numeric(feature_frame[str(col)], errors="coerce").fillna(0.0)
    return out


def _ensure_raw_market_feature_columns(frame: pd.DataFrame) -> pd.DataFrame:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_MARKET_FEATURE_NAMES

    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return frame
    if set(D1_MARKET_ENV_RAW_MARKET_FEATURE_NAMES).issubset(set(frame.columns)):
        return frame
    out = frame.copy()
    close = pd.to_numeric(out.get("close", pd.Series(np.nan, index=out.index)), errors="coerce")
    volume = pd.to_numeric(out.get("volume", pd.Series(np.nan, index=out.index)), errors="coerce")
    ret = close.pct_change()
    ma20 = close.rolling(window=20, min_periods=1).mean()
    high60 = close.rolling(window=60, min_periods=1).max()
    low60 = close.rolling(window=60, min_periods=1).min()
    volume_ma20 = volume.rolling(window=20, min_periods=2).mean()
    values = {
        "market_index_ret_5d": close.pct_change(5),
        "market_index_ret_20d": close.pct_change(20),
        "market_index_vol_20d": ret.rolling(window=20, min_periods=2).std(ddof=0),
        "market_index_volume_ratio_20d": (volume / volume_ma20.replace(0.0, np.nan)),
        "market_index_above_ma20": (close > ma20).astype(float),
        "market_index_drawdown_60d": (close / high60.replace(0.0, np.nan)) - 1.0,
        "market_index_rally_60d": (close / low60.replace(0.0, np.nan)) - 1.0,
    }
    for col in D1_MARKET_ENV_RAW_MARKET_FEATURE_NAMES:
        raw_value = values.get(str(col))
        if isinstance(raw_value, pd.Series):
            series = raw_value
        else:
            series = pd.Series(0.0, index=out.index)
        out[str(col)] = pd.to_numeric(series, errors="coerce").fillna(0.0).astype(float)
    return out


def _parse_market_breadth_history_day(path: Path, payload: Mapping[str, object] | None = None) -> str:
    payload = payload if isinstance(payload, dict) else {}
    raw = str(payload.get("source_trade_date") or payload.get("as_of_date") or "").strip()
    if not raw:
        raw = str(path.stem).split("_", 1)[0]
    day = raw.replace("-", "")[:8]
    if len(day) != 8 or not day.isdigit():
        return ""
    return f"{day[:4]}-{day[4:6]}-{day[6:8]}"


def _load_raw_breadth_feature_frame(
    *,
    history_dir: str | Path = Path("runtime_data") / "market_breadth_daily_history",
) -> tuple[pd.DataFrame, JsonDict]:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_BREADTH_FEATURE_NAMES

    root = Path(history_dir)
    if not root.exists() or not root.is_dir():
        return pd.DataFrame(), {
            "status": "missing_history_dir",
            "raw_breadth_history_dir": root.as_posix(),
            "raw_breadth_rows": 0,
        }
    rows: JsonRows = []
    for path in sorted(root.glob("*_market_breadth_daily.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        day = _parse_market_breadth_history_day(path, payload)
        if not day:
            continue
        rows.append(
            {
                "trade_date": pd.Timestamp(day).normalize(),
                "market_breadth_ratio": payload.get("breadth"),
                "market_breadth_5d_avg": payload.get("breadth_5d_avg"),
                "market_breadth_up_count": payload.get("up_count"),
                "market_breadth_down_count": payload.get("down_count"),
                "market_breadth_missing_flag": 0.0,
            }
        )
    if not rows:
        return pd.DataFrame(), {
            "status": "empty_history",
            "raw_breadth_history_dir": root.as_posix(),
            "raw_breadth_rows": 0,
        }
    frame = pd.DataFrame(rows).dropna(subset=["trade_date"]).sort_values("trade_date")
    frame = frame.drop_duplicates(subset=["trade_date"], keep="last").set_index("trade_date")
    for col in D1_MARKET_ENV_RAW_BREADTH_FEATURE_NAMES:
        frame[str(col)] = pd.to_numeric(frame.get(str(col), 0.0), errors="coerce")
    frame["market_breadth_missing_flag"] = pd.to_numeric(
        frame["market_breadth_missing_flag"],
        errors="coerce",
    ).fillna(0.0)
    return frame[list(D1_MARKET_ENV_RAW_BREADTH_FEATURE_NAMES)], {
        "status": "ready",
        "raw_breadth_history_dir": root.as_posix(),
        "raw_breadth_rows": int(len(frame)),
        "raw_breadth_trade_date_min": str(frame.index.min().date()) if len(frame.index) else "",
        "raw_breadth_trade_date_max": str(frame.index.max().date()) if len(frame.index) else "",
    }


def _attach_raw_breadth_features(
    *,
    market_env_frame: pd.DataFrame,
    raw_breadth_frame: pd.DataFrame,
) -> pd.DataFrame:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_BREADTH_FEATURE_NAMES

    if not isinstance(market_env_frame, pd.DataFrame) or market_env_frame.empty:
        return market_env_frame
    out = market_env_frame.copy()
    if raw_breadth_frame is None or getattr(raw_breadth_frame, "empty", True):
        for col in D1_MARKET_ENV_RAW_BREADTH_FEATURE_NAMES:
            out[str(col)] = 1.0 if str(col) == "market_breadth_missing_flag" else 0.0
        return out
    aligned = raw_breadth_frame.reindex(pd.DatetimeIndex(out.index))
    missing = aligned[list(D1_MARKET_ENV_RAW_BREADTH_FEATURE_NAMES)].isna().all(axis=1)
    for col in D1_MARKET_ENV_RAW_BREADTH_FEATURE_NAMES:
        series = aligned[str(col)] if str(col) in aligned.columns else pd.Series(np.nan, index=out.index)
        out[str(col)] = pd.to_numeric(series, errors="coerce").fillna(0.0).astype(float)
    out["market_breadth_missing_flag"] = missing.astype(float)
    return out


@contextmanager
def use_bound_raw_market_index(frames: Mapping[str, pd.DataFrame]) -> Iterator[None]:
    token = _BOUND_RAW_MARKET_INDEX.set({**(_BOUND_RAW_MARKET_INDEX.get() or {}), **frames})
    try:
        yield
    finally:
        _BOUND_RAW_MARKET_INDEX.reset(token)


def _load_raw_market_index_frame(
    *,
    data_manager: _MarketEnvDataManagerLike,
    index_symbol: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    bound = (_BOUND_RAW_MARKET_INDEX.get() or {}).get(index_symbol)
    if bound is not None:
        return bound.loc[start_date:end_date].copy()
    idx = data_manager.load_index_data(
        str(index_symbol),
        start_date=str(start_date),
        end_date=str(end_date),
        with_indicators=False,
    )
    if idx is None or getattr(idx, "empty", True):
        return pd.DataFrame()
    work = idx.copy()
    trade_dates = _coerce_trade_date_series(work)
    work = work.assign(__trade_date__=trade_dates.values)
    work = work.loc[work["__trade_date__"].notna()].copy()
    if work.empty:
        return pd.DataFrame()
    work = work.sort_values("__trade_date__").drop_duplicates(subset="__trade_date__", keep="last")
    work = work.set_index(pd.to_datetime(work["__trade_date__"], errors="coerce").dt.normalize()).sort_index()
    work = work.loc[work.index.notna()].copy()
    return work


def _load_raw_market_feature_frame(
    *,
    data_manager: _MarketEnvDataManagerLike,
    index_symbol: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    return _ensure_raw_market_feature_columns(_load_raw_market_index_frame(
        data_manager=data_manager, index_symbol=index_symbol, start_date=start_date, end_date=end_date,
    ))


def _attach_raw_market_features(
    *,
    market_env_frame: pd.DataFrame,
    raw_market_frame: pd.DataFrame,
) -> pd.DataFrame:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_MARKET_FEATURE_NAMES

    out = market_env_frame.copy() if isinstance(market_env_frame, pd.DataFrame) else pd.DataFrame()
    if out.empty or raw_market_frame is None or getattr(raw_market_frame, "empty", True):
        return _ensure_raw_market_feature_columns(out)
    raw = _ensure_raw_market_feature_columns(raw_market_frame)
    raw_cols = [str(col) for col in D1_MARKET_ENV_RAW_MARKET_FEATURE_NAMES]
    aligned = raw.reindex(pd.DatetimeIndex(out.index))[raw_cols].ffill()
    for col in raw_cols:
        aligned_col = aligned[str(col)] if str(col) in aligned.columns else pd.Series(0.0, index=out.index)
        out[str(col)] = pd.to_numeric(aligned_col, errors="coerce").fillna(0.0).astype(float)
    return out


def _build_market_env_feature_frame(
    *,
    index_df: pd.DataFrame,
    market_env_service: _MarketEnvServiceLike,
    lookback_days: int,
) -> tuple[pd.DataFrame, JsonDict]:
    work = index_df.copy()
    trade_dates = _coerce_trade_date_series(work)
    work = work.assign(__trade_date__=trade_dates.values)
    work = work.loc[work["__trade_date__"].notna()].copy()
    if work.empty:
        return pd.DataFrame(), {
            "rows_total": 0,
            "active_model_rows": 0,
            "fallback_rows": 0,
            "active_model_rows_semantics": "rows_using_active_market_env_model_features",
            "active_model_rows_human_read": "这些行已经使用当前 active market_env 模型特征。",
            "fallback_rows_semantics": "rows_using_default_readback_features_only",
            "fallback_rows_human_read": "这些行只用了默认读板特征，通常因为 lookback 不足或 active 模型事实尚未进入该行。",
            "active_model_version_id": "",
            "active_model_loaded": False,
        }
    work = work.sort_values("__trade_date__").drop_duplicates(subset="__trade_date__", keep="last")
    rows: JsonRows = []
    lookback = max(20, int(lookback_days))
    default_row = _build_market_env_default_feature_row()
    active_version_id = _resolve_active_market_env_version_id()
    service_cache: dict[str, _MarketEnvServiceLike] = {}
    active_service = _load_market_env_service_for_version(
        version_id=active_version_id or None,
        cache=service_cache,
    )
    active_model_rows = 0
    fallback_rows = 0
    for idx in range(len(work)):
        end_ts = pd.Timestamp(work["__trade_date__"].iloc[idx]).to_pydatetime()
        start_idx = max(0, int(idx) - int(lookback) + 1)
        window = work.iloc[start_idx : idx + 1].copy()
        window["trade_date"] = pd.to_datetime(window["__trade_date__"]).dt.strftime("%Y%m%d")
        trade_date = pd.Timestamp(work["__trade_date__"].iloc[idx]).normalize()
        feature_row = (
            _predict_market_env_feature_row(
                market_env_service=active_service if active_service is not None else market_env_service,
                index_window=window,
                timestamp=end_ts,
            )
            if len(window) >= 20
            else dict(default_row)
        )
        if len(window) >= 20 and active_version_id:
            active_model_rows += 1
        else:
            fallback_rows += 1
        rows.append(
            {
                "trade_date": trade_date,
                "market_env_model_version_id": str(active_version_id or ""),
                **feature_row,
            }
        )
    out = pd.DataFrame(rows)
    if out.empty:
        return out, {
            "rows_total": 0,
            "active_model_rows": int(active_model_rows),
            "fallback_rows": int(fallback_rows),
            "active_model_rows_semantics": "rows_using_active_market_env_model_features",
            "active_model_rows_human_read": "这些行已经使用当前 active market_env 模型特征。",
            "fallback_rows_semantics": "rows_using_default_readback_features_only",
            "fallback_rows_human_read": "这些行只用了默认读板特征，通常因为 lookback 不足或 active 模型事实尚未进入该行。",
            "active_model_version_id": str(active_version_id or ""),
            "active_model_loaded": bool(active_version_id),
        }
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="coerce").dt.normalize()
    out = out.dropna(subset=["trade_date"]).drop_duplicates(subset="trade_date", keep="last")
    out = out.set_index("trade_date").sort_index()
    return out, {
        "rows_total": int(len(out)),
        "active_model_rows": int(active_model_rows),
        "fallback_rows": int(fallback_rows),
        "active_model_rows_semantics": "rows_using_active_market_env_model_features",
        "active_model_rows_human_read": "这些行已经使用当前 active market_env 模型特征。",
        "fallback_rows_semantics": "rows_using_default_readback_features_only",
        "fallback_rows_human_read": "这些行只用了默认读板特征，通常因为 lookback 不足或 active 模型事实尚未进入该行。",
        "active_model_version_id": str(active_version_id or ""),
        "active_model_loaded": bool(active_version_id),
    }


def _align_symbol_map_to_market_calendar(
    *,
    symbol_map: dict[str, pd.DataFrame],
    market_env_frame: pd.DataFrame,
    preserve_symbol_history: bool = False,
) -> tuple[dict[str, pd.DataFrame], JsonDict]:
    """Align every symbol to one market calendar without inventing a tradable bar.

    The seat environment advances by row offset.  A suspended symbol therefore cannot
    keep its shorter native index: after a missing date it would otherwise read a later
    real bar than the other slots at the same environment step.  Synthetic rows are
    forward-filled from already-known facts for mark-to-market only and have zero volume,
    so the canonical tradability check rejects them.
    """
    if not isinstance(market_env_frame, pd.DataFrame) or len(market_env_frame.index) == 0:
        return dict(symbol_map), {"status": "skipped", "reason": "market_calendar_empty"}

    try:
        market_calendar = pd.DatetimeIndex(pd.to_datetime(market_env_frame.index, errors="coerce"))
    except (TypeError, ValueError, OverflowError):
        return dict(symbol_map), {"status": "skipped", "reason": "market_calendar_invalid"}
    market_calendar_valid = np.asarray(market_calendar.notna(), dtype=bool)
    market_calendar = market_calendar[market_calendar_valid].normalize().drop_duplicates().sort_values()
    valid_frames = [
        df
        for df in symbol_map.values()
        if isinstance(df, pd.DataFrame) and not df.empty and isinstance(df.index, pd.DatetimeIndex)
    ]
    if market_calendar.empty or not valid_frames:
        return dict(symbol_map), {"status": "skipped", "reason": "symbol_map_empty"}

    start_dates = [pd.Timestamp(df.index.min()).normalize() for df in valid_frames]
    start = min(start_dates) if preserve_symbol_history else max(start_dates)
    end = min(
        pd.Timestamp(market_calendar.max()).normalize(),
        max(pd.Timestamp(df.index.max()).normalize() for df in valid_frames),
    )
    calendar = market_calendar[(market_calendar >= start) & (market_calendar <= end)]
    if calendar.empty:
        return dict(symbol_map), {"status": "skipped", "reason": "market_calendar_no_overlap"}

    out_map: dict[str, pd.DataFrame] = {}
    unaligned_symbols: list[str] = []
    synthetic_rows = 0
    stale_symbols = 0
    max_stale_days = 0
    for sym, raw_df in symbol_map.items():
        if not isinstance(raw_df, pd.DataFrame) or raw_df.empty:
            out_map[str(sym)] = raw_df
            unaligned_symbols.append(str(sym))
            continue
        df = raw_df.copy()
        normalized_index = pd.DatetimeIndex(pd.to_datetime(df.index, errors="coerce"))
        valid_index = np.asarray(normalized_index.notna(), dtype=bool)
        df = df.iloc[valid_index].copy()
        df.index = normalized_index[valid_index].normalize()
        df = df.loc[~df.index.duplicated(keep="last")].sort_index()
        real_index = df.index.intersection(calendar)
        if real_index.empty:
            out_map[str(sym)] = raw_df
            unaligned_symbols.append(str(sym))
            continue

        aligned = df.reindex(calendar)
        synthetic_mask = ~aligned.index.isin(real_index)
        # Only synthetic rows receive past facts.  Existing rows retain their source values.
        carried = aligned.ffill()
        if bool(np.any(synthetic_mask)):
            aligned.loc[synthetic_mask, :] = carried.loc[synthetic_mask, :]
            for activity_col in ("volume", "amount", "vol"):
                if activity_col in aligned.columns:
                    aligned.loc[synthetic_mask, activity_col] = 0.0
        real_bar = pd.Series(~synthetic_mask, index=aligned.index, dtype=bool)
        stale_days = (~real_bar).groupby(real_bar.cumsum()).cumsum().astype(int)
        aligned["rl_real_trading_bar"] = real_bar
        aligned["rl_calendar_stale_days"] = stale_days
        if preserve_symbol_history:
            for date_col in ("date", "trade_date"):
                if date_col in aligned:
                    aligned[date_col] = aligned.index
        out_map[str(sym)] = aligned
        synthesized = int(synthetic_mask.sum())
        synthetic_rows += synthesized
        stale_symbols += int(synthesized > 0)
        max_stale_days = max(max_stale_days, int(stale_days.max()) if len(stale_days) else 0)

    aligned_indexes = [
        df.index
        for df in out_map.values()
        if isinstance(df, pd.DataFrame) and not df.empty and isinstance(df.index, pd.DatetimeIndex)
    ]
    reference_index = aligned_indexes[0] if aligned_indexes else pd.DatetimeIndex([])
    index_mismatch_symbols = [
        str(sym)
        for sym, df in out_map.items()
        if not isinstance(df, pd.DataFrame)
        or df.empty
        or not isinstance(df.index, pd.DatetimeIndex)
        or not df.index.equals(reference_index)
    ]
    incomplete_symbols = sorted(set(unaligned_symbols + index_mismatch_symbols))
    return out_map, {
        "status": "aligned" if not incomplete_symbols else "blocked",
        "reason": "" if not incomplete_symbols else "symbol_calendar_alignment_incomplete",
        "alignment_version": (
            RL_TRAINING_CALENDAR_VERSION if preserve_symbol_history
            else "market_calendar_ffill_no_backfill_v1"
        ),
        "calendar_start": str(calendar.min().date()),
        "calendar_end": str(calendar.max().date()),
        "calendar_rows": int(len(calendar)),
        "symbols": int(len(out_map)),
        "synthetic_rows": int(synthetic_rows),
        "stale_symbol_count": int(stale_symbols),
        "max_calendar_stale_days": int(max_stale_days),
        "unaligned_symbol_count": int(len(incomplete_symbols)),
        "unaligned_symbols_sample": incomplete_symbols[:10],
    }


def _build_training_market_calendar_frame(
    *,
    symbol_map: dict[str, pd.DataFrame],
) -> tuple[pd.DataFrame, JsonDict]:
    """Load the canonical open-day axis independently of optional MarketEnv features."""
    valid_frames = [
        df
        for df in symbol_map.values()
        if isinstance(df, pd.DataFrame) and not df.empty and isinstance(df.index, pd.DatetimeIndex)
    ]
    if not valid_frames:
        return pd.DataFrame(), {"status": "blocked", "reason": "symbol_map_empty"}
    start_date = min(pd.Timestamp(df.index.min()).normalize() for df in valid_frames).date().isoformat()
    end_date = max(pd.Timestamp(df.index.max()).normalize() for df in valid_frames).date().isoformat()
    try:
        from zservices.trading.calendar_service import get_calendar_service

        result = get_calendar_service().get_trading_days(
            start_date=str(start_date),
            end_date=str(end_date),
        )
    except READONLY_MARKET_ENV_EXCEPTIONS as exc:
        return pd.DataFrame(), {
            "status": "blocked",
            "reason": f"trading_calendar_load_failed:{exc}",
            "range_start": str(start_date),
            "range_end": str(end_date),
        }
    calendar = pd.DatetimeIndex(pd.to_datetime(result.trading_days, errors="coerce"))
    calendar_valid = np.asarray(calendar.notna(), dtype=bool)
    calendar = calendar[calendar_valid].normalize().drop_duplicates().sort_values()
    if calendar.empty:
        return pd.DataFrame(), {
            "status": "blocked",
            "reason": str(result.error_message or "trading_calendar_empty"),
            "range_start": str(start_date),
            "range_end": str(end_date),
        }
    return pd.DataFrame(index=calendar), {
        "status": "ready",
        "source": str(result.source.value),
        "cache_hit": bool(result.cache_hit),
        "range_start": str(start_date),
        "range_end": str(end_date),
        "calendar_start": str(calendar.min().date()),
        "calendar_end": str(calendar.max().date()),
        "calendar_rows": int(len(calendar)),
    }


def _attach_market_env_feature_frame_to_symbol_map(
    *,
    symbol_map: dict[str, pd.DataFrame],
    market_env_frame: pd.DataFrame,
    probe_feature_names: list[str] | tuple[str, ...] | None = None,
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
) -> tuple[dict[str, pd.DataFrame], JsonDict]:
    from share.contracts.market_env_contracts import (
        D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
        D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES,
        D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES,
    )

    market_env_frame = _ensure_market_env_probability_feature_columns(market_env_frame)
    if bool(enable_market_env_raw_facts):
        market_env_frame = _ensure_raw_market_feature_columns(market_env_frame)
    raw_breadth_diag: JsonDict = {}
    if bool(enable_market_env_raw_breadth):
        raw_breadth_frame, raw_breadth_diag = _load_raw_breadth_feature_frame()
        market_env_frame = _attach_raw_breadth_features(
            market_env_frame=market_env_frame,
            raw_breadth_frame=raw_breadth_frame,
        )
    injected_cols = (
        tuple(D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES)
        if bool(enable_market_env_raw_breadth)
        else
        tuple(D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES)
        if bool(enable_market_env_raw_facts)
        else tuple(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES)
    )
    out_map: dict[str, pd.DataFrame] = {}
    total_rows = 0
    nonnull_rows = 0
    version_rows = 0
    probe_nonnull_rows = 0
    probe_cols = [str(x) for x in list(probe_feature_names or []) if str(x).strip()]
    for sym, df in list((symbol_map or {}).items()):
        if df is None or getattr(df, "empty", True):
            out_map[str(sym)] = df
            continue
        aligned = df.copy()
        row_dates = _coerce_trade_date_series(aligned)
        feature_block = market_env_frame.reindex(pd.DatetimeIndex(row_dates)).ffill()
        feature_block.index = aligned.index
        for col in injected_cols:
            series = feature_block[col] if col in feature_block.columns else pd.Series(0.0, index=aligned.index)
            aligned[col] = pd.to_numeric(series, errors="coerce").fillna(0.0).astype(float)
            if col == "market_env_probability_missing_flag":
                nonnull_rows += int(pd.to_numeric(series, errors="coerce").notna().sum())
        for col in probe_cols:
            series = feature_block[col] if col in feature_block.columns else pd.Series(0.0, index=aligned.index)
            aligned[str(col)] = pd.to_numeric(series, errors="coerce").fillna(0.0).astype(float)
            probe_nonnull_rows += int(pd.to_numeric(series, errors="coerce").notna().sum())
        if "market_env_model_version_id" in feature_block.columns:
            version_rows += int(feature_block["market_env_model_version_id"].astype(str).str.len().gt(0).sum())
        total_rows += int(len(aligned))
        out_map[str(sym)] = aligned
    return out_map, {
        "rows_total": int(total_rows),
        "confidence_nonnull_ratio": float(nonnull_rows / total_rows) if total_rows > 0 else 0.0,
        "active_model_version_ratio": float(version_rows / total_rows) if total_rows > 0 else 0.0,
        "market_env_feature_mode": (
            "raw_env_facts_with_breadth"
            if bool(enable_market_env_raw_breadth)
            else ("raw_env_facts" if bool(enable_market_env_raw_facts) else "probability_legacy")
        ),
        "injected_feature_count": int(len(injected_cols)),
        "raw_breadth_deferred_reason": (
            str(raw_breadth_diag.get("status") or "market_breadth_history_missing")
            if bool(enable_market_env_raw_breadth) and str(raw_breadth_diag.get("status") or "") != "ready"
            else (
                "market_breadth_history_not_connected_in_v10_initial_slice"
                if bool(enable_market_env_raw_facts) and not bool(enable_market_env_raw_breadth)
                else ""
            )
        ),
        "raw_breadth_enabled": bool(enable_market_env_raw_breadth),
        "raw_breadth_history_status": str(raw_breadth_diag.get("status") or "") if bool(enable_market_env_raw_breadth) else "",
        "probe_feature_count": int(len(probe_cols)),
        "probe_nonnull_ratio": float(probe_nonnull_rows / (total_rows * len(probe_cols))) if total_rows > 0 and probe_cols else 0.0,
        **dict(raw_breadth_diag),
    }


def _build_market_env_feature_frame_for_symbol_map(
    *,
    symbol_map: dict[str, pd.DataFrame],
    data_manager: object,
    market_env_service: object,
    index_symbol: str,
    lookback_days: int,
    market_env_model_version_id: str = "",
    enable_market_env_raw_facts: bool = False,
    enable_market_env_raw_breadth: bool = False,
    required_start_date: str | None = None,
    required_end_date: str | None = None,
    allow_bound_facts_tail_rebuild: bool = False,
) -> tuple[pd.DataFrame, JsonDict]:
    data_manager_typed = cast(_MarketEnvDataManagerLike, data_manager)
    market_env_service_typed = cast(_MarketEnvServiceLike, market_env_service)
    raw_fact_mode = bool(enable_market_env_raw_facts or enable_market_env_raw_breadth)
    if not any(isinstance(df, pd.DataFrame) and not df.empty for df in (symbol_map or {}).values()):
        return pd.DataFrame(), {"reason": "symbol_map_empty"}
    bounds = _symbol_map_trade_date_bounds(symbol_map)
    if bounds is None:
        return pd.DataFrame(), {"reason": "symbol_map_trade_date_missing"}
    min_dt, max_dt = bounds
    start_date = (
        pd.Timestamp(str(required_start_date)).normalize().strftime("%Y-%m-%d")
        if str(required_start_date or "").strip()
        else resolve_market_env_feature_range_start(min_dt, int(lookback_days)).strftime("%Y-%m-%d")
    )
    end_date = (
        pd.Timestamp(str(required_end_date)).normalize().strftime("%Y-%m-%d")
        if str(required_end_date or "").strip()
        else pd.Timestamp(max_dt).normalize().strftime("%Y-%m-%d")
    )
    raw_market_frame = pd.DataFrame()
    if bool(raw_fact_mode):
        try:
            raw_market_frame = _load_raw_market_feature_frame(
                data_manager=data_manager_typed,
                index_symbol=str(index_symbol),
                start_date=str(start_date),
                end_date=str(end_date),
            )
        except READONLY_MARKET_ENV_EXCEPTIONS:
            raw_market_frame = pd.DataFrame()
    bound_version_id = str(market_env_model_version_id or "").strip()
    resolved_version_id = bound_version_id or _resolve_active_market_env_version_id()
    if resolved_version_id:
        if bound_version_id:
            cached_frame, cache_diag = load_bound_market_env_daily_facts_frame(
                index_symbol=str(index_symbol),
                model_version_id=str(resolved_version_id),
                required_start_date=str(start_date),
                required_end_date=str(end_date),
                validate_trade_date_coverage=True,
            )
        else:
            cached_frame, cache_diag = load_market_env_daily_facts_frame(
                index_symbol=str(index_symbol),
                model_version_id=str(resolved_version_id),
                lookback_days=int(lookback_days),
                required_start_date=str(start_date),
                required_end_date=str(end_date),
            )
        if not cached_frame.empty:
            cached_frame = _ensure_market_env_probability_feature_columns(cached_frame)
            if bool(raw_fact_mode):
                cached_frame = _attach_raw_market_features(
                    market_env_frame=cached_frame,
                    raw_market_frame=raw_market_frame,
                )
            try:
                from zservices.training.rl_training_runtime_training_setup_helpers import (
                    _build_symbol_frame_map_content_digest,
                )

                cached_digest = _build_symbol_frame_map_content_digest(
                    {str(index_symbol): cached_frame}, stage="bound_market_env_source"
                )
            except (ImportError, TypeError, ValueError, KeyError) as exc:
                if bound_version_id:
                    return pd.DataFrame(), {
                        "reason": f"bound_market_env_digest_failed:{type(exc).__name__}",
                        "model_version_id": str(resolved_version_id),
                        "index_symbol": str(index_symbol),
                        "range_start": str(start_date),
                        "range_end": str(end_date),
                    }
                cached_digest = {}
            return cached_frame, {
                "cache_source": (
                    "bound_market_env_daily_facts" if bound_version_id else "market_env_daily_facts"
                ),
                "cache_source_semantics": (
                    "immutable_training_model_version_read"
                    if bound_version_id
                    else "formal_daily_facts_cache_read"
                ),
                "cache_source_human_read": (
                    "当前读取训练启动时冻结的 MarketEnv 版本事实，不跟随 active 指针变化。"
                    if bound_version_id
                    else "当前直接复用 market_env daily facts 缓存，这是正式缓存读板，不是重新临时推断。"
                ),
                "market_env_feature_mode": "raw_env_facts" if bool(raw_fact_mode) else "probability_legacy",
                "raw_breadth_deferred_reason": (
                    "market_breadth_history_not_connected_in_v10_initial_slice"
                    if bool(raw_fact_mode) and not bool(enable_market_env_raw_breadth)
                    else ""
                ),
                "model_version_id": str(resolved_version_id),
                "index_symbol": str(index_symbol),
                "range_start": str(start_date),
                "range_end": str(end_date),
                "feature_rows_built": int(len(cached_frame)),
                "frame_content_digest": dict(cached_digest),
                "feature_trade_date_min": str(cached_frame.index.min().date()) if len(cached_frame.index) else "",
                "feature_trade_date_max": str(cached_frame.index.max().date()) if len(cached_frame.index) else "",
                **dict(cache_diag),
            }
        if bound_version_id:
            # Missing or end-incomplete bound facts can use the canonical builder.
            # Empty, corrupt, mismatched, or start-incomplete data stays fail-closed.
            recover_bound_tail = (
                allow_bound_facts_tail_rebuild and is_bound_market_env_coverage_missing_tail(cache_diag)
            )
            if recover_bound_tail or str(cache_diag.get("status") or "") in {
                "bound_data_file_missing",
                "bound_range_not_covered_end",
            }:
                try:
                    bound_context = resolve_market_env_model_context(str(resolved_version_id))
                    fit_end = str(bound_context.get("model_training_sample_end_date") or "")
                    fit_end_day = pd.Timestamp(fit_end).normalize()
                    if (
                        str(bound_context.get("status") or "") != "ready"
                        or str(bound_context.get("model_version_id") or "") != str(resolved_version_id)
                        or not fit_end
                        or pd.isna(fit_end_day)
                        or fit_end_day > pd.Timestamp(end_date).normalize()
                    ):
                        raise ValueError("bound_market_env_model_not_point_in_time")
                    rebuilt_frame, rebuilt_diag = build_market_env_daily_facts_frame_for_model_version(
                        model_version_id=str(resolved_version_id),
                        index_symbol=str(index_symbol),
                        as_of_date=str(end_date),
                        lookback_days=int(lookback_days),
                    )
                except READONLY_MARKET_ENV_EXCEPTIONS:
                    rebuilt_frame, rebuilt_diag = pd.DataFrame(), {
                        "status": "bound_run_local_rebuild_failed",
                    }
                rebuilt_status = str(rebuilt_diag.get("status") or "")
                if (
                    rebuilt_status == "ready"
                    and str(rebuilt_diag.get("model_version_id") or "") == str(resolved_version_id)
                    and str(rebuilt_diag.get("index_symbol") or "") == str(index_symbol)
                    and not rebuilt_frame.empty
                ):
                    rebuilt_frame = rebuilt_frame.copy(deep=True)
                    rebuilt_frame = _ensure_market_env_probability_feature_columns(rebuilt_frame)
                    rebuilt_min = pd.Timestamp(rebuilt_frame.index.min()).normalize()
                    rebuilt_max = pd.Timestamp(rebuilt_frame.index.max()).normalize()
                    source_trade_date_min = str(rebuilt_min.date())
                    source_trade_date_max = str(rebuilt_max.date())
                    required_min = pd.Timestamp(start_date).normalize()
                    required_max = pd.Timestamp(end_date).normalize()
                    version_column = rebuilt_frame.get("market_env_model_version_id")
                    version_matches = bool(
                        isinstance(version_column, pd.Series)
                        and version_column.astype(str).eq(str(resolved_version_id)).all()
                    )
                    complete_bound_range = (
                        not recover_bound_tail
                        or _validate_market_env_trade_date_coverage(
                            rebuilt_frame.index,
                            required_start_date=start_date,
                            required_end_date=end_date,
                        ).get("status") == "ready"
                    )
                    if (
                        rebuilt_min <= required_min
                        and rebuilt_max == required_max
                        and version_matches
                        and complete_bound_range
                    ):
                        rebuilt_frame = rebuilt_frame.loc[
                            (rebuilt_frame.index >= required_min)
                            & (rebuilt_frame.index <= required_max)
                        ].copy(deep=True)
                        if rebuilt_frame.empty:
                            return pd.DataFrame(), {
                                "reason": "bound_run_local_rebuild_required_range_empty",
                                "model_version_id": str(resolved_version_id),
                                "index_symbol": str(index_symbol),
                                "range_start": str(start_date),
                                "range_end": str(end_date),
                            }
                        if bool(raw_fact_mode):
                            rebuilt_frame = _attach_raw_market_features(
                                market_env_frame=rebuilt_frame,
                                raw_market_frame=raw_market_frame,
                            )
                        try:
                            from zservices.training.rl_training_runtime_training_setup_helpers import (
                                _build_symbol_frame_map_content_digest,
                            )

                            rebuilt_digest = _build_symbol_frame_map_content_digest(
                                {str(index_symbol): rebuilt_frame},
                                stage="bound_market_env_source",
                            )
                        except (ImportError, TypeError, ValueError, KeyError) as exc:
                            return pd.DataFrame(), {
                                "reason": f"bound_run_local_rebuild_digest_failed:{type(exc).__name__}",
                                "model_version_id": str(resolved_version_id),
                                "index_symbol": str(index_symbol),
                                "range_start": str(start_date),
                                "range_end": str(end_date),
                            }
                        digest_sha256 = str(rebuilt_digest.get("sha256") or "")
                        if len(digest_sha256) != 64 or any(char not in "0123456789abcdef" for char in digest_sha256):
                            return pd.DataFrame(), {
                                "reason": "bound_run_local_rebuild_digest_invalid",
                                "model_version_id": str(resolved_version_id),
                                "index_symbol": str(index_symbol),
                                "range_start": str(start_date),
                                "range_end": str(end_date),
                            }
                        return rebuilt_frame, {
                            "cache_source": "bound_market_env_run_local_rebuild",
                            "cache_source_semantics": "immutable_training_model_version_run_local_rebuild",
                            "cache_source_human_read": "绑定 facts 缺失或截止日覆盖不足，沿 canonical builder 在本次运行内存重建；不写全局 facts 或 pointer。",
                            "run_local_rebuild": True,
                            "formal_global_facts_unchanged": True,
                            "model_version_id": str(resolved_version_id),
                            "index_symbol": str(index_symbol),
                            "range_start": str(start_date),
                            "range_end": str(end_date),
                            "requested_start_date": str(start_date),
                            "requested_end_date": str(end_date),
                            "source_trade_date_min": source_trade_date_min,
                            "source_trade_date_max": source_trade_date_max,
                            "pit_cutoff_date": str(end_date),
                            "model_training_sample_end_date": str(fit_end_day.date()),
                            "feature_rows_built": int(len(rebuilt_frame)),
                            "feature_trade_date_min": str(pd.Timestamp(rebuilt_frame.index.min()).date()),
                            "feature_trade_date_max": str(pd.Timestamp(rebuilt_frame.index.max()).date()),
                            "frame_content_digest": dict(rebuilt_digest),
                            **dict(rebuilt_diag),
                        }
            return pd.DataFrame(), {
                "reason": str(cache_diag.get("status") or "bound_market_env_facts_not_ready"),
                "cache_source": "bound_market_env_daily_facts",
                "model_version_id": str(resolved_version_id),
                "index_symbol": str(index_symbol),
                "range_start": str(start_date),
                "range_end": str(end_date),
                **dict(cache_diag),
            }
    idx = data_manager_typed.load_index_data(
        str(index_symbol),
        start_date=str(start_date),
        end_date=str(end_date),
        with_indicators=False,
    )
    if idx is None or getattr(idx, "empty", True):
        return pd.DataFrame(), {
            "reason": "index_data_missing",
            "index_symbol": str(index_symbol),
            "range_start": str(start_date),
            "range_end": str(end_date),
        }
    frame, frame_diag = _build_market_env_feature_frame(
        index_df=idx,
        market_env_service=market_env_service_typed,
        lookback_days=int(lookback_days),
    )
    if bool(raw_fact_mode):
        frame = _attach_raw_market_features(
            market_env_frame=frame,
            raw_market_frame=raw_market_frame if not raw_market_frame.empty else _ensure_raw_market_feature_columns(idx),
        )
    if frame.empty:
        return frame, {
            "reason": "market_env_frame_empty",
            "index_symbol": str(index_symbol),
            "range_start": str(start_date),
            "range_end": str(end_date),
            "index_rows_loaded": int(len(idx)),
            **dict(frame_diag),
        }
    return frame, {
        "cache_source": "recomputed_runtime",
        "cache_source_semantics": "runtime_recomputed_readonly_features",
        "cache_source_human_read": "当前是训练侧临时重算特征，只服务本次只读训练准备，不表示正式 daily facts 已回写就绪。",
        "market_env_feature_mode": "raw_env_facts" if bool(raw_fact_mode) else "probability_legacy",
        "raw_breadth_deferred_reason": (
            "market_breadth_history_not_connected_in_v10_initial_slice"
            if bool(raw_fact_mode) and not bool(enable_market_env_raw_breadth)
            else ""
        ),
        "index_symbol": str(index_symbol),
        "range_start": str(start_date),
        "range_end": str(end_date),
        "index_rows_loaded": int(len(idx)),
        "feature_rows_built": int(len(frame)),
        "feature_trade_date_min": str(frame.index.min().date()) if len(frame.index) else "",
        "feature_trade_date_max": str(frame.index.max().date()) if len(frame.index) else "",
        **dict(frame_diag),
    }
