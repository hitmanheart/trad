"""市场环境官统一接口
提供标准化的市场环境状态获取接口
"""

import hashlib
import time
from datetime import datetime
from typing import Any

import pandas as pd

from zcore.mapping.unified_mapper import UnifiedMapper

# 延迟导入避免循环依赖
# from zservices.market_env.market_env_judge_service import MarketEnvJudgeService


class MarketEnvConfig:
    """市场环境配置类"""

    @staticmethod
    def get_default_config() -> dict[str, Any]:
        """获取默认配置"""
        return {
            "cache_enabled": True,
            "cache_ttl": 300,  # 5分钟
            "async_enabled": False,
            "default_index_symbol": "000001.SH",
            "market_env_config": {
                "n_clusters": 5,
                "window_size": 20,
                "features": ["close", "vol", "rsi", "macd"],
            },
        }

    @staticmethod
    def get_production_config() -> dict[str, Any]:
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
    支持多种返回格式: 统一格式、新闻模块格式、原始格式
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """初始化统一接口

        Args:
            config: 配置字典, 如果为None则使用默认配置

        """
        # 正确合并配置: 先获取默认配置, 然后用传入的配置更新
        default_config = MarketEnvConfig.get_default_config()
        if config:
            if not isinstance(config, dict):
                raise TypeError(f"Config must be a dictionary, got {type(config)}")
            default_config.update(config)
        self.config = default_config
        self.cache_enabled = self.config.get("cache_enabled", True)
        self.cache_ttl = self.config.get("cache_ttl", 300)
        self.async_enabled = self.config.get("async_enabled", False)
        self.default_index_symbol = self.config.get("default_index_symbol", "000001.SH")

        # 初始化市场环境官 - 使用延迟导入
        self.market_env_judge = self._create_market_env_judge()

        # 初始化状态映射器
        self.market_state_mapper = UnifiedMapper()

        # 缓存存储
        self._cache: dict[str, dict[str, Any]] = {}
        self._cache_stats = {"hits": 0, "misses": 0, "size": 0}
        print("UnifiedMarketEnvInterface initialized")

    def _create_market_env_judge(self):
        """创建市场环境判断服务实例，使用服务注册机制避免循环依赖"""
        try:
            from share.di import get_global_registry

            registry = get_global_registry()
            market_judge_service = registry.get_service("market_env_judge_service")
            if market_judge_service:
                return market_judge_service
        except Exception as e:
            print(f"无法获取MarketEnvJudgeService: {e}")

        return None

    def get_market_state(
        self,
        index_data: pd.DataFrame | None = None,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
        return_format: str = "unified",
        use_cache: bool = True,
    ) -> dict[str, Any]:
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
                self._generate_cache_key(
                    index_data,
                    concept_data,
                    macro_data,
                    industry_data,
                    return_format,
                )
                if use_cache
                else None
            )

            # 检查缓存
            if use_cache and self.cache_enabled and cache_key and cache_key in self._cache:
                cached_item = self._cache[cache_key]
                if time.time() - cached_item.get("timestamp", 0) < self.cache_ttl:
                    self._cache_stats["hits"] += 1
                    return cached_item["data"]

            # 调用市场环境官
            market_state_result = self._call_market_env_judge(
                index_data,
                concept_data,
                macro_data,
                industry_data,
            )

            # 格式化结果
            formatted_result = self._format_result(
                market_state_result,
                return_format,
                index_data,
                concept_data,
                macro_data,
                industry_data,
            )

            # 缓存结果
            if use_cache and self.cache_enabled and cache_key:
                self._cache[cache_key] = {"timestamp": time.time(), "data": formatted_result}
                self._cache_stats["size"] = len(self._cache)
                self._cache_stats["misses"] += 1

            return formatted_result

        except Exception as e:
            print(f"Failed to get market state: {e}")
            return self._get_default_market_state(return_format, str(e))

    def _call_market_env_judge(
        self,
        index_data: pd.DataFrame | None = None,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
    ) -> dict[str, Any]:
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
            if self.market_env_judge is None:
                raise RuntimeError("MarketEnvJudgeService not available")

            result = self.market_env_judge.judge_market_state(
                index_data=index_data,
                concept_data=concept_data,
                macro_data=macro_data,
                industry_data=industry_data,
                timestamp=pd.Timestamp.now(),
            )

            # 处理新版接口返回结果
            return {
                "market_state": result.environment.value,
                "state_probabilities": result.probability_distribution,
                "confidence": result.confidence,
                "volatility_state": result.volatility_state.value,
                "trend_direction": result.trend_direction.value,
                "trend_strength": result.trend_strength,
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
        market_state_result: dict[str, Any],
        return_format: str,
        index_data: pd.DataFrame | None = None,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
    ) -> dict[str, Any]:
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
        unified_state = self.market_state_mapper.to_unified_format(market_state_result)
        news_state = self.market_state_mapper.to_news_format(market_state_result)

        main_state = unified_state.get("market_state", "neutral")
        confidence = unified_state.get("confidence", 0.5)
        state_probabilities = unified_state.get("state_probabilities", {"neutral": 1.0})

        data_sources = {
            "index_data_provided": index_data is not None and not index_data.empty,
            "concept_data_provided": concept_data is not None and not concept_data.empty,
            "macro_data_provided": macro_data is not None and not macro_data.empty,
            "industry_data_provided": industry_data is not None and not industry_data.empty,
            "timestamp": datetime.now().isoformat(),
        }

        if return_format == "unified":
            result = {
                "market_state": main_state,
                "confidence": confidence,
                "state_probabilities": state_probabilities,
                "data_sources": data_sources,
                "timestamp": datetime.now().isoformat(),
            }
        elif return_format == "news":
            result = {
                "market_state": news_state.get("market_state", "stable"),
                "confidence": confidence,
                "state_probabilities": state_probabilities,
                "data_sources": data_sources,
                "timestamp": datetime.now().isoformat(),
            }
        elif return_format == "original":
            result = market_state_result
        else:
            return self._get_default_market_state("unified")

        if "error" in market_state_result:
            result["error"] = market_state_result["error"]

        return result

    def _get_default_market_state(
        self,
        return_format: str,
        error_msg: str | None = None,
    ) -> dict[str, Any]:
        """获取默认市场环境状态

        Args:
            return_format: 返回格式
            error_msg: 错误信息

        Returns:
            默认市场环境状态

        """
        default_state = {
            "market_state": "neutral",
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
        if return_format == "original":
            return {
                "market_state": "neutral",
                "confidence": 0.0,
                "state_probabilities": {"neutral": 1.0},
                "timestamp": datetime.now().isoformat(),
                "error": error_msg,
            }

        return default_state

    def get_market_state_with_context(self, context_data: dict[str, Any]) -> dict[str, Any]:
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
            return_format=context_data.get("return_format", "unified"),
        )

    def invalidate_cache(self):
        """清空缓存"""
        self._cache.clear()
        self._cache_stats["size"] = 0

    def get_cache_stats(self) -> dict[str, Any]:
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
        index_data: pd.DataFrame | None = None,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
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
        data_parts = [return_format]
        # 创建数据指纹
        if index_data is not None and not index_data.empty:
            data_parts.append(
                f"index_{hashlib.sha256(index_data.to_json().encode()).hexdigest()[:8]}",
            )

        if concept_data is not None and not concept_data.empty:
            data_parts.append(
                f"concept_{hashlib.sha256(concept_data.to_json().encode()).hexdigest()[:8]}",
            )

        if macro_data is not None and not macro_data.empty:
            data_parts.append(
                f"macro_{hashlib.sha256(macro_data.to_json().encode()).hexdigest()[:8]}",
            )

        if industry_data is not None and not industry_data.empty:
            data_parts.append(
                f"industry_{hashlib.sha256(industry_data.to_json().encode()).hexdigest()[:8]}",
            )

        return "_".join(data_parts)
