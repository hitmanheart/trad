"""
文件路径：zservices/trading/replay/index_service.py
文件名：index_service.py
文件职责：
- 作为 trading/replay 子域的 canonical 入口；
- 统一收口 production_aligned_replay、stock-selection replay、held_action_replay_sandbox、trading_plan_backfill 的 import surface；
- 不改变任何回放、补缺或 sandbox 的业务语义、产物路径与护栏。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal, cast, overload

from zservices.trading.held_action_replay_sandbox_service import (
    DEFAULT_RUNTIME_INPUT_ROOT,
    DEFAULT_SANDBOX_ROOT,
    DEFAULT_TRADER_TYPES,
    run_held_action_replay_sandbox,
)
from zservices.trading.production_aligned_replay_service import (
    _build_stock_selector_snapshot,
    _content_digest_for_file_set,
    _file_content_identity,
    _load_replay_generation_base_config,
    adapt_generated_plan_orders_from_policy_raw,
    build_fra_comparability_qualification,
    build_plan_inputs_for_snapshot,
    build_replay_plan_generation_config,
    build_replay_sector_calibration_timeline,
    generate_production_aligned_replay_report,
    replay_cost_model_snapshot_matches_execution,
    resolve_replay_cost_model_snapshot,
    resolve_replay_sector_calibration_inputs,
    resolve_replay_window_coverage_facts,
)
from zservices.trading.stock_selection_snapshot_replay_service import (
    build_formal_current_replay_request_identity,
    build_stock_selection_replay_runtime_inputs_identity,
    calculate_stock_selection_replay_fingerprint,
    replay_stock_selection_history_for_days,
    validate_stock_selection_snapshot_time_alignment,
)
from zservices.trading.trading_plan_backfill_service import (
    BackfillResult,
    backfill_missing_trader_plans,
)


@overload
def run_replay_tool(
    *, tool_kind: Literal["trading_plan_backfill"], **kwargs: object
) -> BackfillResult: ...


@overload
def run_replay_tool(*, tool_kind: str, **kwargs: object) -> object: ...


def run_replay_tool(*, tool_kind: str, **kwargs: object) -> object:
    kind = str(tool_kind or "").strip().lower()
    if kind == "production_aligned_replay":
        return cast(Callable[..., object], generate_production_aligned_replay_report)(**kwargs)
    if kind == "held_action_replay_sandbox":
        return cast(Callable[..., object], run_held_action_replay_sandbox)(**kwargs)
    if kind == "trading_plan_backfill":
        return cast(Callable[..., object], backfill_missing_trader_plans)(**kwargs)
    raise ValueError(f"unsupported_replay_tool_kind:{tool_kind}")


__all__ = [
    "DEFAULT_RUNTIME_INPUT_ROOT",
    "DEFAULT_SANDBOX_ROOT",
    "DEFAULT_TRADER_TYPES",
    "run_replay_tool",
    "generate_production_aligned_replay_report",
    "_build_stock_selector_snapshot",
    "_content_digest_for_file_set",
    "_file_content_identity",
    "_load_replay_generation_base_config",
    "adapt_generated_plan_orders_from_policy_raw",
    "build_plan_inputs_for_snapshot",
    "build_replay_plan_generation_config",
    "build_replay_sector_calibration_timeline",
    "replay_cost_model_snapshot_matches_execution",
    "resolve_replay_cost_model_snapshot",
    "resolve_replay_sector_calibration_inputs",
    "resolve_replay_window_coverage_facts",
    "build_fra_comparability_qualification",
    "build_formal_current_replay_request_identity",
    "build_stock_selection_replay_runtime_inputs_identity",
    "calculate_stock_selection_replay_fingerprint",
    "replay_stock_selection_history_for_days",
    "validate_stock_selection_snapshot_time_alignment",
    "run_held_action_replay_sandbox",
    "backfill_missing_trader_plans",
]
