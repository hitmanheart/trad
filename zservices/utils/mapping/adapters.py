"""数据源映射适配器模块：提供向后兼容的数据映射适配器，统一不同数据源的字段映射接口
通过适配器模式，保持与历史代码的兼容性，同时提供统一的映射能力
核心组件：
- UnifiedMapperAdapter: 统一映射适配器
- TushareMapperAdapter: Tushare映射适配器
- AkshareMapperAdapter: AKShare映射适配器
"""

import logging

import pandas as pd

from zservices.utils.mapping.unified_mapper import get_unified_mapper

logger = logging.getLogger(__name__)


class UnifiedMapperAdapter:
    """统一映射适配器"""

    """
    提供统一的数据源字段映射接口，支持多种数据源的字段转换
    作为历史映射接口的统一入口，简化数据映射操作
    """

    def __init__(self):
        """初始化适配器"""
        self._unified_mapper = get_unified_mapper()
        logger.info("统一映射适配器初始化完成")

    # ==================== AKShare映射方法 ====================
    def map_akshare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射AKShare字段
        Args:
            df: AKShare返回的DataFrame
        Returns:
            映射后的DataFrame
        """
        return self._unified_mapper.map_akshare_fields(df)

    def map_akshare_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射AKShare指数字段
        Args:
            df: AKShare指数数据DataFrame
        Returns:
            映射后的DataFrame
        """
        return self._unified_mapper.map_data_fields(df, "akshare")

    # ==================== Tushare映射方法 ====================
    def map_tushare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare字段
        Args:
            df: Tushare返回的DataFrame
        Returns:
            映射后的DataFrame
        """
        return self._unified_mapper.map_tushare_fields(df)

    def map_tushare_minute_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare分钟级数据字段
        Args:
            df: Tushare分钟级数据DataFrame
        Returns:
            映射后的DataFrame
        """
        return self._unified_mapper.map_tushare_minute_fields(df)

    def map_tushare_financial_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare财务数据字段
        Args:
            df: Tushare财务数据DataFrame
        Returns:
            映射后的DataFrame
        """
        return self._unified_mapper.map_tushare_financial_fields(df)

    def map_tushare_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare指数字段
        Args:
            df: Tushare指数数据DataFrame
        Returns:
            映射后的DataFrame
        """
        return self._unified_mapper.map_data_fields(df, "tushare")

    # ==================== BaoStock映射方法 ====================
    def map_baostock_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射BaoStock字段
        Args:
            df: BaoStock返回的DataFrame
        Returns:
            映射后的DataFrame
        """
        return self._unified_mapper.map_baostock_fields(df)

    def map_baostock_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射BaoStock指数字段
        Args:
            df: BaoStock指数数据DataFrame
        Returns:
            映射后的DataFrame
        """
        return self._unified_mapper.map_data_fields(df, "baostock")

    # ==================== 通用映射方法 ====================
    def map_general_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """通用字段映射
        Args:
            df: 原始DataFrame
            source: 数据源名称
        Returns:
            映射后的DataFrame
        """
        return self._unified_mapper.map_data_fields(df, source)

    # ==================== 映射字典属性(向后兼容) ====================
    @property
    def akshare_mapping(self) -> dict[str, str]:
        """AKShare映射字典"""
        return self._unified_mapper.get_mapping_dict("akshare")

    @property
    def tushare_mapping(self) -> dict[str, str]:
        """Tushare映射字典"""
        return self._unified_mapper.get_mapping_dict("tushare")

    @property
    def baostock_mapping(self) -> dict[str, str]:
        """BaoStock映射字典"""
        return self._unified_mapper.get_mapping_dict("baostock")


class TushareMapperAdapter:
    """Tushare映射器适配器"""

    """
    提供与原本TushareMapper兼容的接口，保持向后兼容性
    """

    def __init__(self):
        """初始化适配器"""
        self._unified_mapper = get_unified_mapper()
        logger.info("TushareMapper适配器初始化完成")

    # ==================== 静态映射方法 ====================
    @staticmethod
    def map_price(df: pd.DataFrame) -> pd.DataFrame:
        """映射价格数据
        Args:
            df: Tushare价格数据DataFrame
        Returns:
            映射后的DataFrame
        """
        unified_mapper = get_unified_mapper()
        return unified_mapper.map_tushare_fields(df)

    @staticmethod
    def map_index(df: pd.DataFrame) -> pd.DataFrame:
        """映射指数数据
        Args:
            df: Tushare指数数据DataFrame
        Returns:
            映射后的DataFrame
        """
        unified_mapper = get_unified_mapper()
        return unified_mapper.map_data_fields(df, "tushare")

    @staticmethod
    def map_minute(df: pd.DataFrame) -> pd.DataFrame:
        """映射分钟级数据
        Args:
            df: Tushare分钟级数据DataFrame
        Returns:
            映射后的DataFrame
        """
        unified_mapper = get_unified_mapper()
        return unified_mapper.map_tushare_minute_fields(df)

    @staticmethod
    def map_financial(df: pd.DataFrame) -> pd.DataFrame:
        """映射财务数据
        Args:
            df: Tushare财务数据DataFrame
        Returns:
            映射后的DataFrame
        """
        unified_mapper = get_unified_mapper()
        return unified_mapper.map_tushare_financial_fields(df)

    # ==================== 实例映射方法 ====================
    def map_tushare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare字段(实例方法)

        Args:
            df: Tushare数据DataFrame
        Returns:
            映射后的DataFrame

        """
        return self._unified_mapper.map_tushare_fields(df)

    def map_tushare_minute_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare分钟级字段(实例方法)

        Args:
            df: Tushare分钟级数据DataFrame
        Returns:
            映射后的DataFrame

        """
        return self._unified_mapper.map_tushare_minute_fields(df)

    def map_tushare_financial_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare财务字段(实例方法)

        Args:
            df: Tushare财务数据DataFrame
        Returns:
            映射后的DataFrame

        """
        return self._unified_mapper.map_tushare_financial_fields(df)

    def map_tushare_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare指数字段(实例方法)

        Args:
            df: Tushare指数数据DataFrame
        Returns:
            映射后的DataFrame

        """
        return self._unified_mapper.map_data_fields(df, "tushare")

    # ==================== 兼容性属性 ====================
    @property
    def tushare_mapping(self) -> dict[str, str]:
        """Tushare映射字典"""
        return self._unified_mapper.get_mapping_dict("tushare")


class AkshareMapperAdapter:
    """AKShare映射器适配器"""

    """
    提供与原本AkshareMapper兼容的接口，保持向后兼容性
    """

    def __init__(self):
        """初始化适配器"""
        self._unified_mapper = get_unified_mapper()
        logger.info("AkshareMapper适配器初始化完成")

    # ==================== 静态映射方法 ====================
    @staticmethod
    def map_stock(df: pd.DataFrame) -> pd.DataFrame:
        """映射股票数据
        Args:
            df: AKShare股票数据DataFrame
        Returns:
            映射后的DataFrame
        """
        unified_mapper = get_unified_mapper()
        return unified_mapper.map_akshare_fields(df)

    @staticmethod
    def map_index(df: pd.DataFrame) -> pd.DataFrame:
        """映射指数数据
        Args:
            df: AKShare指数数据DataFrame
        Returns:
            映射后的DataFrame
        """
        unified_mapper = get_unified_mapper()
        return unified_mapper.map_data_fields(df, "akshare")

    # ==================== 实例映射方法 ====================
    def map_akshare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射AKShare字段(实例方法)

        Args:
            df: AKShare数据DataFrame
        Returns:
            映射后的DataFrame

        """
        return self._unified_mapper.map_akshare_fields(df)

    def map_akshare_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射AKShare指数字段(实例方法)

        Args:
            df: AKShare指数数据DataFrame
        Returns:
            映射后的DataFrame

        """
        return self._unified_mapper.map_data_fields(df, "akshare")

    # ==================== 兼容性属性 ====================
    @property
    def akshare_mapping(self) -> dict[str, str]:
        """AKShare映射字典"""
        return self._unified_mapper.get_mapping_dict("akshare")


# 导出接口
__all__ = ["AkshareMapperAdapter", "TushareMapperAdapter", "UnifiedMapperAdapter"]
