import contextlib
import logging
import threading
from datetime import datetime
from queue import Empty, Queue

logger = logging.getLogger(__name__)


class SystemStatus:
    def __init__(self):
        self.is_running = False
        self.active_strategy = "trader_stable"  # 默认策略
        # 增强的数据加载状态, 支持更细粒度的进度跟踪
        self.data_loading_status = {
            "status": "idle",  # idle, running, completed, failed, paused
            "progress": 0,  # 总体进度百分比 (0-100)
            "message": "",  # 状态消息
            # 新增: 细粒度进度跟踪
            "total_stocks": 0,  # 总股票数
            "completed_stocks": 0,  # 已完成股票数
            "current_stock": "",  # 当前处理的股票
            "total_trading_days": 0,  # 总交易日数
            "completed_trading_days": 0,  # 已完成交易日数
            "current_date": "",  # 当前处理日期
            "data_type": "",  # 数据类型: historical/incremental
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
        self.data_loading_status.update(
            {"status": status, "progress": progress, "message": message}
        )
        for key, value in kwargs.items():
            if key in self.data_loading_status:
                self.data_loading_status[key] = value
        self.update()
        logger.info(f"数据加载状态更新为: {status}, 进度: {progress}%, 消息: {message}")
        if self.data_loading_status.get("total_stocks", 0) > 0:
            logger.info(
                f"股票进度: {self.data_loading_status['completed_stocks']}/"
                f"{self.data_loading_status['total_stocks']}"
            )
            if self.data_loading_status.get("total_trading_days", 0) > 0:
                logger.info(
                    f"交易日进度: {self.data_loading_status['completed_trading_days']}/"
                    f"{self.data_loading_status['total_trading_days']}"
                )

    def update_data_loading_progress(
        self,
        total_stocks=None,
        completed_stocks=None,
        current_stock=None,
        total_trading_days=None,
        completed_trading_days=None,
        current_date=None,
        download_speed=None,
        estimated_time_remaining=None,
        error_count=None,
        last_error=None,
    ):
        updates = {}
        if total_stocks is not None:
            updates["total_stocks"] = max(0, total_stocks)
        if completed_stocks is not None:
            updates["completed_stocks"] = min(
                max(completed_stocks, self.data_loading_status["completed_stocks"]),
                self.data_loading_status["total_stocks"],
            )
        if current_stock is not None:
            updates["current_stock"] = current_stock
        if total_trading_days is not None:
            updates["total_trading_days"] = max(0, total_trading_days)
        if completed_trading_days is not None:
            updates["completed_trading_days"] = min(
                max(
                    completed_trading_days,
                    self.data_loading_status["completed_trading_days"],
                ),
                self.data_loading_status["total_trading_days"],
            )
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

        if (total_stocks := self.data_loading_status["total_stocks"]) > 0:
            progress = (self.data_loading_status["completed_stocks"] / total_stocks) * 100
            updates["progress"] = min(max(progress, self.data_loading_status["progress"]), 100)

        self.data_loading_status.update(updates)
        self.update()
        logger.debug(f"数据加载进度更新: {updates}")

    def set_data_loading_breakpoint(self, resume_date, resume_stock_index, additional_info=None):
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
        self.data_loading_status["has_breakpoint"] = False
        self.data_loading_status["breakpoint_info"] = {
            "resume_date": "",
            "resume_stock_index": 0,
            "last_saved_time": "",
        }
        self.update()
        logger.info("已清除数据加载断点")

    def get_status(self, status_key: str):
        """通用状态获取方法
        Args:
            status_key: 状态键名, 支持:
                - 'data_loading_progress' 或 'data_loading': 数据加载状态
                - 'backtest_progress' 或 'backtest': 回测状态
                - 'trading_progress' 或 'trading': 交易状态
                - 'model_training_progress' 或 'model_training': 模型训练状态
                - 'news_loading_progress': 新闻加载状态（兼容）
        Returns:
            对应的状态字典副本, 如果键名不存在返回None
        """
        status_map = {
            "data_loading_progress": self.data_loading_status,
            "data_loading": self.data_loading_status,
            "backtest_progress": self.backtest_status,
            "backtest": self.backtest_status,
            "trading_progress": self.trading_status,
            "trading": self.trading_status,
            "model_training_progress": self.model_training_status,
            "model_training": self.model_training_status,
            # 兼容新闻下载状态查询（返回数据加载状态）
            "news_loading_progress": self.data_loading_status,
        }
        status = status_map.get(status_key)
        return status.copy() if status else None

    def get_data_loading_status(self):
        return self.data_loading_status.copy()

    def get_backtest_status(self):
        return self.backtest_status.copy()

    def get_trading_status(self):
        return self.trading_status.copy()

    def get_model_training_status(self):
        return self.model_training_status.copy()

    def get_all_status(self):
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
        self.trading_status = {
            "status": status,
            "active_positions": active_positions,
            "message": message,
        }
        self.update()
        logger.info(f"交易状态更新为: {status}, 持仓数量: {active_positions}, 消息: {message}")

    def set_model_training_status(self, status, progress=0, message=""):
        self.model_training_status = {
            "status": status,
            "progress": progress,
            "message": message,
        }
        self.update()
        logger.info(f"模型训练状态更新为: {status}, 进度: {progress}%, 消息: {message}")

    def update_status(self, status_type: str, status_data=None, **kwargs):
        """通用状态更新方法
        Args:
            status_type: 状态类型, 如 'data_loading', 'trading', 'backtest' 等
            status_data: 状态数据字典（可选）
            **kwargs: 状态相关的参数（当status_data为None时使用）
        """
        # 如果传递了status_data字典, 使用它; 否则使用kwargs
        if status_data is not None:
            data = status_data
        else:
            data = kwargs

        if status_type == "data_loading":
            self.set_data_loading_status(
                data.get("status", "unknown"),
                data.get("progress", 0.0),
                data.get("message", ""),
            )
        elif status_type == "trading":
            self.set_trading_status(
                data.get("status", "unknown"),
                data.get("active_positions", 0),
                data.get("message", ""),
            )
        elif status_type == "backtest":
            self.set_backtest_status(
                data.get("status", "unknown"),
                data.get("progress", 0.0),
                data.get("message", ""),
            )
        elif status_type == "model_training":
            self.set_model_training_status(
                data.get("status", "unknown"),
                data.get("progress", 0.0),
                data.get("message", ""),
            )
        else:
            # 对于未知状态类型, 创建通用状态字典
            status_dict = {
                "status": data.get("status", "unknown"),
                "progress": data.get("progress", 0.0),
                "message": data.get("message", ""),
                "timestamp": datetime.now(),
                **{k: v for k, v in data.items() if k not in ["status", "progress", "message"]},
            }
            setattr(self, f"{status_type}_status", status_dict)
        self.update()


class TaskManager:
    def __init__(self, system_status, incremental_update_service=None, worker_count=4):
        self.task_queue = Queue()
        self.worker_threads = []
        self.system_status = system_status
        self.incremental_update_service = incremental_update_service
        self.max_workers = worker_count  # 默认工作线程数
        self._stop_event = threading.Event()
        self._started = False
        self._lock = threading.Lock()
        logger.info("TaskManager初始化完成")

    def start(self):
        with self._lock:
            if self._started:
                logger.info("TaskManager已启动, 跳过重复启动请求")
                return

            if self._stop_event.is_set():
                self._stop_event = threading.Event()

            self.worker_threads = [t for t in self.worker_threads if t.is_alive()]
            if self.worker_threads:
                logger.warning(f"发现仍存活的工作线程 {len(self.worker_threads)} 个, 将继续复用")

            for _ in range(self.max_workers - len(self.worker_threads)):
                worker = threading.Thread(target=self._worker)
                worker.daemon = True
                worker.start()
                self.worker_threads.append(worker)

            self._started = True
            logger.info(f"任务管理器已启动, 共 {len(self.worker_threads)} 个工作线程")

    def stop(self):
        logger.info("开始停止所有工作线程")
        with self._lock:
            if not self._started and not self.worker_threads:
                logger.info("TaskManager未启动或无活动线程, 跳过停止")
                return

            self._stop_event.set()
            for worker in self.worker_threads:
                with contextlib.suppress(Exception):
                    worker.join(timeout=5)

            self.worker_threads = []
            self._started = False
            self._stop_event = threading.Event()
            logger.info("已停止所有工作线程并重置状态")

    def add_task(self, task_type, **kwargs):
        logger.info(f"添加任务: {task_type}")
        self.task_queue.put((task_type, kwargs))
        return True

    def _worker(self):
        while not self._stop_event.is_set():
            try:
                task_type, kwargs = self.task_queue.get(timeout=1)
                self.execute_task(task_type, **kwargs)
                self.task_queue.task_done()
            except Empty:
                continue
            except Exception as e:
                logger.error(f"任务执行失败: {e}")

    def execute_task(self, task_type, **kwargs):
        """执行具体的任务逻辑"""
        logger.info(f"Executing task: {task_type} with args: {kwargs}")
        try:
            if task_type == "batch_data_loading":
                # 批量数据加载任务
                self._execute_batch_data_loading(**kwargs)
            elif task_type == "incremental_update":
                # 增量更新任务
                self._execute_incremental_update(**kwargs)
            else:
                logger.warning(f"未识别的任务类型: {task_type}")
        except Exception as e:
            logger.error(f"任务执行失败 [{task_type}]: {e}")
            raise

    def _execute_batch_data_loading(self, **kwargs):
        """执行批量数据加载任务"""
        from trad_data.loader.data_loader import DataLoader

        # 提取任务参数
        symbols = kwargs.get("symbols", [])
        start_date = kwargs.get("start_date")
        end_date = kwargs.get("end_date")
        batch_size = kwargs.get("batch_size", 50)
        max_workers = kwargs.get("max_workers", 4)

        if not symbols:
            logger.warning("批量数据加载任务: 股票代码列表为空")
            return

        # 更新系统状态
        self.system_status.set_data_loading_status(
            "running",
            progress=0,
            message=f"开始批量加载 {len(symbols)} 只股票数据",
            total_stocks=len(symbols),
            completed_stocks=0,
        )

        # 定义进度回调函数
        def progress_callback(completed_count, total_count, current_symbol):
            """进度回调函数, 更新系统状态"""
            progress = (completed_count / total_count) * 100 if total_count > 0 else 0
            self.system_status.update_data_loading_progress(
                completed_stocks=completed_count, current_stock=current_symbol
            )
            self.system_status.set_data_loading_status(
                "running",
                progress=progress,
                message=f"正在加载股票数据 ({completed_count}/{total_count})",
            )

        try:
            # 初始化数据加载器
            data_loader = DataLoader.get_instance()
            # 执行批量加载, 传递进度回调
            results = data_loader.batch_load_stock_data(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                batch_size=batch_size,
                max_workers=max_workers,
                progress_callback=progress_callback,
            )

            # 更新完成状态
            success_rate = (results["success_count"] / results["total_symbols"]) * 100
            self.system_status.set_data_loading_status(
                "completed",
                progress=100,
                message=(
                    f"批量加载完成: {results['success_count']}/"
                    f"{results['total_symbols']} 只股票 "
                    f"(成功率: {success_rate:.1f}%)"
                ),
            )
            logger.info(f"批量数据加载任务完成: {results}")

        except Exception as e:
            self.system_status.set_data_loading_status(
                "error", progress=0, message=f"批量加载失败: {str(e)}"
            )
            raise

    def _execute_incremental_update(self, **kwargs):
        """执行增量更新任务"""
        logger.info("执行增量更新任务")
        # 这里可以添加增量更新的具体逻辑
        pass


# 服务初始化函数
def initialize_services(service_container=None, skip_services=None):
    from config import get_config
    from core.services.incremental_update_service import IncrementalUpdateService

    # DataSourceManager已废弃, 使用统一数据管理器
    # from trad_data.loader.data_source_manager import DataSourceManager
    from core.unified_data_manager import get_unified_data_manager
    from trad_data.data_cache import DataCache

    if skip_services is None:
        skip_services = []

    try:
        # 使用单例模式获取 ConfigManager 实例
        config = get_config()

        # 优先从服务容器获取已存在的服务实例, 避免重复创建
        if service_container and service_container.has("system_status"):
            system_status = service_container._services["system_status"]
        else:
            system_status = SystemStatus()

        if service_container and service_container.has("data_source_manager"):
            data_source_manager = service_container._services["data_source_manager"]
        else:
            data_source_manager = get_unified_data_manager()

        if service_container and service_container.has("data_cache"):
            data_cache = service_container._services["data_cache"]
        else:
            # 正确初始化 DataCache, 传入 config 而不是 data_cache_config
            data_cache = DataCache(config=config)

        incremental_update_service = None
        if "incremental_update_service" not in skip_services:
            if service_container and service_container.has("incremental_update_service"):
                incremental_update_service = service_container._services[
                    "incremental_update_service"
                ]
            else:
                incremental_update_service = IncrementalUpdateService(
                    config, system_status, data_source_manager, data_cache
                )

        if service_container and service_container.has("task_manager"):
            task_manager = service_container._services["task_manager"]
        else:
            task_manager = TaskManager(system_status, incremental_update_service)

        if service_container:
            # 注册服务到容器, 移除 overwrite 参数
            # ConfigManager已废弃, 不再注册
            # if not service_container.has("config_manager"):
            #     service_container.register("config_manager", cm)
            if not service_container.has("config"):
                service_container.register("config", config)
            if not service_container.has("system_status"):
                service_container.register("system_status", system_status)
            if not service_container.has("data_source_manager"):
                service_container.register("data_source_manager", data_source_manager)
            if not service_container.has("data_cache"):
                service_container.register("data_cache", data_cache)
            if incremental_update_service and not service_container.has(
                "incremental_update_service"
            ):
                service_container.register("incremental_update_service", incremental_update_service)
            if not service_container.has("task_manager"):
                service_container.register("task_manager", task_manager)

        logger.info("服务初始化完成")
        return {
            "config": config,
            "system_status": system_status,
            "data_source_manager": data_source_manager,
            "data_cache": data_cache,
            "incremental_update_service": incremental_update_service,
            "task_manager": task_manager,
        }

    except Exception as e:
        logger.error(f"服务初始化失败: {e}")
        raise
