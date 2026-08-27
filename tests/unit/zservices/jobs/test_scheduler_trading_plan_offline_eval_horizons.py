"""
文件路径：tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py
文件名：test_scheduler_trading_plan_offline_eval_horizons.py
文件职责：保护 scheduled trading_plan_offline_eval 的 horizon 解析与隔离 fair25d 研究证据完整性。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import NoReturn

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
    _build_fair25d_baseline_refresh_plan,
    _find_latest_research_current_incumbents_fair25d,
    _rebuild_current_selector_snapshots_for_fair25d,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority
from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_SEMANTICS


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


def _require_strings(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return value


def _scheduler() -> DataUpdateSchedulerTrainingMixin:
    return DataUpdateSchedulerTrainingMixin()


def _selector_activation(*, boundary: str = "2026-05-01") -> dict[str, object]:
    return {
        "status": "ok",
        "version_id": "selector-current",
        "registry_updated_at": f"{boundary}T17:00:00",
        "plan_dates_must_be_strictly_after": boundary,
        "model_path_by_trader": {},
    }


def _patch_selector_activation(
    monkeypatch: pytest.MonkeyPatch,
    *,
    boundary: str = "2026-05-01",
) -> None:
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.resolve_current_stock_selector_activation",
        lambda: _selector_activation(boundary=boundary),
    )


def _required_research_results(
    *,
    horizon: int = 25,
    effective_status: str = "ok",
    replay_mode: str = "formal_current_order_based_v1",
) -> dict[str, object]:
    results: dict[str, object] = {}
    for trader in ["stable", "trend", "opportunistic", "explorer"]:
        results[f"{trader}__{int(horizon)}"] = {
            "effective_25d_evidence": {
                "status": str(effective_status),
                "days_total": 25,
                "days_with_any_signal": 20,
                "days_with_valid_decision": 25,
                "effective_signal_ratio": 0.80,
                "valid_decision_ratio": 1.0,
                "plan_coverage_ratio": 1.0,
            },
            "plan_coverage_ratio": 1.0,
            "candidate": {
                "metrics": {"success": True, "total_return": 0.01},
                "replay_mode": str(replay_mode),
                "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
            },
        }
    return results


def _write_research_fair25d_plan_root(*, root: Path, invalid_first_plan: bool) -> None:
    traders = ["stable", "trend", "opportunistic", "explorer"]
    for day_index in range(25):
        day = root / f"2026-06-{day_index + 1:02d}"
        for trader in traders:
            payload: dict[str, object] = {
                "plan_metadata": {
                    "as_of_date": day.name,
                    "trader_type": trader,
                    "generator_id": "unit_test",
                },
                "trading_plan": {"status": "success", "orders": []},
                "signals": [],
            }
            if invalid_first_plan and day_index == 0 and trader == "stable":
                payload = {"plan_metadata": {}, "trading_plan": {}, "signals": []}
            path = day / f"trading_plan_{trader}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _write_point_in_time_snapshot_root(*, root: Path, as_of_date: str) -> None:
    """Write the minimum valid selector snapshot provenance for a fair25d fixture."""
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{as_of_date}_stock_selection_by_trader.json").write_text(
        json.dumps(
            {
                "as_of_date": as_of_date,
                "candidate_pool_time_alignment": {
                    "status": "ok",
                    "policy_version": "candidate_pool_point_in_time_v1",
                    "as_of_date": as_of_date,
                    "stock_pool_source": "historical_stock_pool_v1_replay_adapter",
                    "universe_source": "stock_pool_as_of_symbols",
                },
                "stock_selection_by_trader": {
                    trader: {
                        "diagnostics": {
                            "topk_policy": {
                                "source": "model_version_contracts.STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK",
                                "topk": 20,
                            }
                        }
                    }
                    for trader in ("stable", "trend", "opportunistic", "explorer")
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_resolve_offline_eval_horizons_includes_configured_research_horizon(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: 25
        if path == "trading_plan_generation.offline_eval_horizon"
        else default,
    )

    assert _scheduler()._resolve_offline_eval_horizons(task_metadata={}) == [25]


def test_resolve_offline_eval_horizons_keeps_explicit_request_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda path, default=None: 25
        if path == "trading_plan_generation.offline_eval_horizon"
        else default,
    )

    assert _scheduler()._resolve_offline_eval_horizons(task_metadata={"horizons": [10, "bad", 0]}) == [
        10,
        25,
    ]


def test_offline_eval_scheduler_no_longer_auto_refreshes_trading_policy_tuning() -> None:
    src = Path(
        "zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/"
        "scheduler_training_mixin_trading_plan_offline_eval.py"
    ).read_text(encoding="utf-8")

    assert "generate_trading_policy_tuning_report" not in src
    assert "trading_policy_tuning_default_refresh_retired" in src


def test_fair25d_freshness_reuses_canonical_resolver_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.resolve_current_research_fair25d_evidence",
        lambda **kwargs: {
            "status": "rejected",
            "reason": "research_fair25d_current_incumbents_fingerprint_mismatch",
            "runtime_path": "runtime_data/stale.json",
            "evaluation_target_source": kwargs["evaluation_target_source"],
        },
    )

    result = _find_latest_research_current_incumbents_fair25d()

    assert result["status"] == "rejected"
    assert result["reason"] == "research_fair25d_current_incumbents_fingerprint_mismatch"
    assert result["evaluation_target_source"] == "policy_raw_seat_local"


def test_fair25d_freshness_keeps_scheduler_specific_snapshot_scope_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    runtime_path = tmp_path / "runtime_data" / "current_runtime.json"
    runtime_path.parent.mkdir(parents=True)
    runtime_path.write_text(
        json.dumps(
            {
                "request": {
                    "window_sampling": "latest_only",
                    "snapshot_root": "runtime_data/stock_selection_history",
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.resolve_current_research_fair25d_evidence",
        lambda **kwargs: {
            "status": "ok",
            "runtime_path": runtime_path.as_posix(),
            "window_end": "2026-07-03",
            "evaluation_target_source": kwargs["evaluation_target_source"],
        },
    )

    result = _find_latest_research_current_incumbents_fair25d()

    assert result["status"] == "rejected"
    assert result["reason"] == "research_fair25d_requires_isolated_current_selector_snapshots"


def test_precheck_forces_regenerate_when_latest_lacks_fair25d_research_evidence(
    tmp_path: Path,
) -> None:
    """Same window_end is not enough: the isolated report must contain complete fair25d evidence."""
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir()
    last_path = runtime_dir / "trading_plan_offline_eval_last.json"
    last_path.write_text(
        json.dumps(
            {
                "window_end": "2026-07-03",
                "results": {
                    "stable__60": {"candidate": {"metrics": {"success": True}}},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    precheck, required = _scheduler()._maybe_force_regenerate_for_required_research_evidence(
        precheck={
            "facts_only": True,
            "should_generate": False,
            "reason": "window_end_already_evaluated",
            "latest_plan_window_end": "2026-07-03",
            "last_offline_eval_window_end": "2026-07-03",
        },
        offline_eval_last_path=last_path,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        horizons=[25],
    )

    assert required is not None
    assert precheck["should_generate"] is True
    assert precheck["reason"] == "offline_eval_last_missing_required_research_evidence"
    assert required["ok"] is False
    assert "stable__25" in _require_strings(required["missing_keys"])


def test_precheck_rejects_signal_target_position_as_formal_fair25d_evidence(tmp_path: Path) -> None:
    """Signal-state diagnostics must not masquerade as formal order-execution evidence."""
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir()
    last_path = runtime_dir / "trading_plan_offline_eval_last.json"
    results = _required_research_results(horizon=25, effective_status="ok")
    for row in results.values():
        candidate = _require_mapping(_require_mapping(row)["candidate"])
        candidate["replay_mode"] = "signals_target_position_v1"
    last_path.write_text(
        json.dumps({"window_end": "2026-07-03", "results": results}, ensure_ascii=False),
        encoding="utf-8",
    )

    precheck, required = _scheduler()._maybe_force_regenerate_for_required_research_evidence(
        precheck={"facts_only": True, "should_generate": False, "reason": "window_end_already_evaluated"},
        offline_eval_last_path=last_path,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        horizons=[25],
    )

    assert precheck["should_generate"] is True
    assert required is not None
    assert _require_strings(required["invalid_keys"]) == [
        "stable__25",
        "trend__25",
        "opportunistic__25",
        "explorer__25",
    ]


def test_precheck_accepts_ready_hold_decisions_as_fair25d_evidence(tmp_path: Path) -> None:
    """A full RL serving pass may rationally hold; low trade activity is not a data gap."""
    last_path = tmp_path / "trading_plan_offline_eval_last.json"
    results = _required_research_results(horizon=25, effective_status="ok")
    for row in results.values():
        evidence = _require_mapping(_require_mapping(row)["effective_25d_evidence"])
        evidence["days_with_any_signal"] = 17
        evidence["effective_signal_ratio"] = 0.68
        evidence["days_with_valid_decision"] = 25
        evidence["valid_decision_ratio"] = 1.0
    last_path.write_text(
        json.dumps({"window_end": "2026-07-03", "results": results}, ensure_ascii=False),
        encoding="utf-8",
    )

    precheck, required = _scheduler()._maybe_force_regenerate_for_required_research_evidence(
        precheck={"facts_only": True, "should_generate": False, "reason": "window_end_already_evaluated"},
        offline_eval_last_path=last_path,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        horizons=[25],
    )

    assert precheck["should_generate"] is False
    assert required is not None
    assert required["ok"] is True


def test_precheck_rejects_legacy_activity_only_evidence_until_rebuilt(tmp_path: Path) -> None:
    last_path = tmp_path / "trading_plan_offline_eval_last.json"
    results = _required_research_results(horizon=25, effective_status="ok")
    for row in results.values():
        evidence = _require_mapping(_require_mapping(row)["effective_25d_evidence"])
        evidence.pop("days_with_valid_decision")
        evidence.pop("valid_decision_ratio")
        evidence["days_with_any_signal"] = 25
        evidence["effective_signal_ratio"] = 1.0
    last_path.write_text(
        json.dumps({"window_end": "2026-07-03", "results": results}, ensure_ascii=False),
        encoding="utf-8",
    )

    precheck, required = _scheduler()._maybe_force_regenerate_for_required_research_evidence(
        precheck={"facts_only": True, "should_generate": False, "reason": "window_end_already_evaluated"},
        offline_eval_last_path=last_path,
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        horizons=[25],
    )

    assert precheck["should_generate"] is True
    assert required is not None
    assert required["ok"] is False
    assert _require_strings(required["invalid_keys"]) == [
        "stable__25",
        "trend__25",
        "opportunistic__25",
        "explorer__25",
    ]


def test_purge_superseded_research_fair25d_artifacts_keeps_only_verified_channel(
    tmp_path: Path,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
        _purge_superseded_research_fair25d_artifacts,
    )

    runtime_root = tmp_path / "runtime_data"
    channel = "research_current_incumbents_policy_raw_fair25d_20260728_verified"
    keep_runtime = runtime_root / f"production_aligned_replay_runtime__{channel}.json"
    keep_last = runtime_root / f"production_aligned_replay_last__{channel}.json"
    keep_history = runtime_root / f"production_aligned_replay_history__{channel}"
    for path in (keep_runtime, keep_last, keep_history / "report.json"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    old_channel = "research_current_incumbents_policy_raw_fair25d_20260727_stale"
    for path in (
        runtime_root / f"production_aligned_replay_runtime__{old_channel}.json",
        runtime_root / f"production_aligned_replay_last__{old_channel}.json",
        runtime_root / f"production_aligned_replay_history__{old_channel}" / "report.json",
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    unrelated = runtime_root / "trading_plan_arbitration_weights_last.json"
    unrelated.write_text("{}", encoding="utf-8")

    result = _purge_superseded_research_fair25d_artifacts(
        runtime_root=runtime_root,
        keep_runtime_path=keep_runtime,
        keep_replay_last_path=keep_last,
    )

    assert result["status"] == "ok"
    assert result["removed_runtime_files"] == 2
    assert result["removed_history_dirs"] == 1
    assert keep_runtime.exists()
    assert keep_last.exists()
    assert keep_history.exists()
    assert unrelated.exists()
    assert not (runtime_root / f"production_aligned_replay_runtime__{old_channel}.json").exists()
    assert not (runtime_root / f"production_aligned_replay_last__{old_channel}.json").exists()
    assert not (runtime_root / f"production_aligned_replay_history__{old_channel}").exists()


def test_purge_superseded_research_fair25d_artifacts_preserves_evidence_input_dirs(
    tmp_path: Path,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
        _purge_superseded_research_fair25d_artifacts,
    )

    runtime_root = tmp_path / "runtime_data"
    channel = "research_current_incumbents_policy_raw_fair25d_20260728_verified"
    old_channel = "research_current_incumbents_policy_raw_fair25d_20260727_stale"
    keep_snapshot = runtime_root / "research_current_selector_snapshots" / "current" / "trace"
    old_snapshot = runtime_root / "research_current_selector_snapshots" / "old" / "trace"
    shared_account = runtime_root / "research_accounts" / "cash_200000_shared"
    keep_plans = runtime_root / "production_aligned_replay_generated_plans" / "current-fingerprint"
    old_plans = runtime_root / "production_aligned_replay_generated_plans" / "old-fingerprint"
    keep_runtime = runtime_root / f"production_aligned_replay_runtime__{channel}.json"
    keep_last = runtime_root / f"production_aligned_replay_last__{channel}.json"
    old_runtime = runtime_root / f"production_aligned_replay_runtime__{old_channel}.json"
    for path in (
        keep_snapshot / "plan.json",
        old_snapshot / "plan.json",
        shared_account / "seed.json",
        keep_plans / "plan.json",
        old_plans / "plan.json",
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")

    def _payload(snapshot: Path, plans: Path) -> str:
        return json.dumps(
            {
                "request": {
                    "snapshot_root": f"runtime_data/{snapshot.relative_to(runtime_root).as_posix()}",
                    "account_snapshot_root": "runtime_data/research_accounts/cash_200000_shared",
                },
                "results": {
                    "effective_plan_root": f"runtime_data/{plans.relative_to(runtime_root).as_posix()}"
                },
            }
        )

    keep_runtime.parent.mkdir(parents=True, exist_ok=True)
    keep_runtime.write_text(_payload(keep_snapshot, keep_plans), encoding="utf-8")
    keep_last.write_text(_payload(keep_snapshot, keep_plans), encoding="utf-8")
    old_runtime.write_text(_payload(old_snapshot, old_plans), encoding="utf-8")

    result = _purge_superseded_research_fair25d_artifacts(
        runtime_root=runtime_root,
        keep_runtime_path=keep_runtime,
        keep_replay_last_path=keep_last,
    )

    assert result["status"] == "ok"
    assert result["removed_owned_input_dirs"] == 0
    assert result["kept_shared_input_dirs"] == 0
    assert keep_snapshot.exists()
    assert shared_account.exists()
    assert keep_plans.exists()
    assert old_snapshot.exists()
    assert old_plans.exists()


def test_purge_superseded_research_fair25d_artifacts_fails_closed_on_mismatched_keeper(
    tmp_path: Path,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
        _purge_superseded_research_fair25d_artifacts,
    )

    runtime_root = tmp_path / "runtime_data"
    channel = "research_current_incumbents_policy_raw_fair25d_20260728_verified"
    keep_runtime = runtime_root / f"production_aligned_replay_runtime__{channel}.json"
    unexpected_last = runtime_root / "production_aligned_replay_last__unrelated.json"
    old_runtime = runtime_root / "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_old.json"
    for path in (keep_runtime, unexpected_last, old_runtime):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")

    result = _purge_superseded_research_fair25d_artifacts(
        runtime_root=runtime_root,
        keep_runtime_path=keep_runtime,
        keep_replay_last_path=unexpected_last,
    )

    assert result["status"] == "skipped"
    assert result["reason"] == "keeper_last_path_mismatch"
    assert old_runtime.exists()


def test_purge_superseded_research_fair25d_artifacts_allows_verified_keeper_without_history(
    tmp_path: Path,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
        _purge_superseded_research_fair25d_artifacts,
    )

    runtime_root = tmp_path / "runtime_data"
    channel = "research_current_incumbents_policy_raw_fair25d_20260728_verified"
    keep_runtime = runtime_root / f"production_aligned_replay_runtime__{channel}.json"
    keep_last = runtime_root / f"production_aligned_replay_last__{channel}.json"
    old_channel = "research_current_incumbents_policy_raw_fair25d_20260727_stale"
    old_runtime = runtime_root / f"production_aligned_replay_runtime__{old_channel}.json"
    old_last = runtime_root / f"production_aligned_replay_last__{old_channel}.json"
    for path in (keep_runtime, keep_last, old_runtime, old_last):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")

    result = _purge_superseded_research_fair25d_artifacts(
        runtime_root=runtime_root,
        keep_runtime_path=keep_runtime,
        keep_replay_last_path=keep_last,
    )

    assert result["status"] == "ok"
    assert result["keeper_history_present"] is False
    assert result["removed_runtime_files"] == 2
    assert result["keeper_history_dir"] == ""
    assert keep_runtime.exists()
    assert keep_last.exists()
    assert not old_runtime.exists()
    assert not old_last.exists()


def test_purge_superseded_research_fair25d_artifacts_fails_closed_when_keeper_missing(
    tmp_path: Path,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
        _purge_superseded_research_fair25d_artifacts,
    )

    runtime_root = tmp_path / "runtime_data"
    channel = "research_current_incumbents_policy_raw_fair25d_20260728_verified"
    missing_runtime = runtime_root / f"production_aligned_replay_runtime__{channel}.json"
    missing_last = runtime_root / f"production_aligned_replay_last__{channel}.json"
    old_runtime = runtime_root / "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_old.json"
    old_runtime.parent.mkdir(parents=True, exist_ok=True)
    old_runtime.write_text("{}", encoding="utf-8")

    result = _purge_superseded_research_fair25d_artifacts(
        runtime_root=runtime_root,
        keep_runtime_path=missing_runtime,
        keep_replay_last_path=missing_last,
    )

    assert result["status"] == "skipped"
    assert result["reason"] == "keeper_artifact_missing"
    assert old_runtime.exists()


def test_fair25d_baseline_refresh_waits_for_prospective_current_selector_window(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _patch_selector_activation(monkeypatch, boundary="2026-07-20")

    class _Calendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            del start_date, end_date
            return [f"2026-07-{day:02d}" for day in range(1, 31)]

    monkeypatch.setattr("zservices.trading.calendar_service.get_calendar_service", lambda: _Calendar())
    task = DataUpdateTask(
        task_id="fair25d-prospective-window",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={"as_of_date": "2026-07-30"},
    )

    plan = _build_fair25d_baseline_refresh_plan(task=task)

    assert plan["should_generate"] is False
    assert plan["reason"] == "current_selector_prospective_window_insufficient"
    assert plan["prospective_trading_days_count"] == 10
    assert plan["required_generation_days"] == 26


def test_fair25d_baseline_refresh_stops_before_account_or_replay_when_selector_snapshots_fail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stale selector snapshot must never produce replacement evidence."""
    monkeypatch.chdir(tmp_path)
    _patch_selector_activation(monkeypatch)

    class _Calendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            del start_date, end_date
            return [f"2026-06-{day:02d}" for day in range(1, 31)] + [
                "2026-07-01",
                "2026-07-02",
                "2026-07-03",
                "2026-07-06",
            ]

    monkeypatch.setattr("zservices.trading.calendar_service.get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_trading_plan_offline_eval."
        "_rebuild_current_selector_snapshots_for_fair25d",
        lambda **kwargs: {
            "status": "error",
            "reason": "current_selector_snapshot_rebuild_incomplete",
            "snapshot_root": "runtime_data/research_current_selector_snapshots/test",
            "selected_days": list(kwargs["selected_days"]),
        },
    )

    def _unexpected_account_snapshots(**kwargs: object) -> NoReturn:
        raise AssertionError("failed selector snapshots must not build account snapshots")

    def _unexpected_replay(**kwargs: object) -> NoReturn:
        raise AssertionError("failed selector snapshots must not run replay")

    monkeypatch.setattr(
        "zservices.trading.max_position_size_offline_compare_service.build_research_account_snapshots",
        _unexpected_account_snapshots,
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.generate_production_aligned_replay_report",
        _unexpected_replay,
    )
    task = DataUpdateTask(
        task_id="fair25d-selector-snapshot-failure",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={"as_of_date": "2026-07-06"},
    )

    out = _scheduler()._execute_trading_plan_fair25d_baseline_refresh(
        task=task,
        trace_id="trace-selector-snapshot-failure",
    )

    assert out["generated"] is False
    assert out["reason"] == "current_selector_snapshot_rebuild_incomplete"
    assert _require_mapping(out["selector_snapshots"])["status"] == "error"
    refresh = _require_mapping(task.metadata["trading_plan_fair25d_baseline_refresh"])
    assert refresh["generated"] is False


def test_current_selector_snapshot_rebuild_accepts_verified_same_request_resume(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The replay service validates same-request skipped days before reporting them."""
    monkeypatch.chdir(tmp_path)
    captured: dict[str, object] = {}

    def _fake_replay(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "success": True,
            "failed_days": 0,
            "written": {"sl": 2},
            "skipped": {"sl": 1},
        }

    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: object())
    monkeypatch.setattr("zinfra.di.service_bootstrap.bootstrap_services", lambda container: None)
    monkeypatch.setattr("zservices.data.unified_symbol_service.get_unified_symbol_service", lambda: object())
    monkeypatch.setattr(
        "zservices.trading.stock_selection_snapshot_replay_service._replay_stock_selection_history_for_days",
        _fake_replay,
    )
    monkeypatch.setattr(
        "zservices.trading.stock_selection_snapshot_replay_service.validate_stock_selection_snapshot_time_alignment",
        lambda **_kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.trading.stock_selection_snapshot_replay_service.build_formal_current_replay_request_identity",
        lambda **_kwargs: {
            "alignment_mode": "formal-current",
            "trad_data_input_receipt": {
                "status": "ready",
                "content_digest": "fixture-data",
            },
        },
    )

    out = _rebuild_current_selector_snapshots_for_fair25d(
        selected_days=["2026-07-10", "2026-07-13", "2026-07-14"],
        runtime_channel="research_current_incumbents_fair25d_test",
        trace_id="trace-idempotent-skip",
        current_selector_activation=_selector_activation(),
    )

    assert captured["overwrite"] is False
    assert out["status"] == "ok"
    assert out["covered_days"] == 3
    assert out["written"] == {"sl": 2}
    assert out["skipped"] == {"sl": 1}


def test_fair25d_baseline_refresh_busy_does_not_publish_current_raw_baseline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A replay lock is not evidence and must not publish a RAW baseline."""
    monkeypatch.chdir(tmp_path)
    _patch_selector_activation(monkeypatch)

    class _Calendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            del start_date, end_date
            return [f"2026-06-{day:02d}" for day in range(1, 31)] + [
                "2026-07-01",
                "2026-07-02",
                "2026-07-03",
                "2026-07-06",
            ]

    monkeypatch.setattr("zservices.trading.calendar_service.get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_trading_plan_offline_eval."
        "_rebuild_current_selector_snapshots_for_fair25d",
        lambda **kwargs: {
            "status": "ok",
            "snapshot_root": "runtime_data/research_current_selector_snapshots/test",
        },
    )
    monkeypatch.setattr(
        "zservices.trading.max_position_size_offline_compare_service.build_research_account_snapshots",
        lambda **kwargs: {
            "account_snapshot_root": "runtime_data/research_accounts/cash_200000_f25d20260706",
        },
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.generate_production_aligned_replay_report",
        lambda **kwargs: {"status": "busy", "reason": "replay_lock_held"},
    )

    task = DataUpdateTask(
        task_id="fair25d-busy",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={"as_of_date": "2026-07-06"},
    )

    out = _scheduler()._execute_trading_plan_fair25d_baseline_refresh(
        task=task,
        trace_id="trace-fair25d-busy",
    )

    assert out["generated"] is False
    assert out["status"] == "busy"
    assert "arbitration_weights_refresh" not in out


def test_fair25d_baseline_refresh_timeout_does_not_add_downstream_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The RAW baseline task has no downstream weight refresh to trigger."""
    monkeypatch.chdir(tmp_path)
    _patch_selector_activation(monkeypatch)

    class _Calendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            del start_date, end_date
            return [f"2026-06-{day:02d}" for day in range(1, 31)] + ["2026-07-01", "2026-07-02", "2026-07-03", "2026-07-06"]

    monkeypatch.setattr("zservices.trading.calendar_service.get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_trading_plan_offline_eval."
        "_rebuild_current_selector_snapshots_for_fair25d",
        lambda **kwargs: {
            "status": "ok",
            "snapshot_root": "runtime_data/research_current_selector_snapshots/test",
        },
    )
    monkeypatch.setattr(
        "zservices.trading.max_position_size_offline_compare_service.build_research_account_snapshots",
        lambda **kwargs: {"account_snapshot_root": "runtime_data/research_accounts/fair25d", "days": kwargs["days"]},
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.generate_production_aligned_replay_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {"last": "runtime_data/replay.json"}},
    )
    task = DataUpdateTask(
        task_id="fair25d-timeout",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={
            "as_of_date": "2026-07-06",
            "research_initial_cash": 200000.0,
            "scheduler_timeout": {"timed_out": True},
        },
    )

    out = _scheduler()._execute_trading_plan_fair25d_baseline_refresh(task=task, trace_id="trace-timeout")

    assert out["generated"] is True
    assert "arbitration_weights_refresh" not in out
