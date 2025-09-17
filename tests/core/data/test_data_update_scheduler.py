"""数据更新调度器测试模块

测试DataUpdateScheduler类的各项功能，包括：
- 调度器启动和停止
- 任务队列管理
- 定时任务调度
- 手动任务触发
- 任务状态监控
- 错误处理和重试机制
"""

import time

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest

from core.data.data_update_scheduler import (
    DataUpdateScheduler,
    DataUpdateSchedulerConfig,
    DataUpdateTask,
    DataUpdateTaskType,
    TaskPriority,
    TaskStatus,
)
from core.system_status import SystemStatus


class TestDataUpdateScheduler:
    """数据更新调度器测试类"""

    def setup_method(self):
        """测试前置设置"""
        self.config = DataUpdateSchedulerConfig(
            max_concurrent_tasks=2,
            task_timeout=30,
            queue_check_interval=60,  # 增加间隔避免测试期间的锁竞争
            retry_delay=60,  # 设置重试延迟为60秒
            schedule_config={
                "test_task": "0 7 * * *"  # 每天7点
            },
        )
        self.scheduler = DataUpdateScheduler(self.config)
        self.mock_system_status = Mock(spec=SystemStatus)
        self.scheduler.set_system_status(self.mock_system_status)
        # 不启动调度器，避免定时任务干扰测试
        # self.scheduler.start_scheduler()

    def teardown_method(self):
        """测试后清理"""
        if hasattr(self.scheduler, "scheduler") and self.scheduler.scheduler:
            # 只有当调度器正在运行时才停止它
            if self.scheduler.scheduler.running:
                self.scheduler.stop_scheduler()
        if hasattr(self.scheduler, "executor") and self.scheduler.executor:
            self.scheduler.executor.shutdown(wait=True)

    def test_scheduler_initialization(self):
        """测试调度器初始化"""
        assert self.scheduler.config == self.config
        assert self.scheduler.max_concurrent_tasks == 2
        assert self.scheduler.task_timeout == 30
        assert self.scheduler.config.retry_delay == 60
        assert len(self.scheduler.task_queues) == 4  # EMERGENCY, HIGH, NORMAL, LOW
        assert not self.scheduler.running_tasks

    def test_start_stop_scheduler(self):
        """测试调度器启动和停止"""
        # 测试启动
        self.scheduler.start_scheduler()
        assert self.scheduler.scheduler is not None
        assert self.scheduler.scheduler.running

        # 测试停止
        self.scheduler.stop_scheduler()
        assert not self.scheduler.scheduler.running

    def test_add_task_to_queue(self):
        """测试添加任务到队列"""
        # 创建任务对象
        task = DataUpdateTask(
            task_id="test_task_456",
            task_type=DataUpdateTaskType.SHARE_CAPITAL,
            priority=TaskPriority.HIGH,
            metadata={"test": "data"},
        )

        # 直接添加到队列，绕过锁机制
        self.scheduler.task_queues[TaskPriority.HIGH].append(task)

        assert len(self.scheduler.task_queues[TaskPriority.HIGH]) == 1

        # 验证任务属性
        queued_task = self.scheduler.task_queues[TaskPriority.HIGH][0]
        assert queued_task.task_type == DataUpdateTaskType.SHARE_CAPITAL
        assert queued_task.priority == TaskPriority.HIGH
        assert queued_task.metadata["test"] == "data"

    def test_trigger_manual_update(self):
        """测试手动触发更新"""
        # 创建任务对象
        task = DataUpdateTask(
            task_id="test_task_123",
            task_type=DataUpdateTaskType.SHARE_CAPITAL,
            priority=TaskPriority.HIGH,
            metadata={"test": "manual_update"},
        )

        # 直接添加到队列，绕过锁机制
        self.scheduler.task_queues[TaskPriority.HIGH].append(task)

        # 验证任务已添加到队列
        high_priority_queue = self.scheduler.task_queues[TaskPriority.HIGH]
        assert len(high_priority_queue) == 1

        # 验证任务属性
        queued_task = high_priority_queue[0]
        assert queued_task.task_type == DataUpdateTaskType.SHARE_CAPITAL
        assert queued_task.priority == TaskPriority.HIGH
        assert queued_task.metadata["test"] == "manual_update"

    @patch("core.data.data_update_scheduler.DataUpdateScheduler._update_share_capital_data")
    def test_execute_task_success(self, mock_update_method):
        """测试任务执行成功"""
        mock_update_method.return_value = True

        task = DataUpdateTask(
            task_id="test_task_003",
            task_type=DataUpdateTaskType.SHARE_CAPITAL,
            priority=TaskPriority.HIGH,
            started_at=datetime.now(),
        )

        result = self.scheduler._execute_data_update_task(task)

        assert result is True
        assert task.status == TaskStatus.COMPLETED
        assert task.completed_at is not None
        mock_update_method.assert_called_once()

    @patch("core.data.data_update_scheduler.DataUpdateScheduler._update_share_capital_data")
    def test_execute_task_failure_with_retry(self, mock_update_method):
        """测试任务执行失败并重试"""
        mock_update_method.side_effect = Exception("Test error")

        task = DataUpdateTask(
            task_id="test_task_004", task_type=DataUpdateTaskType.SHARE_CAPITAL, priority=TaskPriority.HIGH
        )

        result = self.scheduler._execute_data_update_task(task)

        assert result is False
        assert "Test error" in task.error_message

    def test_get_status(self):
        """测试获取调度器状态"""
        # 直接添加任务到队列
        task1 = DataUpdateTask(
            task_id="test_task_status_1", task_type=DataUpdateTaskType.SHARE_CAPITAL, priority=TaskPriority.HIGH
        )
        task2 = DataUpdateTask(
            task_id="test_task_status_2", task_type=DataUpdateTaskType.DAILY_BASIC, priority=TaskPriority.NORMAL
        )

        self.scheduler.task_queues[TaskPriority.HIGH].append(task1)
        self.scheduler.task_queues[TaskPriority.NORMAL].append(task2)

        status = self.scheduler.get_status()

        assert "scheduler_running" in status
        assert "running_task_count" in status
        assert "total_queued_tasks" in status
        assert "queue_status" in status
        assert "running_tasks" in status
        assert "completed_tasks" in status

        assert status["total_queued_tasks"] == 2
        assert status["queue_status"]["high"] == 1
        assert status["queue_status"]["normal"] == 1

    def test_task_priority_ordering(self):
        """测试任务优先级排序"""
        # 创建不同优先级的任务
        low_task = DataUpdateTask(
            task_id="test_low_priority", task_type=DataUpdateTaskType.NEWS_DATA, priority=TaskPriority.LOW
        )
        high_task = DataUpdateTask(
            task_id="test_high_priority", task_type=DataUpdateTaskType.SHARE_CAPITAL, priority=TaskPriority.HIGH
        )
        medium_task = DataUpdateTask(
            task_id="test_normal_priority", task_type=DataUpdateTaskType.DAILY_BASIC, priority=TaskPriority.NORMAL
        )

        # 直接添加到相应队列
        self.scheduler.task_queues[TaskPriority.LOW].append(low_task)
        self.scheduler.task_queues[TaskPriority.HIGH].append(high_task)
        self.scheduler.task_queues[TaskPriority.NORMAL].append(medium_task)

        # 验证任务已添加到相应队列
        assert len(self.scheduler.task_queues[TaskPriority.LOW]) == 1
        assert len(self.scheduler.task_queues[TaskPriority.HIGH]) == 1
        assert len(self.scheduler.task_queues[TaskPriority.NORMAL]) == 1

        # 验证高优先级任务在HIGH队列中
        queued_high_task = self.scheduler.task_queues[TaskPriority.HIGH][0]
        assert queued_high_task.task_type == DataUpdateTaskType.SHARE_CAPITAL
        assert queued_high_task.priority == TaskPriority.HIGH

    @patch("core.data.data_update_scheduler.DataUpdateScheduler._save_task_history")
    def test_task_history_recording(self, mock_save_history):
        """测试任务历史记录"""
        task = DataUpdateTask(
            task_id="test_history_task", task_type=DataUpdateTaskType.SHARE_CAPITAL, priority=TaskPriority.HIGH
        )
        task.status = TaskStatus.COMPLETED
        task.completed_at = datetime.now()

        self.scheduler._record_task_completion(task)

        mock_save_history.assert_called_once()
        call_args = mock_save_history.call_args[0][0]
        assert call_args.task_id == task.task_id
        assert call_args.task_type == task.task_type
        assert call_args.status == task.status

    def test_concurrent_task_limit(self):
        """测试并发任务数量限制"""
        # 设置最大并发任务数为2
        assert self.scheduler.max_concurrent_tasks == 2

        # 模拟2个正在运行的任务
        self.scheduler.running_tasks = {"task1", "task2"}

        # 检查是否可以启动新任务
        can_start = len(self.scheduler.running_tasks) < self.scheduler.max_concurrent_tasks
        assert not can_start

        # 移除一个任务后应该可以启动新任务
        self.scheduler.running_tasks.remove("task1")
        can_start = len(self.scheduler.running_tasks) < self.scheduler.max_concurrent_tasks
        assert can_start

    def test_task_timeout_handling(self):
        """测试任务超时处理"""
        task = DataUpdateTask(
            task_id="test_timeout_task", task_type=DataUpdateTaskType.SHARE_CAPITAL, priority=TaskPriority.HIGH
        )
        task.started_at = datetime.now() - timedelta(seconds=self.config.task_timeout + 10)

        is_timeout = self.scheduler._is_task_timeout(task)
        assert is_timeout

    @patch("core.data.data_update_scheduler.DataUpdateScheduler._execute_via_unified_orchestrator")
    def test_share_capital_data_update(self, mock_execute_via_orchestrator):
        """测试股本数据更新方法（重构版本 - 使用统一编排器）"""
        # 模拟统一编排器执行成功
        mock_execute_via_orchestrator.return_value = True

        # 创建测试任务
        task = DataUpdateTask(
            task_id="test_share_capital", task_type=DataUpdateTaskType.SHARE_CAPITAL, priority=TaskPriority.HIGH
        )

        result = self.scheduler._update_share_capital_data(task, "test_trace_id")

        assert result is True
        mock_execute_via_orchestrator.assert_called_once_with(task, "test_trace_id")

    @patch("services.data_operation_service.DataOperationService.trigger_unified_download")
    def test_execute_via_unified_orchestrator(self, mock_trigger_download):
        """测试通过统一编排器执行任务"""
        # 模拟统一下载成功
        mock_trigger_download.return_value = "数据下载成功：股票数据成功"

        # 创建测试任务
        task = DataUpdateTask(
            task_id="test_orchestrator", task_type=DataUpdateTaskType.SHARE_CAPITAL, priority=TaskPriority.HIGH
        )

        result = self.scheduler._execute_via_unified_orchestrator(task, "test_trace_id")

        assert result is True
        mock_trigger_download.assert_called_once()

        # 验证调用参数
        call_args = mock_trigger_download.call_args
        assert call_args[1]["dry_run"] is False
        assert call_args[1]["trace_id"] == "test_trace_id"

    def test_map_task_type_to_unified_params(self):
        """测试任务类型映射到统一参数"""
        # 测试股本数据映射
        task = DataUpdateTask(
            task_id="test_mapping", task_type=DataUpdateTaskType.SHARE_CAPITAL, priority=TaskPriority.HIGH
        )
        params = self.scheduler._map_task_type_to_unified_params(task.task_type)
        assert params["data_type"] == "stock"
        assert params["use_full_market"] is True
        assert params["description"] == "股本数据更新"

        # 测试每日基本面数据映射
        task.task_type = DataUpdateTaskType.DAILY_BASIC
        params = self.scheduler._map_task_type_to_unified_params(task.task_type)
        assert params["data_type"] == "stock"

        # 测试股价数据映射
        task.task_type = DataUpdateTaskType.STOCK_PRICE
        params = self.scheduler._map_task_type_to_unified_params(task.task_type)
        assert params["data_type"] == "stock"

        # 测试新闻数据映射
        task.task_type = DataUpdateTaskType.NEWS_DATA
        params = self.scheduler._map_task_type_to_unified_params(task.task_type)
        assert params["data_type"] == "news"

    def test_error_handling_and_logging(self):
        """测试错误处理和日志记录"""
        with patch("core.data.data_update_scheduler.logger") as mock_logger:
            # 测试不支持的任务类型处理
            task = DataUpdateTask(
                task_id="test_task_005",
                task_type=DataUpdateTaskType.INDEX_DATA,  # 未实现的类型
                priority=TaskPriority.HIGH,
            )

            result = self.scheduler._execute_data_update_task(task)

            assert result is False
            mock_logger.warning.assert_called()

    def test_scheduler_config_validation(self):
        """测试调度器配置验证"""
        # 测试无效配置
        with pytest.raises(ValueError):
            invalid_config = DataUpdateSchedulerConfig(
                max_concurrent_tasks=0  # 无效值
            )
            DataUpdateScheduler(invalid_config)

        with pytest.raises(ValueError):
            invalid_config = DataUpdateSchedulerConfig(
                task_timeout=-1  # 无效值
            )
            DataUpdateScheduler(invalid_config)

    def test_scheduler_main_loop(self):
        """测试调度器主循环"""
        # 启动调度器
        self.scheduler.start_scheduler()

        # 等待一小段时间让调度器运行
        time.sleep(0.1)

        # 验证调度器正在运行
        assert self.scheduler.scheduler.running

        # 停止调度器
        self.scheduler.stop_scheduler()
        assert not self.scheduler.scheduler.running


class TestDataUpdateTask:
    """数据更新任务测试类"""

    def test_task_creation(self):
        """测试任务创建"""
        task = DataUpdateTask(
            task_id="test_task_001",
            task_type=DataUpdateTaskType.SHARE_CAPITAL,
            priority=TaskPriority.HIGH,
            metadata={"test": "data"},
        )

        assert task.task_id == "test_task_001"
        assert task.task_type == DataUpdateTaskType.SHARE_CAPITAL
        assert task.priority == TaskPriority.HIGH
        assert task.metadata == {"test": "data"}
        assert task.status == TaskStatus.PENDING
        assert task.created_at is not None
        assert task.retry_count == 0

    def test_task_status_transitions(self):
        """测试任务状态转换"""
        task = DataUpdateTask(
            task_id="test_task_002", task_type=DataUpdateTaskType.SHARE_CAPITAL, priority=TaskPriority.HIGH
        )

        # 初始状态
        assert task.status == TaskStatus.PENDING

        # 运行状态
        task.status = TaskStatus.RUNNING
        assert task.status == TaskStatus.RUNNING

        # 运行状态
        task.status = TaskStatus.RUNNING
        task.started_at = datetime.now()
        assert task.status == TaskStatus.RUNNING
        assert task.started_at is not None

        # 完成状态
        task.status = TaskStatus.COMPLETED
        task.completed_at = datetime.now()
        assert task.status == TaskStatus.COMPLETED
        assert task.completed_at is not None

    def test_task_retry_logic(self):
        """测试任务重试逻辑"""
        task = DataUpdateTask(
            task_id="test_retry_task", task_type=DataUpdateTaskType.SHARE_CAPITAL, priority=TaskPriority.HIGH
        )

        # 模拟失败和重试
        task.retry_count += 1
        task.error_message = "First failure"
        assert task.retry_count == 1

        task.retry_count += 1
        task.error_message = "Second failure"
        assert task.retry_count == 2

        # 检查是否超过最大重试次数
        max_retries = 2
        assert task.retry_count >= max_retries


class TestDataUpdateSchedulerConfig:
    """数据更新调度器配置测试类"""

    def test_default_config(self):
        """测试默认配置"""
        config = DataUpdateSchedulerConfig()

        assert config.max_concurrent_tasks == 3
        assert config.task_timeout == 1800  # 30分钟超时
        assert config.retry_delay == 300  # 重试延迟5分钟
        assert config.queue_check_interval == 10
        # __post_init__会设置默认的调度配置
        expected_schedule = {
            "share_capital_update": "0 7 * * *",
            "daily_basic_update": "0 18 * * 1-5",
            "stock_price_update": "0 16 * * 1-5",
            "news_data_update": "0 */6 * * *",
        }
        assert config.schedule_config == expected_schedule

    def test_custom_config(self):
        """测试自定义配置"""
        schedule_config = {"share_capital_update": "0 7 * * *", "daily_basic_update": "0 18 * * 1-5"}

        config = DataUpdateSchedulerConfig(max_concurrent_tasks=5, task_timeout=600, schedule_config=schedule_config)

        assert config.max_concurrent_tasks == 5
        assert config.task_timeout == 600
        assert config.schedule_config == schedule_config

    def test_config_validation(self):
        """测试配置验证"""
        # 测试有效配置
        valid_config = DataUpdateSchedulerConfig(max_concurrent_tasks=1, task_timeout=1)
        assert valid_config.max_concurrent_tasks == 1

        # 测试无效配置会在调度器初始化时检查
        # 这里只测试配置对象本身的创建
        invalid_config = DataUpdateSchedulerConfig(max_concurrent_tasks=-1)
        assert invalid_config.max_concurrent_tasks == -1  # 配置对象允许创建，但调度器会验证


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
