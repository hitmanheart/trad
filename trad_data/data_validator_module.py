import logging

import pandas as pd

logger = logging.getLogger(__name__)


class DataValidator:
    """
    负责数据的验证，确保其质量符合要求。
    """

    def __init__(self):
        pass

    def validate_data(self, df: pd.DataFrame, data_type: str) -> dict:
        """
        验证数据的质量。

        Args:
            df (pd.DataFrame): 待验证的数据。
            data_type (str): 数据类型。

        Returns:
            dict: 包含验证结果的字典。
        """
        validation_report = {
            "data_type": data_type,
            "total_rows": len(df),
            "total_columns": len(df.columns),
            "missing_values": {},
            "outliers": {},
            "issues": [],
        }

        # 空值率检查
        null_ratio = df.isnull().sum() / len(df)
        high_null_cols = null_ratio[null_ratio > 0.5].index.tolist()
        if high_null_cols:
            logger.warning(f"数据类型 {data_type}: 发现高空值率列 {high_null_cols}")
            validation_report["issues"].append(f"高空值率列: {high_null_cols}")

        # 记录各列的空值数量
        for col in df.columns:
            missing_count = df[col].isnull().sum()
            if missing_count > 0:
                validation_report["missing_values"][col] = int(missing_count)

        # 数值范围检查
        if data_type in ["daily", "15min"]:
            price_cols = ["open", "high", "low", "close"]
            for col in price_cols:
                if col in df.columns:
                    negative_count = (df[col] <= 0).sum()
                    if negative_count > 0:
                        logger.warning(f"数据类型 {data_type}: {col} 列发现 {negative_count} 个非正值")
                        validation_report["issues"].append(f"{col} 列存在 {negative_count} 个非正值")

                    # 检查异常高值
                    if col in df.columns and not df[col].empty:
                        q99 = df[col].quantile(0.99)
                        extreme_count = (df[col] > q99 * 10).sum()
                        if extreme_count > 0:
                            logger.warning(f"数据类型 {data_type}: {col} 列发现 {extreme_count} 个极值")
                            validation_report["issues"].append(f"{col} 列存在 {extreme_count} 个极值")

        # 时间序列完整性检查（仅对时间序列数据）
        if (
            data_type in ["daily", "15min"]
            and "trade_date" in df.columns
            and not df["trade_date"].is_monotonic_increasing
        ):
            logger.warning(f"数据类型 {data_type}: 时间序列非单调递增")
            validation_report["issues"].append("时间序列非单调递增")

        validation_report["is_valid"] = len(validation_report["issues"]) == 0
        return validation_report

    def validate_data_quality(self, df: pd.DataFrame) -> dict:
        """数据质量验证检查"""
        # 空值率检查
        null_ratio = df.isnull().sum() / len(df)
        high_null_cols = null_ratio[null_ratio > 0.5].index.tolist()

        # 数值范围检查
        negative_values = {}
        extreme_values = {}

        numeric_cols = df.select_dtypes(include=["number"]).columns
        for col in numeric_cols:
            negative_count = (df[col] <= 0).sum()
            if negative_count > 0:
                negative_values[col] = int(negative_count)

            if not df[col].empty:
                q99 = df[col].quantile(0.99)
                extreme_count = (df[col] > q99 * 10).sum()
                if extreme_count > 0:
                    extreme_values[col] = int(extreme_count)

        # 时间序列完整性检查
        time_series_issues = []
        date_cols = [col for col in df.columns if "date" in col.lower() or "time" in col.lower()]
        for col in date_cols:
            if not df[col].is_monotonic_increasing:
                time_series_issues.append(col)

        return {
            "high_null_columns": high_null_cols,
            "negative_values": negative_values,
            "extreme_values": extreme_values,
            "time_series_issues": time_series_issues,
        }
