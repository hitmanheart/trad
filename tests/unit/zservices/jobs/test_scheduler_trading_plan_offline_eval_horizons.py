"""
文件路径：tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py
文件名：test_scheduler_trading_plan_offline_eval_horizons.py
文件职责：保护 scheduled trading_plan_offline_eval 的 horizon 解析与隔离 fair25d 研究证据完整性。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import NoReturn

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
    _build_fair25d_baseline_refresh_plan,
    _build_fair25d_generate_plan_payload,
    _find_latest_research_current_incumbents_fair25d,
    _rebuild_current_selector_snapshots_for_fair25d,
    _validate_fair25d_runtime_channel,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority
from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_SEMANTICS
from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_arbitration_weights import (
    _is_supported_current_fair25d_runtime_filename,
)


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


@pytest.mark.parametrize(
    ("runtime_channel", "expected_status"),
    [
        ("research_current_incumbents_policy_raw_fair25d_20261023_200kacct", "ok"),
        ("research_current_incumbents_policy_raw_fair25d_20261023_r1_200kacct", "ok"),
        ("research_current_incumbents_policy_raw_fair25d_20261023_r1", "rejected"),
        ("research_current_incumbents_policy_raw_fair25d_20261023_scratch", "rejected"),
        ("research_budget_probe_20261023", "ok"),
    ],
)
def test_fair25d_runtime_channel_contract_keeps_current_outputs_discoverable(
    runtime_channel: str,
    expected_status: str,
) -> None:
    result = _validate_fair25d_runtime_channel(runtime_channel=runtime_channel)
    assert result["status"] == expected_status


def test_fair25d_plan_rejects_invalid_runtime_channel_prefix() -> None:
    task = DataUpdateTask(
        task_id="fair25d-invalid-prefix",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={
            "runtime_channel_prefix": (
                "research_current_incumbents_policy_raw_fair25d_20261023_scratch"
            )
        },
    )

    result = _build_fair25d_generate_plan_payload(
        task=task,
        latest_completed_day="2026-10-23",
        selected_days=["2026-10-22", "2026-10-23"],
        research={},
        research_lag=None,
        max_stale=3,
        selector_activation=_selector_activation(),
    )

    assert result["should_generate"] is False
    assert result["reason"] == "research_fair25d_runtime_channel_noncanonical"
    assert result["facts_only"] is True


@pytest.mark.parametrize(
    ("filename", "target_source", "expected"),
    [
        (
            "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_20261023_r1.json",
            "policy_raw_seat_local",
                False,
        ),
        (
            "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_20261023_200kacct.json",
            "policy_raw_seat_local",
            True,
        ),
        (
            "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_20261023_scratch.json",
            "policy_raw_seat_local",
            False,
        ),
        (
            "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_frequency_window1.json",
            "policy_raw_seat_local",
            False,
        ),
    ],
)
def test_current_fair25d_runtime_filename_compatibility_is_narrow(
    filename: str,
    target_source: str,
    expected: bool,
) -> None:
    assert _is_supported_current_fair25d_runtime_filename(
        filename=filename,
        target_source=target_source,
    ) is expected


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

    result = _find_latest_research_current_incumbents_fair25d(as_of_date="2026-07-03")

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

    result = _find_latest_research_current_incumbents_fair25d(as_of_date="2026-07-03")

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


@pytest.mark.parametrize("current_resolution", ["verified", "mismatched", "missing"])
def test_fair25d_success_preserves_existing_evidence_and_audit_references(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    current_resolution: str,
) -> None:
    """Generating fresh evidence never grants the scheduler ownership of old assets."""
    monkeypatch.chdir(tmp_path)
    _patch_selector_activation(monkeypatch)
    runtime = Path("runtime_data")
    old_channel = "research_current_incumbents_policy_raw_fair25d_20260703_200kacct"
    new_channel = "research_current_incumbents_policy_raw_fair25d_20260706_200kacct"
    old_runtime = runtime / f"production_aligned_replay_runtime__{old_channel}.json"
    old_last = runtime / f"production_aligned_replay_last__{old_channel}.json"
    old_history = runtime / f"production_aligned_replay_history__{old_channel}"
    old_report = old_history / "offline_eval_reports" / "report.json"
    old_boundary = old_history / "candidate_opportunity_boundary_reports" / "bundle.json"
    new_runtime = runtime / f"production_aligned_replay_runtime__{new_channel}.json"
    new_last = runtime / f"production_aligned_replay_last__{new_channel}.json"
    new_history = runtime / f"production_aligned_replay_history__{new_channel}"
    snapshot_root = runtime / "research_current_selector_snapshots" / "current"
    account_root = runtime / "research_accounts" / "cash_200000_shared"
    generated_root = runtime / "production_aligned_replay_generated_plans" / "old-fingerprint"
    protected_payloads = {
        old_runtime: {"request": {"snapshot_root": str(snapshot_root), "account_snapshot_root": str(account_root), "window_sampling": "latest_only"}},
        old_last: {"artifacts": {"history": str(old_report)}},
        old_report: {"status": "ok", "source": "previous-evaluation"},
        old_boundary: {"offline_eval_report_path": str(old_report)},
        snapshot_root / "old" / "selector.json": {"source": "frozen-selector"},
        account_root / "seed.json": {"cash": 200000.0},
        generated_root / "plan.json": {"source": "frozen-plan"},
        runtime / "research_runner" / "jobs" / "completed.json": {
            "status": "succeeded", "result": {"replay_report_path": str(old_last), "artifact_path": str(old_boundary)},
        },
        runtime / "profit_path_diagnostics_scene_last" / "previous.json": {"source_refs": {"scene_ref": str(old_last)}},
        runtime / "profit_path_diagnostics_history" / "previous.json": {"source_refs": {"scene_ref": str(old_last)}},
        runtime / "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d.json": {"status": "dry_run"},
    }
    for path, payload in protected_payloads.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")
    before = {path: path.read_bytes() for path in protected_payloads}

    class Calendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            del start_date, end_date
            return [f"2026-06-{day:02d}" for day in range(1, 31)] + ["2026-07-01", "2026-07-02", "2026-07-03", "2026-07-06"]

    monkeypatch.setattr("zservices.trading.calendar_service.get_calendar_service", lambda: Calendar())

    def resolve_current(**_kwargs: object) -> dict[str, object]:
        if current_resolution == "missing":
            return {"status": "missing", "reason": "fixture_missing"}
        selected_runtime = new_runtime if current_resolution == "verified" else old_runtime
        return {"status": "ok", "runtime_path": str(selected_runtime), "replay_last_path": str(new_last), "window_end": "2026-07-06"}

    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.resolve_current_research_fair25d_evidence",
        resolve_current,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_trading_plan_offline_eval._rebuild_current_selector_snapshots_for_fair25d",
        lambda **_kwargs: {"status": "ok", "snapshot_root": str(snapshot_root)},
    )
    monkeypatch.setattr(
        "zservices.trading.max_position_size_offline_compare_service.build_research_account_snapshots",
        lambda **kwargs: {"account_snapshot_root": str(account_root), "days": kwargs["days"]},
    )
    replay_calls: list[dict[str, object]] = []
    fresh_report = new_history / "offline_eval_reports" / "fresh.json"

    def replay(**kwargs: object) -> dict[str, object]:
        replay_calls.append(kwargs)
        payload = {
            "request": {"window_sampling": "latest_only", "snapshot_root": str(snapshot_root)},
            "inputs": {"artifact_identity": "research_formal_current_protected"},
        }
        for path in (new_runtime, new_last, fresh_report):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload), encoding="utf-8")
        return {
            "status": "ok", "summary": "fresh-evidence",
            "artifacts": {
                "last": str(new_last),
                "history": str(new_history / "replay_history.json"),
                "runtime_status": str(new_runtime),
            },
            "results": {"offline_eval_replay": {"items": [{"status": "ok", "artifacts": {"research_snapshot": str(fresh_report)}}]}},
        }

    monkeypatch.setattr("zservices.trading.replay.index_service.generate_production_aligned_replay_report", replay)
    bundle_calls: list[Path] = []
    bundle_payloads: list[Mapping[str, object]] = []

    def bundle(
        *,
        offline_eval_report_path: Path,
        offline_eval_payload: Mapping[str, object],
    ) -> dict[str, object]:
        bundle_calls.append(offline_eval_report_path)
        bundle_payloads.append(offline_eval_payload)
        return {"status": "ok", "artifact_path": str(new_history / "new-boundary.json"), "window": {"end": "2026-07-06"}}

    monkeypatch.setattr("zservices.preflight.candidate_opportunity_boundary_service.generate_current_fair25d_opportunity_boundary_bundle", bundle)
    task = DataUpdateTask(
        task_id="fair25d-preserve-evidence", task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={"as_of_date": "2026-07-06", "runtime_channel": new_channel, "force_rerun": True},
    )
    for _ in range(2):
        result = _scheduler()._execute_trading_plan_fair25d_baseline_refresh(task=task, trace_id="preserve-evidence")
        assert result["generated"] is True
        assert result["status"] == "ok"
        assert result["replay_report_path"] == str(new_history / "replay_history.json")
        assert result["replay_summary"] == "fresh-evidence"
        assert _require_mapping(result["candidate_opportunity_boundary"])["status"] == "ok"
        assert task.metadata["trading_plan_fair25d_baseline_refresh"] == result
        assert all(path.is_file() for path in before), "scheduler deleted existing evidence"
        assert {path: path.read_bytes() for path in before} == before
        assert "artifact_cleanup" not in result
    assert len(replay_calls) == 2
    assert bundle_calls == [fresh_report, fresh_report]
    assert all(
        payload.get("inputs") == {"artifact_identity": "research_formal_current_protected"}
        for payload in bundle_payloads
    )
    assert new_runtime.is_file() and new_last.is_file() and fresh_report.is_file()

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


def test_fair25d_baseline_refresh_ignores_reports_after_task_cutoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _patch_selector_activation(monkeypatch)
    runtime_path = tmp_path / "current_runtime.json"
    runtime_path.write_text(json.dumps({"request": {
        "window_sampling": "latest_only",
        "snapshot_root": "runtime_data/research_current_selector_snapshots/current",
    }}), encoding="utf-8")

    class _Calendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            return [day for day in (f"2026-07-{n:02d}" for n in range(1, 32))
                    if start_date <= day <= end_date]

    def resolve_at_cutoff(*, as_of_date: str, **_: object) -> dict[str, object]:
        if as_of_date < "2026-07-31":
            return {"status": "missing"}
        return {"status": "ok", "window_end": "2026-07-31", "runtime_path": runtime_path.as_posix()}

    monkeypatch.setattr("zservices.trading.calendar_service.get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.resolve_current_research_fair25d_evidence",
        resolve_at_cutoff,
    )
    for cutoff, should_generate in (("2026-07-30", True), ("2026-07-31", False)):
        task = DataUpdateTask(
            task_id="fair25d-cutoff",
            task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
            priority=TaskPriority.NORMAL,
            metadata={"as_of_date": cutoff},
        )
        plan = _build_fair25d_baseline_refresh_plan(task=task)
        assert plan["should_generate"] is should_generate
        if should_generate:
            assert plan["window_end"] == cutoff
        else:
            assert plan["research_window_end"] == cutoff
            assert plan["research_lag_trading_days"] == 0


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
        "zservices.trading.replay.index_service.replay_stock_selection_history_for_days",
        _fake_replay,
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.validate_stock_selection_snapshot_time_alignment",
        lambda **_kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.build_formal_current_replay_request_identity",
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
