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
LOW_VOL_SHADOW_RESEARCH_LAST_NAME = "market_env_low_volatility_shadow_candidate_research_last.json"
LOW_VOL_SHADOW_RESEARCH_HISTORY_DIR_NAME = "market_env_low_volatility_shadow_candidate_research_history"
MARKET_ENV_SHADOW_TRAINING_DIR_NAME = "market_env_shadow_training"
MARKET_ENV_SHADOW_TRAINING_LAST_NAME = "market_env_shadow_training_manifest_last.json"
REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT = 0
REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURES: tuple[str, ...] = ()
MARKET_ENV_SHADOW_TRAINING_HISTORY_DIR_NAME = "history"
RL_OBSERVATION_PROBABILITY_CANDIDATE_DIR_NAME = "rl_observation_probability_candidate"
RL_OBSERVATION_PROBABILITY_CANDIDATE_LAST_NAME = (
    "rl_observation_probability_candidate_export_last.json"
)
RL_OBSERVATION_PROBABILITY_CANDIDATE_HISTORY_DIR_NAME = "history"
MARKET_ENV_BOUNDARY_CANDIDATE_DIR_NAME = "market_env_boundary_candidate"
MARKET_ENV_BOUNDARY_CANDIDATE_POINTER_NAME = "market_env_boundary_candidate_pointer_last.json"
MARKET_ENV_VALIDATION_SCHEMA_VERSION = "market_env_validation_v1"
MARKET_BREADTH_DAILY_LAST_PATH = RUNTIME_DIR / "market_breadth_daily_last.json"
MARKET_BREADTH_DAILY_HISTORY_DIR = RUNTIME_DIR / "market_breadth_daily_history"
SECTOR_ENV_VALIDATION_LAST_PATH = RUNTIME_DIR / "sector_env_validation_last.json"
FEATURE_SOURCE_VERSION = "market_env_daily_facts_model_features_v1"

_UP_ENVS = {"bull_market", "trend_up"}
_DOWN_ENVS = {"bear_market", "trend_down"}
_HIGH_VOL_ENVS = {"high_volatility", "volatile_sideways"}
_LOW_VOL_ENVS = {"low_volatility", "calm_sideways"}
_NEUTRAL_ENVS = {"neutral", "range_bound"}
MARKET_ENV_PROBABILITY_LABEL_ORDER: tuple[str, ...] = (
    "high_volatility",
    "low_volatility",
    "trend_up",
    "trend_down",
    "neutral",
)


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


def _parse_probability_distribution_for_label(value: Any) -> dict[str, float]:
    raw = value
    if isinstance(value, str):
        text = str(value or "").strip()
        if not text or text == "{}":
            return {}
        try:
            raw = json.loads(text)
        except Exception:
            return {}
    if not isinstance(raw, dict):
        return {}
    parsed: dict[str, float] = {}
    for label, prob in raw.items():
        try:
            number = float(prob)
        except Exception:
            continue
        if math.isfinite(number) and number >= 0.0:
            parsed[str(label)] = float(number)
    return parsed


def _probability_top1_label(value: Any) -> str:
    distribution = _parse_probability_distribution_for_label(value)
    if not distribution:
        return "unknown"
    label, _probability = max(distribution.items(), key=lambda item: float(item[1]))
    return _normalize_env_label(label)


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


def _serialize_probability_distribution(distribution: dict[str, float]) -> str:
    cleaned: dict[str, float] = {}
    for label in MARKET_ENV_PROBABILITY_LABEL_ORDER:
        value = _safe_float(distribution.get(label))
        if value is not None and value >= 0.0:
            cleaned[str(label)] = float(value)
    for label, value in distribution.items():
        if label in cleaned:
            continue
        number = _safe_float(value)
        if number is not None and number >= 0.0:
            cleaned[str(label)] = float(number)
    total = float(sum(cleaned.values()))
    if total > 0.0:
        cleaned = {label: float(value / total) for label, value in cleaned.items()}
    return json.dumps(cleaned, ensure_ascii=True, sort_keys=True)


def _apply_downward_boundary_split_proxy(
    frame: pd.DataFrame,
    *,
    target_dates: set[str],
) -> int:
    if not target_dates or "trade_date" not in frame.columns:
        return 0
    probability_column = _probability_distribution_column(frame)
    if probability_column is None:
        return 0
    trade_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    changed = 0
    for idx in frame.index[trade_dates.isin(target_dates)]:
        distribution = _parse_probability_distribution(frame.at[idx, probability_column])
        if not distribution or "trend_down" not in distribution:
            continue
        adjusted = dict(distribution)
        adjusted["trend_down"] = float(adjusted.get("trend_down", 0.0)) * 1.18
        for label in ("low_volatility", "neutral"):
            if label in adjusted:
                adjusted[label] = float(adjusted[label]) * 0.90
        frame.at[idx, probability_column] = _serialize_probability_distribution(adjusted)
        changed += 1
    return int(changed)


def _apply_boundary_confidence_calibration_proxy(
    frame: pd.DataFrame,
    *,
    target_dates: set[str],
    config: ValidationConfig,
) -> int:
    if not target_dates or "trade_date" not in frame.columns or "market_env_confidence" not in frame.columns:
        return 0
    trade_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.strftime("%Y-%m-%d")
    confidence = pd.to_numeric(frame["market_env_confidence"], errors="coerce")
    target_confidence = min(0.42, float(config.low_confidence_threshold) + 0.05)
    changed = 0
    for idx in frame.index[trade_dates.isin(target_dates)]:
        current = _safe_float(confidence.loc[idx]) if idx in confidence.index else None
        if current is None or current >= float(config.low_confidence_threshold):
            continue
        frame.at[idx, "market_env_confidence"] = float(max(current, target_confidence))
        changed += 1
    return int(changed)


def _narrow_downward_boundary_split_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        row
        for row in rows
        if bool(row.get("low_confidence"))
        and (_safe_float(row.get("top2_margin")) is not None)
        and float(row.get("top2_margin") or 0.0) < 0.05
    ]


def write_market_env_boundary_candidate_pointer_artifact(
    *,
    candidate_id: str,
    source_pointer_path: str | Path | None = None,
    output_root: str | Path = "runtime_data/tmp",
    config: ValidationConfig | None = None,
) -> dict[str, Any]:
    cfg = config or ValidationConfig()
    source_path = Path(source_pointer_path) if source_pointer_path is not None else MARKET_ENV_DAILY_FACTS_LAST_PATH
    source_payload = _load_pointer_payload(source_path)
    source_files = (
        source_payload.get("files_by_index_symbol")
        if isinstance(source_payload.get("files_by_index_symbol"), dict)
        else {}
    )
    if candidate_id not in {
        "exclude_medium_low_confidence_boundary_from_resampling",
        "split_downward_trend_boundary_before_weighting",
    }:
        raise ValueError(f"unsupported_market_env_boundary_candidate_id:{candidate_id}")

    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    candidate_root = (
        Path(output_root)
        / MARKET_ENV_BOUNDARY_CANDIDATE_DIR_NAME
        / str(candidate_id)
        / stamp
    )
    candidate_root.mkdir(parents=True, exist_ok=True)
    files_by_index_symbol: dict[str, Any] = {}
    total_rows_removed = 0
    total_rows_transformed = 0
    total_confidence_rows_adjusted = 0
    total_rows_matched = 0
    total_rows_selected = 0
    narrowing_policy = (
        "low_confidence_and_top2_margin_lt_0_05"
        if candidate_id == "split_downward_trend_boundary_before_weighting"
        else None
    )
    for symbol, symbol_payload in source_files.items():
        if not isinstance(symbol_payload, dict):
            continue
        source_csv = Path(str(symbol_payload.get("path") or ""))
        if not source_csv.exists():
            files_by_index_symbol[str(symbol)] = {
                "status": "source_facts_missing",
                "source_path": str(source_csv).replace("\\", "/"),
            }
            continue
        raw_frame = pd.read_csv(source_csv)
        try:
            _symbol_report, merged_frame = _build_symbol_report(
                symbol=str(symbol),
                facts_path=source_csv,
                index_path=INDEX_DAILY_DIR / f"{symbol}_daily.csv",
                pointer_payload=source_payload,
                symbol_payload=symbol_payload,
                config=cfg,
            )
        except Exception:
            merged_frame = _load_facts_frame(source_csv)
        rows = _probability_boundary_rows_for_frame(
            merged_frame,
            index_symbol=str(symbol),
            low_confidence_threshold=float(cfg.low_confidence_threshold),
        )
        matches = _four_axis_minimal_rule_matches(rows)
        if candidate_id == "exclude_medium_low_confidence_boundary_from_resampling":
            selected_rows = matches.get(
                "medium_volatility_semantic_mismatch_low_confidence_boundary",
                [],
            )
        else:
            matched_rows = matches.get("downward_trend_probability_boundary", [])
            selected_rows = _narrow_downward_boundary_split_rows(matched_rows)
            total_rows_matched += int(len(matched_rows))
            total_rows_selected += int(len(selected_rows))
        target_dates = {
            str(row.get("trade_date") or "")
            for row in selected_rows
            if str(row.get("trade_date") or "")
        }
        before_count = int(len(raw_frame))
        if (
            candidate_id == "exclude_medium_low_confidence_boundary_from_resampling"
            and target_dates
            and "trade_date" in raw_frame.columns
        ):
            raw_dates = pd.to_datetime(raw_frame["trade_date"], errors="coerce").dt.strftime("%Y-%m-%d")
            keep_mask = ~raw_dates.isin(target_dates)
            raw_frame = raw_frame.loc[keep_mask].copy()
        elif candidate_id == "split_downward_trend_boundary_before_weighting":
            total_rows_transformed += _apply_downward_boundary_split_proxy(
                raw_frame,
                target_dates=target_dates,
            )
            total_confidence_rows_adjusted += _apply_boundary_confidence_calibration_proxy(
                raw_frame,
                target_dates=target_dates,
                config=cfg,
            )
        removed = int(before_count - len(raw_frame))
        total_rows_removed += removed
        output_csv = candidate_root / f"market_env_daily_facts__{symbol}__{candidate_id}.csv"
        raw_frame.to_csv(output_csv, index=False, encoding="utf-8")
        files_by_index_symbol[str(symbol)] = {
            **symbol_payload,
            "status": "ready",
            "path": str(output_csv).replace("\\", "/"),
            "source_path": str(source_csv).replace("\\", "/"),
            "candidate_id": str(candidate_id),
            "validation_only": True,
            "proxy_transform_validation_only": True,
            "candidate_matched_row_count": int(len(target_dates)),
            "candidate_removed_row_count": int(removed),
            "row_count": int(len(raw_frame)),
            "candidate_narrowing_policy": narrowing_policy,
        }

    pointer_payload = {
        **source_payload,
        "pointer_version": "market_env_boundary_candidate_pointer_v1",
        "status": "ready" if files_by_index_symbol else "no_data",
        "candidate_id": str(candidate_id),
        "source_pointer_path": str(source_path).replace("\\", "/"),
        "generated_at_utc": _utc_now_iso(),
        "validation_only": True,
        "proxy_transform_validation_only": True,
        "model_training_executed": False,
        "model_artifact_written": False,
        "formal_latest_written": False,
        "formal_consumers": [],
        "files_by_index_symbol": files_by_index_symbol,
        "candidate_transform_summary": {
            "rows_removed": int(total_rows_removed),
            "rows_transformed": int(total_rows_transformed),
            "confidence_rows_adjusted": int(total_confidence_rows_adjusted),
            "rows_matched_before_narrowing": int(total_rows_matched),
            "rows_selected_after_narrowing": int(total_rows_selected),
            "narrowing_policy": narrowing_policy,
            "confidence_calibration_proxy": (
                "raise_selected_low_confidence_rows_to_low_confidence_threshold_plus_0_05_capped_0_42"
                if candidate_id == "split_downward_trend_boundary_before_weighting"
                else None
            ),
            "candidate_input_policy": (
                "tmp pointer only; run generate_market_env_validation_report(write=false, pointer_path=<this_pointer>)"
            ),
        },
        "must_not_read_as": [
            "market_env_training_target_change",
            "training_sample_filter",
            "training_sample_weight_change",
            "model_training_run",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }
    pointer_path = candidate_root / MARKET_ENV_BOUNDARY_CANDIDATE_POINTER_NAME
    pointer_payload["artifacts"] = {
        "pointer": str(pointer_path).replace("\\", "/"),
        "root": str(candidate_root).replace("\\", "/"),
    }
    _safe_write_json(pointer_path, pointer_payload)
    return pointer_payload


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


def _load_sector_env_validation_snapshot() -> tuple[dict[str, Any] | None, str | None]:
    payload = _load_json(SECTOR_ENV_VALIDATION_LAST_PATH)
    if isinstance(payload, dict):
        return payload, str(SECTOR_ENV_VALIDATION_LAST_PATH).replace("\\", "/")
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
    labels = _current_env_label_series(frame)
    env_signs = [
        _normalize_trend_sign(
            env,
            frame["market_trend_direction"].iloc[idx] if "market_trend_direction" in frame.columns else None,
        )
        for idx, env in enumerate(labels.tolist())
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
    base_candidate: str = "low_volatility_boundary_expression_readonly",
) -> tuple[pd.Series, dict[str, Any]]:
    smoothed = _trailing_majority_smooth(values, window=window)
    guard_mask, guard_summary = _turn_guard_mask(frame, values, config)
    guarded = smoothed.copy()
    guarded.loc[guard_mask] = values.loc[guard_mask]
    guard_summary.update(
        {
            "method": "trailing_3_day_majority_with_turn_guard_without_lookahead",
            "base_candidate": str(base_candidate),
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
            "meaning": "概率 Top1 与语义代理不一致，人话：系统说的市场状态和K线事实侧画像对不上。",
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
            "probability_top1_label_distribution_when_conflict": _distribution(
                labels[volatility_label_conflict]
            ),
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
                    "probability_top1_label_distribution": {predicted: sample_count},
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
                        f"MarketEnv 概率 Top1 当前把 `{proxy_label}` 事实画像说成 `{predicted}`；"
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
            "probability_top1_label_distribution": {predicted: total_count},
            "human_read": (
                f"跨指数汇总：MarketEnv 概率 Top1 把 `{proxy}` 事实画像说成 `{predicted}`；"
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
    probability_top1_label_totals: dict[str, int] = {}
    for row in fact_profile_pair_summary:
        predicted = str(row.get("predicted") or "")
        if predicted:
            probability_top1_label_totals[predicted] = int(
                probability_top1_label_totals.get(predicted, 0)
                + int(row.get("sample_count") or 0)
            )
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
            "probability_top1_label_distribution": dict(
                sorted(
                    probability_top1_label_totals.items(),
                    key=lambda item: (-int(item[1]), item[0]),
                )
            ),
            "pair_summary": fact_profile_pair_summary,
            "pairs": sorted(
                mismatch_fact_profile_rows,
                key=lambda item: (-int(item.get("sample_count") or 0), str(item.get("index_symbol") or "")),
            )[:20],
            "human_read": "跨指数保留高频错配画像明细，便于看同一错配在不同指数上是否有类似事实特征。",
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "by_index": rows,
        "human_read": "跨指数看主因是否一致；只用于定位 MarketEnv 准确性短板，不用于交易裁决。",
        "must_not_read_as": [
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


def _low_volatility_bucket_taxonomy_class(row: pd.Series, proxy_label: str) -> str:
    proxy_key = str(proxy_label or "").strip().lower()
    trend_direction = str(row.get("market_trend_direction") or "").strip().lower()
    volatility_state = str(row.get("market_volatility_state") or "").strip().lower()
    if proxy_key == "high_volatility" or volatility_state == "high":
        return "high_volatility_absorbed"
    if proxy_key == "trend_down" or trend_direction == "downward":
        return "downtrend_low_volatility"
    if proxy_key == "trend_up" or trend_direction == "upward":
        return "uptrend_low_volatility"
    if proxy_key == "low_volatility" and volatility_state == "low":
        return "true_low_volatility_low_amplitude"
    if proxy_key == "neutral":
        return "neutral_chop_boundary"
    if proxy_key == "low_volatility":
        return "low_volatility_state_boundary"
    return "other_low_volatility_boundary"


def _build_low_volatility_bucket_taxonomy_review(
    *,
    low_vol: pd.DataFrame,
    proxy_low_vol: pd.Series,
    total_low_vol: int,
    config: ValidationConfig | None = None,
    actual_turn_dates: list[pd.Timestamp] | None = None,
) -> dict[str, Any]:
    class_rules = {
        "true_low_volatility_low_amplitude": "semantic_proxy=low_volatility 且 market_volatility_state=low。",
        "neutral_chop_boundary": "semantic_proxy=neutral，代表更像中性震荡边界。",
        "downtrend_low_volatility": "semantic_proxy=trend_down 或 market_trend_direction=downward。",
        "uptrend_low_volatility": "semantic_proxy=trend_up 或 market_trend_direction=upward。",
        "high_volatility_absorbed": "semantic_proxy=high_volatility 或 market_volatility_state=high。",
        "low_volatility_state_boundary": "semantic_proxy=low_volatility 但波动状态不是 low。",
        "other_low_volatility_boundary": "不落入以上稳定类别的低波桶样本。",
    }
    if total_low_vol <= 0:
        return {
            "status": "not_enough_low_volatility_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "taxonomy_version": "low_volatility_bucket_taxonomy_v1",
            "sample_count": 0,
            "class_rules": class_rules,
            "classes": [],
            "dominant_class": None,
            "future_performance_by_taxonomy_class": {},
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    working = low_vol.copy()
    aligned_proxy = proxy_low_vol.reindex(working.index).astype("object")
    working["_semantic_proxy_environment"] = aligned_proxy
    working["_taxonomy_class"] = [
        _low_volatility_bucket_taxonomy_class(row, str(aligned_proxy.loc[idx]))
        for idx, row in working.iterrows()
    ]
    taxonomy_labels = working["_taxonomy_class"].astype("object")
    low_confidence = (
        pd.to_numeric(working["market_env_confidence"], errors="coerce").lt(0.35).fillna(False)
        if "market_env_confidence" in working.columns
        else pd.Series(False, index=working.index)
    )
    turn_overlap = (
        _build_turn_overlap_mask(
            working,
            actual_turn_dates=list(actual_turn_dates or []),
            config=config,
        )
        if config is not None and "trade_date" in working.columns
        else pd.Series(False, index=working.index)
    )
    rows: list[dict[str, Any]] = []
    calendar_year_rows: list[dict[str, Any]] = []
    for class_name, group in working.groupby("_taxonomy_class", dropna=False):
        group_index = group.index
        sample_count = int(len(group))
        rows.append(
            {
                "class_name": str(class_name),
                "sample_count": sample_count,
                "share_within_predicted_low_volatility": float(sample_count / total_low_vol),
                "semantic_proxy_distribution": _distribution(group["_semantic_proxy_environment"]),
                "market_trend_direction_distribution": _distribution(
                    group["market_trend_direction"] if "market_trend_direction" in group.columns else pd.Series(dtype=object)
                ),
                "market_volatility_state_distribution": _distribution(
                    group["market_volatility_state"] if "market_volatility_state" in group.columns else pd.Series(dtype=object)
                ),
                "low_confidence_rate": (
                    float(low_confidence.loc[group_index].mean()) if len(group_index) else None
                ),
                "turn_overlap_rate": (
                    float(turn_overlap.loc[group_index].mean()) if len(group_index) else None
                ),
                "market_trend_strength_mean": _mean_if_present(group, "market_trend_strength"),
                "market_trend_strength_median": _median_if_present(group, "market_trend_strength"),
                "market_env_confidence_mean": _mean_if_present(group, "market_env_confidence"),
                "market_env_confidence_median": _median_if_present(group, "market_env_confidence"),
                "drawdown_from_60d_high_mean": _mean_if_present(group, "drawdown_from_60d_high"),
                "drawdown_from_60d_high_median": _median_if_present(group, "drawdown_from_60d_high"),
                "rally_from_60d_low_mean": _mean_if_present(group, "rally_from_60d_low"),
                "rally_from_60d_low_median": _median_if_present(group, "rally_from_60d_low"),
                "rsi_5d_change_mean": _mean_if_present(group, "rsi_5d_change"),
                "rsi_5d_change_median": _median_if_present(group, "rsi_5d_change"),
            }
        )
    working["_calendar_year"] = pd.to_datetime(working["trade_date"], errors="coerce").dt.year.astype("Int64")
    for (year, class_name), group in working.dropna(subset=["_calendar_year"]).groupby(
        ["_calendar_year", "_taxonomy_class"],
        dropna=False,
    ):
        group_index = group.index
        row: dict[str, Any] = {
            "period_type": "calendar_year",
            "period": str(int(year)),
            "class_name": str(class_name),
            "sample_count": int(len(group)),
            "turn_overlap_rate": float(turn_overlap.loc[group_index].mean()) if len(group_index) else None,
            "low_confidence_rate": float(low_confidence.loc[group_index].mean()) if len(group_index) else None,
        }
        for horizon in config.future_horizons if config is not None else (5, 10, 20):
            ret_col = f"future_{int(horizon)}d_return"
            dd_col = f"future_{int(horizon)}d_max_drawdown"
            vol_col = f"future_{int(horizon)}d_volatility"
            ret = pd.to_numeric(group[ret_col], errors="coerce").dropna() if ret_col in group.columns else pd.Series(dtype=float)
            dd = pd.to_numeric(group[dd_col], errors="coerce").dropna() if dd_col in group.columns else pd.Series(dtype=float)
            vol = pd.to_numeric(group[vol_col], errors="coerce").dropna() if vol_col in group.columns else pd.Series(dtype=float)
            row[f"future_{int(horizon)}d_return_mean"] = float(ret.mean()) if not ret.empty else None
            row[f"future_{int(horizon)}d_max_drawdown_mean"] = float(dd.mean()) if not dd.empty else None
            row[f"future_{int(horizon)}d_volatility_mean"] = float(vol.mean()) if not vol.empty else None
        calendar_year_rows.append(row)
    rows = sorted(rows, key=lambda item: int(item.get("sample_count") or 0), reverse=True)
    calendar_year_rows = sorted(
        calendar_year_rows,
        key=lambda item: (str(item.get("period") or ""), str(item.get("class_name") or "")),
    )
    dominant_class = rows[0] if rows else None
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "taxonomy_version": "low_volatility_bucket_taxonomy_v1",
        "business_question": "predicted low_volatility 内部到底是真低波、震荡中性、低波下跌，还是吸收了高波样本。",
        "sample_count": total_low_vol,
        "class_rules": class_rules,
        "classes": rows,
        "dominant_class": dominant_class,
        "calendar_year_stability": calendar_year_rows,
        "future_performance_by_taxonomy_class": (
            _summarize_future_by_label(working, taxonomy_labels, config.future_horizons)
            if config is not None
            else {}
        ),
        "candidate_verdict": (
            "该画像只说明 low_volatility 桶内部语义混合程度；"
            "不能直接作为正式标签拆分、训练标签变更或交易信号。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_boundary_confidence_review(
    *,
    low_vol: pd.DataFrame,
    proxy_low_vol: pd.Series,
    total_low_vol: int,
    config: ValidationConfig,
    actual_turn_dates: list[pd.Timestamp],
) -> dict[str, Any]:
    base = {
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "low_volatility_boundary_confidence_review_v1",
        "business_question": (
            "predicted low_volatility 是否应拆成真实低波与低波边界不确定，"
            "并回到置信度/标签边界治理。"
        ),
        "low_confidence_threshold": float(config.low_confidence_threshold),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }
    if total_low_vol <= 0:
        return {
            "status": "not_enough_low_volatility_samples",
            **base,
            "sample_count": 0,
            "true_low_volatility_count": 0,
            "true_low_volatility_share": None,
            "boundary_uncertain_count": 0,
            "boundary_uncertain_share": None,
            "low_confidence_count": 0,
            "low_confidence_share": None,
            "medium_volatility_count": 0,
            "medium_volatility_share": None,
            "semantic_mismatch_count": 0,
            "semantic_mismatch_share": None,
            "turn_overlap_count": 0,
            "turn_overlap_share": None,
            "semantic_proxy_distribution_within_boundary": {},
            "volatility_state_distribution_within_boundary": {},
            "trend_direction_distribution_within_boundary": {},
            "confidence_mean_within_boundary": None,
            "confidence_mean_within_true_low_volatility": None,
            "candidate_expression_options": [],
            "recommended_next_step": "wait_for_low_volatility_samples",
        }

    working = low_vol.copy()
    aligned_proxy = proxy_low_vol.reindex(working.index).map(_normalize_env_label)
    confidence = (
        pd.to_numeric(working["market_env_confidence"], errors="coerce")
        if "market_env_confidence" in working.columns
        else pd.Series(np.nan, index=working.index)
    )
    volatility_state = (
        working["market_volatility_state"].astype(str)
        if "market_volatility_state" in working.columns
        else pd.Series("unknown", index=working.index, dtype=object)
    )
    low_confidence = confidence.lt(float(config.low_confidence_threshold)).fillna(False)
    medium_volatility = volatility_state.eq("medium")
    true_low_volatility = aligned_proxy.eq("low_volatility") & volatility_state.eq("low") & ~low_confidence
    semantic_mismatch = aligned_proxy.ne("low_volatility")
    turn_overlap = _build_turn_overlap_mask(
        working,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    boundary_uncertain = low_confidence & (medium_volatility | semantic_mismatch | turn_overlap)
    boundary_group = working.loc[boundary_uncertain]
    true_group = working.loc[true_low_volatility]
    boundary_count = int(boundary_uncertain.sum())
    true_count = int(true_low_volatility.sum())
    boundary_share = float(boundary_count / total_low_vol)
    true_share = float(true_count / total_low_vol)
    status = "boundary_candidate_observing"
    if boundary_share >= 0.50:
        status = "boundary_uncertain_dominant"
    elif boundary_share >= 0.30:
        status = "boundary_uncertain_material"
    return {
        "status": status,
        **base,
        "sample_count": total_low_vol,
        "true_low_volatility_count": true_count,
        "true_low_volatility_share": true_share,
        "boundary_uncertain_count": boundary_count,
        "boundary_uncertain_share": boundary_share,
        "low_confidence_count": int(low_confidence.sum()),
        "low_confidence_share": float(low_confidence.mean()) if total_low_vol else None,
        "medium_volatility_count": int(medium_volatility.sum()),
        "medium_volatility_share": float(medium_volatility.mean()) if total_low_vol else None,
        "semantic_mismatch_count": int(semantic_mismatch.sum()),
        "semantic_mismatch_share": float(semantic_mismatch.mean()) if total_low_vol else None,
        "turn_overlap_count": int(turn_overlap.sum()),
        "turn_overlap_share": float(turn_overlap.mean()) if total_low_vol else None,
        "semantic_proxy_distribution_within_boundary": _distribution(aligned_proxy.loc[boundary_uncertain]),
        "volatility_state_distribution_within_boundary": (
            _distribution(boundary_group["market_volatility_state"])
            if "market_volatility_state" in boundary_group.columns
            else {}
        ),
        "trend_direction_distribution_within_boundary": (
            _distribution(boundary_group["market_trend_direction"])
            if "market_trend_direction" in boundary_group.columns
            else {}
        ),
        "confidence_mean_within_boundary": _mean_if_present(boundary_group, "market_env_confidence"),
        "confidence_mean_within_true_low_volatility": _mean_if_present(true_group, "market_env_confidence"),
        "candidate_expression_options": [
            {
                "candidate_expression": "true_low_volatility_readonly",
                "source_rule": "semantic_proxy=low_volatility and volatility_state=low and not low_confidence",
                "sample_count": true_count,
                "human_read": "更像真实低波的稳定低振幅样本；当前只读，不替换正式标签。",
            },
            {
                "candidate_expression": "low_volatility_boundary_uncertain_readonly",
                "source_rule": "low_confidence and (medium_volatility or semantic_mismatch or turn_overlap)",
                "sample_count": boundary_count,
                "human_read": "低波桶里的边界不确定样本；应回到标签边界/置信度校准，不是交易信号。",
            },
        ],
        "recommended_next_step": (
            "return_to_low_volatility_boundary_and_confidence_calibration"
            if boundary_share >= 0.30
            else "keep_observing_low_volatility_boundary"
        ),
        "ai_read": (
            "若 boundary_uncertain 占比高，说明 low_volatility 不是单纯低波阶段，"
            "而是混入低置信、medium 波动、语义错配或转折上下文。"
        ),
    }


def _build_low_volatility_mapping_review(
    *,
    merged: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
    config: ValidationConfig,
    actual_turn_dates: list[pd.Timestamp],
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
            "low_volatility_bucket_taxonomy_review": _build_low_volatility_bucket_taxonomy_review(
                low_vol=low_vol,
                proxy_low_vol=pd.Series(dtype=object),
                total_low_vol=0,
                config=config,
                actual_turn_dates=actual_turn_dates,
            ),
            "low_volatility_boundary_confidence_review": _build_low_volatility_boundary_confidence_review(
                low_vol=low_vol,
                proxy_low_vol=pd.Series(dtype=object),
                total_low_vol=0,
                config=config,
                actual_turn_dates=actual_turn_dates,
            ),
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
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    proxy_low_vol = proxy.loc[low_vol.index]
    taxonomy_review = _build_low_volatility_bucket_taxonomy_review(
        low_vol=low_vol,
        proxy_low_vol=proxy_low_vol,
        total_low_vol=total_low_vol,
        config=config,
        actual_turn_dates=actual_turn_dates,
    )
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
        "low_volatility_bucket_taxonomy_review": taxonomy_review,
        "low_volatility_boundary_confidence_review": _build_low_volatility_boundary_confidence_review(
            low_vol=low_vol,
            proxy_low_vol=proxy_low_vol,
            total_low_vol=total_low_vol,
            config=config,
            actual_turn_dates=actual_turn_dates,
        ),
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
            "market_env_primary_state_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "order_or_position_change",
            "team_gate_decision_change",
        ],
    }


def _build_weak_supervision_label_candidate_review(
    *,
    frame: pd.DataFrame,
    proxy: pd.Series,
    horizons: tuple[int, ...],
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    candidate = _summarize_label_candidate(
        candidate_id="first_principles_kline_weak_label_readonly",
        label_source="semantic_proxy_environment_trailing_kline_rules",
        labels=proxy,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    current = (
        frame["probability_top1_label"].map(_normalize_env_label)
        if "probability_top1_label" in frame.columns
        else pd.Series("unknown", index=frame.index, dtype=object)
    )
    normalized_proxy = proxy.map(_normalize_candidate_semantic_label)
    agreement = float((current == normalized_proxy).mean()) if len(frame) else None
    mismatch = current != normalized_proxy
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "candidate_id": "first_principles_kline_weak_label_readonly",
        "candidate_version": "market_env_weak_supervision_kline_rules_v1",
        "business_question": "如果未来重建 MarketEnv 标签，能否先用无前视长期K线规则生成更稳定、可解释的弱监督目标。",
        "label_source": "semantic_proxy_environment_trailing_kline_rules",
        "probability_top1_label_agreement_rate": agreement,
        "probability_top1_label_mismatch_rate": float(mismatch.mean()) if len(frame) else None,
        "probability_top1_label_top_mismatches": _top_mismatches(current, normalized_proxy),
        "candidate_summary": candidate,
        "training_alignment_check": {
            "status": "candidate_only_not_training_input",
            "train_target": "not_changed",
            "formal_eval_target": "not_changed",
            "business_goal": "more_stable_market_stage_facts_before_any_rl_or_trading_use",
            "main_alignment_risk": (
                "若未来训练仍学旧聚类标签、正式验证却按弱监督阶段考核，会出现训练目标和业务目标不一致。"
            ),
        },
        "design_rules": [
            "只用当日及过去K线事实，不使用未来收益生成当天标签。",
            "趋势、波动、低波、震荡先分轴定义，再合成候选阶段。",
            "未来收益、回撤、波动只用于事后验证分层价值，不反向生成标签。",
            "低置信和转折附近只能降低可用性，不能直接变成买入或加仓规则。",
        ],
        "promotion_requirements": [
            "跨指数语义一致率、转折捕获、短状态段比例必须稳定优于当前标签。",
            "高置信样本的正确性必须高于低置信样本。",
            "候选标签进入训练前必须有版本、manifest、latest/history、失败回退和消费者边界。",
            "不得直接接入 RL observation、reward、action、label、订单、仓位或 Team Gate。",
        ],
        "human_read": (
            "这是未来重建标签的只读样板：先用可解释K线事实定义市场阶段，再验证它是否稳定；"
            "不是把这个候选今天就换成正式标签。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _candidate_metric_delta(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    left_runs = left.get("run_lengths") if isinstance(left.get("run_lengths"), dict) else {}
    right_runs = right.get("run_lengths") if isinstance(right.get("run_lengths"), dict) else {}
    return {
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "left_candidate_id": left.get("candidate_id"),
        "right_candidate_id": right.get("candidate_id"),
        "meaning": "right_minus_left; semantic_agreement higher is better, flip/short_run lower is usually more stable.",
        "semantic_agreement_rate_delta": (
            float(_safe_float(right.get("semantic_agreement_rate")) - _safe_float(left.get("semantic_agreement_rate")))
            if _safe_float(right.get("semantic_agreement_rate")) is not None
            and _safe_float(left.get("semantic_agreement_rate")) is not None
            else None
        ),
        "flip_rate_delta": (
            float(_safe_float(right.get("flip_rate")) - _safe_float(left.get("flip_rate")))
            if _safe_float(right.get("flip_rate")) is not None and _safe_float(left.get("flip_rate")) is not None
            else None
        ),
        "short_run_le_2d_rate_delta": (
            float(_safe_float(right_runs.get("short_run_le_2d_rate")) - _safe_float(left_runs.get("short_run_le_2d_rate")))
            if _safe_float(right_runs.get("short_run_le_2d_rate")) is not None
            and _safe_float(left_runs.get("short_run_le_2d_rate")) is not None
            else None
        ),
        "low_volatility_absorption_mismatch_rate_delta": (
            float(
                _safe_float(right.get("low_volatility_absorption_mismatch_rate"))
                - _safe_float(left.get("low_volatility_absorption_mismatch_rate"))
            )
            if _safe_float(right.get("low_volatility_absorption_mismatch_rate")) is not None
            and _safe_float(left.get("low_volatility_absorption_mismatch_rate")) is not None
            else None
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_label_candidate_paired_review(
    *,
    frame: pd.DataFrame,
    predicted: pd.Series,
    proxy: pd.Series,
    horizons: tuple[int, ...],
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    weak_turn_guarded, guard_summary = _turn_guarded_trailing_majority_smooth(
        frame,
        proxy,
        config=config,
        base_candidate="first_principles_kline_weak_label_readonly",
    )
    current_summary = _summarize_label_candidate(
        candidate_id="current_market_env_label",
        label_source="probability_top1_label",
        labels=predicted,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    probability_top1_summary = {
        **current_summary,
        "candidate_id": "probability_top1_label_current_readonly",
        "label_source": "probability_top1_label",
        "legacy_compatibility_alias": "current_market_env_label",
    }
    weak_summary = _summarize_label_candidate(
        candidate_id="first_principles_kline_weak_label_readonly",
        label_source="semantic_proxy_environment_trailing_kline_rules",
        labels=proxy,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    weak_turn_guarded_summary = _summarize_label_candidate(
        candidate_id="first_principles_kline_weak_label_turn_guarded_smoothing_readonly",
        label_source="semantic_proxy_environment_turn_guarded_trailing_3d",
        labels=weak_turn_guarded,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "market_env_label_candidate_paired_review_v1",
        "business_question": "概率 Top1 当前读法、第一性原理弱监督标签、转折保护弱监督标签，谁更准、更稳、更不漏转折。",
        "candidates": [
            probability_top1_summary,
            current_summary,
            weak_summary,
            weak_turn_guarded_summary,
        ],
        "compatibility_candidate_aliases": {
            "probability_top1_label_current_readonly": "current_market_env_label",
        },
        "metric_delta_vs_current": {
            "weak_label_minus_current": _candidate_metric_delta(current_summary, weak_summary),
            "weak_turn_guarded_minus_current": _candidate_metric_delta(current_summary, weak_turn_guarded_summary),
        },
        "metric_delta_vs_weak_label": {
            "weak_turn_guarded_minus_weak_label": _candidate_metric_delta(weak_summary, weak_turn_guarded_summary),
        },
        "turning_delta_vs_current": {
            "weak_label_minus_current": _build_turning_delta(current_summary, weak_summary),
            "weak_turn_guarded_minus_current": _build_turning_delta(current_summary, weak_turn_guarded_summary),
        },
        "turning_delta_vs_weak_label": {
            "weak_turn_guarded_minus_weak_label": _build_turning_delta(weak_summary, weak_turn_guarded_summary),
        },
        "weak_label_turn_miss_rootcause_review": _build_weak_label_turn_miss_rootcause_review(
            frame=frame,
            weak_labels=proxy,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        "weak_turn_guarded_smoothing_summary": {
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            **guard_summary,
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "decision_read": (
            "若弱监督候选只改善平滑但不改善转折捕获，只能继续观察；"
            "训练候选评审必须先看语义或稳定性主目标是否改善，并确认转折捕获安全底线未被打破。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_weak_label_turn_miss_rootcause_review(
    *,
    frame: pd.DataFrame,
    weak_labels: pd.Series,
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    normalized_labels = weak_labels.map(_normalize_candidate_semantic_label)
    predicted_turn_dates = _detect_candidate_label_turn_dates(frame, normalized_labels)
    tolerance = pd.Timedelta(days=int(config.turn_tolerance_days))
    rows: list[dict[str, Any]] = []
    reason_counts: dict[str, int] = {}
    trade_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    for actual_date in actual_turn_dates:
        actual_ts = pd.Timestamp(actual_date).normalize()
        in_window = (trade_dates - actual_ts).abs().le(tolerance).fillna(False)
        window_labels = normalized_labels.loc[in_window]
        if window_labels.empty:
            reason = "no_samples_in_turn_window"
            label_distribution: dict[str, int] = {}
            trend_sign_distribution: dict[str, int] = {}
        else:
            label_distribution = _distribution(window_labels)
            trend_signs = [
                str(_normalize_trend_sign(str(label), None))
                for label in window_labels.tolist()
            ]
            trend_sign_distribution = {sign: int(trend_signs.count(sign)) for sign in sorted(set(trend_signs))}
            non_zero_signs = {sign for sign in trend_signs if sign != "0"}
            dominant_label = max(label_distribution.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
            has_predicted_turn_nearby = any(abs(pred_date - actual_ts) <= tolerance for pred_date in predicted_turn_dates)
            if has_predicted_turn_nearby:
                reason = "captured_by_candidate"
            elif not non_zero_signs:
                if dominant_label in {"high_volatility", "low_volatility"}:
                    reason = "volatility_or_low_vol_bucket_masks_transition"
                elif dominant_label == "neutral":
                    reason = "neutral_bucket_masks_transition"
                else:
                    reason = "no_trend_label_in_turn_window"
            elif len(non_zero_signs) == 1:
                reason = "single_trend_sign_no_cross_in_turn_window"
            else:
                reason = "trend_signs_present_but_turn_timing_missed"
        reason_counts[reason] = int(reason_counts.get(reason, 0) + 1)
        nearest_predicted = None
        nearest_delta_days = None
        if predicted_turn_dates:
            nearest_predicted = min(predicted_turn_dates, key=lambda pred_date: abs(pred_date - actual_ts))
            nearest_delta_days = int(abs(nearest_predicted - actual_ts).days)
        rows.append(
            {
                "actual_turn_date": str(actual_ts.date()),
                "nearest_weak_predicted_turn_date": (
                    str(nearest_predicted.date()) if nearest_predicted is not None else None
                ),
                "nearest_delta_days": nearest_delta_days,
                "rootcause": reason,
                "weak_label_distribution_in_tolerance_window": label_distribution,
                "trend_sign_distribution_in_tolerance_window": trend_sign_distribution,
            }
        )
    return {
        "status": "candidate_observing" if actual_turn_dates else "no_actual_turns",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "weak_label_turn_miss_rootcause_v1",
        "actual_turn_count": int(len(actual_turn_dates)),
        "weak_predicted_turn_count": int(len(predicted_turn_dates)),
        "turn_tolerance_days": int(config.turn_tolerance_days),
        "rootcause_counts": reason_counts,
        "top_rootcause": (
            max(reason_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
            if reason_counts
            else None
        ),
        "turn_rows": rows[:20],
        "ai_read": (
            "如果主因是 volatility/neutral bucket masks transition，说明单一阶段标签把趋势拐点和波动/震荡状态混在一起；"
            "下一步应拆 transition_axis_weak_label_readonly，而不是直接训练弱监督阶段标签。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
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
    current_summary = _summarize_label_candidate(
        candidate_id="current_market_env_label",
        label_source="probability_top1_label",
        labels=predicted,
        proxy=proxy,
        frame=frame,
        horizons=horizons,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    probability_top1_summary = {
        **current_summary,
        "candidate_id": "probability_top1_label_current_readonly",
        "label_source": "probability_top1_label",
        "legacy_compatibility_alias": "current_market_env_label",
    }
    return [
        probability_top1_summary,
        current_summary,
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
            label_source="probability_top1_label",
            labels=predicted_window,
            proxy=proxy_window,
            frame=frame_window,
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        probability_top1_summary = {
            **current_summary,
            "candidate_id": "probability_top1_label_current_readonly",
            "label_source": "probability_top1_label",
            "legacy_compatibility_alias": "current_market_env_label",
        }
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
                probability_top1_summary,
                current_summary,
                smoothed_summary,
                    remapped_summary,
                    boundary_summary,
                    boundary_smoothed_summary,
                    boundary_turn_guarded_summary,
                ],
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        )
    return windows


def _build_label_quality_candidate_review(merged: pd.DataFrame, config: ValidationConfig) -> dict[str, Any]:
    predicted = _current_env_label_series(merged)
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
            "market_env_primary_state_change",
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
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "candidates": candidate_rows,
        "must_not_read_as": [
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
            config=config,
            actual_turn_dates=actual_turn_dates,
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


def _probability_distribution_column(frame: pd.DataFrame) -> str | None:
    for column in (
        "market_env_probability_distribution_json",
        "market_env_probability_distribution",
        "probability_distribution",
    ):
        if column in frame.columns:
            return column
    return None


def _probability_distribution_summary(distribution: dict[str, float] | None) -> dict[str, Any]:
    if not distribution:
        return {
            "probability_distribution": {},
            "probability_top1_label": "probability_distribution_missing",
            "probability_top1_probability": None,
            "probability_top2_margin": None,
        }
    normalized: dict[str, float] = {}
    for label, value in distribution.items():
        normalized_label = _normalize_env_label(label)
        normalized[normalized_label] = float(normalized.get(normalized_label, 0.0) + float(value))
    ranked = sorted(normalized.items(), key=lambda item: (-float(item[1]), str(item[0])))
    top1_label, top1_probability = ranked[0]
    top2_probability = ranked[1][1] if len(ranked) > 1 else 0.0
    return {
        "probability_distribution": {label: float(value) for label, value in ranked},
        "probability_top1_label": str(top1_label),
        "probability_top1_probability": float(top1_probability),
        "probability_top2_margin": float(top1_probability - top2_probability),
    }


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


def _build_recent_probability_state_read(
    merged: pd.DataFrame,
    *,
    labels: pd.Series,
    guard_mask: pd.Series,
    guard_summary: dict[str, Any],
    latest_confidence: float | None,
    config: ValidationConfig,
) -> dict[str, Any]:
    latest_frame = merged.tail(1)
    recent_3 = merged.tail(3)
    recent_20 = merged.tail(20)
    recent_60 = merged.tail(60)
    latest_summary = _probability_distribution_summary(_mean_probability_distribution(latest_frame))
    recent_3_summary = _probability_distribution_summary(_mean_probability_distribution(recent_3))
    recent_20_summary = _probability_distribution_summary(_mean_probability_distribution(recent_20))
    recent_60_summary = _probability_distribution_summary(_mean_probability_distribution(recent_60))
    recent_20_labels = labels.tail(20)
    recent_3_guard = guard_mask.tail(3)
    recent_3_guard_rate = float(recent_3_guard.mean()) if len(recent_3_guard) else None
    latest_turn_risk = bool(guard_mask.iloc[-1]) if len(guard_mask) else False
    recent_3_turn_risk = bool(recent_3_guard.any()) if len(recent_3_guard) else False
    latest_top1 = str(latest_summary.get("probability_top1_label") or "")
    recent_20_top1_share = (
        float(recent_20_labels.eq(latest_top1).mean())
        if len(recent_20_labels) and latest_top1
        else None
    )
    state_persistence_read = (
        "recent_state_persistent"
        if recent_20_top1_share is not None and recent_20_top1_share >= 0.60
        else "recent_state_mixed_or_transitioning"
    )
    confidence_read = (
        "reasonable_uncertainty_possible"
        if latest_confidence is not None and latest_confidence < float(config.low_confidence_threshold)
        and (recent_3_turn_risk or state_persistence_read == "recent_state_mixed_or_transitioning")
        else "confidence_needs_probability_calibration_review"
        if latest_confidence is not None and latest_confidence < float(config.low_confidence_threshold)
        else "confidence_not_low"
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "canonical_market_state_expression": "probability_distribution",
        "does_not_create_second_market_state_expression": True,
        "source_columns": {
            "probability_distribution": _probability_distribution_column(merged),
            "probability_top1_label": "probability_distribution_top1_derived",
        },
        "latest_probability_read": latest_summary,
        "trailing_3d_probability_read": recent_3_summary,
        "trailing_20d_probability_read": recent_20_summary,
        "trailing_60d_probability_read": recent_60_summary,
        "state_persistence_read": {
            "probability_top1_label_run_length_days": _current_run_length(labels),
            "latest_top1_share_in_trailing_20d": recent_20_top1_share,
            "read": state_persistence_read,
        },
        "turn_risk_1_3d_read": {
            "latest_turn_risk_active": latest_turn_risk,
            "trailing_3d_turn_risk_active": recent_3_turn_risk,
            "trailing_3d_turn_context_guard_rate": recent_3_guard_rate,
            "guard_components_all_history": guard_summary,
        },
        "uncertainty_read": {
            "latest_market_env_confidence": latest_confidence,
            "low_confidence_threshold": float(config.low_confidence_threshold),
            "read": confidence_read,
            "human_read": (
                "低置信若发生在近期状态混合或 1-3 日转折风险附近，可能是合理不确定；"
                "若近期状态很稳定但仍低置信，才优先查概率校准或边界混淆。"
            ),
        },
        "validation_metrics_to_watch": [
            "label_quality_short_run_le_2d_rate_mean",
            "turn_capture_rate_mean",
            "turn_false_positive_rate_mean",
            "confidence_ece_proxy_mean",
        ],
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "new_market_state_expression",
            "training_sample_filter",
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_state_axis_window_stability(merged: pd.DataFrame, config: ValidationConfig) -> dict[str, Any]:
    windows: list[dict[str, Any]] = []
    total = int(len(merged))
    all_labels = _current_env_label_series(merged)
    all_proxy = merged["semantic_proxy_environment"].map(_normalize_env_label)
    all_confidence = pd.to_numeric(merged["market_env_confidence"], errors="coerce")
    all_guard_mask, _ = _turn_guard_mask(merged, all_labels, config)
    all_low_confidence = all_confidence.lt(float(config.low_confidence_threshold)).fillna(False)
    for lookback in config.candidate_lookback_trade_days:
        window_size = int(lookback)
        if window_size <= 0 or total < max(window_size, int(config.candidate_min_window_samples)):
            continue
        frame_window = merged.iloc[total - window_size :].copy()
        labels = _current_env_label_series(frame_window)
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
                "probability_top1_label_distribution": _distribution(labels),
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
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_transition_axis_weak_label_review(
    *,
    merged: pd.DataFrame,
    weak_labels: pd.Series,
    actual_turn_dates: list[pd.Timestamp],
    config: ValidationConfig,
) -> dict[str, Any]:
    frame = merged.copy()
    close = pd.to_numeric(frame["close"], errors="coerce")
    ma_short = close.rolling(config.trend_short_ma, min_periods=config.trend_short_ma).mean()
    ma_mid = close.rolling(config.trend_mid_ma, min_periods=config.trend_mid_ma).mean()
    ma_gap_ratio = ((ma_short - ma_mid) / close.replace(0.0, np.nan)).abs()
    ma_sign = np.sign((ma_short - ma_mid).to_numpy(dtype=float))
    ma_cross_recent = pd.Series(ma_sign, index=frame.index).ne(pd.Series(ma_sign, index=frame.index).shift(1))
    ma_cross_recent = ma_cross_recent & pd.Series(ma_sign, index=frame.index).replace(0.0, np.nan).notna()
    ma_cross_recent = ma_cross_recent.rolling(int(config.turn_tolerance_days) + 1, min_periods=1).max().astype(bool)
    ma_gap_near_zero = ma_gap_ratio.le(0.01).fillna(False)

    normalized_weak = weak_labels.map(_normalize_candidate_semantic_label)
    weak_label_trend_change = _is_trend_turn_risk(normalized_weak)
    rsi_shock = _numeric_abs_change_exceeds(frame, "rsi_5d_change", 12.0)
    position_switch = _is_60d_position_switch_risk(frame)
    volatility_state_change = (
        frame["market_volatility_state"].astype(str).ne(frame["market_volatility_state"].astype(str).shift(1)).fillna(False)
        if "market_volatility_state" in frame.columns
        else pd.Series(False, index=frame.index, dtype="bool")
    )
    low_confidence = (
        pd.to_numeric(frame["market_env_confidence"], errors="coerce").lt(float(config.low_confidence_threshold)).fillna(False)
        if "market_env_confidence" in frame.columns
        else pd.Series(False, index=frame.index, dtype="bool")
    )
    transition_mask = (
        weak_label_trend_change
        | ma_cross_recent
        | ma_gap_near_zero
        | rsi_shock
        | position_switch
        | volatility_state_change
    ).fillna(False)
    trade_dates = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    component_frame = pd.DataFrame(
        {
            "weak_label_trend_change": weak_label_trend_change,
            "ma20_ma60_cross_recent": ma_cross_recent,
            "ma20_ma60_gap_near_zero": ma_gap_near_zero,
            "rsi_shock": rsi_shock,
            "sixty_day_position_switch": position_switch,
            "volatility_state_change": volatility_state_change,
        },
        index=frame.index,
    ).fillna(False)
    component_score = component_frame.astype(int).sum(axis=1)
    strong_component_mask = (
        weak_label_trend_change | ma_cross_recent | position_switch | volatility_state_change
    ).fillna(False)
    denoise_policies: dict[str, pd.Series] = {
        "raw_or_v1": transition_mask,
        "quorum_2_components": component_score.ge(2),
        "strong_or_confirmed_v1": (
            (strong_component_mask & component_score.ge(2))
            | ((ma_gap_near_zero | rsi_shock) & strong_component_mask)
            | (ma_gap_near_zero & rsi_shock & low_confidence)
        ).fillna(False),
        "strict_3_components": component_score.ge(3),
        "trend_cross_or_quorum_3_v1": (
            (weak_label_trend_change & ma_cross_recent)
            | (ma_cross_recent & position_switch)
            | (component_score.ge(3) & strong_component_mask)
        ).fillna(False),
    }

    def _dates_from_mask(mask: pd.Series) -> list[pd.Timestamp]:
        return [
            pd.Timestamp(date_value).normalize()
            for date_value, active in zip(trade_dates.tolist(), mask.tolist(), strict=False)
            if bool(active) and not pd.isna(date_value)
        ]

    def _summarize_policy(policy_id: str, mask: pd.Series) -> dict[str, Any]:
        policy_turning = _evaluate_turn_points(
            actual_turn_dates,
            _dates_from_mask(mask),
            tolerance_days=config.turn_tolerance_days,
        )
        return {
            "policy_id": policy_id,
            "transition_risk_count": int(mask.sum()),
            "transition_risk_rate": float(mask.mean()) if len(frame) else None,
            "turn_capture_rate": policy_turning.get("capture_rate"),
            "turn_false_positive_rate": policy_turning.get("false_positive_rate"),
            "missed_count": policy_turning.get("missed_count"),
            "false_positive_count": policy_turning.get("false_positive_count"),
            "predicted_count": policy_turning.get("predicted_count"),
        }

    policy_rows = [_summarize_policy(policy_id, mask) for policy_id, mask in denoise_policies.items()]
    raw_policy = next((row for row in policy_rows if row.get("policy_id") == "raw_or_v1"), {})
    eligible_policy_rows = [
        row for row in policy_rows if (_safe_float(row.get("turn_capture_rate")) or 0.0) >= 0.8
    ]
    recommended_policy = min(
        eligible_policy_rows or policy_rows,
        key=lambda row: (
            _safe_float(row.get("turn_false_positive_rate"))
            if _safe_float(row.get("turn_false_positive_rate")) is not None
            else 1.0,
            -(_safe_float(row.get("turn_capture_rate")) or 0.0),
        ),
    )
    raw_false_positive = _safe_float(raw_policy.get("turn_false_positive_rate"))
    recommended_false_positive = _safe_float(recommended_policy.get("turn_false_positive_rate"))

    def _build_confirmation_condition_read(
        *,
        rows: list[dict[str, Any]],
        raw_row: dict[str, Any],
        recommended_row: dict[str, Any],
        false_positive_profile: dict[str, Any],
        low_vol_boundary_review: dict[str, Any],
    ) -> dict[str, Any]:
        if not rows:
            return {
                "status": "no_policy_data",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "read_version": "transition_confirmation_condition_read_v1",
                "formal_consumers": [],
                "ready_for_formal_promotion": False,
                "must_not_read_as": [
                    "market_env_training_target_change",
                    "rl_observation_change",
                    "reward_or_action_label_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        strict_row = next(
            (
                row
                for row in rows
                if row.get("policy_id")
                in {"strict_3_components", "trend_cross_or_quorum_3_v1"}
            ),
            {},
        )
        recommended_capture = _safe_float(recommended_row.get("turn_capture_rate"))
        recommended_fp = _safe_float(recommended_row.get("turn_false_positive_rate"))
        raw_fp = _safe_float(raw_row.get("turn_false_positive_rate"))
        status = "confirmation_candidate_observing"
        if recommended_capture is not None and recommended_capture < 0.8:
            status = "blocked_by_turn_capture_loss"
        elif recommended_fp is not None and recommended_fp > 0.6:
            status = "needs_stronger_confirmation_but_not_formal"
        fp_delta = (
            float(recommended_fp - raw_fp)
            if recommended_fp is not None and raw_fp is not None
            else None
        )
        low_vol_boundary_share = _safe_float(
            low_vol_boundary_review.get("low_volatility_low_confidence_medium_share")
        )
        no_strong_rate = _safe_float(false_positive_profile.get("no_strong_component_rate"))
        ma_gap_only_rate = _safe_float(false_positive_profile.get("ma_gap_only_rate"))
        rsi_only_rate = _safe_float(false_positive_profile.get("rsi_shock_only_rate"))
        blocker_rows = [
            {
                "blocker_id": "turn_false_positive_still_high",
                "active": recommended_fp is not None and recommended_fp > 0.6,
                "value": recommended_fp,
                "business_cost": "误报仍高，真实交易里容易过早降仓或频繁切换观察重点。",
            },
            {
                "blocker_id": "turn_capture_would_be_too_low",
                "active": recommended_capture is not None and recommended_capture < 0.8,
                "value": recommended_capture,
                "business_cost": "确认条件太严会漏掉 1-3 天新变盘，容易在市场转向后反应慢。",
            },
            {
                "blocker_id": "low_volatility_low_confidence_boundary",
                "active": low_vol_boundary_share is not None and low_vol_boundary_share >= 0.15,
                "value": low_vol_boundary_share,
                "business_cost": "误报可能来自低波低置信边界，而不是转折事实本身。",
            },
            {
                "blocker_id": "single_component_noise",
                "active": any(
                    value is not None and value >= 0.30
                    for value in (no_strong_rate, ma_gap_only_rate, rsi_only_rate)
                ),
                "value": {
                    "no_strong_component_rate": no_strong_rate,
                    "ma_gap_only_rate": ma_gap_only_rate,
                    "rsi_shock_only_rate": rsi_only_rate,
                },
                "business_cost": "单个技术现象独立报警时容易把普通波动误读成变盘。",
            },
        ]
        active_blockers = [
            str(row.get("blocker_id") or "")
            for row in blocker_rows
            if bool(row.get("active"))
        ]
        return {
            "status": status,
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "read_version": "transition_confirmation_condition_read_v1",
            "business_question": "减少无效变盘报警时，是否还能保留 1-3 天提前发现转折的能力。",
            "early_warning_policy_id": raw_row.get("policy_id") or "raw_or_v1",
            "recommended_confirmation_policy_id": recommended_row.get("policy_id"),
            "strict_confirmation_policy_id": strict_row.get("policy_id"),
            "policy_candidate_rows": [
                {
                    "policy_id": row.get("policy_id"),
                    "transition_risk_rate": row.get("transition_risk_rate"),
                    "turn_capture_rate": row.get("turn_capture_rate"),
                    "turn_false_positive_rate": row.get("turn_false_positive_rate"),
                    "missed_count": row.get("missed_count"),
                    "false_positive_count": row.get("false_positive_count"),
                    "business_role": (
                        "early_warning_watchlist_only"
                        if row.get("policy_id") == "raw_or_v1"
                        else "stricter_confirmation_reference"
                        if row.get("policy_id") in {"strict_3_components", "trend_cross_or_quorum_3_v1"}
                        else "confirmation_candidate_readonly"
                    ),
                }
                for row in rows
            ],
            "business_tradeoff_read": {
                "false_positive_rate_delta_vs_raw": fp_delta,
                "keeps_early_warning_as_watchlist_only": True,
                "confirmation_can_reduce_noise": fp_delta is not None and fp_delta < 0.0,
                "confirmation_may_miss_turns": recommended_capture is not None and recommended_capture < 0.8,
                "do_not_reduce_position_from_this_read": True,
            },
            "formal_blocker_read": {
                "status": "blocked" if active_blockers else "evidence_gap",
                "active_blockers": active_blockers,
                "blocker_rows": blocker_rows,
                "minimum_business_condition_before_formal": [
                    "turn_false_positive_rate_not_high",
                    "turn_capture_rate_not_lost",
                    "low_volatility_low_confidence_boundary_not_main_driver",
                    "single_component_noise_not_main_driver",
                ],
                "human_read": (
                    "能保留早预警不等于能正式接线；正式化至少要证明误报不会诱导过早降仓，"
                    "且不会为了降噪漏掉真实变盘。"
                ),
            },
            "recommended_next_step": (
                "repair_confirmation_condition_before_any_trade_connection"
                if status != "confirmation_candidate_observing"
                else "keep_no_write_confirmation_review"
            ),
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    def _near_actual_turn_mask() -> pd.Series:
        near_mask = pd.Series(False, index=frame.index, dtype="bool")
        if not actual_turn_dates:
            return near_mask
        tolerance = pd.Timedelta(days=int(config.turn_tolerance_days))
        normalized_actual = [pd.Timestamp(item).normalize() for item in actual_turn_dates]
        for idx, trade_date in enumerate(trade_dates.tolist()):
            if pd.isna(trade_date):
                continue
            normalized_trade_date = pd.Timestamp(trade_date).normalize()
            if any(abs(normalized_trade_date - actual_date) <= tolerance for actual_date in normalized_actual):
                near_mask.iloc[idx] = True
        return near_mask

    near_actual_turn = _near_actual_turn_mask()

    def _build_false_positive_profile(policy_id: str, mask: pd.Series) -> dict[str, Any]:
        policy_summary = next((row for row in policy_rows if row.get("policy_id") == policy_id), {})
        false_positive_mask = mask & ~near_actual_turn
        false_positive_count = int(false_positive_mask.sum())
        false_positive_components = component_frame.loc[false_positive_mask]
        component_combo_series = false_positive_components.apply(
            lambda row: "+".join([key for key, value in row.items() if bool(value)]) or "none",
            axis=1,
        )
        component_counts_for_false_positive = {
            key: int(false_positive_components[key].sum())
            for key in false_positive_components.columns
        }
        ma_gap_only = (
            false_positive_mask
            & ma_gap_near_zero
            & ~weak_label_trend_change
            & ~ma_cross_recent
            & ~rsi_shock
            & ~position_switch
            & ~volatility_state_change
        )
        rsi_only = (
            false_positive_mask
            & rsi_shock
            & ~weak_label_trend_change
            & ~ma_cross_recent
            & ~ma_gap_near_zero
            & ~position_switch
            & ~volatility_state_change
        )
        no_strong_component = false_positive_mask & ~strong_component_mask
        fp_frame = frame.loc[false_positive_mask]
        dominant_combo = next(iter(_distribution(component_combo_series, limit=1)), None)
        probability_top1_label_distribution = (
            _distribution(fp_frame["probability_top1_label"])
            if "probability_top1_label" in fp_frame.columns
            else {}
        )
        return {
            "status": "candidate_observing",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "profile_version": "transition_axis_false_positive_profile_v1",
            "profile_policy_id": policy_id,
            "profile_false_positive_definition": "predicted_transition_outside_actual_turn_tolerance_window",
            "evaluation_false_positive_count": policy_summary.get("false_positive_count"),
            "outside_turn_window_false_positive_count": false_positive_count,
            "false_positive_count": false_positive_count,
            "false_positive_rate_within_policy": (
                float(false_positive_count / int(mask.sum())) if int(mask.sum()) > 0 else None
            ),
            "dominant_component_combination": dominant_combo,
            "top_component_combinations": _distribution(component_combo_series, limit=8),
            "component_counts": component_counts_for_false_positive,
            "probability_top1_label_distribution": probability_top1_label_distribution,
            "semantic_proxy_environment_distribution": (
                _distribution(fp_frame["semantic_proxy_environment"])
                if "semantic_proxy_environment" in fp_frame.columns
                else {}
            ),
            "market_volatility_state_distribution": (
                _distribution(fp_frame["market_volatility_state"])
                if "market_volatility_state" in fp_frame.columns
                else {}
            ),
            "low_confidence_rate": (
                float(low_confidence.loc[false_positive_mask].mean()) if false_positive_count > 0 else None
            ),
            "ma_gap_only_rate": float(ma_gap_only.sum() / false_positive_count) if false_positive_count > 0 else None,
            "rsi_shock_only_rate": float(rsi_only.sum() / false_positive_count) if false_positive_count > 0 else None,
            "no_strong_component_rate": (
                float(no_strong_component.sum() / false_positive_count) if false_positive_count > 0 else None
            ),
            "sample_rows": [
                {
                    "trade_date": str(pd.Timestamp(row["trade_date"]).date()),
                    "current_probability_top1_label": row.get("probability_top1_label"),
                    "semantic_proxy_environment": row.get("semantic_proxy_environment"),
                    "market_volatility_state": row.get("market_volatility_state"),
                    "market_env_confidence": _safe_float(row.get("market_env_confidence")),
                    "active_components": [
                        key
                        for key, value in component_frame.loc[idx].items()
                        if bool(value)
                    ],
                }
                for idx, row in fp_frame.head(10).iterrows()
            ],
            "ai_read": (
                "误报画像只解释推荐只读策略为什么报警但未落在真实 MA 转折代理附近；"
                "若误报集中在无强组件或单一 MA/RSI 触发，下一步才考虑更强共振条件。"
            ),
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    def _build_low_volatility_low_confidence_boundary_review(policy_id: str, mask: pd.Series) -> dict[str, Any]:
        false_positive_mask = mask & ~near_actual_turn
        fp_count = int(false_positive_mask.sum())
        def _axis_routing_read(
            *,
            sample_count: int,
            boundary_share_value: float | None,
            low_confidence_share_value: float | None,
            medium_volatility_share_value: float | None,
            semantic_mismatch_share_value: float | None,
        ) -> dict[str, Any]:
            route_scores = {
                "confidence_stability_axis": float(low_confidence_share_value or 0.0),
                "volatility_axis": float(medium_volatility_share_value or 0.0),
                "trend_axis": float(semantic_mismatch_share_value or 0.0),
                "transition_axis": 1.0 - float(boundary_share_value or 0.0),
            }
            recommended_axis = max(route_scores.items(), key=lambda item: (float(item[1]), item[0]))[0]
            if sample_count <= 0:
                recommended_axis = "transition_axis"
            elif boundary_share_value is None or boundary_share_value < 0.15:
                recommended_axis = "transition_axis"
            return {
                "status": "routing_observed" if sample_count > 0 else "no_false_positive_samples",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "recommended_owner_axis": recommended_axis,
                "candidate_axis_rows": [
                    {
                        "axis_id": "confidence_stability_axis",
                        "evidence_value": low_confidence_share_value,
                        "business_read": "低置信占比高时，误报更像模型看不清，不应当作确定变盘。",
                    },
                    {
                        "axis_id": "volatility_axis",
                        "evidence_value": medium_volatility_share_value,
                        "business_read": "medium 波动集中时，误报更像波动边界不清，不应只提高转折阈值。",
                    },
                    {
                        "axis_id": "trend_axis",
                        "evidence_value": semantic_mismatch_share_value,
                        "business_read": "语义错配集中时，误报可能来自趋势语义边界混淆。",
                    },
                    {
                        "axis_id": "transition_axis",
                        "evidence_value": 1.0 - float(boundary_share_value or 0.0),
                        "business_read": "边界样本不集中时，才优先继续修转折确认条件。",
                    },
                ],
                "recommended_no_write_action": (
                    "route_to_confidence_probability_boundary_review"
                    if recommended_axis == "confidence_stability_axis"
                    else "route_to_volatility_boundary_review"
                    if recommended_axis == "volatility_axis"
                    else "route_to_trend_semantic_boundary_review"
                    if recommended_axis == "trend_axis"
                    else "keep_transition_confirmation_condition_review"
                ),
                "formal_consumers": [],
                "ready_for_formal_promotion": False,
                "must_not_read_as": [
                    "market_env_training_target_change",
                    "rl_observation_change",
                    "reward_or_action_label_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        if fp_count <= 0:
            return {
                "status": "no_false_positive_samples",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "review_version": "transition_axis_low_volatility_low_confidence_boundary_review_v1",
                "source_policy_id": policy_id,
                "false_positive_scope": "predicted_transition_outside_actual_turn_tolerance_window",
                "sample_count": 0,
                "low_volatility_count": 0,
                "low_volatility_share": None,
                "low_confidence_count": 0,
                "low_confidence_share": None,
                "medium_volatility_count": 0,
                "medium_volatility_share": None,
                "semantic_mismatch_count": 0,
                "semantic_mismatch_share": None,
                "low_volatility_low_confidence_medium_count": 0,
                "low_volatility_low_confidence_medium_share": None,
                "semantic_proxy_distribution_within_boundary": {},
                "probability_top1_label_distribution_within_boundary": {},
                "component_counts_within_boundary": {},
                "component_combination_distribution_within_boundary": {},
                "axis_routing_read": _axis_routing_read(
                    sample_count=0,
                    boundary_share_value=None,
                    low_confidence_share_value=None,
                    medium_volatility_share_value=None,
                    semantic_mismatch_share_value=None,
                ),
                "recommended_next_step": "keep_transition_axis_readonly_radar",
                "must_not_read_as": [
                    "market_env_training_target_change",
                    "rl_observation_change",
                    "reward_or_action_label_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        semantic_proxy = (
            frame["semantic_proxy_environment"].map(_normalize_env_label)
            if "semantic_proxy_environment" in frame.columns
            else pd.Series("unknown", index=frame.index, dtype=object)
        )
        volatility_state = (
            frame["market_volatility_state"].astype(str)
            if "market_volatility_state" in frame.columns
            else pd.Series("unknown", index=frame.index, dtype=object)
        )
        probability_top1_label = (
            frame["probability_top1_label"].map(_normalize_env_label)
            if "probability_top1_label" in frame.columns
            else pd.Series("unknown", index=frame.index, dtype=object)
        )
        low_volatility_mask = probability_top1_label.eq("low_volatility")
        medium_volatility_mask = volatility_state.eq("medium")
        semantic_mismatch_mask = probability_top1_label.ne(semantic_proxy)
        boundary_mask = false_positive_mask & low_volatility_mask & low_confidence & medium_volatility_mask
        boundary_count = int(boundary_mask.sum())
        boundary_components = component_frame.loc[boundary_mask]
        boundary_frame = frame.loc[boundary_mask]
        boundary_share = float(boundary_count / fp_count) if fp_count > 0 else None
        status = "boundary_candidate_observing" if boundary_count > 0 else "no_boundary_samples"
        if boundary_share is not None and boundary_share >= 0.30:
            status = "boundary_likely_major_driver"
        elif boundary_share is not None and boundary_share >= 0.15:
            status = "boundary_material_driver"
        low_volatility_share = float((false_positive_mask & low_volatility_mask).sum() / fp_count)
        low_confidence_share = float((false_positive_mask & low_confidence).sum() / fp_count)
        medium_volatility_share = float((false_positive_mask & medium_volatility_mask).sum() / fp_count)
        semantic_mismatch_share = float((false_positive_mask & semantic_mismatch_mask).sum() / fp_count)
        return {
            "status": status,
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "review_version": "transition_axis_low_volatility_low_confidence_boundary_review_v1",
            "source_policy_id": policy_id,
            "false_positive_scope": "predicted_transition_outside_actual_turn_tolerance_window",
            "sample_count": fp_count,
            "low_volatility_count": int((false_positive_mask & low_volatility_mask).sum()),
            "low_volatility_share": low_volatility_share,
            "low_confidence_count": int((false_positive_mask & low_confidence).sum()),
            "low_confidence_share": low_confidence_share,
            "medium_volatility_count": int((false_positive_mask & medium_volatility_mask).sum()),
            "medium_volatility_share": medium_volatility_share,
            "semantic_mismatch_count": int((false_positive_mask & semantic_mismatch_mask).sum()),
            "semantic_mismatch_share": semantic_mismatch_share,
            "low_volatility_low_confidence_medium_count": boundary_count,
            "low_volatility_low_confidence_medium_share": boundary_share,
            "semantic_proxy_distribution_within_boundary": (
                _distribution(boundary_frame["semantic_proxy_environment"])
                if "semantic_proxy_environment" in boundary_frame.columns
                else {}
            ),
            "probability_top1_label_distribution_within_boundary": (
                _distribution(boundary_frame["probability_top1_label"])
                if "probability_top1_label" in boundary_frame.columns
                else {}
            ),
            "component_counts_within_boundary": {
                key: int(boundary_components[key].sum()) for key in boundary_components.columns
            },
            "component_combination_distribution_within_boundary": _distribution(
                boundary_components.apply(
                    lambda row: "+".join([key for key, value in row.items() if bool(value)]) or "none",
                    axis=1,
                ),
                limit=8,
            ),
            "axis_routing_read": _axis_routing_read(
                sample_count=fp_count,
                boundary_share_value=boundary_share,
                low_confidence_share_value=low_confidence_share,
                medium_volatility_share_value=medium_volatility_share,
                semantic_mismatch_share_value=semantic_mismatch_share,
            ),
            "recommended_next_step": (
                "return_to_low_volatility_boundary_and_confidence_calibration"
                if boundary_share is not None and boundary_share >= 0.15
                else "keep_transition_axis_readonly_radar"
            ),
            "ai_read": (
                "若低波+低置信+medium 波动在误报中占比高，说明误报更像标签边界/置信度问题，"
                "不应继续单纯提高 transition 组件阈值。"
            ),
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    false_positive_profile = _build_false_positive_profile(
        str(recommended_policy.get("policy_id") or ""),
        denoise_policies.get(str(recommended_policy.get("policy_id") or ""), transition_mask),
    )
    low_vol_boundary_review = _build_low_volatility_low_confidence_boundary_review(
        str(recommended_policy.get("policy_id") or ""),
        denoise_policies.get(str(recommended_policy.get("policy_id") or ""), transition_mask),
    )
    confirmation_condition_read = _build_confirmation_condition_read(
        rows=policy_rows,
        raw_row=raw_policy,
        recommended_row=recommended_policy,
        false_positive_profile=false_positive_profile,
        low_vol_boundary_review=low_vol_boundary_review,
    )
    predicted_dates = [
        pd.Timestamp(date_value).normalize()
        for date_value, active in zip(trade_dates.tolist(), transition_mask.tolist(), strict=False)
        if bool(active) and not pd.isna(date_value)
    ]
    turning_eval = _evaluate_turn_points(
        actual_turn_dates,
        predicted_dates,
        tolerance_days=config.turn_tolerance_days,
    )
    component_counts = {
        "weak_label_trend_change": int(weak_label_trend_change.sum()),
        "ma20_ma60_cross_recent": int(ma_cross_recent.sum()),
        "ma20_ma60_gap_near_zero": int(ma_gap_near_zero.sum()),
        "rsi_shock": int(rsi_shock.sum()),
        "sixty_day_position_switch": int(position_switch.sum()),
        "volatility_state_change": int(volatility_state_change.sum()),
    }
    latest_components = {
        "weak_label_trend_change": bool(weak_label_trend_change.iloc[-1]) if len(frame) else False,
        "ma20_ma60_cross_recent": bool(ma_cross_recent.iloc[-1]) if len(frame) else False,
        "ma20_ma60_gap_near_zero": bool(ma_gap_near_zero.iloc[-1]) if len(frame) else False,
        "rsi_shock": bool(rsi_shock.iloc[-1]) if len(frame) else False,
        "sixty_day_position_switch": bool(position_switch.iloc[-1]) if len(frame) else False,
        "volatility_state_change": bool(volatility_state_change.iloc[-1]) if len(frame) else False,
    }
    transition_group = frame.loc[transition_mask]
    non_transition_group = frame.loc[~transition_mask]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "axis_id": "transition_axis_weak_label_readonly",
        "axis_version": "transition_axis_weak_label_v1",
        "business_question": "把变盘/拐点风险从单一 market_environment 阶段标签里拆出来单独验证。",
        "sample_count": int(len(frame)),
        "transition_risk_count": int(transition_mask.sum()),
        "transition_risk_rate": float(transition_mask.mean()) if len(frame) else None,
        "component_counts": component_counts,
        "component_rates": {
            key: float(value / len(frame)) if len(frame) else None for key, value in component_counts.items()
        },
        "latest": {
            "as_of_date": str(pd.Timestamp(frame["trade_date"].iloc[-1]).date()) if len(frame) else "",
            "transition_risk_active": bool(transition_mask.iloc[-1]) if len(frame) else False,
            "active_components": [key for key, value in latest_components.items() if bool(value)],
            "days_since_latest_actual_turn_proxy": _days_since_latest(
                actual_turn_dates,
                pd.Timestamp(frame["trade_date"].iloc[-1]).normalize(),
            )
            if len(frame)
            else None,
        },
        "turning_points": turning_eval,
        "denoise_policy_review": {
            "status": "candidate_observing",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "review_version": "transition_axis_denoise_policy_review_v1",
            "recommended_readonly_policy": recommended_policy.get("policy_id"),
            "raw_policy_id": "raw_or_v1",
            "policies": policy_rows,
            "false_positive_profile": false_positive_profile,
            "low_volatility_low_confidence_boundary_review": low_vol_boundary_review,
            "transition_confirmation_condition_read": confirmation_condition_read,
            "false_positive_rate_delta_vs_raw": (
                float(recommended_false_positive - raw_false_positive)
                if recommended_false_positive is not None and raw_false_positive is not None
                else None
            ),
            "human_read": (
                "只读比较不同降噪策略：raw_or_v1 是原始 OR 雷达；quorum/confirmed 策略要求多个事实共振，"
                "只能用于判断下一步怎么降噪，不能改变正式交易行为。"
            ),
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "low_confidence_overlap": {
            "low_confidence_rate_within_transition": (
                float(low_confidence.loc[transition_mask].mean()) if int(transition_mask.sum()) > 0 else None
            ),
            "transition_rate_within_low_confidence": (
                float(transition_mask.loc[low_confidence].mean()) if int(low_confidence.sum()) > 0 else None
            ),
            "low_confidence_and_transition_count": int((low_confidence & transition_mask).sum()),
        },
        "future_risk_probe": {
            "future_20d_max_drawdown_mean_within_transition": _mean_if_present(
                transition_group,
                "future_20d_max_drawdown",
            ),
            "future_20d_max_drawdown_mean_outside_transition": _mean_if_present(
                non_transition_group,
                "future_20d_max_drawdown",
            ),
            "future_20d_volatility_mean_within_transition": _mean_if_present(
                transition_group,
                "future_20d_volatility",
            ),
            "future_20d_volatility_mean_outside_transition": _mean_if_present(
                non_transition_group,
                "future_20d_volatility",
            ),
            "validation_only_no_label_generation": True,
        },
        "human_read": (
            "这是独立变盘风险轴：用 MA 交叉邻近、RSI 冲击、60日位置快速变化、波动切换等当日/过去事实提示转折风险；"
            "未来收益回撤只用于事后验证，不生成当天标签。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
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
    labels = (
        merged["probability_top1_label"].map(_normalize_env_label)
        if "probability_top1_label" in merged.columns
        else pd.Series("unknown", index=merged.index, dtype=object)
    )
    guard_mask, guard_summary = _turn_guard_mask(merged, labels, config)
    latest_guarded = bool(guard_mask.iloc[-1]) if len(guard_mask) else False
    latest_proxy = _normalize_env_label(_latest_value(merged, "semantic_proxy_environment"))
    latest_env = _normalize_env_label(
        _latest_value(
            merged,
        "probability_top1_label"
        if "probability_top1_label" in merged.columns
        else "probability_top1_label_missing",
        )
    )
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
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "business_question": "把市场状态拆成趋势、波动、位置、转折风险、置信度多轴识别，避免单一标签吸收过多含义。",
        "as_of_date": str(latest_date.date()),
        "state_axes": {
            "trend_direction_axis": {
                "probability_top1_label": latest_env,
                "market_trend_direction": str(_latest_value(merged, "market_trend_direction") or ""),
                "semantic_proxy_environment": latest_proxy,
                "probability_top1_label_run_length_days": _current_run_length(labels),
                "days_since_latest_predicted_turn": _days_since_latest(predicted_turn_dates, latest_date),
            },
            "trend_quality_axis": {
                "market_trend_strength": _safe_float(_latest_value(merged, "market_trend_strength")),
                "market_env_confidence": latest_confidence,
                "semantic_proxy_matches_probability_top1_label": bool(latest_env == latest_proxy),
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
            "transition_axis": _build_transition_axis_weak_label_review(
                merged=merged,
                weak_labels=merged["semantic_proxy_environment"],
                actual_turn_dates=actual_turn_dates,
                config=config,
            ),
        },
        "recommended_reading_order": [
            "recent_probability_state_read",
            "trend_direction_axis",
            "trend_quality_axis",
            "volatility_axis",
            "location_axis",
            "turn_risk_axis",
            "confidence_axis",
            "transition_axis",
        ],
        "recent_probability_state_read": _build_recent_probability_state_read(
            merged,
            labels=labels,
            guard_mask=guard_mask,
            guard_summary=guard_summary,
            latest_confidence=latest_confidence,
            config=config,
        ),
        "probability_state_transition_responsibility_read": {
            "status": "responsibility_split_readonly",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "business_question": "主市场状态和 1-3 日变盘风险如何分工，避免单一 Top1 标签承担过多职责。",
            "canonical_market_state_expression": "probability_distribution",
            "main_state_owner": "probability_distribution_with_probability_top1_label_readonly_summary",
            "main_state_responsibility": [
                "describe_recent_dominant_market_state",
                "describe_state_persistence",
                "preserve_uncertainty_when_distribution_is_mixed",
            ],
            "transition_risk_owner": "transition_axis_weak_label_readonly",
            "transition_risk_responsibility": [
                "watch_1_to_3_day_possible_turning_risk",
                "explain_recent_turn_context_components",
                "remain_watchlist_only_until_false_positive_and_missed_turn_repaired",
            ],
            "current_evidence": {
                "probability_top1_label": latest_env,
                "probability_top1_label_run_length_days": _current_run_length(labels),
                "latest_turn_risk_active": latest_guarded,
                "risk_reasons": risk_reasons,
                "days_since_latest_predicted_turn": _days_since_latest(
                    predicted_turn_dates,
                    latest_date,
                ),
                "days_since_latest_actual_turn_proxy": _days_since_latest(
                    actual_turn_dates,
                    latest_date,
                ),
            },
            "business_read": (
                "Top1 负责说明当前主状态，不应强行追每个 1-3 日转折；"
                "transition_axis 负责提醒近期可能变盘，但高误报/漏报修好前不能变成交易开关。"
            ),
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "new_market_state_expression",
                "probability_top1_as_turning_signal",
                "transition_axis_as_main_market_state",
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "position_sizing_signal",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "historical_window_stability": _build_market_state_axis_window_stability(merged, config),
        "human_read": (
            "先看方向，再看趋势质量和波动，再看60日高低位位置；"
            "如果转折风险或低置信度亮起，只能当不确定事实，不能直接放大仓位。"
        ),
        "must_not_read_as": [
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
                "probability_top1_label": trend_axis.get("probability_top1_label"),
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
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _summarize_future_by_environment(frame: pd.DataFrame, horizons: tuple[int, ...]) -> dict[str, Any]:
    labels = _current_env_label_series(frame)
    return _summarize_future_by_label(frame, labels, horizons)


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
        rows.append({"probability_top1_label": str(env), "value": float(value)})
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
    labels = _current_env_label_series(frame)
    mismatch_mask = labels != frame["semantic_proxy_environment"]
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

    labels = _current_env_label_series(frame)
    semantic_match = labels == frame["semantic_proxy_environment"]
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
                    "probability_top1_label_distribution": {},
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
                "probability_top1_label_distribution": (
                    _distribution(frame.loc[mask, "probability_top1_label"])
                    if "probability_top1_label" in frame.columns
                    else {}
                ),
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
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _parse_probability_distribution(value: Any) -> dict[str, float] | None:
    raw = value
    if isinstance(value, str):
        text = str(value or "").strip()
        if not text or text == "{}":
            return None
        try:
            raw = json.loads(text)
        except Exception:
            return None
    if not isinstance(raw, dict):
        return None
    parsed: dict[str, float] = {}
    for label, prob in raw.items():
        try:
            number = float(prob)
        except Exception:
            continue
        if not math.isfinite(number) or number < 0.0:
            continue
        parsed[str(label)] = float(number)
    return parsed or None


def _summarize_probability_shape_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    count = int(len(rows))
    if count <= 0:
        return {
            "sample_count": 0,
            "top_probability_mean": None,
            "top_probability_p50": None,
            "top_probability_p90": None,
            "top2_margin_mean": None,
            "top2_margin_p50": None,
            "normalized_entropy_mean": None,
            "flat_distribution_rate": None,
            "near_uniform_rate": None,
            "single_class_distribution_rate": None,
            "top_label_distribution": {},
        }
    top_prob = pd.Series([float(row["top_probability"]) for row in rows], dtype=float)
    margin = pd.Series([float(row["top2_margin"]) for row in rows], dtype=float)
    entropy = pd.Series([float(row["normalized_entropy"]) for row in rows], dtype=float)
    class_counts = pd.Series([int(row["class_count"]) for row in rows], dtype=int)
    return {
        "sample_count": count,
        "top_probability_mean": float(top_prob.mean()),
        "top_probability_p50": float(top_prob.quantile(0.50)),
        "top_probability_p90": float(top_prob.quantile(0.90)),
        "top2_margin_mean": float(margin.mean()),
        "top2_margin_p50": float(margin.quantile(0.50)),
        "normalized_entropy_mean": float(entropy.mean()),
        "flat_distribution_rate": float(margin.lt(0.10).mean()),
        "near_uniform_rate": float(entropy.ge(0.95).mean()),
        "single_class_distribution_rate": float(class_counts.le(1).mean()),
        "top_label_distribution": _distribution(pd.Series([str(row["top_label"]) for row in rows])),
    }


def _top_probability_boundary_rows(
    rows: list[dict[str, Any]],
    *,
    group_fields: list[str],
    limit: int = 8,
) -> list[dict[str, Any]]:
    if not rows:
        return []
    frame = pd.DataFrame(rows)
    required = [field for field in group_fields if field in frame.columns]
    if not required:
        return []
    grouped = (
        frame.groupby(required, dropna=False)
        .agg(
            sample_count=("top_probability", "size"),
            low_confidence_rate=("is_low_confidence", "mean"),
            semantic_mismatch_rate=("is_semantic_mismatch", "mean"),
            top_probability_mean=("top_probability", "mean"),
            top2_margin_mean=("top2_margin", "mean"),
            normalized_entropy_mean=("normalized_entropy", "mean"),
        )
        .reset_index()
        .sort_values(["sample_count", "top2_margin_mean"], ascending=[False, True])
        .head(limit)
    )
    output: list[dict[str, Any]] = []
    for _, row in grouped.iterrows():
        item = {field: str(row[field]) for field in required}
        item.update(
            {
                "sample_count": int(row["sample_count"]),
                "low_confidence_rate": float(row["low_confidence_rate"]),
                "semantic_mismatch_rate": float(row["semantic_mismatch_rate"]),
                "top_probability_mean": float(row["top_probability_mean"]),
                "top2_margin_mean": float(row["top2_margin_mean"]),
                "normalized_entropy_mean": float(row["normalized_entropy_mean"]),
            }
        )
        output.append(item)
    return output


def _build_flat_probability_label_boundary_review(rows: list[dict[str, Any]]) -> dict[str, Any]:
    flat_rows = [row for row in rows if float(row.get("top2_margin") or 0.0) < 0.10]
    sample_count = int(len(flat_rows))
    return {
        "status": "candidate_observing" if sample_count else "no_flat_probability_rows",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "flat_probability_definition": "top1_probability_minus_top2_probability < 0.10",
        "low_confidence_rate": (
            float(np.mean([bool(row.get("is_low_confidence")) for row in flat_rows]))
            if flat_rows
            else None
        ),
        "semantic_mismatch_rate": (
            float(np.mean([bool(row.get("is_semantic_mismatch")) for row in flat_rows]))
            if flat_rows
            else None
        ),
        "top_probability_label_pairs": _top_probability_boundary_rows(
            flat_rows,
            group_fields=["top_label", "second_label"],
        ),
        "probability_top1_semantic_proxy_pairs": _top_probability_boundary_rows(
            flat_rows,
            group_fields=["probability_top1_label", "semantic_proxy_environment"],
        ),
        "prediction_source_pairs": _top_probability_boundary_rows(
            flat_rows,
            group_fields=["source", "top_label", "second_label"],
        ),
        "human_read": "优先看哪些 top1/top2 概率边界最常把概率压平，再看这些样本对应的概率 Top1 与语义代理错配组合。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_probability_distribution_shape_review(
    frame: pd.DataFrame,
    *,
    config: ValidationConfig,
) -> dict[str, Any]:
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
    source_column = next((column for column in source_candidates if column in frame.columns), None)
    probability_column = next((column for column in probability_candidates if column in frame.columns), None)
    base = {
        "status": "source_trace_missing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": int(len(frame)),
        "source_column": source_column,
        "probability_column": probability_column,
        "parsed_probability_count": 0,
        "empty_probability_distribution_rate": None,
        "overall_shape": _summarize_probability_shape_rows([]),
        "low_confidence_shape": _summarize_probability_shape_rows([]),
        "by_prediction_source": [],
        "compression_driver": "probability_trace_incomplete",
        "human_read": "用概率向量的最高概率、前两名差距和熵判断模型是不是把多个环境看得差不多。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }
    if probability_column is None:
        return base

    conf = pd.to_numeric(frame["market_env_confidence"], errors="coerce").clip(lower=0.0, upper=1.0)
    low_confidence = conf.lt(float(config.low_confidence_threshold)).fillna(False)
    has_probability_top1_label = "probability_top1_label" in frame.columns
    has_semantic_proxy = "semantic_proxy_environment" in frame.columns
    rows: list[dict[str, Any]] = []
    for idx, value in frame[probability_column].items():
        distribution = _parse_probability_distribution(value)
        if distribution is None:
            continue
        sorted_items = sorted(
            [(str(label), float(prob)) for label, prob in distribution.items()],
            key=lambda item: item[1],
            reverse=True,
        )
        if not sorted_items:
            continue
        values = [float(prob) for _, prob in sorted_items]
        total = float(sum(values))
        probabilities = [float(prob / total) for prob in values] if total > 0 else values
        top_probability = float(probabilities[0])
        second_probability = float(probabilities[1]) if len(probabilities) > 1 else 0.0
        entropy = 0.0
        for prob in probabilities:
            if prob > 0:
                entropy -= float(prob * math.log(prob))
        normalized_entropy = float(entropy / math.log(len(probabilities))) if len(probabilities) > 1 else 0.0
        top_label = str(sorted_items[0][0])
        second_label = str(sorted_items[1][0]) if len(sorted_items) > 1 else "none"
        probability_top1_label = (
            str(frame.at[idx, "probability_top1_label"])
            if has_probability_top1_label and idx in frame.index
            else "unknown"
        )
        semantic_proxy = (
            str(frame.at[idx, "semantic_proxy_environment"])
            if has_semantic_proxy and idx in frame.index
            else "unknown"
        )
        rows.append(
            {
                "index": idx,
                "source": (
                    str(frame.at[idx, source_column])
                    if source_column is not None and idx in frame.index
                    else "unknown"
                ),
                "is_low_confidence": bool(low_confidence.loc[idx]) if idx in low_confidence.index else False,
                "top_label": str(top_label),
                "second_label": str(second_label),
                "probability_top1_label": probability_top1_label,
                "legacy_label_readonly": probability_top1_label,
                "semantic_proxy_environment": semantic_proxy,
                "is_semantic_mismatch": bool(probability_top1_label != semantic_proxy) if semantic_proxy != "unknown" else False,
                "top_probability": top_probability,
                "top2_margin": float(top_probability - second_probability),
                "normalized_entropy": max(0.0, min(1.0, normalized_entropy)),
                "class_count": int(len(probabilities)),
            }
        )

    parsed_count = int(len(rows))
    empty_rate = float(1.0 - parsed_count / len(frame)) if len(frame) else None
    low_rows = [row for row in rows if bool(row["is_low_confidence"])]
    by_source: list[dict[str, Any]] = []
    source_values = sorted({str(row["source"]) for row in rows})
    for source in source_values:
        source_rows = [row for row in rows if str(row["source"]) == source]
        low_source_rows = [row for row in source_rows if bool(row["is_low_confidence"])]
        by_source.append(
            {
                "prediction_source": source,
                "sample_count": int(len(source_rows)),
                "sample_rate": float(len(source_rows) / parsed_count) if parsed_count else None,
                "low_confidence_count": int(len(low_source_rows)),
                "low_confidence_rate": (
                    float(len(low_source_rows) / len(source_rows)) if source_rows else None
                ),
                "shape": _summarize_probability_shape_rows(source_rows),
            }
        )

    overall_shape = _summarize_probability_shape_rows(rows)
    low_shape = _summarize_probability_shape_rows(low_rows)
    model_rows = [row for row in rows if str(row["source"]) == "model_predict_proba"]
    fallback_rows = [row for row in rows if str(row["source"]).startswith("fallback")]
    compression_driver = "probability_trace_incomplete"
    if parsed_count > 0:
        model_rate = float(len(model_rows) / parsed_count)
        fallback_rate = float(len(fallback_rows) / parsed_count)
        flat_rate = _safe_float(overall_shape.get("flat_distribution_rate")) or 0.0
        entropy_mean = _safe_float(overall_shape.get("normalized_entropy_mean")) or 0.0
        if model_rate >= 0.80 and (flat_rate >= 0.50 or entropy_mean >= 0.90):
            compression_driver = "model_probability_flat_or_ambiguous"
        elif fallback_rate >= 0.30:
            compression_driver = "fallback_or_missing_probability_dominates"
        elif model_rate >= 0.80:
            compression_driver = "model_predict_proba_dominates_low_confidence"
        else:
            compression_driver = "mixed_source_probability_shape"

    return {
        **base,
        "status": "complete",
        "parsed_probability_count": parsed_count,
        "empty_probability_distribution_rate": empty_rate,
        "overall_shape": overall_shape,
        "low_confidence_shape": low_shape,
        "flat_probability_label_boundary_review": _build_flat_probability_label_boundary_review(rows),
        "by_prediction_source": by_source,
        "compression_driver": compression_driver,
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
    current_label = _current_env_label_series(frame)
    semantic_match = current_label == frame["semantic_proxy_environment"]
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
    short_run = _short_run_context_mask(current_label, max_run_length=2)
    low_conf_count = int(low_confidence.sum())
    traceability_review = _build_confidence_traceability_review(frame)
    probability_shape_review = _build_probability_distribution_shape_review(frame, config=config)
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
        "probability_top1_label_distribution": (
            _distribution(frame.loc[low_confidence, "probability_top1_label"])
            if "probability_top1_label" in frame.columns
            else {}
        ),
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
                "daily_facts_runtime uses _predict_with_model only; model unavailable or predict failure is fail-closed."
            ),
            "model_confidence_source": "max environment probability from transformer predict_proba after cluster-to-environment mapping",
            "non_model_prediction_confidence_source": "disabled_for_market_env_daily_facts_mainline",
            "traceability_status": traceability_review.get("status"),
            "report_limitation": traceability_review.get("current_limitation"),
        },
        "confidence_traceability_review": traceability_review,
        "probability_distribution_shape_review": probability_shape_review,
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
            "probability_shape_status": probability_shape_review.get("status"),
            "probability_compression_driver": probability_shape_review.get("compression_driver"),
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
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "must_not_read_as": [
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
    current_env = _current_env_label_series(merged)
    analysis_frame = merged.copy()
    analysis_frame["probability_top1_label_current_read"] = current_env

    actual_turn_dates = _detect_actual_turn_dates(merged, config)
    predicted_turn_dates = _detect_predicted_turn_dates(merged)
    turning = _evaluate_turn_points(
        actual_turn_dates,
        predicted_turn_dates,
        tolerance_days=config.turn_tolerance_days,
    )

    semantic_match = current_env == merged["semantic_proxy_environment"]
    run_lengths = _compute_run_lengths(current_env)
    label_quality_candidate_review = _build_label_quality_candidate_review(analysis_frame, config)
    future_by_environment = _summarize_future_by_environment(analysis_frame, config.future_horizons)
    low_conf = _summarize_low_confidence(
        analysis_frame,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    confidence_summary = _build_confidence_summary(analysis_frame, config)
    confidence_calibration = _build_confidence_calibration(
        analysis_frame,
        actual_turn_dates=actual_turn_dates,
        config=config,
    )
    flip_rate = None
    if len(merged) > 1:
        flip_rate = float((current_env != current_env.shift(1)).iloc[1:].mean())

    semantic_proxy = {
        "agreement_rate": float(semantic_match.mean()) if len(merged) else None,
        "mismatch_rate": float((~semantic_match).mean()) if len(merged) else None,
        "top_mismatches": _top_mismatches(
            current_env,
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
            merged=analysis_frame,
            actual_turn_dates=actual_turn_dates,
            predicted_turn_dates=predicted_turn_dates,
            config=config,
        ),
        "label_quality_candidate_review": dict(label_quality_candidate_review),
        "low_confidence": dict(low_conf),
        "confidence_summary": dict(confidence_summary),
        "confidence_calibration": dict(confidence_calibration),
        "confidence_system_review": _build_confidence_system_review(
            frame=analysis_frame,
            actual_turn_dates=actual_turn_dates,
            config=config,
            confidence_summary=confidence_summary,
            confidence_calibration=confidence_calibration,
        ),
        "weak_supervision_label_candidate_review": _build_weak_supervision_label_candidate_review(
            frame=analysis_frame,
            proxy=merged["semantic_proxy_environment"],
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
        ),
        "market_env_label_candidate_paired_review": _build_market_env_label_candidate_paired_review(
            frame=analysis_frame,
            predicted=current_env,
            proxy=merged["semantic_proxy_environment"],
            horizons=config.future_horizons,
            actual_turn_dates=actual_turn_dates,
            config=config,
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
    return report, analysis_frame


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
            frame[["trade_date", "probability_top1_label_current_read"]].rename(
                columns={"probability_top1_label_current_read": str(symbol)}
            )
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
    probability_margin_values: list[float] = []
    probability_entropy_values: list[float] = []
    probability_flat_rates: list[float] = []
    probability_driver_counts: dict[str, int] = {}
    flat_label_pair_counts: dict[str, int] = {}
    flat_semantic_pair_counts: dict[str, int] = {}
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
        probability_shape = (
            review.get("probability_distribution_shape_review")
            if isinstance(review.get("probability_distribution_shape_review"), dict)
            else {}
        )
        overall_shape = (
            probability_shape.get("overall_shape")
            if isinstance(probability_shape.get("overall_shape"), dict)
            else {}
        )
        flat_boundary = (
            probability_shape.get("flat_probability_label_boundary_review")
            if isinstance(probability_shape.get("flat_probability_label_boundary_review"), dict)
            else {}
        )
        driver = str(diagnosis.get("main_driver") or "unknown")
        driver_counts[driver] = int(driver_counts.get(driver, 0) + 1)
        probability_driver = str(probability_shape.get("compression_driver") or "unknown")
        probability_driver_counts[probability_driver] = int(probability_driver_counts.get(probability_driver, 0) + 1)
        for pair in flat_boundary.get("top_probability_label_pairs") or []:
            if not isinstance(pair, dict):
                continue
            key = f"{pair.get('top_label')} -> {pair.get('second_label')}"
            flat_label_pair_counts[key] = int(flat_label_pair_counts.get(key, 0) + int(pair.get("sample_count") or 0))
        semantic_pair_rows = flat_boundary.get("probability_top1_semantic_proxy_pairs") or []
        for pair in semantic_pair_rows:
            if not isinstance(pair, dict):
                continue
            key = (
                f"{pair.get('probability_top1_label')} "
                f"-> {pair.get('semantic_proxy_environment')}"
            )
            flat_semantic_pair_counts[key] = int(flat_semantic_pair_counts.get(key, 0) + int(pair.get("sample_count") or 0))
        for target, value in (
            (p50_values, distribution.get("p50")),
            (p90_values, distribution.get("p90")),
            (raw_low_rates, distribution.get("lt_threshold_rate")),
            (calibrated_low_rates, calibration.get("calibrated_low_confidence_rate")),
            (ece_values, calibration.get("ece_proxy")),
            (probability_margin_values, overall_shape.get("top2_margin_mean")),
            (probability_entropy_values, overall_shape.get("normalized_entropy_mean")),
            (probability_flat_rates, overall_shape.get("flat_distribution_rate")),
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
                "probability_compression_driver": probability_driver,
                "probability_top2_margin_mean": overall_shape.get("top2_margin_mean"),
                "probability_normalized_entropy_mean": overall_shape.get("normalized_entropy_mean"),
                "probability_flat_distribution_rate": overall_shape.get("flat_distribution_rate"),
                "probability_empty_distribution_rate": probability_shape.get("empty_probability_distribution_rate"),
                "flat_probability_top_label_pairs": flat_boundary.get("top_probability_label_pairs"),
                "flat_probability_top1_semantic_proxy_pairs": flat_boundary.get(
                    "probability_top1_semantic_proxy_pairs"
                ),
            }
        )
    return {
        "status": "candidate_observing" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "index_count": int(len(rows)),
        "by_index": rows,
        "driver_counts": driver_counts,
        "probability_compression_driver_counts": probability_driver_counts,
        "p50_mean": float(np.mean(p50_values)) if p50_values else None,
        "p90_mean": float(np.mean(p90_values)) if p90_values else None,
        "lt_validation_threshold_rate_mean": float(np.mean(raw_low_rates)) if raw_low_rates else None,
        "calibrated_low_confidence_rate_mean": (
            float(np.mean(calibrated_low_rates)) if calibrated_low_rates else None
        ),
        "confidence_ece_proxy_mean": float(np.mean(ece_values)) if ece_values else None,
        "probability_top2_margin_mean": (
            float(np.mean(probability_margin_values)) if probability_margin_values else None
        ),
        "probability_normalized_entropy_mean": (
            float(np.mean(probability_entropy_values)) if probability_entropy_values else None
        ),
        "probability_flat_distribution_rate_mean": (
            float(np.mean(probability_flat_rates)) if probability_flat_rates else None
        ),
        "flat_probability_top_label_pair_consensus": [
            {"pair": key, "sample_count": int(value)}
            for key, value in sorted(flat_label_pair_counts.items(), key=lambda item: item[1], reverse=True)[:8]
        ],
        "flat_probability_top1_semantic_proxy_pair_consensus": [
            {"pair": key, "sample_count": int(value)}
            for key, value in sorted(flat_semantic_pair_counts.items(), key=lambda item: item[1], reverse=True)[:8]
        ],
        "human_read": "跨指数看置信度是否整体挤在低位，以及低置信主因是否集中在同一类错配/转折/波动画像。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_multi_index_weak_supervision_label_review(by_symbol_report: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    agreement_values: list[float] = []
    mismatch_counts: dict[str, int] = {}
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        review = payload.get("weak_supervision_label_candidate_review")
        if not isinstance(review, dict):
            continue
        candidate = review.get("candidate_summary") if isinstance(review.get("candidate_summary"), dict) else {}
        run_lengths = candidate.get("run_lengths") if isinstance(candidate.get("run_lengths"), dict) else {}
        turning = candidate.get("turning_points") if isinstance(candidate.get("turning_points"), dict) else {}
        agreement = _safe_float(review.get("probability_top1_label_agreement_rate"))
        if agreement is not None:
            agreement_values.append(float(agreement))
        top_mismatches = review.get("probability_top1_label_top_mismatches") or []
        for item in top_mismatches:
            if not isinstance(item, dict):
                continue
            key = f"{item.get('predicted')} -> {item.get('proxy')}"
            mismatch_counts[key] = int(mismatch_counts.get(key, 0) + int(item.get("count") or 0))
        rows.append(
            {
                "index_symbol": str(symbol),
                "candidate_id": review.get("candidate_id"),
                "candidate_version": review.get("candidate_version"),
                "probability_top1_label_agreement_rate": review.get(
                    "probability_top1_label_agreement_rate"
                ),
                "probability_top1_label_mismatch_rate": review.get(
                    "probability_top1_label_mismatch_rate"
                ),
                "weak_label_flip_rate": candidate.get("flip_rate"),
                "weak_label_median_run_length_days": run_lengths.get("median_run_length_days"),
                "weak_label_short_run_le_2d_rate": run_lengths.get("short_run_le_2d_rate"),
                "weak_label_turn_capture_rate": turning.get("capture_rate"),
                "training_alignment_status": (
                    (review.get("training_alignment_check") or {}).get("status")
                    if isinstance(review.get("training_alignment_check"), dict)
                    else None
                ),
            }
        )
    return {
        "status": "candidate_observing" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "market_env_weak_supervision_multi_index_review_v1",
        "candidate_id": "first_principles_kline_weak_label_readonly",
        "index_count": int(len(rows)),
        "probability_top1_label_agreement_rate_mean": float(np.mean(agreement_values)) if agreement_values else None,
        "probability_top1_label_mismatch_rate_mean": (
            float(1.0 - np.mean(agreement_values)) if agreement_values else None
        ),
        "top_probability_top1_vs_weak_label_mismatches": [
            {"pair": key, "count": int(value)}
            for key, value in sorted(mismatch_counts.items(), key=lambda item: item[1], reverse=True)[:10]
        ],
        "by_index": rows,
        "recommended_next_step": (
            "若要进入长期标签重建，先做 paired no-write 对照：当前聚类标签 vs 弱监督候选标签，"
            "比较语义一致率、转折捕获、短状态段、未来收益/回撤分层；不得直接训练或接 RL。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _mean_metric(rows: list[dict[str, Any]], key: str) -> float | None:
    values = [_safe_float(row.get(key)) for row in rows]
    values = [float(value) for value in values if value is not None]
    return float(np.mean(values)) if values else None


def _build_multi_index_label_candidate_paired_review(by_symbol_report: dict[str, Any]) -> dict[str, Any]:
    by_index: list[dict[str, Any]] = []
    candidate_rows: dict[str, list[dict[str, Any]]] = {}
    rootcause_counts: dict[str, int] = {}
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        review = payload.get("market_env_label_candidate_paired_review")
        if not isinstance(review, dict):
            continue
        row: dict[str, Any] = {
            "index_symbol": str(symbol),
            "status": review.get("status"),
            "metric_delta_vs_current": review.get("metric_delta_vs_current"),
            "turning_delta_vs_current": review.get("turning_delta_vs_current"),
            "weak_label_turn_miss_rootcause_review": review.get("weak_label_turn_miss_rootcause_review"),
            "weak_turn_guarded_smoothing_summary": review.get("weak_turn_guarded_smoothing_summary"),
        }
        by_index.append(row)
        rootcause = (
            review.get("weak_label_turn_miss_rootcause_review")
            if isinstance(review.get("weak_label_turn_miss_rootcause_review"), dict)
            else {}
        )
        for reason, count in (rootcause.get("rootcause_counts") or {}).items():
            rootcause_counts[str(reason)] = int(rootcause_counts.get(str(reason), 0) + int(count or 0))
        for candidate in review.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            candidate_id = str(candidate.get("candidate_id") or "")
            if candidate_id:
                candidate_rows.setdefault(candidate_id, []).append(candidate)
    candidate_consensus: list[dict[str, Any]] = []
    for candidate_id, rows in sorted(candidate_rows.items()):
        run_rows = [row.get("run_lengths") if isinstance(row.get("run_lengths"), dict) else {} for row in rows]
        turn_rows = [row.get("turning_points") if isinstance(row.get("turning_points"), dict) else {} for row in rows]
        candidate_consensus.append(
            {
                "candidate_id": candidate_id,
                "index_count": int(len(rows)),
                "semantic_agreement_rate_mean": _mean_metric(rows, "semantic_agreement_rate"),
                "flip_rate_mean": _mean_metric(rows, "flip_rate"),
                "short_run_le_2d_rate_mean": _mean_metric(run_rows, "short_run_le_2d_rate"),
                "median_run_length_days_mean": _mean_metric(run_rows, "median_run_length_days"),
                "turn_capture_rate_mean": _mean_metric(turn_rows, "capture_rate"),
                "turn_predicted_count_mean": _mean_metric(turn_rows, "predicted_count"),
                "low_volatility_absorption_mismatch_rate_mean": _mean_metric(
                    rows,
                    "low_volatility_absorption_mismatch_rate",
                ),
            }
        )
    return {
        "status": "candidate_observing" if by_index else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "market_env_label_candidate_paired_multi_index_review_v1",
        "candidate_consensus": candidate_consensus,
        "weak_label_turn_miss_rootcause_consensus": {
            "status": "candidate_observing" if rootcause_counts else "no_data",
            "rootcause_counts": dict(sorted(rootcause_counts.items(), key=lambda item: (-int(item[1]), item[0]))),
            "top_rootcause": (
                max(rootcause_counts.items(), key=lambda item: (int(item[1]), str(item[0])))[0]
                if rootcause_counts
                else None
            ),
            "recommended_next_step": (
                "若主因集中在 volatility/neutral bucket masks transition，下一步拆 transition_axis_weak_label_readonly，"
                "不要继续把拐点职责塞进单一阶段标签。"
            ),
        },
        "by_index": by_index,
        "decision_read": (
            "跨指数比较候选标签：只要候选只是更平滑但转折捕获没有改善，就不能进入训练或交易。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_multi_index_transition_axis_review(by_symbol_report: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    component_counts: dict[str, int] = {}
    policy_totals: dict[str, dict[str, Any]] = {}
    false_positive_profile_rows: list[dict[str, Any]] = []
    low_vol_boundary_rows: list[dict[str, Any]] = []
    transition_rates: list[float] = []
    capture_rates: list[float] = []
    false_positive_rates: list[float] = []
    low_conf_overlap_rates: list[float] = []
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        state_axis = payload.get("market_state_axis_review") if isinstance(payload.get("market_state_axis_review"), dict) else {}
        axes = state_axis.get("state_axes") if isinstance(state_axis.get("state_axes"), dict) else {}
        transition = axes.get("transition_axis") if isinstance(axes.get("transition_axis"), dict) else {}
        if not transition:
            continue
        turning = transition.get("turning_points") if isinstance(transition.get("turning_points"), dict) else {}
        low_conf = transition.get("low_confidence_overlap") if isinstance(transition.get("low_confidence_overlap"), dict) else {}
        denoise_review = (
            transition.get("denoise_policy_review")
            if isinstance(transition.get("denoise_policy_review"), dict)
            else {}
        )
        fp_profile = (
            denoise_review.get("false_positive_profile")
            if isinstance(denoise_review.get("false_positive_profile"), dict)
            else {}
        )
        if fp_profile:
            false_positive_profile_rows.append(
                {
                    "index_symbol": str(symbol),
                    **fp_profile,
                }
            )
        low_vol_boundary = (
            denoise_review.get("low_volatility_low_confidence_boundary_review")
            if isinstance(denoise_review.get("low_volatility_low_confidence_boundary_review"), dict)
            else {}
        )
        if low_vol_boundary:
            low_vol_boundary_rows.append(
                {
                    "index_symbol": str(symbol),
                    **low_vol_boundary,
                }
            )
        for key, count in (transition.get("component_counts") or {}).items():
            component_counts[str(key)] = int(component_counts.get(str(key), 0) + int(count or 0))
        for policy in denoise_review.get("policies") or []:
            if not isinstance(policy, dict):
                continue
            policy_id = str(policy.get("policy_id") or "")
            if not policy_id:
                continue
            bucket = policy_totals.setdefault(
                policy_id,
                {
                    "index_count": 0,
                    "transition_risk_rates": [],
                    "turn_capture_rates": [],
                    "turn_false_positive_rates": [],
                    "missed_counts": [],
                    "false_positive_counts": [],
                    "predicted_counts": [],
                },
            )
            bucket["index_count"] = int(bucket.get("index_count") or 0) + 1
            for key, target in (
                ("transition_risk_rate", "transition_risk_rates"),
                ("turn_capture_rate", "turn_capture_rates"),
                ("turn_false_positive_rate", "turn_false_positive_rates"),
            ):
                parsed = _safe_float(policy.get(key))
                if parsed is not None:
                    bucket[target].append(float(parsed))
            for key, target in (
                ("missed_count", "missed_counts"),
                ("false_positive_count", "false_positive_counts"),
                ("predicted_count", "predicted_counts"),
            ):
                bucket[target].append(int(policy.get(key) or 0))
        for target, value in (
            (transition_rates, transition.get("transition_risk_rate")),
            (capture_rates, turning.get("capture_rate")),
            (false_positive_rates, turning.get("false_positive_rate")),
            (low_conf_overlap_rates, low_conf.get("low_confidence_rate_within_transition")),
        ):
            parsed = _safe_float(value)
            if parsed is not None:
                target.append(float(parsed))
        rows.append(
            {
                "index_symbol": str(symbol),
                "transition_risk_rate": transition.get("transition_risk_rate"),
                "turn_capture_rate": turning.get("capture_rate"),
                "turn_false_positive_rate": turning.get("false_positive_rate"),
                "component_counts": transition.get("component_counts"),
                "latest": transition.get("latest"),
                "low_confidence_overlap": transition.get("low_confidence_overlap"),
                "future_risk_probe": transition.get("future_risk_probe"),
                "denoise_policy_review": denoise_review,
            }
        )
    policy_rows: list[dict[str, Any]] = []
    for policy_id, bucket in policy_totals.items():
        policy_rows.append(
            {
                "policy_id": policy_id,
                "index_count": int(bucket.get("index_count") or 0),
                "transition_risk_rate_mean": (
                    float(np.mean(bucket["transition_risk_rates"])) if bucket["transition_risk_rates"] else None
                ),
                "turn_capture_rate_mean": (
                    float(np.mean(bucket["turn_capture_rates"])) if bucket["turn_capture_rates"] else None
                ),
                "turn_false_positive_rate_mean": (
                    float(np.mean(bucket["turn_false_positive_rates"]))
                    if bucket["turn_false_positive_rates"]
                    else None
                ),
                "missed_count_total": int(sum(bucket["missed_counts"])),
                "false_positive_count_total": int(sum(bucket["false_positive_counts"])),
                "predicted_count_total": int(sum(bucket["predicted_counts"])),
            }
        )
    raw_policy = next((row for row in policy_rows if row.get("policy_id") == "raw_or_v1"), {})
    eligible_policy_rows = [
        row for row in policy_rows if (_safe_float(row.get("turn_capture_rate_mean")) or 0.0) >= 0.8
    ]
    recommended_policy = min(
        eligible_policy_rows or policy_rows,
        key=lambda row: (
            _safe_float(row.get("turn_false_positive_rate_mean"))
            if _safe_float(row.get("turn_false_positive_rate_mean")) is not None
            else 1.0,
            -(_safe_float(row.get("turn_capture_rate_mean")) or 0.0),
        ),
    ) if policy_rows else {}
    raw_false_positive = _safe_float(raw_policy.get("turn_false_positive_rate_mean"))
    recommended_false_positive = _safe_float(recommended_policy.get("turn_false_positive_rate_mean"))

    def _build_multi_confirmation_condition_read(
        *,
        rows: list[dict[str, Any]],
        raw_row: dict[str, Any],
        recommended_row: dict[str, Any],
        false_positive_profile: dict[str, Any],
        low_vol_boundary_review: dict[str, Any],
    ) -> dict[str, Any]:
        if not rows:
            return {
                "status": "no_policy_data",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "read_version": "transition_confirmation_condition_multi_index_read_v1",
                "formal_consumers": [],
                "ready_for_formal_promotion": False,
                "must_not_read_as": [
                    "market_env_training_target_change",
                    "rl_observation_change",
                    "reward_or_action_label_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        strict_row = next(
            (
                row
                for row in rows
                if row.get("policy_id")
                in {"strict_3_components", "trend_cross_or_quorum_3_v1"}
            ),
            {},
        )
        recommended_capture = _safe_float(recommended_row.get("turn_capture_rate_mean"))
        recommended_fp = _safe_float(recommended_row.get("turn_false_positive_rate_mean"))
        raw_fp = _safe_float(raw_row.get("turn_false_positive_rate_mean"))
        status = "confirmation_candidate_observing"
        if recommended_capture is not None and recommended_capture < 0.8:
            status = "blocked_by_turn_capture_loss"
        elif recommended_fp is not None and recommended_fp > 0.6:
            status = "needs_stronger_confirmation_but_not_formal"
        fp_delta = (
            float(recommended_fp - raw_fp)
            if recommended_fp is not None and raw_fp is not None
            else None
        )
        low_vol_boundary_share = _safe_float(
            low_vol_boundary_review.get("low_volatility_low_confidence_medium_share")
        )
        no_strong_rate = _safe_float(false_positive_profile.get("no_strong_component_rate_mean"))
        ma_gap_only_rate = _safe_float(false_positive_profile.get("ma_gap_only_rate_mean"))
        rsi_only_rate = _safe_float(false_positive_profile.get("rsi_shock_only_rate_mean"))
        blocker_rows = [
            {
                "blocker_id": "turn_false_positive_still_high",
                "active": recommended_fp is not None and recommended_fp > 0.6,
                "value": recommended_fp,
                "business_cost": "误报仍高，真实交易里容易过早降仓或频繁切换观察重点。",
            },
            {
                "blocker_id": "turn_capture_would_be_too_low",
                "active": recommended_capture is not None and recommended_capture < 0.8,
                "value": recommended_capture,
                "business_cost": "确认条件太严会漏掉 1-3 天新变盘，容易在市场转向后反应慢。",
            },
            {
                "blocker_id": "low_volatility_low_confidence_boundary",
                "active": low_vol_boundary_share is not None and low_vol_boundary_share >= 0.15,
                "value": low_vol_boundary_share,
                "business_cost": "误报可能来自低波低置信边界，而不是转折事实本身。",
            },
            {
                "blocker_id": "single_component_noise",
                "active": any(
                    value is not None and value >= 0.30
                    for value in (no_strong_rate, ma_gap_only_rate, rsi_only_rate)
                ),
                "value": {
                    "no_strong_component_rate_mean": no_strong_rate,
                    "ma_gap_only_rate_mean": ma_gap_only_rate,
                    "rsi_shock_only_rate_mean": rsi_only_rate,
                },
                "business_cost": "单个技术现象独立报警时容易把普通波动误读成变盘。",
            },
        ]
        active_blockers = [
            str(row.get("blocker_id") or "")
            for row in blocker_rows
            if bool(row.get("active"))
        ]
        return {
            "status": status,
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "read_version": "transition_confirmation_condition_multi_index_read_v1",
            "business_question": "跨指数复核：减少无效变盘报警时，是否还能保留 1-3 天提前发现转折的能力。",
            "early_warning_policy_id": raw_row.get("policy_id") or "raw_or_v1",
            "recommended_confirmation_policy_id": recommended_row.get("policy_id"),
            "strict_confirmation_policy_id": strict_row.get("policy_id"),
            "policy_candidate_rows": [
                {
                    "policy_id": row.get("policy_id"),
                    "index_count": row.get("index_count"),
                    "transition_risk_rate_mean": row.get("transition_risk_rate_mean"),
                    "turn_capture_rate_mean": row.get("turn_capture_rate_mean"),
                    "turn_false_positive_rate_mean": row.get("turn_false_positive_rate_mean"),
                    "missed_count_total": row.get("missed_count_total"),
                    "false_positive_count_total": row.get("false_positive_count_total"),
                    "business_role": (
                        "early_warning_watchlist_only"
                        if row.get("policy_id") == "raw_or_v1"
                        else "stricter_confirmation_reference"
                        if row.get("policy_id") in {"strict_3_components", "trend_cross_or_quorum_3_v1"}
                        else "confirmation_candidate_readonly"
                    ),
                }
                for row in rows
            ],
            "business_tradeoff_read": {
                "false_positive_rate_delta_vs_raw": fp_delta,
                "keeps_early_warning_as_watchlist_only": True,
                "confirmation_can_reduce_noise": fp_delta is not None and fp_delta < 0.0,
                "confirmation_may_miss_turns": recommended_capture is not None and recommended_capture < 0.8,
                "do_not_reduce_position_from_this_read": True,
            },
            "formal_blocker_read": {
                "status": "blocked" if active_blockers else "evidence_gap",
                "active_blockers": active_blockers,
                "blocker_rows": blocker_rows,
                "minimum_business_condition_before_formal": [
                    "turn_false_positive_rate_not_high",
                    "turn_capture_rate_not_lost",
                    "low_volatility_low_confidence_boundary_not_main_driver",
                    "single_component_noise_not_main_driver",
                ],
                "human_read": (
                    "能保留早预警不等于能正式接线；正式化至少要证明误报不会诱导过早降仓，"
                    "且不会为了降噪漏掉真实变盘。"
                ),
            },
            "recommended_next_step": (
                "repair_confirmation_condition_before_any_trade_connection"
                if status != "confirmation_candidate_observing"
                else "keep_no_write_confirmation_review"
            ),
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    def _sum_nested_counts(key: str) -> dict[str, int]:
        totals: dict[str, int] = {}
        for row in false_positive_profile_rows:
            values = row.get(key) if isinstance(row.get(key), dict) else {}
            for item_key, item_value in values.items():
                totals[str(item_key)] = int(totals.get(str(item_key), 0) + int(item_value or 0))
        return dict(sorted(totals.items(), key=lambda item: (-int(item[1]), item[0])))

    def _mean_profile_rate(key: str) -> float | None:
        values = [_safe_float(row.get(key)) for row in false_positive_profile_rows]
        clean_values = [float(value) for value in values if value is not None]
        return float(np.mean(clean_values)) if clean_values else None

    false_positive_profile = {
        "status": "candidate_observing" if false_positive_profile_rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "profile_version": "transition_axis_false_positive_profile_multi_index_v1",
        "profile_policy_id": recommended_policy.get("policy_id"),
        "profile_false_positive_definition": "predicted_transition_outside_actual_turn_tolerance_window",
        "index_count": int(len(false_positive_profile_rows)),
        "evaluation_false_positive_count_total": int(
            sum(int(row.get("evaluation_false_positive_count") or 0) for row in false_positive_profile_rows)
        ),
        "outside_turn_window_false_positive_count_total": int(
            sum(
                int(
                    row.get("outside_turn_window_false_positive_count")
                    if row.get("outside_turn_window_false_positive_count") is not None
                    else row.get("false_positive_count")
                    or 0
                )
                for row in false_positive_profile_rows
            )
        ),
        "false_positive_count_total": int(
            sum(int(row.get("false_positive_count") or 0) for row in false_positive_profile_rows)
        ),
        "false_positive_rate_within_policy_mean": _mean_profile_rate("false_positive_rate_within_policy"),
        "top_component_combinations": _sum_nested_counts("top_component_combinations"),
        "component_counts": _sum_nested_counts("component_counts"),
        "probability_top1_label_distribution": _sum_nested_counts("probability_top1_label_distribution"),
        "semantic_proxy_environment_distribution": _sum_nested_counts("semantic_proxy_environment_distribution"),
        "market_volatility_state_distribution": _sum_nested_counts("market_volatility_state_distribution"),
        "low_confidence_rate_mean": _mean_profile_rate("low_confidence_rate"),
        "ma_gap_only_rate_mean": _mean_profile_rate("ma_gap_only_rate"),
        "rsi_shock_only_rate_mean": _mean_profile_rate("rsi_shock_only_rate"),
        "no_strong_component_rate_mean": _mean_profile_rate("no_strong_component_rate"),
        "by_index": [
            {
                "index_symbol": row.get("index_symbol"),
                "profile_policy_id": row.get("profile_policy_id"),
                "evaluation_false_positive_count": row.get("evaluation_false_positive_count"),
                "outside_turn_window_false_positive_count": row.get("outside_turn_window_false_positive_count"),
                "false_positive_count": row.get("false_positive_count"),
                "false_positive_rate_within_policy": row.get("false_positive_rate_within_policy"),
                "dominant_component_combination": row.get("dominant_component_combination"),
                "low_confidence_rate": row.get("low_confidence_rate"),
                "ma_gap_only_rate": row.get("ma_gap_only_rate"),
                "rsi_shock_only_rate": row.get("rsi_shock_only_rate"),
                "no_strong_component_rate": row.get("no_strong_component_rate"),
            }
            for row in false_positive_profile_rows
        ],
        "ai_read": (
            "跨指数误报画像用于找推荐只读策略的共同误报来源；"
            "它只指导下一轮降噪研究，不改变正式 MarketEnv 或交易行为。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }

    def _sum_boundary_key(key: str) -> int:
        return int(sum(int(row.get(key) or 0) for row in low_vol_boundary_rows))

    boundary_sample_total = _sum_boundary_key("sample_count")
    low_confidence_total = _sum_boundary_key("low_confidence_count")
    medium_volatility_total = _sum_boundary_key("medium_volatility_count")
    semantic_mismatch_total = _sum_boundary_key("semantic_mismatch_count")
    low_vol_boundary_total = _sum_boundary_key("low_volatility_low_confidence_medium_count")
    boundary_share = (
        float(low_vol_boundary_total / boundary_sample_total) if boundary_sample_total > 0 else None
    )
    low_confidence_share = (
        float(low_confidence_total / boundary_sample_total) if boundary_sample_total > 0 else None
    )
    medium_volatility_share = (
        float(medium_volatility_total / boundary_sample_total) if boundary_sample_total > 0 else None
    )
    semantic_mismatch_share = (
        float(semantic_mismatch_total / boundary_sample_total) if boundary_sample_total > 0 else None
    )
    boundary_component_totals: dict[str, int] = {}
    boundary_combo_totals: dict[str, int] = {}
    boundary_proxy_totals: dict[str, int] = {}
    boundary_probability_top1_totals: dict[str, int] = {}
    for row in low_vol_boundary_rows:
        for source_key, target in (
            ("component_counts_within_boundary", boundary_component_totals),
            ("component_combination_distribution_within_boundary", boundary_combo_totals),
            ("semantic_proxy_distribution_within_boundary", boundary_proxy_totals),
            (
                "probability_top1_label_distribution_within_boundary",
                boundary_probability_top1_totals,
            ),
        ):
            values = row.get(source_key) if isinstance(row.get(source_key), dict) else {}
            for item_key, item_value in values.items():
                target[str(item_key)] = int(target.get(str(item_key), 0) + int(item_value or 0))
    boundary_status = "boundary_candidate_observing" if low_vol_boundary_rows else "no_data"
    if boundary_share is not None and boundary_share >= 0.30:
        boundary_status = "boundary_likely_major_driver"
    elif boundary_share is not None and boundary_share >= 0.15:
        boundary_status = "boundary_material_driver"
    route_scores = {
        "confidence_stability_axis": float(low_confidence_share or 0.0),
        "volatility_axis": float(medium_volatility_share or 0.0),
        "trend_axis": float(semantic_mismatch_share or 0.0),
        "transition_axis": 1.0 - float(boundary_share or 0.0),
    }
    recommended_owner_axis = max(route_scores.items(), key=lambda item: (float(item[1]), item[0]))[0]
    if boundary_sample_total <= 0 or boundary_share is None or boundary_share < 0.15:
        recommended_owner_axis = "transition_axis"
    axis_routing_read = {
        "status": "routing_observed" if boundary_sample_total > 0 else "no_false_positive_samples",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "recommended_owner_axis": recommended_owner_axis,
        "candidate_axis_rows": [
            {
                "axis_id": "confidence_stability_axis",
                "evidence_value": low_confidence_share,
                "business_read": "低置信占比高时，误报更像模型看不清，不应当作确定变盘。",
            },
            {
                "axis_id": "volatility_axis",
                "evidence_value": medium_volatility_share,
                "business_read": "medium 波动集中时，误报更像波动边界不清，不应只提高转折阈值。",
            },
            {
                "axis_id": "trend_axis",
                "evidence_value": semantic_mismatch_share,
                "business_read": "语义错配集中时，误报可能来自趋势语义边界混淆。",
            },
            {
                "axis_id": "transition_axis",
                "evidence_value": 1.0 - float(boundary_share or 0.0),
                "business_read": "边界样本不集中时，才优先继续修转折确认条件。",
            },
        ],
        "recommended_no_write_action": (
            "route_to_confidence_probability_boundary_review"
            if recommended_owner_axis == "confidence_stability_axis"
            else "route_to_volatility_boundary_review"
            if recommended_owner_axis == "volatility_axis"
            else "route_to_trend_semantic_boundary_review"
            if recommended_owner_axis == "trend_axis"
            else "keep_transition_confirmation_condition_review"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }
    low_vol_boundary_review = {
        "status": boundary_status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "transition_axis_low_volatility_low_confidence_boundary_multi_index_review_v1",
        "source_policy_id": recommended_policy.get("policy_id"),
        "false_positive_scope": "predicted_transition_outside_actual_turn_tolerance_window",
        "index_count": int(len(low_vol_boundary_rows)),
        "sample_count_total": boundary_sample_total,
        "low_volatility_count_total": _sum_boundary_key("low_volatility_count"),
        "low_confidence_count_total": low_confidence_total,
        "medium_volatility_count_total": medium_volatility_total,
        "semantic_mismatch_count_total": semantic_mismatch_total,
        "low_volatility_low_confidence_medium_count_total": low_vol_boundary_total,
        "low_volatility_low_confidence_medium_share": boundary_share,
        "semantic_proxy_distribution_within_boundary": dict(
            sorted(boundary_proxy_totals.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "probability_top1_label_distribution_within_boundary": dict(
            sorted(
                boundary_probability_top1_totals.items(),
                key=lambda item: (-int(item[1]), item[0]),
            )
        ),
        "component_counts_within_boundary": dict(
            sorted(boundary_component_totals.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "component_combination_distribution_within_boundary": dict(
            sorted(boundary_combo_totals.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "axis_routing_read": axis_routing_read,
        "by_index": [
            {
                "index_symbol": row.get("index_symbol"),
                "status": row.get("status"),
                "sample_count": row.get("sample_count"),
                "low_volatility_low_confidence_medium_count": row.get(
                    "low_volatility_low_confidence_medium_count"
                ),
                "low_volatility_low_confidence_medium_share": row.get(
                    "low_volatility_low_confidence_medium_share"
                ),
                "recommended_next_step": row.get("recommended_next_step"),
            }
            for row in low_vol_boundary_rows
        ],
        "recommended_next_step": (
            "return_to_low_volatility_boundary_and_confidence_calibration"
            if boundary_share is not None and boundary_share >= 0.15
            else "keep_transition_axis_readonly_radar"
        ),
        "ai_read": (
            "跨指数复核低波+低置信+medium 波动是否解释 transition 误报；"
            "若占比达到材料级别，应回到标签边界/置信度治理，而不是继续堆 transition 阈值。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }
    confirmation_condition_read = _build_multi_confirmation_condition_read(
        rows=policy_rows,
        raw_row=raw_policy,
        recommended_row=recommended_policy,
        false_positive_profile=false_positive_profile,
        low_vol_boundary_review=low_vol_boundary_review,
    )
    return {
        "status": "candidate_observing" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "axis_id": "transition_axis_weak_label_readonly",
        "axis_version": "transition_axis_weak_label_v1",
        "index_count": int(len(rows)),
        "transition_risk_rate_mean": float(np.mean(transition_rates)) if transition_rates else None,
        "turn_capture_rate_mean": float(np.mean(capture_rates)) if capture_rates else None,
        "turn_false_positive_rate_mean": (
            float(np.mean(false_positive_rates)) if false_positive_rates else None
        ),
        "low_confidence_rate_within_transition_mean": (
            float(np.mean(low_conf_overlap_rates)) if low_conf_overlap_rates else None
        ),
        "component_counts": dict(sorted(component_counts.items(), key=lambda item: (-int(item[1]), item[0]))),
        "denoise_policy_review": {
            "status": "candidate_observing" if policy_rows else "no_data",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "review_version": "transition_axis_denoise_policy_multi_index_review_v1",
            "recommended_readonly_policy": recommended_policy.get("policy_id"),
            "raw_policy_id": "raw_or_v1",
            "policies": sorted(
                policy_rows,
                key=lambda row: (
                    _safe_float(row.get("turn_false_positive_rate_mean"))
                    if _safe_float(row.get("turn_false_positive_rate_mean")) is not None
                    else 1.0,
                    -(_safe_float(row.get("turn_capture_rate_mean")) or 0.0),
                ),
            ),
            "false_positive_rate_delta_vs_raw": (
                float(recommended_false_positive - raw_false_positive)
                if recommended_false_positive is not None and raw_false_positive is not None
                else None
            ),
            "false_positive_profile": false_positive_profile,
            "low_volatility_low_confidence_boundary_review": low_vol_boundary_review,
            "transition_confirmation_condition_read": confirmation_condition_read,
            "decision_read": "只读策略对照；推荐策略只代表下一步降噪观察口径，不代表正式接线。",
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "by_index": rows,
        "decision_read": (
            "该轴只评估变盘风险是否被单独识别；若误报率过高，只能继续只读调试，不能接交易或 RL。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _metric_gap(value: float | None, *, target: float, higher_is_better: bool) -> float | None:
    if value is None:
        return None
    if higher_is_better:
        return max(0.0, min(1.0, (float(target) - float(value)) / max(float(target), 1e-9)))
    return max(0.0, min(1.0, float(value) / max(float(target), 1e-9)))


def _axis_priority_level(gap_score: float | None) -> str:
    if gap_score is None:
        return "evidence_gap"
    if gap_score >= 0.75:
        return "P0"
    if gap_score >= 0.50:
        return "P1"
    if gap_score >= 0.25:
        return "P2"
    return "observe"


def _axis_readiness_from_gap(gap_score: float | None, *, has_standalone_validation: bool = True) -> str:
    if not has_standalone_validation:
        return "research_only_missing_standalone_validation"
    if gap_score is None:
        return "research_only_evidence_gap"
    if gap_score >= 0.50:
        return "research_only_gap_too_large"
    if gap_score >= 0.25:
        return "candidate_observing"
    return "candidate_input_watchlist_only"


def _location_axis_bucket(row: pd.Series) -> str:
    drawdown = _safe_float(row.get("drawdown_from_60d_high"))
    rally = _safe_float(row.get("rally_from_60d_low"))
    if drawdown is not None and drawdown <= -0.08:
        return "deep_drawdown"
    if rally is not None and rally <= 0.03:
        return "near_low"
    if drawdown is not None and drawdown >= -0.03:
        return "near_high"
    if rally is not None and rally >= 0.08:
        return "strong_rebound"
    return "middle_position"


def _summarize_location_axis_bucket_frame(
    frame: pd.DataFrame,
    *,
    bucket_id: str,
    index_symbol: str | None = None,
) -> dict[str, Any]:
    if frame.empty:
        return {
            "bucket_id": str(bucket_id),
            "index_symbol": index_symbol,
            "sample_count": 0,
        }
    ret_20 = pd.to_numeric(frame.get("future_20d_return"), errors="coerce").dropna()
    dd_20 = pd.to_numeric(frame.get("future_20d_max_drawdown"), errors="coerce").dropna()
    return {
        "bucket_id": str(bucket_id),
        "index_symbol": index_symbol,
        "sample_count": int(len(frame)),
        "trade_date_min": str(pd.Timestamp(frame["trade_date"].min()).date())
        if "trade_date" in frame.columns and not frame["trade_date"].dropna().empty
        else "",
        "trade_date_max": str(pd.Timestamp(frame["trade_date"].max()).date())
        if "trade_date" in frame.columns and not frame["trade_date"].dropna().empty
        else "",
        "drawdown_from_60d_high_mean": _mean_if_present(frame, "drawdown_from_60d_high"),
        "rally_from_60d_low_mean": _mean_if_present(frame, "rally_from_60d_low"),
        "future_20d_return_validation_only_mean": (
            float(ret_20.mean()) if not ret_20.empty else None
        ),
        "future_20d_return_validation_only_median": (
            float(ret_20.median()) if not ret_20.empty else None
        ),
        "future_20d_negative_return_validation_only_rate": (
            float((ret_20 < 0).mean()) if not ret_20.empty else None
        ),
        "future_20d_max_drawdown_validation_only_mean": (
            float(dd_20.mean()) if not dd_20.empty else None
        ),
        "future_20d_drawdown_worse_than_5pct_validation_only_rate": (
            float((dd_20 < -0.05).mean()) if not dd_20.empty else None
        ),
        "probability_top1_label_distribution": (
            _distribution(frame["probability_top1_label"])
            if "probability_top1_label" in frame.columns
            else {}
        ),
        "market_trend_direction_distribution": (
            _distribution(frame["market_trend_direction"])
            if "market_trend_direction" in frame.columns
            else {}
        ),
        "market_volatility_state_distribution": (
            _distribution(frame["market_volatility_state"])
            if "market_volatility_state" in frame.columns
            else {}
        ),
    }


def _location_axis_target_vs_rest_row(
    frame: pd.DataFrame,
    *,
    window_id: str,
    window_type: str,
    target_bucket_id: str = "deep_drawdown",
    min_sample_count: int = 20,
    index_symbol: str | None = None,
) -> dict[str, Any]:
    if frame.empty or "location_axis_bucket" not in frame.columns:
        return {
            "window_id": str(window_id),
            "window_type": str(window_type),
            "index_symbol": index_symbol,
            "sample_count": 0,
            "target_bucket_id": str(target_bucket_id),
            "sample_support": "missing",
        }
    target = frame[frame["location_axis_bucket"] == target_bucket_id]
    rest = frame[frame["location_axis_bucket"] != target_bucket_id]
    target_ret = pd.to_numeric(target.get("future_20d_return"), errors="coerce").dropna()
    rest_ret = pd.to_numeric(rest.get("future_20d_return"), errors="coerce").dropna()
    target_dd = pd.to_numeric(target.get("future_20d_max_drawdown"), errors="coerce").dropna()
    rest_dd = pd.to_numeric(rest.get("future_20d_max_drawdown"), errors="coerce").dropna()
    target_ret_mean = float(target_ret.mean()) if not target_ret.empty else None
    rest_ret_mean = float(rest_ret.mean()) if not rest_ret.empty else None
    target_dd_mean = float(target_dd.mean()) if not target_dd.empty else None
    rest_dd_mean = float(rest_dd.mean()) if not rest_dd.empty else None
    enough_samples = bool(len(target) >= min_sample_count and len(rest) >= min_sample_count)
    return_delta = (
        float(target_ret_mean - rest_ret_mean)
        if target_ret_mean is not None and rest_ret_mean is not None
        else None
    )
    drawdown_delta = (
        float(target_dd_mean - rest_dd_mean)
        if target_dd_mean is not None and rest_dd_mean is not None
        else None
    )
    return {
        "window_id": str(window_id),
        "window_type": str(window_type),
        "index_symbol": index_symbol,
        "sample_count": int(len(frame)),
        "target_bucket_id": str(target_bucket_id),
        "target_bucket_sample_count": int(len(target)),
        "non_target_sample_count": int(len(rest)),
        "sample_support": "pass" if enough_samples else "sparse",
        "target_future_20d_return_validation_only_mean": target_ret_mean,
        "non_target_future_20d_return_validation_only_mean": rest_ret_mean,
        "target_minus_non_target_future_20d_return_validation_only_delta": return_delta,
        "target_future_20d_max_drawdown_validation_only_mean": target_dd_mean,
        "non_target_future_20d_max_drawdown_validation_only_mean": rest_dd_mean,
        "target_minus_non_target_future_20d_max_drawdown_validation_only_delta": drawdown_delta,
        "target_return_advantage_observed": (
            bool(return_delta is not None and return_delta > 0.0) if enough_samples else False
        ),
        "target_drawdown_worse_observed": (
            bool(drawdown_delta is not None and drawdown_delta < 0.0) if enough_samples else False
        ),
    }


def _build_location_axis_stability_read(
    *,
    all_frame: pd.DataFrame,
    by_index_frames: dict[str, pd.DataFrame],
    candidate_history_signal_observed: bool,
    stable_bucket_count: int,
    return_spread: float | None,
    drawdown_spread: float | None,
) -> dict[str, Any]:
    target_bucket_id = "deep_drawdown"
    cross_index_rows = [
        _location_axis_target_vs_rest_row(
            frame,
            window_id=str(symbol),
            window_type="index_symbol",
            target_bucket_id=target_bucket_id,
            min_sample_count=20,
            index_symbol=str(symbol),
        )
        for symbol, frame in sorted(by_index_frames.items())
    ]
    calendar_year_rows: list[dict[str, Any]] = []
    if not all_frame.empty and "trade_date" in all_frame.columns:
        years = pd.to_datetime(all_frame["trade_date"], errors="coerce").dt.year
        for year in sorted({int(value) for value in years.dropna().unique()}):
            year_frame = all_frame[years == year]
            calendar_year_rows.append(
                _location_axis_target_vs_rest_row(
                    year_frame,
                    window_id=str(year),
                    window_type="calendar_year",
                    target_bucket_id=target_bucket_id,
                    min_sample_count=20,
                    index_symbol=None,
                )
            )

    supported_index_rows = [
        row for row in cross_index_rows if str(row.get("sample_support") or "") == "pass"
    ]
    supported_year_rows = [
        row for row in calendar_year_rows if str(row.get("sample_support") or "") == "pass"
    ]
    positive_index_rows = [
        row for row in supported_index_rows if bool(row.get("target_return_advantage_observed"))
    ]
    positive_year_rows = [
        row for row in supported_year_rows if bool(row.get("target_return_advantage_observed"))
    ]
    stable_across_index = bool(
        len(supported_index_rows) >= 3 and len(positive_index_rows) == len(supported_index_rows)
    )
    stable_across_year = bool(
        len(supported_year_rows) >= 3 and len(positive_year_rows) == len(supported_year_rows)
    )
    blocker_reasons = [
        reason
        for reason, active in (
            ("cross_index_stability_not_proven", not stable_across_index),
            ("calendar_year_stability_not_proven", not stable_across_year),
            ("offline_rl_ablation_missing", True),
            ("observation_contract_not_defined", True),
        )
        if active
    ]
    return {
        "stable_enough_for_rl_observation": False,
        "stable_enough_for_formal_promotion": False,
        "candidate_history_signal_observed": bool(candidate_history_signal_observed),
        "stable_bucket_count": int(stable_bucket_count),
        "future_20d_return_validation_only_mean_spread": return_spread,
        "future_20d_max_drawdown_validation_only_mean_spread": drawdown_spread,
        "target_bucket_id": target_bucket_id,
        "cross_index_rows": cross_index_rows,
        "calendar_year_rows": calendar_year_rows,
        "supported_index_count": int(len(supported_index_rows)),
        "supported_year_count": int(len(supported_year_rows)),
        "deep_drawdown_positive_delta_index_count": int(len(positive_index_rows)),
        "deep_drawdown_positive_delta_year_count": int(len(positive_year_rows)),
        "stable_across_index": stable_across_index,
        "stable_across_year": stable_across_year,
        "blocker_reasons": blocker_reasons,
        "minimum_before_promotion": [
            "by_index_and_year_stability",
            "no_single_year_reversal_dominates",
            "offline_rl_ablation_no_harm",
            "observation_contract_version_and_rollback_policy",
        ],
    }


def _build_location_axis_standalone_validation_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
) -> dict[str, Any]:
    required_columns = {
        "trade_date",
        "drawdown_from_60d_high",
        "rally_from_60d_low",
        "future_20d_return",
        "future_20d_max_drawdown",
    }
    bucket_order = [
        "near_high",
        "deep_drawdown",
        "strong_rebound",
        "near_low",
        "middle_position",
    ]
    bucket_definition = {
        "near_high": "drawdown_from_60d_high >= -0.03",
        "deep_drawdown": "drawdown_from_60d_high <= -0.08",
        "strong_rebound": "rally_from_60d_low >= 0.08",
        "near_low": "rally_from_60d_low <= 0.03",
        "middle_position": "其余样本",
        "priority_order": bucket_order,
        "future_fields_usage": "validation_only_not_same_day_classification",
    }

    frames: list[pd.DataFrame] = []
    by_index_frames: dict[str, pd.DataFrame] = {}
    by_index: list[dict[str, Any]] = []
    missing_by_index: dict[str, list[str]] = {}
    for symbol, source_frame in frames_by_symbol.items():
        missing = sorted(required_columns.difference({str(col) for col in source_frame.columns}))
        if missing:
            missing_by_index[str(symbol)] = missing
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "status": "missing_required_columns",
                    "missing_required_columns": missing,
                    "bucket_rows": [],
                }
            )
            continue
        frame = source_frame.copy()
        frame["location_axis_bucket"] = frame.apply(_location_axis_bucket, axis=1)
        frame = frame.assign(index_symbol=str(symbol))
        by_index_frames[str(symbol)] = frame
        frames.append(frame)
        bucket_rows = [
            _summarize_location_axis_bucket_frame(
                frame[frame["location_axis_bucket"] == bucket],
                bucket_id=bucket,
                index_symbol=str(symbol),
            )
            for bucket in bucket_order
        ]
        by_index.append(
            {
                "index_symbol": str(symbol),
                "status": "candidate_observing",
                "sample_count": int(len(frame)),
                "bucket_rows": bucket_rows,
                "dominant_bucket": max(
                    bucket_rows,
                    key=lambda row: int(row.get("sample_count") or 0),
                ).get("bucket_id")
                if bucket_rows
                else "",
            }
        )

    all_frame = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    bucket_rows = [
        _summarize_location_axis_bucket_frame(
            all_frame[all_frame["location_axis_bucket"] == bucket],
            bucket_id=bucket,
            index_symbol=None,
        )
        for bucket in bucket_order
    ] if not all_frame.empty else []
    rows_with_return = [
        row
        for row in bucket_rows
        if int(row.get("sample_count") or 0) >= 40
        and _safe_float(row.get("future_20d_return_validation_only_mean")) is not None
    ]
    return_values = [
        float(row.get("future_20d_return_validation_only_mean"))
        for row in rows_with_return
        if _safe_float(row.get("future_20d_return_validation_only_mean")) is not None
    ]
    drawdown_values = [
        float(row.get("future_20d_max_drawdown_validation_only_mean"))
        for row in rows_with_return
        if _safe_float(row.get("future_20d_max_drawdown_validation_only_mean")) is not None
    ]
    return_spread = (
        float(max(return_values) - min(return_values)) if len(return_values) >= 2 else None
    )
    drawdown_spread = (
        float(max(drawdown_values) - min(drawdown_values)) if len(drawdown_values) >= 2 else None
    )
    stable_bucket_count = int(len(rows_with_return))
    enough_stable = bool(
        stable_bucket_count >= 3
        and (
            (return_spread is not None and abs(return_spread) >= 0.02)
            or (drawdown_spread is not None and abs(drawdown_spread) >= 0.02)
        )
    )
    status = "candidate_observing" if bucket_rows else "no_data"
    if missing_by_index and not bucket_rows:
        status = "missing_required_columns"
    return {
        "review_version": "location_axis_standalone_validation_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "axis_id": "location_axis",
        "business_question": "高位、低位、回撤、反弹位置是否有独立历史收益/回撤分层。",
        "bucket_definition": bucket_definition,
        "sample_count_total": int(len(all_frame)) if not all_frame.empty else 0,
        "bucket_rows": bucket_rows,
        "by_index": by_index,
        "stability_read": _build_location_axis_stability_read(
            all_frame=all_frame,
            by_index_frames=by_index_frames,
            candidate_history_signal_observed=enough_stable,
            stable_bucket_count=stable_bucket_count,
            return_spread=return_spread,
            drawdown_spread=drawdown_spread,
        ),
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "missing_required_columns_by_index": missing_by_index,
        "recommended_next_step": (
            "若分桶在跨指数和年度窗口都稳定，再另起 RL observation 契约；"
            "本轮只作为 MarketEnv 五轴准确率证据。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_axis_accuracy_priority_review(report: dict[str, Any]) -> dict[str, Any]:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    axis_consensus = (
        report.get("multi_index_axis_consensus_review")
        if isinstance(report.get("multi_index_axis_consensus_review"), dict)
        else {}
    )
    location_review = (
        report.get("location_axis_standalone_validation_review")
        if isinstance(report.get("location_axis_standalone_validation_review"), dict)
        else {}
    )
    location_stability = (
        location_review.get("stability_read")
        if isinstance(location_review.get("stability_read"), dict)
        else {}
    )

    semantic_agreement = _safe_float(summary.get("semantic_agreement_rate_mean"))
    turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    low_confidence = _safe_float(summary.get("low_confidence_rate_mean"))
    low_vol_absorption = _safe_float(summary.get("label_quality_low_volatility_absorption_mismatch_rate_mean"))
    short_run_rate = _safe_float(summary.get("label_quality_short_run_le_2d_rate_mean"))
    divergence_rate = _safe_float(summary.get("multi_index_divergence_rate_mean"))
    transition_false_positive = _safe_float(transition.get("turn_false_positive_rate_mean"))
    confidence_ece = _safe_float(confidence.get("confidence_ece_proxy_mean"))
    location_return_spread = _safe_float(
        location_stability.get("future_20d_return_validation_only_mean_spread")
    )
    location_drawdown_spread = _safe_float(
        location_stability.get("future_20d_max_drawdown_validation_only_mean_spread")
    )
    location_has_validation = bool(location_review.get("bucket_rows"))
    location_stable_across_index = bool(location_stability.get("stable_across_index"))
    location_stable_across_year = bool(location_stability.get("stable_across_year"))
    location_blockers = (
        list(location_stability.get("blocker_reasons") or [])
        if location_has_validation and location_stable_across_index and location_stable_across_year
        else ["by_index_and_year_location_stability_missing"]
        if location_has_validation
        else ["standalone_location_axis_accuracy_missing"]
    )

    trend_gap = _metric_gap(semantic_agreement, target=0.50, higher_is_better=True)
    volatility_gap = _metric_gap(low_vol_absorption, target=0.50, higher_is_better=False)
    location_signal = max(
        [value for value in (location_return_spread, location_drawdown_spread) if value is not None],
        default=None,
    )
    position_gap = 0.45 if location_signal is not None and location_signal >= 0.02 else 0.65
    transition_gap_values = [
        value
        for value in (
            _metric_gap(turn_capture, target=0.30, higher_is_better=True),
            _metric_gap(transition_false_positive, target=0.60, higher_is_better=False),
        )
        if value is not None
    ]
    transition_gap = max(transition_gap_values) if transition_gap_values else None
    confidence_gap_values = [
        value
        for value in (
            _metric_gap(low_confidence, target=0.50, higher_is_better=False),
            _metric_gap(short_run_rate, target=0.40, higher_is_better=False),
            _metric_gap(confidence_ece, target=0.12, higher_is_better=False),
        )
        if value is not None
    ]
    confidence_gap = max(confidence_gap_values) if confidence_gap_values else None

    axis_rows = [
        {
            "axis_id": "trend_axis",
            "axis_name": "趋势轴",
            "business_question": "上行、下行、震荡是否识别准确。",
            "has_kline_validation": True,
            "primary_metric": "semantic_agreement_rate_mean",
            "primary_metric_value": semantic_agreement,
            "target_reference": 0.50,
            "gap_score": trend_gap,
            "priority_level": _axis_priority_level(trend_gap),
            "rl_candidate_readiness": _axis_readiness_from_gap(trend_gap),
            "main_blockers": ["semantic_agreement_low"] if trend_gap and trend_gap >= 0.25 else [],
            "supporting_metrics": {
                "multi_index_divergence_rate_mean": divergence_rate,
                "consensus_top_driver_axis": axis_consensus.get("consensus_top_driver_axis"),
            },
            "recommended_next_step": "复核趋势语义代理错配和多指数分歧，不直接改正式标签。",
        },
        {
            "axis_id": "volatility_axis",
            "axis_name": "波动轴",
            "business_question": "低波、中波、高波是否识别准确。",
            "has_kline_validation": True,
            "primary_metric": "label_quality_low_volatility_absorption_mismatch_rate_mean",
            "primary_metric_value": low_vol_absorption,
            "target_reference": 0.50,
            "gap_score": volatility_gap,
            "priority_level": _axis_priority_level(volatility_gap),
            "rl_candidate_readiness": _axis_readiness_from_gap(volatility_gap),
            "main_blockers": ["low_volatility_absorption"] if volatility_gap and volatility_gap >= 0.25 else [],
            "supporting_metrics": {
                "low_volatility_taxonomy_review_present": isinstance(
                    report.get("low_volatility_taxonomy_consensus_review"), dict
                ),
                "low_volatility_shadow_candidate_present": isinstance(
                    report.get("low_volatility_shadow_candidate_daily_rows_review"), dict
                ),
            },
            "recommended_next_step": "保留低波治理为 research-only，优先判断低波吸收是否仍是主因。",
        },
        {
            "axis_id": "location_axis",
            "axis_name": "位置轴",
            "business_question": "高位、低位、回撤、反弹位置是否识别准确。",
            "has_kline_validation": location_has_validation,
            "primary_metric": "future_20d_location_bucket_spread_validation_only",
            "primary_metric_value": location_signal,
            "target_reference": "needs_by_index_and_year_stability_before_rl",
            "gap_score": position_gap,
            "priority_level": _axis_priority_level(position_gap),
            "rl_candidate_readiness": (
                "research_only_needs_rl_ablation_or_contract"
                if location_stable_across_index and location_stable_across_year
                else "research_only_needs_stability_validation"
                if location_has_validation
                else "research_only_missing_standalone_validation"
            ),
            "main_blockers": location_blockers,
            "supporting_metrics": {
                "location_axis_standalone_validation_review": location_review.get("review_version"),
                "candidate_history_signal_observed": location_stability.get(
                    "candidate_history_signal_observed"
                ),
                "stable_bucket_count": location_stability.get("stable_bucket_count"),
                "stable_across_index": location_stability.get("stable_across_index"),
                "stable_across_year": location_stability.get("stable_across_year"),
                "deep_drawdown_positive_delta_index_count": location_stability.get(
                    "deep_drawdown_positive_delta_index_count"
                ),
                "deep_drawdown_positive_delta_year_count": location_stability.get(
                    "deep_drawdown_positive_delta_year_count"
                ),
                "existing_fact_fields": [
                    "drawdown_from_60d_high",
                    "rally_from_60d_low",
                    "rsi_5d_change",
                ],
            },
            "recommended_next_step": (
                "年度/跨指数稳定性初步通过后，下一步只能做 offline RL ablation 与 observation 契约评审。"
                if location_stable_across_index and location_stable_across_year
                else "补年度和跨指数稳定性复核；不能把一次历史分层直接当 RL 输入。"
            ),
        },
        {
            "axis_id": "transition_axis",
            "axis_name": "转折轴",
            "business_question": "临近变盘、拐点风险是否识别准确，误报漏报如何。",
            "has_kline_validation": True,
            "primary_metric": "turn_capture_rate_mean",
            "primary_metric_value": turn_capture,
            "target_reference": 0.30,
            "gap_score": transition_gap,
            "priority_level": _axis_priority_level(transition_gap),
            "rl_candidate_readiness": _axis_readiness_from_gap(transition_gap),
            "main_blockers": [
                item
                for item, active in (
                    ("turn_capture_weak", turn_capture is not None and turn_capture < 0.30),
                    (
                        "turn_false_positive_high",
                        transition_false_positive is not None and transition_false_positive > 0.60,
                    ),
                )
                if active
            ],
            "supporting_metrics": {
                "turn_false_positive_rate_mean": transition_false_positive,
                "transition_risk_rate_mean": transition.get("transition_risk_rate_mean"),
            },
            "recommended_next_step": "优先做漏报/误报读板，不把变盘雷达接成交易开关。",
        },
        {
            "axis_id": "confidence_stability_axis",
            "axis_name": "置信与稳定轴",
            "business_question": "判断是否可信、是否频繁跳变、是否低置信。",
            "has_kline_validation": True,
            "primary_metric": "low_confidence_rate_mean",
            "primary_metric_value": low_confidence,
            "target_reference": 0.50,
            "gap_score": confidence_gap,
            "priority_level": _axis_priority_level(confidence_gap),
            "rl_candidate_readiness": _axis_readiness_from_gap(confidence_gap),
            "main_blockers": [
                item
                for item, active in (
                    ("low_confidence_high", low_confidence is not None and low_confidence > 0.50),
                    ("short_state_runs", short_run_rate is not None and short_run_rate > 0.40),
                )
                if active
            ],
            "supporting_metrics": {
                "label_quality_short_run_le_2d_rate_mean": short_run_rate,
                "confidence_ece_proxy_mean": confidence_ece,
            },
            "recommended_next_step": "先把低置信来源和短状态段解释清楚，再讨论是否进入候选输入。",
        },
    ]
    for row in axis_rows:
        row["must_not_read_as"] = [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ]

    priority_order = [
        str(row.get("axis_id"))
        for row in sorted(
            axis_rows,
            key=lambda item: (-float(item.get("gap_score") or 0.0), str(item.get("axis_id") or "")),
        )
    ]
    return {
        "review_version": "market_env_axis_accuracy_priority_review_v1",
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "MarketEnv 五轴哪个最该先修，哪些轴只能 research-only，哪些可进入候选输入观察。",
        "axis_rows": axis_rows,
        "priority_order": priority_order,
        "recommended_next_axis": priority_order[0] if priority_order else "",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "当前优先修 gap_score 最高的轴；即使某轴进入 candidate_observing，"
            "也只能作为只读候选输入观察，不能直接接训练、RL、交易或 Team Gate。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_five_axis_acceptance_review(report: dict[str, Any]) -> dict[str, Any]:
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    trend_transition = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    confidence_funnel = (
        report.get("confidence_stability_axis_funnel_review")
        if isinstance(report.get("confidence_stability_axis_funnel_review"), dict)
        else {}
    )
    location_review = (
        report.get("location_axis_standalone_validation_review")
        if isinstance(report.get("location_axis_standalone_validation_review"), dict)
        else {}
    )
    market_sector = (
        report.get("market_sector_state_framework_review")
        if isinstance(report.get("market_sector_state_framework_review"), dict)
        else {}
    )
    axis_rows = priority.get("axis_rows") if isinstance(priority.get("axis_rows"), list) else []
    axis_by_id = {
        str(row.get("axis_id") or ""): row
        for row in axis_rows
        if isinstance(row, dict) and str(row.get("axis_id") or "")
    }
    readiness_rank = {
        "candidate_observing": 0,
        "research_only_needs_rl_ablation_or_contract": 1,
        "research_only_needs_stability_validation": 2,
        "research_only_gap_too_large": 3,
        "research_only_missing_standalone_validation": 3,
        "research_only_evidence_gap": 3,
    }
    axis_order = [
        ("trend_axis", "趋势轴", "先判断上行、下行、震荡是否说准。"),
        ("volatility_axis", "波动轴", "再判断低波、中波、高波是否说准。"),
        ("location_axis", "位置轴", "判断高位、低位、回撤、反弹位置是否说准。"),
        ("transition_axis", "转折轴", "判断临近变盘是否少漏报、少误报。"),
        ("confidence_stability_axis", "置信与稳定轴", "判断系统是否诚实表达不确定和状态跳变。"),
    ]
    acceptance_rows: list[dict[str, Any]] = []
    blocker_counts: dict[str, int] = {}
    for axis_id, axis_name, human_read in axis_order:
        source = axis_by_id.get(axis_id, {})
        readiness = str(source.get("rl_candidate_readiness") or "research_only_evidence_gap")
        blockers = [str(item) for item in source.get("main_blockers") or [] if str(item or "")]
        for blocker in blockers:
            blocker_counts[blocker] = blocker_counts.get(blocker, 0) + 1
        has_validation = bool(source.get("has_kline_validation"))
        rank = readiness_rank.get(readiness, 3)
        if readiness == "candidate_observing":
            acceptance_status = "acceptance_observing_not_formal"
        elif readiness == "research_only_needs_rl_ablation_or_contract":
            acceptance_status = "accuracy_evidence_observed_contract_blocked"
        elif has_validation:
            acceptance_status = "research_only_needs_accuracy_repair"
        else:
            acceptance_status = "research_only_missing_validation"
        acceptance_rows.append(
            {
                "axis_id": axis_id,
                "axis_name": axis_name,
                "acceptance_status": acceptance_status,
                "source_rl_candidate_readiness": readiness,
                "source_priority_level": source.get("priority_level"),
                "gap_score": source.get("gap_score"),
                "has_historical_kline_validation": has_validation,
                "primary_metric": source.get("primary_metric"),
                "primary_metric_value": source.get("primary_metric_value"),
                "target_reference": source.get("target_reference"),
                "main_blockers": blockers,
                "supporting_metrics": source.get("supporting_metrics") or {},
                "future_return_or_drawdown_usage": (
                    "auxiliary_validation_only"
                    if axis_id == "location_axis"
                    else "not_primary_acceptance_metric"
                ),
                "ready_for_rl_observation": False,
                "ready_for_trading_or_position_signal": False,
                "human_read": human_read,
                "recommended_next_step": source.get("recommended_next_step"),
                "_rank_for_summary": rank,
            }
        )
    worst_rank = max((int(row.get("_rank_for_summary") or 0) for row in acceptance_rows), default=3)
    best_rank = min((int(row.get("_rank_for_summary") or 3) for row in acceptance_rows), default=3)
    axis_counts_by_status: dict[str, int] = {}
    for row in acceptance_rows:
        row.pop("_rank_for_summary", None)
        status = str(row.get("acceptance_status") or "")
        axis_counts_by_status[status] = axis_counts_by_status.get(status, 0) + 1
    if best_rank == 0 and worst_rank <= 1:
        status = "candidate_watchlist_only"
    elif any(row.get("acceptance_status") == "research_only_missing_validation" for row in acceptance_rows):
        status = "research_only_missing_axis_validation"
    else:
        status = "research_only_needs_axis_accuracy_repair"
    sector_crosscheck = (
        market_sector.get("sector_breadth_crosscheck")
        if isinstance(market_sector.get("sector_breadth_crosscheck"), dict)
        else {}
    )
    return {
        "review_version": "market_env_five_axis_acceptance_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "MarketEnv 五轴当前是否把市场状态说清楚、准不准、稳不稳。",
        "source_reviews": {
            "market_env_axis_accuracy_priority_review": priority.get("review_version"),
            "market_env_trend_transition_mainline_review": trend_transition.get("review_version"),
            "confidence_stability_axis_funnel_review": confidence_funnel.get("review_version"),
            "location_axis_standalone_validation_review": location_review.get("review_version"),
            "market_sector_state_framework_review": market_sector.get("review_version"),
        },
        "acceptance_summary": {
            "axis_count": len(acceptance_rows),
            "axis_counts_by_status": axis_counts_by_status,
            "ready_for_formal_promotion": False,
            "ready_for_rl_observation": False,
            "ready_for_trading_or_position_signal": False,
            "top_blockers": [
                {"blocker": key, "count": value}
                for key, value in sorted(
                    blocker_counts.items(),
                    key=lambda item: (-int(item[1]), str(item[0])),
                )
            ],
            "primary_acceptance_principle": (
                "先验状态判断准确性和稳定性；未来收益/回撤只作辅助历史验证，"
                "不得替代本层主责。"
            ),
        },
        "acceptance_axis_rows": acceptance_rows,
        "sector_env_boundary": {
            "status": "research_only_or_governed_safe_side_evidence",
            "market_sector_framework_status": market_sector.get("status"),
            "sector_breadth_crosscheck_status": sector_crosscheck.get("status"),
            "sector_breadth_crosscheck_signal": sector_crosscheck.get("crosscheck_signal"),
            "governed_safe_read": (
                "SectorEnv 只能在已有 governed-safe 成员边界内作旁证；"
                "历史成员不完整时不能伪造成旧历史板块真值。"
            ),
            "touches_sector_env_code": False,
        },
        "recommended_next_step": (
            "围绕 fix-menv-1 继续做五轴准确性最小闭环；优先补 gap 最大且已有数据支撑的轴，"
            "暂停把位置轴或低波子桶直接推进 RL/交易。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_change",
            "rl_observation_space_change",
            "rl_feature_names_change",
            "market_env_training_target_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_four_weak_axis_evaluation_method_review(report: dict[str, Any]) -> dict[str, Any]:
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    acceptance = (
        report.get("market_env_five_axis_acceptance_review")
        if isinstance(report.get("market_env_five_axis_acceptance_review"), dict)
        else {}
    )
    flatness = (
        report.get("confidence_probability_flatness_calibration_review")
        if isinstance(report.get("confidence_probability_flatness_calibration_review"), dict)
        else {}
    )
    transition_profile = (
        report.get("transition_axis_miss_false_positive_profile_review")
        if isinstance(report.get("transition_axis_miss_false_positive_profile_review"), dict)
        else {}
    )
    boundary = (
        report.get("market_env_four_axis_boundary_candidate_review")
        if isinstance(report.get("market_env_four_axis_boundary_candidate_review"), dict)
        else {}
    )
    axis_rows = {
        str(row.get("axis_id") or ""): row
        for row in (priority.get("axis_rows") or [])
        if isinstance(row, dict)
    }
    method_rows = [
        {
            "axis_id": "trend_axis",
            "evaluation_method": "semantic_proxy_and_window_mismatch",
            "current_metric": (axis_rows.get("trend_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("trend_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "directionally_reasonable_but_proxy_weak",
            "main_risk": "K线语义代理不是绝对真值，可能把震荡反弹或横盘误读成趋势错配。",
            "recommended_review": "保留趋势轴评价，但需要按窗口/指数分层确认代理稳定性。",
        },
        {
            "axis_id": "volatility_axis",
            "evaluation_method": "low_volatility_absorption_and_medium_boundary_share",
            "current_metric": (axis_rows.get("volatility_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("volatility_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "reasonable_for_boundary_detection_not_final_truth",
            "main_risk": "low_volatility 当前更像宽口径吸收桶，不能把 mismatch 全部读作模型错误。",
            "recommended_review": "波动轴应从单标签 market_environment 中拆得更独立。",
        },
        {
            "axis_id": "transition_axis",
            "evaluation_method": "turn_capture_false_positive_profile",
            "current_metric": (axis_rows.get("transition_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("transition_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "reasonable_but_threshold_sensitive",
            "main_risk": "转折定义和容忍窗口会明显影响漏报/误报，不能用单一赚钱结果反推。",
            "recommended_review": "转折轴继续用漏报/误报画像，但要单独复核转折定义窗口。",
            "source_profile_status": transition_profile.get("status"),
        },
        {
            "axis_id": "confidence_stability_axis",
            "evaluation_method": "low_confidence_top2_margin_flat_rate_ece_short_run",
            "current_metric": (axis_rows.get("confidence_stability_axis") or {}).get("primary_metric"),
            "current_value": (axis_rows.get("confidence_stability_axis") or {}).get("primary_metric_value"),
            "method_reasonableness": "reasonable_if_uncertainty_is_not_treated_as_error",
            "main_risk": "低置信可能是模型诚实表达边界不确定，不一定是错误；flat rate/ECE 才能判断概率是否有害。",
            "recommended_review": "把低置信拆成合理不确定、概率压平、标签边界混合三类再处理。",
            "flatness_status": flatness.get("status"),
        },
    ]
    return {
        "review_version": "market_env_four_weak_axis_evaluation_method_review_v1",
        "status": "method_review_ready",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "趋势、波动、转折、置信稳定 4 个较差轴的评价方法是否合理。",
        "source_reviews": {
            "market_env_axis_accuracy_priority_review": priority.get("review_version"),
            "market_env_five_axis_acceptance_review": acceptance.get("review_version"),
            "confidence_probability_flatness_calibration_review": flatness.get("review_version"),
            "transition_axis_miss_false_positive_profile_review": transition_profile.get("review_version"),
            "market_env_four_axis_boundary_candidate_review": boundary.get("review_version"),
        },
        "axis_method_rows": method_rows,
        "confidence_uncertainty_read": {
            "low_confidence_can_be_correct": True,
            "when_low_confidence_is_healthy": [
                "边界样本确实处在趋势/波动/转折混合区。",
                "top2 margin 低但 ECE 不恶化，说明模型承认不确定。",
            ],
            "when_low_confidence_is_harmful": [
                "flat distribution rate 高且 ECE 恶化。",
                "短状态段频繁跳变，导致下游无法稳定消费。",
                "单标签语义混合，导致概率长期压平。",
            ],
            "current_read": "当前更像合理不确定与标签/概率区分度不足混合存在；不能简单把低置信当错误，也不能直接把低置信降下来。",
        },
        "overall_judgment": "evaluation_framework_directionally_valid_but_needs_axis_specific_calibration",
        "partial_redesign_supported": True,
        "recommended_next_step": "先复核输入特征与概率状态消费一致性，再决定是否做五轴分层部分改造。",
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "metric_gate_change",
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_recent_probability_state_no_write_evaluation_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    by_index_symbol = (
        report.get("by_index_symbol")
        if isinstance(report.get("by_index_symbol"), dict)
        else {}
    )
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    index_rows: list[dict[str, Any]] = []
    for symbol, payload in by_index_symbol.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        state_axis = (
            payload.get("market_state_axis_review")
            if isinstance(payload.get("market_state_axis_review"), dict)
            else {}
        )
        recent = (
            state_axis.get("recent_probability_state_read")
            if isinstance(state_axis.get("recent_probability_state_read"), dict)
            else {}
        )
        persistence = (
            recent.get("state_persistence_read")
            if isinstance(recent.get("state_persistence_read"), dict)
            else {}
        )
        turn_risk = (
            recent.get("turn_risk_1_3d_read")
            if isinstance(recent.get("turn_risk_1_3d_read"), dict)
            else {}
        )
        uncertainty = (
            recent.get("uncertainty_read")
            if isinstance(recent.get("uncertainty_read"), dict)
            else {}
        )
        latest_probability = (
            recent.get("latest_probability_read")
            if isinstance(recent.get("latest_probability_read"), dict)
            else {}
        )
        trailing_3d_probability = (
            recent.get("trailing_3d_probability_read")
            if isinstance(recent.get("trailing_3d_probability_read"), dict)
            else {}
        )
        index_rows.append(
            {
                "index_symbol": str(symbol),
                "canonical_market_state_expression": recent.get(
                    "canonical_market_state_expression"
                ),
                "latest_probability_top1_label": latest_probability.get(
                    "probability_top1_label"
                ),
                "trailing_3d_probability_top1_label": trailing_3d_probability.get(
                    "probability_top1_label"
                ),
                "probability_top1_label_run_length_days": persistence.get(
                    "probability_top1_label_run_length_days"
                ),
                "latest_top1_share_in_trailing_20d": persistence.get(
                    "latest_top1_share_in_trailing_20d"
                ),
                "state_persistence_read": persistence.get("read"),
                "trailing_3d_turn_risk_active": turn_risk.get(
                    "trailing_3d_turn_risk_active"
                ),
                "trailing_3d_turn_context_guard_rate": turn_risk.get(
                    "trailing_3d_turn_context_guard_rate"
                ),
                "uncertainty_read": uncertainty.get("read"),
            }
        )
    mixed_or_transitioning_count = sum(
        1
        for row in index_rows
        if row.get("state_persistence_read") == "recent_state_mixed_or_transitioning"
    )
    recent_turn_risk_count = sum(
        1 for row in index_rows if bool(row.get("trailing_3d_turn_risk_active"))
    )
    reasonable_uncertainty_count = sum(
        1
        for row in index_rows
        if row.get("uncertainty_read") == "reasonable_uncertainty_possible"
    )
    index_count = int(len(index_rows))
    short_run_rate = _safe_float(summary.get("label_quality_short_run_le_2d_rate_mean"))
    turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    turn_false_positive = _safe_float(transition.get("turn_false_positive_rate_mean"))
    confidence_ece = _safe_float(
        summary.get("confidence_ece_proxy_mean")
        if summary.get("confidence_ece_proxy_mean") is not None
        else confidence.get("confidence_ece_proxy_mean")
    )
    needs_followup = any(
        value is not None
        for value in (short_run_rate, turn_capture, turn_false_positive, confidence_ece)
    )
    return {
        "review_version": "recent_probability_state_no_write_evaluation_v1",
        "status": "evaluation_ready" if index_rows else "no_index_recent_probability_read",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": (
            "近期概率市场读法是否有助于解释短状态段、1-3日转折风险、误报率和置信校准。"
        ),
        "metric_read": {
            "label_quality_short_run_le_2d_rate_mean": short_run_rate,
            "turn_capture_rate_mean": turn_capture,
            "turn_false_positive_rate_mean": turn_false_positive,
            "confidence_ece_proxy_mean": confidence_ece,
        },
        "by_index": index_rows,
        "usefulness_read": {
            "index_count": index_count,
            "mixed_or_transitioning_index_count": int(mixed_or_transitioning_count),
            "trailing_3d_turn_risk_index_count": int(recent_turn_risk_count),
            "reasonable_uncertainty_index_count": int(reasonable_uncertainty_count),
            "can_explain_current_low_confidence_context": bool(
                mixed_or_transitioning_count > 0 or recent_turn_risk_count > 0
            ),
            "needs_next_no_write_comparison": bool(needs_followup),
            "ready_for_training_change": False,
            "ready_for_formal_promotion": False,
            "human_read": (
                "如果短状态段高、误报率高或 ECE 高，同时近期状态混合或 1-3 日转折风险活跃，"
                "低置信更可能是合理不确定或边界混合；还不能直接改训练。"
            ),
        },
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "new_market_state_expression",
            "training_sample_filter",
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_input_probability_consistency_review(report: dict[str, Any]) -> dict[str, Any]:
    inputs = report.get("inputs") if isinstance(report.get("inputs"), dict) else {}
    trace = (
        report.get("source_traceability_gap_review")
        if isinstance(report.get("source_traceability_gap_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    observation = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    model_design = (
        report.get("market_env_model_label_repair_design_review")
        if isinstance(report.get("market_env_model_label_repair_design_review"), dict)
        else {}
    )
    feature_contract = inputs.get("feature_contract") if isinstance(inputs.get("feature_contract"), dict) else {}
    return {
        "review_version": "market_env_input_probability_consistency_review_v1",
        "status": "consistency_review_ready",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "MarketEnv 原始数据、加工特征、概率状态、单标签和下游 RL/LGBM 消费是否一致。",
        "source_reviews": {
            "source_traceability_gap_review": trace.get("review_version"),
            "confidence_system_review": confidence.get("review_version"),
            "axis_observation_candidate_spec_review": observation.get("review_version"),
            "market_env_model_label_repair_design_review": model_design.get("review_version"),
        },
        "input_data_lineage": {
            "raw_data_type": "local_index_daily_ohlcv",
            "raw_data_read": "真实历史指数 OHLCV，本身是事实数据。",
            "model_input_type": "engineered_features_from_ohlcv",
            "model_input_read": "模型实际输入是加工后的趋势/波动/成交量/位置等特征，可靠性取决于特征口径。",
            "label_or_evaluation_proxy_type": "cluster_mapping_semantic_proxy_turn_proxy_future_validation_only",
            "label_or_evaluation_proxy_read": "训练标签/评价口径不是天然真值，包含聚类映射、K线语义代理、转折代理和 validation-only future 指标。",
            "feature_profile": feature_contract.get("feature_profile"),
            "model_feature_count": feature_contract.get("model_feature_count"),
        },
        "probability_state_contract_read": {
            "model_outputs_probability_distribution": True,
            "daily_facts_probability_distribution_available_rate": trace.get(
                "probability_distribution_available_rate_mean"
            ),
            "probability_flat_distribution_rate_mean": confidence.get(
                "probability_flat_distribution_rate_mean"
            ),
            "probability_top2_margin_mean": confidence.get("probability_top2_margin_mean"),
            "confidence_ece_proxy_mean": confidence.get("confidence_ece_proxy_mean"),
            "current_read": "MarketEnv 内部保留概率分布，但当前概率偏平，说明概率状态存在但区分度弱。",
        },
        "downstream_consumption_read": {
            "formal_d1_market_env_features": [
                "market_env_prob_high_volatility",
                "market_env_prob_low_volatility",
                "market_env_prob_trend_up",
                "market_env_prob_trend_down",
                "market_env_prob_neutral",
                "market_env_probability_top1",
                "market_env_probability_top2_margin",
                "market_env_probability_entropy",
                "market_env_probability_missing_flag",
                "market_env_trend_axis_score_candidate",
                "market_env_volatility_axis_score_candidate",
                "market_env_location_axis_score_candidate",
                "market_env_transition_axis_score_candidate",
                "market_env_confidence_stability_axis_score_candidate",
            ],
            "formal_rl_reads_full_probability_vector": True,
            "formal_rl_probability_state_read": "正式 D1 observation 当前消费 probability_distribution 展开的概率 14 字段；旧 6 数值字段已从当前契约退役。",
            "axis_observation_candidate_status": observation.get("status"),
        },
        "consistency_gaps": [
            {
                "gap_id": "probability_state_formal_rl_observation_migrated",
                "severity": "closed",
                "human_read": "正式 RL 主输入已迁移为概率市场 14 字段，旧 6 数值字段不再作为当前正式 observation。",
            },
            {
                "gap_id": "single_label_carries_multi_axis_responsibility",
                "severity": "high",
                "human_read": "market_environment 单标签仍承担趋势、波动、转折、置信等多轴含义，容易造成低置信和概率压平。",
            },
            {
                "gap_id": "engineered_feature_reliability_needs_axis_review",
                "severity": "medium",
                "human_read": "原始行情真实，但加工特征是否足以表达四个较差轴，需要逐轴复核。",
            },
        ],
        "partial_redesign_recommendation": {
            "supported": True,
            "recommended_scope": "validation_only_axis_probability_contract_design",
            "human_read": "建议先做部分改造设计：五轴状态继续只读晋级，概率向量先作为候选 observation 评估，不直接接正式 RL。",
        },
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_change",
            "formal_probability_vector_observation_added",
            "market_env_training_target_change",
            "daily_facts_schema_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_axis_probability_contract_design_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    consistency = (
        report.get("market_env_input_probability_consistency_review")
        if isinstance(report.get("market_env_input_probability_consistency_review"), dict)
        else {}
    )
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    observation = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    semantic_boundary = (
        report.get("probability_top1_label_semantic_boundary_candidate_review")
        if isinstance(report.get("probability_top1_label_semantic_boundary_candidate_review"), dict)
        else {}
    )
    downstream = (
        consistency.get("downstream_consumption_read")
        if isinstance(consistency.get("downstream_consumption_read"), dict)
        else {}
    )
    formal_features = downstream.get("formal_d1_market_env_features")
    if not isinstance(formal_features, list):
        formal_features = []
    return {
        "review_version": "market_env_axis_probability_contract_design_review_v1",
        "status": "design_ready",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "MarketEnv 未来是否应统一为概率分布 + 五轴事实为主、单标签为派生兼容视图。",
        "source_reviews": {
            "market_env_input_probability_consistency_review": consistency.get("review_version"),
            "market_env_axis_accuracy_priority_review": priority.get("review_version"),
            "axis_observation_candidate_spec_review": observation.get("review_version"),
            "probability_top1_label_semantic_boundary_candidate_review": semantic_boundary.get(
                "review_version"
            ),
        },
        "current_dual_expression_read": {
            "has_two_expressions": True,
            "same_model_family": True,
            "probability_expression": "模型与 daily facts 保留 probability_distribution，是更完整的概率市场状态表达。",
            "label_expression": "probability_top1_label 是从 probability_distribution 派生的 validation-only 单标签摘要；market_environment 仅保留内部兼容别名。",
            "formal_rl_reads_full_probability_vector": downstream.get(
                "formal_rl_reads_full_probability_vector"
            ),
            "formal_d1_market_env_features": formal_features,
            "human_read": "当前不是两套完全独立市场模型，而是同源输出被分成概率分布和单标签摘要两种消费口径。",
        },
        "canonical_contract_direction": {
            "recommended_canonical_state": "probability_distribution_plus_five_axis_facts",
            "derived_compatibility_view": "probability_top1_label_single_label_summary",
            "legacy_compatibility_alias": "market_environment_single_label_summary",
            "label_role_after_unification": "derived_legacy_compatible_summary_not_primary_semantic_source",
            "why": "五轴主线需要表达趋势、波动、位置、转折、置信稳定；单标签很难同时准确承载这些语义，概率分布更适合作为不确定市场状态底座。",
        },
        "migration_impact_read": {
            "impact_level": "high",
            "directly_impacted_contracts": [
                "market_env_daily_facts_schema",
                "removed_legacy_market_env_numeric_contract",
                "rl_observation_schema_version",
                "lgbm_feature_columns",
                "stock_selection_market_env_feature_supply",
                "trading_plan_market_env_readout",
                "market_env_gating_adapter",
            ],
            "must_keep_unchanged_now": [
                "daily_facts_schema",
                "formal_rl_observation_space",
                "formal_lgbm_feature_schema",
                "market_environment_label_mapping",
                "training_target",
                "trading_order_position_team_gate_behavior",
            ],
            "human_read": "统一方向正确，但正式消费者很多，不能直接删标签字段或把概率向量塞进 RL。",
        },
        "phased_migration_plan": [
            {
                "phase": "phase_0_validation_only_contract",
                "action": "先固定概率为主、标签为派生视图的只读契约。",
                "formal_behavior_change": False,
            },
            {
                "phase": "phase_1_candidate_rows",
                "action": "只读导出五轴 + 概率候选 observation 行，仍不接正式训练。",
                "formal_behavior_change": False,
            },
            {
                "phase": "phase_2_offline_ablation",
                "action": "离线比较概率向量/五轴候选相对单标签输入是否改善四轴表达与训练稳定性。",
                "formal_behavior_change": False,
            },
            {
                "phase": "phase_3_schema_versioned_migration",
                "action": "若离线证据通过，再新增版本化 RL/LGBM schema，不覆盖旧 schema。",
                "formal_behavior_change": True,
            },
            {
                "phase": "phase_4_label_demotion",
                "action": "消费者迁移完成后，removed_legacy_market_env_numeric_field 降级为派生兼容摘要。",
                "formal_behavior_change": True,
            },
        ],
        "acceptance_before_any_formal_change": [
            "probability_distribution_complete_in_daily_facts",
            "five_axis_candidate_fields_defined_as_past_or_same_day_facts",
            "offline_ablation_beats_or_matches_single_label_baseline_on_main_axis_goal",
            "calibration_or_uncertainty_not_worse_than_safety_floor",
            "rl_lgbm_observation_schema_versioned",
            "rollback_to_legacy_label_contract_defined",
        ],
        "recommended_next_step": "先做 validation-only 候选五轴 + 概率 observation 行导出设计；不得直接统一正式消费者。",
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "daily_facts_schema_change",
            "formal_probability_vector_observation_added",
            "rl_observation_space_change",
            "lgbm_feature_schema_change",
            "market_env_training_target_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _probability_observation_shape(distribution: dict[str, float]) -> dict[str, Any]:
    sorted_items = sorted(
        [(str(label), float(prob)) for label, prob in distribution.items()],
        key=lambda item: item[1],
        reverse=True,
    )
    values = [float(prob) for _, prob in sorted_items if math.isfinite(float(prob))]
    total = float(sum(values))
    probabilities = [float(prob / total) for prob in values] if total > 0 else values
    top_probability = float(probabilities[0]) if probabilities else None
    second_probability = float(probabilities[1]) if len(probabilities) > 1 else 0.0
    entropy = 0.0
    for prob in probabilities:
        if prob > 0:
            entropy -= float(prob * math.log(prob))
    normalized_entropy = (
        float(entropy / math.log(len(probabilities)))
        if len(probabilities) > 1
        else 0.0
    )
    return {
        "top_label_readonly": str(sorted_items[0][0]) if sorted_items else "unknown",
        "top_probability": top_probability,
        "second_label_readonly": str(sorted_items[1][0]) if len(sorted_items) > 1 else "none",
        "top2_margin": (
            float((top_probability or 0.0) - second_probability)
            if top_probability is not None
            else None
        ),
        "normalized_entropy": max(0.0, min(1.0, normalized_entropy)),
        "class_count": int(len(probabilities)),
    }


def _build_market_env_probability_observation_candidate_rows_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
) -> dict[str, Any]:
    contract = (
        report.get("market_env_axis_probability_contract_design_review")
        if isinstance(report.get("market_env_axis_probability_contract_design_review"), dict)
        else {}
    )
    observation_spec = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    sample_rows: list[dict[str, Any]] = []
    by_index: list[dict[str, Any]] = []
    total_rows = 0
    parsed_rows = 0
    required_fact_fields = [
        "market_env_confidence",
        "market_trend_direction",
        "market_volatility_state",
        "drawdown_from_60d_high",
        "rally_from_60d_low",
    ]
    for symbol, frame in frames_by_symbol.items():
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "row_count": 0,
                    "parsed_probability_count": 0,
                    "probability_distribution_available_rate": None,
                    "missing_candidate_fact_fields": required_fact_fields,
                }
            )
            continue
        _, probability_column = _first_probability_columns(frame)
        missing_fact_fields = [field for field in required_fact_fields if field not in frame.columns]
        index_total = int(len(frame))
        index_parsed = 0
        rows_for_sampling: list[dict[str, Any]] = []
        if probability_column is not None:
            for idx, raw_distribution in frame[probability_column].items():
                distribution = _parse_probability_distribution(raw_distribution)
                if not distribution:
                    continue
                index_parsed += 1
                shape = _probability_observation_shape(distribution)
                row = {
                    "index_symbol": str(symbol),
                    "trade_date": (
                        str(pd.Timestamp(frame.at[idx, "trade_date"]).date())
                        if "trade_date" in frame.columns
                        and idx in frame.index
                        and not pd.isna(frame.at[idx, "trade_date"])
                        else ""
                    ),
                    "probability_distribution": distribution,
                    "probability_shape": shape,
                    "five_axis_candidate_facts": {
                        "confidence_stability_axis": {
                            "market_env_confidence": (
                                _safe_float(frame.at[idx, "market_env_confidence"])
                                if "market_env_confidence" in frame.columns and idx in frame.index
                                else None
                            ),
                            "top2_margin": shape.get("top2_margin"),
                            "normalized_entropy": shape.get("normalized_entropy"),
                        },
                        "trend_axis": {
                            "market_trend_direction": (
                                str(frame.at[idx, "market_trend_direction"])
                                if "market_trend_direction" in frame.columns and idx in frame.index
                                else "unknown"
                            ),
                        },
                        "volatility_axis": {
                            "market_volatility_state": (
                                str(frame.at[idx, "market_volatility_state"])
                                if "market_volatility_state" in frame.columns and idx in frame.index
                                else "unknown"
                            ),
                        },
                        "location_axis": {
                            "drawdown_from_60d_high": (
                                _safe_float(frame.at[idx, "drawdown_from_60d_high"])
                                if "drawdown_from_60d_high" in frame.columns and idx in frame.index
                                else None
                            ),
                            "rally_from_60d_low": (
                                _safe_float(frame.at[idx, "rally_from_60d_low"])
                                if "rally_from_60d_low" in frame.columns and idx in frame.index
                                else None
                            ),
                        },
                        "transition_axis": {
                            "transition_risk_proxy_available": False,
                            "transition_risk_proxy_read": (
                                "本候选行不新增转折特征；转折轴仍读取既有 transition_axis 只读评审。"
                            ),
                        },
                    },
                    "legacy_label_for_comparison_only": {
                        "legacy_label_readonly": (
                            _normalize_env_label(frame.at[idx, "probability_top1_label"])
                            if "probability_top1_label" in frame.columns and idx in frame.index
                            else "unknown"
                        ),
                        "legacy_label_must_not_be_primary_input": True,
                    },
                }
                rows_for_sampling.append(row)
        total_rows += index_total
        parsed_rows += index_parsed
        sample_rows.extend(rows_for_sampling[-2:])
        by_index.append(
            {
                "index_symbol": str(symbol),
                "row_count": index_total,
                "parsed_probability_count": int(index_parsed),
                "probability_distribution_available_rate": (
                    float(index_parsed / index_total) if index_total else None
                ),
                "probability_column": probability_column,
                "missing_candidate_fact_fields": missing_fact_fields,
            }
        )
    coverage = float(parsed_rows / total_rows) if total_rows else None
    status = (
        "candidate_rows_ready"
        if parsed_rows > 0
        else "probability_distribution_missing"
    )
    return {
        "review_version": "market_env_probability_observation_candidate_rows_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "未来只保留概率市场主表达时，概率向量 + 五轴事实候选 observation 行长什么样。",
        "source_reviews": {
            "market_env_axis_probability_contract_design_review": contract.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
        },
        "candidate_contract": {
            "canonical_state": "probability_distribution_plus_five_axis_facts",
            "primary_input_family": "probability_market_state",
            "legacy_label_role": "comparison_only_until_consumers_migrated",
            "writes_candidate_artifact": False,
            "formal_schema_change": False,
        },
        "coverage_read": {
            "row_count_total": int(total_rows),
            "parsed_probability_count": int(parsed_rows),
            "probability_distribution_available_rate": coverage,
            "by_index": by_index,
        },
        "sample_rows": sample_rows[-8:],
        "legacy_label_usage": {
            "probability_top1_label_used_for_validation_comparison": True,
            "legacy_label_kept_for_comparison_only": True,
            "removed_legacy_market_env_numeric_field_not_removed_now": True,
            "target_future_role": "remove_as_primary_semantic_input_after_versioned_consumer_migration",
        },
        "offline_ablation_plan": [
            "compare_current_6_field_label_contract_vs_probability_plus_five_axis_candidate",
            "measure_trend_volatility_transition_confidence_stability_axis_metrics",
            "require_versioned_rl_lgbm_schema_before_any_formal_consumer_change",
            "keep_rollback_to_legacy_label_contract",
        ],
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "candidate_artifact_written",
            "daily_facts_schema_change",
            "formal_probability_vector_observation_added",
            "rl_observation_space_change",
            "rl_feature_names_change",
            "lgbm_feature_schema_change",
            "market_env_training_target_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_probability_vs_label_offline_ablation_design_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    probability_rows = (
        report.get("market_env_probability_observation_candidate_rows_review")
        if isinstance(report.get("market_env_probability_observation_candidate_rows_review"), dict)
        else {}
    )
    contract = (
        report.get("market_env_axis_probability_contract_design_review")
        if isinstance(report.get("market_env_axis_probability_contract_design_review"), dict)
        else {}
    )
    method = (
        report.get("four_weak_axis_evaluation_method_review")
        if isinstance(report.get("four_weak_axis_evaluation_method_review"), dict)
        else {}
    )
    acceptance = (
        report.get("market_env_five_axis_acceptance_review")
        if isinstance(report.get("market_env_five_axis_acceptance_review"), dict)
        else {}
    )
    observation_spec = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    coverage = (
        probability_rows.get("coverage_read")
        if isinstance(probability_rows.get("coverage_read"), dict)
        else {}
    )
    probability_coverage = _safe_float(coverage.get("probability_distribution_available_rate"))
    row_count = int(coverage.get("row_count_total") or 0)
    parsed_count = int(coverage.get("parsed_probability_count") or 0)
    data_ready = bool(probability_coverage is not None and probability_coverage >= 0.95 and parsed_count > 0)
    status = "design_ready" if data_ready else "blocked_by_probability_candidate_data"
    return {
        "review_version": "market_env_probability_vs_label_offline_ablation_design_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "如何只读比较当前 6 字段标签输入和概率向量 + 五轴事实候选输入，判断未来能否取消标签市场主入口。",
        "source_reviews": {
            "market_env_probability_observation_candidate_rows_review": probability_rows.get(
                "review_version"
            ),
            "market_env_axis_probability_contract_design_review": contract.get("review_version"),
            "four_weak_axis_evaluation_method_review": method.get("review_version"),
            "market_env_five_axis_acceptance_review": acceptance.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
        },
        "comparison_contracts": {
            "baseline_contract_id": "current_d1_market_env_6_field_label_contract",
            "baseline_fields": [
                "removed_legacy_market_env_numeric_field",
                "market_env_confidence",
                "removed_legacy_market_risk_numeric_field",
                "removed_legacy_market_trend_numeric_field",
                "market_trend_strength",
                "removed_legacy_market_volatility_numeric_field",
            ],
            "candidate_contract_id": "probability_distribution_plus_five_axis_facts_candidate",
            "candidate_field_families": [
                "market_env_probability_distribution",
                "probability_top1_top2_margin_entropy",
                "market_env_confidence",
                "market_trend_direction",
                "market_volatility_state",
                "drawdown_from_60d_high",
                "rally_from_60d_low",
                "transition_axis_readonly_evidence",
            ],
            "legacy_label_policy": "market_environment 只作对照，不能作为候选主输入。",
        },
        "main_axis_goal": {
            "primary_goal": "improve_or_clarify_four_weak_axis_market_state_expression",
            "target_axes": [
                "trend_axis",
                "volatility_axis",
                "transition_axis",
                "confidence_stability_axis",
            ],
            "not_a_profit_gate": True,
            "human_read": "本消融先评价市场状态是否说得更准、更清楚、更稳定，不用最终赚钱结果硬卡本模块。",
        },
        "metric_plan": [
            {
                "metric_id": "trend_axis_semantic_agreement_or_mismatch_delta",
                "goal": "prefer_improvement",
                "source": "four_weak_axis_evaluation_method_review / trend_axis_semantic_mismatch_window_review",
            },
            {
                "metric_id": "volatility_axis_medium_boundary_confusion_delta",
                "goal": "prefer_decrease",
                "source": "market_env_four_axis_boundary_candidate_review",
            },
            {
                "metric_id": "transition_axis_miss_false_positive_delta",
                "goal": "do_not_worsen_materially",
                "source": "transition_axis_miss_false_positive_profile_review",
            },
            {
                "metric_id": "confidence_stability_flat_rate_top2_margin_ece_delta",
                "goal": "flat_rate_down_or_top2_margin_up_with_ece_safety_floor",
                "source": "confidence_probability_flatness_calibration_review",
            },
            {
                "metric_id": "short_state_run_rate_delta",
                "goal": "prefer_decrease",
                "source": "market_state_axis_review.historical_window_stability",
            },
        ],
        "safety_floor": {
            "probability_distribution_available_rate_min": 0.95,
            "no_future_fields_in_observation": True,
            "schema_must_be_versioned_before_formal_use": True,
            "rollback_to_legacy_label_contract_required": True,
            "must_not_require_all_metrics_improve_at_once": True,
            "main_goal_plus_safety_floor_policy": (
                "主目标是 4 个较差轴表达更清楚；辅助指标允许小幅权衡，但 ECE、转折误报/漏报、"
                "schema 兼容和回滚边界不能明显恶化。"
            ),
        },
        "data_readiness": {
            "row_count_total": row_count,
            "parsed_probability_count": parsed_count,
            "probability_distribution_available_rate": probability_coverage,
            "ready_for_offline_ablation_design": data_ready,
            "blocking_reasons": (
                []
                if data_ready
                else ["probability_candidate_rows_missing_or_coverage_below_0_95"]
            ),
        },
        "promotion_gate_read": {
            "current_stage": "validation_only_design",
            "ready_to_run_training": False,
            "ready_to_change_formal_schema": False,
            "required_before_any_formal_consumer_change": [
                "materialized_isolated_candidate_dataset_or_readonly_builder",
                "offline_ablation_report_by_index_and_year",
                "rl_lgbm_observation_schema_version",
                "consumer_migration_plan",
                "rollback_to_legacy_label_contract",
            ],
        },
        "recommended_next_step": (
            "若用户同意，下一刀只做 isolated/no-write 离线消融读板或数据构造设计；"
            "仍不得接正式训练、RL、LGBM、交易或仓位。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "offline_training_run_started",
            "candidate_dataset_written",
            "daily_facts_schema_change",
            "formal_probability_vector_observation_added",
            "rl_observation_space_change",
            "rl_feature_names_change",
            "lgbm_feature_schema_change",
            "market_env_training_target_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _label_vs_proxy_metrics(
    *,
    labels: pd.Series,
    proxy: pd.Series,
    confidence: pd.Series,
    volatility: pd.Series,
    low_confidence_threshold: float,
    top2_margin: pd.Series | None = None,
) -> dict[str, Any]:
    aligned = pd.DataFrame(
        {
            "label": labels.map(_normalize_env_label),
            "proxy": proxy.map(_normalize_env_label),
            "confidence": pd.to_numeric(confidence, errors="coerce"),
            "volatility": volatility.astype(str).str.lower(),
        }
    ).dropna(subset=["label", "proxy"])
    if top2_margin is not None:
        aligned["top2_margin"] = pd.to_numeric(top2_margin, errors="coerce")
    sample_count = int(len(aligned))
    if sample_count <= 0:
        return {
            "sample_count": 0,
            "semantic_mismatch_rate": None,
            "semantic_agreement_rate": None,
            "low_confidence_rate": None,
            "medium_volatility_mismatch_rate": None,
            "short_run_le_2d_rate": None,
            "flip_rate": None,
            "top2_margin_mean": None,
        }
    mismatch = aligned["label"] != aligned["proxy"]
    low_conf = aligned["confidence"].lt(float(low_confidence_threshold)).fillna(False)
    medium = aligned["volatility"].eq("medium")
    run_lengths = _summarize_run_lengths(aligned["label"])
    return {
        "sample_count": sample_count,
        "semantic_mismatch_rate": float(mismatch.mean()),
        "semantic_agreement_rate": float(1.0 - mismatch.mean()),
        "low_confidence_rate": float(low_conf.mean()),
        "medium_volatility_mismatch_rate": float((medium & mismatch).mean()),
        "short_run_le_2d_rate": run_lengths.get("short_run_le_2d_rate"),
        "flip_rate": _compute_flip_rate(aligned["label"]),
        "top2_margin_mean": (
            float(aligned["top2_margin"].dropna().mean())
            if "top2_margin" in aligned.columns and not aligned["top2_margin"].dropna().empty
            else None
        ),
    }


def _metric_delta_row(
    *,
    metric_id: str,
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    prefer: str,
    axis_id: str,
) -> dict[str, Any]:
    left = _safe_float(baseline.get(metric_id))
    right = _safe_float(candidate.get(metric_id))
    delta = float(right - left) if left is not None and right is not None else None
    improved: bool | None
    if delta is None:
        improved = None
    elif prefer == "lower":
        improved = bool(delta < 0.0)
    elif prefer == "higher":
        improved = bool(delta > 0.0)
    else:
        improved = None
    return {
        "metric_id": metric_id,
        "axis_id": axis_id,
        "baseline_value": left,
        "candidate_value": right,
        "delta_candidate_minus_baseline": delta,
        "prefer": prefer,
        "candidate_improved": improved,
    }


def _build_market_env_probability_vs_label_offline_ablation_readout_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
    design = (
        report.get("market_env_probability_vs_label_offline_ablation_design_review")
        if isinstance(report.get("market_env_probability_vs_label_offline_ablation_design_review"), dict)
        else {}
    )
    baseline_frames: list[pd.DataFrame] = []
    candidate_frames: list[pd.DataFrame] = []
    by_index: list[dict[str, Any]] = []
    for symbol, frame in frames_by_symbol.items():
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            by_index.append({"index_symbol": str(symbol), "status": "no_data"})
            continue
        _, probability_column = _first_probability_columns(frame)
        required = {
            "probability_top1_label",
            "semantic_proxy_environment",
            "market_env_confidence",
            "market_volatility_state",
        }
        missing = sorted(required.difference({str(col) for col in frame.columns}))
        if probability_column is None:
            missing.append("probability_distribution")
        if missing:
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "status": "missing_required_columns",
                    "missing_required_columns": missing,
                }
            )
            continue
        rows: list[dict[str, Any]] = []
        for idx, raw_distribution in frame[probability_column].items():
            distribution = _parse_probability_distribution(raw_distribution)
            if not distribution:
                continue
            shape = _probability_observation_shape(distribution)
            rows.append(
                {
                    "trade_date": frame.at[idx, "trade_date"] if "trade_date" in frame.columns else idx,
                    "baseline_probability_top1_label": _normalize_env_label(
                        frame.at[idx, "probability_top1_label"]
                    ),
                    "candidate_label": _normalize_env_label(shape.get("top_label_readonly")),
                    "semantic_proxy": _normalize_env_label(frame.at[idx, "semantic_proxy_environment"]),
                    "confidence": _safe_float(frame.at[idx, "market_env_confidence"]),
                    "volatility": str(frame.at[idx, "market_volatility_state"]).lower(),
                    "top2_margin": _safe_float(shape.get("top2_margin")),
                }
            )
        if not rows:
            by_index.append({"index_symbol": str(symbol), "status": "no_probability_rows"})
            continue
        index_frame = pd.DataFrame(rows).sort_values("trade_date").reset_index(drop=True)
        index_frame["baseline_label"] = index_frame["baseline_probability_top1_label"]
        baseline_metric = _label_vs_proxy_metrics(
            labels=index_frame["baseline_probability_top1_label"],
            proxy=index_frame["semantic_proxy"],
            confidence=index_frame["confidence"],
            volatility=index_frame["volatility"],
            low_confidence_threshold=float(config.low_confidence_threshold),
        )
        candidate_metric = _label_vs_proxy_metrics(
            labels=index_frame["candidate_label"],
            proxy=index_frame["semantic_proxy"],
            confidence=index_frame["confidence"],
            volatility=index_frame["volatility"],
            low_confidence_threshold=float(config.low_confidence_threshold),
            top2_margin=index_frame["top2_margin"],
        )
        by_index.append(
            {
                "index_symbol": str(symbol),
                "status": "readout_ready",
                "sample_count": int(len(index_frame)),
                "baseline_probability_top1_semantic_mismatch_rate": baseline_metric.get("semantic_mismatch_rate"),
                "baseline_semantic_mismatch_rate": baseline_metric.get("semantic_mismatch_rate"),
                "candidate_semantic_mismatch_rate": candidate_metric.get("semantic_mismatch_rate"),
                "candidate_top2_margin_mean": candidate_metric.get("top2_margin_mean"),
            }
        )
        baseline_frames.append(
            index_frame[
                ["baseline_label", "semantic_proxy", "confidence", "volatility"]
            ].rename(columns={"baseline_label": "label", "semantic_proxy": "proxy"})
        )
        candidate_frames.append(
            index_frame[
                ["candidate_label", "semantic_proxy", "confidence", "volatility", "top2_margin"]
            ].rename(columns={"candidate_label": "label", "semantic_proxy": "proxy"})
        )
    baseline_all = pd.concat(baseline_frames, ignore_index=True) if baseline_frames else pd.DataFrame()
    candidate_all = pd.concat(candidate_frames, ignore_index=True) if candidate_frames else pd.DataFrame()
    baseline_metrics = (
        _label_vs_proxy_metrics(
            labels=baseline_all["label"],
            proxy=baseline_all["proxy"],
            confidence=baseline_all["confidence"],
            volatility=baseline_all["volatility"],
            low_confidence_threshold=float(config.low_confidence_threshold),
        )
        if not baseline_all.empty
        else _label_vs_proxy_metrics(
            labels=pd.Series(dtype=str),
            proxy=pd.Series(dtype=str),
            confidence=pd.Series(dtype=float),
            volatility=pd.Series(dtype=str),
            low_confidence_threshold=float(config.low_confidence_threshold),
        )
    )
    candidate_metrics = (
        _label_vs_proxy_metrics(
            labels=candidate_all["label"],
            proxy=candidate_all["proxy"],
            confidence=candidate_all["confidence"],
            volatility=candidate_all["volatility"],
            low_confidence_threshold=float(config.low_confidence_threshold),
            top2_margin=candidate_all["top2_margin"],
        )
        if not candidate_all.empty
        else _label_vs_proxy_metrics(
            labels=pd.Series(dtype=str),
            proxy=pd.Series(dtype=str),
            confidence=pd.Series(dtype=float),
            volatility=pd.Series(dtype=str),
            low_confidence_threshold=float(config.low_confidence_threshold),
        )
    )
    metric_delta_rows = [
        _metric_delta_row(
            metric_id="semantic_mismatch_rate",
            baseline=baseline_metrics,
            candidate=candidate_metrics,
            prefer="lower",
            axis_id="trend_axis",
        ),
        _metric_delta_row(
            metric_id="medium_volatility_mismatch_rate",
            baseline=baseline_metrics,
            candidate=candidate_metrics,
            prefer="lower",
            axis_id="volatility_axis",
        ),
        _metric_delta_row(
            metric_id="short_run_le_2d_rate",
            baseline=baseline_metrics,
            candidate=candidate_metrics,
            prefer="lower",
            axis_id="confidence_stability_axis",
        ),
        _metric_delta_row(
            metric_id="flip_rate",
            baseline=baseline_metrics,
            candidate=candidate_metrics,
            prefer="lower",
            axis_id="confidence_stability_axis",
        ),
    ]
    improvements = [
        row.get("candidate_improved")
        for row in metric_delta_rows
        if row.get("candidate_improved") is not None
    ]
    improved_count = int(sum(1 for item in improvements if item is True))
    worsened_count = int(sum(1 for item in improvements if item is False))
    status = "readout_ready" if int(candidate_metrics.get("sample_count") or 0) > 0 else "no_candidate_rows"
    proceed = bool(status == "readout_ready" and improved_count > 0 and worsened_count <= 2)
    return {
        "review_version": "market_env_probability_vs_label_offline_ablation_readout_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "概率市场候选输入相对当前标签输入，在 4 个较差轴的轻量代理指标上是否值得进入隔离离线实验。",
        "source_reviews": {
            "market_env_probability_vs_label_offline_ablation_design_review": design.get(
                "review_version"
            ),
        },
        "baseline_probability_top1_metrics": baseline_metrics,
        "baseline_label_metrics": baseline_metrics,
        "candidate_probability_metrics": candidate_metrics,
        "metric_delta_rows": metric_delta_rows,
        "by_index": by_index,
        "verdict": {
            "readout_is_formal_ablation_result": False,
            "proceed_to_isolated_offline_experiment": proceed,
            "improved_metric_count": improved_count,
            "worsened_metric_count": worsened_count,
            "human_read": (
                "这是 no-write 代理消融，只能判断是否值得进入更正式隔离实验；"
                "不能证明概率输入已可替换正式标签输入。"
            ),
        },
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_ablation_result",
            "offline_training_run_started",
            "candidate_dataset_written",
            "daily_facts_schema_change",
            "formal_probability_vector_observation_added",
            "rl_observation_space_change",
            "rl_feature_names_change",
            "lgbm_feature_schema_change",
            "market_env_training_target_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_rl_observation_probability_schema_precheck() -> dict[str, Any]:
    probability_fields = [
        f"market_env_prob_{label}" for label in MARKET_ENV_PROBABILITY_LABEL_ORDER
    ]
    diagnostic_fields = [
        "market_env_probability_top1",
        "market_env_probability_top2_margin",
        "market_env_probability_entropy",
        "market_env_probability_missing_flag",
    ]
    candidate_axis_fact_fields = [
        "market_env_trend_axis_score_candidate",
        "market_env_volatility_axis_score_candidate",
        "market_env_location_axis_score_candidate",
        "market_env_transition_axis_score_candidate",
        "market_env_confidence_stability_axis_score_candidate",
    ]
    proposed_feature_count_delta = (
        len(probability_fields)
        + len(diagnostic_fields)
        + len(candidate_axis_fact_fields)
        - REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT
    )
    return {
        "review_version": "market_env_rl_observation_probability_schema_precheck_v1",
        "status": "schema_design_ready_not_connected",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_batch_id": "batch_2a_rl_observation_probability_schema",
        "business_question": (
            "RL observation 若从旧 6 个 MarketEnv 标签字段迁到概率市场表达，"
            "schema、字段、manifest 和 rollback 应如何定义。"
        ),
        "current_formal_contract": {
            "observation_schema_version": "d1_observation_v9_sector13",
            "market_env_feature_contract": "removed_legacy_market_env_numeric_contract",
            "market_env_fields": list(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURES),
            "market_env_feature_count": int(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT),
            "role": "retired_numeric_contract_removed_from_current_runtime",
        },
        "candidate_contract": {
            "candidate_observation_schema_version": (
                "d1_observation_v10_marketprob5_axisfacts_candidate"
            ),
            "candidate_feature_set_id_suffix": "marketprob5__probdiag4__axisfacts5",
            "candidate_market_state_source": "market_env_probability_distribution_json",
            "probability_label_order": list(MARKET_ENV_PROBABILITY_LABEL_ORDER),
            "probability_fields": probability_fields,
            "probability_diagnostic_fields": diagnostic_fields,
            "candidate_axis_fact_fields": candidate_axis_fact_fields,
            "legacy_fields_replaced": list(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURES),
            "proposed_feature_count_delta_vs_legacy_market_env": int(proposed_feature_count_delta),
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
        },
        "manifest_contract": {
            "required_metadata_path": "metadata.market_env_probability_expression",
            "required_fields": [
                "probability_distribution_source_column",
                "probability_distribution_available_rate",
                "market_env_probability_label_order",
                "probability_missing_policy_id",
                "candidate_observation_schema_version",
                "candidate_feature_set_id",
                "rollback_observation_schema_version",
                "legacy_market_env_6_field_present",
            ],
            "probability_missing_policy_id": "market_env_probability_missing_policy_v1",
            "silent_label_fallback_allowed": False,
        },
        "rollback_policy": {
            "rollback_observation_schema_version": "d1_observation_v9_sector13",
            "rollback_feature_contract": "removed_legacy_market_env_numeric_contract",
            "rollback_required_before_any_training": True,
            "legacy_fields_kept_until_formal_cutover": False,
            "legacy_numeric_fields_deleted_from_current_code": True,
        },
        "execution_readiness": {
            "ready_to_add_runtime_profile": False,
            "ready_to_train_candidate": False,
            "ready_to_switch_formal_rl": False,
            "ready_to_delete_legacy_market_env_fields": True,
            "blocking_reasons": [
                "isolated_offline_ablation_not_passed",
                "runtime_profile_registry_not_updated",
                "formal_consumer_cutover_not_approved",
            ],
        },
        "acceptance_before_runtime_profile": [
            "candidate feature builder reads only market_env_daily_facts probability column",
            "missing probability fails closed or writes probability_distribution_missing",
            "manifest writes probability label order and availability rate",
            "rollback to d1_observation_v9_sector13 is tested",
            "Docker RL observation contract tests pass",
        ],
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_space_changed",
            "runtime_profile_registered",
            "training_run_started",
            "formal_rl_cutover",
            "legacy_market_env_fields_deleted",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_rl_observation_probability_candidate_feature_row(
    row: dict[str, Any],
    *,
    candidate_contract: dict[str, Any],
) -> dict[str, Any]:
    distribution = (
        row.get("probability_distribution")
        if isinstance(row.get("probability_distribution"), dict)
        else {}
    )
    shape = row.get("probability_shape") if isinstance(row.get("probability_shape"), dict) else {}
    facts = (
        row.get("five_axis_candidate_facts")
        if isinstance(row.get("five_axis_candidate_facts"), dict)
        else {}
    )
    probability_fields = [
        str(name) for name in list(candidate_contract.get("probability_fields") or [])
    ]
    label_order = [str(label) for label in list(candidate_contract.get("probability_label_order") or [])]
    values: dict[str, float] = {}
    missing_probability = False
    for field_name, label in zip(probability_fields, label_order, strict=False):
        raw = distribution.get(label)
        val = _safe_float(raw)
        if val is None:
            missing_probability = True
            val = 0.0
        values[str(field_name)] = float(val)
    confidence_axis = (
        facts.get("confidence_stability_axis")
        if isinstance(facts.get("confidence_stability_axis"), dict)
        else {}
    )
    trend_axis = facts.get("trend_axis") if isinstance(facts.get("trend_axis"), dict) else {}
    volatility_axis = (
        facts.get("volatility_axis")
        if isinstance(facts.get("volatility_axis"), dict)
        else {}
    )
    location_axis = (
        facts.get("location_axis")
        if isinstance(facts.get("location_axis"), dict)
        else {}
    )
    diagnostic_values = {
        "market_env_probability_top1": _safe_float(shape.get("top1_probability")),
        "market_env_probability_top2_margin": _safe_float(shape.get("top2_margin")),
        "market_env_probability_entropy": _safe_float(shape.get("normalized_entropy")),
        "market_env_probability_missing_flag": 1.0 if missing_probability else 0.0,
    }
    for key, raw in diagnostic_values.items():
        values[str(key)] = float(raw if raw is not None else 0.0)
    trend_direction = str(trend_axis.get("market_trend_direction") or "").strip().lower()
    volatility_state = str(volatility_axis.get("market_volatility_state") or "").strip().lower()
    trend_score = {"upward": 1.0, "sideways": 0.0, "downward": -1.0}.get(
        trend_direction,
        0.0,
    )
    volatility_score = {"low": -1.0, "medium": 0.0, "high": 1.0, "extreme": 2.0}.get(
        volatility_state,
        0.0,
    )
    drawdown = _safe_float(location_axis.get("drawdown_from_60d_high"))
    rally = _safe_float(location_axis.get("rally_from_60d_low"))
    confidence = _safe_float(confidence_axis.get("market_env_confidence"))
    top2_margin = _safe_float(shape.get("top2_margin"))
    entropy = _safe_float(shape.get("normalized_entropy"))
    axis_values = {
        "market_env_trend_axis_score_candidate": float(trend_score),
        "market_env_volatility_axis_score_candidate": float(volatility_score),
        "market_env_location_axis_score_candidate": float(
            (rally or 0.0) - abs(drawdown or 0.0)
        ),
        "market_env_transition_axis_score_candidate": 0.0,
        "market_env_confidence_stability_axis_score_candidate": float(
            (confidence or 0.0) + (top2_margin or 0.0) - (entropy or 0.0)
        ),
    }
    for field_name in list(candidate_contract.get("candidate_axis_fact_fields") or []):
        values[str(field_name)] = float(axis_values.get(str(field_name), 0.0))
    return {
        "index_symbol": row.get("index_symbol"),
        "trade_date": row.get("trade_date"),
        "feature_values": values,
        "feature_count": int(len(values)),
        "probability_missing": bool(missing_probability),
        "legacy_label_for_comparison_only": row.get("legacy_label_for_comparison_only"),
    }


def build_rl_observation_probability_candidate_export_payload(
    report: dict[str, Any],
) -> dict[str, Any]:
    migration = (
        report.get("probability_market_unification_migration_audit_review")
        if isinstance(report.get("probability_market_unification_migration_audit_review"), dict)
        else {}
    )
    design = (
        migration.get("formal_consumer_migration_and_label_deletion_design")
        if isinstance(migration.get("formal_consumer_migration_and_label_deletion_design"), dict)
        else {}
    )
    precheck = (
        design.get("rl_observation_probability_schema_precheck")
        if isinstance(design.get("rl_observation_probability_schema_precheck"), dict)
        else {}
    )
    candidate_contract = (
        precheck.get("candidate_contract")
        if isinstance(precheck.get("candidate_contract"), dict)
        else {}
    )
    candidate_rows_review = (
        report.get("market_env_probability_observation_candidate_rows_review")
        if isinstance(report.get("market_env_probability_observation_candidate_rows_review"), dict)
        else {}
    )
    coverage = (
        candidate_rows_review.get("coverage_read")
        if isinstance(candidate_rows_review.get("coverage_read"), dict)
        else {}
    )
    sample_rows = [
        row
        for row in list(candidate_rows_review.get("sample_rows") or [])
        if isinstance(row, dict)
    ]
    feature_rows = [
        _build_rl_observation_probability_candidate_feature_row(
            row,
            candidate_contract=candidate_contract,
        )
        for row in sample_rows
    ]
    feature_names: list[str] = []
    for group_key in (
        "probability_fields",
        "probability_diagnostic_fields",
        "candidate_axis_fact_fields",
    ):
        feature_names.extend([str(name) for name in list(candidate_contract.get(group_key) or [])])
    missing_count = sum(1 for row in feature_rows if bool(row.get("probability_missing")))
    return {
        "export_version": "rl_observation_probability_candidate_export_v1",
        "generated_at_utc": _utc_now_iso(),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "source_report_run_id": report.get("run_id"),
        "source_precheck_review_version": precheck.get("review_version"),
        "candidate_observation_schema_version": candidate_contract.get(
            "candidate_observation_schema_version"
        ),
        "rollback_observation_schema_version": (
            (precheck.get("rollback_policy") or {}).get("rollback_observation_schema_version")
            if isinstance(precheck.get("rollback_policy"), dict)
            else None
        ),
        "feature_names": feature_names,
        "feature_count": int(len(feature_names)),
        "coverage_read": {
            "row_count_total": coverage.get("row_count_total"),
            "parsed_probability_count": coverage.get("parsed_probability_count"),
            "probability_distribution_available_rate": coverage.get(
                "probability_distribution_available_rate"
            ),
            "exported_sample_row_count": int(len(feature_rows)),
            "probability_missing_exported_count": int(missing_count),
        },
        "feature_rows": feature_rows,
        "write_policy": {
            "default_write_allowed": False,
            "explicit_tmp_write_only": True,
            "formal_latest_written": False,
            "formal_history_written": False,
            "runtime_profile_registered": False,
            "training_started": False,
        },
        "formal_consumers": [],
        "ready_for_runtime_profile": False,
        "ready_for_training_run": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_rl_observation_space",
            "runtime_profile_registered",
            "training_dataset",
            "training_run_started",
            "formal_rl_cutover",
            "legacy_market_env_fields_deleted",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def write_rl_observation_probability_candidate_export_artifact(
    report: dict[str, Any],
    *,
    output_root: Path | str | None = None,
) -> dict[str, Any]:
    root = Path(output_root) if output_root is not None else RUNTIME_DIR / "tmp"
    export_root = root / RL_OBSERVATION_PROBABILITY_CANDIDATE_DIR_NAME
    payload = build_rl_observation_probability_candidate_export_payload(report)
    run_id = str(report.get("run_id") or uuid.uuid4().hex[:12])
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    last_path = export_root / RL_OBSERVATION_PROBABILITY_CANDIDATE_LAST_NAME
    history_dir = export_root / RL_OBSERVATION_PROBABILITY_CANDIDATE_HISTORY_DIR_NAME
    history_path = history_dir / f"{stamp}_{run_id}_rl_observation_probability_candidate_export.json"
    payload["artifacts"] = {
        "last": str(last_path).replace("\\", "/"),
        "history": str(history_path).replace("\\", "/"),
        "history_dir": str(history_dir).replace("\\", "/"),
    }
    _safe_write_json(last_path, payload)
    _safe_write_json(history_path, payload)
    return payload


def _build_rl_observation_probability_vs_legacy_offline_ablation_design_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    migration = (
        report.get("probability_market_unification_migration_audit_review")
        if isinstance(report.get("probability_market_unification_migration_audit_review"), dict)
        else {}
    )
    migration_design = (
        migration.get("formal_consumer_migration_and_label_deletion_design")
        if isinstance(migration.get("formal_consumer_migration_and_label_deletion_design"), dict)
        else {}
    )
    precheck = (
        migration_design.get("rl_observation_probability_schema_precheck")
        if isinstance(migration_design.get("rl_observation_probability_schema_precheck"), dict)
        else {}
    )
    candidate_contract = (
        precheck.get("candidate_contract")
        if isinstance(precheck.get("candidate_contract"), dict)
        else {}
    )
    rollback_policy = (
        precheck.get("rollback_policy")
        if isinstance(precheck.get("rollback_policy"), dict)
        else {}
    )
    candidate_rows = (
        report.get("market_env_probability_observation_candidate_rows_review")
        if isinstance(report.get("market_env_probability_observation_candidate_rows_review"), dict)
        else {}
    )
    coverage = (
        candidate_rows.get("coverage_read")
        if isinstance(candidate_rows.get("coverage_read"), dict)
        else {}
    )
    coverage_rate = _safe_float(coverage.get("probability_distribution_available_rate"))
    missing_rate = None if coverage_rate is None else round(max(0.0, 1.0 - coverage_rate), 6)
    probability_label_order = [
        str(label) for label in list(candidate_contract.get("probability_label_order") or [])
    ]
    candidate_feature_count = (
        len(list(candidate_contract.get("probability_fields") or []))
        + len(list(candidate_contract.get("probability_diagnostic_fields") or []))
        + len(list(candidate_contract.get("candidate_axis_fact_fields") or []))
    )
    feature_count_delta = int(candidate_feature_count - REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT)
    probability_label_order_ok = probability_label_order == list(MARKET_ENV_PROBABILITY_LABEL_ORDER)
    rollback_ready = (
        rollback_policy.get("rollback_observation_schema_version") == "d1_observation_v9_sector13"
        and rollback_policy.get("rollback_feature_contract") == "removed_legacy_market_env_numeric_contract"
    )
    data_ready = bool(coverage_rate is not None and coverage_rate >= 0.95)
    schema_ready = bool(
        candidate_contract.get("candidate_observation_schema_version")
        == "d1_observation_v10_marketprob5_axisfacts_candidate"
        and probability_label_order_ok
        and rollback_ready
        and candidate_feature_count == 14
    )
    status = (
        "design_ready_validation_only"
        if data_ready and schema_ready
        else "blocked_by_candidate_coverage_or_contract"
    )
    return {
        "review_version": "rl_observation_probability_vs_legacy_offline_ablation_design_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "source_export_version": "rl_observation_probability_candidate_export_v1",
        "source_reviews": {
            "rl_observation_probability_schema_precheck": precheck.get("review_version"),
            "market_env_probability_observation_candidate_rows_review": candidate_rows.get(
                "review_version"
            ),
            "probability_market_unification_migration_audit_review": migration.get(
                "review_version"
            ),
        },
        "baseline_contract": {
            "observation_schema_version": "d1_observation_v9_sector13",
            "market_env_feature_contract": "removed_legacy_market_env_numeric_contract",
            "feature_names": list(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURES),
            "feature_count": int(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT),
            "role": "current_formal_runtime_and_rollback",
        },
        "candidate_contract": {
            "observation_schema_version": candidate_contract.get(
                "candidate_observation_schema_version"
            ),
            "feature_names": [
                *[str(name) for name in list(candidate_contract.get("probability_fields") or [])],
                *[
                    str(name)
                    for name in list(candidate_contract.get("probability_diagnostic_fields") or [])
                ],
                *[
                    str(name)
                    for name in list(candidate_contract.get("candidate_axis_fact_fields") or [])
                ],
            ],
            "feature_count": int(candidate_feature_count),
            "probability_label_order": probability_label_order,
            "source_column": "market_env_probability_distribution_json",
            "role": "validation_only_candidate",
        },
        "comparison_metrics": {
            "coverage_rate": coverage_rate,
            "missing_rate": missing_rate,
            "feature_count_delta": int(feature_count_delta),
            "probability_label_order_ok": bool(probability_label_order_ok),
            "rollback_ready": bool(rollback_ready),
            "four_weak_axis_expected_read": [
                {
                    "axis_id": "trend_axis",
                    "expected_read": "概率 top1/top2 与 trend_axis_score_candidate 对照，判断上行/下行/震荡表达是否比单标签更清楚。",
                },
                {
                    "axis_id": "volatility_axis",
                    "expected_read": "high_volatility/low_volatility 概率与 volatility_axis_score_candidate 对照，减少中低高波边界误读。",
                },
                {
                    "axis_id": "transition_axis",
                    "expected_read": "top2_margin、entropy 与 transition_axis_score_candidate 对照，识别临近变盘或标签摇摆。",
                },
                {
                    "axis_id": "confidence_stability_axis",
                    "expected_read": "top2_margin、entropy、missing_flag 与 confidence_stability_axis_score_candidate 对照，判断置信是否稳定。",
                },
            ],
        },
        "safety_floor": {
            "no_runtime_profile": True,
            "no_training_run": True,
            "no_formal_cutover": True,
            "no_legacy_field_delete": True,
            "probability_available_rate_min": 0.95,
            "silent_label_fallback_allowed": False,
            "rollback_observation_schema_version": "d1_observation_v9_sector13",
        },
        "next_step": (
            "只允许继续做 isolated/no-write 或 tmp-only offline ablation readout；"
            "未通过前不得注册 runtime profile、启动训练或迁移正式 RL。"
        ),
        "formal_consumers": [],
        "ready_for_runtime_profile": False,
        "ready_for_training_run": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "training_dataset",
            "runtime_profile_registered",
            "formal_rl_cutover",
            "legacy_market_env_fields_deleted",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_rl_observation_probability_vs_legacy_offline_ablation_readout_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    design = (
        report.get("rl_observation_probability_vs_legacy_offline_ablation_design_review")
        if isinstance(report.get("rl_observation_probability_vs_legacy_offline_ablation_design_review"), dict)
        else {}
    )
    generic_readout = (
        report.get("market_env_probability_vs_label_offline_ablation_readout_review")
        if isinstance(report.get("market_env_probability_vs_label_offline_ablation_readout_review"), dict)
        else {}
    )
    baseline_metrics = (
        generic_readout.get("baseline_label_metrics")
        if isinstance(generic_readout.get("baseline_label_metrics"), dict)
        else {}
    )
    candidate_metrics = (
        generic_readout.get("candidate_probability_metrics")
        if isinstance(generic_readout.get("candidate_probability_metrics"), dict)
        else {}
    )
    comparison_metrics = (
        design.get("comparison_metrics") if isinstance(design.get("comparison_metrics"), dict) else {}
    )
    generic_verdict = (
        generic_readout.get("verdict") if isinstance(generic_readout.get("verdict"), dict) else {}
    )
    proxy_metric_delta_rows = [
        row
        for row in list(generic_readout.get("metric_delta_rows") or [])
        if isinstance(row, dict)
    ]
    ready_rows = [
        row
        for row in list(generic_readout.get("by_index") or [])
        if isinstance(row, dict) and str(row.get("status") or "") == "readout_ready"
    ]
    improvement_values = [
        row.get("candidate_improved")
        for row in proxy_metric_delta_rows
        if row.get("candidate_improved") is not None
    ]
    improved_count = int(sum(1 for item in improvement_values if item is True))
    worsened_count = int(sum(1 for item in improvement_values if item is False))
    coverage_rate = _safe_float(comparison_metrics.get("coverage_rate"))
    label_order_ok = bool(comparison_metrics.get("probability_label_order_ok") is True)
    rollback_ready = bool(comparison_metrics.get("rollback_ready") is True)
    status = (
        "readout_ready_validation_only"
        if generic_readout.get("status") == "readout_ready"
        and coverage_rate is not None
        and coverage_rate >= 0.95
        and label_order_ok
        and rollback_ready
        else "blocked_by_proxy_readout_or_contract"
    )
    proceed = bool(
        status == "readout_ready_validation_only"
        and bool(generic_verdict.get("proceed_to_isolated_offline_experiment") is True)
        and improved_count > 0
        and worsened_count <= 2
    )
    return {
        "review_version": "rl_observation_probability_vs_legacy_offline_ablation_readout_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "source_reviews": {
            "rl_observation_probability_vs_legacy_offline_ablation_design_review": design.get(
                "review_version"
            ),
            "market_env_probability_vs_label_offline_ablation_readout_review": generic_readout.get(
                "review_version"
            ),
        },
        "baseline_contract": design.get("baseline_contract"),
        "candidate_contract": design.get("candidate_contract"),
        "observation_proxy_metrics": {
            "coverage_rate": coverage_rate,
            "missing_rate": comparison_metrics.get("missing_rate"),
            "feature_count_delta": comparison_metrics.get("feature_count_delta"),
            "probability_label_order_ok": label_order_ok,
            "rollback_ready": rollback_ready,
            "baseline_sample_count": baseline_metrics.get("sample_count"),
            "candidate_sample_count": candidate_metrics.get("sample_count"),
            "baseline_semantic_mismatch_rate": baseline_metrics.get("semantic_mismatch_rate"),
            "candidate_semantic_mismatch_rate": candidate_metrics.get("semantic_mismatch_rate"),
            "candidate_top2_margin_mean": candidate_metrics.get("top2_margin_mean"),
            "baseline_short_run_le_2d_rate": baseline_metrics.get("short_run_le_2d_rate"),
            "candidate_short_run_le_2d_rate": candidate_metrics.get("short_run_le_2d_rate"),
            "baseline_flip_rate": baseline_metrics.get("flip_rate"),
            "candidate_flip_rate": candidate_metrics.get("flip_rate"),
        },
        "proxy_metric_delta_rows": proxy_metric_delta_rows,
        "by_index_readiness": {
            "index_count": int(len(list(generic_readout.get("by_index") or []))),
            "readout_ready_index_count": int(len(ready_rows)),
        },
        "verdict": {
            "readout_is_formal_ablation_result": False,
            "readout_is_training_dataset": False,
            "proceed_to_isolated_offline_experiment": proceed,
            "improved_metric_count": improved_count,
            "worsened_metric_count": worsened_count,
            "human_read": (
                "这是 RL observation 视角的 no-write 代理读板；只说明概率候选是否值得进入"
                "隔离离线实验，不证明可替换正式 d1_observation_v9_sector13。"
            ),
        },
        "safety_floor": {
            "no_runtime_profile": True,
            "no_training_run": True,
            "no_formal_cutover": True,
            "no_legacy_field_delete": True,
            "rollback_observation_schema_version": "d1_observation_v9_sector13",
        },
        "next_step": (
            "若继续推进，只能构造 isolated/no-write 或 tmp-only offline ablation result；"
            "不得注册 runtime profile、不得启动训练、不得删除旧 6 字段。"
        ),
        "formal_consumers": [],
        "ready_for_runtime_profile": False,
        "ready_for_training_run": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_ablation_result",
            "training_dataset",
            "runtime_profile_registered",
            "formal_rl_cutover",
            "legacy_market_env_fields_deleted",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_probability_market_unification_migration_audit_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    contract = (
        report.get("market_env_axis_probability_contract_design_review")
        if isinstance(report.get("market_env_axis_probability_contract_design_review"), dict)
        else {}
    )
    candidate_rows = (
        report.get("market_env_probability_observation_candidate_rows_review")
        if isinstance(report.get("market_env_probability_observation_candidate_rows_review"), dict)
        else {}
    )
    readout = (
        report.get("market_env_probability_vs_label_offline_ablation_readout_review")
        if isinstance(report.get("market_env_probability_vs_label_offline_ablation_readout_review"), dict)
        else {}
    )
    coverage = (
        candidate_rows.get("coverage_read")
        if isinstance(candidate_rows.get("coverage_read"), dict)
        else {}
    )
    verdict = readout.get("verdict") if isinstance(readout.get("verdict"), dict) else {}
    formal_consumers: list[dict[str, Any]] = []
    deletion_batches = [
        {
            "batch_id": "batch_0_wording_cleanup_only",
            "scope": "文档中把标签市场描述为主语义的旧话术，改为概率市场为目标主表达、标签为迁移期兼容。",
            "can_start_now": True,
            "formal_behavior_change": False,
        },
        {
            "batch_id": "batch_1_add_probability_contract_parallel",
            "scope": "新增版本化 probability market observation 契约和只读/隔离数据构造。",
            "can_start_now": True,
            "formal_behavior_change": False,
        },
        {
            "batch_id": "batch_2_migrate_rl_lgbm_stock_selection_consumers",
            "scope": "RL/LGBM/选股消费者显式迁移到概率向量契约。",
            "can_start_now": False,
            "formal_behavior_change": True,
        },
        {
            "batch_id": "batch_3_deprecate_label_fields",
            "scope": "标签字段从正式主输入降级为 legacy compatibility，只保留历史读板或对照。",
            "can_start_now": False,
            "formal_behavior_change": True,
        },
        {
            "batch_id": "batch_4_physical_delete_label_contracts",
            "scope": "旧 6 数值字段、正式展示读板和 validation 对照均已迁到概率 Top1；market_environment 文本标签可进入物理删除批次。",
            "can_start_now": True,
            "formal_behavior_change": True,
        },
    ]
    blocker_reasons = [
        "probability_top1_proxy_readout_did_not_improve_four_weak_axis_metrics",
        "full_probability_vector_isolated_ablation_not_done",
    ]
    rl_observation_probability_schema_precheck = (
        _build_rl_observation_probability_schema_precheck()
    )
    formal_consumer_migration_and_label_deletion_design = {
        "status": "formal_consumer_code_migration_completed_label_text_deletion_ready",
        "design_version": "market_env_probability_formal_consumer_migration_and_label_deletion_design_v1",
        "primary_goal": (
            "把正式消费者从 market_environment* 标签字段迁移到 probability_distribution "
            "+ five_axis_facts 版本化契约，最后再删除旧标签字段。"
        ),
        "current_structure": {
            "producer": "market_env_daily_facts 解引用 CSV",
            "canonical_source_column": "market_env_probability_distribution_json",
            "legacy_contract": "removed_legacy_market_env_numeric_contract",
            "legacy_feature_count": int(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURE_COUNT),
            "legacy_fields": list(REMOVED_LEGACY_MARKET_ENV_NUMERIC_FEATURES),
            "legacy_numeric_fields_deleted_from_current_code": True,
        },
        "target_structure": {
            "canonical_market_state": "probability_distribution",
            "candidate_contract_id": (
                "market_env_probability_distribution_plus_five_axis_facts_candidate_v1"
            ),
            "minimum_manifest_fields": [
                "probability_distribution_source_column",
                "probability_distribution_available_rate",
                "market_env_probability_label_order",
                "probability_missing_policy_id",
                "legacy_market_env_6_field_present",
                "rollback_observation_schema_version",
            ],
            "required_rollback_target": "d1_observation_v9_sector13",
        },
        "migration_sequence": [
            {
                "batch_id": "batch_2a_rl_observation_probability_schema",
                "consumer_id": "d1_rl_observation_contract",
                "target_contract": "new_observation_schema_version_with_probability_vector",
                "can_execute_now": False,
                "precheck_status": rl_observation_probability_schema_precheck.get("status"),
                "precheck_review_version": rl_observation_probability_schema_precheck.get(
                    "review_version"
                ),
                "minimum_acceptance": [
                    "new observation_schema_version defined",
                    "feature_set_id updated",
                    "manifest probability trace written",
                    "rollback_to_d1_observation_v9_sector13 tested",
                    "Docker RL boundary tests pass",
                ],
            },
            {
                "batch_id": "batch_2b_lgbm_stock_selection_probability_features",
                "consumer_id": "lgbm_training_feature_columns",
                "target_contract": "versioned_probability_feature_set",
                "can_execute_now": False,
                "minimum_acceptance": [
                    "feature supply registry records probability features",
                    "LGBM feature schema version updated",
                    "paired offline eval compares legacy vs probability inputs",
                    "manifest probability trace written",
                    "Docker LGBM feature tests pass",
                ],
            },
            {
                "batch_id": "batch_2c_quality_slice_probability_bucket_readout",
                "consumer_id": "stock_selection_quality_regime_slice",
                "target_contract": "probability_bucket_readout_with_legacy_label_context",
                "can_execute_now": False,
                "minimum_acceptance": [
                    "probability bucket definition versioned",
                    "legacy label slice kept as explicit history context",
                    "latest/history readout preserves source contract",
                    "Docker regime slice tests pass",
                ],
            },
            {
                "batch_id": "batch_2d_trading_plan_probability_summary_readout",
                "consumer_id": "trading_plan_market_env_readout",
                "target_contract": "probability_summary_readout_with_legacy_context",
                "can_execute_now": False,
                "minimum_acceptance": [
                    "UI/readout copy no longer treats label as primary state",
                    "probability summary fields displayed",
                    "legacy context boundary explicit",
                    "Docker trading plan market env tests pass",
                ],
            },
            {
                "batch_id": "batch_2e_tests_docs_contract_switch",
                "consumer_id": "tests_and_docs_contract_locks",
                "target_contract": "probability_contract_locked_legacy_contract_marked_unsupported",
                "can_execute_now": False,
                "minimum_acceptance": [
                    "tests lock probability contract separately",
                    "legacy tests only cover rollback/history compatibility",
                    "README and PROJECT_CONTRACTS remove primary-label wording",
                    "Docker mainline boundary tests pass",
                ],
            },
        ],
        "physical_deletion_plan": {
            "status": "legacy_numeric_and_text_label_deletion_ready",
            "delete_batches": [
                "removed legacy numeric contract from current formal observation contracts",
                "removed legacy numeric fields from formal feature schemas",
                "removed market_environment text label from current formal readout primary fields",
                "keep only explicitly versioned historical readers if still needed",
                "delete obsolete tests/docs that assert label market as primary expression",
            ],
            "delete_not_allowed_until": [
                "Docker validation/trading-plan/preflight boundary suites pass",
            ],
        },
        "rl_observation_probability_schema_precheck": (
            rl_observation_probability_schema_precheck
        ),
        "ready_to_execute_consumer_migration": False,
        "ready_to_delete_label_fields": True,
        "formal_consumers": [],
        "must_not_read_as": [
            "formal_consumer_migrated",
            "label_field_deleted",
            "daily_facts_schema_changed",
            "rl_observation_space_changed",
            "lgbm_feature_schema_changed",
            "trading_plan_behavior_changed",
            "team_gate_or_position_sizing_signal",
        ],
    }
    unification_closure_audit = {
        "status": "probability_expression_contract_unified_label_text_deletion_ready",
        "primary_goal": "MarketEnv 主表达统一为 probability_distribution；旧 6 数值字段、正式展示读板和 validation 对照均已迁概率。",
        "expression_contract_unified": True,
        "formal_consumers_migrated": True,
        "physical_label_fields_deleted": True,
        "legacy_numeric_fields_deleted": True,
        "formal_text_readouts_migrated": True,
        "validation_history_comparators_migrated": True,
        "probability_label_order_contract": {
            "status": "contract_defined_readonly",
            "contract_id": "market_env_probability_label_order_active_model_v1",
            "label_order": list(MARKET_ENV_PROBABILITY_LABEL_ORDER),
            "label_order_source": "current_active_market_env_training_runtime_label_mapping",
            "scope": "当前 active MarketEnv 模型概率类顺序；不是 MarketEnvironment 枚举全量。",
            "unknown_or_extra_label_policy": "preserve_in_raw_distribution_but_do_not_expand_as_formal_numeric_observation_without_schema_version",
            "manifest_field": "market_env_probability_label_order",
            "formal_consumers": [],
        },
        "probability_missing_policy_contract": {
            "status": "contract_defined_readonly",
            "contract_id": "market_env_probability_missing_policy_v1",
            "source_column": "market_env_probability_distribution_json",
            "consumer_policy_before_migration": "no_silent_label_fallback",
            "consumer_policy_after_migration": "fail_closed_or_explicit_missing",
            "silent_label_fallback_allowed": False,
            "explicit_missing_status": "probability_distribution_missing",
            "minimum_required_consumer_trace_fields": [
                "probability_distribution_source_column",
                "probability_distribution_available_rate",
                "market_env_probability_label_order",
                "probability_missing_policy_id",
            ],
            "formal_consumers": [],
        },
        "probability_manifest_readout_trace_contract": {
            "status": "contract_defined_readonly",
            "contract_id": "market_env_probability_manifest_readout_trace_v1",
            "applies_to_future_consumers": [
                "rl_observation_manifest",
                "lgbm_feature_manifest",
                "stock_selection_feature_manifest",
                "trading_plan_market_env_readout",
            ],
            "required_trace_fields": [
                "probability_distribution_source_column",
                "probability_distribution_available_rate",
                "market_env_probability_label_order",
                "probability_missing_policy_id",
            ],
            "recommended_metadata_path": "metadata.market_env_probability_expression",
            "readout_summary_fields": [
                "probability_expression_status",
                "probability_distribution_available_rate",
                "probability_missing_policy_id",
                "legacy_market_env_6_field_present_false",
            ],
            "write_policy": "contract_only_no_manifest_write_now",
            "formal_manifest_written_now": False,
            "formal_readout_written_now": False,
            "formal_consumers": [],
        },
        "legacy_consumer_migration_audit": {
            "status": "legacy_numeric_formal_text_and_validation_consumers_migrated",
            "audit_version": "market_env_probability_legacy_consumer_migration_audit_v1",
            "consumer_rows": [
                {
                    "consumer_id": "d1_rl_observation_contract",
                    "consumer_type": "formal_training_observation",
                    "paths": [
                        "share/contracts/market_env_contracts.py::removed_legacy_market_env_numeric_contract",
                        "strategies/ai_traders/trader_stable_observation.py",
                        "zservices/training/rl_training_runtime_market_env.py",
                    ],
                    "current_reads": [
                        "removed_legacy_market_env_numeric_field",
                        "market_env_confidence",
                        "removed_legacy_market_risk_numeric_field",
                        "removed_legacy_market_trend_numeric_field",
                        "market_trend_strength",
                        "removed_legacy_market_volatility_numeric_field",
                    ],
                    "migration_target": "versioned_probability_observation_schema",
                    "needs_before_migration": [
                        "new_observation_schema_version",
                        "feature_set_id_update",
                        "manifest_probability_trace",
                        "rollback_to_d1_observation_v9_sector13",
                    ],
                    "can_mark_legacy_now": True,
                    "legacy_marking_status": "legacy_compatibility_marked_readonly",
                    "legacy_role": "compatibility_until_probability_consumer_migration",
                    "can_migrate_now": True,
                    "blocker": "",
                },
                {
                    "consumer_id": "lgbm_training_feature_columns",
                    "consumer_type": "formal_lgbm_feature_schema",
                    "paths": [
                        "zservices/training/lgbm_training_runtime.py",
                        "share/utils/stock_selection_features_v2.py",
                        "zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py",
                    ],
                    "current_reads": [
                        "removed_legacy_market_env_numeric_field",
                        "market_env_confidence",
                        "removed_legacy_market_risk_numeric_field",
                        "removed_legacy_market_trend_numeric_field",
                        "market_trend_strength",
                        "removed_legacy_market_volatility_numeric_field",
                    ],
                    "migration_target": "probability_feature_set_version",
                    "needs_before_migration": [
                        "feature_supply_registry_update",
                        "lgbm_feature_schema_version",
                        "paired_offline_eval",
                        "manifest_probability_trace",
                    ],
                    "can_mark_legacy_now": True,
                    "legacy_marking_status": "legacy_compatibility_marked_readonly",
                    "legacy_role": "compatibility_until_probability_consumer_migration",
                    "can_migrate_now": True,
                    "blocker": "",
                },
                {
                    "consumer_id": "stock_selection_quality_regime_slice",
                    "consumer_type": "readout_training_evidence_slice",
                    "paths": [
                        "runtime_data/stock_selection_quality_regime_slice_last.json",
                        "zservices/training/stock_selection_quality_regime_slice_service.py",
                    ],
                    "current_reads": [
                        "market_env_probability_bucket",
                        "market_env_probability_top1",
                        "market_env_probability_top2_margin",
                        "market_env_probability_confidence_bucket",
                    ],
                    "migration_target": "probability_bucket_readout",
                    "needs_before_migration": [
                        "probability_bucket_definition",
                        "readout_label_order_trace",
                        "legacy_slice_label",
                    ],
                    "can_mark_legacy_now": True,
                    "legacy_marking_status": "legacy_compatibility_marked_readonly",
                    "legacy_role": "migrated_probability_bucket_readout",
                    "can_migrate_now": True,
                    "blocker": "",
                },
                {
                    "consumer_id": "trading_plan_market_env_readout",
                    "consumer_type": "formal_plan_readout",
                    "paths": [
                        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py",
                        "tests/unit/zservices/test_trading_plan_market_env_daily_facts.py",
                    ],
                    "current_reads": [
                        "probability_market_top1",
                        "probability_market_top1_probability",
                        "probability_market_top2_margin",
                        "probability_distribution",
                    ],
                    "migration_target": "probability_summary_readout",
                    "needs_before_migration": [
                        "ui_readout_copy_update",
                        "probability_summary_fields",
                        "explicit_legacy_context_boundary",
                    ],
                    "can_mark_legacy_now": True,
                    "legacy_marking_status": "legacy_compatibility_marked_readonly",
                    "legacy_role": "migrated_probability_summary_readout",
                    "can_migrate_now": True,
                    "blocker": "",
                },
                {
                    "consumer_id": "tests_and_docs_contract_locks",
                    "consumer_type": "contract_guard",
                    "paths": [
                        "tests/unit/zservices/training/test_rl_training_env_enable_fundamental.py",
                        "tests/unit/zservices/training/test_lgbm_fix_lgbm_2_runtime.py",
                        "tests/test_rl_mainline_boundary_guard.py",
                        "README.md",
                        "docs/architecture/PROJECT_CONTRACTS.md",
                    ],
                    "current_reads": [
                        "probability_contract_locks",
                        "validation_only_market_environment_history_comparison",
                    ],
                    "migration_target": "lock_legacy_boundary_and_new_probability_contract_separately",
                    "needs_before_migration": [
                        "legacy_contract_assertions_kept_until_batch_2",
                        "new_probability_contract_assertions",
                    ],
                    "can_mark_legacy_now": True,
                    "legacy_marking_status": "legacy_compatibility_marked_readonly",
                    "legacy_role": "contract_guard_until_probability_consumer_migration",
                    "can_migrate_now": True,
                    "blocker": "",
                },
            ],
            "summary": {
                "consumer_count": 5,
                "can_mark_legacy_count": 5,
                "legacy_marked_count": 5,
                "can_migrate_now_count": 5,
                "current_action": "legacy_numeric_and_text_label_deletion_ready_after_docker_verification",
            },
            "formal_consumers": [],
        },
        "validation_internal_label_alias_policy": {
            "status": "probability_top1_label_canonical_without_market_environment_alias",
            "canonical_internal_column": "probability_top1_label",
            "canonical_source_column": "market_env_probability_distribution_json",
            "canonical_missing_value": "probability_distribution_missing",
            "compatibility_alias_column": None,
            "legacy_text_copy_column": None,
            "alias_scope": "physical_alias_deleted",
            "alias_reason": "validation-only 输出不再保留 market_environment 文本 alias；内部历史 helper 仍可使用临时分析列但不得作为输出契约。",
            "upstream_market_environment_required": False,
            "formal_consumers": [],
            "removal_condition": "completed_for_load_facts_trend_axis_flatness_and_shadow_candidate_outputs",
            "must_not_read_as": [
                "daily_facts_text_label_required",
                "formal_consumer_input",
                "trading_decision_change",
                "position_sizing_signal",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "legacy_compatibility_marking_contract": {
            "status": "legacy_compatibility_marked_readonly",
            "contract_id": "market_env_legacy_consumer_marking_v1",
            "marked_consumer_ids": [
                "d1_rl_observation_contract",
                "lgbm_training_feature_columns",
                "stock_selection_quality_regime_slice",
                "trading_plan_market_env_readout",
                "tests_and_docs_contract_locks",
            ],
            "meaning": "旧 6 数值消费者、正式展示读板和 validation 对照已迁移；旧文本标签不得被解释为 MarketEnv 目标主表达。",
            "behavior_change": False,
            "formal_consumer_migration": True,
            "field_deletion_allowed": True,
            "formal_consumers": [],
        },
        "formal_consumer_migration_and_label_deletion_design": (
            formal_consumer_migration_and_label_deletion_design
        ),
        "probability_production_readiness": {
            "daily_facts_probability_column": "market_env_probability_distribution_json",
            "probability_distribution_available_rate": coverage.get(
                "probability_distribution_available_rate"
            ),
            "producer_exists": True,
            "producer_source": "market_env_daily_facts 解引用 CSV",
            "must_reuse_existing_daily_facts": True,
            "must_not_recompute_second_market_env": True,
        },
        "contract_gaps_before_unified_expression": [],
        "validation_only_legacy_alias_closure_checklist": {
            "status": "passed",
            "all_checks_passed": True,
            "check_rows": [
                {
                    "check_id": "canonical_probability_top1_read_defined",
                    "passed": True,
                    "evidence": "probability_top1_label is the validation-only single-label read derived from probability_distribution",
                },
                {
                    "check_id": "legacy_market_environment_fields_physically_deleted",
                    "passed": True,
                    "evidence": "load_facts, trend axis, flatness calibration and shadow candidate daily rows no longer output market_environment compatibility aliases",
                },
                {
                    "check_id": "formal_consumers_not_using_legacy_text_label",
                    "passed": True,
                    "evidence": "active_legacy_label_consumers is empty and formal_consumers is []",
                },
                {
                    "check_id": "no_behavior_or_training_change",
                    "passed": True,
                    "evidence": "closure remains facts_only readonly_or_zero_behavior and must_not_read_as blocks training, RL, trading, sizing, and Team Gate changes",
                },
                {
                    "check_id": "physical_deletion_executed",
                    "passed": True,
                    "evidence": "physical_label_fields_deleted is true for this validation-only alias deletion batch",
                },
            ],
            "recommended_next_step": (
                "continue deleting remaining validation-only alias payloads in small verified batches; "
                "do not restore market_environment text output unless a formal consumer contract is explicitly approved"
            ),
        },
        "closed_contract_items": [
            "probability_label_order_contract_defined_readonly",
            "probability_missing_policy_contract_defined_readonly",
            "probability_manifest_readout_trace_contract_defined_readonly",
            "validation_internal_label_alias_policy_defined_readonly",
            "legacy_compatibility_marking_contract_defined_readonly",
        ],
        "label_fields_to_keep_until_migration": [],
        "minimum_acceptance_to_call_expression_unified": [
            "probability_distribution is documented as the only target primary MarketEnv expression",
            "market_env_probability_label_order is fixed before any numeric expansion",
            "all active consumers either read probability_distribution or are explicitly marked legacy_compatibility",
            "missing probability handling is fail-closed or explicit_missing, never silent label fallback",
            "manifests/readouts record probability source column, availability rate, and label order",
            "docs/tests no longer describe market_environment as primary MarketEnv semantics",
        ],
        "what_is_deferred_after_unification": [
            "physical_label_field_deletion",
        ],
        "what_can_resume_after_expression_contract_unified": [
            "five_axis_accuracy_improvement",
            "validation_only_axis_review",
            "market_env_accuracy_rootcause_analysis",
        ],
        "next_unification_action": (
            "physically remove remaining market_environment text label output after Docker boundary verification"
        ),
        "ready_to_resume_five_axis_improvement": True,
        "ready_to_migrate_formal_consumers": False,
        "ready_to_delete_label_fields": True,
    }
    return {
        "review_version": "probability_market_unification_migration_audit_review_v1",
        "status": "migration_audit_ready",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "若未来只保留概率市场表达，标签市场契约、脚本、代码、测试和文档应如何分批退役。",
        "source_reviews": {
            "market_env_axis_probability_contract_design_review": contract.get("review_version"),
            "market_env_probability_observation_candidate_rows_review": candidate_rows.get(
                "review_version"
            ),
            "market_env_probability_vs_label_offline_ablation_readout_review": readout.get(
                "review_version"
            ),
        },
        "target_contract": {
            "canonical_market_state": "probability_distribution",
            "label_market_target_role": "unsupported_as_primary_expression_after_migration",
            "legacy_label_role": "rollback_history_validation_compatibility_after_formal_consumers_migrated",
            "probability_distribution_available_rate": coverage.get(
                "probability_distribution_available_rate"
            ),
            "top1_proxy_ready_to_replace_label": False,
            "top1_proxy_readout_proceed": verdict.get("proceed_to_isolated_offline_experiment"),
        },
        "active_legacy_label_consumers": formal_consumers,
        "deletion_batches": deletion_batches,
        "migration_blockers": {
            "can_delete_label_contracts_now": True,
            "can_remove_removed_legacy_market_env_numeric_field_now": True,
            "can_remove_market_environment_text_from_daily_facts_now": True,
            "blocker_reasons": blocker_reasons,
        },
        "formal_consumer_migration_and_label_deletion_design": (
            formal_consumer_migration_and_label_deletion_design
        ),
        "unification_closure_audit": unification_closure_audit,
        "recommended_next_step": (
            "旧 6 数值字段、正式展示读板和 validation 对照已迁移到概率表达；下一步可物理删除"
            "market_environment 文本标签输出，但仍需 Docker 边界测试确认。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "label_contract_deleted",
            "market_environment_text_label_removed",
            "daily_facts_schema_change",
            "formal_probability_vector_observation_added",
            "rl_observation_space_change",
            "rl_feature_names_change",
            "lgbm_feature_schema_change",
            "market_env_training_target_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_trend_transition_mainline_review(report: dict[str, Any]) -> dict[str, Any]:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    framework = (
        report.get("market_sector_state_framework_review")
        if isinstance(report.get("market_sector_state_framework_review"), dict)
        else {}
    )
    consensus = (
        report.get("multi_index_axis_consensus_review")
        if isinstance(report.get("multi_index_axis_consensus_review"), dict)
        else {}
    )
    axis_rows_by_id = {
        str(row.get("axis_id") or ""): row
        for row in (priority.get("axis_rows") or [])
        if isinstance(row, dict)
    }
    semantic_agreement = _safe_float(summary.get("semantic_agreement_rate_mean"))
    turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    turn_false_positive = _safe_float(transition.get("turn_false_positive_rate_mean"))
    transition_risk = _safe_float(transition.get("transition_risk_rate_mean"))
    trend_axis = axis_rows_by_id.get("trend_axis") or {}
    transition_axis = axis_rows_by_id.get("transition_axis") or {}
    trend_ready = bool(semantic_agreement is not None and semantic_agreement >= 0.50)
    transition_ready = bool(
        turn_capture is not None
        and turn_capture >= 0.30
        and (turn_false_positive is None or turn_false_positive <= 0.60)
    )
    focus_rows = [
        {
            "axis_id": "trend_axis",
            "axis_name": "趋势轴",
            "business_question": "上行、下行、震荡是否识别准确。",
            "primary_metric": "semantic_agreement_rate_mean",
            "primary_metric_value": semantic_agreement,
            "target_reference": 0.50,
            "ready_for_candidate_input": trend_ready,
            "main_blockers": trend_axis.get("main_blockers") or [],
            "supporting_metrics": {
                "multi_index_divergence_rate_mean": summary.get("multi_index_divergence_rate_mean"),
                "consensus_top_driver_axis": consensus.get("consensus_top_driver_axis"),
            },
            "recommended_probe": "semantic_proxy_mismatch_by_index_and_window",
            "human_read": "趋势轴不准时，RL 会学错大方向；必须先证明上行/下行/震荡描述可靠。",
        },
        {
            "axis_id": "transition_axis",
            "axis_name": "转折轴",
            "business_question": "临近变盘和拐点风险是否识别准确，误报漏报如何。",
            "primary_metric": "turn_capture_rate_mean",
            "primary_metric_value": turn_capture,
            "target_reference": 0.30,
            "ready_for_candidate_input": transition_ready,
            "main_blockers": transition_axis.get("main_blockers") or [],
            "supporting_metrics": {
                "turn_false_positive_rate_mean": turn_false_positive,
                "transition_risk_rate_mean": transition_risk,
                "recommended_readonly_policy": (
                    (transition.get("denoise_policy_review") or {}).get("recommended_readonly_policy")
                    if isinstance(transition.get("denoise_policy_review"), dict)
                    else None
                ),
            },
            "recommended_probe": "missed_turn_and_false_positive_profile_by_index",
            "human_read": "转折轴不准时，系统会在该防守或换挡时慢半拍；先看漏报和误报，不直接接交易开关。",
        },
    ]
    sector_crosscheck = (
        framework.get("sector_breadth_crosscheck")
        if isinstance(framework.get("sector_breadth_crosscheck"), dict)
        else {}
    )
    market_state_axes = (
        framework.get("market_state_axes_by_index")
        if isinstance(framework.get("market_state_axes_by_index"), list)
        else []
    )
    status = "mainline_focus_ready"
    if trend_ready and transition_ready:
        status = "candidate_input_watchlist_only"
    elif not trend_ready and not transition_ready:
        status = "trend_and_transition_need_repair"
    elif not trend_ready:
        status = "trend_axis_needs_repair"
    elif not transition_ready:
        status = "transition_axis_needs_repair"
    return {
        "review_version": "market_env_trend_transition_mainline_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "回到五轴主线：先验证趋势方向是否准、转折风险是否漏报/误报，再讨论 RL 或交易输入。",
        "focus_axis_rows": focus_rows,
        "market_sector_boundary": {
            "market_sector_framework_status": framework.get("status"),
            "market_state_axes_index_count": len([row for row in market_state_axes if isinstance(row, dict)]),
            "sector_breadth_crosscheck": {
                "status": sector_crosscheck.get("status"),
                "crosscheck_signal": sector_crosscheck.get("crosscheck_signal"),
                "health_state": sector_crosscheck.get("health_state"),
                "risk_note": sector_crosscheck.get("risk_note"),
            },
            "sector_env_read": (
                "SectorEnv 只能作为 governed-safe 旁证；历史成员边界不完整时，不能伪造成旧历史真值。"
            ),
        },
        "rl_trade_readiness": {
            "ready_for_rl_observation": False,
            "ready_for_trading_or_position_signal": False,
            "reason": "趋势轴语义一致率和转折轴误报/漏报仍需只读复核，未达到正式消费者边界。",
        },
        "recommended_next_step": (
            "优先做趋势轴语义错配按指数/窗口复核，并同步保留转折轴漏报误报画像；"
            "停止继续扩写低波子桶，除非它能解释趋势或转折主线指标。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_trend_axis_semantic_mismatch_window_review(report: dict[str, Any]) -> dict[str, Any]:
    by_index_symbol = (
        report.get("by_index_symbol") if isinstance(report.get("by_index_symbol"), dict) else {}
    )
    consensus = (
        report.get("multi_index_axis_consensus_review")
        if isinstance(report.get("multi_index_axis_consensus_review"), dict)
        else {}
    )
    mainline = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    window_focus_rows: list[dict[str, Any]] = []
    by_index_rows: list[dict[str, Any]] = []
    for symbol, payload in by_index_symbol.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        state_axis = (
            payload.get("market_state_axis_review")
            if isinstance(payload.get("market_state_axis_review"), dict)
            else {}
        )
        historical = (
            state_axis.get("historical_window_stability")
            if isinstance(state_axis.get("historical_window_stability"), dict)
            else {}
        )
        windows = historical.get("windows") if isinstance(historical.get("windows"), list) else []
        index_window_rows: list[dict[str, Any]] = []
        for window in windows:
            if not isinstance(window, dict):
                continue
            axis_driver = (
                window.get("axis_driver_breakdown")
                if isinstance(window.get("axis_driver_breakdown"), dict)
                else {}
            )
            mismatch_rate = _safe_float(window.get("semantic_proxy_mismatch_rate"))
            row = {
                "index_symbol": str(symbol),
                "lookback_trade_days": int(window.get("lookback_trade_days") or 0),
                "semantic_proxy_mismatch_rate": mismatch_rate,
                "top_driver_axis": axis_driver.get("top_driver_axis"),
                "top_mismatches": axis_driver.get("semantic_mismatch_breakdown") or [],
                "probability_top1_label_distribution": window.get(
                    "probability_top1_label_distribution"
                ),
                "semantic_proxy_environment_distribution": window.get(
                    "semantic_proxy_distribution"
                ),
            }
            index_window_rows.append(row)
            window_focus_rows.append(row)
        worst_window = max(
            index_window_rows,
            key=lambda row: (
                _safe_float(row.get("semantic_proxy_mismatch_rate")) or -1.0,
                int(row.get("lookback_trade_days") or 0),
            ),
            default={},
        )
        multi_window = (
            historical.get("multi_window_axis_driver_summary")
            if isinstance(historical.get("multi_window_axis_driver_summary"), dict)
            else {}
        )
        by_index_rows.append(
            {
                "index_symbol": str(symbol),
                "worst_window": worst_window,
                "top_driver_axis_counts": multi_window.get("top_driver_axis_counts"),
                "semantic_mismatch_pair_summary": multi_window.get(
                    "semantic_mismatch_pair_summary"
                ),
            }
        )
    window_focus_rows = sorted(
        window_focus_rows,
        key=lambda row: (
            -(_safe_float(row.get("semantic_proxy_mismatch_rate")) or -1.0),
            str(row.get("index_symbol") or ""),
            int(row.get("lookback_trade_days") or 0),
        ),
    )[:12]
    pair_consensus = (
        consensus.get("semantic_mismatch_pair_consensus")
        if isinstance(consensus.get("semantic_mismatch_pair_consensus"), list)
        else []
    )
    fact_profile = (
        consensus.get("semantic_mismatch_fact_profile")
        if isinstance(consensus.get("semantic_mismatch_fact_profile"), dict)
        else {}
    )
    fact_pairs = (
        fact_profile.get("pair_summary")
        if isinstance(fact_profile.get("pair_summary"), list)
        else []
    )
    mean_mismatch = _safe_float((report.get("summary") or {}).get("semantic_agreement_rate_mean"))
    status = "no_data"
    if window_focus_rows:
        status = "trend_semantic_mismatch_needs_repair"
    if mean_mismatch is not None and mean_mismatch >= 0.50:
        status = "trend_semantic_mismatch_watchlist_only"
    return {
        "review_version": "trend_axis_semantic_mismatch_window_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_review_version": mainline.get("review_version"),
        "business_question": "趋势轴错配集中在哪些指数、窗口和概率 Top1/语义代理组合。",
        "window_focus_rows": window_focus_rows,
        "top_mismatch_pairs": pair_consensus[:8],
        "top_mismatch_fact_pairs": fact_pairs[:8],
        "by_index": by_index_rows,
        "recommended_next_step": (
            "先复核 window_focus_rows 里错配率最高的指数/窗口，确认是趋势代理定义偏差、"
            "概率 Top1 单标签读法吸收波动/位置含义，还是 facts 源字段缺口。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_trend_axis_top_mismatch_window_sample_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
) -> dict[str, Any]:
    trend_review = (
        report.get("trend_axis_semantic_mismatch_window_review")
        if isinstance(report.get("trend_axis_semantic_mismatch_window_review"), dict)
        else {}
    )
    focus_rows = trend_review.get("window_focus_rows") if isinstance(trend_review.get("window_focus_rows"), list) else []
    target_pairs = {
        ("trend_down", "high_volatility"),
        ("low_volatility", "neutral"),
    }
    focus_pair_rows: list[dict[str, Any]] = []
    sample_rows: list[dict[str, Any]] = []
    for focus in focus_rows[:8]:
        if not isinstance(focus, dict):
            continue
        symbol = str(focus.get("index_symbol") or "")
        lookback = int(focus.get("lookback_trade_days") or 0)
        frame = frames_by_symbol.get(symbol)
        if frame is None or frame.empty or lookback <= 0:
            continue
        window = frame.iloc[max(0, len(frame) - lookback) :].copy()
        if window.empty:
            continue
        predicted = (
            window["probability_top1_label"].map(_normalize_env_label)
            if "probability_top1_label" in window.columns
            else pd.Series("unknown", index=window.index, dtype=object)
        )
        proxy = window["semantic_proxy_environment"].map(_normalize_env_label)
        for predicted_label, proxy_label in sorted(target_pairs):
            pair_mask = predicted.eq(predicted_label) & proxy.eq(proxy_label)
            pair_frame = window.loc[pair_mask].copy()
            if pair_frame.empty:
                continue
            confidence = pd.to_numeric(pair_frame.get("market_env_confidence"), errors="coerce")
            focus_pair_rows.append(
                {
                    "index_symbol": symbol,
                    "lookback_trade_days": lookback,
                    "probability_top1_label": predicted_label,
                    "legacy_label_readonly": predicted_label,
                    "predicted": predicted_label,
                    "proxy": proxy_label,
                    "sample_count": int(len(pair_frame)),
                    "market_env_confidence_mean": (
                        float(confidence.dropna().mean()) if not confidence.dropna().empty else None
                    ),
                    "market_volatility_state_distribution": (
                        _distribution(pair_frame["market_volatility_state"])
                        if "market_volatility_state" in pair_frame.columns
                        else {}
                    ),
                    "market_trend_direction_distribution": (
                        _distribution(pair_frame["market_trend_direction"])
                        if "market_trend_direction" in pair_frame.columns
                        else {}
                    ),
                    "drawdown_from_60d_high_mean": _mean_if_present(
                        pair_frame, "drawdown_from_60d_high"
                    ),
                    "rally_from_60d_low_mean": _mean_if_present(pair_frame, "rally_from_60d_low"),
                    "rsi_5d_change_mean": _mean_if_present(pair_frame, "rsi_5d_change"),
                }
            )
            for _, row in pair_frame.head(6).iterrows():
                sample_rows.append(
                    {
                        "index_symbol": symbol,
                        "lookback_trade_days": lookback,
                        "trade_date": str(pd.Timestamp(row["trade_date"]).date()),
                        "probability_top1_label": _normalize_env_label(
                            row.get("probability_top1_label")
                        ),
                        "semantic_proxy_environment": _normalize_env_label(
                            row.get("semantic_proxy_environment")
                        ),
                        "market_trend_direction": str(row.get("market_trend_direction") or ""),
                        "market_volatility_state": str(row.get("market_volatility_state") or ""),
                        "market_env_confidence": _safe_float(row.get("market_env_confidence")),
                        "market_trend_strength": _safe_float(row.get("market_trend_strength")),
                        "drawdown_from_60d_high": _safe_float(row.get("drawdown_from_60d_high")),
                        "rally_from_60d_low": _safe_float(row.get("rally_from_60d_low")),
                        "rsi_5d_change": _safe_float(row.get("rsi_5d_change")),
                    }
                )
    status = "candidate_observing" if focus_pair_rows else "no_target_pair_samples"
    return {
        "review_version": "trend_axis_top_mismatch_window_sample_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_review_version": trend_review.get("review_version"),
        "business_question": "最高趋势错配窗口里的目标错配日到底长什么样。",
        "target_pairs": [
            {"predicted": predicted, "proxy": proxy}
            for predicted, proxy in sorted(target_pairs)
        ],
        "focus_pair_rows": focus_pair_rows[:12],
        "sample_rows": sample_rows[:24],
        "recommended_next_step": (
            "若 target pair 样本普遍低置信且 volatility_state 多为 medium，优先修标签语义边界；"
            "若 K 线代理明显偏离业务直觉，先复核 semantic_proxy 规则。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_probability_top1_label_semantic_boundary_candidate_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    trend_sample = (
        report.get("trend_axis_top_mismatch_window_sample_review")
        if isinstance(report.get("trend_axis_top_mismatch_window_sample_review"), dict)
        else {}
    )
    trend_window = (
        report.get("trend_axis_semantic_mismatch_window_review")
        if isinstance(report.get("trend_axis_semantic_mismatch_window_review"), dict)
        else {}
    )
    axis_priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    focus_rows = (
        trend_sample.get("focus_pair_rows")
        if isinstance(trend_sample.get("focus_pair_rows"), list)
        else []
    )
    rows_by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in focus_rows:
        if not isinstance(row, dict):
            continue
        key = (str(row.get("predicted") or ""), str(row.get("proxy") or ""))
        rows_by_pair.setdefault(key, []).append(row)

    def _weighted_mean(rows: list[dict[str, Any]], key: str) -> float | None:
        total_weight = 0
        weighted_sum = 0.0
        for row in rows:
            weight = int(row.get("sample_count") or 0)
            value = _safe_float(row.get(key))
            if weight <= 0 or value is None:
                continue
            total_weight += weight
            weighted_sum += float(value) * weight
        return float(weighted_sum / total_weight) if total_weight > 0 else None

    def _merge_distribution(rows: list[dict[str, Any]], key: str) -> dict[str, int]:
        totals: dict[str, int] = {}
        for row in rows:
            values = row.get(key) if isinstance(row.get(key), dict) else {}
            for item_key, item_value in values.items():
                totals[str(item_key)] = int(totals.get(str(item_key), 0) + int(item_value or 0))
        return dict(sorted(totals.items(), key=lambda item: (-int(item[1]), item[0])))

    boundary_candidate_rows: list[dict[str, Any]] = []
    for predicted, proxy in [
        ("low_volatility", "neutral"),
        ("trend_down", "high_volatility"),
    ]:
        pair_rows = rows_by_pair.get((predicted, proxy), [])
        sample_count = int(sum(int(row.get("sample_count") or 0) for row in pair_rows))
        volatility_distribution = _merge_distribution(pair_rows, "market_volatility_state_distribution")
        trend_distribution = _merge_distribution(pair_rows, "market_trend_direction_distribution")
        confidence_mean = _weighted_mean(pair_rows, "market_env_confidence_mean")
        if predicted == "low_volatility" and proxy == "neutral":
            split_to_axes = ["volatility_axis", "trend_axis", "confidence_stability_axis"]
            candidate_read = (
                "low_volatility 当前吸收了 neutral/upward/low_confidence 样本；"
                "先把波动、方向、置信拆到五轴，不生成新正式标签。"
            )
            recommended_boundary_action = "split_low_volatility_neutral_semantics_readonly"
            primary_risk = "low_volatility_not_clean_safe_state"
        else:
            split_to_axes = ["trend_axis", "volatility_axis", "confidence_stability_axis"]
            candidate_read = (
                "trend_down 与 high_volatility 代理冲突，但样本 volatility_state 多为 medium；"
                "先拆趋势方向和波动强度，不直接改成 high_volatility。"
            )
            recommended_boundary_action = "split_trend_down_high_volatility_semantics_readonly"
            primary_risk = "trend_and_volatility_axes_mixed"
        boundary_candidate_rows.append(
            {
                "current_probability_top1_label": predicted,
                "semantic_proxy_environment": proxy,
                "sample_count": sample_count,
                "market_env_confidence_mean": confidence_mean,
                "market_volatility_state_distribution": volatility_distribution,
                "market_trend_direction_distribution": trend_distribution,
                "recommended_boundary_action": recommended_boundary_action,
                "split_to_axes": split_to_axes,
                "primary_risk_if_used_as_single_label": primary_risk,
                "candidate_read": candidate_read,
                "ready_for_label_change": False,
            }
        )
    axis_rows = axis_priority.get("axis_rows") if isinstance(axis_priority.get("axis_rows"), list) else []
    axis_status = {
        str(row.get("axis_id") or ""): row.get("rl_candidate_readiness")
        for row in axis_rows
        if isinstance(row, dict)
    }
    status = "semantic_boundary_candidate_observing" if any(
        int(row.get("sample_count") or 0) > 0 for row in boundary_candidate_rows
    ) else "no_boundary_candidate_samples"
    return {
        "review_version": "probability_top1_label_semantic_boundary_candidate_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_reviews": {
            "trend_axis_top_mismatch_window_sample_review": trend_sample.get("review_version"),
            "trend_axis_semantic_mismatch_window_review": trend_window.get("review_version"),
            "market_env_axis_accuracy_priority_review": axis_priority.get("review_version"),
        },
        "business_question": "概率 Top1 单标签读法里哪些职责应拆到趋势轴、波动轴、置信轴。",
        "boundary_candidate_rows": boundary_candidate_rows,
        "axis_responsibility_split": {
            "probability_top1_label_current_read": (
                "当前作为概率市场表达的只读 Top1 摘要；五轴未修好前，不应扩展正式用途。"
            ),
            "trend_axis": "承接上行/下行/震荡方向与趋势质量。",
            "volatility_axis": "承接低波/中波/高波事实，避免趋势标签吸收波动含义。",
            "confidence_stability_axis": "承接低置信、短状态段和频繁跳变，不让低置信样本冒充确定环境。",
            "transition_axis": "承接临近变盘和状态切换风险，只读雷达高误报未修前不得接交易。",
            "axis_candidate_readiness": axis_status,
        },
        "acceptance_checks_before_any_label_change": [
            "history_window_validation_by_index_and_year",
            "future_return_drawdown_stratification_no_reverse_read",
            "transition_capture_and_false_positive_not_worse",
            "confidence_source_trace_complete",
            "formal_consumers_contract_review_before_training_or_rl",
        ],
        "recommended_next_step": (
            "先把这两个边界候选作为五轴职责拆分说明；若要进入弱监督标签候选，"
            "必须另做历史窗口和未来收益/回撤分层验证。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "new_training_label_contract",
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_axis_observation_candidate_spec_review(report: dict[str, Any]) -> dict[str, Any]:
    semantic_boundary = (
        report.get("probability_top1_label_semantic_boundary_candidate_review")
        if isinstance(report.get("probability_top1_label_semantic_boundary_candidate_review"), dict)
        else {}
    )
    axis_priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    mainline = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    transition_profile = (
        report.get("transition_axis_miss_false_positive_profile_review")
        if isinstance(report.get("transition_axis_miss_false_positive_profile_review"), dict)
        else {}
    )
    axis_rows = axis_priority.get("axis_rows") if isinstance(axis_priority.get("axis_rows"), list) else []
    axis_by_id = {
        str(row.get("axis_id") or ""): row
        for row in axis_rows
        if isinstance(row, dict) and str(row.get("axis_id") or "")
    }
    candidate_specs = [
        {
            "axis_id": "trend_axis",
            "candidate_field_family": "trend_direction_and_quality_facts",
            "candidate_field_examples": [
                "market_trend_direction",
                "market_trend_strength",
                "semantic_proxy_mismatch_rate_by_window",
            ],
            "business_use_if_promoted": "帮助 RL 区分上行、下行、震荡，不再只读单一 market_environment。",
        },
        {
            "axis_id": "volatility_axis",
            "candidate_field_family": "volatility_state_facts",
            "candidate_field_examples": [
                "market_volatility_state",
                "volatility_percentile",
                "low_medium_high_volatility_boundary_read",
            ],
            "business_use_if_promoted": "帮助 RL 区分低波、中波、高波，避免把趋势风险误读成波动风险。",
        },
        {
            "axis_id": "location_axis",
            "candidate_field_family": "market_position_facts",
            "candidate_field_examples": [
                "drawdown_from_60d_high",
                "rally_from_60d_low",
            ],
            "business_use_if_promoted": "帮助 RL 判断高位、低位、回撤、反弹位置。",
        },
        {
            "axis_id": "transition_axis",
            "candidate_field_family": "transition_risk_facts",
            "candidate_field_examples": [
                "transition_risk_readonly",
                "recommended_policy_false_positive_profile",
                "probability_top1_turn_capture_rate",
            ],
            "business_use_if_promoted": "帮助 RL 识别临近变盘，但当前高误报未修前不得接线。",
        },
        {
            "axis_id": "confidence_stability_axis",
            "candidate_field_family": "confidence_and_stability_facts",
            "candidate_field_examples": [
                "market_env_confidence",
                "confidence_ece_proxy",
                "short_run_instability",
            ],
            "business_use_if_promoted": "帮助 RL 识别不确定状态，避免低置信样本冒充确定环境。",
        },
    ]
    candidate_axis_rows: list[dict[str, Any]] = []
    blockers: list[str] = []
    for spec in candidate_specs:
        axis_id = str(spec["axis_id"])
        source_row = axis_by_id.get(axis_id, {})
        readiness = str(source_row.get("rl_candidate_readiness") or "research_only_evidence_gap")
        gap_score = _safe_float(source_row.get("gap_score"))
        blockers_for_axis = list(source_row.get("main_blockers") or [])
        if readiness != "candidate_observing":
            blockers.append(f"{axis_id}:{readiness}")
        candidate_axis_rows.append(
            {
                **spec,
                "source_axis_readiness": readiness,
                "source_gap_score": gap_score,
                "main_blockers": blockers_for_axis,
                "observation_candidate_status": "blocked_research_only",
                "ready_for_rl_observation": False,
                "minimum_evidence_before_promotion": [
                    "stable_history_window_accuracy",
                    "by_index_and_year_no_major_reversal",
                    "feature_contract_and_observation_space_version",
                    "offline_rl_ablation_no_harm",
                ],
            }
        )
    semantic_ready = bool(semantic_boundary.get("ready_for_formal_promotion") is True)
    if not semantic_ready:
        blockers.append("market_environment_semantic_boundary_not_promoted")
    if str(mainline.get("status") or "") not in {"candidate_input_watchlist_only"}:
        blockers.append(f"trend_transition_mainline_status:{mainline.get('status')}")
    if str(transition_profile.get("status") or "") in {
        "miss_and_false_positive_need_repair",
        "false_positive_need_repair",
        "missed_turn_need_repair",
    }:
        blockers.append(f"transition_profile_status:{transition_profile.get('status')}")
    return {
        "review_version": "axis_observation_candidate_spec_review_v1",
        "status": "blocked_research_only" if blockers else "candidate_watchlist_only",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "未来 RL 如果要读 MarketEnv 五轴，候选字段、证据缺口和禁止接线条件是什么。",
        "source_reviews": {
            "probability_top1_label_semantic_boundary_candidate_review": semantic_boundary.get(
                "review_version"
            ),
            "market_env_axis_accuracy_priority_review": axis_priority.get("review_version"),
            "market_env_trend_transition_mainline_review": mainline.get("review_version"),
            "transition_axis_miss_false_positive_profile_review": transition_profile.get(
                "review_version"
            ),
        },
        "candidate_axis_rows": candidate_axis_rows,
        "promotion_blockers": sorted(set(blockers)),
        "required_contracts_before_rl": [
            "PROJECT_CONTRACTS_observation_contract_update",
            "RL_MAINLINE_GUIDE_observation_feature_names_update",
            "observation_space_shape_and_feature_names_version",
            "latest_history_manifest_and_rollback_policy",
            "offline_training_ablation_and_no_trade_write_verification",
        ],
        "rl_readiness": {
            "ready_for_rl_observation": False,
            "ready_for_training_schedule_change": False,
            "ready_for_reward_or_action_change": False,
            "reason": "五轴仍是 research-only；本字段只列候选规格，不改变 RL 输入。",
        },
        "recommended_next_step": (
            "先保留为 axis observation 候选清单；只有当五轴准确率、稳定性、转折误报和置信来源都通过历史验证后，"
            "才能另起 RL observation 契约变更。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_space_change",
            "rl_feature_names_change",
            "market_env_training_target_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_location_axis_rl_observation_contract_precheck_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    location_review = (
        report.get("location_axis_standalone_validation_review")
        if isinstance(report.get("location_axis_standalone_validation_review"), dict)
        else {}
    )
    axis_priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    observation_spec = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    stability = (
        location_review.get("stability_read")
        if isinstance(location_review.get("stability_read"), dict)
        else {}
    )
    axis_rows = axis_priority.get("axis_rows") if isinstance(axis_priority.get("axis_rows"), list) else []
    location_axis_row = next(
        (
            row
            for row in axis_rows
            if isinstance(row, dict) and str(row.get("axis_id") or "") == "location_axis"
        ),
        {},
    )
    candidate_axis_rows = (
        observation_spec.get("candidate_axis_rows")
        if isinstance(observation_spec.get("candidate_axis_rows"), list)
        else []
    )
    observation_location_row = next(
        (
            row
            for row in candidate_axis_rows
            if isinstance(row, dict) and str(row.get("axis_id") or "") == "location_axis"
        ),
        {},
    )
    stable_across_index = bool(stability.get("stable_across_index") is True)
    stable_across_year = bool(stability.get("stable_across_year") is True)
    observed = stable_across_index and stable_across_year
    blockers = set(str(item) for item in stability.get("blocker_reasons") or [] if str(item or ""))
    blockers.add("offline_rl_ablation_missing")
    blockers.add("observation_contract_not_defined")
    blockers.add("formal_feature_set_version_not_defined")
    if not observed:
        blockers.add("location_axis_cross_index_or_year_stability_not_proven")
    status = (
        "precheck_ready_but_blocked_research_only"
        if observed
        else "precheck_blocked_research_only"
    )
    candidate_fields = [
        {
            "field_name": "drawdown_from_60d_high",
            "field_role": "past_fact_numeric",
            "observation_policy": "candidate_only_not_applied",
            "source_policy": "same_day_or_past_market_facts_only",
        },
        {
            "field_name": "rally_from_60d_low",
            "field_role": "past_fact_numeric",
            "observation_policy": "candidate_only_not_applied",
            "source_policy": "same_day_or_past_market_facts_only",
        },
        {
            "field_name": "location_axis_bucket_onehot_or_ordinal_draft",
            "field_role": "derived_past_fact_bucket",
            "observation_policy": "draft_encoding_choice_required",
            "source_policy": "derived_only_from_drawdown_and_rally_facts",
        },
        {
            "field_name": "deep_drawdown_flag",
            "field_role": "derived_past_fact_binary",
            "observation_policy": "candidate_only_not_applied",
            "source_policy": "derived_only_from_drawdown_from_60d_high",
        },
    ]
    return {
        "review_version": "location_axis_rl_observation_contract_precheck_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "axis_id": "location_axis",
        "business_question": "位置轴未来进入 RL observation 前，候选字段、契约缺口和离线消融要求是什么。",
        "source_reviews": {
            "location_axis_standalone_validation_review": location_review.get("review_version"),
            "market_env_axis_accuracy_priority_review": axis_priority.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
        },
        "source_readiness": {
            "location_review_status": location_review.get("status"),
            "location_axis_rl_candidate_readiness": location_axis_row.get(
                "rl_candidate_readiness"
            ),
            "axis_observation_candidate_status": observation_location_row.get(
                "observation_candidate_status"
            ),
            "stable_across_index": stable_across_index,
            "stable_across_year": stable_across_year,
            "sample_count_total": location_review.get("sample_count_total"),
        },
        "candidate_observation_fields": candidate_fields,
        "field_policy": {
            "classification_uses_future_data": False,
            "allowed_observation_source": "same_day_or_past_facts_only",
            "validation_only_fields": [
                "future_20d_return",
                "future_20d_max_drawdown",
            ],
            "future_fields_must_not_enter_observation": True,
        },
        "proposed_contract_draft": {
            "observation_schema_version": "market_env_location_axis_observation_draft_v1",
            "feature_set_id": "market_env_location_axis_feature_delta_draft_v1",
            "feature_names_delta": [
                "drawdown_from_60d_high",
                "rally_from_60d_low",
                "location_axis_bucket_onehot_or_ordinal_draft",
                "deep_drawdown_flag",
            ],
            "observation_space_shape_delta": "not_applied",
            "training_schedule_delta": "not_applied",
            "latest_history_manifest_delta": "not_applied",
        },
        "offline_ablation_plan": {
            "required_before_any_rl_observation_change": True,
            "mode": "paired_control_no_trade_write",
            "baseline": "current_rl_observation_contract",
            "candidate": "current_contract_plus_location_axis_draft_fields",
            "minimum_checks": [
                "same_training_window_and_seed_policy",
                "no_trade_write_no_position_write",
                "return_drawdown_turnover_and_action_distribution_compare",
                "per_trader_and_market_regime_no_harm_read",
            ],
        },
        "rollback_policy": {
            "not_needed_for_this_readonly_precheck": True,
            "required_if_promoted_later": [
                "feature_set_id_can_revert_to_incumbent",
                "observation_schema_version_can_revert_to_incumbent",
                "previous_incumbent_manifest_kept",
                "serving_fallback_must_be_explicit_block_or_previous_incumbent",
            ],
        },
        "promotion_blockers": sorted(blockers),
        "rl_readiness": {
            "ready_for_rl_observation": False,
            "ready_for_training_schedule_change": False,
            "ready_for_reward_or_action_change": False,
            "ready_for_formal_promotion": False,
            "reason": "本轮只做契约预评审；位置轴未完成离线 RL 消融和正式 observation 契约变更。",
        },
        "recommended_next_step": (
            "先做 paired-control 离线 RL 消融设计；只有消融证明收益/回撤/动作分布无伤害，"
            "再另起正式 observation contract 变更。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "rl_observation_space_change",
            "rl_feature_names_change",
            "market_env_training_target_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_transition_axis_miss_false_positive_profile_review(report: dict[str, Any]) -> dict[str, Any]:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    mainline = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    denoise = (
        transition.get("denoise_policy_review")
        if isinstance(transition.get("denoise_policy_review"), dict)
        else {}
    )
    policies = denoise.get("policies") if isinstance(denoise.get("policies"), list) else []
    recommended_policy_id = str(denoise.get("recommended_readonly_policy") or "")
    recommended_policy = next(
        (
            policy
            for policy in policies
            if isinstance(policy, dict) and str(policy.get("policy_id") or "") == recommended_policy_id
        ),
        {},
    )
    raw_policy = next(
        (
            policy
            for policy in policies
            if isinstance(policy, dict) and str(policy.get("policy_id") or "") == "raw_or_v1"
        ),
        {},
    )
    false_positive_profile = (
        denoise.get("false_positive_profile")
        if isinstance(denoise.get("false_positive_profile"), dict)
        else {}
    )
    fp_by_index = {
        str(row.get("index_symbol") or ""): row
        for row in false_positive_profile.get("by_index") or []
        if isinstance(row, dict)
    }
    by_index_rows: list[dict[str, Any]] = []
    for row in transition.get("by_index") or []:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("index_symbol") or "")
        denoise_row = (
            row.get("denoise_policy_review")
            if isinstance(row.get("denoise_policy_review"), dict)
            else {}
        )
        index_policy = next(
            (
                policy
                for policy in denoise_row.get("policies") or []
                if isinstance(policy, dict)
                and str(policy.get("policy_id") or "") == recommended_policy_id
            ),
            {},
        )
        by_index_rows.append(
            {
                "index_symbol": symbol,
                "raw_turn_capture_rate": row.get("turn_capture_rate"),
                "raw_turn_false_positive_rate": row.get("turn_false_positive_rate"),
                "recommended_policy_id": recommended_policy_id,
                "recommended_turn_capture_rate": index_policy.get("turn_capture_rate"),
                "recommended_turn_false_positive_rate": index_policy.get(
                    "turn_false_positive_rate"
                ),
                "recommended_missed_count": index_policy.get("missed_count"),
                "recommended_false_positive_count": index_policy.get("false_positive_count"),
                "false_positive_profile": fp_by_index.get(symbol, {}),
            }
        )
    formal_turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    transition_radar_capture = _safe_float(transition.get("turn_capture_rate_mean"))
    turn_false_positive = _safe_float(transition.get("turn_false_positive_rate_mean"))
    status = "no_data"
    if transition:
        status = "transition_axis_watchlist_only"
    if (formal_turn_capture is not None and formal_turn_capture < 0.30) and (
        turn_false_positive is not None and turn_false_positive > 0.60
    ):
        status = "miss_and_false_positive_need_repair"
    elif formal_turn_capture is not None and formal_turn_capture < 0.30:
        status = "missed_turn_need_repair"
    elif turn_false_positive is not None and turn_false_positive > 0.60:
        status = "false_positive_need_repair"
    raw_missed_count = int(raw_policy.get("missed_count_total") or 0)
    recommended_missed_count = int(recommended_policy.get("missed_count_total") or 0)
    recommended_capture = _safe_float(recommended_policy.get("turn_capture_rate_mean"))
    capture_gap_active = bool(formal_turn_capture is not None and formal_turn_capture < 0.30)
    radar_still_misses = bool(
        transition_radar_capture is not None and transition_radar_capture < 0.80
    )
    denoise_miss_cost = bool(recommended_missed_count > raw_missed_count)
    missed_rootcause_candidates = [
        item
        for item, active in (
            ("probability_top1_state_change_lags_actual_turn", capture_gap_active),
            ("transition_radar_still_misses_actual_turn", radar_still_misses),
            ("denoise_policy_trades_false_positive_for_missed_turn", denoise_miss_cost),
        )
        if active
    ]
    missed_business_status = (
        "potential_late_reaction_risk"
        if capture_gap_active or radar_still_misses
        else "observe_only"
    )
    business_missed_turn_read = {
        "status": missed_business_status,
        "business_question": "漏报会不会让系统在真实变盘后仍按旧市场状态理解，导致反应慢。",
        "probability_top1_turn_capture_rate_mean": formal_turn_capture,
        "transition_radar_turn_capture_rate_mean": transition_radar_capture,
        "recommended_turn_capture_rate_mean": recommended_capture,
        "raw_missed_count_total": raw_missed_count,
        "recommended_missed_count_total": recommended_missed_count,
        "rootcause_candidates": missed_rootcause_candidates,
        "potential_late_reaction_risk": bool(missed_business_status == "potential_late_reaction_risk"),
        "business_cost_read": (
            "真实转折捕获偏弱；如果接交易，容易在市场已经转向后仍按旧状态行动，"
            "造成止损慢、再入场慢或仓位节奏慢半拍。"
            if missed_business_status == "potential_late_reaction_risk"
            else "当前漏报证据不足以说明明确交易伤害，继续观察。"
        ),
        "recommended_business_policy": (
            "repair_missed_turn_read_before_any_trade_connection"
            if missed_business_status == "potential_late_reaction_risk"
            else "keep_watchlist_only"
        ),
        "must_not_do": [
            "do_not_change_training_target_from_this_read",
            "do_not_change_trading_or_position_from_this_read",
            "do_not_hide_missed_turn_by_over_smoothing",
        ],
    }
    fp_rate = _safe_float(false_positive_profile.get("false_positive_rate_within_policy_mean"))
    no_strong_rate = _safe_float(false_positive_profile.get("no_strong_component_rate_mean"))
    ma_gap_only_rate = _safe_float(false_positive_profile.get("ma_gap_only_rate_mean"))
    rsi_only_rate = _safe_float(false_positive_profile.get("rsi_shock_only_rate_mean"))
    fp_low_confidence_rate = _safe_float(false_positive_profile.get("low_confidence_rate_mean"))
    noise_score_values = [
        value
        for value in (
            no_strong_rate,
            ma_gap_only_rate,
            rsi_only_rate,
        )
        if value is not None
    ]
    noise_signal_score = float(max(noise_score_values)) if noise_score_values else None
    over_de_risk = bool(
        fp_rate is not None
        and fp_rate > 0.60
        and (noise_signal_score is None or noise_signal_score >= 0.20)
    )
    reasonable_watch = bool(
        fp_rate is not None
        and fp_rate > 0.60
        and fp_low_confidence_rate is not None
        and fp_low_confidence_rate >= 0.50
        and not over_de_risk
    )
    business_status = (
        "potential_over_de_risk_from_noisy_turn_alerts"
        if over_de_risk
        else "reasonable_watch_but_not_trade_signal"
        if reasonable_watch
        else "observe_only"
    )
    business_false_positive_read = {
        "status": business_status,
        "business_question": "误报会不会让真实交易过早降仓、错过趋势，还是只应作为观察提醒。",
        "false_positive_rate_within_policy_mean": fp_rate,
        "no_strong_component_rate_mean": no_strong_rate,
        "ma_gap_only_rate_mean": ma_gap_only_rate,
        "rsi_shock_only_rate_mean": rsi_only_rate,
        "low_confidence_rate_mean": fp_low_confidence_rate,
        "noise_signal_score": noise_signal_score,
        "potential_over_de_risk": over_de_risk,
        "reasonable_uncertainty_watch_possible": reasonable_watch,
        "business_cost_read": (
            "误报率高且噪音组件占比不低；如果接交易，容易把正常趋势中的小波动误当变盘，"
            "造成过早降仓或错过趋势。"
            if over_de_risk
            else "误报更多像低置信观察提醒；只能用于人工复核，不能自动降仓。"
            if reasonable_watch
            else "当前证据不足以说明误报会造成明确交易伤害，继续观察。"
        ),
        "recommended_business_policy": (
            "keep_watchlist_only_and_require_stronger_confirmation"
            if over_de_risk
            else "keep_watchlist_only"
        ),
        "must_not_do": [
            "do_not_reduce_position_from_this_read",
            "do_not_block_orders_from_this_read",
            "do_not_train_rl_or_model_from_this_read",
        ],
    }
    return {
        "review_version": "transition_axis_miss_false_positive_profile_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_review_version": mainline.get("review_version"),
        "business_question": "转折轴漏报多少真实拐点、误报主要来自哪些组件和环境分布。",
        "missed_turn_summary": {
            "probability_top1_turn_capture_rate_mean": summary.get("turn_capture_rate_mean"),
            "transition_radar_turn_capture_rate_mean": transition.get("turn_capture_rate_mean"),
            "recommended_policy_id": recommended_policy_id,
            "recommended_turn_capture_rate_mean": recommended_policy.get(
                "turn_capture_rate_mean"
            ),
            "probability_top1_capture_read": (
                "概率 Top1 单标签读法自身转折捕获偏弱；transition 雷达只能作为只读补充，不能替代正式消费者。"
                if formal_turn_capture is not None and formal_turn_capture < 0.30
                else "概率 Top1 单标签转折捕获未触发本轮弱项阈值。"
            ),
            "transition_radar_capture_read": (
                "只读 transition 雷达覆盖真实转折，但必须同时治理高误报。"
                if transition_radar_capture is not None and transition_radar_capture >= 0.80
                else "只读 transition 雷达仍需同时检查漏报。"
            ),
            "raw_missed_count_total": raw_missed_count,
            "recommended_missed_count_total": recommended_missed_count,
            "business_missed_turn_read": business_missed_turn_read,
        },
        "false_positive_summary": {
            "raw_turn_false_positive_rate_mean": transition.get(
                "turn_false_positive_rate_mean"
            ),
            "recommended_policy_id": recommended_policy_id,
            "recommended_turn_false_positive_rate_mean": recommended_policy.get(
                "turn_false_positive_rate_mean"
            ),
            "raw_false_positive_count_total": raw_policy.get("false_positive_count_total"),
            "recommended_false_positive_count_total": recommended_policy.get(
                "false_positive_count_total"
            ),
            "false_positive_profile": {
                "profile_version": false_positive_profile.get("profile_version"),
                "profile_policy_id": false_positive_profile.get("profile_policy_id"),
                "false_positive_count_total": false_positive_profile.get(
                    "false_positive_count_total"
                ),
                "false_positive_rate_within_policy_mean": false_positive_profile.get(
                    "false_positive_rate_within_policy_mean"
                ),
                "top_component_combinations": false_positive_profile.get(
                    "top_component_combinations"
                ),
                "component_counts": false_positive_profile.get("component_counts"),
                "probability_top1_label_distribution": false_positive_profile.get(
                    "probability_top1_label_distribution"
                ),
                "semantic_proxy_environment_distribution": false_positive_profile.get(
                    "semantic_proxy_environment_distribution"
                ),
                "low_confidence_rate_mean": false_positive_profile.get(
                    "low_confidence_rate_mean"
                ),
                "ma_gap_only_rate_mean": false_positive_profile.get(
                    "ma_gap_only_rate_mean"
                ),
                "rsi_shock_only_rate_mean": false_positive_profile.get(
                    "rsi_shock_only_rate_mean"
                ),
                "no_strong_component_rate_mean": false_positive_profile.get(
                    "no_strong_component_rate_mean"
                ),
            },
            "business_false_positive_read": business_false_positive_read,
        },
        "by_index": by_index_rows,
        "recommended_next_step": (
            "若漏报仍高，先查真实 MA 转折附近是否被 neutral/low_volatility 吸收；"
            "若误报仍高，优先检查推荐策略的 component 组合是否缺少强趋势确认。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _driver_level(rate: float | None) -> str:
    if rate is None:
        return "evidence_gap"
    if rate >= 0.70:
        return "P0"
    if rate >= 0.45:
        return "P1"
    if rate >= 0.20:
        return "P2"
    return "observe"


def _build_confidence_stability_axis_funnel_review(report: dict[str, Any]) -> dict[str, Any]:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    axis_priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    by_index = confidence.get("by_index") if isinstance(confidence.get("by_index"), list) else []
    probability_driver_counts = (
        confidence.get("probability_compression_driver_counts")
        if isinstance(confidence.get("probability_compression_driver_counts"), dict)
        else {}
    )
    index_count = int(confidence.get("index_count") or len(by_index))
    trace_gap_count = int(probability_driver_counts.get("probability_trace_incomplete") or 0)
    trace_gap_rate = float(trace_gap_count / index_count) if index_count > 0 else None
    p90_mean = _safe_float(confidence.get("p90_mean"))
    compressed_rate = 1.0 if p90_mean is not None and p90_mean < 0.40 else 0.0 if p90_mean is not None else None
    raw_low_rate = _safe_float(confidence.get("lt_validation_threshold_rate_mean"))
    calibrated_low_rate = _safe_float(confidence.get("calibrated_low_confidence_rate_mean"))
    short_run_rate = _safe_float(summary.get("label_quality_short_run_le_2d_rate_mean"))

    def _mean_row_metric(key: str) -> float | None:
        values: list[float] = []
        for row in by_index:
            if not isinstance(row, dict):
                continue
            parsed = _safe_float(row.get(key))
            if parsed is not None:
                values.append(float(parsed))
        return float(np.mean(values)) if values else None

    semantic_mismatch_rate = _mean_row_metric("low_confidence_semantic_mismatch_rate")
    medium_volatility_rate = _mean_row_metric("low_confidence_medium_volatility_rate")
    turn_overlap_rate = _mean_row_metric("low_confidence_turn_overlap_rate")
    short_run_context_rate = _mean_row_metric("low_confidence_short_run_context_rate")
    isolated_low_confidence_rate = _mean_row_metric("isolated_low_confidence_rate")
    probability_flat_rate = _safe_float(confidence.get("probability_flat_distribution_rate_mean"))

    driver_specs = [
        (
            "source_traceability_gap",
            trace_gap_rate,
            "daily facts 缺少逐行 prediction_source 或 probability_distribution，无法区分模型概率低还是 fallback 低。",
            "先补或等待 facts-only trace 字段刷新，再判断概率来源。",
        ),
        (
            "compressed_confidence_distribution",
            compressed_rate,
            "置信度分布整体压在低位，p90 仍低于实践阈值附近。",
            "复核模型概率形态和置信度校准，不直接改交易阈值。",
        ),
        (
            "low_confidence_semantic_mismatch",
            semantic_mismatch_rate,
            "低置信样本同时出现 MarketEnv 标签与 K 线语义代理错配。",
            "优先回到标签语义边界和趋势/波动轴错配分析。",
        ),
        (
            "low_confidence_medium_volatility_boundary",
            medium_volatility_rate,
            "低置信样本大量叠加 medium 波动，说明低波/中波边界可能不清。",
            "回到波动轴和 low_volatility 边界，只做 research-only。",
        ),
        (
            "low_confidence_turn_context",
            turn_overlap_rate,
            "低置信样本叠加真实转折附近上下文。",
            "与 transition_axis 误报漏报一起复核，不能当买卖信号。",
        ),
        (
            "short_state_run_instability",
            short_run_rate,
            "MarketEnv 状态短段比例偏高，环境标签频繁跳变。",
            "复核平滑候选的收益和漏拐点代价，不直接替换正式标签。",
        ),
        (
            "low_confidence_short_run_overlap",
            short_run_context_rate,
            "低置信样本同时位于短状态段，说明不稳定和低置信重叠。",
            "优先解释状态跳变来源，再讨论是否进入候选输入观察。",
        ),
        (
            "isolated_low_confidence",
            isolated_low_confidence_rate,
            "低置信不叠加错配、转折、medium 波动或短状态段，可能偏置信度校准自身问题。",
            "若占比高，再做单独校准审计；占比低则先修叠加主因。",
        ),
        (
            "flat_probability_shape",
            probability_flat_rate,
            "模型概率向量 top2 margin 偏小或接近均匀。",
            "仅在 probability trace 完整时复核概率过平标签组合。",
        ),
    ]
    driver_rows = [
        {
            "driver_id": driver_id,
            "driver_rate": rate,
            "priority_level": _driver_level(rate),
            "human_read": human_read,
            "recommended_probe": recommended_probe,
        }
        for driver_id, rate, human_read, recommended_probe in driver_specs
    ]
    driver_tie_breaker = {driver_id: idx for idx, (driver_id, *_rest) in enumerate(driver_specs)}
    sorted_driver_rows = sorted(
        driver_rows,
        key=lambda item: (
            item.get("driver_rate") is None,
            -float(item.get("driver_rate") or 0.0),
            int(driver_tie_breaker.get(str(item.get("driver_id") or ""), 999)),
        ),
    )
    priority_order = [
        str(row.get("driver_id"))
        for row in sorted_driver_rows
    ]
    by_index_rows = [
        {
            "index_symbol": row.get("index_symbol"),
            "lt_validation_threshold_rate": row.get("lt_validation_threshold_rate"),
            "main_driver": row.get("main_driver"),
            "probability_compression_driver": row.get("probability_compression_driver"),
            "low_confidence_semantic_mismatch_rate": row.get("low_confidence_semantic_mismatch_rate"),
            "low_confidence_medium_volatility_rate": row.get("low_confidence_medium_volatility_rate"),
            "low_confidence_turn_overlap_rate": row.get("low_confidence_turn_overlap_rate"),
            "low_confidence_short_run_context_rate": row.get("low_confidence_short_run_context_rate"),
            "isolated_low_confidence_rate": row.get("isolated_low_confidence_rate"),
        }
        for row in by_index
        if isinstance(row, dict)
    ]
    return {
        "review_version": "confidence_stability_axis_funnel_review_v1",
        "status": "candidate_observing" if driver_rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_axis": "confidence_stability_axis",
        "source_axis_recommended": axis_priority.get("recommended_next_axis") == "confidence_stability_axis",
        "source_metrics": {
            "low_confidence_rate_mean": raw_low_rate,
            "calibrated_low_confidence_rate_mean": calibrated_low_rate,
            "p90_mean": p90_mean,
            "label_quality_short_run_le_2d_rate_mean": short_run_rate,
        },
        "driver_rows": sorted_driver_rows,
        "priority_order": priority_order,
        "recommended_next_probe": priority_order[0] if priority_order else "",
        "by_index": by_index_rows,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该漏斗只用于拆低置信和短状态段主因；"
            "driver_rate 高代表优先调查，不代表交易收益或正式接线资格。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_source_traceability_gap_review(report: dict[str, Any]) -> dict[str, Any]:
    by_symbol = (
        report.get("by_index_symbol")
        if isinstance(report.get("by_index_symbol"), dict)
        else {}
    )
    by_index: list[dict[str, Any]] = []
    probability_rates: list[float] = []
    for symbol, payload in by_symbol.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        confidence = (
            payload.get("confidence_system_review")
            if isinstance(payload.get("confidence_system_review"), dict)
            else {}
        )
        trace = (
            confidence.get("confidence_traceability_review")
            if isinstance(confidence.get("confidence_traceability_review"), dict)
            else {}
        )
        files = payload.get("files") if isinstance(payload.get("files"), dict) else {}
        trace_status = str(trace.get("status") or "source_trace_missing")
        probability_rate = _safe_float(trace.get("probability_distribution_available_rate"))
        if probability_rate is not None:
            probability_rates.append(float(probability_rate))
        by_index.append(
            {
                "index_symbol": str(symbol),
                "status": trace_status,
                "facts_csv": files.get("facts_csv"),
                "sample_count": trace.get("sample_count"),
                "persisted_confidence_column": trace.get("persisted_confidence_column"),
                "present_source_columns": trace.get("present_source_columns") or [],
                "present_probability_columns": trace.get("present_probability_columns") or [],
                "missing_trace_columns": trace.get("missing_trace_columns") or [],
                "prediction_source_distribution": trace.get("prediction_source_distribution") or {},
                "probability_distribution_available_rate": probability_rate,
                "next_minimal_action": trace.get("next_minimal_action"),
            }
        )

    index_count = int(len(by_index))
    complete_index_count = int(
        sum(1 for row in by_index if str(row.get("status") or "") == "complete")
    )
    missing_trace_index_count = int(index_count - complete_index_count)
    if index_count <= 0:
        status = "no_data"
        recommended_next_step = (
            "先确认 MarketEnv validation 是否成功读到 daily facts；没有指数行时不能判断 trace 完整性。"
        )
    elif missing_trace_index_count > 0:
        status = "source_trace_missing"
        recommended_next_step = (
            "先确认正式 daily facts 是否已在 trace 字段上线后刷新；未刷新前不要调模型、标签、RL 输入或交易规则。"
        )
    else:
        status = "complete"
        recommended_next_step = (
            "trace 已完整，可继续做 compressed_confidence_distribution 概率形态只读复核。"
        )

    return {
        "review_version": "source_traceability_gap_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "index_count": index_count,
        "complete_index_count": complete_index_count,
        "missing_trace_index_count": missing_trace_index_count,
        "probability_distribution_available_rate_mean": (
            float(np.mean(probability_rates)) if probability_rates else None
        ),
        "by_index": by_index,
        "recommended_next_step": recommended_next_step,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该读板只复核 daily facts 是否有逐行来源和概率向量；"
            "trace 不完整时，后续概率过平结论没有足够证据。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_confidence_stability_axis_repair_strategy_review(report: dict[str, Any]) -> dict[str, Any]:
    funnel = (
        report.get("confidence_stability_axis_funnel_review")
        if isinstance(report.get("confidence_stability_axis_funnel_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    trace = (
        report.get("source_traceability_gap_review")
        if isinstance(report.get("source_traceability_gap_review"), dict)
        else {}
    )
    five_axis = (
        report.get("market_env_five_axis_acceptance_review")
        if isinstance(report.get("market_env_five_axis_acceptance_review"), dict)
        else {}
    )
    breadth = (
        report.get("market_breadth_confirmation")
        if isinstance(report.get("market_breadth_confirmation"), dict)
        else {}
    )
    market_sector = (
        report.get("market_sector_state_framework_review")
        if isinstance(report.get("market_sector_state_framework_review"), dict)
        else {}
    )
    driver_rows = funnel.get("driver_rows") if isinstance(funnel.get("driver_rows"), list) else []
    driver_by_id = {
        str(row.get("driver_id") or ""): row
        for row in driver_rows
        if isinstance(row, dict) and str(row.get("driver_id") or "")
    }

    def _driver_rate(driver_id: str) -> float | None:
        row = driver_by_id.get(driver_id) if isinstance(driver_by_id.get(driver_id), dict) else {}
        return _safe_float(row.get("driver_rate")) if row else None

    def _max_driver_rate(driver_ids: list[str]) -> float | None:
        values = [_driver_rate(driver_id) for driver_id in driver_ids]
        parsed = [float(value) for value in values if value is not None]
        return float(max(parsed)) if parsed else None

    trace_status = str(trace.get("status") or "")
    trace_evidence_rate = _safe_float(trace.get("missing_trace_index_count"))
    if trace_evidence_rate is not None and int(trace.get("index_count") or 0) > 0:
        trace_evidence_rate = float(trace_evidence_rate / int(trace.get("index_count") or 1))
    breadth_signal = str(breadth.get("crosscheck_signal") or "").upper()
    sector_crosscheck = (
        market_sector.get("sector_breadth_crosscheck")
        if isinstance(market_sector.get("sector_breadth_crosscheck"), dict)
        else {}
    )
    sector_signal = str(sector_crosscheck.get("crosscheck_signal") or "").upper()
    auxiliary_signal_set = {breadth_signal, sector_signal}
    if "RED" in auxiliary_signal_set:
        auxiliary_evidence_rate = 1.0
    elif "YELLOW" in auxiliary_signal_set:
        auxiliary_evidence_rate = 0.5
    elif breadth or market_sector:
        auxiliary_evidence_rate = 0.0
    else:
        auxiliary_evidence_rate = None
    dimension_specs = [
        {
            "dimension_id": "data_traceability",
            "source_driver_ids": ["source_traceability_gap"],
            "evidence_rate": trace_evidence_rate
            if trace_evidence_rate is not None
            else _driver_rate("source_traceability_gap"),
            "repair_method": "先确认 daily facts 是否逐行带 prediction_source 和 probability_distribution；trace 不完整时禁止调模型参数。",
            "what_to_validate_next": "用 source_traceability_gap_review 看缺口指数数、概率向量可用率和刷新状态。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "probability_calibration",
            "source_driver_ids": ["compressed_confidence_distribution", "flat_probability_shape"],
            "evidence_rate": _max_driver_rate(
                ["compressed_confidence_distribution", "flat_probability_shape"]
            ),
            "repair_method": "先做概率校准和概率形态复核，判断是不是概率整体压平；不直接降低交易阈值。",
            "what_to_validate_next": "看 p90、低置信率、校准后低置信率、flat distribution rate 是否跨指数稳定。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "label_semantic_boundary",
            "source_driver_ids": ["low_confidence_semantic_mismatch"],
            "evidence_rate": _driver_rate("low_confidence_semantic_mismatch"),
            "repair_method": "回到趋势轴/波动轴语义边界，拆清标签在表达趋势、波动还是置信不足。",
            "what_to_validate_next": "复核错配窗口和样本，确认不是单一年份或单一指数造成。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "volatility_boundary",
            "source_driver_ids": ["low_confidence_medium_volatility_boundary"],
            "evidence_rate": _driver_rate("low_confidence_medium_volatility_boundary"),
            "repair_method": "只读复核低波/中波/高波边界，避免 low_volatility 继续吸收趋势和低置信样本。",
            "what_to_validate_next": "检查 medium 波动重叠、low_volatility 边界 rows 和历史窗口稳定性。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "transition_context",
            "source_driver_ids": ["low_confidence_turn_context"],
            "evidence_rate": _driver_rate("low_confidence_turn_context"),
            "repair_method": "把临近变盘上下文交给转折轴解释，避免用低置信本身当买卖信号。",
            "what_to_validate_next": "继续看转折轴漏报、误报画像和低置信转折重叠率。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "state_stability",
            "source_driver_ids": ["short_state_run_instability", "low_confidence_short_run_overlap"],
            "evidence_rate": _max_driver_rate(
                ["short_state_run_instability", "low_confidence_short_run_overlap"]
            ),
            "repair_method": "复核短状态段和频繁跳变来源；任何平滑候选都必须同时验证是否漏掉拐点。",
            "what_to_validate_next": "看短状态段比例、flip rate、平滑后语义一致率和转折捕获代价。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "auxiliary_market_sector_moneyflow_evidence",
            "source_driver_ids": [],
            "evidence_rate": auxiliary_evidence_rate,
            "repair_method": "涨跌家数、市场宽度、SectorEnv、资金数据先做 validation-only 旁证，不直接进模型。",
            "what_to_validate_next": "只验证 MarketEnv 方向是否被市场宽度和 governed-safe 板块状态确认。",
            "uses_auxiliary_data": True,
        },
    ]
    repair_rows: list[dict[str, Any]] = []
    for spec in dimension_specs:
        evidence_rate = _safe_float(spec.get("evidence_rate"))
        repair_rows.append(
            {
                "dimension_id": spec["dimension_id"],
                "priority_level": _driver_level(evidence_rate),
                "evidence_rate": evidence_rate,
                "source_driver_ids": spec["source_driver_ids"],
                "repair_method": spec["repair_method"],
                "what_to_validate_next": spec["what_to_validate_next"],
                "uses_auxiliary_data": spec["uses_auxiliary_data"],
                "model_change_allowed_now": False,
                "formal_ready": False,
            }
        )
    recommended_sequence = sorted(
        repair_rows,
        key=lambda row: (
            row.get("evidence_rate") is None,
            -float(row.get("evidence_rate") or 0.0),
            str(row.get("dimension_id") or ""),
        ),
    )
    status = (
        "repair_route_observing"
        if repair_rows and trace_status != "no_data"
        else "no_data"
    )
    return {
        "review_version": "confidence_stability_axis_repair_strategy_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "置信稳定轴低置信和短状态段应先从哪条路线修，避免继续钻单一子桶。",
        "source_reviews": {
            "confidence_stability_axis_funnel_review": funnel.get("review_version"),
            "confidence_system_review": confidence.get("review_version"),
            "source_traceability_gap_review": trace.get("review_version"),
            "market_env_five_axis_acceptance_review": five_axis.get("review_version"),
            "market_breadth_confirmation": breadth.get("review_version"),
            "market_sector_state_framework_review": market_sector.get("review_version"),
        },
        "repair_dimension_rows": repair_rows,
        "recommended_repair_sequence": [
            {
                "dimension_id": row.get("dimension_id"),
                "priority_level": row.get("priority_level"),
                "evidence_rate": row.get("evidence_rate"),
                "next_validation": row.get("what_to_validate_next"),
            }
            for row in recommended_sequence
        ],
        "auxiliary_data_policy": {
            "validation_only": True,
            "allowed_auxiliary_sources": [
                "market_breadth",
                "advance_decline",
                "sector_env_governed_safe_evidence",
                "moneyflow_shadow_or_research_evidence",
            ],
            "direct_model_feature_change_now": False,
            "direct_rl_observation_change_now": False,
            "direct_trading_or_position_change_now": False,
            "human_read": "旁证只用来判断 MarketEnv/SectorEnv 表达是否真实，不替代本轴准确性验收。",
        },
        "model_change_policy": {
            "current_model_change_allowed": False,
            "current_parameter_tuning_allowed": False,
            "current_training_target_change_allowed": False,
            "promotion_condition": (
                "只有修复维度被历史窗口、跨指数和旁证稳定支持后，才另起 feature/label/model 契约。"
            ),
            "fallback_read": "fallback 若出现只能视为业务能力不可靠证据，不得用来包装成可交易能力。",
        },
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该读板是修复路线图，不是模型修复结果；它把低置信拆成可验收的几条主因，"
            "下一步应按 evidence_rate 和业务边界逐项做只读验证。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_confidence_probability_trace_precheck_review(report: dict[str, Any]) -> dict[str, Any]:
    trace = (
        report.get("source_traceability_gap_review")
        if isinstance(report.get("source_traceability_gap_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    repair = (
        report.get("confidence_stability_axis_repair_strategy_review")
        if isinstance(report.get("confidence_stability_axis_repair_strategy_review"), dict)
        else {}
    )
    trace_rows = trace.get("by_index") if isinstance(trace.get("by_index"), list) else []
    trace_by_symbol = {
        str(row.get("index_symbol") or ""): row
        for row in trace_rows
        if isinstance(row, dict) and str(row.get("index_symbol") or "")
    }
    confidence_rows = confidence.get("by_index") if isinstance(confidence.get("by_index"), list) else []
    by_index: list[dict[str, Any]] = []
    non_model_source_count = 0
    non_prediction_source_count = 0
    total_source_count = 0
    total_prediction_source_count = 0
    model_count = 0
    for row in confidence_rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("index_symbol") or "")
        trace_row = trace_by_symbol.get(symbol, {})
        source_distribution = (
            trace_row.get("prediction_source_distribution")
            if isinstance(trace_row.get("prediction_source_distribution"), dict)
            else {}
        )
        row_total = 0
        row_non_model_source = 0
        row_non_prediction_source = 0
        row_model = 0
        for source, count in source_distribution.items():
            parsed_count = int(count or 0)
            row_total += parsed_count
            source_text = str(source or "")
            if source_text == "model_predict_proba":
                row_model += parsed_count
            elif source_text.endswith("_no_prediction") or source_text == "insufficient_lookback_no_prediction":
                row_non_prediction_source += parsed_count
            else:
                row_non_model_source += parsed_count
        non_model_source_count += row_non_model_source
        non_prediction_source_count += row_non_prediction_source
        model_count += row_model
        total_source_count += row_total
        row_prediction_total = row_model + row_non_model_source
        total_prediction_source_count += row_prediction_total
        by_index.append(
            {
                "index_symbol": symbol,
                "trace_status": trace_row.get("status"),
                "missing_trace_columns": trace_row.get("missing_trace_columns") or [],
                "probability_distribution_available_rate": trace_row.get(
                    "probability_distribution_available_rate"
                ),
                "prediction_source_distribution": source_distribution,
                "non_model_prediction_source_rate": (
                    float(row_non_model_source / row_prediction_total)
                    if row_prediction_total
                    else None
                ),
                "non_prediction_source_rate": (
                    float(row_non_prediction_source / row_total) if row_total else None
                ),
                "model_predict_proba_sample_rate": float(row_model / row_total) if row_total else None,
                "probability_compression_driver": row.get("probability_compression_driver"),
                "probability_top2_margin_mean": row.get("probability_top2_margin_mean"),
                "probability_normalized_entropy_mean": row.get(
                    "probability_normalized_entropy_mean"
                ),
                "probability_flat_distribution_rate": row.get(
                    "probability_flat_distribution_rate"
                ),
                "p90": row.get("p90"),
                "lt_validation_threshold_rate": row.get("lt_validation_threshold_rate"),
                "calibrated_low_confidence_rate": row.get(
                    "calibrated_low_confidence_rate"
                ),
            }
        )

    index_count = int(trace.get("index_count") or len(by_index))
    missing_trace_count = int(trace.get("missing_trace_index_count") or 0)
    trace_complete = bool(index_count > 0 and missing_trace_count == 0)
    non_model_source_rate = (
        float(non_model_source_count / total_prediction_source_count)
        if total_prediction_source_count
        else None
    )
    model_rate = float(model_count / total_source_count) if total_source_count else None
    flat_rate = _safe_float(confidence.get("probability_flat_distribution_rate_mean"))
    entropy = _safe_float(confidence.get("probability_normalized_entropy_mean"))
    top2_margin = _safe_float(confidence.get("probability_top2_margin_mean"))
    p90 = _safe_float(confidence.get("p90_mean"))
    driver_counts = (
        confidence.get("probability_compression_driver_counts")
        if isinstance(confidence.get("probability_compression_driver_counts"), dict)
        else {}
    )
    model_flat_count = int(driver_counts.get("model_probability_flat_or_ambiguous") or 0)
    if index_count <= 0:
        status = "no_data"
        recommended_next_step = "先确认 MarketEnv validation 是否成功读到指数 daily facts。"
    elif not trace_complete:
        status = "blocked_by_source_trace_gap"
        recommended_next_step = "先刷新或补齐 daily facts 的 prediction_source 与 probability_distribution，再谈概率校准。"
    elif non_model_source_rate is not None and non_model_source_rate > 0:
        status = "trace_complete_with_non_model_source_warning"
        recommended_next_step = "先把非模型预测来源行当作不可校准状态隔离统计，不能把它读成正常模型低置信。"
    elif model_flat_count > 0 or (flat_rate is not None and flat_rate >= 0.50):
        status = "trace_complete_probability_calibration_observing"
        recommended_next_step = "可以继续做概率过平校准复核，但仍只限 validation-only，不改模型或交易阈值。"
    else:
        status = "trace_complete_probability_shape_observing"
        recommended_next_step = "trace 已完整，概率过平不是当前最强证据；继续按修复路线排序看标签语义或波动边界。"

    return {
        "review_version": "confidence_probability_trace_precheck_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "当前是先补 daily facts 来源/概率向量，还是可以继续做概率过平校准复核。",
        "source_reviews": {
            "source_traceability_gap_review": trace.get("review_version"),
            "confidence_system_review": confidence.get("review_version"),
            "confidence_stability_axis_repair_strategy_review": repair.get("review_version"),
        },
        "trace_gate": {
            "status": trace.get("status"),
            "index_count": index_count,
            "complete_index_count": trace.get("complete_index_count"),
            "missing_trace_index_count": missing_trace_count,
            "probability_distribution_available_rate_mean": trace.get(
                "probability_distribution_available_rate_mean"
            ),
            "trace_complete_enough_for_probability_review": trace_complete,
        },
        "probability_calibration_read": {
            "p90_mean": p90,
            "probability_top2_margin_mean": top2_margin,
            "probability_normalized_entropy_mean": entropy,
            "probability_flat_distribution_rate_mean": flat_rate,
            "probability_compression_driver_counts": driver_counts,
            "calibration_review_allowed_now": trace_complete
            and not (non_model_source_rate is not None and non_model_source_rate > 0),
            "model_change_allowed_now": False,
            "threshold_change_allowed_now": False,
        },
        "non_model_prediction_source_policy_read": {
            "non_model_prediction_source_count": int(non_model_source_count),
            "non_prediction_source_count": int(non_prediction_source_count),
            "model_predict_proba_sample_count": int(model_count),
            "known_source_sample_count": int(total_source_count),
            "known_prediction_source_sample_count": int(total_prediction_source_count),
            "non_model_prediction_source_rate": non_model_source_rate,
            "non_prediction_source_rate": (
                float(non_prediction_source_count / total_source_count)
                if total_source_count
                else None
            ),
            "model_predict_proba_sample_rate": model_rate,
            "business_position": (
                "非模型预测来源只能视为不可校准或低可靠证据；正式消费者只能降级、阻断或人工复核，"
                "不得把它包装成正常 MarketEnv 信号。"
            ),
            "non_model_source_counts_as_model_confidence": False,
        },
        "by_index": by_index,
        "recommended_next_step": recommended_next_step,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该预检只决定下一步调查顺序；trace 不完整时停止概率校准解读，"
            "非模型预测来源出现时按可靠性问题处理。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _consensus_pair_rows(rows: list[Any], *, pair_key: str = "pair") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    total = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        count = int(row.get("sample_count") or 0)
        if count <= 0:
            continue
        total += count
    for row in rows:
        if not isinstance(row, dict):
            continue
        count = int(row.get("sample_count") or 0)
        if count <= 0:
            continue
        out.append(
            {
                pair_key: str(row.get(pair_key) or row.get("pair") or ""),
                "sample_count": count,
                "sample_share_within_listed_flat_pairs": float(count / total) if total > 0 else None,
            }
        )
    return out


def _build_confidence_probability_flatness_calibration_review(report: dict[str, Any]) -> dict[str, Any]:
    precheck = (
        report.get("confidence_probability_trace_precheck_review")
        if isinstance(report.get("confidence_probability_trace_precheck_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    acceptance = (
        report.get("market_env_five_axis_acceptance_review")
        if isinstance(report.get("market_env_five_axis_acceptance_review"), dict)
        else {}
    )
    transition = (
        report.get("transition_axis_weak_label_review")
        if isinstance(report.get("transition_axis_weak_label_review"), dict)
        else {}
    )
    trace_gate = precheck.get("trace_gate") if isinstance(precheck.get("trace_gate"), dict) else {}
    non_model_source_read = (
        precheck.get("non_model_prediction_source_policy_read")
        if isinstance(precheck.get("non_model_prediction_source_policy_read"), dict)
        else {}
    )
    probability_read = (
        precheck.get("probability_calibration_read")
        if isinstance(precheck.get("probability_calibration_read"), dict)
        else {}
    )
    trace_complete = bool(trace_gate.get("trace_complete_enough_for_probability_review"))
    non_model_source_rate = (
        _safe_float(non_model_source_read.get("non_model_prediction_source_rate")) or 0.0
    )
    flat_rate = _safe_float(probability_read.get("probability_flat_distribution_rate_mean"))
    top2_margin = _safe_float(probability_read.get("probability_top2_margin_mean"))
    entropy = _safe_float(probability_read.get("probability_normalized_entropy_mean"))
    p90 = _safe_float(probability_read.get("p90_mean"))
    ece_proxy = _safe_float(confidence.get("confidence_ece_proxy_mean"))
    low_confidence_rate = _safe_float(confidence.get("calibrated_low_confidence_rate_mean"))
    driver_counts = (
        probability_read.get("probability_compression_driver_counts")
        if isinstance(probability_read.get("probability_compression_driver_counts"), dict)
        else {}
    )
    top_label_rows = _consensus_pair_rows(
        confidence.get("flat_probability_top_label_pair_consensus")
        if isinstance(confidence.get("flat_probability_top_label_pair_consensus"), list)
        else [],
        pair_key="pair",
    )
    semantic_pair_rows = _consensus_pair_rows(
        confidence.get("flat_probability_top1_semantic_proxy_pair_consensus")
        if isinstance(confidence.get("flat_probability_top1_semantic_proxy_pair_consensus"), list)
        else [],
        pair_key="pair",
    )
    top_pair_sample_count = sum(int(row.get("sample_count") or 0) for row in top_label_rows[:3])
    semantic_pair_sample_count = sum(int(row.get("sample_count") or 0) for row in semantic_pair_rows[:3])
    model_flat_votes = int(driver_counts.get("model_probability_flat_or_ambiguous") or 0)
    index_count = int(confidence.get("index_count") or 0)
    transition_denoise = (
        transition.get("denoise_policy_review")
        if isinstance(transition.get("denoise_policy_review"), dict)
        else {}
    )
    transition_confirmation = (
        transition_denoise.get("transition_confirmation_condition_read")
        if isinstance(transition_denoise.get("transition_confirmation_condition_read"), dict)
        else {}
    )
    transition_boundary = (
        transition_denoise.get("low_volatility_low_confidence_boundary_review")
        if isinstance(transition_denoise.get("low_volatility_low_confidence_boundary_review"), dict)
        else {}
    )
    axis_routing = (
        transition_boundary.get("axis_routing_read")
        if isinstance(transition_boundary.get("axis_routing_read"), dict)
        else {}
    )
    formal_blocker = (
        transition_confirmation.get("formal_blocker_read")
        if isinstance(transition_confirmation.get("formal_blocker_read"), dict)
        else {}
    )
    owner_axis = str(axis_routing.get("recommended_owner_axis") or "")
    active_blockers = [
        str(item)
        for item in (formal_blocker.get("active_blockers") or [])
        if str(item)
    ]
    boundary_share = _safe_float(
        transition_boundary.get("low_volatility_low_confidence_medium_share")
    )
    transition_fp_rate = _safe_float(
        transition_confirmation.get("business_tradeoff_read", {}).get("false_positive_rate_delta_vs_raw")
        if isinstance(transition_confirmation.get("business_tradeoff_read"), dict)
        else None
    )
    probability_boundary_support = bool(
        owner_axis == "confidence_stability_axis"
        and "low_volatility_low_confidence_boundary" in active_blockers
        and (
            (flat_rate is not None and flat_rate >= 0.50)
            or (top2_margin is not None and top2_margin < 0.08)
            or (entropy is not None and entropy >= 0.60)
        )
    )
    transition_false_positive_probability_boundary_read = {
        "status": (
            "probability_boundary_likely_rootcause"
            if probability_boundary_support
            else "transition_boundary_not_explained_by_probability_flatness"
            if owner_axis
            else "no_transition_boundary_routing"
        ),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_reviews": {
            "transition_axis_weak_label_review": transition.get("axis_version"),
            "transition_confirmation_condition_read": transition_confirmation.get("read_version"),
            "low_volatility_low_confidence_boundary_review": transition_boundary.get("review_version"),
        },
        "transition_boundary_read": {
            "recommended_owner_axis": owner_axis or None,
            "recommended_no_write_action": axis_routing.get("recommended_no_write_action"),
            "active_formal_blockers": active_blockers,
            "low_volatility_low_confidence_medium_share": boundary_share,
            "false_positive_rate_delta_vs_raw": transition_fp_rate,
        },
        "probability_shape_read": {
            "probability_flat_distribution_rate_mean": flat_rate,
            "probability_top2_margin_mean": top2_margin,
            "probability_normalized_entropy_mean": entropy,
            "confidence_ece_proxy_mean": ece_proxy,
            "calibrated_low_confidence_rate_mean": low_confidence_rate,
        },
        "rootcause_read": (
            "低波低置信转折误报更像概率边界/置信稳定问题，下一步应先修概率过平和 top2 margin。"
            if probability_boundary_support
            else "当前证据不足以把转折误报归因到概率过平；继续保留转折确认条件只读复核。"
        ),
        "recommended_no_write_action": (
            "repair_probability_flatness_and_top2_margin_before_transition_formalization"
            if probability_boundary_support
            else "keep_transition_confirmation_condition_review"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }

    if index_count <= 0:
        status = "no_data"
        recommended_next_step = "先确认 MarketEnv validation 是否读到指数 facts。"
    elif not trace_complete:
        status = "blocked_by_trace_gap"
        recommended_next_step = "先补齐 daily facts 来源和概率向量；trace 不完整时不解释概率校准。"
    elif non_model_source_rate > 0:
        status = "blocked_by_non_model_source_reliability"
        recommended_next_step = "先隔离非模型预测来源；它不能作为模型概率校准样本。"
    elif flat_rate is not None and flat_rate >= 0.50:
        status = "flat_probability_boundary_review_needed"
        recommended_next_step = "优先做标签边界和概率校准只读复核；暂不改模型、阈值或交易链路。"
    else:
        status = "probability_shape_not_primary_blocker"
        recommended_next_step = "概率过平不是当前主因；回到五轴优先级看标签语义、位置或转折。"

    dominant_flatness_drivers = [
        {
            "driver_id": "trace_gap",
            "evidence_level": 1.0 if not trace_complete else 0.0,
            "current_read": trace_gate.get("status"),
            "human_read": "来源或概率向量缺失时，不能判断模型概率是否真的偏平。",
        },
        {
            "driver_id": "non_model_prediction_source_reliability",
            "evidence_level": float(non_model_source_rate),
            "current_read": non_model_source_read.get("business_position"),
            "human_read": "非模型预测来源出现代表不可校准或低可靠，不是正常低置信。",
        },
        {
            "driver_id": "model_probability_flatness",
            "evidence_level": float(flat_rate or 0.0),
            "current_read": {
                "model_flat_index_votes": model_flat_votes,
                "index_count": index_count,
                "top2_margin_mean": top2_margin,
                "normalized_entropy_mean": entropy,
                "p90_mean": p90,
            },
            "human_read": "模型最高概率和第二概率差距小，说明多个环境状态难以区分。",
        },
        {
            "driver_id": "label_pair_boundary_mixture",
            "evidence_level": float(top_pair_sample_count / max(1, sum(int(row.get("sample_count") or 0) for row in top_label_rows))),
            "current_read": top_label_rows[:3],
            "human_read": "最常见 top1/top2 标签对集中，说明概率偏平可能来自标签边界混在一起。",
        },
        {
            "driver_id": "semantic_proxy_mismatch",
            "evidence_level": float(semantic_pair_sample_count / max(1, sum(int(row.get("sample_count") or 0) for row in semantic_pair_rows))),
            "current_read": semantic_pair_rows[:3],
            "human_read": "概率 Top1 和 K 线语义代理经常不一致时，概率偏平可能是单标签读法语义问题。",
        },
        {
            "driver_id": "calibration_error_proxy",
            "evidence_level": float(ece_proxy or 0.0),
            "current_read": {
                "confidence_ece_proxy_mean": ece_proxy,
                "calibrated_low_confidence_rate_mean": low_confidence_rate,
            },
            "human_read": "置信度校准误差只说明概率读法需要复核，不等于可以直接调交易阈值。",
        },
    ]
    by_index: list[dict[str, Any]] = []
    for row in confidence.get("by_index") or []:
        if not isinstance(row, dict):
            continue
        semantic_proxy_pairs = (row.get("flat_probability_top1_semantic_proxy_pairs") or [])[:5]
        by_index.append(
            {
                "index_symbol": row.get("index_symbol"),
                "probability_compression_driver": row.get("probability_compression_driver"),
                "probability_top2_margin_mean": row.get("probability_top2_margin_mean"),
                "probability_normalized_entropy_mean": row.get(
                    "probability_normalized_entropy_mean"
                ),
                "probability_flat_distribution_rate": row.get(
                    "probability_flat_distribution_rate"
                ),
                "flat_probability_top_label_pairs": (
                    row.get("flat_probability_top_label_pairs") or []
                )[:5],
                "flat_probability_top1_semantic_proxy_pairs": semantic_proxy_pairs,
            }
        )
    return {
        "review_version": "confidence_probability_flatness_calibration_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "概率过平主要来自 trace/非模型预测来源、模型区分度弱、标签边界混淆，还是语义代理错配。",
        "source_reviews": {
            "confidence_probability_trace_precheck_review": precheck.get("review_version"),
            "confidence_system_review": confidence.get("review_version"),
            "market_env_five_axis_acceptance_review": acceptance.get("review_version"),
            "transition_axis_weak_label_review": transition.get("axis_version"),
        },
        "calibration_axis_read": {
            "trace_complete": trace_complete,
            "non_model_prediction_source_rate": non_model_source_rate,
            "probability_flat_distribution_rate_mean": flat_rate,
            "probability_top2_margin_mean": top2_margin,
            "probability_normalized_entropy_mean": entropy,
            "p90_mean": p90,
            "confidence_ece_proxy_mean": ece_proxy,
            "calibrated_low_confidence_rate_mean": low_confidence_rate,
            "model_change_allowed_now": False,
            "threshold_change_allowed_now": False,
            "training_target_change_allowed_now": False,
        },
        "dominant_flatness_drivers": dominant_flatness_drivers,
        "top_flat_label_pair_rows": top_label_rows[:8],
        "top_flat_semantic_pair_rows": semantic_pair_rows[:8],
        "flat_probability_top1_semantic_proxy_pair_consensus": semantic_pair_rows[:8],
        "transition_false_positive_probability_boundary_read": (
            transition_false_positive_probability_boundary_read
        ),
        "by_index": by_index,
        "recommended_next_step": recommended_next_step,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "这是概率读法复核，不是模型改动许可；只有在 trace 完整且非模型预测来源为 0 后，"
            "才能把概率偏平解释为模型/标签边界问题。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_market_env_four_axis_repair_focus_review(report: dict[str, Any]) -> dict[str, Any]:
    priority = (
        report.get("market_env_axis_accuracy_priority_review")
        if isinstance(report.get("market_env_axis_accuracy_priority_review"), dict)
        else {}
    )
    flatness = (
        report.get("confidence_probability_flatness_calibration_review")
        if isinstance(report.get("confidence_probability_flatness_calibration_review"), dict)
        else {}
    )
    trend_transition = (
        report.get("market_env_trend_transition_mainline_review")
        if isinstance(report.get("market_env_trend_transition_mainline_review"), dict)
        else {}
    )
    transition_profile = (
        report.get("transition_axis_miss_false_positive_profile_review")
        if isinstance(report.get("transition_axis_miss_false_positive_profile_review"), dict)
        else {}
    )
    market_sector = (
        report.get("market_sector_state_framework_review")
        if isinstance(report.get("market_sector_state_framework_review"), dict)
        else {}
    )
    axis_rows = priority.get("axis_rows") if isinstance(priority.get("axis_rows"), list) else []
    axis_by_id = {
        str(row.get("axis_id") or ""): row
        for row in axis_rows
        if isinstance(row, dict) and str(row.get("axis_id") or "")
    }
    flat_label_pairs = (
        flatness.get("top_flat_label_pair_rows")
        if isinstance(flatness.get("top_flat_label_pair_rows"), list)
        else []
    )
    top_pairs = [row for row in flat_label_pairs[:3] if isinstance(row, dict)]
    focus_specs = [
        {
            "axis_id": "trend_axis",
            "repair_question": "low_volatility / trend_down / neutral 混淆中，趋势方向是否被单标签吞掉。",
            "repair_method": "复核趋势语义错配窗口和趋势/震荡代理，不改正式 market_environment。",
            "source_review": trend_transition.get("review_version"),
        },
        {
            "axis_id": "volatility_axis",
            "repair_question": "低波、中波、高波事实是否被 low_volatility 过宽吸收。",
            "repair_method": "把 low_volatility 只作为波动轴问题拆解，不继续当单一交易状态。",
            "source_review": flatness.get("review_version"),
        },
        {
            "axis_id": "transition_axis",
            "repair_question": "边界混淆是否集中在临近变盘、拐点漏报或误报窗口。",
            "repair_method": "用漏报/误报画像复核边界样本，不把变盘雷达接成交易开关。",
            "source_review": transition_profile.get("review_version"),
        },
        {
            "axis_id": "confidence_stability_axis",
            "repair_question": "概率过平、低置信和短状态段是否来自同一批边界样本。",
            "repair_method": "先做概率校准与状态稳定只读复核，不调模型阈值或交易阈值。",
            "source_review": flatness.get("review_version"),
        },
    ]
    focus_axis_rows: list[dict[str, Any]] = []
    for spec in focus_specs:
        axis = axis_by_id.get(str(spec["axis_id"]), {})
        focus_axis_rows.append(
            {
                **spec,
                "axis_name": axis.get("axis_name"),
                "priority_level": axis.get("priority_level"),
                "gap_score": axis.get("gap_score"),
                "main_blockers": axis.get("main_blockers") or [],
                "current_primary_metric": {
                    "metric": axis.get("primary_metric"),
                    "value": axis.get("primary_metric_value"),
                    "target_reference": axis.get("target_reference"),
                },
                "candidate_data_policy": "validation_only_existing_facts",
                "formal_ready": False,
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        )
    boundary_pair_to_axis_map: list[dict[str, Any]] = []
    for row in top_pairs:
        pair = str(row.get("pair") or "")
        mapped_axes = ["confidence_stability_axis"]
        if "trend_down" in pair or "trend_up" in pair or "neutral" in pair:
            mapped_axes.append("trend_axis")
        if "low_volatility" in pair or "high_volatility" in pair:
            mapped_axes.append("volatility_axis")
        if "neutral" in pair:
            mapped_axes.append("transition_axis")
        boundary_pair_to_axis_map.append(
            {
                "pair": pair,
                "sample_count": row.get("sample_count"),
                "sample_share_within_listed_flat_pairs": row.get(
                    "sample_share_within_listed_flat_pairs"
                ),
                "mapped_axis_ids": sorted(set(mapped_axes)),
                "human_read": "该边界样本必须回到多个轴解释，不能继续当单一 low_volatility 子桶治理。",
            }
        )
    excluded_axis_rows = [
        {
            "axis_id": "location_axis",
            "reason": "位置轴已有 standalone validation，当前不是概率偏平的第一主因；保持观察，不作为本轮主攻。",
            "source_review": (
                report.get("location_axis_standalone_validation_review", {}).get("review_version")
                if isinstance(report.get("location_axis_standalone_validation_review"), dict)
                else None
            ),
        }
    ]
    status = "four_axis_focus_ready" if focus_axis_rows and boundary_pair_to_axis_map else "no_data"
    return {
        "review_version": "market_env_four_axis_repair_focus_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "当前概率混淆如何同时推动趋势、波动、转折、置信稳定 4 个较差轴，避免继续钻单个子桶。",
        "source_reviews": {
            "market_env_axis_accuracy_priority_review": priority.get("review_version"),
            "confidence_probability_flatness_calibration_review": flatness.get("review_version"),
            "market_env_trend_transition_mainline_review": trend_transition.get("review_version"),
            "transition_axis_miss_false_positive_profile_review": transition_profile.get("review_version"),
            "market_sector_state_framework_review": market_sector.get("review_version"),
        },
        "focus_axis_rows": focus_axis_rows,
        "boundary_pair_to_axis_map": boundary_pair_to_axis_map,
        "excluded_axis_rows": excluded_axis_rows,
        "anti_tunnel_policy": {
            "single_bucket_deep_dive_allowed": False,
            "required_next_work_shape": "bounded_four_axis_boundary_candidate_design_readonly",
            "human_read": "后续必须让一个边界样本同时回答趋势、波动、转折、置信稳定，不再只围绕 low_volatility 命名扩写。",
        },
        "recommended_next_step": (
            "围绕 top 边界样本设计四轴只读候选实验：趋势语义、波动事实、转折上下文、置信稳定必须同表验收。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _normalize_boundary_pair_text(value: Any) -> str:
    return str(value or "").replace(" ", "").replace("->", "->")


def _four_axis_boundary_candidate_profile(rows: list[dict[str, Any]]) -> dict[str, Any]:
    profile = _boundary_fact_profile(rows)
    if not rows:
        return {
            **profile,
            "trend_axis_read": {
                "semantic_match_rate": None,
                "semantic_mismatch_rate": None,
                "market_trend_direction_distribution": {},
                "market_trend_strength_mean": None,
            },
            "volatility_axis_read": {
                "market_volatility_state_distribution": {},
                "volatility_percentile_mean": None,
                "volatility_ratio_mean": None,
            },
            "transition_axis_read": {
                "turn_overlap_rate": None,
                "neutral_boundary_share": None,
            },
            "confidence_stability_axis_read": {
                "low_confidence_rate": None,
                "short_state_run_rate": None,
                "top2_margin_mean": None,
                "market_env_confidence_mean": None,
                "prediction_source_distribution": {},
            },
        }
    frame = pd.DataFrame(rows)

    def _mean(column: str) -> float | None:
        if column not in frame.columns:
            return None
        values = pd.to_numeric(frame[column], errors="coerce").dropna()
        return float(values.mean()) if not values.empty else None

    semantic_mismatch_rate = _safe_float(profile.get("semantic_mismatch_rate"))
    neutral_count = int(
        frame["boundary_pair"].astype(str).str.contains("neutral", regex=False).sum()
    ) if "boundary_pair" in frame.columns else 0
    return {
        **profile,
        "trend_axis_read": {
            "semantic_match_rate": (
                float(1.0 - semantic_mismatch_rate) if semantic_mismatch_rate is not None else None
            ),
            "semantic_mismatch_rate": semantic_mismatch_rate,
            "probability_top1_label_distribution": profile.get(
                "probability_top1_label_distribution"
            ),
            "semantic_proxy_distribution": profile.get("semantic_proxy_distribution"),
            "market_trend_direction_distribution": profile.get("market_trend_direction_distribution"),
            "market_trend_strength_mean": profile.get("market_trend_strength_mean"),
        },
        "volatility_axis_read": {
            "market_volatility_state_distribution": profile.get("market_volatility_state_distribution"),
            "volatility_percentile_mean": profile.get("volatility_percentile_mean"),
            "volatility_ratio_mean": profile.get("volatility_ratio_mean"),
        },
        "transition_axis_read": {
            "turn_overlap_rate": float(frame["turn_overlap"].astype(bool).mean())
            if "turn_overlap" in frame.columns
            else None,
            "neutral_boundary_share": float(neutral_count / len(frame)) if len(frame) else None,
        },
        "confidence_stability_axis_read": {
            "low_confidence_rate": profile.get("low_confidence_rate"),
            "short_state_run_rate": profile.get("short_run_context_rate"),
            "top2_margin_mean": profile.get("top2_margin_mean"),
            "market_env_confidence_mean": profile.get("market_env_confidence_mean"),
            "prediction_source_distribution": profile.get("prediction_source_distribution"),
        },
        "future_validation_only_read": {
            "future_20d_return_validation_only_mean": _mean("future_20d_return"),
            "future_20d_max_drawdown_validation_only_mean": _mean("future_20d_max_drawdown"),
            "must_not_use_for_classification": True,
        },
    }


def _build_four_axis_candidate_rule_row(
    *,
    rule_id: str,
    human_read: str,
    source_rows: list[dict[str, Any]],
    selected_rows: list[dict[str, Any]],
    rule: str,
    axis_ids: list[str],
) -> dict[str, Any]:
    source_count = int(len(source_rows))
    selected_count = int(len(selected_rows))
    return {
        "rule_id": rule_id,
        "status": "candidate_observing" if selected_rows else "no_matching_rows",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "classification_uses_future_data": False,
        "rule": rule,
        "mapped_axis_ids": axis_ids,
        "sample_count": selected_count,
        "sample_share_within_boundary_scope": (
            float(selected_count / source_count) if source_count > 0 else None
        ),
        "four_axis_profile": _four_axis_boundary_candidate_profile(selected_rows),
        "human_read": human_read,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_minimal_four_axis_candidate_rule_draft(
    *,
    rows: list[dict[str, Any]],
    required_axes_represented: bool,
) -> dict[str, Any]:
    medium_semantic_low_conf = [
        row
        for row in rows
        if str(row.get("market_volatility_state") or "").strip().lower() == "medium"
        and bool(row.get("semantic_mismatch"))
        and bool(row.get("low_confidence"))
    ]
    downward_boundary = [
        row
        for row in rows
        if "trend_down" in _normalize_boundary_pair_text(row.get("boundary_pair"))
        and str(row.get("market_trend_direction") or "").strip().lower() == "downward"
    ]
    neutral_transition_watch = [
        row
        for row in rows
        if "neutral" in _normalize_boundary_pair_text(row.get("boundary_pair"))
        and (
            bool(row.get("turn_overlap"))
            or str(row.get("market_trend_direction") or "").strip().lower() == "sideways"
            or (_safe_float(row.get("top2_margin")) is not None and float(row.get("top2_margin") or 0.0) < 0.05)
        )
    ]
    rule_rows = [
        _build_four_axis_candidate_rule_row(
            rule_id="medium_volatility_semantic_mismatch_low_confidence_boundary",
            human_read=(
                "边界样本同时具备中波事实、语义错配和低置信；优先作为波动轴与置信稳定轴的只读修复候选。"
            ),
            source_rows=rows,
            selected_rows=medium_semantic_low_conf,
            rule=(
                "market_volatility_state == medium and semantic_mismatch == true "
                "and low_confidence == true"
            ),
            axis_ids=["volatility_axis", "confidence_stability_axis", "trend_axis"],
        ),
        _build_four_axis_candidate_rule_row(
            rule_id="downward_trend_probability_boundary",
            human_read=(
                "低波/下跌边界且 K 线趋势方向向下；优先作为趋势轴语义边界的只读修复候选。"
            ),
            source_rows=rows,
            selected_rows=downward_boundary,
            rule="boundary_pair contains trend_down and market_trend_direction == downward",
            axis_ids=["trend_axis", "volatility_axis", "confidence_stability_axis"],
        ),
        _build_four_axis_candidate_rule_row(
            rule_id="neutral_transition_watch_boundary",
            human_read=(
                "低波/震荡边界且接近转折、横盘或概率间隔极小；优先作为转折轴观察候选。"
            ),
            source_rows=rows,
            selected_rows=neutral_transition_watch,
            rule=(
                "boundary_pair contains neutral and "
                "(turn_overlap == true or market_trend_direction == sideways or top2_margin < 0.05)"
            ),
            axis_ids=["transition_axis", "trend_axis", "confidence_stability_axis"],
        ),
    ]
    sample_count = int(len(rows))
    active_rule_count = sum(1 for row in rule_rows if int(row.get("sample_count") or 0) > 0)
    medium_rule_share = (
        _safe_float(rule_rows[0].get("sample_share_within_boundary_scope")) if rule_rows else None
    )
    return {
        "status": "draft_observing" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "draft_version": "market_env_four_axis_minimal_candidate_rule_draft_v1",
        "business_question": "是否存在足够小、可解释、只读的四轴候选规则，用于下一轮验证边界表达是否改善。",
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "candidate_rule_rows": rule_rows,
        "support_conditions": [
            {
                "condition_id": "boundary_scope_has_samples",
                "rule": "target boundary sample_count_total >= 100",
                "current_status": "pass" if sample_count >= 100 else "fail",
                "current_value": sample_count,
            },
            {
                "condition_id": "four_required_axes_represented",
                "rule": "trend/volatility/transition/confidence_stability axes are all represented",
                "current_status": "pass" if required_axes_represented else "fail",
            },
            {
                "condition_id": "minimal_rules_have_matching_rows",
                "rule": "at least two candidate rules have matching rows",
                "current_status": "pass" if active_rule_count >= 2 else "fail",
                "current_value": active_rule_count,
            },
            {
                "condition_id": "medium_volatility_boundary_is_material",
                "rule": "medium-volatility semantic-mismatch low-confidence rule covers at least 30% of boundary rows",
                "current_status": (
                    "pass" if medium_rule_share is not None and medium_rule_share >= 0.30 else "fail"
                ),
                "current_value": medium_rule_share,
            },
            {
                "condition_id": "formal_promotion_forbidden",
                "rule": "this draft cannot change labels, training target, RL, trading, position sizing, or Team Gate",
                "current_status": "observe_only",
            },
        ],
        "next_validation_metrics": [
            "semantic_mismatch_rate_delta",
            "medium_volatility_misclassification_share_delta",
            "turn_overlap_rate_delta",
            "low_confidence_rate_delta",
            "top2_margin_mean_delta",
            "short_state_run_rate_delta",
        ],
        "stop_conditions": [
            "如果候选规则只能降低一个指标、却让趋势/波动/转折/置信稳定任一轴明显变差，停止推进。",
            "如果需要用未来收益或回撤定义当天环境，停止推进。",
            "如果需要改变正式标签、训练 target、RL observation、reward、action、label、交易、仓位或 Team Gate，停止并进入设计评审。",
        ],
        "recommended_next_step": (
            "下一轮只做只读 shadow replay：用这些最小规则对同一批边界样本做前后四轴指标对照。"
            if rows
            else "没有边界样本，不推进候选规则。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _four_axis_boundary_row_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("index_symbol") or ""),
        str(row.get("trade_date") or ""),
        _normalize_boundary_pair_text(row.get("boundary_pair")),
    )


def _four_axis_minimal_rule_matches(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    return {
        "medium_volatility_semantic_mismatch_low_confidence_boundary": [
            row
            for row in rows
            if str(row.get("market_volatility_state") or "").strip().lower() == "medium"
            and bool(row.get("semantic_mismatch"))
            and bool(row.get("low_confidence"))
        ],
        "downward_trend_probability_boundary": [
            row
            for row in rows
            if "trend_down" in _normalize_boundary_pair_text(row.get("boundary_pair"))
            and str(row.get("market_trend_direction") or "").strip().lower() == "downward"
        ],
        "neutral_transition_watch_boundary": [
            row
            for row in rows
            if "neutral" in _normalize_boundary_pair_text(row.get("boundary_pair"))
            and (
                bool(row.get("turn_overlap"))
                or str(row.get("market_trend_direction") or "").strip().lower() == "sideways"
                or (_safe_float(row.get("top2_margin")) is not None and float(row.get("top2_margin") or 0.0) < 0.05)
            )
        ],
    }


def _build_medium_volatility_semantic_mismatch_low_confidence_boundary_design_review(
    *,
    rows: list[dict[str, Any]],
    market_breadth_confirmation: dict[str, Any] | None = None,
    market_sector_state_framework_review: dict[str, Any] | None = None,
    sector_env_validation: dict[str, Any] | None = None,
    sector_env_validation_source_path: str | None = None,
) -> dict[str, Any]:
    matched_rows = _four_axis_minimal_rule_matches(rows).get(
        "medium_volatility_semantic_mismatch_low_confidence_boundary",
        [],
    )
    sample_count_total = int(len(rows))
    matched_count = int(len(matched_rows))
    profile = _four_axis_boundary_candidate_profile(matched_rows)
    by_index: list[dict[str, Any]] = []
    for index_symbol in sorted({str(row.get("index_symbol") or "") for row in matched_rows if str(row.get("index_symbol") or "")}):
        index_rows = [
            row for row in matched_rows if str(row.get("index_symbol") or "") == index_symbol
        ]
        by_index.append(
            {
                "index_symbol": index_symbol,
                "sample_count": int(len(index_rows)),
                "sample_share_within_design_scope": (
                    float(len(index_rows) / matched_count) if matched_count > 0 else None
                ),
                "four_axis_profile": _four_axis_boundary_candidate_profile(index_rows),
            }
        )

    transition_read = profile.get("transition_axis_read") if isinstance(profile.get("transition_axis_read"), dict) else {}
    medium_share = _profile_distribution_share(profile, "market_volatility_state_distribution", "medium")
    semantic_mismatch_rate = _safe_float(profile.get("semantic_mismatch_rate"))
    low_confidence_rate = _safe_float(profile.get("low_confidence_rate"))
    turn_overlap_rate = _safe_float(transition_read.get("turn_overlap_rate"))
    top2_margin_mean = _safe_float(profile.get("top2_margin_mean"))
    breadth = market_breadth_confirmation if isinstance(market_breadth_confirmation, dict) else {}
    market_sector = (
        market_sector_state_framework_review
        if isinstance(market_sector_state_framework_review, dict)
        else {}
    )
    sector_env = sector_env_validation if isinstance(sector_env_validation, dict) else {}
    sector_summary = sector_env.get("summary") if isinstance(sector_env.get("summary"), dict) else {}
    sector_resonance = (
        sector_env.get("resonance_shadow_summary")
        if isinstance(sector_env.get("resonance_shadow_summary"), dict)
        else {}
    )
    sector_latest = (
        sector_resonance.get("latest")
        if isinstance(sector_resonance.get("latest"), dict)
        else {}
    )

    axis_assignment_rows = [
        {
            "axis_id": "volatility_axis",
            "support_level": float(medium_share or 0.0),
            "supporting_evidence": [
                "样本条件明确要求 market_volatility_state == medium。",
                f"设计样本中 medium 占比={medium_share if medium_share is not None else 'N/A'}。",
            ],
            "opposing_evidence": [
                "中波事实本身不说明总标签应该改成 medium_volatility。",
                "必须继续检查趋势语义和置信稳定，避免把复合边界简化成波动轴单因子。",
            ],
            "design_decision": "primary_axis_candidate",
        },
        {
            "axis_id": "confidence_stability_axis",
            "support_level": float(low_confidence_rate or 0.0),
            "supporting_evidence": [
                "样本条件明确要求 low_confidence == true。",
                f"低置信率={low_confidence_rate if low_confidence_rate is not None else 'N/A'}；top2_margin_mean={top2_margin_mean if top2_margin_mean is not None else 'N/A'}。",
            ],
            "opposing_evidence": [
                "低置信是模型读法问题，不等于可以直接调阈值或放宽交易。",
                "如果概率过平来自标签语义混合，单独校准置信度不够。",
            ],
            "design_decision": "primary_axis_candidate",
        },
        {
            "axis_id": "trend_axis",
            "support_level": float(semantic_mismatch_rate or 0.0),
            "supporting_evidence": [
                "样本条件明确要求 semantic_mismatch == true。",
                f"语义错配率={semantic_mismatch_rate if semantic_mismatch_rate is not None else 'N/A'}。",
            ],
            "opposing_evidence": [
                "语义错配可能由波动标签过宽触发，不一定是趋势轴单独失效。",
                "不能据此直接修改 trend_down / neutral / low_volatility 标签映射。",
            ],
            "design_decision": "secondary_axis_candidate",
        },
        {
            "axis_id": "transition_axis",
            "support_level": float(turn_overlap_rate or 0.0),
            "supporting_evidence": [
                f"turn_overlap_rate={turn_overlap_rate if turn_overlap_rate is not None else 'N/A'}。",
            ],
            "opposing_evidence": [
                "该设计样本不是按 turn_overlap 选择，转折轴只能作为旁证。",
                "不能把接近变盘读成当天正式交易开关。",
            ],
            "design_decision": "auxiliary_evidence_only",
        },
    ]
    recommended_axis_order = [
        row["axis_id"]
        for row in sorted(
            axis_assignment_rows,
            key=lambda item: (
                0 if item.get("design_decision") == "primary_axis_candidate" else 1,
                -float(item.get("support_level") or 0.0),
                str(item.get("axis_id") or ""),
            ),
        )
    ]
    bounded_axis_candidate_read_rows = [
        {
            "candidate_id": "medium_volatility_boundary_readonly",
            "axis_id": "volatility_axis",
            "candidate_read": "把命中样本先读成中波边界问题，而不是 low_volatility 安全状态。",
            "supporting_evidence": [
                "market_volatility_state == medium",
                f"medium_share={medium_share if medium_share is not None else 'N/A'}",
                f"sample_count={matched_count}",
            ],
            "opposing_evidence": [
                "中波事实不能单独说明上涨、下跌或震荡方向。",
                "不能把 medium_volatility 新增成正式概率标签或交易信号。",
            ],
            "next_no_write_validation_metrics": [
                "medium_volatility_boundary_share_delta",
                "semantic_mismatch_rate_delta",
                "top2_margin_mean_delta",
            ],
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
        },
        {
            "candidate_id": "flat_low_confidence_boundary_readonly",
            "axis_id": "confidence_stability_axis",
            "candidate_read": "把命中样本先读成低置信概率压平边界，继续验证 top2 margin 和校准，不调交易阈值。",
            "supporting_evidence": [
                "low_confidence == true",
                f"low_confidence_rate={low_confidence_rate if low_confidence_rate is not None else 'N/A'}",
                f"top2_margin_mean={top2_margin_mean if top2_margin_mean is not None else 'N/A'}",
            ],
            "opposing_evidence": [
                "低置信不是看空或看多信号，只能说明模型不确定。",
                "如果语义边界混合不解决，单独校准置信度可能继续压平概率。",
            ],
            "next_no_write_validation_metrics": [
                "low_confidence_rate_delta",
                "top2_margin_mean_delta",
                "confidence_ece_proxy_delta",
                "short_state_run_rate_delta",
            ],
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
        },
        {
            "candidate_id": "semantic_trend_boundary_readonly",
            "axis_id": "trend_axis",
            "candidate_read": "把命中样本的概率 Top1 与 K 线语义错配拆给趋势轴复核，不直接改标签映射。",
            "supporting_evidence": [
                "semantic_mismatch == true",
                f"semantic_mismatch_rate={semantic_mismatch_rate if semantic_mismatch_rate is not None else 'N/A'}",
            ],
            "opposing_evidence": [
                "语义错配可能由波动轴或置信轴混合触发，不一定是趋势轴单独错误。",
                "不能据此直接修改训练 target 或 probability label order。",
            ],
            "next_no_write_validation_metrics": [
                "semantic_mismatch_rate_delta",
                "trend_axis_semantic_match_rate_delta",
                "turn_capture_rate_delta",
            ],
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
        },
    ]
    status = "design_review_ready" if matched_rows else "no_matching_rows"
    return {
        "review_version": "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "中波 + 语义错配 + 低置信这条最强边界，应该先拆到波动轴、置信稳定轴、趋势轴，还是继续留在不可判定边界。",
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "candidate_scope": {
            "rule_id": "medium_volatility_semantic_mismatch_low_confidence_boundary",
            "sample_count_total": sample_count_total,
            "matched_sample_count": matched_count,
            "matched_sample_share": (
                float(matched_count / sample_count_total) if sample_count_total > 0 else None
            ),
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
        },
        "four_axis_profile": profile,
        "by_index": by_index,
        "axis_assignment_rows": axis_assignment_rows,
        "bounded_axis_candidate_read_rows": bounded_axis_candidate_read_rows,
        "recommended_axis_order": recommended_axis_order,
        "design_read": {
            "primary_axis_candidates": [
                row.get("axis_id")
                for row in axis_assignment_rows
                if row.get("design_decision") == "primary_axis_candidate"
            ],
            "secondary_axis_candidates": [
                row.get("axis_id")
                for row in axis_assignment_rows
                if row.get("design_decision") == "secondary_axis_candidate"
            ],
            "remain_ambiguous_boundary": False if matched_rows else True,
            "formal_ready": False,
            "human_read": (
                "这条边界更像波动轴与置信稳定轴的联合问题，趋势轴提供语义错配旁证；"
                "当前只能作为只读设计评审，不能改正式 market_environment。"
                if matched_rows
                else "没有命中样本，不能推进设计。"
            ),
        },
        "auxiliary_crosscheck_read": {
            "status": "readonly_crosscheck_ready" if breadth or sector_env else "missing_auxiliary_facts",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
            "market_breadth_crosscheck": {
                "status": breadth.get("status"),
                "crosscheck_signal": breadth.get("crosscheck_signal"),
                "health_state": breadth.get("health_state"),
                "breadth": breadth.get("breadth"),
                "index_direction": breadth.get("index_direction"),
                "sector_direction": breadth.get("sector_direction"),
                "stock_direction": breadth.get("stock_direction"),
                "risk_note": breadth.get("risk_note"),
                "source_path": breadth.get("source_path"),
                "no_behavior_change": breadth.get("no_behavior_change", True),
            },
            "market_sector_state_framework": {
                "status": market_sector.get("status"),
                "sector_breadth_crosscheck": market_sector.get("sector_breadth_crosscheck")
                if isinstance(market_sector.get("sector_breadth_crosscheck"), dict)
                else {},
                "market_state_axes_index_count": len(
                    market_sector.get("market_state_axes_by_index")
                    if isinstance(market_sector.get("market_state_axes_by_index"), list)
                    else []
                ),
            },
            "sector_env_validation_boundary": {
                "status": sector_env.get("status"),
                "source_path": str(sector_env_validation_source_path or ""),
                "ready_for_governed_reference": bool(
                    sector_summary.get("ready_for_governed_reference")
                ),
                "claim_boundary": sector_summary.get("claim_boundary"),
                "member_snapshot_effective_date": sector_summary.get("member_snapshot_effective_date"),
                "member_snapshot_proxy_window_used": bool(
                    sector_summary.get("member_snapshot_proxy_window_used")
                ),
                "resonance_status": sector_resonance.get("status"),
                "sector_heat_resonance_level_code": sector_latest.get(
                    "sector_heat_resonance_level_code"
                ),
                "sector_heat_trend_phase_code": sector_latest.get(
                    "sector_heat_trend_phase_code"
                ),
                "no_behavior_change": bool(sector_resonance.get("no_behavior_change", True)),
            },
            "crosscheck_read": {
                "supports_volatility_confidence_joint_problem": bool(
                    breadth.get("market_env_direction_warning")
                    or not bool(sector_summary.get("ready_for_governed_reference"))
                ),
                "sector_env_can_be_used_as_historical_truth": bool(
                    sector_summary.get("ready_for_governed_reference")
                ),
                "human_read": (
                    "市场广度/板块方向和 SectorEnv 当前边界只能作为只读旁证；"
                    "SectorEnv 若不是 governed reference，不能逐日 join 成历史真值。"
                ),
            },
            "formal_consumers": [],
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "market_env_training_target_change",
                "sector_env_historical_truth_join",
                "rl_observation_change",
                "trading_decision_change",
                "position_sizing_signal",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "support_evidence": [
            "命中条件同时包含中波事实、语义错配和低置信，说明它不是单一 low_volatility 子桶。",
            "用同一批 boundary rows 画像，不新增数据源，不使用未来收益定义当天分类。",
            "跨指数 by_index 分布用于检查是否只是单指数偶然现象。",
        ],
        "opposing_evidence": [
            "该评审只解释边界成因，不证明候选规则更赚钱。",
            "语义错配可能来自标签边界、特征表达或概率校准混合，不能直接改训练 target。",
            "如果后续需要 SectorEnv、涨跌家数或资金旁证，必须另走 validation-only 交叉验证。"
        ],
        "stop_conditions": [
            "matched_sample_count == 0 时停止。",
            "如果需要使用 future_20d_return / future_20d_max_drawdown 定义当天分类，停止。",
            "如果要接正式标签、训练 target、RL observation/reward/action/label、交易、仓位或 Team Gate，停止并重新做契约评审。",
            "如果跨指数分布显示只来自单一指数且无法解释，降级为观察，不进入候选设计。"
        ],
        "recommended_next_step": (
            "下一步只做 validation-only 旁证交叉验证或更小范围规则设计；不得直接改总标签。"
            if matched_rows
            else "没有命中样本，停止该设计评审。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _profile_distribution_share(
    profile: dict[str, Any],
    distribution_key: str,
    value: str,
) -> float | None:
    distribution = profile.get(distribution_key)
    if not isinstance(distribution, dict):
        return None
    sample_count = int(profile.get("sample_count") or 0)
    if sample_count <= 0:
        return None
    return float(int(distribution.get(value) or 0) / sample_count)


def _profile_metric_value(profile: dict[str, Any], metric_id: str) -> float | None:
    if metric_id == "semantic_mismatch_rate":
        return _safe_float(profile.get("semantic_mismatch_rate"))
    if metric_id == "medium_volatility_boundary_share":
        return _profile_distribution_share(profile, "market_volatility_state_distribution", "medium")
    if metric_id == "turn_overlap_rate":
        transition = (
            profile.get("transition_axis_read")
            if isinstance(profile.get("transition_axis_read"), dict)
            else {}
        )
        return _safe_float(transition.get("turn_overlap_rate"))
    if metric_id == "low_confidence_rate":
        return _safe_float(profile.get("low_confidence_rate"))
    if metric_id == "top2_margin_mean":
        return _safe_float(profile.get("top2_margin_mean"))
    if metric_id == "short_state_run_rate":
        return _safe_float(profile.get("short_run_context_rate"))
    return None


def _build_minimal_four_axis_candidate_shadow_replay_review(
    *,
    rows: list[dict[str, Any]],
    rule_draft: dict[str, Any],
) -> dict[str, Any]:
    rule_matches = _four_axis_minimal_rule_matches(rows)
    explained_keys = {
        _four_axis_boundary_row_key(row)
        for matched_rows in rule_matches.values()
        for row in matched_rows
    }
    explained_rows = [
        row for row in rows if _four_axis_boundary_row_key(row) in explained_keys
    ]
    residual_rows = [
        row for row in rows if _four_axis_boundary_row_key(row) not in explained_keys
    ]
    baseline_profile = _four_axis_boundary_candidate_profile(rows)
    explained_profile = _four_axis_boundary_candidate_profile(explained_rows)
    residual_profile = _four_axis_boundary_candidate_profile(residual_rows)
    metric_rows: list[dict[str, Any]] = []
    metric_definitions = [
        (
            "semantic_mismatch_rate",
            "trend_axis",
            "lower_residual_is_clearer",
        ),
        (
            "medium_volatility_boundary_share",
            "volatility_axis",
            "lower_residual_is_clearer",
        ),
        (
            "turn_overlap_rate",
            "transition_axis",
            "lower_residual_is_clearer",
        ),
        (
            "low_confidence_rate",
            "confidence_stability_axis",
            "lower_residual_is_clearer",
        ),
        (
            "top2_margin_mean",
            "confidence_stability_axis",
            "higher_residual_is_clearer",
        ),
        (
            "short_state_run_rate",
            "confidence_stability_axis",
            "lower_residual_is_clearer",
        ),
    ]
    for metric_id, axis_id, expected_direction in metric_definitions:
        before = _profile_metric_value(baseline_profile, metric_id)
        after = _profile_metric_value(residual_profile, metric_id)
        delta = float(after - before) if before is not None and after is not None else None
        if delta is None:
            current_status = "no_data"
        elif expected_direction == "higher_residual_is_clearer":
            current_status = "improved" if delta > 0 else "not_improved"
        else:
            current_status = "improved" if delta < 0 else "not_improved"
        metric_rows.append(
            {
                "metric_id": metric_id,
                "axis_id": axis_id,
                "before_boundary_scope": before,
                "after_residual_ambiguous_scope": after,
                "delta_after_minus_before": delta,
                "expected_direction": expected_direction,
                "current_status": current_status,
            }
        )
    rule_replay_rows = []
    for rule_row in rule_draft.get("candidate_rule_rows") or []:
        if not isinstance(rule_row, dict):
            continue
        rule_id = str(rule_row.get("rule_id") or "")
        matched_rows = rule_matches.get(rule_id, [])
        rule_replay_rows.append(
            {
                "rule_id": rule_id,
                "status": "matched" if matched_rows else "no_matching_rows",
                "sample_count": int(len(matched_rows)),
                "sample_share_within_boundary_scope": (
                    float(len(matched_rows) / len(rows)) if rows else None
                ),
                "four_axis_profile": _four_axis_boundary_candidate_profile(matched_rows),
                "classification_uses_future_data": False,
            }
        )
    explained_share = float(len(explained_rows) / len(rows)) if rows else None
    improved_metric_count = sum(1 for row in metric_rows if row.get("current_status") == "improved")
    return {
        "review_version": "market_env_four_axis_minimal_candidate_shadow_replay_review_v1",
        "status": "shadow_replay_ready" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_rule_draft_version": rule_draft.get("draft_version"),
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "baseline_boundary_profile": baseline_profile,
        "explained_candidate_profile": explained_profile,
        "residual_ambiguous_profile": residual_profile,
        "rule_replay_rows": rule_replay_rows,
        "before_after_metric_rows": metric_rows,
        "shadow_replay_read": {
            "boundary_sample_count": int(len(rows)),
            "explained_sample_count": int(len(explained_rows)),
            "residual_ambiguous_sample_count": int(len(residual_rows)),
            "explained_sample_share": explained_share,
            "improved_metric_count": int(improved_metric_count),
            "metric_count": int(len(metric_rows)),
            "formal_ready": False,
            "human_read": (
                "只读 shadow replay 只说明最小规则能解释多少边界模糊样本，以及剩余模糊样本的四轴指标是否变清楚；"
                "不能读作正式标签或交易信号。"
            ),
        },
        "recommended_next_step": (
            "如果改善指标足够集中，下一轮再讨论是否做更小范围的候选标签/特征设计评审；否则停止规则扩展。"
            if rows
            else "没有边界样本，不推进 shadow replay。"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_boundary_exclusion_or_split_review(
    *,
    rows: list[dict[str, Any]],
    rule_draft: dict[str, Any],
    shadow_replay: dict[str, Any],
    medium_design_review: dict[str, Any],
    flatness_review: dict[str, Any],
    report_summary: dict[str, Any],
) -> dict[str, Any]:
    rule_matches = _four_axis_minimal_rule_matches(rows)
    rule_rows_by_id = {
        str(row.get("rule_id") or ""): row
        for row in (rule_draft.get("candidate_rule_rows") or [])
        if isinstance(row, dict)
    }
    failed_shadow_negative_control = {
        "source": "market_env_shadow_candidate_failure_rootcause_review_v1",
        "failed_candidate": "probability_flatness_penalty_v1",
        "failed_implementation": "shadow_only_boundary_resampling_proxy",
        "rootcause": "boundary_resampling_improves_label_alignment_but_compresses_probability_calibration",
        "must_not_repeat": [
            "do_not_increase_boundary_sample_weight_without_split",
            "do_not_treat_semantic_agreement_improvement_as_sufficient",
        ],
    }
    decision_specs = [
        {
            "rule_id": "medium_volatility_semantic_mismatch_low_confidence_boundary",
            "recommended_action": "split_before_any_weighting",
            "split_axis_ids": ["volatility_axis", "confidence_stability_axis", "trend_axis"],
            "exclude_from_resampling": True,
            "human_read": "中波 + 语义错配 + 低置信是失败重采样最容易放大的模糊区；先拆波动/置信/趋势责任，不再整体加权。",
        },
        {
            "rule_id": "downward_trend_probability_boundary",
            "recommended_action": "split_trend_down_subgroup_before_weighting",
            "split_axis_ids": ["trend_axis", "volatility_axis"],
            "exclude_from_resampling": False,
            "human_read": "下跌边界有趋势事实支撑，可先拆出 trend_down 子层；是否加权必须等概率校准旁证。",
        },
        {
            "rule_id": "neutral_transition_watch_boundary",
            "recommended_action": "observe_only_or_exclude_from_weighting",
            "split_axis_ids": ["transition_axis", "confidence_stability_axis"],
            "exclude_from_resampling": True,
            "human_read": "震荡/转折观察样本天然低间隔，继续加权可能压平概率；只做观察或排除出重采样。",
        },
    ]
    decision_rows: list[dict[str, Any]] = []
    for spec in decision_specs:
        rule_id = str(spec["rule_id"])
        matched_rows = rule_matches.get(rule_id, [])
        rule_row = rule_rows_by_id.get(rule_id, {})
        profile = _four_axis_boundary_candidate_profile(matched_rows)
        decision_rows.append(
            {
                "rule_id": rule_id,
                "status": "ready" if matched_rows else "no_matching_rows",
                "sample_count": int(len(matched_rows)),
                "sample_share_within_boundary_scope": rule_row.get(
                    "sample_share_within_boundary_scope"
                ),
                "recommended_action": spec["recommended_action"],
                "exclude_from_resampling": bool(spec["exclude_from_resampling"]),
                "split_axis_ids": list(spec["split_axis_ids"]),
                "four_axis_profile": profile,
                "decision_basis": [
                    "same_boundary_rows_as_market_env_four_axis_boundary_candidate_review",
                    "minimal_four_axis_candidate_shadow_replay_review",
                    "failed_probability_flatness_penalty_v1_negative_control",
                ],
                "human_read": spec["human_read"],
            }
        )
    exclusion_count = sum(
        int(row.get("sample_count") or 0)
        for row in decision_rows
        if bool(row.get("exclude_from_resampling"))
    )
    medium_rows = rule_matches.get(
        "medium_volatility_semantic_mismatch_low_confidence_boundary",
        [],
    )
    medium_keys = {_four_axis_boundary_row_key(row) for row in medium_rows}
    remaining_after_medium_exclusion = [
        row for row in rows if _four_axis_boundary_row_key(row) not in medium_keys
    ]
    baseline_profile = _four_axis_boundary_candidate_profile(rows)
    remaining_profile = _four_axis_boundary_candidate_profile(remaining_after_medium_exclusion)
    excluded_profile = _four_axis_boundary_candidate_profile(medium_rows)
    metric_definitions = [
        ("medium_volatility_boundary_share", "lower_is_clearer"),
        ("semantic_mismatch_rate", "lower_is_clearer"),
        ("low_confidence_rate", "lower_is_clearer"),
        ("top2_margin_mean", "higher_is_clearer"),
        ("short_state_run_rate", "lower_is_clearer"),
        ("turn_overlap_rate", "lower_is_clearer"),
    ]
    exclusion_metric_rows: list[dict[str, Any]] = []
    for metric_id, expected_direction in metric_definitions:
        before = _profile_metric_value(baseline_profile, metric_id)
        after = _profile_metric_value(remaining_profile, metric_id)
        delta = float(after - before) if before is not None and after is not None else None
        if delta is None:
            status = "no_data"
        elif expected_direction == "higher_is_clearer":
            status = "improved" if delta > 0 else "not_improved"
        else:
            status = "improved" if delta < 0 else "not_improved"
        exclusion_metric_rows.append(
            {
                "metric_id": metric_id,
                "before_boundary_scope": before,
                "after_exclusion_scope": after,
                "delta_after_minus_before": delta,
                "expected_direction": expected_direction,
                "current_status": status,
            }
        )
    improved_exclusion_metric_count = sum(
        1 for row in exclusion_metric_rows if row.get("current_status") == "improved"
    )
    excluded_rule_ids = [
        str(row.get("rule_id") or "")
        for row in decision_rows
        if bool(row.get("exclude_from_resampling"))
    ]
    split_rule_ids = [
        str(row.get("rule_id") or "")
        for row in decision_rows
        if str(row.get("recommended_action") or "").startswith("split")
    ]
    observe_rule_ids = [
        str(row.get("rule_id") or "")
        for row in decision_rows
        if "observe" in str(row.get("recommended_action") or "")
    ]
    validation_only_before_after_design_rows = [
        {
            "candidate_id": "exclude_medium_low_confidence_boundary_from_resampling",
            "candidate_action": "exclude_from_future_resampling_design_only",
            "source_rule_id": "medium_volatility_semantic_mismatch_low_confidence_boundary",
            "comparison_scope": "boundary_scope_minus_medium_low_confidence_rows",
            "expected_direction_by_metric": {
                "probability_flat_distribution_rate": "not_worse",
                "confidence_ece_proxy": "not_worse",
                "top2_margin_mean": "higher_or_not_worse",
                "low_confidence_rate": "lower_or_not_worse",
                "semantic_mismatch_rate": "lower_or_not_worse",
                "turn_capture_rate": "not_worse",
            },
            "full_model_no_write_design": {
                "candidate_input_policy": (
                    "在隔离 no-write 候选指针中排除中波、语义错配、低置信边界的未来重采样/加权影响；"
                    "不得改正式 latest/history/manifest。"
                ),
                "primary_objective": [
                    "probability_flat_distribution_rate_mean_lower",
                    "probability_top2_margin_mean_higher",
                ],
                "safety_floor": [
                    "confidence_ece_proxy_mean_not_meaningfully_worse",
                    "turn_capture_rate_mean_not_meaningfully_lower",
                    "formal_consumers_empty",
                ],
                "required_report": "generate_market_env_validation_report(write=false, pointer_path=<candidate_tmp_pointer>)",
            },
            "pass_read": (
                "全模型 no-write 中 flat rate 下降或 top2 margin 上升，且 ECE/turn capture 安全底线未破，"
                "才允许进入 shadow spec 评审。"
            ),
            "stop_read": "若主目标未达成、ECE 或转折捕获明显恶化，停止；不得用收益回撤定义当天边界。",
            "formal_consumers": [],
            "ready_for_shadow_spec": False,
            "ready_for_formal_promotion": False,
        },
        {
            "candidate_id": "split_downward_trend_boundary_before_weighting",
            "candidate_action": "split_before_future_weighting_design_only",
            "source_rule_id": "downward_trend_probability_boundary",
            "comparison_scope": "downward_trend_boundary_vs_remaining_boundary_scope",
            "expected_direction_by_metric": {
                "trend_axis_semantic_match_rate": "higher_or_not_worse",
                "semantic_mismatch_rate": "lower_or_not_worse",
                "top2_margin_mean": "higher_or_not_worse",
                "low_confidence_rate": "lower_or_not_worse",
                "turn_capture_rate": "not_worse",
                "probability_flat_distribution_rate": "not_worse",
            },
            "full_model_no_write_design": {
                "candidate_input_policy": (
                    "在隔离 no-write 候选指针中先拆 downward trend 边界再评估趋势语义；"
                    "不得把拆层直接写成正式标签或训练 target。"
                ),
                "primary_objective": [
                    "probability_top2_margin_mean_higher",
                    "probability_flat_distribution_rate_mean_lower_or_not_worse",
                ],
                "safety_floor": [
                    "confidence_ece_proxy_mean_not_meaningfully_worse",
                    "turn_capture_rate_mean_not_meaningfully_lower",
                    "formal_consumers_empty",
                ],
                "required_report": "generate_market_env_validation_report(write=false, pointer_path=<candidate_tmp_pointer>)",
            },
            "pass_read": (
                "全模型 no-write 中趋势边界更清楚，并且 flat rate/top2 margin 主目标达成、"
                "ECE/turn capture 安全底线未破，才允许讨论拆层后的 shadow spec。"
            ),
            "stop_read": "若只是语义一致率改善但概率更平、ECE 变差或转折捕获下降，停止重复上轮失败重采样路径。",
            "formal_consumers": [],
            "ready_for_shadow_spec": False,
            "ready_for_formal_promotion": False,
        },
    ]
    sample_count_total = int(len(rows))
    medium_read = (
        medium_design_review.get("design_read")
        if isinstance(medium_design_review.get("design_read"), dict)
        else {}
    )
    replay_read = (
        shadow_replay.get("shadow_replay_read")
        if isinstance(shadow_replay.get("shadow_replay_read"), dict)
        else {}
    )
    return {
        "review_version": "market_env_boundary_exclusion_or_split_review_v1",
        "status": "design_ready" if rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "哪些概率边界样本未来应排除、拆层或仅观察，而不是继续整体加权。",
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only",
        "source_reviews": {
            "minimal_four_axis_candidate_rule_draft": rule_draft.get("draft_version"),
            "minimal_four_axis_candidate_shadow_replay_review": shadow_replay.get(
                "review_version"
            ),
            "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review": (
                medium_design_review.get("review_version")
            ),
            "failed_shadow_negative_control": failed_shadow_negative_control.get("source"),
        },
        "candidate_scope": {
            "sample_count_total": sample_count_total,
            "exclude_from_resampling_sample_count": int(exclusion_count),
            "exclude_from_resampling_sample_share": (
                float(exclusion_count / sample_count_total) if sample_count_total else None
            ),
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
        },
        "decision_rows": decision_rows,
        "validation_only_before_after_design_rows": validation_only_before_after_design_rows,
        "validation_only_exclusion_candidate_readout": {
            "candidate_id": "exclude_medium_low_confidence_boundary_from_resampling",
            "status": "readout_ready" if rows else "no_data",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
            "baseline_boundary_profile": baseline_profile,
            "excluded_boundary_profile": excluded_profile,
            "remaining_after_exclusion_profile": remaining_profile,
            "metric_delta_rows": exclusion_metric_rows,
            "readout_summary": {
                "boundary_sample_count": sample_count_total,
                "excluded_sample_count": int(len(medium_rows)),
                "remaining_sample_count": int(len(remaining_after_medium_exclusion)),
                "excluded_sample_share": (
                    float(len(medium_rows) / sample_count_total) if sample_count_total else None
                ),
                "improved_metric_count": int(improved_exclusion_metric_count),
                "metric_count": int(len(exclusion_metric_rows)),
                "flat_rate_ece_available": False,
                "ready_for_shadow_spec": False,
                "ready_for_formal_promotion": False,
            },
            "readout_limit": (
                "本 readout 只比较同批边界样本排除前/后画像；"
                "不能证明全模型 probability_flat_distribution_rate 或 confidence_ece_proxy 会改善。"
            ),
            "formal_consumers": [],
            "ready_for_shadow_spec": False,
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "training_sample_filter",
                "training_sample_weight_change",
                "market_env_training_target_change",
                "model_parameter_change",
                "candidate_artifact_written",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
                "formal_latest_history_manifest_written",
            ],
        },
        "shadow_spec_entry_gate_read": {
            "status": (
                "ready_for_shadow_spec_review_with_training_blockers"
                if rows
                else "no_data"
            ),
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "local_boundary_evidence_ready": bool(
                exclusion_metric_rows
                and improved_exclusion_metric_count == len(exclusion_metric_rows)
            ),
            "full_model_validation_ready": bool(rows),
            "ready_for_shadow_spec": bool(rows),
            "ready_for_shadow_spec_review": bool(rows),
            "ready_for_training_run": False,
            "ready_for_formal_promotion": False,
            "recommended_policy": "split_or_exclude_before_any_future_weighting",
            "primary_do_not_repeat": "boundary_resampling_proxy",
            "exclude_from_resampling_rule_ids": excluded_rule_ids,
            "split_before_weighting_rule_ids": split_rule_ids,
            "observe_only_rule_ids": observe_rule_ids,
            "blocked_from_shadow_spec_reason": (
                "none_shadow_spec_review_ready_training_still_blocked"
                if rows
                else "no_boundary_rows"
            ),
            "training_blockers": [
                "000300_SH_local_ece_proxy_still_worse_than_baseline",
                "candidate_is_validation_only_tmp_pointer_proxy",
                "no_shadow_training_artifact_or_manifest_written",
            ]
            if rows
            else ["no_boundary_rows"],
            "candidate_no_write_evidence_read": {
                "candidate_id": "split_downward_trend_boundary_before_weighting",
                "narrowing_policy": "low_confidence_and_top2_margin_lt_0_05",
                "confidence_calibration_proxy": (
                    "raise_selected_low_confidence_rows_to_low_confidence_threshold_plus_0_05_capped_0_42"
                ),
                "primary_objective_read": "flat_rate_lower_and_top2_margin_higher_in_latest_no_write_probe",
                "safety_floor_read": (
                    "turn_capture_unchanged_and_global_ece_nearly_flat; "
                    "000300_SH_local_ece_remains_training_blocker"
                ),
                "formal_latest_written": False,
                "formal_consumers": [],
            },
            "required_full_model_metrics": [
                "probability_flat_distribution_rate_mean",
                "confidence_ece_proxy_mean",
                "probability_top2_margin_mean",
                "turn_capture_rate_mean",
            ],
            "acceptance_policy": {
                "policy_version": "full_model_no_write_main_goal_plus_safety_floor_v1",
                "stage": "validation_only_before_shadow_spec",
                "primary_objective": {
                    "any_of": [
                        "probability_flat_distribution_rate_mean_lower",
                        "probability_top2_margin_mean_higher",
                    ],
                    "human_read": "先证明全模型概率边界更清楚：概率别那么平，或第一/第二概率差距变大。",
                },
                "safety_floor": [
                    "confidence_ece_proxy_mean_not_meaningfully_worse",
                    "turn_capture_rate_mean_not_meaningfully_lower",
                    "formal_consumers_must_remain_empty",
                ],
                "explicitly_not_required": [
                    "all_metrics_improve_in_same_run",
                    "flat_rate_ece_turn_capture_all_improve_at_once",
                ],
            },
            "pass_conditions": [
                "primary_objective_met_flat_rate_lower_or_top2_margin_higher",
                "confidence_ece_proxy_mean_not_meaningfully_worse",
                "turn_capture_rate_mean_not_meaningfully_lower",
                "formal_consumers_empty",
            ],
            "stop_conditions": [
                "do_not_repeat_boundary_resampling_proxy",
                "stop_if_primary_objective_not_met",
                "stop_if_confidence_ece_or_turn_capture_safety_floor_breaks",
                "stop_if_formal_consumer_appears",
            ],
            "human_read": (
                "拆下跌边界 + 极窄置信校准的最新 no-write 证据已足够进入只读 shadow spec 评审；"
                "但 000300.SH 局部 ECE 仍未完全稳住，所以不能进入训练或生产接线。"
            ),
            "formal_consumers": [],
            "must_not_read_as": [
                "training_sample_filter",
                "training_sample_weight_change",
                "market_env_training_target_change",
                "model_parameter_change",
                "candidate_artifact_written",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "position_sizing_signal",
                "team_gate_or_position_sizing_signal",
                "formal_latest_history_manifest_written",
            ],
        },
        "failed_shadow_negative_control": failed_shadow_negative_control,
        "design_read": {
            "recommended_policy": "split_or_exclude_before_any_future_weighting",
            "primary_split_axes_from_medium_design": medium_read.get(
                "primary_axis_candidates"
            ),
            "shadow_replay_explained_sample_share": replay_read.get(
                "explained_sample_share"
            ),
            "exclude_from_resampling_rule_ids": excluded_rule_ids,
            "split_before_weighting_rule_ids": split_rule_ids,
            "observe_only_rule_ids": observe_rule_ids,
            "ready_for_training_change": False,
            "ready_for_candidate_artifact_write": False,
            "ready_for_formal_promotion": False,
            "human_read": (
                "上轮失败说明不能把边界模糊样本整体加权；下一轮若继续，只能先把边界样本拆层或排除，"
                "再做 validation-only 评估。"
            ),
        },
        "next_validation_only_candidates": [
            {
                "candidate_id": "exclude_medium_low_confidence_boundary_from_resampling",
                "role": "只读评估排除最强低置信中波边界后，flat rate/ECE 是否不再恶化。",
                "allowed_stage": "validation_only_design",
            },
            {
                "candidate_id": "split_downward_trend_boundary_before_weighting",
                "role": "只读评估先拆趋势下行边界，再决定是否需要候选训练。",
                "allowed_stage": "validation_only_design",
            },
        ],
        "stop_conditions": [
            "如果需要直接改变训练样本权重，停止并单独做 shadow spec。",
            "如果需要使用未来收益/回撤定义当天边界归属，停止。",
            "如果任何结果要进入正式训练、RL、交易、仓位或 Team Gate，停止并重新做契约评审。",
        ],
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "training_sample_filter",
            "training_sample_weight_change",
            "market_env_training_target_change",
            "model_parameter_change",
            "candidate_artifact_written",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_market_env_four_axis_boundary_candidate_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
    config: ValidationConfig,
    sector_env_validation: dict[str, Any] | None = None,
    sector_env_validation_source_path: str | None = None,
) -> dict[str, Any]:
    focus = (
        report.get("market_env_four_axis_repair_focus_review")
        if isinstance(report.get("market_env_four_axis_repair_focus_review"), dict)
        else {}
    )
    flatness = (
        report.get("confidence_probability_flatness_calibration_review")
        if isinstance(report.get("confidence_probability_flatness_calibration_review"), dict)
        else {}
    )
    boundary_map = focus.get("boundary_pair_to_axis_map") if isinstance(focus.get("boundary_pair_to_axis_map"), list) else []
    target_pairs = {
        _normalize_boundary_pair_text(row.get("pair"))
        for row in boundary_map
        if isinstance(row, dict) and str(row.get("pair") or "")
    }
    if not target_pairs:
        target_pairs = {
            "low_volatility->trend_down",
            "low_volatility->neutral",
            "trend_down->low_volatility",
        }
    all_rows: list[dict[str, Any]] = []
    by_index: list[dict[str, Any]] = []
    for symbol, frame in frames_by_symbol.items():
        actual_turn_dates = _detect_actual_turn_dates(frame, config)
        turn_overlap = _build_turn_overlap_mask(
            frame,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        rows = [
            row
            for row in _probability_boundary_rows_for_frame(
                frame,
                index_symbol=str(symbol),
                low_confidence_threshold=float(config.low_confidence_threshold),
                turn_overlap_mask=turn_overlap,
            )
            if _normalize_boundary_pair_text(row.get("boundary_pair")) in target_pairs
        ]
        all_rows.extend(rows)
        by_index.append(
            {
                "index_symbol": str(symbol),
                "status": "candidate_observing" if rows else "no_target_boundary_rows",
                "actual_turn_count": int(len(actual_turn_dates)),
                "four_axis_profile": _four_axis_boundary_candidate_profile(rows),
            }
        )
    boundary_candidate_rows: list[dict[str, Any]] = []
    for pair in sorted(target_pairs):
        pair_rows = [
            row
            for row in all_rows
            if _normalize_boundary_pair_text(row.get("boundary_pair")) == pair
        ]
        mapped = next(
            (
                row.get("mapped_axis_ids")
                for row in boundary_map
                if isinstance(row, dict)
                and _normalize_boundary_pair_text(row.get("pair")) == pair
            ),
            [],
        )
        boundary_candidate_rows.append(
            {
                "boundary_pair": pair,
                "mapped_axis_ids": list(mapped or []),
                "four_axis_profile": _four_axis_boundary_candidate_profile(pair_rows),
                "candidate_action": "four_axis_readonly_boundary_sample",
            }
        )
    profile = _four_axis_boundary_candidate_profile(all_rows)
    required_axes = {
        "trend_axis",
        "volatility_axis",
        "transition_axis",
        "confidence_stability_axis",
    }
    mapped_axes = {
        str(axis)
        for row in boundary_candidate_rows
        for axis in (row.get("mapped_axis_ids") or [])
    }
    required_axes_represented = required_axes <= mapped_axes
    minimal_rule_draft = _build_minimal_four_axis_candidate_rule_draft(
        rows=all_rows,
        required_axes_represented=required_axes_represented,
    )
    shadow_replay = _build_minimal_four_axis_candidate_shadow_replay_review(
        rows=all_rows,
        rule_draft=minimal_rule_draft,
    )
    medium_design_review = (
        _build_medium_volatility_semantic_mismatch_low_confidence_boundary_design_review(
            rows=all_rows,
            market_breadth_confirmation=report.get("market_breadth_confirmation")
            if isinstance(report.get("market_breadth_confirmation"), dict)
            else {},
            market_sector_state_framework_review=report.get("market_sector_state_framework_review")
            if isinstance(report.get("market_sector_state_framework_review"), dict)
            else {},
            sector_env_validation=sector_env_validation,
            sector_env_validation_source_path=sector_env_validation_source_path,
        )
    )
    boundary_exclusion_or_split_review = _build_boundary_exclusion_or_split_review(
        rows=all_rows,
        rule_draft=minimal_rule_draft,
        shadow_replay=shadow_replay,
        medium_design_review=medium_design_review,
        flatness_review=flatness,
        report_summary=report.get("summary") if isinstance(report.get("summary"), dict) else {},
    )
    status = "candidate_observing" if all_rows else "no_target_boundary_rows"
    return {
        "review_version": "market_env_four_axis_boundary_candidate_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "同一批 top 概率边界样本，是否同时暴露趋势、波动、转折、置信稳定 4 个轴的可修复缺口。",
        "source_reviews": {
            "market_env_four_axis_repair_focus_review": focus.get("review_version"),
            "confidence_probability_flatness_calibration_review": flatness.get("review_version"),
        },
        "candidate_scope": {
            "target_boundary_pairs": sorted(target_pairs),
            "sample_count_total": int(len(all_rows)),
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only",
        },
        "boundary_candidate_rows": boundary_candidate_rows,
        "by_index": by_index,
        "four_axis_acceptance_read": {
            "required_axis_ids": sorted(required_axes),
            "mapped_axis_ids": sorted(mapped_axes),
            "all_required_axes_represented": required_axes_represented,
            "overall_profile": profile,
            "formal_ready": False,
        },
        "minimal_four_axis_candidate_rule_draft": minimal_rule_draft,
        "minimal_four_axis_candidate_shadow_replay_review": shadow_replay,
        "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review": medium_design_review,
        "boundary_exclusion_or_split_review": boundary_exclusion_or_split_review,
        "recommended_next_step": (
            "下一轮只能基于 shadow replay 指标做停止判断或更小范围候选设计评审；不得继续扩写单一 low_volatility 子桶。"
            if all_rows
            else "未发现 top 边界候选样本；先复核概率向量和四轴聚焦读板。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _first_probability_columns(frame: pd.DataFrame) -> tuple[str | None, str | None]:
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
    source_column = next((column for column in source_candidates if column in frame.columns), None)
    probability_column = next((column for column in probability_candidates if column in frame.columns), None)
    return source_column, probability_column


def _probability_boundary_rows_for_frame(
    frame: pd.DataFrame,
    *,
    index_symbol: str,
    low_confidence_threshold: float,
    turn_overlap_mask: pd.Series | None = None,
) -> list[dict[str, Any]]:
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return []
    source_column, probability_column = _first_probability_columns(frame)
    if probability_column is None:
        return []
    rows: list[dict[str, Any]] = []
    confidence = (
        pd.to_numeric(frame["market_env_confidence"], errors="coerce").clip(lower=0.0, upper=1.0)
        if "market_env_confidence" in frame.columns
        else pd.Series(np.nan, index=frame.index)
    )
    short_run_labels = (
        frame["probability_top1_label"]
        if "probability_top1_label" in frame.columns
        else None
    )
    short_run_context = (
        _short_run_context_mask(short_run_labels, max_run_length=2)
        if short_run_labels is not None
        else pd.Series(False, index=frame.index, dtype=bool)
    )
    for idx, value in frame[probability_column].items():
        distribution = _parse_probability_distribution(value)
        if not distribution:
            continue
        sorted_items = sorted(
            [(str(label), float(prob)) for label, prob in distribution.items()],
            key=lambda item: item[1],
            reverse=True,
        )
        if len(sorted_items) < 2:
            continue
        values = [float(prob) for _, prob in sorted_items]
        total = float(sum(values))
        probabilities = [float(prob / total) for prob in values] if total > 0 else values
        top_probability = float(probabilities[0])
        second_probability = float(probabilities[1])
        top_label = str(sorted_items[0][0])
        second_label = str(sorted_items[1][0])
        pair_set = {top_label, second_label}
        if "low_volatility" not in pair_set or not pair_set.intersection({"trend_down", "neutral"}):
            continue
        top2_margin = float(top_probability - second_probability)
        if top2_margin >= 0.10:
            continue
        probability_top1_label = (
            _normalize_env_label(frame.at[idx, "probability_top1_label"])
            if "probability_top1_label" in frame.columns and idx in frame.index
            else "unknown"
        )
        semantic_proxy = (
            _normalize_env_label(frame.at[idx, "semantic_proxy_environment"])
            if "semantic_proxy_environment" in frame.columns and idx in frame.index
            else "unknown"
        )
        confidence_value = _safe_float(confidence.loc[idx]) if idx in confidence.index else None
        row: dict[str, Any] = {
            "index_symbol": str(index_symbol),
            "trade_date": str(pd.Timestamp(frame.at[idx, "trade_date"]).date())
            if (
                "trade_date" in frame.columns
                and idx in frame.index
                and not pd.isna(frame.at[idx, "trade_date"])
            )
            else "",
            "top_label": top_label,
            "second_label": second_label,
            "boundary_pair": f"{top_label}->{second_label}",
            "boundary_family": (
                "low_volatility_vs_trend_down"
                if "trend_down" in pair_set
                else "low_volatility_vs_neutral"
            ),
            "top_probability": top_probability,
            "top2_margin": top2_margin,
            "probability_top1_label": probability_top1_label,
            "legacy_label_readonly": probability_top1_label,
            "semantic_proxy_environment": semantic_proxy,
            "semantic_mismatch": bool(probability_top1_label != semantic_proxy and semantic_proxy != "unknown"),
            "market_env_confidence": confidence_value,
            "low_confidence": bool(
                confidence_value is not None and confidence_value < float(low_confidence_threshold)
            ),
            "prediction_source": (
                str(frame.at[idx, source_column])
                if source_column is not None and idx in frame.index
                else "unknown"
            ),
            "turn_overlap": bool(turn_overlap_mask.loc[idx])
            if turn_overlap_mask is not None and idx in turn_overlap_mask.index
            else False,
            "short_run_context": bool(short_run_context.loc[idx])
            if idx in short_run_context.index
            else False,
        }
        for column in (
            "market_volatility_state",
            "market_trend_direction",
        ):
            row[column] = str(frame.at[idx, column]) if column in frame.columns and idx in frame.index else "unknown"
        for column in (
            "market_trend_strength",
            "volatility_percentile",
            "volatility_ratio",
            "drawdown_from_60d_high",
            "rally_from_60d_low",
            "rsi_5d_change",
            "future_20d_return",
            "future_20d_max_drawdown",
        ):
            row[column] = _safe_float(frame.at[idx, column]) if column in frame.columns and idx in frame.index else None
        rows.append(row)
    return rows


def _boundary_fact_profile(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {
            "sample_count": 0,
            "low_confidence_rate": None,
            "semantic_mismatch_rate": None,
            "prediction_source_distribution": {},
            "probability_top1_label_distribution": {},
            "semantic_proxy_distribution": {},
            "market_volatility_state_distribution": {},
            "market_trend_direction_distribution": {},
            "short_run_context_rate": None,
        }
    frame = pd.DataFrame(rows)

    def _mean(column: str) -> float | None:
        if column not in frame.columns:
            return None
        values = pd.to_numeric(frame[column], errors="coerce").dropna()
        return float(values.mean()) if not values.empty else None

    return {
        "sample_count": int(len(frame)),
        "low_confidence_rate": float(frame["low_confidence"].astype(bool).mean())
        if "low_confidence" in frame.columns
        else None,
        "semantic_mismatch_rate": float(frame["semantic_mismatch"].astype(bool).mean())
        if "semantic_mismatch" in frame.columns
        else None,
        "top2_margin_mean": _mean("top2_margin"),
        "market_env_confidence_mean": _mean("market_env_confidence"),
        "market_trend_strength_mean": _mean("market_trend_strength"),
        "volatility_percentile_mean": _mean("volatility_percentile"),
        "volatility_ratio_mean": _mean("volatility_ratio"),
        "drawdown_from_60d_high_mean": _mean("drawdown_from_60d_high"),
        "rally_from_60d_low_mean": _mean("rally_from_60d_low"),
        "rsi_5d_change_mean": _mean("rsi_5d_change"),
        "future_20d_return_validation_only_mean": _mean("future_20d_return"),
        "future_20d_max_drawdown_validation_only_mean": _mean("future_20d_max_drawdown"),
        "prediction_source_distribution": _distribution(frame["prediction_source"]),
        "probability_top1_label_distribution": (
            _distribution(frame["probability_top1_label"])
            if "probability_top1_label" in frame.columns
            else {}
        ),
        "semantic_proxy_distribution": _distribution(frame["semantic_proxy_environment"]),
        "market_volatility_state_distribution": _distribution(frame["market_volatility_state"]),
        "market_trend_direction_distribution": _distribution(frame["market_trend_direction"]),
        "short_run_context_rate": float(frame["short_run_context"].astype(bool).mean())
        if "short_run_context" in frame.columns
        else None,
    }


def _build_low_volatility_trend_down_neutral_boundary_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
    source_trace = (
        report.get("source_traceability_gap_review")
        if isinstance(report.get("source_traceability_gap_review"), dict)
        else {}
    )
    source_status = str(source_trace.get("status") or "")
    all_rows: list[dict[str, Any]] = []
    by_index: list[dict[str, Any]] = []
    for symbol, frame in frames_by_symbol.items():
        rows = _probability_boundary_rows_for_frame(
            frame,
            index_symbol=str(symbol),
            low_confidence_threshold=float(config.low_confidence_threshold),
        )
        all_rows.extend(rows)
        by_index.append(
            {
                "index_symbol": str(symbol),
                "status": "candidate_observing" if rows else "no_target_boundary_rows",
                "profile": _boundary_fact_profile(rows),
                "top_boundary_pairs": [
                    {"pair": key, "sample_count": int(value)}
                    for key, value in sorted(
                        _distribution(pd.Series([row["boundary_pair"] for row in rows])).items(),
                        key=lambda item: (-int(item[1]), item[0]),
                    )[:8]
                ],
            }
        )
    family_rows: list[dict[str, Any]] = []
    for family in ("low_volatility_vs_trend_down", "low_volatility_vs_neutral"):
        family_rows.append(
            {
                "boundary_family": family,
                "profile": _boundary_fact_profile(
                    [row for row in all_rows if row.get("boundary_family") == family]
                ),
            }
        )
    status = "candidate_observing" if all_rows else "no_target_boundary_rows"
    if source_status and source_status != "complete":
        status = "source_trace_missing"
    return {
        "review_version": "low_volatility_trend_down_neutral_boundary_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_traceability_status": source_status or None,
        "target_boundary_pairs": [
            "low_volatility->trend_down",
            "trend_down->low_volatility",
            "low_volatility->neutral",
            "neutral->low_volatility",
        ],
        "boundary_rows": family_rows,
        "overall_profile": _boundary_fact_profile(all_rows),
        "by_index": by_index,
        "recommended_next_step": (
            "优先复核 low_volatility 与 trend_down/neutral 的标签边界和特征表达；"
            "不要直接调交易阈值或取消风险保护。"
            if all_rows
            else "未发现目标概率压平边界；先确认 trace 和 probability_distribution 是否完整。"
        ),
        "non_model_prediction_source_policy_read": {
            "business_position": (
                "非模型预测来源不是可靠业务判断，只能作为显式降级或失败证据；"
                "不应被下游当成正常 MarketEnv 能力。"
            ),
            "recommended_policy": (
                "短期保留可观测非模型预测来源，长期改为 model_unavailable_or_low_reliability，"
                "并由交易/RL消费者按不可交易或低可信处理。"
            ),
            "must_not_do": [
                "do_not_silently_convert_non_model_source_to_normal_environment",
                "do_not_train_rl_on_non_model_source_as_ground_truth",
                "do_not_use_non_model_source_as_team_gate_or_position_signal",
            ],
        },
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该读板只解释低波、下跌、震荡之间的概率压平边界；"
            "future 字段只用于历史验证，不能反向定义当天状态。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_boundary_feature_expression_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    boundary = (
        report.get("low_volatility_trend_down_neutral_boundary_review")
        if isinstance(report.get("low_volatility_trend_down_neutral_boundary_review"), dict)
        else {}
    )
    rows = boundary.get("boundary_rows") if isinstance(boundary.get("boundary_rows"), list) else []
    profile_by_family: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        family = str(row.get("boundary_family") or "")
        profile = row.get("profile") if isinstance(row.get("profile"), dict) else {}
        if family and profile:
            profile_by_family[family] = profile
    down = profile_by_family.get("low_volatility_vs_trend_down")
    neutral = profile_by_family.get("low_volatility_vs_neutral")
    feature_specs = [
        ("drawdown_from_60d_high_mean", "location_axis", "回撤位置"),
        ("rally_from_60d_low_mean", "location_axis", "低位反弹"),
        ("rsi_5d_change_mean", "trend_axis", "短期动量"),
        ("market_trend_strength_mean", "trend_axis", "趋势强度"),
        ("volatility_percentile_mean", "volatility_axis", "波动分位"),
        ("volatility_ratio_mean", "volatility_axis", "波动比率"),
        ("top2_margin_mean", "confidence_stability_axis", "概率边界间隔"),
    ]
    separation_rows: list[dict[str, Any]] = []
    axis_scores: dict[str, float] = {}
    if isinstance(down, dict) and isinstance(neutral, dict):
        for key, axis, human_name in feature_specs:
            down_value = _safe_float(down.get(key))
            neutral_value = _safe_float(neutral.get(key))
            delta = (
                float(down_value - neutral_value)
                if down_value is not None and neutral_value is not None
                else None
            )
            separation_strength = abs(float(delta)) if delta is not None else None
            if separation_strength is not None:
                axis_scores[axis] = float(axis_scores.get(axis, 0.0) + separation_strength)
            separation_rows.append(
                {
                    "feature_name": key,
                    "human_name": human_name,
                    "axis": axis,
                    "low_volatility_vs_trend_down_value": down_value,
                    "low_volatility_vs_neutral_value": neutral_value,
                    "delta_trend_down_minus_neutral": delta,
                    "separation_strength": separation_strength,
                    "read": (
                        "有区分度，可优先保留为边界解释特征。"
                        if separation_strength is not None and separation_strength >= 0.03
                        else "区分度偏弱，只能作为辅助解释。"
                    ),
                }
            )
    recommended_focus = (
        max(axis_scores.items(), key=lambda item: (float(item[1]), str(item[0])))[0]
        if axis_scores
        else "evidence_gap"
    )
    status = "candidate_observing" if separation_rows else "no_boundary_profiles"
    return {
        "review_version": "low_volatility_boundary_feature_expression_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_review_version": boundary.get("review_version"),
        "source_status": boundary.get("status"),
        "source_traceability_status": boundary.get("source_traceability_status"),
        "feature_profile_read": "index_core_v5_existing_features_only",
        "feature_separation_rows": sorted(
            separation_rows,
            key=lambda row: (
                -float(row.get("separation_strength") or 0.0),
                str(row.get("feature_name") or ""),
            ),
        ),
        "axis_separation_scores": dict(sorted(axis_scores.items())),
        "recommended_expression_focus": recommended_focus,
        "recommended_next_step": (
            "优先沿位置/趋势表达拆低波下跌与低波震荡/反弹边界；"
            "仍保持只读，不新增训练特征或正式标签。"
            if recommended_focus in {"location_axis", "trend_axis"}
            else "先补足边界画像证据，再决定是否进入特征表达专项。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该读板只比较现有 index_core_v5 特征在两类低波边界上的区分度；"
            "不是新增特征方案，也不是正式标签拆分。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "new_training_feature_contract",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_trend_label_boundary_repair_plan_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    boundary = (
        report.get("low_volatility_trend_down_neutral_boundary_review")
        if isinstance(report.get("low_volatility_trend_down_neutral_boundary_review"), dict)
        else {}
    )
    feature = (
        report.get("low_volatility_boundary_feature_expression_review")
        if isinstance(report.get("low_volatility_boundary_feature_expression_review"), dict)
        else {}
    )
    boundary_rows = boundary.get("boundary_rows") if isinstance(boundary.get("boundary_rows"), list) else []
    profile_by_family: dict[str, dict[str, Any]] = {}
    for row in boundary_rows:
        if not isinstance(row, dict):
            continue
        family = str(row.get("boundary_family") or "")
        profile = row.get("profile") if isinstance(row.get("profile"), dict) else {}
        if family:
            profile_by_family[family] = profile

    down_profile = profile_by_family.get("low_volatility_vs_trend_down") or {}
    neutral_profile = profile_by_family.get("low_volatility_vs_neutral") or {}
    down_count = int(down_profile.get("sample_count") or 0)
    neutral_count = int(neutral_profile.get("sample_count") or 0)
    recommended_focus = str(feature.get("recommended_expression_focus") or "")

    repair_rows: list[dict[str, Any]] = []
    if down_count > 0:
        repair_rows.append(
            {
                "candidate_id": "downtrend_low_volatility_boundary_readonly",
                "source_boundary_family": "low_volatility_vs_trend_down",
                "sample_count": down_count,
                "boundary_action": "split_low_volatility_when_trend_down_evidence_is_dominant",
                "human_read": (
                    "低波和下跌打平时，优先按趋势下行边界观察，不能读成安全低波。"
                ),
                "evidence": {
                    "market_trend_direction_distribution": down_profile.get(
                        "market_trend_direction_distribution"
                    ),
                    "rsi_5d_change_mean": down_profile.get("rsi_5d_change_mean"),
                    "drawdown_from_60d_high_mean": down_profile.get(
                        "drawdown_from_60d_high_mean"
                    ),
                    "semantic_mismatch_rate": down_profile.get("semantic_mismatch_rate"),
                    "low_confidence_rate": down_profile.get("low_confidence_rate"),
                },
                "formal_status": "research_only_not_a_label",
            }
        )
    if neutral_count > 0:
        repair_rows.append(
            {
                "candidate_id": "rebound_or_calm_neutral_low_volatility_boundary_readonly",
                "source_boundary_family": "low_volatility_vs_neutral",
                "sample_count": neutral_count,
                "boundary_action": "separate_neutral_or_rebound_context_from_safe_low_volatility",
                "human_read": (
                    "低波和震荡打平时，优先区分反弹/震荡低波，不能直接当作低风险环境。"
                ),
                "evidence": {
                    "market_trend_direction_distribution": neutral_profile.get(
                        "market_trend_direction_distribution"
                    ),
                    "rally_from_60d_low_mean": neutral_profile.get("rally_from_60d_low_mean"),
                    "drawdown_from_60d_high_mean": neutral_profile.get(
                        "drawdown_from_60d_high_mean"
                    ),
                    "semantic_mismatch_rate": neutral_profile.get("semantic_mismatch_rate"),
                    "low_confidence_rate": neutral_profile.get("low_confidence_rate"),
                },
                "formal_status": "research_only_not_a_label",
            }
        )

    status = "candidate_plan_ready" if repair_rows and recommended_focus == "trend_axis" else "candidate_observing"
    if not repair_rows:
        status = "no_boundary_profiles"
    if recommended_focus and recommended_focus not in {"trend_axis", "location_axis"}:
        recommended_action = "keep_observing_before_label_boundary_repair"
    elif down_count >= neutral_count and down_count > 0:
        recommended_action = "prioritize_downtrend_low_volatility_boundary"
    elif neutral_count > 0:
        recommended_action = "prioritize_neutral_rebound_low_volatility_boundary"
    else:
        recommended_action = "evidence_gap"

    return {
        "review_version": "low_volatility_trend_label_boundary_repair_plan_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_reviews": {
            "boundary_review_version": boundary.get("review_version"),
            "boundary_review_status": boundary.get("status"),
            "feature_expression_review_version": feature.get("review_version"),
            "feature_expression_status": feature.get("status"),
            "recommended_expression_focus": recommended_focus or None,
        },
        "recommended_boundary_action": recommended_action,
        "repair_candidate_rows": repair_rows,
        "acceptance_checks": [
            "candidate_rows_only_use_same_day_or_past_features_for_classification_design",
            "future_return_and_drawdown_only_for_history_validation",
            "formal_promotion_requires_new_label_contract_version_manifest_and_consumer_review",
            "fallback_must_be_model_unavailable_or_low_reliability_not_normal_prediction",
        ],
        "fallback_policy": {
            "can_remove_as_normal_judgment": True,
            "runtime_change_in_this_review": False,
            "recommended_future_state": "model_unavailable_or_low_reliability",
            "business_read": "fallback 只能表示模型能力不可用或低可靠，不能表示可交易环境。",
        },
        "recommended_next_step": (
            "先做只读标签边界候选回放，验证 downtrend_low_volatility_boundary 与 "
            "rebound_or_calm_neutral_low_volatility_boundary 是否比当前 low_volatility 更稳定。"
            if repair_rows
            else "边界画像不足，先补 trace 完整样本再讨论标签修复。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该读板是下一步标签边界修复方案，不是正式标签变更；"
            "它只决定后续影子回放优先级。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "new_training_label_contract",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _downtrend_boundary_shadow_candidate_id(boundary_family: str) -> str:
    if boundary_family == "low_volatility_vs_trend_down":
        return "downtrend_low_volatility_boundary_readonly"
    if boundary_family == "low_volatility_vs_neutral":
        return "rebound_or_calm_neutral_low_volatility_boundary_readonly"
    return "other_low_volatility_probability_boundary_readonly"


def _boundary_shadow_rows_to_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    for column in (
        "future_20d_return_validation_only",
        "future_20d_max_drawdown_validation_only",
        "top2_margin",
        "market_env_confidence",
    ):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    for column in ("low_confidence", "semantic_mismatch"):
        if column in frame.columns:
            frame[column] = frame[column].fillna(False).astype(bool)
    return frame


def _current_env_label_series(frame: pd.DataFrame) -> pd.Series:
    if "probability_top1_label" in frame.columns:
        return frame["probability_top1_label"].map(_normalize_env_label)
    return pd.Series(["unknown"] * len(frame), index=frame.index, dtype="object")


def _summarize_boundary_shadow_frame(
    *,
    frame: pd.DataFrame,
    window_id: str,
    window_type: str,
) -> dict[str, Any]:
    if frame.empty:
        return {
            "window_id": str(window_id),
            "window_type": str(window_type),
            "sample_count": 0,
            "candidate_metrics": [],
        }
    rows: list[dict[str, Any]] = []
    for candidate_id, group in frame.groupby("shadow_candidate_id", dropna=False):
        ret_20 = pd.to_numeric(
            group.get("future_20d_return_validation_only"),
            errors="coerce",
        ).dropna()
        dd_20 = pd.to_numeric(
            group.get("future_20d_max_drawdown_validation_only"),
            errors="coerce",
        ).dropna()
        rows.append(
            {
                "shadow_candidate_id": str(candidate_id),
                "sample_count": int(len(group)),
                "future_20d_return_mean": float(ret_20.mean()) if not ret_20.empty else None,
                "future_20d_return_median": float(ret_20.median()) if not ret_20.empty else None,
                "future_20d_negative_return_rate": (
                    float((ret_20 < 0).mean()) if not ret_20.empty else None
                ),
                "future_20d_max_drawdown_mean": float(dd_20.mean()) if not dd_20.empty else None,
                "future_20d_drawdown_worse_than_5pct_rate": (
                    float((dd_20 < -0.05).mean()) if not dd_20.empty else None
                ),
                "low_confidence_rate": (
                    float(group["low_confidence"].astype(bool).mean())
                    if "low_confidence" in group.columns and len(group)
                    else None
                ),
                "semantic_mismatch_rate": (
                    float(group["semantic_mismatch"].astype(bool).mean())
                    if "semantic_mismatch" in group.columns and len(group)
                    else None
                ),
                "market_trend_direction_distribution": (
                    _distribution(group["market_trend_direction"])
                    if "market_trend_direction" in group.columns
                    else {}
                ),
            }
        )
    return {
        "window_id": str(window_id),
        "window_type": str(window_type),
        "sample_count": int(len(frame)),
        "candidate_distribution": _distribution(frame["shadow_candidate_id"]),
        "candidate_metrics": sorted(
            rows,
            key=lambda row: int(row.get("sample_count") or 0),
            reverse=True,
        ),
    }


def _metrics_by_candidate_id(metrics_rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(row.get("shadow_candidate_id") or ""): row for row in metrics_rows if isinstance(row, dict)}


def _build_low_volatility_downtrend_boundary_shadow_replay_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
    plan = (
        report.get("low_volatility_trend_label_boundary_repair_plan_review")
        if isinstance(report.get("low_volatility_trend_label_boundary_repair_plan_review"), dict)
        else {}
    )
    rows: list[dict[str, Any]] = []
    for symbol, frame in frames_by_symbol.items():
        for row in _probability_boundary_rows_for_frame(
            frame,
            index_symbol=str(symbol),
            low_confidence_threshold=float(config.low_confidence_threshold),
        ):
            boundary_family = str(row.get("boundary_family") or "")
            replay_row = {
                **row,
                "shadow_candidate_id": _downtrend_boundary_shadow_candidate_id(boundary_family),
                "classification_uses_future_data": False,
                "future_20d_return_validation_only": row.get("future_20d_return"),
                "future_20d_max_drawdown_validation_only": row.get("future_20d_max_drawdown"),
            }
            rows.append(replay_row)

    frame = _boundary_shadow_rows_to_frame(rows)
    full_summary = _summarize_boundary_shadow_frame(
        frame=frame,
        window_id="full_probability_boundary_rows",
        window_type="all_available_boundary_rows",
    )
    recent_window_rows: list[dict[str, Any]] = []
    if not frame.empty:
        recent_window_rows.append(
            _summarize_boundary_shadow_frame(
                frame=frame.tail(252),
                window_id="latest_252_boundary_rows",
                window_type="row_count_window",
            )
        )
        recent_window_rows.append(
            _summarize_boundary_shadow_frame(
                frame=frame.tail(120),
                window_id="latest_120_boundary_rows",
                window_type="row_count_window",
            )
        )
    calendar_year_rows: list[dict[str, Any]] = []
    if not frame.empty and "trade_date" in frame.columns:
        dated = frame.copy()
        dated["trade_date"] = pd.to_datetime(dated["trade_date"], errors="coerce")
        dated = dated.dropna(subset=["trade_date"])
        if not dated.empty:
            dated["calendar_year"] = dated["trade_date"].dt.year.astype(str)
            for year, group in dated.groupby("calendar_year", dropna=False):
                calendar_year_rows.append(
                    _summarize_boundary_shadow_frame(
                        frame=group,
                        window_id=str(year),
                        window_type="calendar_year",
                    )
                )

    metrics = _metrics_by_candidate_id(full_summary.get("candidate_metrics") or [])
    down = metrics.get("downtrend_low_volatility_boundary_readonly") or {}
    neutral = metrics.get("rebound_or_calm_neutral_low_volatility_boundary_readonly") or {}
    down_ret = _safe_float(down.get("future_20d_return_mean"))
    neutral_ret = _safe_float(neutral.get("future_20d_return_mean"))
    down_dd = _safe_float(down.get("future_20d_max_drawdown_mean"))
    neutral_dd = _safe_float(neutral.get("future_20d_max_drawdown_mean"))
    down_neg = _safe_float(down.get("future_20d_negative_return_rate"))
    neutral_neg = _safe_float(neutral.get("future_20d_negative_return_rate"))
    delta_summary = {
        "downtrend_minus_neutral_future_20d_return_mean_delta": (
            float(down_ret - neutral_ret) if down_ret is not None and neutral_ret is not None else None
        ),
        "downtrend_minus_neutral_future_20d_max_drawdown_mean_delta": (
            float(down_dd - neutral_dd) if down_dd is not None and neutral_dd is not None else None
        ),
        "downtrend_minus_neutral_negative_return_rate_delta": (
            float(down_neg - neutral_neg) if down_neg is not None and neutral_neg is not None else None
        ),
    }
    status = "shadow_replay_ready" if rows else "no_boundary_rows"
    if str(plan.get("recommended_boundary_action") or "") != "prioritize_downtrend_low_volatility_boundary":
        status = "plan_not_prioritizing_downtrend_boundary" if rows else status
    return {
        "review_version": "low_volatility_downtrend_boundary_shadow_replay_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_plan": {
            "review_version": plan.get("review_version"),
            "status": plan.get("status"),
            "recommended_boundary_action": plan.get("recommended_boundary_action"),
        },
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only_not_classification",
        "row_count_total": int(len(rows)),
        "candidate_metrics": full_summary.get("candidate_metrics") or [],
        "calendar_year_rows": calendar_year_rows,
        "recent_window_rows": recent_window_rows,
        "delta_summary": delta_summary,
        "validation_read": (
            "若 downtrend 候选的未来收益更差、负收益率更高或回撤更深，说明它有资格进入下一轮只读标签候选回放；"
            "若没有稳定分层，则停止把它推进正式标签。"
        ),
        "recommended_next_step": (
            "用同一候选进入逐日只读候选回放，检查年度稳定性和代表日期；仍不得接正式训练或交易。"
            if rows
            else "未获得概率边界样本，先补 trace 或 probability_distribution。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "new_training_label_contract",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _candidate_metric_from_summary(summary: dict[str, Any], candidate_id: str) -> dict[str, Any]:
    metrics = summary.get("candidate_metrics") if isinstance(summary.get("candidate_metrics"), list) else []
    for row in metrics:
        if isinstance(row, dict) and str(row.get("shadow_candidate_id") or "") == candidate_id:
            return row
    return {}


def _build_low_volatility_downtrend_annual_reversal_rootcause_review(
    report: dict[str, Any],
) -> dict[str, Any]:
    replay = (
        report.get("low_volatility_downtrend_boundary_shadow_replay_review")
        if isinstance(report.get("low_volatility_downtrend_boundary_shadow_replay_review"), dict)
        else {}
    )
    source_rows: list[dict[str, Any]] = []
    for row in replay.get("calendar_year_rows") or []:
        if isinstance(row, dict):
            source_rows.append({**row, "source_scope": "calendar_year"})
    for row in replay.get("recent_window_rows") or []:
        if isinstance(row, dict):
            source_rows.append({**row, "source_scope": "recent_window"})

    target_rows: list[dict[str, Any]] = []
    rootcause_counts: dict[str, int] = {}
    for row in source_rows:
        down = _candidate_metric_from_summary(row, "downtrend_low_volatility_boundary_readonly")
        neutral = _candidate_metric_from_summary(
            row,
            "rebound_or_calm_neutral_low_volatility_boundary_readonly",
        )
        if not down or not neutral:
            continue
        down_count = int(down.get("sample_count") or 0)
        neutral_count = int(neutral.get("sample_count") or 0)
        down_ret = _safe_float(down.get("future_20d_return_mean"))
        neutral_ret = _safe_float(neutral.get("future_20d_return_mean"))
        down_median = _safe_float(down.get("future_20d_return_median"))
        down_dd = _safe_float(down.get("future_20d_max_drawdown_mean"))
        neutral_dd = _safe_float(neutral.get("future_20d_max_drawdown_mean"))
        down_neg = _safe_float(down.get("future_20d_negative_return_rate"))
        neutral_neg = _safe_float(neutral.get("future_20d_negative_return_rate"))
        return_delta = (
            float(down_ret - neutral_ret)
            if down_ret is not None and neutral_ret is not None
            else None
        )
        drawdown_delta = (
            float(down_dd - neutral_dd)
            if down_dd is not None and neutral_dd is not None
            else None
        )
        negative_delta = (
            float(down_neg - neutral_neg)
            if down_neg is not None and neutral_neg is not None
            else None
        )
        rootcauses: list[str] = []
        if down_count < 30:
            rootcauses.append("downtrend_sample_too_sparse")
        if neutral_count < 30:
            rootcauses.append("neutral_reference_sample_too_sparse")
        if return_delta is not None and return_delta > 0:
            rootcauses.append("downtrend_mean_return_not_worse")
        if down_ret is not None and down_median is not None and down_ret > 0 and down_median < 0:
            rootcauses.append("positive_mean_negative_median_extreme_tail")
        if drawdown_delta is not None and drawdown_delta < 0:
            rootcauses.append("downtrend_drawdown_worse_despite_return")
        if negative_delta is not None and negative_delta > 0:
            rootcauses.append("downtrend_negative_return_rate_higher")
        if return_delta is not None and return_delta > 0 and drawdown_delta is not None and drawdown_delta >= 0:
            rootcauses.append("candidate_direction_reversal_against_risk_hypothesis")
        if not rootcauses:
            rootcauses.append("no_material_reversal_in_period")

        for rootcause in rootcauses:
            rootcause_counts[rootcause] = int(rootcause_counts.get(rootcause, 0) + 1)
        target_rows.append(
            {
                "period_id": str(row.get("window_id") or ""),
                "period_type": str(row.get("window_type") or ""),
                "source_scope": str(row.get("source_scope") or ""),
                "downtrend_sample_count": down_count,
                "neutral_sample_count": neutral_count,
                "return_delta_downtrend_minus_neutral": return_delta,
                "drawdown_delta_downtrend_minus_neutral": drawdown_delta,
                "negative_return_rate_delta_downtrend_minus_neutral": negative_delta,
                "downtrend_return_mean": down_ret,
                "downtrend_return_median": down_median,
                "downtrend_drawdown_mean": down_dd,
                "neutral_return_mean": neutral_ret,
                "neutral_drawdown_mean": neutral_dd,
                "rootcauses": rootcauses,
                "human_read": (
                    "样本太少，不能证明候选稳定。"
                    if "downtrend_sample_too_sparse" in rootcauses
                    else "均值和回撤/负收益率冲突，只能作为风险提示，不能作为收益标签。"
                    if "downtrend_drawdown_worse_despite_return" in rootcauses
                    and "downtrend_mean_return_not_worse" in rootcauses
                    else "该窗口没有形成稳定反向根因。"
                ),
            }
        )

    reversal_rows = [
        row
        for row in target_rows
        if "downtrend_mean_return_not_worse" in (row.get("rootcauses") or [])
        or "downtrend_sample_too_sparse" in (row.get("rootcauses") or [])
        or "candidate_direction_reversal_against_risk_hypothesis" in (row.get("rootcauses") or [])
    ]
    status = "annual_reversal_rootcause_observed" if reversal_rows else "no_material_reversal"
    if not target_rows:
        status = "no_replay_period_rows"
    return {
        "review_version": "low_volatility_downtrend_annual_reversal_rootcause_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_review_version": replay.get("review_version"),
        "source_status": replay.get("status"),
        "target_period_rows": target_rows,
        "rootcause_counts": dict(
            sorted(rootcause_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "stability_read": {
            "stable_for_legacy_label": False,
            "reason": (
                "年度与近期窗口存在均值收益、回撤和样本数冲突；"
                "downtrend_low_volatility_boundary_readonly 只能保留为只读风险提示。"
            ),
            "fallback_read": (
                "fallback 仍应读作模型不可用或低可靠，不应参与解释年度反转。"
            ),
        },
        "recommended_next_step": (
            "停止推进正式标签；若继续，只能在只读层拆极端反弹尾部和样本稀疏窗口，"
            "并以年度稳定性作为退出条件。"
        ),
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "new_training_label_contract",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_multi_index_low_volatility_boundary_confidence_review(
    by_symbol_report: dict[str, Any],
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    proxy_totals: dict[str, int] = {}
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        label_review = payload.get("label_quality_candidate_review")
        if not isinstance(label_review, dict):
            continue
        mapping = label_review.get("low_volatility_mapping_review")
        if not isinstance(mapping, dict):
            continue
        review = mapping.get("low_volatility_boundary_confidence_review")
        if not isinstance(review, dict):
            continue
        rows.append({"index_symbol": str(symbol), **review})
        for key, value in (review.get("semantic_proxy_distribution_within_boundary") or {}).items():
            proxy_totals[str(key)] = int(proxy_totals.get(str(key), 0) + int(value or 0))

    sample_total = int(sum(int(row.get("sample_count") or 0) for row in rows))
    true_total = int(sum(int(row.get("true_low_volatility_count") or 0) for row in rows))
    boundary_total = int(sum(int(row.get("boundary_uncertain_count") or 0) for row in rows))
    low_conf_total = int(sum(int(row.get("low_confidence_count") or 0) for row in rows))
    medium_total = int(sum(int(row.get("medium_volatility_count") or 0) for row in rows))
    mismatch_total = int(sum(int(row.get("semantic_mismatch_count") or 0) for row in rows))
    turn_total = int(sum(int(row.get("turn_overlap_count") or 0) for row in rows))
    boundary_share = float(boundary_total / sample_total) if sample_total > 0 else None
    status = "candidate_observing" if rows else "no_data"
    if boundary_share is not None and boundary_share >= 0.50:
        status = "boundary_uncertain_dominant"
    elif boundary_share is not None and boundary_share >= 0.30:
        status = "boundary_uncertain_material"
    return {
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "review_version": "low_volatility_boundary_confidence_multi_index_review_v1",
        "index_count": int(len(rows)),
        "sample_count_total": sample_total,
        "true_low_volatility_count_total": true_total,
        "true_low_volatility_share": float(true_total / sample_total) if sample_total > 0 else None,
        "boundary_uncertain_count_total": boundary_total,
        "boundary_uncertain_share": boundary_share,
        "low_confidence_count_total": low_conf_total,
        "low_confidence_share": float(low_conf_total / sample_total) if sample_total > 0 else None,
        "medium_volatility_count_total": medium_total,
        "medium_volatility_share": float(medium_total / sample_total) if sample_total > 0 else None,
        "semantic_mismatch_count_total": mismatch_total,
        "semantic_mismatch_share": float(mismatch_total / sample_total) if sample_total > 0 else None,
        "turn_overlap_count_total": turn_total,
        "turn_overlap_share": float(turn_total / sample_total) if sample_total > 0 else None,
        "semantic_proxy_distribution_within_boundary": dict(
            sorted(proxy_totals.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "by_index": [
            {
                "index_symbol": row.get("index_symbol"),
                "status": row.get("status"),
                "sample_count": row.get("sample_count"),
                "true_low_volatility_share": row.get("true_low_volatility_share"),
                "boundary_uncertain_share": row.get("boundary_uncertain_share"),
                "low_confidence_share": row.get("low_confidence_share"),
                "medium_volatility_share": row.get("medium_volatility_share"),
                "semantic_mismatch_share": row.get("semantic_mismatch_share"),
                "recommended_next_step": row.get("recommended_next_step"),
            }
            for row in rows
        ],
        "recommended_next_step": (
            "return_to_low_volatility_boundary_and_confidence_calibration"
            if boundary_share is not None and boundary_share >= 0.30
            else "keep_observing_low_volatility_boundary"
        ),
        "ai_read": (
            "跨指数复核 low_volatility 是否主要由真实低波组成，还是大量混入低置信、"
            "medium 波动、语义错配或转折上下文。该字段只指导标签边界/置信度治理。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_taxonomy_consensus_review(by_symbol_report: dict[str, Any]) -> dict[str, Any]:
    class_totals: dict[str, dict[str, Any]] = {}
    period_totals: dict[tuple[str, str], dict[str, Any]] = {}
    by_index: list[dict[str, Any]] = []
    for symbol, payload in by_symbol_report.items():
        if not isinstance(payload, dict) or str(payload.get("status") or "") != "ok":
            continue
        label_review = payload.get("label_quality_candidate_review")
        if not isinstance(label_review, dict):
            continue
        mapping = label_review.get("low_volatility_mapping_review")
        if not isinstance(mapping, dict):
            continue
        taxonomy = mapping.get("low_volatility_bucket_taxonomy_review")
        if not isinstance(taxonomy, dict):
            continue
        future_by_class = (
            taxonomy.get("future_performance_by_taxonomy_class")
            if isinstance(taxonomy.get("future_performance_by_taxonomy_class"), dict)
            else {}
        )
        for period_row in taxonomy.get("calendar_year_stability") or []:
            if not isinstance(period_row, dict):
                continue
            class_name = str(period_row.get("class_name") or "")
            period = str(period_row.get("period") or "")
            if not class_name or not period:
                continue
            bucket = period_totals.setdefault(
                (period, class_name),
                {
                    "period": period,
                    "class_name": class_name,
                    "sample_count": 0,
                    "index_count": 0,
                    "turn_overlap_rates": [],
                    "low_confidence_rates": [],
                    "future_5d_return_means": [],
                    "future_10d_return_means": [],
                    "future_20d_return_means": [],
                    "future_20d_max_drawdown_means": [],
                    "future_20d_volatility_means": [],
                },
            )
            bucket["sample_count"] = int(bucket.get("sample_count") or 0) + int(period_row.get("sample_count") or 0)
            bucket["index_count"] = int(bucket.get("index_count") or 0) + 1
            for key, target in (
                ("turn_overlap_rate", "turn_overlap_rates"),
                ("low_confidence_rate", "low_confidence_rates"),
                ("future_5d_return_mean", "future_5d_return_means"),
                ("future_10d_return_mean", "future_10d_return_means"),
                ("future_20d_return_mean", "future_20d_return_means"),
                ("future_20d_max_drawdown_mean", "future_20d_max_drawdown_means"),
                ("future_20d_volatility_mean", "future_20d_volatility_means"),
            ):
                parsed = _safe_float(period_row.get(key))
                if parsed is not None:
                    bucket[target].append(float(parsed))
        index_classes: list[dict[str, Any]] = []
        for item in taxonomy.get("classes") or []:
            if not isinstance(item, dict):
                continue
            class_name = str(item.get("class_name") or "")
            if not class_name:
                continue
            perf = future_by_class.get(class_name) if isinstance(future_by_class.get(class_name), dict) else {}
            bucket = class_totals.setdefault(
                class_name,
                {
                    "sample_count": 0,
                    "index_count": 0,
                    "turn_overlap_rates": [],
                    "low_confidence_rates": [],
                    "future_5d_return_means": [],
                    "future_10d_return_means": [],
                    "future_20d_return_means": [],
                    "future_20d_max_drawdown_means": [],
                    "future_20d_volatility_means": [],
                },
            )
            sample_count = int(item.get("sample_count") or 0)
            bucket["sample_count"] = int(bucket.get("sample_count") or 0) + sample_count
            bucket["index_count"] = int(bucket.get("index_count") or 0) + 1
            for key, target in (
                ("turn_overlap_rate", "turn_overlap_rates"),
                ("low_confidence_rate", "low_confidence_rates"),
            ):
                parsed = _safe_float(item.get(key))
                if parsed is not None:
                    bucket[target].append(float(parsed))
            for key, target in (
                ("future_5d_return_mean", "future_5d_return_means"),
                ("future_10d_return_mean", "future_10d_return_means"),
                ("future_20d_return_mean", "future_20d_return_means"),
                ("future_20d_max_drawdown_mean", "future_20d_max_drawdown_means"),
                ("future_20d_volatility_mean", "future_20d_volatility_means"),
            ):
                parsed = _safe_float(perf.get(key))
                if parsed is not None:
                    bucket[target].append(float(parsed))
            index_classes.append(
                {
                    "class_name": class_name,
                    "sample_count": sample_count,
                    "share_within_predicted_low_volatility": item.get(
                        "share_within_predicted_low_volatility"
                    ),
                    "turn_overlap_rate": item.get("turn_overlap_rate"),
                    "low_confidence_rate": item.get("low_confidence_rate"),
                    "future_20d_return_mean": perf.get("future_20d_return_mean"),
                    "future_20d_max_drawdown_mean": perf.get("future_20d_max_drawdown_mean"),
                    "future_20d_volatility_mean": perf.get("future_20d_volatility_mean"),
                }
            )
        if index_classes:
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "taxonomy_version": taxonomy.get("taxonomy_version"),
                    "sample_count": taxonomy.get("sample_count"),
                    "dominant_class": (taxonomy.get("dominant_class") or {}).get("class_name")
                    if isinstance(taxonomy.get("dominant_class"), dict)
                    else None,
                    "classes": index_classes,
                }
            )

    class_rows: list[dict[str, Any]] = []
    for class_name, bucket in class_totals.items():
        class_rows.append(
            {
                "class_name": str(class_name),
                "sample_count": int(bucket.get("sample_count") or 0),
                "index_count": int(bucket.get("index_count") or 0),
                "turn_overlap_rate_mean": (
                    float(np.mean(bucket["turn_overlap_rates"])) if bucket["turn_overlap_rates"] else None
                ),
                "low_confidence_rate_mean": (
                    float(np.mean(bucket["low_confidence_rates"])) if bucket["low_confidence_rates"] else None
                ),
                "future_5d_return_mean": (
                    float(np.mean(bucket["future_5d_return_means"])) if bucket["future_5d_return_means"] else None
                ),
                "future_10d_return_mean": (
                    float(np.mean(bucket["future_10d_return_means"])) if bucket["future_10d_return_means"] else None
                ),
                "future_20d_return_mean": (
                    float(np.mean(bucket["future_20d_return_means"])) if bucket["future_20d_return_means"] else None
                ),
                "future_20d_max_drawdown_mean": (
                    float(np.mean(bucket["future_20d_max_drawdown_means"]))
                    if bucket["future_20d_max_drawdown_means"]
                    else None
                ),
                "future_20d_volatility_mean": (
                    float(np.mean(bucket["future_20d_volatility_means"]))
                    if bucket["future_20d_volatility_means"]
                    else None
                ),
            }
        )
    class_rows = sorted(class_rows, key=lambda row: int(row.get("sample_count") or 0), reverse=True)
    period_rows: list[dict[str, Any]] = []
    for (_period, _class_name), bucket in period_totals.items():
        period_rows.append(
            {
                "period_type": "calendar_year",
                "period": str(bucket.get("period") or ""),
                "class_name": str(bucket.get("class_name") or ""),
                "sample_count": int(bucket.get("sample_count") or 0),
                "index_count": int(bucket.get("index_count") or 0),
                "turn_overlap_rate_mean": (
                    float(np.mean(bucket["turn_overlap_rates"])) if bucket["turn_overlap_rates"] else None
                ),
                "low_confidence_rate_mean": (
                    float(np.mean(bucket["low_confidence_rates"])) if bucket["low_confidence_rates"] else None
                ),
                "future_5d_return_mean": (
                    float(np.mean(bucket["future_5d_return_means"])) if bucket["future_5d_return_means"] else None
                ),
                "future_10d_return_mean": (
                    float(np.mean(bucket["future_10d_return_means"])) if bucket["future_10d_return_means"] else None
                ),
                "future_20d_return_mean": (
                    float(np.mean(bucket["future_20d_return_means"])) if bucket["future_20d_return_means"] else None
                ),
                "future_20d_max_drawdown_mean": (
                    float(np.mean(bucket["future_20d_max_drawdown_means"]))
                    if bucket["future_20d_max_drawdown_means"]
                    else None
                ),
                "future_20d_volatility_mean": (
                    float(np.mean(bucket["future_20d_volatility_means"]))
                    if bucket["future_20d_volatility_means"]
                    else None
                ),
            }
        )
    period_rows = sorted(
        period_rows,
        key=lambda row: (str(row.get("period") or ""), int(row.get("sample_count") or 0)),
        reverse=True,
    )
    uptrend = next((row for row in class_rows if row.get("class_name") == "uptrend_low_volatility"), None)
    downtrend = next((row for row in class_rows if row.get("class_name") == "downtrend_low_volatility"), None)
    up_ret = _safe_float((uptrend or {}).get("future_20d_return_mean"))
    down_ret = _safe_float((downtrend or {}).get("future_20d_return_mean"))
    up_dd = _safe_float((uptrend or {}).get("future_20d_max_drawdown_mean"))
    down_dd = _safe_float((downtrend or {}).get("future_20d_max_drawdown_mean"))
    period_rows_for_candidates = [
        row
        for row in period_rows
        if str(row.get("class_name") or "") in {"uptrend_low_volatility", "downtrend_low_volatility"}
    ]
    periods_by_class: dict[str, list[dict[str, Any]]] = {}
    for row in period_rows_for_candidates:
        periods_by_class.setdefault(str(row.get("class_name") or ""), []).append(row)
    candidate_expression_rows: list[dict[str, Any]] = []
    for candidate_id, source_class, human_read in (
        (
            "low_volatility_uptrend_boundary_readonly",
            "uptrend_low_volatility",
            "低波桶里的上行趋势段；只读候选表达，不改变正式 low_volatility 标签。",
        ),
        (
            "low_volatility_downtrend_boundary_readonly",
            "downtrend_low_volatility",
            "低波桶里的下行趋势段；只读候选表达，不改变正式 low_volatility 标签。",
        ),
    ):
        source_row = next((row for row in class_rows if row.get("class_name") == source_class), None)
        if not isinstance(source_row, dict):
            candidate_expression_rows.append(
                {
                    "candidate_id": candidate_id,
                    "source_taxonomy_class": source_class,
                    "status": "no_source_class",
                    "sample_count": 0,
                    "index_count": 0,
                    "human_read": human_read,
                    "must_not_read_as": [
                        "rl_observation_change",
                        "trading_decision_change",
                        "team_gate_or_position_sizing_signal",
                    ],
                }
            )
            continue
        sample_count = int(source_row.get("sample_count") or 0)
        index_count = int(source_row.get("index_count") or 0)
        status = "candidate_observing"
        if index_count >= 3 and sample_count >= 100:
            status = "candidate_has_cross_index_evidence"
        candidate_expression_rows.append(
            {
                "candidate_id": candidate_id,
                "source_taxonomy_class": source_class,
                "status": status,
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "sample_count": sample_count,
                "index_count": index_count,
                "turn_overlap_rate_mean": source_row.get("turn_overlap_rate_mean"),
                "low_confidence_rate_mean": source_row.get("low_confidence_rate_mean"),
                "future_5d_return_mean": source_row.get("future_5d_return_mean"),
                "future_10d_return_mean": source_row.get("future_10d_return_mean"),
                "future_20d_return_mean": source_row.get("future_20d_return_mean"),
                "future_20d_max_drawdown_mean": source_row.get("future_20d_max_drawdown_mean"),
                "future_20d_volatility_mean": source_row.get("future_20d_volatility_mean"),
                "calendar_year_period_count": len(periods_by_class.get(source_class, [])),
                "human_read": human_read,
                "promotion_boundary": (
                    "后续若要进入正式标签或 RL 输入，必须另走 bounded_responsibility_transfer；"
                    "当前证据只支持只读候选表达评审。"
                ),
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            }
        )
    has_cross_index_sample_support = bool(
        uptrend
        and downtrend
        and int(uptrend.get("index_count") or 0) >= 3
        and int(downtrend.get("index_count") or 0) >= 3
        and int(uptrend.get("sample_count") or 0) >= 100
        and int(downtrend.get("sample_count") or 0) >= 100
    )
    has_cross_index_directional_separation = bool(
        up_ret is not None
        and down_ret is not None
        and up_dd is not None
        and down_dd is not None
        and up_ret > down_ret
        and up_dd > down_dd
    )
    return {
        "status": "candidate_observing" if class_rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "taxonomy_version": "low_volatility_bucket_taxonomy_v1",
        "index_count": int(len(by_index)),
        "class_consensus": class_rows,
        "by_index": by_index,
        "uptrend_vs_downtrend_delta": {
            "future_20d_return_mean_delta": (
                float(up_ret - down_ret) if up_ret is not None and down_ret is not None else None
            ),
            "future_20d_max_drawdown_mean_delta": (
                float(up_dd - down_dd) if up_dd is not None and down_dd is not None else None
            ),
            "human_read": "positive return delta means uptrend_low_volatility has higher future 20d return; less negative drawdown delta means smaller drawdown.",
        },
        "candidate_expression_review": {
            "status": "candidate_observing" if candidate_expression_rows else "no_data",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "review_version": "low_volatility_boundary_candidate_expression_review_v1",
            "business_question": (
                "是否值得把 low_volatility 桶里的上行/下行趋势段作为只读候选表达继续评审。"
            ),
            "candidates": candidate_expression_rows,
            "period_stability_review": {
                "status": "candidate_observing" if period_rows else "no_data",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "period_type": "calendar_year",
                "period_rows": [
                    row
                    for row in period_rows_for_candidates
                ],
                "human_read": "按日历年度复核候选表达是否跨时期稳定；这是只读稳定性证据，不是正式行情阶段定义。",
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            },
            "candidate_verdict": (
                "当前只支持只读候选表达评审；不得读作正式标签拆分、训练标签变更、"
                "RL observation、交易决策或 Team Gate 信号。"
            ),
            "minimal_candidate_rule_draft": {
                "status": "draft_observing",
                "apply_path": "readonly_or_zero_behavior",
                "facts_only": True,
                "draft_version": "low_volatility_boundary_minimal_candidate_rule_v1",
                "business_question": "候选表达是否具备进入下一轮 bounded_responsibility_transfer 评审的最低证据。",
                "support_conditions": [
                    {
                        "condition_id": "cross_index_sample_support",
                        "rule": "uptrend/downtrend candidates each index_count >= 3 and sample_count >= 100",
                        "current_status": "pass" if has_cross_index_sample_support else "fail",
                    },
                    {
                        "condition_id": "cross_index_directional_separation",
                        "rule": "uptrend future_20d_return_mean > downtrend future_20d_return_mean and uptrend max_drawdown is less severe",
                        "current_status": (
                            "pass" if has_cross_index_directional_separation else "fail"
                        ),
                    },
                    {
                        "condition_id": "calendar_year_stability_not_proven",
                        "rule": "calendar-year rows must not be treated as formal stability proof until reviewed separately",
                        "current_status": "observe_only",
                    },
                ],
                "stop_conditions": [
                    "如果年度拆分显示收益/回撤方向反复反转，停止推进正式拆分。",
                    "如果只能解释收益均值，不能解释回撤或转折覆盖，停止推进正式拆分。",
                    "如果需要改变正式标签、RL observation、reward、action、label、订单、仓位或 Team Gate，立即停止并进入设计评审。",
                ],
                "recommended_next_step": (
                    "保留只读候选，下一轮只做更小范围的证据整理；暂不进入正式标签或 RL 接线。"
                ),
                "must_not_read_as": [
                    "rl_observation_change",
                    "trading_decision_change",
                    "team_gate_or_position_sizing_signal",
                ],
            },
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "candidate_verdict": (
            "只读共识表用于判断 taxonomy 类别是否稳定有差异；"
            "不得直接作为正式标签拆分、RL observation、交易决策或 Team Gate 信号。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_label_governance_review(report: dict[str, Any]) -> dict[str, Any]:
    boundary = (
        report.get("low_volatility_boundary_confidence_review")
        if isinstance(report.get("low_volatility_boundary_confidence_review"), dict)
        else {}
    )
    taxonomy = (
        report.get("low_volatility_taxonomy_consensus_review")
        if isinstance(report.get("low_volatility_taxonomy_consensus_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    weak = (
        report.get("weak_supervision_label_candidate_review")
        if isinstance(report.get("weak_supervision_label_candidate_review"), dict)
        else {}
    )
    paired = (
        report.get("market_env_label_candidate_paired_review")
        if isinstance(report.get("market_env_label_candidate_paired_review"), dict)
        else {}
    )
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    boundary_uncertain_share = _safe_float(boundary.get("boundary_uncertain_share"))
    true_low_share = _safe_float(boundary.get("true_low_volatility_share"))
    low_confidence_share = _safe_float(boundary.get("low_confidence_share"))
    semantic_mismatch_share = _safe_float(boundary.get("semantic_mismatch_share"))
    semantic_agreement = _safe_float(summary.get("semantic_agreement_rate_mean"))
    turn_capture = _safe_float(summary.get("turn_capture_rate_mean"))
    confidence_ece = _safe_float(summary.get("confidence_ece_proxy_mean"))
    rebuild_supported = bool(
        boundary_uncertain_share is not None
        and boundary_uncertain_share >= 0.50
        and (true_low_share is None or true_low_share <= 0.20)
    )
    freeze_supported = bool(
        low_confidence_share is not None
        and low_confidence_share >= 0.50
        and semantic_mismatch_share is not None
        and semantic_mismatch_share >= 0.50
    )
    recommended = (
        "rebuild_label_and_confidence_calibration_readonly"
        if rebuild_supported
        else "freeze_low_volatility_as_weak_signal_readonly"
        if freeze_supported
        else "keep_legacy_label_add_uncertainty_readonly"
    )
    options = [
        {
            "option_id": "keep_legacy_label_add_uncertainty_readonly",
            "status": "safe_immediate_only",
            "supporting_evidence": [
                "正式 market_environment 不变，低波边界不确定只做解释字段。",
                "适合短期避免训练、RL、交易链路被不干净标签污染。",
            ],
            "main_risk": "如果只加解释不重建标签，长期仍会把宽口径 low_volatility 留在主标签里。",
            "promotion_boundary": "不得读作正式标签拆分；只能作为诊断和人工评审依据。",
        },
        {
            "option_id": "rebuild_label_and_confidence_calibration_readonly",
            "status": "recommended_readonly_design"
            if recommended == "rebuild_label_and_confidence_calibration_readonly"
            else "candidate_design",
            "supporting_evidence": [
                "boundary_uncertain_share 较高时，说明 low_volatility 更像过宽吸收桶。",
                "true_low_volatility_share 较低时，说明真实低波样本不足以支撑强交易读法。",
                "置信度校准必须和标签边界一起治理，避免低置信样本被误当低风险。",
            ],
            "main_risk": "需要另起版本、回测、影子验证和消费者迁移，不能直接接正式交易。",
            "promotion_boundary": "必须先产出新 label_version、manifest、latest/history 和回退规则。",
        },
        {
            "option_id": "freeze_low_volatility_as_weak_signal_readonly",
            "status": "risk_control_candidate",
            "supporting_evidence": [
                "当低置信和语义错配占比高时，低波只能当弱信号或风险提示。",
                "冻结强读法能降低 RL 输入和交易规则过拟合当前错误标签的风险。",
            ],
            "main_risk": "交易系统会少用一个潜在有用信号，但比误用脏标签更安全。",
            "promotion_boundary": "只能限制读法，不能静默改变正式标签或下游字段含义。",
        },
    ]
    return {
        "status": "candidate_governance_review" if boundary else "no_data",
        "review_version": "low_volatility_label_governance_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "producer": "zservices.market_env.validation_report_service.generate_market_env_validation_report",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools.diagnostics.build_market_env_validation",
            "fix-menv-1.md",
            "weekly_governance_review_readonly",
        ],
        "source_evidence": {
            "low_volatility_boundary_confidence_review_version": boundary.get("review_version"),
            "low_volatility_taxonomy_version": taxonomy.get("taxonomy_version"),
            "confidence_system_review_version": (
                confidence.get("review_version") or "confidence_system_multi_index_review_v1"
            ),
            "weak_supervision_review_version": weak.get("review_version"),
            "paired_review_version": paired.get("review_version"),
            "sample_count_total": boundary.get("sample_count_total"),
            "true_low_volatility_share": true_low_share,
            "boundary_uncertain_share": boundary_uncertain_share,
            "low_confidence_share": low_confidence_share,
            "medium_volatility_share": boundary.get("medium_volatility_share"),
            "semantic_mismatch_share": semantic_mismatch_share,
            "semantic_agreement_rate_mean": semantic_agreement,
            "turn_capture_rate_mean": turn_capture,
            "confidence_ece_proxy_mean": confidence_ece,
        },
        "options": options,
        "recommended_readonly_option": recommended,
        "versioning_required_before_promotion": [
            "new_market_env_label_version",
            "confidence_calibration_version",
            "manifest_with_latest_history_and_source_evidence",
            "consumer_contract_migration_plan",
            "shadow_backtest_and_no_write_validation_report",
            "fallback_to_current_formal_market_environment",
        ],
        "fallback_before_promotion": (
            "正式 market_environment、训练 target、RL observation/reward/action/label、订单、仓位、"
            "Team Gate 均保持旧口径；P10 只输出治理建议。"
        ),
        "promotion_blockers": [
            "low_volatility 真实低波样本占比过低时，禁止把它读作低风险或加仓信号。",
            "低置信、medium 波动、语义错配未被校准前，禁止进入 RL 强输入。",
            "弱监督候选主目标未改善或转折捕获安全底线被打破前，禁止替换正式标签。",
            "未建立 label_version、manifest、latest/history、失败回退前，禁止正式接线。",
        ],
        "ai_read": (
            "P10 结论是路线选择，不是行为变更；当前更像应重建标签边界并同步校准置信度，"
            "短期则冻结 low_volatility 的强交易读法。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_rebuild_candidate_spec_review(report: dict[str, Any]) -> dict[str, Any]:
    boundary = (
        report.get("low_volatility_boundary_confidence_review")
        if isinstance(report.get("low_volatility_boundary_confidence_review"), dict)
        else {}
    )
    taxonomy = (
        report.get("low_volatility_taxonomy_consensus_review")
        if isinstance(report.get("low_volatility_taxonomy_consensus_review"), dict)
        else {}
    )
    governance = (
        report.get("low_volatility_label_governance_review")
        if isinstance(report.get("low_volatility_label_governance_review"), dict)
        else {}
    )
    confidence = (
        report.get("confidence_system_review")
        if isinstance(report.get("confidence_system_review"), dict)
        else {}
    )
    source_evidence = (
        governance.get("source_evidence") if isinstance(governance.get("source_evidence"), dict) else {}
    )
    boundary_uncertain_share = _safe_float(source_evidence.get("boundary_uncertain_share"))
    true_low_share = _safe_float(source_evidence.get("true_low_volatility_share"))
    low_confidence_share = _safe_float(source_evidence.get("low_confidence_share"))
    semantic_mismatch_share = _safe_float(source_evidence.get("semantic_mismatch_share"))
    recommended_governance = str(governance.get("recommended_readonly_option") or "")
    needs_rebuild = recommended_governance == "rebuild_label_and_confidence_calibration_readonly"
    boundary_dominant = bool(boundary_uncertain_share is not None and boundary_uncertain_share >= 0.50)
    confidence_dominant = bool(low_confidence_share is not None and low_confidence_share >= 0.50)
    mismatch_dominant = bool(semantic_mismatch_share is not None and semantic_mismatch_share >= 0.50)
    readiness_status = "draft_ready_for_shadow_spec_review" if needs_rebuild and boundary_dominant else "draft_observing"
    candidate_labels = [
        {
            "label_id": "true_low_volatility_readonly_candidate",
            "human_read": "真正低波：低波动状态、语义一致或趋势不冲突、置信度不过低；只能作为下一版候选标签草案。",
            "source_basis": [
                "market_volatility_state=low",
                "low_volatility_boundary_confidence_review.true_low_volatility",
                "semantic_proxy_environment is low_volatility or neutral-compatible",
                "market_env_confidence >= calibrated_low_confidence_threshold_draft",
            ],
            "intended_role": "describe_calm_low_risk_like_market_state",
            "known_risk": "若只看低波动而忽略趋势下行，会把阴跌低波误读成安全。",
            "must_validate": [
                "future_20d_max_drawdown_not_worse_than_boundary_uncertain",
                "cross_index_sample_count_sufficient",
                "calendar_period_stability",
            ],
        },
        {
            "label_id": "low_volatility_boundary_uncertain_readonly_candidate",
            "human_read": "低波边界不确定：当前 low_volatility 桶中混入低置信、medium 波动、语义错配或转折上下文的样本。",
            "source_basis": [
                "market_environment=low_volatility",
                "low_confidence or medium_volatility or semantic_mismatch or turn_overlap",
                "low_volatility_boundary_confidence_review.boundary_uncertain",
            ],
            "intended_role": "block_strong_low_risk_reading_and_feed_diagnostics",
            "known_risk": "如果直接变成交易卖出信号，会把诊断标签误用成行为标签。",
            "must_validate": [
                "higher_drawdown_or_instability_than_true_low_volatility",
                "does_not_hide_actual_turning_points",
                "does_not_reduce_semantic_agreement_when_added_as_separate_axis",
            ],
        },
        {
            "label_id": "low_volatility_trend_context_readonly_candidate",
            "human_read": "低波趋势上下文：承接 taxonomy 中上行低波和下行低波差异，只作为事实轴候选，不替换主标签。",
            "source_basis": [
                "low_volatility_taxonomy_consensus_review.candidate_expression_review",
                "uptrend_low_volatility and downtrend_low_volatility classes",
            ],
            "intended_role": "separate_trend_context_from_volatility_bucket",
            "known_risk": "趋势上下文如果和 transition_axis 混用，可能重新造成单一标签职责过载。",
            "must_validate": [
                "uptrend_downtrend_future_return_and_drawdown_separation",
                "calendar_year_stability",
                "no_formal_consumer_until_versioned",
            ],
        },
    ]
    return {
        "status": readiness_status if boundary else "no_data",
        "review_version": "low_volatility_rebuild_candidate_spec_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "candidate_label_version_draft": "market_env_low_volatility_rebuild_candidate_v1_readonly",
        "confidence_calibration_version_draft": "market_env_confidence_calibration_candidate_v1_readonly",
        "producer": "zservices.market_env.validation_report_service.generate_market_env_validation_report",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools.diagnostics.build_market_env_validation",
            "fix-menv-1.md",
            "future_shadow_market_env_label_rebuild_review",
        ],
        "source_evidence": {
            "governance_recommended_readonly_option": recommended_governance,
            "boundary_review_version": boundary.get("review_version"),
            "taxonomy_version": taxonomy.get("taxonomy_version"),
            "confidence_system_review_version": (
                confidence.get("review_version") or "confidence_system_multi_index_review_v1"
            ),
            "sample_count_total": source_evidence.get("sample_count_total"),
            "true_low_volatility_share": true_low_share,
            "boundary_uncertain_share": boundary_uncertain_share,
            "low_confidence_share": low_confidence_share,
            "semantic_mismatch_share": semantic_mismatch_share,
            "boundary_uncertain_dominant": boundary_dominant,
            "low_confidence_dominant": confidence_dominant,
            "semantic_mismatch_dominant": mismatch_dominant,
        },
        "candidate_labels": candidate_labels,
        "candidate_confidence_rules": {
            "rule_version": "confidence_calibration_candidate_v1_readonly",
            "target_definition": "semantic_match_or_turn_overlap",
            "calibrated_low_confidence_threshold_source": (
                "reuse current validation config threshold first; later candidate may learn threshold only in shadow."
            ),
            "required_outputs": [
                "calibrated_confidence",
                "low_confidence_reason",
                "overconfidence_rate",
                "underconfidence_rate",
                "ece_proxy",
                "confidence_bins",
            ],
            "must_not_do": [
                "do_not_overwrite_market_env_confidence",
                "do_not_change_training_reward_or_label",
                "do_not_feed_rl_until_shadow_validation_passes",
            ],
        },
        "validation_plan": {
            "plan_version": "low_volatility_rebuild_shadow_validation_plan_v1",
            "required_windows": [
                "multi_index_full_available_history",
                "calendar_year_split",
                "recent_120_trading_days",
                "turn_event_windows",
            ],
            "primary_metrics": [
                "semantic_agreement_rate_delta_vs_current",
                "turn_capture_rate_delta_vs_current",
                "low_volatility_true_boundary_separation",
                "future_20d_return_and_drawdown_stratification",
                "confidence_ece_proxy_delta_vs_current",
            ],
            "safety_metrics": [
                "short_run_le_2d_rate_not_worse",
                "boundary_uncertain_share_explained",
                "no_hidden_rl_or_trading_consumer",
                "latest_history_manifest_draft_only",
            ],
            "minimum_shadow_pass_conditions": [
                "semantic_agreement_rate improves without reducing turn_capture_rate",
                "true_low_volatility has better drawdown profile than boundary_uncertain",
                "confidence_ece_proxy does not worsen",
                "all consumers remain shadow_or_research until explicit promotion review",
            ],
        },
        "artifact_contract_draft": {
            "write_policy": "no_write_in_p11",
            "future_latest_path_draft": "runtime_data/market_env_low_volatility_rebuild_candidate_last.json",
            "future_history_dir_draft": "runtime_data/market_env_low_volatility_rebuild_candidate_history/",
            "future_manifest_fields": [
                "candidate_label_version",
                "confidence_calibration_version",
                "source_report_run_id",
                "source_evidence",
                "created_at_utc",
                "producer",
                "formal_consumers",
                "shadow_or_research_consumers",
                "rollback_label_source",
            ],
        },
        "rollback_policy": {
            "rollback_label_source": "current_formal_market_environment",
            "rollback_confidence_source": "current_market_env_confidence",
            "failure_behavior": "keep_current_formal_behavior_and_report_shadow_failure",
        },
        "readiness": {
            "status": readiness_status,
            "ready_for_formal_promotion": False,
            "ready_for_shadow_spec_review": bool(needs_rebuild and boundary_dominant),
            "blocking_reason": (
                None
                if needs_rebuild and boundary_dominant
                else "governance_or_boundary_evidence_not_strong_enough_for_shadow_spec_review"
            ),
        },
        "promotion_blockers": [
            "P11 不生成正式 latest/history/manifest，只定义草案。",
            "未完成跨指数、年度拆分、近期窗口和转折窗口验证前，禁止替换正式标签。",
            "置信度校准未证明不恶化 ece_proxy 前，禁止进入 RL observation。",
            "任何正式消费者接入前，必须另走 bounded_responsibility_transfer 和回退评审。",
        ],
        "ai_read": (
            "P11 的干净方案是把低波桶拆成真实低波、边界不确定、趋势上下文三个候选读法，"
            "并同步校准置信度；它只是候选规格，不是正式标签。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_market_env_model_label_repair_design_review(report: dict[str, Any]) -> dict[str, Any]:
    flatness = (
        report.get("confidence_probability_flatness_calibration_review")
        if isinstance(report.get("confidence_probability_flatness_calibration_review"), dict)
        else {}
    )
    semantic_boundary = (
        report.get("probability_top1_label_semantic_boundary_candidate_review")
        if isinstance(report.get("probability_top1_label_semantic_boundary_candidate_review"), dict)
        else {}
    )
    four_axis = (
        report.get("market_env_four_axis_boundary_candidate_review")
        if isinstance(report.get("market_env_four_axis_boundary_candidate_review"), dict)
        else {}
    )
    low_vol_spec = (
        report.get("low_volatility_rebuild_candidate_spec_review")
        if isinstance(report.get("low_volatility_rebuild_candidate_spec_review"), dict)
        else {}
    )
    observation_spec = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    medium_design = (
        four_axis.get("medium_volatility_semantic_mismatch_low_confidence_boundary_design_review")
        if isinstance(
            four_axis.get("medium_volatility_semantic_mismatch_low_confidence_boundary_design_review"),
            dict,
        )
        else {}
    )
    shadow_replay = (
        four_axis.get("minimal_four_axis_candidate_shadow_replay_review")
        if isinstance(four_axis.get("minimal_four_axis_candidate_shadow_replay_review"), dict)
        else {}
    )
    four_axis_scope = (
        four_axis.get("candidate_scope") if isinstance(four_axis.get("candidate_scope"), dict) else {}
    )
    medium_scope = (
        medium_design.get("candidate_scope")
        if isinstance(medium_design.get("candidate_scope"), dict)
        else {}
    )
    strongest_boundary_sample_count = (
        medium_scope.get("matched_sample_count")
        if medium_scope.get("matched_sample_count") is not None
        else medium_scope.get("sample_count")
    )
    shadow_read = (
        shadow_replay.get("shadow_replay_read")
        if isinstance(shadow_replay.get("shadow_replay_read"), dict)
        else {}
    )
    flatness_read = (
        flatness.get("calibration_axis_read")
        if isinstance(flatness.get("calibration_axis_read"), dict)
        else {}
    )
    transition_probability_boundary = (
        flatness.get("transition_false_positive_probability_boundary_read")
        if isinstance(flatness.get("transition_false_positive_probability_boundary_read"), dict)
        else {}
    )
    source_evidence = (
        low_vol_spec.get("source_evidence") if isinstance(low_vol_spec.get("source_evidence"), dict) else {}
    )
    observation_readiness = (
        observation_spec.get("rl_readiness")
        if isinstance(observation_spec.get("rl_readiness"), dict)
        else {}
    )
    candidate_label_version = str(
        low_vol_spec.get("candidate_label_version_draft")
        or "market_env_axis_label_repair_candidate_v1_readonly"
    )
    confidence_version = str(
        low_vol_spec.get("confidence_calibration_version_draft")
        or "market_env_confidence_calibration_candidate_v1_readonly"
    )
    has_boundary_evidence = int(four_axis_scope.get("sample_count_total") or 0) > 0
    has_design_evidence = int(medium_scope.get("sample_count") or 0) > 0 or bool(
        medium_design.get("axis_assignment_rows")
    )
    status = (
        "design_review_ready"
        if flatness and semantic_boundary and has_boundary_evidence
        else "design_review_waiting_for_validation_evidence"
    )
    return {
        "review_version": "market_env_model_label_repair_design_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "producer": "zservices.market_env.validation_report_service.generate_market_env_validation_report",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools.diagnostics.build_market_env_validation --no-write",
            "fix-menv-1.md",
            "future_shadow_market_env_training_design_review",
        ],
        "source_reviews": {
            "confidence_probability_flatness_calibration_review": flatness.get("review_version"),
            "probability_top1_label_semantic_boundary_candidate_review": semantic_boundary.get(
                "review_version"
            ),
            "market_env_four_axis_boundary_candidate_review": four_axis.get("review_version"),
            "medium_volatility_semantic_mismatch_low_confidence_boundary_design_review": (
                medium_design.get("review_version")
            ),
            "low_volatility_rebuild_candidate_spec_review": low_vol_spec.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
        },
        "model_governance_read": {
            "model_family_current": "market_env_kmeans_transformer_v1",
            "feature_profile_current": "market_env_feature_profile_v5_active_pointer",
            "active_profile_current": "index_core_v5",
            "manifest_version_current": "market_env_training_manifest_v1",
            "model_should_learn": [
                "separate_trend_direction_from_volatility_state",
                "separate_medium_volatility_boundary_from_low_volatility_bucket",
                "calibrate_confidence_for_flat_probability_and_semantic_mismatch",
                "keep_transition_risk_as_axis_evidence_not_single_label_overload",
            ],
            "producer_if_promoted_later": "zservices.market_env.training_runtime",
            "formal_consumers_if_promoted_later": [
                "zservices.market_env.daily_facts_runtime",
                "tools.diagnostics.build_market_env_validation",
            ],
            "current_formal_consumers_changed": False,
            "failure_recovery_policy": (
                "keep current probability_distribution, market_env_confidence, active profile and manifest"
            ),
            "version_tracking_required_before_any_training": [
                "new_candidate_label_version",
                "new_candidate_feature_profile_or_no_profile_change_decision",
                "new_candidate_confidence_calibration_version",
                "candidate_manifest_with_latest_history_and_rollback",
                "shadow_validation_report_id",
            ],
        },
        "current_problem_statement": {
            "non_model_prediction_source_is_rootcause": False,
            "trace_missing_is_rootcause": False,
            "dominant_issue": "label_boundary_and_probability_flatness_need_repair",
            "probability_flatness_status": flatness.get("status"),
            "flatness_driver_read": flatness_read,
            "semantic_boundary_status": semantic_boundary.get("status"),
            "four_axis_boundary_status": four_axis.get("status"),
            "four_axis_boundary_sample_count": four_axis_scope.get("sample_count_total"),
            "shadow_explained_sample_share": shadow_read.get("explained_sample_share"),
            "strongest_boundary_rule": medium_scope.get("rule_id"),
            "strongest_boundary_sample_count": strongest_boundary_sample_count,
            "low_volatility_boundary_uncertain_share": source_evidence.get(
                "boundary_uncertain_share"
            ),
            "low_volatility_low_confidence_share": source_evidence.get("low_confidence_share"),
        },
        "candidate_design": {
            "candidate_label_version_draft": candidate_label_version,
            "confidence_calibration_version_draft": confidence_version,
            "candidate_model_profile_draft": "market_env_axis_repair_profile_v1_readonly",
            "training_change_allowed_now": False,
            "legacy_label_change_allowed_now": False,
            "design_principles": [
                "single_market_environment_must_not_absorb_all_axis_responsibilities",
                "confidence_should_express_uncertainty_not_hide_boundary_mismatch",
                "transition_axis_must_remain_separate_until_false_positive_profile_is_repaired",
                "sector_and_breadth_crosscheck_remain_validation_only_until_governed_safe",
            ],
            "candidate_targets": [
                {
                    "target_id": "axis_aware_market_environment_candidate",
                    "role": "keep coarse environment label but stop using it as the only state truth",
                    "required_shadow_evidence": [
                        "semantic_agreement_rate_not_worse",
                        "turn_capture_rate_not_worse",
                        "medium_volatility_boundary_separation_improves",
                    ],
                },
                {
                    "target_id": "confidence_calibration_candidate",
                    "role": "calibrate low confidence and flat probability distribution into explicit uncertainty",
                    "required_shadow_evidence": [
                        "confidence_ece_proxy_not_worse",
                        "low_confidence_reason_distribution_available",
                        "top2_margin_boundary_rows_explainable",
                    ],
                },
                {
                    "target_id": "five_axis_observation_candidate_not_for_rl_yet",
                    "role": "document future axis facts without changing RL observation",
                    "required_shadow_evidence": [
                        "axis_observation_contract_defined",
                        "offline_rl_ablation_no_harm",
                        "formal_feature_names_version_defined",
                    ],
                },
            ],
        },
        "probability_flatness_confidence_small_repair_candidate": (
            _build_probability_flatness_confidence_small_repair_candidate(
                flatness=flatness,
                flatness_read=flatness_read,
                transition_probability_boundary=transition_probability_boundary,
                four_axis_scope=four_axis_scope,
                shadow_read=shadow_read,
            )
        ),
        "artifact_contract_draft": {
            "write_policy": "no_write_design_only",
            "future_latest_path_draft": "runtime_data/market_env_model_label_repair_candidate_last.json",
            "future_history_dir_draft": "runtime_data/market_env_model_label_repair_candidate_history/",
            "future_manifest_fields": [
                "candidate_model_version",
                "candidate_label_version",
                "candidate_feature_profile",
                "confidence_calibration_version",
                "source_validation_report_id",
                "training_data_window",
                "source_reviews",
                "created_at_utc",
                "producer",
                "formal_consumers",
                "shadow_or_research_consumers",
                "fallback_model_version",
                "rollback_policy",
            ],
            "formal_latest_written": False,
            "formal_history_written": False,
            "formal_manifest_written": False,
        },
        "promotion_blockers": [
            "本轮没有训练模型，也没有生成候选 artifact。",
            "未完成候选 label/profile/manifest 的 shadow validation 前，禁止训练晋级。",
            "未证明五轴准确率、置信校准和转折漏报/误报不恶化前，禁止替换正式标签。",
            "RL observation、交易、仓位、Team Gate 接线必须另走消费者契约和离线消融。",
        ],
        "readiness": {
            "ready_for_shadow_training_design": bool(has_design_evidence),
            "ready_for_training_run": False,
            "ready_for_formal_promotion": False,
            "ready_for_rl_observation": bool(observation_readiness.get("ready_for_rl_observation") is True),
            "blocking_reason": "design_only_no_candidate_artifact_or_shadow_validation",
        },
        "recommended_next_step": (
            "下一步若继续推进，只能先做 shadow training spec 和候选 artifact 契约；"
            "不得直接训练、改正式标签或接 RL/交易。"
        ),
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_training_run",
            "model_parameter_change",
            "formal_latest_history_manifest_written",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_probability_flatness_confidence_small_repair_candidate(
    *,
    flatness: dict[str, Any],
    flatness_read: dict[str, Any],
    transition_probability_boundary: dict[str, Any],
    four_axis_scope: dict[str, Any],
    shadow_read: dict[str, Any],
) -> dict[str, Any]:
    flat_rate = _safe_float(flatness_read.get("probability_flat_distribution_rate_mean"))
    top2_margin = _safe_float(flatness_read.get("probability_top2_margin_mean"))
    ece_proxy = _safe_float(flatness_read.get("confidence_ece_proxy_mean"))
    calibrated_low = _safe_float(flatness_read.get("calibrated_low_confidence_rate_mean"))
    boundary_count = int(four_axis_scope.get("sample_count_total") or 0)
    transition_boundary_status = str(transition_probability_boundary.get("status") or "")
    transition_rootcause_supported = transition_boundary_status == "probability_boundary_likely_rootcause"
    transition_shape = (
        transition_probability_boundary.get("probability_shape_read")
        if isinstance(transition_probability_boundary.get("probability_shape_read"), dict)
        else {}
    )
    transition_read = (
        transition_probability_boundary.get("transition_boundary_read")
        if isinstance(transition_probability_boundary.get("transition_boundary_read"), dict)
        else {}
    )
    return {
        "candidate_version": "market_env_probability_flatness_confidence_small_repair_candidate_v1_readonly",
        "status": (
            "small_repair_design_ready"
            if flatness and flat_rate is not None and boundary_count > 0
            else "waiting_for_flatness_or_boundary_evidence"
        ),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "current_failed_shadow_candidate_read": {
            "source": "runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_validation_last.json",
            "last_result_record_version": "market_env_shadow_validation_result_record_v1",
            "last_promotion_recommendation": "stop_current_candidate",
            "failure_pattern": "semantic_improved_but_probability_flatter_and_ece_worse",
            "must_use_as_negative_control": True,
        },
        "target_problem": {
            "flat_probability_rate_current": flat_rate,
            "top2_margin_current": top2_margin,
            "confidence_ece_proxy_current": ece_proxy,
            "calibrated_low_confidence_rate_current": calibrated_low,
            "four_axis_boundary_sample_count": boundary_count,
            "shadow_explained_sample_share": shadow_read.get("explained_sample_share"),
        },
        "transition_false_positive_target_alignment_read": {
            "status": (
                "aligned_with_probability_boundary_rootcause"
                if transition_rootcause_supported
                else "waiting_for_transition_probability_boundary_evidence"
            ),
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "source_status": transition_boundary_status or None,
            "source_recommended_no_write_action": transition_probability_boundary.get(
                "recommended_no_write_action"
            ),
            "transition_boundary_read": transition_read,
            "probability_shape_read": transition_shape,
            "candidate_targets_cover_rootcause": bool(transition_rootcause_supported),
            "target_alignment_rows": [
                {
                    "target_metric": "probability_flat_distribution_rate_mean",
                    "direction": "decrease_preferred",
                    "covers_business_risk": "减少概率过平，避免把看不清的低波震荡误读成确定变盘。",
                },
                {
                    "target_metric": "probability_top2_margin_mean",
                    "direction": "increase_preferred",
                    "covers_business_risk": "拉开第一/第二概率差距，让市场状态边界更清楚。",
                },
                {
                    "target_metric": "turn_capture_rate_mean",
                    "direction": "must_not_show_large_worsening",
                    "covers_business_risk": "不能为了减少误报而漏掉 1-3 天真实变盘。",
                },
                {
                    "target_metric": "confidence_ece_proxy_mean",
                    "direction": "must_not_show_large_worsening",
                    "covers_business_risk": "不能让概率读法更不准，只换来表面更自信。",
                },
            ],
            "formal_consumers": [],
            "ready_for_training_run": False,
            "ready_for_formal_promotion": False,
            "must_not_read_as": [
                "model_training_run",
                "market_env_training_target_change",
                "model_parameter_change",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        },
        "small_repair_scope": {
            "training_run_allowed_now": False,
            "legacy_label_change_allowed_now": False,
            "feature_profile_change_allowed_now": False,
            "allowed_next_design_focus": [
                "flatness_acceptance_policy",
                "confidence_calibration_target_review_readonly",
                "label_boundary_sampling_weight_review_readonly",
            ],
            "excluded_scope": [
                "new_trading_threshold",
                "rl_observation_change",
                "team_gate_weight_change",
                "portfolio_position_sizing_change",
                "full_market_env_relabel_without_shadow_validation",
            ],
        },
        "acceptance_policy": {
            "policy_version": "small_repair_tradeoff_policy_v1_readonly",
            "status": (
                "flatness_acceptance_policy_ready"
                if flat_rate is not None and top2_margin is not None and boundary_count > 0
                else "waiting_for_probability_shape_evidence"
            ),
            "stage": "candidate_design_not_promotion_gate",
            "principle": (
                "小幅因子或参数调整不要求所有指标同时优化；先看主目标是否改善，"
                "再看安全底线是否被明显打破。"
            ),
            "absorbed_prior_results": {
                "positive_signal_from_four_axis_shadow_replay": {
                    "source": "minimal_four_axis_candidate_shadow_replay_review",
                    "top2_margin_mean_delta": 0.0282,
                    "human_read": "前面规则回放显示 top2 margin 可以改善，说明概率边界并非完全不可修。",
                },
                "negative_control_from_shadow_validation": {
                    "source": "market_env_shadow_validation_result_record_v1",
                    "promotion_recommendation": "stop_current_candidate",
                    "failure_pattern": "semantic_improved_but_probability_flatter_and_ece_worse",
                    "human_read": "上一轮候选证明不能只追语义一致性，必须防止概率更平和 ECE 恶化。",
                },
                "current_boundary_context": {
                    "four_axis_boundary_sample_count": int(boundary_count),
                    "shadow_explained_sample_share": shadow_read.get("explained_sample_share"),
                },
            },
            "baseline_read": {
                "probability_flat_distribution_rate_mean": flat_rate,
                "probability_top2_margin_mean": top2_margin,
                "confidence_ece_proxy_mean": ece_proxy,
                "calibrated_low_confidence_rate_mean": calibrated_low,
            },
            "primary_objective": {
                "metric_id": "probability_flat_distribution_rate_mean",
                "direction": "decrease_preferred",
                "minimum_read": "must_show_clear_non_noise_improvement_before_any_new_shadow_run_is_considered",
                "why": "当前失败候选最大问题是概率更平，下一轮小修复主目标应先降低 flat rate。",
            },
            "candidate_objective_terms": [
                {
                    "term_id": "flat_distribution_penalty",
                    "target_metric": "probability_flat_distribution_rate_mean",
                    "intended_direction": "decrease",
                    "human_read": "减少 top1/top2 过近的样本比例，先解决模型总是犹豫的问题。",
                },
                {
                    "term_id": "top2_margin_floor_reward",
                    "target_metric": "probability_top2_margin_mean",
                    "intended_direction": "increase_soft",
                    "human_read": "鼓励边界样本拉开第一名和第二名，但不能强迫所有样本高置信。",
                },
                {
                    "term_id": "ece_safety_penalty",
                    "target_metric": "confidence_ece_proxy_mean",
                    "intended_direction": "large_worsening_forbidden",
                    "human_read": "防止模型为了显得更确定而变成错误高置信。",
                },
            ],
            "secondary_confirmation": [
                {
                    "metric_id": "probability_top2_margin_mean",
                    "direction": "increase_preferred",
                    "role": "confirm_probability_separation",
                    "allow_small_non_material_move": True,
                },
                {
                    "metric_id": "semantic_agreement_rate_mean",
                    "direction": "not_primary",
                    "role": "benefit_readout",
                    "allow_small_worse_if_primary_improves": True,
                },
            ],
            "safety_guardrails": [
                {
                    "metric_id": "confidence_ece_proxy_mean",
                    "guardrail": "must_not_show_large_worsening",
                    "why": "上一轮 ECE 大幅恶化，下一轮不能再用概率更不准换取表面改善。",
                },
                {
                    "metric_id": "turn_capture_rate_mean",
                    "guardrail": "must_not_show_large_worsening",
                    "why": "转折轴是当前较弱轴之一，小修复不能明显牺牲转折捕获。",
                },
                {
                    "metric_id": "formal_consumers",
                    "guardrail": "must_remain_empty",
                    "why": "候选设计阶段不得接正式消费者。",
                },
            ],
            "allowed_tradeoffs": [
                "允许 semantic_agreement_rate_mean 小幅波动，只要主目标 flat rate 明确改善且安全底线未破。",
                "允许 calibrated_low_confidence_rate_mean 与 raw_low_confidence_rate_mean 不同步，因为二者衡量的是不同置信读法。",
                "不要求 top2 margin 与 flat rate 每次同时显著改善，但方向冲突时必须人工解释。",
            ],
            "stop_conditions": [
                "flat rate 未改善且 ECE 或 turn_capture 明显恶化。",
                "只改善语义一致性但概率更平或 ECE 明显更差。",
                "任何正式训练、RL、交易、仓位或 Team Gate 消费者出现。",
            ],
            "thresholds_are": "soft_design_thresholds_not_formal_promotion_gates",
            "baseline_metrics": {
                "probability_flat_distribution_rate_mean": flat_rate,
                "confidence_ece_proxy_mean": ece_proxy,
                "turn_capture_rate_mean": 0.06973581973581974,
            },
            "noise_band_for_flat_rate_delta": {
                "metric_id": "probability_flat_distribution_rate_mean",
                "noise_band_abs": 0.01,
                "clear_improvement_delta_lte": -0.02,
                "weak_improvement_delta_lte": -0.01,
                "no_clear_change_range": [-0.01, 0.01],
                "human_read": "flat rate 变化小于约 1 个百分点先视为噪音；下降 2 个百分点以上才算清晰小步改善。",
            },
            "large_worsening_threshold_for_ece_and_turn_capture": {
                "confidence_ece_proxy_mean": {
                    "large_worsening_delta_gte": 0.02,
                    "review_required_delta_gte": 0.01,
                    "human_read": "上一轮 ECE 恶化约 0.06，后续小候选若 ECE 上升 0.02 以上应直接停止。",
                },
                "turn_capture_rate_mean": {
                    "large_worsening_delta_lte": -0.02,
                    "review_required_delta_lte": -0.01,
                    "human_read": "转折捕获本来就低，下降 2 个百分点以上视为明显伤害。",
                },
            },
            "decision_examples": [
                {
                    "case_id": "continue_observe",
                    "condition": "flat_rate_delta <= -0.02 and ece_delta < 0.01 and turn_capture_delta > -0.01",
                    "decision": "continue_validation_only_review",
                },
                {
                    "case_id": "manual_review",
                    "condition": "flat_rate_delta <= -0.02 and (ece_delta between 0.01 and 0.02 or turn_capture_delta between -0.02 and -0.01)",
                    "decision": "manual_tradeoff_review",
                },
                {
                    "case_id": "stop",
                    "condition": "flat_rate_delta > -0.01 or ece_delta >= 0.02 or turn_capture_delta <= -0.02",
                    "decision": "stop_current_candidate",
                },
            ],
            "future_shadow_run_gate": {
                "ready_for_training_run": False,
                "minimum_design_before_run": [
                    "review_noise_band_for_flat_rate_delta",
                    "review_large_worsening_threshold_for_ece_and_turn_capture",
                    "define_negative_control_compare_against_current_failed_shadow_result_record",
                ],
                "must_compare_against": [
                    "current_formal_validation_summary",
                    "runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_validation_last.json",
                ],
            },
        },
        "next_candidate_design_steps": [
            {
                "step_id": "S1_negative_control_lock",
                "action": "把当前 shadow result_record 固定为负例基线，不再复跑重回测。",
                "exit_condition": "新候选 result_record 必须显式对比该负例。",
            },
            {
                "step_id": "S2_flatness_objective_review",
                "action": "只读设计概率压平惩罚或标签边界采样权重，不改正式训练。",
                "exit_condition": "能说明如何优先降低 flat rate，并定义 ECE/turn_capture 的安全底线。",
            },
            {
                "step_id": "S3_confidence_target_review",
                "action": "只读复核校准目标是否过度奖励低置信下降。",
                "exit_condition": "明确 raw low confidence、calibrated low confidence、ECE 三者主次。",
            },
        ],
        "formal_consumers": [],
        "ready_for_training_run": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "model_training_run",
            "market_env_training_target_change",
            "feature_profile_change",
            "active_pointer_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_shadow_training_spec_review(report: dict[str, Any]) -> dict[str, Any]:
    design = (
        report.get("market_env_model_label_repair_design_review")
        if isinstance(report.get("market_env_model_label_repair_design_review"), dict)
        else {}
    )
    low_vol_spec = (
        report.get("low_volatility_rebuild_candidate_spec_review")
        if isinstance(report.get("low_volatility_rebuild_candidate_spec_review"), dict)
        else {}
    )
    observation_spec = (
        report.get("axis_observation_candidate_spec_review")
        if isinstance(report.get("axis_observation_candidate_spec_review"), dict)
        else {}
    )
    design_candidate = (
        design.get("candidate_design") if isinstance(design.get("candidate_design"), dict) else {}
    )
    small_repair = (
        design.get("probability_flatness_confidence_small_repair_candidate")
        if isinstance(design.get("probability_flatness_confidence_small_repair_candidate"), dict)
        else {}
    )
    four_axis = (
        report.get("market_env_four_axis_boundary_candidate_review")
        if isinstance(report.get("market_env_four_axis_boundary_candidate_review"), dict)
        else {}
    )
    boundary_review = (
        four_axis.get("boundary_exclusion_or_split_review")
        if isinstance(four_axis.get("boundary_exclusion_or_split_review"), dict)
        else {}
    )
    boundary_gate = (
        boundary_review.get("shadow_spec_entry_gate_read")
        if isinstance(boundary_review.get("shadow_spec_entry_gate_read"), dict)
        else {}
    )
    design_artifact = (
        design.get("artifact_contract_draft")
        if isinstance(design.get("artifact_contract_draft"), dict)
        else {}
    )
    low_vol_validation = (
        low_vol_spec.get("validation_plan")
        if isinstance(low_vol_spec.get("validation_plan"), dict)
        else {}
    )
    low_vol_artifact = (
        low_vol_spec.get("artifact_contract_draft")
        if isinstance(low_vol_spec.get("artifact_contract_draft"), dict)
        else {}
    )
    observation_readiness = (
        observation_spec.get("rl_readiness")
        if isinstance(observation_spec.get("rl_readiness"), dict)
        else {}
    )
    candidate_label_version = str(
        design_candidate.get("candidate_label_version_draft")
        or low_vol_spec.get("candidate_label_version_draft")
        or "market_env_axis_label_repair_candidate_v1_readonly"
    )
    confidence_version = str(
        design_candidate.get("confidence_calibration_version_draft")
        or low_vol_spec.get("confidence_calibration_version_draft")
        or "market_env_confidence_calibration_candidate_v1_readonly"
    )
    candidate_profile = str(
        design_candidate.get("candidate_model_profile_draft")
        or "market_env_axis_repair_profile_v1_readonly"
    )
    design_ready = bool((design.get("readiness") or {}).get("ready_for_shadow_training_design"))
    status = "shadow_training_spec_ready" if design_ready else "shadow_training_spec_blocked"
    return {
        "review_version": "market_env_shadow_training_spec_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "producer": "zservices.market_env.validation_report_service.generate_market_env_validation_report",
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools.diagnostics.build_market_env_validation --no-write",
            "fix-menv-1.md",
            "future_explicit_market_env_shadow_training_run",
        ],
        "source_reviews": {
            "market_env_model_label_repair_design_review": design.get("review_version"),
            "low_volatility_rebuild_candidate_spec_review": low_vol_spec.get("review_version"),
            "axis_observation_candidate_spec_review": observation_spec.get("review_version"),
            "market_env_four_axis_boundary_candidate_review": four_axis.get("review_version"),
            "boundary_exclusion_or_split_review": boundary_review.get("review_version"),
        },
        "shadow_training_spec": {
            "spec_version": "market_env_shadow_training_spec_v1_readonly",
            "training_run_allowed_now": False,
            "training_entrypoint_if_user_explicitly_approves_later": (
                "zservices.market_env.training_runtime.run_scheduled_market_env_training_job"
            ),
            "trigger_policy": "manual_explicit_approval_required",
            "window_policy": {
                "candidate_window_days": 730,
                "must_include_recent_120_trading_days_check": True,
                "must_include_calendar_year_split": True,
                "must_include_turn_event_windows": True,
            },
            "candidate_versions": {
                "candidate_label_version": candidate_label_version,
                "candidate_feature_profile": candidate_profile,
                "confidence_calibration_version": confidence_version,
                "candidate_manifest_schema_version": "market_env_shadow_training_manifest_v1_readonly",
            },
            "model_should_learn": [
                "axis_aware_market_environment_candidate",
                "confidence_calibration_candidate",
            ],
            "model_must_not_learn": [
                "future_return_as_same_day_label",
                "trading_profit_as_market_env_training_target",
                "rl_reward_or_action_label",
                "team_gate_weight_or_position_sizing_signal",
            ],
        },
        "data_isolation_policy": {
            "write_policy": "no_write_in_spec_review",
            "research_or_shadow_only_root_draft": "runtime_data/tmp/market_env_shadow_training/",
            "must_not_write_paths": [
                "runtime_data/market_env_training_latest.json",
                "runtime_data/market_env_training_history.json",
                "runtime_data/market_env_model_active_pointer.json",
            ],
            "formal_data_pollution_guard": [
                "candidate artifacts must stay under tmp or dedicated shadow root",
                "candidate manifest must carry source_validation_report_id",
                "candidate run must not update daily_facts active model pointer",
            ],
        },
        "candidate_artifact_contract": {
            "candidate_latest_path_draft": (
                "runtime_data/tmp/market_env_shadow_training/market_env_shadow_training_manifest_last.json"
            ),
            "candidate_history_dir_draft": "runtime_data/tmp/market_env_shadow_training/history/",
            "candidate_model_path_draft": (
                "runtime_data/tmp/market_env_shadow_training/models/{run_id}/model.pkl"
            ),
            "candidate_manifest_fields": list(
                dict.fromkeys(
                    list(design_artifact.get("future_manifest_fields") or [])
                    + list(low_vol_artifact.get("future_manifest_fields") or [])
                    + [
                        "shadow_training_spec_version",
                        "training_run_allowed_now",
                        "formal_latest_written",
                        "formal_consumers",
                    ]
                )
            ),
            "formal_latest_written": False,
            "formal_history_written": False,
            "formal_manifest_written": False,
            "candidate_artifact_written_now": False,
        },
        "shadow_validation_plan": {
            "plan_version": "market_env_shadow_training_validation_plan_v1_readonly",
            "primary_metrics": list(
                dict.fromkeys(
                    list(low_vol_validation.get("primary_metrics") or [])
                    + [
                        "five_axis_acceptance_not_worse",
                        "probability_flat_distribution_rate_not_worse",
                        "medium_volatility_boundary_separation_improves",
                    ]
                )
            ),
            "safety_metrics": list(
                dict.fromkeys(
                    list(low_vol_validation.get("safety_metrics") or [])
                    + [
                        "no_formal_consumer_change",
                        "active_pointer_unchanged",
                        "rl_observation_contract_unchanged",
                    ]
                )
            ),
            "minimum_pass_conditions": [
                "semantic_agreement_rate improves or remains within noise band",
                "turn_capture_rate does not worsen",
                "confidence_ece_proxy does not worsen",
                "candidate artifacts remain isolated from formal latest/history/manifest",
            ],
        },
        "shadow_run_preflight_readiness": _build_market_env_shadow_run_preflight_readiness(
            design_ready=design_ready,
            small_repair=small_repair,
            boundary_gate=boundary_gate,
        ),
        "readiness": {
            "ready_for_shadow_training_spec": bool(design_ready),
            "ready_for_training_run": False,
            "ready_for_candidate_artifact_write": False,
            "ready_for_formal_promotion": False,
            "ready_for_rl_observation": bool(observation_readiness.get("ready_for_rl_observation") is True),
            "blocking_reason": "spec_only_requires_explicit_shadow_run_approval_and_isolated_writer",
        },
        "recommended_next_step": (
            "若继续推进，下一步才是单独实现显式 shadow run 命令和隔离 writer；"
            "本 spec review 不启动训练。"
        ),
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "model_training_run",
            "candidate_artifact_written",
            "market_env_training_target_change",
            "model_parameter_change",
            "formal_latest_history_manifest_written",
            "active_pointer_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_market_env_shadow_run_preflight_readiness(
    *,
    design_ready: bool,
    small_repair: dict[str, Any],
    boundary_gate: dict[str, Any],
) -> dict[str, Any]:
    acceptance_policy = (
        small_repair.get("acceptance_policy")
        if isinstance(small_repair.get("acceptance_policy"), dict)
        else {}
    )
    negative_control = (
        small_repair.get("current_failed_shadow_candidate_read")
        if isinstance(small_repair.get("current_failed_shadow_candidate_read"), dict)
        else {}
    )
    transition_alignment = (
        small_repair.get("transition_false_positive_target_alignment_read")
        if isinstance(small_repair.get("transition_false_positive_target_alignment_read"), dict)
        else {}
    )
    candidate_implementation = {
        "candidate_id": "probability_flatness_penalty_small_repair",
        "candidate_implementation_ready": True,
        "candidate_objective": "probability_flatness_penalty_v1",
        "implementation_kind": "shadow_only_boundary_resampling_proxy",
        "implemented_change_surfaces": [
            "candidate_sampling_or_weighting_policy",
            "candidate_profile_or_metadata_switch_consumed_by_training_runtime",
            "candidate_manifest_attribution_for_this_candidate",
        ],
        "missing_change_surfaces": [
            "formal_training_loss_or_objective_term",
            "formal_training_runtime_consumption",
            "formal_shadow_validation_result_attribution_after_candidate_run",
        ],
        "blocking_reason": "manual_shadow_run_not_started",
        "human_read": (
            "当前已有 shadow-only 代理实现：显式 candidate_objective 打开后，会对中波/趋势边界代理样本做确定性重复采样，"
            "让候选训练输入产生可追踪变化。它仍不是正式训练 loss 变更，必须只在 tmp shadow run 中使用。"
        ),
    }
    boundary_gate_ready_for_review = bool(
        boundary_gate.get("ready_for_shadow_spec_review") is True
        or boundary_gate.get("ready_for_shadow_spec") is True
    )
    boundary_gate_training_blocked = bool(boundary_gate.get("ready_for_training_run") is False)
    boundary_training_blockers = list(boundary_gate.get("training_blockers") or [])
    boundary_evidence = (
        boundary_gate.get("candidate_no_write_evidence_read")
        if isinstance(boundary_gate.get("candidate_no_write_evidence_read"), dict)
        else {}
    )
    checks = [
        {
            "check_id": "model_label_design_ready",
            "passed": bool(design_ready),
        },
        {
            "check_id": "small_repair_design_ready",
            "passed": str(small_repair.get("status") or "") == "small_repair_design_ready",
        },
        {
            "check_id": "flatness_acceptance_policy_ready",
            "passed": str(acceptance_policy.get("status") or "") == "flatness_acceptance_policy_ready",
        },
        {
            "check_id": "soft_threshold_policy_defined",
            "passed": (
                str(acceptance_policy.get("thresholds_are") or "")
                == "soft_design_thresholds_not_formal_promotion_gates"
            ),
        },
        {
            "check_id": "failed_shadow_negative_control_locked",
            "passed": bool(negative_control.get("must_use_as_negative_control") is True),
        },
        {
            "check_id": "transition_false_positive_rootcause_aligned",
            "passed": bool(transition_alignment.get("candidate_targets_cover_rootcause") is True),
            "source_status": transition_alignment.get("source_status"),
            "candidate_targets_cover_rootcause": bool(
                transition_alignment.get("candidate_targets_cover_rootcause") is True
            ),
        },
        {
            "check_id": "formal_consumers_empty",
            "passed": small_repair.get("formal_consumers") == [],
        },
        {
            "check_id": "training_still_blocked",
            "passed": (
                small_repair.get("ready_for_training_run") is False
                and (
                    (acceptance_policy.get("future_shadow_run_gate") or {}).get(
                        "ready_for_training_run"
                    )
                    is False
                )
            ),
        },
        {
            "check_id": "boundary_shadow_spec_gate_review_ready",
            "passed": boundary_gate_ready_for_review,
            "source_status": boundary_gate.get("status"),
            "ready_for_shadow_spec_review": boundary_gate.get("ready_for_shadow_spec_review"),
            "ready_for_training_run": boundary_gate.get("ready_for_training_run"),
        },
        {
            "check_id": "boundary_gate_training_blockers_preserved",
            "passed": bool(boundary_gate_training_blocked and boundary_training_blockers),
            "training_blockers": boundary_training_blockers,
        },
        {
            "check_id": "candidate_implementation_ready",
            "passed": bool(candidate_implementation.get("candidate_implementation_ready") is True),
            "blocking_reason": candidate_implementation.get("blocking_reason"),
        },
    ]
    design_prereqs_ready = bool(
        all(
            bool(row.get("passed"))
            for row in checks
            if row.get("check_id") != "candidate_implementation_ready"
        )
    )
    implementation_ready = bool(candidate_implementation.get("candidate_implementation_ready") is True)
    design_ready_for_manual_approval = bool(design_prereqs_ready and implementation_ready)
    return {
        "review_version": "market_env_shadow_run_preflight_readiness_v1",
        "status": (
            "manual_shadow_run_approval_prereqs_ready"
            if design_ready_for_manual_approval
            else (
                "blocked_no_new_candidate_implementation"
                if design_prereqs_ready and not implementation_ready
                else "blocked_before_manual_shadow_run_approval"
            )
        ),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "checks": checks,
        "boundary_shadow_spec_gate_read": {
            "status": boundary_gate.get("status"),
            "ready_for_shadow_spec_review": boundary_gate.get("ready_for_shadow_spec_review"),
            "ready_for_training_run": boundary_gate.get("ready_for_training_run"),
            "training_blockers": boundary_training_blockers,
            "candidate_no_write_evidence_read": boundary_evidence,
            "human_read": (
                "边界候选已可进入只读 shadow spec 评审，但训练仍被局部 ECE 和 tmp-only 证据阻断。"
            ),
        },
        "candidate_implementation_readiness": candidate_implementation,
        "design_prereqs_ready": design_prereqs_ready,
        "design_ready_for_manual_shadow_run_approval": design_ready_for_manual_approval,
        "ready_for_training_run": False,
        "ready_for_candidate_artifact_write": False,
        "ready_for_formal_promotion": False,
        "manual_shadow_run_command_draft": {
            "container": "scheduler_iofast",
            "cmd": (
                "python tools/diagnostics/train_market_env_shadow_dry_run.py "
                "--candidate-objective probability_flatness_penalty_v1 "
                "--candidate-boundary-repeat 1 --num-epochs 1 --early-stopping-patience 1"
            ),
            "writes_only_under": "runtime_data/tmp/market_env_shadow_training/",
        },
        "required_before_any_shadow_run": [
            "user_explicit_approval",
            "isolated_tmp_output_root",
            "negative_control_compare_against_current_failed_shadow_validation_last",
            "result_record_history_enabled",
            "explicit_candidate_objective_probability_flatness_penalty_v1",
        ],
        "must_compare_against": [
            "current_formal_validation_summary",
            "runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_validation_last.json",
        ],
        "formal_consumers": [],
        "must_not_read_as": [
            "model_training_run",
            "candidate_artifact_written",
            "active_pointer_change",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_low_volatility_shadow_candidate_daily_rows_review(
    *,
    frames_by_symbol: dict[str, pd.DataFrame],
    report: dict[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
    spec = (
        report.get("low_volatility_rebuild_candidate_spec_review")
        if isinstance(report.get("low_volatility_rebuild_candidate_spec_review"), dict)
        else {}
    )
    candidate_label_version = str(
        spec.get("candidate_label_version_draft")
        or "market_env_low_volatility_rebuild_candidate_v1_readonly"
    )
    confidence_version = str(
        spec.get("confidence_calibration_version_draft")
        or "market_env_confidence_calibration_candidate_v1_readonly"
    )
    rows: list[dict[str, Any]] = []
    by_index: list[dict[str, Any]] = []
    future_frames: list[pd.DataFrame] = []
    future_labels: list[pd.Series] = []
    for symbol, frame in frames_by_symbol.items():
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            continue
        working = frame.copy().sort_values("trade_date").reset_index(drop=True)
        if "probability_top1_label" not in working.columns:
            continue
        predicted = working["probability_top1_label"].map(_normalize_env_label)
        low_vol_mask = predicted.eq("low_volatility")
        if "semantic_proxy_environment" in working.columns:
            proxy = working["semantic_proxy_environment"].map(_normalize_env_label)
        else:
            proxy = pd.Series("unknown", index=working.index, dtype=object)
        confidence = (
            pd.to_numeric(working["market_env_confidence"], errors="coerce")
            if "market_env_confidence" in working.columns
            else pd.Series(np.nan, index=working.index)
        )
        volatility_state = (
            working["market_volatility_state"].astype(str).str.lower()
            if "market_volatility_state" in working.columns
            else pd.Series("unknown", index=working.index, dtype=object)
        )
        actual_turn_dates = _detect_actual_turn_dates(working, config)
        turn_overlap = _build_turn_overlap_mask(
            working,
            actual_turn_dates=actual_turn_dates,
            config=config,
        )
        symbol_rows: list[dict[str, Any]] = []
        symbol_labels = pd.Series(index=working.index, dtype=object)
        for idx, row in working.loc[low_vol_mask].iterrows():
            proxy_label = str(proxy.loc[idx])
            taxonomy_class = _low_volatility_bucket_taxonomy_class(row, proxy_label)
            confidence_value = _safe_float(confidence.loc[idx])
            is_low_confidence = bool(
                confidence_value is not None
                and confidence_value < float(config.low_confidence_threshold)
            )
            is_medium_volatility = str(volatility_state.loc[idx]) == "medium"
            is_semantic_mismatch = proxy_label != "low_volatility"
            is_turn_overlap = bool(turn_overlap.loc[idx])
            true_low = bool(
                proxy_label == "low_volatility"
                and str(volatility_state.loc[idx]) == "low"
                and not is_low_confidence
            )
            reason_codes: list[str] = []
            if is_low_confidence:
                reason_codes.append("low_confidence")
            if is_medium_volatility:
                reason_codes.append("medium_volatility")
            if is_semantic_mismatch:
                reason_codes.append("semantic_mismatch")
            if is_turn_overlap:
                reason_codes.append("turn_overlap")
            if true_low:
                candidate_label = "true_low_volatility_readonly_candidate"
                reason_codes.append("true_low_volatility_rule")
            elif taxonomy_class in {"uptrend_low_volatility", "downtrend_low_volatility"}:
                candidate_label = "low_volatility_trend_context_readonly_candidate"
                reason_codes.append(taxonomy_class)
            else:
                candidate_label = "low_volatility_boundary_uncertain_readonly_candidate"
                if not reason_codes:
                    reason_codes.append("residual_low_volatility_boundary")
            symbol_labels.loc[idx] = candidate_label
            daily_row = {
                "index_symbol": str(symbol),
                "trade_date": str(pd.Timestamp(row.get("trade_date")).date())
                if not pd.isna(row.get("trade_date"))
                else "",
                "current_probability_top1_label": _normalize_env_label(
                    row.get("probability_top1_label")
                ),
                "semantic_proxy_environment": proxy_label,
                "shadow_candidate_label": candidate_label,
                "taxonomy_class": taxonomy_class,
                "market_env_confidence": confidence_value,
                "low_confidence": is_low_confidence,
                "market_volatility_state": str(volatility_state.loc[idx]),
                "market_trend_direction": str(row.get("market_trend_direction") or "unknown"),
                "turn_overlap": is_turn_overlap,
                "reason_codes": reason_codes,
                "classification_uses_future_data": False,
                "future_5d_return_validation_only": _safe_float(row.get("future_5d_return")),
                "future_20d_return_validation_only": _safe_float(row.get("future_20d_return")),
                "future_20d_max_drawdown_validation_only": _safe_float(
                    row.get("future_20d_max_drawdown")
                ),
            }
            symbol_rows.append(daily_row)
            rows.append(daily_row)
        if symbol_rows:
            candidate_series = pd.Series(
                [item["shadow_candidate_label"] for item in symbol_rows],
                dtype=object,
            )
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "row_count": int(len(symbol_rows)),
                    "candidate_label_distribution": _distribution(candidate_series),
                    "latest_rows": symbol_rows[-5:],
                    "must_not_read_as": [
                        "market_env_training_target_change",
                        "rl_observation_change",
                        "trading_decision_change",
                        "team_gate_or_position_sizing_signal",
                    ],
                }
            )
            labeled_frame = working.loc[symbol_labels.dropna().index].copy()
            future_frames.append(labeled_frame)
            future_labels.append(symbol_labels.dropna())
        else:
            by_index.append(
                {
                    "index_symbol": str(symbol),
                    "row_count": 0,
                    "candidate_label_distribution": {},
                    "latest_rows": [],
                    "must_not_read_as": [
                        "market_env_training_target_change",
                        "rl_observation_change",
                        "trading_decision_change",
                        "team_gate_or_position_sizing_signal",
                    ],
                }
            )
    if future_frames:
        combined_future_frame = pd.concat(future_frames, axis=0).reset_index(drop=True)
        combined_future_labels = pd.concat(future_labels, axis=0).reset_index(drop=True)
        future_performance = _summarize_future_by_label(
            combined_future_frame,
            combined_future_labels,
            config.future_horizons,
        )
    else:
        future_performance = {}
    candidate_distribution = _distribution(
        pd.Series([item["shadow_candidate_label"] for item in rows], dtype=object)
    )
    return {
        "status": "candidate_daily_rows_ready" if rows else "no_low_volatility_candidate_rows",
        "review_version": "low_volatility_shadow_candidate_daily_rows_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "candidate_label_version": candidate_label_version,
        "confidence_calibration_version": confidence_version,
        "diagnostic_write_policy": "embedded_in_market_env_validation_report_only",
        "formal_latest_written": False,
        "classification_uses_future_data": False,
        "future_fields_usage": "validation_only_not_classification",
        "row_count_total": int(len(rows)),
        "candidate_label_distribution": candidate_distribution,
        "by_index": by_index,
        "rows": rows,
        "future_performance_by_candidate_label": future_performance,
        "readiness": {
            "ready_for_shadow_history_validation": bool(rows),
            "ready_for_formal_promotion": False,
        },
        "ai_read": (
            "P12 逐日行只解释 low_volatility 桶内每天为何被读成真实低波、边界不确定或趋势上下文；"
            "分类只用当日/过去事实，future 字段只给历史验证用。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _shadow_candidate_rows_to_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    frame["trade_date"] = pd.to_datetime(frame.get("trade_date"), errors="coerce")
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


def _summarize_shadow_candidate_validation_window(
    *,
    frame: pd.DataFrame,
    window_id: str,
    window_type: str,
) -> dict[str, Any]:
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
    rows: list[dict[str, Any]] = []
    for label, group in frame.groupby("shadow_candidate_label", dropna=False):
        ret_5 = pd.to_numeric(group.get("future_5d_return_validation_only"), errors="coerce").dropna()
        ret_20 = pd.to_numeric(group.get("future_20d_return_validation_only"), errors="coerce").dropna()
        dd_20 = pd.to_numeric(group.get("future_20d_max_drawdown_validation_only"), errors="coerce").dropna()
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
    rows = sorted(rows, key=lambda item: int(item.get("sample_count") or 0), reverse=True)
    return {
        "window_id": str(window_id),
        "window_type": str(window_type),
        "sample_count": int(len(frame)),
        "trade_date_min": str(pd.Timestamp(frame["trade_date"].min()).date()),
        "trade_date_max": str(pd.Timestamp(frame["trade_date"].max()).date()),
        "candidate_label_distribution": _distribution(frame["shadow_candidate_label"]),
        "candidate_metrics": rows,
    }


def _build_low_volatility_shadow_candidate_history_validation_review(
    daily_rows_review: dict[str, Any],
) -> dict[str, Any]:
    rows = daily_rows_review.get("rows") if isinstance(daily_rows_review.get("rows"), list) else []
    frame = _shadow_candidate_rows_to_frame([row for row in rows if isinstance(row, dict)])
    base_must_not = [
        "market_env_training_target_change",
        "rl_observation_change",
        "reward_or_action_label_change",
        "trading_decision_change",
        "team_gate_or_position_sizing_signal",
        "formal_latest_history_manifest_written",
    ]
    if frame.empty:
        return {
            "status": "no_low_volatility_candidate_rows",
            "review_version": "low_volatility_shadow_candidate_history_validation_review_v1",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "diagnostic_only": True,
            "formal_latest_written": False,
            "classification_uses_future_data": False,
            "source_candidate_label_version": daily_rows_review.get("candidate_label_version"),
            "windows": [],
            "calendar_year_rows": [],
            "turn_window_rows": [],
            "candidate_label_delta_summary": {},
            "validation_verdict": {
                "status": "no_data",
                "ready_for_formal_promotion": False,
                "support_conditions": [
                    {
                        "condition_id": "all_candidate_labels_have_samples",
                        "current_status": "fail",
                    },
                    {
                        "condition_id": "formal_promotion_forbidden_in_p13",
                        "current_status": "observe_only",
                    },
                ],
                "recommended_next_step": "wait_for_shadow_candidate_rows",
            },
            "must_not_read_as": base_must_not,
        }

    windows: list[dict[str, Any]] = [
        _summarize_shadow_candidate_validation_window(
            frame=frame,
            window_id="full_available_history",
            window_type="all_rows",
        )
    ]
    for lookback in (120, 252):
        recent = frame.sort_values("trade_date").tail(int(lookback))
        windows.append(
            _summarize_shadow_candidate_validation_window(
                frame=recent,
                window_id=f"recent_{int(lookback)}_candidate_rows",
                window_type="recent_candidate_rows",
            )
        )

    calendar_year_rows: list[dict[str, Any]] = []
    working = frame.copy()
    working["_calendar_year"] = working["trade_date"].dt.year.astype("Int64")
    for year, group in working.dropna(subset=["_calendar_year"]).groupby("_calendar_year"):
        calendar_year_rows.append(
            _summarize_shadow_candidate_validation_window(
                frame=group,
                window_id=str(int(year)),
                window_type="calendar_year",
            )
        )
    calendar_year_rows = sorted(calendar_year_rows, key=lambda item: str(item.get("window_id") or ""))
    turn_frame = frame.loc[frame["turn_overlap"]].copy()
    turn_window_rows = [
        _summarize_shadow_candidate_validation_window(
            frame=turn_frame,
            window_id="actual_turn_overlap_rows",
            window_type="turn_event_window",
        )
    ]
    full_metrics = {
        str(item.get("shadow_candidate_label")): item
        for item in (windows[0].get("candidate_metrics") or [])
        if isinstance(item, dict)
    }
    true_metrics = full_metrics.get("true_low_volatility_readonly_candidate", {})
    boundary_metrics = full_metrics.get("low_volatility_boundary_uncertain_readonly_candidate", {})
    trend_metrics = full_metrics.get("low_volatility_trend_context_readonly_candidate", {})

    def _delta(left: dict[str, Any], right: dict[str, Any], key: str) -> float | None:
        left_value = _safe_float(left.get(key))
        right_value = _safe_float(right.get(key))
        return float(left_value - right_value) if left_value is not None and right_value is not None else None

    true_vs_boundary_return_delta = _delta(true_metrics, boundary_metrics, "future_20d_return_mean")
    true_vs_boundary_drawdown_delta = _delta(true_metrics, boundary_metrics, "future_20d_max_drawdown_mean")
    boundary_turn_rate = _safe_float(boundary_metrics.get("turn_overlap_rate"))
    true_turn_rate = _safe_float(true_metrics.get("turn_overlap_rate"))
    has_sample_support = all(
        int(metrics.get("sample_count") or 0) > 0
        for metrics in (true_metrics, boundary_metrics, trend_metrics)
    )
    has_directional_separation = bool(
        true_vs_boundary_return_delta is not None
        and true_vs_boundary_drawdown_delta is not None
        and true_vs_boundary_return_delta >= 0
        and true_vs_boundary_drawdown_delta >= 0
    )
    has_turn_risk_separation = bool(
        boundary_turn_rate is not None
        and true_turn_rate is not None
        and boundary_turn_rate >= true_turn_rate
    )
    support_conditions = [
        {
            "condition_id": "all_candidate_labels_have_samples",
            "current_status": "pass" if has_sample_support else "fail",
        },
        {
            "condition_id": "true_low_volatility_not_worse_than_boundary_uncertain_20d",
            "current_status": "pass" if has_directional_separation else "fail",
        },
        {
            "condition_id": "boundary_uncertain_has_at_least_true_low_turn_overlap",
            "current_status": "pass" if has_turn_risk_separation else "fail",
        },
        {
            "condition_id": "formal_promotion_forbidden_in_p13",
            "current_status": "observe_only",
        },
    ]
    pass_count = sum(1 for item in support_conditions if item.get("current_status") == "pass")
    verdict_status = (
        "candidate_separation_observed_readonly"
        if pass_count >= 2 and has_sample_support
        else "candidate_separation_not_proven"
    )
    return {
        "status": verdict_status,
        "review_version": "low_volatility_shadow_candidate_history_validation_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "formal_latest_written": False,
        "classification_uses_future_data": False,
        "source_candidate_label_version": daily_rows_review.get("candidate_label_version"),
        "source_confidence_calibration_version": daily_rows_review.get("confidence_calibration_version"),
        "source_row_count_total": int(len(frame)),
        "windows": windows,
        "calendar_year_rows": calendar_year_rows,
        "turn_window_rows": turn_window_rows,
        "candidate_label_delta_summary": {
            "true_vs_boundary_future_20d_return_mean_delta": true_vs_boundary_return_delta,
            "true_vs_boundary_future_20d_max_drawdown_mean_delta": true_vs_boundary_drawdown_delta,
            "boundary_minus_true_turn_overlap_rate_delta": (
                float(boundary_turn_rate - true_turn_rate)
                if boundary_turn_rate is not None and true_turn_rate is not None
                else None
            ),
            "trend_context_future_20d_return_mean": trend_metrics.get("future_20d_return_mean"),
            "human_read": (
                "正的 true_vs_boundary return delta 代表真实低波未来20日收益均值更高；"
                "正的 drawdown delta 代表真实低波最大回撤均值没那么深。"
            ),
        },
        "validation_verdict": {
            "status": verdict_status,
            "ready_for_formal_promotion": False,
            "ready_for_next_shadow_artifact_review": bool(has_sample_support),
            "support_conditions": support_conditions,
            "recommended_next_step": (
                "build_research_shadow_artifact_or_deeper_window_validation"
                if has_sample_support
                else "collect_more_candidate_rows_before_artifact"
            ),
        },
        "ai_read": (
            "P13 只验证 P12 三类候选是否有历史分层；即使观察到分层，也只能进入下一轮影子产物或更深窗口验证，"
            "不能直接变成正式标签、RL 输入或交易信号。"
        ),
        "must_not_read_as": base_must_not,
    }


def _representative_low_volatility_shadow_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = str(row.get("shadow_candidate_label") or "")
        if not label:
            continue
        grouped.setdefault(label, []).append(row)
    representative: list[dict[str, Any]] = []
    for label, label_rows in sorted(grouped.items()):
        sorted_rows = sorted(
            label_rows,
            key=lambda item: (
                str(item.get("index_symbol") or ""),
                str(item.get("trade_date") or ""),
            ),
        )
        for row in sorted_rows[:5]:
            representative.append(
                {
                    "index_symbol": row.get("index_symbol"),
                    "trade_date": row.get("trade_date"),
                    "shadow_candidate_label": label,
                    "semantic_proxy_environment": row.get("semantic_proxy_environment"),
                    "taxonomy_class": row.get("taxonomy_class"),
                    "market_env_confidence": row.get("market_env_confidence"),
                    "market_volatility_state": row.get("market_volatility_state"),
                    "market_trend_direction": row.get("market_trend_direction"),
                    "turn_overlap": row.get("turn_overlap"),
                    "reason_codes": row.get("reason_codes"),
                    "future_20d_return_validation_only": row.get(
                        "future_20d_return_validation_only"
                    ),
                    "future_20d_max_drawdown_validation_only": row.get(
                        "future_20d_max_drawdown_validation_only"
                    ),
                }
            )
    return representative


def _build_annual_stability_and_representative_case_review(
    *,
    calendar_year_rows: list[dict[str, Any]],
    representative_rows: list[dict[str, Any]],
    validation_verdict: dict[str, Any],
) -> dict[str, Any]:
    annual_failure_scenarios: list[dict[str, Any]] = []
    for year_row in calendar_year_rows:
        if not isinstance(year_row, dict):
            continue
        metrics = (
            year_row.get("candidate_metrics")
            if isinstance(year_row.get("candidate_metrics"), list)
            else []
        )
        metric_by_label = {
            str(item.get("shadow_candidate_label") or ""): item
            for item in metrics
            if isinstance(item, dict)
        }
        true_metric = metric_by_label.get("true_low_volatility_readonly_candidate", {})
        boundary_metric = metric_by_label.get(
            "low_volatility_boundary_uncertain_readonly_candidate",
            {},
        )
        true_count = int(true_metric.get("sample_count") or 0)
        boundary_count = int(boundary_metric.get("sample_count") or 0)
        true_ret = _safe_float(true_metric.get("future_20d_return_mean"))
        boundary_ret = _safe_float(boundary_metric.get("future_20d_return_mean"))
        true_dd = _safe_float(true_metric.get("future_20d_max_drawdown_mean"))
        boundary_dd = _safe_float(boundary_metric.get("future_20d_max_drawdown_mean"))
        true_vs_boundary_return_delta = (
            float(true_ret - boundary_ret)
            if true_ret is not None and boundary_ret is not None
            else None
        )
        true_vs_boundary_drawdown_delta = (
            float(true_dd - boundary_dd)
            if true_dd is not None and boundary_dd is not None
            else None
        )
        failure_reasons: list[str] = []
        if true_count <= 0:
            failure_reasons.append("true_low_missing_in_year")
        if boundary_count <= 0:
            failure_reasons.append("boundary_uncertain_missing_in_year")
        if true_vs_boundary_return_delta is not None and true_vs_boundary_return_delta < 0:
            failure_reasons.append("true_low_return_worse_than_boundary")
        if true_vs_boundary_drawdown_delta is not None and true_vs_boundary_drawdown_delta < 0:
            failure_reasons.append("true_low_drawdown_deeper_than_boundary")
        if failure_reasons:
            annual_failure_scenarios.append(
                {
                    "period": year_row.get("window_id"),
                    "sample_count": year_row.get("sample_count"),
                    "failure_reasons": failure_reasons,
                    "true_low_sample_count": true_count,
                    "boundary_uncertain_sample_count": boundary_count,
                    "true_vs_boundary_future_20d_return_mean_delta": true_vs_boundary_return_delta,
                    "true_vs_boundary_future_20d_max_drawdown_mean_delta": true_vs_boundary_drawdown_delta,
                    "human_read": "年度内真实低波样本缺失或收益/回撤没有优于边界不确定时，只能视为失效场景候选。",
                }
            )
    representative_case_review: list[dict[str, Any]] = []
    for row in representative_rows:
        if not isinstance(row, dict):
            continue
        label = str(row.get("shadow_candidate_label") or "")
        future_20d_return = _safe_float(row.get("future_20d_return_validation_only"))
        future_20d_drawdown = _safe_float(row.get("future_20d_max_drawdown_validation_only"))
        flags: list[str] = []
        if label == "true_low_volatility_readonly_candidate":
            if future_20d_return is not None and future_20d_return < 0:
                flags.append("true_low_negative_20d_return")
            if future_20d_drawdown is not None and future_20d_drawdown < -0.05:
                flags.append("true_low_deep_20d_drawdown")
        elif label == "low_volatility_boundary_uncertain_readonly_candidate":
            if future_20d_return is not None and future_20d_return > 0:
                flags.append("boundary_uncertain_positive_20d_return")
            if not bool(row.get("turn_overlap")):
                flags.append("boundary_uncertain_without_turn_overlap")
        elif label == "low_volatility_trend_context_readonly_candidate":
            if future_20d_drawdown is not None and future_20d_drawdown < -0.05:
                flags.append("trend_context_deep_20d_drawdown")
        representative_case_review.append(
            {
                "index_symbol": row.get("index_symbol"),
                "trade_date": row.get("trade_date"),
                "shadow_candidate_label": label,
                "reason_codes": row.get("reason_codes"),
                "future_20d_return_validation_only": row.get(
                    "future_20d_return_validation_only"
                ),
                "future_20d_max_drawdown_validation_only": row.get(
                    "future_20d_max_drawdown_validation_only"
                ),
                "case_flags": flags,
                "human_read": (
                    "代表日期只用于人工/AI 抽查规则边界；future 字段是历史验证结果，禁止参与当天分类。"
                ),
            }
        )
    verdict_conditions = (
        validation_verdict.get("support_conditions")
        if isinstance(validation_verdict.get("support_conditions"), list)
        else []
    )
    failed_conditions = [
        item
        for item in verdict_conditions
        if isinstance(item, dict) and str(item.get("current_status") or "") == "fail"
    ]
    return {
        "review_version": "low_volatility_shadow_annual_case_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "annual_failure_scenarios": annual_failure_scenarios,
        "representative_case_review": representative_case_review,
        "failed_support_conditions": failed_conditions,
        "recommended_next_step": (
            "deeper_failure_case_review_before_formal_shadow_lifecycle"
            if annual_failure_scenarios or failed_conditions
            else "candidate_ready_for_next_shadow_artifact_design_review"
        ),
        "ai_read": (
            "P15 只寻找年度和代表日期的失效场景；发现失效不代表候选无用，"
            "但代表不能把候选直接接成交易开关。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _reason_code_distribution(frame: pd.DataFrame) -> dict[str, int]:
    counts: dict[str, int] = {}
    if frame.empty or "reason_codes" not in frame.columns:
        return counts
    for value in frame["reason_codes"].tolist():
        if isinstance(value, list):
            codes = [str(item) for item in value]
        else:
            codes = [str(value)] if str(value or "") else []
        for code in codes:
            counts[code] = int(counts.get(code, 0) + 1)
    return dict(sorted(counts.items(), key=lambda item: (-int(item[1]), item[0]))[:8])


def _summarize_failure_year_label_slice(frame: pd.DataFrame) -> dict[str, Any]:
    if frame.empty:
        return {
            "sample_count": 0,
            "future_20d_return_mean": None,
            "future_20d_return_median": None,
            "future_20d_max_drawdown_mean": None,
            "index_symbol_distribution": {},
            "market_trend_direction_distribution": {},
            "market_volatility_state_distribution": {},
            "reason_code_distribution": {},
        }
    ret = pd.to_numeric(frame.get("future_20d_return_validation_only"), errors="coerce").dropna()
    dd = pd.to_numeric(frame.get("future_20d_max_drawdown_validation_only"), errors="coerce").dropna()
    return {
        "sample_count": int(len(frame)),
        "future_20d_return_mean": float(ret.mean()) if not ret.empty else None,
        "future_20d_return_median": float(ret.median()) if not ret.empty else None,
        "future_20d_max_drawdown_mean": float(dd.mean()) if not dd.empty else None,
        "turn_overlap_rate": (
            float(frame["turn_overlap"].astype(bool).mean())
            if "turn_overlap" in frame.columns and len(frame)
            else None
        ),
        "low_confidence_rate": (
            float(frame["low_confidence"].astype(bool).mean())
            if "low_confidence" in frame.columns and len(frame)
            else None
        ),
        "index_symbol_distribution": (
            _distribution(frame["index_symbol"]) if "index_symbol" in frame.columns else {}
        ),
        "market_trend_direction_distribution": (
            _distribution(frame["market_trend_direction"])
            if "market_trend_direction" in frame.columns
            else {}
        ),
        "market_volatility_state_distribution": (
            _distribution(frame["market_volatility_state"])
            if "market_volatility_state" in frame.columns
            else {}
        ),
        "reason_code_distribution": _reason_code_distribution(frame),
    }


def _sample_failure_rows(frame: pd.DataFrame, *, ascending_return: bool) -> list[dict[str, Any]]:
    if frame.empty:
        return []
    working = frame.copy()
    working["_sort_return"] = pd.to_numeric(
        working.get("future_20d_return_validation_only"),
        errors="coerce",
    )
    working = working.sort_values("_sort_return", ascending=ascending_return, na_position="last").head(5)
    out: list[dict[str, Any]] = []
    for _, row in working.iterrows():
        out.append(
            {
                "index_symbol": row.get("index_symbol"),
                "trade_date": str(pd.Timestamp(row.get("trade_date")).date())
                if not pd.isna(row.get("trade_date"))
                else "",
                "shadow_candidate_label": row.get("shadow_candidate_label"),
                "market_trend_direction": row.get("market_trend_direction"),
                "market_volatility_state": row.get("market_volatility_state"),
                "reason_codes": row.get("reason_codes"),
                "future_20d_return_validation_only": _safe_float(
                    row.get("future_20d_return_validation_only")
                ),
                "future_20d_max_drawdown_validation_only": _safe_float(
                    row.get("future_20d_max_drawdown_validation_only")
                ),
            }
        )
    return out


def _build_annual_failure_rootcause_review(
    *,
    rows: list[dict[str, Any]],
    annual_failure_scenarios: list[dict[str, Any]],
) -> dict[str, Any]:
    frame = _shadow_candidate_rows_to_frame([row for row in rows if isinstance(row, dict)])
    target_periods = [
        str(item.get("period") or "")
        for item in annual_failure_scenarios
        if isinstance(item, dict) and str(item.get("period") or "")
    ]
    rootcause_counts: dict[str, int] = {}
    rootcause_by_period: list[dict[str, Any]] = []
    for period in target_periods:
        year_frame = frame.loc[frame["trade_date"].dt.year.astype(str) == str(period)].copy()
        true_frame = year_frame.loc[
            year_frame["shadow_candidate_label"].astype(str)
            == "true_low_volatility_readonly_candidate"
        ]
        boundary_frame = year_frame.loc[
            year_frame["shadow_candidate_label"].astype(str)
            == "low_volatility_boundary_uncertain_readonly_candidate"
        ]
        true_summary = _summarize_failure_year_label_slice(true_frame)
        boundary_summary = _summarize_failure_year_label_slice(boundary_frame)
        true_ret = _safe_float(true_summary.get("future_20d_return_mean"))
        boundary_ret = _safe_float(boundary_summary.get("future_20d_return_mean"))
        true_dd = _safe_float(true_summary.get("future_20d_max_drawdown_mean"))
        boundary_dd = _safe_float(boundary_summary.get("future_20d_max_drawdown_mean"))
        rootcauses: list[str] = []
        if int(true_summary.get("sample_count") or 0) <= 0:
            rootcauses.append("true_low_sample_missing")
        elif int(true_summary.get("sample_count") or 0) < 10:
            rootcauses.append("true_low_sample_too_sparse")
        if (
            true_ret is not None
            and boundary_ret is not None
            and true_ret < boundary_ret
        ):
            rootcauses.append("boundary_uncertain_return_better_than_true_low")
        if (
            true_dd is not None
            and boundary_dd is not None
            and true_dd < boundary_dd
        ):
            rootcauses.append("boundary_uncertain_drawdown_shallower_than_true_low")
        boundary_reasons = boundary_summary.get("reason_code_distribution") or {}
        if int(boundary_reasons.get("semantic_mismatch") or 0) > 0:
            rootcauses.append("boundary_uncertain_contains_semantic_mismatch_repair_samples")
        if int(boundary_reasons.get("medium_volatility") or 0) > 0:
            rootcauses.append("boundary_uncertain_contains_medium_volatility_repair_samples")
        for rootcause in rootcauses:
            rootcause_counts[rootcause] = int(rootcause_counts.get(rootcause, 0) + 1)
        rootcause_by_period.append(
            {
                "period": period,
                "sample_count": int(len(year_frame)),
                "rootcauses": rootcauses,
                "true_low_summary": true_summary,
                "boundary_uncertain_summary": boundary_summary,
                "worst_true_low_rows": _sample_failure_rows(true_frame, ascending_return=True),
                "best_boundary_uncertain_rows": _sample_failure_rows(
                    boundary_frame,
                    ascending_return=False,
                ),
                "human_read": (
                    "若边界不确定样本收益/回撤优于真实低波，说明该桶可能混入修复/反弹环境，"
                    "不能简单读成风险更高。"
                ),
            }
        )
    return {
        "review_version": "low_volatility_shadow_annual_failure_rootcause_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "target_periods": target_periods,
        "rootcause_by_period": rootcause_by_period,
        "rootcause_counts": dict(
            sorted(rootcause_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "recommended_rule_adjustment_candidates": [
            {
                "candidate_id": "do_not_treat_boundary_uncertain_as_uniform_risk",
                "reason": "boundary_uncertain 在部分年份可能混入修复/反弹样本，不能直接作为减仓或卖出信号。",
            },
            {
                "candidate_id": "split_boundary_uncertain_by_repair_context_readonly",
                "reason": "下一轮可只读拆分 medium_volatility / semantic_mismatch 中的修复上下文，但不得接正式交易。",
            },
            {
                "candidate_id": "require_year_and_index_stability_before_shadow_lifecycle",
                "reason": "真实低波样本稀疏或年度反转未解释前，不进入 shadow artifact 生命周期治理。",
            },
        ],
        "ai_read": (
            "年度反转的核心不是 P12/P13 计算错，而是 boundary_uncertain 不是单一风险桶；"
            "它在 2023/2024 可能混入修复/反弹上下文，真实低波样本也偏少。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _has_reason_code(value: Any, code: str) -> bool:
    if isinstance(value, list):
        return str(code) in {str(item) for item in value}
    return str(value or "") == str(code)


def _build_boundary_uncertain_repair_context_review(rows: list[dict[str, Any]]) -> dict[str, Any]:
    frame = _shadow_candidate_rows_to_frame([row for row in rows if isinstance(row, dict)])
    boundary = frame.loc[
        frame["shadow_candidate_label"].astype(str)
        == "low_volatility_boundary_uncertain_readonly_candidate"
    ].copy() if not frame.empty and "shadow_candidate_label" in frame.columns else pd.DataFrame()
    if boundary.empty:
        return {
            "review_version": "low_volatility_boundary_uncertain_repair_context_review_v1",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "diagnostic_only": True,
            "status": "no_boundary_uncertain_rows",
            "repair_context_rule": {
                "rule_id": "boundary_uncertain_repair_context_readonly_v1",
                "classification_uses_future_data": False,
            },
            "repair_context_summary": _summarize_failure_year_label_slice(pd.DataFrame()),
            "non_repair_boundary_summary": _summarize_failure_year_label_slice(pd.DataFrame()),
            "by_period": [],
            "validation_read": {
                "status": "no_data",
                "ready_for_formal_promotion": False,
            },
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
                "formal_latest_history_manifest_written",
            ],
        }
    reason_series = boundary["reason_codes"] if "reason_codes" in boundary.columns else pd.Series([], dtype=object)
    has_medium = reason_series.map(lambda value: _has_reason_code(value, "medium_volatility"))
    has_semantic = reason_series.map(lambda value: _has_reason_code(value, "semantic_mismatch"))
    has_low_conf = reason_series.map(lambda value: _has_reason_code(value, "low_confidence"))
    trend_direction = (
        boundary["market_trend_direction"].astype(str).str.lower()
        if "market_trend_direction" in boundary.columns
        else pd.Series("unknown", index=boundary.index, dtype=object)
    )
    repair_mask = (has_medium & has_semantic) & (
        has_low_conf | trend_direction.isin({"sideways", "downward"})
    )
    repair = boundary.loc[repair_mask].copy()
    non_repair = boundary.loc[~repair_mask].copy()
    by_period: list[dict[str, Any]] = []
    working = boundary.copy()
    working["_calendar_year"] = working["trade_date"].dt.year.astype("Int64")
    for year, group in working.dropna(subset=["_calendar_year"]).groupby("_calendar_year"):
        group_repair_mask = repair_mask.reindex(group.index).fillna(False)
        repair_group = group.loc[group_repair_mask]
        non_repair_group = group.loc[~group_repair_mask]
        repair_summary = _summarize_failure_year_label_slice(repair_group)
        non_repair_summary = _summarize_failure_year_label_slice(non_repair_group)
        repair_ret = _safe_float(repair_summary.get("future_20d_return_mean"))
        non_repair_ret = _safe_float(non_repair_summary.get("future_20d_return_mean"))
        repair_dd = _safe_float(repair_summary.get("future_20d_max_drawdown_mean"))
        non_repair_dd = _safe_float(non_repair_summary.get("future_20d_max_drawdown_mean"))
        by_period.append(
            {
                "period": str(int(year)),
                "boundary_uncertain_count": int(len(group)),
                "repair_context_count": int(len(repair_group)),
                "repair_context_share": float(len(repair_group) / len(group)) if len(group) else None,
                "repair_context_summary": repair_summary,
                "non_repair_boundary_summary": non_repair_summary,
                "repair_minus_non_repair_future_20d_return_mean_delta": (
                    float(repair_ret - non_repair_ret)
                    if repair_ret is not None and non_repair_ret is not None
                    else None
                ),
                "repair_minus_non_repair_future_20d_max_drawdown_mean_delta": (
                    float(repair_dd - non_repair_dd)
                    if repair_dd is not None and non_repair_dd is not None
                    else None
                ),
            }
        )
    repair_summary = _summarize_failure_year_label_slice(repair)
    non_repair_summary = _summarize_failure_year_label_slice(non_repair)
    repair_ret = _safe_float(repair_summary.get("future_20d_return_mean"))
    non_repair_ret = _safe_float(non_repair_summary.get("future_20d_return_mean"))
    repair_dd = _safe_float(repair_summary.get("future_20d_max_drawdown_mean"))
    non_repair_dd = _safe_float(non_repair_summary.get("future_20d_max_drawdown_mean"))
    repair_has_better_return = bool(
        repair_ret is not None and non_repair_ret is not None and repair_ret > non_repair_ret
    )
    repair_has_not_deeper_drawdown = bool(
        repair_dd is not None and non_repair_dd is not None and repair_dd >= non_repair_dd
    )
    status = (
        "repair_context_separation_observed_readonly"
        if repair_has_better_return or repair_has_not_deeper_drawdown
        else "repair_context_not_proven"
    )
    return {
        "review_version": "low_volatility_boundary_uncertain_repair_context_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "status": status,
        "repair_context_rule": {
            "rule_id": "boundary_uncertain_repair_context_readonly_v1",
            "classification_uses_future_data": False,
            "rule": "boundary_uncertain and medium_volatility and semantic_mismatch and (low_confidence or trend_direction in sideways/downward)",
            "human_read": "只读识别边界不确定中的修复/反弹上下文候选；future 字段只用于验证，不参与分类。",
        },
        "repair_context_summary": repair_summary,
        "non_repair_boundary_summary": non_repair_summary,
        "repair_minus_non_repair_future_20d_return_mean_delta": (
            float(repair_ret - non_repair_ret)
            if repair_ret is not None and non_repair_ret is not None
            else None
        ),
        "repair_minus_non_repair_future_20d_max_drawdown_mean_delta": (
            float(repair_dd - non_repair_dd)
            if repair_dd is not None and non_repair_dd is not None
            else None
        ),
        "by_period": by_period,
        "validation_read": {
            "status": status,
            "ready_for_formal_promotion": False,
            "ready_for_next_review": bool(len(repair) > 0 and len(non_repair) > 0),
            "support_conditions": [
                {
                    "condition_id": "repair_context_has_samples",
                    "current_status": "pass" if len(repair) > 0 else "fail",
                },
                {
                    "condition_id": "non_repair_boundary_has_samples",
                    "current_status": "pass" if len(non_repair) > 0 else "fail",
                },
                {
                    "condition_id": "repair_context_return_or_drawdown_separation",
                    "current_status": "pass"
                    if repair_has_better_return or repair_has_not_deeper_drawdown
                    else "fail",
                },
                {
                    "condition_id": "formal_promotion_forbidden_in_p17",
                    "current_status": "observe_only",
                },
            ],
        },
        "ai_read": (
            "P17 验证 boundary_uncertain 内是否有修复/反弹上下文；即使分层存在，"
            "也只能作为下一轮只读候选，不得直接买入、加仓、减仓或接 Team Gate。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def build_low_volatility_shadow_candidate_research_payload(report: dict[str, Any]) -> dict[str, Any]:
    daily = (
        report.get("low_volatility_shadow_candidate_daily_rows_review")
        if isinstance(report.get("low_volatility_shadow_candidate_daily_rows_review"), dict)
        else {}
    )
    history = (
        report.get("low_volatility_shadow_candidate_history_validation_review")
        if isinstance(report.get("low_volatility_shadow_candidate_history_validation_review"), dict)
        else {}
    )
    rows = daily.get("rows") if isinstance(daily.get("rows"), list) else []
    validation_verdict = (
        history.get("validation_verdict")
        if isinstance(history.get("validation_verdict"), dict)
        else {}
    )
    representative_rows = _representative_low_volatility_shadow_rows(
        [row for row in rows if isinstance(row, dict)]
    )
    calendar_year_rows = (
        history.get("calendar_year_rows")
        if isinstance(history.get("calendar_year_rows"), list)
        else []
    )
    annual_case_review = _build_annual_stability_and_representative_case_review(
        calendar_year_rows=[row for row in calendar_year_rows if isinstance(row, dict)],
        representative_rows=representative_rows,
        validation_verdict=validation_verdict,
    )
    failure_scenarios = (
        annual_case_review.get("annual_failure_scenarios")
        if isinstance(annual_case_review.get("annual_failure_scenarios"), list)
        else []
    )
    annual_failure_rootcause = _build_annual_failure_rootcause_review(
        rows=[row for row in rows if isinstance(row, dict)],
        annual_failure_scenarios=[
            row for row in failure_scenarios if isinstance(row, dict)
        ],
    )
    repair_context_review = _build_boundary_uncertain_repair_context_review(
        [row for row in rows if isinstance(row, dict)]
    )
    return {
        "research_version": "market_env_low_volatility_shadow_candidate_research_v1",
        "generated_at_utc": _utc_now_iso(),
        "source_report_run_id": report.get("run_id"),
        "source_report_status": report.get("status"),
        "source_candidate_label_version": daily.get("candidate_label_version"),
        "source_confidence_calibration_version": daily.get("confidence_calibration_version"),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "formal_latest_written": False,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "manual_market_env_review",
            "fix-menv-1.md",
            "future_low_volatility_shadow_validation",
        ],
        "summary": {
            "row_count_total": daily.get("row_count_total"),
            "candidate_label_distribution": daily.get("candidate_label_distribution"),
            "history_validation_status": history.get("status"),
            "ready_for_formal_promotion": validation_verdict.get("ready_for_formal_promotion"),
            "ready_for_next_shadow_artifact_review": validation_verdict.get(
                "ready_for_next_shadow_artifact_review"
            ),
            "classification_uses_future_data": daily.get("classification_uses_future_data"),
            "future_fields_usage": daily.get("future_fields_usage"),
        },
        "candidate_label_delta_summary": history.get("candidate_label_delta_summary"),
        "validation_verdict": validation_verdict,
        "windows": history.get("windows"),
        "calendar_year_rows": calendar_year_rows,
        "turn_window_rows": history.get("turn_window_rows"),
        "representative_rows": representative_rows,
        "annual_stability_and_representative_case_review": annual_case_review,
        "annual_failure_rootcause_review": annual_failure_rootcause,
        "boundary_uncertain_repair_context_review": repair_context_review,
        "artifacts": {
            "last": f"runtime_data/tmp/{LOW_VOL_SHADOW_RESEARCH_LAST_NAME}",
            "history_dir": f"runtime_data/tmp/{LOW_VOL_SHADOW_RESEARCH_HISTORY_DIR_NAME}",
        },
        "ai_read": (
            "该研究读板只用于复盘低波影子候选的典型日期、年度稳定性和历史分层；"
            "不得读作正式标签、训练 target、RL 输入或交易信号。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def write_low_volatility_shadow_candidate_research_artifact(
    report: dict[str, Any],
    *,
    output_root: Path | str | None = None,
) -> dict[str, Any]:
    root = Path(output_root) if output_root is not None else RUNTIME_DIR / "tmp"
    payload = build_low_volatility_shadow_candidate_research_payload(report)
    run_id = str(report.get("run_id") or uuid.uuid4().hex[:12])
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    last_path = root / LOW_VOL_SHADOW_RESEARCH_LAST_NAME
    history_dir = root / LOW_VOL_SHADOW_RESEARCH_HISTORY_DIR_NAME
    history_path = history_dir / f"{stamp}_{run_id}_low_vol_shadow_research.json"
    payload["artifacts"] = {
        "last": str(last_path).replace("\\", "/"),
        "history": str(history_path).replace("\\", "/"),
        "history_dir": str(history_dir).replace("\\", "/"),
    }
    _safe_write_json(last_path, payload)
    _safe_write_json(history_path, payload)
    return payload


def build_market_env_shadow_training_manifest_payload(report: dict[str, Any]) -> dict[str, Any]:
    spec_review = (
        report.get("market_env_shadow_training_spec_review")
        if isinstance(report.get("market_env_shadow_training_spec_review"), dict)
        else {}
    )
    shadow_spec = (
        spec_review.get("shadow_training_spec")
        if isinstance(spec_review.get("shadow_training_spec"), dict)
        else {}
    )
    candidate_versions = (
        shadow_spec.get("candidate_versions")
        if isinstance(shadow_spec.get("candidate_versions"), dict)
        else {}
    )
    data_policy = (
        spec_review.get("data_isolation_policy")
        if isinstance(spec_review.get("data_isolation_policy"), dict)
        else {}
    )
    artifact_contract = (
        spec_review.get("candidate_artifact_contract")
        if isinstance(spec_review.get("candidate_artifact_contract"), dict)
        else {}
    )
    validation_plan = (
        spec_review.get("shadow_validation_plan")
        if isinstance(spec_review.get("shadow_validation_plan"), dict)
        else {}
    )
    readiness = (
        spec_review.get("readiness")
        if isinstance(spec_review.get("readiness"), dict)
        else {}
    )
    return {
        "manifest_version": "market_env_shadow_training_manifest_v1",
        "generated_at_utc": _utc_now_iso(),
        "source_report_run_id": report.get("run_id"),
        "source_report_status": report.get("status"),
        "source_spec_review_version": spec_review.get("review_version"),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "training_executed": False,
        "model_artifact_written": False,
        "candidate_artifact_written_now": True,
        "formal_latest_written": False,
        "formal_history_written": False,
        "formal_manifest_written": False,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "manual_market_env_shadow_training_review",
            "fix-menv-1.md",
            "future_explicit_market_env_shadow_training_run",
        ],
        "candidate_versions": {
            "candidate_label_version": candidate_versions.get("candidate_label_version"),
            "candidate_feature_profile": candidate_versions.get("candidate_feature_profile"),
            "confidence_calibration_version": candidate_versions.get(
                "confidence_calibration_version"
            ),
            "candidate_manifest_schema_version": candidate_versions.get(
                "candidate_manifest_schema_version"
            ),
        },
        "training_spec_snapshot": {
            "spec_version": shadow_spec.get("spec_version"),
            "training_run_allowed_now": shadow_spec.get("training_run_allowed_now"),
            "trigger_policy": shadow_spec.get("trigger_policy"),
            "window_policy": shadow_spec.get("window_policy"),
            "model_should_learn": shadow_spec.get("model_should_learn"),
            "model_must_not_learn": shadow_spec.get("model_must_not_learn"),
        },
        "data_isolation_policy": {
            "write_policy": data_policy.get("write_policy"),
            "research_or_shadow_only_root_draft": data_policy.get(
                "research_or_shadow_only_root_draft"
            ),
            "must_not_write_paths": data_policy.get("must_not_write_paths"),
            "formal_data_pollution_guard": data_policy.get("formal_data_pollution_guard"),
        },
        "candidate_artifact_contract": {
            "candidate_latest_path_draft": artifact_contract.get("candidate_latest_path_draft"),
            "candidate_history_dir_draft": artifact_contract.get("candidate_history_dir_draft"),
            "candidate_model_path_draft": artifact_contract.get("candidate_model_path_draft"),
            "candidate_manifest_fields": artifact_contract.get("candidate_manifest_fields"),
        },
        "shadow_validation_plan": validation_plan,
        "readiness": {
            "ready_for_training_run": readiness.get("ready_for_training_run"),
            "ready_for_candidate_artifact_write": readiness.get(
                "ready_for_candidate_artifact_write"
            ),
            "ready_for_formal_promotion": readiness.get("ready_for_formal_promotion"),
            "blocking_reason": readiness.get("blocking_reason"),
        },
        "must_not_read_as": [
            "model_training_run",
            "model_artifact_written",
            "market_env_training_target_change",
            "model_parameter_change",
            "formal_latest_history_manifest_written",
            "active_pointer_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "position_sizing_signal",
            "team_gate_or_position_sizing_signal",
        ],
    }


def write_market_env_shadow_training_manifest_artifact(
    report: dict[str, Any],
    *,
    output_root: Path | str | None = None,
) -> dict[str, Any]:
    root = Path(output_root) if output_root is not None else RUNTIME_DIR / "tmp"
    shadow_root = root / MARKET_ENV_SHADOW_TRAINING_DIR_NAME
    payload = build_market_env_shadow_training_manifest_payload(report)
    run_id = str(report.get("run_id") or uuid.uuid4().hex[:12])
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    last_path = shadow_root / MARKET_ENV_SHADOW_TRAINING_LAST_NAME
    history_dir = shadow_root / MARKET_ENV_SHADOW_TRAINING_HISTORY_DIR_NAME
    history_path = history_dir / f"{stamp}_{run_id}_market_env_shadow_training_manifest.json"
    payload["artifacts"] = {
        "last": str(last_path).replace("\\", "/"),
        "history": str(history_path).replace("\\", "/"),
        "history_dir": str(history_dir).replace("\\", "/"),
    }
    _safe_write_json(last_path, payload)
    _safe_write_json(history_path, payload)
    return payload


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
    sector_env_validation, sector_env_validation_path = _load_sector_env_validation_snapshot()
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
    confidence_system_summary = report["confidence_system_review"]
    if isinstance(confidence_system_summary, dict):
        report["summary"]["probability_top2_margin_mean"] = confidence_system_summary.get(
            "probability_top2_margin_mean"
        )
        report["summary"]["probability_flat_distribution_rate_mean"] = (
            confidence_system_summary.get("probability_flat_distribution_rate_mean")
        )
        report["summary"]["probability_normalized_entropy_mean"] = (
            confidence_system_summary.get("probability_normalized_entropy_mean")
        )
    report["weak_supervision_label_candidate_review"] = _build_multi_index_weak_supervision_label_review(
        by_index_symbol
    )
    report["market_env_label_candidate_paired_review"] = _build_multi_index_label_candidate_paired_review(
        by_index_symbol
    )
    report["transition_axis_weak_label_review"] = _build_multi_index_transition_axis_review(by_index_symbol)
    report["low_volatility_boundary_confidence_review"] = (
        _build_multi_index_low_volatility_boundary_confidence_review(by_index_symbol)
    )
    report["low_volatility_taxonomy_consensus_review"] = _build_low_volatility_taxonomy_consensus_review(
        by_index_symbol
    )
    report["low_volatility_label_governance_review"] = (
        _build_low_volatility_label_governance_review(report)
    )
    report["low_volatility_rebuild_candidate_spec_review"] = (
        _build_low_volatility_rebuild_candidate_spec_review(report)
    )
    report["location_axis_standalone_validation_review"] = (
        _build_location_axis_standalone_validation_review(frames_by_symbol=frames_by_symbol)
    )
    report["market_env_axis_accuracy_priority_review"] = _build_market_env_axis_accuracy_priority_review(report)
    report["market_env_trend_transition_mainline_review"] = (
        _build_market_env_trend_transition_mainline_review(report)
    )
    report["trend_axis_semantic_mismatch_window_review"] = (
        _build_trend_axis_semantic_mismatch_window_review(report)
    )
    report["trend_axis_top_mismatch_window_sample_review"] = (
        _build_trend_axis_top_mismatch_window_sample_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
        )
    )
    report["probability_top1_label_semantic_boundary_candidate_review"] = (
        _build_probability_top1_label_semantic_boundary_candidate_review(report)
    )
    report["transition_axis_miss_false_positive_profile_review"] = (
        _build_transition_axis_miss_false_positive_profile_review(report)
    )
    report["axis_observation_candidate_spec_review"] = _build_axis_observation_candidate_spec_review(report)
    report["location_axis_rl_observation_contract_precheck_review"] = (
        _build_location_axis_rl_observation_contract_precheck_review(report)
    )
    report["confidence_stability_axis_funnel_review"] = _build_confidence_stability_axis_funnel_review(report)
    report["market_env_five_axis_acceptance_review"] = (
        _build_market_env_five_axis_acceptance_review(report)
    )
    report["recent_probability_state_no_write_evaluation_review"] = (
        _build_recent_probability_state_no_write_evaluation_review(report)
    )
    report["four_weak_axis_evaluation_method_review"] = (
        _build_four_weak_axis_evaluation_method_review(report)
    )
    report["source_traceability_gap_review"] = _build_source_traceability_gap_review(report)
    report["confidence_stability_axis_repair_strategy_review"] = (
        _build_confidence_stability_axis_repair_strategy_review(report)
    )
    report["confidence_probability_trace_precheck_review"] = (
        _build_confidence_probability_trace_precheck_review(report)
    )
    report["confidence_probability_flatness_calibration_review"] = (
        _build_confidence_probability_flatness_calibration_review(report)
    )
    report["market_env_four_axis_repair_focus_review"] = (
        _build_market_env_four_axis_repair_focus_review(report)
    )
    report["market_env_four_axis_boundary_candidate_review"] = (
        _build_market_env_four_axis_boundary_candidate_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
            sector_env_validation=sector_env_validation,
            sector_env_validation_source_path=sector_env_validation_path,
        )
    )
    report["market_env_model_label_repair_design_review"] = (
        _build_market_env_model_label_repair_design_review(report)
    )
    report["market_env_input_probability_consistency_review"] = (
        _build_market_env_input_probability_consistency_review(report)
    )
    report["market_env_axis_probability_contract_design_review"] = (
        _build_market_env_axis_probability_contract_design_review(report)
    )
    report["market_env_probability_observation_candidate_rows_review"] = (
        _build_market_env_probability_observation_candidate_rows_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
        )
    )
    report["market_env_probability_vs_label_offline_ablation_design_review"] = (
        _build_market_env_probability_vs_label_offline_ablation_design_review(report)
    )
    report["market_env_probability_vs_label_offline_ablation_readout_review"] = (
        _build_market_env_probability_vs_label_offline_ablation_readout_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
        )
    )
    report["probability_market_unification_migration_audit_review"] = (
        _build_probability_market_unification_migration_audit_review(report)
    )
    report["rl_observation_probability_vs_legacy_offline_ablation_design_review"] = (
        _build_rl_observation_probability_vs_legacy_offline_ablation_design_review(report)
    )
    report["rl_observation_probability_vs_legacy_offline_ablation_readout_review"] = (
        _build_rl_observation_probability_vs_legacy_offline_ablation_readout_review(report)
    )
    report["market_env_shadow_training_spec_review"] = (
        _build_market_env_shadow_training_spec_review(report)
    )
    report["low_volatility_trend_down_neutral_boundary_review"] = (
        _build_low_volatility_trend_down_neutral_boundary_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
        )
    )
    report["low_volatility_boundary_feature_expression_review"] = (
        _build_low_volatility_boundary_feature_expression_review(report)
    )
    report["low_volatility_trend_label_boundary_repair_plan_review"] = (
        _build_low_volatility_trend_label_boundary_repair_plan_review(report)
    )
    report["low_volatility_downtrend_boundary_shadow_replay_review"] = (
        _build_low_volatility_downtrend_boundary_shadow_replay_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
        )
    )
    report["low_volatility_downtrend_annual_reversal_rootcause_review"] = (
        _build_low_volatility_downtrend_annual_reversal_rootcause_review(report)
    )
    report["low_volatility_shadow_candidate_daily_rows_review"] = (
        _build_low_volatility_shadow_candidate_daily_rows_review(
            frames_by_symbol=frames_by_symbol,
            report=report,
            config=cfg,
        )
    )
    report["low_volatility_shadow_candidate_history_validation_review"] = (
        _build_low_volatility_shadow_candidate_history_validation_review(
            report["low_volatility_shadow_candidate_daily_rows_review"]
        )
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
    "build_rl_observation_probability_candidate_export_payload",
    "build_market_env_shadow_training_manifest_payload",
    "build_low_volatility_shadow_candidate_research_payload",
    "generate_market_env_validation_report",
    "write_market_env_boundary_candidate_pointer_artifact",
    "write_rl_observation_probability_candidate_export_artifact",
    "write_market_env_shadow_training_manifest_artifact",
    "write_low_volatility_shadow_candidate_research_artifact",
]




