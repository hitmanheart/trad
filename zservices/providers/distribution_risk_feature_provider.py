"""
文件路径：zservices/providers/distribution_risk_feature_provider.py
文件名：distribution_risk_feature_provider.py
文件职责：
- 从 `runtime_data/distribution_risk_fact_history/` 读取单票/单日出货风险事实；
- 供 stable-only RL observation formal candidate 以只读方式复用；
- 只做历史 facts attach，不在 provider 内重算事实或刷新 research 产物。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import SupportsFloat, SupportsIndex, cast

import pandas as pd

from share.contracts.distribution_risk_contracts import (
    DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS,
)

READONLY_DISTRIBUTION_RISK_ATTACH_EXCEPTIONS = (
    OSError,
    UnicodeDecodeError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
    AttributeError,
    KeyError,
)

_OPTIONAL_FACT_COLUMNS: tuple[str, ...] = (
    "dragon_tiger_sell_pressure_score",
    "market_confirmation_score",
)
JsonDict = dict[str, object]


def _json_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _normalize_yyyymmdd(value: str | None) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        s = s.replace("-", "")
    if len(s) == 8 and s.isdigit():
        return s
    return None


def _safe_float(value: object) -> float | None:
    if value in {None, ""} or not isinstance(
        value,
        str | bytes | bytearray | SupportsFloat | SupportsIndex,
    ):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed != parsed:
        return None
    return float(parsed)


def _mean_or_none(values: list[float | None]) -> float | None:
    valid = [float(item) for item in values if item is not None]
    if not valid:
        return None
    return float(sum(valid) / len(valid))


def _max_or_none(values: list[float | None]) -> float | None:
    valid = [float(item) for item in values if item is not None]
    if not valid:
        return None
    return float(max(valid))


class DistributionRiskFeatureProvider:
    def __init__(self, *, runtime_root: str | Path = "runtime_data") -> None:
        self._runtime_root = Path(runtime_root)
        self._day_cache: dict[str, dict[str, JsonDict]] = {}

    def _load_day(self, trade_date: str) -> dict[str, JsonDict]:
        day = _normalize_yyyymmdd(trade_date)
        if not day:
            return {}
        cached = self._day_cache.get(day)
        if isinstance(cached, dict):
            return cached
        hist_dir = self._runtime_root / "distribution_risk_fact_history"
        payload: JsonDict = {}
        paths = sorted(hist_dir.glob(f"{day}__*.json")) if hist_dir.exists() else []
        if paths:
            for path in reversed(paths):
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                except READONLY_DISTRIBUTION_RISK_ATTACH_EXCEPTIONS:
                    continue
                if isinstance(raw, dict):
                    payload = _json_dict(raw)
                    break
        else:
            last_path = self._runtime_root / "distribution_risk_fact_last.json"
            try:
                raw = json.loads(last_path.read_text(encoding="utf-8"))
            except READONLY_DISTRIBUTION_RISK_ATTACH_EXCEPTIONS:
                raw = {}
            if isinstance(raw, dict):
                last_day = _normalize_yyyymmdd(str(raw.get("as_of_date") or ""))
                if last_day == day:
                    payload = _json_dict(raw)
        fact_map_raw = payload.get("fact_map")
        fact_map = fact_map_raw if isinstance(fact_map_raw, dict) else {}
        out = {
            str(symbol): _json_dict(row)
            for symbol, row in fact_map.items()
            if isinstance(row, dict) and str(symbol).strip()
        }
        self._day_cache[day] = out
        return out

    def build_distribution_risk_feature_frame(
        self,
        *,
        symbol: str,
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame:
        sym = str(symbol or "").strip()
        start = _normalize_yyyymmdd(start_date)
        end = _normalize_yyyymmdd(end_date)
        if not sym or not start or not end:
            return pd.DataFrame()
        start_ts = pd.Timestamp(f"{start[:4]}-{start[4:6]}-{start[6:8]}")
        end_ts = pd.Timestamp(f"{end[:4]}-{end[4:6]}-{end[6:8]}")
        days = pd.date_range(start_ts, end_ts, freq="D")
        rows: list[JsonDict] = []
        rolling_risk_values: list[float | None] = []
        rolling_confidence_values: list[float | None] = []
        rolling_level_values: list[str] = []
        for day in days:
            ymd = day.strftime("%Y%m%d")
            fact_row = self._load_day(ymd).get(sym)
            if not isinstance(fact_row, dict):
                continue
            risk_score = _safe_float(fact_row.get("risk_score"))
            confidence_score = _safe_float(fact_row.get("confidence_score"))
            rolling_risk_values.append(risk_score)
            rolling_confidence_values.append(confidence_score)
            rolling_level_values.append(str(fact_row.get("risk_level") or ""))
            risk_window = rolling_risk_values[-3:]
            confidence_window = rolling_confidence_values[-3:]
            level_window = rolling_level_values[-3:]
            rows.append(
                {
                    "trade_date": pd.Timestamp(day).normalize(),
                    "distribution_risk_score": risk_score,
                    "confidence_score": confidence_score,
                    "rolling_3d_distribution_risk_score_mean": _mean_or_none(risk_window),
                    "rolling_3d_distribution_risk_score_max": _max_or_none(risk_window),
                    "rolling_3d_confidence_score_mean": _mean_or_none(confidence_window),
                    "rolling_3d_high_or_critical_days": int(
                        sum(1 for item in level_window if item in {"high", "critical"})
                    ),
                    "dragon_tiger_sell_pressure_score": _safe_float(
                        fact_row.get("dragon_tiger_sell_pressure_score")
                    ),
                    "market_confirmation_score": _safe_float(
                        fact_row.get("market_confirmation_score")
                    ),
                }
            )
        if not rows:
            return pd.DataFrame()
        out = pd.DataFrame(rows)
        out["trade_date"] = pd.to_datetime(out["trade_date"], errors="coerce").dt.normalize()
        out = out.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last").sort_values("trade_date")
        return out.set_index("trade_date")

    def attach_distribution_risk_features_to_stock_df(
        self,
        *,
        stock_df: pd.DataFrame,
        symbol: str,
    ) -> pd.DataFrame:
        if stock_df is None or stock_df.empty:
            return stock_df
        if not isinstance(stock_df.index, pd.DatetimeIndex):
            try:
                base = stock_df.copy()
                converted_index = pd.DatetimeIndex(pd.to_datetime(base.index, errors="coerce"))
                valid_mask = converted_index.notna()
                base = base.loc[valid_mask].copy()
                base.index = converted_index[valid_mask]
                stock_df = base
            except (TypeError, ValueError, AttributeError):
                return stock_df
        stock_index = stock_df.index
        if not isinstance(stock_index, pd.DatetimeIndex):
            return stock_df
        start = stock_index.min()
        end = stock_index.max()
        if pd.isna(start) or pd.isna(end):
            return stock_df
        feat = self.build_distribution_risk_feature_frame(
            symbol=str(symbol),
            start_date=pd.Timestamp(start).strftime("%Y%m%d"),
            end_date=pd.Timestamp(end).strftime("%Y%m%d"),
        )
        out = stock_df.copy()
        required_cols = list(DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS) + list(_OPTIONAL_FACT_COLUMNS)
        if feat.empty:
            for col in required_cols:
                if col not in out.columns:
                    out[col] = float("nan")
            return out
        orig_index = out.index
        out.index = cast(pd.DatetimeIndex, out.index).normalize()
        join_cols = [col for col in required_cols if col in feat.columns]
        out = out.join(feat[join_cols], how="left")
        try:
            if len(out.index) == len(orig_index):
                out.index = orig_index
        except (TypeError, ValueError, AttributeError):
            pass
        return out


__all__ = [
    "DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS",
    "DistributionRiskFeatureProvider",
]
