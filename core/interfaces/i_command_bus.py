"""命令总线接口定义

定义统一的命令总线抽象接口, 支持同步命令分发和处理.
通过命令模式实现业务逻辑解耦, 提供极薄的内存命令总线实现.
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, TypeVar

T = TypeVar("T")
TCommand = TypeVar("TCommand", bound="Command")
TResult = TypeVar("TResult")


@dataclass
class Command(ABC):
    """命令基类

    所有命令必须继承此基类, 提供统一的命令标识和载荷结构.
    """

    @property
    @abstractmethod
    def command_type(self) -> str:
        """命令类型标识

        Returns:
            命令类型字符串, 用于路由到对应处理器
        """
        pass


class CommandHandler(ABC):
    """命令处理器基类

    定义命令处理的统一接口, 所有处理器必须继承此基类.
    """

    @abstractmethod
    def handle(self, command: Command) -> Any:
        """处理命令

        Args:
            command: 待处理的命令实例

        Returns:
            处理结果, 类型由具体处理器决定

        Raises:
            CommandHandlerError: 处理失败时抛出
        """
        pass


class ICommandBus(ABC):
    """命令总线接口

    定义统一的命令分发抽象, 支持:
    - 命令处理器注册
    - 同步命令分发
    - 错误处理和日志记录
    """

    @abstractmethod
    def register_handler(self, command_type: str, handler: CommandHandler) -> None:
        """注册命令处理器

        Args:
            command_type: 命令类型标识
            handler: 命令处理器实例

        Raises:
            CommandBusError: 注册失败时抛出
        """
        pass

    @abstractmethod
    def dispatch(self, command: Command) -> Any:
        """分发命令

        Args:
            command: 待分发的命令实例

        Returns:
            处理结果

        Raises:
            CommandBusError: 分发失败时抛出
            CommandHandlerError: 处理失败时抛出
        """
        pass

    @abstractmethod
    def is_handler_registered(self, command_type: str) -> bool:
        """检查处理器是否已注册

        Args:
            command_type: 命令类型标识

        Returns:
            是否已注册
        """
        pass


class SyncInMemoryCommandBus(ICommandBus):
    """同步内存命令总线实现

    极薄的同步命令总线实现, 提供:
    - 内存中的处理器注册表
    - 同步命令分发
    - 基础日志记录
    """

    def __init__(self, logger_name: str = "command_bus"):
        """初始化命令总线

        Args:
            logger_name: 日志器名称
        """
        self._handlers: dict[str, CommandHandler] = {}
        self._logger = logging.getLogger(logger_name)

    def register_handler(self, command_type: str, handler: CommandHandler) -> None:
        """注册命令处理器"""
        if command_type in self._handlers:
            self._logger.warning(f"覆盖已存在的处理器: {command_type}")

        self._handlers[command_type] = handler
        self._logger.debug(f"注册命令处理器: {command_type} -> {handler.__class__.__name__}")

    def dispatch(self, command: Command) -> Any:
        """分发命令"""
        command_type = command.command_type

        if command_type not in self._handlers:
            error_msg = f"未找到命令处理器: {command_type}"
            self._logger.error(error_msg)
            raise CommandBusError(error_msg)

        handler = self._handlers[command_type]

        self._logger.debug(f"开始处理命令: {command_type}, 载荷: {command.__dict__}")

        try:
            result = handler.handle(command)
            self._logger.debug(f"命令处理完成: {command_type}")
            return result
        except Exception as e:
            self._logger.error(f"命令处理失败: {command_type}, 错误: {str(e)}")
            raise CommandHandlerError(f"处理命令 {command_type} 失败: {str(e)}") from e

    def is_handler_registered(self, command_type: str) -> bool:
        """检查处理器是否已注册"""
        return command_type in self._handlers

    def get_registered_handlers(self) -> dict[str, str]:
        """获取已注册的处理器信息

        Returns:
            命令类型到处理器类名的映射
        """
        return {
            cmd_type: handler.__class__.__name__ for cmd_type, handler in self._handlers.items()
        }


class CommandBusError(Exception):
    """命令总线错误"""

    pass


class CommandHandlerError(Exception):
    """命令处理器错误"""

    pass
