#!/usr/bin/env python3
"""数据下载处理�?
实现数据下载相关的处理逻辑，调用UnifiedDataDownloader的方�?通过处理器的模式实现命令与业务逻辑的解�?"""

import logging

from zcore.interfaces.i_config_manager import IConfigManager

from zcore.interfaces.i_command_bus import Command, CommandHandler
from zcore.interfaces.i_dependency_container import IDependencyContainer
from zservices.orchestration.commands.data_download_commands import (
    FundGapDownloadCommand,
    UnifiedDownloadCommand,
)


class UnifiedDownloadCommandHandler(CommandHandler):
    """统一数据下载命令处理�?    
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
        self._downloader = None  # 延迟初始�?
    def _get_downloader(self):
        """获取UnifiedDataDownloader实例（延迟初始化�?        
        Returns:
            UnifiedDataDownloader实例
        """
        if self._downloader is None:
            try:
                # 延迟导入避免循环依赖
                from zservices.data.unified_data_downloader import UnifiedDataDownloader
                
                # 从容器获取配置管理器
                config_manager = self._container.resolve(IConfigManager)
                
                # 创建UnifiedDataDownloader实例
                self._downloader = UnifiedDataDownloader(
                    config_manager=config_manager, logger_name="unified_data_downloader"
                )
                self._logger.debug("UnifiedDataDownloader实例创建成功")
                
            except Exception as e:
                self._logger.error(f"创建UnifiedDataDownloader实例失败: {str(e)}")
                raise
        
        return self._downloader

    def handle(self, command: Command) -> bool | dict:
        """处理统一下载命令
        
        Args:
            command: 统一下载命令实例
            
        Returns:
            下载结果
            
        Raises:
            ValueError: 命令类型不匹�?            Exception: 下载处理失败
        """
        if not isinstance(command, UnifiedDownloadCommand):
            raise ValueError(f"期望UnifiedDownloadCommand，实际得到{type(command).__name__}")
        
        self._logger.info(
            f"开始统一下载命令: symbols={command.symbols}, dry_run={command.dry_run}"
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
    """资金缺口数据下载命令处理�?    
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
        self._downloader = None  # 延迟初始�?
    def _get_downloader(self):
        """获取UnifiedDataDownloader实例（延迟初始化�?        
        Returns:
            UnifiedDataDownloader实例
        """
        if self._downloader is None:
            try:
                # 延迟导入避免循环依赖
                from zservices.data.unified_data_downloader import UnifiedDataDownloader
                
                # 从容器获取配置管理器
                config_manager = self._container.resolve(IConfigManager)
                
                # 创建UnifiedDataDownloader实例
                self._downloader = UnifiedDataDownloader(
                    config_manager=config_manager, logger_name="unified_data_downloader"
                )
                self._logger.debug("UnifiedDataDownloader实例创建成功")
                
            except Exception as e:
                self._logger.error(f"创建UnifiedDataDownloader实例失败: {str(e)}")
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
        
        self._logger.info(f"开始资金缺口下载命�? gaps={len(command.gaps)}")
        
        try:
            downloader = self._get_downloader()
            result = downloader.trigger_fund_gap_based_download(gaps=command.gaps)
            
            self._logger.info(f"资金缺口下载命令处理完成: result={result}")
            return result
            
        except Exception as e:
            self._logger.error(f"资金缺口下载命令处理失败: {str(e)}")
            raise


# 处理器的工厂函数
def create_unified_download_handler(
    container: IDependencyContainer,
) -> UnifiedDownloadCommandHandler:
    """创建统一下载处理�?    
    Args:
        container: 依赖注入容器
        
    Returns:
        统一下载处理器实�?    """
    return UnifiedDownloadCommandHandler(container)


def create_fund_gap_download_handler(
    container: IDependencyContainer,
) -> FundGapDownloadCommandHandler:
    """创建资金缺口下载处理�?    
    Args:
        container: 依赖注入容器
        
    Returns:
        资金缺口下载处理器实�?    """
    return FundGapDownloadCommandHandler(container)
