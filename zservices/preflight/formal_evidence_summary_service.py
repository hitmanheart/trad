"""
文件路径：zservices/preflight/formal_evidence_summary_service.py
文件名：formal_evidence_summary_service.py
文件职责：
- 统一提炼正式赚钱证据摘要，供 cloud_review / rl_attribution 等只读分析链复用；
- 当前冠军收益证据必须由 current fair25d resolver 解析；`promotion_evidence_last.json` 仅保留只读发布摘要；
- 保证"正式赚钱证据摘要"口径集中维护，避免后续多处各写一份慢慢分家。
"""

from __future__ import annotations

import json as json
from collections.abc import Iterable  # noqa: F401 - used by rebound service export globals
from pathlib import Path
from types import FunctionType
from typing import Protocol

from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    build_held_quality_for_team_gate_shadow_summary,
)

DEFAULT_INPUT_ROOT = Path("runtime_data")


class _ServiceExportModule(Protocol):
    @property
    def SERVICE_EXPORT_NAMES(self) -> tuple[str, ...]: ...


from zservices.preflight import (
    formal_evidence_summary_core_compacts as _formal_evidence_summary_core_compacts,
    formal_evidence_summary_held_action as _formal_evidence_summary_held_action,
    formal_evidence_summary_payload as _formal_evidence_summary_payload,
    formal_evidence_summary_profit as _formal_evidence_summary_profit,
    formal_evidence_summary_team_gate as _formal_evidence_summary_team_gate,
    formal_evidence_summary_utils as _formal_evidence_summary_utils,
)


def _bind_service_export(function: FunctionType) -> FunctionType:
    rebound = FunctionType(
        function.__code__,
        globals(),
        function.__name__,
        function.__defaults__,
        function.__closure__,
    )
    rebound.__kwdefaults__ = function.__kwdefaults__
    rebound.__annotations__ = dict(function.__annotations__)
    rebound.__doc__ = function.__doc__
    rebound.__module__ = __name__
    return rebound


def _install_service_exports(*modules: _ServiceExportModule) -> None:
    for module in modules:
        for name in module.SERVICE_EXPORT_NAMES:
            value = getattr(module, name)
            globals()[name] = _bind_service_export(value) if isinstance(value, FunctionType) else value


_install_service_exports(
    _formal_evidence_summary_utils,
    _formal_evidence_summary_profit,
    _formal_evidence_summary_team_gate,
    _formal_evidence_summary_core_compacts,
    _formal_evidence_summary_held_action,
    _formal_evidence_summary_payload,
)

build_formal_evidence_summary = globals()["build_formal_evidence_summary"]
build_team_gate_context_summary = globals()["build_team_gate_context_summary"]

__all__ = [
    "DEFAULT_INPUT_ROOT",
    "build_formal_evidence_summary",
    "build_held_quality_for_team_gate_shadow_summary",
    "build_team_gate_context_summary",
]
