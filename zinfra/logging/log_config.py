import json
import logging
import os
import traceback
from datetime import datetime
from logging.handlers import RotatingFileHandler


class JsonFormatter(logging.Formatter):
    """简化的 JSON 日志格式化器"""

    def format(self, record: logging.LogRecord) -> str:
        log_object = {
            "timestamp": datetime.fromtimestamp(
                record.created,
                tz=datetime.now().astimezone().tzinfo,
            ).replace(tzinfo=None).isoformat() + "Z",
            "level": record.levelname,
            "message": record.getMessage(),
            "logger_name": record.name,
        }
        if record.exc_info:
            log_object["exc_info"] = self.formatException(record.exc_info)
        extra = getattr(record, "extra_data", None)
        if isinstance(extra, dict):
            log_object.update(extra)
        return json.dumps(log_object, ensure_ascii=False)


class LogConfig:
    """集中化日志配置（最小可用版本）"""

    def __init__(self) -> None:
        self.log_dir = os.path.join(os.getcwd(), "logs")
        os.makedirs(self.log_dir, exist_ok=True)
        self.default_level = logging.INFO
        self._configure()

    def _configure(self) -> None:
        logging.root.handlers = []
        root_logger = logging.getLogger()
        root_logger.setLevel(self.default_level)

        # 控制台处理器（简化文本格式）
        console_handler = logging.StreamHandler()
        console_handler.setLevel(self.default_level)
        console_formatter = logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        )
        console_handler.setFormatter(console_formatter)
        root_logger.addHandler(console_handler)

        # 文件处理器（结构化JSON）
        log_file = os.path.join(self.log_dir, "app.log")
        file_handler = RotatingFileHandler(
            log_file, maxBytes=100 * 1024 * 1024, backupCount=10, encoding="utf-8",
        )
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(JsonFormatter())
        root_logger.addHandler(file_handler)

    def set_level(self, level: int) -> None:
        logging.getLogger().setLevel(level)
        for h in logging.getLogger().handlers:
            h.setLevel(level)


# 全局初始化状态标志
_get_logger_initialized = False

def get_logger(name: str) -> logging.Logger:
    """获取日志记录器"""
    global _get_logger_initialized
    # 单例地初始化一次全局配置
    if not _get_logger_initialized:
        LogConfig()
        _get_logger_initialized = True
    return logging.getLogger(name)


def get_decision_logger() -> logging.Logger:
    """获取决策日志记录器，用于记录策略决策过程"""
    return get_logger("decision")


def log_exception(e: Exception, msg: str = ""):
    """Logs an exception with a custom message and traceback."""
    logger = logging.getLogger(__name__)
    detailed_msg = f"{msg}: {e}\n{traceback.format_exc()}"
    logger.error(detailed_msg)
