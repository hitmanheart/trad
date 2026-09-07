"""
文件路径：tests/unit/zservices/trading/test_stock_selector_config_registry.py
文件名：test_stock_selector_config_registry.py
文件职责：验证 stock selector registry 的手工 adopt 逻辑，确保 production 固定到已审核模型路径。
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path
from typing import Any

import pytest


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _write_selector_model_bundle(tmp_path: Path, container_model_path: str, feature_cols: list[str]) -> None:
    host_path = tmp_path / str(container_model_path).removeprefix("/app/")
    host_path.parent.mkdir(parents=True, exist_ok=True)
    with host_path.open("wb") as f:
        pickle.dump({"feature_cols": list(feature_cols)}, f)


def _write_adjusted_selector_model_bundle(tmp_path: Path, container_model_path: str, feature_cols: list[str]) -> None:
    host_path = tmp_path / str(container_model_path).removeprefix("/app/")
    host_path.parent.mkdir(parents=True, exist_ok=True)
    with host_path.open("wb") as f:
        pickle.dump(
            {
                "feature_cols": list(feature_cols),
                "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
                "training_parameter_snapshot": {
                    "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
                },
                "price_input_identity": {
                    "identity_scope": "daily_snapshot_range_count_metadata_sha256_v1",
                },
            },
            f,
        )


def test_bootstrap_default_declares_current_6m_formal_profile(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    reg = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")

    current = _as_dict(reg.get_current("global"))
    metadata = _as_dict(current.get("metadata"))
    assert metadata.get("training_profile_id") == "stock_selection_lgbm_profile_6m_td42_msw_soft_v2"
    assert metadata.get("note") == "bootstrap_default_formal_lgbm_6m"


def test_registry_save_preserves_previous_file_when_serialization_fails(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    registry = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    registry_path = tmp_path / "stock_selector_registry__global.json"
    registry_path.write_text('{"current":{"version_id":"previous"}}', encoding="utf-8")

    with pytest.raises(TypeError):
        registry._save("global", {"invalid": {"not-json-serializable"}})

    assert json.loads(registry_path.read_text(encoding="utf-8")) == {"current": {"version_id": "previous"}}


def test_adjusted_candidate_adopt_requires_and_preserves_price_identity(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    model_path = "/app/models/stock_selection_lgbm_ranker/stable__adjusted_candidate.pkl"
    _write_adjusted_selector_model_bundle(tmp_path, model_path, ["feat_shared"])
    reg = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")

    manifest = {
        "as_of_date": "2026-08-16",
        "job_id": "adjusted_candidate",
        "version_id": "adjusted_candidate_v1",
        "feature_set_version": "stock_selection_features_v12_adjusted_price_dual_view_candidate",
        "label_family_version": "label_v7_adjusted_price_dual_view_v1",
        "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
        "price_input_identity": {"identity_scope": "daily_snapshot_filename_size_mtime_ns"},
        "models": [
            {
                "trader_type": "stable",
                "success": True,
                "model_path": model_path,
                "label_version": "adjusted_label_v1",
                "effective_feature_cols": ["feat_shared"],
                "price_input_identity": {
                    "identity_scope": "daily_snapshot_range_count_metadata_sha256_v1",
                },
            }
        ],
    }
    current = reg.adopt_lgbm_ranker_manifest(
        env_tag="global",
        manifest=manifest,
        manifest_path="runtime_data/stock_selection_lgbm_ranker/adjusted_candidate.json",
        target_trader_types=["stable"],
    )
    config = _as_dict(current.get("config"))
    metadata = _as_dict(current.get("metadata"))
    assert config.get("lgbm_ranker_feature_set_version") == "mixed_by_trader"
    assert config.get("lgbm_ranker_price_adjustment_semantics") == "mixed_by_trader"
    feature_versions = _as_dict(metadata.get("feature_set_version_by_trader"))
    price_semantics = _as_dict(metadata.get("price_adjustment_semantics_by_trader"))
    price_identities = _as_dict(metadata.get("price_input_identity_by_trader"))
    assert feature_versions["stable"] == "stock_selection_features_v12_adjusted_price_dual_view_candidate"
    assert feature_versions["trend"] == "stock_selection_features_v11_1_energy_profile_trader_specific"
    assert price_semantics["stable"] == "raw_ohlc_times_same_day_adj_factor_v1"
    assert price_semantics["trend"] == "raw_ohlcv_v1"
    assert _as_dict(price_identities["stable"])["identity_scope"] == ("daily_snapshot_range_count_metadata_sha256_v1")
    assert _as_dict(metadata.get("price_input_identity"))["status"] == "mixed_by_trader"

    with pytest.raises(ValueError, match="adjusted_price_manifest_missing_price_adjustment_semantics"):
        reg.adopt_lgbm_ranker_manifest(
            env_tag="global",
            manifest={**manifest, "price_adjustment_semantics": "raw_ohlcv_v1"},
            manifest_path="runtime_data/stock_selection_lgbm_ranker/adjusted_candidate_bad.json",
            target_trader_types=["stable"],
        )


def test_adjusted_candidate_adopt_rejects_manifest_artifact_identity_mismatch(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    model_path = "/app/models/stock_selection_lgbm_ranker/stable__adjusted_identity_mismatch.pkl"
    _write_adjusted_selector_model_bundle(tmp_path, model_path, ["feat_shared"])
    reg = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")

    with pytest.raises(
        ValueError,
        match="adjusted_price_manifest_model_price_input_identity_mismatch:stable",
    ):
        reg.adopt_lgbm_ranker_manifest(
            env_tag="global",
            manifest={
                "as_of_date": "2026-08-16",
                "job_id": "adjusted_identity_mismatch",
                "feature_set_version": "stock_selection_features_v12_adjusted_price_dual_view_candidate",
                "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
                "price_input_identity": {"identity_scope": "daily_snapshot_filename_size_mtime_ns"},
                "models": [
                    {
                        "trader_type": "stable",
                        "success": True,
                        "model_path": model_path,
                        "price_input_identity": {
                            "identity_scope": "different_source_window",
                        },
                    }
                ],
            },
            manifest_path="runtime_data/stock_selection_lgbm_ranker/adjusted_identity_mismatch.json",
            target_trader_types=["stable"],
        )


def test_adopt_lgbm_manifest_pins_per_trader_model_paths(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    _write_selector_model_bundle(tmp_path, "/app/models/stock_selection_lgbm_ranker/stable__job_001.pkl", ["feat_stable", "feat_shared"])
    _write_selector_model_bundle(tmp_path, "/app/models/stock_selection_lgbm_ranker/trend__job_001.pkl", ["feat_trend", "feat_shared"])
    reg = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")
    current = reg.adopt_lgbm_ranker_manifest(
        env_tag="global",
        manifest={
            "as_of_date": "2026-03-24",
            "job_id": "job_001",
            "design_version": "stock_selection_lgbm_fix_lgbm_2_v1",
            "feature_set_version": "stock_selection_features_v4",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": "supervised_shadow::selector_custom_v1",
            "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
            "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
            "style_fit_shadow_trained_at": "2026-03-24T18:30:00+08:00",
            "style_fit_shadow_status": "supervised_shadow_trained",
            "feature_scope_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "trend_scope_v1",
                "opportunistic": "shared_scope_all_traders",
                "explorer": "repair_scope_v1",
            },
            "feature_scope_signature_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "trend_scope_v1_sig",
                "opportunistic": "shared_scope_all_traders",
                "explorer": "repair_scope_v1_sig",
            },
            "scope_evidence_run_ids": ["selector_quality_repair_204716", "selector_quality_repair_225238"],
            "scope_decision_note": "per-trader draft scopes from selector quality repair experiments",
            "train_window_months": 18,
            "models": [
                {
                    "trader_type": "stable",
                    "success": True,
                    "model_path": "/app/models/stock_selection_lgbm_ranker/stable__job_001.pkl",
                    "label_version": "label_v3_industry_neutral_risk_adj_open_open_h12",
                },
                {
                    "trader_type": "trend",
                    "success": True,
                    "model_path": "/app/models/stock_selection_lgbm_ranker/trend__job_001.pkl",
                    "label_version": "label_v3_industry_neutral_risk_adj_open_open_h10",
                },
                {
                    "trader_type": "explorer",
                    "success": False,
                    "model_path": "/app/models/stock_selection_lgbm_ranker/explorer__job_001.pkl",
                },
            ],
        },
        manifest_path="runtime_data/stock_selection_lgbm_ranker/2026-03-24_lgbm_ranker_manifest__job_001.json",
    )

    assert str(current.get("version_id") or "").startswith("lgbm_ranker__2026-03-24__job_001")
    cfg = _as_dict(current.get("config"))
    assert bool(cfg.get("lgbm_ranker_enabled")) is True
    model_paths = _as_dict(cfg.get("lgbm_ranker_model_paths"))
    assert model_paths.get("stable") == "/app/models/stock_selection_lgbm_ranker/stable__job_001.pkl"
    assert model_paths.get("trend") == "/app/models/stock_selection_lgbm_ranker/trend__job_001.pkl"
    assert "explorer" not in model_paths

    latest = _as_dict(reg.get_current("global"))
    latest_meta = _as_dict(latest.get("metadata"))
    assert (latest_meta.get("design_version") or "") == "stock_selection_lgbm_fix_lgbm_2_v1"
    assert (latest_meta.get("training_profile_id") or "") == "stock_selection_lgbm_profile_18m_td84_msw_soft_v1"
    assert (latest_meta.get("feature_set_version") or "") == "stock_selection_features_v4"
    assert (latest_meta.get("label_family_version") or "") == "label_v7"
    assert _as_dict(latest_meta.get("feature_scope_by_trader")).get("trend") == "trend_scope_v1"
    assert _as_dict(latest_meta.get("feature_scope_signature_by_trader")).get("explorer") == "repair_scope_v1_sig"
    assert (latest_meta.get("style_fit_source_mode") or "") == "supervised"
    assert (latest_meta.get("style_fit_shadow_version_id") or "") == "supervised_shadow::selector_custom_v1"
    assert (latest_meta.get("style_fit_shadow_label_version") or "") == "style_fit_shadow_label_trader_aligned_v1"
    assert (latest_meta.get("style_fit_shadow_artifact_path") or "") == "runtime_data/tmp/style_fit_shadow_report_last.json"
    assert (latest_meta.get("style_fit_shadow_trained_at") or "") == "2026-03-24T18:30:00+08:00"
    assert (latest_meta.get("style_fit_shadow_status") or "") == "supervised_shadow_trained"
    assert (latest_meta.get("scope_evidence_run_ids") or []) == [
        "selector_quality_repair_204716",
        "selector_quality_repair_225238",
    ]
    stable_cols = _as_dict(latest_meta.get("effective_feature_cols_by_trader")).get("stable") or []
    assert stable_cols == ["feat_stable", "feat_shared"]
    explorer_detail = _as_dict(_as_dict(latest_meta.get("feature_scope_details_by_trader")).get("explorer"))
    assert explorer_detail.get("scope_id") == "repair_scope_v1"
    assert explorer_detail.get("feature_scope_signature") == "repair_scope_v1_sig"
    history = reg.get_history("global")
    assert len(history) >= 1


def test_adopt_manifest_reads_training_parameters_from_nested_snapshot(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    model_path = "/app/models/stock_selection_lgbm_ranker/stable__nested.pkl"
    _write_selector_model_bundle(tmp_path, model_path, ["feature_a"])
    reg = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    current = reg.adopt_lgbm_ranker_manifest(
        env_tag="global",
        manifest={
            "as_of_date": "2026-07-10",
            "job_id": "nested_parameters",
            "models": [{"trader_type": "stable", "success": True, "model_path": model_path}],
            "training_parameter_snapshot": {
                "train_window_months": 18,
                "sample_time_decay_enabled": True,
                "market_state_weight_enabled": True,
                "split_protocol": "exact_date_ranges_by_trader_v1",
                "deployment_split_role": "post_oos_latest_mature_refit",
            },
        },
        manifest_path="runtime_data/stock_selection_lgbm_ranker/nested.json",
    )

    metadata = _as_dict(current.get("metadata"))
    assert metadata.get("train_window_months") == 18
    assert metadata.get("sample_time_decay_enabled") is True
    assert metadata.get("market_state_weight_enabled") is True
    assert metadata.get("split_protocol") == "exact_date_ranges_by_trader_v1"
    assert metadata.get("deployment_split_role") == "post_oos_latest_mature_refit"


def test_adopt_lgbm_manifest_defaults_shared_scope_when_manifest_missing_scope_fields(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    _write_selector_model_bundle(tmp_path, "/app/models/stock_selection_lgbm_ranker/stable__job_default_scope.pkl", ["feat_stable_default"])
    _write_selector_model_bundle(tmp_path, "/app/models/stock_selection_lgbm_ranker/trend__job_default_scope.pkl", ["feat_trend_default"])
    _write_selector_model_bundle(tmp_path, "/app/models/stock_selection_lgbm_ranker/opportunistic__job_default_scope.pkl", ["feat_opp_default"])
    _write_selector_model_bundle(tmp_path, "/app/models/stock_selection_lgbm_ranker/explorer__job_default_scope.pkl", ["feat_explorer_default"])
    reg = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")
    current = reg.adopt_lgbm_ranker_manifest(
        env_tag="global",
        manifest={
            "as_of_date": "2026-03-25",
            "job_id": "job_default_scope",
            "models": [
                {
                    "trader_type": "stable",
                    "success": True,
                    "model_path": "/app/models/stock_selection_lgbm_ranker/stable__job_default_scope.pkl",
                },
                {
                    "trader_type": "trend",
                    "success": True,
                    "model_path": "/app/models/stock_selection_lgbm_ranker/trend__job_default_scope.pkl",
                },
                {
                    "trader_type": "opportunistic",
                    "success": True,
                    "model_path": "/app/models/stock_selection_lgbm_ranker/opportunistic__job_default_scope.pkl",
                },
                {
                    "trader_type": "explorer",
                    "success": True,
                    "model_path": "/app/models/stock_selection_lgbm_ranker/explorer__job_default_scope.pkl",
                },
            ],
        },
    )

    meta = _as_dict(current.get("metadata"))
    assert meta.get("feature_scope_by_trader") == {
        "stable": "shared_scope_all_traders",
        "trend": "shared_scope_all_traders",
        "opportunistic": "shared_scope_all_traders",
        "explorer": "shared_scope_all_traders",
    }
    assert meta.get("feature_scope_signature_by_trader") == {
        "stable": "shared_scope_all_traders",
        "trend": "shared_scope_all_traders",
        "opportunistic": "shared_scope_all_traders",
        "explorer": "shared_scope_all_traders",
    }
    assert meta.get("style_fit_source_mode") == "supervised"
    assert meta.get("style_fit_shadow_version_id") == "supervised_shadow::lgbm_ranker__2026-03-25__job_default_scope"
    assert meta.get("style_fit_shadow_label_version") == "style_fit_shadow_label_trader_aligned_v1"
    assert meta.get("style_fit_shadow_artifact_path") == "runtime_data/tmp/style_fit_shadow_report_last.json"
    assert meta.get("style_fit_shadow_status") == "supervised_shadow_pending_refresh"
    assert str(meta.get("style_fit_shadow_refreshed_at") or "").strip()
    assert _as_dict(meta.get("effective_feature_cols_by_trader")).get("stable") == ["feat_stable_default"]
    assert _as_dict(_as_dict(meta.get("feature_scope_details_by_trader")).get("stable")).get("scope_id") == "shared_scope_all_traders"


def test_targeted_lgbm_manifest_adopt_preserves_other_trader_models(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    _write_selector_model_bundle(tmp_path, "/models/stable_old.pkl", ["feat_stable_old"])
    _write_selector_model_bundle(tmp_path, "/models/trend_old.pkl", ["feat_trend_old"])
    _write_selector_model_bundle(tmp_path, "/models/opportunistic_old.pkl", ["feat_opp_old"])
    _write_selector_model_bundle(tmp_path, "/models/explorer_old.pkl", ["feat_explorer_old"])
    _write_selector_model_bundle(tmp_path, "/models/opportunistic_new.pkl", ["feat_opp_new"])
    reg = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")
    reg.adopt_lgbm_ranker_manifest(
        env_tag="global",
        manifest={
            "as_of_date": "2026-04-13",
            "job_id": "old_prod",
            "training_profile_id": "profile_old",
            "feature_set_version": "features_old",
            "label_family_version": "label_v7",
            "models": [
                {"success": True, "trader_type": "stable", "model_path": "/models/stable_old.pkl", "label_version": "label_v7_quality_guard_v2"},
                {"success": True, "trader_type": "trend", "model_path": "/models/trend_old.pkl", "label_version": "label_v7_trend_retention_v2"},
                {"success": True, "trader_type": "opportunistic", "model_path": "/models/opportunistic_old.pkl", "label_version": "label_v7_asymmetric_offense_v2"},
                {"success": True, "trader_type": "explorer", "model_path": "/models/explorer_old.pkl", "label_version": "label_v7_structural_repair_v1"},
            ],
            "feature_scope_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "trend_minus_legacy_noise_keep_core_v1",
                "opportunistic": "shared_scope_all_traders",
                "explorer": "shared_scope_all_traders",
            },
            "feature_scope_signature_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "trend_noise_sig",
                "opportunistic": "shared_scope_all_traders",
                "explorer": "shared_scope_all_traders",
            },
        },
        manifest_path="runtime_data/old_prod_manifest.json",
        note="old_prod",
    )

    current = reg.adopt_lgbm_ranker_manifest(
        env_tag="global",
        manifest={
            "as_of_date": "2026-04-23",
            "job_id": "opportunistic_candidate",
            "training_profile_id": "profile_new",
            "feature_set_version": "features_new",
            "label_family_version": "label_v7",
            "models": [
                {"success": True, "trader_type": "stable", "model_path": "/models/stable_candidate_should_not_apply.pkl", "label_version": "label_v7_quality_guard_v9"},
                {"success": True, "trader_type": "trend", "model_path": "/models/trend_candidate_should_not_apply.pkl", "label_version": "label_v7_trend_noise_v9"},
                {
                    "success": True,
                    "trader_type": "opportunistic",
                    "model_path": "/models/opportunistic_new.pkl",
                    "label_version": "label_v7_industry_neutral_opportunistic_style_horizon_weighting_v1_h5",
                },
                {"success": True, "trader_type": "explorer", "model_path": "/models/explorer_candidate_should_not_apply.pkl", "label_version": "label_v7_explorer_v9"},
            ],
            "feature_scope_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "shared_scope_all_traders",
                "opportunistic": "shared_scope_all_traders",
                "explorer": "shared_scope_all_traders",
            },
            "feature_scope_signature_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "shared_scope_all_traders",
                "opportunistic": "shared_scope_all_traders",
                "explorer": "shared_scope_all_traders",
            },
        },
        manifest_path="runtime_data/opportunistic_candidate_manifest.json",
        note="targeted_opportunistic",
        target_trader_types=["opportunistic"],
    )

    model_paths = _as_dict(_as_dict(current.get("config")).get("lgbm_ranker_model_paths"))
    metadata = _as_dict(current.get("metadata"))
    labels = _as_dict(metadata.get("label_version_by_trader"))
    scopes = _as_dict(metadata.get("feature_scope_by_trader"))
    matrix = _as_dict(metadata.get("selector_model_matrix_by_trader"))
    profile_by_trader = _as_dict(metadata.get("training_profile_id_by_trader"))
    manifest_by_trader = _as_dict(metadata.get("manifest_path_by_trader"))

    assert model_paths["opportunistic"] == "/models/opportunistic_new.pkl"
    assert model_paths["stable"] == "/models/stable_old.pkl"
    assert model_paths["trend"] == "/models/trend_old.pkl"
    assert model_paths["explorer"] == "/models/explorer_old.pkl"
    assert labels["opportunistic"] == "label_v7_industry_neutral_opportunistic_style_horizon_weighting_v1_h5"
    assert labels["trend"] == "label_v7_trend_retention_v2"
    assert scopes["trend"] == "trend_minus_legacy_noise_keep_core_v1"
    assert metadata["targeted_adopt_trader_types"] == ["opportunistic"]
    assert matrix["trend"]["feature_scope_id"] == "trend_minus_legacy_noise_keep_core_v1"
    assert matrix["opportunistic"]["model_path"] == "/models/opportunistic_new.pkl"
    assert "targeted_adopt" in matrix["opportunistic"]["override_kinds"]
    assert profile_by_trader["stable"] == "profile_old"
    assert profile_by_trader["opportunistic"] == "profile_new"
    assert matrix["stable"]["training_profile_id"] == "profile_old"
    assert matrix["opportunistic"]["training_profile_id"] == "profile_new"
    assert manifest_by_trader["stable"] == "runtime_data/old_prod_manifest.json"
    assert manifest_by_trader["opportunistic"] == "runtime_data/opportunistic_candidate_manifest.json"
    feature_versions = _as_dict(metadata.get("feature_set_version_by_trader"))
    assert metadata["feature_set_version"] == "mixed_by_trader"
    assert feature_versions["stable"] == "features_old"
    assert feature_versions["opportunistic"] == "features_new"
    assert matrix["stable"]["feature_set_version"] == "features_old"
    assert matrix["opportunistic"]["feature_set_version"] == "features_new"
    effective = _as_dict(metadata.get("effective_feature_cols_by_trader"))
    assert effective["stable"] == ["feat_stable_old"]
    assert effective["trend"] == ["feat_trend_old"]
    assert effective["opportunistic"] == ["feat_opp_new"]
    details = _as_dict(metadata.get("feature_scope_details_by_trader"))
    trend_details = _as_dict(details.get("trend"))
    assert trend_details.get("scope_id") == "trend_minus_legacy_noise_keep_core_v1"
    assert trend_details.get("feature_scope_signature") == "trend_noise_sig"


def test_targeted_adopt_preserves_other_trader_market_env_bindings(
    tmp_path: Path,
) -> None:
    from zservices.trading.stock_selector_config_registry import (
        StockSelectorConfigRegistry,
    )

    traders = ("stable", "trend", "opportunistic", "explorer")
    reg = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")
    old_models = []
    for trader_type in traders:
        model_path = f"/models/{trader_type}_old.pkl"
        _write_selector_model_bundle(
            tmp_path,
            model_path,
            ["market_env_prob_trend_up", f"feature_{trader_type}"],
        )
        old_models.append(
            {
                "success": True,
                "trader_type": trader_type,
                "model_path": model_path,
                "effective_feature_cols": [
                    "market_env_prob_trend_up",
                    f"feature_{trader_type}",
                ],
                "market_env_model_version_id": "market_env_old_v1",
            }
        )
    reg.adopt_lgbm_ranker_manifest(
        env_tag="global",
        manifest={
            "as_of_date": "2026-07-20",
            "job_id": "old_bound",
            "models": old_models,
        },
    )

    new_path = "/models/opportunistic_new.pkl"
    _write_selector_model_bundle(
        tmp_path,
        new_path,
        ["market_env_prob_trend_up", "feature_opportunistic_new"],
    )
    current = reg.adopt_lgbm_ranker_manifest(
        env_tag="global",
        manifest={
            "as_of_date": "2026-07-27",
            "job_id": "new_bound",
            "models": [
                {
                    "success": True,
                    "trader_type": "opportunistic",
                    "model_path": new_path,
                    "effective_feature_cols": [
                        "market_env_prob_trend_up",
                        "feature_opportunistic_new",
                    ],
                    "market_env_model_version_id": "market_env_new_v2",
                }
            ],
        },
        target_trader_types=["opportunistic"],
    )

    bindings = _as_dict(_as_dict(current.get("config")).get("lgbm_ranker_market_env_model_version_ids"))
    assert bindings == {
        "stable": "market_env_old_v1",
        "trend": "market_env_old_v1",
        "opportunistic": "market_env_new_v2",
        "explorer": "market_env_old_v1",
    }


def test_adopt_rejects_market_env_features_without_model_version_binding(
    tmp_path: Path,
) -> None:
    from zservices.trading.stock_selector_config_registry import (
        StockSelectorConfigRegistry,
    )

    model_path = "/models/stable_unbound.pkl"
    _write_selector_model_bundle(
        tmp_path,
        model_path,
        ["market_env_prob_trend_up"],
    )
    reg = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")

    with pytest.raises(
        ValueError,
        match="manifest_model_missing_market_env_binding:stable",
    ):
        reg.adopt_lgbm_ranker_manifest(
            env_tag="global",
            manifest={
                "as_of_date": "2026-07-27",
                "job_id": "unbound",
                "models": [
                    {
                        "success": True,
                        "trader_type": "stable",
                        "model_path": model_path,
                        "effective_feature_cols": [
                            "market_env_prob_trend_up",
                        ],
                    }
                ],
            },
            target_trader_types=["stable"],
        )


def test_targeted_adopt_keeps_previous_valid_style_fit_shadow_metadata_when_new_manifest_only_has_placeholder(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    _write_selector_model_bundle(tmp_path, "/models/stable_old.pkl", ["feat_stable_old"])
    _write_selector_model_bundle(tmp_path, "/models/trend_old.pkl", ["feat_trend_old"])
    _write_selector_model_bundle(tmp_path, "/models/opportunistic_old.pkl", ["feat_opp_old"])
    _write_selector_model_bundle(tmp_path, "/models/explorer_old.pkl", ["feat_explorer_old"])
    _write_selector_model_bundle(tmp_path, "/models/opportunistic_new.pkl", ["feat_opp_new"])
    reg = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    reg.ensure_bootstrap_defaults(env_tag="global")
    reg.adopt_lgbm_ranker_manifest(
        env_tag="global",
        manifest={
            "as_of_date": "2026-04-13",
            "job_id": "old_prod",
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": "supervised_shadow::selector_old",
            "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
            "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/prev_shadow.json",
            "style_fit_shadow_trained_at": "2026-04-13T21:00:00+08:00",
            "style_fit_shadow_status": "supervised_shadow_trained",
            "models": [
                {"success": True, "trader_type": "stable", "model_path": "/models/stable_old.pkl"},
                {"success": True, "trader_type": "trend", "model_path": "/models/trend_old.pkl"},
                {"success": True, "trader_type": "opportunistic", "model_path": "/models/opportunistic_old.pkl"},
                {"success": True, "trader_type": "explorer", "model_path": "/models/explorer_old.pkl"},
            ],
        },
        manifest_path="runtime_data/old_prod_manifest.json",
        note="old_prod",
    )

    current = reg.adopt_lgbm_ranker_manifest(
        env_tag="global",
        manifest={
            "as_of_date": "2026-04-23",
            "job_id": "opportunistic_candidate",
            "models": [
                {"success": True, "trader_type": "stable", "model_path": "/models/stable_candidate_should_not_apply.pkl"},
                {"success": True, "trader_type": "trend", "model_path": "/models/trend_candidate_should_not_apply.pkl"},
                {"success": True, "trader_type": "opportunistic", "model_path": "/models/opportunistic_new.pkl"},
                {"success": True, "trader_type": "explorer", "model_path": "/models/explorer_candidate_should_not_apply.pkl"},
            ],
        },
        manifest_path="runtime_data/opportunistic_candidate_manifest.json",
        note="targeted_opportunistic",
        target_trader_types=["opportunistic"],
    )

    metadata = _as_dict(current.get("metadata"))
    assert metadata.get("style_fit_shadow_version_id") == "supervised_shadow::selector_old"
    assert metadata.get("style_fit_shadow_artifact_path") == "runtime_data/style_fit_shadow_supervised/prev_shadow.json"
    assert metadata.get("style_fit_shadow_status") == "stale_previous_version_kept"


def test_ensure_bootstrap_defaults_backfills_missing_style_fit_shadow_metadata_from_manifest(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    reg = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    manifest_path = tmp_path / "selector_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "timestamp": "2026-04-18T10:30:00+08:00",
                "style_fit_source_mode": "supervised",
                "style_fit_shadow_version_id": "supervised_shadow::selector_v20260418",
                "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/2026-04-18_selector_shadow.json",
                "style_fit_shadow_trained_at": "2026-04-18T10:31:00+08:00",
                "style_fit_shadow_status": "supervised_shadow_trained",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    reg.set_current(
        env_tag="global",
        version_id="selector_v20260418",
        config={"lgbm_ranker_enabled": True},
        metadata={
            "selector_engine": "lgbm_ranker",
            "manifest_path": manifest_path.as_posix(),
        },
    )

    reg.ensure_bootstrap_defaults(env_tag="global")

    current = reg.get_current("global") or {}
    meta = _as_dict(current.get("metadata"))
    assert meta.get("style_fit_source_mode") == "supervised"
    assert meta.get("style_fit_shadow_version_id") == "supervised_shadow::selector_v20260418"
    assert meta.get("style_fit_shadow_label_version") == "style_fit_shadow_label_trader_aligned_v1"
    assert meta.get("style_fit_shadow_artifact_path") == "runtime_data/style_fit_shadow_supervised/2026-04-18_selector_shadow.json"
    assert meta.get("style_fit_shadow_trained_at") == "2026-04-18T10:31:00+08:00"
    assert meta.get("style_fit_shadow_status") == "supervised_shadow_trained"
    assert meta.get("style_fit_shadow_refreshed_at") == "2026-04-18T10:31:00+08:00"


def test_ensure_bootstrap_defaults_upgrades_legacy_shadow_metadata_to_matching_supervised_shadow_manifest(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    reg = StockSelectorConfigRegistry(base_dir=str(runtime_dir))
    selector_manifest = runtime_dir / "stock_selection_lgbm_ranker" / "selector_manifest.json"
    selector_manifest.parent.mkdir(parents=True, exist_ok=True)
    selector_manifest.write_text(
        json.dumps(
            {
                "timestamp": "2026-04-18T09:00:00+08:00",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    supervised_manifest = runtime_dir / "style_fit_shadow_supervised" / "2026-04-18_style_fit_shadow_manifest__job123.json"
    supervised_manifest.parent.mkdir(parents=True, exist_ok=True)
    supervised_manifest.write_text(
        json.dumps(
            {
                "timestamp": "2026-04-18T10:31:00+08:00",
                "selector_version_id": "selector_v20260418",
                "design_version": "style_fit_shadow_supervised_v3",
                "style_fit_shadow_design_version": "style_fit_shadow_supervised_v3",
                "style_fit_shadow_version_id": ("supervised_shadow::style_fit_shadow_supervised_v3::selector_v20260418::job123"),
                "label_version": "style_fit_shadow_label_trader_aligned_v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    reg.set_current(
        env_tag="global",
        version_id="selector_v20260418",
        config={"lgbm_ranker_enabled": True},
        metadata={
            "selector_engine": "lgbm_ranker",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/selector_manifest.json",
            "style_fit_source_mode": "legacy",
            "style_fit_shadow_version_id": "legacy_shadow::selector_v20260418",
            "style_fit_shadow_label_version": "legacy_shadow_label_v0",
            "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
            "style_fit_shadow_trained_at": "2026-04-18T09:00:00+08:00",
            "style_fit_shadow_status": "legacy_shadow_bound",
            "style_fit_shadow_refreshed_at": "2026-04-18T09:00:00+08:00",
        },
    )

    reg.ensure_bootstrap_defaults(env_tag="global")

    current = reg.get_current("global") or {}
    meta = _as_dict(current.get("metadata"))
    assert meta.get("style_fit_source_mode") == "supervised"
    assert meta.get("style_fit_shadow_version_id") == ("supervised_shadow::style_fit_shadow_supervised_v3::selector_v20260418::job123")
    assert meta.get("style_fit_shadow_design_version") == "style_fit_shadow_supervised_v3"
    assert meta.get("style_fit_shadow_label_version") == "style_fit_shadow_label_trader_aligned_v1"
    assert meta.get("style_fit_shadow_artifact_path") == "runtime_data/style_fit_shadow_supervised/2026-04-18_style_fit_shadow_manifest__job123.json"
    assert meta.get("style_fit_shadow_trained_at") == "2026-04-18T10:31:00+08:00"
    assert meta.get("style_fit_shadow_status") == "supervised_shadow_trained"
    assert meta.get("style_fit_shadow_refreshed_at") == "2026-04-18T10:31:00+08:00"

    manifest_payload = _as_dict(json.loads(selector_manifest.read_text(encoding="utf-8")))
    assert manifest_payload.get("style_fit_source_mode") == "supervised"
    assert manifest_payload.get("style_fit_shadow_artifact_path") == "runtime_data/style_fit_shadow_supervised/2026-04-18_style_fit_shadow_manifest__job123.json"


def test_discovery_ignores_misaligned_v1_style_fit_shadow_manifest(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import _discover_matching_supervised_shadow_metadata

    runtime_dir = tmp_path / "runtime_data"
    supervised_manifest = runtime_dir / "style_fit_shadow_supervised" / "2026-04-18_style_fit_shadow_manifest__v1.json"
    supervised_manifest.parent.mkdir(parents=True, exist_ok=True)
    supervised_manifest.write_text(
        json.dumps(
            {
                "timestamp": "2026-04-18T10:31:00+08:00",
                "selector_version_id": "selector_v20260418",
                "design_version": "style_fit_shadow_supervised_v1",
                "label_version": "style_fit_shadow_label_trader_aligned_v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    assert (
        _discover_matching_supervised_shadow_metadata(
            base_dir=runtime_dir,
            selector_version_id="selector_v20260418",
        )
        is None
    )

    supervised_manifest.write_text(
        json.dumps(
            {
                "timestamp": "2026-04-18T10:31:00+08:00",
                "selector_version_id": "selector_v20260418",
                "design_version": "style_fit_shadow_supervised_v3",
                "style_fit_shadow_design_version": "style_fit_shadow_supervised_v3",
                "label_version": "style_fit_shadow_label_trader_aligned_v1",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    assert (
        _discover_matching_supervised_shadow_metadata(
            base_dir=runtime_dir,
            selector_version_id="selector_v20260418",
        )
        is None
    )


def test_ensure_bootstrap_defaults_recovers_previous_valid_style_fit_shadow_metadata_from_history(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "stock_selector_registry__global.json"
    registry_path.write_text(
        json.dumps(
            {
                "current": {
                    "version_id": "selector_new",
                    "config": {"lgbm_ranker_enabled": True},
                    "updated_at": "2026-04-24T09:10:52+08:00",
                    "metadata": {
                        "selector_engine": "lgbm_ranker",
                        "manifest_path": "runtime_data/stock_selection_lgbm_ranker/selector_new_manifest.json",
                        "style_fit_source_mode": "supervised",
                        "style_fit_shadow_version_id": "supervised_shadow::selector_new",
                        "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                        "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
                        "style_fit_shadow_trained_at": "2026-04-24T09:03:14+08:00",
                        "style_fit_shadow_status": "supervised_shadow_pending_refresh",
                        "style_fit_shadow_refreshed_at": "2026-04-24T09:03:14+08:00",
                    },
                },
                "history": [
                    {
                        "version_id": "selector_prev",
                        "config": {"lgbm_ranker_enabled": True},
                        "updated_at": "2026-04-23T15:58:06+08:00",
                        "metadata": {
                            "selector_engine": "lgbm_ranker",
                            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/selector_prev_manifest.json",
                            "style_fit_source_mode": "supervised",
                            "style_fit_shadow_version_id": "supervised_shadow::selector_prev",
                            "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
                            "style_fit_shadow_artifact_path": "runtime_data/style_fit_shadow_supervised/prev_shadow.json",
                            "style_fit_shadow_trained_at": "2026-04-23T15:40:00+08:00",
                            "style_fit_shadow_status": "supervised_shadow_trained",
                            "style_fit_shadow_refreshed_at": "2026-04-23T15:40:00+08:00",
                        },
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    reg = StockSelectorConfigRegistry(base_dir=str(runtime_dir))
    reg.ensure_bootstrap_defaults(env_tag="global")

    current = reg.get_current("global") or {}
    meta = _as_dict(current.get("metadata"))
    assert meta.get("style_fit_shadow_version_id") == "supervised_shadow::selector_prev"
    assert meta.get("style_fit_shadow_artifact_path") == "runtime_data/style_fit_shadow_supervised/prev_shadow.json"
    assert meta.get("style_fit_shadow_status") == "stale_previous_version_kept"


def test_resolve_model_manifest_lineage_uses_trader_model_path_and_cross_checks_cutoff(
    tmp_path: Path,
) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir()
    model_path = "/app/models/stock_selection_lgbm_ranker/trend_target.pkl"
    manifest_path = runtime_dir / "trend_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-07-10",
                "models": [
                    {
                        "trader_type": "trend",
                        "model_path": model_path,
                    }
                ],
                "dataset_stats_by_trader": {
                    "trend": {
                        "config": {
                            "end_yyyymmdd": "20260710",
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    registry_path = runtime_dir / "stock_selector_registry__global.json"
    target_entry = {
        "version_id": "selector-target",
        "config": {
            "lgbm_ranker_model_paths": {
                "trend": model_path,
            }
        },
        "metadata": {
            "manifest_path_by_trader": {
                "trend": manifest_path.as_posix(),
            },
            "manifest_as_of_date_by_trader": {
                "trend": "2026-07-10",
            },
        },
    }
    registry_path.write_text(
        json.dumps(
            {
                "current": {
                    "version_id": "selector-current-other",
                    "config": {
                        "lgbm_ranker_model_paths": {
                            "trend": "/app/models/stock_selection_lgbm_ranker/trend_other.pkl",
                        }
                    },
                },
                "history": [target_entry],
            }
        ),
        encoding="utf-8",
    )

    registry = StockSelectorConfigRegistry(base_dir=str(runtime_dir))
    ready = registry.resolve_model_manifest_lineage(
        env_tag="global",
        trader_type="trend",
        model_path=model_path,
    )

    assert ready["status"] == "ready"
    assert ready["selector_version_id"] == "selector-target"
    assert ready["data_knowable_cutoff_date"] == "2026-07-10"

    target_metadata = _as_dict(target_entry["metadata"])
    target_dates = _as_dict(target_metadata["manifest_as_of_date_by_trader"])
    target_dates["trend"] = "2026-07-09"
    registry_path.write_text(
        json.dumps({"current": target_entry, "history": []}),
        encoding="utf-8",
    )
    blocked = registry.resolve_model_manifest_lineage(
        env_tag="global",
        trader_type="trend",
        model_path=model_path,
    )
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "selector_model_data_cutoff_mismatch"


def test_resolve_model_manifest_lineage_fails_closed_when_explicit_manifest_is_missing(
    tmp_path: Path,
) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    manifest_dir = runtime_dir / "stock_selection_lgbm_ranker"
    manifest_dir.mkdir(parents=True)
    model_path = "/app/models/stock_selection_lgbm_ranker/opportunistic_legacy.pkl"
    (manifest_dir / "2026-07-03_lgbm_ranker_manifest__legacy.json").write_text(
        json.dumps(
            {
                "version_id": "model-manifest-v1",
                "as_of_date": "2026-07-03",
                "models": [
                    {
                        "trader_type": "opportunistic",
                        "model_path": model_path,
                        "label_version": "label-v1",
                    }
                ],
                "dataset_stats_by_trader": {"opportunistic": {"config": {"end_yyyymmdd": "20260703"}}},
            }
        ),
        encoding="utf-8",
    )
    (runtime_dir / "stock_selector_registry__global.json").write_text(
        json.dumps(
            {
                "current": {
                    "version_id": "selector-pit-v1",
                    "config": {"lgbm_ranker_model_paths": {"opportunistic": model_path}},
                    "metadata": {"manifest_path_by_trader": {"opportunistic": "runtime_data/missing_manifest.json"}},
                },
                "history": [
                    {
                        "version_id": "selector-pit-v1",
                        "config": {"lgbm_ranker_model_paths": {"opportunistic": model_path}},
                        "metadata": {},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    blocked = StockSelectorConfigRegistry(base_dir=str(runtime_dir)).resolve_model_manifest_lineage(
        env_tag="global",
        trader_type="opportunistic",
        model_path=model_path,
        selector_version_id="selector-pit-v1",
    )

    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "selector_model_manifest_missing"

    (manifest_dir / "2026-07-04_lgbm_ranker_manifest__ambiguous.json").write_text(
        json.dumps(
            {
                "version_id": "model-manifest-v2",
                "as_of_date": "2026-07-04",
                "models": [{"trader_type": "opportunistic", "model_path": model_path, "label_version": "label-v1"}],
                "dataset_stats_by_trader": {"opportunistic": {"config": {"end_yyyymmdd": "20260704"}}},
            }
        ),
        encoding="utf-8",
    )
    blocked = StockSelectorConfigRegistry(base_dir=str(runtime_dir)).resolve_model_manifest_lineage(
        env_tag="global", trader_type="opportunistic", model_path=model_path, selector_version_id="selector-pit-v1"
    )
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "selector_model_manifest_missing"


def test_selector_registry_write_fails_closed_when_registry_lock_is_held(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.stock_selector_config_registry as registry_module
    from zinfra.utils.process_lock import ProcessLockBusy, try_acquire_process_lock
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    registry = StockSelectorConfigRegistry(base_dir=str(runtime_dir))
    lock_path = registry_module._selector_registry_lock_path(
        base_dir=runtime_dir,
        env_tag="global",
    )
    held_lock = try_acquire_process_lock(path=str(lock_path))
    assert held_lock is not None
    monkeypatch.setattr(registry_module, "_SELECTOR_REGISTRY_LOCK_TIMEOUT_SECONDS", 0.0)

    try:
        with pytest.raises(ProcessLockBusy, match="stock_selector_registry_lock_busy"):
            registry.set_current(
                env_tag="global",
                version_id="selector-lock-test",
                config={"lgbm_ranker_enabled": True},
            )
    finally:
        held_lock.release()

    assert not (runtime_dir / "stock_selector_registry__global.json").exists()


def test_selector_registry_bootstrap_lock_contention_preserves_readable_current(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.stock_selector_config_registry as registry_module
    from zinfra.utils.process_lock import try_acquire_process_lock
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    registry = StockSelectorConfigRegistry(base_dir=str(runtime_dir))
    current = registry.set_current(
        env_tag="global",
        version_id="selector-current",
        config={"lgbm_ranker_enabled": True},
    )
    lock_path = registry_module._selector_registry_lock_path(
        base_dir=runtime_dir,
        env_tag="global",
    )
    held_lock = try_acquire_process_lock(path=str(lock_path))
    assert held_lock is not None
    monkeypatch.setattr(registry_module, "_SELECTOR_REGISTRY_LOCK_TIMEOUT_SECONDS", 0.0)

    try:
        registry.ensure_bootstrap_defaults(env_tag="global")
    finally:
        held_lock.release()

    assert registry.get_current("global") == current


def test_selector_registry_resolves_strict_current_activation_boundary(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir()
    (runtime_dir / "stock_selector_registry__global.json").write_text(
        json.dumps(
            {
                "current": {
                    "version_id": "selector-current",
                    "updated_at": "2026-08-09T17:00:31.107336",
                    "activation_date": "2026-08-09",
                    "config": {
                        "lgbm_ranker_model_paths": {
                            "stable": "/app/models/stable.pkl",
                        }
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    activation = StockSelectorConfigRegistry(base_dir=str(runtime_dir)).resolve_current_activation(
        env_tag="global"
    )

    assert activation["status"] == "ok"
    assert activation["version_id"] == "selector-current"
    assert activation["plan_dates_must_be_strictly_after"] == "2026-08-09"
    assert activation["model_path_by_trader"] == {"stable": "/app/models/stable.pkl"}


def test_selector_registry_plain_set_current_does_not_invent_activation_date(
    tmp_path: Path,
) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    current = StockSelectorConfigRegistry(base_dir=str(tmp_path)).set_current(
        env_tag="global",
        version_id="selector-bootstrap",
        config={"lgbm_ranker_enabled": True},
    )

    assert "activation_date" not in current


def test_selector_registry_adopt_records_explicit_activation_date(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    current = StockSelectorConfigRegistry(base_dir=str(tmp_path)).adopt_lgbm_ranker_manifest(
        env_tag="global",
        manifest={
            "as_of_date": "2026-08-07",
            "job_id": "activation-date-test",
            "models": [
                {
                    "trader_type": "stable",
                    "success": True,
                    "model_path": "/app/models/stable.pkl",
                }
            ],
        },
        activation_date="2026-08-09",
    )

    assert current["activation_date"] == "2026-08-09"


def test_selector_registry_adopt_rejects_invalid_activation_date(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    with pytest.raises(ValueError, match="invalid_selector_activation_date"):
        StockSelectorConfigRegistry(base_dir=str(tmp_path)).adopt_lgbm_ranker_manifest(
            env_tag="global",
            manifest={
                "as_of_date": "2026-08-07",
                "job_id": "activation-date-invalid",
                "models": [
                    {
                        "trader_type": "stable",
                        "success": True,
                        "model_path": "/app/models/stable.pkl",
                    }
                ],
            },
            activation_date="2026-08-99",
        )


@pytest.mark.parametrize(
    "research_marker",
    [
        {"research_only": True},
        {"release_lane": "research_only"},
        {"training_release_lane": "research_only"},
        {"registry_write_enabled": False},
        {"target_encoding": "per_group_equal_frequency_0_4_v1"},
        {
            "training_parameter_snapshot": {
                "target_encoding": "per_group_equal_frequency_0_4_v1"
            }
        },
        {
            "training_parameter_snapshot": {
                "allow_experimental_research_label_families": True
            }
        },
    ],
)
def test_selector_registry_rejects_research_only_manifest_without_mutating_registry(
    tmp_path: Path,
    research_marker: dict[str, object],
) -> None:
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    registry = StockSelectorConfigRegistry(base_dir=str(tmp_path))
    registry.ensure_bootstrap_defaults(env_tag="global")
    registry_path = tmp_path / "stock_selector_registry__global.json"
    before = registry_path.read_bytes()
    manifest: dict[str, object] = {
        "as_of_date": "2026-08-07",
        "job_id": "research-only-candidate",
        "models": [
            {
                "trader_type": "stable",
                "success": True,
                "model_path": "/app/models/research-only.pkl",
            }
        ],
        **research_marker,
    }

    with pytest.raises(ValueError, match="research_only_manifest_not_adoptable"):
        registry.adopt_lgbm_ranker_manifest(
            env_tag="global",
            manifest=manifest,
            manifest_path="runtime_data/stock_selection_lgbm_ranker/research.json",
        )

    assert registry_path.read_bytes() == before
