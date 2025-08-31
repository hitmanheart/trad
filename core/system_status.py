import logging
import os
import threading

from datetime import datetime, timedelta
from queue import Queue

# 导入自定义异常类
from core.exceptions import convert_exception

# 设置系统默认编码为UTF-8
# sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
# sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')
# locale.setlocale(locale.LC_ALL, 'zh_CN.UTF-8')

# 配置日志
logger = logging.getLogger("system_status")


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
        logger.info("SystemStatus初始化完成")

    def update(self):
        self.last_updated = datetime.now()

    def set_data_loading_status(self, status, progress=0, message="", **kwargs):
        """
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
        completed_stocks=None,
        current_stock=None,
        completed_trading_days=None,
        current_date=None,
        download_speed=None,
        estimated_time_remaining=None,
        error_count=None,
        last_error=None,
    ):
        """
        更新数据加载的细粒度进度信息 - 确保状态同步和原子性
        """
        updates = {}

        if completed_stocks is not None:
            # 确保已下载数量只增不减
            current = self.data_loading_status.get("completed_stocks", 0)
            updates["completed_stocks"] = max(current, completed_stocks)
        if current_stock is not None:
            updates["current_stock"] = current_stock
        if completed_trading_days is not None:
            # 确保已处理交易日数只增不减
            current = self.data_loading_status.get("completed_trading_days", 0)
            updates["completed_trading_days"] = max(current, completed_trading_days)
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

        # 计算总体进度
        total_stocks = self.data_loading_status.get("total_stocks", 0)
        total_days = self.data_loading_status.get("total_trading_days", 0)

        if total_stocks > 0 and total_days > 0:
            # 基于股票和交易日的双重进度计算
            stock_progress = (
                updates.get("completed_stocks", self.data_loading_status.get("completed_stocks", 0)) / total_stocks
            ) * 100
            day_progress = (
                updates.get("completed_trading_days", self.data_loading_status.get("completed_trading_days", 0))
                / total_days
            ) * 100
            # 取平均值作为总体进度
            total_progress = int((stock_progress + day_progress) / 2)
            # 确保进度只增不减
            current_progress = self.data_loading_status.get("progress", 0)
            updates["progress"] = max(current_progress, min(100, max(0, total_progress)))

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
        logger.info("TaskManager初始化完成")

    def start(self):
        for i in range(self.max_workers):
            worker = threading.Thread(target=self._worker, name=f"Worker-{i}")
            worker.daemon = True
            worker.start()
            self.worker_threads.append(worker)
        logger.info(f"启动了 {self.max_workers} 个工作线程")

    def stop(self):
        logger.info("开始停止所有工作线程")
        self._stop_event.set()
        for worker in self.worker_threads:
            worker.join(timeout=5)
        logger.info("已停止所有工作线程")

    def add_task(self, task_type, **kwargs):
        task = {"type": task_type, "kwargs": kwargs}
        self.task_queue.put(task)
        logger.info(f"添加任务: {task_type}")
        return True

    def _worker(self):
        from queue import Empty

        while not self._stop_event.is_set():
            try:
                task = self.task_queue.get(timeout=1)
                self._process_task(task)
                self.task_queue.task_done()
            except Empty:
                # 队列为空，这是正常现象，继续循环
                continue
            except Exception as e:
                if not self._stop_event.is_set():
                    from core.logging.log_config import log_exception

                    log_exception(
                        convert_exception(e), logger, additional_context={"task_queue_size": self.task_queue.qsize()}
                    )

    def _process_task(self, task):
        task_type = task["type"]
        kwargs = task["kwargs"]

        try:
            if task_type == "data_loading":
                self._process_data_loading(**kwargs)
            elif task_type == "batch_data_loading":
                self._process_batch_data_loading(**kwargs)
            elif task_type == "backtest":
                self._process_backtest(**kwargs)
            elif task_type == "model_training":
                self._process_model_training(**kwargs)
            elif task_type == "strategy_execution":
                self._process_strategy_execution(**kwargs)
            else:
                logger.warning(f"未知任务类型: {task_type}")
        except Exception as e:
            from core.logging.log_config import log_exception

            context = {"task_type": task_type, "kwargs": kwargs}

            # 根据任务类型转换为特定异常
            if task_type == "data_loading":
                log_exception(convert_exception(e, error_code=404, additional_details=context), logger)
            elif task_type == "backtest":
                log_exception(convert_exception(e, error_code=502, additional_details=context), logger)
            elif task_type == "model_training":
                log_exception(convert_exception(e, error_code=503, additional_details=context), logger)
            else:
                log_exception(convert_exception(e, additional_details=context), logger)

    def _process_data_loading(self, symbol=None, start_date=None, end_date=None):
        logger.info(f"开始加载数据: {symbol} 从 {start_date} 到 {end_date}")
        self.system_status.set_data_loading_status("running", 0, f"加载 {symbol} 数据")

        try:
            if self.incremental_update_service:
                logger.info("使用 IncrementalUpdateService 加载历史数据...")
                # 注意：load_historical_data 需要一个股票代码列表
                symbols_to_load = [symbol] if symbol else []
                self.incremental_update_service.load_historical_data(
                    symbols=symbols_to_load, start_date=start_date, end_date=end_date
                )
                # 由于加载过程是异步的，这里只标记任务已分派
                self.system_status.set_data_loading_status("running", 5, f"任务已分派给增量服务: {symbol}")
                logger.info(f"已将数据加载任务分派给 IncrementalUpdateService: {symbol}")

            else:
                logger.warning("回退到旧的数据加载逻辑 (IncrementalUpdateService 不可用)")
                # 实现数据加载逻辑
                from config.config_manager import get_config
                from trad_data.data_cache import DataCache
                from trad_data.loader.data_loader import DataLoader

                # 使用DataLoader的单例模式
                data_loader = DataLoader.get_instance()
                data = data_loader.load_stock_daily(symbol, start_date, end_date)

                # 缓存数据
                unified_config = get_config()
                data_cache = DataCache.get_instance(config=unified_config)
                # 使用正确的缓存API保存数据
                data_cache.save_data_to_cache(
                    data=data,
                    data_type="stock",
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    adjust="",  # 使用空值表示无复权
                )

                self.system_status.set_data_loading_status("completed", 100, f"成功加载 {symbol} 数据")
                logger.info(f"成功加载数据: {symbol}, 共 {len(data)} 条记录")
        except Exception as e:
            self.system_status.set_data_loading_status("failed", 0, f"加载失败: {e!s}")
            logger.error(f"加载数据失败: {e}")

    def _process_backtest(
        self, strategy_name=None, symbol=None, start_date=None, end_date=None, initial_capital=None, risk_level=None
    ):
        logger.info(f"开始回测: {strategy_name} 策略, {symbol} 从 {start_date} 到 {end_date}")
        self.system_status.set_backtest_status("running", 0, f"{strategy_name} 策略回测中")

        try:
            # 加载数据
            from backtest.engine.backtest_engine import BacktestEngine
            from config.config_manager import get_config
            from trad_data.data_cache import DataCache
            from trad_data.loader.data_loader import DataLoader

            unified_config = get_config()
            data_cache = DataCache.get_instance(config=unified_config)
            # 先尝试从缓存读取
            data = data_cache.get_cached_data(
                data_type="stock",
                stock_code=symbol,
                start_date=start_date,
                end_date=end_date,
                adjust="",
                source="akshare",
            )

            if data is None:
                # 使用DataLoader的单例模式
                data_loader = DataLoader.get_instance()
                data = data_loader.load_stock_daily(symbol, start_date, end_date)
                data_cache.save_data_to_cache(
                    data_type="stock",
                    stock_code=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    adjust="",
                    data=data,
                    source="akshare",
                )

            # 初始化回测引擎
            backtest_engine = BacktestEngine()

            # 动态加载策略
            strategy_modules = {
                "trader_stable": "strategies.trader_stable",
                "trader_trend": "strategies.trader_trend",
                "trader_opportunistic": "strategies.trader_opportunistic",
                "trader_explorer": "strategies.trader_explorer",
            }

            if strategy_name in strategy_modules:
                module_name = strategy_modules[strategy_name]
                strategy_class = getattr(
                    __import__(module_name, fromlist=[""]), strategy_name.split("_")[1].capitalize() + "Trader"
                )
                strategy = strategy_class()
            else:
                raise ValueError(f"未知策略: {strategy_name}")

            # 运行回测
            backtest_result = backtest_engine.run_backtest(strategy_or_config=strategy, data=data)

            self.system_status.set_backtest_status("completed", 100, f"{strategy_name} 策略回测完成")
            logger.info(f"回测完成: {strategy_name} 策略, 总回报: {backtest_result['total_return']:.2%}")
        except Exception as e:
            self.system_status.set_backtest_status("failed", 0, f"回测失败: {e!s}")
            logger.error(f"回测失败: {e}")

    def _process_model_training(
        self,
        strategy_name=None,
        symbol=None,
        start_date=None,
        end_date=None,
        continue_training=False,
        override_training=False,
        epochs=None,
        batch_size=None,
        learning_rate=None,
    ):
        """
        处理模型训练任务
        :param strategy_name: 策略名称
        :param symbol: 股票代码
        :param start_date: 开始日期
        :param end_date: 结束日期
        :param continue_training: 是否继续之前的训练
        :param override_training: 是否覆盖之前的训练
        :param epochs: 训练轮数
        :param batch_size: 批次大小
        :param learning_rate: 学习率
        """
        logger.info(f"开始处理模型训练任务: {strategy_name if strategy_name else '默认策略'}")
        self.system_status.set_model_training_status("running", 0, "训练开始")

        try:
            # 初始化训练管理器
            from config.env_loader import config
            from strategies.training_manager import TrainingManager
            from trad_data.loader.data_loader import DataLoader
            from trad_data.stock_pool_manager import StockPoolManager

            # 使用DataLoader的单例模式
            data_loader = DataLoader.get_instance()
            stock_pool_manager = StockPoolManager(data_loader)
            training_manager = TrainingManager(data_loader, stock_pool_manager)

            # 检查是否覆盖训练
            if override_training:
                # 删除训练状态文件
                training_status_file = os.path.join(config["model_save_path"], "training_status.json")
                if os.path.exists(training_status_file):
                    os.remove(training_status_file)
                    logger.info("已删除训练状态文件，开始新的训练")

            # 检查是否继续训练
            if continue_training:
                logger.info("继续之前的训练")
                # 运行完整训练流程，TrainingManager会自动加载之前的状态
                training_manager.run_full_training(start_date, end_date)
            elif strategy_name and symbol:
                logger.info(f"进行自定义训练: {strategy_name} 策略，{symbol} 股票")
                # 这里可以实现自定义训练逻辑
                # 为简化，我们仍然使用完整训练流程，但可以根据需要修改
                training_manager.run_full_training(start_date, end_date)
            else:
                logger.info("开始标准训练流程")
                # 使用默认参数运行完整训练流程
                if not start_date or not end_date:
                    end_date = datetime.now().strftime("%Y-%m-%d")
                    start_date = (datetime.now() - timedelta(days=3 * 365)).strftime("%Y-%m-%d")
                training_manager.run_full_training(start_date, end_date)

            self.system_status.set_model_training_status("completed", 100, "训练完成")
            logger.info("模型训练任务处理完成")
        except Exception as e:
            self.system_status.set_model_training_status("failed", 0, f"训练失败: {e!s}")
            logger.error(f"模型训练任务处理失败: {e}")

    def _process_strategy_execution(self, strategy_name=None):
        # 实现策略执行逻辑
        pass

    def _process_batch_data_loading(self, symbols=None, start_date=None, end_date=None):
        """处理批量数据加载任务，支持多股票并发下载"""
        logger.info(f"开始批量加载数据: {len(symbols) if symbols else 0}只股票，从{start_date}到{end_date}")

        if not symbols:
            logger.warning("股票列表为空，跳过批量数据加载")
            return

        try:
            if self.incremental_update_service:
                logger.info(f"使用增量更新服务批量加载{len(symbols)}只股票的历史数据...")

                # 设置总进度信息
                self.system_status.set_data_loading_status(
                    status="running",
                    progress=0,
                    message=f"批量加载{len(symbols)}只股票数据",
                    total_stocks=len(symbols),
                    completed_stocks=0,
                    start_date=start_date,
                    end_date=end_date,
                    data_type="historical",
                )

                # 调用增量更新服务的批量加载方法
                self.incremental_update_service.load_historical_data(
                    stocks=symbols, start_date=start_date, end_date=end_date
                )

                logger.info(f"已将{len(symbols)}只股票的批量加载任务分派给增量更新服务")

            else:
                logger.warning("增量更新服务不可用，使用回退方案")

                # 回退到逐个加载
                total_stocks = len(symbols)
                for i, symbol in enumerate(symbols):
                    try:
                        logger.info(f"回退加载第{i + 1}/{total_stocks}只股票: {symbol}")
                        self._process_data_loading(symbol=symbol, start_date=start_date, end_date=end_date)

                        # 更新进度 - 使用set_data_loading_status而不是update_data_loading_progress
                        progress = int((i + 1) / total_stocks * 100)
                        self.system_status.set_data_loading_status(
                            status="running",
                            progress=progress,
                            message=f"正在加载第{i + 1}/{total_stocks}只股票: {symbol}",
                            completed_stocks=i + 1,
                            current_stock=symbol,
                            total_stocks=total_stocks,
                        )

                    except Exception as e:
                        logger.error(f"回退加载股票{symbol}失败: {e}")
                        continue

                self.system_status.set_data_loading_status("completed", 100, "批量加载完成")

        except Exception as e:
            error_msg = f"批量数据加载失败: {e}"
            logger.error(error_msg)
            self.system_status.set_data_loading_status("failed", 0, error_msg)
