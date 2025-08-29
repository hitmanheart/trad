# 标准数据接口定义

import logging

from abc import ABC, abstractmethod
from typing import Dict, List, Union

import pandas as pd


class BaseDataInterface(ABC):
    """数据接口基类"""

    @abstractmethod
    def get_stock_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        """获取股票数据

        Args:
            symbol: 股票代码
            start_date: 开始日期，格式'YYYY-MM-DD'
            end_date: 结束日期，格式'YYYY-MM-DD'

        Returns:
            股票数据DataFrame
        """

    @abstractmethod
    def get_index_data(self, index_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        """获取指数数据

        Args:
            index_code: 指数代码
            start_date: 开始日期，格式'YYYY-MM-DD'
            end_date: 结束日期，格式'YYYY-MM-DD'

        Returns:
            指数数据DataFrame
        """

    @abstractmethod
    def get_financial_data(self, symbol: str, report_type: str = "annual") -> pd.DataFrame:
        """获取财务数据

        Args:
            symbol: 股票代码
            report_type: 报告类型, 'annual'或'quarterly'

        Returns:
            财务数据DataFrame
        """


class StandardDataFormat:
    """标准数据格式定义，字段来源于 StandardFieldsPool"""

    @staticmethod
    def get_stock_fields_mapping():
        """获取股票数据字段映射（原始字段集合）"""
        from data.standard_fields import StandardFieldsPool

        return StandardFieldsPool.get_stock_data_fields()

    @staticmethod
    def get_index_fields_mapping():
        """获取指数数据字段映射（原始字段集合）"""
        from data.standard_fields import StandardFieldsPool

        return StandardFieldsPool.get_index_data_fields()

    @staticmethod
    def get_financial_fields_mapping():
        """获取财务数据字段映射"""
        from data.standard_fields import StandardFieldsPool

        return StandardFieldsPool.get_financial_data_fields()

    @staticmethod
    def standardize_data(df: pd.DataFrame, field_spec: Union[Dict[str, str], List[str]]) -> pd.DataFrame:
        """标准化数据格式

        Args:
            df: 原始数据DataFrame
            field_spec: 字段规格，可以是 字段映射字典(raw->standard) 或 标准字段列表

        Returns:
            标准化后的DataFrame，date作为普通列而非索引
        """
        # 根据传入类型处理：映射 -> 重命名；列表 -> 仅筛列
        if isinstance(field_spec, dict):
            standardized_df = df.rename(columns=field_spec)
            standard_fields = list(field_spec.values())
        else:
            standardized_df = df.copy()
            standard_fields = list(field_spec)

        # 只保留标准字段中实际存在的列，保持既有顺序
        cols_to_keep = [col for col in standard_fields if col in standardized_df.columns]
        standardized_df = pd.DataFrame(standardized_df[cols_to_keep])

        # 按日期排序（date作为普通列）
        if "date" in standardized_df.columns:
            try:
                if not pd.api.types.is_datetime64_any_dtype(standardized_df["date"]):
                    standardized_df["date"] = pd.to_datetime(standardized_df["date"], errors="coerce")
            except Exception as e:
                logging.warning(f"Failed to convert date column to datetime: {e}")
            standardized_df = standardized_df.sort_values(by=["date"])
            standardized_df = standardized_df.reset_index(drop=True)
        elif "report_date" in standardized_df.columns:
            try:
                if not pd.api.types.is_datetime64_any_dtype(standardized_df["report_date"]):
                    standardized_df["report_date"] = pd.to_datetime(standardized_df["report_date"], errors="coerce")
            except Exception as e:
                logging.warning(f"Failed to convert report_date column to datetime: {e}")
            standardized_df = standardized_df.sort_values(by=["report_date"])
            standardized_df = standardized_df.reset_index(drop=True)

        return standardized_df

    @staticmethod
    def validate_standard_schema(df: pd.DataFrame, kind: str) -> bool:
        """轻量级的 schema 校验器

        Args:
            df: 要校验的 DataFrame
            kind: 数据类型，'stock'/'index'/'financial'

        Returns:
            是否通过校验
        """
        if df.empty:
            return False

        from data.standard_fields import StandardFieldsPool

        # 检查字段集合是否是标准字段的子集
        if kind == "stock":
            expected_fields = set(StandardFieldsPool.get_stock_data_fields())
        elif kind == "index":
            expected_fields = set(StandardFieldsPool.get_index_data_fields())
        elif kind == "financial":
            expected_fields = set(StandardFieldsPool.get_financial_data_fields())
        else:
            return False

        actual_fields = set(df.columns)
        if not actual_fields.issubset(expected_fields):
            return False

        # 检查关键列的数据类型
        if "date" in df.columns and not pd.api.types.is_datetime64_any_dtype(df["date"]):
            return False

        if "symbol" in df.columns and df["symbol"].dtype != "object":
            return False

        # 检查主键去重
        if kind in ["stock", "index"] and "symbol" in df.columns and "date" in df.columns:
            if df.duplicated(subset=["symbol", "date"]).any():
                return False
        elif (
            kind == "index"
            and "date" in df.columns
            and "symbol" not in df.columns
            and df.duplicated(subset=["date"]).any()
        ) or (
            kind == "financial"
            and "symbol" in df.columns
            and "report_date" in df.columns
            and df.duplicated(subset=["symbol", "report_date"]).any()
        ):
            return False

        # 检查排序（按 date 升序）
        date_col = "date" if "date" in df.columns else "report_date" if "report_date" in df.columns else None
        return (not date_col) or df[date_col].is_monotonic_increasing


# 数据质量标准
class DataQualityStandards:
    """数据质量标准定义"""

    # 缺失值容忍度
    MISSING_VALUE_TOLERANCE = 0.05  # 5%

    # 异常值检测阈值
    OUTLIER_THRESHOLD = 3  # 3倍标准差

    @staticmethod
    def validate_stock_data(df: pd.DataFrame) -> bool:
        """验证股票数据质量

        Args:
            df: 股票数据DataFrame

        Returns:
            是否通过验证
        """
        # 检查必需字段
        required_fields = ["date", "open", "high", "low", "close", "volume"]
        for field in required_fields:
            if field not in df.columns:
                return False

        # 检查缺失值
        missing_values = df[required_fields].isnull().mean()
        missing_rate = missing_values.max() if isinstance(missing_values, pd.Series) else missing_values
        if missing_rate > DataQualityStandards.MISSING_VALUE_TOLERANCE:
            return False

        # 检查异常值
        numeric_fields = ["open", "high", "low", "close", "volume"]
        for field in numeric_fields:
            mean = df[field].mean()
            std = df[field].std()
            if std > 0:
                z_scores = (df[field] - mean) / std
                if (z_scores.abs() > DataQualityStandards.OUTLIER_THRESHOLD).sum() > len(
                    df
                ) * DataQualityStandards.MISSING_VALUE_TOLERANCE:
                    return False

        return True

    @staticmethod
    def validate_index_data(df: pd.DataFrame) -> bool:
        """验证指数数据质量

        Args:
            df: 指数数据DataFrame

        Returns:
            是否通过验证
        """
        # 检查必需字段
        required_fields = ["date", "open", "high", "low", "close"]
        for field in required_fields:
            if field not in df.columns:
                return False

        # 检查缺失值
        missing_values = df[required_fields].isnull().mean()
        missing_rate = missing_values.max() if isinstance(missing_values, pd.Series) else missing_values
        return missing_rate <= DataQualityStandards.MISSING_VALUE_TOLERANCE

    @staticmethod
    def validate_financial_data(df: pd.DataFrame) -> bool:
        """验证财务数据质量

        Args:
            df: 财务数据DataFrame

        Returns:
            是否通过验证
        """
        # 检查必需字段
        required_fields = ["report_date", "eps", "roe", "net_profit", "revenue"]
        for field in required_fields:
            if field not in df.columns:
                return False

        # 检查缺失值
        missing_values = df[required_fields].isnull().mean()
        missing_rate = missing_values.max() if isinstance(missing_values, pd.Series) else missing_values
        return missing_rate <= DataQualityStandards.MISSING_VALUE_TOLERANCE

    @staticmethod
    def clean_stock_data(df: pd.DataFrame) -> pd.DataFrame:
        """清洗股票数据

        Args:
            df: 原始股票数据

        Returns:
            清洗后的股票数据
        """
        # 复制数据以避免修改原始数据
        cleaned_df = df.copy()

        # 处理缺失值
        required_fields = ["open", "high", "low", "close", "volume"]
        cleaned_df[required_fields] = cleaned_df[required_fields].ffill().bfill()

        # 处理异常值
        numeric_fields = ["open", "high", "low", "close"]
        for field in numeric_fields:
            mean = cleaned_df[field].mean()
            std = cleaned_df[field].std()
            if std > 0:
                # 用均值替换异常值
                cleaned_df.loc[abs(cleaned_df[field] - mean) > DataQualityStandards.OUTLIER_THRESHOLD * std, field] = (
                    mean
                )

        return cleaned_df

    @staticmethod
    def clean_index_data(df: pd.DataFrame) -> pd.DataFrame:
        """清洗指数数据

        Args:
            df: 原始指数数据

        Returns:
            清洗后的指数数据
        """
        # 复制数据以避免修改原始数据
        cleaned_df = df.copy()

        # 处理缺失值
        required_fields = ["open", "high", "low", "close"]
        cleaned_df[required_fields] = cleaned_df[required_fields].ffill().bfill()

        return cleaned_df

    @staticmethod
    def clean_financial_data(df: pd.DataFrame) -> pd.DataFrame:
        """清洗财务数据

        Args:
            df: 原始财务数据

        Returns:
            清洗后的财务数据
        """
        # 复制数据以避免修改原始数据
        cleaned_df = df.copy()

        # 处理缺失值
        required_fields = ["eps", "roe", "net_profit", "revenue"]
        cleaned_df[required_fields] = cleaned_df[required_fields].fillna(0)

        return cleaned_df

    @staticmethod
    def validate_data_quality(df: pd.DataFrame) -> Dict[str, Union[bool, float]]:
        """验证数据质量

        Args:
            df: 数据DataFrame

        Returns:
            数据质量报告
        """
        report = {}

        # 检查缺失值
        missing_values = df.isnull().mean()
        missing_rate = missing_values.max() if isinstance(missing_values, pd.Series) else missing_values
        report["missing_rate"] = missing_rate
        report["passed_missing_check"] = missing_rate <= DataQualityStandards.MISSING_VALUE_TOLERANCE

        # 检查异常值 (仅对数值列)
        numeric_cols = df.select_dtypes(include=["number"]).columns
        outlier_count = 0
        total_count = 0

        for col in numeric_cols:
            if col in ["symbol", "date"]:
                continue

            # 计算Z-score
            mean = df[col].mean()
            std = df[col].std()
            if std > 0:
                z_scores = (df[col] - mean) / std
                col_outliers = (z_scores.abs() > DataQualityStandards.OUTLIER_THRESHOLD).sum()
                outlier_count += col_outliers
                total_count += len(df[col])

        report["outlier_rate"] = outlier_count / total_count if total_count > 0 else 0
        report["passed_outlier_check"] = report["outlier_rate"] <= DataQualityStandards.MISSING_VALUE_TOLERANCE

        # 检查数据完整性
        report["passed_integrity_check"] = not df.empty and len(df.columns) > 0

        # 综合判断
        report["passed"] = (
            report["passed_missing_check"] and report["passed_outlier_check"] and report["passed_integrity_check"]
        )

        return report
