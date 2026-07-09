"""MarketEnvTrader适配器

为向后兼容提供MarketEnvTrader的适配实现

约束（赚钱业务语义优先）：
- 不产生任何"看起来像真的"硬编码指标（例如 confidence=0.8）；
- 输入缺失/服务不可用时显式 no_data，并保守回退到 neutral，交由上游决定是否跳过。
"""

from collections.abc import Mapping

import pandas as pd

from zcore.market_state import MarketStateProvider
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

JsonDict = dict[str, object]


def _float_or_default(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float):
        return float(value)
    try:
        if isinstance(value, str):
            return float(value)
    except ValueError:
        return default
    return default


class MarketEnvTrader(UnifiedBaseManager):
    """市场环境交易员适配器

    提供与原有MarketEnvTrader兼容的接口，
    内部使用统一的市场状态提供器和映射器
    """

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        """初始化市场环境交易员"""
        super().__init__(name="market_env_trader", config=config)

        self.market_state_provider = MarketStateProvider()

        self.logger.info("MarketEnvTrader适配器初始化完成")

    def get_market_environment(self, market_data: pd.DataFrame) -> str:
        """获取市场环境

        Args:
            market_data: 市场数据

        Returns:
            市场环境字符串

        """
        try:
            details = self.market_state_provider.get_market_state_with_details(
                market_data
            )
            unified = str(details.get("unified_state") or "").strip().lower()
            if unified in {"", "unknown", "no_data"}:
                return "neutral"
            return unified

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("获取市场环境失败: %s", e)
            return "neutral"  # 默认返回中性环境

    def analyze_market_trend(self, market_data: pd.DataFrame) -> JsonDict:
        """分析市场趋势

        Args:
            market_data: 市场数据

        Returns:
            趋势分析结果

        """
        try:
            details = self.market_state_provider.get_market_state_with_details(
                market_data
            )
            unified = str(details.get("unified_state") or "").strip().lower()
            status = "success" if unified not in {"", "unknown", "no_data"} else "no_data"

            market_env = self.get_market_environment(market_data)
            confidence = details.get("confidence")
            confidence_f = _float_or_default(confidence)
            if status != "success":
                confidence_f = 0.0

            return {
                "status": status,
                "environment": market_env,
                "trend_strength": self._calculate_trend_strength(market_data),
                "volatility": self._calculate_volatility(market_data),
                "confidence": confidence_f,
                "reason": str(details.get("error") or "") if status != "success" else "",
            }

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("市场趋势分析失败: %s", e)
            return {
                "status": "error",
                "environment": "neutral",
                "trend_strength": 0.0,
                "volatility": 0.0,
                "confidence": 0.0,
                "reason": str(e),
            }

    def _calculate_trend_strength(self, market_data: pd.DataFrame) -> float:
        """计算趋势强度"""
        if len(market_data) < 2:
            return 0.0

        try:
            # 简单的趋势强度计算
            price_changes = market_data["close"].pct_change().dropna()
            return abs(price_changes.mean()) * 100
        except (TypeError, ValueError, KeyError, AttributeError):
            return 0.0

    def _calculate_volatility(self, market_data: pd.DataFrame) -> float:
        """计算波动率"""
        if len(market_data) < 2:
            return 0.0

        try:
            # 简单的波动率计算
            price_changes = market_data["close"].pct_change().dropna()
            return price_changes.std() * 100
        except (TypeError, ValueError, KeyError, AttributeError):
            return 0.0


def get_market_env_trader(config: Mapping[str, object] | None = None) -> MarketEnvTrader:
    """获取MarketEnvTrader实例

    Args:
        config: 配置参数

    Returns:
        MarketEnvTrader实例

    """
    return MarketEnvTrader(config)
