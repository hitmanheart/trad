"""
文件路径：zservices/market_env/validation_report_utils.py
文件名：validation_report_utils.py
文件职责：MarketEnv validation report 拆分模块：机械迁出 zservices/market_env/validation_report_service.py 的 utils 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

import numpy as np
import pandas as pd

from zservices.market_env.daily_facts_runtime import _sanitize_index_daily_ohlcv_frame

RUNTIME_DIR = Path("runtime_data")
INDEX_DAILY_DIR = Path("trad_data") / "unified" / "raw" / "index" / "daily"
MARKET_ENV_DAILY_FACTS_LAST_PATH = Path("runtime_data") / "market_env_daily_facts_last.json"
MARKET_BREADTH_DAILY_LAST_PATH = RUNTIME_DIR / "market_breadth_daily_last.json"
MARKET_BREADTH_DAILY_HISTORY_DIR = RUNTIME_DIR / "market_breadth_daily_history"
SECTOR_ENV_VALIDATION_LAST_PATH = RUNTIME_DIR / "sector_env_validation_last.json"
_UP_ENVS = {"bull_market", "trend_up"}
_DOWN_ENVS = {"bear_market", "trend_down"}
_HIGH_VOL_ENVS = {"high_volatility", "volatile_sideways"}
_LOW_VOL_ENVS = {"low_volatility", "calm_sideways"}
_NEUTRAL_ENVS = {"neutral", "range_bound"}
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _TurnOverlapConfigLike(Protocol):
    @property
    def turn_tolerance_days(self) -> int: ...


class _TurnDetectionConfigLike(Protocol):
    @property
    def trend_short_ma(self) -> int: ...

    @property
    def trend_mid_ma(self) -> int: ...


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        if not isinstance(value, (str, bytes, bytearray, int, float, np.integer, np.floating)):
            return None
        out = float(value)
        if not math.isfinite(out):
            return None
        return out
    except (TypeError, ValueError, OverflowError):
        return None


def _safe_int(value: object, default: int = 0) -> int:
    raw = value if value is not None else default
    if not isinstance(raw, (str, bytes, bytearray, int, float, np.integer, np.floating)):
        return default
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):
        return default


def _normalize_env_label(value: object) -> str:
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


def _parse_probability_distribution_for_label(value: object) -> dict[str, float]:
    raw = value
    if isinstance(value, str):
        text = str(value or "").strip()
        if not text or text == "{}":
            return {}
        try:
            raw = json.loads(text)
        except (json.JSONDecodeError, TypeError, ValueError):
            return {}
    if not isinstance(raw, dict):
        return {}
    parsed: dict[str, float] = {}
    for label, prob in raw.items():
        try:
            number = float(prob)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number) and number >= 0.0:
            parsed[str(label)] = float(number)
    return parsed


def _normalize_trend_sign(env_label: str, trend_direction: object) -> int:
    if str(trend_direction or "").strip().lower() == "upward":
        return 1
    if str(trend_direction or "").strip().lower() == "downward":
        return -1
    if env_label == "trend_up":
        return 1
    if env_label == "trend_down":
        return -1
    return 0


def _load_pointer_payload(pointer_path: Path = MARKET_ENV_DAILY_FACTS_LAST_PATH) -> JsonDict:
    payload = _load_json(pointer_path)
    return payload if isinstance(payload, dict) else {}


def _load_market_breadth_daily_snapshot(*, as_of_date: str) -> tuple[JsonDict | None, str | None]:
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


def _load_sector_env_validation_snapshot() -> tuple[JsonDict | None, str | None]:
    payload = _load_json(SECTOR_ENV_VALIDATION_LAST_PATH)
    if isinstance(payload, dict):
        return payload, str(SECTOR_ENV_VALIDATION_LAST_PATH).replace("\\", "/")
    return None, None


def _probability_top1_label(value: object) -> str:
    distribution = _parse_probability_distribution_for_label(value)
    if not distribution:
        return "unknown"
    label, _probability = max(distribution.items(), key=lambda item: float(item[1]))
    return _normalize_env_label(label)


def _distribution(series: pd.Series, *, limit: int = 8) -> dict[str, int]:
    if series.empty:
        return {}
    counts = series.astype(str).replace({"nan": "unknown"}).value_counts(dropna=False).head(limit)
    return {str(key): int(value) for key, value in counts.to_dict().items()}


def _load_facts_frame(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    if "trade_date" not in frame.columns:
        raise ValueError(f"market_env_validation_missing_trade_date:{path}")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last")
    frame = frame.sort_values("trade_date").reset_index(drop=True)
    probability_column = next(
        (
            column
            for column in (
                "market_env_probability_distribution_json",
                "market_env_probability_distribution",
                "probability_distribution",
            )
            if column in frame.columns
        ),
        None,
    )
    if probability_column is not None:
        probability_top1 = frame[probability_column].map(_probability_top1_label)
    else:
        probability_top1 = pd.Series(["unknown"] * len(frame), index=frame.index)
    probability_top1_label = probability_top1.where(
        probability_top1.ne("unknown"),
        "probability_distribution_missing",
    )
    frame["probability_top1_label"] = probability_top1_label
    frame["probability_top1_label_validation_source"] = np.where(
        probability_top1.ne("unknown"),
        "probability_distribution_top1",
        "probability_distribution_missing",
    )
    if "market_environment" in frame.columns:
        frame = frame.drop(columns=["market_environment"])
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


def _normalize_candidate_semantic_label(value: object) -> str:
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


def _build_turn_overlap_mask(
    frame: pd.DataFrame,
    *,
    actual_turn_dates: list[pd.Timestamp],
    config: _TurnOverlapConfigLike,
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


def _detect_actual_turn_dates(frame: pd.DataFrame, config: _TurnDetectionConfigLike) -> list[pd.Timestamp]:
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


def _summarize_future_by_label(
    frame: pd.DataFrame,
    labels: pd.Series,
    horizons: tuple[int, ...],
) -> JsonDict:
    labeled = frame.copy()
    labeled["candidate_environment"] = labels.reindex(frame.index).astype("object")
    out: JsonDict = {}
    for env, group in labeled.groupby("candidate_environment", dropna=False):
        summary: JsonDict = {"count": int(len(group))}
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


def _mean_probability_distribution(frame: pd.DataFrame) -> dict[str, float] | None:
    column = _probability_distribution_column(frame)
    if column is None or frame.empty:
        return None
    sums: dict[str, float] = {}
    count = 0
    for value in frame[column].tolist():
        distribution = _parse_probability_distribution_for_label(value)
        if not distribution:
            continue
        count += 1
        for label, probability in distribution.items():
            normalized_label = _normalize_env_label(label)
            sums[normalized_label] = float(sums.get(normalized_label, 0.0) + float(probability))
    if count <= 0:
        return None
    return {label: float(value / count) for label, value in sums.items()}


def _probability_distribution_column(frame: pd.DataFrame) -> str | None:
    for column in (
        "market_env_probability_distribution_json",
        "market_env_probability_distribution",
        "probability_distribution",
    ):
        if column in frame.columns:
            return column
    return None


def _parse_probability_distribution(value: object) -> dict[str, float] | None:
    raw = value
    if isinstance(value, str):
        text = str(value or "").strip()
        if not text or text == "{}":
            return None
        try:
            raw = json.loads(text)
        except (json.JSONDecodeError, TypeError, ValueError):
            return None
    if not isinstance(raw, dict):
        return None
    parsed: dict[str, float] = {}
    for label, prob in raw.items():
        try:
            number = float(prob)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(number) or number < 0.0:
            continue
        parsed[str(label)] = float(number)
    return parsed or None


def _mean_metric(rows: list[Mapping[str, object]], key: str) -> float | None:
    values: list[float] = []
    for row in rows:
        value = _safe_float(row.get(key))
        if value is not None:
            values.append(float(value))
    return float(np.mean(values)) if values else None


def _normalize_boundary_pair_text(value: object) -> str:
    return str(value or "").replace(" ", "").replace("->", "->")


def _shadow_candidate_rows_to_frame(rows: JsonRows) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    frame["trade_date"] = (
        pd.to_datetime(frame["trade_date"], errors="coerce")
        if "trade_date" in frame.columns
        else pd.NaT
    )
    for column in (
        "future_5d_return_validation_only",
        "future_20d_return_validation_only",
        "future_20d_max_drawdown_validation_only",
        "market_env_confidence",
    ):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if "turn_overlap" in frame.columns:
        frame["turn_overlap"] = frame["turn_overlap"].fillna(False).astype(bool)
    else:
        frame["turn_overlap"] = False
    return frame.dropna(subset=["trade_date"]).sort_values("trade_date").reset_index(drop=True)


def _candidate_metric_from_summary(summary: Mapping[str, object], candidate_id: str) -> JsonDict:
    raw_metrics = summary.get("candidate_metrics")
    metrics = raw_metrics if isinstance(raw_metrics, list) else []
    for row in metrics:
        if isinstance(row, dict) and str(row.get("shadow_candidate_id") or "") == candidate_id:
            return row
    return {}


def _metrics_by_candidate_id(metrics_rows: JsonRows) -> dict[str, JsonDict]:
    return {str(row.get("shadow_candidate_id") or ""): row for row in metrics_rows if isinstance(row, dict)}


def _numeric_column_or_empty(frame: pd.DataFrame, column: str) -> pd.Series:
    if column not in frame.columns:
        return pd.Series(dtype=float)
    return pd.to_numeric(frame[column], errors="coerce").dropna()


def _summarize_shadow_candidate_validation_window(
    *,
    frame: pd.DataFrame,
    window_id: str,
    window_type: str,
) -> JsonDict:
    if frame.empty:
        return {
            "window_id": str(window_id),
            "window_type": str(window_type),
            "sample_count": 0,
            "trade_date_min": None,
            "trade_date_max": None,
            "candidate_label_distribution": {},
            "candidate_metrics": [],
        }
    rows: JsonRows = []
    for label, group in frame.groupby("shadow_candidate_label", dropna=False):
        ret_5 = _numeric_column_or_empty(group, "future_5d_return_validation_only")
        ret_20 = _numeric_column_or_empty(group, "future_20d_return_validation_only")
        dd_20 = _numeric_column_or_empty(group, "future_20d_max_drawdown_validation_only")
        rows.append(
            {
                "shadow_candidate_label": str(label),
                "sample_count": int(len(group)),
                "future_5d_return_mean": float(ret_5.mean()) if not ret_5.empty else None,
                "future_20d_return_mean": float(ret_20.mean()) if not ret_20.empty else None,
                "future_20d_max_drawdown_mean": float(dd_20.mean()) if not dd_20.empty else None,
                "turn_overlap_rate": float(group["turn_overlap"].mean()) if len(group) else None,
                "low_confidence_rate": (
                    float(group["low_confidence"].astype(bool).mean())
                    if "low_confidence" in group.columns and len(group)
                    else None
                ),
                "market_volatility_state_distribution": (
                    _distribution(group["market_volatility_state"])
                    if "market_volatility_state" in group.columns
                    else {}
                ),
            }
        )
    rows = sorted(rows, key=lambda item: _safe_int(item.get("sample_count")), reverse=True)
    return {
        "window_id": str(window_id),
        "window_type": str(window_type),
        "sample_count": int(len(frame)),
        "trade_date_min": str(pd.Timestamp(frame["trade_date"].min()).date()),
        "trade_date_max": str(pd.Timestamp(frame["trade_date"].max()).date()),
        "candidate_label_distribution": _distribution(frame["shadow_candidate_label"]),
        "candidate_metrics": rows,
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_utc_now_iso",
    "_safe_write_json",
    "_load_json",
    "_safe_float",
    "_normalize_env_label",
    "_parse_probability_distribution_for_label",
    "_normalize_trend_sign",
    "_load_pointer_payload",
    "_load_market_breadth_daily_snapshot",
    "_load_sector_env_validation_snapshot",
    "_load_facts_frame",
    "_load_index_daily_frame",
    "_normalize_candidate_semantic_label",
    "_mean_if_present",
    "_median_if_present",
    "_short_run_context_mask",
    "_build_turn_overlap_mask",
    "_detect_actual_turn_dates",
    "_summarize_future_by_label",
    "_mean_probability_distribution",
    "_parse_probability_distribution",
    "_mean_metric",
    "_normalize_boundary_pair_text",
    "_shadow_candidate_rows_to_frame",
    "_candidate_metric_from_summary",
    "_metrics_by_candidate_id",
    "_summarize_shadow_candidate_validation_window",
)
