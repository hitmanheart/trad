"""Log configuration module

Provides log system configuration management functionality,
supporting multiple log formats and output targets.
"""

import json
import logging
import logging.config
import sys
import traceback
from pathlib import Path
from typing import Any

import yaml

from ..exceptions import ConfigurationError


class LogConfig:
    """Log configuration class

    Provides log system configuration management functionality,
    supporting dynamic configuration updates.
    """

    def __init__(self):
        # Default log configuration
        self._default_config = {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "standard": {"format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s"},
                "detailed": {
                    "format": (
                        "%(asctime)s - %(name)s - %(levelname)s - "
                        "%(filename)s:%(lineno)d - %(message)s"
                    )
                },
                "json": {
                    "format": (
                        '{"timestamp": "%(asctime)s", "name": "%(name)s", '
                        '"level": "%(levelname)s", "message": "%(message)s"}'
                    )
                },
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "level": "INFO",
                    "formatter": "standard",
                    "stream": sys.stdout,
                },
                "file": {
                    "class": "logging.FileHandler",
                    "level": "DEBUG",
                    "formatter": "detailed",
                    "filename": "app.log",
                    "mode": "a",
                    "encoding": "utf-8",
                },
            },
            "loggers": {
                "": {  # root logger
                    "level": "DEBUG",
                    "handlers": ["console", "file"],
                    "propagate": False,
                }
            },
        }

    def configure(
        self,
        config_file: str | Path | None = None,
        config_dict: dict[str, Any] | None = None,
        log_level: str = "INFO",
    ) -> bool:
        """Configure log system

        Args:
            config_file: Configuration file path, supports JSON or YAML format
            config_dict: Configuration dictionary
            log_level: Log level, default is INFO

        Returns:
            bool: Whether configuration is successful
        """
        try:
            config = self._default_config.copy()

            # Load configuration from config file
            if config_file:
                file_config = self._load_config_file(config_file)
                config = self._merge_configs(config, file_config)

            # Load configuration from config dictionary
            if config_dict:
                config = self._merge_configs(config, config_dict)

            # Update log level
            if log_level:
                config = self._update_log_level(config, log_level)

            # Apply configuration
            logging.config.dictConfig(config)

            # Set root log level
            logging.getLogger().setLevel(getattr(logging, log_level.upper()))

            return True

        except Exception as e:
            print(f"日志配置失败: {e}")
            return False

    def get_logger(self, name: str, level: str | None = None) -> logging.Logger:
        """获取日志记录器

        Args:
            name: 日志记录器名称
            level: 日志级别，默认为None（使用根日志级别）

        Returns:
            logging.Logger: 日志记录器
        """
        logger = logging.getLogger(name)

        if level:
            logger.setLevel(getattr(logging, level.upper()))

        return logger

    def set_log_level(self, logger_name: str, level: str) -> bool:
        """设置日志级别

        Args:
            logger_name: 日志记录器名称
            level: 日志级别

        Returns:
            bool: 是否设置成功
        """
        try:
            logger = logging.getLogger(logger_name)
            logger.setLevel(getattr(logging, level.upper()))
            return True

        except Exception as e:
            print(f"设置日志级别失败: {logger_name} -> {level}: {e}")
            return False

    def add_file_handler(
        self,
        logger_name: str,
        file_path: str | Path,
        level: str = "DEBUG",
        formatter: str = "detailed",
    ) -> bool:
        """添加文件处理器

        Args:
            logger_name: 日志记录器名称
            file_path: 文件路径
            level: 日志级别，默认为DEBUG
            formatter: 格式化器名称，默认为detailed

        Returns:
            bool: 是否添加成功
        """
        try:
            logger = logging.getLogger(logger_name)

            # 创建文件处理器
            file_handler = logging.FileHandler(filename=str(file_path), mode="a", encoding="utf-8")
            file_handler.setLevel(getattr(logging, level.upper()))

            # 设置格式化器
            formatter_config = self._default_config["formatters"].get(formatter)
            if formatter_config:
                formatter_obj = logging.Formatter(formatter_config["format"])
                file_handler.setFormatter(formatter_obj)

            # 添加处理器
            logger.addHandler(file_handler)

            return True

        except Exception as e:
            print(f"添加文件处理器失败: {logger_name} -> {file_path}: {e}")
            return False

    def add_console_handler(
        self, logger_name: str, level: str = "INFO", formatter: str = "standard"
    ) -> bool:
        """添加控制台处理器

        Args:
            logger_name: 日志记录器名称
            level: 日志级别，默认为INFO
            formatter: 格式化器名称，默认为standard

        Returns:
            bool: 是否添加成功
        """
        try:
            logger = logging.getLogger(logger_name)

            # 创建控制台处理器
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setLevel(getattr(logging, level.upper()))

            # 设置格式化器
            formatter_config = self._default_config["formatters"].get(formatter)
            if formatter_config:
                formatter_obj = logging.Formatter(formatter_config["format"])
                console_handler.setFormatter(formatter_obj)

            # 添加处理器
            logger.addHandler(console_handler)

            return True

        except Exception as e:
            print(f"添加控制台处理器失败: {logger_name}: {e}")
            return False

    def get_config(self) -> dict[str, Any]:
        """获取当前日志配置

        Returns:
            Dict[str, Any]: 日志配置字典
        """
        return self._default_config.copy()

    def _load_config_file(self, config_file: str | Path) -> dict[str, Any]:
        """加载配置文件

        Args:
            config_file: 配置文件路径

        Returns:
            Dict[str, Any]: 配置字典
        """
        config_file = Path(config_file)

        if not config_file.exists():
            raise ConfigurationError(f"配置文件不存在: {config_file}")

        # 根据文件扩展名选择加载方式
        file_extension = config_file.suffix.lower()

        if file_extension == ".json":
            with open(config_file, encoding="utf-8") as f:
                return json.load(f)
        elif file_extension in [".yaml", ".yml"]:
            with open(config_file, encoding="utf-8") as f:
                return yaml.safe_load(f)
        else:
            raise ConfigurationError(f"不支持的配置文件格式: {file_extension}")

    def _merge_configs(
        self, base_config: dict[str, Any], new_config: dict[str, Any]
    ) -> dict[str, Any]:
        """合并配置字典

        Args:
            base_config: 基础配置
            new_config: 新配置

        Returns:
            Dict[str, Any]: 合并后的配置
        """
        merged_config = base_config.copy()

        # 递归合并字典
        for key, value in new_config.items():
            if (
                key in merged_config
                and isinstance(merged_config[key], dict)
                and isinstance(value, dict)
            ):
                merged_config[key] = self._merge_configs(merged_config[key], value)
            else:
                merged_config[key] = value

        return merged_config

    def _update_log_level(self, config: dict[str, Any], log_level: str) -> dict[str, Any]:
        """更新日志级别配置

        Args:
            config: 配置字典
            log_level: 日志级别

        Returns:
            Dict[str, Any]: 更新后的配置
        """
        updated_config = config.copy()

        # 更新根日志级别
        if "loggers" in updated_config and "" in updated_config["loggers"]:
            updated_config["loggers"][""]["level"] = log_level.upper()

        # 更新处理器级别
        if "handlers" in updated_config:
            for _handler_name, handler_config in updated_config["handlers"].items():
                if "level" in handler_config:
                    handler_config["level"] = log_level.upper()

        return updated_config


# 全局日志配置实例
_default_log_config = LogConfig()


def configure_logging(
    config_file: str | Path | None = None,
    config_dict: dict[str, Any] | None = None,
    log_level: str = "INFO",
) -> bool:
    """全局配置日志系统

    Args:
        config_file: 配置文件路径
        config_dict: 配置字典
        log_level: 日志级别，默认为INFO

    Returns:
        bool: 是否配置成功
    """
    return _default_log_config.configure(config_file, config_dict, log_level)


def get_logger(name: str, level: str | None = None) -> logging.Logger:
    """全局获取日志记录器

    Args:
        name: 日志记录器名称
        level: 日志级别，默认为None

    Returns:
        logging.Logger: 日志记录器
    """
    return _default_log_config.get_logger(name, level)


def set_log_level(logger_name: str, level: str) -> bool:
    """全局设置日志级别

    Args:
        logger_name: 日志记录器名称
        level: 日志级别

    Returns:
        bool: 是否设置成功
    """
    return _default_log_config.set_log_level(logger_name, level)


def add_file_handler(
    logger_name: str, file_path: str | Path, level: str = "DEBUG", formatter: str = "detailed"
) -> bool:
    """全局添加文件处理器

    Args:
        logger_name: 日志记录器名称
        file_path: 文件路径
        level: 日志级别，默认为DEBUG
        formatter: 格式化器名称，默认为detailed

    Returns:
        bool: 是否添加成功
    """
    return _default_log_config.add_file_handler(logger_name, file_path, level, formatter)


def add_console_handler(logger_name: str, level: str = "INFO", formatter: str = "standard") -> bool:
    """全局添加控制台处理器

    Args:
        logger_name: 日志记录器名称
        level: 日志级别，默认为INFO
        formatter: 格式化器名称，默认为standard

    Returns:
        bool: 是否添加成功
    """
    return _default_log_config.add_console_handler(logger_name, level, formatter)


def get_logging_config() -> dict[str, Any]:
    """全局获取当前日志配置

    Returns:
        Dict[str, Any]: 日志配置字典
    """
    return _default_log_config.get_config()


def log_exception(e: Exception, msg: str = "") -> None:
    """记录异常日志，包含自定义消息和堆栈跟踪

    Args:
        e: 异常对象
        msg: 自定义消息，默认为空字符串
    """
    logger = logging.getLogger(__name__)
    exc_info = traceback.format_exc()
    detailed_msg = f"{msg}: {e}\n{exc_info}" if msg else f"{e}\n{exc_info}"
    logger.error(detailed_msg)
