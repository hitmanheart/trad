from collections.abc import Mapping

import numpy as np
import pandas as pd

JsonDict = dict[str, object]


def _json_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _string_list(value: object) -> list[str] | None:
    if not isinstance(value, list):
        return None
    return [str(item) for item in value]


def _float_or_default(value: object, default: float) -> float:
    if isinstance(value, int | float | str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


class OutlierDetector:
    """基于配置在 pandas DataFrame 中检测并（可选）处理异常值。

    配置示例：
    {
        "method": "iqr",                 # 默认方法：iqr | z_score
        "threshold": 1.5,                # 当 method==iqr 时为 IQR 倍数；当
                                         # method==z_score 时为 Z 分数阈值
        "columns": ["C"],               # 可选：仅检测这些列；未提供时检测所有数值列
        "override": [                    # 可选：对特定列覆盖方法与阈值
            {"field": "A", "method": "z_score", "threshold": 3.0}
        ],
        "handle_method": "clip"         # 可选：clip 表示对检测到的异常值按阈值裁剪；
                                        # 未提供则只报告不修改数据
    }
    """

    def __init__(self, config: Mapping[str, object]):
        if not isinstance(config, Mapping):
            raise ValueError("OutlierDetector config must be a dict")
        if not config:
            # 允许空配置，但给出合理默认值
            config = {"method": "iqr", "threshold": 1.5}

        self.config: JsonDict = dict(config)
        self.default_method = str(self.config.get("method", "iqr"))
        # 统一使用一个键名 threshold 表示阈值
        self.default_threshold = self.config.get(
            "threshold",
            1.5 if self.default_method == "iqr" else 3.0,
        )

        # 覆盖规则：list[{field, method?, threshold?}] -> dict[field] = {...}
        overrides_raw = self.config.get("override", []) or []
        overrides = overrides_raw if isinstance(overrides_raw, list) else []
        self.overrides: dict[str, JsonDict] = {}
        for item in overrides:
            if not isinstance(item, Mapping):
                continue
            item_config = _json_dict(item)
            f = item_config.get("field")
            if not f:
                continue
            self.overrides[str(f)] = item_config

        self.columns = _string_list(self.config.get("columns"))  # 可能为 None
        handle_method = self.config.get("handle_method")  # 可能为 None 或 "clip"
        self.handle_method = str(handle_method) if handle_method is not None else None

    def handle(self, df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, list[int]]]:
        """检测并（可选）处理异常值。
        返回 (df_clean, outlier_info)；outlier_info[col] = 异常行索引列表。
        """
        if df is None or df.empty:
            return df, {}

        df_clean = df.copy()
        outlier_info: dict[str, list[int]] = {}

        # 确定需要检测的列
        if self.columns:
            columns_to_check = [c for c in self.columns if c in df_clean.columns]
        else:
            columns_to_check = [
                c for c in df_clean.columns if pd.api.types.is_numeric_dtype(df_clean[c])
            ]

        for col in columns_to_check:
            if not pd.api.types.is_numeric_dtype(df_clean[col]):
                continue

            method, threshold = self._resolve_method_and_threshold(col)
            bounds: tuple[float, float] | None

            if method == "iqr":
                mask = self._detect_iqr(df_clean[col].astype(float), float(threshold))
                indices = df_clean.index[mask].tolist()
                bounds = self._iqr_bounds(df_clean[col].astype(float), float(threshold))
            elif method == "z_score":
                mask = self._detect_z_score(df_clean[col].astype(float), float(threshold))
                indices = df_clean.index[mask].tolist()
                bounds = self._zscore_bounds(df_clean[col].astype(float), float(threshold))
            else:
                # 未知方法，跳过
                continue

            if indices:
                outlier_info[col] = indices
                if self.handle_method == "clip" and bounds is not None:
                    lower, upper = bounds
                    # 仅对检测到的异常位置进行裁剪，避免无谓修改
                    # 确保数据类型兼容性
                    clipped_values = df_clean.loc[indices, col].clip(lower, upper)
                    df_clean.loc[indices, col] = clipped_values.astype(df_clean[col].dtype)

        return df_clean, outlier_info

    def _resolve_method_and_threshold(self, col: str) -> tuple[str, float]:
        o = self.overrides.get(col) or {}
        method = str(o.get("method", self.default_method))
        threshold = o.get("threshold", self.default_threshold)

        # 合理兜底
        if method not in ("iqr", "z_score"):
            method = self.default_method if self.default_method in ("iqr", "z_score") else "iqr"

        return method, _float_or_default(threshold, 1.5 if method == "iqr" else 3.0)

    def _iqr_bounds(self, series: pd.Series, multiplier: float) -> tuple[float, float]:
        q1 = series.quantile(0.25)
        q3 = series.quantile(0.75)
        iqr = q3 - q1
        lower = q1 - multiplier * iqr
        upper = q3 + multiplier * iqr
        return float(lower), float(upper)

    def _detect_iqr(self, series: pd.Series, multiplier: float) -> pd.Series:
        lower, upper = self._iqr_bounds(series, multiplier)
        return (series < lower) | (series > upper)

    def _zscore_bounds(self, series: pd.Series, threshold: float) -> tuple[float, float] | None:
        mean = float(series.mean())
        std = float(series.std(ddof=0))
        if std == 0 or np.isnan(std):
            return None
        lower = mean - threshold * std
        upper = mean + threshold * std
        return float(lower), float(upper)

    def _detect_z_score(self, series: pd.Series, threshold: float) -> pd.Series:
        mean = series.mean()
        std = series.std(ddof=0)
        if std == 0 or np.isnan(std):
            return pd.Series([False] * len(series), index=series.index)

        z_scores = (series - mean) / std
        return np.abs(z_scores) > threshold
