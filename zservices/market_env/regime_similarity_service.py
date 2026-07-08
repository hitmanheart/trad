"""
文件路径：zservices/market_env/regime_similarity_service.py
文件名：regime_similarity_service.py
文件职责：
- 只读复用 `market_env_daily_facts` 正式缓存，生成"今天像历史哪些天"的相似环境产物；
- 复用 MarketEnv 模型同一套 12 维特征与 scaler，避免再造第二套环境解释链；
- 输出 `runtime_data/market_env_regime_similarity_last.json`（+ history）。
"""

from __future__ import annotations

import json
import os
import pickle
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex, TypeGuard, cast

import numpy as np
import numpy.typing as npt
import pandas as pd

from share.contracts.market_env_contracts import build_market_env_axis_probability_read
from zservices.market_env.model_feature_contract import (
    MARKET_ENV_ACTIVE_FEATURE_PROFILE,
    get_market_env_model_feature_names,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
FloatArray = npt.NDArray[np.float64]


class _ScalerLike(Protocol):
    def transform(self, values: FloatArray) -> FloatArray: ...

SCHEMA_VERSION = "market_env_regime_similarity_v1"
FEATURE_SOURCE_VERSION = "market_env_daily_facts_model_features_v1"
DEFAULT_POINTER_PATH = Path("runtime_data") / "market_env_daily_facts_last.json"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _default_output_root() -> Path:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return Path("runtime_data") / "test"
    return Path("runtime_data")


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_last_and_history(
    *,
    out_last: Path,
    out_hist_dir: Path,
    payload: Mapping[str, object],
    as_of_date: str,
    index_symbol: str,
) -> None:
    _safe_write_json(out_last, payload)
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    _safe_write_json(out_hist_dir / f"{as_of_date or 'unknown'}__{index_symbol or 'unknown'}__{stamp}.json", payload)


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _safe_float(value: object) -> float | None:
    if value is None:
        return None
    if not isinstance(value, str | bytes | bytearray | SupportsFloat | SupportsIndex):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(parsed):
        return None
    return parsed


def _is_scaler_like(value: object) -> TypeGuard[_ScalerLike]:
    return callable(getattr(value, "transform", None))


def _parse_probability_distribution(value: object) -> dict[str, float]:
    raw = value
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (json.JSONDecodeError, TypeError, ValueError):
            raw = None
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for key, item in raw.items():
        try:
            val = float(item)
        except (TypeError, ValueError):
            continue
        if np.isfinite(val):
            out[str(key)] = float(max(0.0, min(1.0, val)))
    return out


def _build_probability_summary(row: Mapping[str, object] | pd.Series) -> JsonDict:
    distribution = _parse_probability_distribution(
        row.get("market_env_probability_distribution_json")
        or row.get("market_env_probability_distribution")
        or row.get("probability_distribution")
    )
    if distribution:
        axis_read = build_market_env_axis_probability_read(distribution)
        return dict(axis_read)
    return build_market_env_axis_probability_read({})


def _load_pointer(pointer_path: Path) -> JsonDict:
    payload = _try_read_json(pointer_path)
    if not isinstance(payload, dict):
        raise FileNotFoundError(f"market_env_daily_facts_pointer_missing:{pointer_path}")
    return payload


def _pick_index_symbol(*, files_by_symbol: Mapping[str, object], preferred: str | None) -> str:
    if preferred and preferred in files_by_symbol:
        return str(preferred)
    for symbol in ("000001.SH", "000300.SH", "000905.SH", "000852.SH"):
        if symbol in files_by_symbol:
            return symbol
    for symbol in files_by_symbol:
        return str(symbol)
    raise RuntimeError("market_env_daily_facts_no_available_symbol")


def _load_scaler(model_version_id: str) -> tuple[_ScalerLike | None, str]:
    model_path = Path("models/registry/models") / f"{model_version_id}.pkl"
    if not model_path.exists():
        return None, f"missing:{model_path.as_posix()}"
    try:
        with model_path.open("rb") as fh:
            state = pickle.load(fh)
        scaler = state.get("scaler") if isinstance(state, dict) else None
        if not _is_scaler_like(scaler):
            return None, f"missing_scaler:{model_path.as_posix()}"
        return scaler, model_path.as_posix()
    except (OSError, pickle.PickleError, TypeError, ValueError, AttributeError) as exc:
        return None, f"load_failed:{model_path.as_posix()}:{exc}"


def generate_market_env_regime_similarity_report(
    *,
    as_of_date: str | None = None,
    index_symbol: str | None = None,
    top_k: int = 5,
    write: bool = False,
    pointer_path: str | Path = DEFAULT_POINTER_PATH,
    output_root: str | Path | None = None,
) -> JsonDict:
    pointer_path = Path(pointer_path)
    output_root_path = Path(output_root) if output_root is not None else _default_output_root()
    out_last = output_root_path / "market_env_regime_similarity_last.json"
    out_hist_dir = output_root_path / "market_env_regime_similarity_history"

    pointer = _load_pointer(pointer_path)
    files_by_symbol = _dict_or_empty(pointer.get("files_by_index_symbol"))
    chosen_symbol = _pick_index_symbol(files_by_symbol=files_by_symbol, preferred=index_symbol)
    file_meta = _dict_or_empty(files_by_symbol.get(chosen_symbol))
    csv_path = Path(str(file_meta.get("path") or ""))
    if not csv_path.exists():
        raise FileNotFoundError(f"market_env_daily_facts_csv_missing:{csv_path}")

    feature_profile = str(pointer.get("model_feature_profile") or MARKET_ENV_ACTIVE_FEATURE_PROFILE)
    feature_names = list(get_market_env_model_feature_names(profile=feature_profile))
    model_feature_count = int(_safe_float(pointer.get("model_feature_count")) or len(feature_names))

    frame = pd.read_csv(csv_path)
    if "trade_date" not in frame.columns:
        raise ValueError(f"market_env_daily_facts_missing_trade_date:{csv_path}")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["trade_date"]).sort_values("trade_date").reset_index(drop=True)

    missing_feature_names = [name for name in feature_names if name not in frame.columns]
    if missing_feature_names:
        missing_feature_payload: JsonDict = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "missing_feature_columns",
            "reason": "market_env_daily_facts_missing_model_features",
            "as_of_date": str(as_of_date or ""),
            "index_symbol": chosen_symbol,
            "pointer_path": pointer_path.as_posix(),
            "facts_csv_path": csv_path.as_posix(),
            "feature_profile": feature_profile,
            "feature_names": feature_names,
            "model_feature_count": model_feature_count,
            "missing_feature_names": missing_feature_names,
            "feature_source_version": FEATURE_SOURCE_VERSION,
        }
        if write:
            _write_last_and_history(
                out_last=out_last,
                out_hist_dir=out_hist_dir,
                payload=missing_feature_payload,
                as_of_date=str(as_of_date or ""),
                index_symbol=chosen_symbol,
            )
        return missing_feature_payload

    for name in feature_names:
        frame[name] = pd.to_numeric(frame[name], errors="coerce").fillna(0.0).astype(float)

    target_ts = pd.Timestamp(str(as_of_date)).normalize() if as_of_date else frame["trade_date"].max()
    eligible = frame[frame["trade_date"] <= target_ts].copy().reset_index(drop=True)
    if eligible.empty:
        raise RuntimeError(f"market_env_daily_facts_no_rows_for_as_of:{as_of_date}")

    target_row = eligible.iloc[-1]
    history = eligible[eligible["trade_date"] < pd.Timestamp(target_row["trade_date"])].copy().reset_index(drop=True)
    model_version_id = str(target_row.get("market_env_model_version_id") or pointer.get("model_version_id") or "")
    scaler, scaler_source = _load_scaler(model_version_id)

    target_vector = cast(FloatArray, eligible.loc[[eligible.index[-1]], feature_names].to_numpy(dtype=float))
    history_matrix = (
        cast(FloatArray, history[feature_names].to_numpy(dtype=float))
        if not history.empty
        else np.zeros((0, len(feature_names)), dtype=float)
    )
    if scaler is not None:
        try:
            target_vector = np.clip(scaler.transform(target_vector), -5, 5)
            if len(history_matrix):
                history_matrix = np.clip(scaler.transform(history_matrix), -5, 5)
        except (TypeError, ValueError, AttributeError):
            scaler_source = f"transform_failed:{scaler_source}"

    similar_days: JsonRows = []
    if len(history_matrix):
        distances = np.linalg.norm(history_matrix - target_vector[0], axis=1)
        history = history.assign(_distance=distances)
        history = history.sort_values("_distance", ascending=True).head(max(1, int(top_k)))
        for row in history.to_dict(orient="records"):
            row_payload = _dict_or_empty(row)
            distance = float(_safe_float(row_payload.get("_distance")) or 0.0)
            probability_summary = _build_probability_summary(row_payload)
            similar_days.append(
                {
                    "trade_date": pd.Timestamp(str(row_payload.get("trade_date") or "")).date().isoformat(),
                    "distance": distance,
                    "similarity_score": float(1.0 / (1.0 + max(distance, 0.0))),
                    **probability_summary,
                }
            )

    target_trade_date = pd.Timestamp(target_row["trade_date"]).date().isoformat()
    target_probability_summary = _build_probability_summary(target_row)
    report_payload: JsonDict = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "as_of_date": target_trade_date,
        "index_symbol": chosen_symbol,
        "pointer_path": pointer_path.as_posix(),
        "facts_csv_path": csv_path.as_posix(),
        "feature_profile": feature_profile,
        "feature_names": feature_names,
        "model_feature_count": model_feature_count,
        "scaler_source": scaler_source,
        "feature_source_version": FEATURE_SOURCE_VERSION,
        "input_sources": {
            "market_env_daily_facts_last": pointer_path.as_posix(),
            "market_env_daily_facts_csv": csv_path.as_posix(),
        },
        "target_regime": {
            "trade_date": target_trade_date,
            **target_probability_summary,
        },
        "similar_days": similar_days,
    }

    if write:
        _write_last_and_history(
            out_last=out_last,
            out_hist_dir=out_hist_dir,
            payload=report_payload,
            as_of_date=target_trade_date,
            index_symbol=chosen_symbol,
        )
    return report_payload


__all__ = ["generate_market_env_regime_similarity_report"]
