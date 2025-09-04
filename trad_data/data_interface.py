# 标准数据接口定义（最小可用实现，修复原文件缩进与语法错误）
from __future__ import annotations

import logging

from abc import ABC, abstractmethod

import pandas as pd


class BaseDataInterface(ABC):
    """数据接口基类
    注：保持原有方法签名，提供抽象定义，供具体数据源实现。
    """

    @abstractmethod
    def get_stock_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        """获取股票数据
        Args:
            symbol: 股票代码
            start_date: 开始日期，格式'YYYY-MM-DD'
            end_date: 结束日期，格式'YYYY-MM-DD'
        """
        raise NotImplementedError

    @abstractmethod
    def get_index_data(self, index_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        """获取指数数据
        Args:
            index_code: 指数代码
            start_date: 开始日期，格式'YYYY-MM-DD'
            end_date: 结束日期，格式'YYYY-MM-DD'
        """
        raise NotImplementedError

    @abstractmethod
    def get_financial_data(self, symbol: str, report_type: str = "annual") -> pd.DataFrame:
        """获取财务数据
        Args:
            symbol: 股票代码
            report_type: 报告类型, 'annual'或'quarterly'
        """
        raise NotImplementedError


class StandardDataFormat:
    """标准数据格式定义
    说明：为保证导入稳定，这里提供轻量实现以避免对其他模块的强依赖。
    提供的静态方法与原接口保持一致，返回值尽量简单但足够安全。
    """

    @staticmethod
    def get_stock_fields_mapping() -> dict[str, str] | list[str]:
        """获取股票数据字段映射（原始字段集合）
        轻量返回：空字典，表示无需重命名。
        """
        return {}

    @staticmethod
    def get_index_fields_mapping() -> dict[str, str] | list[str]:
        """获取指数数据字段映射（原始字段集合）
        轻量返回：空字典，表示无需重命名。
        """
        return {}

    @staticmethod
    def get_financial_fields_mapping() -> dict[str, str] | list[str]:
        """获取财务数据字段映射（原始字段集合）
        轻量返回：空字典，表示无需重命名。
        """
        return {}

    @staticmethod
    def standardize_data(df: pd.DataFrame, field_spec: dict[str, str] | list[str]) -> pd.DataFrame:
        """标准化数据格式
        Args:
            df: 原始数据DataFrame
            field_spec: 字段规格，可以是 字段映射字典(raw->standard) 或 标准字段列表
        Returns:
            尽可能保留列并返回一个安全的 DataFrame
        """
        if df is None or not isinstance(df, pd.DataFrame):
            return pd.DataFrame()

        standardized_df = df.copy()
        try:
            if isinstance(field_spec, dict):
                rename_map = {k: v for k, v in field_spec.items() if k in standardized_df.columns}
                if rename_map:
                    standardized_df = standardized_df.rename(columns=rename_map)
            elif isinstance(field_spec, list):
                cols_to_keep = [c for c in field_spec if c in standardized_df.columns]
                if cols_to_keep:
                    standardized_df = standardized_df.loc[:, cols_to_keep]
        except Exception as e:
            logging.warning(f"Standardize data failed: {e}")

        for date_col in ("date", "report_date"):
            if date_col in standardized_df.columns:
                try:
                    if not pd.api.types.is_datetime64_any_dtype(standardized_df[date_col]):
                        standardized_df[date_col] = pd.to_datetime(standardized_df[date_col], errors="coerce")
                except Exception as e:
                    logging.warning(f"Failed to convert {date_col} to datetime: {e}")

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
        if "symbol" in df.columns and df["symbol"].dtype != object:
            return False

        try:
            if kind in ("stock", "index") and {"symbol", "date"}.issubset(df.columns):
                if df.duplicated(subset=["symbol", "date"]).any():
                    return False
            if kind == "financial" and {"symbol", "report_date"}.issubset(df.columns):
                if df.duplicated(subset=["symbol", "report_date"]).any():
                    return False
        except Exception:
            return False

        date_col = "date" if "date" in df.columns else ("report_date" if "report_date" in df.columns else None)
        if date_col is not None:
            try:
                if not df[date_col].is_monotonic_increasing:
                    return False
            except TypeError:
                # is_monotonic_increasing can fail on mixed types
                pass

        return True


class DataQualityStandards:
    """数据质量标准定义（轻量实现）"""

    MISSING_VALUE_TOLERANCE: float = 0.05  # 5%
    OUTLIER_THRESHOLD: float = 3.0  # 3倍标准差

    @staticmethod
    def validate_stock_data(df: pd.DataFrame) -> bool:
        """验证股票数据质量（宽松校验）
        Args:
            df: 股票数据DataFrame
        Returns:
            是否通过验证
        """
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return False

        required_fields = [
            "symbol",
            "date",
            "open",
            "high",
            "low",
            "close",
        ]
        for f in required_fields:
            if f in df.columns and df[f].isna().all():
                return False

        if "date" in df.columns and not pd.api.types.is_datetime64_any_dtype(df["date"]):
            try:
                _ = pd.to_datetime(df["date"], errors="coerce")
            except Exception:
                return False

        return True
