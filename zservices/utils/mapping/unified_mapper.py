"""统一映射管理器模块
作为所有映射功能的统一入口，提供一致的接口和配置管理。整合数据字段映射、市场状态映射、阈值映射等功能

核心组件：
- UnifiedMapper: 统一映射管理器
- MarketEnv: 市场环境枚举
- UnifiedMarketState: 统一市场状态枚举
"""

import logging
from datetime import datetime, time
from enum import Enum
from typing import Any

import pandas as pd

from .data_field_mapper import DataFieldMapper
from .mapping_config_manager import MappingConfigManager
from .market_state_mapper import MarketStateMapper
from .threshold_mapper import ThresholdMapper

logger = logging.getLogger(__name__)


class MarketEnv(Enum):
    """市场环境枚举"""

    # 原有枚举：来自strategies/market_env_judge.py)
    TREND_UP = "trend_up"
    TREND_DOWN = "trend_down"
    VOLATILE = "volatile"
    RANGE_BOUND = "range_bound"
    NEUTRAL = "neutral"

    # 扩展枚举：用于测试和兼容)
    BULL_MARKET = "bull_market"
    BEAR_MARKET = "bear_market"
    SHOCK_MARKET = "shock_market"
    REBOUND_MARKET = "rebound_market"
    NORMAL_MARKET = "normal_market"


class UnifiedMarketState(Enum):
    """统一市场状态枚举"""

    TRENDING_UP = "trending_up"
    TRENDING_DOWN = "trending_down"
    CHOPPY = "choppy"
    VOLATILE = "volatile"
    STABLE = "stable"


class UnifiedMapper:
    """统一映射管理器"""

    def __init__(self, config_manager: MappingConfigManager | None = None):
        """初始化统一映射管理器
        Args:
            config_manager: 配置管理器实例，如果为None则创建新实例
        """
        self.config_manager = config_manager or MappingConfigManager()
        # 初始化各个映射器
        self.data_field_mapper = DataFieldMapper(self.config_manager)
        self.market_state_mapper = MarketStateMapper(self.config_manager)
        self.threshold_mapper = ThresholdMapper(self.config_manager)
        logger.info("统一映射管理器初始化完成")

    # ==================== 数据字段映射接口 ====================
    def map_data_fields(
        self,
        df: pd.DataFrame,
        source: str,
        mapping_type: str = "default",
    ) -> pd.DataFrame:
        """映射数据字段

        Args:
            df: 原始数据DataFrame
            source: 数据源名称
            mapping_type: 映射类型

        Returns:
            映射后的DataFrame

        """
        return self.data_field_mapper.map_fields(df, source, mapping_type)

    def batch_map_data_fields(
        self,
        data_input: list[tuple[pd.DataFrame, str]] | dict[str, pd.DataFrame],
        source: str | None = None,
        mapping_type: str = "default",
    ) -> list[pd.DataFrame] | dict[str, pd.DataFrame]:
        """批量映射数据字段

        Args:
            data_input: 数据输入，可以是元组列表或字典
            source: 数据源名称（当data_input为字典时使用）
            mapping_type: 映射类型

        Returns:
            映射后的DataFrame列表或字典

        """
        if isinstance(data_input, dict):
            # 处理字典输入
            if source is None:
                raise ValueError("当data_input为字典时，必须指定source参数")
            mapped_dict: dict[str, pd.DataFrame] = {}
            for key, df in data_input.items():
                mapped_df = self.map_data_fields(df, source, mapping_type)
                mapped_dict[key] = mapped_df
            return mapped_dict

        # 处理元组列表输入
        mapped_list: list[pd.DataFrame] = []
        for df, df_source in data_input:
            mapped_df = self.map_data_fields(df, df_source, mapping_type)
            mapped_list.append(mapped_df)
        return mapped_list

    def map_akshare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射AKShare字段(向后兼容)"""
        return self.data_field_mapper.map_akshare_fields(df)

    def map_tushare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare字段(向后兼容)"""
        return self.data_field_mapper.map_tushare_fields(df)

    def map_baostock_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射BaoStock字段(向后兼容)"""
        return self.data_field_mapper.map_baostock_fields(df)

    def map_tushare_minute_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare分钟级数据字段(向后兼容)"""
        return self.data_field_mapper.map_tushare_minute_fields(df)

    def map_tushare_financial_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare财务数据字段(向后兼容)"""
        return self.data_field_mapper.map_tushare_financial_fields(df)

    def map_general_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """通用字段映射(向后兼容)

        Args:
            df: 原始DataFrame
            source: 数据源名称

        Returns:
            映射后的DataFrame

        """
        return self.map_data_fields(df, source)

    # ==================== 市场状态映射接口 =====================
    def map_market_state(self, raw_state: str | int | dict[str, Any], market: str = "A股") -> str:
        """映射市场状态
        Args:
            raw_state: 原始市场状态
            market: 市场类型

        Returns:
            标准化的市场状态

        """
        return self.market_state_mapper.map_market_state(raw_state, market)

    def map_trading_session(self, current_time: datetime | time | str, market: str = "A股") -> str:
        """映射交易时段

        Args:
            current_time: 当前时间
            market: 市场类型

        Returns:
            交易时段

        """
        return self.market_state_mapper.map_trading_session(current_time, market)

    def is_trading_time(self, current_time: datetime | time | str, market: str = "A股") -> bool:
        """判断是否为交易时间
        Args:
            current_time: 当前时间
            market: 市场类型

        Returns:
            是否为交易时间

        """
        return self.market_state_mapper.is_trading_time(current_time, market)

    # ==================== 阈值映射接口 =====================
    def map_environment_to_threshold(
        self,
        env_indicators: dict[str, float],
        strategy: str = "default",
    ) -> dict[str, float]:
        """映射环境指标到策略阈值
        Args:
            env_indicators: 环境指标
            strategy: 策略名称

        Returns:
            映射后的阈值

        """
        return self.threshold_mapper.map_environment_to_threshold(env_indicators, strategy)

    def batch_map_thresholds(
        self,
        environments: list[dict[str, float]],
        strategy: str = "default",
    ) -> list[dict[str, float]]:
        """批量映射阈值
        Args:
            environments: 环境指标列表
            strategy: 策略名称

        Returns:
            阈值映射结果列表

        """
        return self.threshold_mapper.batch_map_thresholds(environments, strategy)

    # ==================== 配置管理接口 ====================
    def get_data_source_mapping(self, source: str) -> dict[str, str]:
        """获取数据源映射配置
        Args:
            source: 数据源名称

        Returns:
            映射配置字典

        """
        return self.config_manager.get_data_source_mapping(source)

    def get_supported_data_sources(self) -> list[str]:
        """获取支持的数据源列表

        Returns:
            数据源名称列表

        """
        return self.config_manager.get_supported_sources()

    def get_supported_threshold_strategies(self) -> list[str]:
        """获取支持的阈值映射策略
        Returns:
            策略名称列表
        """
        return self.threshold_mapper.get_supported_strategies()

    # ==================== 验证接口 ====================
    def validate_data_mapping(self, df: pd.DataFrame, source: str) -> dict[str, Any]:
        """验证数据映射结果

        Args:
            df: 原始DataFrame
            source: 数据源名称

        Returns:
            验证结果字典

        """
        return self.data_field_mapper.validate_mapping(df, source)

    def validate_environment_indicators(self, env_indicators: dict[str, float]) -> dict[str, Any]:
        """验证环境指标

        Args:
            env_indicators: 环境指标字典

        Returns:
            验证结果字典

        """
        return self.threshold_mapper.validate_environment_indicators(env_indicators)

    # ==================== 统计信息接口 ====================
    def get_mapping_stats(self) -> dict[str, Any]:
        """获取映射统计信息

        Returns:
            统计信息字典

        """
        return {
            "data_field_stats": self.data_field_mapper.get_mapping_stats(),
            "supported_data_sources": len(self.get_supported_data_sources()),
            "supported_threshold_strategies": len(self.get_supported_threshold_strategies()),
            "config_loaded": len(self.config_manager.get_config_names()),
        }

    # ==================== 市场环境转换接口 ====================
    def marketenv_to_unified(self, market_env: MarketEnv) -> UnifiedMarketState:
        """将市场环境转换为统一状态
        Args:
            market_env: 市场环境枚举

        Returns:
            统一市场状态

        """
        mapping = {
            MarketEnv.TREND_UP: UnifiedMarketState.TRENDING_UP,
            MarketEnv.TREND_DOWN: UnifiedMarketState.TRENDING_DOWN,
            MarketEnv.VOLATILE: UnifiedMarketState.VOLATILE,
            MarketEnv.RANGE_BOUND: UnifiedMarketState.CHOPPY,
            MarketEnv.NEUTRAL: UnifiedMarketState.STABLE,
            MarketEnv.BULL_MARKET: UnifiedMarketState.TRENDING_UP,
            MarketEnv.BEAR_MARKET: UnifiedMarketState.TRENDING_DOWN,
            MarketEnv.SHOCK_MARKET: UnifiedMarketState.VOLATILE,
            MarketEnv.REBOUND_MARKET: UnifiedMarketState.TRENDING_UP,
            MarketEnv.NORMAL_MARKET: UnifiedMarketState.STABLE,
        }
        return mapping.get(market_env, UnifiedMarketState.STABLE)

    def unified_to_marketenv(self, unified_state: UnifiedMarketState) -> MarketEnv:
        """将统一状态转换为市场环境

        Args:
            unified_state: 统一市场状态
        Returns:
            市场环境枚举

        """
        mapping = {
            UnifiedMarketState.TRENDING_UP: MarketEnv.TREND_UP,
            UnifiedMarketState.TRENDING_DOWN: MarketEnv.TREND_DOWN,
            UnifiedMarketState.VOLATILE: MarketEnv.VOLATILE,
            UnifiedMarketState.CHOPPY: MarketEnv.RANGE_BOUND,
            UnifiedMarketState.STABLE: MarketEnv.NEUTRAL,
        }
        return mapping.get(unified_state, MarketEnv.NEUTRAL)

    # ==================== 高级映射功能 ====================
    def comprehensive_mapping(
        self,
        df: pd.DataFrame,
        source: str,
        market: str = "A股",
        strategy: str = "default",
    ) -> dict[str, Any]:
        """综合映射功能

        Args:
            df: 原始数据DataFrame
            source: 数据源名称
            market: 市场类型
            strategy: 策略名称

        Returns:
            综合映射结果

        """
        # 数据字段映射
        mapped_df = self.map_data_fields(df, source)

        # 提取环境指标
        env_indicators = self._extract_environment_indicators(mapped_df)

        # 映射阈值
        thresholds = self.map_environment_to_threshold(env_indicators, strategy)

        # 判断市场状态
        market_state = self._analyze_market_state(mapped_df, market)

        return {
            "mapped_data": mapped_df,
            "environment_indicators": env_indicators,
            "thresholds": thresholds,
            "market_state": market_state,
            "mapping_stats": self.get_mapping_stats(),
        }

    def _extract_environment_indicators(self, df: pd.DataFrame) -> dict[str, float]:
        """从数据中提取环境指标

        Args:
            df: 映射后的DataFrame

        Returns:
            环境指标字典

        """
        indicators: dict[str, float] = {}

        # 计算波动率（如果有价格数据）
        if "close" in df.columns:
            returns = df["close"].pct_change().dropna()
            if len(returns) > 0:
                indicators["volatility"] = float(returns.std())

        # 计算趋势强度
        if "close" in df.columns and len(df) > 1:
            price_change = (df["close"].iloc[-1] - df["close"].iloc[0]) / df["close"].iloc[0]
            indicators["trend_strength"] = float(abs(price_change))

        # 计算成交量比
        if "volume" in df.columns:
            avg_volume = df["volume"].mean()
            if avg_volume > 0:
                current_volume = df["volume"].iloc[-1] if len(df) > 0 else avg_volume
                indicators["volume_ratio"] = float(current_volume / avg_volume)

        # 计算动量
        if "close" in df.columns and len(df) > 5:
            momentum = (df["close"].iloc[-1] - df["close"].iloc[-5]) / df["close"].iloc[-5]
            indicators["momentum"] = float(momentum)

        return indicators

    def _analyze_market_state(self, df: pd.DataFrame, market: str) -> str:
        """分析市场状态
        Args:
            df: 数据DataFrame
            market: 市场类型

        Returns:
            市场状态字符串

        """
        # 基于环境指标判断市场状态
        extracted_indicators = self._extract_environment_indicators(df)

        volatility = extracted_indicators.get("volatility", 0.02)
        trend_strength = extracted_indicators.get("trend_strength", 0.0)

        if volatility > 0.05:
            return "高波动"
        if trend_strength > 0.1:
            return "强趋势"
        if trend_strength < -0.1:
            return "下跌趋势"
        return "震荡"

    # ==================== 工具方法 ====================
    def get_mapper_info(self) -> dict[str, Any]:
        """获取映射器信息
        Returns:
            映射器信息字典
        """
        return {
            "data_field_mapper": type(self.data_field_mapper).__name__,
            "market_state_mapper": type(self.market_state_mapper).__name__,
            "threshold_mapper": type(self.threshold_mapper).__name__,
            "config_manager": type(self.config_manager).__name__,
            "supported_sources": self.get_supported_data_sources(),
            "supported_strategies": self.get_supported_threshold_strategies(),
        }

    def reload_config(self) -> None:
        """重新加载配置"""
        self.config_manager.reload_configs()
        logger.info("统一映射管理器配置已重新加载")


# ==================== 全局实例管理 ====================
_unified_mapper_instance = None


def get_unified_mapper() -> UnifiedMapper:
    """获取统一映射管理器的全局实例

    Returns:
        UnifiedMapper实例

    """
    global _unified_mapper_instance
    if _unified_mapper_instance is None:
        _unified_mapper_instance = UnifiedMapper()
    return _unified_mapper_instance


def reset_unified_mapper() -> None:
    """重置统一映射管理器的全局实例"""
    global _unified_mapper_instance
    _unified_mapper_instance = None


# ==================== 工厂函数 ====================
def create_unified_mapper(config_manager: MappingConfigManager | None = None) -> UnifiedMapper:
    """创建统一映射管理器实例
    Args:
        config_manager: 配置管理器实例
    Returns:
        UnifiedMapper实例
    """
    return UnifiedMapper(config_manager)


# ==================== 导出接口 ====================
__all__ = [
    "MarketEnv",
    "UnifiedMapper",
    "UnifiedMarketState",
    "create_unified_mapper",
    "get_unified_mapper",
    "reset_unified_mapper",
]
