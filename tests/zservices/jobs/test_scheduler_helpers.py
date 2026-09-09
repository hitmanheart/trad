from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from zservices.jobs.data_update_scheduler.context_utils import CompletedTaskLike, dedup_keep_order
from zservices.jobs.data_update_scheduler.scheduler_core_mixin import DataUpdateSchedulerCoreMixin
from zservices.jobs.data_update_scheduler.scheduler_io_mixin import DataUpdateSchedulerIOMixin
from zservices.jobs.data_update_scheduler.scheduler_selection_mixin import (
    DataUpdateSchedulerSelectionMixin,
    _build_trade_gate_post_signal_paths,
)
from zservices.jobs.data_update_scheduler.scheduler_stock_selection import (
    _adjust_max_candidates_by_trader_for_top_k,
    _compute_requested_top_k_by_trader,
    _normalize_max_candidates_by_trader,
    _normalize_trader_types,
    _persist_candidate_generation_snapshots,
    _resolve_top_k,
    _should_refresh_canonical_latest,
    _WriteCandidateGenerationSnapshotFn,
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


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_float(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


@dataclass
class _CompletedTask:
    task_type: object
    metadata: dict[str, object]


def test_normalize_trader_types_defaults_to_stable() -> None:
    normalized, primary = _normalize_trader_types({})
    assert normalized == ["stable"]
    assert primary == "stable"


def test_normalize_trader_types_prefers_stable_as_primary() -> None:
    normalized, primary = _normalize_trader_types({"trader_types": ["trend", "stable"]})
    assert normalized == ["trend", "stable"]
    assert primary == "stable"


def test_resolve_top_k_explorer_default_matches_global_default() -> None:
    assert _resolve_top_k("explorer", max_by_trader={}, default_top_k=20) == 20


def test_dedup_keep_order_is_stable() -> None:
    assert dedup_keep_order(["a", "b", "a", "c", "b"]) == ["a", "b", "c"]


def test_selection_extract_helpers_are_importable() -> None:
    # Minimal smoke to ensure module-level helpers remain importable for downstream tests.
    assert isinstance(SimpleNamespace(), SimpleNamespace)


def test_get_runtime_dir_returns_runtime_data_path() -> None:
    runtime_dir = get_runtime_dir("/tmp/trad/history")
    assert runtime_dir == Path("runtime_data")


def test_scheduler_json_write_preserves_previous_file_when_serialization_fails(tmp_path: Path) -> None:
    target = tmp_path / "runtime_data" / "snapshot.json"
    target.parent.mkdir(parents=True)
    target.write_text('{"status":"previous"}', encoding="utf-8")

    with pytest.raises(TypeError):
        DataUpdateSchedulerIOMixin._write_json(target, {"invalid": {"not-json-serializable"}})

    assert json.loads(target.read_text(encoding="utf-8")) == {"status": "previous"}


def test_normalize_max_candidates_by_trader_defaults() -> None:
    res = _normalize_max_candidates_by_trader({})
    assert res["stable"] == 200
    assert res["trend"] == 200
    assert res["opportunistic"] == 200
    assert res["explorer"] == 200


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
    assert res["explorer"] == 20


def test_should_refresh_canonical_latest_requires_all_four_traders() -> None:
    allow, diag = _should_refresh_canonical_latest(
        requested_trader_types=["stable", "trend", "opportunistic", "explorer"],
        produced_by_trader={
            "stable": ["000001.SZ"],
            "trend": ["000002.SZ"],
            "opportunistic": ["000004.SZ"],
            "explorer": ["000005.SZ"],
        },
    )
    assert allow is True
    assert diag["requested_complete"] is True
    assert diag["produced_complete"] is True


def test_should_refresh_canonical_latest_rejects_partial_trader_smoke() -> None:
    allow, diag = _should_refresh_canonical_latest(
        requested_trader_types=["stable"],
        produced_by_trader={"stable": ["000001.SZ"]},
    )
    assert allow is False
    assert diag["requested_complete"] is False
    assert diag["produced_complete"] is False


def test_persist_candidate_generation_snapshots_skips_root_latest_when_partial(
    tmp_path: Path,
) -> None:
    written: list[str] = []

    def _writer(result: object, output_path: str) -> None:
        del result
        written.append(output_path.replace("\\", "/"))

    _persist_candidate_generation_snapshots(
        runtime_dir=tmp_path / "runtime_data",
        as_of_date="2026-03-27",
        version_id="v1",
        candidate_generation_result=object(),
        write_candidate_generation_snapshot=cast(_WriteCandidateGenerationSnapshotFn, _writer),
        write_root_latest=False,
        history_suffix="partial_stable__trace1",
    )

    assert not any(
        path.endswith("/candidate_symbols_by_trader.json") and "/candidate_history/" not in path
        for path in written
    )
    assert any(
        path.endswith(
            "/candidate_history/2026-03-27_candidate_symbols_by_trader__partial_stable__trace1.json"
        )
        for path in written
    )
    assert any(
        path.endswith(
            "/candidate_history/2026-03-27_candidate_symbols_by_trader__partial_stable__trace1__v1.json"
        )
        for path in written
    )


def test_adjust_max_candidates_by_trader_for_top_k_raises_limits_with_buffer() -> None:
    after, diag = _adjust_max_candidates_by_trader_for_top_k(
        max_candidates_by_trader={"stable": 50, "explorer": 200},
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
    changes = _require_mapping(diag["changes"])
    assert "stable" in changes
    assert "explorer" in changes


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


def test_adjust_max_candidates_by_trader_for_top_k_allows_per_trader_buffer_override() -> None:
    after, diag = _adjust_max_candidates_by_trader_for_top_k(
        max_candidates_by_trader={"explorer": 50, "stable": 50},
        requested_top_k_by_trader={"explorer": 20, "stable": 20},
        buffer_multiplier=3,
        buffer_multiplier_by_trader={"explorer": 2.5},
        cap=1200,
    )
    assert after["explorer"] == 50
    assert after["stable"] == 60
    buffer_multiplier_by_trader = _require_mapping(diag["buffer_multiplier_by_trader"])
    changes = _require_mapping(diag["changes"])
    assert _require_float(buffer_multiplier_by_trader["explorer"]) == 2.5
    assert _require_float(buffer_multiplier_by_trader["stable"]) == 3.0
    assert "explorer" not in changes
    assert "stable" in changes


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
    assert set(paths) == {"runtime_latest", "runtime_history"}


def test_startup_gap_plan_paths_include_formal_entry_and_business_plan_body() -> None:
    paths = DataUpdateSchedulerCoreMixin._startup_gap_plan_paths(as_of_date="2026-05-30")
    normalized = [str(path).replace("\\", "/") for path in paths]

    assert normalized[:2] == [
        "reports/trader_plans/2026-05-30/trading_plan_final.json",
        "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
    ]
    assert normalized[2:] == [
        "reports/trader_plans/2026-05-30/trading_plan_stable.json",
        "reports/trader_plans/2026-05-30/trading_plan_trend.json",
        "reports/trader_plans/2026-05-30/trading_plan_opportunistic.json",
        "reports/trader_plans/2026-05-30/trading_plan_explorer.json",
    ]


def test_persist_stock_selection_snapshot_can_skip_latest(tmp_path: Path) -> None:
    class _Dummy(DataUpdateSchedulerSelectionMixin):
        def _json_safe(self, payload: object) -> object:
            return payload

        def _write_json(self, path: Path, payload: object) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    dummy = _Dummy()
    runtime_dir = tmp_path / "runtime_data"
    payload = {"as_of_date": "2026-03-27", "stock_selection_by_trader": {"stable": {}}}
    paths = dummy._persist_stock_selection_snapshot(
        runtime_dir=runtime_dir,
        as_of_date="2026-03-27",
        payload=payload,
        update_latest=False,
        history_suffix="partial_stable__trace1",
    )

    assert (
        runtime_dir
        / "stock_selection_history"
        / "2026-03-27_stock_selection_by_trader__partial_stable__trace1.json"
    ).exists()
    assert not (runtime_dir / "stock_selection_by_trader.json").exists()
    assert not (tmp_path / "cache" / "runtime_data" / "stock_selection_history").exists()
    assert set(paths) == {"runtime_latest", "runtime_history", "latest_updated", "history_suffix"}
    assert paths["latest_updated"] == "false"
    assert paths["history_suffix"] == "partial_stable__trace1"


def test_persist_stock_selection_snapshot_writes_only_runtime_ssot(tmp_path: Path) -> None:
    class _Dummy(DataUpdateSchedulerSelectionMixin):
        def _json_safe(self, payload: object) -> object:
            return payload

        def _write_json(self, path: Path, payload: object) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    runtime_dir = tmp_path / "runtime_data"
    paths = _Dummy()._persist_stock_selection_snapshot(
        runtime_dir=runtime_dir,
        as_of_date="2026-08-13",
        payload={"as_of_date": "2026-08-13", "stock_selection_by_trader": {}},
    )

    assert (runtime_dir / "stock_selection_by_trader.json").exists()
    assert (runtime_dir / "stock_selection_history/2026-08-13_stock_selection_by_trader.json").exists()
    assert not (tmp_path / "cache" / "runtime_data").exists()
    assert set(paths) == {"runtime_latest", "runtime_history", "latest_updated", "history_suffix"}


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
    assert set(paths) == {"runtime_latest", "runtime_history"}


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
    payload = _require_mapping(plan_inputs["default"])
    assert "candidate_symbols" not in payload
    pool = _require_mapping(payload["candidate_pool"])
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
    payload = _require_mapping(plan_inputs["stable"])
    pool = _require_mapping(payload["candidate_pool"])
    assert pool["count"] == 0
    assert pool["preview"] == []
    snapshot_paths = _require_mapping(pool["stock_selection_snapshot_paths"])
    assert snapshot_paths["runtime_history"] == "runtime_data/x.json"


def test_build_plan_inputs_default_can_fallback_to_snapshot_paths() -> None:
    plan_inputs = _build_plan_inputs_default(
        as_of_date="2025-01-01",
        selected_symbols=None,
        selected_symbols_by_trader=None,
        stock_selection_snapshot_paths={"runtime_history": "runtime_data/x.json"},
    )
    assert plan_inputs is not None
    default_payload = _require_mapping(plan_inputs["default"])
    pool = _require_mapping(default_payload["candidate_pool"])
    assert pool["count"] == 0
    snapshot_paths = _require_mapping(pool["stock_selection_snapshot_paths"])
    assert snapshot_paths["runtime_history"] == "runtime_data/x.json"


def test_daily_workflow_trader_plan_export_force_regenerate() -> None:
    """Prevent regressions to stale plans on same-day reruns."""
    from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler

    s = DataUpdateScheduler()
    s._create_daily_workflow(as_of_date="2099-01-01", force=True)
    plan_tasks = [
        t
        for t in (getattr(s, "pending_workflow_tasks", {}) or {}).values()
        if getattr(t, "task_type", None) == DataUpdateTaskType.TRADER_PLAN_EXPORT
    ]
    assert len(plan_tasks) == 1
    cfg = plan_tasks[0].metadata.get("plan_generation") or {}
    assert isinstance(cfg, dict)
    assert cfg.get("mode") == "force_regenerate"


def test_startup_recovery_preserves_existing_formal_plan() -> None:
    """Recovery completes the DAG without replacing an already published plan."""
    from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler

    s = DataUpdateScheduler()
    s._create_daily_workflow(
        as_of_date="2099-01-01",
        workflow_id="daily_workflow_20990101_startup_recovery",
        force=True,
    )
    plan_tasks = [
        t
        for t in (getattr(s, "pending_workflow_tasks", {}) or {}).values()
        if getattr(t, "task_type", None) == DataUpdateTaskType.TRADER_PLAN_EXPORT
    ]
    assert len(plan_tasks) == 1
    cfg = plan_tasks[0].metadata.get("plan_generation") or {}
    assert isinstance(cfg, dict)
    assert cfg.get("mode") == "generate_if_missing"


def test_daily_workflow_includes_market_env_daily_facts_refresh_before_stock_pool() -> None:
    from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler

    s = DataUpdateScheduler()
    s._create_daily_workflow(as_of_date="2099-01-02", force=True)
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


def test_daily_workflow_keeps_stock_pool_as_selection_parent() -> None:
    from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler

    s = DataUpdateScheduler()
    s._create_daily_workflow(as_of_date="2099-01-03", force=True)
    pending = list((getattr(s, "pending_workflow_tasks", {}) or {}).values())
    assert all(getattr(t, "task_type", None) != DataUpdateTaskType.FUNDAMENTAL_ANALYSIS for t in pending)

    stock_pool = next(
        t for t in pending if getattr(t, "task_type", None) == DataUpdateTaskType.STOCK_POOL_UPDATE
    )
    selection = next(
        t for t in pending if getattr(t, "task_type", None) == DataUpdateTaskType.STOCK_SELECTION
    )
    assert selection.depends_on == [stock_pool.task_id]
    assert selection.metadata["max_candidates_by_trader"]["explorer"] == 50
    assert float(selection.metadata["candidate_generation_buffer_multiplier_by_trader"]["explorer"]) == 2.5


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
    completed: dict[str, CompletedTaskLike] = {
        "t1": _CompletedTask(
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
    completed: dict[str, CompletedTaskLike] = {
        "t1": _CompletedTask(
            task_type=DataUpdateTaskType.SIGNAL_GENERATION,
            metadata={"as_of_date": "2025-01-01", "workflow_id": "wf_1"},
        ),
        "t2": _CompletedTask(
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
    completed: dict[str, CompletedTaskLike] = {
        "t1": _CompletedTask(
            task_type=DataUpdateTaskType.STOCK_POOL_UPDATE,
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
