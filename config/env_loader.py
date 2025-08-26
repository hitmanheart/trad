import json
import os

from dotenv import load_dotenv


class EnvLoader:
    """环境变量与配置文件加载器"""

    def __init__(self):
        # 加载.env文件
        load_dotenv()

        # 加载配置文件
        self.config_file_path = os.path.join(os.path.dirname(__file__), "config.json")
        self.config = self._load_config_file()

        # 应用环境变量覆盖
        self._apply_env_overrides()

    def _load_config_file(self):
        """加载配置文件"""
        try:
            with open(self.config_file_path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            print(f"警告: 配置文件 {self.config_file_path} 不存在，使用默认配置")
            return self._get_default_config()
        except json.JSONDecodeError as e:
            print(f"警告: 配置文件 {self.config_file_path} 格式错误: {e}，使用默认配置")
            return self._get_default_config()

    def _get_default_config(self):
        """获取默认配置"""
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
            "risk_management": {"base_max_drawdown": 0.1, "base_max_position_size": 0.3, "base_daily_loss_limit": 0.05},
            "fund_behavior": {"large_order_threshold": 0.005},
            "system": {"python_unbuffered": 1, "timezone": "Asia/Shanghai"},
        }

    def _apply_env_overrides(self):
        """应用环境变量覆盖配置文件的值"""
        # 系统配置
        if os.getenv("PYTHONUNBUFFERED"):
            self.config["system"]["python_unbuffered"] = int(os.getenv("PYTHONUNBUFFERED"))
        if os.getenv("TZ"):
            self.config["system"]["timezone"] = os.getenv("TZ")
        if os.getenv("LOG_LEVEL"):
            self.config["log_level"] = os.getenv("LOG_LEVEL")

        # 数据库配置
        if os.getenv("REDIS_HOST"):
            self.config["redis"]["host"] = os.getenv("REDIS_HOST")
        if os.getenv("REDIS_PORT"):
            self.config["redis"]["port"] = int(os.getenv("REDIS_PORT"))
        if os.getenv("MONGO_HOST"):
            self.config["mongodb"]["host"] = os.getenv("MONGO_HOST")
        if os.getenv("MONGO_PORT"):
            self.config["mongodb"]["port"] = int(os.getenv("MONGO_PORT"))
        if os.getenv("MONGO_DATABASE"):
            self.config["mongodb"]["database"] = os.getenv("MONGO_DATABASE")

        # API密钥
        if os.getenv("TUSHARE_TOKEN"):
            self.config["data_sources"]["tushare"]["api_key"] = os.getenv("TUSHARE_TOKEN")

        # 应用配置
        if os.getenv("MODEL_SAVE_PATH"):
            self.config["model_save_path"] = os.getenv("MODEL_SAVE_PATH")
        if os.getenv("STOCK_POOL_CONFIG_PATH"):
            self.config["stock_pool_config_path"] = os.getenv("STOCK_POOL_CONFIG_PATH")

        # 训练配置
        if os.getenv("TRAINING_EPOCHS"):
            self.config["training"]["epochs"] = int(os.getenv("TRAINING_EPOCHS"))
        if os.getenv("BATCH_SIZE"):
            self.config["training"]["batch_size"] = int(os.getenv("BATCH_SIZE"))
        if os.getenv("LEARNING_RATE"):
            self.config["training"]["learning_rate"] = float(os.getenv("LEARNING_RATE"))

        # 策略配置
        if os.getenv("DEFAULT_STRATEGY"):
            self.config["strategies"]["default"] = os.getenv("DEFAULT_STRATEGY")

        # 资金行为分析配置
        if os.getenv("LARGE_ORDER_THRESHOLD"):
            if "fund_behavior" not in self.config:
                self.config["fund_behavior"] = {}
            self.config["fund_behavior"]["large_order_threshold"] = float(os.getenv("LARGE_ORDER_THRESHOLD"))

    def get_config(self):
        """获取所有配置项"""
        return self.config


# 创建全局配置实例
env_loader = EnvLoader()
config = env_loader.get_config()
