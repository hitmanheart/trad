"""统一配置系统 v2.0

重新设计的统一配置管理器，整合所有分散的配置文件和配置逻辑：
- 单一配置入口点
- 强类型配置访问
- 环境变量覆盖支持
- 配置验证和默认值
- 向后兼容性保证
"""

import copy
import json
import os
import tempfile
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
    """训练配置 - 支持统一参数结构"""

    # 基础训练参数
    epochs: int = 100
    batch_size: int = 32
    learning_rate: float = 0.001

    # 评估参数
    evaluation_episodes: int = 100
    validation_split: float = 0.2

    # 算法配置
    algorithm: str = "ppo"

    # 算法特定参数
    algorithm_specific: dict[str, Any] = field(
        default_factory=lambda: {
            "ppo": {
                "rl_params": {
                    "n_steps": 2048,
                    "gamma": 0.99,
                    "gae_lambda": 0.95,
                    "clip_range": 0.2,
                    "ent_coef": 0.01,
                    "vf_coef": 0.5,
                    "max_grad_norm": 0.5,
                },
            },
            "supervised": {
                "sl_params": {
                    "optimizer": "adam",
                    "loss_function": "mse",
                    "weight_decay": 0.0001,
                    "scheduler": "cosine",
                },
            },
            "sac": {
                "rl_params": {
                    "buffer_size": 1000000,
                    "tau": 0.005,
                    "gamma": 0.99,
                    "target_update_interval": 1,
                    "gradient_steps": 1,
                },
            },
        }
    )

    # 参数转换配置
    parameter_conversion: dict[str, Any] = field(
        default_factory=lambda: {
            "enabled": True,
            "validation": True,
            "auto_mapping": True,
            "strict_mode": False,
        }
    )

    # 训练环境配置
    environment: dict[str, Any] = field(
        default_factory=lambda: {
            "parallel_envs": 1,
            "seed": 42,
            "deterministic": False,
            "device": "auto",
        }
    )


@dataclass
class BacktestConfig:
    """回测配置"""

    default_duration: str = "3y"
    max_workers: int = 4
    initial_capital: float = 100000.0
    # 成本口径（长期 SSOT）：
    # - 佣金率由用户明确提供：万分之 1.2 = 0.00012
    # - 滑点保留历史默认值（2bp = 0.0002），如需调整可在 config/config.json 覆盖
    commission: float = 0.00012
    slippage: float = 0.0002


@dataclass
class RiskManagementConfig:
    """风险管理配置"""

    # 说明（长期口径，避免“名不副实”与隐含默认值漂移）：
    # - max_peak_drawdown: peak-to-current 最大回撤阈值（跨窗口/跨 episode 口径）
    # - max_daily_drawdown: 日内最大回撤阈值（需要 day_start_portfolio_value）
    # - max_daily_loss: 日内亏损阈值（权益口径，含浮盈浮亏）
    # - max_position_size: 单票最大目标仓位权重（0~1）
    max_peak_drawdown: float = 0.1
    max_daily_drawdown: float = 0.05
    max_daily_loss: float = 0.05
    # 集中风格基线（少票高权重）：0.4
    # - 注意：该值是 SSOT 的“默认基线”，不代表任何时刻都应该放满；
    # - 运行时应由 MarketEnv/offline-eval 的 cap_factor（仅影响 exposure）做收缩/扩张；
    # - drawdown 护栏不应随意缩放，避免在最需要刹车时失效。
    max_position_size: float = 0.4
    max_consecutive_losses: int = 3


@dataclass
class MoEConfig:
    """MoE选股器配置"""

    use_moe_v2: bool = False  # MoE v2开关
    moe_rollout_percentage: int = 0  # 灰度比例
    gating_network_params: dict = field(
        default_factory=lambda: {
            "hidden_layers": [64, 32],
            "dropout_rate": 0.2,
            "learning_rate": 0.001,
            "activation": "relu",
        }
    )  # 门控网络参数
    expert_weights: dict = field(
        default_factory=lambda: {
            "stable": 0.33,
            "trend": 0.33,
            "opportunistic": 0.34,
        }
    )  # 专家模型权重
    feature_cache_enabled: bool = True  # 特征缓存开关
    model_update_interval: int = 24  # 模型更新间隔（小时）
    trace_audit_enabled: bool = True  # 审计追踪开关


@dataclass
class EnhancedMoEConfig(MoEConfig):
    """增强版MoE配置"""

    # 角色特定配置 - 使用字典存储，避免循环导入
    role_configs: dict[str, dict[str, Any]] = field(default_factory=dict)

    # 配置热更新开关
    enable_config_hot_reload: bool = True
    config_update_interval: int = 300  # 5分钟检查一次

    # 特征重要性配置
    feature_importance_update_frequency: str = "daily"  # daily, hourly, realtime
    feature_importance_smoothing_factor: float = 0.1  # 平滑因子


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
    # Long-term SSOT: MoE config (including role_configs) lives in main
    # `config.json` under key `moe`. Use EnhancedMoEConfig as the typed surface.
    moe: EnhancedMoEConfig = field(default_factory=EnhancedMoEConfig)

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
    visualization: dict[str, Any] = field(default_factory=dict)
    evolution_enhancement: dict[str, Any] = field(default_factory=dict)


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
    _config_data: dict[str, Any] | None = None
    _main_config_data: dict[str, Any] | None = None
    _main_config_path: Path | None = None

    def __new__(cls) -> "UnifiedConfigManagerV2":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._config is None:
            self._load_config()

    @staticmethod
    def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
        """以原子方式写入 JSON（避免部分写入导致文件损坏）。"""
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                delete=False,
                dir=str(path.parent),
                prefix=f".{path.name}.tmp.",
            ) as tmp:
                tmp_path = tmp.name
                json.dump(data, tmp, indent=2, ensure_ascii=False)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp_path, path)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    def _load_config(self) -> None:
        """加载配置"""
        # 1. 加载环境变量
        load_dotenv()

        # 2. 获取配置目录
        env_config_dir = os.getenv("TRAD_CONFIG_DIR", "").strip()
        config_dir = Path(env_config_dir) if env_config_dir else Path(__file__).parent
        main_config_path = config_dir / "config.json"

        # 3. 加载主配置文件
        main_config_data = self._load_json_config(main_config_path)
        effective_config_data = copy.deepcopy(main_config_data)

        # 4. 加载其他配置文件
        self._merge_additional_configs(effective_config_data, config_dir)

        # 5. 应用环境变量覆盖
        self._apply_env_overrides(effective_config_data)

        # 6. 创建配置对象
        self._main_config_path = main_config_path
        self._main_config_data = main_config_data
        self._config_data = effective_config_data
        self._config = self._create_config_object(effective_config_data)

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

        # 合并系统可视化配置
        system_viz_config = config_dir / "system" / "visualization_config.yaml"
        if system_viz_config.exists():
            try:
                import yaml

                with open(system_viz_config, encoding="utf-8") as f:
                    viz_data = yaml.safe_load(f)
                if viz_data:
                    config_data["visualization"] = viz_data
            except Exception as e:
                print(f"警告: 读取可视化配置文件失败: {e}")

        # 合并进化增强配置
        evolution_enhancement_config = config_dir / "system" / "evolution_enhancement_config.yaml"
        if evolution_enhancement_config.exists():
            try:
                import yaml

                with open(evolution_enhancement_config, encoding="utf-8") as f:
                    evolution_data = yaml.safe_load(f)
                if evolution_data:
                    config_data["evolution_enhancement"] = evolution_data["evolution_enhancement"]
            except Exception as e:
                print(f"警告: 读取进化增强配置文件失败: {e}")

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

        # NOTE (legacy cleanup): `config/strategies/moe_config.json` has been removed.
        # MoE detailed config SSOT is now `config/config.json` -> key `moe_detailed`.

    def _apply_env_overrides(self, config_data: dict[str, Any]) -> None:
        """应用环境变量覆盖"""
        env_mappings = {
            # 数据源配置
            "TUSHARE_TOKEN": "data_sources.tushare.token",
            "TUSHARE_RATE_LIMIT": "data_sources.tushare.rate_limit",
            # 数据库配置
            # 兼容：TRAD_* 为本项目约定环境变量；MONGO_*/REDIS_* 为历史键
            "TRAD_DB_HOST": "mongodb.host",
            "MONGO_HOST": "mongodb.host",
            "MONGO_PORT": "mongodb.port",
            "MONGO_DATABASE": "mongodb.database",
            "MONGO_USERNAME": "mongodb.username",
            "MONGO_PASSWORD": "mongodb.password",
            # Redis配置
            "TRAD_REDIS_HOST": "redis.host",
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
                if (
                    env_key
                    in {
                        "TRAD_DB_HOST",
                        "MONGO_HOST",
                        "MONGO_DATABASE",
                        "TRAD_REDIS_HOST",
                        "REDIS_HOST",
                    }
                    and env_value.strip() == ""
                ):
                    raise ValueError(f"{env_key} must not be empty")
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
            commission=config_data.get("backtest", {}).get("commission", 0.00012),
            slippage=config_data.get("backtest", {}).get("slippage", 0.0002),
        )

        # Risk management SSOT:
        # - Use canonical keys only (max_*). Any legacy alias fields should be removed
        #   from config.json rather than carried forward as compatibility debt.
        rm_raw = config_data.get("risk_management", {})
        if not isinstance(rm_raw, dict):
            rm_raw = {}
        risk_management = RiskManagementConfig(
            max_peak_drawdown=float(rm_raw.get("max_peak_drawdown", 0.1)),
            max_daily_drawdown=float(rm_raw.get("max_daily_drawdown", 0.05)),
            max_daily_loss=float(rm_raw.get("max_daily_loss", 0.05)),
            max_position_size=float(rm_raw.get("max_position_size", 0.3)),
            max_consecutive_losses=int(rm_raw.get("max_consecutive_losses", 3)),
        )

        # MoE config SSOT: main config.json -> key "moe"
        moe_raw = config_data.get("moe", {})
        if not isinstance(moe_raw, dict):
            moe_raw = {}
        moe_defaults = EnhancedMoEConfig()
        role_cfgs = moe_raw.get("role_configs", {})
        if not isinstance(role_cfgs, dict):
            role_cfgs = {}
        gating_params = moe_raw.get("gating_network_params", moe_defaults.gating_network_params)
        if not isinstance(gating_params, dict):
            gating_params = moe_defaults.gating_network_params
        expert_weights = moe_raw.get("expert_weights", moe_defaults.expert_weights)
        if not isinstance(expert_weights, dict):
            expert_weights = moe_defaults.expert_weights

        moe = EnhancedMoEConfig(
            use_moe_v2=bool(moe_raw.get("use_moe_v2", moe_defaults.use_moe_v2)),
            moe_rollout_percentage=int(moe_raw.get("moe_rollout_percentage", moe_defaults.moe_rollout_percentage)),
            gating_network_params=copy.deepcopy(gating_params),
            expert_weights=copy.deepcopy(expert_weights),
            feature_cache_enabled=bool(moe_raw.get("feature_cache_enabled", moe_defaults.feature_cache_enabled)),
            model_update_interval=int(moe_raw.get("model_update_interval", moe_defaults.model_update_interval)),
            trace_audit_enabled=bool(moe_raw.get("trace_audit_enabled", moe_defaults.trace_audit_enabled)),
            role_configs=copy.deepcopy(role_cfgs),
            enable_config_hot_reload=bool(
                moe_raw.get("enable_config_hot_reload", moe_defaults.enable_config_hot_reload)
            ),
            config_update_interval=int(moe_raw.get("config_update_interval", moe_defaults.config_update_interval)),
            feature_importance_update_frequency=str(
                moe_raw.get(
                    "feature_importance_update_frequency",
                    moe_defaults.feature_importance_update_frequency,
                )
            ),
            feature_importance_smoothing_factor=float(
                moe_raw.get(
                    "feature_importance_smoothing_factor",
                    moe_defaults.feature_importance_smoothing_factor,
                )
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
            moe=moe,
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
            visualization=config_data.get("visualization", {}),
            evolution_enhancement=config_data.get("evolution_enhancement", {}),
        )

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "data_sources": {
                "source_priority": {
                    "stock_basic": ["tushare", "akshare", "baostock"],
                    "stock": ["tushare", "akshare", "baostock"],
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
            "training": {
                "epochs": 100,
                "batch_size": 32,
                "learning_rate": 0.001,
                "evaluation_episodes": 100,
                "validation_split": 0.2,
                "algorithm": "ppo",
                "algorithm_specific": {
                    "ppo": {
                        "rl_params": {
                            "n_steps": 2048,
                            "gamma": 0.99,
                            "gae_lambda": 0.95,
                            "clip_range": 0.2,
                            "ent_coef": 0.01,
                            "vf_coef": 0.5,
                            "max_grad_norm": 0.5,
                        },
                    },
                    "supervised": {
                        "sl_params": {
                            "optimizer": "adam",
                            "loss_function": "mse",
                            "weight_decay": 0.0001,
                            "scheduler": "cosine",
                        },
                    },
                    "sac": {
                        "rl_params": {
                            "buffer_size": 1000000,
                            "tau": 0.005,
                            "gamma": 0.99,
                            "target_update_interval": 1,
                            "gradient_steps": 1,
                        },
                    },
                },
                "parameter_conversion": {
                    "enabled": True,
                    "validation": True,
                    "auto_mapping": True,
                    "strict_mode": False,
                },
                "environment": {
                    "parallel_envs": 1,
                    "seed": 42,
                    "deterministic": False,
                    "device": "auto",
                },
            },
            "backtest": {
                "default_duration": "3y",
                "max_workers": 4,
                "initial_capital": 100000.0,
                "commission": 0.00012,
                "slippage": 0.0002,
            },
            "risk_management": {
                "max_peak_drawdown": 0.1,
                "max_daily_drawdown": 0.05,
                "max_daily_loss": 0.05,
                "max_position_size": 0.3,
                "max_consecutive_losses": 3,
            },
            "moe": {
                "use_moe_v2": False,
                "moe_rollout_percentage": 0,
                "gating_network_params": {
                    "hidden_layers": [64, 32],
                    "dropout_rate": 0.2,
                    "learning_rate": 0.001,
                    "activation": "relu",
                },
                "expert_weights": {
                    "stable": 0.33,
                    "trend": 0.33,
                    "opportunistic": 0.34,
                },
                "role_configs": {},
                "feature_cache_enabled": True,
                "model_update_interval": 24,
                "trace_audit_enabled": True,
            },
            "fund_behavior": {"large_order_threshold": 0.005},
            "stock_pool_config_path": "config/stock_pool_config.json",
            "model_save_path": "models",
            "data_cache_path": "cache",
        }

    # 公共API方法
    def get_config(self) -> UnifiedConfig:
        """获取统一配置对象"""
        if self._config is None:
            self._load_config()
        assert self._config is not None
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
        assert self._config is not None
        return self._config.risk_management

    def get_moe_config(self) -> MoEConfig:
        """获取MoE配置"""
        assert self._config is not None
        return self._config.moe

    def get_moe_detailed_config(self) -> dict[str, Any]:
        """获取详细MoE配置"""
        return (self._config_data or {}).get("moe_detailed", {})

    def get_evolution_enhancement_config(self, section: str | None = None) -> dict[str, Any]:
        """获取进化增强配置"""
        base_config = self.get_value("evolution_enhancement", {})
        if section:
            return base_config.get(section, {})
        return base_config

    def validate_evolution_enhancement_config(self) -> bool:
        """验证进化增强配置"""
        config = self.get_evolution_enhancement_config()

        # 基本结构验证
        required_sections = ["visualization", "zoned_evolution", "parameter_optimization"]
        for section in required_sections:
            if section not in config:
                print(f"警告: 进化增强配置缺少必需的节: {section}")
                return False

        # 可视化配置验证
        viz_config = config.get("visualization", {})
        if not isinstance(viz_config.get("enabled"), bool):
            print("警告: 可视化配置的enabled字段必须是布尔值")
            return False

        # 分区进化配置验证
        zoned_config = config.get("zoned_evolution", {})
        if not isinstance(zoned_config.get("enabled"), bool):
            print("警告: 分区进化配置的enabled字段必须是布尔值")
            return False

        # 参数优化配置验证
        param_config = config.get("parameter_optimization", {})
        if not isinstance(param_config.get("enabled"), bool):
            print("警告: 参数优化配置的enabled字段必须是布尔值")
            return False

        return True

    def get_value(self, key_path: str, default: Any = None) -> Any:
        """通过点分隔路径获取配置值"""
        if self._config_data is None:
            self._load_config()
        assert self._config_data is not None
        config_dict = self._config_data
        keys = key_path.split(".")
        current = config_dict

        try:
            for key in keys:
                if not isinstance(current, dict):
                    return default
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
                "evaluation_episodes": self._config.training.evaluation_episodes,
                "validation_split": self._config.training.validation_split,
                "algorithm": self._config.training.algorithm,
                "algorithm_specific": self._config.training.algorithm_specific,
                "parameter_conversion": self._config.training.parameter_conversion,
                "environment": self._config.training.environment,
            },
            "moe": {
                "use_moe_v2": self._config.moe.use_moe_v2,
                "moe_rollout_percentage": self._config.moe.moe_rollout_percentage,
                "role_configs": self._config.moe.role_configs,
                "gating_network_params": self._config.moe.gating_network_params,
                "expert_weights": self._config.moe.expert_weights,
                "feature_cache_enabled": self._config.moe.feature_cache_enabled,
                "trace_audit_enabled": self._config.moe.trace_audit_enabled,
            },
            "moe_detailed": (self._config_data or {}).get("moe_detailed", {}),
            "_consolidation_info": (self._config_data or {}).get("_consolidation_info", {}),
            "backtest": {
                "default_duration": self._config.backtest.default_duration,
                "max_workers": self._config.backtest.max_workers,
                "initial_capital": self._config.backtest.initial_capital,
                "commission": self._config.backtest.commission,
                "slippage": self._config.backtest.slippage,
            },
            "risk_management": {
                "max_peak_drawdown": self._config.risk_management.max_peak_drawdown,
                "max_daily_drawdown": self._config.risk_management.max_daily_drawdown,
                "max_daily_loss": self._config.risk_management.max_daily_loss,
                "max_position_size": self._config.risk_management.max_position_size,
                "max_consecutive_losses": self._config.risk_management.max_consecutive_losses,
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
            "visualization": getattr(self._config, "visualization", {}),
            "evolution_enhancement": getattr(self._config, "evolution_enhancement", {}),
        }

    def reload_config(self) -> None:
        """重新加载配置"""
        self._config = None
        self._config_data = None
        self._main_config_data = None
        self._main_config_path = None
        self._load_config()

    @staticmethod
    def _set_path_value(target: dict[str, Any], key_path: str, value: Any) -> None:
        keys = key_path.split(".")
        current: dict[str, Any] = target
        for key in keys[:-1]:
            child = current.get(key)
            if not isinstance(child, dict):
                child = {}
                current[key] = child
            current = child
        current[keys[-1]] = value

    def set_value(self, key_path: str, value: Any) -> None:
        """Set a value on the effective config (in-memory only, no persistence)."""
        if self._config_data is None or self._config is None:
            self._load_config()
        assert self._config_data is not None
        self._set_path_value(self._config_data, key_path, value)
        self._config = self._create_config_object(self._config_data)

    def save_main_config(self) -> None:
        """Persist the main config.json only (avoid writing merged overlays)."""
        if self._main_config_data is None or self._main_config_path is None:
            self._load_config()
        assert self._main_config_data is not None
        assert self._main_config_path is not None
        self._write_json_atomic(self._main_config_path, self._main_config_data)

    @staticmethod
    def _validate_weights(weights: dict[str, Any], *, tolerance: float = 0.01) -> bool:
        total = 0.0
        for v in weights.values():
            if not isinstance(v, (int, float)):
                return False
            if v < 0:
                return False
            total += float(v)
        return abs(total - 1.0) <= tolerance

    def update_moe_role_config(
        self,
        role_type: str,
        config_updates: dict[str, Any],
        *,
        persist: bool = True,
    ) -> bool:
        """Update MoE role config.

        SSOT (when persist=True): config/config.json -> moe.role_configs
        """
        allowed_roles = {"stable", "trend", "opportunistic"}
        if role_type not in allowed_roles:
            return False

        if self._config_data is None or self._main_config_data is None:
            self._load_config()
        assert self._config_data is not None
        assert self._main_config_data is not None

        moe_effective = self._config_data.setdefault("moe", {})
        moe_main = self._main_config_data.setdefault("moe", {})
        if not isinstance(moe_effective, dict) or not isinstance(moe_main, dict):
            return False

        role_configs_effective = moe_effective.setdefault("role_configs", {})
        role_configs_main = moe_main.setdefault("role_configs", {})
        if not isinstance(role_configs_effective, dict) or not isinstance(role_configs_main, dict):
            return False

        default_role_config: dict[str, Any] = {
            "role_type": role_type,
            "risk_tolerance": 0.5,
            "holding_period_preference": "30",
            "feature_importance_weights": {},
            "evaluation_metrics_weights": {},
            "model_complexity_preference": "medium",
        }

        role_cfg = role_configs_effective.get(role_type)
        if not isinstance(role_cfg, dict):
            role_cfg = copy.deepcopy(default_role_config)
            role_configs_effective[role_type] = role_cfg

        for key, value in config_updates.items():
            if key not in default_role_config and key != "role_type":
                continue
            if key == "holding_period_preference":
                role_cfg[key] = str(value)
            elif key == "role_type":
                role_cfg[key] = role_type
            else:
                role_cfg[key] = value

        if role_cfg.get("role_type") != role_type:
            role_cfg["role_type"] = role_type

        risk = role_cfg.get("risk_tolerance")
        if not isinstance(risk, (int, float)) or not (0.0 <= float(risk) <= 1.0):
            return False

        fiw = role_cfg.get("feature_importance_weights")
        if isinstance(fiw, dict) and fiw and not self._validate_weights(fiw):
            return False

        emw = role_cfg.get("evaluation_metrics_weights")
        if isinstance(emw, dict) and emw and not self._validate_weights(emw):
            return False

        role_configs_main[role_type] = copy.deepcopy(role_cfg)

        self._config = self._create_config_object(self._config_data)
        if persist:
            try:
                self.save_main_config()
            except Exception:
                return False
        return True


# 全局配置管理器实例
_unified_config_manager = UnifiedConfigManagerV2()


class UnifiedConfigFacade:
    """A config-manager-like facade for migration.

    Many call sites expect a `get_config(key, default)` style API. The SSOT remains
    `UnifiedConfigManagerV2`, this facade only normalizes the surface.
    """

    def __init__(self, manager: UnifiedConfigManagerV2 | None = None) -> None:
        self._manager = manager or _unified_config_manager

    def get_config(self, key: str | None = None, default: Any = None) -> Any:
        if key is None:
            if self._manager._config_data is None:
                self._manager._load_config()
            assert self._manager._config_data is not None
            return copy.deepcopy(self._manager._config_data)
        return self._manager.get_value(key, default)

    def set_config(self, key: str, value: Any) -> None:
        self._manager.set_value(key, value)

    def save_config(self) -> None:
        self._manager.save_main_config()

    def reload_config(self) -> None:
        self._manager.reload_config()

    def has_config(self, key: str) -> bool:
        sentinel = object()
        return self._manager.get_value(key, sentinel) is not sentinel

    def delete_config(self, key: str) -> bool:
        if self._manager._config_data is None:
            self._manager._load_config()
        assert self._manager._config_data is not None
        keys = key.split(".")
        current: Any = self._manager._config_data
        for part in keys[:-1]:
            if not isinstance(current, dict) or part not in current:
                return False
            current = current[part]
        if not isinstance(current, dict) or keys[-1] not in current:
            return False
        del current[keys[-1]]
        self._manager._config = self._manager._create_config_object(self._manager._config_data)
        return True

    def get_all_configs(self) -> dict[str, Any]:
        return self.get_config()

    def validate_config(self, config: dict[str, Any] | None = None) -> bool:
        _ = config
        return True

    # Compat aliases
    def get(self, key: str, default: Any = None) -> Any:
        return self.get_config(key, default)

    def set(self, key: str, value: Any) -> None:
        self.set_config(key, value)

    def save(self) -> None:
        self.save_config()

    def reload(self) -> None:
        self.reload_config()

    def update_moe_role_config(
        self,
        role_type: str,
        config_updates: dict[str, Any],
        *,
        persist: bool = True,
    ) -> bool:
        return self._manager.update_moe_role_config(role_type, config_updates, persist=persist)

    def get_moe_config(self) -> dict[str, Any]:
        moe = self.get_config("moe", {})
        return moe if isinstance(moe, dict) else {}

    def get_moe_detailed_config(self) -> dict[str, Any]:
        detailed = self.get_config("moe_detailed", {})
        return detailed if isinstance(detailed, dict) else {}


# Preferred injection target (string-key DI: "IConfigManager")
config_manager = UnifiedConfigFacade()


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


def get_moe_config() -> MoEConfig:
    """获取MoE配置"""
    return _unified_config_manager.get_moe_config()


def get_moe_detailed_config() -> dict[str, Any]:
    """获取详细MoE配置"""
    return _unified_config_manager.get_moe_detailed_config()


def get_evolution_enhancement_config(section: str | None = None) -> dict[str, Any]:
    """获取进化增强配置"""
    return _unified_config_manager.get_evolution_enhancement_config(section)


def get_config_value(key_path: str, default: Any = None) -> Any:
    """通过点分隔路径获取配置值"""
    return _unified_config_manager.get_value(key_path, default)


# Direct backward-compatible convenience functions (without adapter layer)
def get_data_source_priority() -> dict[str, list[str]]:
    """获取数据源优先级配置"""
    return _unified_config_manager.get_data_source_config().source_priority


def get_tushare_config() -> dict[str, Any]:
    """获取Tushare配置"""
    return _unified_config_manager.get_data_source_config().tushare


def get_cache_config() -> dict[str, Any]:
    """获取缓存配置"""
    config = _unified_config_manager.get_config()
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


def get_mongodb_config() -> dict[str, Any]:
    """获取MongoDB配置"""
    db_config = _unified_config_manager.get_database_config()
    return {
        "host": db_config.host,
        "port": db_config.port,
        "database": db_config.database,
        "enabled": db_config.enabled,
        "username": db_config.username,
        "password": db_config.password,
    }


def get_config(key_path: str | None = None, default: Any = None) -> Any:
    """获取配置"""
    if key_path is None:
        return _unified_config_manager._config_to_dict()
    return _unified_config_manager.get_value(key_path, default)


def reload_config() -> None:
    """重新加载配置"""
    _unified_config_manager.reload_config()


# NOTE: LegacyConfigAdapter / legacy_adapter removed (Batch-45): only test-only
# compatibility surface remained, and it created a second config entry point.
