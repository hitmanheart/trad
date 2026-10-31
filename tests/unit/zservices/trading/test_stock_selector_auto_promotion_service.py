"""
文件路径：tests/unit/zservices/trading/test_stock_selector_auto_promotion_service.py
文件名：test_stock_selector_auto_promotion_service.py
文件职责：验证 LGBM 周训自动晋级服务会绑定 registry、输出通知快照，并做最小旧模型清理。
"""

from __future__ import annotations

from pathlib import Path

import pytest


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(item) for item in value]


def _require_text(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _formal_recipe() -> dict[str, object]:
    return {
        "risk_adjusted_label": True,
        "risk_adjusted_epsilon": 0.005,
        "industry_neutral_label": True,
        "train_window_months": 6,
        "val_window_months": 1,
        "test_window_months": 1,
        "feature_warmup_trading_days": 80,
        "sample_time_decay_enabled": False,
        "sample_time_decay_half_life_days": 42,
        "sample_time_decay_weight_min": 0.35,
        "sample_time_decay_weight_max": 1.0,
        "market_state_weight_enabled": False,
        "market_state_weight_profile": "",
        "training_profile_id": "stock_selection_lgbm_profile_6m_td42_msw_soft_v2",
        "excluded_feature_groups": [],
        "excluded_features": [],
        "feature_scope_spec_by_trader": {},
        "label_spec_overrides_by_trader": {},
        "new_feature_coverage_gate_mode": "strict",
        "allow_experimental_research_label_families": False,
        "feature_set_version_override": None,
        "feature_cols_override": None,
        "lgbm_ranker_overrides": {},
        "lgbm_ranker_overrides_by_trader": {},
    }


def _bind_recipe_identity(manifest: dict[str, object]) -> dict[str, object]:
    from zservices.training.lgbm_training_runtime_ranker_config import build_lgbm_recipe_identity

    recipe = _formal_recipe()
    manifest["training_parameter_snapshot"] = dict(recipe)
    manifest["recipe_identity"] = build_lgbm_recipe_identity(manifest)
    models = manifest.get("models")
    if isinstance(models, list):
        for model in models:
            if isinstance(model, dict) and bool(model.get("success")):
                model.setdefault(
                    "market_env_model_version_id", "market_env_frozen_v1"
                )
    return manifest


def _valid_weekly_prequential_evidence(
    *,
    status: str = "passed",
    comparison_mode: str = "weekly_refresh_vs_prior_week_hold_v1",
) -> dict[str, object]:
    lookahead_by_trader = {
        "stable": 13,
        "trend": 11,
        "opportunistic": 6,
        "explorer": 61,
    }
    market_env_identity: dict[str, object] = {
        "identity_schema": "selector_prequential_market_env_input_v2_source_scope",
        "model_source_scope": "formal_registry",
        "market_env_model_version_id": "market_env_frozen_v1",
        "model_fit_end_date": "2025-12-01",
        "pit_training_cutoff_date": "2025-12-31",
        "index_symbol": "000001.SH",
        "required_range_start_date": "2025-01-01",
        "required_range_end_date": "2026-04-01",
        "facts_range_start_date": "2024-12-01",
        "facts_range_end_date": "2026-04-02",
        "facts_lookback_days": 120,
        "required_trading_date_count": 100,
        "covered_required_trading_date_count": 100,
        "content_sha256": "a" * 64,
    }
    fold_identity_rows = [
        {
            "fold_number": fold_number,
            "embargo_trading_days": max(lookahead_by_trader.values()),
            "comparable": True,
            "candidate_exact_split_date_ranges": {
                "train": {"start": "2025-01-01", "end": "2025-12-31"},
                "val": {"start": "2026-01-05", "end": "2026-01-09"},
                "test": {"start": "2026-01-19", "end": "2026-01-23"},
            },
            "incumbent_exact_split_date_ranges": {
                "train": {"start": "2025-01-01", "end": "2025-12-31"},
                "val": {"start": "2026-01-05", "end": "2026-01-09"},
                "test": {"start": "2026-01-19", "end": "2026-01-23"},
            },
            "market_env_input_identity": {
                **market_env_identity,
                "candidate_train_cutoff_date": "2025-12-31",
                "incumbent_train_cutoff_date": "2025-12-31",
            },
        }
        for fold_number in range(1, 5)
    ]
    return {
        "schema_version": "stock_selector_prequential_oos_v7_pit_market_env_source_scope",
        "scope": "selector_raw_posterior_only",
        "comparison_mode": comparison_mode,
        "sample_weight_anchor_policy": "train_split_latest_group_v1",
        "maturity_partitioning": "per_trader_v1",
        "market_env_model_version_id": "market_env_frozen_v1",
        "market_env_input_identity": market_env_identity,
        "status": status,
        "fold_count": 4,
        "promotion_topk": 20,
        "promotion_horizon_days_by_trader": {
            "stable": 12,
            "trend": 10,
            "opportunistic": 5,
            "explorer": 20,
        },
        "label_lookahead_trading_days_by_trader": lookahead_by_trader,
        "promotion_eligible_traders": list(lookahead_by_trader),
        "evidence_by_lookahead": {
            str(lookahead): {
                "trader_types": [trader],
                "label_lookahead_trading_days": lookahead,
                "evidence": {
                    "schema_version": "stock_selector_prequential_oos_v7_pit_market_env_source_scope",
                    "scope": "selector_raw_posterior_only",
                    "comparison_mode": comparison_mode,
                    "status": status,
                    "promotion_topk": 20,
                    "label_lookahead_trading_days": lookahead,
                    "sample_weight_anchor_policy": "train_split_latest_group_v1",
                    "market_env_model_version_id": "market_env_frozen_v1",
                    "market_env_input_identity": market_env_identity,
                    "candidate_recipe": _formal_recipe(),
                    "incumbent_recipe": _formal_recipe(),
                    "fold_count": 4,
                    "folds": [
                        {**row, "embargo_trading_days": lookahead}
                        for row in fold_identity_rows
                    ],
                    "summary_by_trader": {
                        trader: {
                            "status": "ready",
                            "fold_count": 4,
                            "latest_fold": {"fold_number": 4},
                            "fold_deltas": [{"fold_number": fold_number} for fold_number in range(1, 5)],
                        }
                    },
                    "promotion_eligible_traders": [trader],
                },
            }
            for trader, lookahead in lookahead_by_trader.items()
        },
        "candidate_recipe": _formal_recipe(),
        "incumbent_recipe": _formal_recipe(),
        "evidence_id": "preq_demo",
    }


@pytest.fixture
def allow_price_contract_transition(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.stock_selector_auto_promotion_service as auto_promotion_service

    monkeypatch.setattr(
        auto_promotion_service,
        "validate_price_contract_transition",
        lambda *args, **kwargs: {"ready": True, "reason": "test_price_contract_ready"},
    )
    monkeypatch.setattr(
        auto_promotion_service,
        "_manifest_price_contract_gate",
        lambda *args, **kwargs: {"ready": True, "reason": "test_manifest_price_contract_ready"},
    )


def test_auto_promote_manifest_updates_registry_and_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_price_contract_transition: None,
) -> None:
    monkeypatch.chdir(tmp_path)

    import zservices.trading.stock_selector_auto_promotion_service as auto_promotion_service
    from zservices.trading.stock_selector_auto_promotion_service import (
        OUT_HISTORY_DIR,
        OUT_LAST,
        auto_promote_stock_selector_manifest,
    )
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_subdir = model_dir / "stock_selection_lgbm_ranker"
    model_subdir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "stock_selection_history").mkdir(parents=True, exist_ok=True)
    for as_of in ("2026-03-10", "2026-03-17", "2026-03-24", "2026-03-25", "2026-03-26", "2026-03-27"):
        (runtime_dir / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    old_paths = {
        "stable": "/app/models/stock_selection_lgbm_ranker/stable__old.pkl",
        "trend": "/app/models/stock_selection_lgbm_ranker/trend__old.pkl",
        "opportunistic": "/app/models/stock_selection_lgbm_ranker/opportunistic__old.pkl",
        "explorer": "/app/models/stock_selection_lgbm_ranker/explorer__old.pkl",
    }
    for name in list(old_paths.values()) + ["/app/models/stock_selection_lgbm_ranker/stale_unused.pkl"]:
        (model_subdir / Path(name).name).write_text("demo", encoding="utf-8")

    reg = StockSelectorConfigRegistry(base_dir=str(runtime_dir))
    monkeypatch.setattr(auto_promotion_service, "get_stock_selector_config_registry", lambda **kwargs: reg)
    monkeypatch.setattr(
        auto_promotion_service,
        "_utc_now_iso",
        lambda: "2026-03-27T16:05:00+00:00",
    )
    reg.set_current(
        env_tag="global",
        version_id="lgbm_ranker__old",
        config={"lgbm_ranker_enabled": True, "lgbm_ranker_model_paths": old_paths},
        metadata={
            "design_version": "stock_selection_lgbm_fix_lgbm_2_v1",
            "feature_set_version": "stock_selection_features_v5",
            "label_family_version": "label_v6",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        },
    )

    manifest = _bind_recipe_identity(
        {
            "as_of_date": "2026-03-27",
            "job_id": "job_new",
            "design_version": "stock_selection_lgbm_fix_lgbm_2_v1",
            "feature_set_version": "stock_selection_features_v5",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
            "universe_policy": {"policy_id": "all_tradable_v1", "thresholds": {}},
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": "supervised_shadow::lgbm_ranker__2026-03-27__job_new",
            "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
            "style_fit_shadow_artifact_path": "runtime_data/tmp/style_fit_shadow_report_last.json",
            "style_fit_shadow_trained_at": "2026-03-27T10:00:00+08:00",
            "style_fit_shadow_status": "supervised_shadow_trained",
            "models": [
                {"trader_type": "stable", "success": True, "model_path": "/app/models/stock_selection_lgbm_ranker/stable__new.pkl"},
                {"trader_type": "trend", "success": True, "model_path": "/app/models/stock_selection_lgbm_ranker/trend__new.pkl"},
                {"trader_type": "opportunistic", "success": True, "model_path": "/app/models/stock_selection_lgbm_ranker/opportunistic__new.pkl"},
                {"trader_type": "explorer", "success": True, "model_path": "/app/models/stock_selection_lgbm_ranker/explorer__new.pkl"},
            ],
        }
    )
    for item in _require_object_rows(manifest["models"]):
        (model_subdir / Path(_require_text(item["model_path"])).name).write_text("new", encoding="utf-8")

    report = auto_promote_stock_selector_manifest(
        manifest=manifest,
        manifest_path="runtime_data/stock_selection_lgbm_ranker/2026-03-27_demo.json",
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        env_tag="global",
        recent_weeks=8,
        prequential_oos_evidence=_valid_weekly_prequential_evidence(),
    )

    assert report["status"] == "success"
    decision = _require_object(report["decision"])
    assert decision["auto_adopted"] is True
    assert decision["promotion_compare_policy"] == "prequential_4fold_mean_and_latest_raw_top20_v2"
    assert decision["recent_window_diagnostic_weeks"] == 8
    assert "compare_window_policy" not in decision
    assert "long_window_compare_policy" not in decision
    assert str(decision["event_id"]).startswith("selector_weekly_auto_adopt__2026-03-27__job_new")
    version_change = _require_object(report["version_change"])
    assert "label_family_version" in _require_texts(version_change["changed_fields"])
    assert OUT_LAST.exists()

    current = _require_object(reg.get_current("global"))
    assert current.get("version_id") == "lgbm_ranker__2026-03-27__job_new"
    assert current.get("activation_date") == "2026-03-28"
    metadata = _require_object(current.get("metadata"))
    feature_scope_by_trader = _require_object(metadata.get("feature_scope_by_trader"))
    assert feature_scope_by_trader.get("stable") == "shared_scope_all_traders"
    assert metadata.get("style_fit_source_mode") == "supervised"
    assert metadata.get("style_fit_shadow_version_id") == "supervised_shadow::lgbm_ranker__2026-03-27__job_new"
    assert _require_object(metadata["universe_policy"])["policy_id"] == "all_tradable_v1"
    lineage = _require_object(report["training_lineage"])
    assert lineage["training_job_id"] == "job_new"
    assert lineage["version_id"] == "lgbm_ranker__2026-03-27__job_new"
    retention = _require_object(report["artifact_retention"])
    assert retention["weekly_auto_delete_allowed"] is False
    assert (model_subdir / "stale_unused.pkl").exists() is True
    assert (model_subdir / "stable__old.pkl").exists() is True
    assert (model_subdir / "stable__new.pkl").exists() is True
    history_reports = list((tmp_path / OUT_HISTORY_DIR).glob("*_stock_selector_auto_promotion.json"))
    assert len(history_reports) == 1
    assert "job_new" in history_reports[0].name


def test_auto_promotion_blocks_without_prequential_oos_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    import zservices.trading.stock_selector_auto_promotion_service as auto_promotion_service
    from zservices.trading.stock_selector_auto_promotion_service import auto_promote_stock_selector_manifest
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reg = StockSelectorConfigRegistry(base_dir=str(runtime_dir))
    monkeypatch.setattr(auto_promotion_service, "get_stock_selector_config_registry", lambda **kwargs: reg)
    reg.set_current(env_tag="global", version_id="lgbm_ranker__old", config={}, metadata={})
    models = [{"trader_type": trader, "success": True, "model_path": f"/app/models/{trader}.pkl"} for trader in ("stable", "trend", "opportunistic", "explorer")]

    report = auto_promote_stock_selector_manifest(
        manifest={"as_of_date": "2026-07-16", "job_id": "missing_evidence", "models": models},
        manifest_path="runtime_data/stock_selection_lgbm_ranker/missing_evidence.json",
        runtime_dir=runtime_dir,
        model_dir=model_dir,
    )

    assert report["status"] == "blocked"
    assert _require_object(report["decision"])["reason"] == "prequential_oos_evidence_not_ready"
    assert _require_object(report["prequential_oos_gate"])["status"] == "missing"
    assert _require_object(reg.get_current("global"))["version_id"] == "lgbm_ranker__old"


def test_fixed_recipe_refresh_can_never_authorize_promotion() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    gate = _prequential_oos_gate(
        {
            "status": "fixed_recipe_retrain_ready",
            "fixed_recipe_identity_confirmed": True,
            "promotion_eligible_traders": ["stable"],
        },
        target_trader_types={"stable"},
    )

    assert gate["ready"] is False


def test_recipe_identity_gate_rejects_oos_candidate_and_manifest_mismatch() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _recipe_identity_gate
    from zservices.training.lgbm_training_runtime_ranker_config import build_lgbm_recipe_identity

    manifest_recipe = _formal_recipe()
    candidate_recipe = {**manifest_recipe, "sample_time_decay_half_life_days": 21}
    gate = _recipe_identity_gate(
        manifest={"recipe_identity": build_lgbm_recipe_identity(manifest_recipe)},
        prequential_oos_evidence={"candidate_recipe": candidate_recipe},
    )

    assert gate["ready"] is False
    assert gate["reason"] == "manifest_recipe_identity_mismatch"


def test_recipe_delta_prequential_evidence_can_authorize_targeted_promotion() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence(comparison_mode="recipe_delta_paired_v1")
    evidence["promotion_eligible_traders"] = ["opportunistic"]
    evidence["promotion_horizon_days_by_trader"] = {"opportunistic": 5}
    evidence["label_lookahead_trading_days_by_trader"] = {"opportunistic": 6}
    by_lookahead = evidence["evidence_by_lookahead"]
    assert isinstance(by_lookahead, dict)
    evidence["evidence_by_lookahead"] = {"6": by_lookahead["6"]}

    gate = _prequential_oos_gate(
        evidence,
        target_trader_types={"opportunistic"},
    )

    assert gate["ready"] is True
    assert gate["comparison_mode"] == "recipe_delta_paired_v1"


def test_research_target_encoding_is_not_promotable() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence(comparison_mode="recipe_delta_paired_v1")
    candidate_recipe = evidence["candidate_recipe"]
    assert isinstance(candidate_recipe, dict)
    candidate_recipe["target_encoding"] = "per_group_equal_frequency_0_4_v1"
    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is False
    assert gate["reason"] == "research_only_target_encoding_not_promotable"


def test_auto_promotion_rejects_old_oos_receipt_schema() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    gate = _prequential_oos_gate(
        {
            "schema_version": "stock_selector_prequential_oos_v2",
            "scope": "selector_raw_posterior_only",
            "status": "passed",
            "fold_count": 4,
            "promotion_eligible_traders": ["stable"],
        },
        target_trader_types={"stable"},
    )

    assert gate["ready"] is False
    assert gate["reason"] == "schema_version_invalid"


def test_auto_promotion_rejects_v3_receipt_without_top20_contract() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    evidence.pop("promotion_topk")

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is False
    assert gate["reason"] == "promotion_topk_invalid"


@pytest.mark.parametrize(
    "promotion_horizons",
    [
        None,
        {"stable": 12, "trend": 10, "opportunistic": 5},
        {"stable": 12, "trend": 10, "opportunistic": 5, "explorer": 5},
        {"stable": 12, "trend": 10, "opportunistic": 5, "explorer": 20, "legacy": 5},
    ],
)
def test_auto_promotion_rejects_wrong_trader_promotion_horizons(
    promotion_horizons: object,
) -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    if promotion_horizons is None:
        evidence.pop("promotion_horizon_days_by_trader")
    else:
        evidence["promotion_horizon_days_by_trader"] = promotion_horizons

    gate = _prequential_oos_gate(evidence, target_trader_types={"explorer"})

    assert gate["ready"] is False
    assert gate["reason"] == "promotion_horizon_days_by_trader_invalid"


def test_auto_promotion_rejects_missing_fold_embargo_evidence() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    by_lookahead = evidence["evidence_by_lookahead"]
    assert isinstance(by_lookahead, dict)
    stable_node = by_lookahead["13"]
    assert isinstance(stable_node, dict)
    stable_evidence = stable_node["evidence"]
    assert isinstance(stable_evidence, dict)
    stable_folds = stable_evidence["folds"]
    assert isinstance(stable_folds, list)
    assert isinstance(stable_folds[0], dict)
    stable_folds[0].pop("embargo_trading_days")

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is False
    assert gate["embargo_evidence_valid"] is False
    assert gate["reason"] == "embargo_evidence_invalid"


def test_auto_promotion_rejects_incomplete_comparable_fold_evidence() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    by_lookahead = evidence["evidence_by_lookahead"]
    assert isinstance(by_lookahead, dict)
    stable_node = by_lookahead["13"]
    assert isinstance(stable_node, dict)
    stable_evidence = stable_node["evidence"]
    assert isinstance(stable_evidence, dict)
    stable_folds = stable_evidence["folds"]
    assert isinstance(stable_folds, list)
    assert isinstance(stable_folds[3], dict)
    stable_folds[3]["comparable"] = False

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is False
    assert gate["embargo_evidence_valid"] is False
    assert gate["reason"] == "embargo_evidence_invalid"


def _price_transition_evidence(*, comparison_mode: str, feature_set_version: str | None) -> dict[str, object]:
    return {
        "comparison_mode": comparison_mode,
        "candidate_recipe": {"feature_set_version_override": feature_set_version},
    }


def _adjusted_current_metadata(*traders: str) -> dict[str, object]:
    feature_set = "stock_selection_features_v12_adjusted_price_dual_view_candidate"
    price_semantics = "raw_ohlc_times_same_day_adj_factor_v1"
    return {
        "feature_set_version": "mixed_by_trader",
        "price_adjustment_semantics": "mixed_by_trader",
        "feature_set_version_by_trader": {trader: feature_set for trader in traders},
        "price_adjustment_semantics_by_trader": {trader: price_semantics for trader in traders},
        "price_input_identity_by_trader": {
            trader: {"identity_scope": "stock_selection_price_input_v1", "sha256": f"{trader}-digest"}
            for trader in traders
        },
    }


def test_price_transition_rejects_raw_weekly_candidate() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import validate_price_contract_transition

    gate = validate_price_contract_transition(
        _price_transition_evidence(
            comparison_mode="weekly_refresh_vs_prior_week_hold_v1",
            feature_set_version=None,
        ),
        current_metadata={},
        target_trader_types={"stable"},
    )

    assert gate["ready"] is False
    assert gate["reason"] == "adjusted_price_candidate_required"


def test_price_transition_allows_adjusted_recipe_delta_from_raw_current() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import validate_price_contract_transition

    gate = validate_price_contract_transition(
        _price_transition_evidence(
            comparison_mode="recipe_delta_paired_v1",
            feature_set_version="stock_selection_features_v12_adjusted_price_dual_view_candidate",
        ),
        current_metadata={
            "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
            "price_adjustment_semantics": "raw_ohlcv_v1",
        },
        target_trader_types={"stable"},
    )

    assert gate["ready"] is True
    assert gate["reason"] == "adjusted_price_recipe_delta_ready"


def test_price_transition_rejects_adjusted_weekly_refresh_against_raw_current() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import validate_price_contract_transition

    gate = validate_price_contract_transition(
        _price_transition_evidence(
            comparison_mode="weekly_refresh_vs_prior_week_hold_v1",
            feature_set_version="stock_selection_features_v12_adjusted_price_dual_view_candidate",
        ),
        current_metadata={
            "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
            "price_adjustment_semantics": "raw_ohlcv_v1",
        },
        target_trader_types={"stable"},
    )

    assert gate["ready"] is False
    assert gate["reason"] == "weekly_refresh_requires_adjusted_current"
    assert gate["invalid_traders"] == ["stable"]


def test_price_transition_checks_mixed_current_per_trader() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import validate_price_contract_transition

    evidence = _price_transition_evidence(
        comparison_mode="weekly_refresh_vs_prior_week_hold_v1",
        feature_set_version="stock_selection_features_v12_adjusted_price_dual_view_candidate",
    )
    current_metadata = {
        **_adjusted_current_metadata("stable"),
        "feature_set_version_by_trader": {
            "stable": "stock_selection_features_v12_adjusted_price_dual_view_candidate",
            "trend": "stock_selection_features_v11_1_energy_profile_trader_specific",
        },
        "price_adjustment_semantics_by_trader": {
            "stable": "raw_ohlc_times_same_day_adj_factor_v1",
            "trend": "raw_ohlcv_v1",
        },
    }

    stable_gate = validate_price_contract_transition(
        evidence,
        current_metadata=current_metadata,
        target_trader_types={"stable"},
    )
    mixed_gate = validate_price_contract_transition(
        evidence,
        current_metadata=current_metadata,
        target_trader_types={"stable", "trend"},
    )

    assert stable_gate["ready"] is True
    assert mixed_gate["ready"] is False
    assert mixed_gate["invalid_traders"] == ["trend"]


def test_manifest_price_contract_rejects_raw_artifact_for_adjusted_evidence() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _manifest_price_contract_gate

    transition_gate = {
        "candidate_feature_set_version": "stock_selection_features_v12_adjusted_price_dual_view_candidate",
        "candidate_price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
    }
    raw_gate = _manifest_price_contract_gate(
        manifest={
            "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
            "price_adjustment_semantics": "raw_ohlcv_v1",
            "models": [{"trader_type": "stable", "success": True}],
        },
        transition_gate=transition_gate,
        target_trader_types={"stable"},
    )
    adjusted_gate = _manifest_price_contract_gate(
        manifest={
            "feature_set_version": "stock_selection_features_v12_adjusted_price_dual_view_candidate",
            "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
            "price_input_identity": {"identity_scope": "stock_selection_price_input_v1"},
            "models": [
                {
                    "trader_type": "stable",
                    "success": True,
                    "feature_set_version": "stock_selection_features_v12_adjusted_price_dual_view_candidate",
                    "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
                    "price_input_identity": {"identity_scope": "stock_selection_price_input_v1"},
                }
            ],
        },
        transition_gate=transition_gate,
        target_trader_types={"stable"},
    )

    assert raw_gate["ready"] is False
    assert raw_gate["reason"] == "adjusted_price_manifest_contract_mismatch"
    assert adjusted_gate["ready"] is True


@pytest.mark.parametrize(
    ("field_name", "invalid_value"),
    [
        ("schema_version", "stock_selector_prequential_oos_v4_trader_horizon_topk20"),
        ("promotion_topk", 10),
        ("comparison_mode", "unknown_mode"),
    ],
)
def test_auto_promotion_rejects_invalid_scoped_contract(
    field_name: str,
    invalid_value: object,
) -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    by_lookahead = evidence["evidence_by_lookahead"]
    assert isinstance(by_lookahead, dict)
    stable_node = by_lookahead["13"]
    assert isinstance(stable_node, dict)
    scoped_evidence = stable_node["evidence"]
    assert isinstance(scoped_evidence, dict)
    scoped_evidence[field_name] = invalid_value

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is False
    assert gate["reason"] == "embargo_evidence_invalid"


def test_auto_promotion_separates_failed_outcome_from_valid_embargo() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence(status="failed")
    evidence["promotion_eligible_traders"] = []
    by_lookahead = evidence["evidence_by_lookahead"]
    assert isinstance(by_lookahead, dict)
    stable_node = by_lookahead["13"]
    assert isinstance(stable_node, dict)
    scoped_evidence = stable_node["evidence"]
    assert isinstance(scoped_evidence, dict)
    scoped_evidence["promotion_eligible_traders"] = []

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is False
    assert gate["embargo_evidence_valid"] is True
    assert gate["reason"] == "prequential_oos_evidence_not_passed"


def test_auto_promotion_rejects_market_env_version_mismatch_between_wrapper_and_scope() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    by_lookahead = evidence["evidence_by_lookahead"]
    assert isinstance(by_lookahead, dict)
    stable_node = by_lookahead["13"]
    assert isinstance(stable_node, dict)
    scoped_evidence = stable_node["evidence"]
    assert isinstance(scoped_evidence, dict)
    scoped_evidence["market_env_model_version_id"] = "market_env_other_v2"

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is False
    assert gate["market_env_model_version_valid"] is False
    assert gate["reason"] == "market_env_model_version_invalid"


def test_auto_promotion_rejects_research_only_shadow_market_env_source() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    identity = evidence["market_env_input_identity"]
    assert isinstance(identity, dict)
    identity["model_source_scope"] = "research_only_shadow"

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is False
    assert gate["market_env_source_scope_valid"] is False
    assert gate["reason"] == "market_env_model_source_scope_not_promotable"


def test_manifest_market_env_lineage_gate_rejects_deployment_version_mismatch() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import (
        _manifest_market_env_lineage_gate,
    )

    manifest = _bind_recipe_identity(
        {
            "models": [
                {
                    "trader_type": trader,
                    "success": True,
                    "model_path": f"/models/{trader}.pkl",
                }
                for trader in ("stable", "trend", "opportunistic", "explorer")
            ]
        }
    )
    models = manifest["models"]
    assert isinstance(models, list)
    stable_model = models[0]
    assert isinstance(stable_model, dict)
    stable_model["market_env_model_version_id"] = "market_env_other_v2"

    gate = _manifest_market_env_lineage_gate(
        manifest=manifest,
        prequential_oos_evidence=_valid_weekly_prequential_evidence(),
        target_trader_types={"stable"},
    )

    assert gate["ready"] is False
    assert gate["reason"] == "market_env_model_version_lineage_invalid"
    assert gate["invalid_traders"] == ["stable"]


def test_auto_promotion_compares_canonical_recipe_not_wrapper_snapshot_shape() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    candidate_recipe = evidence["candidate_recipe"]
    incumbent_recipe = evidence["incumbent_recipe"]
    assert isinstance(candidate_recipe, dict)
    assert isinstance(incumbent_recipe, dict)
    candidate_recipe["deployment_split_role"] = "post_oos_latest_mature_refit"
    incumbent_recipe["deployment_split_role"] = "historical_manifest_snapshot"

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is True
    assert gate["embargo_evidence_valid"] is True
    assert gate["reason"] == "passed"


def test_auto_promotion_ignores_unrelated_trader_recipe_shape_difference() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    for side in ("candidate_recipe", "incumbent_recipe"):
        recipe = evidence[side]
        assert isinstance(recipe, dict)
        recipe.pop("feature_scope_spec_by_trader")
        recipe["feature_scope_by_trader"] = {
            "opportunistic": "opportunistic_v11_1_structure_plus_energy_v1"
        }

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is True
    assert gate["embargo_evidence_valid"] is True
    assert gate["reason"] == "passed"


def test_auto_promotion_rejects_target_trader_recipe_identity_difference() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    candidate_recipe = evidence["candidate_recipe"]
    assert isinstance(candidate_recipe, dict)
    candidate_recipe.pop("feature_scope_spec_by_trader")
    candidate_recipe["feature_scope_by_trader"] = {
        "stable": "stable_unexpected_scope"
    }

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is False
    assert gate["embargo_evidence_valid"] is False
    assert gate["reason"] == "embargo_evidence_invalid"


def test_auto_promotion_rejects_self_consistent_but_wrong_opportunistic_lookahead() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence(comparison_mode="recipe_delta_paired_v1")
    evidence["promotion_eligible_traders"] = ["opportunistic"]
    evidence["promotion_horizon_days_by_trader"] = {"opportunistic": 5}
    evidence["label_lookahead_trading_days_by_trader"] = {"opportunistic": 5}
    evidence["evidence_by_lookahead"] = {
        "5": {
            "trader_types": ["opportunistic"],
            "label_lookahead_trading_days": 5,
            "evidence": {
                "label_lookahead_trading_days": 5,
                "fold_count": 4,
                "folds": [{"embargo_trading_days": 5} for _ in range(4)],
            },
        }
    }

    gate = _prequential_oos_gate(evidence, target_trader_types={"opportunistic"})

    assert gate["ready"] is False
    assert gate["embargo_evidence_valid"] is False
    assert gate["reason"] == "embargo_evidence_invalid"


def test_auto_promotion_rejects_non_four_fold_contract() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    evidence["fold_count"] = 5

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is False
    assert gate["reason"] == "fold_count_invalid"


def test_auto_promotion_rejects_scoped_non_four_fold_contract() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _prequential_oos_gate

    evidence = _valid_weekly_prequential_evidence()
    by_lookahead = evidence["evidence_by_lookahead"]
    assert isinstance(by_lookahead, dict)
    stable_node = by_lookahead["13"]
    assert isinstance(stable_node, dict)
    stable_evidence = stable_node["evidence"]
    assert isinstance(stable_evidence, dict)
    stable_evidence["fold_count"] = 5
    stable_evidence["folds"] = [{"embargo_trading_days": 13} for _ in range(5)]

    gate = _prequential_oos_gate(evidence, target_trader_types={"stable"})

    assert gate["ready"] is False
    assert gate["reason"] == "embargo_evidence_invalid"


def test_current_metadata_reads_missing_semantics_from_its_manifest(tmp_path: Path) -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _current_metadata_with_manifest_semantics

    manifest_path = tmp_path / "current_manifest.json"
    manifest_path.write_text(
        '{"training_parameter_snapshot":{"split_protocol":"exact_date_ranges_by_trader_v1","deployment_split_role":"post_oos_latest_mature_refit"}}',
        encoding="utf-8",
    )

    enriched = _current_metadata_with_manifest_semantics({"manifest_path": str(manifest_path)})

    assert enriched["split_protocol"] == "exact_date_ranges_by_trader_v1"
    assert enriched["deployment_split_role"] == "post_oos_latest_mature_refit"


def test_auto_promotion_allows_only_prequential_eligible_traders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_price_contract_transition: None,
) -> None:
    monkeypatch.chdir(tmp_path)
    import zservices.trading.stock_selector_auto_promotion_service as auto_promotion_service
    from zservices.trading.stock_selector_auto_promotion_service import auto_promote_stock_selector_manifest
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reg = StockSelectorConfigRegistry(base_dir=str(runtime_dir))
    monkeypatch.setattr(auto_promotion_service, "get_stock_selector_config_registry", lambda **kwargs: reg)
    reg.set_current(
        env_tag="global",
        version_id="lgbm_ranker__old",
        config={
            "lgbm_ranker_enabled": True,
            "lgbm_ranker_model_paths": {
                "stable": "/models/stable_old.pkl",
                "trend": "/models/trend_old.pkl",
                "opportunistic": "/models/opportunistic_old.pkl",
                "explorer": "/models/explorer_old.pkl",
            },
        },
        metadata={
            "training_profile_id": "profile_old",
            "train_window_months": 18,
            "manifest_path": "runtime_data/old.json",
            "manifest_as_of_date": "2026-04-13",
        },
    )
    manifest = _bind_recipe_identity(
        {
            "as_of_date": "2026-07-16",
            "job_id": "partial_oos",
            "training_profile_id": "profile_6m",
            "train_window_months": 6,
            "models": [{"success": True, "trader_type": trader, "model_path": f"/models/{trader}_new.pkl"} for trader in ("stable", "trend", "opportunistic", "explorer")],
        }
    )
    report = auto_promote_stock_selector_manifest(
        manifest=manifest,
        manifest_path="runtime_data/new.json",
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        prequential_oos_evidence={
            **_valid_weekly_prequential_evidence(status="partial_passed"),
            "evidence_id": "preq_partial",
            "promotion_eligible_traders": ["stable", "explorer"],
        },
        target_trader_types=["stable", "explorer"],
    )

    assert report["status"] == "success"
    assert _require_object(report["decision"])["auto_adopted"] is True
    current = _require_object(reg.get_current("global"))
    paths = _require_object(_require_object(current["config"])["lgbm_ranker_model_paths"])
    assert paths["stable"] == "/models/stable_new.pkl"
    assert paths["explorer"] == "/models/explorer_new.pkl"
    assert paths["trend"] == "/models/trend_old.pkl"
    assert paths["opportunistic"] == "/models/opportunistic_old.pkl"


def test_auto_promotion_blocks_mixed_universe_and_feature_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_price_contract_transition: None,
) -> None:
    monkeypatch.chdir(tmp_path)
    import zservices.trading.stock_selector_auto_promotion_service as auto_promotion_service
    from zservices.trading.stock_selector_auto_promotion_service import auto_promote_stock_selector_manifest
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reg = StockSelectorConfigRegistry(base_dir=str(runtime_dir))
    monkeypatch.setattr(auto_promotion_service, "get_stock_selector_config_registry", lambda **kwargs: reg)
    feature_cols = {trader: ["return_5d"] for trader in ("stable", "trend", "opportunistic", "explorer")}
    reg.set_current(
        env_tag="global",
        version_id="lgbm_ranker__old",
        config={},
        metadata={
            "feature_set_version": "stock_selection_features_v11",
            "effective_feature_cols_by_trader": feature_cols,
            "universe_policy": {"policy_id": "all_tradable_v1", "thresholds": {}},
        },
    )
    models = [{"trader_type": trader, "success": True, "model_path": f"/app/models/{trader}.pkl"} for trader in feature_cols]

    report = auto_promote_stock_selector_manifest(
        manifest=_bind_recipe_identity(
            {
                "as_of_date": "2026-07-16",
                "job_id": "mixed_change",
                "feature_set_version": "stock_selection_features_v12_candidate",
                "effective_feature_cols_by_trader": feature_cols,
                "universe_policy": {"policy_id": "historical_stock_pool_v1", "thresholds": {}},
                "models": models,
            }
        ),
        manifest_path="runtime_data/stock_selection_lgbm_ranker/mixed_change.json",
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        prequential_oos_evidence={
            **_valid_weekly_prequential_evidence(),
            "evidence_id": "preq_mixed",
            "change_axis": "universe_policy_only",
        },
    )

    assert report["status"] == "blocked"
    assert _require_object(report["decision"])["reason"] == "universe_policy_change_must_not_mix_feature_contract"
    gate = _require_object(report["universe_policy_gate"])
    assert gate["feature_contract_unchanged"] is False
    assert _require_object(reg.get_current("global"))["version_id"] == "lgbm_ranker__old"


def test_universe_policy_gate_requires_explicit_isolated_evidence() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _universe_policy_change_gate

    feature_cols = {trader: ["return_5d"] for trader in ("stable", "trend", "opportunistic", "explorer")}
    gate = _universe_policy_change_gate(
        manifest={
            "feature_set_version": "stock_selection_features_v11",
            "effective_feature_cols_by_trader": feature_cols,
            "universe_policy": {"policy_id": "historical_stock_pool_v1", "thresholds": {}},
        },
        current_metadata={
            "feature_set_version": "stock_selection_features_v11",
            "effective_feature_cols_by_trader": feature_cols,
            "universe_policy": {"policy_id": "all_tradable_v1", "thresholds": {}},
        },
        prequential_oos_evidence={"status": "passed", "fold_count": 4},
    )

    assert gate["ready"] is False
    assert gate["feature_contract_unchanged"] is True
    assert gate["reason"] == "universe_policy_change_requires_isolated_prequential_oos"


def test_auto_promotion_allows_isolated_universe_policy_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_price_contract_transition: None,
) -> None:
    monkeypatch.chdir(tmp_path)
    import zservices.trading.stock_selector_auto_promotion_service as auto_promotion_service
    from zservices.trading.stock_selector_auto_promotion_service import auto_promote_stock_selector_manifest
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reg = StockSelectorConfigRegistry(base_dir=str(runtime_dir))
    monkeypatch.setattr(auto_promotion_service, "get_stock_selector_config_registry", lambda **kwargs: reg)
    feature_cols = {trader: ["return_5d"] for trader in ("stable", "trend", "opportunistic", "explorer")}
    reg.set_current(
        env_tag="global",
        version_id="lgbm_ranker__old",
        config={},
        metadata={
            "feature_set_version": "stock_selection_features_v11",
            "effective_feature_cols_by_trader": feature_cols,
            "universe_policy": {"policy_id": "all_tradable_v1", "thresholds": {}},
        },
    )
    models = [{"trader_type": trader, "success": True, "model_path": f"/app/models/{trader}.pkl"} for trader in feature_cols]

    report = auto_promote_stock_selector_manifest(
        manifest=_bind_recipe_identity(
            {
                "as_of_date": "2026-07-16",
                "job_id": "universe_only",
                "feature_set_version": "stock_selection_features_v11",
                "effective_feature_cols_by_trader": feature_cols,
                "universe_policy": {"policy_id": "historical_stock_pool_v1", "thresholds": {"min_price": 5}},
                "models": models,
            }
        ),
        manifest_path="runtime_data/stock_selection_lgbm_ranker/universe_only.json",
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        prequential_oos_evidence={
            **_valid_weekly_prequential_evidence(),
            "evidence_id": "preq_universe_only",
            "change_axis": "universe_policy_only",
        },
    )

    assert report["status"] == "success"
    assert _require_object(report["universe_policy_gate"])["reason"] == "isolated_universe_policy_change_ready"
    assert _require_object(reg.get_current("global"))["version_id"] == "lgbm_ranker__2026-07-16__universe_only"


def test_auto_promotion_lineage_reads_nested_training_parameters() -> None:
    from zservices.trading.stock_selector_auto_promotion_service import _build_training_lineage

    lineage = _build_training_lineage(
        manifest={
            "training_parameter_snapshot": {
                "train_window_months": 18,
                "sample_time_decay_enabled": True,
                "market_state_weight_enabled": True,
            }
        },
        manifest_path="runtime_data/stock_selection_lgbm_ranker/nested.json",
    )

    assert lineage["train_window_months"] == 18
    assert lineage["sample_time_decay_enabled"] is True
    assert lineage["market_state_weight_enabled"] is True


def test_auto_promote_manifest_blocks_when_trader_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.stock_selector_auto_promotion_service import auto_promote_stock_selector_manifest
    from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (model_dir / "stock_selection_lgbm_ranker").mkdir(parents=True, exist_ok=True)

    reg = StockSelectorConfigRegistry(base_dir=str(runtime_dir))
    reg.set_current(
        env_tag="global",
        version_id="lgbm_ranker__old",
        config={"lgbm_ranker_enabled": True, "lgbm_ranker_model_paths": {"stable": "/app/models/stock_selection_lgbm_ranker/stable__old.pkl"}},
        metadata={"label_family_version": "label_v6"},
    )

    report = auto_promote_stock_selector_manifest(
        manifest={
            "as_of_date": "2026-03-27",
            "job_id": "job_partial",
            "models": [
                {"trader_type": "stable", "success": True, "model_path": "/app/models/stock_selection_lgbm_ranker/stable__new.pkl"},
            ],
        },
        manifest_path="runtime_data/stock_selection_lgbm_ranker/partial.json",
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        env_tag="global",
        recent_weeks=8,
    )

    assert report["status"] == "blocked"
    decision = _require_object(report["decision"])
    assert decision["auto_adopted"] is False
    gate = _require_object(report["gate"])
    assert "trend" in _require_texts(gate["missing_traders"])
    current = _require_object(reg.get_current("global"))
    assert current.get("version_id") == "lgbm_ranker__old"


def test_auto_promotion_report_history_is_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.stock_selector_auto_promotion_service import (
        MAX_HISTORY_REPORTS,
        OUT_HISTORY_DIR,
        _prune_history_reports,
    )

    history_dir = tmp_path / OUT_HISTORY_DIR
    history_dir.mkdir(parents=True, exist_ok=True)
    for index in range(MAX_HISTORY_REPORTS + 1):
        (history_dir / f"old_{index:03d}_stock_selector_auto_promotion.json").write_text("{}", encoding="utf-8")

    retention = _require_object(_prune_history_reports(event_id="selector_weekly_auto_adopt__test"))

    assert retention["status"] == "success"
    assert retention["max_history_reports"] == MAX_HISTORY_REPORTS
    assert len(_require_texts(retention["removed_report_files"])) == 1
    assert len(list(history_dir.glob("*_stock_selector_auto_promotion.json"))) == MAX_HISTORY_REPORTS
