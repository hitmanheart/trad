"""
TrainingManager 编排器模式契约测试
确保接口签名、字段完整性、错误码约定清晰
"""

from datetime import datetime
from unittest.mock import patch

import pytest

from contracts.training_orchestrator_schema import (
    IOAlignment,
    TrainingOrchestratorInterface,
    TrainingTaskConfig,
    TrainingTaskPriority,
    TrainingTaskResult,
    TrainingTaskStatus,
    TrainingTaskType,
)
from strategies.training_manager import TrainingManager


class TestTrainingOrchestratorContract:
    """训练编排器契约测试"""

    def setup_method(self):
        """测试前置设置"""
        self.training_manager = TrainingManager()

    def test_interface_implementation(self):
        """测试接口实现完整性"""
        # 验证TrainingManager实现了TrainingOrchestratorInterface
        assert isinstance(self.training_manager, TrainingOrchestratorInterface)

        # 验证所有必需方法存在
        required_methods = [
            "submit_task",
            "get_task_status",
            "cancel_task",
            "list_tasks",
            "get_orchestrator_status",
            "stage_one_training",
            "stage_two_training",
        ]

        for method_name in required_methods:
            assert hasattr(self.training_manager, method_name)
            assert callable(getattr(self.training_manager, method_name))

    def test_submit_task_signature(self):
        """测试submit_task方法签名"""
        task_config = TrainingTaskConfig(
            task_id="test_task_001",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.HIGH,
            parameters={"start_date": "20240101", "end_date": "20240131"},
            dependencies=[],
        )

        # 测试方法存在且返回字符串
        result = self.training_manager.submit_task(task_config)
        assert isinstance(result, str)
        assert result == task_config.task_id

    def test_get_task_status_signature(self):
        """测试get_task_status方法签名和返回结构"""
        # 先提交一个任务
        task_config = TrainingTaskConfig(
            task_id="test_task_002",
            task_type=TrainingTaskType.STAGE_TWO,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={"recent_days": 5, "training_rounds": 3},
            dependencies=[],
        )
        self.training_manager.submit_task(task_config)

        # 测试获取任务状态
        result = self.training_manager.get_task_status("test_task_002")

        # 验证返回类型和字段
        assert isinstance(result, TrainingTaskResult)
        assert result.task_id == "test_task_002"
        assert isinstance(result.status, TrainingTaskStatus)
        assert result.status == TrainingTaskStatus.PENDING

    def test_get_task_status_error_handling(self):
        """测试get_task_status错误处理"""
        with pytest.raises(ValueError, match="任务不存在"):
            self.training_manager.get_task_status("nonexistent_task")

    def test_cancel_task_signature(self):
        """测试cancel_task方法签名"""
        # 先提交一个任务
        task_config = TrainingTaskConfig(
            task_id="test_task_003",
            task_type=TrainingTaskType.MODEL_TRAINING,
            priority=TrainingTaskPriority.LOW,
            parameters={"model_type": "stable_trader"},
            dependencies=[],
        )
        self.training_manager.submit_task(task_config)

        # 测试取消任务
        result = self.training_manager.cancel_task("test_task_003")
        assert isinstance(result, bool)
        assert result is True

        # 验证任务状态已更新
        task_status = self.training_manager.get_task_status("test_task_003")
        assert task_status.status == TrainingTaskStatus.CANCELLED

    def test_list_tasks_signature(self):
        """测试list_tasks方法签名"""
        # 提交多个任务
        for i in range(3):
            task_config = TrainingTaskConfig(
                task_id=f"test_task_list_{i}",
                task_type=TrainingTaskType.STAGE_ONE,
                priority=TrainingTaskPriority.MEDIUM,
                parameters={"test": True},
                dependencies=[],
            )
            self.training_manager.submit_task(task_config)

        # 测试列出所有任务
        all_tasks = self.training_manager.list_tasks()
        assert isinstance(all_tasks, list)
        assert len(all_tasks) >= 3
        assert all(isinstance(task, TrainingTaskResult) for task in all_tasks)

        # 测试按状态过滤
        pending_tasks = self.training_manager.list_tasks(TrainingTaskStatus.PENDING)
        assert isinstance(pending_tasks, list)
        assert all(task.status == TrainingTaskStatus.PENDING for task in pending_tasks)

    def test_get_orchestrator_status_signature(self):
        """测试get_orchestrator_status方法签名和返回结构"""
        result = self.training_manager.get_orchestrator_status()

        # 验证返回类型和必需字段
        assert isinstance(result, dict)
        required_fields = [
            "active_tasks_count",
            "pending_tasks",
            "running_tasks",
            "completed_tasks",
            "failed_tasks",
            "max_concurrent_tasks",
            "legacy_mode_enabled",
        ]

        for field in required_fields:
            assert field in result
            assert isinstance(result[field], int | bool)

    def test_backward_compatibility_stage_one(self):
        """测试向后兼容的stage_one_training接口"""
        # 测试方法存在且可调用
        assert hasattr(self.training_manager, "stage_one_training")
        assert callable(self.training_manager.stage_one_training)

        # 测试参数签名（不实际执行训练）
        with patch.object(self.training_manager, "_legacy_stage_one_training") as mock_legacy:
            self.training_manager.stage_one_training("20240101", "20240131")
            mock_legacy.assert_called_once_with("20240101", "20240131")

    def test_backward_compatibility_stage_two(self):
        """测试向后兼容的stage_two_training接口"""
        # 测试方法存在且可调用
        assert hasattr(self.training_manager, "stage_two_training")
        assert callable(self.training_manager.stage_two_training)

        # 测试参数签名（不实际执行训练）
        with patch.object(self.training_manager, "_legacy_stage_two_training") as mock_legacy:
            self.training_manager.stage_two_training(recent_days=10, training_rounds=2)
            mock_legacy.assert_called_once_with(10, 2)

    def test_io_alignment_mapping(self):
        """测试I/O对齐矩阵映射正确性"""
        # 测试参数映射
        legacy_params = {"start_date": "20240101", "end_date": "20240131"}

        for legacy_key, new_path in IOAlignment.LEGACY_TO_NEW_PARAMS.items():
            if legacy_key in legacy_params:
                # 验证映射路径格式正确
                assert "parameters." in new_path
                param_key = new_path.split("parameters.")[1]
                assert param_key == legacy_key

        # 测试状态映射
        for new_status, legacy_status in IOAlignment.STATUS_MAPPING.items():
            assert isinstance(new_status, TrainingTaskStatus)
            assert isinstance(legacy_status, str)

    def test_task_config_validation(self):
        """测试任务配置验证"""
        # 测试必需字段
        task_config = TrainingTaskConfig(
            task_id="validation_test",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.HIGH,
            parameters={},
            dependencies=[],
        )

        # 验证字段类型
        assert isinstance(task_config.task_id, str)
        assert isinstance(task_config.task_type, TrainingTaskType)
        assert isinstance(task_config.priority, TrainingTaskPriority)
        assert isinstance(task_config.parameters, dict)
        assert isinstance(task_config.dependencies, list)
        assert isinstance(task_config.timeout_seconds, int)
        assert isinstance(task_config.retry_count, int)
        assert isinstance(task_config.created_at, datetime)

    def test_task_result_structure(self):
        """测试任务结果结构完整性"""
        task_result = TrainingTaskResult(
            task_id="result_test",
            status=TrainingTaskStatus.COMPLETED,
            result_data={"model_path": "/path/to/model"},
            error_message=None,
            started_at=datetime.now(),
            completed_at=datetime.now(),
            execution_time_seconds=120.5,
        )

        # 验证字段类型
        assert isinstance(task_result.task_id, str)
        assert isinstance(task_result.status, TrainingTaskStatus)
        assert isinstance(task_result.result_data, dict)
        assert task_result.error_message is None
        assert isinstance(task_result.started_at, datetime)
        assert isinstance(task_result.completed_at, datetime)
        assert isinstance(task_result.execution_time_seconds, float)

    def test_enum_completeness(self):
        """测试枚举定义完整性"""
        # 验证TrainingTaskType包含所有必需类型
        expected_task_types = {
            "STAGE_ONE",
            "STAGE_TWO",
            "MODEL_TRAINING",
            "MARKET_JUDGE_TRAINING",
            "RISK_MODEL_TRAINING",
        }
        actual_task_types = {task_type.name for task_type in TrainingTaskType}
        assert expected_task_types.issubset(actual_task_types)

        # 验证TrainingTaskStatus包含所有必需状态
        expected_statuses = {"PENDING", "RUNNING", "COMPLETED", "FAILED", "CANCELLED"}
        actual_statuses = {status.name for status in TrainingTaskStatus}
        assert expected_statuses.issubset(actual_statuses)

        # 验证TrainingTaskPriority包含所有必需优先级
        expected_priorities = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
        actual_priorities = {priority.name for priority in TrainingTaskPriority}
        assert expected_priorities.issubset(actual_priorities)


class TestTrainingManagerConfiguration:
    """训练管理器配置测试"""

    def test_default_configuration(self):
        """测试默认配置正确性"""
        training_manager = TrainingManager()

        config = training_manager.orchestrator_config
        assert config["max_concurrent_tasks"] == 3
        assert config["task_timeout_seconds"] == 3600
        assert config["enable_legacy_mode"] is True
        assert config["retry_failed_tasks"] is True
        assert config["task_queue_size"] == 100

    def test_legacy_mode_behavior(self):
        """测试向后兼容模式行为"""
        training_manager = TrainingManager()

        # 确保默认启用向后兼容模式
        assert training_manager.orchestrator_config["enable_legacy_mode"] is True

        # 测试向后兼容模式下的方法调用
        with patch.object(training_manager, "_legacy_stage_one_training") as mock_legacy:
            training_manager.stage_one_training("20240101", "20240131")
            mock_legacy.assert_called_once()
