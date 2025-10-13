#!/usr/bin/env python3
"""
市场环境判断服务 - ZServices�?整合特征工程和ML模型能力，提供统一的市场环境判断服�?"""

import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from share.contracts.market_env_contracts import (
    ConceptHeatContract,
    MarketEnvJudgeInputContract,
    MarketEnvJudgeOutputContract,
    TraderAdaptationContract,
)
from share.interfaces.i_market_env_judge import IMarketEnvJudge
from share.types.market_environment_types import (
    FeatureCacheConfig,
    MarketStateFeatures,
    TraderType,
    TrendDirection,
    UnifiedMarketFeatures,
    VolatilityState,
)
from zcore.domain.market_env_judge import MarketEnvironment
from zcore.market_env.feature_engineering import (
    FeatureConfig,
    MarketFeatureEngineer,
    UnifiedMarketFeatureEngineer,
)
from zcore.market_env.ml_models import KMeansTransformerModel, ModelConfig, ModelMetrics

logger = logging.getLogger(__name__)


@dataclass
class ServiceConfig:
    """服务配置"""
    # 模型配置
    model_save_dir: str = "models/market_env"
    model_version: str = "v1.0"
    auto_retrain_threshold: float = 0.7      # 自动重训练阈�?
    # 特征工程配置
    feature_config: FeatureConfig | None = None
    model_config: ModelConfig | None = None

    # 统一特征仓库配置
    use_unified_features: bool = True        # 是否使用统一特征仓库
    feature_cache_config: FeatureCacheConfig | None = None

    # 缓存配置
    enable_cache: bool = True
    cache_ttl_minutes: int = 30              # 缓存TTL（分钟）

    # 回退策略配置
    enable_fallback: bool = True
    fallback_confidence_threshold: float = 0.5

    # 日志配置
    log_predictions: bool = True
    log_features: bool = False


class MarketEnvJudgeService(IMarketEnvJudge):
    """市场环境判断服务实现"""

    def __init__(self, config: ServiceConfig | None = None):
        self.config = config or ServiceConfig()

        # 初始化特征工程组�?        if self.config.use_unified_features:
            # 使用统一特征仓库
            self.unified_feature_engineer = UnifiedMarketFeatureEngineer(
                config=self.config.feature_config or FeatureConfig(),
                cache_config=self.config.feature_cache_config or FeatureCacheConfig()
            )
            self.feature_engineer = None  # 保持向后兼容
        else:
            # 使用传统特征工程
            self.feature_engineer = MarketFeatureEngineer(
                self.config.feature_config or FeatureConfig()
            )
            self.unified_feature_engineer = None

        self.ml_model = KMeansTransformerModel(
            self.config.model_config or ModelConfig()
        )

        # 缓存
        self._prediction_cache = {}
        self._cache_timestamps = {}

        # 状�?        self._is_model_loaded = False
        self._last_training_time = None

        # 尝试加载已有模型
        self._try_load_existing_model()

    def judge_market_state(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
        news_sentiment_score: float | None = None,
        policy_impact_score: float | None = None,
        timestamp: datetime | None = None,
    ) -> MarketEnvJudgeOutputContract:
        """判断市场状�?""

        try:
            # 输入验证
            input_contract = MarketEnvJudgeInputContract(
                index_data=index_data,
                concept_data=concept_data,
                macro_data=macro_data,
                industry_data=industry_data,
                timestamp=timestamp or datetime.now(),
            )

            # 检查缓�?            cache_key = self._generate_cache_key(input_contract)
            if self.config.enable_cache and cache_key in self._prediction_cache:
                cached_result = self._prediction_cache[cache_key]
                cache_time = self._cache_timestamps[cache_key]
                cache_age = (datetime.now() - cache_time).total_seconds()
                if cache_age < self.config.cache_ttl_minutes * 60:
                    logger.debug("使用缓存结果")
                    return cached_result

            # 特征提取
            features = self.extract_market_features(
                index_data=index_data,
                concept_data=concept_data,
                macro_data=macro_data,
                industry_data=industry_data,
                news_sentiment_score=news_sentiment_score,
                policy_impact_score=policy_impact_score,
                timestamp=timestamp,
            )

            # 模型预测
            if self._is_model_loaded:
                prediction_result = self._predict_with_model(features)
            else:
                # 使用回退策略
                prediction_result = self._fallback_prediction(features)

            # 构建输出契约
            output_contract = MarketEnvJudgeOutputContract(
                environment=prediction_result['environment'],
                confidence=prediction_result['confidence'],
                probability_distribution=prediction_result['probability_distribution'],
                volatility_state=prediction_result['volatility_state'],
                trend_direction=prediction_result['trend_direction'],
                trend_strength=prediction_result['trend_strength'],
                timestamp=timestamp or datetime.now(),
                features=prediction_result.get('features'),
                model_version=self.config.model_version,
                processing_time_ms=prediction_result.get('processing_time_ms'),
            )

            # 缓存结果
            if self.config.enable_cache:
                self._prediction_cache[cache_key] = output_contract
                self._cache_timestamps[cache_key] = datetime.now()

            # 记录日志
            if self.config.log_predictions:
                logger.info(
                    f"市场环境判断: {output_contract.environment.value}, "
                    f"置信�? {output_contract.confidence:.3f}, "
                    f"趋势: {output_contract.trend_direction.value}"
                    f"({output_contract.trend_strength:.3f}), "
                    f"波动�? {output_contract.volatility_state.value}"
                )

            return output_contract

        except Exception as e:
            logger.error(f"市场状态判断失�? {e}")
            # 返回默认结果
            return self._get_default_output(timestamp or datetime.now())

    def get_trader_environment_score(
        self,
        trader_type: TraderType,
        market_state: MarketEnvJudgeOutputContract,
    ) -> TraderAdaptationContract:
        """获取交易员环境适应性评�?""

        try:
            # 计算适应性评�?            adaptation_score = self._calculate_trader_adaptation(
                trader_type, market_state
            )

            # 计算预期表现
            performance_expectation = self._calculate_performance_expectation(
                trader_type, market_state, adaptation_score
            )

            # 评估风险等级
            risk_level = self._assess_risk_level(market_state)

            # 建议仓位
            recommended_position = self._recommend_position_size(
                trader_type, market_state, adaptation_score
            )

            return TraderAdaptationContract(
                trader_type=trader_type,
                environment=market_state.environment,
                adaptation_score=adaptation_score,
                performance_expectation=performance_expectation,
                risk_level=risk_level,
                recommended_position_size=recommended_position,
                timestamp=datetime.now(),
            )

        except Exception as e:
            logger.error(f"交易员适应性评分失�? {e}")
            # 返回默认结果
            return TraderAdaptationContract(
                trader_type=trader_type,
                environment=market_state.environment,
                adaptation_score=0.5,
                performance_expectation=0.0,
                risk_level="medium",
                recommended_position_size=0.5,
                timestamp=datetime.now(),
            )

    def analyze_concept_heat(
        self,
        concept_data: pd.DataFrame,
        timestamp: datetime | None = None,
    ) -> list[ConceptHeatContract]:
        """分析概念板块热度"""

        try:
            if concept_data.empty:
                logger.warning("概念数据为空")
                return []

            heat_results = []

            for _, row in concept_data.iterrows():
                # 计算热度得分
                heat_score = self._calculate_concept_heat_score(row)

                # 确定热度等级
                heat_level = self._determine_heat_level(heat_score)

                # 计算成交量排�?                volume_rank = self._calculate_volume_rank(row, concept_data)

                # 判断趋势信号
                trend_signal = self._determine_trend_signal(row)

                heat_contract = ConceptHeatContract(
                    concept_name=row['concept_name'],
                    heat_score=heat_score,
                    heat_level=heat_level,
                    price_change_pct=row['pct_chg'],
                    volume_rank=volume_rank,
                    trend_signal=trend_signal,
                    timestamp=timestamp or datetime.now(),
                )

                heat_results.append(heat_contract)

            # 按热度得分排�?            heat_results.sort(key=lambda x: x.heat_score, reverse=True)

            return heat_results

        except Exception as e:
            logger.error(f"概念热度分析失败: {e}")
            return []

    def extract_market_features(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
        news_sentiment_score: float | None = None,
        policy_impact_score: float | None = None,
        timestamp: datetime | None = None,
    ) -> MarketStateFeatures | UnifiedMarketFeatures:
        """提取市场特征 - 支持统一特征仓库和传统特征工�?""

        try:
            if self.config.use_unified_features and self.unified_feature_engineer:
                # 使用统一特征仓库
                unified_features = self.unified_feature_engineer.extract_unified_features(
                    index_data=index_data,
                    concept_data=concept_data,
                    macro_data=macro_data,
                    industry_data=industry_data,
                    news_sentiment_score=news_sentiment_score,
                    policy_impact_score=policy_impact_score,
                    timestamp=timestamp,
                )

                if self.config.log_features:
                    logger.info(
                        f"统一特征提取完成，数据完整�? {unified_features.data_completeness}"
                    )

                return unified_features

            elif self.feature_engineer:
                # 使用传统特征工程
                traditional_features = self.feature_engineer.extract_all_features(
                    index_data, concept_data, macro_data, industry_data
                )

                if self.config.log_features:
                    logger.info("传统特征提取完成")

                return traditional_features

            else:
                raise ValueError("未配置任何特征工程器")

        except Exception as e:
            logger.error(f"特征提取失败: {e}")
            # 返回默认特征
            if self.config.use_unified_features:
                return UnifiedMarketFeatures(timestamp=timestamp or datetime.now())
            else:
                return MarketStateFeatures()

    def train(
        self,
        training_data: pd.DataFrame,
        labels: pd.DataFrame | None = None,
        validation_split: float = 0.2,
    ) -> ModelMetrics:
        """训练模型"""

        try:
            logger.info("开始模型训�?..")

            # 准备训练数据
            features_array = self._prepare_training_features(training_data)
            labels_array = self._prepare_training_labels(labels) if labels is not None else None

            # 训练模型
            metrics = self.ml_model.train(features_array, labels_array)

            # 保存模型
            model_path = self._get_model_path()
            self.ml_model.save_model(str(model_path))

            self._is_model_loaded = True
            self._last_training_time = datetime.now()

            logger.info(f"模型训练完成，指�? {metrics}")

            return metrics

        except Exception as e:
            logger.error(f"模型训练失败: {e}")
            raise

    def save_model(self, filepath: str) -> None:
        """保存模型"""
        try:
            self.ml_model.save_model(filepath)
            logger.info(f"模型已保存到: {filepath}")
        except Exception as e:
            logger.error(f"模型保存失败: {e}")
            raise

    def load_model(self, filepath: str) -> None:
        """加载模型"""
        try:
            self.ml_model.load_model(filepath)
            self._is_model_loaded = True
            logger.info(f"模型已从 {filepath} 加载")
        except Exception as e:
            logger.error(f"模型加载失败: {e}")
            raise

    def get_model_info(self) -> dict[str, Any]:
        """获取模型信息"""
        info = {
            'service_version': self.config.model_version,
            'is_model_loaded': self._is_model_loaded,
            'last_training_time': (
                self._last_training_time.isoformat()
                if self._last_training_time else None
            ),
            'cache_enabled': self.config.enable_cache,
            'fallback_enabled': self.config.enable_fallback,
        }

        if self._is_model_loaded:
            model_info = self.ml_model.get_model_info()
            info.update(model_info)

        return info

    def partition_data_by_environment(
        self, data: pd.DataFrame
    ) -> dict[MarketEnvironment, pd.DataFrame]:
        """按环境分区数�?
        将历史数据按照不同的市场环境进行分区，为环境特定的模型训练提供数据基础�?
        Args:
            data: 历史价格数据DataFrame

        Returns:
            Dict[MarketEnvironment, pd.DataFrame]: 按环境类型分区的数据字典
        """
        if data.empty:
            return {}

        partitions = {}
        window = 20  # 默认窗口�?
        # 滑动窗口分析，为每个时间点识别环�?        environments = []

        for i in range(window, len(data)):
            window_data = data.iloc[i-window:i+1]
            env = self.identify_market_environment(window_data, window)
            environments.append((data.index[i], env))

        # 按环境类型分组数�?        for env_type in MarketEnvironment:
            env_indices = [idx for idx, env in environments if env == env_type]
            if env_indices:
                partitions[env_type] = data.loc[env_indices]
            else:
                partitions[env_type] = pd.DataFrame()

        # 记录分区统计信息
        partition_stats = {env.value: len(df) for env, df in partitions.items()}
        logger.info(f"数据分区完成，各环境数据�? {partition_stats}")

        return partitions

    def get_environment_features(self, data: pd.DataFrame, window: int = None) -> dict[str, float]:
        """提取环境特征

        计算用于环境识别的技术指标和统计特征�?
        Args:
            data: 价格数据DataFrame
            window: 计算窗口�?
        Returns:
            Dict[str, float]: 环境特征字典
        """
        window = window or 20
        vol_window = 10

        if len(data) < max(window, vol_window):
            # 数据不足时使用全部数�?            window = min(window, len(data))
            vol_window = min(vol_window, len(data))

        features = {}

        try:
            # 价格相关特征
            close_prices = data['close'].values

            # 1. 趋势特征 - 价格变化�?            if len(close_prices) >= window:
                price_change = (close_prices[-1] - close_prices[-window]) / close_prices[-window]
                features['trend_return'] = price_change
            else:
                features['trend_return'] = 0.0

            # 2. 波动率特�?- 日收益率标准�?            if len(close_prices) >= vol_window:
                returns = np.diff(close_prices[-vol_window:]) / close_prices[-vol_window:-1]
                features['volatility'] = np.std(returns) if len(returns) > 1 else 0.0
            else:
                features['volatility'] = 0.0

            # 3. 成交量特�?            if 'volume' in data.columns:
                volumes = data['volume'].values
                if len(volumes) >= window:
                    # 平均成交�?                    features['avg_volume'] = np.mean(volumes[-window:])
                    # 成交量变化率
                    volume_change = (volumes[-1] - volumes[-window]) / volumes[-window]
                    features['volume_change'] = volume_change
                else:
                    features['avg_volume'] = np.mean(volumes) if len(volumes) > 0 else 0.0
                    features['volume_change'] = 0.0

            # 4. 价格位置特征
            if len(close_prices) >= window:
                window_prices = close_prices[-window:]
                # 当前价格在窗口期内的位置
                price_position = (
                    (close_prices[-1] - np.min(window_prices)) /
                    (np.max(window_prices) - np.min(window_prices))
                )
                features['price_position'] = price_position
            else:
                features['price_position'] = 0.5

            # 5. 高低点特�?            if 'high' in data.columns and 'low' in data.columns:
                highs = data['high'].values
                lows = data['low'].values

                if len(highs) >= window and len(lows) >= window:
                    # 平均高低点差
                    avg_high_low = np.mean(highs[-window:] - lows[-window:])
                    features['avg_high_low'] = avg_high_low

                    # 当前高低点差
                    current_high_low = highs[-1] - lows[-1]
                    features['current_high_low'] = current_high_low
                else:
                    features['avg_high_low'] = 0.0
                    features['current_high_low'] = 0.0

        except Exception as e:
            logger.error(f"环境特征提取失败: {e}")
            # 返回默认特征
            features = {
                'trend_return': 0.0,
                'volatility': 0.0,
                'avg_volume': 0.0,
                'volume_change': 0.0,
                'price_position': 0.5,
                'avg_high_low': 0.0,
                'current_high_low': 0.0,
            }

        return features

    def identify_market_environment(
        self,
        data: pd.DataFrame,
        window: int = None
    ) -> MarketEnvironment:
        """识别市场环境

        基于价格数据和技术指标识别当前市场环境类型�?
        Args:
            data: 包含OHLCV数据的DataFrame，必须包�?close'�?            window: 分析窗口期，如果为None则使用配置中的默认�?
        Returns:
            MarketEnvironment: 识别出的市场环境类型

        Raises:
            ValueError: 当数据格式不正确或缺少必要列�?        """
        if data.empty:
            raise ValueError("输入数据不能为空")

        if 'close' not in data.columns:
            raise ValueError("数据必须包含'close'�?)

        window = window or 20

        if len(data) < window:
            logger.warning(f"数据长度({len(data)})小于分析窗口({window})，使用全部数�?)
            window = len(data)

        try:
            # 提取环境特征
            features = self.get_environment_features(data, window)

            # 基于特征判断环境类型
            environment = self._classify_environment(features)

            logger.info(f"识别市场环境: {environment.value}, 特征: {features}")
            return environment

        except Exception as e:
            logger.error(f"市场环境识别失败: {e}")
            # 返回默认环境类型
            return MarketEnvironment.SIDEWAYS_MARKET

    def _classify_environment(self, features: dict[str, float]) -> MarketEnvironment:
        """基于特征分类环境类型

        Args:
            features: 环境特征字典

        Returns:
            MarketEnvironment: 分类结果
        """
        trend_return = features.get('trend_return', 0.0)
        volatility = features.get('volatility', 0.0)

        # 优先判断波动率环�?        if volatility > 0.02:
            return MarketEnvironment.HIGH_VOLATILITY
        elif volatility < 0.005:
            return MarketEnvironment.LOW_VOLATILITY

        # 其次判断趋势环境
        if trend_return > 0.05:
            return MarketEnvironment.BULL_MARKET
        elif trend_return < -0.05:
            return MarketEnvironment.BEAR_MARKET
        else:
            return MarketEnvironment.SIDEWAYS_MARKET

    def is_model_trained(self) -> bool:
        """检查模型是否已训练"""
        return self._is_model_loaded and self.ml_model.is_trained

    # 私有方法

    def _try_load_existing_model(self) -> None:
        """尝试加载已有模型"""
        try:
            model_path = self._get_model_path()
            if model_path.exists():
                self.load_model(str(model_path))
                logger.info("成功加载已有模型")
        except Exception as e:
            logger.warning(f"加载已有模型失败: {e}")

    def _get_model_path(self) -> Path:
        """获取模型保存路径"""
        model_dir = Path(self.config.model_save_dir)
        model_dir.mkdir(parents=True, exist_ok=True)
        return model_dir / f"market_env_model_{self.config.model_version}.pkl"

    def _generate_cache_key(self, input_contract: MarketEnvJudgeInputContract) -> str:
        """生成缓存�?""
        # 简化实现，使用数据的哈希�?        key_parts = [
            str(hash(tuple(input_contract.index_data.iloc[-1]))),
        ]

        if input_contract.concept_data is not None:
            key_parts.append(str(hash(tuple(input_contract.concept_data.iloc[-1]))))

        return "_".join(key_parts)

    def _predict_with_model(self, features: MarketStateFeatures) -> dict[str, Any]:
        """使用模型进行预测"""
        start_time = datetime.now()

        # 准备特征数组
        feature_array = self._features_to_array(features)

        # 模型预测
        cluster_labels, transformer_probs = self.ml_model.predict(feature_array)

        # 解析结果
        environment = self._map_cluster_to_environment(cluster_labels[-1])
        confidence = float(np.max(transformer_probs[-1]))

        # 构建概率分布
        probability_distribution = self._build_probability_distribution(transformer_probs[-1])

        # 分析波动性和趋势
        volatility_state = self._analyze_volatility_state(features)
        trend_direction, trend_strength = self._analyze_trend(features)

        processing_time = (datetime.now() - start_time).total_seconds() * 1000

        return {
            'environment': environment,
            'confidence': confidence,
            'probability_distribution': probability_distribution,
            'volatility_state': volatility_state,
            'trend_direction': trend_direction,
            'trend_strength': trend_strength,
            'features': self._features_to_dict(features),
            'processing_time_ms': processing_time,
        }

    def _fallback_prediction(self, features: MarketStateFeatures) -> dict[str, Any]:
        """回退预测策略"""
        logger.warning("使用回退预测策略")

        # 基于技术指标的简单规�?        tech_indicators = features.technical_indicators
        vol_metrics = features.volatility_metrics

        # 判断趋势
        trend_direction = TrendDirection.NEUTRAL
        trend_strength = 0.0

        if 'ma_cross_signal' in tech_indicators:
            if tech_indicators['ma_cross_signal'] > 0:
                trend_direction = TrendDirection.UPWARD
                trend_strength = min(abs(tech_indicators.get('ma_divergence', 0)) * 10, 1.0)
            elif tech_indicators['ma_cross_signal'] < 0:
                trend_direction = TrendDirection.DOWNWARD
                trend_strength = min(abs(tech_indicators.get('ma_divergence', 0)) * 10, 1.0)

        # 判断波动�?        volatility_state = VolatilityState.MEDIUM
        if 'historical_volatility' in vol_metrics:
            vol = vol_metrics['historical_volatility']
            if vol > 0.3:
                volatility_state = VolatilityState.HIGH
            elif vol < 0.1:
                volatility_state = VolatilityState.LOW

        # 判断市场环境
        environment = MarketEnvironment.NEUTRAL
        if (trend_direction == TrendDirection.UPWARD and
            volatility_state != VolatilityState.HIGH):
            environment = MarketEnvironment.TREND_UP
        elif (trend_direction == TrendDirection.DOWNWARD and
              volatility_state != VolatilityState.HIGH):
            environment = MarketEnvironment.TREND_DOWN
        elif volatility_state == VolatilityState.HIGH:
            environment = MarketEnvironment.VOLATILE

        # 构建概率分布
        probability_distribution = {env: 0.2 for env in MarketEnvironment}
        probability_distribution[environment] = 0.6

        return {
            'environment': environment,
            'confidence': self.config.fallback_confidence_threshold,
            'probability_distribution': probability_distribution,
            'volatility_state': volatility_state,
            'trend_direction': trend_direction,
            'trend_strength': trend_strength,
            'features': self._features_to_dict(features),
            'processing_time_ms': 0.0,
        }

    def _calculate_trader_adaptation(
        self,
        trader_type: TraderType,
        market_state: MarketEnvJudgeOutputContract,
    ) -> float:
        """计算交易员适应性评�?""

        # 交易员类型与市场环境的适应性矩�?        adaptation_matrix = {
            TraderType.TREND_FOLLOWER: {
                MarketEnvironment.TREND_UP: 0.9,
                MarketEnvironment.TREND_DOWN: 0.9,
                MarketEnvironment.VOLATILE: 0.3,
                MarketEnvironment.RANGE_BOUND: 0.4,
                MarketEnvironment.NEUTRAL: 0.5,
            },
            TraderType.MEAN_REVERTER: {
                MarketEnvironment.TREND_UP: 0.3,
                MarketEnvironment.TREND_DOWN: 0.3,
                MarketEnvironment.VOLATILE: 0.7,
                MarketEnvironment.RANGE_BOUND: 0.9,
                MarketEnvironment.NEUTRAL: 0.6,
            },
            TraderType.MOMENTUM: {
                MarketEnvironment.TREND_UP: 0.8,
                MarketEnvironment.TREND_DOWN: 0.8,
                MarketEnvironment.VOLATILE: 0.9,
                MarketEnvironment.RANGE_BOUND: 0.2,
                MarketEnvironment.NEUTRAL: 0.4,
            },
            TraderType.CONTRARIAN: {
                MarketEnvironment.TREND_UP: 0.4,
                MarketEnvironment.TREND_DOWN: 0.4,
                MarketEnvironment.VOLATILE: 0.8,
                MarketEnvironment.RANGE_BOUND: 0.7,
                MarketEnvironment.NEUTRAL: 0.6,
            },
            TraderType.BALANCED: {
                MarketEnvironment.TREND_UP: 0.7,
                MarketEnvironment.TREND_DOWN: 0.7,
                MarketEnvironment.VOLATILE: 0.6,
                MarketEnvironment.RANGE_BOUND: 0.7,
                MarketEnvironment.NEUTRAL: 0.8,
            },
        }

        base_score = adaptation_matrix.get(trader_type, {}).get(
            market_state.environment, 0.5
        )

        # 根据置信度调�?        confidence_adjustment = (market_state.confidence - 0.5) * 0.2

        # 根据波动性调�?        volatility_adjustment = 0.0
        if market_state.volatility_state == VolatilityState.HIGH:
            volatility_adjustment = -0.1 if trader_type in [TraderType.TREND_FOLLOWER] else 0.1

        final_score = base_score + confidence_adjustment + volatility_adjustment

        return max(0.0, min(1.0, final_score))

    def _calculate_performance_expectation(
        self,
        trader_type: TraderType,
        market_state: MarketEnvJudgeOutputContract,
        adaptation_score: float,
    ) -> float:
        """计算预期表现"""

        # 基础预期表现
        base_performance = (adaptation_score - 0.5) * 2  # 转换到[-1, 1]范围

        # 根据趋势强度调整
        trend_adjustment = market_state.trend_strength * 0.3
        if trader_type == TraderType.CONTRARIAN:
            trend_adjustment *= -1

        final_performance = base_performance + trend_adjustment

        return max(-1.0, min(1.0, final_performance))

    def _assess_risk_level(self, market_state: MarketEnvJudgeOutputContract) -> str:
        """评估风险等级"""

        risk_score = 0.0

        # 波动性风�?        if market_state.volatility_state == VolatilityState.HIGH:
            risk_score += 0.4
        elif market_state.volatility_state == VolatilityState.LOW:
            risk_score += 0.1
        else:
            risk_score += 0.2

        # 置信度风险（置信度低则风险高�?        risk_score += (1 - market_state.confidence) * 0.3

        # 趋势强度风险
        risk_score += abs(market_state.trend_strength) * 0.3

        if risk_score < 0.3:
            return "low"
        elif risk_score < 0.7:
            return "medium"
        else:
            return "high"

    def _recommend_position_size(
        self,
        trader_type: TraderType,
        market_state: MarketEnvJudgeOutputContract,
        adaptation_score: float,
    ) -> float:
        """建议仓位大小"""

        # 基础仓位
        base_position = adaptation_score * 0.8  # 最�?0%仓位

        # 根据置信度调�?        confidence_adjustment = market_state.confidence * 0.2

        # 根据波动性调�?        volatility_adjustment = 0.0
        if market_state.volatility_state == VolatilityState.HIGH:
            volatility_adjustment = -0.2
        elif market_state.volatility_state == VolatilityState.LOW:
            volatility_adjustment = 0.1

        final_position = base_position + confidence_adjustment + volatility_adjustment

        return max(0.1, min(1.0, final_position))

    def _calculate_concept_heat_score(self, concept_row: pd.Series) -> float:
        """计算概念热度得分"""

        # 涨跌幅权�?        price_score = concept_row['pct_chg'] * 0.6

        # 成交量权重（需要相对排名）
        volume_score = 0.0  # 简化实�?
        # 综合得分
        heat_score = price_score + volume_score

        return max(0.0, heat_score)

    def _determine_heat_level(self, heat_score: float) -> str:
        """确定热度等级"""
        if heat_score > 5.0:
            return "high"
        elif heat_score > 2.0:
            return "medium"
        else:
            return "low"

    def _calculate_volume_rank(self, concept_row: pd.Series, all_concepts: pd.DataFrame) -> float:
        """计算成交量排�?""
        volume = concept_row['volume']
        all_volumes = all_concepts['volume'].sort_values(ascending=False)
        rank = (all_volumes > volume).sum() / len(all_volumes)
        return 1.0 - rank  # 转换为排名（1为最高）

    def _determine_trend_signal(self, concept_row: pd.Series) -> str:
        """判断趋势信号"""
        pct_chg = concept_row['pct_chg']

        if pct_chg > 3.0:
            return "bullish"
        elif pct_chg < -3.0:
            return "bearish"
        else:
            return "neutral"

    def _prepare_training_features(self, training_data: pd.DataFrame) -> np.ndarray:
        """准备训练特征"""
        # 简化实现，实际应该根据数据格式进行特征提取
        return training_data.select_dtypes(include=[np.number]).fillna(0).values

    def _prepare_training_labels(self, labels: pd.DataFrame) -> np.ndarray:
        """准备训练标签"""
        return labels.values.flatten()

    def _features_to_array(
        self, features: MarketStateFeatures | UnifiedMarketFeatures
    ) -> np.ndarray:
        """将特征转换为数组 - 支持统一特征和传统特�?""

        if isinstance(features, UnifiedMarketFeatures):
            # 处理统一特征
            all_features = {}

            # 合并所有特征字�?            if features.technical_indicators:
                all_features.update(features.technical_indicators)
            if features.volatility_metrics:
                all_features.update(features.volatility_metrics)
            if features.volume_metrics:
                all_features.update(features.volume_metrics)
            if features.concept_heat_metrics:
                all_features.update(features.concept_heat_metrics)
            if features.macro_indicators:
                all_features.update(features.macro_indicators)
            if features.industry_metrics:
                all_features.update(features.industry_metrics)

            # 添加新特�?            if features.news_sentiment_score is not None:
                all_features['news_sentiment'] = features.news_sentiment_score
            if features.policy_impact_score is not None:
                all_features['policy_impact'] = features.policy_impact_score
            if features.concept_rotation_strength is not None:
                all_features['concept_rotation_strength'] = features.concept_rotation_strength
            if features.concept_concentration is not None:
                all_features['concept_concentration'] = features.concept_concentration

        else:
            # 处理传统特征
            all_features = {}
            all_features.update(features.technical_indicators)
            all_features.update(features.volatility_metrics)
            all_features.update(features.volume_metrics)
            all_features.update(features.concept_heat_metrics)
            all_features.update(features.macro_indicators)
            all_features.update(features.industry_metrics)

        # 确保特征顺序一�?        if self.feature_engineer:
            feature_names = self.feature_engineer.get_all_feature_names()
        else:
            # 对于统一特征，使用固定的特征名称顺序
            feature_names = sorted(all_features.keys())

        feature_values = [all_features.get(name, 0.0) for name in feature_names]

        return np.array([feature_values])

    def _features_to_dict(
        self, features: MarketStateFeatures | UnifiedMarketFeatures
    ) -> dict[str, float]:
        """将特征转换为字典 - 支持统一特征和传统特�?""

        if isinstance(features, UnifiedMarketFeatures):
            # 处理统一特征
            all_features = {}

            if features.technical_indicators:
                all_features.update(features.technical_indicators)
            if features.volatility_metrics:
                all_features.update(features.volatility_metrics)
            if features.volume_metrics:
                all_features.update(features.volume_metrics)
            if features.concept_heat_metrics:
                all_features.update(features.concept_heat_metrics)
            if features.macro_indicators:
                all_features.update(features.macro_indicators)
            if features.industry_metrics:
                all_features.update(features.industry_metrics)

            # 添加新特�?            if features.news_sentiment_score is not None:
                all_features['news_sentiment'] = features.news_sentiment_score
            if features.policy_impact_score is not None:
                all_features['policy_impact'] = features.policy_impact_score
            if features.concept_rotation_strength is not None:
                all_features['concept_rotation_strength'] = features.concept_rotation_strength
            if features.concept_concentration is not None:
                all_features['concept_concentration'] = features.concept_concentration

        else:
            # 处理传统特征
            all_features = {}
            all_features.update(features.technical_indicators)
            all_features.update(features.volatility_metrics)
            all_features.update(features.volume_metrics)
            all_features.update(features.concept_heat_metrics)
            all_features.update(features.macro_indicators)
            all_features.update(features.industry_metrics)

        return all_features

    def _map_cluster_to_environment(self, cluster_label: int) -> MarketEnvironment:
        """将聚类标签映射到市场环境"""
        if hasattr(self.ml_model, 'label_mapping') and self.ml_model.label_mapping:
            return self.ml_model.label_mapping.get(cluster_label, MarketEnvironment.NEUTRAL)
        else:
            # 默认映射
            environments = list(MarketEnvironment)
            return environments[cluster_label % len(environments)]

    def _build_probability_distribution(self, probs: np.ndarray) -> dict[MarketEnvironment, float]:
        """构建概率分布"""
        environments = list(MarketEnvironment)
        distribution = {}

        for i, env in enumerate(environments):
            if i < len(probs):
                distribution[env] = float(probs[i])
            else:
                distribution[env] = 0.0

        return distribution

    def _analyze_volatility_state(
        self, features: MarketStateFeatures | UnifiedMarketFeatures
    ) -> VolatilityState:
        """分析波动性状�?- 支持统一特征和传统特�?""

        if isinstance(features, UnifiedMarketFeatures):
            vol_metrics = features.volatility_metrics or {}
        else:
            vol_metrics = features.volatility_metrics

        if 'historical_volatility' in vol_metrics:
            vol = vol_metrics['historical_volatility']
            if vol > 0.3:
                return VolatilityState.HIGH
            elif vol < 0.1:
                return VolatilityState.LOW
            else:
                return VolatilityState.MEDIUM

        return VolatilityState.MEDIUM

    def _analyze_trend(
        self, features: MarketStateFeatures | UnifiedMarketFeatures
    ) -> tuple[TrendDirection, float]:
        """分析趋势 - 支持统一特征和传统特�?""

        if isinstance(features, UnifiedMarketFeatures):
            tech_indicators = features.technical_indicators or {}
        else:
            tech_indicators = features.technical_indicators

        direction = TrendDirection.NEUTRAL
        strength = 0.0

        if 'ma_cross_signal' in tech_indicators:
            signal = tech_indicators['ma_cross_signal']
            if signal > 0:
                direction = TrendDirection.UPWARD
            elif signal < 0:
                direction = TrendDirection.DOWNWARD

        if 'ma_divergence' in tech_indicators:
            strength = min(abs(tech_indicators['ma_divergence']) * 10, 1.0)

        return direction, strength

    def _get_default_output(self, timestamp: datetime) -> MarketEnvJudgeOutputContract:
        """获取默认输出"""
        # 创建均匀分布的概率分�?        env_count = len(MarketEnvironment)
        prob_per_env = 1.0 / env_count

        return MarketEnvJudgeOutputContract(
            environment=MarketEnvironment.NEUTRAL,
            confidence=0.5,
            probability_distribution={env: prob_per_env for env in MarketEnvironment},
            volatility_state=VolatilityState.MEDIUM,
            trend_direction=TrendDirection.SIDEWAYS,
            trend_strength=0.0,
            timestamp=timestamp,
        )
