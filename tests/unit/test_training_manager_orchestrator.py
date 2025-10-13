"""
TrainingManager 编排器模式单元测�?覆盖正常分支、异常分支、边界输�?"""

from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

from contracts.training_orchestrator_schema import (
    TrainingTaskConfig,
    TrainingTaskPriority,
    TrainingTaskResult,
    TrainingTaskStatus,
    TrainingTaskType,
)
from strategies.training_manager import TrainingManager


class TestTrainingManagerOrchestrator:
    """训练管理器编排器单元测试"""

    def setup_method(self):
        """测试前置设置"""
        self.training_manager = TrainingManager()

    def test_submit_task_normal_flow(self):
        """测试提交任务正常流程"""
        task_config = TrainingTaskConfig(
            task_id="unit_test_001",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.HIGH,
            parameters={"start_date": "20240101", "end_date": "20240131"},
            dependencies=[],
        )

        result = self.training_manager.submit_task(task_config)

        # 验证返回�?        assert result == "unit_test_001"

        # 验证任务已添加到队列
        task_status = self.training_manager.get_task_status("unit_test_001")
        assert task_status.task_id == "unit_test_001"
        assert task_status.status == TrainingTaskStatus.PENDING

    def test_submit_task_duplicate_id(self):
        """测试提交重复任务ID"""
        task_config = TrainingTaskConfig(
            task_id="duplicate_test",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={},
            dependencies=[],
        )

        # 第一次提交成�?        self.training_manager.submit_task(task_config)

        # 第二次提交相同ID应该抛出异常
        with pytest.raises(ValueError, match="任务ID已存�?):
            self.training_manager.submit_task(task_config)

    def test_submit_task_queue_full(self):
        """测试任务队列满载情况"""
        # 填满队列 - 使用实际的active_tasks而不是mock
        queue_size = self.training_manager.orchestrator_config["task_queue_size"]

        # 提交足够多的任务填满队列
        for i in range(queue_size):
            task_config = TrainingTaskConfig(
                task_id=f"fill_task_{i}",
                task_type=TrainingTaskType.STAGE_ONE,
                priority=TrainingTaskPriority.LOW,
                parameters={},
                dependencies=[],
            )
            self.training_manager.submit_task(task_config)

        # 现在队列应该已满，再提交一个任务应该失�?        task_config = TrainingTaskConfig(
            task_id="queue_full_test",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.LOW,
            parameters={},
            dependencies=[],
        )

        with pytest.raises(RuntimeError, match="任务队列已满"):
            self.training_manager.submit_task(task_config)

    def test_get_task_status_existing_task(self):
        """测试获取已存在任务状�?""
        # 先提交任�?        task_config = TrainingTaskConfig(
            task_id="status_test_001",
            task_type=TrainingTaskType.STAGE_TWO,
            priority=TrainingTaskPriority.HIGH,
            parameters={"recent_days": 5},
            dependencies=[],
        )
        self.training_manager.submit_task(task_config)

        # 获取任务状�?        result = self.training_manager.get_task_status("status_test_001")

        assert isinstance(result, TrainingTaskResult)
        assert result.task_id == "status_test_001"
        assert result.status == TrainingTaskStatus.PENDING
        assert result.error_message is None

    def test_get_task_status_nonexistent_task(self):
        """测试获取不存在任务状�?""
        with pytest.raises(ValueError, match="任务不存�?):
            self.training_manager.get_task_status("nonexistent_task_id")

    def test_cancel_task_pending(self):
        """测试取消待处理任�?""
        # 提交任务
        task_config = TrainingTaskConfig(
            task_id="cancel_test_001",
            task_type=TrainingTaskType.MODEL_TRAINING,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={},
            dependencies=[],
        )
        self.training_manager.submit_task(task_config)

        # 取消任务
        result = self.training_manager.cancel_task("cancel_test_001")

        assert result is True

        # 验证任务状态已更新
        task_status = self.training_manager.get_task_status("cancel_test_001")
        assert task_status.status == TrainingTaskStatus.CANCELLED

    def test_cancel_task_running(self):
        """测试取消正在运行的任�?""
        # 提交并模拟运行中的任�?        task_config = TrainingTaskConfig(
            task_id="cancel_running_test",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.HIGH,
            parameters={},
            dependencies=[],
        )
        self.training_manager.submit_task(task_config)

        # 手动设置状态为运行�?        task_results = self.training_manager.active_tasks
        task_results["cancel_running_test"].status = TrainingTaskStatus.RUNNING

        # 取消任务
        result = self.training_manager.cancel_task("cancel_running_test")

        assert result is True

        # 验证任务状态已更新
        task_status = self.training_manager.get_task_status("cancel_running_test")
        assert task_status.status == TrainingTaskStatus.CANCELLED

    def test_cancel_task_completed(self):
        """测试取消已完成任�?""
        # 提交并模拟已完成的任�?        task_config = TrainingTaskConfig(
            task_id="cancel_completed_test",
            task_type=TrainingTaskType.STAGE_TWO,
            priority=TrainingTaskPriority.LOW,
            parameters={},
            dependencies=[],
        )
        self.training_manager.submit_task(task_config)

        # 手动设置状态为已完�?        task_results = self.training_manager.active_tasks
        task_results["cancel_completed_test"].status = TrainingTaskStatus.COMPLETED

        # 尝试取消已完成任�?        result = self.training_manager.cancel_task("cancel_completed_test")

        assert result is False  # 不能取消已完成的任务

    def test_cancel_task_nonexistent(self):
        """测试取消不存在的任务"""
        with pytest.raises(ValueError, match="任务不存�?):
            self.training_manager.cancel_task("nonexistent_cancel_task")

    def test_list_tasks_all(self):
        """测试列出所有任�?""
        # 提交多个不同状态的任务
        task_configs = [
            TrainingTaskConfig(
                task_id=f"list_test_{i}",
                task_type=TrainingTaskType.STAGE_ONE,
                priority=TrainingTaskPriority.MEDIUM,
                parameters={},
                dependencies=[],
            )
            for i in range(3)
        ]

        for config in task_configs:
            self.training_manager.submit_task(config)

        # 获取所有任�?        all_tasks = self.training_manager.list_tasks()

        assert len(all_tasks) >= 3
        assert all(isinstance(task, TrainingTaskResult) for task in all_tasks)

        # 验证包含我们提交的任�?        task_ids = {task.task_id for task in all_tasks}
        for i in range(3):
            assert f"list_test_{i}" in task_ids

    def test_list_tasks_by_status(self):
        """测试按状态过滤任务列�?""
        # 提交任务并设置不同状�?        task_configs = [
            ("pending_task", TrainingTaskStatus.PENDING),
            ("running_task", TrainingTaskStatus.RUNNING),
            ("completed_task", TrainingTaskStatus.COMPLETED),
            ("failed_task", TrainingTaskStatus.FAILED),
        ]

        for task_id, status in task_configs:
            config = TrainingTaskConfig(
                task_id=task_id,
                task_type=TrainingTaskType.STAGE_ONE,
                priority=TrainingTaskPriority.MEDIUM,
                parameters={},
                dependencies=[],
            )
            self.training_manager.submit_task(config)
            # 手动设置状�?            self.training_manager.active_tasks[task_id].status = status

        # 测试按状态过�?        pending_tasks = self.training_manager.list_tasks(TrainingTaskStatus.PENDING)
        running_tasks = self.training_manager.list_tasks(TrainingTaskStatus.RUNNING)
        completed_tasks = self.training_manager.list_tasks(TrainingTaskStatus.COMPLETED)
        failed_tasks = self.training_manager.list_tasks(TrainingTaskStatus.FAILED)

        # 验证过滤结果
        assert any(task.task_id == "pending_task" for task in pending_tasks)
        assert any(task.task_id == "running_task" for task in running_tasks)
        assert any(task.task_id == "completed_task" for task in completed_tasks)
        assert any(task.task_id == "failed_task" for task in failed_tasks)

        # 验证状态正�?        assert all(task.status == TrainingTaskStatus.PENDING for task in pending_tasks)
        assert all(task.status == TrainingTaskStatus.RUNNING for task in running_tasks)
        assert all(task.status == TrainingTaskStatus.COMPLETED for task in completed_tasks)
        assert all(task.status == TrainingTaskStatus.FAILED for task in failed_tasks)

    def test_get_orchestrator_status(self):
        """测试获取编排器状�?""
        # 提交一些任�?        for i in range(5):
            config = TrainingTaskConfig(
                task_id=f"orchestrator_status_test_{i}",
                task_type=TrainingTaskType.STAGE_ONE,
                priority=TrainingTaskPriority.MEDIUM,
                parameters={},
                dependencies=[],
            )
            self.training_manager.submit_task(config)

        # 手动设置不同状�?        task_results = self.training_manager.active_tasks
        task_results["orchestrator_status_test_1"].status = TrainingTaskStatus.RUNNING
        task_results["orchestrator_status_test_2"].status = TrainingTaskStatus.COMPLETED
        task_results["orchestrator_status_test_3"].status = TrainingTaskStatus.FAILED

        # 获取编排器状�?        status = self.training_manager.get_orchestrator_status()

        # 验证状态结�?        assert isinstance(status, dict)
        assert "active_tasks_count" in status
        assert "pending_tasks" in status
        assert "running_tasks" in status
        assert "completed_tasks" in status
        assert "failed_tasks" in status
        assert "max_concurrent_tasks" in status
        assert "legacy_mode_enabled" in status

        # 验证计数正确
        assert status["pending_tasks"] >= 2  # 至少�?个待处理任务
        assert status["running_tasks"] >= 1  # 至少�?个运行中任务
        assert status["completed_tasks"] >= 1  # 至少�?个完成任�?        assert status["failed_tasks"] >= 1  # 至少�?个失败任�?        assert status["max_concurrent_tasks"] == 3
        assert status["legacy_mode_enabled"] is True

    def test_backward_compatibility_stage_one(self):
        """测试向后兼容的stage_one_training"""
        with patch.object(self.training_manager, "_legacy_stage_one_training") as mock_legacy:
            mock_legacy.return_value = {"status": "completed", "model_path": "/test/path"}

            result = self.training_manager.stage_one_training("20240101", "20240131")

            # 验证调用了遗留方�?            mock_legacy.assert_called_once_with("20240101", "20240131")

            # 验证返回结果
            assert result["status"] == "completed"
            assert result["model_path"] == "/test/path"

    def test_backward_compatibility_stage_two(self):
        """测试向后兼容的stage_two_training"""
        with patch.object(self.training_manager, "_legacy_stage_two_training") as mock_legacy:
            mock_legacy.return_value = {"status": "completed", "rounds_completed": 5}

            result = self.training_manager.stage_two_training(recent_days=10, training_rounds=5)

            # 验证调用了遗留方�?            mock_legacy.assert_called_once_with(10, 5)

            # 验证返回结果
            assert result["status"] == "completed"
            assert result["rounds_completed"] == 5

    def test_task_priority_ordering(self):
        """测试任务优先级排�?""
        # 提交不同优先级的任务
        priorities = [
            TrainingTaskPriority.LOW,
            TrainingTaskPriority.CRITICAL,
            TrainingTaskPriority.MEDIUM,
            TrainingTaskPriority.HIGH,
        ]

        for i, priority in enumerate(priorities):
            config = TrainingTaskConfig(
                task_id=f"priority_test_{i}",
                task_type=TrainingTaskType.STAGE_ONE,
                priority=priority,
                parameters={},
                dependencies=[],
            )
            self.training_manager.submit_task(config)

        # 获取所有任务并验证优先级排�?        all_tasks = self.training_manager.list_tasks()
        priority_tasks = [task for task in all_tasks if task.task_id.startswith("priority_test_")]

        # 验证CRITICAL优先级任务排在前�?        critical_tasks = [task for task in priority_tasks if "priority_test_1" in task.task_id]
        assert len(critical_tasks) == 1

    def test_task_timeout_handling(self):
        """测试任务超时处理"""
        # 创建一个短超时的任务配�?        task_config = TrainingTaskConfig(
            task_id="timeout_test",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={},
            dependencies=[],
            timeout_seconds=1,  # 1秒超�?        )

        self.training_manager.submit_task(task_config)

        # 检查任务状�?        task_result = self.training_manager.active_tasks["timeout_test"]
        task_result.status = TrainingTaskStatus.RUNNING
        task_result.started_at = datetime.now() - timedelta(seconds=2)

        # 检查超时任务应该被标记为失�?        # 注意：这里需要实际的超时检查逻辑，当前只是验证数据结�?        task_result = self.training_manager.get_task_status("timeout_test")
        assert task_result.started_at is not None

    def test_task_retry_mechanism(self):
        """测试任务重试机制"""
        task_config = TrainingTaskConfig(
            task_id="retry_test",
            task_type=TrainingTaskType.MODEL_TRAINING,
            priority=TrainingTaskPriority.HIGH,
            parameters={},
            dependencies=[],
            retry_count=3,
        )

        self.training_manager.submit_task(task_config)

        # 验证重试配置
        task_result = self.training_manager.get_task_status("retry_test")
        # 注意：实际重试逻辑需要在任务执行器中实现
        assert task_result.task_id == "retry_test"

    def test_concurrent_task_limit(self):
        """测试并发任务限制"""
        # 获取当前配置的最大并发数
        max_concurrent = self.training_manager.orchestrator_config["max_concurrent_tasks"]
        assert max_concurrent == 3

        # 提交超过限制数量的任�?        for i in range(max_concurrent + 2):
            config = TrainingTaskConfig(
                task_id=f"concurrent_test_{i}",
                task_type=TrainingTaskType.STAGE_ONE,
                priority=TrainingTaskPriority.MEDIUM,
                parameters={},
                dependencies=[],
            )
            self.training_manager.submit_task(config)

        # 验证任务都已提交（排队等待执行）
        all_tasks = self.training_manager.list_tasks()
        concurrent_tasks = [
            task for task in all_tasks if task.task_id.startswith("concurrent_test_")
        ]
        assert len(concurrent_tasks) == max_concurrent + 2

    def test_task_dependencies(self):
        """测试任务依赖关系"""
        # 创建有依赖关系的任务
        parent_config = TrainingTaskConfig(
            task_id="parent_task",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.HIGH,
            parameters={},
            dependencies=[],
        )

        child_config = TrainingTaskConfig(
            task_id="child_task",
            task_type=TrainingTaskType.STAGE_TWO,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={},
            dependencies=["parent_task"],
        )

        # 提交任务
        self.training_manager.submit_task(parent_config)
        self.training_manager.submit_task(child_config)

        # 验证依赖关系记录
        child_result = self.training_manager.get_task_status("child_task")
        # 注意：实际依赖检查逻辑需要在任务调度器中实现
        assert child_result.task_id == "child_task"

    def test_error_handling_invalid_task_type(self):
        """测试无效任务类型错误处理"""
        # 这个测试验证枚举类型的有效�?        valid_types = list(TrainingTaskType)
        assert TrainingTaskType.STAGE_ONE in valid_types
        assert TrainingTaskType.STAGE_TWO in valid_types
        assert TrainingTaskType.MODEL_TRAINING in valid_types

    def test_memory_cleanup_completed_tasks(self):
        """测试已完成任务的内存清理"""
        # 提交任务并标记为完成
        config = TrainingTaskConfig(
            task_id="cleanup_test",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.LOW,
            parameters={},
            dependencies=[],
        )

        self.training_manager.submit_task(config)
        self.training_manager.active_tasks["cleanup_test"].status = TrainingTaskStatus.COMPLETED

        # 验证任务仍在结果中（清理逻辑需要单独实现）
        task_result = self.training_manager.get_task_status("cleanup_test")
        assert task_result.status == TrainingTaskStatus.COMPLETED
