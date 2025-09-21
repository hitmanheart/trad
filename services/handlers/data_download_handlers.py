"""数据下载命令处理器

实现数据下载相关命令的处理逻辑, 转调 UnifiedDataDownloader 的具体方法.
通过命令处理器模式实现命令与业务逻辑的解耦.
"""

import logging

from core.commands.data_download_commands import (
    FundGapDownloadCommand,
    UnifiedDownloadCommand,
)
from core.interfaces.i_command_bus import Command, CommandHandler
from core.interfaces.i_config_manager import IConfigManager
from core.interfaces.i_dependency_container import IDependencyContainer


class UnifiedDownloadCommandHandler(CommandHandler):
    """统一数据下载命令处理器

    处理统一数据下载命令, 转调 UnifiedDataDownloader.trigger_unified_download 方法.
    """

    def __init__(
        self, container: IDependencyContainer, logger_name: str = "unified_download_handler"
    ):
        """初始化处理器

        Args:
            container: 依赖注入容器, 用于解析 UnifiedDataDownloader
            logger_name: 日志器名称
        """
        self._container = container
        self._logger = logging.getLogger(logger_name)
        self._downloader = None  # 延迟初始化

    def _get_downloader(self):
        """获取 UnifiedDataDownloader 实例（延迟初始化）"""
        if self._downloader is None:
            try:
                # 延迟导入避免循环依赖
                from services.unified_data_downloader import UnifiedDataDownloader

                # 从容器获取配置管理器
                config_manager = self._container.resolve(IConfigManager)

                # 构造 UnifiedDataDownloader 实例
                self._downloader = UnifiedDataDownloader(
                    config_manager=config_manager, logger_name="unified_data_downloader"
                )

                self._logger.debug("UnifiedDataDownloader 实例创建成功")

            except Exception as e:
                self._logger.error(f"创建 UnifiedDataDownloader 实例失败: {str(e)}")
                raise

        return self._downloader

    def handle(self, command: Command) -> bool | dict:
        """处理统一下载命令

        Args:
            command: 统一下载命令实例

        Returns:
            下载结果

        Raises:
            ValueError: 命令类型不匹配
            Exception: 下载处理失败
        """
        if not isinstance(command, UnifiedDownloadCommand):
            raise ValueError(f"期望 UnifiedDownloadCommand, 实际收到 {type(command).__name__}")

        self._logger.info(
            f"开始处理统一下载命令: symbols={command.symbols}, dry_run={command.dry_run}"
        )

        try:
            downloader = self._get_downloader()

            result = downloader.trigger_unified_download(
                symbols=command.symbols,
                dry_run=command.dry_run,
                use_full_market=command.use_full_market,
                data_type=command.data_type,
            )

            self._logger.info(f"统一下载命令处理完成: result={result}")
            return result

        except Exception as e:
            self._logger.error(f"统一下载命令处理失败: {str(e)}")
            raise


class FundGapDownloadCommandHandler(CommandHandler):
    """基金缺口数据下载命令处理器

    处理基金缺口数据下载命令, 转调 UnifiedDataDownloader.trigger_fund_gap_based_download 方法.
    """

    def __init__(
        self, container: IDependencyContainer, logger_name: str = "fund_gap_download_handler"
    ):
        """初始化处理器

        Args:
            container: 依赖注入容器, 用于解析 UnifiedDataDownloader
            logger_name: 日志器名称
        """
        self._container = container
        self._logger = logging.getLogger(logger_name)
        self._downloader = None  # 延迟初始化

    def _get_downloader(self):
        """获取 UnifiedDataDownloader 实例（延迟初始化）"""
        if self._downloader is None:
            try:
                # 延迟导入避免循环依赖
                from services.unified_data_downloader import UnifiedDataDownloader

                # 从容器获取配置管理器
                config_manager = self._container.resolve(IConfigManager)

                # 构造 UnifiedDataDownloader 实例
                self._downloader = UnifiedDataDownloader(
                    config_manager=config_manager, logger_name="unified_data_downloader"
                )

                self._logger.debug("UnifiedDataDownloader 实例创建成功")

            except Exception as e:
                self._logger.error(f"创建 UnifiedDataDownloader 实例失败: {str(e)}")
                raise

        return self._downloader

    def handle(self, command: Command) -> bool:
        """处理基金缺口下载命令

        Args:
            command: 基金缺口下载命令实例

        Returns:
            下载是否成功

        Raises:
            ValueError: 命令类型不匹配
            Exception: 下载处理失败
        """
        if not isinstance(command, FundGapDownloadCommand):
            raise ValueError(f"期望 FundGapDownloadCommand, 实际收到 {type(command).__name__}")

        self._logger.info(f"开始处理基金缺口下载命令: gaps={len(command.gaps)} 项")

        try:
            downloader = self._get_downloader()

            result = downloader.trigger_fund_gap_based_download(gaps=command.gaps)

            self._logger.info(f"基金缺口下载命令处理完成: result={result}")
            return result

        except Exception as e:
            self._logger.error(f"基金缺口下载命令处理失败: {str(e)}")
            raise


# 处理器工厂函数
def create_unified_download_handler(
    container: IDependencyContainer,
) -> UnifiedDownloadCommandHandler:
    """创建统一下载命令处理器

    Args:
        container: 依赖注入容器

    Returns:
        统一下载命令处理器实例
    """
    return UnifiedDownloadCommandHandler(container)


def create_fund_gap_download_handler(
    container: IDependencyContainer,
) -> FundGapDownloadCommandHandler:
    """创建基金缺口下载命令处理器

    Args:
        container: 依赖注入容器

    Returns:
        基金缺口下载命令处理器实例
    """
    return FundGapDownloadCommandHandler(container)
