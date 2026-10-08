"""
文件路径：tests/unit/zservices/test_trading_plan_offline_eval_weekly_dedupe.py
文件名：test_trading_plan_offline_eval_weekly_dedupe.py
主要功能/职责：回归保护：周度离线评估必须按 unique window_end 积累证据；同一 window_end 默认跳过，避免"重跑刷周数"。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any, TypeGuard, cast

import pytest

from zservices.trading.trading_plan_offline_evaluation_service import (
    _build_window_end_plan_input_consistency_snapshot,
)


def _write_json(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


def _json_string_list(parent: Mapping[str, object], key: str) -> list[str]:
    value = parent[key]
    assert isinstance(value, list) and all(isinstance(item, str) for item in value)
    return value


def _write_min_plan_day(plan_root: Path, day: str) -> None:
    _write_json(
        plan_root / day / "trading_plan_default.json",
        {
            "plan_metadata": {
                "as_of_date": day,
                "trader_type": "default",
                "plan_type": "official",
            },
            "signals": [],
            "trading_plan": {"orders": []},
            "diagnostics": {},
        },
    )


def test_offline_eval_explicit_window_end_requires_exact_plan_day(tmp_path: Path) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    plan_root = tmp_path / "reports" / "trader_plans"
    _write_min_plan_day(plan_root, "2026-03-05")

    with pytest.raises(RuntimeError, match="requested window_end plan day missing"):
        svc.generate_trading_plan_offline_evaluation_report(
            plan_root=str(plan_root),
            window_end="2026-03-06",
            write=False,
        )


def test_offline_eval_default_window_falls_back_when_trading_calendar_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    plan_root = tmp_path / "reports" / "trader_plans"
    _write_min_plan_day(plan_root, "2026-03-05")
    monkeypatch.setattr(svc, "get_calendar_service", lambda: (_ for _ in ()).throw(RuntimeError("no_calendar")))

    out = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        write=False,
    )

    assert out["window_end"] == "2026-03-05"
    inputs = _json_object(out, "inputs")
    window_end_resolution = _json_object(inputs, "window_end_resolution")
    assert window_end_resolution["status"] == "fallback"
    assert window_end_resolution["reason"] == (
        "trading_calendar_unavailable_fallback_to_latest_dir_day"
    )


def test_build_window_end_plan_input_consistency_snapshot_marks_stale_for_missing_or_mismatched_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-01-10"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    _write_json(
        tmp_path / "runtime_data" / "market_env_daily_facts_last.json",
        {
            "status": "ready",
            "generated_at_utc": "2026-01-10T00:00:00+00:00",
            "model_version_id": "market_env_v5",
            "model_feature_profile": "index_core_v5",
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "stock_selector_registry__global.json",
        {"current": {"version_id": "selector_v2"}},
    )
    _write_json(
        plan_dir / "trading_plan_final.json",
        {
            "plan_metadata": {
                "generated_at": "",
                "plan_type": "official",
                "market_env": {"feature_profile": "index_core_v2", "model_version": "market_env_v2"},
                "stock_selection": {"stock_selector_version_id": "selector_v1"},
            }
        },
    )

    out = _build_window_end_plan_input_consistency_snapshot(
        plan_root=tmp_path / "reports" / "trader_plans",
        window_end_day=date.fromisoformat("2026-01-10"),
        trader_types=["default"],
    )

    assert out["status"] == "stale"
    assert out["stale_plan_inputs"] is True
    assert "default" in _json_string_list(out, "stale_traders")
    by_trader = _json_object(out, "by_trader")
    node = _json_object(by_trader, "default")
    assert "plan_metadata.generated_at" in _json_string_list(node, "missing_metadata_keys")
    assert "plan_metadata.market_env.feature_profile" in _json_string_list(node, "mismatch_fields")
    assert "plan_metadata.stock_selection.stock_selector_version_id" in _json_string_list(node, "mismatch_fields")


def test_build_window_end_plan_input_consistency_ignores_historical_plan_market_env_diagnostic_drift(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Active MarketEnv pointer updates must not rewrite historical plan identity."""
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-01-10"
    plan_dir.mkdir(parents=True, exist_ok=True)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)

    _write_json(
        runtime_dir / "market_env_daily_facts_last.json",
        {
            "status": "ready",
            "generated_at_utc": "2026-01-12T00:00:00+00:00",
            "model_version_id": "market_env_v5",
            "model_feature_profile": "index_core_v5",
        },
    )
    _write_json(
        runtime_dir / "stock_selector_registry__global.json",
        {"current": {"version_id": "selector_v1"}},
    )
    _write_json(
        plan_dir / "trading_plan_final.json",
        {
            "plan_metadata": {
                "generated_at": "2026-01-10T12:00:00+00:00",
                "plan_type": "official",
                "market_env": {
                    "feature_profile": "index_core_v2",
                    "model_version": "market_env_v2",
                    "binding_scope": "plan_generation_current_pointer_diagnostic",
                    "binding_semantics": "not_rl_or_selector_observation_binding",
                },
                "stock_selection": {"stock_selector_version_id": "selector_v1"},
                "rl_runtime": {"observation_schema_version": "d1_observation_v11_global_market_env_candidate"},
            },
        },
    )

    out = svc._build_window_end_plan_input_consistency_snapshot(
        plan_root=tmp_path / "reports" / "trader_plans",
        window_end_day=date.fromisoformat("2026-01-10"),
        trader_types=["default"],
    )

    assert out["status"] == "ok"
    assert out["stale_plan_inputs"] is False
    by_trader = _json_object(out, "by_trader")
    node = _json_object(by_trader, "default")
    assert _json_string_list(node, "mismatch_fields") == []


def test_build_window_end_plan_input_consistency_rejects_missing_replay_pit_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-01-10"
    plan_dir.mkdir(parents=True, exist_ok=True)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    _write_json(
        runtime_dir / "market_env_daily_facts_last.json",
        {"status": "ready", "model_version_id": "future_v2", "model_feature_profile": "future"},
    )
    _write_json(runtime_dir / "stock_selector_registry__global.json", {"current": {"version_id": "selector_v1"}})
    _write_json(
        plan_dir / "trading_plan_final.json",
        {
            "plan_metadata": {
                "generated_at": "2026-01-10T12:00:00+00:00",
                "plan_type": "official",
                "market_env": {
                    "status": "partial",
                    "as_of_date": None,
                    "feature_profile": "unknown",
                    "model_version": "unknown",
                    "binding_scope": "replay_bound_evidence",
                },
                "stock_selection": {"stock_selector_version_id": "selector_v1"},
                "rl_runtime": {"observation_schema_version": "d1_observation_v11_global_market_env_candidate"},
            },
        },
    )

    out = svc._build_window_end_plan_input_consistency_snapshot(
        plan_root=tmp_path / "reports" / "trader_plans",
        window_end_day=date.fromisoformat("2026-01-10"),
        trader_types=["default"],
    )

    assert out["status"] == "stale"
    node = _json_object(_json_object(out, "by_trader"), "default")
    assert "plan_metadata.market_env.replay_pit_evidence_required" in _json_string_list(
        node, "missing_metadata_keys"
    )
    assert _json_string_list(node, "mismatch_fields") == []


def test_build_window_end_plan_input_consistency_accepts_valid_replay_pit_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-01-10"
    plan_dir.mkdir(parents=True, exist_ok=True)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    _write_json(
        runtime_dir / "market_env_daily_facts_last.json",
        {"status": "ready", "model_version_id": "future_v2", "model_feature_profile": "future"},
    )
    _write_json(runtime_dir / "stock_selector_registry__global.json", {"current": {"version_id": "selector_v1"}})
    _write_json(
        plan_dir / "trading_plan_final.json",
        {
            "plan_metadata": {
                "generated_at": "2026-01-10T12:00:00+00:00",
                "plan_type": "official",
                "market_env": {
                    "status": "ready",
                    "as_of_date": "2026-01-10",
                    "feature_profile": "index_core_v5",
                    "model_version": "market_env_v5",
                    "binding_scope": "replay_bound_evidence",
                },
                "stock_selection": {"stock_selector_version_id": "selector_v1"},
                "rl_runtime": {"observation_schema_version": "d1_observation_v11_global_market_env_candidate"},
            },
        },
    )

    out = svc._build_window_end_plan_input_consistency_snapshot(
        plan_root=tmp_path / "reports" / "trader_plans",
        window_end_day=date.fromisoformat("2026-01-10"),
        trader_types=["default"],
    )

    assert out["status"] == "ok"
    assert out["stale_plan_inputs"] is False
    node = _json_object(_json_object(out, "by_trader"), "default")
    assert _json_string_list(node, "missing_metadata_keys") == []
    assert _json_string_list(node, "mismatch_fields") == []


def test_offline_eval_helper_backfills_missing_trader_plans_before_generation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin

    class _DummyScheduler(DataUpdateSchedulerTrainingMixin):
        pass

    called: dict[str, object] = {}

    def _fake_backfill_missing_trader_plans(**kwargs: object) -> SimpleNamespace:
        called.update(kwargs)
        return SimpleNamespace(
            considered_days=5,
            days_with_missing_snapshot=1,
            missing_files_total=7,
            missing_files_by_trader={"default": 2, "stable": 5},
            files_written=6,
            errors=0,
        )

    monkeypatch.setattr(
        "zservices.trading.trading_plan_backfill_service.backfill_missing_trader_plans",
        _fake_backfill_missing_trader_plans,
    )

    task = cast(
        Any,
        SimpleNamespace(
            metadata={
                "plan_root": "reports/trader_plans",
                "snapshot_root": "runtime_data/stock_selection_history",
                "plan_backfill_horizon_trading_days": 60,
                "plan_backfill_trader_types": ["default", "stable"],
            }
        ),
    )
    diag = _DummyScheduler()._maybe_backfill_recent_trader_plans_for_offline_eval(
        task=task,
        precheck={"latest_plan_window_end": "2026-04-03"},
    )

    assert diag["ran"] is True
    assert diag["reason"] == "ok"
    assert diag["files_written"] == 6
    assert called["end_date"] == "2026-04-03"
    assert called["trader_types"] == ["default", "stable"]
