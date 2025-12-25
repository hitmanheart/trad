"""市场环境配置管理模块

提供市场环境判断系统的统一配置管理，集成到现有配置系统中。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

# 集成现有配置系统
from share.types.market_environment_types import MarketEnvironment


@dataclass
class TechnicalIndicatorConfig:
    """技术指标配置"""

    rsi_period: int = 14
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    bollinger_period: int = 20
    bollinger_std: float = 2.0
    stoch_k_period: int = 14
    stoch_d_period: int = 3
    williams_r_period: int = 14
    cci_period: int = 20


@dataclass
class VolatilityConfig:
    """波动率配置"""

    window_size: int = 20
    methods: list[str] = field(
        default_factory=lambda: ["parkinson", "garman_klass", "rogers_satchell"]
    )
    min_periods: int = 10
    annualize: bool = True
    trading_days_per_year: int = 252


@dataclass
class VolumeConfig:
    """成交量配置"""

    window_size: int = 20
    include_turnover: bool = True
    normalize: bool = True
    volume_ma_periods: list[int] = field(default_factory=lambda: [5, 10, 20])
    relative_volume_threshold: float = 1.5


@dataclass
class ConceptHeatConfig:
    """概念热度配置"""

    top_n_concepts: int = 50
    weight_price: float = 0.6
    weight_volume: float = 0.4
    decay_factor: float = 0.95
    min_concept_stocks: int = 3
    heat_threshold: float = 0.1
    trend_window: int = 5


@dataclass
class FeatureConfig:
    """特征工程配置"""

    technical_indicators: TechnicalIndicatorConfig = field(default_factory=TechnicalIndicatorConfig)
    volatility: VolatilityConfig = field(default_factory=VolatilityConfig)
    volume: VolumeConfig = field(default_factory=VolumeConfig)
    concept_heat: ConceptHeatConfig = field(default_factory=ConceptHeatConfig)

    # 特征选择配置
    enable_feature_selection: bool = True
    max_features: int = 50
    feature_importance_threshold: float = 0.01


@dataclass
class KMeansConfig:
    """KMeans配置"""

    n_clusters: int = 5
    random_state: int = 42
    max_iter: int = 300
    n_init: int = 10
    algorithm: str = "lloyd"
    tol: float = 1e-4


@dataclass
class TransformerConfig:
    """Transformer配置"""

    d_model: int = 128
    nhead: int = 8
    num_layers: int = 4
    dim_feedforward: int = 512
    dropout: float = 0.1
    sequence_length: int = 60
    activation: str = "relu"
    layer_norm_eps: float = 1e-5


@dataclass
class TrainingConfig:
    """训练配置"""

    batch_size: int = 32
    learning_rate: float = 0.001
    epochs: int = 100
    early_stopping_patience: int = 10
    validation_split: float = 0.2
    test_split: float = 0.1
    optimizer: str = "adam"
    scheduler: str = "cosine"
    weight_decay: float = 1e-4
    gradient_clip_norm: float = 1.0


@dataclass
class ModelConfig:
    """模型配置"""

    kmeans: KMeansConfig = field(default_factory=KMeansConfig)
    transformer: TransformerConfig = field(default_factory=TransformerConfig)
    training: TrainingConfig = field(default_factory=TrainingConfig)

    # 模型版本化配置
    model_version: str = "v1.0"
    auto_versioning: bool = True
    max_model_versions: int = 10


@dataclass
class CacheConfig:
    """缓存配置"""

    enable_cache: bool = True
    cache_ttl_minutes: int = 30
    max_cache_size: int = 1000
    cache_backend: str = "memory"  # memory, redis
    redis_url: str = "redis://localhost:6379/0"


@dataclass
class FallbackConfig:
    """回退策略配置"""

    enable_fallback: bool = True
    rsi_oversold: float = 30.0
    rsi_overbought: float = 70.0
    volatility_threshold: float = 0.02
    volume_threshold: float = 1.5
    default_environment: MarketEnvironment = MarketEnvironment.NEUTRAL


@dataclass
class DataConfig:
    """数据配置"""

    # 数据频率配置
    default_frequency: str = "30min"  # 30min, 1h, 1d
    supported_frequencies: list[str] = field(default_factory=lambda: ["30min", "1h", "1d"])

    # 数据窗口配置
    context_window_days: int = 60
    prediction_window_days: int = 5
    min_data_points: int = 100

    # 数据质量配置
    max_missing_ratio: float = 0.1
    outlier_detection: bool = True
    outlier_method: str = "iqr"  # iqr, zscore


@dataclass
class LoggingConfig:
    """日志配置"""

    log_level: str = "INFO"
    log_predictions: bool = True
    log_features: bool = False
    log_model_metrics: bool = True
    audit_stage: str = "market_env_judge"


@dataclass
class MarketEnvConfig:
    """市场环境判断系统配置"""

    # 核心配置
    feature_config: FeatureConfig = field(default_factory=FeatureConfig)
    model_config: ModelConfig = field(default_factory=ModelConfig)
    cache_config: CacheConfig = field(default_factory=CacheConfig)
    fallback_config: FallbackConfig = field(default_factory=FallbackConfig)
    data_config: DataConfig = field(default_factory=DataConfig)
    logging_config: LoggingConfig = field(default_factory=LoggingConfig)

    # 系统配置
    enable_gpu: bool = False
    num_workers: int = 4
    random_seed: int = 42

    @classmethod
    def from_env(cls) -> MarketEnvConfig:
        """从环境变量创建配置

        Returns:
            配置实例
        """
        config = cls()

        # 从环境变量读取配置
        if os.getenv("MARKET_ENV_ENABLE_GPU"):
            config.enable_gpu = os.getenv("MARKET_ENV_ENABLE_GPU").lower() == "true"

        if os.getenv("MARKET_ENV_NUM_WORKERS"):
            config.num_workers = int(os.getenv("MARKET_ENV_NUM_WORKERS"))

        if os.getenv("MARKET_ENV_RANDOM_SEED"):
            config.random_seed = int(os.getenv("MARKET_ENV_RANDOM_SEED"))

        # 特征配置
        if os.getenv("MARKET_ENV_MAX_FEATURES"):
            config.feature_config.max_features = int(os.getenv("MARKET_ENV_MAX_FEATURES"))

        # 缓存配置
        if os.getenv("MARKET_ENV_CACHE_TTL"):
            config.cache_config.cache_ttl_minutes = int(os.getenv("MARKET_ENV_CACHE_TTL"))

        if os.getenv("MARKET_ENV_CACHE_BACKEND"):
            config.cache_config.cache_backend = os.getenv("MARKET_ENV_CACHE_BACKEND")

        if os.getenv("MARKET_ENV_REDIS_URL"):
            config.cache_config.redis_url = os.getenv("MARKET_ENV_REDIS_URL")

        return config

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式

        Returns:
            配置字典
        """
        return {
            "feature_config": {
                "technical_indicators": {
                    "rsi_period": self.feature_config.technical_indicators.rsi_period,
                    "macd_fast": self.feature_config.technical_indicators.macd_fast,
                    "macd_slow": self.feature_config.technical_indicators.macd_slow,
                    "macd_signal": self.feature_config.technical_indicators.macd_signal,
                    "bollinger_period": self.feature_config.technical_indicators.bollinger_period,
                    "bollinger_std": self.feature_config.technical_indicators.bollinger_std,
                    "stoch_k_period": self.feature_config.technical_indicators.stoch_k_period,
                    "stoch_d_period": self.feature_config.technical_indicators.stoch_d_period,
                    "williams_r_period": self.feature_config.technical_indicators.williams_r_period,
                    "cci_period": self.feature_config.technical_indicators.cci_period,
                },
                "volatility": {
                    "window_size": self.feature_config.volatility.window_size,
                    "methods": self.feature_config.volatility.methods,
                    "min_periods": self.feature_config.volatility.min_periods,
                    "annualize": self.feature_config.volatility.annualize,
                    "trading_days_per_year": self.feature_config.volatility.trading_days_per_year,
                },
                "volume": {
                    "window_size": self.feature_config.volume.window_size,
                    "include_turnover": self.feature_config.volume.include_turnover,
                    "normalize": self.feature_config.volume.normalize,
                    "volume_ma_periods": self.feature_config.volume.volume_ma_periods,
                    "relative_volume_threshold": (
                        self.feature_config.volume.relative_volume_threshold
                    ),
                },
                "concept_heat": {
                    "top_n_concepts": self.feature_config.concept_heat.top_n_concepts,
                    "weight_price": self.feature_config.concept_heat.weight_price,
                    "weight_volume": self.feature_config.concept_heat.weight_volume,
                    "decay_factor": self.feature_config.concept_heat.decay_factor,
                    "min_concept_stocks": self.feature_config.concept_heat.min_concept_stocks,
                    "heat_threshold": self.feature_config.concept_heat.heat_threshold,
                    "trend_window": self.feature_config.concept_heat.trend_window,
                },
                "enable_feature_selection": self.feature_config.enable_feature_selection,
                "max_features": self.feature_config.max_features,
                "feature_importance_threshold": self.feature_config.feature_importance_threshold,
            },
            "model_config": {
                "kmeans": {
                    "n_clusters": self.model_config.kmeans.n_clusters,
                    "random_state": self.model_config.kmeans.random_state,
                    "max_iter": self.model_config.kmeans.max_iter,
                    "n_init": self.model_config.kmeans.n_init,
                    "algorithm": self.model_config.kmeans.algorithm,
                    "tol": self.model_config.kmeans.tol,
                },
                "transformer": {
                    "d_model": self.model_config.transformer.d_model,
                    "nhead": self.model_config.transformer.nhead,
                    "num_layers": self.model_config.transformer.num_layers,
                    "dim_feedforward": self.model_config.transformer.dim_feedforward,
                    "dropout": self.model_config.transformer.dropout,
                    "sequence_length": self.model_config.transformer.sequence_length,
                    "activation": self.model_config.transformer.activation,
                    "layer_norm_eps": self.model_config.transformer.layer_norm_eps,
                },
                "training": {
                    "batch_size": self.model_config.training.batch_size,
                    "learning_rate": self.model_config.training.learning_rate,
                    "epochs": self.model_config.training.epochs,
                    "early_stopping_patience": self.model_config.training.early_stopping_patience,
                    "validation_split": self.model_config.training.validation_split,
                    "test_split": self.model_config.training.test_split,
                    "optimizer": self.model_config.training.optimizer,
                    "scheduler": self.model_config.training.scheduler,
                    "weight_decay": self.model_config.training.weight_decay,
                    "gradient_clip_norm": self.model_config.training.gradient_clip_norm,
                },
                "model_version": self.model_config.model_version,
                "auto_versioning": self.model_config.auto_versioning,
                "max_model_versions": self.model_config.max_model_versions,
            },
            "cache_config": {
                "enable_cache": self.cache_config.enable_cache,
                "cache_ttl_minutes": self.cache_config.cache_ttl_minutes,
                "max_cache_size": self.cache_config.max_cache_size,
                "cache_backend": self.cache_config.cache_backend,
                "redis_url": self.cache_config.redis_url,
            },
            "fallback_config": {
                "enable_fallback": self.fallback_config.enable_fallback,
                "rsi_oversold": self.fallback_config.rsi_oversold,
                "rsi_overbought": self.fallback_config.rsi_overbought,
                "volatility_threshold": self.fallback_config.volatility_threshold,
                "volume_threshold": self.fallback_config.volume_threshold,
                "default_environment": self.fallback_config.default_environment.value,
            },
            "data_config": {
                "default_frequency": self.data_config.default_frequency,
                "supported_frequencies": self.data_config.supported_frequencies,
                "context_window_days": self.data_config.context_window_days,
                "prediction_window_days": self.data_config.prediction_window_days,
                "min_data_points": self.data_config.min_data_points,
                "max_missing_ratio": self.data_config.max_missing_ratio,
                "outlier_detection": self.data_config.outlier_detection,
                "outlier_method": self.data_config.outlier_method,
            },
            "logging_config": {
                "log_level": self.logging_config.log_level,
                "log_predictions": self.logging_config.log_predictions,
                "log_features": self.logging_config.log_features,
                "log_model_metrics": self.logging_config.log_model_metrics,
                "audit_stage": self.logging_config.audit_stage,
            },
            "system_config": {
                "enable_gpu": self.enable_gpu,
                "num_workers": self.num_workers,
                "random_seed": self.random_seed,
            },
        }

    @classmethod
    def from_dict(cls, config_dict: dict[str, Any]) -> MarketEnvConfig:
        """从字典创建配置

        Args:
            config_dict: 配置字典

        Returns:
            配置实例
        """
        config = cls()

        # 更新特征配置
        if "feature_config" in config_dict:
            feature_dict = config_dict["feature_config"]

            if "technical_indicators" in feature_dict:
                tech_dict = feature_dict["technical_indicators"]
                config.feature_config.technical_indicators.rsi_period = tech_dict.get(
                    "rsi_period", 14
                )
                config.feature_config.technical_indicators.macd_fast = tech_dict.get(
                    "macd_fast", 12
                )
                config.feature_config.technical_indicators.macd_slow = tech_dict.get(
                    "macd_slow", 26
                )
                config.feature_config.technical_indicators.macd_signal = tech_dict.get(
                    "macd_signal", 9
                )
                config.feature_config.technical_indicators.bollinger_period = tech_dict.get(
                    "bollinger_period", 20
                )
                config.feature_config.technical_indicators.bollinger_std = tech_dict.get(
                    "bollinger_std", 2.0
                )
                config.feature_config.technical_indicators.stoch_k_period = tech_dict.get(
                    "stoch_k_period", 14
                )
                config.feature_config.technical_indicators.stoch_d_period = tech_dict.get(
                    "stoch_d_period", 3
                )
                config.feature_config.technical_indicators.williams_r_period = tech_dict.get(
                    "williams_r_period", 14
                )
                config.feature_config.technical_indicators.cci_period = tech_dict.get(
                    "cci_period", 20
                )

            if "volatility" in feature_dict:
                vol_dict = feature_dict["volatility"]
                config.feature_config.volatility.window_size = vol_dict.get("window_size", 20)
                config.feature_config.volatility.methods = vol_dict.get(
                    "methods", ["parkinson", "garman_klass", "rogers_satchell"]
                )
                config.feature_config.volatility.min_periods = vol_dict.get("min_periods", 10)
                config.feature_config.volatility.annualize = vol_dict.get("annualize", True)
                config.feature_config.volatility.trading_days_per_year = vol_dict.get(
                    "trading_days_per_year", 252
                )

            # 更新其他配置...

        # 更新系统配置
        if "system_config" in config_dict:
            system_dict = config_dict["system_config"]
            config.enable_gpu = system_dict.get("enable_gpu", False)
            config.num_workers = system_dict.get("num_workers", 4)
            config.random_seed = system_dict.get("random_seed", 42)

        return config


def get_default_market_env_config() -> MarketEnvConfig:
    """获取默认市场环境配置

    Returns:
        默认配置实例
    """
    return MarketEnvConfig()


def create_production_market_env_config() -> MarketEnvConfig:
    """创建生产环境配置

    Returns:
        生产环境配置实例
    """
    config = MarketEnvConfig()

    # 生产环境优化配置
    config.enable_gpu = True
    config.num_workers = 8
    config.cache_config.enable_cache = True
    config.cache_config.cache_ttl_minutes = 60
    config.cache_config.max_cache_size = 5000
    config.cache_config.cache_backend = "redis"

    # 模型配置优化
    config.model_config.training.epochs = 200
    config.model_config.training.early_stopping_patience = 20

    return config


def create_development_market_env_config() -> MarketEnvConfig:
    """创建开发环境配置

    Returns:
        开发环境配置实例
    """
    config = MarketEnvConfig()

    # 开发环境简化配置
    config.enable_gpu = False
    config.num_workers = 2
    config.cache_config.enable_cache = False
    config.model_config.training.epochs = 50
    config.model_config.training.batch_size = 16

    return config
