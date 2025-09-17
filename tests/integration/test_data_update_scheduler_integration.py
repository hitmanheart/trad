"""数据更新调度器集成测试模块

测试DataUpdateScheduler与系统其他组件的集成，包括：
- 与SystemStatus的集成
- 与ConfigManager的集成
- 与数据库的集成
- 与UI页面的集成
- 端到端的数据更新流程
"""

import os
import tempfile
import time
from datetime import datetime
from unittest.mock import patch

import pytest

from config.config_manager import ConfigManager
from core.data.data_update_scheduler import (
    DataUpdateScheduler,
    DataUpdateSchedulerConfig,
    DataUpdateTask,
    DataUpdateTaskType,
    TaskPriority,
    TaskStatus,
)
from core.system_status import SystemStatus


class TestDataUpdateSchedulerIntegration:
    """数据更新调度器集成测试类"""

    def setup_method(self):
        """测试前置设置"""
        # 创建临时配置文件
        self.temp_dir = tempfile.mkdtemp()
        self.config_file = os.path.join(self.temp_dir, "test_config.json")

        # 初始化配置管理器
        self.config_manager = ConfigManager(self.config_file)

        # 初始化系统状态
        self.system_status = SystemStatus()

        # 创建调度器配置
        self.scheduler_config = DataUpdateSchedulerConfig(
            max_concurrent_tasks=2,
            task_timeout=30,
            schedule_config={
                "share_capital_update": "0 7 * * *",
                "daily_basic_update": "0 18 * * 1-5",
            },
        )

        # 初始化调度器
        self.scheduler = DataUpdateScheduler(self.scheduler_config)
        self.scheduler.set_system_status(self.system_status)

    def teardown_method(self):
        """测试后清理"""
        if hasattr(self.scheduler, "scheduler") and self.scheduler.scheduler:
            self.scheduler.stop_scheduler()

        # 清理临时文件
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_system_status_integration(self):
        """测试与SystemStatus的集成"""
        # 启动调度器
        self.scheduler.start_scheduler()

        # 添加任务
        task_id = self.scheduler.trigger_manual_update(DataUpdateTaskType.SHARE_CAPITAL)

        # 验证系统状态更新
        status = self.scheduler.get_status()
        assert status["total_queued_tasks"] == 1

        # 验证调度器状态
        assert status["scheduler_running"] is True

        self.scheduler.stop_scheduler()

    @patch("core.data.data_update_scheduler.DataUpdateScheduler._execute_via_unified_orchestrator")
    def test_database_integration(self, mock_execute):
        """测试与数据库的集成"""
        # 模拟统一编排器执行成功（返回布尔值）
        mock_execute.return_value = True

        # 创建测试任务
        task = DataUpdateTask(
            task_id="test_db_integration",
            task_type=DataUpdateTaskType.SHARE_CAPITAL,
            priority=TaskPriority.HIGH,
        )

        # 执行股本数据更新
        result = self.scheduler._update_share_capital_data(task, "test_trace_id")

        # 验证统一编排器调用
        mock_execute.assert_called_once_with(task, "test_trace_id")
        # 验证执行结果
        assert result is True

    def test_config_manager_integration(self):
        """测试与ConfigManager的集成"""
        # 设置配置
        config = {
            "share_capital_update_time": "07:00",
            "share_capital_update_enabled": True,
            "share_capital_update_days": 30,
            "daily_basic_update_time": "18:00",
            "daily_basic_update_enabled": True,
        }

        self.config_manager.update_config(config)
        self.config_manager.save_config()

        # 验证配置保存
        saved_config = self.config_manager.get_config()
        assert saved_config["share_capital_update_time"] == "07:00"
        assert saved_config["share_capital_update_enabled"] is True
        assert saved_config["share_capital_update_days"] == 30

    @patch("streamlit.success")
    @patch("streamlit.error")
    def test_ui_integration_simulation(self, mock_error, mock_success):
        """测试UI集成模拟（模拟Streamlit界面操作）"""
        # 模拟UI操作：手动触发股本数据更新
        task_id = self.scheduler.trigger_manual_update(
            DataUpdateTaskType.SHARE_CAPITAL,
            metadata={"start_date": "20240101", "end_date": "20240131"},
        )

        # 验证任务创建成功
        assert task_id is not None

        # 获取任务信息
        task_info = self.scheduler.get_task_info(task_id)
        assert task_info is not None
        assert task_info.task_type == DataUpdateTaskType.SHARE_CAPITAL

        # 模拟UI状态更新
        status = self.scheduler.get_status()
        assert status["total_queued_tasks"] == 1

    def test_end_to_end_data_update_flow(self):
        """测试端到端数据更新流程"""
        # 1. 启动调度器
        self.scheduler.start_scheduler()
        assert self.scheduler.scheduler.running

        # 2. 触发手动更新
        task_id = self.scheduler.trigger_manual_update(
            DataUpdateTaskType.SHARE_CAPITAL,
            metadata={"start_date": "20240101", "end_date": "20240131"},
        )

        # 3. 验证任务状态
        task_info = self.scheduler.get_task_info(task_id)
        assert task_info.status.value in ["pending", "queued", "running"]

        # 4. 检查调度器状态
        status = self.scheduler.get_status()
        assert status["total_queued_tasks"] >= 1 or status["running_task_count"] >= 1

        # 5. 停止调度器
        self.scheduler.stop_scheduler()
        assert not self.scheduler.scheduler.running

    @patch("core.data.data_update_scheduler.DataUpdateScheduler._execute_via_unified_orchestrator")
    def test_error_handling_integration(self, mock_execute):
        """测试错误处理集成"""
        # 模拟统一编排器执行失败
        mock_execute.side_effect = Exception("统一编排器执行异常: API Error")

        # 触发更新任务
        task_id = self.scheduler.trigger_manual_update(DataUpdateTaskType.SHARE_CAPITAL)

        # 手动执行任务（模拟调度器执行）
        task_info = self.scheduler.get_task_info(task_id)
        result = self.scheduler._execute_data_update_task(task_info)

        # 验证错误处理
        assert result is False
        assert task_info.status.value == "failed"
        assert task_info.error_message is not None and "API Error" in task_info.error_message

    def test_concurrent_task_execution(self):
        """测试并发任务执行"""
        # 启动调度器
        self.scheduler.start_scheduler()

        # 添加多个任务
        task_ids = []
        for i in range(5):
            task_id = self.scheduler.trigger_manual_update(
                DataUpdateTaskType.SHARE_CAPITAL, metadata={"batch": i}
            )
            task_ids.append(task_id)

        # 验证任务队列
        status = self.scheduler.get_status()
        assert status["total_queued_tasks"] == 5

        # 验证并发限制
        assert self.scheduler.max_concurrent_tasks == 2

        self.scheduler.stop_scheduler()

    def test_scheduled_task_configuration(self):
        """测试定时任务配置"""
        # 验证调度器配置
        assert "share_capital_update" in self.scheduler_config.schedule_config
        assert "daily_basic_update" in self.scheduler_config.schedule_config

        # 验证cron表达式
        assert self.scheduler_config.schedule_config["share_capital_update"] == "0 7 * * *"
        assert self.scheduler_config.schedule_config["daily_basic_update"] == "0 18 * * 1-5"

    @patch("core.data.data_update_scheduler.logger")
    def test_logging_integration(self, mock_logger):
        """测试日志集成"""
        # 启动调度器
        self.scheduler.start_scheduler()

        # 触发任务
        task_id = self.scheduler.trigger_manual_update(DataUpdateTaskType.SHARE_CAPITAL)

        # 验证日志调用
        mock_logger.info.assert_called()

        self.scheduler.stop_scheduler()

    def test_task_history_persistence(self):
        """测试任务历史持久化"""
        with patch.object(self.scheduler, "_save_task_history") as mock_save:
            # 创建并完成一个任务
            # DataUpdateTask和TaskStatus已在文件顶部导入

            task = DataUpdateTask(
                task_id="test_task_history",
                task_type=DataUpdateTaskType.SHARE_CAPITAL,
                priority=TaskPriority.HIGH,
            )
            task.status = TaskStatus.COMPLETED
            task.completed_at = datetime.now()

            # 记录任务完成
            self.scheduler._record_task_completion(task)

            # 验证历史记录保存
            mock_save.assert_called_once()

    def test_system_resource_monitoring(self):
        """测试系统资源监控集成"""
        # 启动调度器
        self.scheduler.start_scheduler()

        # 获取系统状态
        status = self.scheduler.get_status()

        # 验证状态信息完整性
        required_keys = [
            "scheduler_running",
            "running_task_count",
            "total_queued_tasks",
            "queue_status",
            "running_tasks",
            "completed_tasks",
        ]

        for key in required_keys:
            assert key in status

        self.scheduler.stop_scheduler()

    @patch("core.data.data_update_scheduler.DataUpdateScheduler._update_share_capital_data")
    def test_task_retry_mechanism_integration(self, mock_update):
        """测试任务重试机制集成"""
        # 模拟失败
        mock_update.return_value = False

        # 创建任务
        task = DataUpdateTask(
            task_id="test_retry_task",
            task_type=DataUpdateTaskType.SHARE_CAPITAL,
            priority=TaskPriority.HIGH,
        )

        # 执行任务
        result = self.scheduler._execute_data_update_task(task)

        # 验证任务执行
        assert mock_update.call_count == 1
        assert result is False  # 执行失败

        # 模拟任务完成回调来测试重试逻辑
        from concurrent.futures import Future

        future = Future()
        future.set_result(False)  # 设置失败结果

        # 调用任务完成回调
        self.scheduler._task_completed(task, future)

        # 验证重试准备
        assert task.retry_count == 1  # 重试计数增加

    def test_graceful_shutdown(self):
        """测试优雅关闭"""
        # 不启动调度器，只测试基本功能
        # 添加一些任务到队列
        for i in range(3):
            self.scheduler.trigger_manual_update(DataUpdateTaskType.SHARE_CAPITAL)

        # 验证任务已添加到队列
        status = self.scheduler.get_status()
        assert status["total_queued_tasks"] == 3

        # 测试调度器启动和停止
        self.scheduler.start_scheduler()
        assert self.scheduler.scheduler.running

        # 立即停止调度器
        self.scheduler.stop_scheduler()

        # 验证关闭状态
        assert not self.scheduler.scheduler.running


class TestDataUpdateSchedulerPerformance:
    """数据更新调度器性能测试类"""

    def setup_method(self):
        """测试前置设置"""
        self.config = DataUpdateSchedulerConfig(max_concurrent_tasks=5, task_timeout=60)
        self.scheduler = DataUpdateScheduler(self.config)

    def teardown_method(self):
        """测试后清理"""
        if hasattr(self.scheduler, "scheduler") and self.scheduler.scheduler:
            self.scheduler.stop_scheduler()

    def test_high_volume_task_handling(self):
        """测试高并发任务处理"""
        # 启动调度器
        self.scheduler.start_scheduler()

        # 添加大量任务
        start_time = time.time()
        task_count = 100

        for i in range(task_count):
            self.scheduler.trigger_manual_update(
                DataUpdateTaskType.SHARE_CAPITAL, metadata={"batch": i}
            )

        end_time = time.time()

        # 验证任务添加性能
        assert (end_time - start_time) < 5.0  # 应该在5秒内完成

        # 验证任务队列
        status = self.scheduler.get_status()
        assert status["total_queued_tasks"] == task_count

        self.scheduler.stop_scheduler()

    def test_memory_usage_stability(self):
        """测试内存使用稳定性"""
        import os

        import psutil

        # 获取初始内存使用
        process = psutil.Process(os.getpid())
        initial_memory = process.memory_info().rss

        # 启动调度器并运行一段时间
        self.scheduler.start_scheduler()

        # 添加和处理任务
        for cycle in range(10):
            for i in range(10):
                self.scheduler.trigger_manual_update(
                    DataUpdateTaskType.SHARE_CAPITAL, metadata={"cycle": cycle, "task": i}
                )
            time.sleep(0.1)  # 短暂等待

        # 获取最终内存使用
        final_memory = process.memory_info().rss
        memory_increase = final_memory - initial_memory

        # 验证内存增长在合理范围内（不超过50MB）
        assert memory_increase < 50 * 1024 * 1024

        self.scheduler.stop_scheduler()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
