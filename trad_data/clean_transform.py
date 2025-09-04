import logging

from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from sklearn.preprocessing import MinMaxScaler, StandardScaler

from trad_data.standard_fields import StandardFieldsPool

logger = logging.getLogger(__name__)


class DataCleaner:
    """
    数据清洗与转换工具：
    - 类型统一（依据 StandardFieldsPool 定义）
    - 缺失值处理
    - 异常值处理（IQR 更稳健）
    - 标准化/归一化
    注：实现保持轻量，覆盖常见用法；具体业务可在上层组合。
    """

    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        # 这里保留可重用的全局 scaler 配置，但在按列处理时仍会新建实例，避免列间相互污染
        self.scalers = {"standard": StandardScaler, "minmax": MinMaxScaler}
        self.field_definitions = StandardFieldsPool.get_all_fields()

    # ---------- 基础处理 ----------
    def enforce_data_types(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        按标准字段池定义统一各列的数据类型。
        未在字段池中的列保持原样。
        """
        if df is None or df.empty:
            return df
        df_typed = df.copy()
        for col in df_typed.columns:
            try:
                info = self.field_definitions.get(col)
                if not info:
                    continue
                target = info.dtype
                if target == "float":
                    df_typed[col] = pd.to_numeric(df_typed[col], errors="coerce").astype(float)
                elif target == "int":
                    # 使用可空整型，便于保留 NaN
                    df_typed[col] = pd.to_numeric(df_typed[col], errors="coerce").astype("Int64")
                elif target == "datetime":
                    df_typed[col] = pd.to_datetime(df_typed[col], errors="coerce")
                elif target == "string":
                    df_typed[col] = df_typed[col].astype("string")
            except Exception as e:
                logger.warning(f"Type casting failed for column={col}: {e}")
        return df_typed

    def handle_missing_values(self, df: pd.DataFrame, config: Dict) -> pd.DataFrame:
        """
        统一缺失值处理：
        config: {
        'default_strategy': 'mean'|'median'|'mode'|'ffill'|'bfill'|{'method':'constant','value':X}|'drop',
        'per_field_strategy': {col: same as default_strategy}
        }
        """
        if df is None or df.empty:
            return df
        df_clean = df.copy()
        default_cfg = config.get("default_strategy", "mean")
        per_field = config.get("per_field_strategy", {}) or {}
        if default_cfg == "drop":
            return df_clean.dropna()
        for col in df_clean.columns:
            if not df_clean[col].isna().any():
                continue
            strategy_cfg = per_field.get(col, default_cfg)
            # 解析策略
            if isinstance(strategy_cfg, dict):
                method = strategy_cfg.get("method")
                const_val = strategy_cfg.get("value")
            else:
                method = strategy_cfg
                const_val = None
            fill_value = None
            if method == "mean" and pd.api.types.is_numeric_dtype(df_clean[col]):
                fill_value = df_clean[col].mean()
            elif method == "median" and pd.api.types.is_numeric_dtype(df_clean[col]):
                fill_value = df_clean[col].median()
            elif method == "mode":
                m = df_clean[col].mode()
                fill_value = m.iloc[0] if not m.empty else None
            elif method == "ffill":
                df_clean[col] = df_clean[col].ffill()
            elif method == "bfill":
                df_clean[col] = df_clean[col].bfill()
            elif method == "constant":
                fill_value = const_val
            else:
                logger.warning(f"Unsupported missing strategy '{method}' for {col}, skip")
            if fill_value is not None:
                df_clean[col] = df_clean[col].fillna(fill_value)
        return df_clean

    def handle_outliers(self, df: pd.DataFrame, method: str = "clip", threshold: float = 3.0) -> pd.DataFrame:
        """
        IQR 方法检测异常值：
        - method='clip': 截断到 [Q1 - k*IQR, Q3 + k*IQR]
        - method='remove': 删除包含异常值的行（任一数值列越界即删除）
        """
        if df is None or df.empty:
            return df
        numeric_cols = df.select_dtypes(include=[np.number]).columns
        if len(numeric_cols) == 0:
            return df
        result = df.copy()
        if method == "clip":
            for col in numeric_cols:
                s = result[col].dropna()
                if len(s) < 2:
                    continue
                q1, q3 = s.quantile(0.25), s.quantile(0.75)
                iqr = q3 - q1
                if not pd.isna(iqr) and iqr > 0:
                    low = q1 - threshold * iqr
                    high = q3 + threshold * iqr
                    result[col] = result[col].clip(lower=low, upper=high)
            return result
        if method == "remove":
            mask = pd.Series(False, index=result.index)
            for col in numeric_cols:
                s = result[col].dropna()
                if len(s) < 2:
                    continue
                q1, q3 = s.quantile(0.25), s.quantile(0.75)
                iqr = q3 - q1
                if not pd.isna(iqr) and iqr > 0:
                    low = q1 - threshold * iqr
                    high = q3 + threshold * iqr
                    col_mask = (result[col] < low) | (result[col] > high)
                    mask = mask | (col_mask & result[col].notna())
            return result.loc[~mask]
        logger.warning(f"Unknown outlier method: {method}")
        return result

    def normalize_data(
        self,
        df: pd.DataFrame,
        method: str = "standard",
        columns: Optional[List[str]] = None,
        fit: bool = True,
    ) -> pd.DataFrame:
        """
        对指定列做标准化/归一化。按列单独拟合，避免跨列污染统计量。
        """
        if df is None or df.empty:
            return df
        if method not in self.scalers:
            raise ValueError(f"Unsupported normalization method: {method}")
        cols = columns or list(df.select_dtypes(include=[np.number]).columns)
        if not cols:
            return df
        out = df.copy()
        scaler_class = self.scalers[method]
        for col in cols:
            if col not in out.columns or not pd.api.types.is_numeric_dtype(out[col]):
                continue
            data = out[[col]].values.astype(float)
            scaler = scaler_class()
            data_t = scaler.fit_transform(data) if fit else scaler.transform(data)
            out[col] = np.asarray(data_t).flatten()
        return out

    # ---------- 技术指标（占位，确保导入安全） ----------
    def create_technical_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        占位实现：不做计算，仅保证模块导入与调用安全。
        需要指标时，请在上层专用指标模块中完成。
        """
        return df
