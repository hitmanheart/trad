"""文件路径：tests/unit/zservices/jobs/test_scheduler_market_env_breadth_refresh.py
文件名：test_scheduler_market_env_breadth_refresh.py
文件职责：验证调度器日级 facts 刷新会顺手刷新 market breadth facts-only 产物。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from tests.unit.zservices.market_env_training_runtime_test_helpers import (
    install_market_env_test_calendar,
    market_env_probability_json,
)
from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


class _Host(DataUpdateSchedulerTrainingMixin):
    pass


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_market_env_facts_refresh_also_refreshes_market_breadth(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    import zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_market_env_training as scheduler_market_env
    import zservices.market_env.daily_facts_runtime as daily_facts_runtime
    import zservices.market_env.market_breadth_service as market_breadth_service
    import zservices.preflight.raw_snapshot_coverage_audit_service as raw_snapshot_coverage
    import zservices.sector.sector_resonance_daily_service as sector_resonance_daily_service

    calls: dict[str, object] = {}

    def _fake_ensure_active_market_env_daily_facts_ready(**kwargs: object) -> dict[str, object]:
        calls["daily_facts_kwargs"] = dict(kwargs)
        return {"success": True, "model_version_id": "daily_facts_test", "source": "unit_test"}

    def _fake_generate_market_breadth_daily_report(**kwargs: object) -> dict[str, object]:
        calls["breadth_kwargs"] = dict(kwargs)
        return {
            "status": "ready",
            "reason": "",
            "as_of_date": kwargs.get("as_of_date"),
            "source_trade_date": "2026-05-14",
            "artifacts": {
                "last_path": "runtime_data/market_breadth_daily_last.json",
                "history_path": "runtime_data/market_breadth_daily_history/2026-05-13_test_market_breadth_daily.json",
            },
            "facts_only": True,
            "no_behavior_change": True,
        }

    def _fake_generate_sector_resonance_daily_report(**kwargs: object) -> dict[str, object]:
        calls["sector_kwargs"] = dict(kwargs)
        return {
            "status": "ready",
            "reason": "",
            "as_of_date": kwargs.get("as_of_date"),
            "source_trade_date": "2026-05-13",
            "artifacts": {
                "last_path": "runtime_data/sector_resonance_daily_last.json",
                "history_path": "runtime_data/sector_resonance_daily_history/2026-05-13_sector_resonance_daily.json",
                "manifest_last": "runtime_data/sector_resonance_daily_manifest_last.json",
            },
            "facts_only": True,
            "no_behavior_change": True,
        }

    def _fake_generate_raw_snapshot_coverage_audit_report(**kwargs: object) -> dict[str, object]:
        calls["coverage_kwargs"] = dict(kwargs)
        return {
            "status": "success",
            "datasets": [{"key": "stock_daily_snapshot", "latest_present_day": "20260514"}],
            "summary": {"missing_required_total": 0},
            "rl_raw_env_facts_readiness": {"status": "ready", "blockers": []},
        }

    monkeypatch.setattr(
        daily_facts_runtime,
        "ensure_active_market_env_daily_facts_ready",
        _fake_ensure_active_market_env_daily_facts_ready,
    )
    monkeypatch.setattr(
        scheduler_market_env,
        "_refresh_bound_market_env_daily_facts",
        lambda **kwargs: {
            "status": "ready",
            "success": True,
            "refreshed_model_version_ids": [],
            "active_pointer_updated": False,
        },
    )
    monkeypatch.setattr(
        market_breadth_service,
        "generate_market_breadth_daily_report",
        _fake_generate_market_breadth_daily_report,
    )
    monkeypatch.setattr(
        sector_resonance_daily_service,
        "generate_sector_resonance_daily_report",
        _fake_generate_sector_resonance_daily_report,
    )
    monkeypatch.setattr(
        raw_snapshot_coverage,
        "generate_raw_snapshot_coverage_audit_report",
        _fake_generate_raw_snapshot_coverage_audit_report,
    )
    class _DownloadService:
        def load_base_stock_pool_symbols(self) -> list[str]:
            return []

    monkeypatch.setattr(
        "zservices.data.data_download_web_service.get_web_service",
        lambda: _DownloadService(),
    )

    task = DataUpdateTask(
        task_id="daily_workflow_test_market_env_daily_facts",
        task_type=DataUpdateTaskType.MARKET_ENV_TRAINING,
        metadata={
            "facts_refresh_only": True,
            "as_of_date": "2026-05-14",
            "market_env_lookback_days": 120,
            "index_universe": ["000001.SH"],
        },
    )

    ok = _Host()._execute_market_env_training_task(task, "trace-test")

    assert ok is True
    assert calls["breadth_kwargs"] == {"as_of_date": "2026-05-14", "write": True}
    assert calls["sector_kwargs"] == {"as_of_date": "2026-05-14", "write": True}
    training_handling = _require_mapping(task.metadata["market_env_training_handling"])
    breadth_refresh = _require_mapping(task.metadata["market_breadth_daily_refresh"])
    sector_refresh = _require_mapping(task.metadata["sector_resonance_daily_refresh"])
    assert training_handling["decision"] == "completed"
    assert breadth_refresh["generated"] is True
    assert breadth_refresh["source_trade_date"] == "2026-05-14"
    assert breadth_refresh["source_trade_date_matches_requested"] is True
    assert breadth_refresh["no_behavior_change"] is True
    assert sector_refresh["generated"] is True
    assert sector_refresh["source_trade_date"] == "2026-05-13"
    assert sector_refresh["no_behavior_change"] is True
    assert calls["coverage_kwargs"] == {
        "end_day": "20260514",
        "lookback_years": 0.2,
        "write": False,
        "cyq_expected_symbols": [],
    }
    coverage_refresh = _require_mapping(task.metadata["raw_snapshot_coverage_refresh"])
    assert coverage_refresh["generated"] is True
    assert coverage_refresh["status"] == "success"
    assert _require_mapping(coverage_refresh["rl_raw_env_facts_readiness"])["status"] == "ready"
    assert coverage_refresh["transaction_behavior_unchanged"] is True


def test_coverage_refresh_does_not_regress_or_replace_ssot_on_bad_report(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_market_env_training as mod
    import zservices.preflight.raw_snapshot_coverage_audit_service as coverage

    monkeypatch.chdir(tmp_path)
    out_path = tmp_path / "runtime_data" / "raw_snapshot_coverage_last.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    original = '{"status":"success","inputs":{"end_day":"20261022"}}\n'
    out_path.write_text(original, encoding="utf-8")
    monkeypatch.setattr(mod, "json", json)
    class _DownloadService:
        def load_base_stock_pool_symbols(self) -> list[str]:
            return ["000001.SZ", "600001.SH"]

    monkeypatch.setattr(
        "zservices.data.data_download_web_service.get_web_service",
        lambda: _DownloadService(),
    )

    def _report(**kwargs: object) -> dict[str, object]:
        assert kwargs["write"] is False
        assert kwargs["cyq_expected_symbols"] == ["000001.SZ", "600001.SH"]
        return {
            "status": "success",
            "datasets": [{"key": "stock_daily_snapshot", "latest_present_day": "20261022"}],
            "summary": {"missing_required_total": 0},
            "rl_raw_env_facts_readiness": {"status": "ready"},
        }

    monkeypatch.setattr(coverage, "generate_raw_snapshot_coverage_audit_report", _report)
    out = mod._refresh_raw_snapshot_coverage_after_facts_refresh(as_of_date="2026-10-21")
    assert out["generated"] is False
    assert out["reason"] == "historical_end_day_would_regress_latest"
    assert out_path.read_text(encoding="utf-8") == original

    monkeypatch.setattr(
        coverage,
        "generate_raw_snapshot_coverage_audit_report",
        lambda **kwargs: {"status": "error", "error": "calendar unavailable"},
    )
    out = mod._refresh_raw_snapshot_coverage_after_facts_refresh(as_of_date="2026-10-22")
    assert out["generated"] is False
    assert out["reason"] == "coverage_audit_failed"
    assert out_path.read_text(encoding="utf-8") == original


def test_bound_market_env_refresh_deduplicates_and_skips_active(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_market_env_training as mod
    import zservices.market_env.daily_facts_runtime as daily_facts_runtime

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "stock_selector_registry__global.json").write_text(
        """{
  "current": {
    "config": {
      "lgbm_ranker_market_env_model_version_ids": {
        "stable": "bound_v1",
        "trend": "active_v2",
        "opportunistic": "bound_v1",
        "explorer": "bound_v1"
      }
    }
  }
}
""",
        encoding="utf-8",
    )
    calls: list[dict[str, object]] = []

    def _fake_ensure(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {"success": True, "model_version_id": kwargs["model_version_id"]}

    monkeypatch.setattr(
        daily_facts_runtime,
        "ensure_market_env_daily_facts_ready_for_model_version",
        _fake_ensure,
    )

    out = mod._refresh_bound_market_env_daily_facts(
        active_model_version_id="active_v2",
        index_symbols=["000001.SH"],
        as_of_date="2026-07-31",
        lookback_days=120,
    )

    assert out["success"] is True
    assert out["bound_model_version_ids"] == ["active_v2", "bound_v1"]
    assert out["selector_bound_model_version_ids"] == ["active_v2", "bound_v1"]
    assert out["rl_bound_model_version_ids"] == []
    assert out["refreshed_model_version_ids"] == ["bound_v1"]
    assert calls == [
        {
            "model_version_id": "bound_v1",
            "index_symbols": ["000001.SH"],
            "as_of_date": "2026-07-31",
            "lookback_days": 120,
        }
    ]


def test_bound_market_env_refresh_includes_rl_incumbent_manifest_binding(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_market_env_training as mod
    import zservices.market_env.daily_facts_runtime as daily_facts_runtime

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "stock_selector_registry__global.json").write_text(
        '{"current": {"config": {"lgbm_ranker_market_env_model_version_ids": {"stable": "selector_v1"}}}}',
        encoding="utf-8",
    )
    manifest_path = runtime_dir / "training_runs" / "rl_stable" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        '{"metadata": {"market_env_model_version_id": "rl_v2"}}',
        encoding="utf-8",
    )
    (runtime_dir / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {"incumbents": {"stable": {"manifest_path": str(manifest_path)}}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    calls: list[dict[str, object]] = []

    def _fake_ensure(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {"success": True, "model_version_id": kwargs["model_version_id"]}

    monkeypatch.setattr(
        daily_facts_runtime,
        "ensure_market_env_daily_facts_ready_for_model_version",
        _fake_ensure,
    )

    out = mod._refresh_bound_market_env_daily_facts(
        active_model_version_id="active_v3",
        index_symbols=["000001.SH"],
        as_of_date="2026-07-31",
        lookback_days=120,
    )

    assert out["success"] is True
    assert out["selector_bound_model_version_ids"] == ["selector_v1"]
    assert out["rl_bound_model_version_ids"] == ["rl_v2"]
    assert out["bound_model_version_ids"] == ["rl_v2", "selector_v1"]
    assert [item["model_version_id"] for item in calls] == ["rl_v2", "selector_v1"]


def test_bound_market_env_refresh_waits_for_requested_open_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules import (
        scheduler_training_mixin_market_env_training as scheduler,
    )
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.market_env.market_env_judge_service import MarketEnvJudgeFactory
    from zservices.market_env.model_feature_contract import MARKET_ENV_MODEL_FEATURE_NAMES

    monkeypatch.chdir(tmp_path)
    dates = install_market_env_test_calendar(tmp_path, monkeypatch, "2026-11-26", "2026-11-29")
    context = {"status": "ready", "model_version_id": "bound_v1", "model_path": "unused.pkl"}
    monkeypatch.setattr(facts, "resolve_market_env_model_context", lambda _: context)
    monkeypatch.setattr(scheduler, "_load_bound_market_env_version_ids", lambda: ([], ["bound_v1"], ["bound_v1"]))

    class _LoadedModel:
        def load_model(self, *_args: object, **_kwargs: object) -> bool:
            return True

    monkeypatch.setattr(MarketEnvJudgeFactory, "create_market_env_judge", lambda *_args, **_kwargs: _LoadedModel())

    def build_frame(*, index_df: pd.DataFrame, model_version_id: str, **_kwargs: object) -> pd.DataFrame:
        return pd.DataFrame({
            "trade_date": index_df["date"].dt.strftime("%Y-%m-%d"),
            "market_env_model_version_id": model_version_id,
            "market_env_confidence_semantics": "two_axis_combined",
            "market_env_legacy_cross_axis_confidence": 0.65,
            "market_env_axis_combined_confidence": 0.65,
            "market_env_axis_combined_margin": 0.55,
            "market_env_prediction_source": "model_predict_proba",
            "market_env_probability_distribution_json": market_env_probability_json(),
            **dict.fromkeys(MARKET_ENV_MODEL_FEATURE_NAMES, 0.5),
        })

    monkeypatch.setattr(facts, "build_market_env_daily_facts_frame", build_frame)
    index_path = tmp_path / "trad_data/unified/raw/index/daily/000001.SH_daily.csv"
    index_path.parent.mkdir(parents=True)
    index = pd.DataFrame({
        "date": dates, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000,
    })
    index.iloc[:1].to_csv(index_path, index=False)

    def refresh(as_of_date: str) -> dict[str, object]:
        return scheduler._refresh_bound_market_env_daily_facts(
            active_model_version_id="active_v2", index_symbols=["000001.SH"],
            as_of_date=as_of_date, lookback_days=120,
        )

    assert refresh("2026-11-26")["success"] is True
    facts_path = facts.MARKET_ENV_DAILY_FACTS_DIR / "market_env_daily_facts__000001.SH__bound_v1.csv"
    previous = facts_path.read_bytes()
    stale = refresh("2026-11-27")
    assert stale["success"] is False
    assert stale["failed_model_version_ids"] == ["bound_v1"]
    assert facts_path.read_bytes() == previous

    index.to_csv(index_path, index=False)
    assert refresh("2026-11-27")["success"] is True
    assert refresh("2026-11-29")["success"] is True
    assert refresh("2026-11-26")["success"] is True
    result, diag = facts.load_bound_market_env_daily_facts_frame(
        index_symbol="000001.SH", model_version_id="bound_v1",
        required_start_date="2026-11-26", required_end_date="2026-11-27",
        validate_trade_date_coverage=True,
    )
    assert diag["status"] == "ready"
    assert len(result) == 2


def test_selector_bound_market_env_refresh_blocks_when_active_refresh_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_market_env_training as scheduler_market_env
    import zservices.market_env.daily_facts_runtime as daily_facts_runtime

    calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        daily_facts_runtime,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {
            "success": False,
            "status": "active_refresh_failed",
            "model_version_id": "active_v2",
        },
    )

    def _fake_bound_refresh(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {"status": "ready", "success": True, "active_pointer_updated": False}

    monkeypatch.setattr(
        scheduler_market_env,
        "_refresh_bound_market_env_daily_facts",
        _fake_bound_refresh,
    )
    monkeypatch.setattr(
        scheduler_market_env,
        "_refresh_market_breadth_daily_facts",
        lambda **kwargs: {
            "generated": True,
            "status": "ready",
            "source_trade_date": str(kwargs.get("as_of_date") or ""),
        },
    )
    task = DataUpdateTask(
        task_id="daily_workflow_test_bound_refresh_after_active_failure",
        task_type=DataUpdateTaskType.MARKET_ENV_TRAINING,
        metadata={
            "facts_refresh_only": True,
            "as_of_date": "2026-07-31",
            "market_env_lookback_days": 120,
            "index_universe": ["000001.SH"],
        },
    )

    ok = _Host()._execute_market_env_training_task(task, "trace-active-failure")

    assert ok is False
    assert calls == [
        {
            "active_model_version_id": "active_v2",
            "index_symbols": ["000001.SH"],
            "as_of_date": "2026-07-31",
            "lookback_days": 120,
        }
    ]
    bound_meta = _require_mapping(
        task.metadata["bound_market_env_daily_facts_refresh"]
    )
    assert bound_meta["success"] is True
    handling = _require_mapping(task.metadata["market_env_training_handling"])
    assert handling == {
        "ok": False,
        "decision": "failed",
        "reason": "active_refresh_failed",
    }
    assert task.error_message == "active_refresh_failed"
    breadth_meta = _require_mapping(task.metadata["market_breadth_daily_refresh"])
    assert breadth_meta["generated"] is True


def test_market_breadth_refresh_rejects_previous_trade_date_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_market_env_training as mod
    import zservices.market_env.market_breadth_service as market_breadth_service

    monkeypatch.setattr(
        market_breadth_service,
        "generate_market_breadth_daily_report",
        lambda **kwargs: {
            "status": "ready",
            "reason": "",
            "as_of_date": kwargs.get("as_of_date"),
            "source_trade_date": "2026-05-13",
            "artifacts": {},
        },
    )

    out = mod._refresh_market_breadth_daily_facts(as_of_date="2026-05-14")

    assert out["generated"] is False
    assert out["reason"] == "source_trade_date_mismatch"
    assert out["source_trade_date_matches_requested"] is False


def test_selector_bound_market_env_refresh_failure_blocks_daily_workflow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_market_env_training as scheduler_market_env
    import zservices.market_env.daily_facts_runtime as daily_facts_runtime

    monkeypatch.setattr(
        daily_facts_runtime,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {
            "success": True,
            "status": "ready",
            "model_version_id": "active_v2",
        },
    )
    monkeypatch.setattr(
        scheduler_market_env,
        "_refresh_bound_market_env_daily_facts",
        lambda **kwargs: {
            "status": "attention",
            "success": False,
            "failed_model_version_ids": ["bound_v1"],
        },
    )
    task = DataUpdateTask(
        task_id="daily_workflow_test_bound_refresh_failure",
        task_type=DataUpdateTaskType.MARKET_ENV_TRAINING,
        metadata={
            "facts_refresh_only": True,
            "as_of_date": "2026-07-31",
            "market_env_lookback_days": 120,
            "index_universe": ["000001.SH"],
        },
    )

    ok = _Host()._execute_market_env_training_task(task, "trace-bound-failure")

    assert ok is False
    assert task.error_message == "attention"
    handling = _require_mapping(task.metadata["market_env_training_handling"])
    assert handling["decision"] == "failed"
