from collections.abc import Mapping
from datetime import date

import pandas as pd

JsonDict = dict[str, object]
FeatureRows = list[Mapping[str, object]]
FeatureStats = dict[str, JsonDict]


class FeatureBus:
    """特征总线类，负责特征对齐和日期处理"""

    def __init__(self) -> None:
        """初始化特征总线"""
        self.feature_cache: dict[str, pd.DataFrame] = {}

    def align_features_to_dates(
        self,
        features: FeatureRows,
        target_dates: list[date],
    ) -> pd.DataFrame:
        """将特征对齐到指定日期
        :param features: 特征列表
        :param target_dates: 目标日期列表
        :return: 对齐后的DataFrame
        """
        # 构建以目标日期为索引的DataFrame
        aligned_df = pd.DataFrame(index=pd.to_datetime(target_dates))

        # 如果没有特征数据，返回空DataFrame
        if not features:
            return aligned_df

        # 将特征数据转换为DataFrame
        features_df = pd.DataFrame([dict(row) for row in features])
        if "date" not in features_df.columns:
            return aligned_df  # 返回异常情况?
        features_df["date"] = pd.to_datetime(features_df["date"])
        features_df.set_index("date", inplace=True)

        # 合并数据，使用前向填充对齐
        aligned_df = aligned_df.join(features_df)
        aligned_df.ffill(inplace=True)

        # 替换剩余的NaN值
        aligned_df.fillna(0, inplace=True)

        return aligned_df

    def align_features(self, features: pd.DataFrame) -> pd.DataFrame:
        """对齐特征数据

        Args:
            features: 特征DataFrame

        Returns:
            对齐后的特征DataFrame

        """
        if features.empty:
            return features

        # 确保日期为datetime类型
        if "date" in features.columns:
            features["date"] = pd.to_datetime(features["date"]).dt.date

        # 如果有日期列，需要进行日期对齐
        if "date" in features.columns:
            date_range = pd.date_range(
                start=features["date"].min(),
                end=features["date"].max(),
                freq="D",
            )
            aligned_df = pd.DataFrame(index=date_range)
            features.set_index(pd.to_datetime(features["date"]), inplace=True)
            aligned_df = aligned_df.join(features.drop(columns=["date"]))
            aligned_df.ffill(inplace=True)
            aligned_df.reset_index(inplace=True)
            aligned_df.rename(columns={"index": "date"}, inplace=True)
            return aligned_df

        return features  # 如果没有日期列，无法对齐

    def aggregate_features_by_date(self, features: pd.DataFrame) -> pd.DataFrame:
        """按日期聚合特征
        Args:
            features: 特征DataFrame

        Returns:
            聚合后的特征DataFrame

        """
        if features.empty or "date" not in features.columns:
            return pd.DataFrame(
                columns=["date", "news_signal", "policy_signal", "composite_signal"],
            )

        # 按日期聚合
        aggregated = (
            features.groupby("date")
            .agg({"news_signal": "mean", "policy_signal": "mean", "composite_signal": "mean"})
            .reset_index()
        )

        return aggregated

    def normalize_features(self, df: pd.DataFrame, method: str = "zscore") -> pd.DataFrame:
        """对特征进行标准化处理
        :param df: 特征DataFrame
        :param method: 标准化方法('zscore', 'minmax', 'robust')
        :return: 标准化后的DataFrame
        """
        if df.empty:
            return df

        # 只对数值列进行标准化
        numeric_columns = df.select_dtypes(include=["float64", "int64"]).columns
        if len(numeric_columns) == 0:
            return df

        normalized_df = df.copy()
        if method == "zscore":
            # Z-score标准化
            normalized_df[numeric_columns] = (
                df[numeric_columns] - df[numeric_columns].mean()
            ) / df[numeric_columns].std()
        elif method == "minmax":
            # Min-Max标准化
            normalized_df[numeric_columns] = (df[numeric_columns] - df[numeric_columns].min()) / (
                df[numeric_columns].max() - df[numeric_columns].min()
            )
        elif method == "robust":
            # Robust标准化(使用中位数和四分位距)
            normalized_df[numeric_columns] = (
                df[numeric_columns] - df[numeric_columns].median()
            ) / (df[numeric_columns].quantile(0.75) - df[numeric_columns].quantile(0.25))

        normalized_df.fillna(0, inplace=True)  # 填充以0产生的NaN
        return normalized_df

    def get_feature_stats(self, df: pd.DataFrame) -> FeatureStats:
        """获取特征统计信息
        :param df: 特征DataFrame
        :return: 统计信息字典
        """
        if df.empty:
            return {}

        stats: FeatureStats = {}
        numeric_columns = df.select_dtypes(include=["float64", "int64"]).columns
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
