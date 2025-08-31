"""
统一市场状态提供器
为新闻模块和其他下游模块提供标准化的市场状态获取接口
"""

from typing import Any, Dict, Optional

import pandas as pd

from strategies.market_env_judge import MarketEnvJudge

from .state_mapper import MarketStateMapper


class MarketStateProvider:
    """统一市场状态提供器，封装市场环境官的调用"""

    def __init__(self, market_env_judge: Optional[MarketEnvJudge] = None):
        """
        初始化市场状态提供器

        Args:
            market_env_judge: 市场环境官实例，如果为None则创建新实例
        """
        self.market_env_judge = market_env_judge or MarketEnvJudge()
        self._cache: Dict[str, Any] = {}

    def get_current_market_state(
        self,
        index_data: pd.DataFrame,
        concept_data: Optional[pd.DataFrame] = None,
        macro_data: Optional[pd.DataFrame] = None,
        industry_data: Optional[pd.DataFrame] = None,
        use_cache: bool = True,
    ) -> str:
        """
        获取当前市场状态（新闻模块格式）

        Args:
            index_data: 指数数据
            concept_data: 概念板块数据
            macro_data: 宏观经济数据
            industry_data: 行业数据
            use_cache: 是否使用缓存

        Returns:
            str: 新闻模块格式的市场状态 (trending/choppy/volatile/stable)
        """
        # 生成缓存键
        cache_key = f"{len(index_data)}_{hash(str(index_data.tail(1).values))}"

        if use_cache and cache_key in self._cache:
            return self._cache[cache_key]

        try:
            # 使用市场环境官判断市场状态
            market_state, confidence, probabilities = self.market_env_judge.judge_market_state(
                index_data=index_data, concept_data=concept_data, macro_data=macro_data, industry_data=industry_data
            )

            # 转换为新闻模块格式
            news_state = MarketStateMapper.marketenv_to_news(market_state)

            # 缓存结果
            if use_cache:
                self._cache[cache_key] = news_state

            return news_state

        except Exception as e:
            # 异常时返回稳定状态
            from core.logging.log_config import get_logger

            logger = get_logger(__name__)
            logger.warning(f"获取市场状态失败，使用默认状态: {e}")
            return "stable"

    def get_unified_market_state(
        self,
        index_data: pd.DataFrame,
        concept_data: Optional[pd.DataFrame] = None,
        macro_data: Optional[pd.DataFrame] = None,
        industry_data: Optional[pd.DataFrame] = None,
    ) -> str:
        """
        获取统一格式的市场状态

        Returns:
            str: 统一格式的市场状态
        """
        try:
            market_state, confidence, probabilities = self.market_env_judge.judge_market_state(
                index_data=index_data, concept_data=concept_data, macro_data=macro_data, industry_data=industry_data
            )

            unified_state = MarketStateMapper.marketenv_to_unified(market_state)
            return unified_state.value

        except Exception:
            return "stable"

    def get_market_state_with_details(
        self,
        index_data: pd.DataFrame,
        concept_data: Optional[pd.DataFrame] = None,
        macro_data: Optional[pd.DataFrame] = None,
        industry_data: Optional[pd.DataFrame] = None,
    ) -> Dict[str, Any]:
        """
        获取详细的市场状态信息

        Returns:
            Dict: 包含原始状态、统一状态、新闻状态、置信度等信息
        """
        try:
            market_state, confidence, probabilities = self.market_env_judge.judge_market_state(
                index_data=index_data, concept_data=concept_data, macro_data=macro_data, industry_data=industry_data
            )

            unified_state = MarketStateMapper.marketenv_to_unified(market_state)
            news_state = MarketStateMapper.unified_to_news(unified_state)

            return {
                "original_state": market_state.value,
                "unified_state": unified_state.value,
                "news_state": news_state,
                "confidence": confidence,
                "probabilities": probabilities,
                "timestamp": pd.Timestamp.now().isoformat(),
            }

        except Exception as e:
            return {
                "original_state": "unknown",
                "unified_state": "stable",
                "news_state": "stable",
                "confidence": 0.0,
                "probabilities": {},
                "timestamp": pd.Timestamp.now().isoformat(),
                "error": str(e),
            }

    def clear_cache(self):
        """清除缓存"""
        self._cache.clear()

    def get_cache_size(self) -> int:
        """获取缓存大小"""
        return len(self._cache)
