from collections.abc import Mapping

import pandas as pd

JsonDict = dict[str, object]
FillValue = str | int | float | bool | None


def _json_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _fill_value(value: object | None) -> FillValue:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    return str(value)


class MissingValueHandler:
    """基于配置处理 DataFrame 中的缺失值。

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

    def __init__(self, config: Mapping[str, object]):
        self.config: JsonDict = dict(config or {})

    def _get_strategy_for_col(self, col: str) -> tuple[str, FillValue]:
        """获取列的策略与可能需要的固定值。"""
        per_field = _json_dict(self.config.get("per_field_strategy", {}))
        if col in per_field:
            v = per_field[col]
            if isinstance(v, Mapping):
                field_config = _json_dict(v)
                value = field_config.get("value", self.config.get("default_value", 0))
                return str(field_config.get("method", "fill_forward")), _fill_value(value)
            if isinstance(v, str):
                if v == "constant":
                    return v, _fill_value(self.config.get("default_value", 0))
                return v, None

        # 默认策略
        default_strategy = str(self.config.get("default_strategy", "fill_forward"))
        default_value = _fill_value(self.config.get("default_value", 0))
        return default_strategy, (default_value if default_strategy == "constant" else None)

    def handle(self, df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
        """依据配置处理缺失值。
        :param df: 输入 DataFrame
        :return: (处理后的 DataFrame, 每列缺失值数量统计 dict)
        """
        if df is None or df.empty:
            # 空数据直接返回
            return df, {}

        df_clean = df.copy()
        missing_info: dict[str, int] = {}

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
                df_clean[col] = df_clean[col].ffill()
                if df_clean[col].isnull().any():
                    df_clean[col] = df_clean[col].bfill()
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
                df_clean[col] = df_clean[col].ffill()
                if df_clean[col].isnull().any():
                    df_clean[col] = df_clean[col].bfill()

        return df_clean, missing_info
