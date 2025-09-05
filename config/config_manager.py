"""
统一配置管理器
- 保持对外契约与常用接口不变：单例、reset/update、get_config 系列方法
- 尽量复用 env_loader 已有环境变量；缺失时提供安全默认值
"""

from __future__ import annotations

import os
import threading

from datetime import datetime
from typing import Any, ClassVar, Dict, Optional

from config.env_loader import config as env_config
from core.governance.version_control import get_git_commit_hash
from core.logging.log_config import get_logger

logger = get_logger(__name__)


def _in_docker() -> bool:
    """简单判断是否运行在容器内"""
    try:
        return os.path.exists("/.dockerenv") or os.getenv("IN_DOCKER") == "1"
    except Exception:
        return False


class ConfigManager:
    """
    统一配置管理器（线程安全单例）
    - 外部依赖此类的以下方法：get_instance/reset_instance/reset_for_testing/update_from_dict
    - 读取方法：get_config/get_cache_config/get_database_config/get_backtest_config/
            get_training_config/get_risk_config/get_system_config
    """

    _instance: Optional["ConfigManager"] = None
    _config: ClassVar[Dict[str, Any]] = {}
    _initialized: bool = False
    _lock: ClassVar[threading.RLock] = threading.RLock()
    _config_dir: ClassVar[str] = os.path.dirname(__file__)

    def __new__(cls, *args, **kwargs):
        # 移除 config_path 处理，简化单例创建
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    @classmethod
    def get_instance(cls) -> "ConfigManager":
        # 提供统一入口，确保 __init__ 仅初始化一次
        inst = cls()
        return inst

    @classmethod
    def reset_instance(cls):
        # 测试/热更新时重置实例
        with cls._lock:
            cls._instance = None
            cls._config = {}
            cls._initialized = False
            logger.info("ConfigManager 实例已重置")

    @classmethod
    def reset_for_testing(cls):
        # 测试专用重置
        cls.reset_instance()

    @classmethod
    def update_from_dict(cls, new_config: Dict[str, Any]):
        # 深度合并字典，避免覆盖已有结构
        if not isinstance(new_config, dict):
            logger.warning("update_from_dict 需要字典输入，已忽略：%s", type(new_config))
            return

        def deep_update(dst: Dict[str, Any], src: Dict[str, Any]) -> Dict[str, Any]:
            for k, v in src.items():
                if isinstance(v, dict) and isinstance(dst.get(k), dict):
                    deep_update(dst[k], v)
                else:
                    dst[k] = v
            return dst

        with cls._lock:
            deep_update(cls._config, new_config)
            logger.info("配置已通过字典增量更新，键：%s", list(new_config.keys()))

    def __init__(self):
        # 只初始化一次
        if not self.__class__._initialized:
            with self.__class__._lock:
                if not self.__class__._initialized:
                    self._load_unified_config()
                    self.__class__._initialized = True
                    logger.info("ConfigManager 初始化完成")

    # ===================== 内部构建与加载 =====================
    def _load_unified_config(self):
        """构建统一配置：基于 env_loader + 默认值 + 轻量扩展"""
        base: Dict[str, Any] = {}
        try:
            if isinstance(env_config, dict):
                base.update(env_config)
        except Exception as e:
            logger.warning("加载 env_config 失败，将使用默认值：%s", e)

        # 数据库/缓存默认值（容器联通）
        mongo_host = base.get("mongodb", {}).get("host") or os.getenv("MONGO_HOST") or "mongo"
        mongo_port = int(base.get("mongodb", {}).get("port") or os.getenv("MONGO_PORT", 27017))
        mongo_db = base.get("mongodb", {}).get("database") or os.getenv("MONGODB_DATABASE") or "trading_system"
        redis_host = base.get("redis", {}).get("host") or os.getenv("REDIS_HOST") or "redis"
        redis_port = int(base.get("redis", {}).get("port") or os.getenv("REDIS_PORT", 6379))

        # 数据目录
        if _in_docker():
            data_dir = "/app/trad_data/unified"
        else:
            # 在宿主机上，定位到项目根目录下的 trad_data/unified
            project_root = os.path.abspath(os.path.join(self._config_dir, os.pardir))
            data_dir = os.path.join(project_root, "trad_data", "unified")

        # 组装统一配置
        cfg: Dict[str, Any] = {
            # 审计元信息
            "_metadata": {
                "loaded_at": datetime.utcnow().isoformat() + "Z",
                "git_commit_hash": get_git_commit_hash(),
                "in_docker": _in_docker(),
            },
            "data_dir": data_dir,
            # 数据库/缓存
            "mongodb_uri": f"mongodb://{mongo_host}:{mongo_port}/",
            "mongodb_database": mongo_db,
            "redis_host": redis_host,
            "redis_port": redis_port,
            "connection_timeout": int(base.get("connection_timeout", 5000)),
            "retry_attempts": int(base.get("retry_attempts", 3)),
            # 子域配置（为兼容已有调用方）
            "backtest": self._build_backtest_config(base),
            "training": self._build_training_config(base),
            "risk_management": self._build_risk_config(base),
            "system": self._build_system_config(base),
            # 可选 cache 节点，给 DataCache 等使用
            "cache": {
                "backend": base.get("cache_backend", "auto"),
                "ttl_seconds": int(base.get("cache_ttl_seconds", 3600)),
            },
        }
        # 合并到类级配置
        self.__class__._config.clear()
        self.__class__._config.update(cfg)

    def _build_backtest_config(self, base: Dict[str, Any]) -> Dict[str, Any]:
        bt = base.get("backtest", {}) if isinstance(base.get("backtest"), dict) else {}
        return {
            "output_dir": bt.get("output_dir", "./results"),
            "parallel_workers": int(bt.get("max_workers", 4)),
            "memory_limit_mb": int(bt.get("memory_limit_mb", 2048)),
            "checkpoint_interval": int(bt.get("checkpoint_interval", 100)),
            "enable_progress_bar": bool(bt.get("enable_progress_bar", True)),
            "save_intermediate_results": bool(bt.get("save_intermediate_results", True)),
        }

    def _build_training_config(self, base: Dict[str, Any]) -> Dict[str, Any]:
        tr = base.get("training", {}) if isinstance(base.get("training"), dict) else {}
        return {
            "checkpoint_dir": tr.get("checkpoint_dir", "./models/checkpoints"),
            "tensorboard_dir": tr.get("tensorboard_dir", "./logs/tensorboard"),
            "early_stopping_patience": int(tr.get("early_stopping_patience", 10)),
            "model_validation_split": float(tr.get("model_validation_split", 0.2)),
            "enable_gpu": bool(tr.get("enable_gpu", True)),
            "mixed_precision": bool(tr.get("mixed_precision", True)),
        }

    def _build_risk_config(self, base: Dict[str, Any]) -> Dict[str, Any]:
        rk = base.get("risk_management", {}) if isinstance(base.get("risk_management"), dict) else {}
        return {
            "enable_real_time_monitoring": bool(rk.get("enable_real_time_monitoring", True)),
            "alert_thresholds": rk.get(
                "alert_thresholds", {"portfolio_loss": 0.05, "single_stock_loss": 0.10, "volatility_spike": 2.0}
            ),
            "auto_stop_loss": bool(rk.get("auto_stop_loss", True)),
            "position_sizing_method": rk.get("position_sizing_method", "kelly"),
        }

    def _build_system_config(self, base: Dict[str, Any]) -> Dict[str, Any]:
        sysc = base.get("system", {}) if isinstance(base.get("system"), dict) else {}
        return {
            "enable_metrics": bool(sysc.get("enable_metrics", True)),
            "metrics_retention_days": int(sysc.get("metrics_retention_days", 30)),
            "health_check_interval": int(sysc.get("health_check_interval", 60)),
            "auto_restart_on_failure": bool(sysc.get("auto_restart_on_failure", True)),
            "log_rotation_size_mb": int(sysc.get("log_rotation_size_mb", 100)),
        }

    # ===================== 对外读取接口 =====================
    def get_config(self) -> Dict[str, Any]:
        # 返回浅拷贝，避免外部直接修改内部状态
        return dict(self._config)

    def get_cache_config(self) -> Dict[str, Any]:
        return dict(self._config.get("cache", {}))

    def get_database_config(self) -> Dict[str, Any]:
        return {
            "mongodb_uri": self._config.get("mongodb_uri"),
            "mongodb_database": self._config.get("mongodb_database"),
            "redis_host": self._config.get("redis_host"),
            "redis_port": self._config.get("redis_port"),
            "connection_timeout": self._config.get("connection_timeout"),
            "retry_attempts": self._config.get("retry_attempts"),
        }

    def get_backtest_config(self) -> Dict[str, Any]:
        return dict(self._config.get("backtest", {}))

    def get_training_config(self) -> Dict[str, Any]:
        return dict(self._config.get("training", {}))

    def get_risk_config(self) -> Dict[str, Any]:
        return dict(self._config.get("risk_management", {}))

    def get_system_config(self) -> Dict[str, Any]:
        return dict(self._config.get("system", {}))

    def get_strategy_config(self, strategy_name: str) -> Optional[Dict[str, Any]]:
        """
        获取指定策略的配置。

        Args:
            strategy_name (str): 策略的名称。

        Returns:
            Optional[Dict[str, Any]]: 策略的配置字典，如果找不到则返回 None。
        """
        with self.__class__._lock:
            strategies_section = self._config.get("strategies", {})
            strategy_config = strategies_section.get(strategy_name)
            if strategy_config:
                return dict(strategy_config)  # 返回副本以确保隔离

            logger.warning("在 'strategies' 配置块中未找到名为 '%s' 的策略", strategy_name)
            return None


# ===================== 模块级便捷函数（保持历史契约） =====================
def get_config() -> Dict[str, Any]:
    return ConfigManager.get_instance().get_config()


def get_cache_config() -> Dict[str, Any]:
    return ConfigManager.get_instance().get_cache_config()


def get_database_config() -> Dict[str, Any]:
    return ConfigManager.get_instance().get_database_config()
