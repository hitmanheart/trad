"""映射适配器模块

提供向后兼容的接口, 确保现有代码可以无缝迁移到新的统一映射架构
"""

import logging
from datetime import datetime, time
from typing import Any

import pandas as pd

from .unified_mapper import get_unified_mapper

logger = logging.getLogger(__name__)


class DataSourceMapperAdapter:
    """数据映射器适配器

    提供与原有DataSourceMapper兼容的接口
    """

    def __init__(self):
        """初始化适配器"""
        self._unified_mapper = get_unified_mapper()
        logger.info("DataSourceMapper适配器初始化完成")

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
            source: 数据名称

        Returns:
            映射后的DataFrame

        """
        return self._unified_mapper.map_data_fields(df, source)

    # ==================== 映射字典属性（向后兼容）====================

    @property
    def akshare_mapping(self) -> dict[str, str]:
        """AKShare映射字典"""
        return self._unified_mapper.get_data_source_mapping("akshare")

    @property
    def tushare_mapping(self) -> dict[str, str]:
        """Tushare映射字典"""
        return self._unified_mapper.get_data_source_mapping("tushare")

    @property
    def baostock_mapping(self) -> dict[str, str]:
        """BaoStock映射字典"""
        return self._unified_mapper.get_data_source_mapping("baostock")


class TushareMapperAdapter:
    """Tushare映射器适配器

    提供与原有TushareMapper兼容的接口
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

    # ==================== 映射字典属性（向后兼容）====================

    @property
    def price_mapping(self) -> dict[str, str]:
        """价格数据映射字典"""
        return self._unified_mapper.get_data_source_mapping("tushare")

    @property
    def minute_mapping(self) -> dict[str, str]:
        """分钟级数据映射字典"""
        base_mapping = self._unified_mapper.get_data_source_mapping("tushare")
        special_config = self._unified_mapper.config_manager.get_config("tushare_special")
        minute_extra = special_config.get("minute_extra", {})
        return {**base_mapping, **minute_extra}

    @property
    def financial_mapping(self) -> dict[str, str]:
        """财务数据映射字典"""
        special_config = self._unified_mapper.config_manager.get_config("tushare_special")
        return special_config.get("financial", {})


class MarketStateMapperAdapter:
    """市场状态映射器适配器

    提供与原有MarketStateMapper兼容的接口
    """

    def __init__(self):
        """初始化适配器"""
        self._unified_mapper = get_unified_mapper()
        logger.info("MarketStateMapper适配器初始化完成")

    def map_state(self, raw_state: str | int | dict[str, Any], market: str = "A股") -> str:
        """映射市场状态

        Args:
            raw_state: 原始市场状态
            market: 市场类型

        Returns:
            标准化的市场状态

        """
        return self._unified_mapper.map_market_state(raw_state, market)

    def get_trading_session(self, current_time: datetime | time | str, market: str = "A股") -> str:
        """获取交易时段

        Args:
            current_time: 当前时间
            market: 市场类型

        Returns:
            交易时段

        """
        return self._unified_mapper.map_trading_session(current_time, market)

    def is_trading_time(self, current_time: datetime | time | str, market: str = "A股") -> bool:
        """判断是否为交易时间

        Args:
            current_time: 当前时间
            market: 市场类型

        Returns:
            是否为交易时间

        """
        return self._unified_mapper.is_trading_time(current_time, market)

    def validate_state(self, state: str, market: str = "A股") -> bool:
        """验证市场状态

        Args:
            state: 市场状态
            market: 市场类型

        Returns:
            状态是否有效

        """
        return self._unified_mapper.validate_market_state(state, market)


class EnvThresholdMapperAdapter:
    """环境阈值映射器适配器

    提供与原有env_threshold_mapper兼容的接口
    """

    def __init__(self):
        """初始化适配器"""
        self._unified_mapper = get_unified_mapper()
        logger.info("EnvThresholdMapper适配器初始化完成")

    def map_environment_to_threshold(
        self,
        env_indicators: dict[str, float],
        strategy: str = "default",
    ) -> dict[str, float]:
        """将环境指标映射到策略阈值

        Args:
            env_indicators: 环境指标字典
            strategy: 策略名称

        Returns:
            映射后的阈值字典

        """
        return self._unified_mapper.map_environment_to_threshold(env_indicators, strategy)

    def fit_scaler(
        self,
        data: dict[str, list[float]],
        threshold_name: str,
        indicator: str,
        scaler_type: str = "standard",
    ) -> None:
        """拟合缩放器

        Args:
            data: 历史数据
            threshold_name: 阈值名称
            indicator: 指标名称
            scaler_type: 缩放器类型

        """
        self._unified_mapper.fit_threshold_scaler(data, threshold_name, indicator, scaler_type)

    def validate_thresholds(self, thresholds: dict[str, float], strategy: str) -> dict[str, Any]:
        """验证阈值

        Args:
            thresholds: 阈值字典
            strategy: 策略名称

        Returns:
            验证结果

        """
        return self._unified_mapper.validate_thresholds(thresholds, strategy)


# ==================== 全局适配器实例 ====================

# 创建全局适配器实例, 确保向后兼容
_data_source_mapper_instance = None
_tushare_mapper_instance = None
_market_state_mapper_instance = None
_env_threshold_mapper_instance = None


def get_data_source_mapper() -> DataSourceMapperAdapter:
    """获取数据映射器适配器实例"""
    global _data_source_mapper_instance
    if _data_source_mapper_instance is None:
        _data_source_mapper_instance = DataSourceMapperAdapter()
    return _data_source_mapper_instance


def get_tushare_mapper() -> TushareMapperAdapter:
    """获取Tushare映射器适配器实例"""
    global _tushare_mapper_instance
    if _tushare_mapper_instance is None:
        _tushare_mapper_instance = TushareMapperAdapter()
    return _tushare_mapper_instance


def get_market_state_mapper() -> MarketStateMapperAdapter:
    """获取市场状态映射器适配器实例"""
    global _market_state_mapper_instance
    if _market_state_mapper_instance is None:
        _market_state_mapper_instance = MarketStateMapperAdapter()
    return _market_state_mapper_instance


def get_env_threshold_mapper() -> EnvThresholdMapperAdapter:
    """获取环境阈值映射器适配器实例"""
    global _env_threshold_mapper_instance
    if _env_threshold_mapper_instance is None:
        _env_threshold_mapper_instance = EnvThresholdMapperAdapter()
    return _env_threshold_mapper_instance


# ==================== 向后兼容的类别名 ====================

# 为了完全向后兼容, 提供原有类名的别名
DataSourceMapper = DataSourceMapperAdapter
TushareMapper = TushareMapperAdapter
MarketStateMapper = MarketStateMapperAdapter
EnvThresholdMapper = EnvThresholdMapperAdapter
