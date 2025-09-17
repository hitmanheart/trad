import logging
from typing import Any

import numpy as np
import pandas as pd
from sklearn.preprocessing import MinMaxScaler, StandardScaler

try:
    from core.data.standard_fields import StandardFieldsPool
except ImportError:
    StandardFieldsPool = None

logger = logging.getLogger(__name__)


class DataCleaner:
    """
    负责数据的清洗和预处理：
    - 统一日期与关键字段
    - 基础类型转换
    - 缺失值处理与异常值处理（提供工具方法）
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """初始化数据清洗器
        :param config: 配置字典
        """
        self.config = config or {}
        self.scalers = {"standard": StandardScaler(), "minmax": MinMaxScaler()}
        self.field_definitions: dict[str, dict[str, Any]] = (
            StandardFieldsPool.get_all_fields() if StandardFieldsPool else {}
        )

    def clean_data(self, df: pd.DataFrame, data_type: str) -> pd.DataFrame:
        """
        对输入的数据进行清洗（最小可用实现，保持向后兼容）。

        Args:
            df: 待清洗的数据
            data_type: 数据类型 (e.g., 'daily', '15min', 'fina_indicator' 等)
        Returns:
            清洗后的 DataFrame
        """
        if df is None or df.empty:
            return df

        df = df.copy()

        if "trade_date" in df.columns:
            try:
                df["trade_date"] = pd.to_datetime(
                    df["trade_date"], errors="coerce", format="%Y%m%d"
                )
            except ValueError:
                df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
        elif "ann_date" in df.columns:
            try:
                df["ann_date"] = pd.to_datetime(df["ann_date"], errors="coerce", format="%Y%m%d")
            except ValueError:
                df["ann_date"] = pd.to_datetime(df["ann_date"], errors="coerce")
            except Exception as e:
                logger.warning(f"Failed to parse date column 'ann_date': {e}")
            df["trade_date"] = df["ann_date"]
        elif "trade_time" in df.columns:
            df["trade_time"] = pd.to_datetime(df["trade_time"], errors="coerce")
            df["trade_date"] = df["trade_time"].dt.floor("D")

        if data_type == "daily":
            if "adj_factor" in df.columns:
                for col in ("open", "high", "low", "close"):
                    if col in df.columns:
                        df[f"adj_{col}"] = df[col] * df["adj_factor"]
        elif data_type == "15min":
            if "symbol" not in df.columns and "ts_code" in df.columns:
                df["symbol"] = df["ts_code"]
            elif "symbol" not in df.columns:
                df["symbol"] = "000001.SZ"
            if "amount" not in df.columns and {"volume", "close"}.issubset(df.columns):
                df["amount"] = df["volume"] * df["close"]
            if "close" in df.columns:
                if "symbol" in df.columns:
                    df["pct_chg"] = df.groupby("symbol")["close"].pct_change().fillna(0) * 100
                else:
                    df["pct_chg"] = df["close"].pct_change().fillna(0) * 100
        elif data_type == "fina_indicator":
            numeric_cols = [
                "eps",
                "roe",
                "gross_profit_margin",
                "net_profit_margin",
                "asset_liability_ratio",
                "operating_cash_flow_per_share",
            ]
            for col in numeric_cols:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")

        try:
            df = self.enforce_data_types(df)
        except Exception as e:
            logger.debug(f"enforce_data_types 跳过（非致命）：{e}")

        return df

    def enforce_data_types(self, df: pd.DataFrame) -> pd.DataFrame:
        """根据 standard_fields 定义强制转换列类型（若有定义）。"""
        if not self.field_definitions:
            return df

        df_typed = df.copy()
        for col, field_info in self.field_definitions.items():
            if col not in df_typed.columns:
                continue

            target_dtype = str(field_info.get("dtype", "")).lower()
            try:
                if target_dtype in ("float", "float64", "double"):
                    df_typed[col] = pd.to_numeric(df_typed[col], errors="coerce")
                elif target_dtype in ("int", "int64"):
                    df_typed[col] = pd.to_numeric(df_typed[col], errors="coerce").astype("Int64")
                elif target_dtype in ("datetime", "timestamp"):
                    df_typed[col] = pd.to_datetime(df_typed[col], errors="coerce")
                elif target_dtype in ("string", "str", "object"):
                    df_typed[col] = df_typed[col].astype(str)
            except Exception as e:
                logger.warning(f"列 {col} 转换为 {target_dtype} 失败：{e}")

        return df_typed

    def handle_missing_values(self, df: pd.DataFrame, config: dict[str, Any]) -> pd.DataFrame:
        """
        缺失值处理（支持 mean/median/mode/ffill/bfill/constant/drop）
        config 结构示例：
        {
            "default_strategy": "mean" | {"method": "constant", "value": 0},
            "per_field_strategy": {"colA": "median", "colB": {"method": "constant", "value": 0}}
        }
        """
        if df is None or df.empty:
            return df
        df_clean = df.copy()
        default_cfg = config.get("default_strategy", "mean") if config else "mean"
        per_field = (config or {}).get("per_field_strategy", {})

        if default_cfg == "drop":
            df_clean = df_clean.dropna()
            return df_clean

        for col in df_clean.columns:
            if not df_clean[col].isnull().any():
                continue

            strategy_cfg = per_field.get(col, default_cfg)

            if isinstance(strategy_cfg, str):
                method = strategy_cfg
                params: dict[str, Any] = {}
            elif isinstance(strategy_cfg, dict):
                method = strategy_cfg.get("method", "mean")
                params = {k: v for k, v in strategy_cfg.items() if k != "method"}
            else:
                logger.warning(f"列 {col} 的缺失值策略无效：{strategy_cfg}")
                continue

            fill_value = None
            if method == "mean" and pd.api.types.is_numeric_dtype(df_clean[col]):
                fill_value = df_clean[col].mean()
            elif method == "median" and pd.api.types.is_numeric_dtype(df_clean[col]):
                fill_value = df_clean[col].median()
            elif method == "mode":
                mode_vals = df_clean[col].mode()
                if not mode_vals.empty:
                    fill_value = mode_vals.iloc[0]
            elif method == "ffill":
                df_clean[col] = df_clean[col].ffill()
            elif method == "bfill":
                df_clean[col] = df_clean[col].bfill()
            elif method == "constant":
                fill_value = params.get("value", 0)
            else:
                logger.warning(f"不支持的缺失值策略：{method}")

            if fill_value is not None:
                df_clean[col] = df_clean[col].fillna(fill_value)

        return df_clean

    def handle_outliers(
        self, df: pd.DataFrame, method: str = "clip", threshold: float = 3.0, **kwargs
    ) -> pd.DataFrame:
        """
        异常值处理：使用 IQR（四分位距）更稳健地裁剪/移除异常值
        Args:
            df: 输入数据
            method: 'clip'（裁剪到阈值内）或 'remove'（删除异常样本）
            threshold: IQR 倍数阈值，默认 3.0
        """
        if df is None or df.empty:
            return df

        df_result = df.copy()
        numeric_columns = df_result.select_dtypes(include=[np.number]).columns
        if len(numeric_columns) == 0:
            return df_result

        if method not in {"clip", "remove"}:
            logger.warning(f"未知异常值处理方法：{method}，已跳过")
            return df_result

        mask = pd.Series(False, index=df_result.index)
        for col in numeric_columns:
            series = df_result[col].dropna()
            if series.size <= 1:
                continue

            q1, q3 = series.quantile(0.25), series.quantile(0.75)
            iqr = q3 - q1
            if pd.isna(iqr) or iqr <= 0:
                continue

            lower, upper = q1 - threshold * iqr, q3 + threshold * iqr
            if method == "clip":
                df_result[col] = df_result[col].clip(lower=lower, upper=upper)
            else:
                mask |= (df_result[col] < lower) | (df_result[col] > upper)

        if method == "remove":
            df_result = df_result.loc[~mask]

        return df_result
