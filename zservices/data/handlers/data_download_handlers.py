#!/usr/bin/env python3
"""数据下载处理器
实现数据下载相关的处理逻辑，调用UnifiedDataDownloader的方法，通过处理器的模式实现命令与业务逻辑的解耦"""

import logging

from zcore.interfaces.i_config_manager import IConfigManager

from zcore.interfaces.i_command_bus import Command, CommandHandler
from zcore.interfaces.i_dependency_container import IDependencyContainer
from zservices.orchestration.commands.data_download_commands import (
    FundGapDownloadCommand,
    UnifiedDownloadCommand,
)


class UnifiedDownloadCommandHandler(CommandHandler):
    """统一数据下载命令处理器
    处理统一数据下载命令，桥接UnifiedDataDownloader.trigger_unified_download方法
    """

    def __init__(
        self, container: IDependencyContainer, logger_name: str = "unified_download_handler"
    ):
        """初始化处理器

        Args:
            container: 依赖注入容器，用于解析UnifiedDataDownloader
            logger_name: 日志名称
        """
        self._container = container
        self._logger = logging.getLogger(logger_name)
        self._downloader = None  # 延迟初始化
    def _get_downloader(self):
        """获取 DataDownloadFacade 实例（延迟初始化）
        Returns:
            DataDownloadFacade实例
        """
        if self._downloader is None:
            try:
                from zservices.data.download_facade import DataDownloadFacade

                self._downloader = DataDownloadFacade()
                self._logger.debug("DataDownloadFacade实例创建成功")

            except Exception as e:
                self._logger.error(f"创建 DataDownloadFacade 实例失败: {str(e)}")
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
            raise ValueError(f"期望UnifiedDownloadCommand，实际得到{type(command).__name__}")

        self._logger.info(
            f"开始统一下载命令: symbols={command.symbols}, dry_run={command.dry_run}"
        )

        try:
            facade = self._get_downloader()

            data_type = (command.data_type or "all").lower()
            if data_type in ("stock", "all"):
                stock_result = facade.download_stock_data(
                    symbols=command.symbols,
                    use_full_market=command.use_full_market,
                    dry_run=command.dry_run,
                )
            else:
                stock_result = None

            if data_type in ("fund", "fund_data", "all"):
                fund_result = facade.download_fund_data(
                    symbols=command.symbols,
                    dry_run=command.dry_run,
                )
            else:
                fund_result = None

            if data_type in ("index", "index_daily", "all"):
                index_result = facade.download_index_data(
                    symbols=command.symbols,
                    dry_run=command.dry_run,
                )
            else:
                index_result = None

            result = {
                "data_type": command.data_type,
                "dry_run": command.dry_run,
                "use_full_market": command.use_full_market,
                "stock_result": stock_result,
                "fund_result": fund_result,
                "index_result": index_result,
            }

            self._logger.info(f"统一下载命令处理完成: result={result}")
            return result

        except Exception as e:
            self._logger.error(f"统一下载命令处理失败: {str(e)}")
            raise


class FundGapDownloadCommandHandler(CommandHandler):
    """资金缺口数据下载命令处理器
    处理资金缺口数据下载命令，桥接UnifiedDataDownloader.trigger_fund_gap_based_download方法
    """

    def __init__(
        self, container: IDependencyContainer, logger_name: str = "fund_gap_download_handler"
    ):
        """初始化处理器

        Args:
            container: 依赖注入容器，用于解析UnifiedDataDownloader
            logger_name: 日志名称
        """
        self._container = container
        self._logger = logging.getLogger(logger_name)
        self._downloader = None  # 延迟初始化
    def _get_downloader(self):
        """获取 DataDownloadFacade 实例（延迟初始化）
        Returns:
            DataDownloadFacade实例
        """
        if self._downloader is None:
            try:
                from zservices.data.download_facade import DataDownloadFacade

                self._downloader = DataDownloadFacade()
                self._logger.debug("DataDownloadFacade实例创建成功")

            except Exception as e:
                self._logger.error(f"创建 DataDownloadFacade 实例失败: {str(e)}")
                raise

        return self._downloader

    def handle(self, command: Command) -> bool:
        """处理资金缺口下载命令

        Args:
            command: 资金缺口下载命令实例

        Returns:
            下载是否成功

        Raises:
            ValueError: 处理的类型不匹配
            Exception: 下载处理失败
        """
        if not isinstance(command, FundGapDownloadCommand):
            raise ValueError(f"期望FundGapDownloadCommand，实际得到{type(command).__name__}")

        self._logger.info(f"开始资金缺口下载命令: gaps={len(command.gaps)}")

        try:
            facade = self._get_downloader()

            gaps_payload = command.gaps
            gaps = gaps_payload.get("gaps") if isinstance(gaps_payload, dict) else None
            if not gaps:
                raise ValueError("gaps payload must include a non-empty 'gaps' list")

            symbols = []
            for item in gaps:
                if isinstance(item, dict) and item.get("symbol"):
                    symbols.append(item["symbol"])
            symbols = sorted(set(symbols))
            if not symbols:
                raise ValueError("gaps list contains no symbols")

            result = facade.download_fund_data(symbols=symbols, dry_run=False)
            self._logger.info(f"资金缺口下载命令处理完成: result={result}")
            return result

        except Exception as e:
            self._logger.error(f"资金缺口下载命令处理失败: {str(e)}")
            raise


# 处理器的工厂函数
def create_unified_download_handler(
    container: IDependencyContainer,
) -> UnifiedDownloadCommandHandler:
    """创建统一下载处理器
    Args:
        container: 依赖注入容器

    Returns:
        统一下载处理器实例
    """
    return UnifiedDownloadCommandHandler(container)


def create_fund_gap_download_handler(
    container: IDependencyContainer,
) -> FundGapDownloadCommandHandler:
    """创建资金缺口下载处理器
    Args:
        container: 依赖注入容器

    Returns:
        资金缺口下载处理器实例
    """
    return FundGapDownloadCommandHandler(container)
