import contextlib
import logging
import os
import threading

from datetime import datetime, timedelta
from queue import Queue

from core.audit import audit_logger, generate_trace_id

# 导入自定义异常类
from core.exceptions import convert_exception

# 设置系统默认编码为UTF-8
# sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
# sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')
# locale.setlocale(locale.LC_ALL, 'zh_CN.UTF-8')

# 配置日志


class SystemStatus:
    def __init__(self):
        self.is_running = False
        self.active_strategy = "trader_stable"  # 默认策略
        # 增强的数据加载状态，支持更细粒度的进度跟踪
        self.data_loading_status = {
"status": "idle",  # idle, running, completed, failed, paused
"progress": 0,  # 总体进度百分比 (0-100)
"message": "",  # 状态消息
            # 新增：细粒度进度跟踪
"total_stocks": 0,  # 总股票数
"completed_stocks": 0,  # 已完成股票数
"current_stock": "",  # 当前处理的股票
"total_trading_days": 0,  # 总交易日数
"completed_trading_days": 0,  # 已完成交易日数
"current_date": "",  # 当前处理日期
"data_type": "",  # 数据类型：historical/incremental
"start_date": "",  # 开始日期
"end_date": "",  # 结束日期
"estimated_time_remaining": 0,  # 预估剩余时间（秒）
"download_speed": 0,  # 下载速度（记录/秒）
"has_breakpoint": False,  # 是否存在断点
"breakpoint_info": {  # 断点信息
"resume_date": "",
"resume_stock_index": 0,
"last_saved_time": "",
},
"error_count": 0,  # 错误次数
"retry_count": 0,  # 重试次数
"last_error": "",  # 最后错误信息
}
    self.backtest_status = {"status": "idle", "progress": 0, "message": ""}
    self.trading_status = {"status": "idle", "active_positions": 0, "message": ""}
    self.model_training_status = {"status": "idle", "progress": 0, "message": ""}
    self.last_updated = datetime.now()

    def update(self):
        self.last_updated = datetime.now()

        def set_data_loading_status(self, status, progress=0, message="", **kwargs):
"""
    pass
设置数据加载状态，支持更细粒度的参数

Args:
status: 状态 (idle, running, completed, failed, paused)
progress: 总体进度百分比 (0-100)
message: 状态消息
**kwargs: 其他细粒度参数
"""
self.data_loading_status.update({"status": status, "progress": progress, "message": message})

                # 更新细粒度字段
                for key, value in kwargs.items():
                    if key in self.data_loading_status:
                        self.data_loading_status[key] = value

self.update()
logger.info(f"数据加载状态更新为: {status}, 进度: {progress}%, 消息: {message}")

                        # 记录详细进度信息
                        if self.data_loading_status.get("total_stocks", 0) > 0:
logger.info(
f"股票进度: {self.data_loading_status['completed_stocks']}/{self.data_loading_status['total_stocks']}"
)
                            if self.data_loading_status.get("total_trading_days", 0) > 0:
logger.info(
f"交易日进度: {self.data_loading_status['completed_trading_days']}/{self.data_loading_status['total_trading_days']}"
)

                                def update_data_loading_progress(
self,
"""
更新数据加载的细粒度进度信息 - 确保状态同步和原子性
"""

                                        if completed_stocks is not None:
                                            # 确保已下载数量只增不减，且不超过总数
                                            if current_stock is not None:
                                                updates["current_stock"] = current_stock
                                                if completed_trading_days is not None:
                                                    # 确保已处理交易日数只增不减
                                                    if current_date is not None:
                                                        updates["current_date"] = current_date
                                                        if download_speed is not None:
                                                            updates["download_speed"] = download_speed
                                                            if estimated_time_remaining is not None:
                                                                updates["estimated_time_remaining"] = estimated_time_remaining
                                                                if error_count is not None:
                                                                    updates["error_count"] = error_count
                                                                    if last_error is not None:
                                                                        updates["last_error"] = last_error

                                                                        # 计算总体进度 - 简化为仅基于股票的进度计算
                                                                        if total_stocks > 0:
                                                                            # 基于股票数量的简单进度计算

                                                                            # 确保进度只增不减，且在合理范围内

self.data_loading_status.update(updates)
self.update()
logger.debug(f"数据加载进度更新: {updates}")

                                                                            def set_data_loading_breakpoint(self, resume_date, resume_stock_index, additional_info=None):
"""
设置数据加载断点信息
"""
                                                                                self.data_loading_status["has_breakpoint"] = True
self.data_loading_status["breakpoint_info"].update(
{
"resume_date": resume_date,
"resume_stock_index": resume_stock_index,
"last_saved_time": datetime.now().isoformat(),
}
)

                                                                                if additional_info:
self.data_loading_status["breakpoint_info"].update(additional_info)

self.update()
                                                                                    logger.info(f"设置数据加载断点: 日期={resume_date}, 股票索引={resume_stock_index}")

                                                                                    def clear_data_loading_breakpoint(self):
"""
清除数据加载断点信息
"""
                                                                                        self.data_loading_status["has_breakpoint"] = False
                                                                                        self.data_loading_status["breakpoint_info"] = {
"resume_date": "",
"resume_stock_index": 0,
"last_saved_time": "",
}
self.update()
logger.info("已清除数据加载断点")

                                                                                        def get_data_loading_status(self):
"""
获取当前数据加载状态

Returns:
dict: 数据加载状态信息
"""
return self.data_loading_status.copy()

                                                                                                def get_backtest_status(self):
"""
获取当前回测状态

Returns:
dict: 回测状态信息
"""
return self.backtest_status.copy()

                                                                                                        def get_trading_status(self):
"""
获取当前交易状态

Returns:
dict: 交易状态信息
"""
return self.trading_status.copy()

                                                                                                                def get_model_training_status(self):
"""
获取当前模型训练状态

Returns:
dict: 模型训练状态信息
"""
return self.model_training_status.copy()

                                                                                                                        def get_all_status(self):
"""
获取所有状态信息

Returns:
dict: 包含所有状态的字典
"""
return {
"data_loading": self.get_data_loading_status(),
"backtest": self.get_backtest_status(),
"trading": self.get_trading_status(),
"model_training": self.get_model_training_status(),
"last_updated": self.last_updated.isoformat(),
"is_running": self.is_running,
"active_strategy": self.active_strategy,
}

                                                                                                                                def set_backtest_status(self, status, progress=0, message=""):
                                                                                                                                    self.backtest_status = {"status": status, "progress": progress, "message": message}
self.update()
logger.info(f"回测状态更新为: {status}, 进度: {progress}%, 消息: {message}")

                                                                                                                                    def set_trading_status(self, status, active_positions=0, message=""):
                                                                                                                                        self.trading_status = {"status": status, "active_positions": active_positions, "message": message}
self.update()
logger.info(f"交易状态更新为: {status}, 持仓数量: {active_positions}, 消息: {message}")

                                                                                                                                        def set_model_training_status(self, status, progress=0, message=""):
                                                                                                                                            self.model_training_status = {"status": status, "progress": progress, "message": message}
self.update()
logger.info(f"模型训练状态更新为: {status}, 进度: {progress}%, 消息: {message}")


                                                                                                                                            class TaskManager:
                                                                                                                                                def __init__(self, system_status, incremental_update_service=None):
                                                                                                                                                    self.task_queue = Queue()
                                                                                                                                                    self.worker_threads = []
                                                                                                                                                    self.system_status = system_status
                                                                                                                                                    self.incremental_update_service = incremental_update_service
                                                                                                                                                    self.max_workers = 4  # 默认工作线程数
                                                                                                                                                    self._stop_event = threading.Event()
                                                                                                                                                    # 幂等启动相关：增加启动标志与并发锁，防止重复创建线程
                                                                                                                                                    self._started = False
                                                                                                                                                    self._lock = threading.Lock()
logger.info("TaskManager初始化完成")

                                                                                                                                                    def start(self):
                                                                                                                                                        # 幂等启动：若已启动直接返回
                                                                                                                                                        with self._lock:
                                                                                                                                                            if self._started:
logger.info("TaskManager已启动，跳过重复启动请求")
return
                                                                                                                                                                # 确保停止事件为未触发状态（stop后会重置）
                                                                                                                                                                if self._stop_event.is_set():
                                                                                                                                                                    self._stop_event = threading.Event()
                                                                                                                                                                    # 清理历史线程引用（stop后会清空，这里双保险）
                                                                                                                                                                    self.worker_threads = [t for t in self.worker_threads if t.is_alive()]
                                                                                                                                                                    if self.worker_threads:
logger.warning(f"发现仍存活的工作线程 {len(self.worker_threads)} 个，将继续复用")
                                                                                                                                                                        # 创建缺失的工作线程
worker.start()
self.worker_threads.append(worker)
                                                                                                                                                                            self._started = True
logger.info(f"任务管理器已启动，共 {len(self.worker_threads)} 个工作线程")

                                                                                                                                                                            def stop(self):
logger.info("开始停止所有工作线程")
                                                                                                                                                                                with self._lock:
                                                                                                                                                                                    if not self._started and not self.worker_threads:
logger.info("TaskManager未启动或无活动线程，跳过停止")
return
self._stop_event.set()
                                                                                                                                                                                        # 优雅关闭线程
                                                                                                                                                                                        for worker in self.worker_threads:
                                                                                                                                                                                            with contextlib.suppress(Exception):
                                                                                                                                                                                                worker.join(timeout=5)
                                                                                                                                                                                                # 重置状态以便后续可再次启动
                                                                                                                                                                                                self.worker_threads = []
                                                                                                                                                                                                self._started = False
                                                                                                                                                                                                self._stop_event = threading.Event()
logger.info("已停止所有工作线程并重置状态")

                                                                                                                                                                                                def add_task(self, task_type, **kwargs):
logger.info(f"添加任务: {task_type}")
return True

                                                                                                                                                                                                    def _worker(self):
from queue import Empty

                                                                                                                                                                                                        while not self._stop_event.is_set():
                                                                                                                                                                                                            with contextlib.suppress(Exception):
                                                                                                                                                                                                                # 原始try块中的代码
                                                                                                                                                                                                                if service_container and not service_container.has("task_manager"):
                                                                                                                                                                                                                    service_container.register("task_manager", task_manager, overwrite=False)

return {
"config_manager": cm,
"config": config,
"system_status": system_status,
"data_source_manager": data_source_manager,
"data_cache": data_cache,
"incremental_update_service": incremental_update_service,
"task_manager": task_manager,
}

                                                                                                                                                                                                        except Exception as e:
logger.error(f"任务启动失败: {e}")
return True
