"""标准数据格式定义，字段来源于 StandardFieldsPool"""

import logging

import pandas as pd

from trad_data.standard_fields import StandardFieldsPool

logger = logging.getLogger(__name__)


class StandardDataFormat:
    """标准字段列表、数据标准化和 loader 最小 schema 校验的唯一实现。"""

    # 尚无正式字段映射时，显式保持数据源字段不变。
    DRAGON_TIGER_LIST: dict[str, str] = {}
    ENHANCED_MONEY_FLOW: dict[str, str] = {}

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
        if df is None or not isinstance(df, pd.DataFrame):
            return pd.DataFrame()

        standardized_df = df.copy()
        try:
            if isinstance(field_spec, dict):
                rename_map = {key: value for key, value in field_spec.items() if key in standardized_df.columns}
                if rename_map:
                    standardized_df = standardized_df.rename(columns=rename_map)
            elif isinstance(field_spec, list):
                cols_to_keep = [column for column in field_spec if column in standardized_df.columns]
                if cols_to_keep:
                    standardized_df = standardized_df.loc[:, cols_to_keep]
            else:
                raise TypeError("field_spec must be a dict or a list.")
        except (TypeError, ValueError, KeyError) as error:
            logger.warning("Standardize data failed: %s", error)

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
    def validate_standard_schema(df: pd.DataFrame, kind: str) -> bool:
        """轻量级的 schema 校验器

        Args:
            df: 要校验的 DataFrame
            kind: 数据类型，'stock'/'index'/'financial'

        Returns:
            是否通过校验

        """
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return False

        if "date" in df.columns and not pd.api.types.is_datetime64_any_dtype(df["date"]):
            return False
        if "report_date" in df.columns and not pd.api.types.is_datetime64_any_dtype(df["report_date"]):
            return False

        if "symbol" in df.columns and (
            df["symbol"].dtype != object and not pd.api.types.is_string_dtype(df["symbol"])
        ):
            return False

        try:
            if kind in ("stock", "index") and {"symbol", "date"}.issubset(df.columns):
                if df.duplicated(subset=["symbol", "date"]).any():
                    return False
            if kind == "financial" and {"symbol", "report_date"}.issubset(df.columns):
                if df.duplicated(subset=["symbol", "report_date"]).any():
                    return False
        except (TypeError, ValueError, KeyError, AttributeError):
            return False

        date_col = "date" if "date" in df.columns else "report_date" if "report_date" in df.columns else None
        if date_col is not None:
            try:
                if not df[date_col].is_monotonic_increasing:
                    return False
            except TypeError:
                pass

        return True
