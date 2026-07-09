"""
文件路径：tests/unit/zcore/rules/test_service_orchestrator_interface_contract.py
文件名：test_service_orchestrator_interface_contract.py
主要功能/职责：约束 zcore governance service orchestrator 抽象接口的 JSON-like 类型边界，防止旧开放类型口径回流。
"""

from __future__ import annotations

import inspect

from zcore.rules.governance.interfaces.i_service_orchestrator import (
    IServiceOrchestrator,
    JsonDict,
    JsonRows,
)


def test_service_orchestrator_readout_methods_use_json_like_boundaries() -> None:
    assert (
        inspect.signature(IServiceOrchestrator.get_task_status).return_annotation
        == JsonDict | None
    )
    assert (
        inspect.signature(IServiceOrchestrator.get_orchestration_status).return_annotation
        == JsonDict
    )
    assert (
        inspect.signature(IServiceOrchestrator.list_pending_tasks).return_annotation
        == JsonRows
    )
    assert (
        inspect.signature(IServiceOrchestrator.list_running_tasks).return_annotation
        == JsonRows
    )
