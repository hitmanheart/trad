"""
文件路径：zservices/training/lgbm_training_runtime_output_helpers.py
文件名：lgbm_training_runtime_output_helpers.py
文件职责：承接 lgbm_training_runtime 中训练产物摘要、quality artifact 汇总与 manifest/result 写盘逻辑。
"""

from __future__ import annotations

import json
import platform
from collections.abc import Callable
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from zservices.training.lgbm_training_runtime_ranker_config import build_lgbm_recipe_identity
from zservices.training.lgbm_training_runtime_shared_dataset_helpers import (
    build_price_input_identity,
)
from zservices.training.stock_selection_quality_service import (
    FORWARD_ADJUSTED_PRICE_SEMANTICS,
    FORWARD_ADJUSTED_QUALITY_DESIGN_VERSION,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

_FORMAL_TRADER_TYPES = frozenset({"stable", "trend", "opportunistic", "explorer"})


def _runtime_package_version(distribution_name: str) -> str:
    try:
        return str(version(distribution_name))
    except (PackageNotFoundError, ValueError):
        return "unavailable"


def _build_runtime_environment_identity() -> JsonDict:
    """Capture versions used by a new selector manifest without blocking training."""
    return {
        "identity_scope": "lgbm_selector_training_runtime_environment_v1",
        "python_version": str(platform.python_version() or "unavailable"),
        "numpy_version": _runtime_package_version("numpy"),
        "pandas_version": _runtime_package_version("pandas"),
        "scikit_learn_version": _runtime_package_version("scikit-learn"),
        "lightgbm_version": _runtime_package_version("lightgbm"),
        "facts_only": True,
    }


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _int_value(value: object) -> int:
    return int(value) if isinstance(value, int | float | str) and str(value).strip() else 0


def _quality_snapshot_covers_all_formal_traders(snapshot: object) -> bool:
    """Only a complete four-trader snapshot may replace the shared latest pointer."""
    to_dict = getattr(snapshot, "to_dict", None)
    payload = _as_dict(to_dict()) if callable(to_dict) else _as_dict(snapshot)
    by_trader = _as_dict(payload.get("by_trader"))
    return _FORMAL_TRADER_TYPES.issubset({str(key).strip().lower() for key in by_trader})


def _quality_snapshot_is_derived_readout_eligible(snapshot: object) -> bool:
    """Training v1 evidence must not overwrite adjusted derived readouts."""
    to_dict = getattr(snapshot, "to_dict", None)
    payload = _as_dict(to_dict()) if callable(to_dict) else _as_dict(snapshot)
    metadata = _as_dict(payload.get("metadata"))
    return (
        str(payload.get("design_version") or "").strip() == FORWARD_ADJUSTED_QUALITY_DESIGN_VERSION
        and str(metadata.get("price_adjustment_semantics") or "").strip() == FORWARD_ADJUSTED_PRICE_SEMANTICS
        and metadata.get("derived_readout_eligible") is True
    )


def _build_manifest_universe_policy(*, ds_by_trader: JsonDict, trader_types: list[str]) -> JsonDict:
    """Extract the pool recipe without coupling it to the model feature contract."""
    policies: list[JsonDict] = []
    for trader_type in trader_types:
        stats = _as_dict(ds_by_trader.get(str(trader_type)))
        config = _as_dict(stats.get("config"))
        policy_id = str(config.get("universe_policy_id") or "all_tradable_v1")
        # all_tradable does not consume stock-pool thresholds. Persisting their
        # configured defaults would falsely look like a pool-policy change.
        if policy_id == "all_tradable_v1":
            policies.append({"policy_id": policy_id, "thresholds": {}})
            continue
        thresholds = _as_dict(config.get("stock_pool_thresholds"))
        policies.append(
            {
                "policy_id": policy_id,
                "thresholds": {
                    "float_cap_threshold_billion": thresholds.get("float_cap_threshold_billion"),
                    "avg_amount_threshold_wan": thresholds.get("avg_amount_threshold_wan"),
                    "price_threshold_yuan": thresholds.get("price_threshold_yuan"),
                },
            }
        )
    if not policies:
        return {"policy_id": "all_tradable_v1", "thresholds": {}}
    first = policies[0]
    if any(policy != first for policy in policies[1:]):
        raise ValueError("manifest_requires_one_shared_universe_policy")
    return dict(first)


def _write_json_payload(*, path: Path, payload: JsonDict, trailing_newline: bool = True) -> str:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if trailing_newline:
        text += "\n"
    path.write_text(text, encoding="utf-8")
    return str(path.as_posix())


def finalize_ssot_ranker_training_outputs(
    *,
    runtime_dir: Path,
    as_of_date: str,
    job_id: str,
    design_version: str,
    feature_set_version: str,
    feature_contract_source: str,
    label_family_version: str,
    resolved_training_profile_id: str,
    training_profile_source: str,
    style_fit_shadow_label_version: str,
    style_fit_shadow_artifact_path: str,
    style_fit_shadow_pending_status: str,
    models: JsonRows,
    trader_types: list[str],
    feature_cols: list[str],
    risk_adjusted_label: bool,
    risk_adjusted_epsilon: float,
    industry_neutral_label: bool,
    train_window_months: int,
    val_window_months: int,
    test_window_months: int,
    sample_time_decay_enabled: bool,
    sample_time_decay_half_life_days: int,
    sample_time_decay_weight_min: float,
    sample_time_decay_weight_max: float,
    market_state_weight_enabled: bool,
    market_state_weight_profile: str,
    window_cfg: JsonDict,
    training_parameter_snapshot: JsonDict,
    stock_behavior_preflight: JsonDict,
    ds_by_trader: JsonDict,
    label_distribution_by_trader: JsonDict,
    market_state_slice_diagnostics_by_trader: JsonDict,
    feature_scope_tracking: JsonDict,
    shared_dataset_build_reuse: JsonDict,
    normalized_label_spec_overrides_by_trader: JsonDict,
    quality_inputs_by_trader: JsonDict,
    quality_include_splits: tuple[str, ...],
    baseline_quality_by_trader: JsonDict,
    baseline_quality_payload: JsonDict | None,
    data_quality_alerts: JsonRows,
    build_quality_snapshot_from_ranker_parts: Callable[..., object],
    persist_quality_snapshot: Callable[..., dict[str, str]],
    generate_quality_weekly_rollup: Callable[..., object],
    generate_quality_regime_slice: Callable[..., object],
    generate_factor_governance: Callable[..., object],
    build_trader_quality_manifest_summary: Callable[..., JsonDict],
    merge_quality_snapshot_by_trader: Callable[..., JsonDict],
    validate_shared_dataset_stats_integrity: Callable[..., JsonDict | None],
    quality_gate_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    quality_artifact_paths: dict[str, str] = {}
    quality_summary_by_trader: JsonDict = {}
    quality_generation_error = ""
    frozen_quality_snapshot_path = ""
    quality_last_path = ""
    if quality_inputs_by_trader or baseline_quality_by_trader:
        try:
            quality_snapshot = (
                build_quality_snapshot_from_ranker_parts(
                    quality_run_id=str(job_id),
                    as_of_date=str(as_of_date),
                    trader_payloads=quality_inputs_by_trader,
                    design_version="stock_selection_quality_service_v1",
                    feature_set_version=str(feature_set_version),
                    label_family_version=str(label_family_version),
                    training_profile_id=str(resolved_training_profile_id),
                    execution_mode="training_runtime",
                    source="ssot_cross_section_ranker_groups",
                    include_splits=quality_include_splits,
                    metadata={
                        "quality_window_sample_splits": list(quality_include_splits),
                        "source_manifest_family": "stock_selection_lgbm_ranker",
                        "quality_run_scope": "lgbm_test_snapshot"
                        if tuple(quality_include_splits) == ("test",)
                        else "lgbm_validation_snapshot",
                    },
                    topk=10,
                )
                if quality_inputs_by_trader
                else {}
            )
            if baseline_quality_by_trader:
                quality_snapshot = merge_quality_snapshot_by_trader(
                    baseline_quality_payload=baseline_quality_payload,
                    fresh_quality_snapshot=quality_snapshot,
                    trader_types=list(trader_types),
                    job_id=str(job_id),
                    as_of_date=str(as_of_date),
                    feature_set_version=str(feature_set_version),
                    label_family_version=str(label_family_version),
                    training_profile_id=str(resolved_training_profile_id),
                )
            shared_quality_snapshot = _quality_snapshot_covers_all_formal_traders(quality_snapshot)
            quality_artifact_paths = persist_quality_snapshot(
                runtime_dir=Path(runtime_dir),
                snapshot=quality_snapshot,
                update_last=shared_quality_snapshot,
            )
            frozen_quality_snapshot_path = str(
                quality_artifact_paths.get("history_path") or quality_artifact_paths.get("last_path") or ""
            )
            quality_last_path = str(quality_artifact_paths.get("last_path") or "")
            if shared_quality_snapshot and _quality_snapshot_is_derived_readout_eligible(quality_snapshot):
                generate_quality_weekly_rollup(runtime_dir=Path(runtime_dir), write=True)
                generate_quality_regime_slice(runtime_dir=Path(runtime_dir), write=True)
                generate_factor_governance(runtime_dir=Path(runtime_dir), write=True)
            quality_summary_by_trader = {
                str(trader_key): build_trader_quality_manifest_summary(
                    quality_snapshot,
                    trader_type=str(trader_key),
                    source_path=str(frozen_quality_snapshot_path),
                )
                for trader_key in trader_types
            }
        except quality_gate_exceptions as exc:
            quality_generation_error = str(exc)
            quality_summary_by_trader = {
                str(trader_key): {"status": "error", "trader_type": str(trader_key), "error": str(exc)}
                for trader_key in trader_types
            }

    for model_entry in models:
        if not isinstance(model_entry, dict):
            continue
        model_entry["price_adjustment_semantics"] = str(
            training_parameter_snapshot.get("price_adjustment_semantics") or "raw_ohlcv_v1"
        )
        trader_key = str(model_entry.get("trader_type") or "")
        if trader_key and trader_key in quality_summary_by_trader:
            model_entry["stock_selection_quality_summary"] = _as_dict(quality_summary_by_trader.get(trader_key))
        if quality_artifact_paths:
            model_entry["stock_selection_quality_snapshot_path"] = str(quality_last_path or "")
            model_entry["stock_selection_quality_frozen_snapshot_path"] = str(frozen_quality_snapshot_path or "")

    feature_scope_by_trader = _as_dict(feature_scope_tracking.get("feature_scope_by_trader"))
    feature_scope_signature_by_trader = _as_dict(feature_scope_tracking.get("feature_scope_signature_by_trader"))
    feature_scope_details_by_trader = _as_dict(feature_scope_tracking.get("feature_scope_details_by_trader"))
    scope_evidence_run_ids = _as_list(feature_scope_tracking.get("scope_evidence_run_ids"))
    manifest_feature_col_set = {
        str(col)
        for scope in list(feature_scope_details_by_trader.values())
        if isinstance(scope, dict)
        for col in _as_list(scope.get("feature_cols"))
    }
    manifest_feature_cols = [str(col) for col in list(feature_cols) if str(col) in manifest_feature_col_set]
    success_feature_cols = [
        _as_list(model_entry.get("effective_feature_cols"))
        for model_entry in models
        if isinstance(model_entry, dict) and bool(model_entry.get("success")) and _as_list(model_entry.get("effective_feature_cols"))
    ]
    if success_feature_cols:
        first_cols = [str(col) for col in success_feature_cols[0]]
        if all([str(col) for col in cols] == first_cols for cols in success_feature_cols[1:]):
            manifest_feature_cols = list(first_cols)
    manifest_industry_neutral_flags = [
        bool(m.get("industry_neutral_label"))
        for m in models
        if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
    ]
    manifest_industry_neutral_label = bool(industry_neutral_label)
    if manifest_industry_neutral_flags and len(set(manifest_industry_neutral_flags)) == 1:
        manifest_industry_neutral_label = bool(manifest_industry_neutral_flags[0])
    manifest_universe_policy = _build_manifest_universe_policy(
        ds_by_trader=ds_by_trader,
        trader_types=list(trader_types),
    )
    price_adjustment_semantics = str(
        training_parameter_snapshot.get("price_adjustment_semantics") or "raw_ohlcv_v1"
    )
    price_adjustment_coverage_by_trader = {
        str(trader_key): _as_dict(_as_dict(stats).get("price_adjustment_coverage"))
        for trader_key, stats in ds_by_trader.items()
    }
    price_input_identity = build_price_input_identity(
        {
            **dict(window_cfg),
            "price_adjustment_semantics": price_adjustment_semantics,
        }
    )
    for source_name in ("stock_daily", "adj_factor"):
        source_identity = _as_dict(price_input_identity.get(source_name))
        if source_identity:
            source_identity.pop("files", None)
            price_input_identity[source_name] = source_identity
    price_input_identity["identity_scope"] = "daily_snapshot_range_count_metadata_sha256_v1"
    price_input_identity["stock_daily_source"] = "trad_data/unified/raw/stock/stock_daily/daily"
    price_input_identity["adj_factor_source"] = (
        "trad_data/unified/raw/stock/adj_factor/daily"
        if price_adjustment_semantics != "raw_ohlcv_v1"
        else ""
    )
    fina_identity_by_trader = {
        str(trader_key): _as_dict(_as_dict(stats).get("fina_indicator_pit_source_identity"))
        for trader_key, stats in ds_by_trader.items()
    }
    fina_identity_values = list(fina_identity_by_trader.values())
    if fina_identity_values and all(value == fina_identity_values[0] for value in fina_identity_values):
        fina_indicator_pit_source_identity = dict(fina_identity_values[0])
    elif fina_identity_values:
        fina_indicator_pit_source_identity = {
            "status": "mixed",
            "by_trader": fina_identity_by_trader,
        }
    else:
        fina_indicator_pit_source_identity = {"status": "unavailable"}
    recipe_identity = build_lgbm_recipe_identity(
        {
            **dict(training_parameter_snapshot),
            "risk_adjusted_label": bool(risk_adjusted_label),
            "risk_adjusted_epsilon": float(risk_adjusted_epsilon),
            "industry_neutral_label": bool(manifest_industry_neutral_label),
        }
    )
    target_encoding = str(
        training_parameter_snapshot.get("target_encoding") or "per_group_quantile_0_4"
    )
    for model_entry in models:
        if isinstance(model_entry, dict):
            model_entry["universe_policy_id"] = str(manifest_universe_policy["policy_id"])
            model_entry.setdefault("recipe_identity", dict(recipe_identity))

    resolved_selector_version_id = f"lgbm_ranker__{as_of_date}__{job_id}"
    style_fit_shadow_trained_at = datetime.now().isoformat()
    style_fit_source_mode = "supervised"
    style_fit_shadow_version_id = f"{style_fit_source_mode}_shadow::{resolved_selector_version_id}"
    manifest_dir = Path(runtime_dir) / "stock_selection_lgbm_ranker"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{as_of_date}_lgbm_ranker_manifest__{job_id}.json"
    manifest_payload: JsonDict = {
        "timestamp": datetime.now().isoformat(),
        "as_of_date": as_of_date,
        "job_id": job_id,
        "version_id": str(resolved_selector_version_id),
        "design_version": design_version,
        "feature_set_version": feature_set_version,
        "price_adjustment_semantics": price_adjustment_semantics,
        "price_input_identity": dict(price_input_identity),
        "fina_indicator_pit_source_identity": dict(fina_indicator_pit_source_identity),
        "recipe_identity": dict(recipe_identity),
        "target_encoding": target_encoding,
        "price_adjustment_coverage_by_trader": dict(price_adjustment_coverage_by_trader),
        "label_family_version": label_family_version,
        "training_profile_id": str(resolved_training_profile_id),
        "training_profile_source": str(training_profile_source),
        "runtime_environment_identity": _build_runtime_environment_identity(),
        "style_fit_source_mode": str(style_fit_source_mode),
        "style_fit_shadow_version_id": str(style_fit_shadow_version_id),
        "style_fit_shadow_label_version": str(style_fit_shadow_label_version),
        "style_fit_shadow_artifact_path": str(style_fit_shadow_artifact_path),
        "style_fit_shadow_trained_at": str(style_fit_shadow_trained_at),
        "style_fit_shadow_status": str(style_fit_shadow_pending_status),
        "training_parameter_snapshot": dict(training_parameter_snapshot),
        "feature_scope_by_trader": dict(feature_scope_by_trader),
        "feature_scope_signature_by_trader": dict(feature_scope_signature_by_trader),
        "feature_scope_details_by_trader": dict(feature_scope_details_by_trader),
        "scope_evidence_run_ids": list(scope_evidence_run_ids),
        "scope_decision_note": str(feature_scope_tracking.get("scope_decision_note") or ""),
        "paired_control_run_id": str(feature_scope_tracking.get("paired_control_run_id") or ""),
        "paired_control_role": str(feature_scope_tracking.get("paired_control_role") or ""),
        "feature_cols": list(manifest_feature_cols),
        "universe_policy": dict(manifest_universe_policy),
        "risk_adjusted_label": bool(risk_adjusted_label),
        "risk_adjusted_epsilon": float(risk_adjusted_epsilon),
        "industry_neutral_label": bool(manifest_industry_neutral_label),
        "industry_neutral_label_by_trader": {
            str(m.get("trader_type") or ""): bool(m.get("industry_neutral_label"))
            for m in models
            if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
        },
        "train_window_months": int(train_window_months),
        "val_window_months": int(val_window_months),
        "test_window_months": int(test_window_months),
        "sample_time_decay_enabled": bool(sample_time_decay_enabled),
        "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
        "sample_time_decay_weight_min": float(sample_time_decay_weight_min),
        "sample_time_decay_weight_max": float(sample_time_decay_weight_max),
        "market_state_weight_enabled": bool(market_state_weight_enabled),
        "market_state_weight_profile": str(market_state_weight_profile or ""),
        "train_window_bounds": {
            "train_month_start": _int_value(window_cfg.get("train_month_start")),
            "train_month_end": _int_value(window_cfg.get("train_month_end")),
            "val_month_start": _int_value(window_cfg.get("val_month_start")),
            "val_month_end": _int_value(window_cfg.get("val_month_end")),
            "test_month_start": _int_value(window_cfg.get("test_month_start")),
            "test_month_end": _int_value(window_cfg.get("test_month_end")),
            "start_yyyymmdd": str(window_cfg.get("start_yyyymmdd") or ""),
            "end_yyyymmdd": str(window_cfg.get("end_yyyymmdd") or ""),
        },
        "stock_behavior_preflight": dict(stock_behavior_preflight),
        "label_family_by_trader": {
            str(m.get("trader_type") or ""): str(m.get("label_family") or "")
            for m in models
            if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
        },
        "trader_types": list(trader_types),
        "training_env_ready": True,
        "training_env_status": "ready",
        "label_version_by_trader": {
            str(m.get("trader_type") or ""): str(m.get("label_version") or "")
            for m in models
            if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
        },
        "horizon_days_by_trader": _build_horizon_days_by_trader(models),
        "models": models,
        "dataset_stats_by_trader": ds_by_trader,
        "label_distribution_by_trader": dict(label_distribution_by_trader),
        "future_return_diagnostics_by_trader": {
            str(m.get("trader_type") or ""): _as_dict(m.get("future_return_diagnostics"))
            for m in models
            if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
        },
        "market_state_slice_diagnostics_by_trader": dict(market_state_slice_diagnostics_by_trader),
        "data_quality_alerts": list(data_quality_alerts),
        "stock_selection_quality_snapshot_path": str(quality_last_path or ""),
        "stock_selection_quality_frozen_snapshot_path": str(frozen_quality_snapshot_path or ""),
        "stock_selection_quality_history_path": str(quality_artifact_paths.get("history_path") or ""),
        "shared_dataset_build_reuse": dict(shared_dataset_build_reuse),
        "metadata": {
            "ic_ir_summary": dict(quality_summary_by_trader),
            "stock_selection_quality_artifacts": dict(quality_artifact_paths),
            "shared_dataset_build_reuse": dict(shared_dataset_build_reuse),
            "stock_selection_quality_status": "ready"
            if quality_artifact_paths
            else ("error" if quality_generation_error else "missing"),
            "stock_selection_quality_error": str(quality_generation_error or ""),
        },
    }
    _write_json_payload(path=manifest_path, payload=manifest_payload, trailing_newline=True)

    ok = [m for m in models if bool(m.get("success"))]
    err = [m for m in models if not bool(m.get("success"))]
    shared_build_integrity = validate_shared_dataset_stats_integrity(
        stats_by_trader=dict(ds_by_trader or {}),
        trader_types=list(trader_types),
    )
    top_level_error = "" if (bool(ok) and not bool(err)) else ("partial_failure" if ok else "all_failed")
    if not ok:
        if isinstance(shared_build_integrity, dict):
            top_level_error = str(shared_build_integrity.get("error") or top_level_error)
        else:
            unique_errors = {
                str(item.get("error") or "").strip()
                for item in err
                if isinstance(item, dict) and str(item.get("error") or "").strip()
            }
            if len(unique_errors) == 1:
                only_error = next(iter(unique_errors))
                if only_error:
                    top_level_error = only_error
    return {
        "success": bool(ok),
        "error": top_level_error,
        # Scheduler passes this summary to the auto-promotion receipt. Keep the
        # immutable batch identity instead of forcing consumers to infer it.
        "as_of_date": str(as_of_date),
        "job_id": str(job_id),
        "version_id": str(resolved_selector_version_id),
        "models": models,
        "manifest_path": str(manifest_path.as_posix()),
        "design_version": design_version,
        "feature_set_version": feature_set_version,
        "price_adjustment_semantics": price_adjustment_semantics,
        "price_input_identity": dict(price_input_identity),
        "recipe_identity": dict(recipe_identity),
        "target_encoding": target_encoding,
        "price_adjustment_coverage_by_trader": dict(price_adjustment_coverage_by_trader),
        "feature_contract_source": str(feature_contract_source),
        "feature_cols": list(manifest_feature_cols),
        "universe_policy": dict(manifest_universe_policy),
        "label_family_version": label_family_version,
        "training_profile_id": str(resolved_training_profile_id),
        "training_profile_source": str(training_profile_source),
        "style_fit_source_mode": str(style_fit_source_mode),
        "style_fit_shadow_version_id": str(style_fit_shadow_version_id),
        "style_fit_shadow_label_version": str(style_fit_shadow_label_version),
        "style_fit_shadow_artifact_path": str(style_fit_shadow_artifact_path),
        "style_fit_shadow_trained_at": str(style_fit_shadow_trained_at),
        "style_fit_shadow_status": str(style_fit_shadow_pending_status),
        "training_parameter_snapshot": dict(training_parameter_snapshot),
        "label_spec_overrides_by_trader": dict(normalized_label_spec_overrides_by_trader),
        "feature_scope_by_trader": dict(feature_scope_by_trader),
        "feature_scope_signature_by_trader": dict(feature_scope_signature_by_trader),
        "feature_scope_details_by_trader": dict(feature_scope_details_by_trader),
        "industry_neutral_label_by_trader": {
            str(m.get("trader_type") or ""): bool(m.get("industry_neutral_label"))
            for m in models
            if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
        },
        "scope_evidence_run_ids": list(scope_evidence_run_ids),
        "scope_decision_note": str(feature_scope_tracking.get("scope_decision_note") or ""),
        "paired_control_run_id": str(feature_scope_tracking.get("paired_control_run_id") or ""),
        "paired_control_role": str(feature_scope_tracking.get("paired_control_role") or ""),
        "dataset_stats_by_trader": ds_by_trader,
        "label_distribution_by_trader": dict(label_distribution_by_trader),
        "stock_behavior_preflight": dict(stock_behavior_preflight),
        "shared_dataset_build_reuse": dict(shared_dataset_build_reuse),
        "stock_selection_quality_summary_by_trader": dict(quality_summary_by_trader),
        "market_state_slice_diagnostics_by_trader": dict(market_state_slice_diagnostics_by_trader),
        "data_quality_alerts": list(data_quality_alerts),
        "stock_selection_quality_snapshot_path": str(quality_last_path or ""),
        "stock_selection_quality_frozen_snapshot_path": str(frozen_quality_snapshot_path or ""),
        "stock_selection_quality_history_path": str(quality_artifact_paths.get("history_path") or ""),
    }


def _build_horizon_days_by_trader(models: JsonRows) -> dict[str, int]:
    result: dict[str, int] = {}
    for model in models:
        if not isinstance(model, dict):
            continue
        trader_type = str(model.get("trader_type") or "").strip()
        horizon_days = model.get("horizon_days")
        if trader_type and horizon_days is not None:
            result[trader_type] = _int_value(horizon_days)
    return result
