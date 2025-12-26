"""新闻政策机器学习配置"""

import os
from typing import Any

# 模型配置
MODEL_CONFIGS = {
    "sentiment": {
        "model_name": "bert-base-chinese",
        "max_length": 512,
        "batch_size": 16,
        "device": "cpu",  # 可设置为 'cuda' 或 'mps'
        "confidence_threshold": 0.7,
        "fallback_threshold": 0.5,
        "cache_size": 1000,
    },
    "policy_impact": {
        "model_type": "lstm",
        "hidden_size": 128,
        "num_layers": 2,
        "dropout": 0.2,
        "sequence_length": 7,
        "prediction_horizon": 3,
        "features": [
            "sentiment_score",
            "keyword_strength",
            "source_authority",
            "policy_category",
            "sector_relevance",
            "market_context",
            "volatility_index",
            "liquidity_impact",
            "time_decay_factor",
            "historical_response",
        ],
        "fallback_impact": 0.5,
        "confidence_weight": 0.8,
    },
    "anomaly_detection": {
        "algorithm": "isolation_forest",
        "contamination": 0.1,
        "n_estimators": 100,
        "max_samples": "auto",
        "random_state": 42,
        "features": [
            "sentiment_score",
            "sentiment_volatility",
            "keyword_density",
            "news_frequency",
            "source_diversity",
            "time_clustering",
            "market_correlation",
            "volume_anomaly",
            "price_impact",
            "social_media_mentions",
        ],
        "thresholds": {
            "extreme_sentiment": 0.9,
            "high_frequency": 3.0,
            "volume_spike": 2.0,
            "market_correlation": 0.8,
        },
    },
}

# 路径配置
PATH_CONFIGS = {
    "models": {
        "sentiment": os.path.join("news", "ml", "models", "sentiment_model"),
        "policy_impact": os.path.join("news", "ml", "models", "policy_impact_model"),
        "anomaly": os.path.join("news", "ml", "models", "anomaly_model"),
    },
    "data": {
        "training": os.path.join("data", "training"),
        "cache": os.path.join("data", "cache"),
        "logs": os.path.join("logs", "ml"),
    },
}

# 运行时配置
RUNTIME_CONFIGS = {
    "batch_processing": {
        "max_batch_size": 100,
        "timeout_seconds": 30,
        "retry_attempts": 3,
        "retry_delay": 1.0,
    },
    "monitoring": {"log_level": "INFO", "metrics_interval": 60, "alert_threshold": 0.8},
    "performance": {
        "enable_cache": True,
        "cache_ttl": 3600,
        "max_memory_mb": 1024,
        "cleanup_interval": 300,
    },
}

# 阈值配置
THRESHOLD_CONFIGS = {
    "sentiment": {
        "positive": 0.3,
        "neutral": (-0.3, 0.3),
        "negative": -0.3,
        "high_confidence": 0.8,
    },
    "policy_impact": {
        "significant": 0.7,
        "moderate": (0.4, 0.7),
        "low": 0.4,
        "high_confidence": 0.75,
    },
    "anomaly": {"critical": 0.9, "warning": (0.7, 0.9), "normal": 0.7},
}

# 特征权重配置
FEATURE_WEIGHTS = {
    "sentiment": {"content_weight": 0.6, "title_weight": 0.3, "source_weight": 0.1},
    "policy_impact": {
        "sentiment": 0.25,
        "authority": 0.2,
        "relevance": 0.2,
        "market_context": 0.15,
        "historical": 0.2,
    },
    "anomaly": {"statistical": 0.4, "contextual": 0.3, "temporal": 0.3},
}

# 缓存配置
CACHE_CONFIGS = {
    "sentiment": {"ttl": 3600, "max_size": 10000, "compression": True},
    "policy_impact": {"ttl": 7200, "max_size": 5000, "compression": True},
    "anomaly": {"ttl": 1800, "max_size": 2000, "compression": False},
}

# 日志配置
LOGGING_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s"},
        "detailed": {
            "format": "%(asctime)s [%(levelname)s] %(name)s.%(funcName)s:%(lineno)d: %(message)s",
        },
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "level": "INFO", "formatter": "standard"},
        "file": {
            "class": "logging.FileHandler",
            "filename": "logs/ml_system.log",
            "level": "DEBUG",
            "formatter": "detailed",
        },
    },
    "loggers": {"news.ml": {"handlers": ["console", "file"], "level": "DEBUG", "propagate": False}},
}


def get_model_config(model_type: str) -> dict[str, Any]:
    """获取模型配置"""
    return MODEL_CONFIGS.get(model_type, {})


def get_path_config(path_type: str, sub_type: str | None = None) -> str:
    """获取路径配置"""
    if sub_type:
        path_dict = PATH_CONFIGS.get(path_type, {})
        if isinstance(path_dict, dict):
            return path_dict.get(sub_type, "")
        return ""
    path_value = PATH_CONFIGS.get(path_type, "")
    return path_value if isinstance(path_value, str) else ""


def get_runtime_config(config_type: str) -> dict[str, Any]:
    """获取运行时配置"""
    cfg = RUNTIME_CONFIGS.get(config_type, {})
    return cfg if isinstance(cfg, dict) else {}


def get_threshold_config(threshold_type: str) -> dict[str, Any]:
    """获取阈值配置"""
    cfg = THRESHOLD_CONFIGS.get(threshold_type, {})
    return cfg if isinstance(cfg, dict) else {}


def get_feature_weights(weight_type: str) -> dict[str, float]:
    """获取特征权重"""
    cfg = FEATURE_WEIGHTS.get(weight_type, {})
    return cfg if isinstance(cfg, dict) else {}


def get_cache_config(cache_type: str) -> dict[str, Any]:
    """获取缓存配置"""
    cfg = CACHE_CONFIGS.get(cache_type, {})
    return cfg if isinstance(cfg, dict) else {}


# 验证配置
if __name__ == "__main__":
    # 检查并创建必要的路径
    for _, paths in PATH_CONFIGS["models"].items():
        full_path = os.path.join(os.getcwd(), paths)
        os.makedirs(full_path, exist_ok=True)

    for _, paths in PATH_CONFIGS["data"].items():
        full_path = os.path.join(os.getcwd(), paths)
        os.makedirs(full_path, exist_ok=True)

    print("配置验证完成，必要路径已创建")
