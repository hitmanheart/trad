#!/usr/bin/env python3
"""
文件路径：tools/run_optuna_lgbm_research_once.py
文件名：run_optuna_lgbm_research_once.py
文件职责：
- 以 research-only 方式运行 LGBM 选股训练参数搜索，当前只接 `config/lgbm_optuna_research_config.json::param_space.ranker_train_config`；
- 每个 trial 复用现有 LGBM 训练/质量证据主链，但把运行态隔离到 `runtime_data/experiments/optuna_lgbm/...`；
- 产出 summary / trials / manifest / history / last，供新人或新 AI 复核，不写正式 selector registry/current。
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS,
    STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
    validate_stock_selection_lgbm_formal_recipe,
)
from zservices.training.lgbm_training_runtime import _train_lgbm_ranker_models_from_ssot_daily_snapshots

_MANIFEST_VERSION = "optuna_lgbm_research_manifest_v1"
_DEFAULT_ALLOWED_KEYS = ("learning_rate", "num_leaves", "max_depth", "min_child_samples", "feature_fraction")
_DEFAULT_OBJECTIVE_MODE = "val_ndcg10_primary_v1"
_DEFAULT_SECONDARY_ACCEPTANCE_MODE = "bend_proxy_v1"
_READONLY_MINIMAL_SMOKE_EXCLUDED_GROUPS = ("stock_behavior_daily_frame",)
_READONLY_MINIMAL_SMOKE_MIN_WINDOWS = (6, 1, 1)
_LGBM_STYLE_HORIZON_PRIORITY = {
    "stable": ("20d", "10d", "60d"),
    "trend": ("20d", "10d", "60d"),
    "opportunistic": ("10d", "5d", "20d"),
    "explorer": ("20d", "10d", "60d"),
}


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_optuna_module() -> Any:
    try:
        return importlib.import_module("optuna")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "optuna_not_installed: 当前环境缺少 optuna；先安装 requirements.txt 中的 optuna>=3.0.0 再运行本工具。"
        ) from exc


def _load_optuna_config(config_path: Path) -> dict[str, Any]:
    payload = _read_json(config_path)
    if not isinstance(payload, dict):
        raise ValueError("lgbm_optuna_config_must_be_json_object")
    return payload


def _normalize_study_tag(raw: str | None) -> str:
    text = str(raw or "").strip().lower()
    if not text:
        return ""
    return re.sub(r"[^a-z0-9_.-]+", "_", text).strip("._")


def _normalize_allowed_keys(raw: str | None) -> list[str]:
    if not str(raw or "").strip():
        return list(_DEFAULT_ALLOWED_KEYS)
    out: list[str] = []
    for token in str(raw or "").split(","):
        key = str(token or "").strip()
        if key and key not in out:
            out.append(key)
    return out


def _normalize_csv_items(raw: str | None) -> list[str]:
    if not str(raw or "").strip():
        return []
    out: list[str] = []
    for token in str(raw or "").split(","):
        item = str(token or "").strip()
        if item and item not in out:
            out.append(item)
    return out


def _object_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _apply_smoke_profile(
    *,
    smoke_profile: str,
    excluded_feature_groups: list[str],
    excluded_features: list[str],
    train_window_months: int,
    val_window_months: int,
    test_window_months: int,
) -> tuple[list[str], list[str], int, int, int]:
    profile = str(smoke_profile or "").strip().lower()
    if not profile:
        return (
            list(excluded_feature_groups),
            list(excluded_features),
            int(train_window_months),
            int(val_window_months),
            int(test_window_months),
        )
    effective_groups = list(excluded_feature_groups)
    effective_features = list(excluded_features)
    if profile == "readonly_minimal":
        for item in _READONLY_MINIMAL_SMOKE_EXCLUDED_GROUPS:
            if item not in effective_groups:
                effective_groups.append(item)
        min_train, min_val, min_test = _READONLY_MINIMAL_SMOKE_MIN_WINDOWS
        return (
            effective_groups,
            effective_features,
            max(int(train_window_months), int(min_train)),
            max(int(val_window_months), int(min_val)),
            max(int(test_window_months), int(min_test)),
        )
    raise ValueError(f"unsupported_smoke_profile:{smoke_profile}")


def _resolve_param_specs(
    config_payload: dict[str, Any],
    *,
    section: str,
    allowed_keys: list[str],
) -> dict[str, dict[str, Any]]:
    param_space_raw = config_payload.get("param_space")
    param_space = param_space_raw if isinstance(param_space_raw, dict) else {}
    section_payload_raw = param_space.get(section)
    section_payload = section_payload_raw if isinstance(section_payload_raw, dict) else {}
    if not section_payload:
        raise ValueError(f"missing_param_space_section:{section}")
    specs: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for key in allowed_keys:
        node = section_payload.get(key)
        if not isinstance(node, dict):
            missing.append(key)
            continue
        specs[str(key)] = dict(node)
    if missing:
        raise ValueError(f"missing_allowed_param_specs:{','.join(missing)}")
    return specs


def _suggest_value(trial: Any, name: str, spec: dict[str, Any]) -> Any:
    kind = str(spec.get("type") or "").strip().lower()
    if kind == "int":
        int_low = int(spec["low"])
        int_high = int(spec["high"])
        int_step = int(spec.get("step") or 1)
        return int(trial.suggest_int(name, int_low, int_high, step=int_step))
    if kind == "float":
        float_low = float(spec["low"])
        float_high = float(spec["high"])
        log = bool(spec.get("log", False))
        float_step = spec.get("step")
        if float_step is None:
            return float(trial.suggest_float(name, float_low, float_high, log=log))
        return float(trial.suggest_float(name, float_low, float_high, step=float(float_step), log=log))
    if kind == "categorical":
        values = list(spec.get("values") or [])
        if not values:
            raise ValueError(f"categorical_values_required:{name}")
        return trial.suggest_categorical(name, values)
    raise ValueError(f"unsupported_param_type:{name}:{kind}")


def _build_trial_runtime_root(experiment_root: Path, trial_number: int) -> Path:
    return experiment_root / "trial_runtime" / f"trial_{int(trial_number):03d}" / "runtime_data"


def _extract_future_diag_metric(
    split_payload: dict[str, Any] | None,
    horizon_key: str,
    metric_key: str = "future_excess_return_vs_equal_weight_mean",
) -> float | None:
    payload = dict(split_payload or {})
    horizon_payload_raw = payload.get(horizon_key)
    horizon_payload = horizon_payload_raw if isinstance(horizon_payload_raw, dict) else {}
    value = horizon_payload.get(metric_key)
    return float(value) if isinstance(value, (int, float)) else None


def _build_secondary_acceptance_snapshot(
    *,
    result: dict[str, Any],
    trader_types: list[str],
    secondary_acceptance_mode: str,
) -> dict[str, Any]:
    normalized_mode = str(secondary_acceptance_mode or _DEFAULT_SECONDARY_ACCEPTANCE_MODE).strip().lower() or _DEFAULT_SECONDARY_ACCEPTANCE_MODE
    if normalized_mode != "bend_proxy_v1":
        raise ValueError(f"unsupported_secondary_acceptance_mode:{secondary_acceptance_mode}")
    models = [item for item in list(result.get("models") or []) if isinstance(item, dict) and bool(item.get("success"))]
    selected = [str(x).strip().lower() for x in list(trader_types or []) if str(x).strip()]
    if not selected:
        selected = [str(item.get("trader_type") or "").strip().lower() for item in models if str(item.get("trader_type") or "").strip()]
    per_trader: dict[str, Any] = {}
    primary_values: list[float] = []
    support_positive = 0
    support_available = 0
    for trader_type in selected:
        matched = next(
            (
                item for item in models
                if str(item.get("trader_type") or "").strip().lower() == trader_type
            ),
            None,
        )
        if not isinstance(matched, dict):
            continue
        future_diag_raw = matched.get("future_return_diagnostics")
        future_diag = future_diag_raw if isinstance(future_diag_raw, dict) else {}
        val_payload_raw = future_diag.get("val")
        val_payload = val_payload_raw if isinstance(val_payload_raw, dict) else {}
        priorities = tuple(_LGBM_STYLE_HORIZON_PRIORITY.get(trader_type, ("20d", "10d", "60d")))
        primary_key = str(priorities[0])
        support_keys = [str(x) for x in priorities[1:]]
        primary_metric = _extract_future_diag_metric(val_payload, primary_key)
        if isinstance(primary_metric, (int, float)):
            primary_values.append(float(primary_metric))
        support_rows: list[dict[str, Any]] = []
        for support_key in support_keys:
            support_metric = _extract_future_diag_metric(val_payload, support_key)
            if isinstance(support_metric, (int, float)):
                support_available += 1
                if float(support_metric) > 0.0:
                    support_positive += 1
            support_rows.append(
                {
                    "horizon_key": support_key,
                    "future_excess_return_vs_equal_weight_mean": support_metric,
                }
            )
        status = "primary_anchor_missing"
        if isinstance(primary_metric, (int, float)):
            status = "primary_anchor_positive" if float(primary_metric) > 0.0 else "primary_anchor_non_positive"
        per_trader[trader_type] = {
            "primary_style_anchor": primary_key,
            "primary_anchor_metric": primary_metric,
            "support_horizons": support_rows,
            "status": status,
        }
    overall_primary_mean = float(sum(primary_values) / len(primary_values)) if primary_values else None
    overall_status = "primary_anchor_missing"
    if isinstance(overall_primary_mean, float):
        overall_status = "primary_anchor_positive" if overall_primary_mean > 0.0 else "primary_anchor_non_positive"
    return {
        "mode": normalized_mode,
        "primary_anchor_metric_name": "future_excess_return_vs_equal_weight_mean",
        "overall_primary_anchor_mean": overall_primary_mean,
        "support_positive_count": int(support_positive),
        "support_available_count": int(support_available),
        "status": overall_status,
        "per_trader": per_trader,
    }


def _extract_objective_snapshot(
    *,
    result: dict[str, Any],
    trader_types: list[str],
    objective_mode: str,
    secondary_acceptance_mode: str,
) -> dict[str, Any]:
    models = [item for item in list(result.get("models") or []) if isinstance(item, dict) and bool(item.get("success"))]
    ranked_by_trader: dict[str, float] = {}
    for item in models:
        trader_type = str(item.get("trader_type") or "").strip().lower()
        ranking_metrics_raw = item.get("ranking_metrics")
        ranking_metrics = ranking_metrics_raw if isinstance(ranking_metrics_raw, dict) else {}
        score = ranking_metrics.get("val_ndcg@10")
        if trader_type and isinstance(score, (int, float)):
            ranked_by_trader[trader_type] = float(score)
    selected_scores = [ranked_by_trader[tt] for tt in trader_types if tt in ranked_by_trader]
    if not selected_scores and ranked_by_trader:
        selected_scores = list(ranked_by_trader.values())
    normalized_objective_mode = str(objective_mode or _DEFAULT_OBJECTIVE_MODE).strip().lower() or _DEFAULT_OBJECTIVE_MODE
    if normalized_objective_mode != "val_ndcg10_primary_v1":
        raise ValueError(f"unsupported_objective_mode:{objective_mode}")
    if not selected_scores:
        raise RuntimeError("objective_metric_missing:val_ndcg@10")
    objective_value = float(sum(selected_scores) / max(1, len(selected_scores)))
    secondary_acceptance = _build_secondary_acceptance_snapshot(
        result=result,
        trader_types=list(trader_types),
        secondary_acceptance_mode=str(secondary_acceptance_mode),
    )
    return {
        "objective_value": objective_value,
        "objective_source": "models[].ranking_metrics.val_ndcg@10_mean",
        "objective_mode": normalized_objective_mode,
        "per_trader_val_ndcg10": dict(ranked_by_trader),
        "stock_selection_quality_summary_by_trader": dict(result.get("stock_selection_quality_summary_by_trader") or {}),
        "secondary_acceptance": secondary_acceptance,
    }


def run_optuna_lgbm_research_once(
    *,
    config_path: Path,
    base_runtime_root: Path,
    trader_types: list[str],
    as_of_date: str,
    section: str,
    allowed_keys: list[str],
    n_trials: int,
    timeout_sec: int | None,
    train_window_months: int,
    val_window_months: int,
    test_window_months: int,
    sample_time_decay_enabled: bool,
    sample_time_decay_half_life_days: int,
    sample_time_decay_weight_min: float,
    sample_time_decay_weight_max: float,
    market_state_weight_enabled: bool,
    market_state_weight_profile: str,
    new_feature_coverage_gate_mode: str,
    excluded_feature_groups: list[str] | None,
    excluded_features: list[str] | None,
    smoke_profile: str = "",
    objective_mode: str = _DEFAULT_OBJECTIVE_MODE,
    secondary_acceptance_mode: str = _DEFAULT_SECONDARY_ACCEPTANCE_MODE,
    study_tag: str = "",
    write_last_pointer: bool = True,
) -> dict[str, Any]:
    recipe_deviation = validate_stock_selection_lgbm_formal_recipe(
        {
            "train_window_months": int(train_window_months),
            "val_window_months": int(val_window_months),
            "test_window_months": int(test_window_months),
            "feature_warmup_trading_days": 80,
            "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
        }
    )
    if recipe_deviation:
        raise ValueError(recipe_deviation)
    config_payload = _load_optuna_config(config_path)
    param_specs = _resolve_param_specs(config_payload, section=section, allowed_keys=allowed_keys)
    hpo_settings_raw = config_payload.get("hpo_settings")
    hpo_settings = hpo_settings_raw if isinstance(hpo_settings_raw, dict) else {}
    direction = str(hpo_settings.get("direction") or "maximize").strip().lower()
    if direction not in {"maximize", "minimize"}:
        raise ValueError(f"unsupported_direction:{direction}")
    normalized_objective_mode = str(objective_mode or _DEFAULT_OBJECTIVE_MODE).strip().lower() or _DEFAULT_OBJECTIVE_MODE
    normalized_secondary_acceptance_mode = (
        str(secondary_acceptance_mode or _DEFAULT_SECONDARY_ACCEPTANCE_MODE).strip().lower() or _DEFAULT_SECONDARY_ACCEPTANCE_MODE
    )
    (
        effective_excluded_feature_groups,
        effective_excluded_features,
        effective_train_window_months,
        effective_val_window_months,
        effective_test_window_months,
    ) = _apply_smoke_profile(
        smoke_profile=str(smoke_profile or ""),
        excluded_feature_groups=list(excluded_feature_groups or []),
        excluded_features=list(excluded_features or []),
        train_window_months=int(train_window_months),
        val_window_months=int(val_window_months),
        test_window_months=int(test_window_months),
    )

    study_ts = datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
    normalized_study_tag = _normalize_study_tag(study_tag)
    trader_scope = "_".join(list(trader_types or ["stable"]))
    study_prefix = f"optuna_lgbm_{trader_scope}"
    if normalized_study_tag:
        study_prefix = f"{study_prefix}_{normalized_study_tag}"
    study_id = f"{study_prefix}_{study_ts}"
    experiment_root = base_runtime_root / "experiments" / "optuna_lgbm" / study_id
    report_root = _REPO_ROOT / "reports" / "research" / "optuna_lgbm" / study_id
    storage_path = experiment_root / "study.sqlite3"
    trials_path = experiment_root / "trials.json"
    summary_path = experiment_root / "summary.json"
    manifest_path = experiment_root / "manifest.json"
    history_path = base_runtime_root / "experiments" / "optuna_lgbm" / "history" / f"{study_id}.json"
    last_path = base_runtime_root / "experiments" / "optuna_lgbm" / "optuna_lgbm_research_last.json"
    report_summary_path = report_root / "summary.json"

    experiment_root.mkdir(parents=True, exist_ok=True)

    optuna = _load_optuna_module()
    storage_uri = f"sqlite:///{storage_path.resolve().as_posix()}"
    study = optuna.create_study(
        study_name=study_id,
        direction=direction,
        storage=storage_uri,
        load_if_exists=False,
    )

    trial_records: list[dict[str, Any]] = []

    def _objective(trial: Any) -> float:
        overrides = {key: _suggest_value(trial, key, spec) for key, spec in param_specs.items()}
        trial_number = int(getattr(trial, "number", 0) or 0)
        trial_runtime_root = _build_trial_runtime_root(experiment_root, trial_number)
        trial_runtime_root.mkdir(parents=True, exist_ok=True)
        trial_model_root = trial_runtime_root.parent / "models"
        trial_model_root.mkdir(parents=True, exist_ok=True)
        job_id = f"{study_id}__trial_{trial_number:03d}"

        previous_behavior_root = os.environ.get("TRAD_STOCK_BEHAVIOR_DERIVED_ROOT")
        os.environ["TRAD_STOCK_BEHAVIOR_DERIVED_ROOT"] = str(trial_runtime_root / "derived")
        try:
            result = _train_lgbm_ranker_models_from_ssot_daily_snapshots(
                runtime_dir=trial_runtime_root,
                model_dir=trial_model_root,
            as_of_date=str(as_of_date),
            job_id=job_id,
            trader_types=list(trader_types),
            train_window_months=int(effective_train_window_months),
            val_window_months=int(effective_val_window_months),
            test_window_months=int(effective_test_window_months),
            sample_time_decay_enabled=bool(sample_time_decay_enabled),
            sample_time_decay_half_life_days=int(sample_time_decay_half_life_days),
            sample_time_decay_weight_min=float(sample_time_decay_weight_min),
            sample_time_decay_weight_max=float(sample_time_decay_weight_max),
            market_state_weight_enabled=bool(market_state_weight_enabled),
            market_state_weight_profile=str(market_state_weight_profile or ""),
            training_profile_id=STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
            new_feature_coverage_gate_mode=str(new_feature_coverage_gate_mode or "strict"),
            excluded_feature_groups=list(effective_excluded_feature_groups),
            excluded_features=list(effective_excluded_features),
                lgbm_ranker_overrides=dict(overrides),
            )
        finally:
            if previous_behavior_root is None:
                os.environ.pop("TRAD_STOCK_BEHAVIOR_DERIVED_ROOT", None)
            else:
                os.environ["TRAD_STOCK_BEHAVIOR_DERIVED_ROOT"] = previous_behavior_root
        if not bool(result.get("success")):
            trial_records.append(
                {
                    "trial_number": trial_number,
                    "status": "failed",
                    "params": dict(overrides),
                    "error": str(result.get("error") or "training_failed"),
                    "runtime_dir": _normalize_path(trial_runtime_root),
                }
            )
            raise RuntimeError(str(result.get("error") or "training_failed"))

        snapshot = _extract_objective_snapshot(
            result=result,
            trader_types=list(trader_types),
            objective_mode=str(normalized_objective_mode),
            secondary_acceptance_mode=str(normalized_secondary_acceptance_mode),
        )
        trial_record = {
            "trial_number": trial_number,
            "status": "completed",
            "params_requested": dict(overrides),
            "objective_value": float(snapshot["objective_value"]),
            "objective_source": str(snapshot["objective_source"]),
            "objective_mode": str(snapshot.get("objective_mode") or normalized_objective_mode),
            "secondary_acceptance_mode": str(normalized_secondary_acceptance_mode),
            "per_trader_val_ndcg10": dict(snapshot.get("per_trader_val_ndcg10") or {}),
            "secondary_acceptance": dict(snapshot.get("secondary_acceptance") or {}),
            "training_profile_id": str(result.get("training_profile_id") or ""),
            "training_profile_source": str(result.get("training_profile_source") or ""),
            "manifest_path": str(result.get("manifest_path") or ""),
            "runtime_dir": _normalize_path(trial_runtime_root),
            "model_paths": {
                str(item.get("trader_type") or ""): str(item.get("model_path") or "")
                for item in _object_list(result.get("models"))
                if isinstance(item, dict) and str(item.get("trader_type") or "").strip()
            },
        }
        trial_records.append(trial_record)
        return float(snapshot["objective_value"])

    optimize_kwargs: dict[str, Any] = {"n_trials": int(n_trials)}
    if timeout_sec is not None and int(timeout_sec) > 0:
        optimize_kwargs["timeout"] = int(timeout_sec)
    caught_error: str | None = None
    try:
        study.optimize(_objective, **optimize_kwargs)
    except Exception as exc:  # pragma: no cover
        caught_error = str(exc)

    completed_trials = [item for item in trial_records if str(item.get("status") or "") == "completed"]
    failed_trials = [item for item in trial_records if str(item.get("status") or "") == "failed"]
    best_trial_record = max(completed_trials, key=lambda item: float(item.get("objective_value") or float("-inf"))) if completed_trials else None
    best_params = dict(best_trial_record.get("params_requested") or {}) if best_trial_record is not None else {}
    best_value = None
    if best_trial_record is not None:
        best_value_raw = best_trial_record.get("objective_value")
        if isinstance(best_value_raw, (int, float)):
            best_value = float(best_value_raw)

    summary = {
        "schema_version": _MANIFEST_VERSION,
        "status": "completed" if completed_trials else "failed",
        "generated_at_utc": _utc_now_iso(),
        "study_id": str(study_id),
        "trader_types": list(trader_types),
        "as_of_date": str(as_of_date),
        "direction": str(direction),
        "param_section": str(section),
        "allowed_keys": list(param_specs.keys()),
        "objective_mode": str(normalized_objective_mode),
        "secondary_acceptance_mode": str(normalized_secondary_acceptance_mode),
        "smoke_profile": str(smoke_profile or ""),
        "study_tag": str(normalized_study_tag),
        "write_last_pointer": bool(write_last_pointer),
        "excluded_feature_groups": list(effective_excluded_feature_groups),
        "excluded_features": list(effective_excluded_features),
        "n_trials_requested": int(n_trials),
        "timeout_sec": int(timeout_sec) if timeout_sec is not None else None,
        "train_window_months": int(effective_train_window_months),
        "val_window_months": int(effective_val_window_months),
        "test_window_months": int(effective_test_window_months),
        "completed_trial_count": int(len(completed_trials)),
        "failed_trial_count": int(len(failed_trials)),
        "best_trial": dict(best_trial_record or {}),
        "best_params": best_params,
        "best_value": best_value,
        "caught_error": str(caught_error or ""),
        "artifacts": {
            "experiment_root": _normalize_path(experiment_root),
            "study_storage_path": _normalize_path(storage_path),
            "manifest_path": _normalize_path(manifest_path),
            "summary_path": _normalize_path(summary_path),
            "trials_path": _normalize_path(trials_path),
            "history_path": _normalize_path(history_path),
            "last_path": _normalize_path(last_path),
            "report_summary_path": _normalize_path(report_summary_path),
        },
        "trials": list(trial_records),
    }

    manifest_payload = {
        "schema_version": _MANIFEST_VERSION,
        "status": str(summary["status"]),
        "generated_at_utc": str(summary["generated_at_utc"]),
        "study_id": str(study_id),
        "trader_types": list(trader_types),
        "as_of_date": str(as_of_date),
        "direction": str(direction),
        "param_section": str(section),
        "allowed_keys": list(param_specs.keys()),
        "objective_mode": str(normalized_objective_mode),
        "secondary_acceptance_mode": str(normalized_secondary_acceptance_mode),
        "smoke_profile": str(smoke_profile or ""),
        "study_tag": str(normalized_study_tag),
        "write_last_pointer": bool(write_last_pointer),
        "excluded_feature_groups": list(effective_excluded_feature_groups),
        "excluded_features": list(effective_excluded_features),
        "train_window_months": int(effective_train_window_months),
        "val_window_months": int(effective_val_window_months),
        "test_window_months": int(effective_test_window_months),
        "best_trial": dict(best_trial_record or {}),
        "best_params": dict(best_params),
        "best_value": best_value,
        "trial_count": int(len(trial_records)),
        "completed_trial_count": int(len(completed_trials)),
        "failed_trial_count": int(len(failed_trials)),
        "study_storage_path": _normalize_path(storage_path),
        "summary_path": _normalize_path(summary_path),
        "trials_path": _normalize_path(trials_path),
        "history_path": _normalize_path(history_path),
        "last_path": _normalize_path(last_path),
        "report_summary_path": _normalize_path(report_summary_path),
        "notes": [
            "research_only",
            "isolated_runtime_root_per_trial",
            "must_not_write_formal_selector_registry",
        ],
    }

    _write_json(trials_path, list(trial_records))
    _write_json(summary_path, summary)
    _write_json(manifest_path, manifest_payload)
    _write_json(report_summary_path, summary)
    _write_json(history_path, summary)
    if bool(write_last_pointer):
        _write_json(last_path, summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="运行 LGBM research-only 参数搜索（当前只接 Ranker 训练域参数）")
    parser.add_argument("--as-of-date", default=str(date.today().isoformat()), help="默认今天")
    parser.add_argument("--trader-types", default="stable", help="逗号分隔：stable,trend,opportunistic,explorer")
    parser.add_argument(
        "--optuna-config",
        default=str((_REPO_ROOT / "config" / "lgbm_optuna_research_config.json").as_posix()),
        help="默认读取 config/lgbm_optuna_research_config.json",
    )
    parser.add_argument("--param-section", default="ranker_train_config", help="当前默认 ranker_train_config")
    parser.add_argument(
        "--allowed-keys",
        default="learning_rate,num_leaves,max_depth,min_child_samples,feature_fraction",
        help="默认只开放 LGBMRanker 训练域关键参数",
    )
    parser.add_argument("--n-trials", type=int, default=3, help="默认跑 3 个 research-only trial")
    parser.add_argument("--timeout-sec", type=int, default=0, help="可选 study timeout，0 表示不限制")
    parser.add_argument("--runtime-root", default=str((_REPO_ROOT / "runtime_data").as_posix()), help="基础 runtime root；research 产物写到其 experiments/optuna_lgbm 下")
    parser.add_argument("--train-window-months", type=int, default=int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS), help="固定为 6")
    parser.add_argument("--val-window-months", type=int, default=int(STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS), help="固定为 1")
    parser.add_argument("--test-window-months", type=int, default=int(STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS), help="固定为 1")
    parser.add_argument("--sample-time-decay-enabled", type=str, default="true", help="true/false")
    parser.add_argument(
        "--sample-time-decay-half-life-days",
        type=int,
        default=int(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS),
        help="固定为 42",
    )
    parser.add_argument("--sample-time-decay-weight-min", type=float, default=0.5)
    parser.add_argument("--sample-time-decay-weight-max", type=float, default=1.0)
    parser.add_argument("--market-state-weight-enabled", type=str, default="true", help="true/false")
    parser.add_argument("--market-state-weight-profile", type=str, default="soft_v1")
    parser.add_argument("--new-feature-coverage-gate-mode", type=str, default="strict")
    parser.add_argument(
        "--objective-mode",
        type=str,
        default=_DEFAULT_OBJECTIVE_MODE,
        help="research-only 主 objective；当前默认 val_ndcg10_primary_v1",
    )
    parser.add_argument(
        "--secondary-acceptance-mode",
        type=str,
        default=_DEFAULT_SECONDARY_ACCEPTANCE_MODE,
        help="research-only 二级验收；bend_proxy_v1 会按 trader 风格优先看 20d/10d 业务锚点代理值",
    )
    parser.add_argument(
        "--smoke-profile",
        type=str,
        default="",
        help="可选 smoke profile；readonly_minimal 会排除 stock_behavior_daily_frame，并把窗口抬到最小可用的 7/2/1，适合只读容器做最小真实 smoke",
    )
    parser.add_argument("--study-tag", default="", help="可选 study tag；会写入 study_id，方便隔离正式研究目录")
    parser.add_argument("--skip-last-pointer", action="store_true", help="只写本次 study 目录与 history，不覆盖 experiments/optuna_lgbm/optuna_lgbm_research_last.json")
    parser.add_argument("--excluded-feature-groups", type=str, default="", help="可选，逗号分隔")
    parser.add_argument("--excluded-features", type=str, default="", help="可选，逗号分隔")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    trader_types = [str(item).strip().lower() for item in str(args.trader_types or "").split(",") if str(item).strip()]
    summary = run_optuna_lgbm_research_once(
        config_path=Path(str(args.optuna_config)).resolve(),
        base_runtime_root=Path(str(args.runtime_root)).resolve(),
        trader_types=trader_types or ["stable"],
        as_of_date=str(args.as_of_date).strip() or str(date.today().isoformat()),
        section=str(args.param_section).strip(),
        allowed_keys=_normalize_allowed_keys(args.allowed_keys),
        n_trials=max(1, int(args.n_trials)),
        timeout_sec=(int(args.timeout_sec) if int(args.timeout_sec) > 0 else None),
        train_window_months=max(1, int(args.train_window_months)),
        val_window_months=max(1, int(args.val_window_months)),
        test_window_months=max(1, int(args.test_window_months)),
        sample_time_decay_enabled=str(args.sample_time_decay_enabled or "true").strip().lower() not in {"0", "false", "no", "off"},
        sample_time_decay_half_life_days=max(1, int(args.sample_time_decay_half_life_days)),
        sample_time_decay_weight_min=float(args.sample_time_decay_weight_min),
        sample_time_decay_weight_max=float(args.sample_time_decay_weight_max),
        market_state_weight_enabled=str(args.market_state_weight_enabled or "true").strip().lower() not in {"0", "false", "no", "off"},
        market_state_weight_profile=str(args.market_state_weight_profile or "").strip() or "soft_v1",
        new_feature_coverage_gate_mode=str(args.new_feature_coverage_gate_mode or "strict"),
        excluded_feature_groups=_normalize_csv_items(args.excluded_feature_groups),
        excluded_features=_normalize_csv_items(args.excluded_features),
        smoke_profile=str(args.smoke_profile or "").strip(),
        objective_mode=str(args.objective_mode or _DEFAULT_OBJECTIVE_MODE).strip() or _DEFAULT_OBJECTIVE_MODE,
        secondary_acceptance_mode=(
            str(args.secondary_acceptance_mode or _DEFAULT_SECONDARY_ACCEPTANCE_MODE).strip()
            or _DEFAULT_SECONDARY_ACCEPTANCE_MODE
        ),
        study_tag=str(args.study_tag or ""),
        write_last_pointer=not bool(args.skip_last_pointer),
    )
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"status: {summary.get('status')}")
        print(f"study_id: {summary.get('study_id')}")
        print(f"best_value: {summary.get('best_value')}")
        print(f"best_params: {json.dumps(summary.get('best_params') or {}, ensure_ascii=False)}")
        print(f"summary_path: {((summary.get('artifacts') or {}).get('summary_path') if isinstance(summary.get('artifacts'), dict) else '')}")
    return 0 if str(summary.get("status") or "") == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
