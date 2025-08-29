import queue
import threading
import time

from datetime import datetime

from core.logging.log_config import get_logger

# 统一日志
logger = get_logger("task_manager")


class Task:
    def __init__(self, task_type, **kwargs):
        self.task_type = task_type
        self.kwargs = kwargs
        self.created_at = datetime.now()

    def __str__(self):
        return f"Task(type={self.task_type}, kwargs={self.kwargs}, created_at={self.created_at})"


class TaskManager:
    def __init__(self, max_workers=5):
        self.max_workers = max_workers
        self.task_queue = queue.Queue()
        self.workers = []
        self.running = False

    def start(self):
        logger.info("Starting TaskManager with %d workers", self.max_workers)
        self.running = True
        for i in range(self.max_workers):
            worker = threading.Thread(target=self._worker_thread, name=f"Worker-{i}")
            worker.daemon = True
            worker.start()
            self.workers.append(worker)
        logger.info("TaskManager started")

    def stop(self):
        logger.info("Stopping TaskManager...")
        self.running = False
        for worker in self.workers:
            worker.join(timeout=1)
        logger.info("TaskManager stopped")

    def add_task(self, task_type, **kwargs):
        task = Task(task_type, **kwargs)
        logger.info("Adding task: %s", task)
        self.task_queue.put(task)

    def _worker_thread(self):
        while self.running:
            try:
                task = self.task_queue.get(timeout=1)
                logger.info("Worker %s executing task: %s", threading.current_thread().name, task)
                self._execute_task(task)
            except queue.Empty:
                continue
            except Exception as e:
                logger.exception("Error in worker thread: %s", e)

    def _execute_task(self, task):
        if task.task_type == "data_loading":
            self._load_data(**task.kwargs)
        elif task.task_type == "backtest":
            self._run_backtest(**task.kwargs)
        elif task.task_type == "train_model":
            self._train_model(**task.kwargs)
        else:
            logger.warning("Unknown task type: %s", task.task_type)

    def _load_data(self, symbol, start_date, end_date):
        logger.info("Loading data for %s from %s to %s", symbol, start_date, end_date)
        time.sleep(0.5)

    def _run_backtest(self, strategy_name, symbol, start_date, end_date, initial_capital, risk_level):
        logger.info(
            "Running backtest strategy=%s symbol=%s start=%s end=%s capital=%s risk=%s",
            strategy_name,
            symbol,
            start_date,
            end_date,
            initial_capital,
            risk_level,
        )
        time.sleep(0.5)

    def _train_model(
        self,
        strategy_name=None,
        symbol=None,
        start_date=None,
        end_date=None,
        epochs=100,
        batch_size=64,
        learning_rate=0.001,
        continue_training=False,
        override_training=False,
    ):
        logger.info("Training model: strategy=%s symbol=%s", strategy_name, symbol)
        time.sleep(0.5)


_task_manager_instance = None


def get_task_manager(max_workers=5):
    global _task_manager_instance
    if _task_manager_instance is None:
        _task_manager_instance = TaskManager(max_workers=max_workers)
    return _task_manager_instance


if __name__ == "__main__":
    # 不再调用basicConfig，统一通过log_config配置
    task_manager = TaskManager(max_workers=3)
    task_manager.start()

    # 添加测试任务
    task_manager.add_task("data_loading", symbol="600000.SH", start_date="2020-01-01", end_date="2023-01-01")
    task_manager.add_task(
        "backtest",
        strategy_name="MACD",
        symbol="600000.SH",
        start_date="2020-01-01",
        end_date="2023-01-01",
        initial_capital=1000000,
        risk_level=3,
    )

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("接收到终止信号，正在停止任务管理器...")
        task_manager.stop()
        print("任务管理器已停止")
