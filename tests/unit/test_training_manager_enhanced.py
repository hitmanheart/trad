"""
TrainingManager增强功能单元测试

测试覆盖�?- 任务状态同步机�?- 编排器模式与Legacy模式切换
- 任务生命周期管理
- 错误处理和边界条�?"""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from strategies.ai_traders.unified_training_coordinator import TrainingTask
from strategies.training_manager import (
    TrainingManager,
    TrainingTaskConfig,
    TrainingTaskPriority,
    TrainingTaskStatus,
    TrainingTaskType,
)


class TestTrainingManagerEnhanced:
    """TrainingManager增强功能测试"""

    @pytest.fixture
    def mock_coordinator(self):
        """模拟UnifiedTrainingCoordinator"""
        coordinator = Mock()
        coordinator.get_status.return_value = {
            "active_tasks": 0,
            "pending_tasks": 0,
            "running_tasks": 0,
            "completed_tasks": 0,
        }
        return coordinator

    @pytest.fixture
    def training_manager(self, mock_coordinator):
        """创建TrainingManager实例"""
        with patch("strategies.training_manager.UnifiedTrainingCoordinator") as mock_class:
            mock_class.return_value = mock_coordinator
            manager = TrainingManager(legacy_mode=False)
            manager.task_coordinator = mock_coordinator
            return manager

    @pytest.fixture
    def legacy_training_manager(self):
        """创建Legacy模式TrainingManager实例"""
        return TrainingManager(legacy_mode=True)

    @pytest.fixture
    def sample_task_config(self):
        """示例任务配置"""
        return TrainingTaskConfig(
            task_id="test_task_001",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={"epochs": 10, "batch_size": 32},
            dependencies=[],
        )

    def test_submit_task_orchestrator_mode(
        self, training_manager, mock_coordinator, sample_task_config
    ):
        """测试编排器模式下的任务提�?""
        # 执行
        task_id = training_manager.submit_task(sample_task_config)

        # 验证
        assert task_id == sample_task_config.task_id
        mock_coordinator.add_task.assert_called_once()

        # 验证传递给协调器的任务参数
        call_args = mock_coordinator.add_task.call_args[0][0]
        assert isinstance(call_args, TrainingTask)
        assert call_args.task_id == sample_task_config.task_id
        assert call_args.task_type == sample_task_config.task_type.value

        # 验证本地任务记录
        with training_manager.task_lock:
            assert task_id in training_manager.active_tasks
            task_result = training_manager.active_tasks[task_id]
            assert task_result.status == TrainingTaskStatus.PENDING
            assert task_result.config == sample_task_config

    def test_submit_task_legacy_mode(self, legacy_training_manager, sample_task_config):
        """测试Legacy模式下的任务提交"""
        # 执行
        task_id = legacy_training_manager.submit_task(sample_task_config)

        # 验证
        assert task_id == sample_task_config.task_id

        # 验证本地任务记录
        with legacy_training_manager.task_lock:
            assert task_id in legacy_training_manager.active_tasks
            task_result = legacy_training_manager.active_tasks[task_id]
            assert task_result.status == TrainingTaskStatus.PENDING
            assert task_result.config == sample_task_config

    def test_task_status_sync(self, training_manager, mock_coordinator, sample_task_config):
        """测试任务状态同步机�?""
        # 准备：提交任�?        task_id = training_manager.submit_task(sample_task_config)

        # 模拟协调器返回的任务信息
        mock_task_info = Mock()
        mock_task_info.status = "running"
        mock_task_info.started_at = datetime.now()
        mock_task_info.completed_at = None
        mock_task_info.result = None
        mock_task_info.error_message = None
        mock_coordinator.get_task_info.return_value = mock_task_info

        # 执行：获取任务状态（触发同步�?        task_result = training_manager.get_task_status(task_id)

        # 验证
        mock_coordinator.get_task_info.assert_called_with(task_id)
        assert task_result.status == TrainingTaskStatus.RUNNING
        assert task_result.started_at == mock_task_info.started_at

    def test_task_status_sync_completed(
        self, training_manager, mock_coordinator, sample_task_config
    ):
        """测试完成任务的状态同�?""
        # 准备：提交任�?        task_id = training_manager.submit_task(sample_task_config)

        # 模拟协调器返回的完成任务信息
        mock_task_info = Mock()
        mock_task_info.status = "completed"
        mock_task_info.started_at = datetime.now()
        mock_task_info.completed_at = datetime.now()
        mock_task_info.result = {"accuracy": 0.95, "loss": 0.05}
        mock_task_info.error_message = None
        mock_coordinator.get_task_info.return_value = mock_task_info

        # 执行：获取任务状�?        task_result = training_manager.get_task_status(task_id)

        # 验证
        assert task_result.status == TrainingTaskStatus.COMPLETED
        assert task_result.completed_at == mock_task_info.completed_at
        assert task_result.result == mock_task_info.result

    def test_task_status_sync_failed(self, training_manager, mock_coordinator, sample_task_config):
        """测试失败任务的状态同�?""
        # 准备：提交任�?        task_id = training_manager.submit_task(sample_task_config)

        # 模拟协调器返回的失败任务信息
        mock_task_info = Mock()
        mock_task_info.status = "failed"
        mock_task_info.started_at = datetime.now()
        mock_task_info.completed_at = datetime.now()
        mock_task_info.result = None
        mock_task_info.error_message = "Training failed due to data corruption"
        mock_coordinator.get_task_info.return_value = mock_task_info

        # 执行：获取任务状�?        task_result = training_manager.get_task_status(task_id)

        # 验证
        assert task_result.status == TrainingTaskStatus.FAILED
        assert task_result.error_message == mock_task_info.error_message

    def test_sync_task_status_exception_handling(
        self, training_manager, mock_coordinator, sample_task_config
    ):
        """测试状态同步异常处�?""
        # 准备：提交任�?        task_id = training_manager.submit_task(sample_task_config)

        # 模拟协调器抛出异�?        mock_coordinator.get_task_info.side_effect = Exception("Network error")

        # 执行：获取任务状态（应该不抛出异常）
        with patch("strategies.training_manager.logger") as mock_logger:
            task_result = training_manager.get_task_status(task_id)

            # 验证：状态保持原样，记录警告日志
            assert task_result.status == TrainingTaskStatus.PENDING
            mock_logger.warning.assert_called_once()

    def test_cancel_task_orchestrator_mode(
        self, training_manager, mock_coordinator, sample_task_config
    ):
        """测试编排器模式下的任务取�?""
        # 准备：提交任�?        task_id = training_manager.submit_task(sample_task_config)

        # 配置mock：cancel_task返回True，get_task_info返回cancelled状态的任务
        mock_coordinator.cancel_task.return_value = True
        mock_task = Mock()
        mock_task.status = "cancelled"
        mock_task.started_at = None
        mock_task.completed_at = None
        mock_task.result = None
        mock_task.error_message = None
        mock_coordinator.get_task_info.return_value = mock_task

        # 执行：取消任�?        result = training_manager.cancel_task(task_id)

        # 验证
        assert result is True
        task_result = training_manager.get_task_status(task_id)
        assert task_result.status == TrainingTaskStatus.CANCELLED

    def test_cancel_completed_task(self, training_manager, sample_task_config):
        """测试取消已完成的任务"""
        # 准备：提交任务并标记为完�?        task_id = training_manager.submit_task(sample_task_config)
        with training_manager.task_lock:
            training_manager.active_tasks[task_id].status = TrainingTaskStatus.COMPLETED

        # 执行：尝试取消已完成的任�?        result = training_manager.cancel_task(task_id)

        # 验证：不能取消已完成的任�?        assert result is False

    def test_cancel_nonexistent_task(self, training_manager):
        """测试取消不存在的任务"""
        # 执行：尝试取消不存在的任�?        with pytest.raises(ValueError, match="任务不存�?):
            training_manager.cancel_task("nonexistent_task")

    def test_list_tasks_with_sync(self, training_manager, mock_coordinator, sample_task_config):
        """测试任务列表获取（带状态同步）"""
        # 准备：提交多个任�?        task_configs = [
            sample_task_config,
            TrainingTaskConfig(
                task_id="test_task_002",
                task_type=TrainingTaskType.STAGE_TWO,
                priority=TrainingTaskPriority.HIGH,
                parameters={},
                dependencies=[],
            ),
        ]

        task_ids = []
        for config in task_configs:
            task_ids.append(training_manager.submit_task(config))

        # 模拟协调器返回不同状态的任务
        def mock_get_task_info(task_id):
            mock_info = Mock()
            if task_id == "test_task_001":
                mock_info.status = "running"
            else:
                mock_info.status = "completed"
            mock_info.started_at = datetime.now()
            mock_info.completed_at = datetime.now() if mock_info.status == "completed" else None
            mock_info.result = None
            mock_info.error_message = None
            return mock_info

        mock_coordinator.get_task_info.side_effect = mock_get_task_info

        # 执行：获取任务列�?        all_tasks = training_manager.list_tasks()
        running_tasks = training_manager.list_tasks(TrainingTaskStatus.RUNNING)
        completed_tasks = training_manager.list_tasks(TrainingTaskStatus.COMPLETED)

        # 验证
        assert len(all_tasks) == 2
        assert len(running_tasks) == 1
        assert len(completed_tasks) == 1
        assert running_tasks[0].task_id == "test_task_001"
        assert completed_tasks[0].task_id == "test_task_002"

    def test_get_orchestrator_status_orchestrator_mode(
        self, training_manager, mock_coordinator, sample_task_config
    ):
        """测试编排器模式下的状态获�?""
        # 准备：提交任�?        training_manager.submit_task(sample_task_config)

        # 模拟协调器状�?        mock_coordinator.get_status.return_value = {
            "active_tasks": 1,
            "pending_tasks": 1,
            "running_tasks": 0,
            "completed_tasks": 0,
        }

        # 执行：获取编排器状�?        status = training_manager.get_orchestrator_status()

        # 验证
        assert status["mode"] == "orchestrator"
        assert status["active_tasks_count"] == 1
        assert status["pending_tasks"] == 1
        assert "coordinator_status" in status

    def test_get_orchestrator_status_legacy_mode(self, legacy_training_manager, sample_task_config):
        """测试Legacy模式下的状态获�?""
        # 准备：提交任�?        legacy_training_manager.submit_task(sample_task_config)

        # 执行：获取编排器状�?        status = legacy_training_manager.get_orchestrator_status()

        # 验证
        assert status["mode"] == "legacy"
        assert status["active_tasks_count"] == 1
        assert status["pending_tasks"] == 1
        assert "coordinator_status" not in status

    def test_priority_mapping(self, training_manager, mock_coordinator):
        """测试任务优先级映�?""
        from zinfra.jobs.data_update_scheduler import TaskPriority

        # 测试所有优先级映射
        priority_tests = [
            (TrainingTaskPriority.LOW, TaskPriority.LOW),
            (TrainingTaskPriority.MEDIUM, TaskPriority.NORMAL),
            (TrainingTaskPriority.HIGH, TaskPriority.HIGH),
            (TrainingTaskPriority.CRITICAL, TaskPriority.EMERGENCY),
        ]

        for training_priority, expected_task_priority in priority_tests:
            config = TrainingTaskConfig(
                task_id=f"test_task_{training_priority.value}",
                task_type=TrainingTaskType.ROLE_TRAINING,
                priority=training_priority,
                parameters={},
                dependencies=[],
            )

            # 执行：提交任�?            training_manager.submit_task(config)

            # 验证：检查传递给协调器的优先�?            call_args = mock_coordinator.add_task.call_args[0][0]
            assert call_args.priority == expected_task_priority

    def test_thread_safety(self, training_manager, sample_task_config):
        """测试线程安全�?""
        import threading

        results = []
        errors = []

        def submit_task_worker(task_id_suffix):
            try:
                config = TrainingTaskConfig(
                    task_id=f"test_task_{task_id_suffix}",
                    task_type=TrainingTaskType.ROLE_TRAINING,
                    priority=TrainingTaskPriority.MEDIUM,
                    parameters={},
                    dependencies=[],
                )
                task_id = training_manager.submit_task(config)
                results.append(task_id)
            except Exception as e:
                errors.append(str(e))

        # 创建多个线程同时提交任务
        threads = []
        for i in range(10):
            thread = threading.Thread(target=submit_task_worker, args=(i,))
            threads.append(thread)

        # 启动所有线�?        for thread in threads:
            thread.start()

        # 等待所有线程完�?        for thread in threads:
            thread.join()

        # 验证：所有任务都成功提交，没有错�?        assert len(errors) == 0, f"线程安全测试出现错误: {errors}"
        assert len(results) == 10, f"期望提交10个任务，实际提交{len(results)}�?
        assert len(set(results)) == 10  # 所有任务ID都是唯一�?
    def test_task_result_fields(self, training_manager, sample_task_config):
        """测试任务结果字段完整�?""
        # 执行：提交任�?        task_id = training_manager.submit_task(sample_task_config)
        task_result = training_manager.get_task_status(task_id)

        # 验证：任务结果包含所有必要字�?        assert task_result.task_id == task_id
        assert task_result.status == TrainingTaskStatus.PENDING
        assert task_result.config == sample_task_config
        assert task_result.created_at is not None
        assert isinstance(task_result.created_at, datetime)

    @pytest.mark.parametrize(
        "task_type",
        [
            TrainingTaskType.STAGE_ONE,
            TrainingTaskType.STAGE_TWO,
            TrainingTaskType.MODEL_TRAINING,
        ],
    )
    def test_different_task_types(self, training_manager, task_type):
        """测试不同任务类型的处�?""
        config = TrainingTaskConfig(
            task_id=f"test_{task_type.value}",
            task_type=task_type,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={},
            dependencies=[],
        )

        # 执行：提交任�?        task_id = training_manager.submit_task(config)

        # 验证：任务成功提�?        assert task_id == config.task_id
        task_result = training_manager.get_task_status(task_id)
        assert task_result.config.task_type == task_type
