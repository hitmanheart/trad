import datetime
import json
import logging
import os
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class TrainingCoordinator:
    """Coordinates and schedules model training tasks based on predefined schedules,
    event triggers, and a priority queue.
    """

    def __init__(
        self,
        max_concurrent_tasks=2,
        history_dir="data_cache/training_history",
        schedule_config=None,
    ):
        self.max_concurrent_tasks = max_concurrent_tasks
        self.history_dir = history_dir
        os.makedirs(self.history_dir, exist_ok=True)

        self.task_queue = deque()
        self.priority_queue = deque()
        self.running_tasks = {}
        self.executor = ThreadPoolExecutor(max_workers=self.max_concurrent_tasks)
        self.scheduler = BackgroundScheduler()
        self.lock = threading.Lock()

        if schedule_config is None:
            self.schedule_config = {
                "full_training": "0 1 * * 5",  # Every Friday at 1 AM
                "incremental_training": "0 3 * * *",  # Daily at 3 AM
            }
        else:
            self.schedule_config = schedule_config

    def _get_task_history_file(self, task_id):
        return os.path.join(self.history_dir, f"{task_id}.json")

    def _save_task_result(self, task_id, result):
        """Saves the result of a completed task to a JSON file."""
        try:
            with open(self._get_task_history_file(task_id), "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=4)
            logger.info(f"Task {task_id} result saved.")
        except OSError as e:
            logger.error(f"Failed to save result for task {task_id}: {e}")

    def _run_training_task(self, task_id, task_type, params):
        """Executes a real training task using ModelTrainer."""
        import torch
        from torch import nn, optim
        from torch.utils.data import DataLoader, TensorDataset

        from .ml.model_trainer import ModelTrainer

        start_time = datetime.datetime.now()
        logger.info(f"Starting task {task_id} ({task_type}) with params: {params}")

        try:
            # åå»ºä¸ä¸ªç®åçç¤ºä¾æ¨ååæ°æ®éç¨äºæ¼ç¤º
            # å¨å®éåºç¨ä¸­ï¼èäºåºä»?params ä¸­å è½½æéç½®
            model = nn.Linear(10, 1)  # ç¤ºä¾æ¨å
            criterion = nn.MSELoss()
            optimizer = optim.Adam(model.parameters())

            # 创建示例数据用于演示
            # X: 100个样本，每个样本10个特征
            # y: 100个目标值
            X = torch.randn(100, 10)
            y = torch.randn(100, 1)
            dataset = TensorDataset(X, y)
            train_loader = DataLoader(dataset, batch_size=10, shuffle=True)
            val_loader = DataLoader(dataset, batch_size=10, shuffle=False)

            # åå§åè®­ç»å¨
            trainer = ModelTrainer(model, device="cpu")

            # æ§èè®­ç»
            history = trainer.train(
                train_loader=train_loader,
                val_loader=val_loader,
                optimizer=optimizer,
                criterion=criterion,
                epochs=params.get("epochs", 5),
                save_best=True,
                save_path=f"data_cache/training_history/{task_id}_best_model.pth",
            )

            end_time = datetime.datetime.now()
            result = {
                "task_id": task_id,
                "task_type": task_type,
                "params": params,
                "start_time": start_time.isoformat(),
                "end_time": end_time.isoformat(),
                "duration_seconds": (end_time - start_time).total_seconds(),
                "status": "completed",
                "result_summary": f"Training for {task_type} completed successfully.",
                "training_history": history,
            }

        except Exception as e:
            end_time = datetime.datetime.now()
            result = {
                "task_id": task_id,
                "task_type": task_type,
                "params": params,
                "start_time": start_time.isoformat(),
                "end_time": end_time.isoformat(),
                "duration_seconds": (end_time - start_time).total_seconds(),
                "status": "failed",
                "error": str(e),
                "result_summary": f"Training for {task_type} failed: {e!s}",
            }

        return result

    def _process_queues(self):
        """Processes tasks from priority and regular queues."""
        with self.lock:
            if len(self.running_tasks) >= self.max_concurrent_tasks:
                return  # All workers are busy

            # Prioritize emergency tasks
            if self.priority_queue:
                task = self.priority_queue.popleft()
            elif self.task_queue:
                task = self.task_queue.popleft()
            else:
                return  # No tasks to run

            task_id, task_type, params = task
            self.running_tasks[task_id] = self.executor.submit(
                self._run_training_task,
                task_id,
                task_type,
                params,
            )
            self.running_tasks[task_id].add_done_callback(
                lambda future: self._task_completed(task_id, future),
            )
            logger.info(f"Submitted task {task_id} ({task_type}) for execution.")

    def _task_completed(self, task_id, future):
        """Callback executed when a task finishes."""
        with self.lock:
            del self.running_tasks[task_id]
        try:
            result = future.result()
            logger.info(f"Task {task_id} completed successfully.")
            self._save_task_result(task_id, result)
        except Exception as e:
            logger.error(f"Task {task_id} failed with an error: {e}")
            result = {
                "task_id": task_id,
                "status": "failed",
                "error": str(e),
                "timestamp": datetime.datetime.now().isoformat(),
            }
            self._save_task_result(task_id, result)

        # Try to process next task
        self._process_queues()

    def add_training_task(self, task_type, params=None, is_emergency=False):
        """Adds a new training task to the appropriate queue."""
        task_id = str(uuid.uuid4())
        task = (task_id, task_type, params or {})
        with self.lock:
            if is_emergency:
                self.priority_queue.append(task)
                logger.info(f"Added emergency task {task_id} ({task_type}) to priority queue.")
            else:
                self.task_queue.append(task)
                logger.info(f"Added task {task_id} ({task_type}) to regular queue.")
        self._process_queues()
        return task_id

    def trigger_emergency_training(self, event_data):
        """Triggers an emergency training task based on an external event."""
        logger.warning(f"Emergency event triggered: {event_data}")
        return self.add_training_task("emergency_training", params=event_data, is_emergency=True)

    def start_scheduler(self):
        """Starts the background scheduler for regular training tasks."""
        self.scheduler.add_job(
            lambda: self.add_training_task("full_training"),
            CronTrigger.from_crontab(self.schedule_config["full_training"]),
            id="full_training_job",
            replace_existing=True,
        )
        self.scheduler.add_job(
            lambda: self.add_training_task("incremental_training"),
            CronTrigger.from_crontab(self.schedule_config["incremental_training"]),
            id="incremental_training_job",
            replace_existing=True,
        )
        self.scheduler.add_job(
            self._process_queues,
            "interval",
            seconds=10,
            id="queue_processor_job",
        )
        self.scheduler.start()
        logger.info("Training scheduler started.")

    def stop_scheduler(self):
        """Stops the scheduler and waits for running tasks to complete."""
        logger.info("Stopping scheduler...")
        self.scheduler.shutdown()
        self.executor.shutdown(wait=True)
        logger.info("All tasks completed. Coordinator stopped.")

    def get_status(self):
        """Returns the current status of the coordinator."""
        with self.lock:
            return {
                "running_tasks": list(self.running_tasks.keys()),
                "queued_tasks": len(self.task_queue),
                "priority_queued_tasks": len(self.priority_queue),
                "scheduler_running": self.scheduler.running,
            }

    def get_task_history(self, limit=20):
        """Retrieves the history of the most recent tasks."""
        history_files = [os.path.join(self.history_dir, f) for f in os.listdir(self.history_dir)]
        history_files.sort(key=os.path.getmtime, reverse=True)

        history = []
        for file in history_files[:limit]:
            try:
                with open(file, encoding="utf-8") as f:
                    history.append(json.load(f))
            except Exception as e:
                logger.warning(f"Failed to read history file: {file}, {e}")
        return history


def demo_training_coordinator():
    """Demonstrates the functionality of the TrainingCoordinator."""
    logger.info("--- Starting Training Coordinator Demo ---")
    coordinator = TrainingCoordinator()

    # Start the scheduler
    coordinator.start_scheduler()

    # Add a few regular tasks
    coordinator.add_training_task("backtest_strategy_A", {"param": 1})
    coordinator.add_training_task("feature_engineering_v2", {"dataset": "latest"})

    # Simulate an emergency event
    time.sleep(2)
    coordinator.trigger_emergency_training(
        {"source": "Central Bank", "event": "Interest Rate Cut", "urgency": "high"},
    )

    # Let it run for a bit
    logger.info("Coordinator is running. Monitoring status for 30 seconds...")
    for _i in range(3):
        time.sleep(10)
        status = coordinator.get_status()
        logger.info(f"Current Status: {status}")

    # Stop the coordinator
    coordinator.stop_scheduler()

    # Print recent history
    logger.info("\n--- Recent Training History ---")
    history = coordinator.get_task_history(limit=5)
    for record in history:
        logger.info(json.dumps(record, indent=2, ensure_ascii=False))

    logger.info("--- Demo Finished ---")


if __name__ == "__main__":
    demo_training_coordinator()
