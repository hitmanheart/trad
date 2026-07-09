"""
文件路径：zservices/preflight/formal_evidence_summary_service.py
文件名：formal_evidence_summary_service.py
文件职责：
- 统一提炼正式赚钱证据摘要，供 cloud_review / rl_attribution 等只读分析链复用；
- 只读复用 `trading_plan_offline_eval_last.json` 与 `promotion_evidence_last.json`，不复制大报告正文；
- 保证"正式赚钱证据摘要"口径集中维护，避免后续多处各写一份慢慢分家。
"""

from __future__ import annotations

import json as json
from collections.abc import Iterable  # noqa: F401 - used by rebound service export globals
from pathlib import Path
from types import FunctionType
from typing import Protocol

from zservices.governance.manual_review_item_ids import (
    rl_step_c_bounded_transfer_item_id as rl_step_c_bounded_transfer_item_id,
)
from zservices.preflight.formal_evidence_summary_utils import RL_STEP_C_SYSTEM_REVIEW_FIELDS
from zservices.preflight.held_action_h3_independent_override_readiness_service import (
    build_h3_independent_override_readiness_summary,
)
from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    build_held_quality_for_team_gate_shadow_summary,
)

DEFAULT_INPUT_ROOT = Path("runtime_data")
_RL_STEP_C_SYSTEM_REVIEW_FIELDS = RL_STEP_C_SYSTEM_REVIEW_FIELDS


class _ServiceExportModule(Protocol):
    @property
    def SERVICE_EXPORT_NAMES(self) -> tuple[str, ...]: ...


from zservices.preflight import (
    formal_evidence_summary_core_compacts as _formal_evidence_summary_core_compacts,
    formal_evidence_summary_held_action as _formal_evidence_summary_held_action,
    formal_evidence_summary_layers as _formal_evidence_summary_layers,
    formal_evidence_summary_payload as _formal_evidence_summary_payload,
    formal_evidence_summary_profit as _formal_evidence_summary_profit,
    formal_evidence_summary_rl_mainline_io as _formal_evidence_summary_rl_mainline_io,
    formal_evidence_summary_rl_migration as _formal_evidence_summary_rl_migration,
    formal_evidence_summary_step_c as _formal_evidence_summary_step_c,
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
    _formal_evidence_summary_rl_mainline_io,
    _formal_evidence_summary_rl_migration,
    _formal_evidence_summary_profit,
    _formal_evidence_summary_team_gate,
    _formal_evidence_summary_step_c,
    _formal_evidence_summary_core_compacts,
    _formal_evidence_summary_held_action,
    _formal_evidence_summary_layers,
    _formal_evidence_summary_payload,
)

build_formal_evidence_summary = globals()["build_formal_evidence_summary"]
build_held_action_same_direction_assist_gate_summary = globals()["build_held_action_same_direction_assist_gate_summary"]
build_held_action_same_direction_assist_apply_candidate_compare_summary = globals()[
    "build_held_action_same_direction_assist_apply_candidate_compare_summary"
]
build_held_action_same_direction_assist_apply_request_summary = globals()[
    "build_held_action_same_direction_assist_apply_request_summary"
]
build_held_action_h3_stage_completion_summary = globals()["build_held_action_h3_stage_completion_summary"]
build_team_gate_context_summary = globals()["build_team_gate_context_summary"]
build_upstream_selection_repair_priority_summary = globals()["build_upstream_selection_repair_priority_summary"]
build_responsibility_layer_1_completion_summary = globals()["build_responsibility_layer_1_completion_summary"]
build_responsibility_layer_1_capability_handoff_summary = globals()[
    "build_responsibility_layer_1_capability_handoff_summary"
]
build_responsibility_layer_2_completion_summary = globals()["build_responsibility_layer_2_completion_summary"]
build_responsibility_layer_3_completion_summary = globals()["build_responsibility_layer_3_completion_summary"]
build_responsibility_layer_4_completion_summary = globals()["build_responsibility_layer_4_completion_summary"]
build_responsibility_layer_5_completion_summary = globals()["build_responsibility_layer_5_completion_summary"]
build_responsibility_layers_completion_overview = globals()["build_responsibility_layers_completion_overview"]
build_rl_step_c_next_apply_candidate_summary = globals()["build_rl_step_c_next_apply_candidate_summary"]

__all__ = [
    "DEFAULT_INPUT_ROOT",
    "build_formal_evidence_summary",
    "build_held_action_same_direction_assist_gate_summary",
    "build_held_action_same_direction_assist_apply_candidate_compare_summary",
    "build_held_action_same_direction_assist_apply_request_summary",
    "build_h3_independent_override_readiness_summary",
    "build_held_quality_for_team_gate_shadow_summary",
    "build_held_action_h3_stage_completion_summary",
    "build_team_gate_context_summary",
    "build_upstream_selection_repair_priority_summary",
    "build_responsibility_layer_1_completion_summary",
    "build_responsibility_layer_1_capability_handoff_summary",
    "build_responsibility_layer_2_completion_summary",
    "build_responsibility_layer_3_completion_summary",
    "build_responsibility_layer_4_completion_summary",
    "build_responsibility_layer_5_completion_summary",
    "build_responsibility_layers_completion_overview",
    "build_rl_step_c_next_apply_candidate_summary",
]
