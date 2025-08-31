"""
统一配置管理器
整合项目中各个模块的配置，提供单一配置入口
"""

import json
import os
import threading  # 添加threading模块导入

from datetime import datetime
from typing import Any, ClassVar, Dict, Optional

from config.config_validator import ConfigValidator
from config.env_loader import config as env_config
from core.governance.version_control import get_git_commit_hash
from core.logging.log_config import get_logger

logger = get_logger(__name__)


def _in_docker() -> bool:
    """简单判断是否运行在容器内。
    - /.dockerenv 存在一般表示在 Docker 容器内
    - 或者通过环境变量 IN_DOCKER=1 显式指定
    """
    try:
        return os.path.exists("/.dockerenv") or os.getenv("IN_DOCKER") == "1"
    except Exception:
        return False


class ConfigManager:
    """
    统一配置管理器
    负责整合所有模块的配置，提供统一的配置访问接口
    """

    _instance: Optional["ConfigManager"] = None
    _config: ClassVar[Dict[str, Any]] = {}
    _initialized: bool = False
    _config_dir: ClassVar[str] = os.path.dirname(__file__)

    _lock = threading.RLock()  # 添加线程锁

    def __new__(cls):
        """线程安全的单例模式实现"""
        if cls._instance is None:
            with cls._lock:  # 使用线程锁保护实例创建过程
                # 双重检查锁定模式
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    @classmethod
    def get_instance(cls) -> "ConfigManager":
        """获取单例实例（线程安全）"""
        if cls._instance is None:
            with cls._lock:  # 使用线程锁保护实例创建过程
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    @classmethod
    def reset_instance(cls):
        """重置单例实例（线程安全）"""
        with cls._lock:  # 使用线程锁保护实例重置过程
            if cls._instance is not None:
                cls._instance._initialized = False
                cls._instance = None

    @classmethod
    def reset_for_testing(cls):
        """测试时重置单例实例（线程安全）"""
        with cls._lock:  # 使用线程锁保护实例重置过程
            cls._instance = None
        cls._config = {}
        cls._initialized = False

    @classmethod
    def update_from_dict(cls, new_config: Dict[str, Any]):
        """
        从字典更新配置，用于测试或动态调整。
        """
        if not isinstance(new_config, dict):
            logger.warning("update_from_dict需要一个字典作为输入。")
            return

        def deep_update(d, u):
            for k, v in u.items():
                if isinstance(v, dict):
                    d[k] = deep_update(d.get(k, {}), v)
                else:
                    d[k] = v
            return d

        deep_update(cls._config, new_config)
        logger.info(f"配置已通过字典更新。更新的顶级键: {list(new_config.keys())}")

    def __init__(self):
        """初始化配置，确保只加载一次。"""
        if not self.__class__._initialized:
            self._load_unified_config()
            self.__class__._initialized = True

    def _load_unified_config(self):
        """加载统一配置"""
        logger.info("开始加载统一配置...")

        # 基础配置来源于env_loader
        base_config = env_config.copy()

        # 扩展缓存相关配置
        cache_config = self._build_cache_config(base_config)
        base_config["cache"] = cache_config

        # 扩展数据库连接配置
        db_config = self._build_database_config(base_config)
        base_config.update(db_config)

        # 扩展回测配置
        backtest_config = self._build_backtest_config(base_config)
        base_config["backtest"].update(backtest_config)

        # 扩展训练配置
        training_config = self._build_training_config(base_config)
        base_config["training"].update(training_config)

        # 扩展风险管理配置
        risk_config = self._build_risk_config(base_config)
        base_config["risk_management"].update(risk_config)

        # 扩展系统配置
        system_config = self._build_system_config(base_config)
        base_config["system"].update(system_config)

        # 从外部文件加载分钟数据配置
        minute_data_config_path = os.path.join(os.path.dirname(__file__), "minute_data_config.json")
        if os.path.exists(minute_data_config_path):
            try:
                with open(minute_data_config_path, encoding="utf-8") as f:
                    file_config = json.load(f)
                if "minute_data" not in base_config:
                    base_config["minute_data"] = {}
                base_config["minute_data"].update(file_config)
                logger.info(f"已从 {minute_data_config_path} 加载配置到节点 'minute_data'")
            except json.JSONDecodeError:
                logger.error(f"解析配置文件失败 (JSON格式错误): {minute_data_config_path}")
            except Exception as e:
                logger.error(f"从文件加载配置失败: {minute_data_config_path}, 错误: {e}")

        # 从外部文件加载 Autogen 配置
        autogen_config_path = os.path.join(os.path.dirname(__file__), "autogen_config.json")
        if os.path.exists(autogen_config_path):
            try:
                with open(autogen_config_path, encoding="utf-8") as f:
                    file_config = json.load(f)
                base_config.update(file_config)
                logger.info(f"已从 {autogen_config_path} 加载 Autogen 配置")
            except json.JSONDecodeError:
                logger.error(f"解析配置文件失败 (JSON格式错误): {autogen_config_path}")
            except Exception as e:
                logger.error(f"从文件加载配置失败: {autogen_config_path}, 错误: {e}")

        # 验证配置
        validator = ConfigValidator()
        is_valid, errors, validated_config = validator.validate_and_fix_config(base_config)

        if not is_valid:
            logger.warning(f"配置验证存在问题: {', '.join(errors)}")
        else:
            logger.info("配置验证通过")

        # 保存配置
        self._config = validated_config
        logger.info("统一配置加载完成")

    def _build_cache_config(self, base_config: Dict[str, Any]) -> Dict[str, Any]:
        """构建缓存配置"""
        cache_dir = base_config.get("data_cache_path", "./trad_data/cache")

        return {
            "cache_dir": cache_dir,
            "expire_days": {"stock": 7, "index": 14, "financial": 30, "news": 3, "policy": 5},
            "max_cache_size_mb": 1000,
            "memory_cache_capacity": 100,
            "enable_mongodb": True,
            "enable_file_cache": True,
            "cleanup_interval_hours": 1,
            "target_hit_ratio": 0.70,  # 目标命中率 70%
            "performance_benchmark": {
                "max_load_time_ms": 1000,  # 最大加载时间1秒
                "target_improvement": 0.40,  # 目标性能提升40%
            },
        }

    def _build_database_config(self, base_config: Dict[str, Any]) -> Dict[str, Any]:
        """构建数据库配置"""
        mongodb_config = base_config.get("mongodb", {})
        redis_config = base_config.get("redis", {})

        # 读取原始主机与端口
        mongo_host = mongodb_config.get("host", "localhost")
        mongo_port = mongodb_config.get("port", 27017)
        redis_host = redis_config.get("host", "localhost")
        redis_port = redis_config.get("port", 6379)

        # 在容器内：将本地回环地址映射到 compose 服务名，避免连到容器自身回环
        if _in_docker():
            if str(mongo_host) in ("localhost", "127.0.0.1"):
                mongo_host = "mongo"
            if str(redis_host) in ("localhost", "127.0.0.1"):
                redis_host = "redis"

        return {
            "mongodb_uri": f"mongodb://{mongo_host}:{mongo_port}/",
            "mongodb_database": mongodb_config.get("database", "trading_system"),
            "redis_host": redis_host,
            "redis_port": redis_port,
            "connection_timeout": 5000,
            "retry_attempts": 3,
        }

    def _build_backtest_config(self, base_config: Dict[str, Any]) -> Dict[str, Any]:
        """构建回测配置"""
        backtest_base = base_config.get("backtest", {})

        return {
            "output_dir": "./results",
            "parallel_workers": backtest_base.get("max_workers", 4),
            "memory_limit_mb": 2048,
            "checkpoint_interval": 100,
            "enable_progress_bar": True,
            "save_intermediate_results": True,
        }

    def _build_training_config(self, base_config: Dict[str, Any]) -> Dict[str, Any]:
        """构建训练配置"""
        training_base = base_config.get("training", {})

        return {
            "checkpoint_dir": training_base.get("checkpoint_dir", "./models/checkpoints"),
            "tensorboard_dir": training_base.get("tensorboard_dir", "./logs/tensorboard"),
            "early_stopping_patience": training_base.get("early_stopping_patience", 10),
            "model_validation_split": training_base.get("model_validation_split", 0.2),
            "enable_gpu": training_base.get("enable_gpu", True),
            "mixed_precision": training_base.get("mixed_precision", True),
        }

    def _build_risk_config(self, base_config: Dict[str, Any]) -> Dict[str, Any]:
        """构建风险管理配置"""
        risk_base = base_config.get("risk_management", {})

        return {
            "enable_real_time_monitoring": risk_base.get("enable_real_time_monitoring", True),
            "alert_thresholds": risk_base.get(
                "alert_thresholds", {"portfolio_loss": 0.05, "single_stock_loss": 0.10, "volatility_spike": 2.0}
            ),
            "auto_stop_loss": risk_base.get("auto_stop_loss", True),
            "position_sizing_method": risk_base.get("position_sizing_method", "kelly"),
        }

    def _build_system_config(self, base_config: Dict[str, Any]) -> Dict[str, Any]:
        """构建系统配置"""
        system_base = base_config.get("system", {})

        return {
            "enable_metrics": system_base.get("enable_metrics", True),
            "metrics_retention_days": system_base.get("metrics_retention_days", 30),
            "health_check_interval": system_base.get("health_check_interval", 60),
            "auto_restart_on_failure": system_base.get("auto_restart_on_failure", True),
            "log_rotation_size_mb": system_base.get("log_rotation_size_mb", 100),
        }

    def get_config(self) -> Dict[str, Any]:
        """获取完整配置"""
        return self._config.copy()

    def get_cache_config(self) -> Dict[str, Any]:
        """获取缓存配置"""
        return self._config.get("cache", {})

    def get_database_config(self) -> Dict[str, Any]:
        """获取数据库配置"""
        return {
            "mongodb_uri": self._config.get("mongodb_uri"),
            "mongodb_database": self._config.get("mongodb_database"),
            "redis_host": self._config.get("redis_host"),
            "redis_port": self._config.get("redis_port"),
            "connection_timeout": self._config.get("connection_timeout"),
            "retry_attempts": self._config.get("retry_attempts"),
        }

    def get_backtest_config(self) -> Dict[str, Any]:
        """获取回测配置"""
        return self._config.get("backtest", {})

    def get_training_config(self) -> Dict[str, Any]:
        """获取训练配置"""
        return self._config.get("training", {})

    def get_risk_config(self) -> Dict[str, Any]:
        """获取风险管理配置"""
        return self._config.get("risk_management", {})

    def get_system_config(self) -> Dict[str, Any]:
        """获取系统配置"""
        return self._config.get("system", {})

    def get_data_source_config(self) -> Dict[str, Any]:
        """获取数据源配置"""
        return self._config.get("data_sources", {})

    def get_strategies_config(self) -> Dict[str, Any]:
        """获取策略配置"""
        return self._config.get("strategies", {})

    def update_config_from_file(self, file_path: str, section: Optional[str] = None):
        """从文件更新配置。

        Args:
            file_path: 配置文件的路径。
            section: 可选，将文件内容合并到此配置节点下。
        """
        if not os.path.exists(file_path):
            logger.error(f"配置文件不存在: {file_path}")
            return

        try:
            with open(file_path, encoding="utf-8") as f:
                file_config = json.load(f)

            if section:
                if section not in self._config:
                    self._config[section] = {}
                self._config[section].update(file_config)
                logger.info(f"已从 {file_path} 加载配置到节点 '{section}'")
            else:
                self._config.update(file_config)
                logger.info(f"已从 {file_path} 加载并合并根配置")

        except json.JSONDecodeError:
            logger.error(f"解析配置文件失败 (JSON格式错误): {file_path}")
        except Exception as e:
            logger.error(f"从文件加载配置失败: {file_path}, 错误: {e}")

    def update_config(self, path: str, value: Any):
        """更新配置项"""
        keys = path.split(".")
        config = self._config

        # 导航到最后一级的父配置
        for key in keys[:-1]:
            if key not in config:
                config[key] = {}
            config = config[key]

        # 设置值
        config[keys[-1]] = value

        logger.info(f"已更新配置项: {path} = {value}")

    def save_config_to_file(self, file_path: Optional[str] = None):
        """保存配置到文件"""
        if file_path is None:
            file_path = os.path.join(os.path.dirname(__file__), "unified_config.json")

        try:
            # 添加保存时间戳
            config_to_save = self._config.copy()
            config_to_save["_metadata"] = {
                "saved_at": datetime.now().isoformat(),
                "version": "1.0.0",
                "git_commit_hash": get_git_commit_hash(),
            }

            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(config_to_save, f, ensure_ascii=False, indent=4)

            logger.info(f"配置已保存到: {file_path}")
            return True
        except Exception as e:
            logger.error(f"保存配置失败: {e}")
            return False

    def reload_config(self):
        """重新加载配置"""
        logger.info("重新加载配置...")
        self.__class__._config = {}
        self.__class__._initialized = False
        self._load_unified_config()


# 创建全局配置管理器实例
config_manager = ConfigManager()


# 导出常用函数
def get_config() -> Dict[str, Any]:
    """获取完整配置"""
    return config_manager.get_config()


def get_cache_config() -> Dict[str, Any]:
    """获取缓存配置"""
    return config_manager.get_cache_config()


def get_database_config() -> Dict[str, Any]:
    """获取数据库配置"""
    return config_manager.get_database_config()


if __name__ == "__main__":
    # 测试配置管理器
    print("=== 统一配置管理器测试 ===")

    config = get_config()
    print(f"配置版本: {config.get('_metadata', {}).get('version', '未知')}")

    cache_config = get_cache_config()
    print(f"缓存目录: {cache_config.get('cache_dir')}")
    print(f"目标命中率: {cache_config.get('target_hit_ratio', 0):.1%}")

    db_config = get_database_config()
    print(f"MongoDB URI: {db_config.get('mongodb_uri')}")

    # 保存配置到文件
    success = config_manager.save_config_to_file()
    print(f"配置保存: {'成功' if success else '失败'}")
