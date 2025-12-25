"""统一映射管理器

作为所有映射功能的统一入口
提供一致的接口和配置管理
"""

import logging
from datetime import datetime, time
from enum import Enum
from typing import Any

import pandas as pd

from .config_manager import MappingConfigManager
from .data_field_mapper import DataFieldMapper
from .market_state_mapper import MarketStateMapper
from .threshold_mapper import ThresholdMapper


class MarketEnv(Enum):
    """市场环境枚举"""

    # 原有枚举值（来自strategies/market_env_judge.py）
    TREND_UP = "trend_up"
    TREND_DOWN = "trend_down"
    VOLATILE = "volatile"
    RANGE_BOUND = "range_bound"
    NEUTRAL = "neutral"
    # 扩展枚举值（用于测试和兼容）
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


logger = logging.getLogger(__name__)


class UnifiedMapper:
    """统一映射管理器

    提供所有映射功能的统一入口, 包括:
    - 数据字段映射
    - 市场状态映射
    - 阈值映射
    """

    def __init__(self, config_manager: MappingConfigManager | None = None):
        """初始化统一映射管理器

        Args:
            config_manager: 配置管理器实例, 如果为None则创建新实例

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
            source: 数据名称
            mapping_type: 映射类型

        Returns:
            映射后的DataFrame

        """
        return self.data_field_mapper.map_fields(df, source, mapping_type)

    def batch_map_data_fields(
        self,
        data_input: list[tuple[pd.DataFrame, str]] | dict[str, pd.DataFrame],
        source: str = None,
        mapping_type: str = "default",
    ) -> list[pd.DataFrame] | dict[str, pd.DataFrame]:
        """批量映射数据字段

        Args:
            data_input: 数据输入, 可以是元组列表或字典
            source: 数据名称（当data_input为字典时使用）
            mapping_type: 映射类型

        Returns:
            映射后的DataFrame列表或字典

        """
        if isinstance(data_input, dict):
            # 处理字典输入
            if source is None:
                raise ValueError("当data_input为字典时, 必须指定source参数")
            results = {}
            for key, df in data_input.items():
                mapped_df = self.map_data_fields(df, source, mapping_type)
                results[key] = mapped_df
            return results
        # 处理元组列表输入
        results = []
        for df, df_source in data_input:
            mapped_df = self.map_data_fields(df, df_source, mapping_type)
            results.append(mapped_df)
        return results

    def map_akshare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射AKShare字段（向后兼容）"""
        return self.data_field_mapper.map_akshare_fields(df)

    def map_tushare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare字段（向后兼容）"""
        return self.data_field_mapper.map_tushare_fields(df)

    def map_baostock_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射BaoStock字段（向后兼容）"""
        return self.data_field_mapper.map_baostock_fields(df)

    def map_tushare_minute_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare分钟级数据字段（向后兼容）"""
        return self.data_field_mapper.map_tushare_minute_fields(df)

    def map_tushare_financial_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """映射Tushare财务数据字段（向后兼容）"""
        return self.data_field_mapper.map_tushare_financial_fields(df)

    def map_general_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """通用字段映射（向后兼容）

        Args:
            df: 原始DataFrame
            source: 数据名称

        Returns:
            映射后的DataFrame

        """
        return self.map_data_fields(df, source)

    # ==================== 市场状态映射接口 ====================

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

    # ==================== 阈值映射接口 ====================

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

    def fit_threshold_scaler(
        self,
        data: dict[str, list[float]],
        threshold_name: str,
        indicator: str,
        scaler_type: str = "standard",
    ) -> None:
        """拟合阈值缩放器

        Args:
            data: 历史数据
            threshold_name: 阈值名称
            indicator: 指标名称
            scaler_type: 缩放器类型

        """
        self.threshold_mapper.fit_scaler(data, threshold_name, indicator, scaler_type)

    # ==================== 统一配置管理接口 ====================

    def get_supported_data_sources(self) -> list[str]:
        """获取支持的数据列表"""
        return self.data_field_mapper.get_supported_sources()

    def get_supported_markets(self) -> list[str]:
        """获取支持的市场列表"""
        return self.market_state_mapper.get_supported_markets()

    def get_supported_strategies(self) -> list[str]:
        """获取支持的策略列表"""
        return self.threshold_mapper.get_supported_strategies()

    def get_data_source_mapping(self, source: str) -> dict[str, str]:
        """获取数据映射配置

        Args:
            source: 数据名称

        Returns:
            映射配置字典

        """
        return self.config_manager.get_data_source_mapping(source)

    def get_market_info(self, market: str) -> dict[str, Any]:
        """获取市场信息

        Args:
            market: 市场类型

        Returns:
            市场信息字典

        """
        return self.market_state_mapper.get_market_info(market)

    def get_strategy_config(self, strategy: str) -> dict[str, Any]:
        """获取策略配置

        Args:
            strategy: 策略名称

        Returns:
            策略配置字典

        """
        return self.threshold_mapper.get_strategy_config(strategy)

    # ==================== 验证接口 ====================

    def validate_data_mapping(self, source: str, fields: list[str]) -> dict[str, Any]:
        """验证数据字段映射

        Args:
            source: 数据名称
            fields: 字段列表

        Returns:
            验证结果

        """
        return self.data_field_mapper.validate_mapping(source, fields)

    def validate_market_state(self, state: str, market: str = "A股") -> bool:
        """验证市场状态

        Args:
            state: 市场状态
            market: 市场类型

        Returns:
            状态是否有效

        """
        return self.market_state_mapper.validate_market_state(state, market)

    def validate_thresholds(self, thresholds: dict[str, float], strategy: str) -> dict[str, Any]:
        """验证策略阈值

        Args:
            thresholds: 阈值字典
            strategy: 策略名称

        Returns:
            验证结果

        """
        return self.threshold_mapper.validate_thresholds(thresholds, strategy)

    # ==================== 批量处理接口 ====================

    def batch_map_data(self, data_list: list[dict[str, Any]]) -> list[pd.DataFrame]:
        """批量映射数据

        Args:
            data_list: 数据列表, 每个元素包含 {'df': DataFrame, 'source': str, 'type': str}

        Returns:
            映射后的DataFrame列表

        """
        results = []

        for data_info in data_list:
            try:
                df = data_info["df"]
                source = data_info["source"]
                mapping_type = data_info.get("type", "default")

                mapped_df = self.map_data_fields(df, source, mapping_type)
                results.append(mapped_df)

            except Exception as e:
                logger.error(f"批量映射数据失败: {e}")
                # 返回原始数据以保持列表长度一致
                results.append(data_info["df"])

        return results

    def batch_map_market_states(self, states_list: list[dict[str, Any]]) -> list[str]:
        """批量映射市场状态

        Args:
            states_list: 状态列表, 每个元素包含 {'state': Any, 'market': str}

        Returns:
            映射后的状态列表

        """
        results = []

        for state_info in states_list:
            try:
                raw_state = state_info["state"]
                market = state_info.get("market", "A股")

                mapped_state = self.map_market_state(raw_state, market)
                results.append(mapped_state)

            except Exception as e:
                logger.error(f"批量映射市场状态失败: {e}")
                results.append("未知")

        return results

    # ==================== 配置更新接口 ====================

    def reload_config(self) -> None:
        """重新加载配置"""
        self.config_manager.reload_config()
        logger.info("配置重新加载完成")

    def update_config(self, config_type: str, config_data: dict[str, Any]) -> None:
        """更新配置

        Args:
            config_type: 配置类型 (data_source/market_state/threshold)
            config_data: 配置数据

        """
        self.config_manager.update_config(config_type, config_data)
        logger.info(f"配置 {config_type} 更新完成")

    # ==================== 统计和监控接口 ====================

    def get_mapping_statistics(self) -> dict[str, Any]:
        """获取映射统计信息

        Returns:
            统计信息字典

        """
        return {
            "supported_data_sources": len(self.get_supported_data_sources()),
            "supported_markets": len(self.get_supported_markets()),
            "supported_strategies": len(self.get_supported_strategies()),
            "data_sources": self.get_supported_data_sources(),
            "markets": self.get_supported_markets(),
            "strategies": self.get_supported_strategies(),
        }

    def health_check(self) -> dict[str, Any]:
        """健康检查

        Returns:
            健康检查结果

        """
        health_status = {"status": "healthy", "components": {}, "errors": []}

        # 检查配置管理器
        try:
            self.config_manager.get_supported_sources()
            health_status["components"]["config_manager"] = "healthy"
        except Exception as e:
            health_status["components"]["config_manager"] = "unhealthy"
            health_status["errors"].append(f"配置管理器错误: {e}")
            health_status["status"] = "unhealthy"

        # 检查数据字段映射器
        try:
            self.data_field_mapper.get_supported_sources()
            health_status["components"]["data_field_mapper"] = "healthy"
        except Exception as e:
            health_status["components"]["data_field_mapper"] = "unhealthy"
            health_status["errors"].append(f"数据字段映射器错误: {e}")
            health_status["status"] = "unhealthy"

        # 检查市场状态映射器
        try:
            self.market_state_mapper.get_supported_markets()
            health_status["components"]["market_state_mapper"] = "healthy"
        except Exception as e:
            health_status["components"]["market_state_mapper"] = "unhealthy"
            health_status["errors"].append(f"市场状态映射器错误: {e}")
            health_status["status"] = "unhealthy"

        # 检查阈值映射器
        try:
            self.threshold_mapper.get_supported_strategies()
            health_status["components"]["threshold_mapper"] = "healthy"
        except Exception as e:
            health_status["components"]["threshold_mapper"] = "unhealthy"
            health_status["errors"].append(f"阈值映射器错误: {e}")
            health_status["status"] = "unhealthy"

        return health_status

    # ==================== 市场状态映射方法 ====================

    def marketenv_to_unified(self, market_env: MarketEnv) -> UnifiedMarketState:
        """市场环境到统一状态的映射

        Args:
            market_env: 市场环境枚举

        Returns:
            统一市场状态枚举

        """
        mapping = {
            MarketEnv.BULL_MARKET: UnifiedMarketState.TRENDING_UP,
            MarketEnv.REBOUND_MARKET: UnifiedMarketState.TRENDING_UP,
            MarketEnv.BEAR_MARKET: UnifiedMarketState.TRENDING_DOWN,
            MarketEnv.SHOCK_MARKET: UnifiedMarketState.CHOPPY,
            MarketEnv.NORMAL_MARKET: UnifiedMarketState.STABLE,
            # 兼容原有枚举值
            MarketEnv.TREND_UP: UnifiedMarketState.TRENDING_UP,
            MarketEnv.TREND_DOWN: UnifiedMarketState.TRENDING_DOWN,
            MarketEnv.VOLATILE: UnifiedMarketState.VOLATILE,
            MarketEnv.RANGE_BOUND: UnifiedMarketState.CHOPPY,
            MarketEnv.NEUTRAL: UnifiedMarketState.STABLE,
        }
        return mapping.get(market_env, UnifiedMarketState.STABLE)

    def unified_to_news(self, unified_state: UnifiedMarketState) -> str:
        """统一状态到新闻模块状态的映射

        Args:
            unified_state: 统一市场状态枚举

        Returns:
            新闻模块状态字符串

        """
        mapping = {
            UnifiedMarketState.TRENDING_UP: "trending",
            UnifiedMarketState.TRENDING_DOWN: "trending",
            UnifiedMarketState.CHOPPY: "choppy",
            UnifiedMarketState.VOLATILE: "volatile",
            UnifiedMarketState.STABLE: "stable",
        }
        return mapping.get(unified_state, "stable")

    def news_to_unified(self, news_state: str) -> UnifiedMarketState:
        """新闻模块状态到统一状态的映射

        Args:
            news_state: 新闻模块状态字符串

        Returns:
            统一市场状态枚举

        """
        mapping = {
            "trending": UnifiedMarketState.TRENDING_UP,
            "choppy": UnifiedMarketState.CHOPPY,
            "volatile": UnifiedMarketState.VOLATILE,
            "stable": UnifiedMarketState.STABLE,
        }
        return mapping.get(news_state, UnifiedMarketState.STABLE)

    def marketenv_to_news(self, market_env: MarketEnv) -> str:
        """市场环境直接到新闻模块状态的映射

        Args:
            market_env: 市场环境枚举

        Returns:
            新闻模块状态字符串

        """
        unified_state = self.marketenv_to_unified(market_env)
        return self.unified_to_news(unified_state)

    def get_all_unified_states(self) -> list[str]:
        """获取所有统一状态

        Returns:
            统一状态字符串列表

        """
        return [state.value for state in UnifiedMarketState]

    def get_compatible_states(self, target_format: str) -> list[str]:
        """获取兼容的状态列表

        Args:
            target_format: 目标格式 (unified/news)

        Returns:
            状态列表

        """
        if target_format == "unified":
            return self.get_all_unified_states()
        if target_format == "news":
            return ["trending", "choppy", "volatile", "stable"]
        return []


# 创建全局实例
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
