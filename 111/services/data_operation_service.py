#!/usr/bin/env python3
"""
统一数据操作服务

整合 trigger_unified_download.py 和数据管理页面的重复功能，
提供统一的数据获取、更新和管理接口。

功能特性：
- 批量数据获取
- 并发控制
- 断点续传
- 进度跟踪
- 错误处理
- 智能决策（全量/增量）
- 数据状态检查
- Dry-run 模式支持
"""

import logging

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from core.base.unified_base_manager import UnifiedBaseManager
from core.data_manager_factory import get_loader
from core.system_status import SystemStatus, TaskManager

# DataSourceManager已废弃，使用统一数据管理器
# from trad_data.loader.data_source_manager import DataSourceManager
from core.unified_data_manager import EnhancedDataManager, get_enhanced_data_manager
from trad_data.stock_pool_manager import StockPoolManager
from ui.utils.data_status_checker import DataStatusChecker

if TYPE_CHECKING:
    from trad_data.loader.base_loader import BaseLoader as DataLoader
else:
    DataLoader = Any  # 运行时使用Any类型

logger = logging.getLogger(__name__)


class DataOperationService(UnifiedBaseManager):
    """
    统一数据操作服务类

    提供数据获取、更新、状态检查等核心功能，
    支持Web界面和命令行两种调用方式。
    继承BaseManager以统一配置管理和初始化模式。
    """

    def _initialize(self, **kwargs) -> None:
        """
        数据操作服务特定的初始化逻辑

        Args:
            **kwargs: 其他初始化参数
        """
        self.system_status = SystemStatus()

        # 从配置中获取数据目录
        data_dir = self.get_config_value("data_dir", "data")
        self.data_status_checker = DataStatusChecker(data_dir, self.config_manager)
        self.task_manager: Optional[TaskManager] = None

        # 组件实例缓存
        self._dsm: Optional[EnhancedDataManager] = None
        self._spm: Optional[StockPoolManager] = None
        self._data_loader: Optional[DataLoader] = None

        self.logger.info("数据操作服务初始化完成")

    def _initialize_components(self) -> Tuple[EnhancedDataManager, StockPoolManager, DataLoader]:
        """
        初始化核心组件（延迟初始化模式）

        Returns:
            Tuple[EnhancedDataManager, StockPoolManager, DataLoader]: 初始化的组件实例
        """
        if not self._dsm:
            self._dsm = get_enhanced_data_manager()
            self._spm = StockPoolManager(self.config_manager)
            self._data_loader = get_loader(singleton=True, source='local')  # 使用本地数据源

            # 双向注入，避免 _data_loader 未初始化
            self._dsm.set_data_loader(self._data_loader)
            self._spm.set_data_loader(self._data_loader)

            logger.debug("核心组件初始化完成")

        return self._dsm, self._spm, self._data_loader

    def _ensure_task_manager(self) -> TaskManager:
        """
        确保任务管理器已初始化并启动

        Returns:
            TaskManager: 任务管理器实例
        """
        if not self.task_manager:
            self.task_manager = TaskManager(self.system_status)
            self.task_manager.start()
            logger.debug("任务管理器启动完成")

        return self.task_manager

    def check_data_status(self) -> Dict[str, Any]:
        """
        检查当前数据状态

        Returns:
            Dict[str, Any]: 数据状态信息
        """
        try:
            status = self.data_status_checker.check()
            logger.info(f"数据状态检查完成: {status.get('message', '未知状态')}")
            return status
        except Exception as e:
            logger.error(f"数据状态检查失败: {e}")
            return {"has_data": False, "message": f"状态检查失败: {str(e)}", "latest_date": None, "error": str(e)}

    def get_stock_symbols(self) -> List[str]:
        """
        获取股票代码列表

        Returns:
            List[str]: 股票代码列表
        """
        try:
            _, spm, _ = self._initialize_components()
            all_stocks = spm.get_stock_pool()

            if all_stocks.empty:
                logger.warning("获取到的股票池为空")
                return []

            symbols = all_stocks["code"].tolist()
            logger.info(f"获取股票代码列表成功: {len(symbols)} 只股票")
            return symbols

        except Exception as e:
            logger.error(f"获取股票代码列表失败: {e}")
            return []

    def trigger_full_load_async(self, years: int = 3) -> bool:
        """
        触发异步全量数据加载

        Args:
            years: 获取数据的年数，默认3年

        Returns:
            bool: 是否成功启动任务
        """
        try:
            logger.info(f"开始触发{years}年全量数据加载")

            # 初始化组件
            dsm, spm, data_loader = self._initialize_components()
            task_manager = self._ensure_task_manager()

            # 获取股票池
            symbols = self.get_stock_symbols()
            if not symbols:
                logger.error("无法获取股票列表")
                return False

            # 计算时间范围
            today = datetime.now()
            start_date = (today - timedelta(days=years * 365)).strftime("%Y-%m-%d")
            end_date = today.strftime("%Y-%m-%d")

            # 添加批量数据加载任务
            task_manager.add_task(
                "batch_data_loading",
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
            )

            logger.info(f"全量数据加载任务已启动: {len(symbols)}只股票，{start_date}到{end_date}")
            return True

        except Exception as e:
            logger.error(f"全量数据加载失败: {e}")
            return False

    def trigger_incremental_update_async(self, data_status: Optional[Dict[str, Any]] = None) -> bool:
        """
        触发异步增量数据更新

        Args:
            data_status: 数据状态信息，如果为None则自动检查

        Returns:
            bool: 是否成功启动任务
        """
        try:
            logger.info("开始触发增量数据更新")

            # 获取数据状态
            if not data_status:
                data_status = self.check_data_status()

            latest_date_str = data_status.get("latest_date")
            if not latest_date_str:
                logger.error("无法确定最新数据日期，请考虑全量更新")
                return False

            # 检查是否需要更新
            latest_date = datetime.strptime(latest_date_str, "%Y-%m-%d")
            today = datetime.now()

            if latest_date.date() >= today.date():
                logger.info("数据已是最新，无需更新")
                return True

            # 计算增量更新时间范围
            start_date = (latest_date + timedelta(days=1)).strftime("%Y-%m-%d")
            end_date = today.strftime("%Y-%m-%d")

            # 初始化组件
            dsm, spm, data_loader = self._initialize_components()
            task_manager = self._ensure_task_manager()

            # 获取股票池
            symbols = self.get_stock_symbols()
            if not symbols:
                logger.error("无法获取股票列表")
                return False

            # 添加增量更新任务
            task_manager.add_task(
                "batch_data_loading",
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
            )

            logger.info(f"增量数据更新任务已启动: {len(symbols)}只股票，{start_date}到{end_date}")
            return True

        except Exception as e:
            logger.error(f"增量数据更新失败: {e}")
            return False

    def trigger_unified_download(self, dry_run: bool = False) -> Dict[str, Any]:
        """
        统一触发数据下载（智能决策）

        根据当前数据状态自动决定执行全量加载还是增量更新

        Args:
            dry_run: 是否为预演模式，仅返回计划不执行

        Returns:
            Dict[str, Any]: 执行结果信息
        """
        try:
            logger.info("开始统一数据下载触发")

            # 检查数据状态
            data_status = self.check_data_status()

            result = {
                "success": False,
                "action": "unknown",
                "message": "",
                "data_status": data_status,
                "dry_run": dry_run,
            }

            # 智能决策逻辑
            if not data_status["has_data"] or "数据不完整" in data_status["message"]:
                action = "full_load"
                message = "触发全量3年数据加载"

                if dry_run:
                    result.update(
                        {
                            "success": True,
                            "action": action,
                            "message": f"计划：{message}（预演模式）",
                            "details": {"years": 3},
                        }
                    )
                else:
                    success = self.trigger_full_load_async()
                    result.update(
                        {"success": success, "action": action, "message": f"{'成功' if success else '失败'}：{message}"}
                    )

            elif "数据滞后" in data_status["message"]:
                action = "incremental_update"
                message = "触发增量数据更新"

                if dry_run:
                    result.update(
                        {
                            "success": True,
                            "action": action,
                            "message": f"计划：{message}（预演模式）",
                            "details": {"from_latest": True},
                        }
                    )
                else:
                    success = self.trigger_incremental_update_async(data_status)
                    result.update(
                        {"success": success, "action": action, "message": f"{'成功' if success else '失败'}：{message}"}
                    )

            else:
                result.update({"success": True, "action": "no_action", "message": "数据已是最新，无需更新"})

            logger.info(f"统一数据下载完成: {result['message']}")
            return result

        except Exception as e:
            logger.error(f"统一数据下载失败: {e}")
            return {
                "success": False,
                "action": "error",
                "message": f"执行失败: {str(e)}",
                "error": str(e),
                "dry_run": dry_run,
            }

    def check_task_status(self) -> Dict[str, Any]:
        """
        检查当前任务状态

        Returns:
            Dict[str, Any]: 任务状态信息
        """
        try:
            status = self.system_status.get_data_loading_status()
            if not status or status.get("status") == "idle":
                return {"has_task": False, "message": "未找到正在运行的数据加载任务"}

            return {
                "has_task": True,
                "status": status.get("status"),
                "progress": status.get("progress", 0),
                "total_stocks": status.get("total_stocks", 0),
                "completed_stocks": status.get("completed_stocks", 0),
                "current_stock": status.get("current_stock", "N/A"),
                "start_date": status.get("start_date"),
                "end_date": status.get("end_date"),
            }

        except Exception as e:
            logger.error(f"检查任务状态失败: {e}")
            return {"has_task": False, "message": f"状态检查失败: {str(e)}", "error": str(e)}

    def stop_task_manager(self) -> None:
        """
        停止任务管理器

        主要用于命令行模式下的资源清理
        """
        if self.task_manager:
            try:
                self.task_manager.stop_worker_pool()
                logger.info("任务管理器已停止")
            except Exception as e:
                logger.error(f"停止任务管理器失败: {e}")
            finally:
                self.task_manager = None

    def __del__(self):
        """
        析构函数，确保资源清理
        """
        self.stop_task_manager()
