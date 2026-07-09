"""统一映射管理器

作为所有映射功能的统一入口
提供一致的接口和配置管理
"""

import logging
from collections.abc import Mapping
from datetime import datetime, time
from enum import Enum
from functools import cache
from typing import NotRequired, TypedDict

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

JsonDict = dict[str, object]
MarketStateInput = str | int | Mapping[str, object]


class BatchDataMappingRequest(TypedDict):
    df: pd.DataFrame
    source: str
    type: NotRequired[str]


class BatchMarketStateRequest(TypedDict):
    state: MarketStateInput
    market: NotRequired[str]


def _float_or_default(value: object, default: float = 0.0) -> float:
    if isinstance(value, int | float | str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


class UnifiedMapper:
    """统一映射管理器

    提供所有映射功能的统一入口, 包括:
    - 数据字段映射
    - 市场状态映射
    - 阈值映射
    """

    def __init__(self, config_manager: MappingConfigManager | None = None) -> None:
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
        source: str | None = None,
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
            results_dict: dict[str, pd.DataFrame] = {}
            for key, df in data_input.items():
                mapped_df = self.map_data_fields(df, source, mapping_type)
                results_dict[key] = mapped_df
            return results_dict
        # 处理元组列表输入
        results_list: list[pd.DataFrame] = []
        for df, df_source in data_input:
            mapped_df = self.map_data_fields(df, df_source, mapping_type)
            results_list.append(mapped_df)
        return results_list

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

    def map_market_state(self, raw_state: MarketStateInput, market: str = "A股") -> str:
        """映射市场状态

        Args:
            raw_state: 原始市场状态
            market: 市场类型

        Returns:
            标准化的市场状态

        """
        mapper_input = dict(raw_state) if isinstance(raw_state, Mapping) else raw_state
        return self.market_state_mapper.map_market_state(mapper_input, market)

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

    def get_market_info(self, market: str) -> JsonDict:
        """获取市场信息

        Args:
            market: 市场类型

        Returns:
            市场信息字典

        """
        return dict(self.market_state_mapper.get_market_info(market))

    def get_strategy_config(self, strategy: str) -> JsonDict:
        """获取策略配置

        Args:
            strategy: 策略名称

        Returns:
            策略配置字典

        """
        return dict(self.threshold_mapper.get_strategy_config(strategy))

    # ==================== 验证接口 ====================

    def validate_data_mapping(self, source: str, fields: list[str]) -> JsonDict:
        """验证数据字段映射

        Args:
            source: 数据名称
            fields: 字段列表

        Returns:
            验证结果

        """
        return dict(self.data_field_mapper.validate_mapping(source, fields))

    def validate_market_state(self, state: str, market: str = "A股") -> bool:
        """验证市场状态

        Args:
            state: 市场状态
            market: 市场类型

        Returns:
            状态是否有效

        """
        return self.market_state_mapper.validate_market_state(state, market)

    def validate_thresholds(self, thresholds: dict[str, float], strategy: str) -> JsonDict:
        """验证策略阈值

        Args:
            thresholds: 阈值字典
            strategy: 策略名称

        Returns:
            验证结果

        """
        return dict(self.threshold_mapper.validate_thresholds(thresholds, strategy))

    # ==================== 批量处理接口 ====================

    def batch_map_data(self, data_list: list[BatchDataMappingRequest]) -> list[pd.DataFrame]:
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

            except (TypeError, ValueError, KeyError, AttributeError) as e:
                logger.error("批量映射数据失败: %s", e)
                # 返回原始数据以保持列表长度一致
                results.append(data_info["df"])

        return results

    def batch_map_market_states(self, states_list: list[BatchMarketStateRequest]) -> list[str]:
        """批量映射市场状态

        Args:
            states_list: 状态列表, 每个元素包含 {'state': object, 'market': str}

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

            except (TypeError, ValueError, KeyError, AttributeError) as e:
                logger.error("批量映射市场状态失败: %s", e)
                results.append("未知")

        return results

    # ==================== 配置更新接口 ====================

    def reload_config(self) -> None:
        """重新加载配置"""
        self.config_manager.reload_config()
        logger.info("配置重新加载完成")

    def update_config(self, config_type: str, config_data: Mapping[str, object]) -> None:
        """更新配置

        Args:
            config_type: 配置类型 (data_source/market_state/threshold)
            config_data: 配置数据

        """
        self.config_manager.update_config(config_type, dict(config_data))
        logger.info("配置 %s 更新完成", config_type)

    # ==================== 统计和监控接口 ====================

    def get_mapping_statistics(self) -> JsonDict:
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

    def health_check(self) -> JsonDict:
        """健康检查

        Returns:
            健康检查结果

        """
        components: dict[str, str] = {}
        errors: list[str] = []
        health_status: JsonDict = {
            "status": "healthy",
            "components": components,
            "errors": errors,
        }

        # 检查配置管理器
        try:
            self.config_manager.get_supported_sources()
            components["config_manager"] = "healthy"
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            components["config_manager"] = "unhealthy"
            errors.append(f"配置管理器错误: {e}")
            health_status["status"] = "unhealthy"

        # 检查数据字段映射器
        try:
            self.data_field_mapper.get_supported_sources()
            components["data_field_mapper"] = "healthy"
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            components["data_field_mapper"] = "unhealthy"
            errors.append(f"数据字段映射器错误: {e}")
            health_status["status"] = "unhealthy"

        # 检查市场状态映射器
        try:
            self.market_state_mapper.get_supported_markets()
            components["market_state_mapper"] = "healthy"
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            components["market_state_mapper"] = "unhealthy"
            errors.append(f"市场状态映射器错误: {e}")
            health_status["status"] = "unhealthy"

        # 检查阈值映射器
        try:
            self.threshold_mapper.get_supported_strategies()
            components["threshold_mapper"] = "healthy"
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            components["threshold_mapper"] = "unhealthy"
            errors.append(f"阈值映射器错误: {e}")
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

    def to_unified_format(self, market_state_result: Mapping[str, object]) -> JsonDict:
        """将 MarketEnvJudge 的原始输出映射为统一格式（薄适配）

        说明：
        - 该方法是为兼容历史调用面提供的 thin shim；
        - 仅做字段标准化与状态名映射，不引入新业务规则。

        Args:
            market_state_result: 市场环境官输出（通常为 dict，至少包含 market_state/confidence/state_probabilities）

        Returns:
            统一格式字典：market_state/confidence/state_probabilities

        """
        raw_state = str(market_state_result.get("market_state", "")).strip()
        unified_state = self._normalize_to_unified_market_state(raw_state)

        confidence = _float_or_default(market_state_result.get("confidence", 0.0))

        state_probabilities = self._normalize_state_probabilities(
            market_state_result.get("state_probabilities", {}),
        )

        result: JsonDict = {
            "market_state": unified_state,
            "confidence": confidence,
            "state_probabilities": state_probabilities,
        }

        # 保留可选信息（不影响调用方读取）
        if raw_state and raw_state != unified_state:
            result["original_market_state"] = raw_state
        for key in ("timestamp", "volatility_state", "trend_direction", "trend_strength", "error"):
            if key in market_state_result:
                result[key] = market_state_result[key]
        return result

    def to_news_format(self, market_state_result: Mapping[str, object]) -> JsonDict:
        """将 MarketEnvJudge 的原始输出映射为新闻模块格式（薄适配）"""
        unified_state = self.to_unified_format(market_state_result)
        unified_state_str = str(unified_state.get("market_state", "stable"))
        news_state = self._unified_state_to_news(unified_state_str)

        result: JsonDict = {
            "market_state": news_state,
            "confidence": unified_state.get("confidence", 0.0),
            "state_probabilities": unified_state.get("state_probabilities", {}),
        }
        for key in ("timestamp", "error"):
            if key in unified_state:
                result[key] = unified_state[key]
        return result

    def _normalize_to_unified_market_state(self, raw_state: str) -> str:
        """将原始 market_state 字符串归一到统一状态枚举值（字符串）"""
        normalized = raw_state.strip().lower()
        if not normalized:
            return UnifiedMarketState.STABLE.value

        unified_values = {state.value for state in UnifiedMarketState}
        if normalized in unified_values:
            return normalized

        # Share层 MarketEnvironment / 旧系统 MarketEnv / 各类别名
        mapping: dict[str, str] = {
            # 趋势/牛熊
            "bull_market": UnifiedMarketState.TRENDING_UP.value,
            "rebound_market": UnifiedMarketState.TRENDING_UP.value,
            "trend_up": UnifiedMarketState.TRENDING_UP.value,
            "bear_market": UnifiedMarketState.TRENDING_DOWN.value,
            "trend_down": UnifiedMarketState.TRENDING_DOWN.value,
            # 震荡/区间
            "range_bound": UnifiedMarketState.CHOPPY.value,
            "volatile_sideways": UnifiedMarketState.CHOPPY.value,
            "calm_sideways": UnifiedMarketState.STABLE.value,
            # 波动
            "volatile": UnifiedMarketState.VOLATILE.value,
            "high_volatility": UnifiedMarketState.VOLATILE.value,
            "low_volatility": UnifiedMarketState.STABLE.value,
            # 中性/未知
            "neutral": UnifiedMarketState.STABLE.value,
            "unknown": UnifiedMarketState.STABLE.value,
        }
        return mapping.get(normalized, UnifiedMarketState.STABLE.value)

    def _unified_state_to_news(self, unified_state: str) -> str:
        """将统一状态字符串映射到新闻模块状态"""
        try:
            enum_state = UnifiedMarketState(unified_state)
        except ValueError:
            return "stable"
        return self.unified_to_news(enum_state)

    def _normalize_state_probabilities(self, raw: object) -> dict[str, float]:
        """把概率分布统一成 dict[str, float]（容忍 Enum key / 数值字符串）"""
        if not isinstance(raw, Mapping):
            return {}
        normalized: dict[str, float] = {}
        for key, value in raw.items():
            if hasattr(key, "value"):
                key_str = str(key.value)
            else:
                key_str = str(key)
            try:
                normalized[key_str] = float(value)
            except (TypeError, ValueError):
                continue
        return normalized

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


@cache
def get_unified_mapper() -> UnifiedMapper:
    """获取统一映射管理器的全局实例

    Returns:
        UnifiedMapper实例

    """
    return UnifiedMapper()


def reset_unified_mapper() -> None:
    """重置统一映射管理器的全局实例"""
    get_unified_mapper.cache_clear()
