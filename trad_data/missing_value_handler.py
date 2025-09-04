from typing import Any, Dict, Tuple

import pandas as pd


class MissingValueHandler:
    """
    基于配置处理 DataFrame 中的缺失值。

    支持的策略：
    - fill_forward: 前向填充，若首个仍为空则再后向填充
    - mean: 数值列用均值填充
    - median: 数值列用中位数填充
    - mode: 用众数填充（若有多个众数，取第一个）
    - constant: 固定值填充

    配置示例：
    {
        "default_strategy": "mean",
        "default_value": 0,  # 当 default_strategy=="constant" 时作为默认值
        "per_field_strategy": {
            "column_a": "median",
            "column_b": {"method": "constant", "value": 0}
        }
    }
    """

    def __init__(self, config: Dict[str, Any]):
        self.config = config or {}

    def _get_strategy_for_col(self, col: str) -> Tuple[str, Any]:
        """获取列的策略与可能需要的固定值。"""
        per_field = self.config.get("per_field_strategy", {}) or {}
        if col in per_field:
            v = per_field[col]
            if isinstance(v, dict):
                return v.get("method", "fill_forward"), v.get("value", self.config.get("default_value", 0))
            if isinstance(v, str):
                if v == "constant":
                    return v, self.config.get("default_value", 0)
                return v, None

        # 默认策略
        default_strategy = self.config.get("default_strategy", "fill_forward")
        default_value = self.config.get("default_value", 0)
        return default_strategy, (default_value if default_strategy == "constant" else None)

    def handle(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, int]]:
        """
        依据配置处理缺失值。
        :param df: 输入 DataFrame
        :return: (处理后的 DataFrame, 每列缺失值数量统计 dict)
        """
        if df is None or df.empty:
            # 空数据直接返回
            return df, {}

        df_clean = df.copy()
        missing_info: Dict[str, int] = {}

        for col in df_clean.columns:
            if not df_clean[col].isnull().any():
                continue

            missing_count = int(df_clean[col].isnull().sum())
            missing_info[col] = missing_count
            strategy, const_value = self._get_strategy_for_col(col)

            # 数值列辅助判断
            is_numeric = pd.api.types.is_numeric_dtype(df_clean[col])

            if strategy == "fill_forward":
                # 先前向，再后向，尽量补齐
                df_clean[col] = df_clean[col].fillna(method="ffill")
                if df_clean[col].isnull().any():
                    df_clean[col] = df_clean[col].fillna(method="bfill")
            elif strategy == "mean" and is_numeric:
                fill_value = df_clean[col].mean()
                df_clean[col] = df_clean[col].fillna(fill_value)
            elif strategy == "median" and is_numeric:
                fill_value = df_clean[col].median()
                df_clean[col] = df_clean[col].fillna(fill_value)
            elif strategy == "mode":
                mode_series = df_clean[col].mode()
                if not mode_series.empty:
                    df_clean[col] = df_clean[col].fillna(mode_series.iloc[0])
            elif strategy == "constant":
                df_clean[col] = df_clean[col].fillna(const_value)
            else:
                # 兜底：仍用前向/后向
                df_clean[col] = df_clean[col].fillna(method="ffill")
                if df_clean[col].isnull().any():
                    df_clean[col] = df_clean[col].fillna(method="bfill")

        return df_clean, missing_info
