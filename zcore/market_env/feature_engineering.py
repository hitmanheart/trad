#!/usr/bin/env python3
"""Market environment feature engineering module - ZCore layer
Implements feature extraction, preprocessing and feature selection functionality
required for market environment judgment
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd

from share.types.market_environment_types import (
    FeatureCacheConfig,
    MarketStateFeatures,
    UnifiedMarketFeatures,
)

logger = logging.getLogger(__name__)


@dataclass
class FeatureConfig:
    """Feature engineering configuration"""

    # Technical indicator parameters
    ma_short_period: int = 5  # Short-term MA period
    ma_long_period: int = 20  # Long-term MA period
    rsi_period: int = 14  # RSI period
    macd_fast: int = 12  # MACD fast line
    macd_slow: int = 26  # MACD slow line
    macd_signal: int = 9  # MACD signal line

    # Volatility parameters
    volatility_window: int = 20  # Volatility calculation window
    parkinson_window: int = 20  # Parkinson volatility window

    # Volume parameters
    volume_ma_period: int = 20  # Volume MA period
    volume_ratio_threshold: float = 1.5  # Volume surge threshold

    # Concept sector parameters
    concept_top_n: int = 10  # Number of hot concepts
    concept_heat_window: int = 5  # Concept heat calculation window

    # Feature selection parameters
    feature_selection_threshold: float = 0.05  # Feature importance threshold
    max_features: int = 50  # Maximum number of features


class IFeatureExtractor(ABC):
    """Feature extractor interface"""

    @abstractmethod
    def extract_features(self, data: pd.DataFrame) -> dict[str, float]:
        """Extract features"""

    @abstractmethod
    def get_feature_names(self) -> list[str]:
        """Get feature name list"""


class TechnicalIndicatorExtractor(IFeatureExtractor):
    """Technical indicator feature extractor"""

    def __init__(self, config: FeatureConfig):
        self.config = config

    def extract_features(self, data: pd.DataFrame) -> dict[str, float]:
        """Extract technical indicator features"""
        features = {}

        if len(data) < max(self.config.ma_long_period, self.config.rsi_period):
            logger.warning("Insufficient data length, cannot calculate technical indicators")
            return self._get_default_features()

        try:
            # Moving average features
            ma_features = self._extract_ma_features(data)
            features.update(ma_features)

            # RSI features
            rsi_features = self._extract_rsi_features(data)
            features.update(rsi_features)

            # MACD features
            macd_features = self._extract_macd_features(data)
            features.update(macd_features)

            # Price momentum features
            momentum_features = self._extract_momentum_features(data)
            features.update(momentum_features)

        except Exception as e:
            logger.error(f"Technical indicator feature extraction failed: {e}")
            return self._get_default_features()

        return features

    def _extract_ma_features(self, data: pd.DataFrame) -> dict[str, float]:
        """Extract moving average line features"""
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
        """Extract RSI features"""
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
        """Extract MACD features"""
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
        """Extract price momentum features"""
        close = data["close"]

        # Different periods' returns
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
        """Get default features"""
        return dict.fromkeys(self.get_feature_names(), 0.0)

    def get_feature_names(self) -> list[str]:
        """Get feature name list"""
        return [
            "ma_short_ratio",
            "ma_long_ratio",
            "ma_cross_signal",
            "ma_divergence",
            "rsi",
            "rsi_overbought",
            "rsi_oversold",
            "rsi_momentum",
            "macd_line",
            "macd_signal",
            "macd_histogram",
            "macd_cross_signal",
            "returns_1d",
            "returns_3d",
            "returns_5d",
            "returns_10d",
            "momentum_acceleration",
        ]


class VolatilityExtractor(IFeatureExtractor):
    """Volatility feature extractor"""

    def __init__(self, config: FeatureConfig):
        self.config = config

    def extract_features(self, data: pd.DataFrame) -> dict[str, float]:
        """Extract volatility features"""
        features = {}

        if len(data) < self.config.volatility_window:
            logger.warning("Data length insufficient, cannot calculate volatility")
            return self._get_default_features()

        try:
            # Historical volatility
            historical_vol = self._calculate_historical_volatility(data)
            features["historical_volatility"] = historical_vol

            # Parkinson volatility
            parkinson_vol = self._calculate_parkinson_volatility(data)
            features["parkinson_volatility"] = parkinson_vol

            # Volatility ratio
            features["volatility ratio"] = (
                parkinson_vol / historical_vol if historical_vol > 0 else 1
            )

            # Volatility trend
            vol_trend = self._calculate_volatility_trend(data)
            features["volatility_trend"] = vol_trend

            # Volatility percentile
            vol_percentile = self._calculate_volatility_percentile(data)
            features["volatility_percentile"] = vol_percentile

        except Exception as e:
            logger.error(f"Volatility feature extraction failed: {e}")
            return self._get_default_features()

        return features

    def _calculate_historical_volatility(self, data: pd.DataFrame) -> float:
        """Calculate historical volatility"""
        returns = data["close"].pct_change().dropna()
        return returns.rolling(window=self.config.volatility_window).std().iloc[-1] * np.sqrt(252)

    def _calculate_parkinson_volatility(self, data: pd.DataFrame) -> float:
        """Calculate Parkinson volatility"""
        high = data["high"]
        low = data["low"]

        parkinson_estimator = np.log(high / low) ** 2
        parkinson_vol = np.sqrt(
            parkinson_estimator.rolling(window=self.config.parkinson_window).mean().iloc[-1]
            * 252
            / (4 * np.log(2)),
        )

        return parkinson_vol

    def _calculate_volatility_trend(self, data: pd.DataFrame) -> float:
        """Calculate volatility trend"""
        returns = data["close"].pct_change().dropna()
        vol_series = returns.rolling(window=self.config.volatility_window).std()

        if len(vol_series) < 2:
            return 0

        return (vol_series.iloc[-1] - vol_series.iloc[-2]) / vol_series.iloc[-2]

    def _calculate_volatility_percentile(self, data: pd.DataFrame) -> float:
        """Calculate volatility percentile"""
        returns = data["close"].pct_change().dropna()
        vol_series = returns.rolling(window=self.config.volatility_window).std()

        current_vol = vol_series.iloc[-1]
        historical_vols = vol_series.dropna()

        if len(historical_vols) == 0:
            return 0.5

        return (historical_vols < current_vol).mean()

    def _get_default_features(self) -> dict[str, float]:
        """Get default features"""
        return dict.fromkeys(self.get_feature_names(), 0.0)

    def get_feature_names(self) -> list[str]:
        """Get feature name list"""
        return [
            "historical_volatility",
            "parkinson_volatility",
            "volatility_ratio",
            "volatility_trend",
            "volatility_percentile",
        ]


class VolumeExtractor(IFeatureExtractor):
    """Volume feature extractor"""

    def __init__(self, config: FeatureConfig):
        self.config = config

    def extract_features(self, data: pd.DataFrame) -> dict[str, float]:
        """Extract volume features"""
        features = {}

        if len(data) < self.config.volume_ma_period:
            logger.warning("Data length insufficient, cannot calculate volume")
            return self._get_default_features()

        try:
            volume = data["volume"]

            # Volume MA
            volume_ma = volume.rolling(window=self.config.volume_ma_period).mean()
            current_volume = volume.iloc[-1]
            current_volume_ma = volume_ma.iloc[-1]

            features["volume_ratio"] = (
                current_volume / current_volume_ma if current_volume_ma > 0 else 1
            )
            features["volume_surge"] = (
                1 if features["volume_ratio"] > self.config.volume_ratio_threshold else 0
            )

            # Volume trend
            volume_trend = self._calculate_volume_trend(data)
            features["volume_trend"] = volume_trend

            # Price volume correlation
            price_volume_corr = self._calculate_price_volume_correlation(data)
            features["price_volume_correlation"] = price_volume_corr

        except Exception as e:
            logger.error(f"Volume feature extraction failed: {e}")
            return self._get_default_features()

        return features

    def _calculate_volume_trend(self, data: pd.DataFrame) -> float:
        """Calculate volume trend"""
        volume = data["volume"]
        volume_ma = volume.rolling(window=self.config.volume_ma_period).mean()

        if len(volume_ma) < 2:
            return 0

        return (volume_ma.iloc[-1] - volume_ma.iloc[-2]) / volume_ma.iloc[-2]

    def _calculate_price_volume_correlation(self, data: pd.DataFrame) -> float:
        """Calculate price volume correlation"""
        returns = data["close"].pct_change()
        volume_change = data["volume"].pct_change()

        correlation = (
            returns.rolling(window=self.config.volume_ma_period).corr(volume_change).iloc[-1]
        )

        return correlation if not np.isnan(correlation) else 0

    def _get_default_features(self) -> dict[str, float]:
        """Get default features"""
        return dict.fromkeys(self.get_feature_names(), 0.0)

    def get_feature_names(self) -> list[str]:
        """Get feature name list"""
        return [
            "volume_ratio",
            "volume_surge",
            "volume_trend",
            "price_volume_correlation",
        ]


class ConceptHeatExtractor(IFeatureExtractor):
    """Concept heat feature extractor"""

    def __init__(self, config: FeatureConfig):
        self.config = config

    def extract_features(self, data: pd.DataFrame) -> dict[str, float]:
        """Extract concept heat features"""
        # Rename parameters to match base class method signature
        concept_data = data
        features = {}

        if concept_data is None or concept_data.empty:
            logger.warning("Concept data is empty, cannot calculate concept heat features")
            return self._get_default_features()

        try:
            # Hot concepts count
            hot_concepts = self._count_hot_concepts(concept_data)
            features["hot_concept_count"] = hot_concepts

            # Concept change distribution
            concept_distribution = self._calculate_concept_distribution(concept_data)
            features.update(concept_distribution)

            # Concept rotation strength
            rotation_strength = self._calculate_rotation_strength(concept_data)
            features["concept_rotation_strength"] = rotation_strength

            # Concept concentration
            concentration = self._calculate_concept_concentration(concept_data)
            features["concept_concentration"] = concentration

        except Exception as e:
            logger.error(f"Concept heat feature extraction failed: {e}")
            return self._get_default_features()

        return features

    def _count_hot_concepts(self, concept_data: pd.DataFrame) -> float:
        """Count hot concepts"""
        # Sort by change in pct_chg, take top N as hot concepts
        hot_threshold = concept_data["pct_chg"].quantile(0.8)
        hot_count = (concept_data["pct_chg"] > hot_threshold).sum()

        return min(hot_count, self.config.concept_top_n)

    def _calculate_concept_distribution(self, concept_data: pd.DataFrame) -> dict[str, float]:
        """Calculate concept change distribution"""
        pct_chg = concept_data["pct_chg"]

        return {
            "concept_up_ratio": (pct_chg > 0).mean(),
            "concept_down_ratio": (pct_chg < 0).mean(),
            "concept_avg_change": pct_chg.mean(),
            "concept_change_std": pct_chg.std(),
        }

    def _calculate_rotation_strength(self, concept_data: pd.DataFrame) -> float:
        """Calculate concept rotation strength"""
        # Use change in pct_chg as a proxy for rotation strength
        return concept_data["pct_chg"].std()

    def _calculate_concept_concentration(self, concept_data: pd.DataFrame) -> float:
        """Calculate concept concentration (Gini coefficient)"""
        pct_chg = concept_data["pct_chg"].abs().sort_values()
        n = len(pct_chg)

        if n == 0:
            return 0

        cumsum = pct_chg.cumsum()
        gini = (2 * np.arange(1, n + 1) - n - 1) * pct_chg
        gini = gini.sum() / (n * cumsum.iloc[-1])

        return gini if not np.isnan(gini) else 0

    def _get_default_features(self) -> dict[str, float]:
        """Get default features"""
        return dict.fromkeys(self.get_feature_names(), 0.0)

    def get_feature_names(self) -> list[str]:
        """Get feature name list"""
        return [
            "hot_concept_count",
            "concept_up_ratio",
            "concept_down_ratio",
            "concept_avg_change",
            "concept_change_std",
            "concept_rotation_strength",
            "concept_concentration",
        ]


class UnifiedMarketFeatureEngineer:
    """Unified market feature engineer"""

    def __init__(
        self, config: FeatureConfig | None = None, cache_config: FeatureCacheConfig | None = None
    ):
        self.config = config or FeatureConfig()
        self.cache_config = cache_config or FeatureCacheConfig()

        # Initialize feature extractor
        self.technical_extractor = TechnicalIndicatorExtractor(self.config)
        self.volatility_extractor = VolatilityExtractor(self.config)
        self.volume_extractor = VolumeExtractor(self.config)
        self.concept_extractor = ConceptHeatExtractor(self.config)
        # Note: here has no macro_extractor and industry_extractor
        # because they are implemented internally

        # Initialize cache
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
        """Extract unified standardized features"""
        timestamp = timestamp or datetime.now()

        # Check cache
        cache_key = self._generate_cache_key(
            index_data,
            concept_data,
            macro_data,
            industry_data,
            timestamp,
        )
        if self.cache_config.enable_cache and cache_key in self._feature_cache:
            cached_features = self._feature_cache[cache_key]
            cache_time = self._cache_timestamps[cache_key]
            cache_age = (timestamp - cache_time).total_seconds() / 60  # Convert to minutes

            if cache_age < self.cache_config.cache_ttl_minutes:
                logger.debug(f"Using cached features, cache age: {cache_age:.1f} minutes")
                return cached_features

        # Extract base features
        technical_features = self.technical_extractor.extract_features(index_data)
        volatility_features = self.volatility_extractor.extract_features(index_data)
        volume_features = self.volume_extractor.extract_features(index_data)

        # Initialize feature variables
        concept_features = {}
        macro_features = {}
        industry_features = {}

        # Extract concept features (if any)
        if concept_data is not None and not concept_data.empty:
            concept_features = self.concept_extractor.extract_features(concept_data)

        # Extract macro features (if any)
        if macro_data is not None and not macro_data.empty:
            self._extract_macro_features(macro_data)

        # Extract industry features (if any)
        if industry_data is not None and not industry_data.empty:
            self._extract_industry_features(industry_data)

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
            },
        )

    def _generate_cache_key(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None,
        macro_data: pd.DataFrame | None,
        industry_data: pd.DataFrame | None,
        timestamp: datetime,
    ) -> str:
        """Generate cache key"""
        # Use data's hash value and timestamp to generate cache key
        index_hash = hash(str(index_data.iloc[-1].to_dict()) if not index_data.empty else "empty")
        concept_hash = hash(
            str(concept_data.iloc[-1].to_dict())
            if concept_data is not None and not concept_data.empty
            else "empty",
        )

        # Minute level cache
        time_key = timestamp.strftime("%Y%m%d_%H%M")

        return f"features_{index_hash}_{concept_hash}_{time_key}"

    def _cache_features(self, cache_key: str, features: UnifiedMarketFeatures, timestamp: datetime):
        """Cache features"""
        # Cleanup expired cache
        self._cleanup_expired_cache(timestamp)

        # Limit cache size
        if len(self._feature_cache) >= self.cache_config.max_cache_size:
            # Delete oldest cached features
            oldest_key = min(self._cache_timestamps.keys(), key=lambda k: self._cache_timestamps[k])
            del self._feature_cache[oldest_key]
            del self._cache_timestamps[oldest_key]

        self._feature_cache[cache_key] = features
        self._cache_timestamps[cache_key] = timestamp

    def _cleanup_expired_cache(self, current_time: datetime):
        """Cleanup expired cache"""
        expired_keys = []
        for key, cache_time in self._cache_timestamps.items():
            cache_age = (current_time - cache_time).total_seconds() / 60
            if cache_age > self.cache_config.cache_ttl_minutes:
                expired_keys.append(key)

        for key in expired_keys:
            del self._feature_cache[key]
            del self._cache_timestamps[key]

    def _calculate_rotation_strength(self, concept_data: pd.DataFrame) -> float:
        """Calculate concept rotation strength"""
        try:
            return concept_data["pct_chg"].std()
        except Exception as e:
            logger.error(f"Calculate rotation strength failed: {e}")
            return 0.0

    def _calculate_concept_concentration(self, concept_data: pd.DataFrame) -> float:
        """Calculate concept concentration (Gini coefficient)"""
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
            logger.error(f"Calculate concept concentration failed: {e}")
            return 0.0

    def _extract_macro_features(self, macro_data: pd.DataFrame) -> dict[str, float]:
        """Extract macro features"""
        features = {}

        try:
            # Group indicators by indicator name, get latest value
            for indicator in macro_data["indicator_name"].unique():
                indicator_data = macro_data[macro_data["indicator_name"] == indicator]
                latest_value = indicator_data.iloc[-1]["value"]
                features[f"macro_{indicator.lower().replace(' ', '_')}"] = latest_value
        except Exception as e:
            logger.error(f"Macro feature extraction failed: {e}")

        return features

    def _extract_industry_features(self, industry_data: pd.DataFrame) -> dict[str, float]:
        """Extract industry features"""
        features = {}

        try:
            # Industry change distribution
            pct_chg = industry_data["pct_chg"]
            features["industry_up_ratio"] = (pct_chg > 0).mean()
            features["industry_avg_change"] = pct_chg.mean()
            features["industry_change_std"] = pct_chg.std()

        except Exception as e:
            logger.error(f"Industry feature extraction failed: {e}")

        return features

    def get_cache_stats(self) -> dict[str, object]:
        """Get cache statistics"""
        # Format timestamp to avoid line overflow
        formatted_timestamps = {}
        for k, v in self._cache_timestamps.items():
            # Use datetime object's strftime method
            formatted_timestamps[k] = v.strftime("%Y-%m-%d %H:%M:%S")

        return {
            "cache_size": len(self._feature_cache),
            "cache_keys": list(self._feature_cache.keys()),
            "cache_timestamps": formatted_timestamps,
        }


class MarketFeatureEngineer:
    """Market feature engineer"""

    def __init__(self, config: FeatureConfig | None = None):
        self.config = config or FeatureConfig()

        # Initialize feature extractor
        self.technical_extractor = TechnicalIndicatorExtractor(self.config)
        self.volatility_extractor = VolatilityExtractor(self.config)
        self.volume_extractor = VolumeExtractor(self.config)
        self.concept_extractor = ConceptHeatExtractor(self.config)

    def _convert_to_int(self, value: float | None) -> int | None:
        """Convert float to integer"""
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
        """Extract all features"""
        # Initialize feature variables
        technical_features = {}
        volatility_features = {}
        volume_features = {}
        concept_features = {}

        # Extract technical indicators features
        if index_data is not None and not index_data.empty:
            technical_features = self.technical_extractor.extract_features(index_data)

        # Extract volatility features
        if index_data is not None and not index_data.empty:
            volatility_features = self.volatility_extractor.extract_features(index_data)

        # Extract volume features
        if index_data is not None and not index_data.empty:
            volume_features = self.volume_extractor.extract_features(index_data)

        # Extract concept heat features
        if concept_data is not None and not concept_data.empty:
            concept_features = self.concept_extractor.extract_features(concept_data)

        # Extract macro features (if any)
        if macro_data is not None and not macro_data.empty:
            self._extract_macro_features(macro_data)

        # Extract industry features (if any)
        if industry_data is not None and not industry_data.empty:
            self._extract_industry_features(industry_data)

        # Break line to avoid line overflow
        market_state_features = MarketStateFeatures(
            rsi=technical_features.get("rsi"),
            macd=technical_features.get("macd_line"),
            bollinger_position=technical_features.get("ma_divergence"),
            advance_decline_ratio=volatility_features.get("advance_decline_ratio"),
            new_high_low_ratio=volatility_features.get("new_high_low_ratio"),
            parkinson_volatility=volatility_features.get("parkinson_volatility"),
            realized_volatility=volatility_features.get("realized_volatility"),
            volume_ratio=volume_features.get("volume_ratio"),
            volume_trend=(
                str(volume_features.get("volume_trend"))
                if volume_features.get("volume_trend") is not None
                else None
            ),
            concept_heat_avg=(
                concept_features.get("concept_heat_avg") if concept_data is not None else None
            ),
            hot_concept_count=(
                self._convert_to_int(concept_features.get("hot_concept_count"))
                if concept_data is not None
                else None
            ),
        )

        return market_state_features

    def _extract_macro_features(self, macro_data: pd.DataFrame) -> dict[str, float]:
        """Extract macro features"""
        # Simplified implementation, to be extended
        features = {}

        try:
            # Group indicators by indicator name, get latest value
            for indicator in macro_data["indicator_name"].unique():
                indicator_data = macro_data[macro_data["indicator_name"] == indicator]
                latest_value = indicator_data.iloc[-1]["value"]
                features[f"macro_{indicator.lower().replace(' ', '_')}"] = latest_value
        except Exception as e:
            logger.error(f"Macro feature extraction failed: {e}")

        return features

    def _extract_industry_features(self, industry_data: pd.DataFrame) -> dict[str, float]:
        """Extract industry features"""
        # Simplified implementation, to be extended
        features = {}

        try:
            # Industry change distribution
            pct_chg = industry_data["pct_chg"]
            features["industry_up_ratio"] = (pct_chg > 0).mean()
            features["industry_avg_change"] = pct_chg.mean()
            features["industry_change_std"] = pct_chg.std()

        except Exception as e:
            logger.error(f"Industry feature extraction failed: {e}")

        return features

    def get_all_feature_names(self) -> list[str]:
        """Get all feature names"""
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
        """Feature selection"""
        if importance_scores is None:
            return features

        # Select features by importance score
        selected_features = {}
        sorted_features = sorted(
            importance_scores.items(),
            key=lambda x: x[1],
            reverse=True,
        )

        count = 0
        for feature_name, importance in sorted_features:
            if (
                importance >= self.config.feature_selection_threshold
                and count < self.config.max_features
                and feature_name in features
            ):
                selected_features[feature_name] = features[feature_name]
                count += 1

        return selected_features
