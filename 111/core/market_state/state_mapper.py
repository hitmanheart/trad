"""市场状态映射器

实现市场环境官5态模型与新闻模块4态模型的双向映射
"""

from enum import Enum
from typing import ClassVar, Dict


# 假设的 MarketEnv，需要根据实际文件调整
class MarketEnv(Enum):
    BEAR_MARKET = "熊市"
    BULL_MARKET = "牛市"
    SHOCK_MARKET = "震荡市"
    REBOUND_MARKET = "反弹市"
    NORMAL_MARKET = "常态市场"


class UnifiedMarketState(Enum):
    """统一的市场状态枚举"""

    TRENDING_UP = "trending_up"
    TRENDING_DOWN = "trending_down"
    CHOPPY = "choppy"
    VOLATILE = "volatile"
    STABLE = "stable"


class MarketStateMapper:
    """市场状态映射器，处理不同模块间的状态转换"""

    # 市场环境官5态 -> 统一状态映射
    _MARKETENV_TO_UNIFIED: ClassVar[Dict[MarketEnv, UnifiedMarketState]] = {
        MarketEnv.BULL_MARKET: UnifiedMarketState.TRENDING_UP,
        MarketEnv.REBOUND_MARKET: UnifiedMarketState.TRENDING_UP,
        MarketEnv.BEAR_MARKET: UnifiedMarketState.TRENDING_DOWN,
        MarketEnv.SHOCK_MARKET: UnifiedMarketState.CHOPPY,
        MarketEnv.NORMAL_MARKET: UnifiedMarketState.STABLE,
    }

    # 统一状态 -> 新闻模块4态映射
    _UNIFIED_TO_NEWS: ClassVar[Dict[UnifiedMarketState, str]] = {
        UnifiedMarketState.TRENDING_UP: "trending",
        UnifiedMarketState.TRENDING_DOWN: "trending",
        UnifiedMarketState.CHOPPY: "choppy",
        UnifiedMarketState.VOLATILE: "volatile",
        UnifiedMarketState.STABLE: "stable",
    }

    # 反向映射：新闻模块4态 -> 统一状态
    _NEWS_TO_UNIFIED: ClassVar[Dict[str, UnifiedMarketState]] = {
        "trending": UnifiedMarketState.TRENDING_UP,  # 新闻模块不区分涨跌趋势
        "choppy": UnifiedMarketState.CHOPPY,
        "volatile": UnifiedMarketState.VOLATILE,
        "stable": UnifiedMarketState.STABLE,
    }

    @classmethod
    def marketenv_to_unified(cls, market_env: MarketEnv) -> UnifiedMarketState:
        """将市场环境官状态转换为统一状态"""
        return cls._MARKETENV_TO_UNIFIED.get(market_env, UnifiedMarketState.STABLE)

    @classmethod
    def unified_to_news(cls, unified_state: UnifiedMarketState) -> str:
        """将统一状态转换为新闻模块状态"""
        return cls._UNIFIED_TO_NEWS.get(unified_state, "stable")

    @classmethod
    def news_to_unified(cls, news_state: str) -> UnifiedMarketState:
        """将新闻模块状态转换为统一状态"""
        return cls._NEWS_TO_UNIFIED.get(news_state, UnifiedMarketState.STABLE)

    @classmethod
    def marketenv_to_news(cls, market_env: MarketEnv) -> str:
        """直接将市场环境官状态转换为新闻模块状态"""
        unified_state = cls.marketenv_to_unified(market_env)
        return cls.unified_to_news(unified_state)

    @classmethod
    def get_all_unified_states(cls) -> list[str]:
        """获取所有统一状态名称"""
        return [state.value for state in UnifiedMarketState]

    @classmethod
    def get_compatible_states(cls, target_system: str) -> list[str]:
        """获取目标系统兼容的状态列表"""
        if target_system == "news":
            return list(cls._NEWS_TO_UNIFIED.keys())
        if target_system == "marketenv":
            return [env.value for env in MarketEnv]
        if target_system == "unified":
            return cls.get_all_unified_states()
        return []
