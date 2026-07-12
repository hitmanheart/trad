"""
文件路径：tests/unit/zservices/jobs/data_update_scheduler/test_scheduler_training_mixin_cognitive_cloud_review.py
文件名：test_scheduler_training_mixin_cognitive_cloud_review.py
文件职责：验证认知层 scheduler 在生成 review_case_pack 后会继续尝试自动云端归因，但失败也不阻断主链。
"""

from __future__ import annotations

from typing import TypeGuard

import pytest

from share.types import TaskStatus
from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


class _DummyScheduler(DataUpdateSchedulerTrainingMixin):
    pass


def test_execute_review_case_pack_calls_cloud_review_auto(monkeypatch: pytest.MonkeyPatch) -> None:
    task = DataUpdateTask(
        task_id="demo",
        task_type=DataUpdateTaskType.REVIEW_CASE_PACK,
        priority=TaskPriority.NORMAL,
        status=TaskStatus.PENDING,
        metadata={"as_of_date": "2026-04-03", "source_lane": "real"},
    )

    monkeypatch.setattr(
        "zservices.preflight.review_case_pack_service.generate_review_case_pack_report",
        lambda **kwargs: {"status": "ok", "case_meta": {"case_id": "case-1"}},
    )
    monkeypatch.setattr(
        "zservices.preflight.review_memory_service.generate_review_memory_report",
        lambda **kwargs: {"status": "ok", "active_experience_warnings": [{"code": "x"}]},
    )
    monkeypatch.setattr(
        "zservices.preflight.strategy_quality_service.generate_strategy_quality_report",
        lambda **kwargs: {"status": "ok", "summary": {"primary_focus_code": "x"}},
    )
    monkeypatch.setattr(
        "zservices.review.cloud_review_auto_service.run_cloud_review_auto",
        lambda **kwargs: {"status": "ok", "active_profile": "pengui_openai_response", "model": "gpt-5.5"},
    )

    ok = _DummyScheduler()._execute_review_case_pack(task, "trace-1")

    assert ok is True
    review_case_pack = task.metadata["review_case_pack"]
    cloud_review = task.metadata["cloud_review"]
    assert _is_json_dict(review_case_pack)
    assert _is_json_dict(cloud_review)
    assert review_case_pack["generated"] is True
    assert cloud_review["status"] == "ok"
    assert cloud_review["model"] == "gpt-5.5"
