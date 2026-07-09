# 标准数据接口定义（最小可用实现，修复原文件缩进与语法错误）
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import TypedDict

import pandas as pd

logger = logging.getLogger(__name__)


class ShareCapitalStatistics(TypedDict):
    total_records: int
    total_checks: int
    passed_checks: int
    issues_count: int
    warnings_count: int


class ShareCapitalValidationResult(TypedDict):
    is_valid: bool
    quality_score: float
    issues: list[str]
    warnings: list[str]
    statistics: ShareCapitalStatistics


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
    DRAGON_TIGER_LIST: dict[str, str] | list[str] = {}
    ENHANCED_MONEY_FLOW: dict[str, str] | list[str] = {}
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
        except (TypeError, ValueError, KeyError) as e:
            logger.warning("Standardize data failed: %s", e)

        for date_col in ("date", "report_date"):
            if date_col in standardized_df.columns:
                try:
                    if not pd.api.types.is_datetime64_any_dtype(standardized_df[date_col]):
                        standardized_df[date_col] = pd.to_datetime(
                            standardized_df[date_col],
                            errors="coerce",
                        )
                except (TypeError, ValueError, AttributeError) as e:
                    logger.warning("Failed to convert %s to datetime: %s", date_col, e)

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
        if "report_date" in df.columns and not pd.api.types.is_datetime64_any_dtype(
            df["report_date"],
        ):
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

        date_col = (
            "date"
            if "date" in df.columns
            else ("report_date" if "report_date" in df.columns else None)
        )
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

    # 股本数据质量标准
    SHARE_CAPITAL_MISSING_TOLERANCE: float = 0.10  # 股本数据允许10%缺失
    MIN_SHARE_VALUE: float = 1000000  # 最小股本数量（100万股）
    MAX_SHARE_VALUE: float = 100000000000  # 最大股本数量（1000亿股）
    MIN_MARKET_VALUE: float = 100000000  # 最小市值（1亿元）
    MAX_MARKET_VALUE: float = 10000000000000  # 最大市值（10万亿元）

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
            except (TypeError, ValueError, AttributeError):
                return False

        return True

    @staticmethod
    def validate_share_capital_data(df: pd.DataFrame) -> ShareCapitalValidationResult:
        """验证股本数据质量
        Args:
            df: 股本数据DataFrame
        Returns:
            dict: 包含验证结果和详细信息的字典
        """
        issues: list[str] = []
        warnings: list[str] = []
        result: ShareCapitalValidationResult = {
            "is_valid": True,
            "quality_score": 0.0,
            "issues": issues,
            "warnings": warnings,
            "statistics": {
                "total_records": 0,
                "total_checks": 0,
                "passed_checks": 0,
                "issues_count": 0,
                "warnings_count": 0,
            },
        }

        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            result["is_valid"] = False
            issues.append("数据为空或格式错误")
            return result

        total_checks = 0
        passed_checks = 0

        # 1. 检查必要字段
        required_fields = ["symbol", "date"]
        for field in required_fields:
            total_checks += 1
            if field in df.columns and not df[field].isna().all():
                passed_checks += 1
            else:
                issues.append(f"缺少必要字段: {field}")

        # 2. 检查股本字段存在性和合理性
        share_fields = ["total_shares", "float_shares"]
        share_fields_present = [f for f in share_fields if f in df.columns]

        if share_fields_present:
            total_checks += 1
            passed_checks += 1

            # 检查股本数值合理性
            for field in share_fields_present:
                if field in df.columns:
                    series = df[field].dropna()
                    if len(series) > 0:
                        # 检查数值范围
                        min_val = series.min()
                        max_val = series.max()

                        if min_val < DataQualityStandards.MIN_SHARE_VALUE:
                            warnings.append(f"{field}存在异常小值: {min_val}")

                        if max_val > DataQualityStandards.MAX_SHARE_VALUE:
                            warnings.append(f"{field}存在异常大值: {max_val}")

                        # 检查缺失率
                        missing_ratio = float(int(df[field].isna().sum())) / float(len(df))
                        if missing_ratio > DataQualityStandards.SHARE_CAPITAL_MISSING_TOLERANCE:
                            warnings.append(f"{field}缺失率过高: {missing_ratio:.1%}")
        else:
            warnings.append("未找到股本相关字段")

        # 3. 检查市值字段
        market_value_fields = ["total_market_value", "float_market_value"]
        mv_fields_present = [f for f in market_value_fields if f in df.columns]

        if mv_fields_present:
            total_checks += 1
            passed_checks += 1

            for field in mv_fields_present:
                series = df[field].dropna()
                if len(series) > 0:
                    min_val = series.min()
                    max_val = series.max()

                    if min_val < DataQualityStandards.MIN_MARKET_VALUE:
                        warnings.append(f"{field}存在异常小值: {min_val}")

                    if max_val > DataQualityStandards.MAX_MARKET_VALUE:
                        warnings.append(f"{field}存在异常大值: {max_val}")

        # 4. 检查数据逻辑一致性
        if "total_shares" in df.columns and "float_shares" in df.columns:
            total_checks += 1
            # 流通股本应该小于等于总股本
            valid_ratio = float(
                int((df["float_shares"] <= df["total_shares"]).sum())
            ) / float(len(df))
            if valid_ratio > 0.95:  # 95%以上的数据应该满足逻辑
                passed_checks += 1
            else:
                issues.append(f"流通股本大于总股本的比例过高: {1 - valid_ratio:.1%}")

        if "total_market_value" in df.columns and "float_market_value" in df.columns:
            total_checks += 1
            # 流通市值应该小于等于总市值
            mv_valid_ratio = float(
                int((df["float_market_value"] <= df["total_market_value"]).sum())
            ) / float(len(df))
            if mv_valid_ratio > 0.95:
                passed_checks += 1
            else:
                issues.append(f"流通市值大于总市值的比例过高: {1 - mv_valid_ratio:.1%}")

        # 5. 检查日期格式
        if "date" in df.columns:
            total_checks += 1
            try:
                date_series = df["date"].dropna()
                if len(date_series) > 0:
                    pd.to_datetime(date_series.iloc[0])
                else:
                    raise TypeError("date column is empty")
                passed_checks += 1
            except (ValueError, IndexError, TypeError):
                issues.append("日期格式错误")

        # 计算质量评分
        result["quality_score"] = passed_checks / total_checks if total_checks > 0 else 0.0

        # 如果有严重问题，标记为无效
        if len(issues) > 0:
            result["is_valid"] = False

        # 统计信息
        result["statistics"] = {
            "total_records": len(df),
            "total_checks": total_checks,
            "passed_checks": passed_checks,
            "issues_count": len(issues),
            "warnings_count": len(warnings),
        }

        return result
