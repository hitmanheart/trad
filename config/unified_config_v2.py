"""统一配置系统 v2.0

重新设计的统一配置管理器，整合所有分散的配置文件和配置逻辑：
- 单一配置入口点
- 强类型配置访问
- 环境变量覆盖支持
- 配置验证和默认值
- 向后兼容性保证
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv


@dataclass
class DataSourceConfig:
    """数据源配置"""

    source_priority: dict[str, list[str]] = field(default_factory=dict)
    tushare: dict[str, Any] = field(default_factory=dict)
    akshare: dict[str, Any] = field(default_factory=dict)
    baostock: dict[str, Any] = field(default_factory=dict)


@dataclass
class DatabaseConfig:
    """数据库配置"""

    host: str = "localhost"
    port: int = 27017
    database: str = "trading_system"
    enabled: bool = True
    username: str | None = None
    password: str | None = None


@dataclass
class RedisConfig:
    """Redis配置"""

    host: str = "localhost"
    port: int = 6379
    db: int = 0
    enabled: bool = True
    password: str | None = None


@dataclass
class StrategyConfig:
    """策略配置"""

    available: list[str] = field(default_factory=list)
    default: str = "trader_opportunistic"
    config_dir: str = "config/strategies"


@dataclass
class SystemConfig:
    """系统配置"""

    log_level: str = "INFO"
    timezone: str = "Asia/Shanghai"
    python_unbuffered: int = 1
    random_seed: int = 42


@dataclass
class TrainingConfig:
    """训练配置"""

    epochs: int = 100
    batch_size: int = 32
    learning_rate: float = 0.001


@dataclass
class BacktestConfig:
    """回测配置"""

    default_duration: str = "3y"
    max_workers: int = 4
    initial_capital: float = 100000.0


@dataclass
class RiskManagementConfig:
    """风险管理配置"""

    base_max_drawdown: float = 0.1
    base_max_position_size: float = 0.3
    base_daily_loss_limit: float = 0.05


@dataclass
class UnifiedConfig:
    """统一配置数据类"""

    data_sources: DataSourceConfig = field(default_factory=DataSourceConfig)
    mongodb: DatabaseConfig = field(default_factory=DatabaseConfig)
    redis: RedisConfig = field(default_factory=RedisConfig)
    strategies: StrategyConfig = field(default_factory=StrategyConfig)
    system: SystemConfig = field(default_factory=SystemConfig)
    training: TrainingConfig = field(default_factory=TrainingConfig)
    backtest: BacktestConfig = field(default_factory=BacktestConfig)
    risk_management: RiskManagementConfig = field(default_factory=RiskManagementConfig)

    # 路径配置
    model_save_path: str = "models"
    data_cache_path: str = "cache"

    # 其他配置
    news_sources: dict[str, Any] = field(default_factory=dict)
    technical_indicators: dict[str, Any] = field(default_factory=dict)
    data_quality: dict[str, Any] = field(default_factory=dict)
    minute_data: dict[str, Any] = field(default_factory=dict)
    canary_config: dict[str, Any] = field(default_factory=dict)
    autogen_fitness_weights: dict[str, Any] = field(default_factory=dict)
    performance_db_config: dict[str, Any] = field(default_factory=dict)
    stock_pool: dict[str, Any] = field(default_factory=dict)
    fund_behavior: dict[str, Any] = field(default_factory=dict)
    data_download: dict[str, Any] = field(default_factory=dict)
    news_data_sources: dict[str, Any] = field(default_factory=dict)


class UnifiedConfigManagerV2:
    """统一配置管理器 v2.0

    特性：
    - 单例模式确保全局唯一配置实例
    - 支持多种配置源：JSON文件、环境变量、默认值
    - 强类型配置访问
    - 配置验证和错误处理
    - 向后兼容性支持
    """

    _instance: Optional["UnifiedConfigManagerV2"] = None
    _config: UnifiedConfig | None = None

    def __new__(cls) -> "UnifiedConfigManagerV2":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._config is None:
            self._load_config()

    def _load_config(self) -> None:
        """加载配置"""
        # 1. 加载环境变量
        load_dotenv()

        # 2. 获取配置目录
        config_dir = Path(__file__).parent
        main_config_path = config_dir / "config.json"

        # 3. 加载主配置文件
        config_data = self._load_json_config(main_config_path)

        # 4. 加载其他配置文件
        self._merge_additional_configs(config_data, config_dir)

        # 5. 应用环境变量覆盖
        self._apply_env_overrides(config_data)

        # 6. 创建配置对象
        self._config = self._create_config_object(config_data)

    def _load_json_config(self, config_path: Path) -> dict[str, Any]:
        """加载JSON配置文件"""
        if not config_path.exists():
            print(f"警告: 配置文件 {config_path} 不存在，使用默认配置")
            return self._get_default_config()

        try:
            with open(config_path, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            print(f"警告: 读取配置文件 {config_path} 失败: {e}，使用默认配置")
            return self._get_default_config()

    def _merge_additional_configs(self, config_data: dict[str, Any], config_dir: Path) -> None:
        """合并其他配置文件"""
        # 合并策略配置
        strategies_yml = config_dir / "strategies.yml"
        if strategies_yml.exists():
            try:
                import yaml

                with open(strategies_yml, encoding="utf-8") as f:
                    strategies_data = yaml.safe_load(f)
                if strategies_data:
                    config_data.setdefault("strategies", {})["definitions"] = strategies_data
            except Exception as e:
                print(f"警告: 读取策略配置文件失败: {e}")

        # 合并HPO配置
        hpo_config = config_dir / "hpo_config.json"
        if hpo_config.exists():
            hpo_data = self._load_json_config(hpo_config)
            if hpo_data:
                config_data["hpo"] = hpo_data

        # 合并策略目录下的配置
        strategies_dir = config_dir / "strategies"
        if strategies_dir.exists():
            strategy_configs = {}
            for config_file in strategies_dir.glob("*.json"):
                strategy_name = config_file.stem
                strategy_data = self._load_json_config(config_file)
                if strategy_data:
                    strategy_configs[strategy_name] = strategy_data
            if strategy_configs:
                config_data.setdefault("strategies", {})["configs"] = strategy_configs

    def _apply_env_overrides(self, config_data: dict[str, Any]) -> None:
        """应用环境变量覆盖"""
        env_mappings = {
            # 数据源配置
            "TUSHARE_TOKEN": "data_sources.tushare.token",
            "TUSHARE_RATE_LIMIT": "data_sources.tushare.rate_limit",
            # 数据库配置
            "MONGO_HOST": "mongodb.host",
            "MONGO_PORT": "mongodb.port",
            "MONGO_DATABASE": "mongodb.database",
            "MONGO_USERNAME": "mongodb.username",
            "MONGO_PASSWORD": "mongodb.password",
            # Redis配置
            "REDIS_HOST": "redis.host",
            "REDIS_PORT": "redis.port",
            "REDIS_DB": "redis.db",
            "REDIS_PASSWORD": "redis.password",
            # 系统配置
            "LOG_LEVEL": "system.log_level",
            "TZ": "system.timezone",
            "PYTHONUNBUFFERED": "system.python_unbuffered",
            # 训练配置
            "TRAINING_EPOCHS": "training.epochs",
            "BATCH_SIZE": "training.batch_size",
            "LEARNING_RATE": "training.learning_rate",
            # 路径配置
            "MODEL_SAVE_PATH": "model_save_path",
            "DATA_CACHE_PATH": "data_cache_path",
        }

        for env_key, config_path in env_mappings.items():
            env_value = os.getenv(env_key)
            if env_value is not None:
                self._set_nested_value(config_data, config_path, self._convert_env_value(env_value))

    def _set_nested_value(self, data: dict[str, Any], path: str, value: Any) -> None:
        """设置嵌套字典值"""
        keys = path.split(".")
        current = data
        for key in keys[:-1]:
            if key not in current:
                current[key] = {}
            current = current[key]
        current[keys[-1]] = value

    def _convert_env_value(self, value: str) -> str | int | float | bool:
        """转换环境变量值类型"""
        # 尝试转换为数字
        try:
            if "." in value:
                return float(value)
            else:
                return int(value)
        except ValueError:
            pass

        # 尝试转换为布尔值
        if value.lower() in ("true", "false"):
            return value.lower() == "true"

        # 返回字符串
        return value

    def _create_config_object(self, config_data: dict[str, Any]) -> UnifiedConfig:
        """创建配置对象"""
        # 创建各个子配置对象
        data_sources = DataSourceConfig(
            source_priority=config_data.get("data_sources", {}).get("source_priority", {}),
            tushare=config_data.get("data_sources", {}).get("tushare", {}),
            akshare=config_data.get("data_sources", {}).get("akshare", {}),
            baostock=config_data.get("data_sources", {}).get("baostock", {}),
        )

        mongodb = DatabaseConfig(
            host=config_data.get("mongodb", {}).get("host", "localhost"),
            port=config_data.get("mongodb", {}).get("port", 27017),
            database=config_data.get("mongodb", {}).get("database", "trading_system"),
            enabled=config_data.get("mongodb", {}).get("enabled", True),
            username=config_data.get("mongodb", {}).get("username"),
            password=config_data.get("mongodb", {}).get("password"),
        )

        redis = RedisConfig(
            host=config_data.get("redis", {}).get("host", "localhost"),
            port=config_data.get("redis", {}).get("port", 6379),
            db=config_data.get("redis", {}).get("db", 0),
            enabled=config_data.get("redis", {}).get("enabled", True),
            password=config_data.get("redis", {}).get("password"),
        )

        strategies = StrategyConfig(
            available=config_data.get("strategies", {}).get("available", []),
            default=config_data.get("strategies", {}).get("default", "trader_opportunistic"),
            config_dir=config_data.get("strategies", {}).get("config_dir", "config/strategies"),
        )

        system = SystemConfig(
            log_level=config_data.get("system", {}).get("log_level", "INFO"),
            timezone=config_data.get("system", {}).get("timezone", "Asia/Shanghai"),
            python_unbuffered=config_data.get("system", {}).get("python_unbuffered", 1),
            random_seed=config_data.get("system", {}).get("random_seed", 42),
        )

        training = TrainingConfig(
            epochs=config_data.get("training", {}).get("epochs", 100),
            batch_size=config_data.get("training", {}).get("batch_size", 32),
            learning_rate=config_data.get("training", {}).get("learning_rate", 0.001),
        )

        backtest = BacktestConfig(
            default_duration=config_data.get("backtest", {}).get("default_duration", "3y"),
            max_workers=config_data.get("backtest", {}).get("max_workers", 4),
            initial_capital=config_data.get("backtest", {}).get("initial_capital", 100000.0),
        )

        risk_management = RiskManagementConfig(
            base_max_drawdown=config_data.get("risk_management", {}).get("base_max_drawdown", 0.1),
            base_max_position_size=config_data.get("risk_management", {}).get(
                "base_max_position_size", 0.3
            ),
            base_daily_loss_limit=config_data.get("risk_management", {}).get(
                "base_daily_loss_limit", 0.05
            ),
        )

        return UnifiedConfig(
            data_sources=data_sources,
            mongodb=mongodb,
            redis=redis,
            strategies=strategies,
            system=system,
            training=training,
            backtest=backtest,
            risk_management=risk_management,
            model_save_path=config_data.get("model_save_path", "models"),
            data_cache_path=config_data.get("data_cache_path", "cache"),
            news_sources=config_data.get("news_sources", {}),
            technical_indicators=config_data.get("technical_indicators", {}),
            data_quality=config_data.get("data_quality", {}),
            minute_data=config_data.get("minute_data", {}),
            canary_config=config_data.get("canary_config", {}),
            autogen_fitness_weights=config_data.get("autogen_fitness_weights", {}),
            performance_db_config=config_data.get("performance_db_config", {}),
            stock_pool=config_data.get("stock_pool", {}),
            fund_behavior=config_data.get("fund_behavior", {}),
            data_download=config_data.get("data_download", {}),
            news_data_sources=config_data.get("news_data_sources", {}),
        )

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "data_sources": {
                "source_priority": {
                    "stock_basic": ["tushare", "akshare", "baostock"],
                    "stock_daily": ["tushare", "akshare", "baostock"],
                    "index_daily": ["tushare", "akshare", "baostock"],
                    "stock_minute": ["tushare", "akshare"],
                    "index_minute": ["tushare", "akshare"],
                },
                "tushare": {
                    "token": "",
                    "rate_limit": 1000,
                    "max_workers": 8,
                    "batch_size": 100,
                    "retry_times": 3,
                    "timeout": 30,
                },
                "akshare": {},
                "baostock": {},
            },
            "strategies": {
                "available": [
                    "MACD",
                    "RSI",
                    "Bollinger Bands",
                    "均线策略",
                    "trader_stable",
                    "trader_opportunistic",
                    "trader_trend",
                    "trader_explorer",
                ],
                "default": "trader_opportunistic",
            },
            "mongodb": {
                "host": "mongo",
                "port": 27017,
                "database": "trading_system",
                "enabled": True,
            },
            "redis": {"host": "redis", "port": 6379, "db": 0, "enabled": True},
            "system": {
                "log_level": "INFO",
                "timezone": "Asia/Shanghai",
                "python_unbuffered": 1,
                "random_seed": 42,
            },
            "training": {"epochs": 100, "batch_size": 32, "learning_rate": 0.001},
            "backtest": {"default_duration": "3y", "max_workers": 4, "initial_capital": 100000.0},
            "risk_management": {
                "base_max_drawdown": 0.1,
                "base_max_position_size": 0.3,
                "base_daily_loss_limit": 0.05,
            },
            "model_save_path": "models",
            "data_cache_path": "cache",
        }

    # 公共API方法
    def get_config(self) -> UnifiedConfig:
        """获取统一配置对象"""
        if self._config is None:
            self._load_config()
        return self._config

    def get_data_source_config(self) -> DataSourceConfig:
        """获取数据源配置"""
        return self.get_config().data_sources

    def get_database_config(self) -> DatabaseConfig:
        """获取数据库配置"""
        return self.get_config().mongodb

    def get_redis_config(self) -> RedisConfig:
        """获取Redis配置"""
        return self.get_config().redis

    def get_strategy_config(self) -> StrategyConfig:
        """获取策略配置"""
        return self.get_config().strategies

    def get_system_config(self) -> SystemConfig:
        """获取系统配置"""
        return self.get_config().system

    def get_training_config(self) -> TrainingConfig:
        """获取训练配置"""
        return self.get_config().training

    def get_backtest_config(self) -> BacktestConfig:
        """获取回测配置"""
        return self.get_config().backtest

    def get_risk_management_config(self) -> RiskManagementConfig:
        """获取风险管理配置"""
        return self.get_config().risk_management

    def get_value(self, key_path: str, default: Any = None) -> Any:
        """通过点分隔路径获取配置值"""
        config_dict = self._config_to_dict()
        keys = key_path.split(".")
        current = config_dict

        try:
            for key in keys:
                current = current[key]
            return current
        except (KeyError, TypeError):
            return default

    def _config_to_dict(self) -> dict[str, Any]:
        """将配置对象转换为字典"""
        if self._config is None:
            return {}

        # 这里可以实现更复杂的转换逻辑
        # 暂时返回一个基本的字典表示
        return {
            "data_sources": {
                "source_priority": self._config.data_sources.source_priority,
                "tushare": self._config.data_sources.tushare,
                "akshare": self._config.data_sources.akshare,
                "baostock": self._config.data_sources.baostock,
            },
            "mongodb": {
                "host": self._config.mongodb.host,
                "port": self._config.mongodb.port,
                "database": self._config.mongodb.database,
                "enabled": self._config.mongodb.enabled,
                "username": self._config.mongodb.username,
                "password": self._config.mongodb.password,
            },
            "redis": {
                "host": self._config.redis.host,
                "port": self._config.redis.port,
                "db": self._config.redis.db,
                "enabled": self._config.redis.enabled,
                "password": self._config.redis.password,
            },
            "strategies": {
                "available": self._config.strategies.available,
                "default": self._config.strategies.default,
                "config_dir": self._config.strategies.config_dir,
            },
            "system": {
                "log_level": self._config.system.log_level,
                "timezone": self._config.system.timezone,
                "python_unbuffered": self._config.system.python_unbuffered,
                "random_seed": self._config.system.random_seed,
            },
            "training": {
                "epochs": self._config.training.epochs,
                "batch_size": self._config.training.batch_size,
                "learning_rate": self._config.training.learning_rate,
            },
            "backtest": {
                "default_duration": self._config.backtest.default_duration,
                "max_workers": self._config.backtest.max_workers,
                "initial_capital": self._config.backtest.initial_capital,
            },
            "risk_management": {
                "base_max_drawdown": self._config.risk_management.base_max_drawdown,
                "base_max_position_size": self._config.risk_management.base_max_position_size,
                "base_daily_loss_limit": self._config.risk_management.base_daily_loss_limit,
            },
            "model_save_path": self._config.model_save_path,
            "data_cache_path": self._config.data_cache_path,
            "news_sources": self._config.news_sources,
            "technical_indicators": self._config.technical_indicators,
            "data_quality": self._config.data_quality,
            "minute_data": self._config.minute_data,
            "canary_config": self._config.canary_config,
            "autogen_fitness_weights": self._config.autogen_fitness_weights,
            "performance_db_config": self._config.performance_db_config,
            "stock_pool": self._config.stock_pool,
            "fund_behavior": self._config.fund_behavior,
            "data_download": self._config.data_download,
            "news_data_sources": getattr(self._config, "news_data_sources", {}),
        }

    def reload_config(self) -> None:
        """重新加载配置"""
        self._config = None
        self._load_config()


# 全局配置管理器实例
_unified_config_manager = UnifiedConfigManagerV2()


# 便捷访问函数
def get_unified_config() -> UnifiedConfig:
    """获取统一配置对象"""
    return _unified_config_manager.get_config()


def get_data_source_config() -> DataSourceConfig:
    """获取数据源配置"""
    return _unified_config_manager.get_data_source_config()


def get_database_config() -> DatabaseConfig:
    """获取数据库配置"""
    return _unified_config_manager.get_database_config()


def get_redis_config() -> RedisConfig:
    """获取Redis配置"""
    return _unified_config_manager.get_redis_config()


def get_strategy_config() -> StrategyConfig:
    """获取策略配置"""
    return _unified_config_manager.get_strategy_config()


def get_system_config() -> SystemConfig:
    """获取系统配置"""
    return _unified_config_manager.get_system_config()


def get_training_config() -> TrainingConfig:
    """获取训练配置"""
    return _unified_config_manager.get_training_config()


def get_backtest_config() -> BacktestConfig:
    """获取回测配置"""
    return _unified_config_manager.get_backtest_config()


def get_risk_management_config() -> RiskManagementConfig:
    """获取风险管理配置"""
    return _unified_config_manager.get_risk_management_config()


def get_config_value(key_path: str, default: Any = None) -> Any:
    """通过点分隔路径获取配置值"""
    return _unified_config_manager.get_value(key_path, default)


# 向后兼容性支持
class LegacyConfigAdapter:
    """遗留配置适配器，提供向后兼容性"""

    def __init__(self):
        self.unified_manager = _unified_config_manager

    def get_data_source_priority(self) -> dict[str, list[str]]:
        """获取数据源优先级配置"""
        return self.unified_manager.get_data_source_config().source_priority

    def get_tushare_config(self) -> dict[str, Any]:
        """获取Tushare配置"""
        return self.unified_manager.get_data_source_config().tushare

    def get_cache_config(self) -> dict[str, Any]:
        """获取缓存配置"""
        config = self.unified_manager.get_config()
        return {
            "redis": {
                "host": config.redis.host,
                "port": config.redis.port,
                "db": config.redis.db,
                "enabled": config.redis.enabled,
                "password": config.redis.password,
            },
            "data_cache_path": config.data_cache_path,
        }

    def get_mongodb_config(self) -> dict[str, Any]:
        """获取MongoDB配置"""
        db_config = self.unified_manager.get_database_config()
        return {
            "host": db_config.host,
            "port": db_config.port,
            "database": db_config.database,
            "enabled": db_config.enabled,
            "username": db_config.username,
            "password": db_config.password,
        }

    def get_strategy_list(self) -> list[str]:
        """获取可用策略列表"""
        return self.unified_manager.get_strategy_config().available

    def get_default_strategy(self) -> str:
        """获取默认策略"""
        return self.unified_manager.get_strategy_config().default

    def get_log_level(self) -> str:
        """获取日志级别"""
        return self.unified_manager.get_system_config().log_level

    def get_training_params(self) -> dict[str, Any]:
        """获取训练参数"""
        training_config = self.unified_manager.get_training_config()
        return {
            "epochs": training_config.epochs,
            "batch_size": training_config.batch_size,
            "learning_rate": training_config.learning_rate,
        }

    def get_backtest_params(self) -> dict[str, Any]:
        """获取回测参数"""
        backtest_config = self.unified_manager.get_backtest_config()
        return {
            "default_duration": backtest_config.default_duration,
            "max_workers": backtest_config.max_workers,
            "initial_capital": backtest_config.initial_capital,
        }

    def get_config(self, key_path: str = None, default: Any = None) -> Any:
        """通用配置获取方法"""
        if key_path is None:
            return self.unified_manager._config_to_dict()
        return self.unified_manager.get_value(key_path, default)

    # === ConfigManager兼容方法 ===
    def reload_config(self) -> None:
        """重新加载配置（兼容ConfigManager.reload_config）"""
        self.unified_manager.reload_config()

    def save_config(self) -> None:
        """保存配置（兼容ConfigManager.save_config）"""
        # 注意：UnifiedConfigManagerV2不支持保存，这里提供空实现保持兼容
        pass

    def validate_config(self) -> bool:
        """验证配置（兼容ConfigManager.validate_config）"""
        try:
            # 尝试获取配置来验证其有效性
            self.unified_manager.get_config()
            return True
        except Exception:
            return False

    def get_all_keys(self) -> list[str]:
        """获取所有配置键（兼容ConfigManager.get_all_keys）"""
        config_dict = self.unified_manager._config_to_dict()
        return self._flatten_keys(config_dict)

    def _flatten_keys(self, d: dict, parent_key: str = "", sep: str = ".") -> list[str]:
        """递归展开嵌套字典的键"""
        keys = []
        for k, v in d.items():
            new_key = f"{parent_key}{sep}{k}" if parent_key else k
            if isinstance(v, dict):
                keys.extend(self._flatten_keys(v, new_key, sep))
            else:
                keys.append(new_key)
        return keys

    def has_config(self, key: str) -> bool:
        """检查配置键是否存在（兼容ConfigManager.has_config）"""
        try:
            self.unified_manager.get_value(key)
            return True
        except (KeyError, AttributeError):
            return False

    def update_config(self, config_dict: dict[str, Any]) -> None:
        """更新配置（兼容ConfigManager.update_config）"""
        # 注意：UnifiedConfigManagerV2不支持运行时更新，这里提供空实现保持兼容
        pass

    def get_config_section(self, section: str) -> dict[str, Any]:
        """获取配置段（兼容ConfigManager.get_config_section）"""
        return self.get_config(section, {})

    def stop(self) -> None:
        """停止配置管理器（兼容ConfigManager.stop）"""
        # 提供空实现保持兼容
        pass


# 全局遗留适配器实例
legacy_adapter = LegacyConfigAdapter()


# 向后兼容的便捷函数
def get_data_source_priority() -> dict[str, list[str]]:
    """获取数据源优先级配置（向后兼容）"""
    return legacy_adapter.get_data_source_priority()


def get_tushare_config() -> dict[str, Any]:
    """获取Tushare配置（向后兼容）"""
    return legacy_adapter.get_tushare_config()


def get_cache_config() -> dict[str, Any]:
    """获取缓存配置（向后兼容）"""
    return legacy_adapter.get_cache_config()


def get_mongodb_config() -> dict[str, Any]:
    """获取MongoDB配置（向后兼容）"""
    return legacy_adapter.get_mongodb_config()


def get_config(key_path: str = None, default: Any = None) -> Any:
    """获取配置（向后兼容）"""
    if key_path is None:
        return _unified_config_manager._config_to_dict()
    return legacy_adapter.get_config(key_path, default)
