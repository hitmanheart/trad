# 移除相对导入的复杂逻辑，直接避开cv2/config冲突
import importlib.util
import json
import logging
import os
import sys
import threading

from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from core.exceptions import handle_exception
from core.governance.version_control import get_git_commit_hash

# 直接通过绝对路径导入本地config模块
project_root = Path(__file__).resolve().parent.parent.parent
config_module_path = project_root / "config" / "env_loader.py"

# 直接载入模块避免与cv2/config.py冲突
spec = importlib.util.spec_from_file_location("env_loader", config_module_path)
env_loader_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(env_loader_module)
env_config = env_loader_module.config


class JsonFormatter(logging.Formatter):
    """自定义JSON格式化器，用于结构化日志记录"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.commit_hash = get_git_commit_hash()

    def format(self, record):
        """将日志记录格式化为JSON字符串"""
        log_object = {
            "timestamp": datetime.utcfromtimestamp(record.created).isoformat() + "Z",
            "level": record.levelname,
            "message": record.getMessage(),
            "logger_name": record.name,
            "commit_hash": self.commit_hash,
        }

        # 添加额外的数据字段
        if hasattr(record, "extra_data") and isinstance(record.extra_data, dict):
            log_object.update(record.extra_data)

        # 记录异常信息
        if record.exc_info:
            log_object["exc_info"] = self.formatException(record.exc_info)

        return json.dumps(log_object, ensure_ascii=False)


class LogConfig:
    """集中化日志配置类"""

    _instance = None
    _lock = threading.Lock()  # 添加锁以确保线程安全

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialize()
            return cls._instance

    def _initialize(self):
        """初始化日志配置"""
        # 创建根目录logs（统一日志目录）
        self.log_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "logs"
        )
        if not os.path.exists(self.log_dir):
            os.makedirs(self.log_dir)

        # 从配置中获取日志级别
        log_level_str = env_config.get("log_level", "INFO").upper()
        self.default_level = self._get_log_level(log_level_str)

        # 获取 Git Commit Hash
        commit_hash = get_git_commit_hash()

        # 定义日志格式
        self.log_format = f"%(asctime)s - [{commit_hash}] - %(name)s - %(levelname)s - %(message)s"
        self.date_format = "%Y-%m-%d %H:%M:%S"

        # 清除已有的日志处理器
        logging.root.handlers = []

        # 配置根日志器
        self.root_logger = logging.getLogger()
        self.root_logger.setLevel(self.default_level)

        # 添加控制台处理器
        self._setup_console_handler()

        # 添加文件处理器
        self._setup_file_handler()
        self._setup_decision_handler()
        logging.info(f"日志系统初始化完成，日志级别: {logging.getLevelName(self.default_level)}")

    def _get_log_level(self, level_str):
        """将字符串日志级别转换为logging模块对应的数值"""
        level_map = {
            "DEBUG": logging.DEBUG,
            "INFO": logging.INFO,
            "WARNING": logging.WARNING,
            "ERROR": logging.ERROR,
            "CRITICAL": logging.CRITICAL,
        }
        return level_map.get(level_str, logging.INFO)

    def update_from_config(self):
        """从配置中更新日志级别"""
        log_level_str = env_config.get("log_level", "INFO").upper()
        new_level = self._get_log_level(log_level_str)
        if new_level != self.default_level:
            self.set_level(new_level)
            logging.info(f"日志级别已更新为: {logging.getLevelName(new_level)}")

    def _setup_console_handler(self):
        """设置控制台日志处理器"""
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(self.default_level)
        formatter = logging.Formatter(self.log_format, self.date_format)
        console_handler.setFormatter(formatter)
        self.root_logger.addHandler(console_handler)

    def _setup_file_handler(self):
        """设置文件日志处理器，带轮转功能"""
        # 日志文件名（包含日期）
        today = datetime.now().strftime("%Y%m%d")
        log_file = os.path.join(self.log_dir, f"app_{today}.log")

        # 创建RotatingFileHandler，设置最大文件大小和备份计数
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=7,  # 保留7个备份文件
            encoding="utf-8",
        )
        file_handler.setLevel(self.default_level)
        formatter = logging.Formatter(self.log_format, self.date_format)
        file_handler.setFormatter(formatter)
        self.root_logger.addHandler(file_handler)

    def _setup_decision_handler(self):
        """设置决策日志处理器，使用JSON格式"""
        decision_log_file = os.path.join(self.log_dir, "decision.log")
        decision_handler = RotatingFileHandler(
            decision_log_file,
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=7,
            encoding="utf-8",
        )
        decision_handler.setLevel(logging.INFO)

        # 使用JSON格式化器
        formatter = JsonFormatter()
        decision_handler.setFormatter(formatter)

        # 获取并配置决策日志记录器
        decision_logger = logging.getLogger("decision")
        if not decision_logger.handlers:
            decision_logger.addHandler(decision_handler)
        decision_logger.setLevel(logging.INFO)
        decision_logger.propagate = False  # 避免将日志向上传递给根记录器

    def get_decision_logger(self):
        """获取决策日志记录器"""
        return logging.getLogger("decision")

    def set_level(self, level):
        """设置全局日志级别"""
        self.default_level = level
        self.root_logger.setLevel(level)
        for handler in self.root_logger.handlers:
            handler.setLevel(level)


# 创建全局日志配置实例
log_config = LogConfig()


def get_logger(name):
    """快捷函数：获取日志记录器"""
    # log_config实例已在模块加载时配置了根记录器
    # logging.getLogger(name)会获取或创建记录器，并继承根记录器的配置
    return logging.getLogger(name)


def get_decision_logger():
    """快捷函数：获取决策日志记录器"""
    return log_config.get_decision_logger()


def log_exception(e, logger=None, level=logging.ERROR, additional_context=None):
    """记录异常信息"""
    handle_exception(e, logger, additional_context)


# 添加traceback模块的导入

# 添加traceback模块的导入
