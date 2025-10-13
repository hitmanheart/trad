"""统一市场状态提供器

为新闻模块和其他下游模块提供标准化的市场状态获取接口
"""
from typing import Any

import numpy as np
import pandas as pd
from zcore.rules.market_state.market_env_judge import MarketEnvJudge

from zinfra.cache_compatibility_adapter import CacheCompatibilityAdapter
from zinfra.persistence.cache_strategy_manager import get_cache_strategy_manager


class MarketStateProvider:
    """统一市场状态提供器,封装市场状态的调用"""

    def __init__(self, market_env_judge: MarketEnvJudge | None = None):
        """初始化市场状态提供器
        
        Args:
            market_env_judge: 市场状态实例,如果为None则创建新实例

        """
        self.market_env_judge = market_env_judge or MarketEnvJudge()
        # 使用统一缓存管理
        cache_manager = get_cache_strategy_manager().get_cache_manager("market_state_provider")
        self._cache = CacheCompatibilityAdapter(cache_manager, {})

    def _generate_cache_key(
        self,
        index_data: pd.DataFrame | None = None,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
    ) -> str:
        """根据输入数据的哈希生成缓存键"""
        # 一个简单的缓存键生成逻辑,实际应用中可能需要更稳健的哈希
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
        # 假设DataFrame包含价格数据,优先使用收盘价
        if "close" in index_data.columns:
            return index_data["close"].values
        if "Close" in index_data.columns:
            return index_data["Close"].values
        # 如果没有收盘价列,使用第一个数值列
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
        """获取当前市场状态(新闻模块格式)
        
        Args:
            index_data: 指数数据
            concept_data: 概念板块数据
            macro_data: 宏观经济数据
            industry_data: 行业数据
            use_cache: 是否使用缓存
        Returns:
            str: 新闻模块格式的市场状态(trending/choppy/volatile/stable)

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
        except Exception:
            return "stable"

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
        except Exception:
            return "stable"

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
            market_data = self._convert_to_market_data(index_data)
            # 调用MarketEnvJudge的predict_state方法
            result = self.market_env_judge.predict_state(market_data)
            # 解析结果
            state_str = result.get("state", "sideways")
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
                "original_state": state_str,
                "unified_state": unified_state_str,
                "news_state": news_state,
                "price_change": result.get("price_change", "0.0"),
                "volatility": result.get("volatility", "0.0"),
                "freq": result.get("freq", "D"),
                "timestamp": pd.Timestamp.now().isoformat(),
            }
        except Exception as e:
            return {
                "original_state": "unknown",
                "unified_state": "stable",
                "news_state": "stable",
                "timestamp": pd.Timestamp.now().isoformat(),
                "error": str(e),
            }

    def clear_cache(self):
        """清除缓存"""
        self._cache.clear()

    def get_cache_size(self) -> int:
        """获取缓存大小"""
        return len(self._cache)
