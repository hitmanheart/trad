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


class _TradingDayCalendar:
    def is_trading_day(self, day: str) -> bool:
        return True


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


def test_should_generate_new_offline_eval_no_plan_days(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        should_generate_new_offline_eval,
    )

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    out = should_generate_new_offline_eval(plan_root="reports/trader_plans")
    assert out["facts_only"] is True
    assert out["should_generate"] is False
    assert out["reason"] == "no_plan_days"


def test_should_generate_new_offline_eval_skip_same_window_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        OUT_LAST,
        should_generate_new_offline_eval,
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.get_calendar_service",
        lambda: _TradingDayCalendar(),
    )
    _write_min_plan_day(tmp_path / "reports" / "trader_plans", "2026-01-10")
    _write_json(tmp_path / OUT_LAST, {"window_end": "2026-01-10"})

    out = should_generate_new_offline_eval(plan_root="reports/trader_plans", offline_eval_last_path=tmp_path / OUT_LAST)
    assert out["facts_only"] is True
    assert out["should_generate"] is False
    assert out["reason"] == "window_end_already_evaluated"


def test_should_generate_new_offline_eval_generate_when_new_window_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        OUT_LAST,
        should_generate_new_offline_eval,
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.get_calendar_service",
        lambda: _TradingDayCalendar(),
    )
    _write_min_plan_day(tmp_path / "reports" / "trader_plans", "2026-01-10")
    _write_min_plan_day(tmp_path / "reports" / "trader_plans", "2026-01-11")
    _write_json(tmp_path / OUT_LAST, {"window_end": "2026-01-10"})

    out = should_generate_new_offline_eval(plan_root="reports/trader_plans", offline_eval_last_path=tmp_path / OUT_LAST)
    assert out["should_generate"] is True
    assert out["reason"] == "new_window_end_available"
    assert out["latest_plan_window_end"] == "2026-01-11"


def test_should_generate_new_offline_eval_force_rerun(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        OUT_LAST,
        should_generate_new_offline_eval,
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.get_calendar_service",
        lambda: _TradingDayCalendar(),
    )
    _write_min_plan_day(tmp_path / "reports" / "trader_plans", "2026-01-10")
    _write_json(tmp_path / OUT_LAST, {"window_end": "2026-01-10"})

    out = should_generate_new_offline_eval(
        plan_root="reports/trader_plans",
        offline_eval_last_path=tmp_path / OUT_LAST,
        force_rerun=True,
    )
    assert out["should_generate"] is True
    assert out["reason"] == "force_rerun"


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


@pytest.mark.skip(reason="retired stage-card downstream refresh")
def test_offline_eval_helper_refreshes_fix_jiaqiang_downstream_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin

    class _DummyScheduler(DataUpdateSchedulerTrainingMixin):
        pass

    monkeypatch.setattr(
        "zservices.preflight.profit_path_diagnostics_service.generate_profit_path_diagnostics",
        lambda **_kwargs: {
            "status": "ok",
            "scene_type": "official_offline_eval_latest",
            "window_end": "2026-04-18",
            "artifacts": {
                "last_path": "runtime_data/profit_path_diagnostics_last.json",
                "scene_last_path": "runtime_data/profit_path_diagnostics_scene_last/official_offline_eval_latest.json",
            },
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.fix_jiaqiang_stage1_rootcause_service.generate_fix_jiaqiang_stage1_rootcause_report",
        lambda **_kwargs: {
            "status": "ok",
            "stage2_split": {"decision": "prefer_3B_supervised"},
            "homogeneity_section": {
                "trader_style_divergence_review_readiness": {
                    "status": "blocked_latest_official_sample_without_symbols",
                    "official_latest_symbol_count_total": 0,
                }
            },
            "artifacts": {
                "last_path": "runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json",
            },
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.context_hub_manifest_service.generate_context_hub_manifest",
        lambda **_kwargs: {
            "status": "ok",
            "as_of_date": "2026-04-18",
            "missing_required_assets": [],
        },
    )

    task = cast(Any, SimpleNamespace(metadata={}))
    summary = _DummyScheduler()._refresh_fix_jiaqiang_downstream_evidence_after_offline_eval(
        task=task,
        trace_id="trace_demo",
        refresh_context="offline_eval_generated",
    )

    assert summary["generated"] is True
    assert summary["refresh_context"] == "offline_eval_generated"
    assert task.metadata["profit_path_diagnostics"]["generated"] is True
    assert task.metadata["profit_path_diagnostics"]["scene_type"] == "official_offline_eval_latest"
    assert task.metadata["fix_jiaqiang_stage1_rootcause"]["stage2_split_decision"] == "prefer_3B_supervised"
    assert (
        task.metadata["fix_jiaqiang_stage1_rootcause"]["trader_style_divergence_readiness"]
        == "blocked_latest_official_sample_without_symbols"
    )
    assert task.metadata["context_hub_manifest"]["generated"] is True
    assert task.metadata["context_hub_manifest"]["output_path"] == "runtime_data/context_hub/manifest/context_hub_last.json"
    assert task.metadata["fix_jiaqiang_downstream_evidence_refresh"]["items"]["context_hub_manifest"]["status"] == "ok"
