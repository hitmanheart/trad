"""
文件路径：tests/unit/zservices/training/test_lgbm_fix_lgbm_2_runtime.py
文件名：test_lgbm_fix_lgbm_2_runtime.py
文件职责：验证 fix-lgbm-2 的窗口参数、训练 profile 留痕与样本权重不会回退。
"""

from __future__ import annotations

import errno
import hashlib
import json
import pickle
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import lightgbm.sklearn as lightgbm_sklearn
import numpy as np
import pandas as pd
import pytest

_MARKET_PROBABILITY_TEST_FEATURES = (
    "market_env_prob_high_volatility",
    "market_env_prob_low_volatility",
    "market_env_prob_trend_up",
    "market_env_prob_trend_down",
    "market_env_prob_neutral",
    "market_env_probability_top2_margin",
)


def _promotion_test_diagnostics(
    *,
    horizon_key: str,
    future_return: float,
    future_excess: float,
    count: int = 40,
    groups: int = 5,
) -> dict[str, object]:
    return {
        "test": {
            "promotion_metric": {
                "selection_policy": "pred_topk_vs_equal_weight_group_mean",
                "topk": 20,
                "by_horizon": {
                    horizon_key: {
                        "future_return_mean": future_return,
                        "future_excess_return_vs_equal_weight_mean": future_excess,
                        "future_return_count": count,
                        "valid_group_count": groups,
                    }
                },
            }
        }
    }


def test_prequential_oos_checkpoint_result_requires_complete_existing_artifacts(tmp_path: Path) -> None:
    from zservices.training.lgbm_training_runtime import (
        _prequential_oos_checkpoint_result,
        _prequential_oos_write_checkpoint,
    )

    result_path = tmp_path / "result.json"
    result = {"success": True, "job_id": "phase_a", "models": []}
    _prequential_oos_write_checkpoint(result_path, result)
    phase = {
        "success": True,
        "completed": True,
        "result_path": str(result_path),
        "artifact_paths": [str(result_path)],
    }
    assert _prequential_oos_checkpoint_result(phase, expected_job_id="phase_a") == result
    result_path.unlink()
    assert _prequential_oos_checkpoint_result(phase, expected_job_id="phase_a") is None


def test_shared_scan_checkpoint_is_atomic_and_rejects_truncated_payload(tmp_path: Path) -> None:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        _read_shared_scan_checkpoint,
        _write_shared_scan_checkpoint,
    )

    checkpoint_path = tmp_path / "shared_scan.pkl"
    payload = {
        "schema_version": "shared_dataset_scan_checkpoint_v1",
        "next_day_index": 2,
        "path_names": ["20260101_stock_daily.csv", "20260102_stock_daily.csv"],
        "states": {},
        "parts_by_trader": {},
        "stats_by_trader": {},
    }
    _write_shared_scan_checkpoint(checkpoint_path, payload)
    assert _read_shared_scan_checkpoint(checkpoint_path) == payload
    checkpoint_path.write_bytes(b"truncated")
    assert _read_shared_scan_checkpoint(checkpoint_path) is None


def test_shared_scan_checkpoint_retries_transient_replace_permission_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        _read_shared_scan_checkpoint,
        _write_shared_scan_checkpoint,
    )

    checkpoint_path = tmp_path / "shared_scan.pkl"
    original_payload = {"next_day_index": 1}
    replacement_payload = {"next_day_index": 2}
    _write_shared_scan_checkpoint(checkpoint_path, original_payload)
    original_replace = Path.replace
    attempts = 0

    def _replace_with_one_transient_failure(source: Path, target: Path) -> Path:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise PermissionError("temporary Windows file lock")
        return original_replace(source, target)

    monkeypatch.setattr(Path, "replace", _replace_with_one_transient_failure)
    _write_shared_scan_checkpoint(checkpoint_path, replacement_payload)

    assert attempts == 2
    assert _read_shared_scan_checkpoint(checkpoint_path) == replacement_payload
    assert list(tmp_path.glob(".shared_scan.pkl.*.tmp")) == []


def test_snapshot_generation_marker_is_explicit_and_fail_closed(tmp_path: Path) -> None:
    from zservices.data.trad_data_snapshot_runtime import read_snapshot_generation_marker

    assert read_snapshot_generation_marker(unified_root=tmp_path)["status"] == "missing"
    marker = tmp_path / ".trad_snapshot_generation.json"
    marker.write_text(
        json.dumps(
            {
                "schema_version": "trad_data_snapshot_generation_v1",
                "status": "ready",
                "generation_id": "generation_a",
                "required_end_ymd": "20261026",
            }
        ),
        encoding="utf-8",
    )
    assert read_snapshot_generation_marker(unified_root=tmp_path) == {
        "status": "ready",
        "schema_version": "trad_data_snapshot_generation_v1",
        "generation_id": "generation_a",
        "required_end_ymd": "20261026",
    }


def test_prequential_shared_scan_checkpoint_is_evidence_scoped_and_stable(tmp_path: Path) -> None:
    from zservices.training.lgbm_training_runtime import (
        _prequential_oos_shared_scan_checkpoint_path,
    )

    first = _prequential_oos_shared_scan_checkpoint_path(
        evidence_root=tmp_path / "run_a",
        phase_id="fold:1:incumbent",
    )
    assert first == _prequential_oos_shared_scan_checkpoint_path(
        evidence_root=tmp_path / "run_a",
        phase_id="fold:1:incumbent",
    )
    assert first != _prequential_oos_shared_scan_checkpoint_path(
        evidence_root=tmp_path / "run_a",
        phase_id="fold:1:candidate",
    )
    assert first != _prequential_oos_shared_scan_checkpoint_path(
        evidence_root=tmp_path / "run_b",
        phase_id="fold:1:incumbent",
    )
    assert first.parent.parent == tmp_path / "run_a" / "checkpoints"
    assert first.name == "shared_dataset_checkpoint.pkl"


def test_prequential_run_checkpoint_is_scoped_to_snapshot_generation(tmp_path: Path) -> None:
    from zservices.training.lgbm_training_runtime import (
        _prequential_oos_run_checkpoint_path,
    )

    first = _prequential_oos_run_checkpoint_path(
        evidence_root=tmp_path,
        snapshot_generation={
            "status": "ready",
            "schema_version": "trad_data_snapshot_generation_v1",
            "generation_id": "generation_a",
        },
    )
    assert first.name.startswith("run_state__snapshot_")
    assert first != _prequential_oos_run_checkpoint_path(
        evidence_root=tmp_path,
        snapshot_generation={
            "status": "ready",
            "schema_version": "trad_data_snapshot_generation_v1",
            "generation_id": "generation_b",
        },
    )
    with pytest.raises(ValueError, match="snapshot_generation_unavailable"):
        _prequential_oos_run_checkpoint_path(
            evidence_root=tmp_path,
            snapshot_generation={"status": "missing"},
        )


def test_prequential_metric_uses_trader_business_horizon_not_model_fallback() -> None:
    from zservices.training.lgbm_training_runtime import (
        _prequential_missing_test_metric_reasons,
        _prequential_test_metric_by_trader,
    )

    diagnostics = _promotion_test_diagnostics(
        horizon_key="5d",
        future_return=-0.03,
        future_excess=-0.02,
    )
    test_diagnostics = _require_dict(diagnostics["test"])
    promotion_metric = _require_dict(test_diagnostics["promotion_metric"])
    by_horizon = _require_dict(promotion_metric["by_horizon"])
    by_horizon["20d"] = {
        "future_return_mean": 0.06,
        "future_excess_return_vs_equal_weight_mean": 0.04,
        "future_return_count": 40,
        "valid_group_count": 5,
        "positive_rate": 0.65,
        "q10_return": -0.08,
        "max_loss": -0.15,
        "avg_max_drawdown": 0.12,
        "worst_max_drawdown": 0.25,
        "turnover_rate": 0.4,
        "coverage_ratio": 1.0,
    }
    result = {
        "models": [
            {
                "trader_type": "explorer",
                "success": True,
                "horizon_days": 5,
                "future_return_diagnostics": diagnostics,
            }
        ]
    }

    metrics = _prequential_test_metric_by_trader(result)
    explorer = _require_dict(metrics["explorer"])
    assert explorer["model_horizon_days"] == 5
    assert explorer["horizon_days"] == 20
    assert explorer["future_return_mean"] == pytest.approx(0.06)
    assert explorer["q10_return"] == pytest.approx(-0.08)
    assert explorer["avg_max_drawdown"] == pytest.approx(0.12)
    assert explorer["turnover_rate"] == pytest.approx(0.4)
    assert (
        _prequential_missing_test_metric_reasons(
            result,
            trader_types=("explorer",),
        )
        == {}
    )


def test_prequential_recipe_preserves_legacy_feature_scope_alias() -> None:
    from zservices.training.lgbm_training_runtime import (
        _prequential_recipe_from_snapshot,
    )

    recipe = _prequential_recipe_from_snapshot(
        {
            "feature_scope_by_trader": {
                "opportunistic": "opportunistic_v11_1_structure_plus_energy_v1"
            }
        }
    )

    assert recipe["feature_scope_spec_by_trader"] == {
        "opportunistic": "opportunistic_v11_1_structure_plus_energy_v1"
    }


def test_future_return_diagnostics_keeps_breadth_separate_from_promotion_top20() -> None:
    from zservices.training.lgbm_training_runtime import _compute_ranker_future_return_diagnostics

    scores = np.tile(np.arange(50, 0, -1, dtype=float), 2)
    future_returns = np.asarray([0.10] * 10 + [-0.10] * 10 + [0.0] * 30, dtype=float)

    drawdowns = np.asarray([0.20] * 10 + [0.10] * 10 + [0.05] * 30, dtype=float)
    symbols_day_1 = [f"S{idx:03d}" for idx in range(50)]
    symbols_day_2 = [f"S{idx:03d}" for idx in range(10, 60)]
    diagnostics = _compute_ranker_future_return_diagnostics(
        scores=scores,
        group_sizes=[50, 50],
        future_return_parts={"5d": [future_returns, future_returns]},
        future_max_drawdown_parts={"5d": [drawdowns, drawdowns]},
        group_symbols_parts=[symbols_day_1, symbols_day_2],
    )

    assert _require_dict(diagnostics["5d"])["future_return_mean"] == pytest.approx(0.10)
    promotion = _require_dict(diagnostics["promotion_metric"])
    assert promotion["topk"] == 20
    promotion_h5 = _require_dict(_require_dict(promotion["by_horizon"])["5d"])
    assert promotion_h5["future_return_mean"] == pytest.approx(0.0)
    assert promotion_h5["future_return_count"] == 40
    assert promotion_h5["positive_rate"] == pytest.approx(0.5)
    assert promotion_h5["q10_return"] == pytest.approx(-0.1)
    assert promotion_h5["max_loss"] == pytest.approx(-0.1)
    assert promotion_h5["avg_max_drawdown"] == pytest.approx(0.15)
    assert promotion_h5["worst_max_drawdown"] == pytest.approx(0.2)
    assert promotion_h5["drawdown_count"] == 40
    assert promotion_h5["turnover_rate"] == pytest.approx(0.5)
    assert promotion_h5["turnover_transition_count"] == 1
    assert promotion_h5["coverage_ratio"] == pytest.approx(1.0)


def _set_market_probability_state(
    arr: np.ndarray,
    feature_cols: list[str],
    *,
    env: float,
    conf: float,
    risk: float,
    trend: float,
) -> None:
    for name in _MARKET_PROBABILITY_TEST_FEATURES:
        assert name in feature_cols
    up_prob = 0.70 if float(trend) >= 0.0 and float(env) < 3.0 else 0.05
    down_prob = 0.70 if float(trend) < 0.0 or float(env) >= 3.0 else 0.05
    high_vol_prob = 0.20 if float(risk) >= 3.0 else 0.05
    low_vol_prob = 0.20 if float(risk) < 3.0 else 0.05
    neutral_prob = 0.05
    scale = max(0.20, min(1.0, float(conf)))
    values = {
        "market_env_prob_high_volatility": high_vol_prob,
        "market_env_prob_low_volatility": low_vol_prob,
        "market_env_prob_trend_up": up_prob * scale,
        "market_env_prob_trend_down": down_prob * scale,
        "market_env_prob_neutral": neutral_prob,
        "market_env_probability_top2_margin": 0.45 * scale,
    }
    for name, value in values.items():
        arr[:, feature_cols.index(name)] = float(value)


class _PickleableDummyRanker:
    last_fit_kwargs: dict[str, object] = {}
    last_init_kwargs: dict[str, object] = {}
    fit_calls: list[dict[str, object]] = []

    def __init__(self, *args, **kwargs):  # noqa: ANN002, ANN003
        _PickleableDummyRanker.last_init_kwargs = dict(kwargs)
        self.evals_result_ = {"valid_0": {"ndcg@10": [0.66]}}

    def fit(self, *args, **kwargs):  # noqa: ANN002, ANN003
        _PickleableDummyRanker.last_fit_kwargs = dict(kwargs)
        _PickleableDummyRanker.fit_calls.append(
            {
                "row_count": int(len(args[0])) if args else 0,
                "group_count": int(len(kwargs.get("group") or [])),
                "has_eval_set": bool(kwargs.get("eval_set")),
            }
        )
        return self

    def predict(self, X):  # noqa: N803
        return np.arange(len(X), dtype=float)


def _require_str_list(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return value


@pytest.fixture(autouse=True)
def _bind_prequential_market_env_facts_for_unit_tests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep runtime tests isolated while exercising the explicit PIT contract."""
    from zservices.training import lgbm_training_runtime as runtime_mod

    dates = pd.date_range("2024-01-01", "2026-12-31", freq="D", name="trade_date")
    frame = pd.DataFrame(
        {"market_env_model_version_id": ["market_env_frozen_v1"] * len(dates)},
        index=dates,
    )
    identity: dict[str, object] = {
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
        "required_trading_date_count": len(dates),
        "covered_required_trading_date_count": len(dates),
        "content_sha256": hashlib.sha256(
            frame.to_csv(
                index=True,
                date_format="%Y-%m-%d",
                float_format="%.17g",
                lineterminator="\n",
            ).encode("utf-8")
        ).hexdigest(),
    }

    def _fake_prepare(**kwargs: object):
        del kwargs
        return runtime_mod.PrequentialMarketEnvInputBinding(
            frame=frame.copy(deep=True),
            identity=dict(identity),
        ), {"status": "ready", **identity}

    monkeypatch.setattr(
        runtime_mod,
        "prepare_prequential_oos_market_env_input_binding",
        _fake_prepare,
    )
    marker_path = runtime_mod.get_path_manager().get_data_dir() / ".trad_snapshot_generation.json"
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    marker_path.write_text(
        json.dumps(
            {
                "schema_version": "trad_data_snapshot_generation_v1",
                "status": "ready",
                "generation_id": "unit_test_generation",
                "required_end_ymd": "20261231",
            }
        ),
        encoding="utf-8",
    )


def _require_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


def _require_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _require_dict_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_dict(item) for item in value]


def _require_array(value: object) -> np.ndarray:
    assert isinstance(value, np.ndarray)
    return value


def _prepare_lgbm_runtime_dirs(tmp_path: Path) -> tuple[Path, Path]:
    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    return runtime_dir, model_dir


def _install_dummy_lightgbm(monkeypatch) -> None:
    _PickleableDummyRanker.last_fit_kwargs = {}
    _PickleableDummyRanker.last_init_kwargs = {}
    _PickleableDummyRanker.fit_calls = []
    monkeypatch.setattr(lightgbm_sklearn, "LGBMRanker", _PickleableDummyRanker)


def _use_real_feature_supply_registry(*, monkeypatch, feature_reg) -> None:
    original = feature_reg.get_stock_selection_feature_supply_registry
    monkeypatch.setattr(
        feature_reg,
        "get_stock_selection_feature_supply_registry",
        lambda **kwargs: original(**kwargs),
    )


def _patch_lgbm_runtime_defaults(
    *,
    monkeypatch,
    tmp_path: Path,
    feature_reg,
    runtime_mod,
    stock_behavior_runtime=None,
    dataset_service=None,
    label_spec: dict[str, object] | None = None,
) -> None:
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(tmp_path / "local_cache_root"))
    _install_dummy_lightgbm(monkeypatch)
    _use_real_feature_supply_registry(monkeypatch=monkeypatch, feature_reg=feature_reg)
    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    if label_spec is not None:
        monkeypatch.setattr(runtime_mod, "get_default_lgbm_ranker_label_spec", lambda **kwargs: dict(label_spec))
    if stock_behavior_runtime is not None:
        monkeypatch.setattr(
            stock_behavior_runtime,
            "ensure_stock_behavior_range_ready",
            lambda **kwargs: {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0},
        )
    if dataset_service is not None:
        monkeypatch.setattr(
            dataset_service,
            "evaluate_new_feature_coverage_gate",
            lambda **kwargs: {"passed": True, "failing_features": [], "min_non_nan_ratio": 0.5},
        )


def test_resolve_lgbm_train_window_uses_formal_six_month_recipe() -> None:
    from zservices.training.lgbm_training_runtime import _resolve_lgbm_train_window

    out = _resolve_lgbm_train_window(
        max_month=202603,
        max_date_yyyymmdd="20260320",
        train_window_months=6,
        val_window_months=1,
        test_window_months=1,
    )

    assert out["train_month_start"] == 202510
    assert out["train_month_end"] == 202601
    assert out["val_month_start"] == 202602
    assert out["val_month_end"] == 202602
    assert out["test_month_start"] == 202603
    assert out["test_month_end"] == 202603
    assert out["start_yyyymmdd"] == "20251001"


def test_exact_split_date_ranges_replace_month_window_dates() -> None:
    from zservices.training.lgbm_training_runtime import (
        _apply_exact_split_date_ranges_to_window,
        _normalize_exact_split_date_ranges,
        _resolve_lgbm_train_window,
    )

    exact_ranges = _normalize_exact_split_date_ranges(
        {
            "train": {"start": "2026-01-02", "end": "2026-06-30"},
            "val": {"start": "2026-07-01", "end": "2026-07-03"},
            "test": {"start": "2026-07-06", "end": "2026-07-10"},
        }
    )
    out = _apply_exact_split_date_ranges_to_window(
        window_cfg=_resolve_lgbm_train_window(
            max_month=202607,
            max_date_yyyymmdd="20260720",
            train_window_months=6,
            val_window_months=0,
            test_window_months=0,
        ),
        exact_split_date_ranges=exact_ranges,
    )

    assert out["train_month_start"] == 202601
    assert out["train_month_end"] == 202606
    assert out["val_month_start"] == 202607
    assert out["test_month_end"] == 202607
    assert out["start_yyyymmdd"] == "20260102"
    assert out["end_yyyymmdd"] == "20260720"


def test_exact_split_date_ranges_reject_missing_or_nonsequential_sections() -> None:
    from zservices.training.lgbm_training_runtime import (
        _apply_exact_split_date_ranges_to_window,
        _normalize_exact_split_date_ranges,
        _resolve_lgbm_train_window,
    )

    with pytest.raises(ValueError, match="require_train_val_test_start_end"):
        _normalize_exact_split_date_ranges({"train": {"start": "2026-01-02", "end": "2026-06-30"}})
    with pytest.raises(ValueError, match="must_be_strictly_ordered"):
        _normalize_exact_split_date_ranges(
            {
                "train": {"start": "2026-01-02", "end": "2026-06-30"},
                "val": {"start": "2026-06-30", "end": "2026-07-03"},
                "test": {"start": "2026-07-06", "end": "2026-07-10"},
            }
        )

    fact_cache_seed_ranges = _normalize_exact_split_date_ranges(
        {
            "train": {"start": "2026-01-02", "end": "2026-06-30"},
            "val": {"start": "2026-06-15", "end": "2026-07-03"},
            "test": {"start": "2026-06-29", "end": "2026-07-10"},
        },
        allow_overlapping_for_fact_cache_seed=True,
    )
    assert fact_cache_seed_ranges["train"]["end"] == "2026-06-30"
    fact_cache_seed_window = _apply_exact_split_date_ranges_to_window(
        window_cfg=_resolve_lgbm_train_window(
            max_month=202607,
            max_date_yyyymmdd="20260720",
            train_window_months=6,
            val_window_months=1,
            test_window_months=1,
        ),
        exact_split_date_ranges=fact_cache_seed_ranges,
        allow_overlapping_for_fact_cache_seed=True,
    )
    assert fact_cache_seed_window["start_yyyymmdd"] == "20260102"


def test_exact_prequential_split_does_not_repeat_fold_embargo_in_dataset() -> None:
    from zservices.training.lgbm_training_runtime import _resolve_dataset_embargo_trading_days

    exact_ranges = {
        "train": {"start": "2026-01-02", "end": "2026-06-30"},
        "val": {"start": "2026-07-15", "end": "2026-07-21"},
        "test": {"start": "2026-08-10", "end": "2026-08-14"},
    }

    assert (
        _resolve_dataset_embargo_trading_days(
            embargo_days=13,
            exact_split_date_ranges=exact_ranges,
        )
        == 0
    )
    assert (
        _resolve_dataset_embargo_trading_days(
            embargo_days=13,
            exact_split_date_ranges={},
        )
        == 13
    )


def test_post_oos_deployment_split_uses_only_latest_mature_contiguous_window() -> None:
    from zservices.training.lgbm_training_runtime import build_post_oos_deployment_split_ranges

    trading_days: list[str] = []
    cursor = date(2025, 12, 1)
    while cursor <= date(2026, 7, 17):
        if cursor.weekday() < 5:
            trading_days.append(cursor.isoformat())
        cursor += timedelta(days=1)

    out = build_post_oos_deployment_split_ranges(
        trading_days=trading_days,
        label_lookahead_trading_days=11,
        train_window_months=6,
        validation_trading_days=5,
        test_trading_days=5,
    )

    # The final 11 dates are not label-mature and must never reach deployment.
    assert out == {
        "train": {"start": "2025-12-26", "end": "2026-06-18"},
        "val": {"start": "2026-06-19", "end": "2026-06-25"},
        "test": {"start": "2026-06-26", "end": "2026-07-02"},
    }


def test_post_oos_deployment_split_rejects_insufficient_mature_history() -> None:
    from zservices.training.lgbm_training_runtime import build_post_oos_deployment_split_ranges

    with pytest.raises(ValueError, match="post_oos_deployment_split_insufficient_mature_calendar"):
        build_post_oos_deployment_split_ranges(
            trading_days=["2026-07-13", "2026-07-14", "2026-07-15"],
            label_lookahead_trading_days=1,
            train_window_months=6,
            validation_trading_days=1,
            test_trading_days=1,
        )


def test_prequential_weekly_fold_plan_uses_last_actual_trading_day() -> None:
    from zservices.training.lgbm_training_runtime import _build_prequential_weekly_fold_plan

    trading_days = [
        "2026-05-25",
        "2026-05-26",
        "2026-05-27",
        "2026-05-28",
        "2026-05-29",
        "2026-06-01",
        "2026-06-02",
        "2026-06-03",
        "2026-06-04",
        "2026-06-05",
        "2026-06-08",
        "2026-06-09",
        "2026-06-10",
        "2026-06-11",
        "2026-06-12",
        "2026-06-15",
        "2026-06-16",
        "2026-06-17",
        "2026-06-18",
        "2026-06-22",
        "2026-06-23",
        "2026-06-24",
        "2026-06-25",
        "2026-06-26",
        "2026-06-29",
        "2026-06-30",
        "2026-07-01",
        "2026-07-02",
        "2026-07-03",
        "2026-07-06",
        "2026-07-07",
        "2026-07-08",
        "2026-07-09",
        "2026-07-10",
    ]

    folds = _build_prequential_weekly_fold_plan(
        trading_days=trading_days,
        label_lookahead_trading_days=1,
        train_window_months=1,
        validation_trading_days=2,
        fold_count=4,
    )

    assert [fold["test_week"]["end"] for fold in folds] == [
        "2026-06-12",
        "2026-06-18",
        "2026-06-26",
        "2026-07-03",
    ]
    assert folds[1]["test_week"]["trading_days"][-1] == "2026-06-18"
    assert folds[-1]["label_mature_cutoff"] == "2026-07-09"
    assert folds[0]["embargo_trading_days"] == 1
    assert folds[0]["exact_split_date_ranges"] == {
        "train": {"start": "2026-05-25", "end": "2026-06-01"},
        "val": {"start": "2026-06-03", "end": "2026-06-04"},
        "test": {"start": "2026-06-08", "end": "2026-06-12"},
    }


def test_prequential_weekly_fold_plan_keeps_full_train_window_after_long_label_embargo() -> None:
    from zservices.training.lgbm_training_runtime import (
        _build_prequential_weekly_fold_plan,
        _shift_calendar_months,
    )

    trading_days: list[str] = []
    cursor = date(2024, 1, 2)
    while cursor <= date(2026, 7, 22):
        if cursor.weekday() < 5:
            trading_days.append(cursor.isoformat())
        cursor += timedelta(days=1)

    folds = _build_prequential_weekly_fold_plan(
        trading_days=trading_days,
        label_lookahead_trading_days=61,
        train_window_months=6,
        validation_trading_days=5,
        fold_count=4,
    )

    assert len(folds) == 4
    for fold in folds:
        split = fold["exact_split_date_ranges"]
        train = split["train"]
        val = split["val"]
        test = split["test"]
        assert (
            train["start"]
            == _shift_calendar_months(
                date.fromisoformat(train["end"]),
                -6,
            ).isoformat()
        )
        assert train["end"] < val["start"] < test["start"]


def test_prequential_market_env_shadow_binding_is_explicit_and_research_scoped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.undo()
    from zservices.market_env import daily_facts_runtime
    from zservices.training import lgbm_training_runtime as runtime_mod

    trading_days = [value.strftime("%Y-%m-%d") for value in pd.bdate_range("2024-12-30", "2026-02-02")]
    split_ranges = {
        "train": {"start": "2025-01-02", "end": "2025-12-05"},
        "val": {"start": "2025-12-08", "end": "2025-12-31"},
        "test": {"start": "2026-01-01", "end": "2026-01-30"},
    }
    fold = {"fold_number": 1, "exact_split_date_ranges": split_ranges}
    monkeypatch.setattr(
        runtime_mod,
        "_build_prequential_weekly_oos_fold_context",
        lambda **kwargs: ([fold], [fold], {}, "20250102"),
    )
    frame_dates = pd.date_range("2024-12-30", "2026-02-02", freq="D", name="trade_date")
    frame = pd.DataFrame(
        {"market_env_model_version_id": ["shadow_market_env_test"] * len(frame_dates)},
        index=frame_dates,
    )
    captured: dict[str, object] = {}

    def _build_shadow_facts(**kwargs: object) -> tuple[pd.DataFrame, dict[str, object]]:
        captured.update(kwargs)
        return frame.copy(deep=True), {
            "status": "ready",
            "model_source_scope": "research_only_shadow",
            "model_version_id": "shadow_market_env_test",
            "model_fit_end_date": "2025-12-05",
            "model_feature_profile": "index_core_v5",
            "shadow_manifest_sha256": "a" * 64,
            "shadow_model_sha256": "b" * 64,
            "source_index_sha256": "c" * 64,
        }

    monkeypatch.setattr(
        daily_facts_runtime,
        "build_market_env_daily_facts_frame_for_shadow_manifest",
        _build_shadow_facts,
    )
    monkeypatch.setattr(
        daily_facts_runtime,
        "resolve_market_env_model_context_for_as_of",
        lambda *_args, **_kwargs: pytest.fail("shadow binding must not query formal registry"),
    )

    binding, result = runtime_mod.prepare_prequential_oos_market_env_input_binding(
        trading_days=trading_days,
        label_lookahead_trading_days=[6],
        candidate_recipe={"train_window_months": 6},
        incumbent_recipe={"train_window_months": 6},
        comparison_mode="weekly_refresh_vs_prior_week_hold_v1",
        market_env_source_scope="research_only_shadow",
        market_env_shadow_binding={
            "manifest_path": "runtime_data/stock_selector_prequential_oos/test_run__prequential_oos/market_env_shadow/runs/manifest.json",
            "manifest_sha256": "a" * 64,
            "model_sha256": "b" * 64,
            "index_sha256": "c" * 64,
        },
        evidence_id="test_run__prequential_oos",
    )

    assert binding is not None
    assert result["status"] == "ready"
    assert binding.identity["model_source_scope"] == "research_only_shadow"
    assert binding.identity["shadow_manifest_sha256"] == "a" * 64
    assert binding.identity["shadow_model_sha256"] == "b" * 64
    assert binding.identity["source_index_sha256"] == "c" * 64
    assert captured["pit_cutoff_date"] == "2025-12-05"
    assert captured["as_of_date"] == "2026-02-02"
    assert captured["evidence_id"] == "test_run__prequential_oos"
    assert binding.identity["required_range_end_date"] == "2026-02-02"
    assert binding.identity["facts_range_end_date"] == "2026-02-02"


def test_stock_behavior_preflight_uses_exact_test_end_not_label_maturity_end() -> None:
    from zservices.training.lgbm_training_runtime_ranker_config import (
        _run_lgbm_stock_behavior_preflight_if_needed,
    )

    captured: dict[str, object] = {}

    def _ensure(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {"success": True, "expected_days": 1, "ready_days": 1, "missing_days": 0}

    out = _run_lgbm_stock_behavior_preflight_if_needed(
        job_id="prequential_test",
        as_of_date="2026-04-17",
        total_traders=1,
        total_started_at=0.0,
        feature_scope_tracking={"feature_scope_details_by_trader": {"explorer": {"feature_cols": ["behavior_feature"]}}},
        trader_runtime_specs={"explorer": {"cfg": SimpleNamespace(start_yyyymmdd="20250324", end_yyyymmdd="20260722")}},
        stock_behavior_feature_columns=("behavior_feature",),
        ensure_stock_behavior_range_ready=_ensure,
        allow_refresh=False,
        required_end_date_override="2026-04-17",
    )

    assert out["success"] is True
    assert captured["start_date"] == "20250324"
    assert captured["end_date"] == "20260417"


def test_prequential_weekly_oos_evidence_marks_only_non_degraded_traders_promotion_eligible(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    trading_days: list[str] = []
    cursor = date(2024, 1, 1)
    while cursor <= date(2026, 7, 17):
        if cursor.weekday() < 5:
            trading_days.append(cursor.isoformat())
        cursor += timedelta(days=1)
    traders = ("opportunistic",)
    seen_cache_run_ids: dict[str, str] = {}
    seen_stock_behavior_allow_refresh: dict[str, bool] = {}
    seen_seed_overlap_flags: dict[str, bool] = {}
    seen_market_env_model_version_ids: dict[str, str] = {}
    seen_risk_adjusted_label: dict[str, bool] = {}
    seen_checkpoint_paths: dict[str, str] = {}

    def _fake_train(**kwargs: object) -> dict[str, object]:
        job_id = str(kwargs["job_id"])
        seen_cache_run_ids[job_id] = str(kwargs["shared_dataset_cache_run_id"])
        seen_stock_behavior_allow_refresh[job_id] = bool(kwargs["stock_behavior_allow_refresh"])
        seen_seed_overlap_flags[job_id] = bool(kwargs.get("allow_overlapping_exact_split_ranges_for_fact_cache_seed", False))
        seen_market_env_model_version_ids[job_id] = str(
            kwargs.get("market_env_model_version_id") or ""
        )
        seen_risk_adjusted_label[job_id] = bool(kwargs.get("risk_adjusted_label", False))
        seen_checkpoint_paths[job_id] = str(kwargs.get("shared_dataset_checkpoint_path") or "")
        is_candidate = job_id.endswith("candidate")
        models: list[dict[str, object]] = []
        model_horizons = {"stable": 12, "trend": 10, "opportunistic": 5, "explorer": 5}
        promotion_horizons = {"stable": 12, "trend": 10, "opportunistic": 5, "explorer": 20}
        for trader in traders:
            base = 0.01
            delta = 0.002 if is_candidate else 0.0
            if is_candidate and trader == "explorer":
                delta = -0.002
            diagnostics = _promotion_test_diagnostics(
                horizon_key=f"{promotion_horizons[trader]}d",
                future_return=base + delta,
                future_excess=0.001 + delta,
            )
            promotion_test = _require_dict(diagnostics["test"])
            promotion_metric = _require_dict(promotion_test["promotion_metric"])
            promotion_by_horizon = _require_dict(promotion_metric["by_horizon"])
            promotion_horizon = _require_dict(
                promotion_by_horizon[f"{promotion_horizons[trader]}d"]
            )
            promotion_horizon.update(
                {
                    "positive_rate": 0.6 + delta,
                    "q10_return": -0.1 + delta,
                    "max_loss": -0.2 + delta,
                    "avg_max_drawdown": 0.15 - delta,
                    "worst_max_drawdown": 0.3 - delta,
                    "turnover_rate": 0.5 - delta,
                    "coverage_ratio": 1.0,
                }
            )
            models.append(
                {
                    "trader_type": trader,
                    "success": True,
                    "horizon_days": model_horizons[trader],
                    "future_return_diagnostics": diagnostics,
                }
            )
        return {"success": True, "models": models}

    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_test",
        trading_days=trading_days,
        label_lookahead_trading_days=6,
        candidate_recipe={"train_window_months": 6, "risk_adjusted_label": True},
        incumbent_recipe={"train_window_months": 6},
        trader_types=traders,
        max_date_yyyymmdd="20260717",
        train_runner=_fake_train,
        market_env_model_version_id="market_env_frozen_v1",
    )

    assert evidence["status"] == "passed"
    assert evidence["fold_count"] == 4
    summary = _require_dict(evidence["summary_by_trader"])
    assert float(_require_dict(summary["opportunistic"])["future_return_delta"]) > 0.0
    assert _require_dict(summary["opportunistic"])["fold_win_count"] == 4
    assert _require_dict(_require_dict(summary["opportunistic"])["latest_fold"])["both_not_below_incumbent"] is True
    risk_means = _require_dict(
        _require_dict(summary["opportunistic"])["same_window_diagnostic_means"]
    )
    assert _require_dict(risk_means["avg_max_drawdown"])[
        "candidate_minus_incumbent"
    ] == pytest.approx(-0.002)
    assert evidence["promotion_eligible_traders"] == ["opportunistic"]
    assert evidence["rejected_traders"] == []
    assert evidence["market_env_model_version_id"] == "market_env_frozen_v1"
    fold_rows = evidence["folds"]
    assert isinstance(fold_rows, list)
    assert len(fold_rows) == 4
    cache_run_ids = [str(_require_dict(row)["shared_dataset_cache_run_id"]) for row in fold_rows]
    assert len(set(cache_run_ids)) == 4
    assert all(cache_run_id.startswith("preq_test__fold_") for cache_run_id in cache_run_ids)
    for fold_number, cache_run_id in enumerate(cache_run_ids, start=1):
        prefix = f"preq_test__fold_{fold_number:02d}"
        assert seen_cache_run_ids[f"{prefix}__candidate"] == cache_run_id
        assert seen_cache_run_ids[f"{prefix}__incumbent"] == cache_run_id
        assert seen_stock_behavior_allow_refresh[f"{prefix}__candidate"] is False
        assert seen_stock_behavior_allow_refresh[f"{prefix}__incumbent"] is False
    # Each distinct immutable price/feature semantic is seeded once across all
    # folds. Individual folds retain their exact train/validation/test boundaries.
    seed_run_ids = {
        "incumbent": "preq_test__fact_cache_seed__incumbent",
        "candidate": "preq_test__fact_cache_seed__candidate",
    }
    for seed_run_id in seed_run_ids.values():
        assert seen_cache_run_ids[seed_run_id] == seed_run_id
        assert seen_stock_behavior_allow_refresh[seed_run_id] is False
        assert seen_seed_overlap_flags[seed_run_id] is True
    assert set(seen_market_env_model_version_ids.values()) == {"market_env_frozen_v1"}
    assert seen_risk_adjusted_label[seed_run_ids["incumbent"]] is False
    assert seen_risk_adjusted_label[seed_run_ids["candidate"]] is True
    assert all(
        not enabled
        for job_id, enabled in seen_seed_overlap_flags.items()
        if job_id not in set(seed_run_ids.values())
    )
    assert all(path.endswith("shared_dataset_checkpoint.pkl") for path in seen_checkpoint_paths.values())
    assert len(set(seen_checkpoint_paths.values())) == len(seen_checkpoint_paths)
    seed = _require_dict(evidence["prequential_fact_cache_seed"])
    assert seed["success"] is True
    seed_jobs = [_require_dict(value) for value in _require_list(seed["jobs"])]
    assert {str(value["recipe_role"]): str(value["job_id"]) for value in seed_jobs} == seed_run_ids
    assert all(value["success"] is True for value in seed_jobs)
    expected_seed_start = min(str(_require_dict(_require_dict(row)["candidate_exact_split_date_ranges"])["train"]["start"]) for row in fold_rows)
    assert seed["shared_dataset_source_start"] == expected_seed_start
    assert Path(str(evidence["evidence_path"])).is_file()


def test_prequential_weekly_oos_evidence_marks_absent_test_metrics(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    trading_days: list[str] = []
    cursor = date(2025, 10, 1)
    while cursor <= date(2026, 7, 17):
        if cursor.weekday() < 5:
            trading_days.append(cursor.isoformat())
        cursor += timedelta(days=1)

    def _fake_train(**kwargs: object) -> dict[str, object]:
        del kwargs
        return {
            "success": True,
            "models": [
                {
                    "trader_type": "stable",
                    "success": True,
                    "horizon_days": 5,
                    "future_return_diagnostics": {"val": {"5d": {"future_return_mean": 0.01}}},
                }
            ],
        }

    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_missing_test",
        trading_days=trading_days,
        label_lookahead_trading_days=13,
        candidate_recipe={"train_window_months": 6, "risk_adjusted_label": True},
        incumbent_recipe={"train_window_months": 6},
        trader_types=("stable",),
        max_date_yyyymmdd="20260717",
        train_runner=_fake_train,
    )

    assert evidence["status"] == "failed"
    summary = _require_dict(evidence["summary_by_trader"])
    stable_summary = _require_dict(summary["stable"])
    assert stable_summary["status"] == "missing_test_metrics"
    assert stable_summary["candidate_missing_test_metric_reasons"] == ["missing_test_diagnostics"]
    assert stable_summary["incumbent_missing_test_metric_reasons"] == ["missing_test_diagnostics"]
    first_fold = _require_dict(evidence["folds"][0])
    assert _require_dict(first_fold["candidate_missing_test_metrics_by_trader"])["stable"] == "missing_test_diagnostics"


def test_prequential_weekly_oos_requires_all_four_folds_to_be_comparable(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    trading_days: list[str] = []
    cursor = date(2025, 10, 1)
    while cursor <= date(2026, 7, 17):
        if cursor.weekday() < 5:
            trading_days.append(cursor.isoformat())
        cursor += timedelta(days=1)

    def _fake_train(**kwargs: object) -> dict[str, object]:
        job_id = str(kwargs["job_id"])
        if job_id.endswith("fold_04__candidate"):
            return {"success": True, "models": []}
        is_candidate = job_id.endswith("candidate")
        diagnostics = _promotion_test_diagnostics(
            horizon_key="12d",
            future_return=0.02 if is_candidate else 0.01,
            future_excess=0.01 if is_candidate else 0.0,
        )
        return {
            "success": True,
            "models": [
                {
                    "trader_type": "stable",
                    "success": True,
                    "horizon_days": 12,
                    "future_return_diagnostics": diagnostics,
                }
            ],
        }

    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_incomplete_fold",
        trading_days=trading_days,
        label_lookahead_trading_days=13,
        candidate_recipe={"train_window_months": 6, "risk_adjusted_label": True},
        incumbent_recipe={"train_window_months": 6},
        trader_types=("stable",),
        max_date_yyyymmdd="20260717",
        train_runner=_fake_train,
    )

    assert evidence["status"] == "failed"
    assert evidence["promotion_eligible_traders"] == []
    summary = _require_dict(_require_dict(evidence["summary_by_trader"])["stable"])
    assert summary["status"] == "insufficient_comparable_folds"
    assert summary["fold_count"] == 3
    assert summary["required_fold_count"] == 4
    assert summary["missing_fold_numbers"] == [4]


def test_prequential_weekly_oos_rejects_legacy_top20pct_as_promotion_metric() -> None:
    from zservices.training.lgbm_training_runtime import _prequential_missing_test_metric_reasons

    result = {
        "models": [
            {
                "trader_type": "stable",
                "success": True,
                "horizon_days": 5,
                "future_return_diagnostics": {
                    "test": {
                        "5d": {
                            "future_return_mean": 0.20,
                            "future_excess_return_vs_equal_weight_mean": 0.10,
                        }
                    }
                },
            }
        ]
    }

    reasons = _prequential_missing_test_metric_reasons(result, trader_types=("stable",))

    assert reasons == {"stable": "missing_promotion_topk_metric"}


@pytest.mark.parametrize("failure_mode", ["returned_failure", "filesystem_error"])
def test_prequential_weekly_oos_preserves_fact_cache_seed_error(tmp_path, failure_mode) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    trading_days: list[str] = []
    cursor = date(2025, 10, 1)
    while cursor <= date(2026, 7, 17):
        if cursor.weekday() < 5:
            trading_days.append(cursor.isoformat())
        cursor += timedelta(days=1)

    def _failed_seed(**kwargs: object) -> dict[str, object]:
        assert str(kwargs["job_id"]).endswith("__fact_cache_seed__incumbent")
        if failure_mode == "filesystem_error":
            raise PermissionError("shared_dataset_checkpoint_replace_denied")
        return {"success": False, "error": "seed_dataset_integrity_failed", "models": []}

    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_seed_error",
        trading_days=trading_days,
        label_lookahead_trading_days=13,
        candidate_recipe={"train_window_months": 6, "risk_adjusted_label": True},
        incumbent_recipe={"train_window_months": 6},
        trader_types=("stable",),
        max_date_yyyymmdd="20260717",
        train_runner=_failed_seed,
    )

    assert evidence["status"] == "blocked"
    assert evidence["reason"] == "prequential_oos_fact_cache_seed_failed"
    seed = _require_dict(evidence["fact_cache_seed"])
    assert seed["recipe_role"] == "incumbent"
    expected_error = (
        "shared_dataset_checkpoint_replace_denied"
        if failure_mode == "filesystem_error"
        else "seed_dataset_integrity_failed"
    )
    assert seed["error"] == expected_error
    checkpoints = list((tmp_path / "runtime").rglob("run_state__snapshot_*.json"))
    assert len(checkpoints) == 1
    checkpoint = json.loads(checkpoints[0].read_text(encoding="utf-8"))
    assert checkpoint["status"] == "blocked"
    assert checkpoint["terminal_reason"] == "prequential_oos_fact_cache_seed_failed"


@pytest.mark.parametrize(
    "changed_artifact", [None, "wrong_seed", "wrong_fold", "cold_fold_cache", "cold_seed_cache", "missing_model"],
)
def test_prequential_resume_reuses_only_valid_stage_results(tmp_path, changed_artifact) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    start = date(2025, 10, 1)
    trading_days = [
        day.isoformat()
        for offset in range((date(2026, 7, 17) - start).days + 1)
        if (day := start + timedelta(days=offset)).weekday() < 5
    ]
    job_prefix = "preq_resume_identity"
    candidate_seed = f"{job_prefix}__fact_cache_seed__candidate"
    incumbent_fold = f"{job_prefix}__fold_01__incumbent"
    candidate_fold = f"{job_prefix}__fold_01__candidate"
    stop_job = f"{job_prefix}__fold_02__incumbent"
    dispatched: list[str] = []

    def dispatch(**kwargs: object) -> dict[str, object]:
        job_id = str(kwargs["job_id"])
        dispatched.append(job_id)
        cache = tmp_path / f"{job_id}_dataset.pkl"
        cache.write_bytes(b"rebuildable cache")
        model = tmp_path / f"{job_id}_model.pkl"
        model.write_bytes(b"durable stage model")
        return {
            "success": job_id != stop_job,
            "job_id": job_id,
            "models": [{"model_path": str(model)}],
            "shared_dataset_build_reuse": {"group_hits": [{"cache_path": str(cache)}]},
        }

    def run() -> dict[str, object]:
        return build_prequential_weekly_oos_evidence(
            runtime_dir=tmp_path / "runtime",
            model_dir=tmp_path / "models",
            evidence_id=job_prefix,
            trading_days=trading_days,
            label_lookahead_trading_days=13,
            candidate_recipe={"train_window_months": 6, "risk_adjusted_label": True},
            incumbent_recipe={"train_window_months": 6},
            trader_types=("stable",),
            max_date_yyyymmdd="20260717",
            train_runner=dispatch,
        )

    first = run()
    assert first["reason"] == "prequential_oos_incumbent_runner_failed"
    assert dispatched == [
        f"{job_prefix}__fact_cache_seed__incumbent", candidate_seed, incumbent_fold, candidate_fold, stop_job,
    ]
    root = Path(str(first["checkpoint_path"])).parent
    expected_repeat = [stop_job]
    fold_indexed_cache = False
    if changed_artifact == "wrong_seed":
        source = root / "fact_cache_seed_incumbent_result.json"
        destination = root / "fact_cache_seed_candidate_result.json"
        destination.write_bytes(source.read_bytes())
        expected_repeat.insert(0, candidate_seed)
    elif changed_artifact == "wrong_fold":
        source = root / "fold_01" / "incumbent_result.json"
        destination = root / "fold_01" / "candidate_result.json"
        destination.write_bytes(source.read_bytes())
        expected_repeat.insert(0, candidate_fold)
    elif changed_artifact == "cold_fold_cache":
        cache = tmp_path / f"{candidate_fold}_dataset.pkl"
        checkpoint_path = Path(str(first["checkpoint_path"]))
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        phase = checkpoint["folds"]["1"]["candidate"]
        fold_indexed_cache = str(cache) in phase["artifact_paths"]
        if not fold_indexed_cache:
            phase["artifact_paths"].append(str(cache))  # Reconstruct the pre-fix phase index.
        checkpoint_path.write_text(json.dumps(checkpoint), encoding="utf-8")
        cache.unlink()
    elif changed_artifact == "cold_seed_cache":
        (tmp_path / f"{candidate_seed}_dataset.pkl").unlink()
        expected_repeat.insert(0, candidate_seed)
    elif changed_artifact == "missing_model":
        (tmp_path / f"{candidate_fold}_model.pkl").unlink()
        expected_repeat.insert(0, candidate_fold)

    dispatched.clear()
    assert run()["reason"] == "prequential_oos_incumbent_runner_failed"
    assert dispatched == expected_repeat
    assert not fold_indexed_cache


def test_prequential_weekly_oos_keeps_one_formal_training_window(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    trading_days: list[str] = []
    cursor = date(2024, 1, 1)
    while cursor <= date(2026, 7, 17):
        if cursor.weekday() < 5:
            trading_days.append(cursor.isoformat())
        cursor += timedelta(days=1)
    captured: dict[str, dict[str, object]] = {}

    def _fake_train(**kwargs: object) -> dict[str, object]:
        captured[str(kwargs["job_id"])] = dict(kwargs)
        return {
            "success": True,
            "models": [
                {
                    "trader_type": "trend",
                    "success": True,
                    "horizon_days": 10,
                    "future_return_diagnostics": _promotion_test_diagnostics(
                        horizon_key="10d",
                        future_return=0.01,
                        future_excess=0.002,
                    ),
                }
            ],
        }

    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_recipe_windows",
        trading_days=trading_days,
        label_lookahead_trading_days=11,
        candidate_recipe={"train_window_months": 6, "risk_adjusted_label": True},
        incumbent_recipe={"train_window_months": 6, "risk_adjusted_label": False},
        trader_types=("trend",),
        max_date_yyyymmdd="20260717",
        train_runner=_fake_train,
    )

    from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION

    assert evidence["schema_version"] == STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION
    assert evidence["sample_weight_anchor_policy"] == "train_split_latest_group_v1"
    assert evidence["promotion_topk"] == 20
    first_fold = _require_dict(evidence["folds"][0])
    assert first_fold["embargo_trading_days"] == 11
    candidate_ranges = _require_dict(first_fold["candidate_exact_split_date_ranges"])
    incumbent_ranges = _require_dict(first_fold["incumbent_exact_split_date_ranges"])
    assert candidate_ranges["train"] == incumbent_ranges["train"]
    assert candidate_ranges["val"] == incumbent_ranges["val"]
    assert candidate_ranges["test"] == incumbent_ranges["test"]
    cache_ids = _require_dict(first_fold["shared_dataset_cache_run_ids"])
    assert cache_ids["candidate"] == cache_ids["incumbent"]
    candidate_call = captured["preq_recipe_windows__fold_01__candidate"]
    incumbent_call = captured["preq_recipe_windows__fold_01__incumbent"]
    assert candidate_call["exact_split_date_ranges"] == candidate_ranges
    assert incumbent_call["exact_split_date_ranges"] == incumbent_ranges
    assert candidate_call["shared_dataset_source_start_yyyymmdd"] == incumbent_call["shared_dataset_source_start_yyyymmdd"]
    assert candidate_call["shared_dataset_source_start_yyyymmdd"] == _require_dict(candidate_ranges["train"])["start"].replace("-", "")


def test_prequential_weekly_oos_rejects_retired_eighteen_month_recipe(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_retired_recipe",
        trading_days=(),
        label_lookahead_trading_days=11,
        candidate_recipe={"train_window_months": 6, "risk_adjusted_label": True},
        incumbent_recipe={"train_window_months": 18, "risk_adjusted_label": False},
        trader_types=("trend",),
        max_date_yyyymmdd="20260717",
    )

    assert evidence["status"] == "blocked"
    assert evidence["reason"] == "prequential_oos_incumbent_formal_lgbm_recipe_locked:train_window_months=18:expected=6"


def test_lgbm_runtime_rejects_retired_eighteen_month_recipe_before_loading_data(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import _train_lgbm_ranker_models_from_ssot_daily_snapshots

    result = _train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        as_of_date="2026-07-17",
        job_id="retired_recipe_must_not_train",
        train_window_months=18,
        val_window_months=4,
        test_window_months=4,
        sample_time_decay_half_life_days=84,
    )

    assert result == {
        "success": False,
        "error": "formal_lgbm_recipe_locked:train_window_months=18:expected=6",
        "models": [],
    }


def test_prequential_weekly_oos_evidence_uses_exact_stable_12d_metric(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    trading_days: list[str] = []
    cursor = date(2025, 10, 1)
    while cursor <= date(2026, 7, 17):
        if cursor.weekday() < 5:
            trading_days.append(cursor.isoformat())
        cursor += timedelta(days=1)

    def _fake_train(**kwargs: object) -> dict[str, object]:
        is_candidate = str(kwargs["job_id"]).endswith("candidate")
        return {
            "success": True,
            "models": [
                {
                    "trader_type": "stable",
                    "success": True,
                    "horizon_days": 12,
                    "future_return_diagnostics": _promotion_test_diagnostics(
                        horizon_key="12d",
                        future_return=0.02 if is_candidate else 0.01,
                        future_excess=0.01 if is_candidate else 0.005,
                    ),
                }
            ],
        }

    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_stable_12d",
        trading_days=trading_days,
        label_lookahead_trading_days=13,
        candidate_recipe={"train_window_months": 6, "risk_adjusted_label": True},
        incumbent_recipe={"train_window_months": 6},
        trader_types=("stable",),
        max_date_yyyymmdd="20260717",
        train_runner=_fake_train,
    )

    assert evidence["status"] == "passed"
    stable_summary = _require_dict(_require_dict(evidence["summary_by_trader"])["stable"])
    assert stable_summary["status"] == "ready"
    assert float(stable_summary["future_return_delta"]) > 0.0


def test_prequential_weekly_oos_evidence_blocks_identical_effective_recipe(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    calls = 0

    def _unexpected_train(**kwargs: object) -> dict[str, object]:
        nonlocal calls
        calls += 1
        return {"success": True, "models": []}

    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_identical",
        trading_days=["2026-07-01", "2026-07-02"],
        label_lookahead_trading_days=13,
        candidate_recipe={"risk_adjusted_label": True, "industry_neutral_label": True},
        incumbent_recipe={
            "risk_adjusted_label": True,
            "risk_adjusted_epsilon": 0.005,
            "industry_neutral_label": True,
            "train_window_months": 6,
            "val_window_months": 1,
            "test_window_months": 1,
            "sample_time_decay_enabled": True,
            "sample_time_decay_half_life_days": 42,
            "sample_time_decay_weight_min": 0.35,
            "sample_time_decay_weight_max": 2.0,
            "market_state_weight_enabled": True,
            "market_state_weight_profile": "market_state_soft_v1",
        },
        trader_types=("stable",),
        max_date_yyyymmdd="20260702",
        train_runner=_unexpected_train,
    )

    assert evidence["status"] == "blocked"
    assert evidence["reason"] == "prequential_oos_recipe_identical"
    assert calls == 0
    assert not (tmp_path / "runtime" / "stock_selector_prequential_oos").exists()


def test_prequential_weekly_oos_weekly_refresh_compares_prior_week_hold(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    trading_days: list[str] = []
    cursor = date(2025, 10, 1)
    while cursor <= date(2026, 7, 17):
        if cursor.weekday() < 5:
            trading_days.append(cursor.isoformat())
        cursor += timedelta(days=1)

    def _fake_train(**kwargs: object) -> dict[str, object]:
        is_candidate = str(kwargs["job_id"]).endswith("candidate")
        return {
            "success": True,
            "models": [
                {
                    "trader_type": "stable",
                    "success": True,
                    "horizon_days": 12,
                    "future_return_diagnostics": _promotion_test_diagnostics(
                        horizon_key="12d",
                        future_return=0.02 if is_candidate else 0.01,
                        future_excess=0.01 if is_candidate else 0.005,
                    ),
                }
            ],
        }

    recipe = {"train_window_months": 6, "risk_adjusted_label": True}
    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_weekly_refresh",
        trading_days=trading_days,
        label_lookahead_trading_days=13,
        candidate_recipe=recipe,
        incumbent_recipe=recipe,
        trader_types=("stable",),
        max_date_yyyymmdd="20260717",
        train_runner=_fake_train,
        comparison_mode="weekly_refresh_vs_prior_week_hold_v1",
    )

    assert evidence["status"] == "passed"
    assert evidence["comparison_mode"] == "weekly_refresh_vs_prior_week_hold_v1"
    assert evidence["fold_count"] == 4
    fold_rows = evidence["folds"]
    assert isinstance(fold_rows, list)
    assert len(fold_rows) == 4
    for raw_fold in fold_rows:
        fold = _require_dict(raw_fold)
        candidate_ranges = _require_dict(fold["candidate_exact_split_date_ranges"])
        incumbent_ranges = _require_dict(fold["incumbent_exact_split_date_ranges"])
        assert candidate_ranges["val"] == incumbent_ranges["val"]
        assert candidate_ranges["test"] == incumbent_ranges["test"]
        assert str(_require_dict(candidate_ranges["train"])["end"]) > str(_require_dict(incumbent_ranges["train"])["end"])
        assert _require_dict(fold["incumbent_held_training_anchor"])["train_end"] == _require_dict(incumbent_ranges["train"])["end"]
    seed = _require_dict(evidence["prequential_fact_cache_seed"])
    assert seed["shared_dataset_source_start"] == min(str(_require_dict(_require_dict(raw_fold)["incumbent_exact_split_date_ranges"])["train"]["start"]) for raw_fold in fold_rows)


def test_prequential_weekly_oos_blocks_positive_average_when_latest_fold_degrades(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    trading_days: list[str] = []
    cursor = date(2025, 10, 1)
    while cursor <= date(2026, 7, 17):
        if cursor.weekday() < 5:
            trading_days.append(cursor.isoformat())
        cursor += timedelta(days=1)

    def _fake_train(**kwargs: object) -> dict[str, object]:
        job_id = str(kwargs["job_id"])
        is_candidate = job_id.endswith("candidate")
        fold_number = int(job_id.split("__fold_")[1][:2]) if "__fold_" in job_id else 0
        delta = -0.01 if is_candidate and fold_number == 4 else (0.01 if is_candidate else 0.0)
        return {
            "success": True,
            "models": [
                {
                    "trader_type": "opportunistic",
                    "success": True,
                    "horizon_days": 5,
                    "future_return_diagnostics": _promotion_test_diagnostics(
                        horizon_key="5d",
                        future_return=-0.02 + delta,
                        future_excess=-0.01 + delta,
                    ),
                }
            ],
        }

    recipe = {"train_window_months": 6, "risk_adjusted_label": True}
    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_latest_fold_guard",
        trading_days=trading_days,
        label_lookahead_trading_days=6,
        candidate_recipe=recipe,
        incumbent_recipe=recipe,
        trader_types=("opportunistic",),
        max_date_yyyymmdd="20260717",
        train_runner=_fake_train,
        comparison_mode="weekly_refresh_vs_prior_week_hold_v1",
    )

    summary = _require_dict(_require_dict(evidence["summary_by_trader"])["opportunistic"])
    assert float(summary["future_return_delta"]) > 0.0
    assert float(summary["future_excess_delta"]) > 0.0
    assert summary["fold_win_count"] == 3
    assert _require_dict(summary["latest_fold"])["both_not_below_incumbent"] is False
    assert evidence["status"] == "failed"
    assert evidence["promotion_eligible_traders"] == []


def test_prequential_weekly_oos_rejects_h5_as_opportunistic_t1_lookahead(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_wrong_opportunistic_lookahead",
        trading_days=["2026-07-01", "2026-07-02"],
        label_lookahead_trading_days=5,
        candidate_recipe={"train_window_months": 6, "risk_adjusted_label": True},
        incumbent_recipe={"train_window_months": 6},
        trader_types=("opportunistic",),
        max_date_yyyymmdd="20260702",
    )

    assert evidence["status"] == "blocked"
    assert evidence["reason"] == ("prequential_oos_label_lookahead_contract_mismatch:opportunistic:expected=6:actual=5")


def test_prequential_weekly_oos_normalizes_explicit_empty_formal_defaults(tmp_path) -> None:
    from zservices.training.lgbm_training_runtime import build_prequential_weekly_oos_evidence

    evidence = build_prequential_weekly_oos_evidence(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        evidence_id="preq_explicit_empty_defaults",
        trading_days=["2026-07-01", "2026-07-02"],
        label_lookahead_trading_days=13,
        candidate_recipe={"risk_adjusted_label": True, "industry_neutral_label": True},
        incumbent_recipe={
            "risk_adjusted_label": True,
            "risk_adjusted_epsilon": 0.005,
            "industry_neutral_label": True,
            "train_window_months": 6,
            "val_window_months": 1,
            "test_window_months": 1,
            "sample_time_decay_enabled": True,
            "sample_time_decay_half_life_days": 42,
            "sample_time_decay_weight_min": 0.35,
            "sample_time_decay_weight_max": 2.0,
            "market_state_weight_enabled": True,
            "market_state_weight_profile": "market_state_soft_v1",
            "excluded_feature_groups": [],
            "excluded_features": [],
            "label_spec_overrides_by_trader": {},
            "lgbm_ranker_overrides": {},
        },
        trader_types=("stable",),
        max_date_yyyymmdd="20260702",
    )

    assert evidence["status"] == "blocked"
    assert evidence["reason"] == "prequential_oos_recipe_identical"


def test_resolve_lgbm_ranker_hyperparams_accepts_research_overrides() -> None:
    from zservices.training.lgbm_training_runtime import _resolve_lgbm_ranker_hyperparams

    out = _resolve_lgbm_ranker_hyperparams(
        {
            "learning_rate": 0.03,
            "num_leaves": 31,
            "max_depth": 7,
            "min_child_samples": 15,
            "feature_fraction": 0.7,
        }
    )

    assert out["learning_rate"] == 0.03
    assert out["num_leaves"] == 31
    assert out["max_depth"] == 7
    assert out["min_child_samples"] == 15
    assert out["colsample_bytree"] == 0.7
    assert out["deterministic"] is True
    assert out["force_col_wise"] is True


def test_resolve_lgbm_cost_assumptions_fails_when_ssot_cost_missing(monkeypatch) -> None:
    import config.unified_config_v2 as unified_config
    from zservices.training import lgbm_training_runtime as runtime_mod

    def _raise_missing_cost():
        raise RuntimeError("backtest_config_unavailable")

    monkeypatch.setattr(unified_config, "get_backtest_config", _raise_missing_cost)

    with pytest.raises(runtime_mod.LGBMCostAssumptionError, match="lgbm_cost_assumptions_missing"):
        runtime_mod._resolve_lgbm_cost_assumptions()


def test_build_sample_weights_uses_train_only_anchor_and_ignores_test_state() -> None:
    from zservices.training.lgbm_training_runtime import _build_sample_weights_for_ranker

    feature_cols = [
        "market_env_prob_high_volatility",
        "market_env_prob_low_volatility",
        "market_env_prob_trend_up",
        "market_env_prob_trend_down",
        "market_env_prob_neutral",
        "market_env_probability_top2_margin",
    ]
    first_group = np.zeros((1, len(feature_cols)), dtype=float)
    second_group = np.zeros((1, len(feature_cols)), dtype=float)
    anchor_group = np.zeros((1, len(feature_cols)), dtype=float)
    _set_market_probability_state(first_group, feature_cols, env=1.0, conf=1.0, risk=1.0, trend=1.0)
    _set_market_probability_state(second_group, feature_cols, env=3.0, conf=1.0, risk=3.0, trend=-1.0)
    _set_market_probability_state(anchor_group, feature_cols, env=1.0, conf=1.0, risk=1.0, trend=1.0)
    parts_X = {
        "train": [
            first_group,
            second_group,
        ],
        "val": [],
        "test": [
            anchor_group,
        ],
    }
    group_sizes = {"train": [1, 1], "val": [], "test": [1]}
    group_as_of_dates = {
        "train": ["2026-02-03", "2025-02-03"],
        "val": [],
        "test": ["2026-03-03"],
    }

    weights, summary = _build_sample_weights_for_ranker(
        group_as_of_dates=group_as_of_dates,
        parts_X=parts_X,
        group_sizes=group_sizes,
        feature_cols=feature_cols,
        sample_time_decay_enabled=True,
        sample_time_decay_half_life_days=84,
        sample_time_decay_weight_min=0.35,
        sample_time_decay_weight_max=2.0,
        market_state_weight_enabled=True,
        market_state_weight_profile="market_state_soft_v1",
    )

    anchor_market_state = _require_dict(summary["anchor_market_state"])
    assert summary["sample_weight_anchor_policy"] == "train_split_latest_group_v1"
    assert summary["sample_weight_anchor_splits"] == ["train"]
    assert anchor_market_state["anchor_as_of_date"] == "2026-02-03"
    assert summary["time_decay_anchor_as_of_date"] == "2026-02-03"
    assert weights["train"].shape == (2,)
    assert float(weights["train"][0]) > float(weights["train"][1])

    mutated_test_group = np.zeros((1, len(feature_cols)), dtype=float)
    _set_market_probability_state(
        mutated_test_group,
        feature_cols,
        env=3.0,
        conf=1.0,
        risk=3.0,
        trend=-1.0,
    )
    mutated_weights, mutated_summary = _build_sample_weights_for_ranker(
        group_as_of_dates={
            "train": list(group_as_of_dates["train"]),
            "val": [],
            "test": ["2026-04-30"],
        },
        parts_X={
            "train": list(parts_X["train"]),
            "val": [],
            "test": [mutated_test_group],
        },
        group_sizes=group_sizes,
        feature_cols=feature_cols,
        sample_time_decay_enabled=True,
        sample_time_decay_half_life_days=84,
        sample_time_decay_weight_min=0.35,
        sample_time_decay_weight_max=2.0,
        market_state_weight_enabled=True,
        market_state_weight_profile="market_state_soft_v1",
    )

    np.testing.assert_array_equal(weights["train"], mutated_weights["train"])
    assert mutated_summary["time_decay_anchor_as_of_date"] == "2026-02-03"
    assert _require_dict(mutated_summary["anchor_market_state"])["anchor_as_of_date"] == ("2026-02-03")


def test_build_sample_weights_keeps_time_decay_when_market_state_is_missing() -> None:
    from zservices.training.lgbm_training_runtime import _build_sample_weights_for_ranker

    parts_X = {
        "train": [np.zeros((1, 1), dtype=float), np.zeros((1, 1), dtype=float)],
        "val": [],
        "test": [np.zeros((1, 1), dtype=float)],
    }
    weights, summary = _build_sample_weights_for_ranker(
        group_as_of_dates={
            "train": ["2026-01-02", "2026-02-02"],
            "val": [],
            "test": ["2026-03-02"],
        },
        parts_X=parts_X,
        group_sizes={"train": [1, 1], "val": [], "test": [1]},
        feature_cols=["unrelated_feature"],
        sample_time_decay_enabled=True,
        sample_time_decay_half_life_days=42,
        sample_time_decay_weight_min=0.35,
        sample_time_decay_weight_max=2.0,
        market_state_weight_enabled=True,
        market_state_weight_profile="market_state_soft_v1",
    )

    assert summary["anchor_market_state"] == {}
    assert summary["time_decay_anchor_as_of_date"] == "2026-02-02"
    assert float(weights["train"][0]) < float(weights["train"][1])
    assert float(weights["train"][1]) == float(weights["test"][0])
    assert _require_dict(summary["split_summary"])["train"]["market_state_weight_mean"] == 1.0
    assert summary["market_state_total_group_count"] == 2
    assert summary["market_state_effective_group_count"] == 0
    assert summary["market_state_weight_effective"] is False
    assert summary["market_state_weight_fallback_reason"] == "training_groups_missing_state"


def test_build_sample_weights_marks_partial_market_state_coverage_incomplete() -> None:
    from zservices.training.lgbm_training_runtime import _build_sample_weights_for_ranker

    feature_cols = list(_MARKET_PROBABILITY_TEST_FEATURES)
    covered = np.zeros((1, len(feature_cols)), dtype=float)
    missing = np.zeros((1, len(feature_cols)), dtype=float)
    _set_market_probability_state(
        covered,
        feature_cols,
        env=1.0,
        conf=1.0,
        risk=1.0,
        trend=1.0,
    )

    _, summary = _build_sample_weights_for_ranker(
        group_as_of_dates={"train": ["2026-02-02", "2026-02-03"], "val": [], "test": []},
        parts_X={"train": [covered, missing], "val": [], "test": []},
        group_sizes={"train": [1, 1], "val": [], "test": []},
        feature_cols=feature_cols,
        sample_time_decay_enabled=True,
        sample_time_decay_half_life_days=42,
        sample_time_decay_weight_min=0.35,
        sample_time_decay_weight_max=2.0,
        market_state_weight_enabled=True,
        market_state_weight_profile="market_state_soft_v1",
    )

    assert summary["market_state_total_group_count"] == 2
    assert summary["market_state_effective_group_count"] == 1
    assert summary["market_state_weight_effective"] is True
    assert summary["market_state_weight_fallback_reason"] == "training_groups_missing_state"


def test_build_sample_weights_rejects_misaligned_group_metadata() -> None:
    from zservices.training.lgbm_training_runtime import _build_sample_weights_for_ranker

    with pytest.raises(ValueError, match="sample_weight_group_alignment_invalid:train"):
        _build_sample_weights_for_ranker(
            group_as_of_dates={
                "train": ["2026-02-02", "2026-02-03"],
                "val": [],
                "test": [],
            },
            parts_X={"train": [np.zeros((1, 1), dtype=float)], "val": [], "test": []},
            group_sizes={"train": [1], "val": [], "test": []},
            feature_cols=["return_5d"],
            sample_time_decay_enabled=True,
            sample_time_decay_half_life_days=42,
            sample_time_decay_weight_min=0.35,
            sample_time_decay_weight_max=2.0,
            market_state_weight_enabled=False,
            market_state_weight_profile="",
        )


def test_validate_shared_dataset_stats_integrity_flags_partial_processed_days() -> None:
    from zservices.training.lgbm_training_runtime import _validate_shared_dataset_stats_integrity

    out = _validate_shared_dataset_stats_integrity(
        stats_by_trader={
            "stable": {
                "snapshot_days": 352,
                "lookahead_trading_days": 13,
                "shared_dataset_build_profile": {
                    "phase_rows": [
                        {"phase": "daily_snapshot_read", "calls": 53, "seconds": 1.0},
                        {"phase": "group_finalize_numpy", "calls": 53, "seconds": 0.1},
                    ]
                },
            }
        },
        trader_types=["stable"],
    )

    assert isinstance(out, dict)
    assert out["error"] == "shared_dataset_build_incomplete"
    row = _require_dict_rows(out["by_trader"])[0]
    assert row["trader_type"] == "stable"
    assert row["expected_snapshot_days"] == 352
    assert row["processed_snapshot_days"] == 53
    reasons = _require_str_list(row["reasons"])
    assert "processed_snapshot_days_mismatch" in reasons
    assert "processed_snapshot_days_below_feature_warmup" in reasons


def test_validate_shared_dataset_stats_integrity_surfaces_snapshot_read_failures() -> None:
    from zservices.training.lgbm_training_runtime import _validate_shared_dataset_stats_integrity

    out = _validate_shared_dataset_stats_integrity(
        stats_by_trader={
            "stable": {
                "snapshot_days": 10,
                "snapshot_read_success_days": 9,
                "snapshot_read_failed_days": 1,
                "snapshot_read_failure_samples": [
                    {
                        "snapshot_date": "20260401",
                        "snapshot_file": "/tmp/20260401_stock_daily.csv",
                        "error_type": "ParserError",
                        "error_message": "bad csv",
                        "attempts": 3,
                    }
                ],
                "lookahead_trading_days": 5,
            }
        },
        trader_types=["stable"],
    )

    assert isinstance(out, dict)
    assert "日快照读取失败" in str(out["summary_line"])
    row = _require_dict_rows(out["by_trader"])[0]
    assert row["snapshot_read_failed_days"] == 1
    assert "snapshot_read_failures_present" in _require_str_list(row["reasons"])
    failure_sample = _require_dict_rows(row["snapshot_read_failure_samples"])[0]
    assert failure_sample["snapshot_date"] == "20260401"


def test_train_lgbm_runtime_prefers_explicit_max_date_override(monkeypatch, tmp_path: Path) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    captured: dict[str, object] = {}

    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260423")

    def _fake_resolve_lgbm_train_window(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        raise RuntimeError("stop_after_window_capture")

    monkeypatch.setattr(runtime_mod, "_resolve_lgbm_train_window", _fake_resolve_lgbm_train_window)

    out = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=tmp_path / "runtime",
        model_dir=tmp_path / "models",
        as_of_date="2026-04-23",
        job_id="demo_job",
        trader_types=["stable"],
        max_date_yyyymmdd_override="20260422",
    )

    assert out["success"] is False
    assert "stop_after_window_capture" in str(out["error"])
    assert captured["max_date_yyyymmdd"] == "20260422"


def test_train_lgbm_runtime_writes_training_profile_and_sample_weights(tmp_path, monkeypatch) -> None:
    import share.contracts.stock_selection_feature_supply_registry as feature_reg
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir, model_dir = _prepare_lgbm_runtime_dirs(tmp_path)
    monkeypatch.setattr(
        runtime_mod,
        "_load_market_state_slice_lookup",
        lambda **kwargs: {
            "2026-03-03": {
                "market_env_probability_top1": "trend_up",
                "market_env_probability_confidence_bucket": "high_confidence",
            }
        },
    )
    _patch_lgbm_runtime_defaults(
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
        feature_reg=feature_reg,
        runtime_mod=runtime_mod,
        stock_behavior_runtime=stock_behavior_runtime,
        dataset_service=dataset_service,
        label_spec={
            "label_version": "label_v7_stable",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )

    missing_refit_test_state = {"enabled": True}

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        feature_cols = list(kwargs["requests"][0].cfg.feature_cols)

        def _group(env: float, conf: float, risk: float, trend: float) -> np.ndarray:
            arr = np.zeros((2, len(feature_cols)), dtype=float)
            _set_market_probability_state(arr, feature_cols, env=env, conf=conf, risk=risk, trend=trend)
            return arr

        shared_parts = {
            "stable": {
                "parts_X": {
                    "train": [_group(1.0, 1.0, 1.0, 1.0), _group(3.0, 1.0, 3.0, -1.0)],
                    "val": [_group(1.0, 1.0, 1.0, 1.0)],
                    "test": [np.zeros((2, len(feature_cols)), dtype=float) if missing_refit_test_state["enabled"] else _group(1.0, 1.0, 1.0, 1.0)],
                },
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int), np.asarray([3, 0], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2, 2], "val": [2], "test": [2]},
                "group_as_of_dates": {
                    "train": ["2026-02-03", "2025-02-03"],
                    "val": ["2026-03-03"],
                    "test": ["2026-03-10"],
                },
                "future_return_parts": {
                    "train": {"5d": [np.asarray([0.08, 0.01]), np.asarray([0.05, -0.02])], "10d": [], "20d": [], "60d": []},
                    "val": {
                        "5d": [np.asarray([0.10, 0.02])],
                        "10d": [np.asarray([0.12, 0.03])],
                        "20d": [np.asarray([0.15, 0.04])],
                        "60d": [np.asarray([0.20, 0.05])],
                    },
                    "test": {"5d": [np.asarray([0.09, 0.01])], "10d": [], "20d": [], "60d": [np.asarray([0.18, 0.03])]},
                },
                "future_max_drawdown_parts": {
                    "train": {"5d": [np.asarray([0.03, 0.08]), np.asarray([0.04, 0.11])], "10d": [], "20d": [], "60d": []},
                    "val": {
                        "5d": [np.asarray([0.02, 0.06])],
                        "10d": [np.asarray([0.03, 0.07])],
                        "20d": [np.asarray([0.04, 0.08])],
                        "60d": [np.asarray([0.05, 0.09])],
                    },
                    "test": {"5d": [np.asarray([0.03, 0.07])], "10d": [], "20d": [], "60d": [np.asarray([0.06, 0.10])]},
                },
            }
        }
        shared_stats = {
            "stable": {
                "success": True,
                "industry_code_map": {},
                "config": {},
                "fina_indicator_pit_source_identity": {
                    "identity_scope": "fina_indicator_quarterly_source_bytes_v1",
                    "status": "available",
                    "digest": "quarterly-source-manifest-test",
                },
                "future_return_diagnostics": {
                    "train": {"5d": {"future_return_mean": 0.03, "future_return_count": 4}, "60d": {"future_return_mean": 0.0, "future_return_count": 0}},
                    "val": {"5d": {"future_return_mean": 0.06, "future_return_count": 2}, "60d": {"future_return_mean": 0.125, "future_return_count": 2}},
                    "test": {"5d": {"future_return_mean": 0.05, "future_return_count": 2}, "60d": {"future_return_mean": 0.105, "future_return_count": 2}},
                },
                "label_distribution_by_split": {
                    "train": {
                        "count": 4,
                        "p01": -0.03,
                        "p50": 0.01,
                        "p99": 0.09,
                        "positive_rate": 0.5,
                        "extreme_tail_share_p01_p99": 0.5,
                    }
                },
            }
        }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    failed_refit = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_refit_missing_state",
        trader_types=["stable"],
        exact_split_date_ranges_by_trader={
            "stable": {
                "train": {"start": "2025-09-01", "end": "2026-03-06"},
                "val": {"start": "2026-03-09", "end": "2026-03-13"},
                "test": {"start": "2026-03-16", "end": "2026-03-20"},
            }
        },
        deployment_refit_all_mature_splits=True,
    )

    assert failed_refit["success"] is False
    assert failed_refit["error"] == "deployment_refit_market_state_coverage_incomplete"
    failed_model = _require_dict_rows(failed_refit["models"])[0]
    assert _require_dict(failed_model["deployment_refit"])["applied"] is False
    missing_refit_test_state["enabled"] = False
    _PickleableDummyRanker.fit_calls.clear()

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job",
        trader_types=["stable"],
        exact_split_date_ranges_by_trader={
            "stable": {
                "train": {"start": "2025-09-01", "end": "2026-03-06"},
                "val": {"start": "2026-03-09", "end": "2026-03-13"},
                "test": {"start": "2026-03-16", "end": "2026-03-20"},
            }
        },
        deployment_refit_all_mature_splits=True,
    )

    assert res["success"] is True
    assert res["design_version"] == "stock_selection_lgbm_fix_lgbm_2_v1"
    assert res["training_profile_id"] == "stock_selection_lgbm_profile_6m_td42_msw_soft_v2"
    assert res["version_id"] == "lgbm_ranker__2026-03-26__demo_job"
    assert res["style_fit_source_mode"] == "supervised"
    assert res["style_fit_shadow_version_id"] == "supervised_shadow::lgbm_ranker__2026-03-26__demo_job"
    fit_sample_weight = _PickleableDummyRanker.last_fit_kwargs.get("sample_weight")
    assert isinstance(fit_sample_weight, np.ndarray)
    assert float(fit_sample_weight[0]) > float(fit_sample_weight[2])
    assert _PickleableDummyRanker.fit_calls == [
        {"row_count": 4, "group_count": 2, "has_eval_set": True},
        {"row_count": 8, "group_count": 4, "has_eval_set": False},
    ]

    manifest_path = Path(str(res["manifest_path"]))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["fina_indicator_pit_source_identity"]["digest"] == "quarterly-source-manifest-test"
    assert manifest["training_profile_id"] == "stock_selection_lgbm_profile_6m_td42_msw_soft_v2"
    assert manifest["version_id"] == "lgbm_ranker__2026-03-26__demo_job"
    assert manifest["style_fit_source_mode"] == "supervised"
    assert manifest["style_fit_shadow_version_id"] == "supervised_shadow::lgbm_ranker__2026-03-26__demo_job"
    assert manifest["style_fit_shadow_label_version"] == "style_fit_shadow_label_trader_aligned_v1"
    assert manifest["style_fit_shadow_artifact_path"] == "runtime_data/tmp/style_fit_shadow_report_last.json"
    assert manifest["style_fit_shadow_status"] == "supervised_shadow_pending_refresh"
    runtime_identity = _require_dict(manifest["runtime_environment_identity"])
    assert runtime_identity["identity_scope"] == "lgbm_selector_training_runtime_environment_v1"
    assert runtime_identity["facts_only"] is True
    for key in (
        "python_version",
        "numpy_version",
        "pandas_version",
        "scikit_learn_version",
        "lightgbm_version",
    ):
        assert str(runtime_identity[key]).strip()
    assert manifest["train_window_months"] == 6
    assert manifest["sample_time_decay_enabled"] is True
    assert manifest["market_state_weight_enabled"] is True
    assert manifest["feature_scope_by_trader"]["stable"] == "stable_v11_1_structure_plus_market_heat_no_energy_v1"
    assert manifest["feature_scope_signature_by_trader"]["stable"] != "shared_scope_all_traders"
    assert manifest["feature_scope_details_by_trader"]["stable"]["excluded_features"] == list(runtime_mod.ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES)
    assert manifest["scope_evidence_run_ids"] == [
        "selector_quality_repair__20260515T180157Z",
        "selector_quality_repair__20260515T203719Z",
    ]
    assert "formal_v11_1" in str(manifest["scope_decision_note"])
    assert manifest["training_parameter_snapshot"]["sample_time_decay_half_life_days"] == 42
    assert manifest["training_parameter_snapshot"]["feature_set_version_override"] is None
    assert manifest["training_parameter_snapshot"]["feature_cols_override"] is None
    assert manifest["recipe_identity"]["fields"]["feature_set_version_override"] is None
    assert manifest["recipe_identity"]["fields"]["feature_cols_override"] is None
    assert manifest["training_parameter_snapshot"]["split_protocol"] == "exact_date_ranges_by_trader_v1"
    assert manifest["training_parameter_snapshot"]["exact_split_date_ranges_by_trader"] == {
        "stable": {
            "train": {"start": "2025-09-01", "end": "2026-03-06"},
            "val": {"start": "2026-03-09", "end": "2026-03-13"},
            "test": {"start": "2026-03-16", "end": "2026-03-20"},
        }
    }
    assert manifest["models"][0]["exact_split_date_ranges"] == {
        "train": {"start": "2025-09-01", "end": "2026-03-06"},
        "val": {"start": "2026-03-09", "end": "2026-03-13"},
        "test": {"start": "2026-03-16", "end": "2026-03-20"},
    }
    assert manifest["training_parameter_snapshot"]["deployment_split_role"] == "post_oos_latest_mature_refit"
    deployment_refit = _require_dict(manifest["models"][0]["deployment_refit"])
    assert deployment_refit["requested"] is True
    assert deployment_refit["applied"] is True
    assert deployment_refit["group_count"] == 4
    assert deployment_refit["evaluation_model_source"] == ("pre_refit_deployment_diagnostic_not_promotion_evidence")
    evaluation_weight_summary = _require_dict(deployment_refit["evaluation_dataset_weight_summary"])
    assert evaluation_weight_summary["sample_weight_anchor_policy"] == ("train_split_latest_group_v1")
    assert evaluation_weight_summary["time_decay_anchor_as_of_date"] == "2026-02-03"

    model_path = Path(str(manifest["models"][0]["model_path"]))
    model_payload = pickle.loads(model_path.read_bytes())
    model_deployment_refit = _require_dict(model_payload["deployment_refit"])
    assert model_deployment_refit["evaluation_model_source"] == deployment_refit["evaluation_model_source"]
    deployment_weight_summary = _require_dict(model_payload["dataset_weight_summary"])
    assert deployment_weight_summary["sample_weight_anchor_policy"] == ("all_mature_splits_latest_group_v1")
    assert deployment_weight_summary["sample_weight_anchor_splits"] == ["train"]
    assert deployment_weight_summary["time_decay_anchor_as_of_date"] == "2026-03-10"


def test_train_lgbm_runtime_accepts_research_ranker_overrides(tmp_path, monkeypatch) -> None:
    import share.contracts.stock_selection_feature_supply_registry as feature_reg
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir, model_dir = _prepare_lgbm_runtime_dirs(tmp_path)
    _patch_lgbm_runtime_defaults(
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
        feature_reg=feature_reg,
        runtime_mod=runtime_mod,
        stock_behavior_runtime=stock_behavior_runtime,
        dataset_service=dataset_service,
        label_spec={
            "label_version": "label_v7_stable",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        feature_cols = list(kwargs["requests"][0].cfg.feature_cols)
        arr = np.zeros((2, len(feature_cols)), dtype=float)
        return (
            {
                "stable": {
                    "parts_X": {"train": [arr], "val": [arr], "test": [arr]},
                    "parts_y": {
                        "train": [np.asarray([4, 1], dtype=int)],
                        "val": [np.asarray([4, 1], dtype=int)],
                        "test": [np.asarray([4, 1], dtype=int)],
                    },
                    "group_sizes": {"train": [2], "val": [2], "test": [2]},
                    "group_as_of_dates": {"train": ["2026-03-03"], "val": ["2026-03-10"], "test": ["2026-03-17"]},
                    "future_return_parts": {
                        "train": {"5d": [np.asarray([0.08, 0.01])], "10d": [], "20d": [], "60d": []},
                        "val": {"5d": [np.asarray([0.08, 0.01])], "10d": [], "20d": [], "60d": []},
                        "test": {"5d": [np.asarray([0.08, 0.01])], "10d": [], "20d": [], "60d": []},
                    },
                    "future_max_drawdown_parts": {
                        "train": {"5d": [np.asarray([0.03, 0.05])], "10d": [], "20d": [], "60d": []},
                        "val": {"5d": [np.asarray([0.03, 0.05])], "10d": [], "20d": [], "60d": []},
                        "test": {"5d": [np.asarray([0.03, 0.05])], "10d": [], "20d": [], "60d": []},
                    },
                }
            },
            {
                "stable": {
                    "success": True,
                    "industry_code_map": {},
                    "config": {},
                    "future_return_diagnostics": {"train": {"5d": {"future_return_mean": 0.03, "future_return_count": 2}}},
                    "label_distribution_by_split": {"train": {"count": 2, "positive_rate": 0.5}},
                }
            },
        )

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_overrides",
        trader_types=["stable"],
        market_state_weight_enabled=False,
        lgbm_ranker_overrides={
            "learning_rate": 0.03,
            "num_leaves": 31,
            "max_depth": 7,
            "min_child_samples": 15,
            "feature_fraction": 0.7,
        },
        lgbm_ranker_overrides_by_trader={
            "stable": {"min_child_samples": 100},
        },
    )

    assert res["success"] is True
    assert _PickleableDummyRanker.last_init_kwargs["learning_rate"] == 0.03
    assert _PickleableDummyRanker.last_init_kwargs["num_leaves"] == 31
    assert _PickleableDummyRanker.last_init_kwargs["max_depth"] == 7
    assert _PickleableDummyRanker.last_init_kwargs["min_child_samples"] == 100
    assert _PickleableDummyRanker.last_init_kwargs["colsample_bytree"] == 0.7
    parameter_snapshot = _require_dict(res["training_parameter_snapshot"])
    ranker_overrides = _require_dict(parameter_snapshot["lgbm_ranker_overrides"])
    assert ranker_overrides["feature_fraction"] == 0.7
    resolved_by_trader = _require_dict(parameter_snapshot["resolved_lgbm_ranker_params_by_trader"])
    stable_params = _require_dict(resolved_by_trader["stable"])
    assert stable_params["learning_rate"] == 0.03
    assert stable_params["min_child_samples"] == 100
    manifest = json.loads(Path(str(res["manifest_path"])).read_text(encoding="utf-8"))
    assert manifest["training_parameter_snapshot"]["lgbm_ranker_overrides"]["feature_fraction"] == 0.7
    assert manifest["training_parameter_snapshot"]["lgbm_ranker_overrides"]["num_leaves"] == 31
    assert manifest["training_parameter_snapshot"]["resolved_lgbm_ranker_params_by_trader"]["stable"]["min_child_samples"] == 100
    assert manifest["feature_scope_by_trader"]["stable"] == "stable_v11_1_structure_plus_market_heat_no_energy_v1"


def test_train_lgbm_runtime_persists_label_spec_overrides_by_trader(tmp_path, monkeypatch) -> None:
    import share.contracts.stock_selection_feature_supply_registry as feature_reg
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir, model_dir = _prepare_lgbm_runtime_dirs(tmp_path)
    _patch_lgbm_runtime_defaults(
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
        feature_reg=feature_reg,
        runtime_mod=runtime_mod,
        stock_behavior_runtime=stock_behavior_runtime,
        dataset_service=dataset_service,
        label_spec={
            "label_version": "label_v7_industry_neutral_quality_guard_v2_h12",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        feature_cols = list(kwargs["requests"][0].cfg.feature_cols)
        zeros = np.zeros((2, len(feature_cols)), dtype=float)
        shared_parts = {
            "stable": {
                "parts_X": {"train": [zeros], "val": [zeros], "test": [zeros]},
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2], "val": [2], "test": [2]},
                "group_as_of_dates": {"train": ["2026-02-03"], "val": ["2026-03-03"], "test": ["2026-03-10"]},
                "future_return_parts": {
                    "train": {"5d": [np.asarray([0.08, 0.01])], "10d": [], "20d": [], "60d": []},
                    "val": {"5d": [np.asarray([0.10, 0.02])], "10d": [], "20d": [], "60d": []},
                    "test": {"5d": [np.asarray([0.09, 0.01])], "10d": [], "20d": [], "60d": []},
                },
                "future_max_drawdown_parts": {
                    "train": {"5d": [np.asarray([0.03, 0.05])], "10d": [], "20d": [], "60d": []},
                    "val": {"5d": [np.asarray([0.02, 0.04])], "10d": [], "20d": [], "60d": []},
                    "test": {"5d": [np.asarray([0.03, 0.04])], "10d": [], "20d": [], "60d": []},
                },
            }
        }
        shared_stats = {
            "stable": {
                "success": True,
                "industry_code_map": {},
                "config": {},
                "future_return_diagnostics": {
                    "train": {"5d": {"future_return_mean": 0.03, "future_return_count": 2}},
                    "val": {"5d": {"future_return_mean": 0.06, "future_return_count": 2}},
                    "test": {"5d": {"future_return_mean": 0.05, "future_return_count": 2}},
                },
            }
        }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_label_override",
        trader_types=["stable"],
        market_state_weight_enabled=False,
        label_spec_overrides_by_trader={
            "stable": {
                "label_family": "raw_return_v1",
                "industry_neutral_label": False,
            }
        },
    )

    assert res["success"] is True
    label_overrides = _require_dict(res["label_spec_overrides_by_trader"])
    stable_label_overrides = _require_dict(label_overrides["stable"])
    industry_neutral_labels = _require_dict(res["industry_neutral_label_by_trader"])
    assert stable_label_overrides["label_family"] == "raw_return_v1"
    assert industry_neutral_labels["stable"] is False

    manifest_path = Path(str(res["manifest_path"]))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["label_family_by_trader"]["stable"] == "raw_return_v1"
    assert manifest["label_version_by_trader"]["stable"] == "label_v7_raw_return_v1_h12"
    assert manifest["industry_neutral_label_by_trader"]["stable"] is False
    assert manifest["training_parameter_snapshot"]["label_spec_overrides_by_trader"]["stable"]["label_family"] == "raw_return_v1"


@pytest.mark.parametrize(
    "label_family",
    ["style_horizon_weighting_v1", "opportunistic_style_horizon_weighting_v1"],
)
def test_train_lgbm_runtime_blocks_research_only_multi_horizon_label_by_default(
    tmp_path,
    monkeypatch,
    label_family: str,
) -> None:
    import share.contracts.stock_selection_feature_supply_registry as feature_reg
    import zservices.training.lgbm_training_runtime as runtime_mod

    runtime_dir, model_dir = _prepare_lgbm_runtime_dirs(tmp_path)
    _patch_lgbm_runtime_defaults(
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
        feature_reg=feature_reg,
        runtime_mod=runtime_mod,
        label_spec={
            "label_version": "label_v7_opportunistic",
            "label_family": "asymmetric_offense_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_multi_horizon_blocked",
        trader_types=["opportunistic"],
        label_spec_overrides_by_trader={
            "opportunistic": {
                "label_family": label_family,
            }
        },
    )

    assert res["success"] is False
    assert res["error"] == (f"research_only_multi_horizon_label_family_blocked:opportunistic:{label_family}")
    assert res["blocked_trader_type"] == "opportunistic"
    assert res["blocked_label_family"] == label_family
    assert res["allow_experimental_research_label_families"] is False


def test_train_lgbm_runtime_allows_research_multi_horizon_label_with_explicit_flag(
    tmp_path,
    monkeypatch,
) -> None:
    import share.contracts.stock_selection_feature_supply_registry as feature_reg
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir, model_dir = _prepare_lgbm_runtime_dirs(tmp_path)
    _patch_lgbm_runtime_defaults(
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
        feature_reg=feature_reg,
        runtime_mod=runtime_mod,
        stock_behavior_runtime=stock_behavior_runtime,
        dataset_service=dataset_service,
        label_spec={
            "label_version": "label_v7_opportunistic",
            "label_family": "asymmetric_offense_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )

    captured_cfg: dict[str, object] = {}

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        request = kwargs["requests"][0]
        captured_cfg["allow_experimental_multi_horizon_label"] = bool(request.cfg.allow_experimental_multi_horizon_label)
        captured_cfg["label_family"] = str(request.cfg.label_family)
        feature_cols = list(request.cfg.feature_cols)
        zeros = np.zeros((2, len(feature_cols)), dtype=float)
        shared_parts = {
            "opportunistic": {
                "parts_X": {"train": [zeros], "val": [zeros], "test": [zeros]},
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2], "val": [2], "test": [2]},
                "group_as_of_dates": {"train": ["2026-02-03"], "val": ["2026-03-03"], "test": ["2026-03-10"]},
                "future_return_parts": {
                    "train": {
                        "5d": [np.asarray([0.08, 0.01])],
                        "10d": [np.asarray([0.10, 0.02])],
                        "20d": [np.asarray([0.05, -0.03])],
                        "60d": [np.asarray([0.02, -0.06])],
                    },
                    "val": {
                        "5d": [np.asarray([0.09, 0.02])],
                        "10d": [np.asarray([0.11, 0.03])],
                        "20d": [np.asarray([0.06, -0.02])],
                        "60d": [np.asarray([0.03, -0.05])],
                    },
                    "test": {
                        "5d": [np.asarray([0.07, 0.01])],
                        "10d": [np.asarray([0.09, 0.02])],
                        "20d": [np.asarray([0.04, -0.02])],
                        "60d": [np.asarray([0.01, -0.04])],
                    },
                },
                "future_max_drawdown_parts": {
                    "train": {
                        "5d": [np.asarray([0.03, 0.08])],
                        "10d": [np.asarray([0.04, 0.09])],
                        "20d": [np.asarray([0.06, 0.12])],
                        "60d": [np.asarray([0.08, 0.18])],
                    },
                    "val": {
                        "5d": [np.asarray([0.03, 0.07])],
                        "10d": [np.asarray([0.04, 0.08])],
                        "20d": [np.asarray([0.05, 0.10])],
                        "60d": [np.asarray([0.07, 0.16])],
                    },
                    "test": {
                        "5d": [np.asarray([0.04, 0.08])],
                        "10d": [np.asarray([0.05, 0.09])],
                        "20d": [np.asarray([0.06, 0.11])],
                        "60d": [np.asarray([0.08, 0.17])],
                    },
                },
            }
        }
        shared_stats = {
            "opportunistic": {
                "success": True,
                "industry_code_map": {},
                "config": {"allow_experimental_multi_horizon_label": False},
                "future_return_diagnostics": {
                    "train": {"5d": {"future_return_mean": 0.045, "future_return_count": 2}},
                    "val": {"5d": {"future_return_mean": 0.055, "future_return_count": 2}},
                    "test": {"5d": {"future_return_mean": 0.04, "future_return_count": 2}},
                },
            }
        }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_multi_horizon_allowed",
        trader_types=["opportunistic"],
        market_state_weight_enabled=False,
        allow_experimental_research_label_families=True,
        label_spec_overrides_by_trader={
            "opportunistic": {
                "label_family": "opportunistic_style_horizon_weighting_v1",
            }
        },
    )

    assert res["success"] is True
    assert captured_cfg["allow_experimental_multi_horizon_label"] is True
    assert captured_cfg["label_family"] == "opportunistic_style_horizon_weighting_v1"
    assert _require_dict(res["training_parameter_snapshot"])["allow_experimental_research_label_families"] is True


def test_train_lgbm_runtime_allows_formal_stable_multi_horizon_label_by_default(
    tmp_path,
    monkeypatch,
) -> None:
    import share.contracts.stock_selection_feature_supply_registry as feature_reg
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    local_cache_root = tmp_path / "local_cache_root"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(local_cache_root))

    _install_dummy_lightgbm(monkeypatch)

    _use_real_feature_supply_registry(monkeypatch=monkeypatch, feature_reg=feature_reg)
    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    monkeypatch.setattr(
        runtime_mod,
        "get_default_lgbm_ranker_label_spec",
        lambda **kwargs: {
            "label_version": "label_v7_stable",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.05,
            "industry_neutral_label": True,
        },
    )
    monkeypatch.setattr(
        stock_behavior_runtime,
        "ensure_stock_behavior_range_ready",
        lambda **kwargs: {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0},
    )
    monkeypatch.setattr(
        dataset_service,
        "evaluate_new_feature_coverage_gate",
        lambda **kwargs: {"passed": True, "failing_features": [], "min_non_nan_ratio": 0.5},
    )

    captured_cfg: dict[str, object] = {}

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        request = kwargs["requests"][0]
        captured_cfg["allow_experimental_multi_horizon_label"] = bool(request.cfg.allow_experimental_multi_horizon_label)
        captured_cfg["label_family"] = str(request.cfg.label_family)
        feature_cols = list(request.cfg.feature_cols)
        zeros = np.zeros((2, len(feature_cols)), dtype=float)
        shared_parts = {
            "stable": {
                "parts_X": {"train": [zeros], "val": [zeros], "test": [zeros]},
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2], "val": [2], "test": [2]},
                "group_as_of_dates": {"train": ["2026-02-03"], "val": ["2026-03-03"], "test": ["2026-03-10"]},
                "future_return_parts": {
                    "train": {
                        "5d": [np.asarray([0.03, 0.01])],
                        "10d": [np.asarray([0.05, 0.02])],
                        "20d": [np.asarray([0.08, -0.02])],
                        "60d": [np.asarray([0.12, -0.05])],
                    },
                    "val": {
                        "5d": [np.asarray([0.03, 0.01])],
                        "10d": [np.asarray([0.05, 0.02])],
                        "20d": [np.asarray([0.08, -0.02])],
                        "60d": [np.asarray([0.12, -0.05])],
                    },
                    "test": {
                        "5d": [np.asarray([0.03, 0.01])],
                        "10d": [np.asarray([0.05, 0.02])],
                        "20d": [np.asarray([0.08, -0.02])],
                        "60d": [np.asarray([0.12, -0.05])],
                    },
                },
                "future_max_drawdown_parts": {
                    "train": {
                        "5d": [np.asarray([0.02, 0.05])],
                        "10d": [np.asarray([0.03, 0.06])],
                        "20d": [np.asarray([0.07, 0.14])],
                        "60d": [np.asarray([0.10, 0.20])],
                    },
                    "val": {
                        "5d": [np.asarray([0.02, 0.05])],
                        "10d": [np.asarray([0.03, 0.06])],
                        "20d": [np.asarray([0.07, 0.14])],
                        "60d": [np.asarray([0.10, 0.20])],
                    },
                    "test": {
                        "5d": [np.asarray([0.02, 0.05])],
                        "10d": [np.asarray([0.03, 0.06])],
                        "20d": [np.asarray([0.07, 0.14])],
                        "60d": [np.asarray([0.10, 0.20])],
                    },
                },
            }
        }
        shared_stats = {
            "stable": {
                "success": True,
                "industry_code_map": {},
                "config": {"allow_experimental_multi_horizon_label": False},
            }
        }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_stable_multi_horizon_allowed",
        trader_types=["stable"],
        market_state_weight_enabled=False,
        label_spec_overrides_by_trader={
            "stable": {
                "label_family": "stable_compounding_consistency_v1",
            }
        },
    )

    assert res["success"] is True
    assert captured_cfg["allow_experimental_multi_horizon_label"] is False
    assert captured_cfg["label_family"] == "stable_compounding_consistency_v1"
    assert _require_dict(res["training_parameter_snapshot"])["allow_experimental_research_label_families"] is False


def test_train_lgbm_runtime_allows_formal_stable_quality_floor_label_by_default(
    tmp_path,
    monkeypatch,
) -> None:
    import share.contracts.stock_selection_feature_supply_registry as feature_reg
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    local_cache_root = tmp_path / "local_cache_root"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(local_cache_root))

    _install_dummy_lightgbm(monkeypatch)

    _use_real_feature_supply_registry(monkeypatch=monkeypatch, feature_reg=feature_reg)
    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    monkeypatch.setattr(
        runtime_mod,
        "get_default_lgbm_ranker_label_spec",
        lambda **kwargs: {
            "label_version": "label_v7_stable_quality_floor",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.05,
            "industry_neutral_label": True,
        },
    )
    monkeypatch.setattr(
        stock_behavior_runtime,
        "ensure_stock_behavior_range_ready",
        lambda **kwargs: {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0},
    )
    monkeypatch.setattr(
        dataset_service,
        "evaluate_new_feature_coverage_gate",
        lambda **kwargs: {"passed": True, "failing_features": [], "min_non_nan_ratio": 0.5},
    )

    captured_cfg: dict[str, object] = {}

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        request = kwargs["requests"][0]
        captured_cfg["allow_experimental_multi_horizon_label"] = bool(request.cfg.allow_experimental_multi_horizon_label)
        captured_cfg["label_family"] = str(request.cfg.label_family)
        feature_cols = list(request.cfg.feature_cols)
        zeros = np.zeros((2, len(feature_cols)), dtype=float)
        shared_parts = {
            "stable": {
                "parts_X": {
                    "train": [zeros],
                    "val": [zeros],
                    "test": [zeros],
                },
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2], "val": [2], "test": [2]},
                "group_as_of_dates": {"train": ["2026-02-03"], "val": ["2026-03-03"], "test": ["2026-03-10"]},
                "future_return_parts": {
                    "train": {
                        "5d": [np.asarray([0.03, 0.01])],
                        "10d": [np.asarray([0.05, 0.02])],
                        "20d": [np.asarray([0.08, -0.02])],
                        "60d": [np.asarray([0.12, -0.05])],
                    },
                    "val": {
                        "5d": [np.asarray([0.03, 0.01])],
                        "10d": [np.asarray([0.05, 0.02])],
                        "20d": [np.asarray([0.08, -0.02])],
                        "60d": [np.asarray([0.12, -0.05])],
                    },
                    "test": {
                        "5d": [np.asarray([0.03, 0.01])],
                        "10d": [np.asarray([0.05, 0.02])],
                        "20d": [np.asarray([0.08, -0.02])],
                        "60d": [np.asarray([0.12, -0.05])],
                    },
                },
                "future_max_drawdown_parts": {
                    "train": {
                        "5d": [np.asarray([0.02, 0.05])],
                        "10d": [np.asarray([0.03, 0.06])],
                        "20d": [np.asarray([0.07, 0.14])],
                        "60d": [np.asarray([0.10, 0.20])],
                    },
                    "val": {
                        "5d": [np.asarray([0.02, 0.05])],
                        "10d": [np.asarray([0.03, 0.06])],
                        "20d": [np.asarray([0.07, 0.14])],
                        "60d": [np.asarray([0.10, 0.20])],
                    },
                    "test": {
                        "5d": [np.asarray([0.02, 0.05])],
                        "10d": [np.asarray([0.03, 0.06])],
                        "20d": [np.asarray([0.07, 0.14])],
                        "60d": [np.asarray([0.10, 0.20])],
                    },
                },
            }
        }
        shared_stats = {
            "stable": {
                "success": True,
                "industry_code_map": {},
                "config": {"allow_experimental_multi_horizon_label": False},
            }
        }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_stable_quality_floor_allowed",
        trader_types=["stable"],
        market_state_weight_enabled=False,
        label_spec_overrides_by_trader={
            "stable": {
                "label_family": "stable_compounding_quality_floor_v1",
            }
        },
    )

    assert res["success"] is True
    assert captured_cfg["allow_experimental_multi_horizon_label"] is False
    assert captured_cfg["label_family"] == "stable_compounding_quality_floor_v1"
    assert _require_dict(res["training_parameter_snapshot"])["allow_experimental_research_label_families"] is False


def test_train_lgbm_runtime_accepts_formal_explorer_multi_horizon_label_by_default(tmp_path, monkeypatch) -> None:
    import share.contracts.stock_selection_feature_supply_registry as feature_reg
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    local_cache_root = tmp_path / "local_cache_root"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(local_cache_root))

    _install_dummy_lightgbm(monkeypatch)

    _use_real_feature_supply_registry(monkeypatch=monkeypatch, feature_reg=feature_reg)
    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    monkeypatch.setattr(
        runtime_mod,
        "get_default_lgbm_ranker_label_spec",
        lambda **kwargs: {
            "label_version": "label_v7_explorer_horizon_confirmation",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.05,
            "industry_neutral_label": True,
        },
    )
    monkeypatch.setattr(
        stock_behavior_runtime,
        "ensure_stock_behavior_range_ready",
        lambda **kwargs: {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0},
    )
    monkeypatch.setattr(
        dataset_service,
        "evaluate_new_feature_coverage_gate",
        lambda **kwargs: {"passed": True, "failing_features": [], "min_non_nan_ratio": 0.5},
    )

    captured_cfg: dict[str, object] = {}

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        request = kwargs["requests"][0]
        captured_cfg["allow_experimental_multi_horizon_label"] = bool(request.cfg.allow_experimental_multi_horizon_label)
        captured_cfg["label_family"] = str(request.cfg.label_family)
        feature_cols = list(request.cfg.feature_cols)
        zeros = np.zeros((2, len(feature_cols)), dtype=float)
        shared_parts = {
            "explorer": {
                "parts_X": {
                    "train": [zeros],
                    "val": [zeros],
                    "test": [zeros],
                },
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2], "val": [2], "test": [2]},
                "group_as_of_dates": {"train": ["2026-02-03"], "val": ["2026-03-03"], "test": ["2026-03-10"]},
                "future_return_parts": {
                    "train": {
                        "5d": [np.asarray([0.03, 0.05])],
                        "10d": [np.asarray([0.04, 0.07])],
                        "20d": [np.asarray([0.06, 0.10])],
                        "60d": [np.asarray([0.04, 0.08])],
                    },
                    "val": {
                        "5d": [np.asarray([0.03, 0.05])],
                        "10d": [np.asarray([0.04, 0.07])],
                        "20d": [np.asarray([0.06, 0.10])],
                        "60d": [np.asarray([0.04, 0.08])],
                    },
                    "test": {
                        "5d": [np.asarray([0.03, 0.05])],
                        "10d": [np.asarray([0.04, 0.07])],
                        "20d": [np.asarray([0.06, 0.10])],
                        "60d": [np.asarray([0.04, 0.08])],
                    },
                },
                "future_max_drawdown_parts": {
                    "train": {
                        "20d": [np.asarray([0.12, 0.14])],
                        "60d": [np.asarray([0.18, 0.20])],
                    },
                    "val": {
                        "20d": [np.asarray([0.12, 0.14])],
                        "60d": [np.asarray([0.18, 0.20])],
                    },
                    "test": {
                        "20d": [np.asarray([0.12, 0.14])],
                        "60d": [np.asarray([0.18, 0.20])],
                    },
                },
            }
        }
        shared_stats = {
            "explorer": {
                "success": True,
                "industry_code_map": {},
                "config": {"allow_experimental_multi_horizon_label": False},
            }
        }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_explorer_horizon_confirmation_allowed",
        trader_types=["explorer"],
        market_state_weight_enabled=False,
        label_spec_overrides_by_trader={
            "explorer": {
                "label_family": "explorer_repair_horizon_confirmation_v1",
            }
        },
    )

    assert res["success"] is True
    assert captured_cfg["allow_experimental_multi_horizon_label"] is False
    assert captured_cfg["label_family"] == "explorer_repair_horizon_confirmation_v1"
    assert _require_dict(res["training_parameter_snapshot"])["allow_experimental_research_label_families"] is False


def test_partial_quality_snapshot_cannot_replace_shared_latest_pointer() -> None:
    from zservices.training.lgbm_training_runtime_output_helpers import (
        _quality_snapshot_covers_all_formal_traders,
    )

    assert _quality_snapshot_covers_all_formal_traders({"by_trader": {"stable": {}, "trend": {}, "opportunistic": {}, "explorer": {}}})
    assert not _quality_snapshot_covers_all_formal_traders({"by_trader": {"opportunistic": {}, "explorer": {}}})


def test_feature_scope_experiment_adds_to_formal_v11_1_scope() -> None:
    from zservices.training.lgbm_training_runtime_ranker_config import (
        _default_formal_v11_feature_scope_spec_by_trader,
        _merge_feature_scope_spec_with_formal_baseline,
    )

    formal_scope = _default_formal_v11_feature_scope_spec_by_trader(
        trader_types=["explorer"],
        feature_set_version="stock_selection_features_v11_1_energy_profile_trader_specific",
    )
    merged = _merge_feature_scope_spec_with_formal_baseline(
        trader_types=["explorer"],
        formal_baseline=formal_scope,
        experiment_overlay={
            "by_trader": {
                "explorer": {
                    "scope_id": "explorer_minus_amplitude_watch_v1",
                    "excluded_features": ["amplitude_mean_20d"],
                }
            }
        },
    )

    explorer = _require_dict(_require_dict(merged["by_trader"])["explorer"])
    assert explorer["scope_id"] == "explorer_minus_amplitude_watch_v1"
    assert set(_require_str_list(explorer["excluded_features"])) == {
        "amplitude_mean_20d",
        "relative_strength_20d",
        "volume_ratio_10d",
    }


def test_train_lgbm_runtime_can_exclude_stock_behavior_group_for_repair_scope(tmp_path, monkeypatch) -> None:
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    _install_dummy_lightgbm(monkeypatch)

    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    monkeypatch.setattr(
        runtime_mod,
        "get_default_lgbm_ranker_label_spec",
        lambda **kwargs: {
            "label_version": "label_v7_stable",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )
    stock_behavior_calls = {"count": 0}

    def _fake_stock_behavior_ready(**kwargs):  # noqa: ANN003
        stock_behavior_calls["count"] += 1
        return {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0}

    monkeypatch.setattr(stock_behavior_runtime, "ensure_stock_behavior_range_ready", _fake_stock_behavior_ready)
    monkeypatch.setattr(
        dataset_service,
        "evaluate_new_feature_coverage_gate",
        lambda **kwargs: {"passed": True, "failing_features": [], "min_non_nan_ratio": 0.5},
    )

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        feature_cols = list(kwargs["requests"][0].cfg.feature_cols)
        assert "amplitude_mean_20d" not in feature_cols
        assert "crash_tail_ratio_20d" not in feature_cols

        def _group(env: float, conf: float, risk: float, trend: float) -> np.ndarray:
            arr = np.zeros((2, len(feature_cols)), dtype=float)
            _set_market_probability_state(arr, feature_cols, env=env, conf=conf, risk=risk, trend=trend)
            return arr

        shared_parts = {
            "stable": {
                "parts_X": {
                    "train": [_group(1.0, 1.0, 1.0, 1.0), _group(3.0, 1.0, 3.0, -1.0)],
                    "val": [_group(1.0, 1.0, 1.0, 1.0)],
                    "test": [_group(1.0, 1.0, 1.0, 1.0)],
                },
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int), np.asarray([3, 0], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2, 2], "val": [2], "test": [2]},
                "group_as_of_dates": {
                    "train": ["2026-02-03", "2025-02-03"],
                    "val": ["2026-03-03"],
                    "test": ["2026-03-10"],
                },
                "future_return_parts": {
                    "train": {"5d": [np.asarray([0.08, 0.01]), np.asarray([0.05, -0.02])], "10d": [], "20d": [], "60d": []},
                    "val": {"5d": [np.asarray([0.10, 0.02])], "10d": [], "20d": [], "60d": []},
                    "test": {"5d": [np.asarray([0.09, 0.01])], "10d": [], "20d": [], "60d": []},
                },
            }
        }
        shared_stats = {
            "stable": {
                "success": True,
                "industry_code_map": {},
                "config": {},
                "future_return_diagnostics": {
                    "train": {"5d": {"future_return_mean": 0.03, "future_return_count": 4}},
                    "val": {"5d": {"future_return_mean": 0.06, "future_return_count": 2}},
                    "test": {"5d": {"future_return_mean": 0.05, "future_return_count": 2}},
                },
            }
        }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_exclude_stock_behavior",
        trader_types=["stable"],
        excluded_feature_groups=["stock_behavior_daily_frame"],
    )

    assert res["success"] is True
    assert stock_behavior_calls["count"] == 0
    assert res["as_of_date"] == "2026-03-26"
    assert res["job_id"] == "demo_job_exclude_stock_behavior"
    parameter_snapshot = _require_dict(res["training_parameter_snapshot"])
    assert parameter_snapshot["lgbm_execution_policy"] == "deterministic_colwise_v1"
    assert _require_dict(parameter_snapshot["resolved_lgbm_ranker_params"])["deterministic"] is True
    assert _require_dict(parameter_snapshot["resolved_lgbm_ranker_params"])["force_col_wise"] is True
    assert parameter_snapshot["excluded_feature_groups"] == ["stock_behavior_daily_frame"]
    assert "amplitude_mean_20d" in _require_str_list(parameter_snapshot["resolved_excluded_feature_names"])
    assert parameter_snapshot["feature_scope_signature"] == "fgx_stock_behavior_daily_frame"
    assert res["training_profile_id"] == "stock_selection_lgbm_profile_6m_td42_msw_soft_v2"

    manifest_path = Path(str(res["manifest_path"]))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert "amplitude_mean_20d" not in list(manifest["feature_cols"])
    assert manifest["training_parameter_snapshot"]["excluded_feature_groups"] == ["stock_behavior_daily_frame"]
    assert manifest["metadata"]["stock_selection_quality_status"] == "ready"
    assert manifest["feature_scope_by_trader"]["stable"] == "fgx_stock_behavior_daily_frame"
    assert manifest["feature_scope_signature_by_trader"]["stable"] == "fgx_stock_behavior_daily_frame"
    assert manifest["metadata"]["ic_ir_summary"]["stable"]["status"] == "ready"
    assert manifest["metadata"]["ic_ir_summary"]["stable"]["rank_ic_by_horizon"]["5d"]["sample_days"] == 1
    assert "60d" in manifest["metadata"]["ic_ir_summary"]["stable"]["rank_ic_by_horizon"]
    assert manifest["stock_selection_quality_snapshot_path"] == ""
    assert "stock_selection_quality_history/" in str(manifest["stock_selection_quality_frozen_snapshot_path"])
    assert manifest["metadata"]["ic_ir_summary"]["stable"]["source_path"] == manifest["stock_selection_quality_frozen_snapshot_path"]
    price_input_identity = _require_dict(manifest["price_input_identity"])
    assert price_input_identity["identity_scope"] == ("daily_snapshot_range_count_metadata_sha256_v1")
    stock_daily_identity = _require_dict(price_input_identity["stock_daily"])
    assert isinstance(stock_daily_identity["file_count"], int)
    assert len(str(stock_daily_identity["metadata_sha256"])) == 64
    assert "files" not in stock_daily_identity

    model_path = Path(str(manifest["models"][0]["model_path"]))
    payload = pickle.loads(model_path.read_bytes())
    assert payload["price_adjustment_semantics"] == "raw_ohlcv_v1"
    assert payload["training_profile_id"] == "stock_selection_lgbm_profile_6m_td42_msw_soft_v2"
    assert payload["dataset_weight_summary"]["split_summary"]["train"]["groups"] == 2
    assert payload["future_return_diagnostics"]["val"]["5d"]["future_return_count"] == 1
    assert payload["future_return_diagnostics"]["test"]["5d"]["future_return_count"] == 1
    stock_selection_quality_snapshot_path = res["stock_selection_quality_snapshot_path"]
    assert isinstance(stock_selection_quality_snapshot_path, str)
    assert stock_selection_quality_snapshot_path == ""
    assert "stock_selection_quality_history/" in str(res["stock_selection_quality_frozen_snapshot_path"])
    assert res["stock_selection_quality_history_path"] == res["stock_selection_quality_frozen_snapshot_path"]
    quality_summary_by_trader = _require_dict(res["stock_selection_quality_summary_by_trader"])
    assert _require_dict(quality_summary_by_trader["stable"])["status"] == "ready"


def test_train_lgbm_runtime_repair_soft_drop_can_continue_experiment(tmp_path, monkeypatch) -> None:
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    _install_dummy_lightgbm(monkeypatch)

    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    monkeypatch.setattr(
        runtime_mod,
        "get_default_lgbm_ranker_label_spec",
        lambda **kwargs: {
            "label_version": "label_v7_stable",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )
    monkeypatch.setattr(
        stock_behavior_runtime,
        "ensure_stock_behavior_range_ready",
        lambda **kwargs: {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0},
    )

    failing_features = {"amplitude_mean_20d", "limit_up_like_freq_60d", "crash_tail_ratio_20d"}

    def _fake_gate(*, feature_cols, **kwargs):  # noqa: ANN003
        feature_cols = list(feature_cols)
        failing = [{"feature": name, "non_nan_ratio": 0.0, "min_non_nan_ratio": 0.5} for name in feature_cols if name in failing_features]
        return {
            "passed": len(failing) == 0,
            "failing_new_features": list(failing),
            "min_non_nan_ratio": 0.5,
            "new_feature_cols": list(feature_cols),
            "gated_new_feature_cols": list(feature_cols),
        }

    monkeypatch.setattr(dataset_service, "evaluate_new_feature_coverage_gate", _fake_gate)

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        feature_cols = list(kwargs["requests"][0].cfg.feature_cols)
        idx_amp = feature_cols.index("amplitude_mean_20d")
        idx_limit = feature_cols.index("limit_up_like_freq_60d")
        idx_crash = feature_cols.index("crash_tail_ratio_20d")

        def _group(env: float, conf: float, risk: float, trend: float) -> np.ndarray:
            arr = np.zeros((2, len(feature_cols)), dtype=float)
            _set_market_probability_state(arr, feature_cols, env=env, conf=conf, risk=risk, trend=trend)
            arr[:, idx_amp] = np.nan
            arr[:, idx_limit] = np.nan
            arr[:, idx_crash] = np.nan
            return arr

        shared_parts = {
            "stable": {
                "parts_X": {
                    "train": [_group(1.0, 1.0, 1.0, 1.0), _group(3.0, 1.0, 3.0, -1.0)],
                    "val": [_group(1.0, 1.0, 1.0, 1.0)],
                    "test": [_group(1.0, 1.0, 1.0, 1.0)],
                },
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int), np.asarray([3, 0], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2, 2], "val": [2], "test": [2]},
                "group_as_of_dates": {
                    "train": ["2026-02-03", "2025-02-03"],
                    "val": ["2026-03-03"],
                    "test": ["2026-03-10"],
                },
                "future_return_parts": {
                    "train": {"5d": [np.asarray([0.08, 0.01]), np.asarray([0.05, -0.02])], "10d": [], "20d": [], "60d": []},
                    "val": {"5d": [np.asarray([0.10, 0.02])], "10d": [], "20d": [], "60d": []},
                    "test": {"5d": [np.asarray([0.09, 0.01])], "10d": [], "20d": [], "60d": []},
                },
            }
        }
        shared_stats = {
            "stable": {
                "success": True,
                "industry_code_map": {},
                "config": {},
                "future_return_diagnostics": {
                    "train": {"5d": {"future_return_mean": 0.03, "future_return_count": 4}},
                    "val": {"5d": {"future_return_mean": 0.06, "future_return_count": 2}},
                    "test": {"5d": {"future_return_mean": 0.05, "future_return_count": 2}},
                },
            }
        }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_repair_soft_drop",
        trader_types=["stable"],
        new_feature_coverage_gate_mode="repair_soft_drop",
    )

    assert res["success"] is True
    manifest_path = Path(str(res["manifest_path"]))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["training_parameter_snapshot"]["new_feature_coverage_gate_mode"] == "repair_soft_drop"
    assert "amplitude_mean_20d" not in list(manifest["feature_cols"])
    assert "limit_up_like_freq_60d" not in list(manifest["feature_cols"])
    assert "crash_tail_ratio_20d" not in list(manifest["feature_cols"])
    model_path = Path(str(manifest["models"][0]["model_path"]))
    payload = pickle.loads(model_path.read_bytes())
    assert payload["data_quality"]["gate_mode"] == "repair_soft_drop"
    assert payload["data_quality"]["soft_dropped_features"] == [
        "amplitude_mean_20d",
        "limit_up_like_freq_60d",
        "crash_tail_ratio_20d",
    ]
    expected_alerts = [
        {
            "alert_code": "repair_soft_drop_applied",
            "severity": "warning",
            "trader_type": "stable",
            "reason": "new_features_insufficient_coverage",
            "soft_dropped_features": [
                "amplitude_mean_20d",
                "limit_up_like_freq_60d",
                "crash_tail_ratio_20d",
            ],
            "action_required": "review_missing_feature_coverage_before_adopt_or_rerun",
        }
    ]
    assert manifest["data_quality_alerts"] == expected_alerts
    assert res["data_quality_alerts"] == expected_alerts


def test_train_lgbm_runtime_supports_per_trader_feature_scope_groups(tmp_path, monkeypatch) -> None:
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    _install_dummy_lightgbm(monkeypatch)

    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    monkeypatch.setattr(
        runtime_mod,
        "get_default_lgbm_ranker_label_spec",
        lambda **kwargs: {
            "label_version": f"label_v7_{kwargs.get('trader_type')}",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )
    monkeypatch.setattr(
        stock_behavior_runtime,
        "ensure_stock_behavior_range_ready",
        lambda **kwargs: {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0},
    )
    monkeypatch.setattr(
        dataset_service,
        "evaluate_new_feature_coverage_gate",
        lambda **kwargs: {"passed": True, "failing_features": [], "min_non_nan_ratio": 0.5},
    )
    build_calls: list[dict[str, object]] = []

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        requests = list(kwargs["requests"])
        trader_names = [str(req.trader_type) for req in requests]
        feature_cols_by_trader = {str(req.trader_type): list(req.cfg.feature_cols) for req in requests}
        build_calls.append({"traders": trader_names, "feature_cols_by_trader": feature_cols_by_trader})

        def _group(feature_cols: list[str], env: float, conf: float, risk: float, trend: float) -> np.ndarray:
            arr = np.zeros((2, len(feature_cols)), dtype=float)
            _set_market_probability_state(arr, feature_cols, env=env, conf=conf, risk=risk, trend=trend)
            return arr

        shared_parts: dict[str, object] = {}
        shared_stats: dict[str, object] = {}
        for req in requests:
            trader_type = str(req.trader_type)
            trader_feature_cols = feature_cols_by_trader[trader_type]
            shared_parts[trader_type] = {
                "parts_X": {
                    "train": [
                        _group(trader_feature_cols, 1.0, 1.0, 1.0, 1.0),
                        _group(trader_feature_cols, 3.0, 1.0, 3.0, -1.0),
                    ],
                    "val": [_group(trader_feature_cols, 1.0, 1.0, 1.0, 1.0)],
                    "test": [_group(trader_feature_cols, 1.0, 1.0, 1.0, 1.0)],
                },
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int), np.asarray([3, 0], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2, 2], "val": [2], "test": [2]},
                "group_as_of_dates": {
                    "train": ["2026-02-03", "2025-02-03"],
                    "val": ["2026-03-03"],
                    "test": ["2026-03-10"],
                },
                "future_return_parts": {
                    "train": {"5d": [np.asarray([0.08, 0.01]), np.asarray([0.05, -0.02])], "10d": [], "20d": [], "60d": []},
                    "val": {"5d": [np.asarray([0.10, 0.02])], "10d": [], "20d": [], "60d": []},
                    "test": {"5d": [np.asarray([0.09, 0.01])], "10d": [], "20d": [], "60d": []},
                },
            }
            shared_stats[trader_type] = {
                "success": True,
                "industry_code_map": {},
                "config": {},
                "future_return_diagnostics": {
                    "train": {"5d": {"future_return_mean": 0.03, "future_return_count": 4}},
                    "val": {"5d": {"future_return_mean": 0.06, "future_return_count": 2}},
                    "test": {"5d": {"future_return_mean": 0.05, "future_return_count": 2}},
                },
            }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_per_trader_scope",
        trader_types=["stable", "trend"],
        feature_scope_spec_by_trader={
            "by_trader": {
                "stable": {
                    "scope_id": "stable_minus_crash_tail_v1",
                    "excluded_features": ["crash_tail_ratio_20d"],
                    "fit_reason": "stable 更适合先压低 crash tail 暴露，减少尾部急跌伤害。",
                    "expected_money_improvement": "优先看 stable 的 20d/60d top10 avg_return 是否改善。",
                    "risk_guardrail": "不要因为防尾部而把 stable 变成完全不敢参与。",
                }
            },
            "scope_evidence_run_ids": ["selector_quality_repair_225238"],
            "scope_decision_note": "stable 先减 crash_tail 暴露；trend 暂保留共享基线",
        },
    )

    assert res["success"] is True
    assert len(build_calls) == 1
    shared_call = build_calls[0]
    assert shared_call["traders"] == ["stable", "trend"]
    feature_cols_by_trader = _require_dict(shared_call["feature_cols_by_trader"])
    stable_feature_cols = _require_str_list(feature_cols_by_trader["stable"])
    trend_feature_cols = _require_str_list(feature_cols_by_trader["trend"])
    assert "crash_tail_ratio_20d" not in stable_feature_cols
    assert "crash_tail_ratio_20d" in trend_feature_cols
    feature_scope_by_trader = _require_dict(res["feature_scope_by_trader"])
    feature_scope_signature_by_trader = _require_dict(res["feature_scope_signature_by_trader"])
    assert feature_scope_by_trader["stable"] == "stable_minus_crash_tail_v1"
    assert feature_scope_signature_by_trader["trend"] == "shared_scope_all_traders"
    assert res["scope_evidence_run_ids"] == ["selector_quality_repair_225238"]
    assert res["paired_control_run_id"] == ""
    assert res["paired_control_role"] == ""
    manifest_path = Path(str(res["manifest_path"]))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["feature_scope_by_trader"]["stable"] == "stable_minus_crash_tail_v1"
    assert manifest["paired_control_run_id"] == ""
    assert manifest["paired_control_role"] == ""
    assert manifest["feature_scope_details_by_trader"]["stable"]["excluded_features"] == ["crash_tail_ratio_20d"]
    assert "crash_tail_ratio_20d" not in manifest["feature_scope_details_by_trader"]["stable"]["feature_cols"]
    assert "压低 crash tail 暴露" in manifest["feature_scope_details_by_trader"]["stable"]["fit_reason"]
    assert "20d/60d top10 avg_return" in manifest["feature_scope_details_by_trader"]["stable"]["expected_money_improvement"]
    assert "不敢参与" in manifest["feature_scope_details_by_trader"]["stable"]["risk_guardrail"]
    assert manifest["feature_scope_details_by_trader"]["trend"]["scope_id"] == "shared_scope_all_traders"


def test_train_lgbm_runtime_defaults_v11_1_to_stable_heat_and_non_stable_energy(tmp_path, monkeypatch) -> None:
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    _install_dummy_lightgbm(monkeypatch)

    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    monkeypatch.setattr(
        runtime_mod,
        "get_default_lgbm_ranker_label_spec",
        lambda **kwargs: {
            "label_version": f"label_v7_{kwargs.get('trader_type')}",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )
    monkeypatch.setattr(
        stock_behavior_runtime,
        "ensure_stock_behavior_range_ready",
        lambda **kwargs: {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0},
    )
    monkeypatch.setattr(
        dataset_service,
        "evaluate_new_feature_coverage_gate",
        lambda **kwargs: {"passed": True, "failing_features": [], "min_non_nan_ratio": 0.5},
    )
    build_calls: list[dict[str, object]] = []

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        requests = list(kwargs["requests"])
        trader_names = [str(req.trader_type) for req in requests]
        feature_cols_by_trader = {str(req.trader_type): list(req.cfg.feature_cols) for req in requests}
        build_calls.append({"traders": trader_names, "feature_cols_by_trader": feature_cols_by_trader})

        def _group(feature_cols: list[str]) -> np.ndarray:
            arr = np.zeros((2, len(feature_cols)), dtype=float)
            _set_market_probability_state(arr, feature_cols, env=1.0, conf=1.0, risk=1.0, trend=1.0)
            return arr

        shared_parts: dict[str, object] = {}
        shared_stats: dict[str, object] = {}
        for req in requests:
            trader_type = str(req.trader_type)
            trader_feature_cols = feature_cols_by_trader[trader_type]
            shared_parts[trader_type] = {
                "parts_X": {
                    "train": [_group(trader_feature_cols), _group(trader_feature_cols)],
                    "val": [_group(trader_feature_cols)],
                    "test": [_group(trader_feature_cols)],
                },
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int), np.asarray([3, 0], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2, 2], "val": [2], "test": [2]},
                "group_as_of_dates": {
                    "train": ["2026-02-03", "2025-02-03"],
                    "val": ["2026-03-03"],
                    "test": ["2026-03-10"],
                },
                "future_return_parts": {
                    "train": {"5d": [np.asarray([0.08, 0.01]), np.asarray([0.05, -0.02])], "10d": [], "20d": [], "60d": []},
                    "val": {"5d": [np.asarray([0.10, 0.02])], "10d": [], "20d": [], "60d": []},
                    "test": {"5d": [np.asarray([0.09, 0.01])], "10d": [], "20d": [], "60d": []},
                },
            }
            shared_stats[trader_type] = {
                "success": True,
                "industry_code_map": {},
                "config": {},
                "future_return_diagnostics": {
                    "train": {"5d": {"future_return_mean": 0.03, "future_return_count": 4}},
                    "val": {"5d": {"future_return_mean": 0.06, "future_return_count": 2}},
                    "test": {"5d": {"future_return_mean": 0.05, "future_return_count": 2}},
                },
            }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_formal_v11_default_scopes",
        trader_types=["stable", "trend"],
    )

    assert res["success"] is True
    assert len(build_calls) == 1
    shared_call = build_calls[0]
    assert shared_call["traders"] == ["stable", "trend"]
    feature_cols_by_trader = _require_dict(shared_call["feature_cols_by_trader"])
    stable_feature_cols = _require_str_list(feature_cols_by_trader["stable"])
    trend_feature_cols = _require_str_list(feature_cols_by_trader["trend"])
    for name in ("structure_pullback_quality", "structure_distribution_risk_score"):
        assert name in stable_feature_cols
        assert name in trend_feature_cols
    for name in ("relative_strength_20d", "volume_ratio_10d"):
        assert name in stable_feature_cols
        assert name not in trend_feature_cols
    for name in (
        "amount_ratio_10v10",
        "volume_ratio_10v10",
        "energy_confirm_uptrend",
        "energy_stall_risk",
        "quiet_pullback_quality",
    ):
        assert name not in stable_feature_cols
        assert name in trend_feature_cols
    assert res["feature_set_version"] == "stock_selection_features_v11_1_energy_profile_trader_specific"
    feature_scope_by_trader = _require_dict(res["feature_scope_by_trader"])
    assert feature_scope_by_trader["stable"] == "stable_v11_1_structure_plus_market_heat_no_energy_v1"
    assert feature_scope_by_trader["trend"] == "trend_v11_1_structure_plus_energy_v1"
    manifest = json.loads(Path(str(res["manifest_path"])).read_text(encoding="utf-8"))
    assert manifest["feature_scope_details_by_trader"]["stable"]["excluded_features"] == [
        "amount_ratio_10v10",
        "volume_ratio_10v10",
        "energy_confirm_uptrend",
        "energy_stall_risk",
        "quiet_pullback_quality",
    ]
    assert manifest["feature_scope_details_by_trader"]["trend"]["excluded_features"] == [
        "relative_strength_20d",
        "volume_ratio_10d",
    ]


def test_train_lgbm_runtime_supports_explicit_v7_sector_resonance_candidate_feature_set(tmp_path, monkeypatch) -> None:
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    _install_dummy_lightgbm(monkeypatch)

    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    monkeypatch.setattr(
        runtime_mod,
        "get_default_lgbm_ranker_label_spec",
        lambda **kwargs: {
            "label_version": "label_v7_stable",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )
    monkeypatch.setattr(
        stock_behavior_runtime,
        "ensure_stock_behavior_range_ready",
        lambda **kwargs: {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0},
    )
    monkeypatch.setattr(
        dataset_service,
        "evaluate_new_feature_coverage_gate",
        lambda **kwargs: {"passed": True, "failing_features": [], "min_non_nan_ratio": 0.5},
    )
    build_calls: list[dict[str, object]] = []

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        requests = list(kwargs["requests"])
        cfg = requests[0].cfg
        feature_cols = list(cfg.feature_cols)
        build_calls.append(
            {
                "feature_set_version": str(cfg.feature_set_version),
                "feature_cols": feature_cols,
            }
        )

        def _group() -> np.ndarray:
            arr = np.zeros((2, len(feature_cols)), dtype=float)
            if "sector_heat_resonance_score" in feature_cols:
                arr[:, feature_cols.index("sector_heat_resonance_score")] = [0.8, 0.2]
            return arr

        shared_parts = {
            "stable": {
                "parts_X": {"train": [_group(), _group()], "val": [_group()], "test": [_group()]},
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int), np.asarray([3, 0], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2, 2], "val": [2], "test": [2]},
                "group_as_of_dates": {
                    "train": ["2026-02-03", "2025-02-03"],
                    "val": ["2026-03-03"],
                    "test": ["2026-03-10"],
                },
                "future_return_parts": {
                    "train": {"5d": [np.asarray([0.08, 0.01]), np.asarray([0.05, -0.02])], "10d": [], "20d": [], "60d": []},
                    "val": {"5d": [np.asarray([0.10, 0.02])], "10d": [], "20d": [], "60d": []},
                    "test": {"5d": [np.asarray([0.09, 0.01])], "10d": [], "20d": [], "60d": []},
                },
            }
        }
        shared_stats = {
            "stable": {
                "success": True,
                "industry_code_map": {},
                "config": {},
                "future_return_diagnostics": {
                    "train": {"5d": {"future_return_mean": 0.03, "future_return_count": 4}},
                    "val": {"5d": {"future_return_mean": 0.06, "future_return_count": 2}},
                    "test": {"5d": {"future_return_mean": 0.05, "future_return_count": 2}},
                },
            }
        }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_v7_sector_resonance_candidate",
        trader_types=["stable"],
        market_state_weight_enabled=False,
        feature_set_version_override="stock_selection_features_v7_sector_resonance_candidate",
    )

    assert res["success"] is True
    assert build_calls[0]["feature_set_version"] == "stock_selection_features_v7_sector_resonance_candidate"
    feature_cols = _require_str_list(build_calls[0]["feature_cols"])
    assert "sector_heat_resonance_score" in feature_cols
    assert "sector_heat_resonance_level_code" not in feature_cols
    assert "sector_heat_trend_phase_code" not in feature_cols
    assert "sector_heat_level_code" not in feature_cols
    assert res["feature_set_version"] == "stock_selection_features_v7_sector_resonance_candidate"
    assert res["feature_contract_source"] == "candidate_v7_sector_resonance_preset"
    manifest = json.loads(Path(str(res["manifest_path"])).read_text(encoding="utf-8"))
    assert manifest["feature_set_version"] == "stock_selection_features_v7_sector_resonance_candidate"
    assert manifest["training_parameter_snapshot"]["feature_contract_source"] == "candidate_v7_sector_resonance_preset"
    assert manifest["training_parameter_snapshot"]["feature_set_version_override"] == (
        "stock_selection_features_v7_sector_resonance_candidate"
    )
    assert manifest["recipe_identity"]["fields"]["feature_set_version_override"] == (
        "stock_selection_features_v7_sector_resonance_candidate"
    )
    from zservices.trading.stock_selector_auto_promotion_service import _recipe_identity_gate

    candidate_recipe = {
        **manifest["training_parameter_snapshot"],
        "risk_adjusted_label": manifest["risk_adjusted_label"],
        "risk_adjusted_epsilon": manifest["risk_adjusted_epsilon"],
        "industry_neutral_label": manifest["industry_neutral_label"],
    }
    recipe_gate = _recipe_identity_gate(
        manifest=manifest,
        prequential_oos_evidence={"candidate_recipe": candidate_recipe},
    )
    assert recipe_gate["ready"] is True
    assert "sector_heat_resonance_score" in manifest["feature_cols"]


def test_lgbm_ranker_feature_contract_supports_v8_large_order_flow_candidate() -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod
    from zservices.data.stock_behavior_runtime import STOCK_BEHAVIOR_FEATURE_COLUMNS

    contract = runtime_mod._resolve_lgbm_ranker_feature_contract(
        requested_feature_set_version="stock_selection_features_v8_large_order_flow_candidate",
    )

    assert contract["feature_set_version"] == "stock_selection_features_v8_large_order_flow_candidate"
    assert contract["feature_contract_source"] == "candidate_v8_large_order_flow_preset"
    assert "large_order_buy_ratio" in contract["feature_cols"]
    assert "large_order_net_buy_ratio" in contract["feature_cols"]
    assert "large_order_net_buy_amount" in contract["feature_cols"]
    for name in STOCK_BEHAVIOR_FEATURE_COLUMNS:
        assert name in contract["feature_cols"]
    assert "sector_heat_resonance_score" not in contract["feature_cols"]


def test_lgbm_ranker_feature_contract_supports_v9_structure_intent_candidate() -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    contract = runtime_mod._resolve_lgbm_ranker_feature_contract(
        requested_feature_set_version="stock_selection_features_v9_structure_intent_candidate",
    )

    assert contract["feature_set_version"] == "stock_selection_features_v9_structure_intent_candidate"
    assert contract["feature_contract_source"] == "candidate_v9_structure_intent_preset"
    assert "structure_pullback_quality" in contract["feature_cols"]
    assert "structure_distribution_risk_score" in contract["feature_cols"]
    assert "sector_heat_resonance_score" not in contract["feature_cols"]
    assert "large_order_buy_ratio" not in contract["feature_cols"]


def test_lgbm_ranker_feature_contract_supports_v10_1_market_heat_plus_structure_candidate() -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    contract = runtime_mod._resolve_lgbm_ranker_feature_contract(
        requested_feature_set_version="stock_selection_features_v10_1_market_heat_plus_structure_candidate",
    )

    assert contract["feature_set_version"] == "stock_selection_features_v10_1_market_heat_plus_structure_candidate"
    assert contract["feature_contract_source"] == "candidate_v10_1_market_heat_plus_structure_preset"
    assert "relative_strength_20d" in contract["feature_cols"]
    assert "volume_ratio_10d" in contract["feature_cols"]
    assert "structure_pullback_quality" in contract["feature_cols"]
    assert "structure_distribution_risk_score" in contract["feature_cols"]


def test_lgbm_ranker_feature_contract_supports_v10_2a_market_heat_candidate() -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    contract = runtime_mod._resolve_lgbm_ranker_feature_contract(
        requested_feature_set_version="stock_selection_features_v10_2a_market_heat_candidate",
    )

    assert contract["feature_set_version"] == "stock_selection_features_v10_2a_market_heat_candidate"
    assert contract["feature_contract_source"] == "candidate_v10_2a_market_heat_preset"
    assert "relative_strength_20d" in contract["feature_cols"]
    assert "volume_ratio_10d" in contract["feature_cols"]
    assert "structure_pullback_quality" not in contract["feature_cols"]
    assert "structure_distribution_risk_score" not in contract["feature_cols"]


def test_lgbm_ranker_feature_contract_supports_v10_2b_structure_candidate() -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    contract = runtime_mod._resolve_lgbm_ranker_feature_contract(
        requested_feature_set_version="stock_selection_features_v10_2b_structure_candidate",
    )

    assert contract["feature_set_version"] == "stock_selection_features_v10_2b_structure_candidate"
    assert contract["feature_contract_source"] == "candidate_v10_2b_structure_preset"
    assert "structure_pullback_quality" in contract["feature_cols"]
    assert "structure_distribution_risk_score" in contract["feature_cols"]
    assert "relative_strength_20d" not in contract["feature_cols"]
    assert "volume_ratio_10d" not in contract["feature_cols"]


def test_lgbm_ranker_feature_contract_defaults_to_v11_1_energy_profile_trader_specific() -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    contract = runtime_mod._resolve_lgbm_ranker_feature_contract()

    assert contract["feature_set_version"] == "stock_selection_features_v11_1_energy_profile_trader_specific"
    assert contract["feature_contract_source"] == "formal_v11_1_energy_profile_trader_specific"
    assert "structure_pullback_quality" in contract["feature_cols"]
    assert "structure_distribution_risk_score" in contract["feature_cols"]
    assert "relative_strength_20d" in contract["feature_cols"]
    assert "volume_ratio_10d" in contract["feature_cols"]
    assert "amount_ratio_10v10" in contract["feature_cols"]
    assert "energy_stall_risk" in contract["feature_cols"]


def test_lgbm_ranker_feature_contract_supports_v11_1_energy_profile_candidate() -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    contract = runtime_mod._resolve_lgbm_ranker_feature_contract(
        requested_feature_set_version="stock_selection_features_v11_1_energy_profile_candidate",
    )

    assert contract["feature_set_version"] == "stock_selection_features_v11_1_energy_profile_candidate"
    assert contract["feature_contract_source"] == "candidate_v11_1_energy_profile_preset"
    for name in (
        "amount_ratio_10v10",
        "volume_ratio_10v10",
        "energy_confirm_uptrend",
        "energy_stall_risk",
        "quiet_pullback_quality",
    ):
        assert name in contract["feature_cols"]


def test_lgbm_ranker_feature_contract_supports_v11_1_energy_profile_trader_specific() -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    contract = runtime_mod._resolve_lgbm_ranker_feature_contract(
        requested_feature_set_version="stock_selection_features_v11_1_energy_profile_trader_specific",
    )

    assert contract["feature_set_version"] == "stock_selection_features_v11_1_energy_profile_trader_specific"
    assert contract["feature_contract_source"] == "formal_v11_1_energy_profile_trader_specific"
    for name in (
        "amount_ratio_10v10",
        "volume_ratio_10v10",
        "energy_confirm_uptrend",
        "energy_stall_risk",
        "quiet_pullback_quality",
    ):
        assert name in contract["feature_cols"]


def test_train_lgbm_runtime_reuses_shared_dataset_build_for_same_paired_control_batch(tmp_path, monkeypatch) -> None:
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    local_cache_root = tmp_path / "local_cache_root"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(local_cache_root))

    _install_dummy_lightgbm(monkeypatch)

    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    monkeypatch.setattr(
        runtime_mod,
        "get_default_lgbm_ranker_label_spec",
        lambda **kwargs: {
            "label_version": f"label_v7_{kwargs.get('trader_type')}",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )
    monkeypatch.setattr(
        stock_behavior_runtime,
        "ensure_stock_behavior_range_ready",
        lambda **kwargs: {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0},
    )
    monkeypatch.setattr(
        dataset_service,
        "evaluate_new_feature_coverage_gate",
        lambda **kwargs: {"passed": True, "failing_features": [], "min_non_nan_ratio": 0.5},
    )

    build_calls: list[dict[str, object]] = []

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        requests = list(kwargs["requests"])
        feature_cols = list(requests[0].cfg.feature_cols)
        build_calls.append({"traders": [str(req.trader_type) for req in requests], "feature_cols": feature_cols})

        def _group(env: float, conf: float, risk: float, trend: float) -> np.ndarray:
            arr = np.zeros((2, len(feature_cols)), dtype=float)
            _set_market_probability_state(arr, feature_cols, env=env, conf=conf, risk=risk, trend=trend)
            return arr

        shared_parts: dict[str, object] = {}
        shared_stats: dict[str, object] = {}
        for req in requests:
            trader_type = str(req.trader_type)
            shared_parts[trader_type] = {
                "feature_cols": list(req.cfg.feature_cols),
                "parts_X": {
                    "train": [_group(1.0, 1.0, 1.0, 1.0), _group(3.0, 1.0, 3.0, -1.0)],
                    "val": [_group(1.0, 1.0, 1.0, 1.0)],
                    "test": [_group(1.0, 1.0, 1.0, 1.0)],
                },
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int), np.asarray([3, 0], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2, 2], "val": [2], "test": [2]},
                "group_as_of_dates": {
                    "train": ["2026-02-03", "2025-02-03"],
                    "val": ["2026-03-03"],
                    "test": ["2026-03-10"],
                },
                "future_return_parts": {
                    "train": {"5d": [np.asarray([0.08, 0.01]), np.asarray([0.05, -0.02])], "10d": [], "20d": [], "60d": []},
                    "val": {"5d": [np.asarray([0.10, 0.02])], "10d": [], "20d": [], "60d": []},
                    "test": {"5d": [np.asarray([0.09, 0.01])], "10d": [], "20d": [], "60d": []},
                },
            }
            shared_stats[trader_type] = {
                "success": True,
                "industry_code_map": {},
                "config": {
                    "label_version": req.cfg.label_version,
                    "label_family": req.cfg.label_family,
                    "entry_delay_days": req.cfg.entry_delay_days,
                    "horizon_days": req.cfg.horizon_days,
                    "risk_adjusted_label": req.cfg.risk_adjusted_label,
                    "risk_adjusted_epsilon": req.cfg.risk_adjusted_epsilon,
                    "industry_neutral_label": req.cfg.industry_neutral_label,
                    "tail_risk_threshold": req.cfg.tail_risk_threshold,
                    "allow_experimental_multi_horizon_label": req.cfg.allow_experimental_multi_horizon_label,
                    "embargo_trading_days": req.cfg.embargo_trading_days,
                    "feature_cols": list(req.cfg.feature_cols),
                },
                "future_return_diagnostics": {
                    "train": {"5d": {"future_return_mean": 0.03, "future_return_count": 4}},
                    "val": {"5d": {"future_return_mean": 0.06, "future_return_count": 2}},
                    "test": {"5d": {"future_return_mean": 0.05, "future_return_count": 2}},
                },
            }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    baseline_res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_pair_baseline",
        trader_types=["stable", "trend"],
        feature_scope_spec_by_trader={
            "paired_control_run_id": "pair_demo_cache_001",
            "paired_control_role": "baseline_shared",
        },
    )
    delta_res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_pair_delta",
        trader_types=["stable", "trend"],
        feature_scope_spec_by_trader={
            "by_trader": {
                "stable": {
                    "scope_id": "stable_minus_crash_tail_v1",
                    "excluded_features": ["crash_tail_ratio_20d"],
                }
            },
            "paired_control_run_id": "pair_demo_cache_001",
            "paired_control_role": "stable_only_delta",
        },
    )

    assert baseline_res["success"] is True
    assert delta_res["success"] is True
    assert len(build_calls) == 1
    baseline_reuse = _require_dict(baseline_res["shared_dataset_build_reuse"])
    delta_reuse = _require_dict(delta_res["shared_dataset_build_reuse"])
    assert baseline_reuse["enabled"] is True
    assert baseline_reuse["hit_group_count"] == 0
    assert baseline_reuse["miss_group_count"] == 1
    assert baseline_reuse["written_group_count"] == 1
    assert delta_reuse["enabled"] is True
    assert delta_reuse["hit_group_count"] == 1
    assert delta_reuse["miss_group_count"] == 0
    hit = _require_dict_rows(delta_reuse["group_hits"])[0]
    assert hit["requested_traders"] == ["stable", "trend"]
    cache_path = Path(str(hit["cache_path"]))
    assert cache_path.exists()
    assert str(local_cache_root.as_posix()) in str(cache_path.as_posix())
    cache_payload = pickle.loads(cache_path.read_bytes())
    assert cache_payload["cache_schema_version"] == "paired_control_shared_dataset_build_v7_price_input_identity"
    assert cache_payload["cache_storage_mode"] == "compact_numeric_arrays"
    trend_train = cache_payload["parts_by_trader"]["trend"]["parts_X"]["train"][0]
    trend_labels = cache_payload["parts_by_trader"]["trend"]["parts_y"]["train"][0]
    assert isinstance(trend_train, np.ndarray)
    assert trend_train.dtype == np.float32
    assert isinstance(trend_labels, np.ndarray)
    assert trend_labels.dtype in (np.uint8, np.int16, np.int32)

    def _expand_cache_value(value):  # noqa: ANN001, ANN202
        if isinstance(value, np.ndarray):
            if value.dtype.kind == "f":
                return np.asarray(value, dtype=np.float64)
            if value.dtype.kind in {"i", "u"}:
                return np.asarray(value, dtype=np.int64)
            return value
        if isinstance(value, dict):
            return {k: _expand_cache_value(v) for k, v in value.items()}
        if isinstance(value, list):
            return [_expand_cache_value(item) for item in value]
        if isinstance(value, tuple):
            return tuple(_expand_cache_value(item) for item in value)
        return value

    expanded_payload = _expand_cache_value(cache_payload)
    compact_payload_size = cache_path.stat().st_size
    expanded_payload_size = len(pickle.dumps(expanded_payload, protocol=pickle.HIGHEST_PROTOCOL))
    assert compact_payload_size < expanded_payload_size


def test_paired_control_shared_dataset_cache_reencodes_multi_horizon_label_without_rebuild(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        SharedTraderDatasetRequest,
        SSOTRankerDatasetConfig,
    )

    runtime_dir = tmp_path / "runtime_data"
    cache_root = tmp_path / "cache"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))

    def _cfg(label_family: str) -> SSOTRankerDatasetConfig:
        return SSOTRankerDatasetConfig(
            label_version=f"label_v7_{label_family}",
            label_family=label_family,
            industry_neutral_label=False,
            feature_cols=("return_5d", "total_mv_log"),
            train_month_start=202501,
            train_month_end=202501,
            val_month_start=202502,
            val_month_end=202502,
            test_month_start=202503,
            test_month_end=202503,
            start_yyyymmdd="20250101",
            end_yyyymmdd="20250331",
        )

    def _encode(values):  # noqa: ANN001
        return [4 if float(value) > 0.0 else 0 for value in values]

    baseline_request = SharedTraderDatasetRequest(
        trader_type="stable",
        cfg=_cfg("stable_compounding_quality_floor_v1"),
        encode_relevance=_encode,
    )
    candidate_request = SharedTraderDatasetRequest(
        trader_type="stable",
        cfg=_cfg("stable_high_certainty_trade_quality_v1"),
        encode_relevance=_encode,
    )
    parts_by_trader: dict[str, object] = {
        "stable": {
            "feature_cols": ["return_5d", "total_mv_log"],
            "parts_X": {
                "train": [np.asarray([[0.01, 10.0], [0.02, 20.0]], dtype=float)],
                "val": [np.asarray([[0.03, 30.0], [0.04, 40.0]], dtype=float)],
                "test": [],
            },
            "parts_y": {
                "train": [np.asarray([4, 4], dtype=int)],
                "val": [np.asarray([4, 4], dtype=int)],
                "test": [],
            },
            "group_symbols": {
                "train": [["000001.SZ", "000002.SZ"]],
                "val": [["000003.SZ", "000004.SZ"]],
                "test": [],
            },
            "group_sizes": {"train": [2], "val": [2], "test": []},
            "group_as_of_dates": {"train": ["2025-01-20"], "val": ["2025-02-20"], "test": []},
            "future_return_parts": {
                "train": {
                    "5d": [np.asarray([0.02, -0.03], dtype=float)],
                    "10d": [np.asarray([0.03, -0.04], dtype=float)],
                    "20d": [np.asarray([0.04, -0.05], dtype=float)],
                    "60d": [np.asarray([0.05, -0.06], dtype=float)],
                },
                "val": {
                    "5d": [np.asarray([0.02, -0.03], dtype=float)],
                    "10d": [np.asarray([0.03, -0.04], dtype=float)],
                    "20d": [np.asarray([0.04, -0.05], dtype=float)],
                    "60d": [np.asarray([0.05, -0.06], dtype=float)],
                },
                "test": {"5d": [], "10d": [], "20d": [], "60d": []},
            },
            "future_max_drawdown_parts": {
                "train": {
                    "5d": [np.asarray([0.01, 0.02], dtype=float)],
                    "10d": [np.asarray([0.01, 0.02], dtype=float)],
                    "20d": [np.asarray([0.02, 0.03], dtype=float)],
                    "60d": [np.asarray([0.03, 0.04], dtype=float)],
                },
                "val": {
                    "5d": [np.asarray([0.01, 0.02], dtype=float)],
                    "10d": [np.asarray([0.01, 0.02], dtype=float)],
                    "20d": [np.asarray([0.02, 0.03], dtype=float)],
                    "60d": [np.asarray([0.03, 0.04], dtype=float)],
                },
                "test": {"5d": [], "10d": [], "20d": [], "60d": []},
            },
        }
    }
    stats_by_trader: dict[str, object] = {
        "stable": {
            "success": True,
            "config": {"label_family": "stable_compounding_quality_floor_v1"},
            "splits": {"train": 1, "val": 1, "test": 0},
            "industry_by_symbol": {},
        }
    }

    runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="pair_reencode_demo",
        requests=[baseline_request],
        parts_by_trader=parts_by_trader,
        stats_by_trader=stats_by_trader,
    )

    loaded = runtime_mod._try_load_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="pair_reencode_demo",
        requests=[candidate_request],
    )

    assert loaded is not None
    loaded_parts, loaded_stats, event = loaded
    assert event["status"] == "hit_reencoded"
    assert event["reencoded_traders"] == ["stable"]
    stable_stats = _require_dict(loaded_stats["stable"])
    stable_config = _require_dict(stable_stats["config"])
    stable_parts = _require_dict(loaded_parts["stable"])
    group_symbols = _require_dict(stable_parts["group_symbols"])
    parts_y = _require_dict(stable_parts["parts_y"])
    assert stable_config["label_family"] == "stable_high_certainty_trade_quality_v1"
    assert stable_stats["cache_reencoded_from_feature_parts"] is True
    assert group_symbols["val"] == [["000003.SZ", "000004.SZ"]]
    assert _require_array(_require_list(parts_y["val"])[0]).shape == (2,)


def test_shared_dataset_cache_key_isolated_by_market_env_model_version() -> None:
    import zservices.training.lgbm_training_runtime_shared_dataset_helpers as helpers

    @dataclass
    class _DummyCfg:
        feature_set_version: str = "fs_v1"
        feature_cols: list[str] | None = None
        start_yyyymmdd: str = "20240101"
        end_yyyymmdd: str = "20250430"
        feature_warmup_trading_days: int = 80

        def __post_init__(self) -> None:
            if self.feature_cols is None:
                self.feature_cols = ["f1", "f2"]

    class _DummyRequest:
        trader_type = "stable"
        cfg = _DummyCfg()
        include_splits = ("train", "val", "test")

    requests = [_DummyRequest()]
    key_v1, payload_v1, _ = helpers._build_shared_dataset_cache_group_payload(
        requests,
        market_env_model_version_id="market_env_v1",
    )
    key_v2, payload_v2, _ = helpers._build_shared_dataset_cache_group_payload(
        requests,
        market_env_model_version_id="market_env_v2",
    )

    assert key_v1 != key_v2
    assert payload_v1["market_env_model_version_id"] == "market_env_v1"
    assert payload_v2["market_env_model_version_id"] == "market_env_v2"


def test_shared_dataset_cache_exact_oos_ignores_nominal_month_windows(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        SharedTraderDatasetRequest,
        SSOTRankerDatasetConfig,
    )

    runtime_dir = tmp_path / "runtime_data"
    cache_root = tmp_path / "cache"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))

    def _cfg(train_months: int) -> SSOTRankerDatasetConfig:
        return SSOTRankerDatasetConfig(
            label_version="label_v7_industry_neutral_trend_retention_v2_h10",
            label_family="trend_retention_v2",
            entry_delay_days=1,
            horizon_days=10,
            industry_neutral_label=True,
            feature_set_version="feature_set_demo",
            feature_cols=("return_5d", "total_mv_log"),
            train_month_start=202401 if train_months == 18 else 202501,
            train_month_end=202505,
            val_month_start=202506,
            val_month_end=202506,
            test_month_start=202507,
            test_month_end=202507,
            train_window_months=train_months,
            val_window_months=4 if train_months == 18 else 1,
            test_window_months=4 if train_months == 18 else 1,
            train_date_start="2025-12-01",
            train_date_end="2026-04-13",
            val_date_start="2026-05-06",
            val_date_end="2026-05-12",
            test_date_start="2026-06-01",
            test_date_end="2026-06-05",
            feature_warmup_trading_days=80,
            embargo_trading_days=11,
            start_yyyymmdd="20251201",
            end_yyyymmdd="20260716",
        )

    def _encode(values):  # noqa: ANN001
        return [4 if float(value) > 0.0 else 0 for value in values]

    candidate_request = SharedTraderDatasetRequest(trader_type="trend", cfg=_cfg(6), encode_relevance=_encode)
    incumbent_request = SharedTraderDatasetRequest(trader_type="trend", cfg=_cfg(18), encode_relevance=_encode)
    parts_by_trader: dict[str, object] = {
        "trend": {
            "feature_cols": ["return_5d", "total_mv_log"],
            "parts_X": {"train": [np.asarray([[0.01, 10.0], [0.02, 20.0]], dtype=float)], "val": [], "test": []},
            "parts_y": {"train": [np.asarray([4, 4], dtype=int)], "val": [], "test": []},
            "group_symbols": {"train": [["000001.SZ", "000002.SZ"]], "val": [], "test": []},
            "group_sizes": {"train": [2], "val": [], "test": []},
            "group_as_of_dates": {"train": ["2026-01-02"], "val": [], "test": []},
            "future_return_parts": {
                "train": {
                    "5d": [np.asarray([0.01, 0.02], dtype=float)],
                    "10d": [np.asarray([0.01, 0.02], dtype=float)],
                    "20d": [np.asarray([0.01, 0.02], dtype=float)],
                    "60d": [np.asarray([0.01, 0.02], dtype=float)],
                },
                "val": {},
                "test": {},
            },
            "future_max_drawdown_parts": {
                "train": {
                    "5d": [np.asarray([-0.01, -0.02], dtype=float)],
                    "10d": [np.asarray([-0.01, -0.02], dtype=float)],
                    "20d": [np.asarray([-0.01, -0.02], dtype=float)],
                    "60d": [np.asarray([-0.01, -0.02], dtype=float)],
                },
                "val": {},
                "test": {},
            },
        }
    }
    stats_by_trader: dict[str, object] = {
        "trend": {
            "success": True,
            "industry_by_symbol": {"000001.SZ": "银行", "000002.SZ": "银行"},
            "config": {"feature_set_version": "feature_set_demo"},
        }
    }

    written = runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="prequential_fold_01",
        requests=[candidate_request],
        parts_by_trader=parts_by_trader,
        stats_by_trader=stats_by_trader,
    )
    assert written is not None
    reused = runtime_mod._try_load_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="prequential_fold_01",
        requests=[incumbent_request],
    )
    assert reused is not None
    _parts, _stats, event = reused
    assert event["status"] == "hit"


def test_shared_dataset_cache_price_semantics_is_not_ignored_by_projection_or_exact_slice(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime_shared_dataset_helpers as shared_helpers

    stock_daily_dir = tmp_path / "stock_daily"
    adj_factor_dir = tmp_path / "adj_factor"
    stock_daily_dir.mkdir()
    adj_factor_dir.mkdir()
    (stock_daily_dir / "20250102_stock_daily.csv").write_text("metadata", encoding="utf-8")
    (adj_factor_dir / "20250102_adj_factor.csv").write_text("metadata", encoding="utf-8")
    monkeypatch.setattr(
        shared_helpers,
        "_resolve_price_input_daily_dirs",
        lambda: (stock_daily_dir, adj_factor_dir),
    )

    def _cfg(price_adjustment_semantics: str | None) -> SimpleNamespace:
        values: dict[str, object] = {
            "feature_set_version": "feature_set_demo",
            "feature_cols": ("return_5d", "total_mv_log"),
            "start_yyyymmdd": "20250101",
            "end_yyyymmdd": "20250131",
            "train_date_start": "2025-01-01",
            "train_date_end": "2025-01-31",
            "val_date_start": "2025-02-01",
            "val_date_end": "2025-02-28",
            "test_date_start": "2025-03-01",
            "test_date_end": "2025-03-31",
        }
        if price_adjustment_semantics is not None:
            values["price_adjustment_semantics"] = price_adjustment_semantics
        return SimpleNamespace(**values)

    def _request(cfg: SimpleNamespace) -> SimpleNamespace:
        return SimpleNamespace(
            trader_type="stable",
            cfg=cfg,
            encode_relevance=lambda values: [4 if float(value) > 0.0 else 0 for value in values],
            include_splits=None,
        )

    raw_request = _request(_cfg(None))
    adjusted_request = _request(_cfg("adjusted_ohlc_same_day_adj_factor_v1"))
    _raw_key, raw_payload, _raw_signatures = shared_helpers._build_shared_dataset_cache_group_payload([raw_request])
    _adjusted_key, adjusted_payload, _adjusted_signatures = shared_helpers._build_shared_dataset_cache_group_payload([adjusted_request])

    assert raw_payload["price_adjustment_semantics"] == "raw_ohlcv_v1"
    assert adjusted_payload["price_adjustment_semantics"] == "adjusted_ohlc_same_day_adj_factor_v1"
    assert raw_payload["price_input_identity"] != adjusted_payload["price_input_identity"]
    assert (
        shared_helpers._shared_dataset_cache_payload_compatible_except_features(
            cached_key_payload=raw_payload,
            requested_key_payload=adjusted_payload,
            cached_feature_cols=["return_5d", "total_mv_log"],
            requested_feature_cols=["return_5d"],
        )
        is False
    )
    assert (
        shared_helpers._try_slice_cached_exact_split_fact_parts(
            cached_key_payload=raw_payload,
            requested_key_payload=adjusted_payload,
            cached_parts_by_trader={},
            cached_stats_by_trader={},
            requests=[adjusted_request],
        )
        is None
    )


def test_lgbm_model_artifact_exposes_price_semantics_at_serving_boundary() -> None:
    from zservices.training.lgbm_training_runtime_ranker_config import (
        _build_lgbm_ranker_model_artifact_payload,
    )

    payload = _build_lgbm_ranker_model_artifact_payload(
        model=object(),
        trader_type="stable",
        effective_feature_cols=["relative_strength_20d"],
        design_version="design_v1",
        feature_set_version="stock_selection_features_v12_adjusted_price_dual_view_candidate",
        label_family_version="label_v7_adjusted_price_dual_view_v1",
        resolved_training_profile_id="profile_v1",
        training_profile_source="unit_test",
        training_parameter_snapshot={
            "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
        },
        ds_stats={"config": {}, "market_env_daily_facts_binding": {}},
        label_version="label_v1",
        label_family="raw_return_v1",
        risk_adjusted_label=False,
        label_epsilon=0.005,
        tail_risk_threshold=0.08,
        entry_delay_days=1,
        horizon_days=5,
        commission=0.0003,
        slippage=0.0002,
        cost_source="unit_test",
        target_encoding="relevance_v1",
        train_group_count=2,
        val_group_count=1,
        test_group_count=1,
        ranking_metrics={},
        future_return_diagnostics={},
        data_quality={},
        dataset_weight_summary={},
        price_input_identity={"identity_scope": "daily_snapshot_range_count_metadata_sha256_v1"},
    )

    assert payload["price_adjustment_semantics"] == "raw_ohlc_times_same_day_adj_factor_v1"
    assert _require_dict(payload["training_parameter_snapshot"])["price_adjustment_semantics"] == ("raw_ohlc_times_same_day_adj_factor_v1")
    assert _require_dict(payload["price_input_identity"])["identity_scope"] == ("daily_snapshot_range_count_metadata_sha256_v1")


def test_adjusted_price_factor_gap_marks_dataset_not_ready() -> None:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        _adjusted_price_factor_gap,
        _record_adjusted_price_factor_gap,
    )

    diagnostic = _adjusted_price_factor_gap(
        as_of_yyyymmdd="20260814",
        required_symbols={"000001.SZ", "000002.SZ"},
        adj_factor_map={"000001.SZ": 1.25},
    )
    assert diagnostic is not None
    stats: dict[str, object] = {
        "success": True,
        "error": "",
        "price_adjustment_coverage": {"missing_factor_day_count": 0},
    }
    _record_adjusted_price_factor_gap(stats=stats, diagnostic=diagnostic)

    assert stats["success"] is False
    assert "missing_required_adj_factor_symbols" in str(stats["error"])
    assert _require_dict(stats["price_adjustment_coverage"])["missing_factor_day_count"] == 1
    assert _require_dict(stats["adjusted_price_data_not_ready"])["missing_symbol_samples"] == ["000002.SZ"]


def test_adjusted_market_return_uses_final_candidate_universe_only() -> None:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        _adjusted_market_return_20d_for_universe,
        _new_symbol_state,
    )

    stable_state = _new_symbol_state(lookahead_days=5)
    excluded_state = _new_symbol_state(lookahead_days=5)
    stable_state.close_hist.extend([10.0] * 20)
    excluded_state.close_hist.extend([100.0] * 20)
    df_day = pd.DataFrame(
        [
            {"symbol": "AAA", "close": 11.0},
            {"symbol": "BBB", "close": 200.0},
        ]
    )

    market_return = _adjusted_market_return_20d_for_universe(
        df_day=df_day,
        states={"AAA": stable_state, "BBB": excluded_state},
        adj_factor_map={"AAA": 1.0, "BBB": 1.0},
        universe_symbols={"AAA"},
    )

    assert market_return == pytest.approx(0.10)


def test_price_input_identity_mapping_includes_adjusted_factor_source(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime_shared_dataset_helpers as shared_helpers

    stock_daily_dir = tmp_path / "stock_daily"
    adj_factor_dir = tmp_path / "adj_factor"
    stock_daily_dir.mkdir()
    adj_factor_dir.mkdir()
    (stock_daily_dir / "20250102_stock_daily.csv").write_text("stock", encoding="utf-8")
    (adj_factor_dir / "20250102_adj_factor.csv").write_text("factor", encoding="utf-8")
    monkeypatch.setattr(
        shared_helpers,
        "_resolve_price_input_daily_dirs",
        lambda: (stock_daily_dir, adj_factor_dir),
    )

    raw_identity = shared_helpers.build_price_input_identity(
        {
            "start_yyyymmdd": "20250101",
            "end_yyyymmdd": "20250131",
            "price_adjustment_semantics": "raw_ohlcv_v1",
        }
    )
    adjusted_identity = shared_helpers.build_price_input_identity(
        {
            "start_yyyymmdd": "20250101",
            "end_yyyymmdd": "20250131",
            "price_adjustment_semantics": "adjusted_ohlc_same_day_adj_factor_v1",
        }
    )

    assert raw_identity["included_sources"] == ["stock_daily"]
    assert "adj_factor" not in raw_identity
    assert adjusted_identity["included_sources"] == ["stock_daily", "adj_factor"]
    adjusted_factor_identity = _require_dict(adjusted_identity["adj_factor"])
    assert adjusted_factor_identity["file_count"] == 1
    assert len(str(adjusted_factor_identity["metadata_sha256"])) == 64


def test_shared_dataset_cache_adjusted_factor_file_metadata_changes_key(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime_shared_dataset_helpers as shared_helpers

    stock_daily_dir = tmp_path / "stock_daily"
    adj_factor_dir = tmp_path / "adj_factor"
    stock_daily_dir.mkdir()
    adj_factor_dir.mkdir()
    (stock_daily_dir / "20250102_stock_daily.csv").write_text("stock", encoding="utf-8")
    factor_path = adj_factor_dir / "20250102_adj_factor.csv"
    factor_path.write_text("a", encoding="utf-8")
    monkeypatch.setattr(
        shared_helpers,
        "_resolve_price_input_daily_dirs",
        lambda: (stock_daily_dir, adj_factor_dir),
    )

    raw_cfg = SimpleNamespace(start_yyyymmdd="20250101", end_yyyymmdd="20250131")
    adjusted_cfg = SimpleNamespace(
        start_yyyymmdd="20250101",
        end_yyyymmdd="20250131",
        price_adjustment_semantics="adjusted_ohlc_same_day_adj_factor_v1",
    )

    def _request(cfg: SimpleNamespace) -> SimpleNamespace:
        return SimpleNamespace(
            trader_type="stable",
            cfg=cfg,
            encode_relevance=lambda values: [4 if float(value) > 0.0 else 0 for value in values],
            include_splits=None,
        )

    raw_key_before, raw_payload_before, _ = shared_helpers._build_shared_dataset_cache_group_payload([_request(raw_cfg)])
    adjusted_key_before, adjusted_payload_before, _ = shared_helpers._build_shared_dataset_cache_group_payload([_request(adjusted_cfg)])
    factor_path.write_text("changed-factor", encoding="utf-8")
    raw_key_after, raw_payload_after, _ = shared_helpers._build_shared_dataset_cache_group_payload([_request(raw_cfg)])
    adjusted_key_after, adjusted_payload_after, _ = shared_helpers._build_shared_dataset_cache_group_payload([_request(adjusted_cfg)])

    assert raw_key_before == raw_key_after
    assert adjusted_key_before != adjusted_key_after
    assert raw_payload_before["price_input_identity"] == raw_payload_after["price_input_identity"]
    assert adjusted_payload_before["price_input_identity"] != adjusted_payload_after["price_input_identity"]


def test_shared_dataset_cache_exact_oos_slices_broader_facts_and_reencodes_labels(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.lgbm_training_runtime_shared_dataset_helpers as shared_helpers
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        SharedTraderDatasetRequest,
        SSOTRankerDatasetConfig,
    )

    runtime_dir = tmp_path / "runtime_data"
    cache_root = tmp_path / "cache"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))

    def _cfg(train_start: str, train_end: str, train_window_months: int) -> SSOTRankerDatasetConfig:
        return SSOTRankerDatasetConfig(
            label_version="label_demo",
            label_family="raw_return_v1",
            entry_delay_days=1,
            horizon_days=5,
            commission=0.001,
            slippage=0.002,
            industry_neutral_label=False,
            feature_set_version="feature_set_demo",
            feature_cols=("return_5d", "total_mv_log"),
            train_window_months=train_window_months,
            val_window_months=1,
            test_window_months=1,
            train_date_start=train_start,
            train_date_end=train_end,
            val_date_start="2025-04-01",
            val_date_end="2025-04-30",
            test_date_start="2025-05-01",
            test_date_end="2025-05-30",
            feature_warmup_trading_days=80,
            embargo_trading_days=0,
            start_yyyymmdd="20250101",
            end_yyyymmdd="20250530",
        )

    def _encode(values):  # noqa: ANN001
        return [4 if float(value) > 0.0 else 0 for value in values]

    source_cfg = _cfg("2025-01-01", "2025-03-31", 18)
    target_cfg = replace(
        _cfg("2025-03-01", "2025-03-31", 6),
        start_yyyymmdd="20250301",
    )
    source_request = SharedTraderDatasetRequest(trader_type="trend", cfg=source_cfg, encode_relevance=_encode)
    target_request = SharedTraderDatasetRequest(trader_type="trend", cfg=target_cfg, encode_relevance=_encode)

    def _group(offset: float) -> np.ndarray:
        return np.asarray([offset + 0.02, offset - 0.01], dtype=float)

    source_parts: dict[str, object] = {
        "trend": {
            "feature_cols": ["return_5d", "total_mv_log"],
            "parts_X": {
                "train": [
                    np.asarray([[0.01, 10.0], [0.02, 20.0]], dtype=float),
                    np.asarray([[0.03, 30.0], [0.04, 40.0]], dtype=float),
                ],
                "val": [np.asarray([[0.05, 50.0], [0.06, 60.0]], dtype=float)],
                "test": [np.asarray([[0.07, 70.0], [0.08, 80.0]], dtype=float)],
            },
            "parts_y": {"train": [np.asarray([4, 0]), np.asarray([4, 0])], "val": [np.asarray([4, 0])], "test": [np.asarray([4, 0])]},
            "raw_label_parts": {"train": [_group(0.0), _group(0.0)], "val": [_group(0.0)], "test": [_group(0.0)]},
            "group_symbols": {"train": [["000001.SZ", "000002.SZ"], ["000003.SZ", "000004.SZ"]], "val": [["000005.SZ", "000006.SZ"]], "test": [["000007.SZ", "000008.SZ"]]},
            "group_sizes": {"train": [2, 2], "val": [2], "test": [2]},
            "group_as_of_dates": {"train": ["2025-01-10", "2025-03-10"], "val": ["2025-04-10"], "test": ["2025-05-10"]},
            "future_return_parts": {split: {f"{horizon}d": [_group(0.0) for _ in range(count)] for horizon in (5, 10, 12, 20, 60)} for split, count in (("train", 2), ("val", 1), ("test", 1))},
            "future_max_drawdown_parts": {
                split: {f"{horizon}d": [np.asarray([-0.01, -0.02], dtype=float) for _ in range(count)] for horizon in (5, 10, 12, 20, 60)} for split, count in (("train", 2), ("val", 1), ("test", 1))
            },
        }
    }
    source_stats = dataset_service._init_ranker_dataset_stats(
        cfg=source_cfg,
        daily_dir=tmp_path,
        snapshot_days=100,
        lookahead=6,
        purge_set_days=0,
    )
    source_stats["snapshot_read_success_days"] = 100
    source_stats["industry_by_symbol"] = {}
    source_stats["splits"] = {"train": 2, "val": 1, "test": 1}

    direct_slice = dataset_service.slice_shared_ranker_dataset_parts_to_exact_request(
        source_parts=_require_dict(source_parts["trend"]),
        source_stats=source_stats,
        request=target_request,
    )
    assert direct_slice is not None
    persisted = runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="prequential_fold_slice",
        requests=[source_request],
        parts_by_trader=source_parts,
        stats_by_trader={"trend": source_stats},
    )
    assert persisted is not None
    assert persisted["status"] == "written"
    cache_payload = pickle.loads(Path(str(persisted["cache_path"])).read_bytes())
    _target_key, target_key_payload, _target_signatures = shared_helpers._build_shared_dataset_cache_group_payload([target_request])
    cached_slice = shared_helpers._try_slice_cached_exact_split_fact_parts(
        cached_key_payload=_require_dict(cache_payload["cache_group_key_payload"]),
        requested_key_payload=target_key_payload,
        cached_parts_by_trader=_require_dict(cache_payload["parts_by_trader"]),
        cached_stats_by_trader=_require_dict(cache_payload["stats_by_trader"]),
        requests=[target_request],
    )
    assert cached_slice is not None
    _cached_parts, cached_stats = cached_slice
    assert (
        shared_helpers._validate_shared_dataset_stats_integrity(
            stats_by_trader=cached_stats,
            trader_types=["trend"],
        )
        is None
    )
    loaded = runtime_mod._try_load_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="prequential_fold_slice",
        requests=[target_request],
    )

    assert loaded is not None
    parts, stats, event = loaded
    assert event["status"] == "hit_exact_split_fact_slice"
    trend_parts = _require_dict(parts["trend"])
    train_dates = _require_list(_require_dict(trend_parts["group_as_of_dates"])["train"])
    assert train_dates == ["2025-03-10"]
    assert _require_list(_require_dict(trend_parts["group_as_of_dates"])["val"]) == ["2025-04-10"]
    assert _require_list(_require_dict(trend_parts["group_as_of_dates"])["test"]) == ["2025-05-10"]
    assert _require_array(_require_list(_require_dict(trend_parts["parts_y"])["train"])[0]).tolist() == [4, 0]
    trend_stats = _require_dict(stats["trend"])
    assert trend_stats["cache_exact_split_fact_slice"] is True
    assert _require_dict(trend_stats["splits"]) == {"train": 1, "val": 1, "test": 1}


def test_exact_oos_fact_slice_reencodes_multi_horizon_label_delta(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        SharedTraderDatasetRequest,
        SSOTRankerDatasetConfig,
    )

    runtime_dir = tmp_path / "runtime_data"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(tmp_path / "cache"))

    def _cfg(*, label_family: str, label_version: str, train_start: str) -> SSOTRankerDatasetConfig:
        return SSOTRankerDatasetConfig(
            label_version=label_version,
            label_family=label_family,
            entry_delay_days=1,
            horizon_days=5,
            commission=0.001,
            slippage=0.002,
            industry_neutral_label=False,
            allow_experimental_multi_horizon_label=True,
            feature_set_version="feature_set_demo",
            feature_cols=("return_5d", "total_mv_log"),
            train_date_start=train_start,
            train_date_end="2025-03-31",
            val_date_start="2025-04-01",
            val_date_end="2025-04-30",
            test_date_start="2025-05-01",
            test_date_end="2025-05-30",
            feature_warmup_trading_days=80,
            embargo_trading_days=0,
            start_yyyymmdd="20250101",
            end_yyyymmdd="20250530",
        )

    def _encode(values: list[float]) -> list[int]:
        return [4 if value > 0.0 else 0 for value in values]

    source_cfg = _cfg(
        label_family="explorer_repair_horizon_confirmation_v1",
        label_version="label_source",
        train_start="2025-01-01",
    )
    target_cfg = _cfg(
        label_family="explorer_repair_short_confirmation_v1",
        label_version="label_target",
        train_start="2025-03-01",
    )
    source_request = SharedTraderDatasetRequest(
        trader_type="explorer",
        cfg=source_cfg,
        encode_relevance=_encode,
    )
    target_request = SharedTraderDatasetRequest(
        trader_type="explorer",
        cfg=target_cfg,
        encode_relevance=_encode,
    )
    group = np.asarray([0.04, -0.02], dtype=float)
    source_parts: dict[str, object] = {
        "explorer": {
            "feature_cols": ["return_5d", "total_mv_log"],
            "parts_X": {
                "train": [np.asarray([[0.01, 10.0], [0.02, 20.0]], dtype=float)] * 2,
                "val": [np.asarray([[0.03, 30.0], [0.04, 40.0]], dtype=float)],
                "test": [np.asarray([[0.05, 50.0], [0.06, 60.0]], dtype=float)],
            },
            "parts_y": {split: [np.asarray([4, 0], dtype=int)] * count for split, count in (("train", 2), ("val", 1), ("test", 1))},
            "raw_label_parts": {split: [group] * count for split, count in (("train", 2), ("val", 1), ("test", 1))},
            "group_symbols": {"train": [["000001.SZ", "000002.SZ"], ["000003.SZ", "000004.SZ"]], "val": [["000005.SZ", "000006.SZ"]], "test": [["000007.SZ", "000008.SZ"]]},
            "group_sizes": {"train": [2, 2], "val": [2], "test": [2]},
            "group_as_of_dates": {"train": ["2025-01-10", "2025-03-10"], "val": ["2025-04-10"], "test": ["2025-05-10"]},
            "future_return_parts": {split: {f"{horizon}d": [group] * count for horizon in (5, 10, 12, 20, 60)} for split, count in (("train", 2), ("val", 1), ("test", 1))},
            "future_max_drawdown_parts": {
                split: {f"{horizon}d": [np.asarray([-0.01, -0.02], dtype=float)] * count for horizon in (5, 10, 12, 20, 60)} for split, count in (("train", 2), ("val", 1), ("test", 1))
            },
        }
    }
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    source_stats = dataset_service._init_ranker_dataset_stats(
        cfg=source_cfg,
        daily_dir=tmp_path,
        snapshot_days=100,
        lookahead=61,
        purge_set_days=0,
    )
    source_stats["snapshot_read_success_days"] = 100
    source_stats["industry_by_symbol"] = {}
    source_stats["splits"] = {"train": 2, "val": 1, "test": 1}
    persisted = runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="prequential_fact_source",
        requests=[source_request],
        parts_by_trader=source_parts,
        stats_by_trader={"explorer": source_stats},
    )

    assert persisted is not None
    loaded = runtime_mod._try_load_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="prequential_fact_target",
        requests=[target_request],
    )

    assert loaded is not None
    _parts, stats, event = loaded
    assert event["status"] == "hit_exact_split_fact_slice"
    explorer_stats = _require_dict(stats["explorer"])
    assert explorer_stats["cache_exact_split_fact_slice"] is True
    assert explorer_stats["cache_exact_split_label_reencoded"] is True
    assert _require_dict(explorer_stats["config"])["label_family"] == "explorer_repair_short_confirmation_v1"


def test_paired_control_shared_dataset_cache_reencodes_raw_return_labels_without_rebuild(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service
    from zservices.training.lgbm_training_runtime_ranker_config import (
        LGBM_TARGET_ENCODING_EQUAL_FREQUENCY_V1,
    )
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        SharedTraderDatasetRequest,
        SSOTRankerDatasetConfig,
    )

    runtime_dir = tmp_path / "runtime_data"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(tmp_path / "cache"))

    def _cfg(target_encoding: str) -> SSOTRankerDatasetConfig:
        return SSOTRankerDatasetConfig(
            label_version="label_raw_return_v1",
            label_family="raw_return_v1",
            entry_delay_days=1,
            horizon_days=5,
            feature_set_version="feature_set_demo",
            feature_cols=("return_5d", "total_mv_log"),
            train_date_start="2025-01-01",
            train_date_end="2025-01-31",
            val_date_start="2025-02-01",
            val_date_end="2025-02-28",
            test_date_start="2025-03-01",
            test_date_end="2025-03-31",
            start_yyyymmdd="20250101",
            end_yyyymmdd="20250331",
            target_encoding=target_encoding,
        )

    def _encode(values: list[float]) -> list[int]:
        from zservices.training.lgbm_training_runtime_ranker_config import resolve_lgbm_target_encoder

        return resolve_lgbm_target_encoder(target_encoding)(values)

    source_request = SharedTraderDatasetRequest(trader_type="trend", cfg=_cfg("per_group_quantile_0_4"), encode_relevance=_encode)
    target_encoding = LGBM_TARGET_ENCODING_EQUAL_FREQUENCY_V1
    target_request = SharedTraderDatasetRequest(trader_type="trend", cfg=_cfg(target_encoding), encode_relevance=_encode)
    labels = np.asarray([0.01, 0.02, 0.03], dtype=float)
    x_group = np.asarray([[1.0, 10.0], [2.0, 20.0], [3.0, 30.0]], dtype=float)
    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    source_parts = {
        "trend": {
            "feature_cols": ["return_5d", "total_mv_log"],
            "parts_X": {"train": [x_group], "val": [], "test": []},
            "parts_y": {"train": [np.asarray([0, 2, 4], dtype=int)], "val": [], "test": []},
            "raw_label_parts": {"train": [labels], "val": [], "test": []},
            "group_symbols": {"train": [symbols], "val": [], "test": []},
            "group_sizes": {"train": [3], "val": [], "test": []},
            "group_as_of_dates": {"train": ["2025-01-20"], "val": [], "test": []},
            "future_return_parts": {"train": {"5d": [labels]}, "val": {"5d": []}, "test": {"5d": []}},
            "future_max_drawdown_parts": {"train": {"5d": [labels]}, "val": {"5d": []}, "test": {"5d": []}},
        }
    }
    source_stats = dataset_service._init_ranker_dataset_stats(cfg=source_request.cfg, daily_dir=tmp_path, snapshot_days=100, lookahead=6, purge_set_days=0)
    source_stats.update({"snapshot_read_success_days": 100, "industry_by_symbol": {}, "splits": {"train": 1, "val": 0, "test": 0}})
    persisted = runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="raw_return_encoding_source",
        requests=[source_request],
        parts_by_trader=source_parts,
        stats_by_trader={"trend": source_stats},
    )
    assert persisted is not None
    loaded = runtime_mod._try_load_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="raw_return_encoding_target",
        requests=[target_request],
    )
    assert loaded is not None
    parts, stats, event = loaded
    assert event["status"] == "hit_reencoded"
    trend_parts = _require_dict(parts["trend"])
    assert _require_array(_require_list(_require_dict(trend_parts["parts_X"])["train"])[0]).tolist() == x_group.tolist()
    assert _require_array(_require_list(_require_dict(trend_parts["parts_y"])["train"])[0]).tolist() == [0, 1, 3]
    assert np.allclose(
        _require_array(_require_list(_require_dict(trend_parts["raw_label_parts"])["train"])[0]),
        labels,
    )
    trend_stats = _require_dict(stats["trend"])
    assert trend_stats["cache_reencoded_from_raw_label_parts"] is True
    assert _require_dict(trend_stats["config"])["target_encoding"] == target_encoding


def test_paired_control_shared_dataset_cache_projects_wide_feature_view_without_rebuild(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.lgbm_training_runtime_shared_dataset_helpers as shared_helpers
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        SharedTraderDatasetRequest,
        SSOTRankerDatasetConfig,
    )

    runtime_dir = tmp_path / "runtime_data"
    cache_root = tmp_path / "cache"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))

    def _cfg(
        feature_cols: tuple[str, ...],
        feature_set_version: str,
        *,
        train_start: str,
        train_end: str,
        val_start: str,
        val_end: str,
        test_start: str,
        test_end: str,
        end_yyyymmdd: str,
    ) -> SSOTRankerDatasetConfig:
        return SSOTRankerDatasetConfig(
            label_version="label_v7_stable_compounding_quality_floor_v1",
            label_family="stable_compounding_quality_floor_v1",
            industry_neutral_label=False,
            feature_set_version=feature_set_version,
            feature_cols=feature_cols,
            train_month_start=202501,
            train_month_end=202501,
            val_month_start=202502,
            val_month_end=202502,
            test_month_start=202503,
            test_month_end=202503,
            train_date_start=train_start,
            train_date_end=train_end,
            val_date_start=val_start,
            val_date_end=val_end,
            test_date_start=test_start,
            test_date_end=test_end,
            start_yyyymmdd="20250101",
            end_yyyymmdd=end_yyyymmdd,
        )

    wide_request = SharedTraderDatasetRequest(
        trader_type="stable",
        cfg=_cfg(
            ("return_5d", "total_mv_log", "structure_pullback_quality"),
            "wide_feature_set",
            train_start="2025-01-01",
            train_end="2025-01-31",
            val_start="2025-02-01",
            val_end="2025-02-28",
            test_start="2025-03-01",
            test_end="2025-03-31",
            end_yyyymmdd="20250331",
        ),
        encode_relevance=runtime_mod._encode_rank_labels_0_4,
    )
    narrow_request = SharedTraderDatasetRequest(
        trader_type="stable",
        cfg=_cfg(
            ("return_5d", "total_mv_log"),
            "narrow_feature_set",
            train_start="2025-01-10",
            train_end="2025-01-30",
            val_start="2025-02-10",
            val_end="2025-02-28",
            test_start="2025-03-10",
            test_end="2025-03-20",
            end_yyyymmdd="20250320",
        ),
        encode_relevance=runtime_mod._encode_rank_labels_0_4,
    )
    parts_by_trader: dict[str, object] = {
        "stable": {
            "feature_cols": ["return_5d", "total_mv_log", "structure_pullback_quality"],
            "parts_X": {
                "train": [np.asarray([[0.01, 10.0, 0.8], [0.02, 20.0, 0.4]], dtype=float)],
                "val": [np.asarray([[0.03, 30.0, 0.7], [0.04, 40.0, 0.3]], dtype=float)],
                "test": [],
            },
            "parts_y": {"train": [np.asarray([4, 4], dtype=int)], "val": [np.asarray([4, 4], dtype=int)], "test": []},
            "raw_label_parts": {
                "train": [np.asarray([0.02, 0.01], dtype=float)],
                "val": [np.asarray([0.03, 0.02], dtype=float)],
                "test": [],
            },
            "group_symbols": {"train": [["000001.SZ", "000002.SZ"]], "val": [["000003.SZ", "000004.SZ"]], "test": []},
            "group_sizes": {"train": [2], "val": [2], "test": []},
            "group_as_of_dates": {"train": ["2025-01-20"], "val": ["2025-02-20"], "test": []},
            "future_return_parts": {
                "train": {
                    "5d": [np.asarray([0.02, -0.03], dtype=float)],
                    "10d": [np.asarray([0.03, -0.04], dtype=float)],
                    "12d": [np.asarray([0.035, -0.045], dtype=float)],
                    "20d": [np.asarray([0.04, -0.05], dtype=float)],
                    "60d": [np.asarray([0.08, -0.06], dtype=float)],
                },
                "val": {
                    "5d": [np.asarray([0.02, -0.03], dtype=float)],
                    "10d": [np.asarray([0.03, -0.04], dtype=float)],
                    "12d": [np.asarray([0.035, -0.045], dtype=float)],
                    "20d": [np.asarray([0.04, -0.05], dtype=float)],
                    "60d": [np.asarray([0.08, -0.06], dtype=float)],
                },
                "test": {"5d": [], "10d": [], "12d": [], "20d": [], "60d": []},
            },
            "future_max_drawdown_parts": {
                "train": {
                    "5d": [np.asarray([0.01, 0.02], dtype=float)],
                    "10d": [np.asarray([0.01, 0.02], dtype=float)],
                    "12d": [np.asarray([0.015, 0.025], dtype=float)],
                    "20d": [np.asarray([0.02, 0.03], dtype=float)],
                    "60d": [np.asarray([0.03, 0.04], dtype=float)],
                },
                "val": {
                    "5d": [np.asarray([0.01, 0.02], dtype=float)],
                    "10d": [np.asarray([0.01, 0.02], dtype=float)],
                    "12d": [np.asarray([0.015, 0.025], dtype=float)],
                    "20d": [np.asarray([0.02, 0.03], dtype=float)],
                    "60d": [np.asarray([0.03, 0.04], dtype=float)],
                },
                "test": {"5d": [], "10d": [], "12d": [], "20d": [], "60d": []},
            },
        }
    }
    source_stats = dataset_service._init_ranker_dataset_stats(
        cfg=wide_request.cfg,
        daily_dir=tmp_path,
        snapshot_days=0,
        lookahead=dataset_service._effective_label_lookahead_trading_days(cfg=wide_request.cfg),
        purge_set_days=0,
        pandera_strictness=dataset_service._PANDERA_WARNING_ONLY,
    )
    source_stats.update({"success": True, "splits": {"train": 1, "val": 1, "test": 0}, "industry_by_symbol": {}})
    stats_by_trader: dict[str, object] = {"stable": source_stats}

    source_slice_request = SharedTraderDatasetRequest(
        trader_type=narrow_request.trader_type,
        cfg=replace(
            narrow_request.cfg,
            feature_cols=wide_request.cfg.feature_cols,
            feature_set_version=wide_request.cfg.feature_set_version,
        ),
        encode_relevance=narrow_request.encode_relevance,
        include_splits=narrow_request.include_splits,
    )
    exact_slice = dataset_service.slice_shared_ranker_dataset_parts_to_exact_request(
        source_parts=_require_dict(parts_by_trader["stable"]),
        source_stats=source_stats,
        request=source_slice_request,
    )
    assert exact_slice is not None
    projected_slice = shared_helpers._try_project_cached_features_with_existing_labels(
        request=narrow_request,
        cached_parts=exact_slice[0],
        cached_stats=exact_slice[1],
    )
    assert projected_slice is not None

    runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="pair_feature_projection_demo",
        requests=[wide_request],
        parts_by_trader=parts_by_trader,
        stats_by_trader=stats_by_trader,
    )

    loaded = runtime_mod._try_load_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="pair_feature_projection_demo",
        requests=[narrow_request],
    )

    assert loaded is not None
    loaded_parts, loaded_stats, event = loaded
    assert event["status"] == "hit_exact_split_fact_slice"
    stable_parts = _require_dict(loaded_parts["stable"])
    parts_x = _require_dict(stable_parts["parts_X"])
    train_parts = _require_list(parts_x["train"])
    stable_stats = _require_dict(loaded_stats["stable"])
    assert stable_parts["feature_cols"] == ["return_5d", "total_mv_log"]
    assert stable_stats["cache_exact_split_feature_projected"] is True
    assert _require_array(train_parts[0]).shape == (2, 2)
    np.testing.assert_allclose(_require_array(train_parts[0])[0], np.asarray([0.01, 10.0]))
    assert _require_dict(stable_stats["config"])["feature_set_version"] == "narrow_feature_set"


def test_paired_control_shared_dataset_cache_projects_non_multi_label_without_rebuild(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        SharedTraderDatasetRequest,
        SSOTRankerDatasetConfig,
    )

    runtime_dir = tmp_path / "runtime_data"
    cache_root = tmp_path / "cache"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))

    def _cfg(feature_cols: tuple[str, ...]) -> SSOTRankerDatasetConfig:
        return SSOTRankerDatasetConfig(
            label_version="label_v7_quality_guard_v2_h12",
            label_family="quality_guard_v2",
            entry_delay_days=1,
            horizon_days=12,
            industry_neutral_label=True,
            risk_adjusted_label=False,
            risk_adjusted_epsilon=0.005,
            tail_risk_threshold=0.05,
            feature_set_version="feature_set_demo",
            feature_cols=feature_cols,
            train_month_start=202501,
            train_month_end=202501,
            val_month_start=202502,
            val_month_end=202502,
            test_month_start=202503,
            test_month_end=202503,
            embargo_trading_days=13,
            start_yyyymmdd="20250101",
            end_yyyymmdd="20250331",
        )

    wide_request = SharedTraderDatasetRequest(
        trader_type="stable",
        cfg=_cfg(("return_5d", "total_mv_log", "crash_tail_ratio_20d")),
        encode_relevance=runtime_mod._encode_rank_labels_0_4,
    )
    narrow_request = SharedTraderDatasetRequest(
        trader_type="stable",
        cfg=_cfg(("return_5d", "total_mv_log")),
        encode_relevance=runtime_mod._encode_rank_labels_0_4,
    )
    parts_by_trader: dict[str, object] = {
        "stable": {
            "feature_cols": ["return_5d", "total_mv_log", "crash_tail_ratio_20d"],
            "parts_X": {
                "train": [np.asarray([[0.01, 10.0, 0.8], [0.02, 20.0, 0.4]], dtype=float)],
                "val": [],
                "test": [],
            },
            "parts_y": {"train": [np.asarray([4, 0], dtype=int)], "val": [], "test": []},
            "group_symbols": {"train": [["000001.SZ", "000002.SZ"]], "val": [], "test": []},
            "group_sizes": {"train": [2], "val": [], "test": []},
            "group_as_of_dates": {"train": ["2025-01-20"], "val": [], "test": []},
        }
    }
    stats_by_trader: dict[str, object] = {
        "stable": {
            "success": True,
            "config": {
                "label_version": wide_request.cfg.label_version,
                "label_family": wide_request.cfg.label_family,
                "entry_delay_days": wide_request.cfg.entry_delay_days,
                "horizon_days": wide_request.cfg.horizon_days,
                "risk_adjusted_label": wide_request.cfg.risk_adjusted_label,
                "risk_adjusted_epsilon": wide_request.cfg.risk_adjusted_epsilon,
                "industry_neutral_label": wide_request.cfg.industry_neutral_label,
                "tail_risk_threshold": wide_request.cfg.tail_risk_threshold,
                "allow_experimental_multi_horizon_label": wide_request.cfg.allow_experimental_multi_horizon_label,
                "embargo_trading_days": wide_request.cfg.embargo_trading_days,
                "feature_cols": list(wide_request.cfg.feature_cols),
            },
            "splits": {"train": 1, "val": 0, "test": 0},
            "industry_by_symbol": {},
        }
    }

    runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="pair_non_multi_feature_projection",
        requests=[wide_request],
        parts_by_trader=parts_by_trader,
        stats_by_trader=stats_by_trader,
    )
    loaded = runtime_mod._try_load_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="pair_non_multi_feature_projection",
        requests=[narrow_request],
    )

    assert loaded is not None
    loaded_parts, loaded_stats, event = loaded
    assert event["status"] == "hit_projected_feature_view"
    stable_parts = _require_dict(loaded_parts["stable"])
    stable_stats = _require_dict(loaded_stats["stable"])
    cached_labels = _require_list(_require_dict(_require_dict(parts_by_trader["stable"])["parts_y"])["train"])
    loaded_labels = _require_list(_require_dict(stable_parts["parts_y"])["train"])
    np.testing.assert_array_equal(_require_array(loaded_labels[0]), _require_array(cached_labels[0]))
    assert stable_stats["cache_projected_features_with_existing_labels"] is True
    train_parts = _require_list(_require_dict(stable_parts["parts_X"])["train"])
    np.testing.assert_allclose(_require_array(train_parts[0]), np.asarray([[0.01, 10.0], [0.02, 20.0]]))


def test_paired_control_shared_dataset_cache_reuses_global_content_across_pair_ids(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        SharedTraderDatasetRequest,
        SSOTRankerDatasetConfig,
    )

    runtime_dir = tmp_path / "runtime_data"
    cache_root = tmp_path / "cache"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))

    cfg = SSOTRankerDatasetConfig(
        label_version="label_v7_raw_return_v1_h5",
        label_family="raw_return_v1",
        industry_neutral_label=False,
        feature_set_version="feature_set_demo",
        feature_cols=("return_5d", "total_mv_log"),
        train_month_start=202501,
        train_month_end=202501,
        val_month_start=202502,
        val_month_end=202502,
        test_month_start=202503,
        test_month_end=202503,
        start_yyyymmdd="20250101",
        end_yyyymmdd="20250331",
    )

    def _encode(values):  # noqa: ANN001
        return [4 if float(value) > 0.0 else 0 for value in values]

    request = SharedTraderDatasetRequest(trader_type="stable", cfg=cfg, encode_relevance=_encode)
    parts_by_trader: dict[str, object] = {
        "stable": {
            "feature_cols": ["return_5d", "total_mv_log"],
            "parts_X": {"train": [np.asarray([[0.01, 10.0]], dtype=float)], "val": [], "test": []},
            "parts_y": {"train": [np.asarray([4], dtype=int)], "val": [], "test": []},
        }
    }
    stats_by_trader: dict[str, object] = {"stable": {"success": True, "config": {"feature_set_version": "feature_set_demo"}}}

    written = runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="pair_a",
        requests=[request],
        parts_by_trader=parts_by_trader,
        stats_by_trader=stats_by_trader,
    )
    assert written is not None
    assert written["cache_scope"] == "global_content"

    loaded = runtime_mod._try_load_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="pair_b",
        requests=[request],
    )

    assert loaded is not None
    loaded_parts, _loaded_stats, event = loaded
    assert event["status"] == "hit"
    assert event["cache_scope"] == "global_content"
    assert event["paired_control_run_id"] == "pair_a"
    stable_parts = _require_dict(loaded_parts["stable"])
    parts_x = _require_dict(stable_parts["parts_X"])
    np.testing.assert_allclose(_require_array(_require_list(parts_x["train"])[0]), np.asarray([[0.01, 10.0]]))


def test_prequential_fold_cache_release_only_removes_current_fold_entry(tmp_path, monkeypatch) -> None:
    from dataclasses import replace

    import zservices.training.lgbm_training_runtime as runtime_mod
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        SharedTraderDatasetRequest,
        SSOTRankerDatasetConfig,
    )

    runtime_dir = tmp_path / "runtime_data"
    cache_root = tmp_path / "cache"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))
    cfg = SSOTRankerDatasetConfig(
        label_version="label_v7_raw_return_v1_h5",
        label_family="raw_return_v1",
        industry_neutral_label=False,
        feature_set_version="feature_set_demo",
        feature_cols=("return_5d",),
        train_month_start=202501,
        train_month_end=202501,
        val_month_start=202502,
        val_month_end=202502,
        test_month_start=202503,
        test_month_end=202503,
        start_yyyymmdd="20250101",
        end_yyyymmdd="20250331",
    )
    request = SharedTraderDatasetRequest(
        trader_type="stable",
        cfg=cfg,
        encode_relevance=lambda values: [4 if float(value) > 0.0 else 0 for value in values],
    )
    foreign_request = SharedTraderDatasetRequest(
        trader_type="stable",
        cfg=replace(cfg, feature_set_version="feature_set_foreign"),
        encode_relevance=lambda values: [4 if float(value) > 0.0 else 0 for value in values],
    )
    parts: dict[str, object] = {
        "stable": {
            "feature_cols": ["return_5d"],
            "parts_X": {"train": [np.asarray([[0.01]], dtype=float)], "val": [], "test": []},
            "parts_y": {"train": [np.asarray([4], dtype=int)], "val": [], "test": []},
        }
    }
    stats: dict[str, object] = {"stable": {"success": True, "config": {"feature_set_version": "feature_set_demo"}}}
    current = runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="fold_current",
        requests=[request],
        parts_by_trader=parts,
        stats_by_trader=stats,
    )
    foreign = runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="fold_foreign",
        requests=[foreign_request],
        parts_by_trader=parts,
        stats_by_trader={"stable": {"success": True, "config": {"feature_set_version": "feature_set_foreign"}}},
    )
    assert current is not None
    assert foreign is not None
    current_path = Path(str(current["cache_path"]))
    foreign_path = Path(str(foreign["cache_path"]))
    assert current_path.exists()
    assert foreign_path.exists()

    released = runtime_mod.release_prequential_fold_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="fold_current",
        cache_events=[dict(current), dict(foreign)],
    )

    assert released["status"] == "released"
    assert current_path.exists() is False
    assert foreign_path.exists() is True
    skipped = _require_list(released["skipped"])
    assert any(_require_dict(item)["reason"] == "foreign_or_missing_run_id" for item in skipped)


def test_train_lgbm_runtime_freezes_non_target_trader_to_baseline_results(tmp_path, monkeypatch) -> None:
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    local_cache_root = tmp_path / "local_cache_root"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(local_cache_root))

    _install_dummy_lightgbm(monkeypatch)

    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    monkeypatch.setattr(
        runtime_mod,
        "get_default_lgbm_ranker_label_spec",
        lambda **kwargs: {
            "label_version": f"label_v7_{kwargs.get('trader_type')}",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )
    monkeypatch.setattr(
        stock_behavior_runtime,
        "ensure_stock_behavior_range_ready",
        lambda **kwargs: {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0},
    )
    monkeypatch.setattr(
        dataset_service,
        "evaluate_new_feature_coverage_gate",
        lambda **kwargs: {"passed": True, "failing_features": [], "min_non_nan_ratio": 0.5},
    )

    build_calls: list[list[str]] = []

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        requests = list(kwargs["requests"])
        build_calls.append([str(req.trader_type) for req in requests])
        feature_cols_by_trader = {str(req.trader_type): list(req.cfg.feature_cols) for req in requests}

        def _group(feature_cols: list[str], env: float, conf: float, risk: float, trend: float) -> np.ndarray:
            arr = np.zeros((2, len(feature_cols)), dtype=float)
            _set_market_probability_state(arr, feature_cols, env=env, conf=conf, risk=risk, trend=trend)
            return arr

        shared_parts: dict[str, object] = {}
        shared_stats: dict[str, object] = {}
        for req in requests:
            trader_type = str(req.trader_type)
            trader_feature_cols = feature_cols_by_trader[trader_type]
            shared_parts[trader_type] = {
                "parts_X": {
                    "train": [
                        _group(trader_feature_cols, 1.0, 1.0, 1.0, 1.0),
                        _group(trader_feature_cols, 3.0, 1.0, 3.0, -1.0),
                    ],
                    "val": [_group(trader_feature_cols, 1.0, 1.0, 1.0, 1.0)],
                    "test": [_group(trader_feature_cols, 1.0, 1.0, 1.0, 1.0)],
                },
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int), np.asarray([3, 0], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2, 2], "val": [2], "test": [2]},
                "group_as_of_dates": {
                    "train": ["2026-02-03", "2025-02-03"],
                    "val": ["2026-03-03"],
                    "test": ["2026-03-10"],
                },
                "future_return_parts": {
                    "train": {"5d": [np.asarray([0.08, 0.01]), np.asarray([0.05, -0.02])], "10d": [], "20d": [], "60d": []},
                    "val": {
                        "5d": [np.asarray([0.10, 0.02])],
                        "10d": [np.asarray([0.12, 0.03])],
                        "20d": [np.asarray([0.15, 0.04])],
                        "60d": [np.asarray([0.20, 0.05])],
                    },
                    "test": {"5d": [np.asarray([0.09, 0.01])], "10d": [], "20d": [], "60d": [np.asarray([0.18, 0.03])]},
                },
                "future_max_drawdown_parts": {
                    "train": {"5d": [np.asarray([0.03, 0.08]), np.asarray([0.04, 0.11])], "10d": [], "20d": [], "60d": []},
                    "val": {
                        "5d": [np.asarray([0.02, 0.06])],
                        "10d": [np.asarray([0.03, 0.07])],
                        "20d": [np.asarray([0.04, 0.08])],
                        "60d": [np.asarray([0.05, 0.09])],
                    },
                    "test": {"5d": [np.asarray([0.03, 0.07])], "10d": [], "20d": [], "60d": [np.asarray([0.06, 0.10])]},
                },
            }
            shared_stats[trader_type] = {
                "success": True,
                "industry_code_map": {},
                "config": {},
                "future_return_diagnostics": {
                    "train": {"5d": {"future_return_mean": 0.03, "future_return_count": 4}},
                    "val": {
                        "5d": {"future_return_mean": 0.06, "future_return_count": 2},
                        "20d": {"future_return_mean": 0.095, "future_return_count": 2},
                        "60d": {"future_return_mean": 0.125, "future_return_count": 2},
                    },
                    "test": {"5d": {"future_return_mean": 0.05, "future_return_count": 2}},
                },
            }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    baseline_res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_freeze_baseline",
        trader_types=["stable", "trend"],
        feature_scope_spec_by_trader={
            "paired_control_run_id": "pair_demo_freeze_001",
            "paired_control_role": "baseline_shared",
        },
    )
    delta_res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_freeze_delta",
        trader_types=["stable", "trend"],
        feature_scope_spec_by_trader={
            "by_trader": {
                "stable": {
                    "scope_id": "stable_minus_crash_tail_v1",
                    "excluded_features": ["crash_tail_ratio_20d"],
                }
            },
            "paired_control_run_id": "pair_demo_freeze_001",
            "paired_control_role": "stable_only_delta",
        },
    )

    assert baseline_res["success"] is True
    assert delta_res["success"] is True
    assert build_calls == [["stable", "trend"], ["stable", "trend"]]
    baseline_trend = next(item for item in _require_dict_rows(baseline_res["models"]) if item["trader_type"] == "trend")
    delta_trend = next(item for item in _require_dict_rows(delta_res["models"]) if item["trader_type"] == "trend")
    assert delta_trend["model_path"] == baseline_trend["model_path"]
    baseline_quality = _require_dict(json.loads(Path(str(baseline_res["stock_selection_quality_history_path"])).read_text(encoding="utf-8")))
    delta_quality = _require_dict(json.loads(Path(str(delta_res["stock_selection_quality_history_path"])).read_text(encoding="utf-8")))
    assert _require_dict(delta_quality["by_trader"])["trend"] == _require_dict(baseline_quality["by_trader"])["trend"]


def test_train_lgbm_runtime_label_only_paired_control_trains_target_trader(tmp_path, monkeypatch) -> None:
    import zservices.data.stock_behavior_runtime as stock_behavior_runtime
    import zservices.training.lgbm_training_runtime as runtime_mod
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    runtime_dir = tmp_path / "runtime"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    local_cache_root = tmp_path / "local_cache_root"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(local_cache_root))

    _install_dummy_lightgbm(monkeypatch)

    monkeypatch.setattr(runtime_mod, "_try_get_local_stock_daily_max_date_yyyymmdd", lambda **kwargs: "20260320")
    monkeypatch.setattr(
        runtime_mod,
        "get_default_lgbm_ranker_label_spec",
        lambda **kwargs: {
            "label_version": f"label_v7_{kwargs.get('trader_type')}",
            "label_family": "quality_guard_v2",
            "label_epsilon": 0.005,
            "tail_risk_threshold": 0.08,
            "industry_neutral_label": True,
        },
    )
    monkeypatch.setattr(
        stock_behavior_runtime,
        "ensure_stock_behavior_range_ready",
        lambda **kwargs: {"success": True, "expected_days": 10, "ready_days": 10, "missing_days": 0, "refreshed_days": 0},
    )
    monkeypatch.setattr(
        dataset_service,
        "evaluate_new_feature_coverage_gate",
        lambda **kwargs: {"passed": True, "failing_features": [], "min_non_nan_ratio": 0.5},
    )

    build_calls: list[list[str]] = []

    def _fake_build_shared_scan(**kwargs):  # noqa: ANN003
        requests = list(kwargs["requests"])
        build_calls.append([str(req.trader_type) for req in requests])
        feature_cols = list(requests[0].cfg.feature_cols)

        def _group(env: float, conf: float, risk: float, trend: float) -> np.ndarray:
            arr = np.zeros((2, len(feature_cols)), dtype=float)
            _set_market_probability_state(arr, feature_cols, env=env, conf=conf, risk=risk, trend=trend)
            return arr

        shared_parts: dict[str, object] = {}
        shared_stats: dict[str, object] = {}
        for req in requests:
            trader_type = str(req.trader_type)
            shared_parts[trader_type] = {
                "parts_X": {
                    "train": [_group(1.0, 1.0, 1.0, 1.0), _group(3.0, 1.0, 3.0, -1.0)],
                    "val": [_group(1.0, 1.0, 1.0, 1.0)],
                    "test": [_group(1.0, 1.0, 1.0, 1.0)],
                },
                "parts_y": {
                    "train": [np.asarray([4, 1], dtype=int), np.asarray([3, 0], dtype=int)],
                    "val": [np.asarray([4, 1], dtype=int)],
                    "test": [np.asarray([4, 1], dtype=int)],
                },
                "group_sizes": {"train": [2, 2], "val": [2], "test": [2]},
                "group_as_of_dates": {
                    "train": ["2026-02-03", "2025-02-03"],
                    "val": ["2026-03-03"],
                    "test": ["2026-03-10"],
                },
                "future_return_parts": {
                    "train": {"5d": [np.asarray([0.08, 0.01]), np.asarray([0.05, -0.02])], "10d": [], "20d": [], "60d": []},
                    "val": {
                        "5d": [np.asarray([0.10, 0.02])],
                        "10d": [np.asarray([0.12, 0.03])],
                        "20d": [np.asarray([0.15, 0.04])],
                        "60d": [np.asarray([0.20, 0.05])],
                    },
                    "test": {"5d": [np.asarray([0.09, 0.01])], "10d": [], "20d": [], "60d": [np.asarray([0.18, 0.03])]},
                },
                "future_max_drawdown_parts": {
                    "train": {"5d": [np.asarray([0.03, 0.08]), np.asarray([0.04, 0.11])], "10d": [], "20d": [], "60d": []},
                    "val": {
                        "5d": [np.asarray([0.02, 0.06])],
                        "10d": [np.asarray([0.03, 0.07])],
                        "20d": [np.asarray([0.04, 0.08])],
                        "60d": [np.asarray([0.05, 0.09])],
                    },
                    "test": {"5d": [np.asarray([0.03, 0.07])], "10d": [], "20d": [], "60d": [np.asarray([0.06, 0.10])]},
                },
            }
            shared_stats[trader_type] = {
                "success": True,
                "industry_code_map": {},
                "config": {},
                "future_return_diagnostics": {
                    "train": {"5d": {"future_return_mean": 0.03, "future_return_count": 4}},
                    "val": {
                        "5d": {"future_return_mean": 0.06, "future_return_count": 2},
                        "20d": {"future_return_mean": 0.095, "future_return_count": 2},
                        "60d": {"future_return_mean": 0.125, "future_return_count": 2},
                    },
                    "test": {"5d": {"future_return_mean": 0.05, "future_return_count": 2}},
                },
            }
        return shared_parts, shared_stats

    monkeypatch.setattr(dataset_service, "build_ssot_ranker_datasets_shared_scan", _fake_build_shared_scan)

    baseline_res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_label_baseline",
        trader_types=["stable", "trend"],
        feature_scope_spec_by_trader={
            "paired_control_run_id": "pair_demo_label_001",
            "paired_control_role": "baseline_shared",
        },
    )
    delta_res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_label_delta",
        trader_types=["stable", "trend"],
        feature_scope_spec_by_trader={
            "paired_control_run_id": "pair_demo_label_001",
            "paired_control_role": "stable_only_delta",
        },
        label_spec_overrides_by_trader={
            "stable": {
                "tail_risk_threshold": 0.03,
            }
        },
    )

    assert baseline_res["success"] is True
    assert delta_res["success"] is True
    assert build_calls == [["stable", "trend"], ["stable", "trend"]]
    baseline_models = _require_dict_rows(baseline_res["models"])
    delta_models = _require_dict_rows(delta_res["models"])
    baseline_stable = next(item for item in baseline_models if item["trader_type"] == "stable")
    delta_stable = next(item for item in delta_models if item["trader_type"] == "stable")
    baseline_trend = next(item for item in baseline_models if item["trader_type"] == "trend")
    delta_trend = next(item for item in delta_models if item["trader_type"] == "trend")
    assert delta_stable["model_path"] != baseline_stable["model_path"]
    assert delta_stable["tail_risk_threshold"] == 0.03
    assert delta_trend["model_path"] == baseline_trend["model_path"]

    noop_res = runtime_mod._train_lgbm_ranker_models_from_ssot_daily_snapshots(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-03-26",
        job_id="demo_job_label_noop",
        trader_types=["stable"],
        feature_scope_spec_by_trader={
            "paired_control_run_id": "pair_demo_label_noop_001",
            "paired_control_role": "stable_label_only_delta",
        },
        label_spec_overrides_by_trader={
            "stable": {"label_family": "quality_guard_v2"},
        },
    )
    assert noop_res["success"] is False
    assert noop_res["error"] == "paired_control_no_effective_label_delta"


def test_effective_lgbm_label_override_delta_ignores_default_value_restatement() -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    label_spec = {
        "label_family": "explorer_repair_horizon_confirmation_v1",
        "industry_neutral_label": True,
        "label_epsilon": 0.005,
        "tail_risk_threshold": 0.12,
    }

    delta = runtime_mod._effective_lgbm_label_spec_override_delta(
        label_spec=label_spec,
        raw_label_overrides={"label_family": "explorer_repair_horizon_confirmation_v1"},
    )

    assert delta == {}
    assert label_spec["label_family"] == "explorer_repair_horizon_confirmation_v1"


def test_recover_paired_control_shared_dataset_cache_capacity_prunes_other_runs_only(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    cache_root = tmp_path / "cache_root"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))

    old_run_dir = cache_root / runtime_mod._safe_path_segment("pair_old")
    old_run_dir.mkdir(parents=True, exist_ok=True)
    (old_run_dir / "old.pkl").write_bytes(b"legacy")
    global_cache_dir = cache_root / runtime_mod._SHARED_DATASET_GLOBAL_CACHE_DIRNAME
    global_cache_dir.mkdir(parents=True, exist_ok=True)
    (global_cache_dir / "global.pkl").write_bytes(b"global")

    current_run_dir = cache_root / runtime_mod._safe_path_segment("pair_current")
    current_run_dir.mkdir(parents=True, exist_ok=True)
    current_cache_path = current_run_dir / "current.pkl"
    current_cache_path.write_bytes(b"partial")

    result = runtime_mod._recover_paired_control_shared_dataset_cache_capacity(
        runtime_dir=runtime_dir,
        paired_control_run_id="pair_current",
        current_cache_path=current_cache_path,
    )

    assert result["released_current_cache_path"] is True
    assert current_run_dir.exists() is True
    assert current_cache_path.exists() is False
    assert old_run_dir.exists() is False
    assert global_cache_dir.exists() is True
    pruned_run_cache_dirs = _require_str_list(result["pruned_run_cache_dirs"])
    assert any(path.endswith(runtime_mod._safe_path_segment("pair_old")) for path in pruned_run_cache_dirs)


def test_persist_paired_control_shared_dataset_cache_retries_after_enospc(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    cache_root = tmp_path / "cache_root"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))

    @dataclass
    class _DummyCfg:
        feature_set_version: str = "fs_v1"
        feature_cols: list[str] | None = None
        train_month_start: int = 202401
        train_month_end: int = 202412
        val_month_start: int = 202501
        val_month_end: int = 202502
        test_month_start: int = 202503
        test_month_end: int = 202504
        start_yyyymmdd: str = "20240101"
        end_yyyymmdd: str = "20250430"

        def __post_init__(self) -> None:
            if self.feature_cols is None:
                self.feature_cols = ["f1", "f2"]

    class _DummyRequest:
        trader_type = "stable"
        cfg = _DummyCfg()
        include_splits = ("train", "val", "test")

        @staticmethod
        def encode_relevance(values):  # noqa: ANN001
            return values

    requests = [_DummyRequest()]
    parts_by_trader: dict[str, object] = {"stable": {"parts_X": {"train": [np.zeros((1, 2), dtype=float)]}}}
    stats_by_trader: dict[str, object] = {"stable": {"snapshot_days": 1, "lookahead_trading_days": 0}}

    global_cache_dir = cache_root / runtime_mod._SHARED_DATASET_GLOBAL_CACHE_DIRNAME
    stale_dir = cache_root / runtime_mod._safe_path_segment("pair_old")
    stale_dir.mkdir(parents=True, exist_ok=True)
    (stale_dir / "stale.pkl").write_bytes(b"legacy")

    original_write_bytes = Path.write_bytes
    call_counter = {"count": 0}

    def _fake_write_bytes(path_obj: Path, data: bytes) -> int:
        if path_obj.parent == global_cache_dir and call_counter["count"] == 0:
            call_counter["count"] += 1
            original_write_bytes(path_obj, b"partial-cache")
            raise OSError(errno.ENOSPC, "No space left on device")
        return original_write_bytes(path_obj, data)

    monkeypatch.setattr(Path, "write_bytes", _fake_write_bytes)

    out = runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="pair_current",
        requests=requests,
        parts_by_trader=parts_by_trader,
        stats_by_trader=stats_by_trader,
    )

    assert out is not None
    assert out["status"] == "written"
    capacity_recovery = _require_dict(out["capacity_recovery"])
    pruned_run_cache_dirs = _require_str_list(capacity_recovery["pruned_run_cache_dirs"])
    assert capacity_recovery["released_current_cache_path"] is True
    assert any(path.endswith(runtime_mod._safe_path_segment("pair_old")) for path in pruned_run_cache_dirs)
    assert stale_dir.exists() is False
    written_payload = pickle.loads(Path(str(out["cache_path"])).read_bytes())
    assert written_payload["paired_control_run_id"] == "pair_current"


def test_persist_paired_control_shared_dataset_cache_skips_when_capacity_remains_full(tmp_path, monkeypatch) -> None:
    import zservices.training.lgbm_training_runtime as runtime_mod

    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    cache_root = tmp_path / "cache_root"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(cache_root))

    @dataclass
    class _DummyCfg:
        feature_set_version: str = "fs_v1"
        feature_cols: list[str] | None = None
        train_month_start: int = 202401
        train_month_end: int = 202412
        val_month_start: int = 202501
        val_month_end: int = 202502
        test_month_start: int = 202503
        test_month_end: int = 202504
        start_yyyymmdd: str = "20240101"
        end_yyyymmdd: str = "20250430"

        def __post_init__(self) -> None:
            if self.feature_cols is None:
                self.feature_cols = ["f1", "f2"]

    class _DummyRequest:
        trader_type = "stable"
        cfg = _DummyCfg()
        include_splits = ("train", "val", "test")

        @staticmethod
        def encode_relevance(values):  # noqa: ANN001
            return values

    requests = [_DummyRequest()]
    parts_by_trader: dict[str, object] = {"stable": {"parts_X": {"train": [np.zeros((1, 2), dtype=float)]}}}
    stats_by_trader: dict[str, object] = {"stable": {"snapshot_days": 1, "lookahead_trading_days": 0}}
    global_cache_dir = cache_root / runtime_mod._SHARED_DATASET_GLOBAL_CACHE_DIRNAME
    original_write_bytes = Path.write_bytes

    def _always_full(path_obj: Path, data: bytes) -> int:
        if path_obj.parent == global_cache_dir:
            original_write_bytes(path_obj, b"partial-cache")
            raise OSError(errno.ENOSPC, "No space left on device")
        return original_write_bytes(path_obj, data)

    monkeypatch.setattr(Path, "write_bytes", _always_full)

    out = runtime_mod._persist_paired_control_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id="pair_current",
        requests=requests,
        parts_by_trader=parts_by_trader,
        stats_by_trader=stats_by_trader,
    )

    assert out is not None
    assert out["status"] == "skipped_capacity"
    assert Path(str(out["cache_path"])).exists() is False
