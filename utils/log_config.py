import logging
import os
import sys
import threading

from datetime import datetime
from logging.handlers import RotatingFileHandler

from config.env_loader import config as env_config


class LogConfig:
    """集中化日志配置类"""

    _instance = None
    _lock = threading.Lock()  # 添加锁以确保线程安全

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(LogConfig, cls).__new__(cls)
                cls._instance._initialize()
            return cls._instance

    def _initialize(self):
        """初始化日志配置"""
        # 创建logs目录（如果不存在）
        self.log_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")
        if not os.path.exists(self.log_dir):
            os.makedirs(self.log_dir)

        # 从配置中获取日志级别
        log_level_str = env_config.get("log_level", "INFO").upper()
        self.default_level = self._get_log_level(log_level_str)

        # 定义日志格式
        self.log_format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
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

    def get_logger(self, name):
        """获取指定名称的日志记录器"""
        return logging.getLogger(name)

    def set_level(self, level):
        """设置全局日志级别"""
        self.default_level = level
        self.root_logger.setLevel(level)
        for handler in self.root_logger.handlers:
            handler.setLevel(level)


# 添加线程模块的导入
import threading

# 创建全局日志配置实例
log_config = LogConfig()


def get_logger(name):
    """快捷函数：获取日志记录器"""
    return log_config.get_logger(name)


# 配置默认的异常处理日志
from core.exceptions import handle_exception


def log_exception(e, logger=None, level=logging.ERROR, additional_context=None):
    """记录异常信息"""
    handle_exception(e, logger, additional_context)


# 添加traceback模块的导入

# 添加traceback模块的导入
