"""
文件路径：tests/unit/test_scheduler_lgbm_weekly_training.py
文件名：test_scheduler_lgbm_weekly_training.py
文件职责：
- 验证周度股性补缺与 LGBM 周训薄封装只复用既有 runtime，不额外发明新训练链路；
- 锁住"最近窗口补缺 + 最新交易日训练"这两个关键业务语义。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

import pandas as pd
import pytest

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
    STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
)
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


_FORMAL_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_LABEL_LOOKAHEAD_BY_TRADER = {
    "stable": 13,
    "trend": 11,
    "opportunistic": 6,
    "explorer": 61,
}
_PROMOTION_HORIZON_BY_TRADER = {
    "stable": 12,
    "trend": 10,
    "opportunistic": 5,
    "explorer": 20,
}

_TEST_MARKET_ENV_INPUT_IDENTITY = {
    "identity_schema": "selector_prequential_market_env_input_v2_source_scope",
    "model_source_scope": "formal_registry",
    "market_env_model_version_id": "market_env_frozen_v1",
    "model_fit_end_date": "2024-01-01",
    "pit_training_cutoff_date": "2024-01-01",
    "index_symbol": "000001.SH",
    "required_range_start_date": "2024-01-01",
    "required_range_end_date": "2026-12-31",
    "facts_range_start_date": "2024-01-01",
    "facts_range_end_date": "2026-12-31",
    "facts_lookback_days": 120,
    "required_trading_date_count": 1000,
    "covered_required_trading_date_count": 1000,
    "content_sha256": "0" * 64,
}

_TEST_SPLIT_RANGES = {
    "train": {"start": "2024-01-01", "end": "2024-06-30"},
    "val": {"start": "2024-07-01", "end": "2024-07-31"},
    "test": {"start": "2024-08-01", "end": "2024-08-31"},
}


def _build_test_market_env_input_identity(
    *, model_version_id: str = "market_env_frozen_v1"
) -> dict[str, object]:
    dates = pd.date_range("2024-01-01", "2026-12-31", freq="D", name="trade_date")
    frame = pd.DataFrame(
        {"market_env_model_version_id": [model_version_id] * len(dates)},
        index=dates,
    )
    content_sha256 = hashlib.sha256(
        frame.to_csv(
            index=True,
            date_format="%Y-%m-%d",
            float_format="%.17g",
            lineterminator="\n",
        ).encode("utf-8")
    ).hexdigest()
    return {
        **_TEST_MARKET_ENV_INPUT_IDENTITY,
        "market_env_model_version_id": model_version_id,
        "required_trading_date_count": len(dates),
        "covered_required_trading_date_count": len(dates),
        "content_sha256": content_sha256,
    }


@pytest.fixture(autouse=True)
def _bind_prequential_market_env_facts_for_scheduler_unit_tests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training.lgbm_training_runtime import PrequentialMarketEnvInputBinding

    dates = pd.date_range("2024-01-01", "2026-12-31", freq="D", name="trade_date")
    frame = pd.DataFrame(
        {"market_env_model_version_id": ["market_env_frozen_v1"] * len(dates)},
        index=dates,
    )
    digest = hashlib.sha256(
        frame.to_csv(
            index=True,
            date_format="%Y-%m-%d",
            float_format="%.17g",
            lineterminator="\n",
        ).encode("utf-8")
    ).hexdigest()
    identity = _build_test_market_env_input_identity()
    assert identity["content_sha256"] == digest
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.prepare_prequential_oos_market_env_input_binding",
        lambda **kwargs: (
            PrequentialMarketEnvInputBinding(frame=frame.copy(deep=True), identity=dict(identity)),
            {"status": "ready", **identity},
        ),
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {"status": "ready", "model_version_id": "market_env_frozen_v1"},
    )


def _valid_scoped_prequential_oos_evidence(
    *,
    trader_types: list[str],
    label_lookahead_trading_days: int,
    comparison_mode: str,
    candidate_recipe: Mapping[str, object],
    incumbent_recipe: Mapping[str, object],
    eligible_traders: list[str] | None = None,
    market_env_model_version_id: str = "market_env_frozen_v1",
) -> dict[str, object]:
    eligible = list(trader_types if eligible_traders is None else eligible_traders)
    status = "passed" if set(eligible) == set(trader_types) else ("partial_passed" if eligible else "blocked")
    return {
        "schema_version": STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
        "scope": "selector_raw_posterior_only",
        "comparison_mode": comparison_mode,
        "sample_weight_anchor_policy": STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
        "status": status,
        "fold_count": 4,
        "promotion_topk": 20,
        "promotion_eligible_traders": eligible,
        "market_env_model_version_id": market_env_model_version_id,
        "market_env_input_identity": _build_test_market_env_input_identity(
            model_version_id=market_env_model_version_id
        ),
        "label_lookahead_trading_days": label_lookahead_trading_days,
        "candidate_recipe": dict(candidate_recipe),
        "incumbent_recipe": dict(incumbent_recipe),
        "folds": [
            {
                "fold_number": fold_number,
                "embargo_trading_days": label_lookahead_trading_days,
                "comparable": True,
                "candidate_exact_split_date_ranges": {
                    split: dict(bounds) for split, bounds in _TEST_SPLIT_RANGES.items()
                },
                "incumbent_exact_split_date_ranges": {
                    split: dict(bounds) for split, bounds in _TEST_SPLIT_RANGES.items()
                },
                "market_env_input_identity": {
                    **_build_test_market_env_input_identity(
                        model_version_id=market_env_model_version_id
                    ),
                    "candidate_train_cutoff_date": "2024-06-30",
                    "incumbent_train_cutoff_date": "2024-06-30",
                },
            }
            for fold_number in range(1, 5)
        ],
        "summary_by_trader": {
            trader: {
                "status": "ready",
                "fold_count": 4,
                "latest_fold": {"fold_number": 4},
                "fold_deltas": [{"fold_number": fold_number} for fold_number in range(1, 5)],
            }
            for trader in trader_types
        },
    }


def _valid_prequential_oos_evidence(
    *,
    eligible_traders: list[str] | None = None,
    comparison_mode: str = "weekly_refresh_vs_prior_week_hold_v1",
    candidate_recipe: Mapping[str, object] | None = None,
) -> dict[str, object]:
    eligible = list(_FORMAL_TRADERS if eligible_traders is None else eligible_traders)
    resolved_candidate_recipe = {
        "train_window_months": 6,
        "val_window_months": 1,
        "test_window_months": 1,
        "sample_time_decay_half_life_days": 42,
        **dict(candidate_recipe or {}),
    }
    incumbent_recipe = {
        "train_window_months": 6,
        "val_window_months": 1,
        "test_window_months": 1,
        "sample_time_decay_half_life_days": 42,
    }
    evidence_by_lookahead: dict[str, object] = {}
    for trader in eligible:
        lookahead = _LABEL_LOOKAHEAD_BY_TRADER[trader]
        evidence_by_lookahead[str(lookahead)] = {
            "trader_types": [trader],
            "label_lookahead_trading_days": lookahead,
            "evidence": _valid_scoped_prequential_oos_evidence(
                trader_types=[trader],
                label_lookahead_trading_days=lookahead,
                comparison_mode=comparison_mode,
                candidate_recipe=resolved_candidate_recipe,
                incumbent_recipe=incumbent_recipe,
            ),
        }
    return {
        "schema_version": STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
        "evidence_id": "formal_delta__prequential_oos",
        "sample_weight_anchor_policy": STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
        "promotion_topk": 20,
        "status": "passed" if set(eligible) == set(_FORMAL_TRADERS) else "partial_passed",
        "scope": "selector_raw_posterior_only",
        "comparison_mode": comparison_mode,
        "maturity_partitioning": "per_trader_v1",
        "market_env_model_version_id": "market_env_frozen_v1",
        "market_env_input_identity": _build_test_market_env_input_identity(),
        "fold_count": 4,
        "promotion_eligible_traders": eligible,
        "promotion_horizon_days_by_trader": {trader: _PROMOTION_HORIZON_BY_TRADER[trader] for trader in eligible},
        "label_lookahead_trading_days_by_trader": {trader: _LABEL_LOOKAHEAD_BY_TRADER[trader] for trader in eligible},
        "evidence_by_lookahead": evidence_by_lookahead,
        "candidate_recipe": resolved_candidate_recipe,
        "incumbent_recipe": incumbent_recipe,
        "research_oos_binding": {
            "schema_version": "research_only_oos_binding_v1",
            "status": "bound",
            "request_id": "test-request",
            "research_run_id": "test-run",
            "evidence_id": "formal_delta__prequential_oos",
        },
    }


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


def _incumbent_style_fit_metadata() -> dict[str, object]:
    return {
        "style_fit_source_mode": "supervised",
        "style_fit_shadow_version_id": "supervised_shadow::selector_prev",
        "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
        "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/prev.json",
        "style_fit_shadow_trained_at": "2026-03-24T11:00:00+08:00",
        "style_fit_shadow_status": "supervised_shadow_trained",
        "style_fit_shadow_refreshed_at": "2026-03-24T11:05:00+08:00",
    }


class _RegistryStub:
    def __init__(self, current: dict | None = None) -> None:
        self._current = dict(current) if current is not None else {"metadata": _incumbent_style_fit_metadata()}

    def ensure_bootstrap_defaults(self, *, env_tag: str) -> None:  # noqa: ARG002
        return None

    def get_current(self, env_tag: str) -> dict:
        return dict(self._current)


@pytest.fixture
def allow_price_contract_transition(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.stock_selector_auto_promotion_service as auto_promotion_service

    monkeypatch.setattr(
        auto_promotion_service,
        "validate_price_contract_transition",
        lambda *args, **kwargs: {"ready": True, "reason": "test_price_contract_ready"},
    )


def test_default_raw_weekly_training_is_blocked_before_oos(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True)
    (daily_dir / "20260325_stock_daily.csv").write_text(
        "symbol,trade_date\n000001.SZ,20260325\n",
        encoding="utf-8",
    )
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.build_prequential_weekly_oos_evidence",
        lambda **kwargs: pytest.fail("raw weekly OOS must not start during adjusted-price migration"),
    )
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        lambda **kwargs: pytest.fail("raw deployment training must not start during adjusted-price migration"),
    )
    task = DataUpdateTask(
        task_id="task-raw-weekly-blocked",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-raw-weekly-blocked") is False
    assert task.error_message == "adjusted_price_candidate_required"
    assert task.max_retries == 0
    assert task.status.value == "skipped"
    assert task.metadata["skip_downstream"] is True
    assert task.metadata["scheduler_skip_reason"] == "awaiting_adjusted_price_candidate_oos"
    training_meta = _require_json_dict(task.metadata["lgbm_weekly_training"])
    assert training_meta["status"] == "blocked_before_oos"
    assert training_meta["reason"] == "adjusted_price_candidate_required"


def test_scheduled_weekly_workflow_builds_adjusted_recipe_delta_before_training(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True)
    (daily_dir / "20260325_stock_daily.csv").write_text(
        "symbol,trade_date\n000001.SZ,20260325\n",
        encoding="utf-8",
    )
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {"status": "ready", "model_version_id": "market_env_candidate_v1"},
    )
    captured: dict[str, object] = {}

    def _blocked_oos(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        evidence = _valid_scoped_prequential_oos_evidence(
            trader_types=list(kwargs["trader_types"]),
            label_lookahead_trading_days=int(kwargs["label_lookahead_trading_days"]),
            comparison_mode=str(kwargs["comparison_mode"]),
            candidate_recipe=_require_json_dict(kwargs["candidate_recipe"]),
            incumbent_recipe=_require_json_dict(kwargs["incumbent_recipe"]),
            market_env_model_version_id=str(kwargs["market_env_model_version_id"]),
            eligible_traders=[],
        )
        evidence["status"] = "blocked"
        return evidence

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.build_prequential_weekly_oos_evidence",
        _blocked_oos,
    )
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        lambda **kwargs: pytest.fail("deployment training must wait for passing OOS"),
    )
    task = DataUpdateTask(
        task_id="task-scheduled-weekly-transition",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={"training_chain_source": "stock_selection_lgbm_weekly_workflow"},
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-scheduled-weekly-transition") is True
    assert captured["comparison_mode"] == "recipe_delta_paired_v1"
    assert _require_json_dict(captured["candidate_recipe"])["feature_set_version_override"] == (
        STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION
    )
    training_meta = _require_json_dict(task.metadata["lgbm_weekly_training"])
    assert training_meta["status"] == "completed_no_promotion"
    assert training_meta["deployment_training_skipped"] is True


def test_weekly_oos_uses_stable_research_run_identity_for_manual_rerun(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True)
    (daily_dir / "20260325_stock_daily.csv").write_text(
        "symbol,trade_date\n000001.SZ,20260325\n",
        encoding="utf-8",
    )
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {"status": "ready", "model_version_id": "market_env_candidate_v1"},
    )
    captured: dict[str, object] = {}

    def _blocked_oos(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {
            **_valid_scoped_prequential_oos_evidence(
                trader_types=list(kwargs["trader_types"]),
                label_lookahead_trading_days=int(kwargs["label_lookahead_trading_days"]),
                comparison_mode=str(kwargs["comparison_mode"]),
                candidate_recipe=_require_json_dict(kwargs["candidate_recipe"]),
                incumbent_recipe=_require_json_dict(kwargs["incumbent_recipe"]),
                market_env_model_version_id=str(kwargs["market_env_model_version_id"]),
                eligible_traders=[],
            ),
            "status": "blocked",
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.build_prequential_weekly_oos_evidence",
        _blocked_oos,
    )
    task = DataUpdateTask(
        task_id="new-job-id",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={
            "training_chain_source": "stock_selection_lgbm_weekly_workflow",
            "research_run_id": "stable-oos-run",
        },
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-stable-run") is True
    assert str(captured["evidence_id"]).startswith("stable-oos-run__prequential_oos")


def test_research_only_oos_dispatch_forwards_frozen_shadow_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True)
    (daily_dir / "20260325_stock_daily.csv").write_text(
        "symbol,trade_date\n000001.SZ,20260325\n",
        encoding="utf-8",
    )
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    expected_binding: dict[str, object] = {
        "manifest_path": (
            "runtime_data/stock_selector_prequential_oos/shadow_run__prequential_oos/"
            "market_env_shadow/runs/shadow_run/manifest.json"
        ),
        "manifest_sha256": "a" * 64,
        "model_sha256": "b" * 64,
        "index_sha256": "c" * 64,
    }
    captured: dict[str, object] = {}

    def _blocked_oos(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "status": "blocked",
            "reason": "test_preflight_only",
            "evidence_id": "shadow_run__prequential_oos",
            "promotion_eligible_traders": [],
        }

    monkeypatch.setattr(f"{module_path}._build_per_trader_prequential_oos_evidence", _blocked_oos)
    task = DataUpdateTask(
        task_id="shadow-oos-task",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={
            "research_only_oos": True,
            "request_id": "shadow-oos-request",
            "training_release_lane": "research_only",
            "registry_write_enabled": False,
            "no_promotion": True,
            "frozen_as_of_date": "2026-03-25",
            "research_run_id": "shadow_run",
            "trader_types": list(_FORMAL_TRADERS),
            "candidate_recipe": {"train_window_months": 6},
            "incumbent_recipe": {"train_window_months": 6},
            "label_lookahead_by_trader": dict(_LABEL_LOOKAHEAD_BY_TRADER),
            "market_env_source_scope": "research_only_shadow",
            "market_env_shadow_binding": expected_binding,
        },
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-shadow-oos") is False
    assert captured["market_env_source_scope"] == "research_only_shadow"
    assert captured["market_env_shadow_binding"] == expected_binding
    training_result = _require_json_dict(task.metadata["lgbm_weekly_training"])
    assert training_result["success"] is False
    assert training_result["status"] == "research_only_failed"
    assert training_result["registry_write_enabled"] is False
    assert training_result["no_promotion"] is True
    assert training_result["market_env_source_scope"] == "research_only_shadow"
    evidence = _require_json_dict(training_result["evidence"])
    assert evidence["status"] == "blocked"
    evidence_path = (
        tmp_path
        / "runtime_data"
        / "stock_selector_prequential_oos"
        / "shadow_run__prequential_oos"
        / "prequential_oos_evidence.json"
    )
    assert task.metadata["prequential_oos_evidence_path"] == (
        "stock_selector_prequential_oos/shadow_run__prequential_oos/prequential_oos_evidence.json"
    )
    assert json.loads(evidence_path.read_text(encoding="utf-8"))["evidence_id"] == (
        "shadow_run__prequential_oos"
    )
    assert task.max_retries == 0


def test_research_only_oos_formal_binding_uses_pit_model_before_persisting_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True)
    (daily_dir / "20261030_stock_daily.csv").write_text(
        "symbol,trade_date\n000001.SZ,20261030\n",
        encoding="utf-8",
    )
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: pytest.fail("formal research OOS must not read the active MarketEnv pointer"),
    )

    from zservices.training.lgbm_training_runtime import PrequentialMarketEnvInputBinding

    pit_identity = _build_test_market_env_input_identity(model_version_id="market_env_pit_20261030")
    captured: dict[str, object] = {}
    resolved_kwargs: list[dict[str, object]] = []
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.prepare_prequential_oos_market_env_input_binding",
        lambda **kwargs: (
            resolved_kwargs.append(dict(kwargs))
            or (
                PrequentialMarketEnvInputBinding(
                    frame=pd.DataFrame(
                        {"market_env_model_version_id": ["market_env_pit_20261030"]},
                        index=pd.to_datetime(["2026-10-30"]),
                    ),
                    identity=pit_identity,
                ),
                {"status": "ready", **pit_identity},
            )
        ),
    )

    def _fake_build_evidence(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "status": "passed",
            "evidence_id": "pit-run__prequential_oos",
            "fold_count": 4,
            "folds": [{"fold_number": number} for number in range(1, 5)],
            "promotion_eligible_traders": list(_FORMAL_TRADERS),
        }

    monkeypatch.setattr(f"{module_path}._build_per_trader_prequential_oos_evidence", _fake_build_evidence)
    task = DataUpdateTask(
        task_id="pit-formal-oos-task",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={
            "research_only_oos": True,
            "request_id": "pit-formal-oos-request",
            "training_release_lane": "research_only",
            "registry_write_enabled": False,
            "no_promotion": True,
            "frozen_as_of_date": "2026-10-30",
            "research_run_id": "pit-run",
            "trader_types": list(_FORMAL_TRADERS),
            "candidate_recipe": {"train_window_months": 6},
            "incumbent_recipe": {"train_window_months": 6},
            "label_lookahead_by_trader": dict(_LABEL_LOOKAHEAD_BY_TRADER),
            "market_env_source_scope": "formal_registry",
        },
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-pit-formal-oos") is True
    binding = _require_json_dict(task.metadata["research_oos_binding"])
    assert binding["market_env_model_version_id"] == "market_env_pit_20261030"
    assert binding["market_env_input_identity"] == pit_identity
    assert captured["market_env_model_version_id"] == "market_env_pit_20261030"
    assert captured["market_env_input_binding"].identity == pit_identity
    assert len(resolved_kwargs) == 1
    evidence_path = (
        tmp_path
        / "runtime_data"
        / "stock_selector_prequential_oos"
        / "pit-run__prequential_oos"
        / "prequential_oos_evidence.json"
    )
    persisted_evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert persisted_evidence["research_oos_binding"] == binding
    training_metadata = _require_json_dict(task.metadata["lgbm_weekly_training"])
    nested_evidence = _require_json_dict(training_metadata["evidence"])
    assert nested_evidence["research_oos_binding"] == binding

    changed_identity = {**pit_identity, "content_sha256": "1" * 64}
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.prepare_prequential_oos_market_env_input_binding",
        lambda **_kwargs: (
            PrequentialMarketEnvInputBinding(
                frame=pd.DataFrame(
                    {"market_env_model_version_id": ["market_env_pit_20261030"]},
                    index=pd.to_datetime(["2026-10-30"]),
                ),
                identity=changed_identity,
            ),
            {"status": "ready", **changed_identity},
        ),
    )
    monkeypatch.setattr(
        f"{module_path}._build_per_trader_prequential_oos_evidence",
        lambda **_kwargs: pytest.fail("identity drift must stop before evidence generation"),
    )
    assert _Host()._execute_lgbm_weekly_training(task, "trace-pit-formal-oos-resume") is False
    assert task.error_message == "research_only_oos_frozen_market_env_identity_changed"


def test_research_only_oos_rejects_bound_legacy_record_without_pit_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True)
    (daily_dir / "20261030_stock_daily.csv").write_text(
        "symbol,trade_date\n000001.SZ,20261030\n",
        encoding="utf-8",
    )
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    monkeypatch.setattr(
        f"{module_path}._build_per_trader_prequential_oos_evidence",
        lambda **_kwargs: pytest.fail("incomplete historical identity must fail before evidence generation"),
    )

    legacy_binding = {
        "schema_version": "research_only_oos_binding_v1",
        "status": "bound",
        "research_run_id": "legacy-pit-run",
        "market_env_source_scope": "formal_registry",
        "market_env_model_version_id": "market_env_active_20261108",
    }
    task = DataUpdateTask(
        task_id="legacy-pit-oos-task",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={
            "research_only_oos": True,
            "request_id": "legacy-pit-oos-request",
            "training_release_lane": "research_only",
            "registry_write_enabled": False,
            "no_promotion": True,
            "frozen_as_of_date": "2026-10-30",
            "research_run_id": "legacy-pit-run",
            "trader_types": list(_FORMAL_TRADERS),
            "candidate_recipe": {"train_window_months": 6},
            "incumbent_recipe": {"train_window_months": 6},
            "label_lookahead_by_trader": dict(_LABEL_LOOKAHEAD_BY_TRADER),
            "market_env_source_scope": "formal_registry",
            "research_oos_binding": legacy_binding,
        },
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-legacy-pit-oos") is False
    assert task.error_message == "research_only_oos_frozen_market_env_identity_missing"
    assert task.max_retries == 0
    assert task.metadata["research_oos_binding"] == legacy_binding
    assert not (tmp_path / "runtime_data" / "stock_selector_prequential_oos").exists()


@pytest.mark.parametrize(
    "invalid_case",
    [
        None,
        "missing_fold",
        "incomparable_fold",
        "duplicate_fold",
        "missing_summary",
        "identity_mismatch",
        "missing_lookahead",
        "missing_metric",
        "failed_candidate",
        "nonfinite_metric",
        "summary_metric_mismatch",
        "candidate_not_losing",
    ],
)
def test_research_only_oos_negative_comparison_requires_complete_comparable_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    invalid_case: str | None,
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True)
    (daily_dir / "20260325_stock_daily.csv").write_text(
        "symbol,trade_date\n000001.SZ,20260325\n",
        encoding="utf-8",
    )
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    negative_evidence = _valid_prequential_oos_evidence()
    negative_evidence["status"] = "blocked"
    negative_evidence["evidence_id"] = "negative_run__prequential_oos"
    negative_evidence["promotion_eligible_traders"] = []
    evidence_by_lookahead = _require_json_dict(negative_evidence["evidence_by_lookahead"])
    for lookahead_key, raw_node in list(evidence_by_lookahead.items()):
        node = _require_json_dict(raw_node)
        scoped = _require_json_dict(node["evidence"])
        scoped["status"] = "failed"
        scoped["promotion_eligible_traders"] = []
        folds = scoped["folds"]
        assert isinstance(folds, list)
        scoped_traders = [
            trader
            for trader in _FORMAL_TRADERS
            if _LABEL_LOOKAHEAD_BY_TRADER[trader] == int(lookahead_key)
        ]
        fold_deltas_by_trader: dict[str, list[dict[str, object]]] = {
            trader: [] for trader in scoped_traders
        }
        for index, raw_fold in enumerate(folds):
            fold = _require_json_dict(raw_fold)
            fold_number = index + 1
            candidate_by_trader: dict[str, object] = {}
            incumbent_by_trader: dict[str, object] = {}
            for trader in scoped_traders:
                candidate_by_trader[trader] = {
                    "horizon_days": _PROMOTION_HORIZON_BY_TRADER[trader],
                    "future_return_mean": -0.02,
                    "future_excess_return_vs_equal_weight_mean": -0.01,
                    "future_return_count": 100,
                    "valid_group_count": 10,
                }
                incumbent_by_trader[trader] = {
                    "horizon_days": _PROMOTION_HORIZON_BY_TRADER[trader],
                    "future_return_mean": 0.0,
                    "future_excess_return_vs_equal_weight_mean": 0.0,
                    "future_return_count": 100,
                    "valid_group_count": 10,
                }
                fold_deltas_by_trader[trader].append(
                    {
                        "fold_number": fold_number,
                        "future_return_delta": -0.02,
                        "future_excess_delta": -0.01,
                        "both_not_below_incumbent": False,
                    }
                )
            fold.update(
                {
                    "candidate_success": True,
                    "incumbent_success": True,
                    "candidate_by_trader": candidate_by_trader,
                    "incumbent_by_trader": incumbent_by_trader,
                }
            )
            folds[index] = fold
        scoped["folds"] = folds
        summary_by_trader: dict[str, object] = {}
        for trader in scoped_traders:
            deltas = fold_deltas_by_trader[trader]
            summary_by_trader[trader] = {
                "status": "ready",
                "fold_count": 4,
                "candidate_future_return_mean": -0.02,
                "incumbent_future_return_mean": 0.0,
                "future_return_delta": -0.02,
                "candidate_future_excess_return_mean": -0.01,
                "incumbent_future_excess_return_mean": 0.0,
                "future_excess_delta": -0.01,
                "fold_win_count": 0,
                "fold_loss_count": 4,
                "latest_fold": deltas[-1],
                "fold_deltas": deltas,
            }
        scoped["summary_by_trader"] = summary_by_trader
        node["evidence"] = scoped
        evidence_by_lookahead[lookahead_key] = node
    negative_evidence["evidence_by_lookahead"] = evidence_by_lookahead

    first_node = _require_json_dict(evidence_by_lookahead["6"])
    first_scoped = _require_json_dict(first_node["evidence"])
    first_folds = first_scoped["folds"]
    assert isinstance(first_folds, list)
    if invalid_case == "missing_fold":
        first_folds.pop()
    elif invalid_case == "incomparable_fold":
        first_folds[0] = {**_require_json_dict(first_folds[0]), "comparable": False}
    elif invalid_case == "duplicate_fold":
        first_folds[-1] = {**_require_json_dict(first_folds[-1]), "fold_number": 3}
    elif invalid_case == "missing_summary":
        summary = _require_json_dict(first_scoped["summary_by_trader"])
        summary.pop("opportunistic")
        first_scoped["summary_by_trader"] = summary
    elif invalid_case == "identity_mismatch":
        identity = _require_json_dict(first_scoped["market_env_input_identity"])
        identity["content_sha256"] = "f" * 64
        first_scoped["market_env_input_identity"] = identity
    elif invalid_case == "missing_lookahead":
        evidence_by_lookahead.pop("61")
    elif invalid_case == "missing_metric":
        candidate_by_trader = _require_json_dict(first_folds[0]["candidate_by_trader"])
        candidate_metric = _require_json_dict(candidate_by_trader["opportunistic"])
        candidate_metric.pop("future_return_mean")
        candidate_by_trader["opportunistic"] = candidate_metric
        first_folds[0] = {**_require_json_dict(first_folds[0]), "candidate_by_trader": candidate_by_trader}
    elif invalid_case == "failed_candidate":
        first_folds[0] = {**_require_json_dict(first_folds[0]), "candidate_success": False}
    elif invalid_case == "nonfinite_metric":
        candidate_by_trader = _require_json_dict(first_folds[0]["candidate_by_trader"])
        candidate_metric = _require_json_dict(candidate_by_trader["opportunistic"])
        candidate_metric["future_return_mean"] = float("nan")
        candidate_by_trader["opportunistic"] = candidate_metric
        first_folds[0] = {**_require_json_dict(first_folds[0]), "candidate_by_trader": candidate_by_trader}
    elif invalid_case == "summary_metric_mismatch":
        summary = _require_json_dict(first_scoped["summary_by_trader"])
        trader_summary = _require_json_dict(summary["opportunistic"])
        trader_summary["future_return_delta"] = 0.0
        summary["opportunistic"] = trader_summary
        first_scoped["summary_by_trader"] = summary
    elif invalid_case == "candidate_not_losing":
        for index, raw_fold in enumerate(first_folds):
            fold = _require_json_dict(raw_fold)
            candidate_by_trader = _require_json_dict(fold["candidate_by_trader"])
            candidate_metric = _require_json_dict(candidate_by_trader["opportunistic"])
            candidate_metric["future_return_mean"] = 0.01
            candidate_metric["future_excess_return_vs_equal_weight_mean"] = 0.02
            candidate_by_trader["opportunistic"] = candidate_metric
            fold_delta = {
                "fold_number": index + 1,
                "future_return_delta": 0.01,
                "future_excess_delta": 0.02,
                "both_not_below_incumbent": True,
            }
            fold["candidate_by_trader"] = candidate_by_trader
            first_folds[index] = fold
            summary = _require_json_dict(first_scoped["summary_by_trader"])
            trader_summary = _require_json_dict(summary["opportunistic"])
            raw_deltas = trader_summary["fold_deltas"]
            assert isinstance(raw_deltas, list)
            deltas = [_require_json_dict(item) for item in raw_deltas]
            deltas[index] = fold_delta
            trader_summary.update(
                {
                    "candidate_future_return_mean": 0.01,
                    "future_return_delta": 0.01,
                    "candidate_future_excess_return_mean": 0.02,
                    "future_excess_delta": 0.02,
                    "fold_win_count": 4,
                    "fold_loss_count": 0,
                    "latest_fold": deltas[-1],
                    "fold_deltas": deltas,
                }
            )
            summary["opportunistic"] = trader_summary
            first_scoped["summary_by_trader"] = summary
        first_scoped["folds"] = first_folds
    first_node["evidence"] = first_scoped
    evidence_by_lookahead["6"] = first_node
    negative_evidence["evidence_by_lookahead"] = evidence_by_lookahead
    monkeypatch.setattr(
        f"{module_path}._build_per_trader_prequential_oos_evidence",
        lambda **kwargs: negative_evidence,
    )
    task = DataUpdateTask(
        task_id="negative-oos-task",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={
            "research_only_oos": True,
            "request_id": "negative-oos-request",
            "training_release_lane": "research_only",
            "registry_write_enabled": False,
            "no_promotion": True,
            "frozen_as_of_date": "2026-03-25",
            "research_run_id": "negative_run",
            "trader_types": list(_FORMAL_TRADERS),
            "candidate_recipe": {"train_window_months": 6},
            "incumbent_recipe": {"train_window_months": 6},
            "label_lookahead_by_trader": dict(_LABEL_LOOKAHEAD_BY_TRADER),
            "market_env_source_scope": "formal_registry",
            "market_env_model_version_id": "market_env_frozen_v1",
        },
    )

    completed = _Host()._execute_lgbm_weekly_training(task, "trace-negative-oos")
    training_result = _require_json_dict(task.metadata["lgbm_weekly_training"])
    assert training_result["success"] is (invalid_case is None)
    assert completed is (invalid_case is None)
    assert task.error_message == ("" if invalid_case is None else "research_only_oos_failed")
    assert training_result["status"] == (
        "research_only_completed_no_promotion" if invalid_case is None else "research_only_failed"
    )
    assert training_result["no_promotion"] is True
    assert task.max_retries == 0


def test_research_only_oos_rejects_unsupported_market_state_profile_before_build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training._build_per_trader_prequential_oos_evidence",
        lambda **_kwargs: pytest.fail("unsupported recipe must fail before OOS dataset construction"),
    )
    task = DataUpdateTask(
        task_id="unsupported-market-state-profile",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={
            "research_only_oos": True,
            "request_id": "unsupported-profile-request",
            "training_release_lane": "research_only",
            "registry_write_enabled": False,
            "no_promotion": True,
            "frozen_as_of_date": "2026-03-25",
            "research_run_id": "unsupported-profile-run",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "candidate_recipe": {
                "train_window_months": 6,
                "market_state_weight_enabled": True,
                "market_state_weight_profile": "soft_v2",
            },
            "incumbent_recipe": {
                "train_window_months": 6,
                "market_state_weight_enabled": True,
                "market_state_weight_profile": "market_state_soft_v1",
            },
            "label_lookahead_by_trader": dict(_LABEL_LOOKAHEAD_BY_TRADER),
            "market_env_source_scope": "research_only_shadow",
            "market_env_shadow_binding": {
                "manifest_path": "runtime_data/stock_selector_prequential_oos/unsupported-profile-run/manifest.json",
                "manifest_sha256": "a" * 64,
                "model_sha256": "b" * 64,
                "index_sha256": "c" * 64,
            },
        },
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-unsupported-profile") is False
    assert task.error_message == "research_only_oos_unsupported_market_state_weight_profile:candidate:soft_v2"


def test_complete_style_fit_shadow_metadata_preserves_optional_design_version() -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _complete_style_fit_shadow_metadata,
    )

    legacy = _incumbent_style_fit_metadata()
    assert "style_fit_shadow_design_version" not in _complete_style_fit_shadow_metadata(legacy)

    current = {
        **legacy,
        "style_fit_shadow_version_id": ("supervised_shadow::style_fit_shadow_supervised_v3::selector_prev::job-prev"),
        "style_fit_shadow_design_version": "style_fit_shadow_supervised_v3",
    }
    resolved = _complete_style_fit_shadow_metadata(current)
    assert resolved["style_fit_shadow_design_version"] == "style_fit_shadow_supervised_v3"


@pytest.fixture(autouse=True)
def _stub_prequential_oos_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.build_prequential_weekly_oos_evidence",
        lambda **kwargs: {
            **_valid_scoped_prequential_oos_evidence(
                trader_types=list(kwargs["trader_types"]),
                label_lookahead_trading_days=int(kwargs["label_lookahead_trading_days"]),
                comparison_mode=str(kwargs["comparison_mode"]),
                candidate_recipe=_require_json_dict(kwargs["candidate_recipe"]),
                incumbent_recipe=_require_json_dict(kwargs["incumbent_recipe"]),
                market_env_model_version_id=str(
                    kwargs["market_env_model_version_id"]
                ),
            ),
            "evidence_id": str(kwargs.get("evidence_id") or "preq_test"),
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


def test_per_trader_prequential_oos_partitions_by_label_maturity_without_cross_seat_delay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
        return _valid_scoped_prequential_oos_evidence(
            trader_types=scope,
            label_lookahead_trading_days=lookahead,
            comparison_mode=str(kwargs["comparison_mode"]),
            candidate_recipe=_require_json_dict(kwargs["candidate_recipe"]),
            incumbent_recipe=_require_json_dict(kwargs["incumbent_recipe"]),
            market_env_model_version_id=str(kwargs["market_env_model_version_id"]),
        )

    from zservices.training.lgbm_training_runtime import PrequentialMarketEnvInputBinding

    dates = pd.date_range("2024-01-01", "2026-12-31", freq="D", name="trade_date")
    frame = pd.DataFrame(
        {"market_env_model_version_id": ["market_env_frozen_v1"] * len(dates)},
        index=dates,
    )
    content_sha = hashlib.sha256(
        frame.to_csv(
            index=True,
            date_format="%Y-%m-%d",
            float_format="%.17g",
            lineterminator="\n",
        ).encode("utf-8")
    ).hexdigest()
    identity = {
        **_build_test_market_env_input_identity(),
        "market_env_model_version_id": "market_env_frozen_v1",
        "required_range_start_date": "2024-01-01",
        "required_range_end_date": "2026-12-31",
        "facts_range_start_date": "2024-01-01",
        "facts_range_end_date": "2026-12-31",
        "required_trading_date_count": len(dates),
        "covered_required_trading_date_count": len(dates),
        "content_sha256": content_sha,
    }
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.prepare_prequential_oos_market_env_input_binding",
        lambda **kwargs: (
            PrequentialMarketEnvInputBinding(frame=frame, identity=identity),
            {"status": "ready", **identity},
        ),
    )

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
        market_env_model_version_id="market_env_frozen_v1",
    )

    assert result["status"] == "passed"
    assert result["maturity_partitioning"] == "per_trader_v1"
    assert result["promotion_eligible_traders"] == ["explorer", "opportunistic", "stable", "trend"]
    assert result["market_env_model_version_id"] == "market_env_frozen_v1"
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
    assert {call["market_env_model_version_id"] for call in calls} == {
        "market_env_frozen_v1"
    }
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    gate = _prequential_oos_gate(
        result,
        target_trader_types={"stable", "trend", "opportunistic", "explorer"},
    )
    assert gate["ready"] is True
    assert gate["reason"] == "passed"


def test_per_trader_prequential_oos_blocks_scoped_market_env_version_mismatch(
    tmp_path: Path,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _build_per_trader_prequential_oos_evidence,
    )

    def _fake_build_evidence(**kwargs: object) -> dict[str, object]:
        return _valid_scoped_prequential_oos_evidence(
            trader_types=list(kwargs["trader_types"]),
            label_lookahead_trading_days=int(kwargs["label_lookahead_trading_days"]),
            comparison_mode=str(kwargs["comparison_mode"]),
            candidate_recipe=_require_json_dict(kwargs["candidate_recipe"]),
            incumbent_recipe=_require_json_dict(kwargs["incumbent_recipe"]),
            market_env_model_version_id="market_env_other_v2",
        )

    evidence = _build_per_trader_prequential_oos_evidence(
        build_evidence=_fake_build_evidence,
        runtime_dir=tmp_path / "runtime_data",
        model_dir=tmp_path / "models",
        evidence_id="market_env_mismatch",
        trading_days=["2026-07-20", "2026-07-21"],
        lookahead_by_trader={"stable": 13},
        candidate_recipe={"train_window_months": 6},
        incumbent_recipe={"train_window_months": 6},
        trader_types=["stable"],
        max_date_yyyymmdd="20260724",
        market_env_model_version_id="market_env_expected_v1",
    )

    assert evidence["status"] == "blocked"
    assert evidence["reason"] == "market_env_model_version_invalid"


def test_identical_recipe_oos_remains_blocked_and_cannot_authorize_promotion(tmp_path: Path) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _build_per_trader_prequential_oos_evidence,
    )

    def _identical_recipe(**kwargs: object) -> dict[str, object]:
        return {
            "schema_version": STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
            "sample_weight_anchor_policy": STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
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
        market_env_model_version_id="market_env_frozen_v1",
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
    assert evidence["blocked_reasons_by_lookahead"] == {"13": "prequential_oos_promotion_metric_contract_invalid"}


def test_per_trader_wrapper_preserves_blocked_checkpoint_identity_reason(tmp_path: Path) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _build_per_trader_prequential_oos_evidence,
    )

    def _checkpoint_mismatch(**_kwargs: object) -> dict[str, object]:
        return {
            "status": "blocked",
            "reason": "prequential_oos_checkpoint_identity_mismatch",
            "market_env_model_version_id": "market_env_frozen_v1",
            "market_env_input_identity": _build_test_market_env_input_identity(),
        }

    evidence = _build_per_trader_prequential_oos_evidence(
        build_evidence=_checkpoint_mismatch,
        runtime_dir=tmp_path / "runtime_data",
        model_dir=tmp_path / "models",
        evidence_id="checkpoint_identity_mismatch",
        trading_days=["2026-07-20"],
        lookahead_by_trader={"stable": 13},
        candidate_recipe={"train_window_months": 6},
        incumbent_recipe={"train_window_months": 6},
        trader_types=["stable"],
        max_date_yyyymmdd="20260724",
        market_env_model_version_id="market_env_frozen_v1",
    )

    assert evidence["status"] == "blocked"
    assert evidence["promotion_eligible_traders"] == []
    assert evidence["blocked_reasons_by_lookahead"] == {
        "13": "prequential_oos_checkpoint_identity_mismatch"
    }


def test_per_trader_wrapper_preserves_blocked_snapshot_generation_reason(tmp_path: Path) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _build_per_trader_prequential_oos_evidence,
    )

    def _missing_snapshot_generation(**_kwargs: object) -> dict[str, object]:
        return {
            "status": "blocked",
            "reason": "prequential_oos_snapshot_generation_unavailable",
            "snapshot_generation": {
                "status": "missing",
                "schema_version": "trad_data_snapshot_generation_v1",
            },
            "scope": "selector_raw_posterior_only",
        }

    evidence = _build_per_trader_prequential_oos_evidence(
        build_evidence=_missing_snapshot_generation,
        runtime_dir=tmp_path / "runtime_data",
        model_dir=tmp_path / "models",
        evidence_id="missing_snapshot_generation",
        trading_days=["2026-07-20", "2026-07-21"],
        lookahead_by_trader={"stable": 13},
        candidate_recipe={"train_window_months": 6},
        incumbent_recipe={"train_window_months": 6},
        trader_types=["stable"],
        max_date_yyyymmdd="20260724",
        market_env_model_version_id="market_env_frozen_v1",
    )

    assert evidence["status"] == "blocked"
    assert evidence["blocked_reasons_by_lookahead"] == {
        "13": "prequential_oos_snapshot_generation_unavailable"
    }
    scoped = evidence["evidence_by_lookahead"]["13"]["evidence"]
    assert scoped["snapshot_generation"]["status"] == "missing"


def test_completed_6m_oos_skeleton_receipt_cannot_be_reused(tmp_path: Path) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _load_reusable_prequential_oos_evidence,
    )

    runtime_dir = tmp_path / "runtime_data"
    evidence_path = runtime_dir / "stock_selector_prequential_oos" / "completed" / "prequential_oos_evidence.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(
        json.dumps(
            {
                "schema_version": STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
                "sample_weight_anchor_policy": STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
                "promotion_topk": 20,
                "status": "passed",
                "scope": "selector_raw_posterior_only",
                "comparison_mode": "weekly_refresh_vs_prior_week_hold_v1",
                "maturity_partitioning": "per_trader_v1",
                "fold_count": 4,
                "promotion_eligible_traders": list(_FORMAL_TRADERS),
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

    assert result == {}


@pytest.mark.parametrize(
    "comparison_mode",
    ["weekly_refresh_vs_prior_week_hold_v1", "recipe_delta_paired_v1"],
)
def test_completed_strict_v5_oos_receipt_can_be_reused_without_rebuilding_control(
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
        json.dumps(_valid_prequential_oos_evidence(comparison_mode=comparison_mode)),
        encoding="utf-8",
    )

    result = _load_reusable_prequential_oos_evidence(
        runtime_dir=runtime_dir,
        raw_path="stock_selector_prequential_oos/completed/prequential_oos_evidence.json",
        expected_request_id="test-request",
        expected_research_run_id="test-run",
    )

    assert result["reuse_mode"] == "completed_formal_prequential_oos"
    assert result["evidence_path"] == evidence_path.as_posix()


def test_incumbent_recipe_loads_full_scoped_recipe_from_each_trader_manifest(
    tmp_path: Path,
) -> None:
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
    min_child_samples_by_trader = {
        "stable": 20,
        "trend": 100,
        "opportunistic": 100,
        "explorer": 20,
    }
    for trader_type, min_child_samples in min_child_samples_by_trader.items():
        manifest_path = manifest_dir / f"{trader_type}.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "training_parameter_snapshot": {
                        **base_snapshot,
                        "feature_scope_spec_by_trader": {
                            trader_type: {"scope_id": f"{trader_type}_scope"}
                        },
                        "label_spec_overrides_by_trader": {
                            trader_type: {"label_id": f"{trader_type}_label"}
                        },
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

    opportunistic_manifest_path = manifest_dir / "opportunistic.json"
    opportunistic_manifest_path.write_text(
        json.dumps(
            {
                "training_parameter_snapshot": {
                    **base_snapshot,
                    "feature_scope_spec_by_trader": {
                        "opportunistic": {"scope_id": "opportunistic_scope"}
                    },
                    "label_spec_overrides_by_trader": {
                        "opportunistic": {"label_id": "opportunistic_label"}
                    },
                    "resolved_lgbm_ranker_params": {
                        "num_leaves": 63,
                        "min_child_samples": 20,
                    },
                    "resolved_lgbm_ranker_params_by_trader": {
                        "opportunistic": {
                            "num_leaves": 63,
                            "min_child_samples": 100,
                        }
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    manifest_paths["opportunistic"] = "runtime_data/stock_selection_lgbm_ranker/opportunistic.json"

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
    assert by_trader["opportunistic"] == {
        "num_leaves": 63,
        "min_child_samples": 100,
    }
    assert by_trader["explorer"] == {"num_leaves": 63, "min_child_samples": 20}
    assert recipe["feature_scope_spec_by_trader"] == {
        trader: {"scope_id": f"{trader}_scope"}
        for trader in _FORMAL_TRADERS
    }
    assert recipe["label_spec_overrides_by_trader"] == {
        trader: {"label_id": f"{trader}_label"}
        for trader in _FORMAL_TRADERS
    }


def test_incumbent_recipe_mixed_registry_missing_trader_does_not_fallback(
    tmp_path: Path,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _load_incumbent_training_recipe,
    )

    runtime_dir = tmp_path / "runtime_data"
    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "top.json"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(
        json.dumps({"training_parameter_snapshot": {"train_window_months": 6}}),
        encoding="utf-8",
    )

    recipe = _load_incumbent_training_recipe(
        runtime_dir=runtime_dir,
        registry_current={
            "metadata": {
                "manifest_path": "runtime_data/stock_selection_lgbm_ranker/top.json",
                "manifest_path_by_trader": {
                    "stable": "runtime_data/stock_selection_lgbm_ranker/top.json"
                },
            }
        },
    )

    assert recipe == {}


def test_incumbent_recipe_rejects_inconsistent_global_recipe_fields(
    tmp_path: Path,
) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training import (
        _load_incumbent_training_recipe,
    )

    runtime_dir = tmp_path / "runtime_data"
    manifest_dir = runtime_dir / "stock_selection_lgbm_ranker"
    manifest_dir.mkdir(parents=True)
    manifest_paths: dict[str, str] = {}
    for trader_type in _FORMAL_TRADERS:
        path = manifest_dir / f"{trader_type}.json"
        path.write_text(
            json.dumps(
                {
                    "training_parameter_snapshot": {
                        "train_window_months": 12 if trader_type == "trend" else 6,
                    }
                }
            ),
            encoding="utf-8",
        )
        manifest_paths[trader_type] = (
            f"runtime_data/stock_selection_lgbm_ranker/{trader_type}.json"
        )

    recipe = _load_incumbent_training_recipe(
        runtime_dir=runtime_dir,
        registry_current={"metadata": {"manifest_path_by_trader": manifest_paths}},
    )

    assert recipe == {}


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


def test_execute_lgbm_weekly_training_uses_latest_trade_date_as_as_of(tmp_path, monkeypatch, allow_price_contract_transition) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training.get_path_manager",
        lambda: _PathManagerStub(tmp_path),
    )
    manifest_path = tmp_path / "runtime_data" / "stock_selection_lgbm_ranker" / "demo.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps({"status": "completed"}), encoding="utf-8")
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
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
            "manifest_path": manifest_path.as_posix(),
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": "supervised_shadow::lgbm_ranker__2026-03-25__job123",
            "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
            "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
            "style_fit_shadow_trained_at": "2026-03-25T10:30:00+08:00",
            "style_fit_shadow_status": "supervised_shadow_pending_refresh",
            "models": [
                {"trader_type": "stable", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "trend", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "opportunistic", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "explorer", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
            ],
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )
    auto_promotion_captured: dict[str, object] = {}

    def _fake_auto_promote(**kwargs):  # noqa: ANN003
        checkpoint = _require_json_dict(task.metadata["lgbm_weekly_training"])
        assert checkpoint["manifest_path"] == manifest_path.as_posix()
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
    assert meta["style_fit_shadow_version_id"] == "supervised_shadow::selector_prev"
    assert meta["style_fit_shadow_status"] == "supervised_shadow_trained"
    assert meta["style_fit_shadow_refreshed_at"] == "2026-03-24T11:05:00+08:00"
    assert style_fit_shadow_maintenance.get("status") == "research_challenger_failed_incumbent_kept"
    assert style_fit_shadow_maintenance.get("incumbent_kept") is True
    assert auto_promotion_decision.get("auto_adopted") is True
    assert auto_promotion_captured["manifest_path"] == manifest_path.as_posix()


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
            "models": [{"trader_type": "stable", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]}],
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
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_price_contract_transition: None,
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime.build_prequential_weekly_oos_evidence",
        lambda **kwargs: {
            **_valid_scoped_prequential_oos_evidence(
                trader_types=list(kwargs["trader_types"]),
                label_lookahead_trading_days=int(kwargs["label_lookahead_trading_days"]),
                comparison_mode=str(kwargs["comparison_mode"]),
                candidate_recipe=_require_json_dict(kwargs["candidate_recipe"]),
                incumbent_recipe=_require_json_dict(kwargs["incumbent_recipe"]),
                eligible_traders=[trader for trader in kwargs["trader_types"] if trader in {"stable", "explorer"}],
                market_env_model_version_id=str(
                    kwargs["market_env_model_version_id"]
                ),
            ),
            "evidence_id": "preq_partial",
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
                {"trader_type": "stable", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "explorer", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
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
    allow_price_contract_transition: None,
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
            _valid_prequential_oos_evidence(
                eligible_traders=["opportunistic"],
                comparison_mode="recipe_delta_paired_v1",
                candidate_recipe={
                    "lgbm_ranker_overrides_by_trader": {"opportunistic": {"min_child_samples": 100}},
                },
            )
        ),
        encoding="utf-8",
    )
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(
            {
                "metadata": {
                    "manifest_path": manifest_path.as_posix(),
                    "manifest_path_by_trader": {trader: manifest_path.as_posix() for trader in ("stable", "trend", "opportunistic", "explorer")},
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
                    "market_env_model_version_id": kwargs["market_env_model_version_id"],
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
            "prequential_oos_evidence_path": ("stock_selector_prequential_oos/formal_delta/prequential_oos_evidence.json"),
            "prequential_oos_evidence_request_id": "test-request",
            "prequential_oos_evidence_research_run_id": "test-run",
        },
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-recipe-delta") is True
    assert captured_train["trader_types"] == ["opportunistic"]
    assert captured_train["lgbm_ranker_overrides_by_trader"] == {"opportunistic": {"min_child_samples": 100}}


@pytest.mark.parametrize(
    "invalid_case",
    ["missing_policy", "fewer_folds", "duplicate_folds", "incomparable_fold", "missing_eligible"],
)
def test_explicit_invalid_oos_receipt_fails_closed_before_training(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    invalid_case: str,
) -> None:
    evidence_path = tmp_path / "runtime_data" / "stock_selector_prequential_oos" / "invalid_delta" / "prequential_oos_evidence.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence = _valid_prequential_oos_evidence(comparison_mode="recipe_delta_paired_v1")
    if invalid_case == "missing_policy":
        evidence.pop("sample_weight_anchor_policy")
    elif invalid_case == "missing_eligible":
        evidence["promotion_eligible_traders"] = []
    else:
        lookahead_node = _require_json_dict(_require_json_dict(evidence["evidence_by_lookahead"])["13"])
        scoped_evidence = _require_json_dict(lookahead_node["evidence"])
        folds = scoped_evidence["folds"]
        assert isinstance(folds, list)
        if invalid_case == "fewer_folds":
            folds.pop()
        elif invalid_case == "duplicate_folds":
            duplicate = folds[-1]
            assert isinstance(duplicate, dict)
            duplicate["fold_number"] = 3
        else:
            incomparable = folds[0]
            assert isinstance(incomparable, dict)
            incomparable["comparable"] = False
    evidence_path.write_text(
        json.dumps(evidence),
        encoding="utf-8",
    )
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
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
        metadata={"prequential_oos_evidence_path": ("stock_selector_prequential_oos/invalid_delta/prequential_oos_evidence.json")},
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-invalid-explicit-oos") is False
    assert task.error_message == "explicit_prequential_oos_evidence_invalid"
    assert task.max_retries == 0
    training_meta = _require_json_dict(task.metadata["lgbm_weekly_training"])
    assert training_meta == {
        "success": False,
        "status": "blocked_before_oos",
        "reason": "explicit_prequential_oos_evidence_invalid",
        "prequential_oos_evidence_path": ("stock_selector_prequential_oos/invalid_delta/prequential_oos_evidence.json"),
    }


def test_execute_lgbm_weekly_training_promotes_only_final_successful_traders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_price_contract_transition: None,
) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
    )
    monkeypatch.setattr(
        f"{module_path}._build_per_trader_prequential_oos_evidence",
        lambda **kwargs: _valid_prequential_oos_evidence(),
    )

    def _fake_train(**kwargs: object) -> dict[str, object]:
        return {
            "success": True,
            "version_id": "lgbm_ranker__2026-03-25__partial-final",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/partial-final.json",
            "models": [
                {"trader_type": "stable", "success": False, "error": "insufficient_groups_for_split", "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "trend", "success": False, "error": "insufficient_groups_for_split", "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "opportunistic", "success": True, "model_path": "/models/opportunistic.pkl", "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "explorer", "success": True, "model_path": "/models/explorer.pkl", "market_env_model_version_id": kwargs["market_env_model_version_id"]},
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
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_price_contract_transition: None,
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
                "as_of_date": "2026-03-25",
                "version_id": "lgbm_ranker__2026-03-25__retry",
                "training_parameter_snapshot": {"feature_warmup_trading_days": 80},
                "models": [
                    {"trader_type": "stable", "success": True, "model_path": "/models/stable.pkl", "market_env_model_version_id": "market_env_frozen_v1"},
                    {"trader_type": "trend", "success": True, "model_path": "/models/trend.pkl", "market_env_model_version_id": "market_env_frozen_v1"},
                    {"trader_type": "opportunistic", "success": True, "model_path": "/models/opportunistic.pkl", "market_env_model_version_id": "market_env_frozen_v1"},
                    {"trader_type": "explorer", "success": True, "model_path": "/models/explorer.pkl", "market_env_model_version_id": "market_env_frozen_v1"},
                ],
            }
        ),
        encoding="utf-8",
    )
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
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
            "research_run_id": "stable-retry-run",
            "lgbm_weekly_training": {
                "job_id": "weekly_lgbm__task-retry__completed",
                "manifest_path": str(manifest_path),
                "prequential_oos_evidence": {
                    **_valid_prequential_oos_evidence(),
                    "evidence_id": "stable-retry-run__prequential_oos",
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
    assert (
        _manifest_has_required_market_env_bindings(
            {"models": [model]},
            expected_model_version_id="market-env-v2",
            target_trader_types=["trend"],
        )
        is False
    )


def test_execute_lgbm_weekly_training_completes_without_promotion_when_prequential_oos_fails(
    tmp_path,
    monkeypatch,
    allow_price_contract_transition,
) -> None:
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


def test_execute_lgbm_weekly_training_runs_supervised_style_fit_shadow_hook(tmp_path, monkeypatch, allow_price_contract_transition) -> None:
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
                    "style_fit_shadow_status": "supervised_shadow_trained",
                    "style_fit_shadow_refreshed_at": "2026-03-24T11:05:00+08:00",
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
                {"trader_type": "stable", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "trend", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "opportunistic", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "explorer", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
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
                "formal_use_allowed": False,
            },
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
    assert meta["style_fit_shadow_version_id"] == "supervised_shadow::selector_prev"
    assert meta["style_fit_shadow_status"] == "supervised_shadow_trained"
    assert meta["style_fit_shadow_refreshed_at"] == "2026-03-24T11:05:00+08:00"
    assert style_fit_shadow_maintenance.get("status") == "research_challenger_trained_incumbent_kept"
    assert style_fit_shadow_maintenance.get("research_challenger_produced") is True
    assert style_fit_shadow_maintenance.get("incumbent_kept") is True
    assert shadow_train_captured["selector_version_id"] == "lgbm_ranker__2026-03-25__job123"
    candidate_root = tmp_path / "runtime_data" / "research" / "style_fit_weekly_candidates" / "weekly_lgbm__task-4__job123"
    assert shadow_train_captured["training_as_of_date"] == "2026-03-25"
    assert shadow_train_captured["model_dir"] == candidate_root
    assert shadow_train_captured["artifact_dir"] == candidate_root
    prev_meta = shadow_train_captured["previous_registry_metadata"]
    assert isinstance(prev_meta, dict)
    assert prev_meta["style_fit_shadow_version_id"] == "supervised_shadow::selector_prev"
    captured_manifest = captured_auto_promote["manifest"]
    assert isinstance(captured_manifest, Mapping)
    assert captured_manifest["style_fit_shadow_version_id"] == "supervised_shadow::selector_prev"
    saved_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert saved_manifest["style_fit_source_mode"] == "supervised"
    assert saved_manifest["style_fit_shadow_version_id"] == "supervised_shadow::selector_prev"
    assert saved_manifest["style_fit_shadow_status"] == "supervised_shadow_trained"
    assert saved_manifest["style_fit_shadow_refreshed_at"] == "2026-03-24T11:05:00+08:00"


def test_execute_lgbm_weekly_training_keeps_candidate_context_separate_from_incumbent_shadow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_price_contract_transition: None,
) -> None:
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
                    **_incumbent_style_fit_metadata(),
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
            "label_version_by_trader": {
                "stable": "candidate_stable_h12",
                "trend": "candidate_trend_h10",
                "opportunistic": "candidate_opportunistic_h5",
                "explorer": "candidate_explorer_h5",
            },
            "models": [
                {"trader_type": "stable", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "trend", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "opportunistic", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "explorer", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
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
                "training_context_source": "selector_manifest",
                "formal_use_allowed": False,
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
    assert prev_meta["style_fit_shadow_version_id"] == "supervised_shadow::selector_prev"
    assert prev_meta["label_version_by_trader"] == {
        "stable": "label_v7_industry_neutral_stable_compounding_quality_floor_v1_h12",
        "trend": "label_v7_trend_retention_v2_h10",
        "opportunistic": "label_v7_industry_neutral_asymmetric_offense_v2_h5",
        "explorer": "label_v7_industry_neutral_explorer_repair_horizon_confirmation_v1_h5",
    }
    assert prev_meta["feature_scope_by_trader"] == {
        "stable": "shared_scope_all_traders",
        "trend": "shared_scope_all_traders",
        "opportunistic": "opportunistic_v11_1_structure_plus_energy_v1",
        "explorer": "explorer_v11_1_structure_plus_energy_v1",
    }
    assert prev_meta["selector_model_matrix_by_trader"] == {
        "stable": {"model_path": "stable.pkl"},
        "trend": {"model_path": "trend.pkl"},
        "opportunistic": {"model_path": "opportunistic.pkl"},
        "explorer": {"model_path": "explorer.pkl"},
    }
    assert prev_meta["targeted_adopt_trader_types"] == ["stable"]
    selector_manifest = shadow_train_captured["selector_manifest"]
    assert isinstance(selector_manifest, dict)
    assert selector_manifest["label_version_by_trader"] == {
        "stable": "candidate_stable_h12",
        "trend": "candidate_trend_h10",
        "opportunistic": "candidate_opportunistic_h5",
        "explorer": "candidate_explorer_h5",
    }
    weekly_training = _require_json_dict(task.metadata["lgbm_weekly_training"])
    style_fit_shadow_maintenance = _require_json_dict(weekly_training.get("style_fit_shadow_maintenance"))
    assert style_fit_shadow_maintenance.get("training_context_source") == "selector_manifest"
    assert style_fit_shadow_maintenance.get("status") == "research_challenger_trained_incumbent_kept"
    assert weekly_training.get("style_fit_shadow_version_id") == "supervised_shadow::selector_prev"


@pytest.mark.parametrize("shadow_failure_mode", ["returned", "raised"])
def test_execute_lgbm_weekly_training_keeps_previous_shadow_metadata_when_retrain_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    shadow_failure_mode: str,
    allow_price_contract_transition: None,
) -> None:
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
    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda **kwargs: _RegistryStub(),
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
                {"trader_type": "stable", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "trend", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "opportunistic", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "explorer", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
            ],
        }

    monkeypatch.setattr(
        "zservices.training.lgbm_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )

    def _fake_shadow_train(**kwargs: object) -> dict[str, object]:  # noqa: ARG001
        if shadow_failure_mode == "raised":
            raise ValueError("research_style_fit_fixture_failure")
        return {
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
            "maintenance": {
                "status": "stale_previous_version_kept",
                "formal_use_allowed": False,
            },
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
        task_id="task-5",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={},
    )

    assert _Host()._execute_lgbm_weekly_training(task, "trace-5") is True
    meta = _require_json_dict(task.metadata["lgbm_weekly_training"])
    style_fit_shadow_maintenance = _require_json_dict(meta.get("style_fit_shadow_maintenance"))
    assert meta["style_fit_source_mode"] == "supervised"
    assert meta["style_fit_shadow_status"] == "supervised_shadow_trained"
    assert meta["style_fit_shadow_refreshed_at"] == "2026-03-24T11:05:00+08:00"
    assert style_fit_shadow_maintenance.get("status") == "research_challenger_failed_incumbent_kept"
    expected_training_status = "style_fit_research_training_exception" if shadow_failure_mode == "raised" else "stale_previous_version_kept"
    assert style_fit_shadow_maintenance.get("candidate_training_status") == expected_training_status
    assert style_fit_shadow_maintenance.get("research_challenger_produced") is False
    assert style_fit_shadow_maintenance.get("incumbent_kept") is True
    captured_manifest = captured_auto_promote["manifest"]
    assert isinstance(captured_manifest, Mapping)
    assert captured_manifest["style_fit_shadow_version_id"] == "supervised_shadow::selector_prev"
    saved_manifest = _require_json_dict(json.loads(manifest_path.read_text(encoding="utf-8")))
    assert saved_manifest["style_fit_shadow_status"] == "supervised_shadow_trained"


def test_execute_stock_behavior_weekly_prepare_uses_default_lookback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_price_contract_transition: None,
) -> None:
    module_path = "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training"
    monkeypatch.setattr(f"{module_path}.get_path_manager", lambda: _PathManagerStub(tmp_path))
    manifest_path = tmp_path / "runtime_data" / "stock_selection_lgbm_ranker" / "demo.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps({"status": "completed"}), encoding="utf-8")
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
    monkeypatch.setattr(
        f"{module_path}._build_per_trader_prequential_oos_evidence",
        lambda **kwargs: _valid_prequential_oos_evidence(),
    )

    def _fake_train(**kwargs: object) -> dict[str, object]:
        return {
            "success": True,
            "version_id": "lgbm_ranker__2026-03-25__job-default",
            "manifest_path": manifest_path.as_posix(),
            "models": [
                {"trader_type": "stable", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "trend", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "opportunistic", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
                {"trader_type": "explorer", "success": True, "market_env_model_version_id": kwargs["market_env_model_version_id"]},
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


def test_execute_lgbm_weekly_training_keeps_invalid_lookback_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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


def test_research_only_oos_body_write_error_is_not_reported_as_lease_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import contextmanager

    from zservices.data import trad_data_snapshot_runtime
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules import (
        scheduler_training_mixin_lgbm_weekly_training as training_module,
    )

    @contextmanager
    def _lease(**_kwargs: object):
        yield {"status": "active"}

    def _write_failure(**_kwargs: object) -> bool:
        raise PermissionError("checkpoint_replace_denied")

    monkeypatch.setattr(trad_data_snapshot_runtime, "hold_unified_snapshot_read_lease", _lease)
    monkeypatch.setattr(
        training_module,
        "_execute_research_only_lgbm_oos_locked",
        _write_failure,
    )
    task = DataUpdateTask(
        task_id="research-oos-write-failure",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={"execution_lane": "research_iofast"},
    )

    with pytest.raises(PermissionError, match="checkpoint_replace_denied"):
        training_module._execute_research_only_lgbm_oos(
            task=task,
            runtime_dir=tmp_path,
            model_dir=tmp_path / "models",
            trace_id="write-failure",
            build_evidence=object(),
            registry=object(),
            required_traders=[],
        )

    assert task.error_message is None


def test_research_only_oos_lease_acquisition_error_keeps_lease_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import contextmanager

    from zservices.data import trad_data_snapshot_runtime
    from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules import (
        scheduler_training_mixin_lgbm_weekly_training as training_module,
    )

    @contextmanager
    def _unavailable_lease(**_kwargs: object):
        raise RuntimeError("snapshot_refresh_busy_before_reader_start")
        yield {"status": "unavailable"}

    monkeypatch.setattr(
        trad_data_snapshot_runtime,
        "hold_unified_snapshot_read_lease",
        _unavailable_lease,
    )
    task = DataUpdateTask(
        task_id="research-oos-lease-failure",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={"execution_lane": "research_iofast"},
    )

    assert training_module._execute_research_only_lgbm_oos(
        task=task,
        runtime_dir=tmp_path,
        model_dir=tmp_path / "models",
        trace_id="lease-failure",
        build_evidence=object(),
        registry=object(),
        required_traders=[],
    ) is False
    assert task.error_message == (
        "research_only_oos_snapshot_read_lease_unavailable:"
        "snapshot_refresh_busy_before_reader_start"
    )
