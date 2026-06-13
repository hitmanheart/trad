"""
文件路径：tests/unit/zservices/test_scheduler_trader_plan_export_defaults.py
文件名：test_scheduler_trader_plan_export_defaults.py
主要功能/职责：回归保护：TRADER_PLAN_EXPORT 的默认行为必须"显式开关"，避免隐式切换 canonical 计划产物。
"""

from __future__ import annotations


def test_trader_plan_export_defaults_are_conservative() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _resolve_gate_version_id,
        _resolve_prefer_governed_output,
    )

    meta: dict[str, object] = {}
    assert _resolve_gate_version_id(meta) == "gate_v1_preview"
    assert _resolve_prefer_governed_output(meta) is False


def test_prefer_governed_output_is_decoupled_from_gate_version() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _resolve_gate_version_id,
        _resolve_prefer_governed_output,
    )

    meta: dict[str, object] = {"gate_version_id": "gate_v1_governed_artifacts"}
    assert _resolve_gate_version_id(meta) == "gate_v1_governed_artifacts"
    assert _resolve_prefer_governed_output(meta) is False


def test_prefer_governed_output_respects_explicit_metadata() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _resolve_prefer_governed_output,
    )

    assert _resolve_prefer_governed_output({"prefer_governed_output": True}) is True
    assert _resolve_prefer_governed_output({"prefer_governed_output": False}) is False


def test_distribution_t_track_adjustment_defaults_are_conservative() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _resolve_distribution_t_track_adjustment_enabled,
        _resolve_distribution_t_track_refresh_brief,
        _resolve_distribution_t_track_refresh_signals,
        _resolve_distribution_t_track_usage_boundary,
    )

    meta: dict[str, object] = {}
    assert _resolve_distribution_t_track_adjustment_enabled(meta) is False
    assert _resolve_distribution_t_track_usage_boundary(meta) == "research_only"
    assert _resolve_distribution_t_track_refresh_brief(meta) is False
    assert _resolve_distribution_t_track_refresh_signals(meta) is False
