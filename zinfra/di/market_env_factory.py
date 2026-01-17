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
    MarketEnvTraderStyle,
    MarketEnvironment,
    MarketEnvironmentScore,
    MarketStateFeatures,
    TraderEnvironmentAdaptation,
    TrendDirection,
    VolatilityState,
)

# 延迟导入避免循环依赖
# from zservices.market_env.market_env_judge_service import MarketEnvJudgeService


class MarketEnvJudgeAdapter(IMarketEnvJudge):
    """市场环境判断器适配器

    适配 MarketEnvJudgeService 以实现 IMarketEnvJudge 接口
    """

    def __init__(self, service=None):
        self._service = service or self._create_service()

    def _create_service(self):
        """创建MarketEnvJudgeService实例，使用服务注册机制避免循环依赖"""
        try:
            from share.di import get_global_registry

            registry = get_global_registry()
            service = registry.get_service("market_env_judge_service")
            if service:
                return service
        except Exception as e:
            self.logger.warning(f"无法获取MarketEnvJudgeService: {e}")

        return None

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
        trader_type: MarketEnvTraderStyle,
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
        validation_data: Any | None = None,
        epochs: int = 100,
        batch_size: int = 32,
    ) -> None:
        """训练市场环境判断模型"""
        # 调用服务的 train 方法
        self._service.train(
            training_data=training_data,
            validation_data=validation_data,
            epochs=epochs,
            batch_size=batch_size,
        )

    def save_model(self, filepath: str) -> None:
        """保存模型到文件"""
        self._service.save_model(filepath)

    def load_model(self, filepath: str) -> None:
        """从文件加载模型"""
        self._service.load_model(filepath)


class MarketEnvJudgeFactory(IMarketEnvJudgeFactory):
    """市场环境判断器工厂

    负责创建和管理市场环境判断器实例
    """

    def __init__(self, container):
        self.container = container
        self.logger = logging.getLogger(self.__class__.__name__)

    def create_judge(self) -> IMarketEnvJudge:
        """创建市场环境判断器实例"""
        try:
            # 尝试从容器获取 MarketEnvJudgeService，如果失败则使用延迟导入
            try:
                service = self.container.get("MarketEnvJudgeService")
            except Exception:
                service = None

            # 创建适配器实例
            adapter = MarketEnvJudgeAdapter(service)

            self.logger.info("成功创建市场环境判断器适配器")
            return adapter

        except Exception as e:
            self.logger.error(f"创建市场环境判断器失败: {e}")
            raise

    def create_judge_with_config(self, config: dict) -> IMarketEnvJudge:
        """根据配置创建市场环境判断器实例"""
        try:
            # 尝试从容器获取 MarketEnvJudgeService，如果失败则使用延迟导入
            try:
                service = self.container.get("MarketEnvJudgeService")
            except Exception:
                service = None

            # 应用配置（如果有配置相关的方法）
            if service and hasattr(service, "configure"):
                service.configure(config)

            # 创建适配器实例
            adapter = MarketEnvJudgeAdapter(service)

            self.logger.info("成功创建带配置的市场环境判断器适配器")
            return adapter

        except Exception as e:
            self.logger.error(f"创建带配置的市场环境判断器失败: {e}")
            raise
