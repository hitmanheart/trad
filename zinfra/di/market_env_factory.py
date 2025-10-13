"""市场环境服务工厂

基于新五层架构的市场环境服务依赖注入工厂。提供类型安全的市场环境服务创建和配置管理。
设计原则：
1. 遵循新五层架构依赖规范
2. 集成现有依赖注入系统
3. 提供统一的服务创建接口
4. 支持配置驱动的服务管理
Author: AI Assistant
Date: 2025-01-25
"""

import logging
from datetime import datetime
from typing import Any

import pandas as pd

from share.interfaces.i_market_env_judge import IMarketEnvJudge, IMarketEnvJudgeFactory
from share.types.market_environment_types import (
    ConceptHeatInfo,
    MarketEnvironment,
    MarketEnvironmentScore,
    MarketStateFeatures,
    TraderEnvironmentAdaptation,
    TraderType,
    TrendDirection,
    VolatilityState,
)
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService


class MarketEnvJudgeAdapter(IMarketEnvJudge):
    """市场环境判断器适配器
    
    适配 MarketEnvJudgeService 以实现 IMarketEnvJudge 接口
    """

    def __init__(self, service: MarketEnvJudgeService):
        self._service = service

    def judge_market_state(
        self,
        index_data: Any,
        concept_data: Any | None = None,
        macro_data: Any | None = None,
        industry_data: Any | None = None,
        timestamp: datetime | None = None,
    ) -> MarketEnvironmentScore:
        """判断市场状态"""
        # 确保数据是 DataFrame 类型
        if not isinstance(index_data, pd.DataFrame):
            raise ValueError("index_data must be a pandas DataFrame")

        concept_df = concept_data if isinstance(concept_data, pd.DataFrame) else None
        macro_df = macro_data if isinstance(macro_data, pd.DataFrame) else None
        industry_df = industry_data if isinstance(industry_data, pd.DataFrame) else None

        # 调用服务的 judge_market_state 方法
        result = self._service.judge_market_state(
            index_data=index_data,
            concept_data=concept_df,
            macro_data=macro_df,
            industry_data=industry_df,
            timestamp=timestamp,
        )

        # 转换返回类型
        return MarketEnvironmentScore(
            environment=result.environment,
            confidence=result.confidence,
            probability_distribution=result.probability_distribution,
            volatility_state=result.volatility_state,
            trend_direction=result.trend_direction,
            trend_strength=result.trend_strength,
            timestamp=result.timestamp,
        )

    def get_trader_environment_score(
        self,
        trader_type: TraderType,
        environment: MarketEnvironment | None = None,
        timestamp: datetime | None = None,
    ) -> TraderEnvironmentAdaptation:
        """获取交易员环境适应性评分"""
        # 如果 environment 为 None，我们需要先获取市场状态
        if environment is None:
            # 创建一个默认的 MarketEnvironmentScore 对象来获取当前市场环境
            # 这里我们使用一个简单的默认环境
            market_environment = MarketEnvironment.NEUTRAL
        else:
            market_environment = environment

        # 创建一个 MarketEnvJudgeOutputContract 对象作为中间结果
        from share.contracts.market_env_contracts import MarketEnvJudgeOutputContract

        market_state = MarketEnvJudgeOutputContract(
            environment=market_environment,
            confidence=0.5,
            probability_distribution=dict.fromkeys(MarketEnvironment, 0.2),
            volatility_state=VolatilityState.MEDIUM,
            trend_direction=TrendDirection.SIDEWAYS,
            trend_strength=0.0,
            timestamp=timestamp or datetime.now(),
        )

        # 调用服务的 get_trader_environment_score 方法
        # 注意：服务的方法签名与接口不匹配，需要适配
        result = self._service.get_trader_environment_score(trader_type, market_state)

        # 转换返回类型，注意 TraderEnvironmentAdaptation 没有 timestamp 字段
        return TraderEnvironmentAdaptation(
            trader_type=result.trader_type,
            environment=result.environment,
            adaptation_score=result.adaptation_score,
            performance_expectation=result.performance_expectation,
            risk_level=result.risk_level,
            recommended_position_size=result.recommended_position_size,
        )

    def analyze_concept_heat(
        self,
        concept_data: Any,
        lookback_period: int = 20,
    ) -> list[ConceptHeatInfo]:
        """分析概念板块热度"""
        # 确保数据是 DataFrame 类型
        if not isinstance(concept_data, pd.DataFrame):
            raise ValueError("concept_data must be a pandas DataFrame")

        # 调用服务的 analyze_concept_heat 方法
        result = self._service.analyze_concept_heat(concept_data, timestamp=None)

        # 转换返回类型，注意 ConceptHeatInfo 没有 timestamp 字段
        return [
            ConceptHeatInfo(
                concept_name=item.concept_name,
                heat_score=item.heat_score,
                heat_level=item.heat_level,
                price_change_pct=item.price_change_pct,
                volume_rank=item.volume_rank,
                trend_signal=item.trend_signal,
            )
            for item in result
        ]

    def extract_market_features(
        self,
        index_data: Any,
        concept_data: Any | None = None,
        macro_data: Any | None = None,
    ) -> MarketStateFeatures:
        """提取市场状态特征"""
        # 确保数据是 DataFrame 类型
        if not isinstance(index_data, pd.DataFrame):
            raise ValueError("index_data must be a pandas DataFrame")

        concept_df = concept_data if isinstance(concept_data, pd.DataFrame) else None
        macro_df = macro_data if isinstance(macro_data, pd.DataFrame) else None

        # 调用服务的 extract_market_features 方法
        features = self._service.extract_market_features(
            index_data=index_data,
            concept_data=concept_df,
            macro_data=macro_df,
        )

        # 如果返回的是 UnifiedMarketFeatures，需要转换为 MarketStateFeatures
        if hasattr(features, "technical_indicators"):
            # 从 UnifiedMarketFeatures 中提取必要的特征
            tech_indicators = getattr(features, "technical_indicators", {})
            vol_metrics = getattr(features, "volatility_metrics", {}) or {}
            volume_metrics = getattr(features, "volume_metrics", {}) or {}
            concept_heat_metrics = getattr(features, "concept_heat_metrics", {}) or {}

            return MarketStateFeatures(
                rsi=tech_indicators.get("rsi"),
                macd=tech_indicators.get("macd"),
                bollinger_position=tech_indicators.get("bollinger_position"),
                advance_decline_ratio=tech_indicators.get("advance_decline_ratio"),
                new_high_low_ratio=tech_indicators.get("new_high_low_ratio"),
                parkinson_volatility=vol_metrics.get("parkinson_volatility"),
                realized_volatility=vol_metrics.get("realized_volatility"),
                volume_ratio=volume_metrics.get("volume_ratio"),
                volume_trend=(
                    str(volume_metrics.get("volume_trend", ""))
                    if volume_metrics.get("volume_trend") is not None
                    else None
                ),
                concept_heat_avg=concept_heat_metrics.get("concept_heat_avg"),
                hot_concept_count=(
                    int(concept_heat_metrics.get("hot_concept_count", 0))
                    if concept_heat_metrics.get("hot_concept_count") is not None
                    else None
                ),
            )
        # 直接返回 MarketStateFeatures
        return features

    def train(
        self,
        training_data: Any,
        features: list[str] | None = None,
        **kwargs,
    ) -> bool:
        """训练市场环境分类模型"""
        # 确保数据是 DataFrame 类型
        if not isinstance(training_data, pd.DataFrame):
            raise ValueError("training_data must be a pandas DataFrame")

        try:
            # 调用服务的 train 方法
            self._service.train(training_data)
            return True
        except Exception:
            return False

    def save_model(self, model_path: str, version: str | None = None) -> bool:
        """保存模型"""
        try:
            # 调用服务的 save_model 方法
            self._service.save_model(model_path)
            return True
        except Exception:
            return False

    def load_model(self, model_path: str, version: str | None = None) -> bool:
        """加载模型"""
        try:
            # 调用服务的 load_model 方法
            self._service.load_model(model_path)
            return True
        except Exception:
            return False

    def get_model_info(self) -> dict[str, Any]:
        """获取模型信息"""
        # 调用服务的 get_model_info 方法
        return self._service.get_model_info()

    def is_model_trained(self) -> bool:
        """检查模型是否已训练"""
        # 调用服务的 is_model_trained 方法，如果不存在则使用属性
        if hasattr(self._service, "is_model_trained"):
            if callable(self._service.is_model_trained):
                return self._service.is_model_trained()
            return bool(self._service.is_model_trained)
        if hasattr(self._service, "_is_model_loaded"):
            return bool(self._service._is_model_loaded)
        return False


class MarketEnvFactory(IMarketEnvJudgeFactory):
    """市场环境服务工厂
    
    负责创建和配置市场环境判断相关服务。集成到现有的依赖注入系统中。
    """

    def __init__(self, config_manager=None):
        """初始化工厂
        
        Args:
            config_manager: 配置管理器，可选

        """
        self.logger = logging.getLogger(__name__)
        self.config_manager = config_manager
        self._service_cache: dict[str, IMarketEnvJudge] = {}

    def create_market_env_judge(
        self,
        config: dict[str, Any] | None = None,
        news_loader: Any | None = None,
        entity_extractor: Any | None = None,
    ) -> IMarketEnvJudge:
        """创建市场环境判断服务
        
        Args:
            config: 服务配置，可选
            news_loader: 新闻加载器，可选
            entity_extractor: 实体提取器，可选
            
        Returns:
            市场环境判断服务实例

        """
        cache_key = "default"

        # 如果已存在实例，直接返回
        if cache_key in self._service_cache:
            self.logger.debug(f"返回缓存的市场环境判断服务: {cache_key}")
            return self._service_cache[cache_key]

        try:
            # 合并配置
            merged_config = self._merge_config(config)

            # 创建ServiceConfig实例
            from zservices.market_env.market_env_judge_service import ServiceConfig
            service_config = ServiceConfig(
                model_version=merged_config.get("model_version", "v1.0"),
                enable_cache=merged_config.get("enable_cache", True),
                cache_ttl_minutes=merged_config.get("cache_ttl_minutes", 30),
            )

            # 创建服务实例
            service = MarketEnvJudgeService(
                config=service_config,
            )

            # 创建适配器
            adapter = MarketEnvJudgeAdapter(service)

            # 缓存适配器实例
            self._service_cache[cache_key] = adapter

            self.logger.info(f"成功创建市场环境判断服务: {cache_key}")
            return adapter

        except Exception as e:
            self.logger.error(f"创建市场环境判断服务失败: {e}")
            raise

    def get_cached_service(self, cache_key: str = "default") -> IMarketEnvJudge | None:
        """获取缓存的服务实例
        
        Args:
            cache_key: 缓存键
            
        Returns:
            服务实例或None

        """
        return self._service_cache.get(cache_key)

    def clear_cache(self) -> None:
        """清空服务缓存"""
        self._service_cache.clear()
        self.logger.info("市场环境服务缓存已清空")

    def _merge_config(self, custom_config: dict[str, Any] | None) -> dict[str, Any]:
        """合并配置
        
        Args:
            custom_config: 自定义配置
            
        Returns:
            合并后的配置

        """
        # 默认配置
        default_config = {
            "model_version": "v1.0",
            "enable_cache": True,
            "cache_ttl_minutes": 30,
            "feature_config": {
                "technical_indicators": {
                    "rsi_period": 14,
                    "macd_fast": 12,
                    "macd_slow": 26,
                    "macd_signal": 9,
                    "bollinger_period": 20,
                    "bollinger_std": 2.0,
                },
                "volatility": {
                    "window_size": 20,
                    "methods": ["parkinson", "garman_klass", "rogers_satchell"],
                },
                "volume": {
                    "window_size": 20,
                    "include_turnover": True,
                    "normalize": True,
                },
                "concept_heat": {
                    "top_n_concepts": 50,
                    "weight_price": 0.6,
                    "weight_volume": 0.4,
                    "decay_factor": 0.95,
                },
            },
            "model_config": {
                "kmeans": {
                    "n_clusters": 5,
                    "random_state": 42,
                    "max_iter": 300,
                    "n_init": 10,
                },
                "transformer": {
                    "d_model": 128,
                    "nhead": 8,
                    "num_layers": 4,
                    "dim_feedforward": 512,
                    "dropout": 0.1,
                    "sequence_length": 60,
                },
                "training": {
                    "batch_size": 32,
                    "learning_rate": 0.001,
                    "epochs": 100,
                    "early_stopping_patience": 10,
                    "validation_split": 0.2,
                },
            },
            "fallback_config": {
                "enable_fallback": True,
                "rsi_oversold": 30,
                "rsi_overbought": 70,
                "volatility_threshold": 0.02,
            },
        }

        # 如果有自定义配置，进行深度合并
        if custom_config:
            merged_config = self._deep_merge(default_config, custom_config)
        else:
            merged_config = default_config

        # 从配置管理器获取配置（如果存在）
        if self.config_manager:
            try:
                manager_config = self.config_manager.get_config("market_env", {})
                merged_config = self._deep_merge(merged_config, manager_config)
            except Exception as e:
                self.logger.warning(f"从配置管理器获取配置失败: {e}")

        return merged_config

    def _deep_merge(self, base: dict, override: dict) -> dict:
        """深度合并字典
        
        Args:
            base: 基础字典
            override: 覆盖字典
            
        Returns:
            合并后的字典

        """
        result = base.copy()

        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._deep_merge(result[key], value)
            else:
                result[key] = value

        return result


# 全局工厂实例
_global_market_env_factory: MarketEnvFactory | None = None


def get_market_env_factory(config_manager=None) -> MarketEnvFactory:
    """获取全局市场环境工厂实例
    
    Args:
        config_manager: 配置管理器，可选
        
    Returns:
        市场环境工厂实例

    """
    global _global_market_env_factory

    if _global_market_env_factory is None:
        _global_market_env_factory = MarketEnvFactory(config_manager)

    return _global_market_env_factory


def reset_market_env_factory() -> None:
    """重置全局市场环境工厂（主要用于测试）"""
    global _global_market_env_factory

    if _global_market_env_factory:
        _global_market_env_factory.clear_cache()

    _global_market_env_factory = None


# 便捷函数
def create_market_env_judge(
    config: dict[str, Any] | None = None,
    config_manager=None,
) -> IMarketEnvJudge:
    """便捷函数：创建市场环境判断服务
    
    Args:
        config: 服务配置，可选
        config_manager: 配置管理器，可选
        
    Returns:
        市场环境判断服务实例

    """
    factory = get_market_env_factory(config_manager)
    return factory.create_market_env_judge(config)
