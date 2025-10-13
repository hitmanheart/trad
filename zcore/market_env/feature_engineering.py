#!/usr/bin/env python3
"""市场环境特征工程模块 - ZCore层
实现市场环境判断所需的特征提取、预处理和特征选择功能
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd
from loguru import logger

from share.types.market_environment_types import (
    FeatureCacheConfig,
    MarketStateFeatures,
    UnifiedMarketFeatures,
)

logger = logging.getLogger(__name__)


@dataclass
class FeatureConfig:
    """特征工程配置"""

    # 技术指标参数
    ma_short_period: int = 5            # 短期均线周期
    ma_long_period: int = 20            # 长期均线周期
    rsi_period: int = 14                # RSI周期
    macd_fast: int = 12                 # MACD快线
    macd_slow: int = 26                 # MACD慢线
    macd_signal: int = 9                # MACD信号线

    # 波动率参数
    volatility_window: int = 20         # 波动率计算窗口
    parkinson_window: int = 20          # Parkinson波动率窗口

    # 成交量参数
    volume_ma_period: int = 20          # 成交量均线周期
    volume_ratio_threshold: float = 1.5 # 放量阈值

    # 概念板块参数
    concept_top_n: int = 10             # 热门概念数量
    concept_heat_window: int = 5        # 概念热度计算窗口

    # 特征选择参数
    feature_selection_threshold: float = 0.05  # 特征重要性阈值
    max_features: int = 50              # 最大特征数量


class IFeatureExtractor(ABC):
    """特征提取器接口"""

    @abstractmethod
    def extract_features(self, data: pd.DataFrame) -> dict[str, float]:
        """提取特征"""

    @abstractmethod
    def get_feature_names(self) -> list[str]:
        """获取特征名称列表"""


class TechnicalIndicatorExtractor(IFeatureExtractor):
    """技术指标特征提取器"""

    def __init__(self, config: FeatureConfig):
        self.config = config

    def extract_features(self, data: pd.DataFrame) -> dict[str, float]:
        """提取技术指标特征"""
        features = {}

        if len(data) < max(self.config.ma_long_period, self.config.rsi_period):
            logger.warning("数据长度不足，无法计算技术指标")
            return self._get_default_features()

        try:
            # 移动平均线特征
            ma_features = self._extract_ma_features(data)
            features.update(ma_features)

            # RSI特征
            rsi_features = self._extract_rsi_features(data)
            features.update(rsi_features)

            # MACD特征
            macd_features = self._extract_macd_features(data)
            features.update(macd_features)

            # 价格动量特征
            momentum_features = self._extract_momentum_features(data)
            features.update(momentum_features)

        except Exception as e:
            logger.error(f"技术指标特征提取失败: {e}")
            return self._get_default_features()

        return features

    def _extract_ma_features(self, data: pd.DataFrame) -> dict[str, float]:
        """提取移动平均线特征"""
        close = data["close"]

        ma_short = close.rolling(window=self.config.ma_short_period).mean()
        ma_long = close.rolling(window=self.config.ma_long_period).mean()

        current_price = close.iloc[-1]
        current_ma_short = ma_short.iloc[-1]
        current_ma_long = ma_long.iloc[-1]

        return {
            "ma_short_ratio": current_price / current_ma_short - 1,
            "ma_long_ratio": current_price / current_ma_long - 1,
            "ma_cross_signal": 1 if current_ma_short > current_ma_long else -1,
            "ma_divergence": (current_ma_short - current_ma_long) / current_ma_long,
        }

    def _extract_rsi_features(self, data: pd.DataFrame) -> dict[str, float]:
        """提取RSI特征"""
        close = data["close"]
        delta = close.diff()

        gain = (delta.where(delta > 0, 0)).rolling(window=self.config.rsi_period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=self.config.rsi_period).mean()

        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))

        current_rsi = rsi.iloc[-1]

        return {
            "rsi": current_rsi,
            "rsi_overbought": 1 if current_rsi > 70 else 0,
            "rsi_oversold": 1 if current_rsi < 30 else 0,
            "rsi_momentum": current_rsi - rsi.iloc[-2] if len(rsi) > 1 else 0,
        }

    def _extract_macd_features(self, data: pd.DataFrame) -> dict[str, float]:
        """提取MACD特征"""
        close = data["close"]

        ema_fast = close.ewm(span=self.config.macd_fast).mean()
        ema_slow = close.ewm(span=self.config.macd_slow).mean()

        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=self.config.macd_signal).mean()
        histogram = macd_line - signal_line

        return {
            "macd_line": macd_line.iloc[-1],
            "macd_signal": signal_line.iloc[-1],
            "macd_histogram": histogram.iloc[-1],
            "macd_cross_signal": 1 if macd_line.iloc[-1] > signal_line.iloc[-1] else -1,
        }

    def _extract_momentum_features(self, data: pd.DataFrame) -> dict[str, float]:
        """提取价格动量特征"""
        close = data["close"]

        # 不同周期的收益率
        returns_1d = close.pct_change(1).iloc[-1]
        returns_3d = close.pct_change(3).iloc[-1] if len(close) > 3 else 0
        returns_5d = close.pct_change(5).iloc[-1] if len(close) > 5 else 0
        returns_10d = close.pct_change(10).iloc[-1] if len(close) > 10 else 0

        return {
            "returns_1d": returns_1d,
            "returns_3d": returns_3d,
            "returns_5d": returns_5d,
            "returns_10d": returns_10d,
            "momentum_acceleration": returns_1d - returns_3d,
        }

    def _get_default_features(self) -> dict[str, float]:
        """获取默认特征值"""
        return dict.fromkeys(self.get_feature_names(), 0.0)

    def get_feature_names(self) -> list[str]:
        """获取特征名称列表"""
        return [
            "ma_short_ratio", "ma_long_ratio", "ma_cross_signal", "ma_divergence",
            "rsi", "rsi_overbought", "rsi_oversold", "rsi_momentum",
            "macd_line", "macd_signal", "macd_histogram", "macd_cross_signal",
            "returns_1d", "returns_3d", "returns_5d", "returns_10d", "momentum_acceleration",
        ]


class VolatilityExtractor(IFeatureExtractor):
    """波动率特征提取器"""

    def __init__(self, config: FeatureConfig):
        self.config = config

    def extract_features(self, data: pd.DataFrame) -> dict[str, float]:
        """提取波动率特征"""
        features = {}

        if len(data) < self.config.volatility_window:
            logger.warning("数据长度不足，无法计算波动率")
            return self._get_default_features()

        try:
            # 历史波动率
            historical_vol = self._calculate_historical_volatility(data)
            features["historical_volatility"] = historical_vol

            # Parkinson波动率
            parkinson_vol = self._calculate_parkinson_volatility(data)
            features["parkinson_volatility"] = parkinson_vol

            # 波动率比率
            features["volatility ratio"] = (
                parkinson_vol / historical_vol
                if historical_vol > 0 else 1
            )

            # 波动率趋势
            vol_trend = self._calculate_volatility_trend(data)
            features["volatility_trend"] = vol_trend

            # 波动率分位数
            vol_percentile = self._calculate_volatility_percentile(data)
            features["volatility_percentile"] = vol_percentile

        except Exception as e:
            logger.error(f"波动率特征提取失败: {e}")
            return self._get_default_features()

        return features

    def _calculate_historical_volatility(self, data: pd.DataFrame) -> float:
        """计算历史波动率"""
        returns = data["close"].pct_change().dropna()
        return returns.rolling(window=self.config.volatility_window).std().iloc[-1] * np.sqrt(252)

    def _calculate_parkinson_volatility(self, data: pd.DataFrame) -> float:
        """计算Parkinson波动率"""
        high = data["high"]
        low = data["low"]

        parkinson_estimator = np.log(high / low) ** 2
        parkinson_vol = np.sqrt(
            parkinson_estimator.rolling(window=self.config.parkinson_window)
            .mean().iloc[-1] * 252 / (4 * np.log(2)),
        )

        return parkinson_vol

    def _calculate_volatility_trend(self, data: pd.DataFrame) -> float:
        """计算波动率趋势"""
        returns = data["close"].pct_change().dropna()
        vol_series = returns.rolling(window=self.config.volatility_window).std()

        if len(vol_series) < 2:
            return 0

        return (vol_series.iloc[-1] - vol_series.iloc[-2]) / vol_series.iloc[-2]

    def _calculate_volatility_percentile(self, data: pd.DataFrame) -> float:
        """计算波动率分位数"""
        returns = data["close"].pct_change().dropna()
        vol_series = returns.rolling(window=self.config.volatility_window).std()

        current_vol = vol_series.iloc[-1]
        historical_vols = vol_series.dropna()

        if len(historical_vols) == 0:
            return 0.5

        return (historical_vols < current_vol).mean()

    def _get_default_features(self) -> dict[str, float]:
        """获取默认特征值"""
        return dict.fromkeys(self.get_feature_names(), 0.0)

    def get_feature_names(self) -> list[str]:
        """获取特征名称列表"""
        return [
            "historical_volatility", "parkinson_volatility", "volatility_ratio",
            "volatility_trend", "volatility_percentile",
        ]


class VolumeExtractor(IFeatureExtractor):
    """成交量特征提取器"""

    def __init__(self, config: FeatureConfig):
        self.config = config

    def extract_features(self, data: pd.DataFrame) -> dict[str, float]:
        """提取成交量特征"""
        features = {}

        if len(data) < self.config.volume_ma_period:
            logger.warning("数据长度不足，无法计算成交量特征")
            return self._get_default_features()

        try:
            volume = data["volume"]

            # 成交量均线
            volume_ma = volume.rolling(window=self.config.volume_ma_period).mean()
            current_volume = volume.iloc[-1]
            current_volume_ma = volume_ma.iloc[-1]

            features["volume_ratio"] = (
                current_volume / current_volume_ma
                if current_volume_ma > 0 else 1
            )
            features["volume_surge"] = (
                1 if features["volume_ratio"] > self.config.volume_ratio_threshold else 0
            )

            # 成交量趋势
            volume_trend = self._calculate_volume_trend(data)
            features["volume_trend"] = volume_trend

            # 价量关系
            price_volume_corr = self._calculate_price_volume_correlation(data)
            features["price_volume_correlation"] = price_volume_corr

        except Exception as e:
            logger.error(f"成交量特征提取失败: {e}")
            return self._get_default_features()

        return features

    def _calculate_volume_trend(self, data: pd.DataFrame) -> float:
        """计算成交量趋势"""
        volume = data["volume"]
        volume_ma = volume.rolling(window=self.config.volume_ma_period).mean()

        if len(volume_ma) < 2:
            return 0

        return (volume_ma.iloc[-1] - volume_ma.iloc[-2]) / volume_ma.iloc[-2]

    def _calculate_price_volume_correlation(self, data: pd.DataFrame) -> float:
        """计算价量相关性"""
        returns = data["close"].pct_change()
        volume_change = data["volume"].pct_change()

        correlation = (
            returns.rolling(window=self.config.volume_ma_period)
            .corr(volume_change).iloc[-1]
        )

        return correlation if not np.isnan(correlation) else 0

    def _get_default_features(self) -> dict[str, float]:
        """获取默认特征值"""
        return dict.fromkeys(self.get_feature_names(), 0.0)

    def get_feature_names(self) -> list[str]:
        """获取特征名称列表"""
        return [
            "volume_ratio", "volume_surge", "volume_trend", "price_volume_correlation",
        ]


class ConceptHeatExtractor(IFeatureExtractor):
    """概念热度特征提取器"""

    def __init__(self, config: FeatureConfig):
        self.config = config

    def extract_features(self, data: pd.DataFrame) -> dict[str, float]:
        """提取概念热度特征"""
        # 重命名参数以匹配基类方法签名
        concept_data = data
        features = {}

        if concept_data is None or concept_data.empty:
            logger.warning("概念数据为空，无法计算概念热度特征")
            return self._get_default_features()

        try:
            # 热门概念数量
            hot_concepts = self._count_hot_concepts(concept_data)
            features["hot_concept_count"] = hot_concepts

            # 概念涨跌分布
            concept_distribution = self._calculate_concept_distribution(concept_data)
            features.update(concept_distribution)

            # 概念轮动强度
            rotation_strength = self._calculate_rotation_strength(concept_data)
            features["concept_rotation_strength"] = rotation_strength

            # 概念集中度
            concentration = self._calculate_concept_concentration(concept_data)
            features["concept_concentration"] = concentration

        except Exception as e:
            logger.error(f"概念热度特征提取失败: {e}")
            return self._get_default_features()

        return features

    def _count_hot_concepts(self, concept_data: pd.DataFrame) -> float:
        """统计热门概念数量"""
        # 按涨跌幅排序，取前N个作为热门概念
        hot_threshold = concept_data["pct_chg"].quantile(0.8)
        hot_count = (concept_data["pct_chg"] > hot_threshold).sum()

        return min(hot_count, self.config.concept_top_n)

    def _calculate_concept_distribution(self, concept_data: pd.DataFrame) -> dict[str, float]:
        """计算概念涨跌分布"""
        pct_chg = concept_data["pct_chg"]

        return {
            "concept_up_ratio": (pct_chg > 0).mean(),
            "concept_down_ratio": (pct_chg < 0).mean(),
            "concept_avg_change": pct_chg.mean(),
            "concept_change_std": pct_chg.std(),
        }

    def _calculate_rotation_strength(self, concept_data: pd.DataFrame) -> float:
        """计算概念轮动强度"""
        # 使用涨跌幅的标准差作为轮动强度的代理指标
        return concept_data["pct_chg"].std()

    def _calculate_concept_concentration(self, concept_data: pd.DataFrame) -> float:
        """计算概念集中度（基尼系数）"""
        pct_chg = concept_data["pct_chg"].abs().sort_values()
        n = len(pct_chg)

        if n == 0:
            return 0

        cumsum = pct_chg.cumsum()
        gini = (2 * np.arange(1, n + 1) - n - 1) * pct_chg
        gini = gini.sum() / (n * cumsum.iloc[-1])

        return gini if not np.isnan(gini) else 0

    def _get_default_features(self) -> dict[str, float]:
        """获取默认特征值"""
        return dict.fromkeys(self.get_feature_names(), 0.0)

    def get_feature_names(self) -> list[str]:
        """获取特征名称列表"""
        return [
            "hot_concept_count", "concept_up_ratio", "concept_down_ratio",
            "concept_avg_change", "concept_change_std", "concept_rotation_strength",
            "concept_concentration",
        ]


class UnifiedMarketFeatureEngineer:
    """统一市场特征工程主类 - 支持所有市场环境特征的提取、缓存和管理"""

    def __init__(self, config: FeatureConfig | None = None, cache_config: FeatureCacheConfig | None = None):
        self.config = config or FeatureConfig()
        self.cache_config = cache_config or FeatureCacheConfig()

        # 初始化特征提取器
        self.technical_extractor = TechnicalIndicatorExtractor(self.config)
        self.volatility_extractor = VolatilityExtractor(self.config)
        self.volume_extractor = VolumeExtractor(self.config)
        self.concept_extractor = ConceptHeatExtractor(self.config)
        # 注意：这里没有初始化macro_extractor和industry_extractor，因为它们是通过内部方法实现的

        # 初始化缓存
        self._feature_cache: dict[str, UnifiedMarketFeatures] = {}
        self._cache_timestamps: dict[str, datetime] = {}

    def extract_unified_features(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
        news_sentiment_score: float | None = None,
        policy_impact_score: float | None = None,
        timestamp: datetime | None = None,
    ) -> UnifiedMarketFeatures:
        """提取统一标准化特征"""
        timestamp = timestamp or datetime.now()

        # 检查缓存
        cache_key = self._generate_cache_key(
            index_data, concept_data, macro_data, industry_data, timestamp,
        )
        if self.cache_config.enable_cache and cache_key in self._feature_cache:
            cached_features = self._feature_cache[cache_key]
            cache_time = self._cache_timestamps[cache_key]
            cache_age = (timestamp - cache_time).total_seconds() / 60  # 转换为分钟

            if cache_age < self.cache_config.cache_ttl_minutes:
                logger.debug(f"使用缓存特征，缓存年龄: {cache_age:.1f}分钟")
                return cached_features

        # 数据完整性检查
        data_completeness = {
            "index": index_data is not None and not index_data.empty,
            "concept": concept_data is not None and not concept_data.empty,
            "macro": macro_data is not None and not macro_data.empty,
            "industry": industry_data is not None and not industry_data.empty,
            "news": news_sentiment_score is not None,
        }

        # 提取基础特征
        technical_features = self.technical_extractor.extract_features(index_data)
        volatility_features = self.volatility_extractor.extract_features(index_data)
        volume_features = self.volume_extractor.extract_features(index_data)

        # 初始化特征变量
        concept_features = {}
        macro_features = {}
        industry_features = {}

        # 提取概念特征（如果有）
        if concept_data is not None and not concept_data.empty:
            concept_features = self.concept_extractor.extract_features(concept_data)

        # 提取宏观特征（如果有）
        if macro_data is not None and not macro_data.empty:
            macro_features = self._extract_macro_features(macro_data)

        # 提取行业特征（如果有）
        if industry_data is not None and not industry_data.empty:
            industry_features = self._extract_industry_features(industry_data)

        return UnifiedMarketFeatures(
            technical_indicators=technical_features,
            volatility_metrics=volatility_features,
            volume_metrics=volume_features,
            concept_heat_metrics=concept_features,
            macro_indicators=macro_features,
            industry_metrics=industry_features,
            timestamp=datetime.now(),
            data_completeness={
                "technical": True,
                "volatility": True,
                "volume": True,
                "concept": concept_data is not None,
                "macro": macro_data is not None,
                "industry": industry_data is not None,
            }
        )

    def _generate_cache_key(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None,
        macro_data: pd.DataFrame | None,
        industry_data: pd.DataFrame | None,
        timestamp: datetime,
    ) -> str:
        """生成缓存键"""
        # 使用数据的哈希值和时间戳生成缓存键
        index_hash = hash(str(index_data.iloc[-1].to_dict()) if not index_data.empty else "empty")
        concept_hash = hash(
            str(concept_data.iloc[-1].to_dict())
            if concept_data is not None and not concept_data.empty else "empty",
        )

        # 按分钟级别缓存
        time_key = timestamp.strftime("%Y%m%d_%H%M")

        return f"features_{index_hash}_{concept_hash}_{time_key}"

    def _cache_features(self, cache_key: str, features: UnifiedMarketFeatures, timestamp: datetime):
        """缓存特征"""
        # 清理过期缓存
        self._cleanup_expired_cache(timestamp)

        # 限制缓存大小
        if len(self._feature_cache) >= self.cache_config.max_cache_size:
            # 删除最旧的缓存项
            oldest_key = min(self._cache_timestamps.keys(), key=lambda k: self._cache_timestamps[k])
            del self._feature_cache[oldest_key]
            del self._cache_timestamps[oldest_key]

        self._feature_cache[cache_key] = features
        self._cache_timestamps[cache_key] = timestamp

    def _cleanup_expired_cache(self, current_time: datetime):
        """清理过期缓存"""
        expired_keys = []
        for key, cache_time in self._cache_timestamps.items():
            cache_age = (current_time - cache_time).total_seconds() / 60
            if cache_age > self.cache_config.cache_ttl_minutes:
                expired_keys.append(key)

        for key in expired_keys:
            del self._feature_cache[key]
            del self._cache_timestamps[key]

    def _calculate_rotation_strength(self, concept_data: pd.DataFrame) -> float:
        """计算概念轮动强度"""
        try:
            return concept_data["pct_chg"].std()
        except Exception as e:
            logger.error(f"计算轮动强度失败: {e}")
            return 0.0

    def _calculate_concept_concentration(self, concept_data: pd.DataFrame) -> float:
        """计算概念集中度（基尼系数）"""
        try:
            pct_chg = concept_data["pct_chg"].abs().sort_values()
            n = len(pct_chg)

            if n == 0:
                return 0

            cumsum = pct_chg.cumsum()
            gini = (2 * np.arange(1, n + 1) - n - 1) * pct_chg
            gini = gini.sum() / (n * cumsum.iloc[-1])

            return gini if not np.isnan(gini) else 0
        except Exception as e:
            logger.error(f"计算概念集中度失败: {e}")
            return 0.0

    def _extract_macro_features(self, macro_data: pd.DataFrame) -> dict[str, float]:
        """提取宏观特征"""
        features = {}

        try:
            # 按指标名称分组，取最新值
            for indicator in macro_data["indicator_name"].unique():
                indicator_data = macro_data[macro_data["indicator_name"] == indicator]
                latest_value = indicator_data.iloc[-1]["value"]
                features[f'macro_{indicator.lower().replace(" ", "_")}'] = latest_value
        except Exception as e:
            logger.error(f"宏观特征提取失败: {e}")

        return features

    def _extract_industry_features(self, industry_data: pd.DataFrame) -> dict[str, float]:
        """提取行业特征"""
        features = {}

        try:
            # 行业涨跌分布
            pct_chg = industry_data["pct_chg"]
            features["industry_up_ratio"] = (pct_chg > 0).mean()
            features["industry_avg_change"] = pct_chg.mean()
            features["industry_change_std"] = pct_chg.std()

        except Exception as e:
            logger.error(f"行业特征提取失败: {e}")

        return features

    def get_cache_stats(self) -> dict[str, object]:
        """获取缓存统计信息"""
        # 格式化时间戳，避免行过长
        formatted_timestamps = {}
        for k, v in self._cache_timestamps.items():
            # 直接使用datetime对象的strftime方法
            formatted_timestamps[k] = v.strftime("%Y-%m-%d %H:%M:%S")

        return {
            "cache_size": len(self._feature_cache),
            "cache_keys": list(self._feature_cache.keys()),
            "cache_timestamps": formatted_timestamps,
        }


class MarketFeatureEngineer:
    """市场特征工程主类"""

    def __init__(self, config: FeatureConfig | None = None):
        self.config = config or FeatureConfig()

        # 初始化特征提取器
        self.technical_extractor = TechnicalIndicatorExtractor(self.config)
        self.volatility_extractor = VolatilityExtractor(self.config)
        self.volume_extractor = VolumeExtractor(self.config)
        self.concept_extractor = ConceptHeatExtractor(self.config)

    def _convert_to_int(self, value: float | None) -> int | None:
        """将浮点数转换为整数"""
        if value is None:
            return None
        return int(value)

    def extract_all_features(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
    ) -> MarketStateFeatures:
        """提取所有特征"""
        # 初始化特征变量
        technical_features = {}
        volatility_features = {}
        volume_features = {}
        concept_features = {}
        macro_features = {}
        industry_features = {}

        # 提取技术指标特征
        if index_data is not None and not index_data.empty:
            technical_features = self.technical_extractor.extract_features(index_data)

        # 提取波动率特征
        if index_data is not None and not index_data.empty:
            volatility_features = self.volatility_extractor.extract_features(index_data)

        # 提取成交量特征
        if index_data is not None and not index_data.empty:
            volume_features = self.volume_extractor.extract_features(index_data)

        # 提取概念热度特征
        if concept_data is not None and not concept_data.empty:
            concept_features = self.concept_extractor.extract_features(concept_data)

        # 提取宏观特征（如果有）
        if macro_data is not None and not macro_data.empty:
            macro_features = self._extract_macro_features(macro_data)

        # 提取行业特征（如果有）
        if industry_data is not None and not industry_data.empty:
            industry_features = self._extract_industry_features(industry_data)

        # 分行处理长参数列表，避免行过长
        market_state_features = MarketStateFeatures(
            rsi=technical_features.get("rsi"),
            macd=technical_features.get("macd_line"),
            bollinger_position=technical_features.get("ma_divergence"),
            advance_decline_ratio=volatility_features.get("advance_decline_ratio"),
            new_high_low_ratio=volatility_features.get("new_high_low_ratio"),
            parkinson_volatility=volatility_features.get("parkinson_volatility"),
            realized_volatility=volatility_features.get("realized_volatility"),
            volume_ratio=volume_features.get("volume_ratio"),
            volume_trend=str(volume_features.get("volume_trend")) if volume_features.get("volume_trend") is not None else None,
            concept_heat_avg=concept_features.get("concept_heat_avg") if concept_data is not None else None,
            hot_concept_count=self._convert_to_int(concept_features.get("hot_concept_count")) if concept_data is not None else None,
        )

        return market_state_features

    def _extract_macro_features(self, macro_data: pd.DataFrame) -> dict[str, float]:
        """提取宏观特征"""
        # 简化实现，后续可扩展
        features = {}

        try:
            # 按指标名称分组，取最新值
            for indicator in macro_data["indicator_name"].unique():
                indicator_data = macro_data[macro_data["indicator_name"] == indicator]
                latest_value = indicator_data.iloc[-1]["value"]
                features[f'macro_{indicator.lower().replace(" ", "_")}'] = latest_value
        except Exception as e:
            logger.error(f"宏观特征提取失败: {e}")

        return features

    def _extract_industry_features(self, industry_data: pd.DataFrame) -> dict[str, float]:
        """提取行业特征"""
        # 简化实现，后续可扩展
        features = {}

        try:
            # 行业涨跌分布
            pct_chg = industry_data["pct_chg"]
            features["industry_up_ratio"] = (pct_chg > 0).mean()
            features["industry_avg_change"] = pct_chg.mean()
            features["industry_change_std"] = pct_chg.std()

        except Exception as e:
            logger.error(f"行业特征提取失败: {e}")

        return features

    def get_all_feature_names(self) -> list[str]:
        """获取所有特征名称"""
        all_names = []
        all_names.extend(self.technical_extractor.get_feature_names())
        all_names.extend(self.volatility_extractor.get_feature_names())
        all_names.extend(self.volume_extractor.get_feature_names())
        all_names.extend(self.concept_extractor.get_feature_names())

        return all_names

    def select_features(
        self,
        features: dict[str, float],
        importance_scores: dict[str, float] | None = None,
    ) -> dict[str, float]:
        """特征选择"""
        if importance_scores is None:
            return features

        # 根据重要性分数筛选特征
        selected_features = {}
        sorted_features = sorted(
            importance_scores.items(),
            key=lambda x: x[1],
            reverse=True,
        )

        count = 0
        for feature_name, importance in sorted_features:
            if (importance >= self.config.feature_selection_threshold and
                count < self.config.max_features and
                feature_name in features):
                selected_features[feature_name] = features[feature_name]
                count += 1

        return selected_features
