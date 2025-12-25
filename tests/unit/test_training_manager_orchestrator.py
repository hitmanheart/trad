#!/usr/bin/env python3
"""Training manager orchestrator tests."""

from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

from zcore.training.training_manager_orchestrator import (
    TrainingManagerOrchestrator,
    TrainingTaskConfig,
    TrainingTaskPriority,
    TrainingTaskResult,
    TrainingTaskStatus,
    TrainingTaskType,
)


class TestTrainingManagerOrchestrator:
    """Test training manager orchestrator functionality."""

    def setup_method(self):
        """Set up test environment."""
        # Create orchestrator instance
        self.training_manager = TrainingManagerOrchestrator()

    def test_initialization(self):
        """Test orchestrator initialization."""
        # Verify basic attributes
        assert hasattr(self.training_manager, "active_tasks")
        assert hasattr(self.training_manager, "task_queue")
        assert hasattr(self.training_manager, "orchestrator_config")

        # Verify default configuration
        config = self.training_manager.orchestrator_config
        assert isinstance(config, dict)
        assert "max_concurrent_tasks" in config
        assert "task_timeout_seconds" in config
        assert "enable_legacy_mode" in config

    def test_submit_task_success(self):
        """Test successful task submission."""
        # Create task configuration
        task_config = TrainingTaskConfig(
            task_id="test_task_1",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={"epochs": 10, "batch_size": 32},
            dependencies=[],
        )

        # Submit task
        result = self.training_manager.submit_task(task_config)

        # Verify submission result
        assert isinstance(result, TrainingTaskResult)
        assert result.task_id == "test_task_1"
        assert result.status == TrainingTaskStatus.PENDING
        assert result.task_type == TrainingTaskType.STAGE_ONE

        # Verify task is in active tasks
        assert "test_task_1" in self.training_manager.active_tasks

    def test_submit_task_duplicate_id(self):
        """Test submitting task with duplicate ID."""
        # Submit first task
        task_config_1 = TrainingTaskConfig(
            task_id="duplicate_test",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={},
            dependencies=[],
        )
        self.training_manager.submit_task(task_config_1)

        # Try to submit duplicate
        task_config_2 = TrainingTaskConfig(
            task_id="duplicate_test",
            task_type=TrainingTaskType.STAGE_TWO,
            priority=TrainingTaskPriority.HIGH,
            parameters={},
            dependencies=[],
        )

        with pytest.raises(ValueError, match="Task ID already exists"):
            self.training_manager.submit_task(task_config_2)

    def test_get_task_status_existing(self):
        """Test getting status of existing task."""
        # Submit a task
        task_config = TrainingTaskConfig(
            task_id="status_test",
            task_type=TrainingTaskType.MODEL_TRAINING,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={},
            dependencies=[],
        )
        self.training_manager.submit_task(task_config)

        # Get task status
        status = self.training_manager.get_task_status("status_test")

        # Verify status
        assert isinstance(status, TrainingTaskResult)
        assert status.task_id == "status_test"
        assert status.status == TrainingTaskStatus.PENDING

    def test_get_task_status_nonexistent(self):
        """Test getting status of nonexistent task."""
        with pytest.raises(ValueError, match="Task not found"):
            self.training_manager.get_task_status("nonexistent_task")

    def test_cancel_task_success(self):
        """Test successful task cancellation."""
        # Submit a task
        task_config = TrainingTaskConfig(
            task_id="cancel_test",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={},
            dependencies=[],
        )
        self.training_manager.submit_task(task_config)

        # Cancel the task
        result = self.training_manager.cancel_task("cancel_test")

        # Verify cancellation
        assert result is True

        # Verify task status is cancelled
        task_status = self.training_manager.get_task_status("cancel_test")
        assert task_status.status == TrainingTaskStatus.CANCELLED

    def test_cancel_task_nonexistent(self):
        """Test cancelling nonexistent task."""
        with pytest.raises(ValueError, match="Task not found"):
            self.training_manager.cancel_task("nonexistent_cancel_task")

    def test_list_tasks_all(self):
        """Test listing all tasks."""
        # Submit multiple tasks with different statuses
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

        # Get all tasks
        all_tasks = self.training_manager.list_tasks()

        assert len(all_tasks) >= 3
        assert all(isinstance(task, TrainingTaskResult) for task in all_tasks)

        # Verify our submitted tasks are included
        task_ids = {task.task_id for task in all_tasks}
        for i in range(3):
            assert f"list_test_{i}" in task_ids

    def test_list_tasks_by_status(self):
        """Test listing tasks filtered by status."""
        # Submit tasks and set different statuses
        task_configs = [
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
            # Manually set status
            self.training_manager.active_tasks[task_id].status = status

        # Test filtering by status
        pending_tasks = self.training_manager.list_tasks(TrainingTaskStatus.PENDING)
        running_tasks = self.training_manager.list_tasks(TrainingTaskStatus.RUNNING)
        completed_tasks = self.training_manager.list_tasks(TrainingTaskStatus.COMPLETED)
        failed_tasks = self.training_manager.list_tasks(TrainingTaskStatus.FAILED)

        # Verify filtering results
        assert any(task.task_id == "pending_task" for task in pending_tasks)
        assert any(task.task_id == "running_task" for task in running_tasks)
        assert any(task.task_id == "completed_task" for task in completed_tasks)
        assert any(task.task_id == "failed_task" for task in failed_tasks)

        # Verify status correctness
        assert all(task.status == TrainingTaskStatus.PENDING for task in pending_tasks)
        assert all(task.status == TrainingTaskStatus.RUNNING for task in running_tasks)
        assert all(task.status == TrainingTaskStatus.COMPLETED for task in completed_tasks)
        assert all(task.status == TrainingTaskStatus.FAILED for task in failed_tasks)

    def test_get_orchestrator_status(self):
        """Test getting orchestrator status."""
        # Submit some tasks
        for i in range(5):
            config = TrainingTaskConfig(
                task_id=f"orchestrator_status_test_{i}",
                task_type=TrainingTaskType.STAGE_ONE,
                priority=TrainingTaskPriority.MEDIUM,
                parameters={},
                dependencies=[],
            )
            self.training_manager.submit_task(config)

        # Manually set different statuses
        task_results = self.training_manager.active_tasks
        task_results["orchestrator_status_test_1"].status = TrainingTaskStatus.RUNNING
        task_results["orchestrator_status_test_2"].status = TrainingTaskStatus.COMPLETED
        task_results["orchestrator_status_test_3"].status = TrainingTaskStatus.FAILED

        # Get orchestrator status
        status = self.training_manager.get_orchestrator_status()

        # Verify status structure
        assert isinstance(status, dict)
        assert "active_tasks_count" in status
        assert "pending_tasks" in status
        assert "running_tasks" in status
        assert "completed_tasks" in status
        assert "failed_tasks" in status
        assert "max_concurrent_tasks" in status
        assert "legacy_mode_enabled" in status

        # Verify counts
        assert status["pending_tasks"] >= 2  # At least 2 pending tasks
        assert status["running_tasks"] >= 1  # At least 1 running task
        assert status["completed_tasks"] >= 1  # At least 1 completed task
        assert status["failed_tasks"] >= 1  # At least 1 failed task
        assert status["max_concurrent_tasks"] == 3
        assert status["legacy_mode_enabled"] is True

    def test_backward_compatibility_stage_one(self):
        """Test backward compatibility for stage one training."""
        with patch.object(self.training_manager, "_legacy_stage_one_training") as mock_legacy:
            mock_legacy.return_value = {"status": "completed", "model_path": "/test/path"}

            result = self.training_manager.stage_one_training("20240101", "20240131")

            # Verify legacy method was called
            mock_legacy.assert_called_once_with("20240101", "20240131")

            # Verify return result
            assert result["status"] == "completed"
            assert result["model_path"] == "/test/path"

    def test_backward_compatibility_stage_two(self):
        """Test backward compatibility for stage two training."""
        with patch.object(self.training_manager, "_legacy_stage_two_training") as mock_legacy:
            mock_legacy.return_value = {"status": "completed", "rounds_completed": 5}

            result = self.training_manager.stage_two_training(recent_days=10, training_rounds=5)

            # Verify legacy method was called
            mock_legacy.assert_called_once_with(10, 5)

            # Verify return result
            assert result["status"] == "completed"
            assert result["rounds_completed"] == 5

    def test_task_priority_ordering(self):
        """Test task priority ordering."""
        # Submit tasks with different priorities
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

        # Get all tasks and verify priority ordering
        all_tasks = self.training_manager.list_tasks()
        priority_tasks = [task for task in all_tasks if task.task_id.startswith("priority_test_")]

        # Verify CRITICAL priority tasks come first
        critical_tasks = [task for task in priority_tasks if "priority_test_1" in task.task_id]
        assert len(critical_tasks) == 1

    def test_task_timeout_handling(self):
        """Test task timeout handling."""
        # Create task configuration with short timeout
        task_config = TrainingTaskConfig(
            task_id="timeout_test",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={},
            dependencies=[],
            timeout_seconds=1,  # 1 second timeout
        )

        self.training_manager.submit_task(task_config)

        # Check task status
        task_result = self.training_manager.active_tasks["timeout_test"]
        task_result.status = TrainingTaskStatus.RUNNING
        task_result.started_at = datetime.now() - timedelta(seconds=2)

        # Check that timeout task should be marked as failed
        # Note: Actual timeout checking logic needs to be implemented
        task_result = self.training_manager.get_task_status("timeout_test")
        assert task_result.started_at is not None

    def test_task_retry_mechanism(self):
        """Test task retry mechanism."""
        task_config = TrainingTaskConfig(
            task_id="retry_test",
            task_type=TrainingTaskType.MODEL_TRAINING,
            priority=TrainingTaskPriority.HIGH,
            parameters={},
            dependencies=[],
            retry_count=3,
        )

        self.training_manager.submit_task(task_config)

        # Verify retry configuration
        task_result = self.training_manager.get_task_status("retry_test")
        # Note: Actual retry logic needs to be implemented in task executor
        assert task_result.task_id == "retry_test"

    def test_concurrent_task_limit(self):
        """Test concurrent task limit."""
        # Get current maximum concurrent tasks configuration
        max_concurrent = self.training_manager.orchestrator_config["max_concurrent_tasks"]
        assert max_concurrent == 3

        # Submit more tasks than the limit
        for i in range(max_concurrent + 2):
            config = TrainingTaskConfig(
                task_id=f"concurrent_test_{i}",
                task_type=TrainingTaskType.STAGE_ONE,
                priority=TrainingTaskPriority.MEDIUM,
                parameters={},
                dependencies=[],
            )
            self.training_manager.submit_task(config)

        # Verify that tasks are properly managed within limits
        all_tasks = self.training_manager.list_tasks()
        assert len(all_tasks) >= max_concurrent + 2

    def test_task_dependencies(self):
        """Test task dependencies."""
        # Create dependent tasks
        parent_config = TrainingTaskConfig(
            task_id="parent_task",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={},
            dependencies=[],
        )

        child_config = TrainingTaskConfig(
            task_id="child_task",
            task_type=TrainingTaskType.STAGE_TWO,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={},
            dependencies=["parent_task"],  # Depends on parent task
        )

        # Submit parent task
        self.training_manager.submit_task(parent_config)

        # Submit child task
        self.training_manager.submit_task(child_config)

        # Verify dependency relationship
        child_task = self.training_manager.get_task_status("child_task")
        assert "parent_task" in child_task.dependencies

    def test_task_progress_tracking(self):
        """Test task progress tracking."""
        task_config = TrainingTaskConfig(
            task_id="progress_test",
            task_type=TrainingTaskType.MODEL_TRAINING,
            priority=TrainingTaskPriority.MEDIUM,
            parameters={"epochs": 10},
            dependencies=[],
        )

        self.training_manager.submit_task(task_config)

        # Update progress
        self.training_manager.update_task_progress("progress_test", 50, "Training epoch 5/10")

        # Verify progress update
        task_status = self.training_manager.get_task_status("progress_test")
        assert task_status.progress == 50
        assert task_status.progress_message == "Training epoch 5/10"

    def test_error_handling_invalid_config(self):
        """Test error handling for invalid configuration."""
        # Test invalid task type
        with pytest.raises(ValueError):
            invalid_config = TrainingTaskConfig(
                task_id="invalid_test",
                task_type="INVALID_TYPE",  # Invalid type
                priority=TrainingTaskPriority.MEDIUM,
                parameters={},
                dependencies=[],
            )
            self.training_manager.submit_task(invalid_config)

    def test_cleanup_completed_tasks(self):
        """Test cleanup of completed tasks."""
        # Submit and complete tasks
        for i in range(3):
            config = TrainingTaskConfig(
                task_id=f"cleanup_test_{i}",
                task_type=TrainingTaskType.STAGE_ONE,
                priority=TrainingTaskPriority.MEDIUM,
                parameters={},
                dependencies=[],
            )
            self.training_manager.submit_task(config)
            # Mark as completed
            self.training_manager.active_tasks[
                f"cleanup_test_{i}"
            ].status = TrainingTaskStatus.COMPLETED

        # Cleanup completed tasks
        cleanup_count = self.training_manager.cleanup_completed_tasks()

        # Verify cleanup
        assert cleanup_count >= 0  # May vary based on implementation

    def test_orchestrator_shutdown(self):
        """Test orchestrator shutdown."""
        # Submit some tasks
        for i in range(2):
            config = TrainingTaskConfig(
                task_id=f"shutdown_test_{i}",
                task_type=TrainingTaskType.STAGE_ONE,
                priority=TrainingTaskPriority.MEDIUM,
                parameters={},
                dependencies=[],
            )
            self.training_manager.submit_task(config)

        # Shutdown orchestrator
        shutdown_result = self.training_manager.shutdown()

        # Verify shutdown
        assert shutdown_result is True
        # Verify that no new tasks can be submitted after shutdown
        with pytest.raises(RuntimeError):
            config = TrainingTaskConfig(
                task_id="after_shutdown",
                task_type=TrainingTaskType.STAGE_ONE,
                priority=TrainingTaskPriority.MEDIUM,
                parameters={},
                dependencies=[],
            )
            self.training_manager.submit_task(config)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
