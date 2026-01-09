from __future__ import annotations


def test_unified_training_coordinator_requires_training_data_path() -> None:
    from strategies.ai_traders.unified_training_coordinator import (
        TrainingTask,
        UnifiedTrainingCoordinator,
    )
    from share.types.training_types import TrainingTaskPriority

    coordinator = UnifiedTrainingCoordinator()
    task = TrainingTask(
        task_id="t1",
        model_name="stable",
        task_type="reinforcement_learning",
        priority=TrainingTaskPriority.LOW,
        training_data_path="",
        config_params={},
    )

    try:
        coordinator._prepare_training_data(task)  # noqa: SLF001
        assert False, "expected ValueError when training_data_path is empty"
    except ValueError as exc:
        assert "training_data_path" in str(exc)
