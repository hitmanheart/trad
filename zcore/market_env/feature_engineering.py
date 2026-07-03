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
    trend_mid_period: int = 20  # Mid-term trend MA period
    trend_long_period: int = 60  # Long-term trend MA period
    trend_slope_lookback: int = 20  # Long-term MA slope lookback
    trend_reference_window: int = 60  # Drawdown / rally reference window
    trend_persistence_cap_days: int = 60  # Persistence / cross recency normalization cap
    trend_rally_cap: float = 1.0  # Hard cap to resist anomalous 60d lows
    rsi_period: int = 14  # RSI period
    rsi_change_window: int = 5  # RSI change lookback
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

    def __init__(self, config: FeatureConfig) -> None:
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

            # Medium/long trend structure features
            trend_structure_features = self._extract_trend_structure_features(data)
            features.update(trend_structure_features)

            # Price momentum features
            momentum_features = self._extract_momentum_features(data)
            features.update(momentum_features)

        except (RuntimeError, TypeError, ValueError, KeyError, IndexError, AttributeError) as e:
            logger.error("Technical indicator feature extraction failed: %s", e)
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
            "rsi_5d_change": (
                current_rsi - rsi.iloc[-1 - int(self.config.rsi_change_window)]
                if len(rsi) > int(self.config.rsi_change_window)
                and pd.notna(rsi.iloc[-1 - int(self.config.rsi_change_window)])
                else 0.0
            ),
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
        returns_1d = close.pct_change(1, fill_method=None).iloc[-1]
        returns_3d = close.pct_change(3, fill_method=None).iloc[-1] if len(close) > 3 else 0
        returns_5d = close.pct_change(5, fill_method=None).iloc[-1] if len(close) > 5 else 0
        returns_10d = close.pct_change(10, fill_method=None).iloc[-1] if len(close) > 10 else 0

        return {
            "returns_1d": returns_1d,
            "returns_3d": returns_3d,
            "returns_5d": returns_5d,
            "returns_10d": returns_10d,
            "momentum_acceleration": returns_1d - returns_3d,
        }

    def _extract_trend_structure_features(self, data: pd.DataFrame) -> dict[str, float]:
        """Extract medium/long-term trend structure features."""
        close = pd.to_numeric(data["close"], errors="coerce")
        out = {
            "ma20_ma60_cross": 0.0,
            "ma60_slope_20d": 0.0,
            "drawdown_from_60d_high": 0.0,
            "rally_from_60d_low": 0.0,
            "ma20_ma60_persistence_days": 0.0,
            "ma20_ma60_cross_recency": 0.0,
        }
        if close.empty:
            return out

        ma20 = close.rolling(window=self.config.trend_mid_period).mean()
        ma60 = close.rolling(window=self.config.trend_long_period).mean()
        current_close = float(close.iloc[-1])
        persistence_cap = max(1, int(self.config.trend_persistence_cap_days))

        if len(close) >= int(self.config.trend_long_period):
            current_ma20 = ma20.iloc[-1]
            current_ma60 = ma60.iloc[-1]
            if pd.notna(current_ma20) and pd.notna(current_ma60):
                out["ma20_ma60_cross"] = 1.0 if float(current_ma20) > float(current_ma60) else -1.0

            valid_mask = ma20.notna() & ma60.notna()
            if bool(valid_mask.any()):
                sign_series = pd.Series(
                    np.where(ma20[valid_mask].astype(float) > ma60[valid_mask].astype(float), 1.0, -1.0),
                    index=ma20[valid_mask].index,
                    dtype=float,
                )
                if not sign_series.empty:
                    current_sign = float(sign_series.iloc[-1])
                    run_length = 1
                    for idx in range(len(sign_series) - 2, -1, -1):
                        if float(sign_series.iloc[idx]) != current_sign:
                            break
                        run_length += 1
                    normalized_run_length = min(run_length, persistence_cap) / float(persistence_cap)
                    out["ma20_ma60_persistence_days"] = float(current_sign * normalized_run_length)
                    out["ma20_ma60_cross_recency"] = float(
                        max(0.0, 1.0 - min(max(run_length - 1, 0), persistence_cap) / float(persistence_cap))
                    )

            rolling_high = close.rolling(window=self.config.trend_reference_window).max().iloc[-1]
            rolling_low = close.rolling(window=self.config.trend_reference_window).min().iloc[-1]
            if pd.notna(rolling_high) and float(rolling_high) > 0.0:
                out["drawdown_from_60d_high"] = float(current_close / float(rolling_high) - 1.0)
            if pd.notna(rolling_low) and float(rolling_low) > 0.0:
                raw_rally = float(current_close / float(rolling_low) - 1.0)
                out["rally_from_60d_low"] = float(
                    np.clip(raw_rally, 0.0, float(self.config.trend_rally_cap))
                )

        slope_lookback = int(self.config.trend_slope_lookback)
        if len(close) >= int(self.config.trend_long_period) + slope_lookback:
            current_ma60 = ma60.iloc[-1]
            previous_ma60 = ma60.iloc[-1 - slope_lookback]
            if pd.notna(current_ma60) and pd.notna(previous_ma60) and float(previous_ma60) != 0.0:
                out["ma60_slope_20d"] = float(float(current_ma60) / float(previous_ma60) - 1.0)

        return out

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
            "rsi_5d_change",
            "macd_line",
            "macd_signal",
            "macd_histogram",
            "macd_cross_signal",
            "ma20_ma60_cross",
            "ma60_slope_20d",
            "drawdown_from_60d_high",
            "rally_from_60d_low",
            "ma20_ma60_persistence_days",
            "ma20_ma60_cross_recency",
            "returns_1d",
            "returns_3d",
            "returns_5d",
            "returns_10d",
            "momentum_acceleration",
        ]


class VolatilityExtractor(IFeatureExtractor):
    """Volatility feature extractor"""

    def __init__(self, config: FeatureConfig) -> None:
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

            # Realized volatility（与 historical_volatility 分离，避免重复特征）
            realized_vol = self._calculate_realized_volatility(data)
            features["realized_volatility"] = realized_vol

            # Volatility ratio
            features["volatility_ratio"] = (
                parkinson_vol / historical_vol
                if historical_vol > 0 and np.isfinite(parkinson_vol) and np.isfinite(historical_vol)
                else 1
            )

            # Volatility trend
            vol_trend = self._calculate_volatility_trend(data)
            features["volatility_trend"] = vol_trend

            # Volatility percentile
            vol_percentile = self._calculate_volatility_percentile(data)
            features["volatility_percentile"] = vol_percentile

        except (RuntimeError, TypeError, ValueError, KeyError, IndexError, AttributeError) as e:
            logger.error("Volatility feature extraction failed: %s", e)
            return self._get_default_features()

        return features

    def _calculate_historical_volatility(self, data: pd.DataFrame) -> float:
        """Calculate historical volatility"""
        returns = data["close"].pct_change(fill_method=None).dropna()
        if len(returns) < self.config.volatility_window:
            return 0.0
        value = returns.rolling(window=self.config.volatility_window).std().iloc[-1]
        if not pd.notna(value):
            return 0.0
        out = float(value) * float(np.sqrt(252))
        return out if np.isfinite(out) else 0.0

    def _calculate_parkinson_volatility(self, data: pd.DataFrame) -> float:
        """Calculate Parkinson volatility"""
        high = pd.to_numeric(data["high"], errors="coerce")
        low = pd.to_numeric(data["low"], errors="coerce")
        valid = high.gt(0.0) & low.gt(0.0)
        if int(valid.sum()) < int(self.config.parkinson_window):
            return 0.0

        ratio = high.where(valid) / low.where(valid)
        log_ratio = pd.Series(np.log(ratio.to_numpy(dtype=float)), index=ratio.index)
        parkinson_estimator = (log_ratio**2).replace([np.inf, -np.inf], np.nan)
        mean_value = parkinson_estimator.rolling(window=self.config.parkinson_window).mean().iloc[-1]
        if not pd.notna(mean_value):
            return 0.0
        out = float(np.sqrt(float(mean_value) * 252.0 / (4.0 * float(np.log(2)))))
        return out if np.isfinite(out) else 0.0

    def _calculate_realized_volatility(self, data: pd.DataFrame) -> float:
        """Calculate realized volatility"""
        returns = data["close"].pct_change(fill_method=None).dropna()
        if len(returns) < self.config.volatility_window:
            return 0.0
        window_returns = returns.iloc[-self.config.volatility_window :]
        squared_sum = float(np.square(window_returns).sum())
        return float(np.sqrt((252.0 / float(self.config.volatility_window)) * squared_sum))

    def _calculate_volatility_trend(self, data: pd.DataFrame) -> float:
        """Calculate volatility trend"""
        returns = data["close"].pct_change(fill_method=None).dropna()
        vol_series = returns.rolling(window=self.config.volatility_window).std()

        if len(vol_series) < 2:
            return 0.0
        current = vol_series.iloc[-1]
        previous = vol_series.iloc[-2]
        if not pd.notna(current) or not pd.notna(previous) or float(previous) == 0.0:
            return 0.0
        out = (float(current) - float(previous)) / float(previous)
        return out if np.isfinite(out) else 0.0

    def _calculate_volatility_percentile(self, data: pd.DataFrame) -> float:
        """Calculate volatility percentile"""
        returns = data["close"].pct_change(fill_method=None).dropna()
        vol_series = returns.rolling(window=self.config.volatility_window).std()

        current_vol = vol_series.iloc[-1]
        if not pd.notna(current_vol):
            return 0.5
        historical_vols = vol_series.dropna()

        if len(historical_vols) == 0:
            return 0.5

        out = float((historical_vols < float(current_vol)).mean())
        return out if np.isfinite(out) else 0.5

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

    def __init__(self, config: FeatureConfig) -> None:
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
                current_volume / current_volume_ma
                if pd.notna(current_volume)
                and pd.notna(current_volume_ma)
                and float(current_volume_ma) > 0.0
                else 1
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

        except (RuntimeError, TypeError, ValueError, KeyError, IndexError, AttributeError) as e:
            logger.error("Volume feature extraction failed: %s", e)
            return self._get_default_features()

        return features

    def _calculate_volume_trend(self, data: pd.DataFrame) -> float:
        """Calculate volume trend"""
        volume = data["volume"]
        volume_ma = volume.rolling(window=self.config.volume_ma_period).mean()

        if len(volume_ma) < 2:
            return 0.0
        current = volume_ma.iloc[-1]
        previous = volume_ma.iloc[-2]
        if not pd.notna(current) or not pd.notna(previous) or float(previous) == 0.0:
            return 0.0
        out = (float(current) - float(previous)) / float(previous)
        return out if np.isfinite(out) else 0.0

    def _calculate_price_volume_correlation(self, data: pd.DataFrame) -> float:
        """Calculate price volume correlation"""
        returns = data["close"].pct_change(fill_method=None)
        volume_change = data["volume"].pct_change(fill_method=None)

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


class SectorHeatExtractor(IFeatureExtractor):
    """板块热度特征提取器（输入口径：ths_daily）。"""

    def __init__(self, config: FeatureConfig) -> None:
        self.config = config

    def extract_features(self, data: pd.DataFrame) -> dict[str, float]:
        """Extract sector heat features (feature keys kept for model compatibility)."""
        sector_daily_data = data
        features = {}

        if sector_daily_data is None or sector_daily_data.empty:
            logger.warning("Sector daily data is empty, cannot calculate sector heat features")
            return self._get_default_features()

        try:
            # Hot sectors count (feature key kept as hot_concept_count for model compatibility)
            hot_sectors = self._count_hot_sectors(sector_daily_data)
            features["hot_concept_count"] = hot_sectors

            # Sector change distribution (feature keys kept for model compatibility)
            sector_distribution = self._calculate_sector_distribution(sector_daily_data)
            features.update(sector_distribution)

            # Sector rotation strength (feature key kept for model compatibility)
            rotation_strength = self._calculate_sector_rotation_strength(sector_daily_data)
            features["concept_rotation_strength"] = rotation_strength

            # Sector concentration (feature key kept for model compatibility)
            concentration = self._calculate_sector_concentration(sector_daily_data)
            features["concept_concentration"] = concentration

        except (RuntimeError, TypeError, ValueError, KeyError, IndexError, AttributeError) as e:
            logger.error("Sector heat feature extraction failed: %s", e)
            return self._get_default_features()

        return features

    def _count_hot_sectors(self, sector_daily_data: pd.DataFrame) -> float:
        """Count hot sectors (based on pct_change quantile)."""
        # Support both legacy pct_chg and THS pct_change.
        pct_col = "pct_chg" if "pct_chg" in sector_daily_data.columns else ("pct_change" if "pct_change" in sector_daily_data.columns else None)
        if not pct_col:
            return 0.0
        hot_threshold = sector_daily_data[pct_col].quantile(0.8)
        hot_count = (sector_daily_data[pct_col] > hot_threshold).sum()

        return min(hot_count, self.config.concept_top_n)

    def _calculate_sector_distribution(self, sector_daily_data: pd.DataFrame) -> dict[str, float]:
        """Calculate sector change distribution."""
        pct_col = "pct_chg" if "pct_chg" in sector_daily_data.columns else ("pct_change" if "pct_change" in sector_daily_data.columns else None)
        if not pct_col:
            return self._get_default_features()
        pct_chg = sector_daily_data[pct_col]

        return {
            "concept_up_ratio": (pct_chg > 0).mean(),
            "concept_down_ratio": (pct_chg < 0).mean(),
            "concept_avg_change": pct_chg.mean(),
            "concept_change_std": pct_chg.std(),
        }

    def _calculate_sector_rotation_strength(self, sector_daily_data: pd.DataFrame) -> float:
        """Calculate sector rotation strength."""
        # Use change in pct_chg as a proxy for rotation strength
        pct_col = "pct_chg" if "pct_chg" in sector_daily_data.columns else ("pct_change" if "pct_change" in sector_daily_data.columns else None)
        if not pct_col:
            return 0.0
        return sector_daily_data[pct_col].std()

    def _calculate_sector_concentration(self, sector_daily_data: pd.DataFrame) -> float:
        """Calculate sector concentration (Gini coefficient)."""
        pct_col = "pct_chg" if "pct_chg" in sector_daily_data.columns else ("pct_change" if "pct_change" in sector_daily_data.columns else None)
        if not pct_col:
            return 0.0
        pct_chg = sector_daily_data[pct_col].abs().sort_values()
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
    ) -> None:
        self.config = config or FeatureConfig()
        self.cache_config = cache_config or FeatureCacheConfig()

        # Initialize feature extractor
        self.technical_extractor = TechnicalIndicatorExtractor(self.config)
        self.volatility_extractor = VolatilityExtractor(self.config)
        self.volume_extractor = VolumeExtractor(self.config)
        self.sector_extractor = SectorHeatExtractor(self.config)
        # Note: here has no macro_extractor and industry_extractor
        # because they are implemented internally

        # Initialize cache
        self._feature_cache: dict[str, UnifiedMarketFeatures] = {}
        self._cache_timestamps: dict[str, datetime] = {}

    def extract_unified_features(
        self,
        index_data: pd.DataFrame,
        *,
        sector_daily_data: pd.DataFrame | None = None,
        sector_index: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        news_sentiment_score: float | None = None,
        policy_impact_score: float | None = None,
        timestamp: datetime | None = None,
    ) -> UnifiedMarketFeatures:
        """Extract unified standardized features"""
        timestamp = timestamp or datetime.now()
        _ = sector_index  # reserved for future use (e.g., type-based split)
        _ = news_sentiment_score
        _ = policy_impact_score

        # Check cache
        cache_key = self._generate_cache_key(
            index_data,
            sector_daily_data,
            macro_data,
            timestamp,
        )
        if self.cache_config.enable_cache and cache_key in self._feature_cache:
            cached_features = self._feature_cache[cache_key]
            cache_time = self._cache_timestamps[cache_key]
            cache_age = (timestamp - cache_time).total_seconds() / 60  # Convert to minutes

            if cache_age < self.cache_config.cache_ttl_minutes:
                logger.debug("Using cached features, cache age: %.1f minutes", cache_age)
                return cached_features

        # Extract base features
        technical_features = self.technical_extractor.extract_features(index_data)
        volatility_features = self.volatility_extractor.extract_features(index_data)
        volume_features = self.volume_extractor.extract_features(index_data)

        # Initialize feature variables
        concept_features: dict[str, float] = {}
        macro_features: dict[str, float] = {}
        industry_features: dict[str, float] = {}

        # Extract concept features (if any)
        if sector_daily_data is not None and not sector_daily_data.empty:
            concept_features = self.sector_extractor.extract_features(sector_daily_data)

        # Extract macro features (if any) - kept as-is (historical behavior used empty dict output).
        if macro_data is not None and not macro_data.empty:
            self._extract_macro_features(macro_data)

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
                "concept": sector_daily_data is not None,
                "macro": macro_data is not None,
                "industry": False,
            },
        )

    def _generate_cache_key(
        self,
        index_data: pd.DataFrame,
        sector_daily_data: pd.DataFrame | None,
        macro_data: pd.DataFrame | None,
        timestamp: datetime,
    ) -> str:
        """Generate cache key"""
        # Use data's hash value and timestamp to generate cache key
        index_hash = hash(str(index_data.iloc[-1].to_dict()) if not index_data.empty else "empty")
        concept_hash = hash(
            str(sector_daily_data.iloc[-1].to_dict())
            if sector_daily_data is not None and not sector_daily_data.empty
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

    def _extract_macro_features(self, macro_data: pd.DataFrame) -> dict[str, float]:
        """Extract macro features"""
        features = {}

        try:
            # Group indicators by indicator name, get latest value
            for indicator in macro_data["indicator_name"].unique():
                indicator_data = macro_data[macro_data["indicator_name"] == indicator]
                latest_value = indicator_data.iloc[-1]["value"]
                features[f"macro_{indicator.lower().replace(' ', '_')}"] = latest_value
        except (RuntimeError, TypeError, ValueError, KeyError, IndexError, AttributeError) as e:
            logger.error("Macro feature extraction failed: %s", e)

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

    def __init__(self, config: FeatureConfig | None = None) -> None:
        self.config = config or FeatureConfig()

        # Initialize feature extractor
        self.technical_extractor = TechnicalIndicatorExtractor(self.config)
        self.volatility_extractor = VolatilityExtractor(self.config)
        self.volume_extractor = VolumeExtractor(self.config)
        self.sector_extractor = SectorHeatExtractor(self.config)

    def _convert_to_int(self, value: float | None) -> int | None:
        """Convert float to integer"""
        if value is None:
            return None
        return int(value)

    def extract_all_features(
        self,
        index_data: pd.DataFrame,
        *,
        sector_daily_data: pd.DataFrame | None = None,
        sector_index: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
    ) -> MarketStateFeatures:
        """Extract all features"""
        _ = sector_index  # reserved for future use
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

        # Extract sector(concept_heat_metrics) features
        if sector_daily_data is not None and not sector_daily_data.empty:
            concept_features = self.sector_extractor.extract_features(sector_daily_data)

        # Extract macro features (if any)
        if macro_data is not None and not macro_data.empty:
            self._extract_macro_features(macro_data)

        # NOTE: industry_features 口径暂不从 ths_daily 派生，避免引入额外语义变化。

        # Break line to avoid line overflow
        market_state_features = MarketStateFeatures(
            rsi=technical_features.get("rsi"),
            macd=technical_features.get("macd_line"),
            bollinger_position=technical_features.get("ma_divergence"),
            ma20_ma60_cross=technical_features.get("ma20_ma60_cross"),
            ma60_slope_20d=technical_features.get("ma60_slope_20d"),
            drawdown_from_60d_high=technical_features.get("drawdown_from_60d_high"),
            rally_from_60d_low=technical_features.get("rally_from_60d_low"),
            rsi_5d_change=technical_features.get("rsi_5d_change"),
            ma20_ma60_persistence_days=technical_features.get("ma20_ma60_persistence_days"),
            ma20_ma60_cross_recency=technical_features.get("ma20_ma60_cross_recency"),
            advance_decline_ratio=(
                (
                    float(concept_features.get("concept_up_ratio", 0.0))
                    / max(float(concept_features.get("concept_down_ratio", 0.0)), 1e-6)
                )
                if sector_daily_data is not None and concept_features
                else None
            ),
            new_high_low_ratio=(
                float(concept_features.get("hot_concept_count", 0.0))
                / max(float(len(sector_daily_data) if sector_daily_data is not None else 0), 1.0)
                if sector_daily_data is not None and concept_features
                else None
            ),
            historical_volatility=volatility_features.get("historical_volatility"),
            parkinson_volatility=volatility_features.get("parkinson_volatility"),
            realized_volatility=volatility_features.get("realized_volatility"),
            volatility_ratio=volatility_features.get("volatility_ratio"),
            volatility_trend=volatility_features.get("volatility_trend"),
            volatility_percentile=volatility_features.get("volatility_percentile"),
            volume_ratio=volume_features.get("volume_ratio"),
            volume_trend=volume_features.get("volume_trend"),
            volume_surge=volume_features.get("volume_surge"),
            price_volume_correlation=volume_features.get("price_volume_correlation"),
            concept_heat_avg=(
                concept_features.get("concept_avg_change") if sector_daily_data is not None else None
            ),
            hot_concept_count=(
                self._convert_to_int(concept_features.get("hot_concept_count"))
                if sector_daily_data is not None
                else None
            ),
            concept_up_ratio=(
                concept_features.get("concept_up_ratio") if sector_daily_data is not None else None
            ),
            concept_down_ratio=(
                concept_features.get("concept_down_ratio") if sector_daily_data is not None else None
            ),
            concept_avg_change=(
                concept_features.get("concept_avg_change") if sector_daily_data is not None else None
            ),
            concept_change_std=(
                concept_features.get("concept_change_std") if sector_daily_data is not None else None
            ),
            concept_rotation_strength=(
                concept_features.get("concept_rotation_strength") if sector_daily_data is not None else None
            ),
            concept_concentration=(
                concept_features.get("concept_concentration") if sector_daily_data is not None else None
            ),
            sector_heat_avg=(
                concept_features.get("concept_avg_change") if sector_daily_data is not None else None
            ),
            hot_sector_count=(
                self._convert_to_int(concept_features.get("hot_concept_count"))
                if sector_daily_data is not None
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
        except (RuntimeError, TypeError, ValueError, KeyError, IndexError, AttributeError) as e:
            logger.error("Macro feature extraction failed: %s", e)

        return features

    def get_all_feature_names(self) -> list[str]:
        """Get all feature names"""
        all_names = []
        all_names.extend(self.technical_extractor.get_feature_names())
        all_names.extend(self.volatility_extractor.get_feature_names())
        all_names.extend(self.volume_extractor.get_feature_names())
        all_names.extend(self.sector_extractor.get_feature_names())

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
