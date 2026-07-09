"""市场状态提供器

为新闻模块提供标准化的市场状态数据
"""

import logging
from typing import Protocol, cast

import numpy as np
import pandas as pd

READONLY_MARKET_STATE_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    AttributeError,
    KeyError,
)
JsonDict = dict[str, object]


def _str_or_default(value: object, default: str = "no_data") -> str:
    return value if isinstance(value, str) and value else default


class _MarketEnvJudgeLike(Protocol):
    def judge_market_state(
        self,
        *,
        index_data: pd.DataFrame,
        macro_data: pd.DataFrame | None,
        timestamp: pd.Timestamp,
    ) -> "_MarketStateResultLike": ...


class _EnumValueLike(Protocol):
    value: str


class _MarketStateResultLike(Protocol):
    environment: _EnumValueLike
    trend_strength: float
    volatility_state: _EnumValueLike
    confidence: float
    trend_direction: _EnumValueLike


class MarketStateProvider:
    """统一市场状态提供器, 封装市场环境官的调用"""

    def __init__(self, market_env_judge: object | None = None) -> None:
        """初始化市场状态提供器

        Args:
            market_env_judge: 市场环境官实例, 如果为None则创建新实例

        """
        self.market_env_judge: _MarketEnvJudgeLike | None = (
            cast(_MarketEnvJudgeLike, market_env_judge)
            if market_env_judge is not None
            else self._create_market_env_judge()
        )
        self._cache: dict[str, JsonDict] = {}

    def _create_market_env_judge(self) -> "_MarketEnvJudgeLike | None":
        """从 DI 中解析市场环境判断服务；不直接依赖 zservices 实现。"""
        try:
            from share.interfaces import IMarketEnvJudge
            from zinfra.di.bootstrap import get_container

            container = get_container()
            # Canonical DI key: interface type
            mj = container.try_resolve(IMarketEnvJudge)
            if mj is not None:
                return cast(_MarketEnvJudgeLike, mj)
        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logging.warning("无法获取市场环境判断服务: %s", e)

        return None

    def _generate_cache_key(
        self,
        index_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
    ) -> str:
        """根据输入数据的哈希生成缓存键"""
        # 一个简单的缓存键生成逻辑, 实际应用中可能需要更稳健的哈希
        key_parts = []
        if index_data is not None and not index_data.empty:
            key_parts.append(str(pd.util.hash_pandas_object(index_data).sum()))
        if macro_data is not None and not macro_data.empty:
            key_parts.append(str(pd.util.hash_pandas_object(macro_data).sum()))
        return "_".join(key_parts)

    def _convert_to_market_data(self, index_data: pd.DataFrame) -> np.ndarray:
        """将DataFrame转换为MarketEnvJudge需要的numpy数组格式

        Args:
            index_data: 指数数据DataFrame

        Returns:
            np.ndarray: 转换后的市场数据数组

        """
        if index_data.empty:
            return np.array([])

        # 假设DataFrame包含价格数据, 取收盘价列
        if "close" in index_data.columns:
            return index_data["close"].to_numpy()
        if "Close" in index_data.columns:
            return index_data["Close"].to_numpy()
        # 如果没有明确的价格列, 取第一个数值列
        numeric_cols = index_data.select_dtypes(include=[np.number]).columns
        if len(numeric_cols) > 0:
            return index_data[numeric_cols[0]].to_numpy()
        return np.array([])

    def get_current_market_state(
        self,
        index_data: pd.DataFrame,
        macro_data: pd.DataFrame | None = None,
        use_cache: bool = True,
    ) -> str:
        """获取当前市场状态（新闻模块格式）

        Args:
            index_data: 指数数据
            macro_data: 宏观经济数据
            use_cache: 是否使用缓存

        Returns:
            str: 新闻模块格式的市场状态 (trending/choppy/volatile/stable/no_data)

        """
        cache_key = self._generate_cache_key(index_data, macro_data)
        if use_cache and cache_key in self._cache:
            return _str_or_default(self._cache[cache_key].get("news_state"))

        try:
            details = self.get_market_state_with_details(
                index_data,
                macro_data,
            )
            if use_cache:
                self._cache[cache_key] = details
            return _str_or_default(details.get("news_state"))
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logging.warning("get_current_market_state failed (fail-fast): %s", e)
            return "no_data"

    def get_unified_market_state(
        self,
        index_data: pd.DataFrame,
        macro_data: pd.DataFrame | None = None,
    ) -> str:
        """获取统一格式的市场状态

        Returns:
            str: 统一格式的市场状态

        """
        try:
            details = self.get_market_state_with_details(
                index_data,
                macro_data,
            )
            return _str_or_default(details.get("unified_state"))
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logging.warning("get_unified_market_state failed (fail-fast): %s", e)
            return "no_data"

    def get_market_state_with_details(
        self,
        index_data: pd.DataFrame,
        macro_data: pd.DataFrame | None = None,
    ) -> JsonDict:
        """获取详细的市场状态信息

        Returns:
            Dict: 包含原始状态、统一状态、新闻状态、置信度等信息

        """
        try:
            # 将DataFrame转换为numpy数组供MarketEnvJudge使用
            self._convert_to_market_data(index_data)

            # 调用 IMarketEnvJudge 契约方法。
            if self.market_env_judge is None:
                raise RuntimeError("market environment judge is not available")

            result = self.market_env_judge.judge_market_state(
                index_data=index_data,
                macro_data=macro_data,
                timestamp=pd.Timestamp.now(),
            )

            # 解析新版接口返回的结果
            state_str = result.environment.value

            # 映射状态字符串到枚举
            state_mapping = {
                "bull": "trending_up",
                "bear": "trending_down",
                "volatile": "volatile",
                "sideways": "stable",
            }

            unified_state_str = state_mapping.get(state_str, "stable")

            # 映射到新闻模块状态
            news_mapping = {
                "trending_up": "trending",
                "trending_down": "trending",
                "volatile": "volatile",
                "stable": "stable",
            }

            news_state = news_mapping.get(unified_state_str, "stable")

            return {
                "status": "success",
                "original_state": state_str,
                "unified_state": unified_state_str,
                "news_state": news_state,
                "confidence": float(getattr(result, "confidence", 0.0)),
                "trend_strength": float(getattr(result, "trend_strength", 0.0)),
                "volatility_state": str(getattr(getattr(result, "volatility_state", None), "value", "")),
                "trend_direction": str(getattr(getattr(result, "trend_direction", None), "value", "")),
                "price_change": str(result.trend_strength),
                "volatility": str(result.volatility_state.value),
                "freq": "D",
                "timestamp": pd.Timestamp.now().isoformat(),
            }
        except READONLY_MARKET_STATE_EXCEPTIONS as e:
            return {
                "status": "no_data",
                "original_state": "unknown",
                # Hard constraint: do not pretend we have a known market state.
                # Use a sentinel so downstream can decide: conservative fallback / skip / alert.
                "unified_state": "no_data",
                "news_state": "no_data",
                "confidence": None,
                "trend_strength": None,
                "volatility_state": None,
                "trend_direction": None,
                "timestamp": pd.Timestamp.now().isoformat(),
                "error": str(e),
            }

    def clear_cache(self) -> None:
        """清除缓存"""
        self._cache.clear()

    def get_cache_size(self) -> int:
        """获取缓存大小"""
        return len(self._cache)
