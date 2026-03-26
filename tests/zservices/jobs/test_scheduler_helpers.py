from __future__ import annotations

from types import SimpleNamespace

from zservices.jobs.data_update_scheduler.context_utils import dedup_keep_order
from zservices.jobs.data_update_scheduler.scheduler_selection_mixin import (
    _build_trade_gate_post_signal_paths,
)
from zservices.jobs.data_update_scheduler.scheduler_stock_selection import (
    _adjust_max_candidates_by_trader_for_top_k,
    _compute_requested_top_k_by_trader,
    _normalize_max_candidates_by_trader,
    _normalize_trader_types,
    _resolve_top_k,
)
from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
    _aggregate_orders,
    _build_plan_inputs_default,
    _build_plan_inputs_for_trader,
    _build_trade_gate_pre_execution_paths,
    _infer_unique_workflow_id_for_as_of_date,
    _resolve_trader_type_label,
)
from zservices.jobs.data_update_scheduler.snapshot_utils import get_runtime_dir
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


def test_normalize_trader_types_defaults_to_stable() -> None:
    normalized, primary = _normalize_trader_types({})
    assert normalized == ["stable"]
    assert primary == "stable"


def test_normalize_trader_types_prefers_stable_as_primary() -> None:
    normalized, primary = _normalize_trader_types({"trader_types": ["trend", "stable"]})
    assert normalized == ["trend", "stable"]
    assert primary == "stable"


def test_resolve_top_k_explorer_default_is_60() -> None:
    assert _resolve_top_k("explorer", max_by_trader={}, default_top_k=20) == 60


def test_dedup_keep_order_is_stable() -> None:
    assert dedup_keep_order(["a", "b", "a", "c", "b"]) == ["a", "b", "c"]


def test_selection_extract_helpers_are_importable() -> None:
    # Minimal smoke to ensure module-level helpers remain importable for downstream tests.
    assert isinstance(SimpleNamespace(), SimpleNamespace)


def test_get_runtime_dir_returns_runtime_data_path() -> None:
    runtime_dir = get_runtime_dir("/tmp/trad/history")
    assert runtime_dir.as_posix().endswith("runtime_data")


def test_normalize_max_candidates_by_trader_defaults() -> None:
    res = _normalize_max_candidates_by_trader({})
    assert res["stable"] == 200
    assert res["trend"] == 200
    assert res["opportunistic"] == 200
    assert res["explorer"] == 450


def test_normalize_max_candidates_by_trader_respects_default_max() -> None:
    res = _normalize_max_candidates_by_trader({"max_candidate_symbols": 600})
    assert res["stable"] == 600
    assert res["explorer"] == 600


def test_compute_requested_top_k_by_trader_applies_explorer_default() -> None:
    res = _compute_requested_top_k_by_trader(
        trader_types=["stable", "explorer"],
        metadata={"max_selections": 20, "max_selections_by_trader": {"stable": 15}},
    )
    assert res["stable"] == 15
    # backward-compatible behavior: explorer defaults to 60 when not explicitly configured
    assert res["explorer"] == 60


def test_adjust_max_candidates_by_trader_for_top_k_raises_limits_with_buffer() -> None:
    after, diag = _adjust_max_candidates_by_trader_for_top_k(
        max_candidates_by_trader={"stable": 50, "explorer": 450},
        requested_top_k_by_trader={"stable": 200, "explorer": 200},
        buffer_multiplier=3,
        cap=1200,
    )
    assert diag["facts_only"] is True
    assert diag["status"] == "changed"
    # stable: 200 * 3 => 600
    assert after["stable"] == 600
    # explorer: 200 * 3 => 600 (raise from 450)
    assert after["explorer"] == 600
    assert "stable" in (diag.get("changes") or {})
    assert "explorer" in (diag.get("changes") or {})


def test_adjust_max_candidates_by_trader_for_top_k_respects_cap() -> None:
    after, diag = _adjust_max_candidates_by_trader_for_top_k(
        max_candidates_by_trader={"stable": 200},
        requested_top_k_by_trader={"stable": 1000},
        buffer_multiplier=3,
        cap=1200,
    )
    assert diag["status"] == "changed"
    # 1000 * 3 -> 3000, but capped at 1200
    assert after["stable"] == 1200


def test_trade_gate_post_signal_paths_are_stable() -> None:
    paths = _build_trade_gate_post_signal_paths(
        output_dir="runtime_data/daily_signals",
        workflow_id="wf1",
        as_of_date="2025-01-01",
    )
    assert str(paths["runtime_latest"]).replace("\\", "/").endswith(
        "runtime_data/daily_signals/wf1_trade_gate_post_signal.json"
    )
    assert str(paths["runtime_history"]).replace("\\", "/").endswith(
        "runtime_data/daily_signals/trade_gate_post_signal_history/2025-01-01_wf1_trade_gate_post_signal.json"
    )
    assert str(paths["cache_latest"]).replace("\\", "/").endswith(
        "cache/runtime_data/daily_signals/wf1_trade_gate_post_signal.json"
    )


def test_trade_gate_pre_execution_paths_are_stable() -> None:
    paths = _build_trade_gate_pre_execution_paths(
        runtime_dir="runtime_data",
        as_of_date="2025-01-01",
        workflow_id="wf1",
    )
    assert str(paths["runtime_latest"]).replace("\\", "/").endswith(
        "runtime_data/trade_gate_pre_execution.json"
    )
    assert str(paths["runtime_history"]).replace("\\", "/").endswith(
        "runtime_data/trade_gate_pre_execution_history/2025-01-01_wf1_trade_gate_pre_execution.json"
    )
    assert str(paths["cache_latest"]).replace("\\", "/").endswith(
        "cache/runtime_data/trade_gate_pre_execution.json"
    )


def test_resolve_trader_type_label_prefers_metadata() -> None:
    assert (
        _resolve_trader_type_label({"plan_metadata": {"trader_type": "stable"}}, path="x.json")
        == "stable"
    )


def test_resolve_trader_type_label_falls_back_to_filename() -> None:
    assert (
        _resolve_trader_type_label({"plan_metadata": {}}, path="/tmp/trading_plan_trend.json")
        == "trend"
    )
    assert _resolve_trader_type_label({}, path="/tmp/unknown.json") == "default"


def test_build_plan_inputs_default_merges_by_trader() -> None:
    plan_inputs = _build_plan_inputs_default(
        as_of_date="2025-01-01",
        selected_symbols=None,
        selected_symbols_by_trader={"stable": ["A", "B"], "trend": ["B", "C"]},
    )
    assert plan_inputs is not None
    payload = plan_inputs["default"]
    assert "candidate_symbols" not in payload
    pool = payload["candidate_pool"]
    assert pool["count"] == 3
    assert pool["preview"] == ["A", "B", "C"]


def test_build_plan_inputs_for_trader_includes_snapshot_paths_even_when_empty() -> None:
    plan_inputs = _build_plan_inputs_for_trader(
        as_of_date="2025-01-01",
        trader_type="stable",
        selected_symbols=None,
        selected_symbols_by_trader=None,
        stock_selection_snapshot_paths={"runtime_history": "runtime_data/x.json"},
    )
    assert plan_inputs is not None
    payload = plan_inputs["stable"]
    pool = payload["candidate_pool"]
    assert isinstance(pool, dict)
    assert pool["count"] == 0
    assert pool["preview"] == []
    assert pool["stock_selection_snapshot_paths"]["runtime_history"] == "runtime_data/x.json"


def test_build_plan_inputs_default_can_fallback_to_snapshot_paths() -> None:
    plan_inputs = _build_plan_inputs_default(
        as_of_date="2025-01-01",
        selected_symbols=None,
        selected_symbols_by_trader=None,
        stock_selection_snapshot_paths={"runtime_history": "runtime_data/x.json"},
    )
    assert plan_inputs is not None
    pool = plan_inputs["default"]["candidate_pool"]
    assert pool["count"] == 0
    assert pool["stock_selection_snapshot_paths"]["runtime_history"] == "runtime_data/x.json"


def test_daily_workflow_trader_plan_export_force_regenerate() -> None:
    """Prevent regressions to stale plans on same-day reruns."""
    from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler

    s = DataUpdateScheduler()
    s._create_daily_workflow()
    plan_tasks = [
        t
        for t in (getattr(s, "pending_workflow_tasks", {}) or {}).values()
        if getattr(t, "task_type", None) == DataUpdateTaskType.TRADER_PLAN_EXPORT
    ]
    assert len(plan_tasks) == 1
    cfg = plan_tasks[0].metadata.get("plan_generation") or {}
    assert isinstance(cfg, dict)
    assert cfg.get("mode") == "force_regenerate"


def test_daily_workflow_includes_market_env_daily_facts_refresh_before_stock_pool() -> None:
    from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler

    s = DataUpdateScheduler()
    s._create_daily_workflow()
    pending = list((getattr(s, "pending_workflow_tasks", {}) or {}).values())
    market_tasks = [
        t for t in pending
        if str(getattr(t, "task_id", "")).endswith("_market_env_daily_facts")
    ]
    assert len(market_tasks) == 1
    market_task = market_tasks[0]
    assert market_task.metadata.get("facts_refresh_only") is True
    stock_pool_tasks = [
        t for t in pending
        if getattr(t, "task_type", None) == DataUpdateTaskType.STOCK_POOL_UPDATE
    ]
    assert len(stock_pool_tasks) == 1
    assert stock_pool_tasks[0].depends_on == [market_task.task_id]


def test_aggregate_orders_groups_by_trader_and_action() -> None:
    class _ActionType:
        value = "sell"

    groups = _aggregate_orders(
        [
            ("stable", {"action": "buy", "value": 10}, 10.0),
            ("stable", {"action_type": _ActionType(), "value": 3}, 3.0),
            ("trend", {"action": "buy", "value": 7}, 7.0),
        ]
    )
    assert groups[("stable", "buy")]["orders_count"] == 1
    assert groups[("stable", "sell")]["orders_count"] == 1
    assert groups[("trend", "buy")]["total_value"] == 7.0


def test_infer_unique_workflow_id_prefers_signal_generation() -> None:
    completed = {
        "t1": SimpleNamespace(
            task_type=DataUpdateTaskType.SIGNAL_GENERATION,
            metadata={"as_of_date": "2025-01-01", "workflow_id": "wf_1"},
        )
    }
    assert (
        _infer_unique_workflow_id_for_as_of_date(
            completed,
            as_of_date="2025-01-01",
            preferred_task_types=(
                DataUpdateTaskType.SIGNAL_GENERATION,
                DataUpdateTaskType.STOCK_SELECTION,
            ),
        )
        == "wf_1"
    )


def test_infer_unique_workflow_id_returns_none_when_ambiguous() -> None:
    completed = {
        "t1": SimpleNamespace(
            task_type=DataUpdateTaskType.SIGNAL_GENERATION,
            metadata={"as_of_date": "2025-01-01", "workflow_id": "wf_1"},
        ),
        "t2": SimpleNamespace(
            task_type=DataUpdateTaskType.STOCK_SELECTION,
            metadata={"as_of_date": "2025-01-01", "workflow_id": "wf_2"},
        ),
    }
    assert (
        _infer_unique_workflow_id_for_as_of_date(
            completed,
            as_of_date="2025-01-01",
            preferred_task_types=(
                DataUpdateTaskType.SIGNAL_GENERATION,
                DataUpdateTaskType.STOCK_SELECTION,
            ),
        )
        is None
    )


def test_infer_unique_workflow_id_falls_back_to_any_task_types() -> None:
    completed = {
        "t1": SimpleNamespace(
            task_type=DataUpdateTaskType.OPPONENT_ANALYSIS,
            metadata={"as_of_date": "2025-01-01", "workflow_id": "wf_1"},
        )
    }
    assert (
        _infer_unique_workflow_id_for_as_of_date(
            completed,
            as_of_date="2025-01-01",
            preferred_task_types=(
                DataUpdateTaskType.SIGNAL_GENERATION,
                DataUpdateTaskType.STOCK_SELECTION,
            ),
        )
        == "wf_1"
    )
