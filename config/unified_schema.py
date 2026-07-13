# 文件路径：config/unified_schema.py
# 文件名：unified_schema.py
# 文件职责：承接统一配置的类型 schema 与默认值，不读取、合并或持久化配置。

from __future__ import annotations

from dataclasses import dataclass, field

JsonDict = dict[str, object]


@dataclass
class DataSourceConfig:
    source_priority: dict[str, list[str]] = field(default_factory=dict)
    tushare: JsonDict = field(default_factory=dict)
    akshare: JsonDict = field(default_factory=dict)
    baostock: JsonDict = field(default_factory=dict)


@dataclass
class DatabaseConfig:
    host: str = "localhost"
    port: int = 27017
    database: str = "trading_system"
    enabled: bool = True
    username: str | None = None
    password: str | None = None


@dataclass
class RedisConfig:
    host: str = "localhost"
    port: int = 6379
    db: int = 0
    enabled: bool = True
    password: str | None = None


@dataclass
class StrategyConfig:
    available: list[str] = field(default_factory=list)
    default: str = "trader_opportunistic"
    config_dir: str = "config/strategies"


@dataclass
class SystemConfig:
    log_level: str = "INFO"
    timezone: str = "Asia/Shanghai"
    python_unbuffered: int = 1
    random_seed: int = 42


@dataclass
class TrainingConfig:
    epochs: int = 100
    batch_size: int = 32
    learning_rate: float = 0.001
    evaluation_episodes: int = 100
    validation_split: float = 0.2
    algorithm: str = "ppo"
    algorithm_specific: JsonDict = field(
        default_factory=lambda: {
            "ppo": {"rl_params": {"n_steps": 2048, "gamma": 0.99, "gae_lambda": 0.95, "clip_range": 0.2, "ent_coef": 0.01, "vf_coef": 0.5, "max_grad_norm": 0.5}},
            "supervised": {"sl_params": {"optimizer": "adam", "loss_function": "mse", "weight_decay": 0.0001, "scheduler": "cosine"}},
        }
    )
    parameter_conversion: JsonDict = field(default_factory=lambda: {"enabled": True, "validation": True, "auto_mapping": True, "strict_mode": False})
    environment: JsonDict = field(default_factory=lambda: {"parallel_envs": 1, "seed": 42, "deterministic": False, "device": "auto"})


@dataclass
class BacktestConfig:
    default_duration: str = "3y"
    max_workers: int = 4
    initial_capital: float = 100000.0
    commission: float = 0.00012
    slippage: float = 0.0002


@dataclass
class RiskManagementConfig:
    max_peak_drawdown: float = 0.1
    max_daily_drawdown: float = 0.05
    max_daily_loss: float = 0.05
    max_position_size: float = 0.4
    stop_loss_threshold: float = 0.06
    take_profit_threshold: float = 0.15
    max_consecutive_losses: int = 3


@dataclass
class UnifiedConfig:
    data_sources: DataSourceConfig = field(default_factory=DataSourceConfig)
    mongodb: DatabaseConfig = field(default_factory=DatabaseConfig)
    redis: RedisConfig = field(default_factory=RedisConfig)
    strategies: StrategyConfig = field(default_factory=StrategyConfig)
    system: SystemConfig = field(default_factory=SystemConfig)
    training: TrainingConfig = field(default_factory=TrainingConfig)
    backtest: BacktestConfig = field(default_factory=BacktestConfig)
    risk_management: RiskManagementConfig = field(default_factory=RiskManagementConfig)
    model_save_path: str = "models"
    data_cache_path: str = "cache"
    news_sources: JsonDict = field(default_factory=dict)
    technical_indicators: JsonDict = field(default_factory=dict)
    data_quality: JsonDict = field(default_factory=dict)
    minute_data: JsonDict = field(default_factory=dict)
    canary_config: JsonDict = field(default_factory=dict)
    performance_db_config: JsonDict = field(default_factory=dict)
    stock_pool: JsonDict = field(default_factory=dict)
    fund_behavior: JsonDict = field(default_factory=dict)
    data_download: JsonDict = field(default_factory=dict)
    news_data_sources: JsonDict = field(default_factory=dict)
    visualization: JsonDict = field(default_factory=dict)
    evolution_enhancement: JsonDict = field(default_factory=dict)


__all__ = ["BacktestConfig", "DataSourceConfig", "DatabaseConfig", "RedisConfig", "RiskManagementConfig", "StrategyConfig", "SystemConfig", "TrainingConfig", "UnifiedConfig"]
