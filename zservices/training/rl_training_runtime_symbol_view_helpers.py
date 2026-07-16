"""
文件路径：zservices/training/rl_training_runtime_symbol_view_helpers.py
文件名：rl_training_runtime_symbol_view_helpers.py
文件职责：承接 rl_training_runtime 中 seat symbol 级 runtime view 及其基本面缓存逻辑。
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from datetime import date, datetime
from typing import Protocol

import numpy as np
import pandas as pd

JsonDict = dict[str, object]


class _LoggerLike(Protocol):
    def warning(self, msg: str, *args: object) -> None: ...


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _safe_float(value: object) -> float:
    try:
        if not isinstance(value, (str, bytes, int, float)):
            return 0.0
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _timestamp_or_none(value: object) -> pd.Timestamp | None:
    if value is None:
        return None
    if not isinstance(value, str | int | float | date | datetime | np.datetime64 | pd.Timestamp):
        return None
    try:
        return pd.Timestamp(value)
    except (TypeError, ValueError):
        return None


class _SeatSymbolRuntimeView:
    """Seat-native per-symbol view used by _SeatPortfolioEnv."""

    def __init__(
        self,
        *,
        symbol: str,
        data: pd.DataFrame,
        window_size: int,
        enable_fundamental: bool,
        fundamental_analyzer: object | None,
        fundamental_feature_names: list[str],
        diagnostic_exceptions: tuple[type[BaseException], ...],
        logger: _LoggerLike,
    ) -> None:
        self.symbol = str(symbol)
        self.data = data.copy() if isinstance(data, pd.DataFrame) else pd.DataFrame()
        self.window_size = int(window_size)
        self.enable_fundamental = bool(enable_fundamental)
        self.fundamental_analyzer = fundamental_analyzer
        self.fundamental_features = (
            list(fundamental_feature_names)
            if self.enable_fundamental and self.fundamental_analyzer is not None
            else []
        )
        self.risk_manager: object | None = None
        self.risk_params: JsonDict = {}
        self.risk_manager_runtime_state_status = "unknown"
        self.risk_manager_runtime_state_error: object | None = None
        self._seat_runtime_risk_meta: JsonDict = {}
        self._seat_frozen_runtime_risk_meta_view: JsonDict | None = None
        self._seat_frozen_runtime_risk_snapshot_applied = False
        self._seat_cached_open_values: object = None
        self._seat_cached_high_values: object = None
        self._seat_cached_low_values: object = None
        self._seat_cached_close_values: object = None
        self._seat_cached_date_values: object = None
        self._seat_cached_volume_values: object = None
        self._seat_cached_market_state_matrix: object = None
        self._seat_cached_market_feature_names: object = None
        self._seat_fast_views_ready = False
        self._fundamental_cache: dict[str, tuple[np.ndarray, float]] = {}
        self._diagnostic_exceptions = diagnostic_exceptions
        self._logger = logger

    def _get_cached_trade_date(self, row_idx: int) -> pd.Timestamp:
        data = self.data
        if "date" in getattr(data, "columns", []):
            try:
                idx = max(0, min(int(row_idx), int(len(data.index)) - 1))
                return pd.Timestamp(data.iloc[idx]["date"])
            except (IndexError, TypeError, ValueError):
                return pd.Timestamp.min
        try:
            idx = max(0, min(int(row_idx), int(len(data.index)) - 1))
            return pd.Timestamp(data.index[idx])
        except (IndexError, TypeError, ValueError):
            return pd.Timestamp.min

    def _get_fundamental_analysis_for_trade_date(
        self,
        trade_date: object | None = None,
    ) -> Mapping[str, object] | None:
        if not self.enable_fundamental or self.fundamental_analyzer is None:
            return None
        analyzer = self.fundamental_analyzer
        comprehensive_analysis = getattr(analyzer, "comprehensive_analysis", None)
        if not callable(comprehensive_analysis):
            return None
        try:
            if trade_date is not None:
                trade_ts = _timestamp_or_none(trade_date)
                if trade_ts is None:
                    return None
                result = comprehensive_analysis(
                    self.symbol,
                    trade_ts.strftime("%Y-%m-%d"),
                )
            else:
                result = comprehensive_analysis(self.symbol)
            payload = _as_dict(result)
            return payload if payload else None
        except self._diagnostic_exceptions as exc:
            self._logger.warning("Seat symbol fundamental analyzer read failed: %s", exc)
            return None

    def _get_fundamental_features_for_trade_date(
        self,
        trade_date: object | None = None,
    ) -> np.ndarray:
        if not self.enable_fundamental:
            return np.zeros(len(self.fundamental_features), dtype=float)
        cache_date = "latest"
        if trade_date is not None:
            trade_ts = _timestamp_or_none(trade_date)
            cache_date = trade_ts.strftime("%Y%m%d") if trade_ts is not None else "latest"
        cache_key = f"fundamental_{self.symbol}_{cache_date}"
        now = time.time()
        cached = self._fundamental_cache.get(cache_key)
        if cached is not None and now - float(cached[1]) < 300:
            return np.asarray(cached[0], dtype=float)

        analysis = self._get_fundamental_analysis_for_trade_date(trade_date)
        if analysis and isinstance(analysis, dict):
            raw_daily_basic = _as_dict(analysis.get("raw_daily_basic"))
            comprehensive_score = analysis.get("comprehensive_score", analysis.get("overall_score", 0.0))
            features = np.asarray(
                [
                    _safe_float(raw_daily_basic.get("pe")),
                    _safe_float(raw_daily_basic.get("pb")),
                    _safe_float(raw_daily_basic.get("ps")),
                    _safe_float(comprehensive_score),
                ],
                dtype=float,
            )
        else:
            features = np.zeros(len(self.fundamental_features), dtype=float)
        self._fundamental_cache[cache_key] = (features, now)
        return features
