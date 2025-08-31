from typing import Any, Dict, List

import numpy as np
import pandas as pd


class OutlierDetector:
    """
    A class to detect and handle outliers in a pandas DataFrame based on configured policies.
    """

    def __init__(self, config: Dict[str, Any]):
        """
        Initializes the OutlierDetector with a configuration.

        Args:
            config (Dict[str, Any]): The outlier detection configuration, typically from `data_quality.policies`.
                                      It should contain a default 'method' and parameters,
                                      and an optional 'override' list for field-specific rules.
        """
        if not config or "method" not in config:
            raise ValueError("Outlier detection config must be provided and contain a 'method'.")
        self.config = config
        self.default_method = config.get("method", "iqr")
        self.default_iqr_multiplier = config.get("iqr_multiplier", 1.5)
        self.default_z_score_threshold = config.get("z_score_threshold", 3.0)
        self.overrides = {item["field"]: item for item in config.get("override", [])}

    def handle(self, df: pd.DataFrame) -> (pd.DataFrame, Dict[str, List[int]]):
        """
        Detects and handles outliers in the DataFrame based on the configured policies.

        For now, outlier handling is limited to reporting. In the future, this can be
        extended to clipping, removing, or replacing outliers.

        Args:
            df (pd.DataFrame): The input DataFrame to process.

        Returns:
            tuple: A tuple containing:
                - pd.DataFrame: The DataFrame with outliers handled (currently, just returns the original df).
                - Dict[str, List[int]]: A dictionary mapping column names to lists of outlier indices.
        """
        outlier_info = {}
        df_clean = df.copy()

        # 获取要检查的列
        columns_to_check = self.config.get("columns", [])
        if not columns_to_check:
            columns_to_check = [col for col in df.columns if pd.api.types.is_numeric_dtype(df[col])]

        for col in columns_to_check:
            if not pd.api.types.is_numeric_dtype(df[col]):
                continue

            method = self.config.get("method", self.default_method)
            if method == "iqr":
                iqr_multiplier = self.config.get("threshold", self.default_iqr_multiplier)
                outliers = self._detect_iqr(df[col], iqr_multiplier)
            elif method == "z_score":
                z_score_threshold = self.config.get("threshold", self.default_z_score_threshold)
                outliers = self._detect_z_score(df[col], z_score_threshold)
            else:
                continue

            if not outliers.empty:
                outlier_info[col] = outliers.index.tolist()

        # 如果配置了处理策略，则处理异常值
        if self.config.get("handle_method") == "clip":
            for col, indices in outlier_info.items():
                if indices:
                    q1 = df_clean[col].quantile(0.25)
                    q3 = df_clean[col].quantile(0.75)
                    iqr = q3 - q1
                    lower_bound = q1 - (iqr * self.default_iqr_multiplier)
                    upper_bound = q3 + (iqr * self.default_iqr_multiplier)
                    df_clean.loc[indices, col] = df_clean.loc[indices, col].clip(lower_bound, upper_bound)

        if outlier_info:
            print(f"[OutlierDetector] Outliers detected: {outlier_info}")

        return df_clean, outlier_info

    def _detect_iqr(self, series: pd.Series, multiplier: float) -> pd.Series:
        """Detects outliers using the IQR method."""
        q1 = series.quantile(0.25)
        q3 = series.quantile(0.75)
        iqr = q3 - q1
        lower_bound = q1 - (iqr * multiplier)
        upper_bound = q3 + (iqr * multiplier)
        return series[(series < lower_bound) | (series > upper_bound)]

    def _detect_z_score(self, series: pd.Series, threshold: float) -> pd.Series:
        """Detects outliers using the Z-score method."""
        mean = series.mean()
        std = series.std()
        if std == 0:
            return pd.Series(dtype=series.dtype)
        z_scores = (series - mean) / std
        return series[np.abs(z_scores) > threshold]
