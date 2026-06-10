"""
文件路径：tests/unit/zservices/test_production_aligned_replay_service.py
文件名：test_production_aligned_replay_service.py
文件职责：
- 验证生产对齐回放外壳的最小契约：
  - 有完整历史计划时，能选择正确 window_end 做回放；
  - 允许补缺口时，会先走正式计划补齐再按周回放；
  - 不允许补缺口时，必须显式报错，不能静默给出误导性结果。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any


def _write_plan_file(plan_root: Path, day: str, trader_type: str) -> None:
    day_dir = plan_root / day
    day_dir.mkdir(parents=True, exist_ok=True)
    name = "trading_plan_default.json" if trader_type == "default" else f"trading_plan_{trader_type}.json"
    (day_dir / name).write_text(
        json.dumps({"trading_plan": {"status": "ok"}, "signals": [{"symbol": "000001.SZ", "target_position": 0.1}]}, ensure_ascii=False),
        encoding="utf-8",
    )


def _write_valid_account_snapshots(runtime_dir: Path, days: list[str]) -> None:
    hist_dir = runtime_dir / "accounting" / "account_snapshot_history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    for day in days:
        (hist_dir / f"{day}_account_snapshot.json").write_text(
            json.dumps(
                {
                    "as_of_date": day,
                    "timezone": "Asia/Shanghai",
                    "status": "ok",
                    "cash": 100000.0,
                    "current_portfolio_value": 100000.0,
                    "peak_portfolio_value": 100000.0,
                    "day_start_portfolio_value": 100000.0,
                    "intraday_peak_portfolio_value": 100000.0,
                    "positions": {},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )


def test_production_aligned_replay_latest_only_uses_latest_complete_day(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_aligned_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")
    for day in ["2026-01-05", "2026-01-06", "2026-01-07"]:
        _write_plan_file(plan_root, day, "default")
        _write_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06", "2026-01-07"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())

    calls: list[dict] = []

    def _fake_generate(**kwargs):
        calls.append(dict(kwargs))
        return {"status": "ok", "summary": "demo", "artifacts": {"history": "runtime_data/demo.json"}}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_generate)

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default", "stable"],
        plan_root=str(plan_root),
        write_reports=False,
        write_last=False,
        write_history=False,
    )

    assert report["status"] == "ok"
    assert report["alignment_mode"] == "historical-baseline"
    assert report["results"]["selected_window_ends"] == ["2026-01-07"]
    assert len(calls) == 1
    assert calls[0]["window_end"] == "2026-01-07"
    assert calls[0]["write"] is False
    assert report["results"]["plan_coverage_after"]["missing_days_union_count"] == 0


def test_production_aligned_replay_blocks_formal_current_with_historical_only(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_aligned_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default"],
        replay_mode="historical_artifacts_only",
        alignment_mode="formal-current",
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "formal_current_requires_current_aligned_replay_mode"
    assert report["results"]["alignment_guard"]["alignment_mode"] == "formal-current"


def test_production_aligned_replay_weekly_mode_backfills_missing_days(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    snapshot_root = tmp_path / "snapshots"
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_aligned_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")
    snapshot_root.mkdir(parents=True, exist_ok=True)

    trading_days = [
        "2026-01-05",
        "2026-01-06",
        "2026-01-07",
        "2026-01-08",
        "2026-01-09",
        "2026-01-12",
        "2026-01-13",
        "2026-01-14",
        "2026-01-15",
        "2026-01-16",
    ]
    # 先只给每周最后一天，剩余缺口交给 backfill。
    for day in ["2026-01-09", "2026-01-16"]:
        _write_plan_file(plan_root, day, "default")
        _write_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())

    backfill_calls: list[dict] = []

    def _fake_backfill(**kwargs):
        backfill_calls.append(dict(kwargs))
        for day in trading_days:
            _write_plan_file(plan_root, day, "default")
            _write_plan_file(plan_root, day, "stable")
        return SimpleNamespace(
            considered_days=len(trading_days),
            days_with_missing_snapshot=0,
            missing_files_total=16,
            missing_files_by_trader={"default": 8, "stable": 8},
            files_written=16,
            errors=0,
        )

    monkeypatch.setattr(svc, "backfill_missing_trader_plans", _fake_backfill)

    eval_calls: list[dict] = []

    def _fake_generate(**kwargs):
        eval_calls.append(dict(kwargs))
        return {"status": "ok", "summary": f"offline_eval:{kwargs['window_end']}", "artifacts": {}}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_generate)

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-16",
        trader_types=["default", "stable"],
        replay_mode="rebuild_missing_artifacts",
        window_sampling="weekly",
        plan_root=str(plan_root),
        snapshot_root=str(snapshot_root),
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "ok"
    assert len(backfill_calls) == 1
    assert backfill_calls[0]["horizon_trading_days"] == len(trading_days)
    assert report["results"]["selected_window_ends"] == ["2026-01-09", "2026-01-16"]
    assert [call["window_end"] for call in eval_calls] == ["2026-01-09", "2026-01-16"]


def test_production_aligned_replay_historical_only_fails_when_plan_days_missing(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_aligned_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")
    _write_plan_file(plan_root, "2026-01-05", "default")
    _write_plan_file(plan_root, "2026-01-05", "stable")
    # 2026-01-06 缺 stable
    _write_plan_file(plan_root, "2026-01-06", "default")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())

    called = {"eval": 0}

    def _fake_generate(**kwargs):
        called["eval"] += 1
        return {"status": "ok", "summary": "should_not_run"}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_generate)

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        replay_mode="historical_artifacts_only",
        plan_root=str(plan_root),
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "historical_artifacts_missing_plan_days"
    assert called["eval"] == 0


def test_production_aligned_replay_rebuild_all_with_current_incumbents_uses_isolated_plan_root(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05", "2026-01-06", "2026-01-07"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    _write_valid_account_snapshots(runtime_dir, trading_days)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    monkeypatch.setattr(
        svc,
        "_try_build_trading_plan_generation_config_from_ssot",
        lambda: svc.TradingPlanGenerationConfig(),
    )
    generate_calls: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        generate_calls.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            _write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    eval_calls: list[dict] = []

    def _fake_eval(**kwargs):
        eval_calls.append(dict(kwargs))
        return {"status": "ok", "summary": "ok", "artifacts": {}}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_eval)
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        generated_plan_root_base=str(generated_root),
        readonly_candidate_shadow_field="effective_scores_rank_based",
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "ok"
    effective_plan_root = str(report["results"]["effective_plan_root"])
    assert effective_plan_root.startswith(str(generated_root).replace("\\", "/"))
    assert report["results"]["backfill"]["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert report["results"]["backfill"]["generated_days"] == len(trading_days)
    assert report["readonly_candidate_shadow_field"] == "effective_scores_rank_based"
    assert report["request"]["readonly_candidate_shadow_field"] == "effective_scores_rank_based"
    assert report["results"]["backfill"]["readonly_candidate_shadow_field"] == "effective_scores_rank_based"
    assert generate_calls
    cfg = generate_calls[0]["config"]
    assert cfg is not None
    assert str(cfg.rl_serving_readonly_candidate_shadow_field) == "effective_scores_rank_based"
    assert float(cfg.offline_eval_weight_ema_alpha) == 1.0
    assert float(cfg.offline_eval_weight_max_delta_per_update) == 1.0
    assert str(cfg.offline_eval_report_path).endswith("runtime_data/trading_plan_offline_eval_last.json")
    assert str(cfg.offline_eval_report_path).startswith(effective_plan_root)
    assert str(cfg.arbitration_weights_last_path_override).endswith(
        "runtime_data/trading_plan_arbitration_weights_last.json"
    )
    assert str(cfg.arbitration_weights_last_path_override).startswith(effective_plan_root)
    assert str(cfg.arbitration_weights_history_dir_override).endswith(
        "runtime_data/trading_plan_arbitration_weights_history"
    )
    assert str(cfg.arbitration_weights_history_dir_override).startswith(effective_plan_root)
    assert len(eval_calls) == 1
    assert eval_calls[0]["plan_root"] == effective_plan_root


def test_production_aligned_replay_rebuild_all_with_current_incumbents_passes_research_trading_policy_override(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    override_path = tmp_path / "policy_override.json"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    _write_valid_account_snapshots(runtime_dir, trading_days)
    override_payload = {
        "schema_version": 1,
        "policy_version": "research_idle_cash_compare_v1",
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.1,
            "deployment_fraction": 0.7,
            "max_daily_turnover_buy_cap": 0.6,
        },
    }
    override_path.write_text(json.dumps(override_payload, ensure_ascii=False), encoding="utf-8")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    monkeypatch.setattr(
        svc,
        "_try_build_trading_plan_generation_config_from_ssot",
        lambda: svc.TradingPlanGenerationConfig(),
    )
    generate_calls: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        generate_calls.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            _write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        generated_plan_root_base=str(generated_root),
        runtime_channel="research_idle_cash_compare",
        trading_policy_override_path=str(override_path),
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "ok"
    assert report["results"]["trading_policy_override"]["status"] == "loaded"
    assert report["results"]["trading_policy_override"]["policy_version"] == "research_idle_cash_compare_v1"
    assert generate_calls
    assert generate_calls[0]["policy_config_override"] == override_payload
    assert str(generate_calls[0]["policy_config_override_source"]).endswith("policy_override.json")


def test_production_aligned_replay_rebuild_all_with_frozen_incumbent_overrides(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    override_snapshot_path = tmp_path / "override" / "current_incumbents_snapshot.json"
    override_registry_path = tmp_path / "override" / "trader_rl_incumbent_registry.json"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    _write_valid_account_snapshots(runtime_dir, trading_days)

    override_snapshot = {
        "generated_at": "2026-01-04T12:00:00+00:00",
        "stock_selector": {
            "status": "ok",
            "version_id": "selector_demo",
            "manifest_path": str((tmp_path / "selector_manifest.json").as_posix()),
            "manifest_exists": True,
            "model_paths": {"stable": str((tmp_path / "selector_model.bin").as_posix())},
        },
        "rl_incumbents": {
            "status": "ok",
            "updated_at_utc": "2026-01-04T12:00:00+00:00",
            "by_trader": {
                "stable": {
                    "status": "ok",
                    "artifact_id": "stable_rl_demo",
                    "manifest_path": str((tmp_path / "stable_rl_manifest.json").as_posix()),
                    "manifest_exists": True,
                    "updated_at_utc": "2026-01-04T12:00:00+00:00",
                    "as_of_date": "2026-01-04",
                }
            },
        },
        "facts_only": True,
    }
    override_registry = {
        "updated_at_utc": "2026-01-04T12:00:00+00:00",
        "incumbents": {
            "stable": {
                "artifact_id": "stable_rl_demo",
                "manifest_path": str((tmp_path / "stable_rl_manifest.json").as_posix()),
                "updated_at_utc": "2026-01-04T12:00:00+00:00",
                "as_of_date": "2026-01-04",
            }
        },
    }
    (tmp_path / "selector_manifest.json").write_text("{}", encoding="utf-8")
    (tmp_path / "selector_model.bin").write_text("demo", encoding="utf-8")
    (tmp_path / "stable_rl_manifest.json").write_text("{}", encoding="utf-8")
    override_snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    override_snapshot_path.write_text(json.dumps(override_snapshot, ensure_ascii=False), encoding="utf-8")
    override_registry_path.write_text(json.dumps(override_registry, ensure_ascii=False), encoding="utf-8")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: (_ for _ in ()).throw(AssertionError("should_use_override_snapshot")),
    )
    monkeypatch.setattr(svc, "_try_build_trading_plan_generation_config_from_ssot", lambda: svc.TradingPlanGenerationConfig())
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    generate_calls: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        generate_calls.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            _write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        generated_plan_root_base=str(generated_root),
        runtime_channel="research_compare",
        current_incumbents_snapshot_override_path=str(override_snapshot_path),
        trader_rl_serving_registry_override_path=str(override_registry_path),
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "ok"
    assert report["results"]["current_incumbents_snapshot_override"]["status"] == "loaded"
    assert report["results"]["trader_rl_serving_registry_override"]["status"] == "loaded"
    assert report["results"]["current_incumbents_snapshot"]["rl_incumbents"]["by_trader"]["stable"]["artifact_id"] == "stable_rl_demo"
    assert generate_calls
    cfg = generate_calls[0]["config"]
    assert cfg is not None
    assert str(cfg.trader_rl_serving_registry_path) == str(override_registry_path.as_posix())


def test_production_aligned_replay_blocks_trading_policy_override_on_official_channel(tmp_path: Path) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    override_path = tmp_path / "policy_override.json"
    override_path.write_text(json.dumps({"schema_version": 1, "policy_version": "demo"}, ensure_ascii=False), encoding="utf-8")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default"],
        replay_mode="rebuild_missing_artifacts",
        runtime_channel="official",
        trading_policy_override_path=str(override_path),
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "official_runtime_channel_cannot_use_trading_policy_override_path" in str(report.get("error") or "")


def test_production_aligned_replay_blocks_incumbent_overrides_on_official_channel(tmp_path: Path) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    override_path = tmp_path / "current_incumbents_snapshot.json"
    registry_path = tmp_path / "trader_rl_incumbent_registry.json"
    override_path.write_text(
        json.dumps({"stock_selector": {"status": "ok"}, "rl_incumbents": {"status": "ok"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    registry_path.write_text(json.dumps({"incumbents": {"stable": {"artifact_id": "demo"}}}, ensure_ascii=False), encoding="utf-8")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default"],
        replay_mode="rebuild_all_with_current_incumbents",
        runtime_channel="official",
        current_incumbents_snapshot_override_path=str(override_path),
        trader_rl_serving_registry_override_path=str(registry_path),
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "official_runtime_channel_cannot_use_current_incumbents_snapshot_override_path" in str(report.get("error") or "")


def test_production_aligned_replay_rebuild_all_freezes_arbitration_weight_smoothing_for_off_lane(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    _write_valid_account_snapshots(runtime_dir, trading_days)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    monkeypatch.setattr(
        svc,
        "_try_build_trading_plan_generation_config_from_ssot",
        lambda: svc.TradingPlanGenerationConfig(),
    )
    generate_calls: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        generate_calls.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            _write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}})
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        generated_plan_root_base=str(generated_root),
        readonly_candidate_shadow_field="off",
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "ok"
    cfg = generate_calls[0]["config"]
    assert cfg is not None
    assert str(cfg.rl_serving_readonly_candidate_shadow_field) == "off"
    assert float(cfg.offline_eval_weight_ema_alpha) == 1.0
    assert float(cfg.offline_eval_weight_max_delta_per_update) == 1.0


def test_production_aligned_replay_rebuild_all_rejects_formal_generated_plan_root() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        generated_plan_root_base="reports/trader_plans",
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "generated_plan_root_base_points_to_formal_trading_plan_root"
    assert report["results"]["generated_plan_root_guard"]["status"] == "blocked"
    assert report["results"]["generated_plan_root_guard"]["formal_root_kind"] == "formal_trading_plan_root"


def test_production_aligned_replay_rebuild_all_rejects_formal_accounting_generated_plan_root() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        generated_plan_root_base="runtime_data/accounting/replay_generated_plans",
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "generated_plan_root_base_points_to_formal_accounting_root"
    guard = report["results"]["generated_plan_root_guard"]
    assert guard["status"] == "blocked"
    assert guard["formal_root_kind"] == "formal_accounting_root"


def test_production_aligned_replay_prepare_only_stops_after_plan_artifacts(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05", "2026-01-06"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    _write_valid_account_snapshots(runtime_dir, trading_days)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])

    def _fake_generate_plan(**kwargs):
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            _write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    called = {"eval": 0}

    def _fake_eval(**kwargs):
        called["eval"] += 1
        return {"status": "ok", "summary": "should_not_run", "artifacts": {}}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_eval)
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        generated_plan_root_base=str(generated_root),
        prepare_only=True,
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "prepare_only"
    assert report["reason"] == "prepare_only_stop_after_plan_artifacts"
    assert report["results"]["prepare_only"]["status"] == "ok"
    assert report["results"]["selected_window_ends"] == ["2026-01-06"]
    assert called["eval"] == 0


def test_production_aligned_replay_rebuild_all_with_current_incumbents_reuses_historical_account_context(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "accounting" / "account_snapshot_history").mkdir(parents=True, exist_ok=True)
    (runtime_dir / "accounting" / "seat_ledger_history").mkdir(parents=True, exist_ok=True)

    trading_days = ["2026-01-05"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
        (
            runtime_dir / "accounting" / "account_snapshot_history" / f"{day}_account_snapshot.json"
        ).write_text(
            json.dumps(
                {
                    "as_of_date": day,
                    "timezone": "Asia/Shanghai",
                    "status": "ok",
                    "cash": 88000.0,
                    "current_portfolio_value": 100000.0,
                    "peak_portfolio_value": 102000.0,
                    "day_start_portfolio_value": 99500.0,
                    "intraday_peak_portfolio_value": 101000.0,
                    "positions": {"000001.SZ": {"shares": 1000.0, "cost_price": 10.0}},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (
            runtime_dir / "accounting" / "seat_ledger_history" / f"{day}_seat_ledger.json"
        ).write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "summary": {"seat_count": 1, "owned_symbols": ["000001.SZ"]},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])

    captured: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        captured.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            _write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "ok"
    assert captured
    account_config = captured[0]["account_config"]
    assert isinstance(account_config, dict)
    assert account_config["positions_schema_version"] == "account_positions_v1"
    assert float(account_config["available_cash"]) == 88000.0
    assert str((account_config.get("seat_ledger") or {}).get("path") or "").endswith(
        "runtime_data/accounting/seat_ledger_history/2026-01-05_seat_ledger.json"
    )
    assert report["results"]["backfill"]["days_with_missing_account_snapshot"] == 0


def test_production_aligned_replay_rebuild_all_treats_empty_account_snapshot_as_missing(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "accounting" / "account_snapshot_history").mkdir(parents=True, exist_ok=True)

    day = "2026-01-05"
    (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    (runtime_dir / "accounting" / "account_snapshot_history" / f"{day}_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": day,
                "timezone": "Asia/Shanghai",
                "status": "ok",
                "cash": 0.0,
                "current_portfolio_value": 0.0,
                "positions": {},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=[day], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])

    called: list[dict[str, Any]] = []
    monkeypatch.setattr(svc, "generate_trading_plan_for_date", lambda **kwargs: called.append(dict(kwargs)))
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date=day,
        end_date=day,
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "no_complete_plan_days_in_range"
    assert called == []
    assert report["results"]["backfill"]["days_with_missing_account_snapshot"] == 1


def test_production_aligned_replay_rebuild_all_records_error_samples(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05", "2026-01-06"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    _write_valid_account_snapshots(runtime_dir, trading_days)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])

    def _fake_generate_plan(**kwargs):
        out_dir = Path(str(kwargs["output_dir"]))
        if out_dir.name == "2026-01-06":
            raise RuntimeError("demo_plan_generation_failed")
        for trader_type in list(kwargs["trader_types"]):
            _write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "ok"
    backfill = report["results"]["backfill"]
    assert backfill["errors"] == 1
    assert backfill["error_type_counts"] == {"RuntimeError": 1}
    assert backfill["error_samples"] == [
        {
            "day": "2026-01-06",
            "error_type": "RuntimeError",
            "error_message": "demo_plan_generation_failed",
        }
    ]


def test_production_aligned_replay_rebuild_all_with_current_incumbents_supports_custom_account_snapshot_root(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    custom_account_root = tmp_path / "sandbox" / "accounting" / "account_snapshot_history"
    generated_root = tmp_path / "generated"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    custom_account_root.mkdir(parents=True, exist_ok=True)

    trading_days = ["2026-01-05"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
        (custom_account_root / f"{day}_account_snapshot.json").write_text(
            json.dumps(
                {
                    "as_of_date": day,
                    "timezone": "Asia/Shanghai",
                    "status": "ok",
                    "cash": 76000.0,
                    "current_portfolio_value": 98000.0,
                    "peak_portfolio_value": 100000.0,
                    "day_start_portfolio_value": 97500.0,
                    "intraday_peak_portfolio_value": 98500.0,
                    "positions": {"000001.SZ": {"shares": 800.0, "cost_price": 10.0}},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])

    captured: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        captured.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            _write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(custom_account_root),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
        write_history=False,
    )

    assert report["status"] == "ok"
    assert captured
    account_config = captured[0]["account_config"]
    assert isinstance(account_config, dict)
    assert account_config["positions_schema_version"] == "account_positions_v1"
    assert float(account_config["available_cash"]) == 76000.0
    assert account_config["positions"]["000001.SZ"]["shares"] == 800.0


def test_production_aligned_replay_account_snapshot_root_accepts_accounting_dir(
    tmp_path: Path,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    accounting_root = tmp_path / "sandbox" / "accounting"
    hist_dir = accounting_root / "account_snapshot_history"
    hist_dir.mkdir(parents=True)
    day = "2026-01-05"
    (hist_dir / f"{day}_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": day,
                "timezone": "Asia/Shanghai",
                "status": "ok",
                "cash": 76000.0,
                "current_portfolio_value": 98000.0,
                "peak_portfolio_value": 100000.0,
                "day_start_portfolio_value": 97500.0,
                "intraday_peak_portfolio_value": 98500.0,
                "positions": {"000001.SZ": {"shares": 800.0, "cost_price": 10.0}},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    account_config = svc._build_historical_account_config_for_replay_day(  # noqa: SLF001
        as_of_date=day,
        account_snapshot_root=accounting_root,
    )

    assert isinstance(account_config, dict)
    assert account_config["available_cash"] == 76000.0
    assert account_config["positions"]["000001.SZ"]["shares"] == 800.0


def test_production_aligned_replay_request_fingerprint_includes_account_snapshot_root() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    request_base = {
        "start_date": "2026-01-05",
        "end_date": "2026-01-05",
        "trader_types": ["default", "stable"],
        "horizons": [5, 20, 60],
        "replay_mode": "rebuild_all_with_current_incumbents",
        "window_sampling": "latest_only",
        "plan_root": "reports/trader_plans",
        "snapshot_root": "runtime_data/stock_selection_history",
        "generated_plan_root_base": "runtime_data/production_aligned_replay_generated_plans",
    }

    fp_formal = svc._build_request_fingerprint(  # noqa: SLF001
        request_payload={
            **request_base,
            "account_snapshot_root": "",
        },
        current_incumbents_snapshot=None,
    )
    fp_research = svc._build_request_fingerprint(  # noqa: SLF001
        request_payload={
            **request_base,
            "account_snapshot_root": "runtime_data/research_accounts/demo",
        },
        current_incumbents_snapshot=None,
    )

    assert fp_formal != fp_research


def test_production_aligned_replay_resume_reuses_previous_window_result(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    for day in ["2026-01-05", "2026-01-06"]:
        _write_plan_file(plan_root, day, "default")
        _write_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_load_resume_items",
        lambda **kwargs: {
            "2026-01-06": {
                "window_end": "2026-01-06",
                "status": "ok",
                "summary": "resumed",
                "artifacts": {"history": "runtime_data/demo.json"},
            }
        },
    )
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    called = {"eval": 0}

    def _fake_eval(**kwargs):
        called["eval"] += 1
        return {"status": "ok", "summary": "should_not_run", "artifacts": {}}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_eval)

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        plan_root=str(plan_root),
        write_reports=False,
        write_history=False,
    )

    replay = report["results"]["offline_eval_replay"]
    assert report["status"] == "ok"
    assert replay["resume_hits"] == 1
    assert called["eval"] == 0
    assert replay["items"][0]["resumed"] is True


def test_production_aligned_replay_writes_replay_profit_diagnostics_when_reports_enabled(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    for day in ["2026-01-05", "2026-01-06"]:
        _write_plan_file(plan_root, day, "default")
        _write_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            _ = (start_date, end_date)
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {
            "status": "ok",
            "summary": "ok",
            "artifacts": {"history": "runtime_data/demo_offline_eval.json"},
            "window_end": kwargs.get("window_end"),
        },
    )
    monkeypatch.setattr(svc, "_refresh_derived_reports", lambda: {"status": "ok"})
    diag_calls: list[dict] = []

    monkeypatch.setattr(
        "zservices.preflight.profit_path_diagnostics_service.generate_profit_path_diagnostics",
        lambda **kwargs: diag_calls.append(dict(kwargs))
        or {
            "status": "ok",
            "artifacts": {
                "scene_last_path": "runtime_data/profit_path_diagnostics_scene_last/production_aligned_replay.json"
            },
        },
    )

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        plan_root=str(plan_root),
        write_reports=True,
        write_history=False,
        refresh_derived=False,
    )

    assert report["status"] == "ok"
    assert diag_calls
    assert diag_calls[-1]["scene_type"] == "production_aligned_replay"
    assert diag_calls[-1]["scene_path"] == tmp_path / "runtime" / "last.json"
    assert diag_calls[-1]["write_global_last"] is True


def test_production_aligned_replay_research_channel_keeps_profit_diagnostics_off_global_last(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    for day in ["2026-01-05", "2026-01-06"]:
        _write_plan_file(plan_root, day, "default")
        _write_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            _ = (start_date, end_date)
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {
            "status": "ok",
            "summary": "ok",
            "artifacts": {"history": "runtime_data/demo_offline_eval.json"},
            "window_end": kwargs.get("window_end"),
        },
    )

    diag_calls: list[dict] = []
    monkeypatch.setattr(
        "zservices.preflight.profit_path_diagnostics_service.generate_profit_path_diagnostics",
        lambda **kwargs: diag_calls.append(dict(kwargs))
        or {
            "status": "ok",
            "artifacts": {
                "scene_last_path": "runtime_data/profit_path_diagnostics_scene_last/production_aligned_replay.json",
                "global_last_written": False,
            },
        },
    )

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        plan_root=str(plan_root),
        write_reports=True,
        write_history=False,
        refresh_derived=False,
        runtime_channel="research_step_c_selection_scores_raw",
    )

    assert report["status"] == "ok"
    assert diag_calls
    assert diag_calls[-1]["scene_type"] == "production_aligned_replay"
    assert diag_calls[-1]["write_global_last"] is False


def test_production_aligned_replay_research_channel_cannot_refresh_official_latest(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    for day in ["2026-01-05", "2026-01-06"]:
        _write_plan_file(plan_root, day, "default")
        _write_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            _ = (start_date, end_date)
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    eval_calls: list[dict[str, Any]] = []

    def _fake_eval(**kwargs):
        eval_calls.append(dict(kwargs))
        return {
            "status": "ok",
            "summary": "ok",
            "artifacts": {},
            "window_end": kwargs.get("window_end"),
        }

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_eval)
    refresh_calls = {"count": 0}
    monkeypatch.setattr(
        svc,
        "_refresh_derived_reports",
        lambda: refresh_calls.__setitem__("count", refresh_calls["count"] + 1) or {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.preflight.profit_path_diagnostics_service.generate_profit_path_diagnostics",
        lambda **kwargs: {"status": "ok", "artifacts": {"scene_last_path": "runtime_data/demo.json"}},
    )

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        plan_root=str(plan_root),
        write_reports=True,
        write_last=True,
        write_history=False,
        refresh_derived=True,
        runtime_channel="research_guard_demo",
    )

    assert report["status"] == "ok"
    assert eval_calls
    assert eval_calls[-1]["write_last"] is False
    assert refresh_calls["count"] == 0
    assert report["results"]["derived_refresh"]["status"] == "skipped"
    assert report["results"]["derived_refresh"]["reason"] == (
        "research_runtime_channel_cannot_refresh_official_derived_reports"
    )


def test_production_aligned_replay_research_channel_uses_isolated_runtime_paths(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    for day in ["2026-01-05", "2026-01-06"]:
        _write_plan_file(plan_root, day, "default")
        _write_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            _ = (start_date, end_date)
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_aligned_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "production_aligned_replay_runtime.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "production_aligned_replay_last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "production_aligned_replay_history")
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}, "window_end": kwargs.get("window_end")},
    )

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        plan_root=str(plan_root),
        write_reports=False,
        write_history=False,
        runtime_channel="research_demo",
        trace_id="trace-demo",
        parent_trace_id="parent-demo",
    )

    assert report["status"] == "ok"
    assert report["runtime_channel"] == "research_demo"
    assert report["trace_id"] == "trace-demo"
    assert report["parent_trace_id"] == "parent-demo"
    assert str(report["artifacts"]["runtime_status"]).endswith("production_aligned_replay_runtime__research_demo.json")
    assert str(report["artifacts"]["lock_path"]).endswith("production_aligned_replay__research_demo.lock")

    runtime_state = json.loads(
        (tmp_path / "runtime" / "production_aligned_replay_runtime__research_demo.json").read_text(encoding="utf-8")
    )
    assert runtime_state["runtime_channel"] == "research_demo"
    assert runtime_state["trace_id"] == "trace-demo"
    assert runtime_state["parent_trace_id"] == "parent-demo"


def test_build_plan_inputs_for_snapshot_includes_research_flags_only_when_provided() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_path = Path("runtime_data/stock_selection_history/2026-01-07_stock_selection_by_trader.json")
    baseline = svc._build_plan_inputs_for_snapshot(snapshot_path, ["opportunistic"])
    assert "research_experiment_flags" not in baseline["opportunistic"]

    flagged = svc._build_plan_inputs_for_snapshot(
        snapshot_path,
        ["opportunistic"],
        research_experiment_flags={"opportunistic_research_candidate_a": True},
    )
    assert flagged["opportunistic"]["research_experiment_flags"] == {
        "opportunistic_research_candidate_a": True
    }
