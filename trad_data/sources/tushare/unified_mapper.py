"""
文件路径：trad_data/sources/tushare/unified_mapper.py
文件名：unified_mapper.py
文件职责：提供 TushareLoader 家族共享的最小字段映射器，避免在 loader 主文件与 heavy mixin 中重复维护同一实现。
"""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd


class TushareUnifiedMapper:
    """trad_data 层的最小字段映射器。

    目标：仅提供 TushareLoader 需要的方法集合，避免依赖 zservices/zcore，
    同时避免在 tushare loader 主文件与 mixin 中复制同一套字段映射逻辑。
    """

    _TUSHARE_MAPPING = {
        "trade_date": "date",
        "ts_code": "symbol",
        "open": "open",
        "high": "high",
        "low": "low",
        "close": "close",
        "pre_close": "pre_close",
        "change": "change",
        "pct_chg": "pct_chg",
        "vol": "volume",
        "amount": "amount",
        "turnover_rate": "turnover_rate",
        "market_cap": "market_cap",
        "circ_mv": "circ_mv",
    }

    def map_general_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        if source != "tushare":
            raise ValueError(f"Unsupported data source for mapping: {source}")

        mapped = df.rename(columns=self._TUSHARE_MAPPING)
        if "date" in mapped.columns:
            mapped["date"] = pd.to_datetime(mapped["date"], errors="coerce")
        return mapped

    def map_data_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        return self.map_general_fields(df, source)

    def standardize_dataframe(
        self,
        df: pd.DataFrame,
        field_spec: Mapping[str, str] | list[str],
    ) -> pd.DataFrame:
        if df is None or not isinstance(df, pd.DataFrame):
            return pd.DataFrame()

        standardized = df.copy()

        if isinstance(field_spec, dict):
            rename_map = {k: v for k, v in field_spec.items() if k in standardized.columns}
            if rename_map:
                standardized = standardized.rename(columns=rename_map)
        elif isinstance(field_spec, list):
            cols_to_keep = [c for c in field_spec if c in standardized.columns]
            if cols_to_keep:
                standardized = standardized.loc[:, cols_to_keep]
        else:
            raise TypeError(
                "field_spec must be a dict(raw->standard) or a list of standard fields.",
            )

        for date_col in ("date", "trade_date", "datetime", "timestamp"):
            if date_col in standardized.columns:
                standardized[date_col] = pd.to_datetime(standardized[date_col], errors="coerce")

        return standardized
