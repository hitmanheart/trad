"""市场环境配置管理模块

提供市场环境判断系统的统一配置管理，集成到现有配置系统中�?"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

# 集成现有配置系统
from share.types.market_environment_types import MarketEnvironment


@dataclass
class TechnicalIndicatorConfig:
    """技术指标配�?""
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
    """波动率配�?""
    window_size: int = 20
    methods: list[str] = field(
        default_factory=lambda: ["parkinson", "garman_klass", "rogers_satchell"]
    )
    min_periods: int = 10
    annualize: bool = True
    trading_days_per_year: int = 252


@dataclass
class VolumeConfig:
    """成交量配�?""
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
    
    # 模型版本化配�?    model_version: str = "v1.0"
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
        """从环境变量创建配�?        
        Returns:
            配置实例
        """
        config = cls()
        
        # 从环境变量读取配�?        config.enable_gpu = os.getenv("MARKET_ENV_ENABLE_GPU", "false").lower() == "true"
        config.num_workers = int(os.getenv("MARKET_ENV_NUM_WORKERS", "4"))
        config.random_seed = int(os.getenv("MARKET_ENV_RANDOM_SEED", "42"))
        
        # 模型配置
        config.model_config.model_version = os.getenv("MARKET_ENV_MODEL_VERSION", "v1.0")
        config.model_config.kmeans.n_clusters = int(os.getenv("MARKET_ENV_KMEANS_CLUSTERS", "5"))
        config.model_config.transformer.d_model = int(
            os.getenv("MARKET_ENV_TRANSFORMER_D_MODEL", "128")
        )
        
        # 缓存配置
        config.cache_config.enable_cache = (
            os.getenv("MARKET_ENV_ENABLE_CACHE", "true").lower() == "true"
        )
        config.cache_config.cache_ttl_minutes = int(os.getenv("MARKET_ENV_CACHE_TTL", "30"))
        config.cache_config.cache_backend = os.getenv("MARKET_ENV_CACHE_BACKEND", "memory")
        config.cache_config.redis_url = os.getenv("MARKET_ENV_REDIS_URL", "redis://localhost:6379/0")
        
        # 数据配置
        config.data_config.default_frequency = os.getenv("MARKET_ENV_DEFAULT_FREQUENCY", "30min")
        config.data_config.context_window_days = int(os.getenv("MARKET_ENV_CONTEXT_WINDOW", "60"))
        
        # 日志配置
        config.logging_config.log_level = os.getenv("MARKET_ENV_LOG_LEVEL", "INFO")
        config.logging_config.audit_stage = os.getenv("MARKET_ENV_AUDIT_STAGE", "market_env_judge")
        
        return config
    
    def to_dict(self) -> dict[str, Any]:
        """转换为字�?        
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
                },
                "volatility": {
                    "window_size": self.feature_config.volatility.window_size,
                    "methods": self.feature_config.volatility.methods,
                    "annualize": self.feature_config.volatility.annualize,
                },
                "volume": {
                    "window_size": self.feature_config.volume.window_size,
                    "include_turnover": self.feature_config.volume.include_turnover,
                    "normalize": self.feature_config.volume.normalize,
                },
                "concept_heat": {
                    "top_n_concepts": self.feature_config.concept_heat.top_n_concepts,
                    "weight_price": self.feature_config.concept_heat.weight_price,
                    "weight_volume": self.feature_config.concept_heat.weight_volume,
                    "decay_factor": self.feature_config.concept_heat.decay_factor,
                }
            },
            "model_config": {
                "model_version": self.model_config.model_version,
                "kmeans": {
                    "n_clusters": self.model_config.kmeans.n_clusters,
                    "random_state": self.model_config.kmeans.random_state,
                    "max_iter": self.model_config.kmeans.max_iter,
                },
                "transformer": {
                    "d_model": self.model_config.transformer.d_model,
                    "nhead": self.model_config.transformer.nhead,
                    "num_layers": self.model_config.transformer.num_layers,
                    "sequence_length": self.model_config.transformer.sequence_length,
                },
                "training": {
                    "batch_size": self.model_config.training.batch_size,
                    "learning_rate": self.model_config.training.learning_rate,
                    "epochs": self.model_config.training.epochs,
                }
            },
            "cache_config": {
                "enable_cache": self.cache_config.enable_cache,
                "cache_ttl_minutes": self.cache_config.cache_ttl_minutes,
                "cache_backend": self.cache_config.cache_backend,
            },
            "fallback_config": {
                "enable_fallback": self.fallback_config.enable_fallback,
                "rsi_oversold": self.fallback_config.rsi_oversold,
                "rsi_overbought": self.fallback_config.rsi_overbought,
                "volatility_threshold": self.fallback_config.volatility_threshold,
            },
            "data_config": {
                "default_frequency": self.data_config.default_frequency,
                "context_window_days": self.data_config.context_window_days,
                "prediction_window_days": self.data_config.prediction_window_days,
            },
            "enable_gpu": self.enable_gpu,
            "num_workers": self.num_workers,
            "random_seed": self.random_seed,
        }
    
    def validate(self) -> list[str]:
        """验证配置
        
        Returns:
            错误信息列表
        """
        errors = []
        
        # 验证基本配置
        if self.num_workers < 1:
            errors.append("num_workers必须大于0")
        
        # 验证模型配置
        if self.model_config.kmeans.n_clusters < 2:
            errors.append("KMeans聚类数必须大于等�?")
        
        if self.model_config.transformer.d_model < 1:
            errors.append("Transformer模型维度必须大于0")
        
        if self.model_config.transformer.nhead < 1:
            errors.append("Transformer注意力头数必须大�?")
        
        if self.model_config.transformer.d_model % self.model_config.transformer.nhead != 0:
            errors.append("Transformer模型维度必须能被注意力头数整�?)
        
        # 验证训练配置
        if self.model_config.training.batch_size < 1:
            errors.append("批次大小必须大于0")
        
        if self.model_config.training.learning_rate <= 0:
            errors.append("学习率必须大�?")
        
        if not (0 < self.model_config.training.validation_split < 1):
            errors.append("验证集比例必须在0�?之间")
        
        # 验证数据配置
        if self.data_config.context_window_days < 1:
            errors.append("上下文窗口天数必须大�?")
        
        if self.data_config.prediction_window_days < 1:
            errors.append("预测窗口天数必须大于0")
        
        if not (0 <= self.data_config.max_missing_ratio <= 1):
            errors.append("最大缺失比例必须在0�?之间")
        
        # 验证特征配置
        if (
            self.feature_config.concept_heat.weight_price + 
            self.feature_config.concept_heat.weight_volume != 1.0
        ):
            errors.append("概念热度价格权重和成交量权重之和必须等于1")
        
        return errors


# 全局配置实例
_global_config: MarketEnvConfig | None = None


def get_market_env_config() -> MarketEnvConfig:
    """获取全局市场环境配置
    
    Returns:
        配置实例
    """
    global _global_config
    
    if _global_config is None:
        _global_config = MarketEnvConfig.from_env()
    
    return _global_config


def reset_market_env_config() -> None:
    """重置全局配置（主要用于测试）"""
    global _global_config
    _global_config = None
