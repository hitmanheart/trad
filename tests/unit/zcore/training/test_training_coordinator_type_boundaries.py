"""
文件路径：tests/unit/zcore/training/test_training_coordinator_type_boundaries.py
文件名：test_training_coordinator_type_boundaries.py
文件职责：保护 TrainingCoordinator 任务编排 readout/config 边界不退回开放类型。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import get_type_hints

from share.types.training_types import TrainingStatus
from zcore.training.training_coordinator import JsonDict, TrainingCoordinator, TrainingTask


class _Task:
    def __init__(self, progress: float = 0.25) -> None:
        self.progress = progress

    def execute(self) -> JsonDict:
        return {"ok": True}

    def get_progress(self) -> float:
        return self.progress

    def pause(self) -> None:
        return None

    def resume(self) -> None:
        return None

    def cancel(self) -> None:
        return None


def test_training_coordinator_public_payload_annotations() -> None:
    assert get_type_hints(TrainingTask.execute)["return"] == JsonDict
    assert get_type_hints(TrainingCoordinator.__init__)["config"] == Mapping[str, object] | None
    assert (
        get_type_hints(TrainingCoordinator.submit_training_task)["metadata"]
        == Mapping[str, object] | None
    )
    assert get_type_hints(TrainingCoordinator.get_task_result)["return"] == JsonDict | None
    assert get_type_hints(TrainingCoordinator.get_all_tasks_status)["return"] == dict[
        str,
        JsonDict,
    ]
    assert get_type_hints(TrainingCoordinator.get_resource_usage)["return"] == JsonDict


def test_training_coordinator_status_and_resource_readouts() -> None:
    coordinator = TrainingCoordinator(
        config={
            "max_concurrent_tasks": 1,
            "resource_pool": {"cpu": 1},
            "progress_update_interval": 5,
            "enable_auto_checkpoint": False,
            "checkpoint_interval": 10,
        },
        auto_initialize=False,
    )

    first_id = coordinator.submit_training_task(
        _Task(progress=0.5),
        task_id="task_1",
        priority=7,
        metadata={"source": "unit"},
    )
    second_id = coordinator.submit_training_task(_Task(), task_id="task_2")

    assert first_id == "task_1"
    assert second_id == "task_2"
    assert coordinator.get_task_status("task_1") is TrainingStatus.RUNNING
    assert coordinator.get_task_status("task_2") is TrainingStatus.PENDING

    status = coordinator.get_all_tasks_status()
    assert status["task_1"]["status"] is TrainingStatus.RUNNING
    assert status["task_1"]["progress"] == 0.5
    assert status["task_1"]["metadata"]
    assert status["task_1"]["has_result"] is False

    usage = coordinator.get_resource_usage()
    assert usage == {
        "active_tasks": 1,
        "pending_tasks": 1,
        "max_concurrent": 1,
        "resource_utilization": 1.0,
        "total_tasks": 2,
    }
