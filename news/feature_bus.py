from datetime import date
from typing import Any, Dict, List

import pandas as pd

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class FeatureBus:
    """
    特征总线，负责特征对齐和时间序列处理
    """

    def __init__(self):
        """初始化特征总线"""
        self.feature_cache = {}

    def align_features_to_dates(self, features: List[Dict[str, Any]], target_dates: List[date]) -> pd.DataFrame:
        """
        将特征对齐到目标日期
        :param features: 特征列表
        :param target_dates: 目标日期列表
        :return: 对齐后的DataFrame
        """
        # 创建以目标日期为索引的DataFrame
        aligned_df = pd.DataFrame(index=target_dates)
        aligned_df.index = pd.to_datetime(aligned_df.index)

        # 如果没有特征数据，返回空的DataFrame
        if not features:
            return aligned_df

        # 将特征数据转换为DataFrame
        features_df = pd.DataFrame(features)
        if "date" in features_df.columns:
            features_df["date"] = pd.to_datetime(features_df["date"])
            features_df.set_index("date", inplace=True)

        # 合并数据，使用前向填充对齐
        aligned_df = aligned_df.merge(features_df, left_index=True, right_index=True, how="left")

        # 前向填充缺失值
        aligned_df.fillna(method="ffill", inplace=True)

        # 用0填充剩余的NaN值
        aligned_df.fillna(0, inplace=True)

        return aligned_df

    def align_features(self, features: pd.DataFrame) -> pd.DataFrame:
        """
        对齐特征数据

        Args:
            features: 特征DataFrame

        Returns:
            对齐后的特征DataFrame
        """
        if features.empty:
            return features

        # 确保日期列为datetime类型
        if "date" in features.columns:
            features["date"] = pd.to_datetime(features["date"]).dt.date

        # 填充缺失值
        aligned_df = features.fillna(0)

        return aligned_df

    def aggregate_features_by_date(self, features: pd.DataFrame) -> pd.DataFrame:
        """
        按日期聚合特征

        Args:
            features: 特征DataFrame

        Returns:
            聚合后的特征DataFrame
        """
        if features.empty:
            return pd.DataFrame(columns=["date", "news_signal", "policy_signal", "composite_signal"])

        # 按日期聚合
        aggregated = (
            features.groupby("date")
            .agg({"news_signal": "mean", "policy_signal": "mean", "composite_signal": "mean"})
            .reset_index()
        )

        return aggregated

    def normalize_features(self, df: pd.DataFrame, method: str = "zscore") -> pd.DataFrame:
        """
        对特征进行标准化处理
        :param df: 特征DataFrame
        :param method: 标准化方法 ('zscore', 'minmax', 'robust')
        :return: 标准化后的DataFrame
        """
        if df.empty:
            return df

        # 只对数值列进行标准化
        numeric_columns = df.select_dtypes(include=["number"]).columns.tolist()

        if not numeric_columns:
            return df

        normalized_df = df.copy()

        if method == "zscore":
            # Z-score标准化
            normalized_df[numeric_columns] = (df[numeric_columns] - df[numeric_columns].mean()) / df[
                numeric_columns
            ].std()
        elif method == "minmax":
            # Min-Max标准化
            normalized_df[numeric_columns] = (df[numeric_columns] - df[numeric_columns].min()) / (
                df[numeric_columns].max() - df[numeric_columns].min()
            )
        elif method == "robust":
            # Robust标准化 (使用中位数和四分位距)
            normalized_df[numeric_columns] = (df[numeric_columns] - df[numeric_columns].median()) / (
                df[numeric_columns].quantile(0.75) - df[numeric_columns].quantile(0.25)
            )

        return normalized_df

    def get_feature_stats(self, df: pd.DataFrame) -> Dict[str, Any]:
        """
        获取特征统计信息
        :param df: 特征DataFrame
        :return: 统计信息字典
        """
        if df.empty:
            return {}

        stats = {}
        numeric_columns = df.select_dtypes(include=["number"]).columns.tolist()

        for col in numeric_columns:
            stats[col] = {
                "mean": df[col].mean(),
                "std": df[col].std(),
                "min": df[col].min(),
                "max": df[col].max(),
                "median": df[col].median(),
                "count": df[col].count(),
            }

        return stats
