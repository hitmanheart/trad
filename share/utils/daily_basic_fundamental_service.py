"""
文件路径：share/utils/daily_basic_fundamental_service.py
文件名：daily_basic_fundamental_service.py
文件职责：统一读取本地 daily_basic 快照，并映射为稳定的基本面分析结果契约。
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd


class LocalDailyBasicFundamentalService:
    """本地 daily_basic 基本面结果服务（正式共享口径）。"""

    def __init__(self, root_dir: Path | str | None = None) -> None:
        if root_dir is None:
            self._root_dir = (
                Path("trad_data")
                / "unified"
                / "raw"
                / "stock"
                / "fundamental"
                / "daily"
            )
        else:
            self._root_dir = Path(root_dir)
        self._snapshot_cache: dict[str, pd.DataFrame] = {}

    def load_snapshot(self, as_of_yyyymmdd: str) -> pd.DataFrame:
        key = str(as_of_yyyymmdd or "").strip()
        cached = self._snapshot_cache.get(key)
        if cached is not None:
            return cached

        path = self._root_dir / f"{key}_fundamental.csv"
        if not path.exists():
            df = pd.DataFrame()
            self._snapshot_cache[key] = df
            return df

        try:
            df = pd.read_csv(path)
        except (OSError, UnicodeDecodeError, pd.errors.ParserError, ValueError):
            df = pd.DataFrame()
            self._snapshot_cache[key] = df
            return df

        if df is None or df.empty:
            df = pd.DataFrame()
            self._snapshot_cache[key] = df
            return df

        df = df.copy()
        if "ts_code" in df.columns and "symbol" not in df.columns:
            df["symbol"] = df["ts_code"].astype(str)
        if "symbol" in df.columns:
            df["symbol"] = df["symbol"].astype(str)
            df = df.set_index("symbol", drop=False)

        self._snapshot_cache[key] = df
        return df

    def get_analysis(
        self,
        *,
        symbol: str,
        as_of_yyyymmdd: str,
    ) -> dict[str, Any] | None:
        snapshot = self.load_snapshot(as_of_yyyymmdd)
        if snapshot.empty or str(symbol) not in snapshot.index:
            return None

        row = snapshot.loc[str(symbol)]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[-1]
        return self.build_analysis_from_row(symbol=str(symbol), row=row)

    def get_analysis_for_trade_date(
        self,
        *,
        symbol: str,
        trade_date: object,
    ) -> dict[str, Any] | None:
        yyyymmdd = self._normalize_trade_date(trade_date)
        if not yyyymmdd:
            return None
        return self.get_analysis(symbol=str(symbol), as_of_yyyymmdd=yyyymmdd)

    @staticmethod
    def _normalize_trade_date(trade_date: object) -> str:
        if not isinstance(trade_date, (str, date, datetime, int, float)):
            return ""
        try:
            ts = pd.Timestamp(trade_date)
        except (TypeError, ValueError):
            return ""
        if pd.isna(ts):
            return ""
        return ts.strftime("%Y%m%d")

    @staticmethod
    def build_analysis_from_row(
        *,
        symbol: str,
        row: pd.Series,
    ) -> dict[str, Any]:
        def _numeric_row_value(key: str) -> float | None:
            value = row.get(key)
            if value is None:
                return None
            try:
                parsed = pd.to_numeric(value, errors="coerce")
            except (TypeError, ValueError, OverflowError):
                return None
            if pd.isna(parsed):
                return None
            try:
                return float(parsed)
            except (TypeError, ValueError, OverflowError):
                return None

        pe = _numeric_row_value("pe")
        pb = _numeric_row_value("pb")
        ps = _numeric_row_value("ps")
        dv_ttm = _numeric_row_value("dv_ttm")

        dividend_yield = None
        if dv_ttm is not None and dv_ttm >= 0.0:
            dividend_yield = dv_ttm / 100.0

        score = 0.0
        if pe is not None and pe > 0.0:
            score += max(0.0, 30.0 - pe) * 2.0
        if pb is not None and pb > 0.0:
            score += max(0.0, 5.0 - pb) * 10.0
        if dividend_yield is not None:
            score += min(dividend_yield, 0.05) / 0.05 * 10.0
        score = float(max(0.0, min(100.0, score)))

        if score >= 90.0:
            rating = "A+"
            recommendation = "强烈推荐"
        elif score >= 80.0:
            rating = "A"
            recommendation = "推荐"
        elif score >= 70.0:
            rating = "B"
            recommendation = "谨慎推荐"
        elif score >= 60.0:
            rating = "C"
            recommendation = "观望"
        else:
            rating = "D"
            recommendation = "不推荐"

        def _dividend_rating(value: float | None) -> str:
            if value is None:
                return "unknown"
            if value >= 0.03:
                return "high"
            if value >= 0.01:
                return "medium"
            return "low"

        return {
            "symbol": str(symbol),
            "data_mode": "daily_basic",
            "comprehensive_score": score,
            "overall_score": score,
            "rating": rating,
            "recommendation": recommendation,
            "scores": {
                "valuation": score,
                "growth": 0.0,
                "profitability": 0.0,
                "health": 0.0,
            },
            "ratings": {
                "profitability": "N/A",
                "health": "N/A",
            },
            "advanced_valuation": {
                "peg": None,
                "peg_rating": "N/A",
                "ev_ebitda": None,
                "ev_ebitda_rating": "N/A",
                "dividend_yield": dividend_yield,
                "dividend_rating": _dividend_rating(dividend_yield),
            },
            "risk_assessment": {
                "risk_level": "unknown",
                "risk_count": 0,
                "risks": [],
                "summary": "本地仅有 daily_basic 快照，缺少财报健康/偿债口径",
            },
            "raw_daily_basic": {
                "pe": pe,
                "pb": pb,
                "ps": ps,
                "dv_ttm": dv_ttm,
            },
        }
