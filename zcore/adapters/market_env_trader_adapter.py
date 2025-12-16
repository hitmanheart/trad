"""MarketEnvTrader适配器

为向后兼容提供MarketEnvTrader的适配实现
"""

from typing import Any

import pandas as pd
from zcore.market_state.provider import MarketStateProvider

from zcore.mapping.unified_mapper import UnifiedMapper
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager


class MarketEnvTrader(UnifiedBaseManager):
    """市场环境交易员适配器

    提供与原有MarketEnvTrader兼容的接口，
    内部使用统一的市场状态提供器和映射器
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """初始化市场环境交易员"""
        super().__init__("market_env_trader", config)

        self.market_state_provider = MarketStateProvider()
        self.unified_mapper = UnifiedMapper()

        self.logger.info("MarketEnvTrader适配器初始化完成")

    def get_market_environment(self, market_data: pd.DataFrame) -> str:
        """获取市场环境

        Args:
            market_data: 市场数据

        Returns:
            市场环境字符串

        """
        try:
            # 使用市场状态提供器获取统一状态
            unified_state = self.market_state_provider.get_current_state(market_data)

            # 转换为市场环境枚举
            market_env = self.unified_mapper.unified_to_marketenv(unified_state)

            return market_env.value

        except Exception as e:
            self.logger.error(f"获取市场环境失败: {e}")
            return "neutral"  # 默认返回中性环境

    def analyze_market_trend(self, market_data: pd.DataFrame) -> dict[str, Any]:
        """分析市场趋势

        Args:
            market_data: 市场数据

        Returns:
            趋势分析结果

        """
        try:
            market_env = self.get_market_environment(market_data)

            return {
                "environment": market_env,
                "trend_strength": self._calculate_trend_strength(market_data),
                "volatility": self._calculate_volatility(market_data),
                "confidence": 0.8,  # 默认置信度
            }

        except Exception as e:
            self.logger.error(f"市场趋势分析失败: {e}")
            return {
                "environment": "neutral",
                "trend_strength": 0.0,
                "volatility": 0.0,
                "confidence": 0.0,
            }

    def _calculate_trend_strength(self, market_data: pd.DataFrame) -> float:
        """计算趋势强度"""
        if len(market_data) < 2:
            return 0.0

        try:
            # 简单的趋势强度计算
            price_changes = market_data["close"].pct_change().dropna()
            return abs(price_changes.mean()) * 100
        except Exception:
            return 0.0

    def _calculate_volatility(self, market_data: pd.DataFrame) -> float:
        """计算波动率"""
        if len(market_data) < 2:
            return 0.0

        try:
            # 简单的波动率计算
            price_changes = market_data["close"].pct_change().dropna()
            return price_changes.std() * 100
        except Exception:
            return 0.0


def get_market_env_trader(config: dict[str, Any] | None = None) -> MarketEnvTrader:
    """获取MarketEnvTrader实例

    Args:
        config: 配置参数

    Returns:
        MarketEnvTrader实例

    """
    return MarketEnvTrader(config)
