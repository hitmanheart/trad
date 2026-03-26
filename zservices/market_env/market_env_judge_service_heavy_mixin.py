"""
文件路径：zservices/market_env/market_env_judge_service_heavy_mixin.py
文件名：market_env_judge_service_heavy_mixin.py
主要职责：MarketEnvJudgeService 的重型方法同层拆分（超大文件治理）。

说明：仅做结构治理，不改业务语义；对外 import surface 仍由 market_env_judge_service.py 提供。
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from share.contracts.market_env_contracts import (
    MarketEnvJudgeInputContract,
    MarketEnvJudgeOutputContract,
    TraderAdaptationContract,
)
from share.types.market_environment_types import (
    FeatureCacheConfig,
    MarketEnvTraderStyle,
    MarketEnvironment as ShareMarketEnvironment,
    MarketStateFeatures,
    TrendDirection,
    UnifiedMarketFeatures,
    VolatilityState,
)
from zcore.market_env.feature_engineering import (
    FeatureConfig,
    MarketFeatureEngineer,
    UnifiedMarketFeatureEngineer,
)
from zcore.market_env.ml_models import KMeansTransformerModel, ModelConfig, ModelMetrics
from zinfra.utils.fallback_evidence import write_fallback_evidence

logger = logging.getLogger(__name__)

_FALLBACK_COUNTERS: dict[str, int] = {}


def _is_power_of_two(n: int) -> bool:
    return n > 0 and (n & (n - 1) == 0)


def _record_fallback(counter_name: str) -> int:
    """记录一次兼容/降级路径计数，并 best-effort 落盘证据（采样写入以避免 I/O 风暴）。"""
    _FALLBACK_COUNTERS[counter_name] = _FALLBACK_COUNTERS.get(counter_name, 0) + 1
    count = _FALLBACK_COUNTERS[counter_name]
    if _is_power_of_two(count):
        write_fallback_evidence(
            module_key="zservices.market_env.market_env_judge_service",
            counters=_FALLBACK_COUNTERS,
        )
    return count


class MarketEnvJudgeServiceHeavyMixin:
    # Type-only contract for the composed service (avoid mypy attr-defined noise).
    config: Any
    unified_feature_engineer: Any
    feature_engineer: Any
    _is_model_loaded: bool

    if TYPE_CHECKING:
        def is_model_trained(self) -> bool: ...
        def _convert_features_for_model(self, features: Any) -> Any: ...
        def _predict_with_model(self, features: Any) -> dict[str, Any]: ...
        def _normalize_probability_distribution(
            self,
            distribution: Any,
            *,
            preferred_env: Any | None = None,
        ) -> dict[ShareMarketEnvironment, float]: ...
        def _get_default_output(self, timestamp: datetime) -> dict[str, Any]: ...
        def _calculate_performance_expectation(
            self,
            trader_type: MarketEnvTraderStyle,
            market_state: MarketEnvJudgeOutputContract,
            adaptation_score: float,
        ) -> float: ...
        def _assess_risk_level(self, market_state: MarketEnvJudgeOutputContract) -> str: ...
        def _recommend_position_size(
              self,
              trader_type: MarketEnvTraderStyle,
              market_state: MarketEnvJudgeOutputContract,
              adaptation_score: float,
          ) -> float: ...
        def _features_to_dict(self, features: Any) -> dict[str, Any]: ...

    def judge_market_state(
        self,
        index_data: pd.DataFrame,
        *,
        sector_daily_data: pd.DataFrame | None = None,
        sector_index: pd.DataFrame | None = None,
        sector_member: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        timestamp: datetime | None = None,
    ) -> MarketEnvJudgeOutputContract:
        """判断市场状态，支持多维度数据融合分析

        Args:
            index_data: 指数数据
            sector_daily_data: 板块日行情（ths_daily）
            sector_index: 板块列表（ths_index，可用于类型/名称映射）
            sector_member: 板块成分（ths_member，当前不参与特征工程，但作为未来扩展输入保留）
            macro_data: 宏观数据
            timestamp: 时间戳

        Returns:
            市场环境评分结果

        """
        start_time = time.time()
        ts = timestamp or datetime.now()

        # fail-fast(业务语义)：当输入缺失/无效时，绝不把“全零特征”喂给 ML 模型并产出看似
        # 高置信度的环境判断；应回退到稳定默认输出（NEUTRAL, confidence=0.5）。
        def _return_default(reason: str) -> MarketEnvJudgeOutputContract:
            if reason:
                logger.warning(f"MarketEnvJudgeService: {reason}; fallback to default output")
            default_result = self._get_default_output(ts)
            return MarketEnvJudgeOutputContract(
                environment=default_result["environment"],
                confidence=float(default_result["confidence"]),
                probability_distribution=default_result["probability_distribution"],
                volatility_state=default_result["volatility_state"],
                trend_direction=default_result["trend_direction"],
                trend_strength=float(default_result["trend_strength"]),
                timestamp=ts,
                processing_time_ms=float((time.time() - start_time) * 1000.0),
                model_version=getattr(self.config, "model_version", None),
            )

        if not isinstance(index_data, pd.DataFrame):
            _record_fallback("index_data_not_dataframe")
            return _return_default("index_data is not a pandas DataFrame")
        if index_data.empty:
            _record_fallback("index_data_empty")
            return _return_default("index_data is empty")
        required_cols = {"trade_date", "close"}
        if not required_cols.issubset(set(index_data.columns)):
            _record_fallback("index_data_missing_required_columns")
            return _return_default(f"index_data missing required columns: {sorted(required_cols - set(index_data.columns))}")

        # SSOT 默认启用：若调用方未显式提供板块数据，则按 trade_date 从本地 unified/raw 加载。
        try:
            if sector_daily_data is None or getattr(sector_daily_data, "empty", True):
                from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

                trade_date = None
                if "trade_date" in index_data.columns:
                    try:
                        v = index_data["trade_date"].iloc[-1]
                        s = str(v).strip()
                        trade_date = s.replace("-", "") if len(s) >= 8 else None
                    except Exception:
                        trade_date = None
                udm = get_local_unified_data_manager()
                if trade_date:
                    sector_daily_data = udm.load_sector_daily(start_date=trade_date, end_date=trade_date)
                    sector_index = sector_index if sector_index is not None else udm.load_sector_index()
                    sector_member = sector_member if sector_member is not None else udm.load_sector_member(date=trade_date)
        except Exception as e:
            logger.debug("sector ssot autoload skipped: %s", e)

        try:
            # 1. 特征提取
            features = self.extract_market_features(
                index_data=index_data,
                sector_daily_data=sector_daily_data,
                sector_index=sector_index,
                macro_data=macro_data,
                timestamp=ts,
            )

            # 特征提取失败/无产出时：回退默认（避免“无数据 => 假预测”）
            if isinstance(features, MarketStateFeatures):
                maybe_empty_fields = (
                    "rsi",
                    "macd",
                    "bollinger_position",
                    "advance_decline_ratio",
                    "new_high_low_ratio",
                    "parkinson_volatility",
                    "realized_volatility",
                    "volume_ratio",
                    "volume_trend",
                    "concept_heat_avg",
                    "hot_concept_count",
                )
                if all(getattr(features, k, None) is None for k in maybe_empty_fields):
                    _record_fallback("features_empty")
                    return _return_default("market features are empty (no usable signals)")

            # 2. 环境预测
            if self._is_model_loaded and self.is_model_trained():
                try:
                    # 尝试使用机器学习模型预测
                    if isinstance(features, UnifiedMarketFeatures):
                        # 转换为模型所需的特征格式
                        model_features = self._convert_features_for_model(features)
                        prediction_result = self._predict_with_model(model_features)
                    else:
                        prediction_result = self._predict_with_model(features)
                except Exception as ml_error:
                    _record_fallback("ml_predict_error")
                    logger.warning(f"ML模型预测失败，使用回退方案: {ml_error}")
                    # 回退到规则基础预测
                    if isinstance(features, UnifiedMarketFeatures):
                        model_features = self._convert_features_for_model(features)
                        prediction_result = self._fallback_prediction(model_features)
                    else:
                        prediction_result = self._fallback_prediction(features)
            else:
                # 使用规则基础预测
                if isinstance(features, UnifiedMarketFeatures):
                    model_features = self._convert_features_for_model(features)
                    prediction_result = self._fallback_prediction(model_features)
                else:
                    prediction_result = self._fallback_prediction(features)

            # 3. 构建输出契约
            processing_time_ms = (time.time() - start_time) * 1000.0
            probability_distribution = self._normalize_probability_distribution(
                prediction_result.get("probability_distribution"),
                preferred_env=prediction_result.get("environment"),
            )

            return MarketEnvJudgeOutputContract(
                environment=prediction_result["environment"],
                confidence=float(prediction_result["confidence"]),
                probability_distribution=probability_distribution,
                volatility_state=prediction_result["volatility_state"],
                trend_direction=prediction_result["trend_direction"],
                trend_strength=float(prediction_result["trend_strength"]),
                timestamp=timestamp or datetime.now(),
                processing_time_ms=float(processing_time_ms),
                model_version=getattr(self.config, "model_version", None),
            )

        except Exception as e:
            _record_fallback("exception")
            logger.error(f"市场状态判断失败: {e}")
            return _return_default(f"exception: {e}")

    def get_trader_environment_score(
        self,
        trader_type: MarketEnvTraderStyle,
        environment: ShareMarketEnvironment | None = None,
        market_state: ShareMarketEnvironment | None = None,
        timestamp: datetime | None = None,
    ) -> TraderAdaptationContract:
        """获取交易员环境适应性评分

        Args:
            trader_type: 交易员类型
            environment: 市场环境（可选，不提供则使用当前环境）
            market_state: 兼容旧参数名（等价于 environment）
            timestamp: 时间戳

        Returns:
            交易员环境适应性评分

        """
        # 使用正确的MarketEnvironment枚举
        neutral_env = ShareMarketEnvironment.NEUTRAL
        effective_env = environment or neutral_env
        market_state_contract: MarketEnvJudgeOutputContract | None = None

        # 兼容传入 MarketEnvJudgeOutputContract 或枚举
        if isinstance(market_state, MarketEnvJudgeOutputContract):
            effective_env = market_state.environment
            normalized_prob = self._normalize_probability_distribution(
                market_state.probability_distribution, preferred_env=effective_env
            )
            market_state_contract = MarketEnvJudgeOutputContract(
                environment=effective_env,
                confidence=market_state.confidence,
                probability_distribution=normalized_prob,
                volatility_state=market_state.volatility_state,
                trend_direction=market_state.trend_direction,
                trend_strength=market_state.trend_strength,
                timestamp=market_state.timestamp or timestamp or datetime.now(),
                features=market_state.features,
                model_version=market_state.model_version,
                processing_time_ms=market_state.processing_time_ms,
            )
        elif isinstance(market_state, ShareMarketEnvironment):
            effective_env = market_state

        try:
            # 创建/复用市场状态契约以保持兼容性
            if market_state_contract is None:
                # Compatibility fallback: caller only provided an environment enum without a full
                # MarketEnvJudgeOutputContract. Hard constraint: do not claim high confidence or
                # a one-hot probability distribution without evidence.
                _record_fallback("get_trader_environment_score_missing_contract")
                envs = list(ShareMarketEnvironment)
                uniform = 1.0 / float(len(envs)) if envs else 0.0
                probability_distribution = {env: uniform for env in envs}
                market_state_contract = MarketEnvJudgeOutputContract(
                    environment=effective_env,
                    confidence=0.0,
                    probability_distribution=probability_distribution,
                    volatility_state=VolatilityState.MEDIUM,
                    trend_direction=TrendDirection.SIDEWAYS,
                    trend_strength=0.0,
                    timestamp=timestamp or datetime.now(),
                )

            # 计算适应性评估
            adaptation_score = self._calculate_trader_adaptation(trader_type, market_state_contract)

            # 计算预期表现
            performance_expectation = self._calculate_performance_expectation(
                trader_type, market_state_contract, adaptation_score
            )

            # 评估风险等级
            risk_level = self._assess_risk_level(market_state_contract)

            # 建议仓位
            recommended_position = self._recommend_position_size(
                trader_type, market_state_contract, adaptation_score
            )

            # 转换为TraderEnvironmentAdaptation类型以符合接口
            return TraderAdaptationContract(
                trader_type=trader_type,
                environment=market_state_contract.environment,
                adaptation_score=adaptation_score,
                performance_expectation=performance_expectation,
                risk_level=risk_level,
                recommended_position_size=recommended_position,
                timestamp=market_state_contract.timestamp or datetime.now(),
            )

        except Exception as e:
            logger.error(f"交易员适应性评分失败: {e}")
            # 返回默认结果
            return TraderAdaptationContract(
                trader_type=trader_type,
                environment=environment or neutral_env,
                adaptation_score=0.5,
                performance_expectation=0.0,
                risk_level="medium",
                recommended_position_size=0.5,
                timestamp=timestamp or datetime.now(),
            )

    def extract_market_features(
        self,
        index_data: pd.DataFrame,
        *,
        sector_daily_data: pd.DataFrame | None = None,
        sector_index: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        timestamp: datetime | None = None,
    ) -> MarketStateFeatures:
        """提取市场状态特征，支持多维度数据融合

        Args:
            index_data: 指数数据
            sector_daily_data: 板块日行情（ths_daily）
            macro_data: 宏观数据
            sector_index: 板块列表（ths_index）
            timestamp: 时间戳

        Returns:
            市场状态特征

        """
        try:
            if self.config.use_unified_features and self.unified_feature_engineer:
                # 使用统一特征仓库
                unified_features = self.unified_feature_engineer.extract_unified_features(
                    index_data=index_data,
                    sector_daily_data=sector_daily_data,
                    macro_data=macro_data,
                    sector_index=sector_index,
                    timestamp=timestamp,
                )

                # 转换为MarketStateFeatures以保持接口兼容性
                market_features = MarketStateFeatures()
                # 复制可用的特征
                if unified_features.technical_indicators:
                    # 复制技术指标中的RSI和MACD
                    market_features.rsi = unified_features.technical_indicators.get("rsi")
                    market_features.macd = unified_features.technical_indicators.get("macd")
                    market_features.bollinger_position = unified_features.technical_indicators.get(
                        "bollinger_position"
                    )

                if unified_features.volatility_metrics:
                    market_features.historical_volatility = unified_features.volatility_metrics.get(
                        "historical_volatility"
                    )
                    market_features.parkinson_volatility = unified_features.volatility_metrics.get(
                        "parkinson_volatility"
                    )
                    market_features.realized_volatility = unified_features.volatility_metrics.get(
                        "realized_volatility"
                    )
                    market_features.volatility_ratio = unified_features.volatility_metrics.get(
                        "volatility_ratio"
                    )
                    market_features.volatility_trend = unified_features.volatility_metrics.get(
                        "volatility_trend"
                    )
                    market_features.volatility_percentile = unified_features.volatility_metrics.get(
                        "volatility_percentile"
                    )

                if unified_features.volume_metrics:
                    market_features.volume_ratio = unified_features.volume_metrics.get(
                        "volume_ratio"
                    )
                    volume_trend_value = unified_features.volume_metrics.get("volume_trend")
                    market_features.volume_trend = (
                        float(volume_trend_value) if volume_trend_value is not None else None
                    )
                    market_features.volume_surge = unified_features.volume_metrics.get(
                        "volume_surge"
                    )
                    market_features.price_volume_correlation = unified_features.volume_metrics.get(
                        "price_volume_correlation"
                    )

                if unified_features.concept_heat_metrics:
                    market_features.concept_heat_avg = unified_features.concept_heat_metrics.get(
                        "concept_avg_change"
                    )
                    # 确保hot_concept_count是整数类型
                    hot_concept_count_value = unified_features.concept_heat_metrics.get(
                        "hot_concept_count"
                    )
                    market_features.hot_concept_count = (
                        int(hot_concept_count_value)
                        if hot_concept_count_value is not None
                        else None
                    )
                    market_features.concept_up_ratio = unified_features.concept_heat_metrics.get(
                        "concept_up_ratio"
                    )
                    market_features.concept_down_ratio = unified_features.concept_heat_metrics.get(
                        "concept_down_ratio"
                    )
                    market_features.concept_avg_change = unified_features.concept_heat_metrics.get(
                        "concept_avg_change"
                    )
                    market_features.concept_change_std = unified_features.concept_heat_metrics.get(
                        "concept_change_std"
                    )
                    market_features.concept_rotation_strength = unified_features.concept_heat_metrics.get(
                        "concept_rotation_strength"
                    )
                    market_features.concept_concentration = unified_features.concept_heat_metrics.get(
                        "concept_concentration"
                    )
                    market_features.sector_heat_avg = market_features.concept_avg_change
                    market_features.hot_sector_count = market_features.hot_concept_count

                # 复制市场广度特征
                market_features.advance_decline_ratio = unified_features.concept_heat_metrics.get(
                    "advance_decline_ratio"
                )
                market_features.new_high_low_ratio = unified_features.concept_heat_metrics.get(
                    "new_high_low_ratio"
                )

                return market_features
            elif self.feature_engineer:
                # 使用传统特征工程（板块统一口径）
                return self.feature_engineer.extract_all_features(
                    index_data=index_data,
                    sector_daily_data=sector_daily_data,
                    sector_index=sector_index,
                    macro_data=macro_data,
                )
            else:
                # 返回空的特征对象
                return MarketStateFeatures()

        except Exception as e:
            logger.warning(f"特征提取失败: {e}")
            return MarketStateFeatures()

    def get_environment_features(self, data: pd.DataFrame, window: int = 20) -> dict[str, float]:
        """提取环境特征

        Args:
            data: 输入数据
            window: 窗口大小

        Returns:
            特征字典
        """
        features: dict[str, float] = {}

        if data.empty:
            return features

        try:
            # 提取价格数据
            if "close" in data.columns:
                # 安全地处理数据类型转换
                close_series = pd.to_numeric(data["close"], errors="coerce")
                # 使用numpy函数处理
                close_prices = np.array(close_series)
                # 过滤掉NaN值
                close_prices = close_prices[~np.isnan(close_prices)]

                if len(close_prices) >= 2:
                    # 计算收益率
                    if len(close_prices) > window:
                        # 使用安全的数组操作
                        recent_prices = close_prices[-window:]
                        if len(recent_prices) > 1:
                            price_changes = np.diff(recent_prices)
                            returns = np.divide(
                                price_changes,
                                recent_prices[:-1],
                                out=np.zeros_like(price_changes),
                                where=recent_prices[:-1] != 0,
                            )
                            features["trend_return"] = (
                                float(np.mean(returns)) if len(returns) > 0 else 0.0
                            )
                    else:
                        features["trend_return"] = 0.0

            # 提取成交量数据
            if "volume" in data.columns:
                # 安全地处理数据类型转换
                volume_series = pd.to_numeric(data["volume"], errors="coerce")
                # 使用numpy函数处理
                volumes = np.array(volume_series)
                # 过滤掉NaN值
                volumes = volumes[~np.isnan(volumes)]

                if len(volumes) >= window:
                    # 计算平均成交量
                    recent_volumes = volumes[-window:]
                    if len(recent_volumes) > 0:
                        avg_volume = np.mean(recent_volumes)
                        features["avg_volume"] = float(avg_volume)
                else:
                    features["avg_volume"] = 0.0

            # 计算波动率（使用简单实现）
            if "trend_return" in features:
                features["volatility"] = abs(features["trend_return"])

        except Exception as e:
            logger.warning(f"特征提取失败: {e}")

        return features

    def _fallback_prediction(self, features: MarketStateFeatures) -> dict[str, Any]:
        """回退预测策略"""
        logger.warning("使用回退预测策略")
        trend_direction, trend_strength = self._analyze_trend(features)
        volatility_state = self._analyze_volatility_state(features)

        # 判断市场环境
        environment = ShareMarketEnvironment.NEUTRAL
        if trend_direction == TrendDirection.UPWARD and volatility_state != VolatilityState.HIGH:
            environment = ShareMarketEnvironment.TREND_UP
        elif (
            trend_direction == TrendDirection.DOWNWARD and volatility_state != VolatilityState.HIGH
        ):
            environment = ShareMarketEnvironment.TREND_DOWN
        elif volatility_state == VolatilityState.HIGH:
            environment = ShareMarketEnvironment.HIGH_VOLATILITY

        # 构建概率分布
        probability_distribution = self._normalize_probability_distribution(
            {environment: 1.0},
            preferred_env=environment,
        )

        return {
            "environment": environment,
            "confidence": self.config.fallback_confidence_threshold,
            "probability_distribution": probability_distribution,
            "volatility_state": volatility_state,
            "trend_direction": trend_direction,
            "trend_strength": trend_strength,
            "features": self._features_to_dict(features),
            "processing_time_ms": 0.0,
        }

    def _calculate_trader_adaptation(
        self,
        trader_type: MarketEnvTraderStyle,
        market_state: MarketEnvJudgeOutputContract,
    ) -> float:
        """计算交易员适应性评分"""

        # 交易员类型与市场环境的适应性矩阵
        adaptation_matrix = {
            MarketEnvTraderStyle.TREND_FOLLOWER: {
                ShareMarketEnvironment.TREND_UP: 0.9,
                ShareMarketEnvironment.TREND_DOWN: 0.9,
                ShareMarketEnvironment.HIGH_VOLATILITY: 0.3,
                ShareMarketEnvironment.RANGE_BOUND: 0.4,
                ShareMarketEnvironment.NEUTRAL: 0.5,
            },
            MarketEnvTraderStyle.MEAN_REVERTER: {
                ShareMarketEnvironment.TREND_UP: 0.3,
                ShareMarketEnvironment.TREND_DOWN: 0.3,
                ShareMarketEnvironment.HIGH_VOLATILITY: 0.7,
                ShareMarketEnvironment.RANGE_BOUND: 0.9,
                ShareMarketEnvironment.NEUTRAL: 0.6,
            },
            MarketEnvTraderStyle.MOMENTUM: {
                ShareMarketEnvironment.TREND_UP: 0.8,
                ShareMarketEnvironment.TREND_DOWN: 0.8,
                ShareMarketEnvironment.HIGH_VOLATILITY: 0.9,
                ShareMarketEnvironment.RANGE_BOUND: 0.2,
                ShareMarketEnvironment.NEUTRAL: 0.4,
            },
            MarketEnvTraderStyle.CONTRARIAN: {
                ShareMarketEnvironment.TREND_UP: 0.4,
                ShareMarketEnvironment.TREND_DOWN: 0.4,
                ShareMarketEnvironment.HIGH_VOLATILITY: 0.8,
                ShareMarketEnvironment.RANGE_BOUND: 0.7,
                ShareMarketEnvironment.NEUTRAL: 0.6,
            },
            MarketEnvTraderStyle.SWING: {
                ShareMarketEnvironment.TREND_UP: 0.7,
                ShareMarketEnvironment.TREND_DOWN: 0.7,
                ShareMarketEnvironment.HIGH_VOLATILITY: 0.6,
                ShareMarketEnvironment.RANGE_BOUND: 0.7,
                ShareMarketEnvironment.NEUTRAL: 0.8,
            },
        }

        base_score = adaptation_matrix.get(trader_type, {}).get(market_state.environment, 0.5)

        # 根据置信度调整
        confidence_adjustment = (market_state.confidence - 0.5) * 0.2

        # 根据波动性调整
        volatility_adjustment = 0.0
        if market_state.volatility_state == VolatilityState.HIGH:
            volatility_adjustment = (
                -0.1
                if trader_type in [MarketEnvTraderStyle.TREND_FOLLOWER]
                else 0.1
            )

        final_score = base_score + confidence_adjustment + volatility_adjustment

        return max(0.0, min(1.0, final_score))
