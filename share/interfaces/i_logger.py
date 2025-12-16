"""日志接口定义

统一的日志记录抽象接口，支持不同级别的日志输出。
通过接口抽象实现日志记录与具体实现的解耦。

Author: AI Assistant
Date: 2025-01-25
"""

from abc import ABC, abstractmethod
from typing import Any


class ILogger(ABC):
    """日志记录接口

    定义统一的日志记录抽象。支持:
    - 不同级别的日志输出
    - 结构化日志记录
    - 上下文信息传递
    - 异常信息记录
    """

    @abstractmethod
    def debug(self, message: str, **kwargs: Any) -> None:
        """记录调试级别日志

        Args:
            message: 日志消息
            **kwargs: 额外的上下文信息
        """

    @abstractmethod
    def info(self, message: str, **kwargs: Any) -> None:
        """记录信息级别日志

        Args:
            message: 日志消息
            **kwargs: 额外的上下文信息
        """

    @abstractmethod
    def warning(self, message: str, **kwargs: Any) -> None:
        """记录警告级别日志

        Args:
            message: 日志消息
            **kwargs: 额外的上下文信息
        """

    @abstractmethod
    def error(self, message: str, exception: Exception | None = None, **kwargs: Any) -> None:
        """记录错误级别日志

        Args:
            message: 日志消息
            exception: 异常对象（可选）
            **kwargs: 额外的上下文信息
        """

    @abstractmethod
    def critical(self, message: str, exception: Exception | None = None, **kwargs: Any) -> None:
        """记录严重错误级别日志

        Args:
            message: 日志消息
            exception: 异常对象（可选）
            **kwargs: 额外的上下文信息
        """

    @abstractmethod
    def log(self, level: str, message: str, **kwargs: Any) -> None:
        """记录指定级别的日志

        Args:
            level: 日志级别 (DEBUG, INFO, WARNING, ERROR, CRITICAL)
            message: 日志消息
            **kwargs: 额外的上下文信息
        """

    @abstractmethod
    def set_context(self, **kwargs: Any) -> None:
        """设置日志上下文信息

        Args:
            **kwargs: 上下文键值对
        """

    @abstractmethod
    def clear_context(self) -> None:
        """清除日志上下文信息"""
