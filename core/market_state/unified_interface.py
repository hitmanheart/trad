"""
市场环境官统一接口
提供标准化的市场环境状态获取接口
"""

import hashlib
import time

from datetime import datetime
from typing import Any, Dict, Optional

import pandas as pd

from strategies.market_env_judge import MarketEnvJudge

from .state_mapper import MarketStateMapper


class MarketEnvConfig:
    """市场环境配置类"""

    @staticmethod
    def get_default_config() -> Dict[str, Any]:
        """获取默认配置"""
        return {
            "cache_enabled": True,
            "cache_ttl": 300,  # 5分钟
            "async_enabled": False,
            "default_index_symbol": "000001.SH",
            "market_env_config": {"n_clusters": 5, "window_size": 20, "features": ["close", "vol", "rsi", "macd"]},
        }

    @staticmethod
    def get_production_config() -> Dict[str, Any]:
        """获取生产环境配置"""
        return {
            "cache_enabled": True,
            "cache_ttl": 600,  # 10分钟
            "async_enabled": True,
            "default_index_symbol": "000001.SH",
            "market_env_config": {
                "n_clusters": 8,
                "window_size": 30,
                "features": ["close", "vol", "rsi", "macd", "bollinger"],
            },
        }


class UnifiedMarketEnvInterface:
    """统一市场环境接口

    为新闻模块、策略模块等提供统一的市场环境状态获取接口
    支持多种返回格式：统一格式、新闻模块格式、原始格式
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """初始化统一接口

        Args:
            config: 配置字典，如果为None则使用默认配置
        """
        self.config = config or MarketEnvConfig.get_default_config()
        self.cache_enabled = self.config.get("cache_enabled", True)
        self.cache_ttl = self.config.get("cache_ttl", 300)
        self.async_enabled = self.config.get("async_enabled", False)
        self.default_index_symbol = self.config.get("default_index_symbol", "000001.SH")

        # 初始化市场环境官
        self.market_env_judge = MarketEnvJudge()

        # 初始化状态映射器
        self.market_state_mapper = MarketStateMapper()

        # 缓存存储
        self._cache = {}
        self._cache_stats = {"hits": 0, "misses": 0, "size": 0}

        print("UnifiedMarketEnvInterface initialized")

    def get_market_state(
        self,
        index_data: Optional[pd.DataFrame] = None,
        concept_data: Optional[pd.DataFrame] = None,
        macro_data: Optional[pd.DataFrame] = None,
        industry_data: Optional[pd.DataFrame] = None,
        return_format: str = "unified",
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        """获取市场环境状态

        Args:
            index_data: 指数数据
            concept_data: 概念板块数据
            macro_data: 宏观经济数据
            industry_data: 行业数据
            return_format: 返回格式 ["unified", "news", "original"]
            use_cache: 是否使用缓存

        Returns:
            包含市场环境状态的字典
        """
        try:
            # 生成缓存键
            cache_key = (
                self._generate_cache_key(index_data, concept_data, macro_data, industry_data, return_format)
                if use_cache
                else None
            )

            # 检查缓存
            if use_cache and self.cache_enabled and cache_key in self._cache:
                cached_result = self._cache[cache_key]
                if time.time() - cached_result["timestamp"] < self.cache_ttl:
                    self._cache_stats["hits"] += 1
                    return cached_result["data"]

            # 调用市场环境官
            market_state_result = self._call_market_env_judge(index_data, concept_data, macro_data, industry_data)

            # 格式化结果
            formatted_result = self._format_result(
                market_state_result, return_format, index_data, concept_data, macro_data, industry_data
            )

            # 缓存结果
            if use_cache and self.cache_enabled:
                self._cache[cache_key] = {"timestamp": time.time(), "data": formatted_result}
                self._cache_stats["size"] = len(self._cache)
                self._cache_stats["misses"] += 1

            return formatted_result

        except Exception as e:
            print(f"Failed to get market state: {e}")
            return self._get_default_market_state(return_format, str(e))

    def _call_market_env_judge(
        self,
        index_data: Optional[pd.DataFrame] = None,
        concept_data: Optional[pd.DataFrame] = None,
        macro_data: Optional[pd.DataFrame] = None,
        industry_data: Optional[pd.DataFrame] = None,
    ) -> Dict[str, Any]:
        """调用市场环境官获取状态

        Args:
            index_data: 指数数据
            concept_data: 概念板块数据
            macro_data: 宏观经济数据
            industry_data: 行业数据

        Returns:
            市场环境状态结果
        """
        try:
            # 调用市场环境官的judge_market_state方法
            result = self.market_env_judge.judge_market_state(
                index_data=index_data, concept_data=concept_data, macro_data=macro_data, industry_data=industry_data
            )

            # 处理返回结果
            if isinstance(result, str):
                # 如果返回字符串，转换为标准格式
                return {
                    "market_state": result,
                    "confidence": 0.8,
                    "state_probabilities": {
                        "neutral": 0.2,
                        "trend_up": 0.2,
                        "trend_down": 0.2,
                        "volatile": 0.2,
                        "range_bound": 0.2,
                    },
                    "timestamp": datetime.now().isoformat(),
                }
            elif isinstance(result, dict):
                # 如果返回字典，直接使用
                return result
            else:
                # 其他情况返回默认状态
                return {
                    "market_state": "neutral",
                    "confidence": 0.5,
                    "state_probabilities": {"neutral": 1.0},
                    "timestamp": datetime.now().isoformat(),
                }

        except Exception as e:
            print(f"MarketEnvJudge call failed: {e}")
            return {
                "market_state": "neutral",
                "confidence": 0.0,
                "state_probabilities": {"neutral": 1.0},
                "timestamp": datetime.now().isoformat(),
                "error": str(e),
            }

    def _format_result(
        self,
        market_state_result: Dict[str, Any],
        return_format: str,
        index_data: Optional[pd.DataFrame] = None,
        concept_data: Optional[pd.DataFrame] = None,
        macro_data: Optional[pd.DataFrame] = None,
        industry_data: Optional[pd.DataFrame] = None,
    ) -> Dict[str, Any]:
        """格式化结果

        Args:
            market_state_result: 市场环境状态结果
            return_format: 返回格式
            index_data: 指数数据
            concept_data: 概念板块数据
            macro_data: 宏观经济数据
            industry_data: 行业数据

        Returns:
            格式化后的结果
        """
        original_state = market_state_result.get("market_state", "neutral")
        confidence = market_state_result.get("confidence", 0.5)
        state_probabilities = market_state_result.get("state_probabilities", {})

        # 获取统一状态
        unified_state = self.market_state_mapper.marketenv_to_unified(original_state)

        # 获取新闻状态
        news_state = self.market_state_mapper.unified_to_news(unified_state)

        # 数据源追踪
        data_sources = {
            "index_data_provided": index_data is not None and not index_data.empty,
            "concept_data_provided": concept_data is not None and not concept_data.empty,
            "macro_data_provided": macro_data is not None and not macro_data.empty,
            "industry_data_provided": industry_data is not None and not industry_data.empty,
            "timestamp": datetime.now().isoformat(),
        }

        if return_format == "unified":
            result = {
                "market_state": {"original": original_state, "unified": unified_state.value, "news": news_state},
                "confidence": confidence,
                "state_probabilities": state_probabilities,
                "timestamp": datetime.now().isoformat(),
                "data_sources": data_sources,
            }
        elif return_format == "news":
            result = {"market_state": news_state, "confidence": confidence, "timestamp": datetime.now().isoformat()}
        elif return_format == "original":
            result = {
                "market_state": original_state,
                "confidence": confidence,
                "state_probabilities": state_probabilities,
                "timestamp": datetime.now().isoformat(),
            }
        else:
            return self._get_default_market_state("unified")

        if "error" in market_state_result:
            result["error"] = market_state_result["error"]

        return result

    def _get_default_market_state(self, return_format: str, error_msg: Optional[str] = None) -> Dict[str, Any]:
        """获取默认市场环境状态

        Args:
            return_format: 返回格式
            error_msg: 错误信息

        Returns:
            默认市场环境状态
        """
        default_state = {
            "market_state": {"original": "neutral", "unified": "stable", "news": "stable"},
            "confidence": 0.0,
            "state_probabilities": {"neutral": 1.0},
            "timestamp": datetime.now().isoformat(),
            "data_sources": {},
            "error": error_msg,
        }

        if return_format == "news":
            return {
                "market_state": "stable",
                "confidence": 0.0,
                "timestamp": datetime.now().isoformat(),
                "error": error_msg,
            }
        elif return_format == "original":
            return {
                "market_state": "neutral",
                "confidence": 0.0,
                "state_probabilities": {"neutral": 1.0},
                "timestamp": datetime.now().isoformat(),
                "error": error_msg,
            }

        return default_state

    def get_market_state_with_context(self, context_data: Dict[str, Any]) -> Dict[str, Any]:
        """使用上下文数据获取市场环境状态

        Args:
            context_data: 包含各类数据的上下文字典

        Returns:
            市场环境状态
        """
        return self.get_market_state(
            index_data=context_data.get("index_data"),
            concept_data=context_data.get("concept_data"),
            macro_data=context_data.get("macro_data"),
            industry_data=context_data.get("industry_data"),
        )

    def invalidate_cache(self):
        """清空缓存"""
        self._cache.clear()
        self._cache_stats["size"] = 0

    def get_cache_stats(self) -> Dict[str, Any]:
        """获取缓存统计信息

        Returns:
            缓存统计信息
        """
        return {
            "cache_enabled": self.cache_enabled,
            "cache_size": len(self._cache),
            "cache_hits": self._cache_stats["hits"],
            "cache_misses": self._cache_stats["misses"],
        }

    def _generate_cache_key(
        self,
        index_data: Optional[pd.DataFrame] = None,
        concept_data: Optional[pd.DataFrame] = None,
        macro_data: Optional[pd.DataFrame] = None,
        industry_data: Optional[pd.DataFrame] = None,
        return_format: str = "unified",
    ) -> str:
        """生成缓存键

        Args:
            index_data: 指数数据
            concept_data: 概念板块数据
            macro_data: 宏观经济数据
            industry_data: 行业数据
            return_format: 返回格式

        Returns:
            缓存键
        """
        # 创建数据指纹
        data_parts = []

        if index_data is not None and not index_data.empty:
            data_parts.append(f"index_{hashlib.md5(index_data.to_json().encode()).hexdigest()[:8]}")

        if concept_data is not None and not concept_data.empty:
            data_parts.append(f"concept_{hashlib.md5(concept_data.to_json().encode()).hexdigest()[:8]}")

        if macro_data is not None and not macro_data.empty:
            data_parts.append(f"macro_{hashlib.md5(macro_data.to_json().encode()).hexdigest()[:8]}")

        if industry_data is not None and not industry_data.empty:
            data_parts.append(f"industry_{hashlib.md5(industry_data.to_json().encode()).hexdigest()[:8]}")

        data_fingerprint = "_".join(data_parts) if data_parts else "no_data"

        return f"market_env_{data_fingerprint}_{return_format}"
