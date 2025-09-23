"""数据访问门面实现

基于命令总线的数据访问门面实现, 通过命令分发实现数据下载操作.
封装复杂的命令创建和分发逻辑, 提供简洁的业务接口.
"""

import logging

from core.commands.data_download_commands import (
    create_fund_gap_download_command,
    create_unified_download_command,
)
from core.facade.i_data_access_facade import DataAccessError, IDataAccessFacade
from core.interfaces.i_command_bus import ICommandBus


class DataAccessFacadeImpl(IDataAccessFacade):
    """数据访问门面实现

    基于命令总线的门面实现, 封装数据下载相关操作:
    - 统一数据下载
    - 基金缺口数据下载
    - 下载状态查询
    """

    def __init__(self, command_bus: ICommandBus, logger_name: str = "data_access_facade"):
        """初始化门面实现

        Args:
            command_bus: 命令总线实例
            logger_name: 日志器名称
        """
        self._command_bus = command_bus
        self._logger = logging.getLogger(logger_name)
        self._download_status = {"last_unified": None, "last_fund_gap": None}

    def unified_download(
        self,
        symbols: list[str] | None = None,
        dry_run: bool = False,
        use_full_market: bool = False,
        data_type: str | None = None,
    ) -> bool | dict:
        """触发统一数据下载

        通过命令总线分发统一下载命令, 实现数据下载操作.

        Args:
            symbols: 股票代码列表, None表示使用默认配置
            dry_run: 是否为试运行模式
            use_full_market: 是否使用全市场数据
            data_type: 数据类型, None表示使用默认类型

        Returns:
            下载结果, 成功返回True或结果字典, 失败返回False

        Raises:
            DataAccessError: 数据访问失败时抛出
        """
        self._logger.info(
            f"开始统一数据下载: symbols={symbols}, dry_run={dry_run}, "
            f"use_full_market={use_full_market}"
        )

        try:
            # 创建统一下载命令
            command = create_unified_download_command(
                symbols=symbols,
                dry_run=dry_run,
                use_full_market=use_full_market,
                data_type=data_type,
            )

            # 通过命令总线分发命令
            result = self._command_bus.dispatch(command)

            # 更新下载状态
            self._download_status["last_unified"] = {
                "symbols": symbols,
                "dry_run": dry_run,
                "use_full_market": use_full_market,
                "data_type": data_type,
                "result": result,
                "timestamp": self._get_current_timestamp(),
            }

            self._logger.info(f"统一数据下载完成: result={result}")
            return result

        except Exception as e:
            error_msg = f"统一数据下载失败: {str(e)}"
            self._logger.error(error_msg)
            raise DataAccessError(error_msg) from e

    def fund_gap_download(self, gaps: dict) -> bool:
        """触发基金缺口数据下载

        通过命令总线分发基金缺口下载命令, 实现缺口数据下载操作.

        Args:
            gaps: 缺口数据字典, 包含需要下载的缺口信息

        Returns:
            下载是否成功

        Raises:
            DataAccessError: 数据访问失败时抛出
        """
        self._logger.info(f"开始基金缺口数据下载: gaps={len(gaps)} 项")

        try:
            # 创建基金缺口下载命令
            command = create_fund_gap_download_command(gaps=gaps)

            # 通过命令总线分发命令
            result = self._command_bus.dispatch(command)

            # 更新下载状态
            self._download_status["last_fund_gap"] = {
                "gaps_count": len(gaps),
                "result": result,
                "timestamp": self._get_current_timestamp(),
            }

            self._logger.info(f"基金缺口数据下载完成: result={result}")
            return result

        except Exception as e:
            error_msg = f"基金缺口数据下载失败: {str(e)}"
            self._logger.error(error_msg)
            raise DataAccessError(error_msg) from e

    def get_download_status(self) -> dict:
        """获取数据下载状态

        Returns:
            下载状态信息字典, 包含最近的下载操作记录
        """
        return {
            "facade_status": "active",
            "command_bus_registered": True,
            "last_operations": self._download_status.copy(),
            "supported_operations": ["unified_download", "fund_gap_download"],
        }

    def _get_current_timestamp(self) -> str:
        """获取当前时间戳

        Returns:
            ISO格式的时间戳字符串
        """
        from datetime import datetime

        return datetime.now().isoformat()

    def health_check(self) -> dict:
        """健康检查

        Returns:
            健康状态信息字典
        """
        try:
            # 检查命令总线状态
            from core.commands.data_download_commands import (
                COMMAND_FUND_GAP_DOWNLOAD,
                COMMAND_UNIFIED_DOWNLOAD,
            )

            unified_handler_registered = self._command_bus.is_handler_registered(
                COMMAND_UNIFIED_DOWNLOAD
            )
            fund_gap_handler_registered = self._command_bus.is_handler_registered(
                COMMAND_FUND_GAP_DOWNLOAD
            )

            is_healthy = unified_handler_registered and fund_gap_handler_registered

            return {
                "status": "healthy" if is_healthy else "unhealthy",
                "facade_active": True,
                "handlers_registered": {
                    "unified_download": unified_handler_registered,
                    "fund_gap_download": fund_gap_handler_registered,
                },
                "last_check": self._get_current_timestamp(),
            }

        except Exception as e:
            self._logger.error(f"健康检查失败: {str(e)}")
            return {
                "status": "unhealthy",
                "error": str(e),
                "last_check": self._get_current_timestamp(),
            }


# 工厂函数
def create_data_access_facade(command_bus: ICommandBus) -> DataAccessFacadeImpl:
    """创建数据访问门面实例

    Args:
        command_bus: 命令总线实例

    Returns:
        数据访问门面实现实例
    """
    return DataAccessFacadeImpl(command_bus)
