"""
文件路径：tests/unit/zservices/jobs/test_scheduler_trading_plan_offline_eval_horizons.py
文件名：test_scheduler_trading_plan_offline_eval_horizons.py
文件职责：保护 scheduled trading_plan_offline_eval 的 horizon 解析，确保默认只跟踪正式 fair25d 权重主窗口。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import NoReturn

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
    _research_fair25d_payload_has_effective_evidence,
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


def _required_weight_results(*, horizon: int = 25, effective_status: str = "ok") -> dict[str, object]:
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
                "replay_mode": "formal_current_order_based_v1",
                "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
            },
        }
    return results


def test_research_fair25d_effective_evidence_rejects_stale_execution_semantics() -> None:
    payload = {"results": _required_weight_results()}
    assert _research_fair25d_payload_has_effective_evidence(payload) is True

    stable = _require_mapping(_require_mapping(payload["results"])["stable__25"])
    _require_mapping(stable["candidate"]).pop("execution_semantics")

    assert _research_fair25d_payload_has_effective_evidence(payload) is False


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
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_resolve_offline_eval_horizons_includes_formal_weight_horizon(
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


def test_precheck_forces_regenerate_when_latest_lacks_fair25d_weight_evidence(
    tmp_path: Path,
) -> None:
    """Same window_end is not enough: latest must contain the formal fair25d weight keys."""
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

    precheck, required = _scheduler()._maybe_force_regenerate_for_required_weight_evidence(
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
    assert precheck["reason"] == "offline_eval_last_missing_required_weight_evidence"
    assert required["ok"] is False
    assert "stable__25" in _require_strings(required["missing_keys"])


def test_precheck_rejects_signal_target_position_as_formal_fair25d_evidence(tmp_path: Path) -> None:
    """Signal-state diagnostics must not masquerade as formal order-execution evidence."""
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir()
    last_path = runtime_dir / "trading_plan_offline_eval_last.json"
    results = _required_weight_results(horizon=25, effective_status="ok")
    for row in results.values():
        candidate = _require_mapping(_require_mapping(row)["candidate"])
        candidate["replay_mode"] = "signals_target_position_v1"
    last_path.write_text(
        json.dumps({"window_end": "2026-07-03", "results": results}, ensure_ascii=False),
        encoding="utf-8",
    )

    precheck, required = _scheduler()._maybe_force_regenerate_for_required_weight_evidence(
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
    results = _required_weight_results(horizon=25, effective_status="ok")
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

    precheck, required = _scheduler()._maybe_force_regenerate_for_required_weight_evidence(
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
    results = _required_weight_results(horizon=25, effective_status="ok")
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

    precheck, required = _scheduler()._maybe_force_regenerate_for_required_weight_evidence(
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


def test_refresh_arbitration_weights_skips_when_latest_already_current(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Do not rewrite arbitration weight history when the latest SSOT is already current."""
    monkeypatch.chdir(tmp_path)
    weights_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    weights_path.parent.mkdir(parents=True)
    weights_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-07-03",
                "window_end": "2026-07-03",
                "mode": "offline_eval_applied",
                "weights": {
                    "stable": 0.2,
                    "trend": 0.2,
                    "opportunistic": 0.3,
                    "explorer": 0.3,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class Cfg:
        arbitration_weights_last_path_override = None
        offline_eval_horizon = 25

    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.try_build_trading_plan_generation_config_from_ssot",
        lambda: Cfg(),
    )

    def _unexpected_load(**kwargs: object) -> NoReturn:
        raise AssertionError("current arbitration weights should not be rewritten")

    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.load_trader_weights_from_offline_eval",
        _unexpected_load,
    )

    task = DataUpdateTask(
        task_id="t2",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    out = _scheduler()._refresh_arbitration_weights_after_offline_eval(
        task=task,
        report={
            "window_end": "2026-07-03",
            "results": _required_weight_results(horizon=25, effective_status="ok"),
        },
        trace_id="trace-2",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
    )

    assert out["generated"] is False
    assert out["reason"] == "arbitration_weights_already_current"
    refresh = _require_mapping(task.metadata["trading_plan_arbitration_weights_refresh"])
    assert refresh["reason"] == (
        "arbitration_weights_already_current"
    )


def test_refresh_arbitration_weights_does_not_skip_current_but_invalid_25d_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Same-date old weights must not survive when the new 25d evidence is insufficient."""
    monkeypatch.chdir(tmp_path)
    weights_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    weights_path.parent.mkdir(parents=True)
    weights_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-07-03",
                "window_end": "2026-07-03",
                "mode": "offline_eval_applied",
                "weights": {"stable": 1.0},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class Cfg:
        arbitration_weights_last_path_override = None
        offline_eval_horizon = 25

    calls: dict[str, object] = {}

    def _fake_load(**kwargs: object) -> tuple[dict[str, float], dict[str, object]]:
        calls["kwargs"] = dict(kwargs)
        return (
            {
                "stable": 0.25,
                "trend": 0.25,
                "opportunistic": 0.25,
                "explorer": 0.25,
            },
            {"mode": "equal_weight_fallback", "reason": "offline_eval_quality_insufficient"},
        )

    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.try_build_trading_plan_generation_config_from_ssot",
        lambda: Cfg(),
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.load_trader_weights_from_offline_eval",
        _fake_load,
    )

    task = DataUpdateTask(
        task_id="t2b",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    out = _scheduler()._refresh_arbitration_weights_after_offline_eval(
        task=task,
        report={
            "window_end": "2026-07-03",
            "results": _required_weight_results(horizon=25, effective_status="insufficient"),
        },
        trace_id="trace-2b",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
    )

    assert out["generated"] is False
    assert out["mode"] == "equal_weight_fallback"
    assert out["reason"] == "offline_eval_quality_insufficient"
    kwargs = _require_mapping(calls["kwargs"])
    assert kwargs["as_of_date"] == "2026-07-03"


def test_refresh_arbitration_weights_reloads_same_day_when_report_run_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A rebuilt fair25d on the same date must replace prior-run-derived weights."""
    monkeypatch.chdir(tmp_path)
    weights_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    weights_path.parent.mkdir(parents=True)
    weights_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-07-03",
                "window_end": "2026-07-03",
                "mode": "offline_eval_applied",
                "weights": {
                    "stable": 0.2,
                    "trend": 0.2,
                    "opportunistic": 0.3,
                    "explorer": 0.3,
                },
                "meta": {
                    "source_meta": {
                        "offline_eval_report_path": (
                            "runtime_data/trading_plan_offline_eval_history/"
                            "2026-07-03_old-run_trading_plan_offline_eval.json"
                        )
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class Cfg:
        arbitration_weights_last_path_override = None
        offline_eval_horizon = 25

    calls: dict[str, object] = {}

    def _fake_load(**kwargs: object) -> tuple[dict[str, float], dict[str, object]]:
        calls["kwargs"] = dict(kwargs)
        return (
            {"stable": 0.25, "trend": 0.25, "opportunistic": 0.25, "explorer": 0.25},
            {"mode": "offline_eval_applied", "reason": "refreshed"},
        )

    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.try_build_trading_plan_generation_config_from_ssot",
        lambda: Cfg(),
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.load_trader_weights_from_offline_eval",
        _fake_load,
    )

    task = DataUpdateTask(
        task_id="same-day-new-run",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={},
    )
    out = _scheduler()._refresh_arbitration_weights_after_offline_eval(
        task=task,
        report={
            "run_id": "new-run",
            "window_end": "2026-07-03",
            "results": _required_weight_results(horizon=25, effective_status="ok"),
        },
        trace_id="same-day-new-run",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
    )

    assert out["generated"] is True
    assert _require_mapping(calls["kwargs"])["as_of_date"] == "2026-07-03"


def test_refresh_arbitration_weights_loads_when_latest_is_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stale arbitration weight latest must be refreshed from offline-eval evidence."""
    monkeypatch.chdir(tmp_path)
    weights_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    weights_path.parent.mkdir(parents=True)
    weights_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-06-26",
                "window_end": "2026-06-22",
                "mode": "offline_eval_applied",
                "weights": {"stable": 1.0},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class Cfg:
        arbitration_weights_last_path_override = None

    calls: dict[str, object] = {}

    def _fake_load(**kwargs: object) -> tuple[dict[str, float], dict[str, object]]:
        calls["kwargs"] = dict(kwargs)
        return (
            {
                "stable": 0.25,
                "trend": 0.15,
                "opportunistic": 0.2,
                "explorer": 0.4,
            },
            {
                "mode": "offline_eval_applied",
                "artifacts": {
                    "last": "runtime_data/trading_plan_arbitration_weights_last.json",
                },
            },
        )

    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.try_build_trading_plan_generation_config_from_ssot",
        lambda: Cfg(),
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.load_trader_weights_from_offline_eval",
        _fake_load,
    )

    task = DataUpdateTask(
        task_id="t3",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    out = _scheduler()._refresh_arbitration_weights_after_offline_eval(
        task=task,
        report={"window_end": "2026-07-06"},
        trace_id="trace-3",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
    )

    assert out["generated"] is True
    assert out["mode"] == "offline_eval_applied"
    weights = _require_mapping(out["weights"])
    kwargs = _require_mapping(calls["kwargs"])
    assert weights["explorer"] == 0.4
    assert kwargs["as_of_date"] == "2026-07-06"
    assert kwargs["trader_types"] == [
        "stable",
        "trend",
        "opportunistic",
        "explorer",
    ]
    refresh = _require_mapping(task.metadata["trading_plan_arbitration_weights_refresh"])
    assert refresh["generated"] is True


def test_fair25d_baseline_refresh_does_not_treat_retired_production_offline_eval_as_current(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir()
    (runtime_dir / "trading_plan_offline_eval_last.json").write_text(
        json.dumps(
            {
                "window_end": "2026-07-06",
                "results": _required_weight_results(horizon=25, effective_status="ok"),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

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
    task = DataUpdateTask(
        task_id="fair25d-skip",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={"as_of_date": "2026-07-06"},
    )

    plan = _scheduler()._build_fair25d_baseline_refresh_plan(task=task)

    # Historical production-plan offline_eval is retired and cannot suppress the
    # current-incumbents research fair25d rebuild.
    assert plan["should_generate"] is True
    assert str(plan["reason"]) != "window_end_already_evaluated"
    assert plan["reason"] == "fair25d_baseline_stale_or_missing"
    assert "production_lag_trading_days" not in plan


def test_fair25d_baseline_refresh_regenerates_when_research_incumbent_fingerprint_is_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    eval_dir = runtime_dir / "trading_plan_offline_eval_history"
    eval_dir.mkdir(parents=True)
    replay_last = (
        runtime_dir
        / "production_aligned_replay_last__research_current_incumbents_fair25d_20260706_200kacct.json"
    )
    runtime_path = (
        runtime_dir
        / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260706_200kacct.json"
    )
    history_path = eval_dir / "2026-07-06_demo_trading_plan_offline_eval.json"
    history_path.write_text(
        json.dumps(
            {
                "window_end": "2026-07-06",
                "results": _required_weight_results(horizon=25, effective_status="ok"),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    _write_point_in_time_snapshot_root(
        root=runtime_dir / "research_current_selector_snapshots" / "test" / "trace",
        as_of_date="2026-07-06",
    )
    replay_last.write_text(
        json.dumps(
            {
                "status": "ok",
                "results": {
                    "offline_eval_replay": {
                        "items": [
                            {
                                "status": "ok",
                                "window_end": "2026-07-06",
                                "artifacts": {"history": str(history_path)},
                            }
                        ]
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    runtime_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "phase": "finished",
                "alignment_mode": "formal-current",
                "request_fingerprint": "old-incumbent-fp",
                "report_last_path": str(replay_last),
                "request": {
                    "start_date": "2026-06-01",
                    "end_date": "2026-07-06",
                    "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                    "horizons": [25],
                    "replay_mode": "rebuild_all_with_current_incumbents",
                    "window_sampling": "latest_only",
                    "alignment_mode": "formal-current",
                    "evaluation_seat_allocation_mode": "equal_seat",
                    "snapshot_root": "runtime_data/research_current_selector_snapshots/test/trace",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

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
        "zservices.trading.production_aligned_replay_service._build_current_incumbents_snapshot",
        lambda trader_types: {"rl_incumbents": {"by_trader": {"trend": {"artifact_id": "new"}}}},
    )
    monkeypatch.setattr(
        "zservices.trading.production_aligned_replay_service.build_request_fingerprint",
        lambda **kwargs: "new-incumbent-fp",
    )
    task = DataUpdateTask(
        task_id="fair25d-fingerprint-stale",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={"as_of_date": "2026-07-06", "max_stale_trading_days": 3},
    )

    plan = _scheduler()._build_fair25d_baseline_refresh_plan(task=task)

    assert plan["should_generate"] is True
    assert plan["reason"] == "fair25d_baseline_stale_or_missing"
    assert plan["latest_research_current_incumbents_fair25d"] == {}


def test_fair25d_baseline_refresh_regenerates_when_research_plan_contract_is_invalid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fresh research replay is unusable when its canonical plans fail the live contract."""
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    eval_dir = runtime_dir / "trading_plan_offline_eval_history"
    eval_dir.mkdir(parents=True)
    history_path = eval_dir / "2026-07-06_demo_trading_plan_offline_eval.json"
    history_path.write_text(
        json.dumps({"window_end": "2026-07-06", "results": _required_weight_results()}, ensure_ascii=False),
        encoding="utf-8",
    )
    plan_root = runtime_dir / "research_plans"
    _write_research_fair25d_plan_root(root=plan_root, invalid_first_plan=True)
    _write_point_in_time_snapshot_root(
        root=runtime_dir / "research_current_selector_snapshots" / "test" / "trace",
        as_of_date="2026-07-06",
    )
    replay_last = runtime_dir / "production_aligned_replay_last__research_current_incumbents_fair25d_20260706_200kacct.json"
    replay_last.write_text(
        json.dumps(
            {
                "status": "ok",
                "results": {
                    "effective_plan_root": str(plan_root),
                    "backfill": {"rolling_research_account": {"status": "ok", "execution_day_count": 24}},
                    "offline_eval_replay": {
                        "items": [
                            {
                                "status": "ok",
                                "window_end": "2026-07-06",
                                "artifacts": {"research_snapshot": str(history_path)},
                            }
                        ]
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    runtime_path = runtime_dir / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260706_200kacct.json"
    runtime_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "phase": "finished",
                "alignment_mode": "formal-current",
                "report_last_path": str(replay_last),
                "request": {
                    "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                    "horizons": [25],
                    "replay_mode": "rebuild_all_with_current_incumbents",
                    "window_sampling": "latest_only",
                    "alignment_mode": "formal-current",
                    "evaluation_seat_allocation_mode": "equal_seat",
                    "snapshot_root": "runtime_data/research_current_selector_snapshots/test/trace",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class _Calendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            del start_date, end_date
            return [f"2026-06-{day:02d}" for day in range(1, 31)] + ["2026-07-01", "2026-07-02", "2026-07-03", "2026-07-06"]

    monkeypatch.setattr("zservices.trading.calendar_service.get_calendar_service", lambda: _Calendar())
    task = DataUpdateTask(
        task_id="fair25d-plan-contract-invalid",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={"as_of_date": "2026-07-06", "max_stale_trading_days": 3},
    )

    plan = _scheduler()._build_fair25d_baseline_refresh_plan(task=task)

    assert plan["should_generate"] is True
    assert plan["reason"] == "fair25d_baseline_stale_or_missing"
    latest = _require_mapping(plan["latest_research_current_incumbents_fair25d"])
    assert latest["status"] == "rejected"
    assert latest["reason"] == "research_plan_contract_invalid"


def test_fair25d_baseline_refresh_regenerates_when_fresh_research_lacks_equal_seat_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pre-equal-seat reports cannot prove a current model-ability baseline."""
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir()
    runtime_path = runtime_dir / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260706_200kacct.json"
    runtime_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "phase": "finished",
                "alignment_mode": "formal-current",
                "request": {
                    "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                    "horizons": [25],
                    "replay_mode": "rebuild_all_with_current_incumbents",
                    "window_sampling": "latest_only",
                    "alignment_mode": "formal-current",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class _Calendar:
        def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
            del start_date, end_date
            return [f"2026-06-{day:02d}" for day in range(1, 31)] + ["2026-07-01", "2026-07-02", "2026-07-03", "2026-07-06"]

    monkeypatch.setattr("zservices.trading.calendar_service.get_calendar_service", lambda: _Calendar())
    task = DataUpdateTask(
        task_id="fair25d-missing-equal-seat",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={"as_of_date": "2026-07-06", "max_stale_trading_days": 3},
    )

    plan = _scheduler()._build_fair25d_baseline_refresh_plan(task=task)

    assert plan["should_generate"] is True
    latest = _require_mapping(plan["latest_research_current_incumbents_fair25d"])
    assert latest["status"] == "rejected"
    assert latest["reason"] == "research_fair25d_requires_equal_seat_allocation"


def test_fair25d_baseline_refresh_regenerates_when_research_uses_formal_history_snapshots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A current fingerprint cannot make old formal selector snapshots reusable."""
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir()
    runtime_path = runtime_dir / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260706_200kacct.json"
    runtime_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "phase": "finished",
                "alignment_mode": "formal-current",
                "request": {
                    "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                    "horizons": [25],
                    "replay_mode": "rebuild_all_with_current_incumbents",
                    "window_sampling": "latest_only",
                    "alignment_mode": "formal-current",
                    "evaluation_seat_allocation_mode": "equal_seat",
                    "snapshot_root": "runtime_data/stock_selection_history",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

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
    task = DataUpdateTask(
        task_id="fair25d-formal-snapshot-root",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={"as_of_date": "2026-07-06", "max_stale_trading_days": 3},
    )

    plan = _scheduler()._build_fair25d_baseline_refresh_plan(task=task)

    assert plan["should_generate"] is True
    latest = _require_mapping(plan["latest_research_current_incumbents_fair25d"])
    assert latest["status"] == "rejected"
    assert latest["reason"] == "research_fair25d_requires_isolated_current_selector_snapshots"


def test_fair25d_baseline_refresh_generates_research_current_incumbents_when_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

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
            "selected_days": list(kwargs["selected_days"]),
            "written": {"sl": len(kwargs["selected_days"])},
        },
    )

    account_calls: dict[str, object] = {}

    def _fake_build_research_account_snapshots(**kwargs: object) -> dict[str, object]:
        account_calls["kwargs"] = dict(kwargs)
        return {
            "account_snapshot_root": "runtime_data/research_accounts/cash_200000_f25d20260706",
            "snapshot_count": 25,
        }

    replay_calls: dict[str, object] = {}
    fresh_report_path = tmp_path / "runtime_data" / "research_fair25d.json"
    fresh_report_path.parent.mkdir(parents=True, exist_ok=True)
    fresh_report_path.write_text(
        json.dumps(
            {
                "run_id": "fresh-research-fair25d",
                "window_end": "2026-07-06",
                "results": _required_weight_results(),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def _fake_replay(**kwargs: object) -> dict[str, object]:
        replay_calls["kwargs"] = dict(kwargs)
        return {
            "status": "ok",
            "summary": "ok",
            "artifacts": {"last": "runtime_data/production_aligned_replay_last__demo.json"},
            "results": {
                "offline_eval_replay": {
                    "items": [
                        {
                            "status": "ok",
                            "artifacts": {
                                "research_snapshot": fresh_report_path.as_posix(),
                            },
                        }
                    ]
                }
            },
        }

    monkeypatch.setattr(
        "zservices.trading.max_position_size_offline_compare_service.build_research_account_snapshots",
        _fake_build_research_account_snapshots,
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.generate_production_aligned_replay_report",
        _fake_replay,
    )
    refresh_calls: list[dict[str, object]] = []

    def _fake_refresh(**kwargs: object) -> dict[str, object]:
        refresh_calls.append(dict(kwargs))
        return {
            "generated": True,
            "window_end": "2026-07-06",
            "facts_only": True,
        }

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_trading_plan_offline_eval."
        "_refresh_arbitration_weights_after_offline_eval",
        _fake_refresh,
    )
    task = DataUpdateTask(
        task_id="fair25d-generate",
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.NORMAL,
        metadata={
            "as_of_date": "2026-07-06",
            "max_stale_trading_days": 3,
            "research_initial_cash": 200000.0,
        },
    )

    out = _scheduler()._execute_trading_plan_fair25d_baseline_refresh(
        task=task,
        trace_id="trace-fair25d",
    )

    assert out["generated"] is True
    assert out["window_end"] == "2026-07-06"
    account_kwargs = _require_mapping(account_calls["kwargs"])
    assert account_kwargs["initial_cash"] == 200000.0
    assert len(_require_strings(account_kwargs["days"])) == 26
    replay_kwargs = _require_mapping(replay_calls["kwargs"])
    assert replay_kwargs["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert replay_kwargs["alignment_mode"] == "formal-current"
    assert replay_kwargs["evaluation_seat_allocation_mode"] == "equal_seat"
    assert replay_kwargs["window_sampling"] == "latest_only"
    assert replay_kwargs["horizons"] == [25]
    assert replay_kwargs["write_last"] is False
    assert replay_kwargs["snapshot_root"] == "runtime_data/research_current_selector_snapshots/test"
    assert replay_kwargs["runtime_channel"] == "research_current_incumbents_fair25d_20260706_200kacct"
    refresh = _require_mapping(task.metadata["trading_plan_fair25d_baseline_refresh"])
    assert refresh["generated"] is True
    arbitration_refresh = _require_mapping(refresh["arbitration_weights_refresh"])
    assert arbitration_refresh["generated"] is True
    assert len(refresh_calls) == 1
    passed_report = _require_mapping(refresh_calls[0]["report"])
    assert passed_report["run_id"] == "fresh-research-fair25d"


def test_purge_superseded_research_fair25d_artifacts_keeps_only_verified_channel(
    tmp_path: Path,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_plan_offline_eval import (
        _purge_superseded_research_fair25d_artifacts,
    )

    runtime_root = tmp_path / "runtime_data"
    channel = "research_current_incumbents_fair25d_20260728_verified"
    keep_runtime = runtime_root / f"production_aligned_replay_runtime__{channel}.json"
    keep_last = runtime_root / f"production_aligned_replay_last__{channel}.json"
    keep_history = runtime_root / f"production_aligned_replay_history__{channel}"
    for path in (keep_runtime, keep_last, keep_history / "report.json"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    old_channel = "research_current_incumbents_fair25d_20260727_stale"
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
    channel = "research_current_incumbents_fair25d_20260728_verified"
    old_channel = "research_current_incumbents_fair25d_20260727_stale"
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
    channel = "research_current_incumbents_fair25d_20260728_verified"
    keep_runtime = runtime_root / f"production_aligned_replay_runtime__{channel}.json"
    unexpected_last = runtime_root / "production_aligned_replay_last__unrelated.json"
    old_runtime = runtime_root / "production_aligned_replay_runtime__research_current_incumbents_fair25d_old.json"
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
    channel = "research_current_incumbents_fair25d_20260728_verified"
    keep_runtime = runtime_root / f"production_aligned_replay_runtime__{channel}.json"
    keep_last = runtime_root / f"production_aligned_replay_last__{channel}.json"
    old_channel = "research_current_incumbents_fair25d_20260727_stale"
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
    channel = "research_current_incumbents_fair25d_20260728_verified"
    missing_runtime = runtime_root / f"production_aligned_replay_runtime__{channel}.json"
    missing_last = runtime_root / f"production_aligned_replay_last__{channel}.json"
    old_runtime = runtime_root / "production_aligned_replay_runtime__research_current_incumbents_fair25d_old.json"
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


def test_fair25d_baseline_refresh_stops_before_account_or_replay_when_selector_snapshots_fail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stale selector snapshot must never produce replacement evidence."""
    monkeypatch.chdir(tmp_path)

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


def test_fair25d_baseline_refresh_busy_does_not_refresh_weights(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A replay lock is not evidence and must not downgrade an existing weight SSOT."""
    monkeypatch.chdir(tmp_path)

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

    def _unexpected_refresh(**kwargs: object) -> NoReturn:
        raise AssertionError("busy replay must not refresh arbitration weights")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_trading_plan_offline_eval."
        "_refresh_arbitration_weights_after_offline_eval",
        _unexpected_refresh,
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
    refresh = _require_mapping(out["arbitration_weights_refresh"])
    assert refresh["reason"] == "replay_not_successful:busy"


def test_fair25d_baseline_refresh_timeout_does_not_refresh_weights(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A replay may finish late, but a scheduler timeout must block downstream weights."""
    monkeypatch.chdir(tmp_path)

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
    refresh_calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_trading_plan_offline_eval."
        "_refresh_arbitration_weights_after_offline_eval",
        lambda **kwargs: refresh_calls.append(dict(kwargs)),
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
    assert _require_mapping(out["arbitration_weights_refresh"])["reason"] == "scheduler_timeout_before_downstream_refresh"
    assert refresh_calls == []
