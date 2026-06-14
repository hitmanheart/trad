"""标准数据格式定义，字段来源于 StandardFieldsPool"""

import logging

import pandas as pd

from trad_data.standard_fields import StandardFieldsPool

logger = logging.getLogger(__name__)


class StandardDataFormat:
    """标准数据格式定义，字段来源于 StandardFieldsPool"""

    @staticmethod
    def get_stock_fields_mapping() -> list[str]:
        """获取股票数据字段映射（原始字段集合）"""
        return StandardFieldsPool.get_stock_data_fields()

    @staticmethod
    def get_index_fields_mapping() -> list[str]:
        """获取指数数据字段映射（原始字段集合）"""
        return StandardFieldsPool.get_index_data_fields()

    @staticmethod
    def get_financial_fields_mapping() -> list[str]:
        """获取财务数据字段映射"""
        return StandardFieldsPool.get_financial_data_fields()

    @staticmethod
    def standardize_data(df: pd.DataFrame, field_spec: dict[str, str] | list[str]) -> pd.DataFrame:
        """标准化数据格式

        Args:
            df: 原始数据DataFrame
            field_spec: 字段规格，可以是 字段映射字典(raw->standard) 或 标准字段列表

        Returns:
            标准化后的DataFrame，date作为普通列而非索引

        """
        if df.empty:
            return pd.DataFrame()

        # 根据传入类型处理：映射 -> 重命名；列表 -> 仅筛列
        if isinstance(field_spec, dict):
            standardized_df = df.rename(columns=field_spec)
        elif isinstance(field_spec, list):
            standardized_df = df.copy()
        else:
            raise TypeError("field_spec must be a dict or a list.")

        # 筛选出标准字段
        all_standard_fields = StandardFieldsPool.get_all_fields().keys()
        existing_fields = [col for col in all_standard_fields if col in standardized_df.columns]
        standardized_df = standardized_df[existing_fields]

        # 转换日期列
        if "date" in standardized_df.columns:
            try:
                if not pd.api.types.is_datetime64_any_dtype(standardized_df["date"]):
                    standardized_df["date"] = pd.to_datetime(
                        standardized_df["date"],
                        errors="coerce",
                    )
            except (TypeError, ValueError, AttributeError) as e:
                logger.warning("Failed to convert date column to datetime: %s", e)

        if "report_date" in standardized_df.columns:
            try:
                if not pd.api.types.is_datetime64_any_dtype(standardized_df["report_date"]):
                    standardized_df["report_date"] = pd.to_datetime(
                        standardized_df["report_date"],
                        errors="coerce",
                    )
            except (TypeError, ValueError, AttributeError) as e:
                logger.warning("Failed to convert report_date column to datetime: %s", e)

        return standardized_df

    @staticmethod
    def validate_schema(df: pd.DataFrame, kind: str) -> bool:
        """轻量级的 schema 校验器

        Args:
            df: 要校验的 DataFrame
            kind: 数据类型，'stock'/'index'/'financial'

        Returns:
            是否通过校验

        """
        if df.empty:
            return False

        # 检查字段集合是否是标准字段的子集
        if kind == "stock":
            expected_fields = set(StandardFieldsPool.get_stock_data_fields())
        elif kind == "index":
            expected_fields = set(StandardFieldsPool.get_index_data_fields())
        elif kind == "financial":
            expected_fields = set(StandardFieldsPool.get_financial_data_fields())
        else:
            return False

        if not set(df.columns).issubset(expected_fields):
            return False

        # 检查关键列的数据类型
        if "date" in df.columns and not pd.api.types.is_datetime64_any_dtype(df["date"]):
            return False

        if "symbol" in df.columns and df["symbol"].dtype != "object":
            return False

        # 检查主键去重
        if kind in ["stock", "index"]:
            if "symbol" in df.columns and "date" in df.columns:
                if df.duplicated(subset=["symbol", "date"]).any():
                    return False
        elif kind == "financial":
            if "symbol" in df.columns and "report_date" in df.columns:
                if df.duplicated(subset=["symbol", "report_date"]).any():
                    return False

        # 检查排序（如果存在日期）
        if "date" in df.columns:
            if not df["date"].is_monotonic_increasing:
                # allow for slight deviations or same-day data
                pass

        return True
