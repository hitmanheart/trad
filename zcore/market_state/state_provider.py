"""市场状态提供器

为新闻模块提供标准化的市场状态数据
"""

import logging
from typing import Any

import numpy as np
import pandas as pd

# 延迟导入避免循环依赖
# from zservices.market_env.market_env_judge_service import MarketEnvJudgeService


class MarketStateProvider:
    """统一市场状态提供器, 封装市场环境官的调用"""

    def __init__(self, market_env_judge=None):
        """初始化市场状态提供器

        Args:
            market_env_judge: 市场环境官实例, 如果为None则创建新实例

        """
        self.market_env_judge = market_env_judge or self._create_market_env_judge()
        self._cache: dict[str, Any] = {}

    def _create_market_env_judge(self):
        """创建市场环境判断服务实例，使用服务注册机制避免循环依赖"""
        try:
            from share.di import get_global_registry

            registry = get_global_registry()
            market_judge_service = registry.get_service("market_env_judge_service")
            if market_judge_service:
                return market_judge_service
        except Exception as e:
            logging.warning(f"无法获取MarketEnvJudgeService: {e}")

        return None

    def _generate_cache_key(
        self,
        index_data: pd.DataFrame | None = None,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
    ) -> str:
        """根据输入数据的哈希生成缓存键"""
        # 一个简单的缓存键生成逻辑, 实际应用中可能需要更稳健的哈希
        key_parts = []
        if index_data is not None and not index_data.empty:
            key_parts.append(str(pd.util.hash_pandas_object(index_data).sum()))
        if concept_data is not None and not concept_data.empty:
            key_parts.append(str(pd.util.hash_pandas_object(concept_data).sum()))
        if macro_data is not None and not macro_data.empty:
            key_parts.append(str(pd.util.hash_pandas_object(macro_data).sum()))
        if industry_data is not None and not industry_data.empty:
            key_parts.append(str(pd.util.hash_pandas_object(industry_data).sum()))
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
            return index_data["close"].values
        if "Close" in index_data.columns:
            return index_data["Close"].values
        # 如果没有明确的价格列, 取第一个数值列
        numeric_cols = index_data.select_dtypes(include=[np.number]).columns
        if len(numeric_cols) > 0:
            return index_data[numeric_cols[0]].values
        return np.array([])

    def get_current_market_state(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
        use_cache: bool = True,
    ) -> str:
        """获取当前市场状态（新闻模块格式）

        Args:
            index_data: 指数数据
            concept_data: 概念板块数据
            macro_data: 宏观经济数据
            industry_data: 行业数据
            use_cache: 是否使用缓存

        Returns:
            str: 新闻模块格式的市场状态 (trending/choppy/volatile/stable/no_data)

        """
        cache_key = self._generate_cache_key(index_data, concept_data, macro_data, industry_data)
        if use_cache and cache_key in self._cache:
            return self._cache[cache_key]["news_state"]

        try:
            details = self.get_market_state_with_details(
                index_data,
                concept_data,
                macro_data,
                industry_data,
            )
            if use_cache:
                self._cache[cache_key] = details
            return details["news_state"]
        except Exception as e:
            logging.warning(f"get_current_market_state failed (fail-fast): {e}")
            return "no_data"

    def get_unified_market_state(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
    ) -> str:
        """获取统一格式的市场状态

        Returns:
            str: 统一格式的市场状态

        """
        try:
            details = self.get_market_state_with_details(
                index_data,
                concept_data,
                macro_data,
                industry_data,
            )
            return details["unified_state"]
        except Exception as e:
            logging.warning(f"get_unified_market_state failed (fail-fast): {e}")
            return "no_data"

    def get_market_state_with_details(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
    ) -> dict[str, Any]:
        """获取详细的市场状态信息

        Returns:
            Dict: 包含原始状态、统一状态、新闻状态、置信度等信息

        """
        try:
            # 将DataFrame转换为numpy数组供MarketEnvJudge使用
            self._convert_to_market_data(index_data)

            # 调用MarketEnvJudgeService的judge_market_state方法
            if self.market_env_judge is None:
                raise RuntimeError("MarketEnvJudgeService not available")

            result = self.market_env_judge.judge_market_state(
                index_data=index_data,
                concept_data=concept_data,
                macro_data=macro_data,
                industry_data=industry_data,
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
        except Exception as e:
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

    def clear_cache(self):
        """清除缓存"""
        self._cache.clear()

    def get_cache_size(self) -> int:
        """获取缓存大小"""
        return len(self._cache)
