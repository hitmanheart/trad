#!/usr/bin/env python3
"""数据访问门面实现

基于命令总线的统一数据访问门面实现
封装复杂的数据下载命令和分发逻辑，提供简洁的业务接口
"""

import logging
from datetime import datetime
from typing import Any

from share.interfaces import IDataAccessFacade
from zcore.interfaces.i_command_bus import ICommandBus
from zservices.orchestration.commands.data_download_commands import (
    create_fund_gap_download_command,
    create_unified_download_command,
)


class DataAccessError(Exception):
    """数据访问错误"""
    pass


class DataAccessFacadeImpl(IDataAccessFacade):
    """数据访问门面实现
    
    基于命令总线的统一门面实现，封装数据下载相关操作：
    - 统一数据下载
    - 资金缺口数据下载
    - 下载状态查�?    - 数据访问接口适配
    """

    def __init__(self, command_bus: ICommandBus, logger_name: str = "data_access_facade"):
        """初始化门面实�?        
        Args:
            command_bus: 命令总线实例
            logger_name: 日志名称
        """
        self._command_bus = command_bus
        self._logger = logging.getLogger(logger_name)
        self._download_status = {"last_unified": None, "last_fund_gap": None}
        self._cache_stats = {"hits": 0, "misses": 0, "total_requests": 0}

    # === Share层IDataAccessFacade接口实现 ===
    
    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs
    ) -> Any | None:
        """获取股票数据
        
        Args:
            symbol: 股票代码
            start_date: 开始日�?            end_date: 结束日期
            frequency: 数据频率 (daily, 1min, 5min)
            **kwargs: 其他参数
            
        Returns:
            股票数据，失败返回None
        """
        try:
            self._logger.info(f"获取股票数据: {symbol}, {start_date} to {end_date}")
            # 通过统一下载接口获取数据
            result = self.unified_download(
                symbols=[symbol],
                data_type="stock",
                **kwargs
            )
            return result if result else None
        except Exception as e:
            self._logger.error(f"获取股票数据失败: {e}")
            return None

    def get_financial_data(
        self,
        symbol: str,
        report_type: str = "annual",
        **kwargs
    ) -> Any | None:
        """获取财务数据
        
        Args:
            symbol: 股票代码
            report_type: 报告类型 (annual, quarterly)
            **kwargs: 其他参数
            
        Returns:
            财务数据，失败返回None
        """
        try:
            self._logger.info(f"获取财务数据: {symbol}, {report_type}")
            # 通过统一下载接口获取财务数据
            result = self.unified_download(
                symbols=[symbol],
                data_type="financial",
                **kwargs
            )
            return result if result else None
        except Exception as e:
            self._logger.error(f"获取财务数据失败: {e}")
            return None

    def get_technical_indicators(
        self,
        symbol: str,
        indicator_type: str,
        period: int,
        **kwargs
    ) -> Any | None:
        """获取技术指标数�?        
        Args:
            symbol: 股票代码
            indicator_type: 指标类型 (sma, ema, rsi, etc.)
            period: 计算周期
            **kwargs: 其他参数
            
        Returns:
            技术指标数据，失败返回None
        """
        try:
            self._logger.info(f"获取技术指�? {symbol}, {indicator_type}, period={period}")
            # 通过统一下载接口获取指标数据
            result = self.unified_download(
                symbols=[symbol],
                data_type="indicators",
                **kwargs
            )
            return result if result else None
        except Exception as e:
            self._logger.error(f"获取技术指标失�? {e}")
            return None

    def batch_get_data(
        self,
        symbols: list[str],
        data_types: list[str],
        start_date: str | datetime,
        end_date: str | datetime,
        **kwargs
    ) -> dict[str, Any]:
        """批量获取数据
        
        Args:
            symbols: 股票代码列表
            data_types: 数据类型列表
            start_date: 开始日�?            end_date: 结束日期
            **kwargs: 其他参数
            
        Returns:
            批量数据结果字典
        """
        try:
            self._logger.info(f"批量获取数据: {len(symbols)} symbols, {data_types}")
            results = {}
            
            for data_type in data_types:
                result = self.unified_download(
                    symbols=symbols,
                    data_type=data_type,
                    **kwargs
                )
                results[data_type] = result
                
            return results
        except Exception as e:
            self._logger.error(f"批量获取数据失败: {e}")
            return {}

    def validate_data(self, data: Any, data_type: str) -> bool:
        """验证数据有效�?        
        Args:
            data: 待验证数�?            data_type: 数据类型
            
        Returns:
            是否有效
        """
        try:
            if data is None:
                return False
            
            # 基本验证逻辑
            if data_type in ["stock", "financial", "indicators"]:
                # 检查数据是否为�?                if hasattr(data, '__len__') and len(data) == 0:
                    return False
                return True
            
            return True
        except Exception as e:
            self._logger.error(f"数据验证失败: {e}")
            return False

    def clear_cache(self, cache_key: str | None = None) -> bool:
        """清理缓存
        
        Args:
            cache_key: 缓存键，None表示清理所有缓�?            
        Returns:
            是否清理成功
        """
        try:
            self._logger.info(f"清理缓存: {cache_key or 'all'}")
            # 重置缓存统计
            self._cache_stats = {"hits": 0, "misses": 0, "total_requests": 0}
            return True
        except Exception as e:
            self._logger.error(f"清理缓存失败: {e}")
            return False

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息
        
        Returns:
            缓存统计信息字典
        """
        return {
            "cache_stats": self._cache_stats.copy(),
            "download_status": self._download_status.copy(),
            "last_check": self._get_current_timestamp(),
        }

    # === 原有接口方法保持不变 ===

    def unified_download(
        self,
        symbols: list[str] | None = None,
        dry_run: bool = False,
        use_full_market: bool = False,
        data_type: str | None = None,
    ) -> bool | dict:
        """触发统一数据下载
        
        通过命令总线分发统一下载命令，实现数据下载操�?        
        Args:
            symbols: 股票代码列表，None表示使用默认设置
            dry_run: 是否试运行模�?            use_full_market: 是否使用全市场数�?            data_type: 数据类型，None表示使用默认类型
            
        Returns:
            下载结果，成功时返回True或字典，失败时返回False
            
        Raises:
            DataAccessError: 数据访问失败时抛�?        """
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
            
            # 更新下载状�?            self._download_status["last_unified"] = {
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
        """触发资金缺口数据下载
        
        通过命令总线分发资金缺口下载命令，实现缺口数据下载操�?        
        Args:
            gaps: 缺口数据字典，包含需要下载的缺口信息
            
        Returns:
            下载是否成功
            
        Raises:
            DataAccessError: 数据访问失败时抛�?        """
        self._logger.info(f"开始资金缺口数据下�? gaps={len(gaps)} 个缺�?)
        
        try:
            # 创建资金缺口下载命令
            command = create_fund_gap_download_command(gaps=gaps)
            
            # 通过命令总线分发命令
            result = self._command_bus.dispatch(command)
            
            # 更新下载状�?            self._download_status["last_fund_gap"] = {
                "gaps_count": len(gaps),
                "result": result,
                "timestamp": self._get_current_timestamp(),
            }
            
            self._logger.info(f"资金缺口数据下载完成: result={result}")
            return result
            
        except Exception as e:
            error_msg = f"资金缺口数据下载失败: {str(e)}"
            self._logger.error(error_msg)
            raise DataAccessError(error_msg) from e

    def get_download_status(self) -> dict:
        """获取数据下载状�?        
        Returns:
            下载状态信息字典，包含最近的操作记录
        """
        return {
            "facade_status": "active",
            "command_bus_registered": True,
            "last_operations": self._download_status.copy(),
            "supported_operations": ["unified_download", "fund_gap_download"],
        }

    def _get_current_timestamp(self) -> str:
        """获取当前时间�?        
        Returns:
            ISO 格式的时间戳字符�?        """
        from datetime import datetime
        return datetime.now().isoformat()

    def health_check(self) -> dict:
        """健康检�?        
        Returns:
            健康状态信息字�?        """
        try:
            # 检查命令总线注册状�?            from zservices.orchestration.commands.data_download_commands import (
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
            self._logger.error(f"健康检查失�? {str(e)}")
            return {
                "status": "unhealthy",
                "error": str(e),
                "last_check": self._get_current_timestamp(),
            }


# 工厂函数
def create_data_access_facade(command_bus: ICommandBus) -> DataAccessFacadeImpl:
    """创建数据访问门面
    
    Args:
        command_bus: 命令总线实例
        
    Returns:
        数据访问门面实现实例
    """
    return DataAccessFacadeImpl(command_bus)
