# 文件路径：tests/unit/zservices/preflight/test_scheduler_preflight_guard_index_service.py
# 文件名：test_scheduler_preflight_guard_index_service.py
# 文件职责：回归保护 preflight/scheduler_preflight_guard canonical 入口与旧顶层 shim 导入面的最小契约。

from __future__ import annotations

from types import SimpleNamespace

import pytest

import zservices.preflight.data_update_scheduler_preflight as top_level_shim
import zservices.preflight.scheduler_preflight_guard.index_service as index_service


def test_run_data_update_task_preflight_accepts_minimal_valid_context() -> None:
    scheduler = SimpleNamespace(logger=None)
    task = SimpleNamespace(task_type="demo_task")
    context = SimpleNamespace(metadata={"trace_id": "trace-1"})

    assert (
        index_service.run_data_update_task_preflight(
            scheduler=scheduler,
            task=task,
            context=context,
        )
        is None
    )


def test_run_data_update_task_preflight_requires_trace_id() -> None:
    scheduler = SimpleNamespace(logger=None)
    task = SimpleNamespace(task_type="demo_task")
    context = SimpleNamespace(metadata={})

    with pytest.raises(ValueError, match="context.metadata.trace_id is required"):
        index_service.run_data_update_task_preflight(
            scheduler=scheduler,
            task=task,
            context=context,
        )


def test_data_update_scheduler_preflight_shim_preserves_canonical_import_surface() -> None:
    assert (
        top_level_shim.run_data_update_task_preflight
        is index_service.run_data_update_task_preflight
    )
