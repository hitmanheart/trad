import json
import os
from typing import Any

from dotenv import load_dotenv


def load_env() -> dict[str, Any]:
    """Loads .env file and returns environment variables as a dict."""
    load_dotenv()
    return os.environ


class EnvLoader:
    """环境变量与配置文件加载器
    - 从 .env 读取环境变量
    - 从 config/config.json 读取用户配置（可选）
    - 结合安全默认值，最终生成统一配置 dict
    - 提供环境变量覆盖能力（优先级：env > config.json > 默认值）
    """

    def __init__(self) -> None:
        # 加载 .env（若不存在不会报错）
        load_dotenv()
        # 配置文件路径：和本文件同目录的 config.json
        self.config_file_path = os.path.join(os.path.dirname(__file__), "config.json")
        # 1) 默认配置
        base = self._get_default_config()
        # 2) 文件配置（如有）
        file_cfg = self._load_config_file()
        # 3) 合并（文件配置覆盖默认值）
        merged = self._deep_merge(base, file_cfg)
        # 4) 应用环境变量（环境变量覆盖已合并结果）
        self.config = self._apply_env_overrides(merged)

    # ------------------------------ 基础加载 ------------------------------
    def _load_config_file(self) -> dict[str, Any]:
        """加载 config.json（若缺失或格式错误则返回空字典）"""
        if not os.path.exists(self.config_file_path):
            return {}
        try:
            with open(self.config_file_path, encoding="utf-8") as f:
                return json.load(f) or {}
        except (json.JSONDecodeError, OSError) as e:
            # 出错时走安全兜底，不抛异常以保证系统可运行
            print(f"警告: 读取配置文件失败: {e}，将使用默认配置与环境变量覆盖")
            return {}

    def _get_default_config(self) -> dict[str, Any]:
        """默认配置，尽量覆盖系统运行所需关键项"""
        return {
            "data_sources": {"preferred": "tushare", "tushare": {"api_key": ""}},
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
                "default": "opportunistic_trader",
            },
            "model_save_path": "models",
            "data_cache_path": "cache",
            "redis": {"host": "localhost", "port": 6379},
            "mongodb": {"host": "localhost", "port": 27017, "database": "trading_system"},
            "log_level": "INFO",
            "training": {"epochs": 100, "batch_size": 32, "learning_rate": 0.001},
            "backtest": {"default_duration": "3y", "max_workers": 4},
            "stock_pool_config_path": "config/stock_pool_config.json",
            "risk_management": {
                "base_max_drawdown": 0.1,
                "base_max_position_size": 0.3,
                "base_daily_loss_limit": 0.05,
            },
            "fund_behavior": {"large_order_threshold": 0.005},
            "system": {"python_unbuffered": 1, "timezone": "Asia/Shanghai"},
        }

    # ------------------------------ 环境覆盖 ------------------------------
    def _apply_env_overrides(self, cfg: dict[str, Any]) -> dict[str, Any]:
        """应用环境变量覆盖项"""
        # 深拷贝以避免外部引用被修改
        result = json.loads(json.dumps(cfg))

        def set_if_env(path: str, env_key: str, cast=None):
            """若环境变量存在则覆盖，path 以点号分割，例如 'redis.port'"""
            val = os.getenv(env_key)
            if val is None:
                return
            if cast is not None:
                try:
                    val = cast(val)
                except Exception:
                    # 转换失败则忽略该覆盖，避免因环境错误导致崩溃
                    return
            self._set_by_path(result, path, val)

        # 系统配置
        set_if_env("system.python_unbuffered", "PYTHONUNBUFFERED", int)
        set_if_env("system.timezone", "TZ")
        set_if_env("log_level", "LOG_LEVEL")

        # Redis / MongoDB
        set_if_env("redis.host", "REDIS_HOST")
        set_if_env("redis.port", "REDIS_PORT", int)
        set_if_env("mongodb.host", "MONGO_HOST")
        set_if_env("mongodb.port", "MONGO_PORT", int)
        set_if_env("mongodb.database", "MONGO_DATABASE")

        # 数据源/API
        set_if_env("data_sources.tushare.api_key", "TUSHARE_TOKEN")

        # 路径类
        set_if_env("model_save_path", "MODEL_SAVE_PATH")
        set_if_env("stock_pool_config_path", "STOCK_POOL_CONFIG_PATH")

        # 训练
        set_if_env("training.epochs", "TRAINING_EPOCHS", int)
        set_if_env("training.batch_size", "BATCH_SIZE", int)
        set_if_env("training.learning_rate", "LEARNING_RATE", float)

        # 策略
        set_if_env("strategies.default", "DEFAULT_STRATEGY")

        # 资金行为
        set_if_env("fund_behavior.large_order_threshold", "LARGE_ORDER_THRESHOLD", float)

        return result

    # ------------------------------ 工具方法 ------------------------------
    @staticmethod
    def _set_by_path(d: dict[str, Any], path: str, value: Any) -> None:
        """根据点路径设置 dict 值，例如 path=a.b.c"""
        keys = path.split(".")
        cur = d
        for k in keys[:-1]:
            if k not in cur or not isinstance(cur[k], dict):
                cur[k] = {}
            cur = cur[k]
        cur[keys[-1]] = value

    @staticmethod
    def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
        """浅递归合并：override 优先，非 dict 直接覆盖"""
        if not override:
            return dict(base)
        result = dict(base)
        for k, v in override.items():
            if isinstance(v, dict) and isinstance(result.get(k), dict):
                result[k] = EnvLoader._deep_merge(result[k], v)
            else:
                result[k] = v
        return result

    # ------------------------------ API ------------------------------
    def get_config(self) -> dict[str, Any]:
        """获取最终配置（字典）"""
        return self.config


# 创建全局配置实例，供 "from config.env_loader import config" 使用
_env_loader = EnvLoader()
config: dict[str, Any] = _env_loader.get_config()
