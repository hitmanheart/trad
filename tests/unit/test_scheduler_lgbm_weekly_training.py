"""
文件路径：tests/unit/test_scheduler_lgbm_weekly_training.py
文件名：test_scheduler_lgbm_weekly_training.py
文件职责：
- 验证周度股性补缺与 LGBM 周训薄封装只复用既有 runtime，不额外发明新训练链路；
- 锁住"最近窗口补缺 + 最新交易日训练"这两个关键业务语义。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    result: dict[str, object] = {}
    for key, item in value.items():
        assert isinstance(key, str)
        result[key] = item
    return result


class _PathManagerStub:
    def __init__(self, root: Path) -> None:
        self._root = root

    def get_trad_data_dir(self) -> Path:
        return self._root / "trad_data"

    def get_trad_data_root(self) -> Path:
        return self._root / "trad_data"

    def get_runtime_dir(self) -> Path:
        return self._root / "runtime_data"

    def get_model_dir(self) -> Path:
        return self._root / "models"


class _Host(DataUpdateSchedulerTrainingMixin):
    pass


class _RegistryStub:
    def __init__(self, current: dict | None = None) -> None:
        self._current = dict(current or {})

    def ensure_bootstrap_defaults(self, *, env_tag: str) -> None:  # noqa: ARG002
        return None

    def get_current(self, env_tag: str) -> dict:
        return dict(self._current)


@pytest.fixture(autouse=True)
def _stub_prequential_oos_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.build_prequential_weekly_oos_evidence",
        lambda **kwargs: {
            "schema_version": "stock_selector_prequential_oos_v4_trader_horizon_topk20",
            "status": "passed",
            "evidence_id": str(kwargs.get("evidence_id") or "preq_test"),
            "fold_count": 4,
            "scope": "selector_raw_posterior_only",
            "promotion_topk": 20,
        },
    )
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.build_post_oos_deployment_split_ranges",
        lambda **kwargs: {
            "train": {"start": "2025-09-01", "end": "2026-03-06"},
            "val": {"start": "2026-03-09", "end": "2026-03-13"},
            "test": {"start": "2026-03-16", "end": "2026-03-20"},
        },
    )


def test_formal_lgbm_recipe_rejects_retired_18m_window() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _formal_lgbm_recipe_deviation,
    )

    assert (
        _formal_lgbm_recipe_deviation(
            {
                "train_window_months": 18,
                "val_window_months": 4,
                "test_window_months": 4,
                "feature_warmup_trading_days": 80,
                "sample_time_decay_half_life_days": 84,
            }
        )
        == "formal_lgbm_recipe_locked:train_window_months=18:expected=6"
    )


def test_per_trader_prequential_oos_partitions_by_label_maturity_without_cross_seat_delay(tmp_path: Path) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _build_per_trader_prequential_oos_evidence,
    )

    calls: list[dict[str, object]] = []

    def _fake_build_evidence(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs))
        scope = kwargs["trader_types"]
        lookahead = kwargs["label_lookahead_trading_days"]
        assert isinstance(scope, list)
        assert isinstance(lookahead, int)
        return {
            "schema_version": "stock_selector_prequential_oos_v4_trader_horizon_topk20",
            "status": "passed",
            "fold_count": 4,
            "promotion_topk": 20,
            "promotion_eligible_traders": list(scope),
            "label_lookahead_trading_days": lookahead,
            "folds": [{"embargo_trading_days": lookahead} for _ in range(4)],
        }

    result = _build_per_trader_prequential_oos_evidence(
        build_evidence=_fake_build_evidence,
        runtime_dir=tmp_path / "runtime_data",
        model_dir=tmp_path / "models",
        evidence_id="per_trader_maturity",
        trading_days=["2026-07-20", "2026-07-21"],
        lookahead_by_trader={"stable": 13, "trend": 11, "opportunistic": 6, "explorer": 61},
        candidate_recipe={"train_window_months": 6},
        incumbent_recipe={"train_window_months": 6, "risk_adjusted_label": False},
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        max_date_yyyymmdd="20260724",
        comparison_mode="weekly_refresh_vs_prior_week_hold_v1",
    )

    assert result["status"] == "passed"
    assert result["maturity_partitioning"] == "per_trader_v1"
    assert result["promotion_eligible_traders"] == ["explorer", "opportunistic", "stable", "trend"]
    assert result["promotion_horizon_days_by_trader"] == {
        "stable": 12,
        "trend": 10,
        "opportunistic": 5,
        "explorer": 20,
    }
    assert {(call["label_lookahead_trading_days"], tuple(call["trader_types"])) for call in calls} == {
        (6, ("opportunistic",)),
        (11, ("trend",)),
        (13, ("stable",)),
        (61, ("explorer",)),
    }
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    gate = _prequential_oos_gate(
        result,
        target_trader_types={"stable", "trend", "opportunistic", "explorer"},
    )
    assert gate["ready"] is True
    assert gate["reason"] == "passed"


def test_identical_recipe_oos_remains_blocked_and_cannot_authorize_promotion(tmp_path: Path) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _build_per_trader_prequential_oos_evidence,
    )

    def _identical_recipe(**kwargs: object) -> dict[str, object]:
        return {
            "schema_version": "stock_selector_prequential_oos_v4_trader_horizon_topk20",
            "status": "blocked",
            "reason": "prequential_oos_recipe_identical",
            "fold_count": 4,
            "promotion_topk": 20,
        }

    evidence = _build_per_trader_prequential_oos_evidence(
        build_evidence=_identical_recipe,
        runtime_dir=tmp_path / "runtime_data",
        model_dir=tmp_path / "models",
        evidence_id="same_recipe",
        trading_days=["2026-07-20"],
        lookahead_by_trader={"stable": 13},
        candidate_recipe={"train_window_months": 6},
        incumbent_recipe={"train_window_months": 6},
        trader_types=["stable"],
        max_date_yyyymmdd="20260724",
    )

    assert evidence["status"] == "blocked"
    assert evidence["promotion_eligible_traders"] == []


def test_per_trader_wrapper_cannot_launder_legacy_inner_eligibility(tmp_path: Path) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _build_per_trader_prequential_oos_evidence,
    )

    def _legacy_evidence(**kwargs: object) -> dict[str, object]:
        return {
            "schema_version": "stock_selector_prequential_oos_v2",
            "status": "passed",
            "fold_count": 4,
            "promotion_eligible_traders": list(kwargs["trader_types"]),
        }

    evidence = _build_per_trader_prequential_oos_evidence(
        build_evidence=_legacy_evidence,
        runtime_dir=tmp_path / "runtime_data",
        model_dir=tmp_path / "models",
        evidence_id="legacy_inner",
        trading_days=["2026-07-20"],
        lookahead_by_trader={"stable": 13},
        candidate_recipe={"train_window_months": 6},
        incumbent_recipe={"train_window_months": 6},
        trader_types=["stable"],
        max_date_yyyymmdd="20260724",
    )

    assert evidence["status"] == "blocked"
    assert evidence["promotion_eligible_traders"] == []
    assert evidence["blocked_reasons_by_lookahead"] == {
        "13": "prequential_oos_promotion_metric_contract_invalid"
    }


@pytest.mark.parametrize(
    "comparison_mode",
    ["weekly_refresh_vs_prior_week_hold_v1", "recipe_delta_paired_v1"],
)
def test_completed_6m_oos_receipt_can_be_reused_without_rebuilding_control(
    tmp_path: Path,
    comparison_mode: str,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _load_reusable_prequential_oos_evidence,
    )

    runtime_dir = tmp_path / "runtime_data"
    evidence_path = runtime_dir / "stock_selector_prequential_oos" / "completed" / "prequential_oos_evidence.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(
        json.dumps(
            {
                "schema_version": "stock_selector_prequential_oos_v4_trader_horizon_topk20",
                "promotion_topk": 20,
                "status": "passed",
                "scope": "selector_raw_posterior_only",
                "comparison_mode": comparison_mode,
                "maturity_partitioning": "per_trader_v1",
                "fold_count": 4,
                "candidate_recipe": {
                    "train_window_months": 6,
                    "val_window_months": 1,
                    "test_window_months": 1,
                    "sample_time_decay_half_life_days": 42,
                },
            }
        ),
        encoding="utf-8",
    )

    result = _load_reusable_prequential_oos_evidence(
        runtime_dir=runtime_dir,
        raw_path="stock_selector_prequential_oos/completed/prequential_oos_evidence.json",
    )

    assert result["reuse_mode"] == "completed_formal_prequential_oos"
    assert result["evidence_path"] == evidence_path.as_posix()


def test_incumbent_recipe_loads_ranker_params_from_each_trader_manifest(tmp_path: Path) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _load_incumbent_training_recipe,
    )

    runtime_dir = tmp_path / "runtime_data"
    manifest_dir = runtime_dir / "stock_selection_lgbm_ranker"
    manifest_dir.mkdir(parents=True)
    base_snapshot = {
        "train_window_months": 6,
        "val_window_months": 1,
        "test_window_months": 1,
        "sample_time_decay_half_life_days": 42,
    }
    manifest_paths: dict[str, str] = {}
    for trader_type, min_child_samples in (("stable", 20), ("trend", 100)):
        manifest_path = manifest_dir / f"{trader_type}.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "training_parameter_snapshot": {
                        **base_snapshot,
                        "resolved_lgbm_ranker_params": {
                            "num_leaves": 63,
                            "min_child_samples": min_child_samples,
                        },
                    }
                }
            ),
            encoding="utf-8",
        )
        manifest_paths[trader_type] = f"runtime_data/stock_selection_lgbm_ranker/{trader_type}.json"

    recipe = _load_incumbent_training_recipe(
        runtime_dir=runtime_dir,
        registry_current={
            "metadata": {
                "manifest_path": manifest_paths["stable"],
                "manifest_path_by_trader": manifest_paths,
            }
        },
    )

    by_trader = recipe["lgbm_ranker_overrides_by_trader"]
    assert isinstance(by_trader, dict)
    assert by_trader["stable"] == {"num_leaves": 63, "min_child_samples": 20}
    assert by_trader["trend"] == {"num_leaves": 63, "min_child_samples": 100}


def test_legacy_top20pct_oos_receipt_cannot_be_reused(tmp_path) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _load_reusable_prequential_oos_evidence,
    )

    runtime_dir = tmp_path / "runtime_data"
    evidence_path = runtime_dir / "stock_selector_prequential_oos" / "legacy" / "prequential_oos_evidence.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(
        json.dumps(
            {
                "schema_version": "stock_selector_prequential_oos_v2",
                "status": "passed",
                "scope": "selector_raw_posterior_only",
                "comparison_mode": "weekly_refresh_vs_prior_week_hold_v1",
                "fold_count": 4,
                "candidate_recipe": {
                    "train_window_months": 6,
                    "val_window_months": 1,
                    "test_window_months": 1,
                    "sample_time_decay_half_life_days": 42,
                },
            }
        ),
        encoding="utf-8",
    )

    result = _load_reusable_prequential_oos_evidence(
        runtime_dir=runtime_dir,
        raw_path="stock_selector_prequential_oos/legacy/prequential_oos_evidence.json",
    )

    assert result == {}


def test_execute_stock_behavior_weekly_prepare_uses_recent_snapshot_window(tmp_path, monkeypatch) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260319", "20260320", "20260323", "20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training.get_path_manager",
        lambda: _PathManagerStub(tmp_path),
    )

    captured: dict[str, object] = {}

    def _fake_ready(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "status": "ready",
            "expected_days": 5,
            "ready_days": 5,
            "missing_days": 0,
            "refreshed_days": 2,
        }

    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_range_ready",
        _fake_ready,
    )

    task = DataUpdateTask(
        task_id="task-1",
        task_type=DataUpdateTaskType.STOCK_BEHAVIOR_WEEKLY_PREPARE,
        priority=TaskPriority.NORMAL,
        metadata={"lookback_trading_days": 5},
    )

    assert _Host()._execute_stock_behavior_weekly_prepare(task, "trace-1") is True
    assert captured["start_date"] == "20260319"
    assert captured["end_date"] == "20260325"
    prep = _require_json_dict(task.metadata["stock_behavior_weekly_prepare"])
    assert prep["latest_trade_date"] == "20260325"
    assert prep["selected_trade_days"] == 5
    assert prep["refreshed_days"] == 2


def test_execute_lgbm_weekly_training_uses_latest_trade_date_as_as_of(tmp_path, monkeypatch) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training.get_path_manager",
        lambda: _PathManagerStub(tmp_path),
    )
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._new_lgbm_job_id",
        lambda: "job123",
    )

    captured: dict[str, object] = {}

    def _fake_train(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "version_id": "lgbm_ranker__2026-03-25__job123",
            "design_version": "stock_selection_lgbm_fix_lgbm_2_v1",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": "supervised_shadow::lgbm_ranker__2026-03-25__job123",
            "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
            "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
            "style_fit_shadow_trained_at": "2026-03-25T10:30:00+08:00",
            "style_fit_shadow_status": "supervised_shadow_pending_refresh",
            "models": [
                {"trader_type": "stable", "success": True},
                {"trader_type": "trend", "success": True},
                {"trader_type": "opportunistic", "success": True},
                {"trader_type": "explorer", "success": True},
            ],
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )
    auto_promotion_captured: dict[str, object] = {}

    def _fake_auto_promote(**kwargs):  # noqa: ANN003
        checkpoint = _require_json_dict(task.metadata["lgbm_weekly_training"])
        assert checkpoint["manifest_path"] == "runtime_data/stock_selection_lgbm_ranker/demo.json"
        assert isinstance(checkpoint.get("prequential_oos_evidence"), dict)
        auto_promotion_captured.update(kwargs)
        return {
            "status": "success",
            "decision": {
                "auto_adopted": True,
                "version_id_after": "lgbm_ranker__2026-03-25__job123",
            },
        }

    monkeypatch.setattr(
        "zservices.trading.stock_selector_auto_promotion_service.auto_promote_stock_selector_manifest",
        _fake_auto_promote,
    )

    task = DataUpdateTask(
        task_id="task-2",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={"as_of_date": "2026-03-26"},
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-2") is True
    assert captured["as_of_date"] == "2026-03-25"
    assert captured["train_window_months"] == 6
    assert captured["val_window_months"] == 1
    assert captured["test_window_months"] == 1
    assert captured["sample_time_decay_half_life_days"] == 42
    assert captured["deployment_refit_all_mature_splits"] is True
    expected_split = {
        "train": {"start": "2025-09-01", "end": "2026-03-06"},
        "val": {"start": "2026-03-09", "end": "2026-03-13"},
        "test": {"start": "2026-03-16", "end": "2026-03-20"},
    }
    assert captured["exact_split_date_ranges_by_trader"] == {
        "stable": expected_split,
        "trend": expected_split,
        "opportunistic": expected_split,
        "explorer": expected_split,
    }
    meta = _require_json_dict(task.metadata["lgbm_weekly_training"])
    style_fit_shadow_maintenance = _require_json_dict(meta.get("style_fit_shadow_maintenance"))
    auto_promotion = _require_json_dict(meta.get("auto_promotion"))
    auto_promotion_decision = _require_json_dict(auto_promotion.get("decision"))
    assert meta["as_of_date"] == "2026-03-25"
    assert meta["requested_as_of_date"] == "2026-03-26"
    assert meta["success_trader_count"] == 4
    assert meta["trader_count"] == 4
    assert meta["version_id"] == "lgbm_ranker__2026-03-25__job123"
    assert meta["style_fit_source_mode"] == "supervised"
    assert meta["style_fit_shadow_version_id"] == "supervised_shadow::lgbm_ranker__2026-03-25__job123"
    assert meta["style_fit_shadow_status"] == "supervised_shadow_pending_refresh"
    assert style_fit_shadow_maintenance.get("status") == "supervised_shadow_manifest_update_failed"
    assert auto_promotion_decision.get("auto_adopted") is True
    assert auto_promotion_captured["manifest_path"] == "runtime_data/stock_selection_lgbm_ranker/demo.json"


def test_execute_lgbm_weekly_training_partial_scope_skips_auto_promotion(tmp_path, monkeypatch) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training.get_path_manager",
        lambda: _PathManagerStub(tmp_path),
    )
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    monkeypatch.setattr("zservices.training.lgbm_training_runtime._new_lgbm_job_id", lambda: "job123")

    def _fake_train(**kwargs):  # noqa: ANN003
        return {
            "success": True,
            "design_version": "stock_selection_lgbm_fix_lgbm_2_v1",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "models": [{"trader_type": "stable", "success": True}],
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )

    task = DataUpdateTask(
        task_id="task-3",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={"trader_types": ["stable"]},
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-3") is True
    weekly_training = _require_json_dict(task.metadata.get("lgbm_weekly_training"))
    auto_meta = _require_json_dict(weekly_training.get("auto_promotion"))
    assert auto_meta.get("status") == "skipped"
    assert auto_meta.get("reason") == "partial_trader_scope"


def test_execute_lgbm_weekly_training_partial_oos_trains_and_promotes_only_eligible_traders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")
    module_path = (
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_lgbm_weekly_training"
    )
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.build_prequential_weekly_oos_evidence",
        lambda **kwargs: {
            "schema_version": "stock_selector_prequential_oos_v4_trader_horizon_topk20",
            "status": "partial_passed",
            "evidence_id": "preq_partial",
            "fold_count": 4,
            "promotion_topk": 20,
            "promotion_eligible_traders": ["stable", "explorer"],
        },
    )
    captured_train: dict[str, object] = {}

    def _fake_train(**kwargs: object) -> dict[str, object]:
        captured_train.update(kwargs)
        return {
            "success": True,
            "version_id": "lgbm_ranker__2026-03-25__partial",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/partial.json",
            "models": [
                {"trader_type": "stable", "success": True},
                {"trader_type": "explorer", "success": True},
            ],
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )
    captured_promotion: dict[str, object] = {}
    monkeypatch.setattr(
        "zservices.trading.stock_selector_auto_promotion_service.auto_promote_stock_selector_manifest",
        lambda **kwargs: captured_promotion.update(kwargs) or {"status": "success", "decision": {"auto_adopted": True}},
    )

    task = DataUpdateTask(
        task_id="task-partial-oos",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-partial-oos") is True
    assert captured_train["trader_types"] == ["explorer", "stable"]
    assert captured_promotion["target_trader_types"] == ["explorer", "stable"]


def test_reused_recipe_delta_receipt_drives_the_same_deployment_recipe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text(
            "symbol,trade_date\n000001.SZ,20260325\n",
            encoding="utf-8",
        )
    runtime_dir = tmp_path / "runtime_data"
    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "incumbent.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "training_parameter_snapshot": {
                    "train_window_months": 6,
                    "val_window_months": 1,
                    "test_window_months": 1,
                    "sample_time_decay_half_life_days": 42,
                }
            }
        ),
        encoding="utf-8",
    )
    evidence_path = runtime_dir / "stock_selector_prequential_oos" / "formal_delta" / "prequential_oos_evidence.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(
        json.dumps(
            {
                "schema_version": "stock_selector_prequential_oos_v4_trader_horizon_topk20",
                "promotion_topk": 20,
                "status": "partial_passed",
                "scope": "selector_raw_posterior_only",
                "comparison_mode": "recipe_delta_paired_v1",
                "maturity_partitioning": "per_trader_v1",
                "fold_count": 4,
                "promotion_eligible_traders": ["opportunistic"],
                "candidate_recipe": {
                    "train_window_months": 6,
                    "val_window_months": 1,
                    "test_window_months": 1,
                    "sample_time_decay_half_life_days": 42,
                    "lgbm_ranker_overrides_by_trader": {
                        "opportunistic": {"min_child_samples": 100}
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    module_path = (
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_lgbm_weekly_training"
    )
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(
            {
                "metadata": {
                    "manifest_path": manifest_path.as_posix(),
                    "manifest_path_by_trader": {
                        trader: manifest_path.as_posix()
                        for trader in ("stable", "trend", "opportunistic", "explorer")
                    },
                }
            }
        ),
    )
    captured_train: dict[str, object] = {}

    def _fake_train(**kwargs: object) -> dict[str, object]:
        captured_train.update(kwargs)
        return {
            "success": True,
            "version_id": "lgbm_ranker__2026-03-25__delta",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/delta.json",
            "models": [
                {
                    "trader_type": "opportunistic",
                    "success": True,
                    "model_path": "/models/opportunistic.pkl",
                }
            ],
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )
    monkeypatch.setattr(
        "zservices.trading.stock_selector_auto_promotion_service.auto_promote_stock_selector_manifest",
        lambda **kwargs: {"status": "success", "decision": {"auto_adopted": True}},
    )
    task = DataUpdateTask(
        task_id="task-recipe-delta",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={
            "job_id": "job-recipe-delta",
            "prequential_oos_evidence_path": (
                "stock_selector_prequential_oos/formal_delta/prequential_oos_evidence.json"
            ),
        },
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-recipe-delta") is True
    assert captured_train["trader_types"] == ["opportunistic"]
    assert captured_train["lgbm_ranker_overrides_by_trader"] == {
        "opportunistic": {"min_child_samples": 100}
    }


def test_explicit_invalid_oos_receipt_fails_closed_before_training(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    evidence_path = (
        tmp_path
        / "runtime_data"
        / "stock_selector_prequential_oos"
        / "invalid_delta"
        / "prequential_oos_evidence.json"
    )
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(
        json.dumps(
            {
                "schema_version": "stock_selector_prequential_oos_v4_trader_horizon_topk20",
                "promotion_topk": 20,
                "status": "passed",
                "scope": "selector_raw_posterior_only",
                "comparison_mode": "recipe_delta_paired_v1",
                "fold_count": 4,
                "promotion_eligible_traders": ["trend"],
                "candidate_recipe": {
                    "train_window_months": 6,
                    "val_window_months": 1,
                    "test_window_months": 1,
                    "sample_time_decay_half_life_days": 42,
                },
            }
        ),
        encoding="utf-8",
    )
    module_path = (
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_lgbm_weekly_training"
    )
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        lambda **kwargs: pytest.fail("deployment training must not run for invalid explicit OOS evidence"),
    )
    monkeypatch.setattr(
        "zservices.trading.stock_selector_auto_promotion_service.auto_promote_stock_selector_manifest",
        lambda **kwargs: pytest.fail("auto-promotion must not run for invalid explicit OOS evidence"),
    )
    task = DataUpdateTask(
        task_id="task-invalid-explicit-oos",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        max_retries=3,
        metadata={
            "prequential_oos_evidence_path": (
                "stock_selector_prequential_oos/invalid_delta/prequential_oos_evidence.json"
            )
        },
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-invalid-explicit-oos") is False
    assert task.error_message == "explicit_prequential_oos_evidence_invalid"
    assert task.max_retries == 0
    training_meta = _require_json_dict(task.metadata["lgbm_weekly_training"])
    assert training_meta == {
        "success": False,
        "status": "blocked_before_oos",
        "reason": "explicit_prequential_oos_evidence_invalid",
        "prequential_oos_evidence_path": (
            "stock_selector_prequential_oos/invalid_delta/prequential_oos_evidence.json"
        ),
    }


def test_execute_lgbm_weekly_training_promotes_only_final_successful_traders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")
    module_path = (
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_lgbm_weekly_training"
    )
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )

    def _fake_train(**kwargs: object) -> dict[str, object]:
        return {
            "success": True,
            "version_id": "lgbm_ranker__2026-03-25__partial-final",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/partial-final.json",
            "models": [
                {"trader_type": "stable", "success": False, "error": "insufficient_groups_for_split"},
                {"trader_type": "trend", "success": False, "error": "insufficient_groups_for_split"},
                {"trader_type": "opportunistic", "success": True, "model_path": "/models/opportunistic.pkl"},
                {"trader_type": "explorer", "success": True, "model_path": "/models/explorer.pkl"},
            ],
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )
    captured_promotion: dict[str, object] = {}
    monkeypatch.setattr(
        "zservices.trading.stock_selector_auto_promotion_service.auto_promote_stock_selector_manifest",
        lambda **kwargs: captured_promotion.update(kwargs) or {"status": "success", "decision": {"auto_adopted": True}},
    )

    task = DataUpdateTask(
        task_id="task-partial-final",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-partial-final") is True
    assert captured_promotion["target_trader_types"] == ["explorer", "opportunistic"]
    train_meta = _require_json_dict(task.metadata["lgbm_weekly_training"])
    assert train_meta["successful_deployment_traders"] == ["explorer", "opportunistic"]
    assert train_meta["failed_deployment_traders"] == ["stable", "trend"]


def test_execute_lgbm_weekly_training_retry_reuses_completed_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")
    manifest_path = tmp_path / "runtime_data" / "stock_selection_lgbm_ranker" / "retry.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "job_id": "weekly_lgbm__task-retry__completed",
                "version_id": "lgbm_ranker__2026-03-25__retry",
                "training_parameter_snapshot": {"feature_warmup_trading_days": 80},
                "models": [
                    {"trader_type": "stable", "success": True, "model_path": "/models/stable.pkl"},
                    {"trader_type": "trend", "success": True, "model_path": "/models/trend.pkl"},
                    {"trader_type": "opportunistic", "success": True, "model_path": "/models/opportunistic.pkl"},
                    {"trader_type": "explorer", "success": True, "model_path": "/models/explorer.pkl"},
                ],
            }
        ),
        encoding="utf-8",
    )
    module_path = (
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_lgbm_weekly_training"
    )
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.build_prequential_weekly_oos_evidence",
        lambda **kwargs: pytest.fail("retry must not rerun prequential OOS"),
    )
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        lambda **kwargs: pytest.fail("retry must not rerun deployment training"),
    )
    captured_promotion: dict[str, object] = {}
    monkeypatch.setattr(
        "zservices.trading.stock_selector_auto_promotion_service.auto_promote_stock_selector_manifest",
        lambda **kwargs: captured_promotion.update(kwargs) or {"status": "success", "decision": {"auto_adopted": True}},
    )
    task = DataUpdateTask(
        task_id="task-retry",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={
            "lgbm_weekly_training": {
                "job_id": "weekly_lgbm__task-retry__completed",
                "manifest_path": str(manifest_path),
                "prequential_oos_evidence": {
                    "status": "passed",
                    "fold_count": 4,
                    "maturity_partitioning": "per_trader_v1",
                    "schema_version": "stock_selector_prequential_oos_v4_trader_horizon_topk20",
                    "promotion_topk": 20,
                },
            }
        },
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-retry") is True
    assert captured_promotion["target_trader_types"] == ["explorer", "opportunistic", "stable", "trend"]
    train_meta = _require_json_dict(task.metadata["lgbm_weekly_training"])
    assert train_meta["retry_reused_completed_training"] is True


def test_completed_manifest_reuse_rejects_missing_market_env_binding() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _manifest_has_required_market_env_bindings,
    )

    model = {
        "trader_type": "trend",
        "success": True,
        "effective_feature_cols": ["return_5d", "market_env_probability_top1"],
        "market_env_model_version_id": "",
    }
    assert _manifest_has_required_market_env_bindings({"models": [model]}) is False
    model["market_env_model_version_id"] = "market-env-v1"
    assert _manifest_has_required_market_env_bindings({"models": [model]}) is True


def test_execute_lgbm_weekly_training_completes_without_promotion_when_prequential_oos_fails(
    tmp_path, monkeypatch
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text(
            "symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8"
        )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training.get_path_manager",
        lambda: _PathManagerStub(tmp_path),
    )
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.build_prequential_weekly_oos_evidence",
        lambda **kwargs: {
            "status": "failed",
            "reason": "insufficient_groups_for_split",
        },
    )
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        lambda **kwargs: pytest.fail("deployment training must not run after OOS failure"),
    )

    task = DataUpdateTask(
        task_id="task-oos-failed",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        max_retries=3,
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-oos-failed") is True
    assert task.error_message == ""
    assert task.max_retries == 0
    train_meta = _require_json_dict(task.metadata["lgbm_weekly_training"])
    assert train_meta["success"] is True
    assert train_meta["status"] == "completed_no_promotion"
    assert train_meta["deployment_training_skipped"] is True
    assert task.metadata["retry_policy"] == {
        "status": "disabled",
        "reason": "prequential_oos_evidence_not_passed",
    }


def test_execute_lgbm_weekly_training_runs_supervised_style_fit_shadow_hook(tmp_path, monkeypatch) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")

    manifest_path = tmp_path / "runtime_data" / "stock_selection_lgbm_ranker" / "demo.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "style_fit_source_mode": "supervised",
                "style_fit_shadow_version_id": "supervised_shadow::lgbm_ranker__2026-03-25__job123",
                "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
                "style_fit_shadow_trained_at": "2026-03-25T10:30:00+08:00",
                "style_fit_shadow_status": "supervised_shadow_pending_refresh",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training.get_path_manager",
        lambda: _PathManagerStub(tmp_path),
    )
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(
            {
                "metadata": {
                    "style_fit_source_mode": "supervised",
                    "style_fit_shadow_version_id": "supervised_shadow::selector_prev",
                    "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                    "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/prev.json",
                    "style_fit_shadow_trained_at": "2026-03-24T11:00:00+08:00",
                }
            }
        ),
    )
    monkeypatch.setattr("zservices.training.lgbm_training_runtime._new_lgbm_job_id", lambda: "job123")

    def _fake_train(**kwargs):  # noqa: ANN003
        return {
            "success": True,
            "version_id": "lgbm_ranker__2026-03-25__job123",
            "design_version": "stock_selection_lgbm_fix_lgbm_2_v1",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
            "manifest_path": str(manifest_path),
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": "supervised_shadow::lgbm_ranker__2026-03-25__job123",
            "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
            "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
            "style_fit_shadow_trained_at": "2026-03-25T10:30:00+08:00",
            "style_fit_shadow_status": "supervised_shadow_pending_refresh",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "models": [
                {"trader_type": "stable", "success": True},
                {"trader_type": "trend", "success": True},
                {"trader_type": "opportunistic", "success": True},
                {"trader_type": "explorer", "success": True},
            ],
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )
    shadow_train_captured: dict[str, object] = {}

    def _fake_shadow_train(**kwargs):  # noqa: ANN003
        shadow_train_captured.update(kwargs)
        return {
            "success": True,
            "status": "supervised_shadow_trained",
            "resolved_shadow_metadata": {
                "style_fit_source_mode": "supervised",
                "style_fit_shadow_version_id": "supervised_shadow::lgbm_ranker__2026-03-25__job123",
                "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/2026-03-25_style_fit_shadow_manifest__job123.json",
                "style_fit_shadow_trained_at": "2026-03-25T11:00:00+08:00",
                "style_fit_shadow_status": "supervised_shadow_trained",
            },
            "maintenance": {"status": "supervised_shadow_trained"},
        }

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service.train_style_fit_shadow_supervised",
        _fake_shadow_train,
    )

    captured_auto_promote: dict[str, object] = {}

    def _fake_auto_promote(**kwargs):  # noqa: ANN003
        captured_auto_promote.update(kwargs)
        return {"status": "success", "decision": {"auto_adopted": True}}

    monkeypatch.setattr(
        "zservices.trading.stock_selector_auto_promotion_service.auto_promote_stock_selector_manifest",
        _fake_auto_promote,
    )

    task = DataUpdateTask(
        task_id="task-4",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-4") is True
    meta = _require_json_dict(task.metadata["lgbm_weekly_training"])
    style_fit_shadow_maintenance = _require_json_dict(meta.get("style_fit_shadow_maintenance"))
    assert meta["style_fit_source_mode"] == "supervised"
    assert meta["style_fit_shadow_status"] == "supervised_shadow_trained"
    assert style_fit_shadow_maintenance.get("status") == "supervised_shadow_trained"
    assert shadow_train_captured["selector_version_id"] == "lgbm_ranker__2026-03-25__job123"
    prev_meta = shadow_train_captured["previous_registry_metadata"]
    assert isinstance(prev_meta, dict)
    assert prev_meta["style_fit_shadow_version_id"] == "supervised_shadow::selector_prev"
    captured_manifest = captured_auto_promote["manifest"]
    assert isinstance(captured_manifest, Mapping)
    assert captured_manifest["style_fit_source_mode"] == "supervised"
    saved_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert saved_manifest["style_fit_source_mode"] == "supervised"
    assert saved_manifest["style_fit_shadow_status"] == "supervised_shadow_trained"


def test_execute_lgbm_weekly_training_passes_mixed_current_registry_context_to_shadow_retrain(tmp_path, monkeypatch) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")

    manifest_path = tmp_path / "runtime_data" / "stock_selection_lgbm_ranker" / "demo_mixed.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps({"style_fit_source_mode": "supervised"}, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training.get_path_manager",
        lambda: _PathManagerStub(tmp_path),
    )
    monkeypatch.setattr("zservices.training.lgbm_training_runtime._new_lgbm_job_id", lambda: "job123")
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(
            {
                "metadata": {
                    "label_version_by_trader": {
                        "stable": "label_v7_industry_neutral_stable_compounding_quality_floor_v1_h12",
                        "trend": "label_v7_trend_retention_v2_h10",
                        "opportunistic": "label_v7_industry_neutral_asymmetric_offense_v2_h5",
                        "explorer": "label_v7_industry_neutral_explorer_repair_horizon_confirmation_v1_h5",
                    },
                    "feature_scope_by_trader": {
                        "stable": "shared_scope_all_traders",
                        "trend": "shared_scope_all_traders",
                        "opportunistic": "opportunistic_v11_1_structure_plus_energy_v1",
                        "explorer": "explorer_v11_1_structure_plus_energy_v1",
                    },
                    "selector_model_matrix_by_trader": {
                        "stable": {"model_path": "stable.pkl"},
                        "trend": {"model_path": "trend.pkl"},
                        "opportunistic": {"model_path": "opportunistic.pkl"},
                        "explorer": {"model_path": "explorer.pkl"},
                    },
                    "targeted_adopt_trader_types": ["stable"],
                }
            }
        ),
    )

    def _fake_train(**kwargs):  # noqa: ANN003
        return {
            "success": True,
            "version_id": "lgbm_ranker__2026-03-25__job123",
            "manifest_path": str(manifest_path),
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": "supervised_shadow::lgbm_ranker__2026-03-25__job123",
            "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
            "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
            "style_fit_shadow_trained_at": "2026-03-25T10:30:00+08:00",
            "style_fit_shadow_status": "supervised_shadow_pending_refresh",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "models": [
                {"trader_type": "stable", "success": True},
                {"trader_type": "trend", "success": True},
                {"trader_type": "opportunistic", "success": True},
                {"trader_type": "explorer", "success": True},
            ],
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )

    shadow_train_captured: dict[str, object] = {}

    def _fake_shadow_train(**kwargs):  # noqa: ANN003
        shadow_train_captured.update(kwargs)
        return {
            "success": True,
            "status": "supervised_shadow_trained",
            "resolved_shadow_metadata": {
                "style_fit_source_mode": "supervised",
                "style_fit_shadow_version_id": "supervised_shadow::lgbm_ranker__2026-03-25__job123",
                "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/2026-03-25_style_fit_shadow_manifest__job123.json",
                "style_fit_shadow_trained_at": "2026-03-25T11:00:00+08:00",
                "style_fit_shadow_status": "supervised_shadow_trained",
            },
            "maintenance": {
                "status": "supervised_shadow_trained",
                "training_context_source": "previous_registry_metadata_mixed_current",
            },
        }

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service.train_style_fit_shadow_supervised",
        _fake_shadow_train,
    )
    monkeypatch.setattr(
        "zservices.trading.stock_selector_auto_promotion_service.auto_promote_stock_selector_manifest",
        lambda **kwargs: {"status": "success", "decision": {"auto_adopted": True}},
    )

    task = DataUpdateTask(
        task_id="task-4b",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-4b") is True
    prev_meta = shadow_train_captured["previous_registry_metadata"]
    assert isinstance(prev_meta, dict)
    assert sorted((prev_meta.get("selector_model_matrix_by_trader") or {}).keys()) == [
        "explorer",
        "opportunistic",
        "stable",
        "trend",
    ]
    weekly_training = _require_json_dict(task.metadata["lgbm_weekly_training"])
    style_fit_shadow_maintenance = _require_json_dict(weekly_training.get("style_fit_shadow_maintenance"))
    assert style_fit_shadow_maintenance.get("training_context_source") == "previous_registry_metadata_mixed_current"


def test_execute_lgbm_weekly_training_keeps_previous_shadow_metadata_when_retrain_fails(tmp_path, monkeypatch) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")

    manifest_path = tmp_path / "runtime_data" / "stock_selection_lgbm_ranker" / "demo_stale.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps({"style_fit_source_mode": "supervised"}, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training.get_path_manager",
        lambda: _PathManagerStub(tmp_path),
    )
    monkeypatch.setattr("zservices.training.lgbm_training_runtime._new_lgbm_job_id", lambda: "job123")

    def _fake_train(**kwargs):  # noqa: ANN003
        return {
            "success": True,
            "version_id": "lgbm_ranker__2026-03-25__job123",
            "manifest_path": str(manifest_path),
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": "supervised_shadow::lgbm_ranker__2026-03-25__job123",
            "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
            "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
            "style_fit_shadow_trained_at": "2026-03-25T10:30:00+08:00",
            "style_fit_shadow_status": "supervised_shadow_pending_refresh",
            "models": [
                {"trader_type": "stable", "success": True},
                {"trader_type": "trend", "success": True},
                {"trader_type": "opportunistic", "success": True},
                {"trader_type": "explorer", "success": True},
            ],
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )

    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service.train_style_fit_shadow_supervised",
        lambda **kwargs: {
            "success": False,
            "status": "stale_previous_version_kept",
            "resolved_shadow_metadata": {
                "style_fit_source_mode": "supervised",
                "style_fit_shadow_version_id": "supervised_shadow::selector_prev",
                "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/prev.json",
                "style_fit_shadow_trained_at": "2026-03-24T11:00:00+08:00",
                "style_fit_shadow_status": "stale_previous_version_kept",
            },
            "maintenance": {"status": "stale_previous_version_kept"},
        },
    )

    captured_auto_promote: dict[str, object] = {}

    def _fake_auto_promote(**kwargs):  # noqa: ANN003
        captured_auto_promote.update(kwargs)
        return {"status": "success", "decision": {"auto_adopted": True}}

    monkeypatch.setattr(
        "zservices.trading.stock_selector_auto_promotion_service.auto_promote_stock_selector_manifest",
        _fake_auto_promote,
    )

    task = DataUpdateTask(
        task_id="task-5",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-5") is True
    meta = _require_json_dict(task.metadata["lgbm_weekly_training"])
    style_fit_shadow_maintenance = _require_json_dict(meta.get("style_fit_shadow_maintenance"))
    assert meta["style_fit_source_mode"] == "supervised"
    assert meta["style_fit_shadow_status"] == "stale_previous_version_kept"
    assert style_fit_shadow_maintenance.get("status") == "stale_previous_version_kept"
    captured_manifest = captured_auto_promote["manifest"]
    assert isinstance(captured_manifest, Mapping)
    assert captured_manifest["style_fit_shadow_version_id"] == "supervised_shadow::selector_prev"


def test_execute_stock_behavior_weekly_prepare_uses_default_lookback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for day in range(1, 16):
        ymd = f"202603{day:02d}"
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260315\n", encoding="utf-8")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training.get_path_manager",
        lambda: _PathManagerStub(tmp_path),
    )
    captured: dict[str, object] = {}

    def _fake_ready(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {"success": True, "status": "ready", "missing_days": 0}

    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_range_ready",
        _fake_ready,
    )
    task = DataUpdateTask(
        task_id="task-default-prepare",
        task_type=DataUpdateTaskType.STOCK_BEHAVIOR_WEEKLY_PREPARE,
        priority=TaskPriority.NORMAL,
    )

    assert _Host()._execute_stock_behavior_weekly_prepare(task, "trace-default-prepare") is True
    assert captured["start_date"] == "20260302"
    assert captured["end_date"] == "20260315"
    metadata = _require_json_dict(task.metadata["stock_behavior_weekly_prepare"])
    assert metadata["lookback_trading_days"] == 14


def test_execute_lgbm_weekly_training_returns_false_when_auto_promotion_rejects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module_path = (
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules."
        "scheduler_training_mixin_lgbm_weekly_training"
    )
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    captured: dict[str, object] = {}

    def _fake_resolve(*, lookback_trading_days: int) -> tuple[str, str, list[str]]:
        captured["lookback_trading_days"] = lookback_trading_days
        return "20260325", "20260325", ["20260325"]

    monkeypatch.setattr(f"{module_path}._resolve_latest_snapshot_window", _fake_resolve)
    monkeypatch.setattr("zservices.training.lgbm_training_runtime._new_lgbm_job_id", lambda: "job-default")
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )

    def _fake_train(**kwargs: object) -> dict[str, object]:
        return {
            "success": True,
            "version_id": "lgbm_ranker__2026-03-25__job-default",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "models": [
                {"trader_type": "stable", "success": True},
                {"trader_type": "trend", "success": True},
                {"trader_type": "opportunistic", "success": True},
                {"trader_type": "explorer", "success": True},
            ],
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )
    monkeypatch.setattr(
        "zservices.training.style_fit_shadow_training_service.train_style_fit_shadow_supervised",
        lambda **kwargs: {"maintenance": {"status": "skipped"}},
    )
    monkeypatch.setattr(
        "zservices.trading.stock_selector_auto_promotion_service.auto_promote_stock_selector_manifest",
        lambda **kwargs: {
            "status": "rejected",
            "decision": {"auto_adopted": False, "reason": "evidence_insufficient"},
        },
    )
    task = DataUpdateTask(
        task_id="task-promotion-rejected",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-promotion-rejected") is False
    assert captured["lookback_trading_days"] == 1
    assert task.error_message == "evidence_insufficient"


def test_execute_lgbm_weekly_training_keeps_invalid_lookback_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training.get_path_manager",
        lambda: _PathManagerStub(tmp_path),
    )
    task = DataUpdateTask(
        task_id="task-invalid-lookback",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={"lookback_trading_days": "not-a-number"},
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-invalid-lookback") is False
    assert task.error_message is not None
    assert "invalid literal" in task.error_message
