"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_lgbm_weekly_training.py
文件名：scheduler_training_mixin_lgbm_weekly_training.py
文件职责：
- 提供周度股性补缺任务与正式 LGBM 周训任务的调度执行薄封装；
- 复用现有 stock_behavior runtime 与 LGBM 训练 runtime，避免新增脑裂训练链路。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Protocol, runtime_checkable

from config.path_manager import get_path_manager
from zinfra.logging import get_logger

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

JsonDict = dict[str, object]
JsonList = list[object]


@runtime_checkable
class _Closeable(Protocol):
    def close(self) -> object: ...

LGBM_WEEKLY_ASSET_INDEX_RECONCILE_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
    RuntimeError,
)
LGBM_WEEKLY_SHADOW_MANIFEST_UPDATE_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)
LGBM_WEEKLY_PREPARE_TASK_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)
LGBM_WEEKLY_TRAINING_TASK_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)


def _list_stock_daily_snapshot_days(*, daily_dir: Path) -> list[str]:
    days: list[str] = []
    for path in daily_dir.glob("*_stock_daily.csv"):
        stem = path.stem
        prefix = stem.split("_", 1)[0]
        if len(prefix) == 8 and prefix.isdigit():
            days.append(prefix)
    return sorted(set(days))


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: object) -> JsonList:
    return list(value) if isinstance(value, list) else []


def _int_metadata_or_default(value: object, default: int) -> int:
    """保留 scheduler metadata 的既有数值转换和失败语义。"""
    candidate = value or default
    if isinstance(candidate, (int, float, str, bytes, bytearray)):
        return int(candidate)
    raise TypeError(f"metadata value cannot be converted to int: {type(candidate).__name__}")


def _resolve_latest_snapshot_window(*, lookback_trading_days: int) -> tuple[str, str, list[str]]:
    pm = get_path_manager()
    daily_dir = pm.get_trad_data_root() / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    snapshot_days = _list_stock_daily_snapshot_days(daily_dir=daily_dir)
    if not snapshot_days:
        raise RuntimeError("stock_daily_snapshot_missing")
    lookback = max(int(lookback_trading_days), 1)
    selected_days = snapshot_days[-lookback:]
    return selected_days[0], selected_days[-1], selected_days


def _to_iso_date(yyyymmdd: str) -> str:
    return datetime.strptime(str(yyyymmdd), "%Y%m%d").date().isoformat()


def _load_incumbent_training_recipe(*, runtime_dir: Path, registry_current: JsonDict) -> JsonDict:
    metadata = _as_dict(registry_current.get("metadata"))
    manifest_path = str(metadata.get("manifest_path") or "").strip()
    if manifest_path.startswith("/app/runtime_data/"):
        manifest_path = str(runtime_dir / manifest_path.removeprefix("/app/runtime_data/"))
    if not manifest_path:
        return {}
    try:
        with Path(manifest_path).open("r", encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return {}
    if not isinstance(manifest, dict):
        return {}
    snapshot = manifest.get("training_parameter_snapshot")
    if not isinstance(snapshot, dict):
        return {}
    recipe: JsonDict = dict(snapshot)
    recipe["risk_adjusted_label"] = bool(manifest.get("risk_adjusted_label", False))
    recipe["risk_adjusted_epsilon"] = manifest.get("risk_adjusted_epsilon", 0.005)
    recipe["industry_neutral_label"] = bool(manifest.get("industry_neutral_label", True))
    return recipe


def _reconcile_trad_data_asset_index_best_effort() -> JsonDict:
    try:
        from zservices.data.trad_data_asset_index.index_service import (
            get_trad_data_asset_index_collection,
            reconcile_trad_data_asset_index,
        )

        pm = get_path_manager()
        client, collection = get_trad_data_asset_index_collection(server_selection_timeout_ms=1000)
        try:
            result = reconcile_trad_data_asset_index(
                collection=collection,
                unified_root=pm.get_trad_data_root() / "unified",
                include_raw=True,
                include_derived=True,
            )
        finally:
            if isinstance(client, _Closeable):
                client.close()
        return dict(result)
    except LGBM_WEEKLY_ASSET_INDEX_RECONCILE_EXCEPTIONS as exc:  # pragma: no cover - best-effort
        return {
            "status": "skipped",
            "error": f"{type(exc).__name__}:{exc}",
            "source_of_truth": "trad_data_unified_files",
            "formal_consumer_changed": False,
        }


def _execute_stock_behavior_weekly_prepare(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    try:
        from zservices.data.stock_behavior_runtime import ensure_stock_behavior_range_ready

        lookback_trading_days = _int_metadata_or_default(
            task.metadata.get("lookback_trading_days"), 14
        )
        start_ymd, end_ymd, selected_days = _resolve_latest_snapshot_window(
            lookback_trading_days=lookback_trading_days
        )
        prep = ensure_stock_behavior_range_ready(
            start_date=str(start_ymd),
            end_date=str(end_ymd),
            allow_refresh=True,
            refresh_reason="weekly_lgbm_stock_behavior_prepare",
        )
        prep_meta: JsonDict = dict(prep)
        prep_meta.update(
            {
                "latest_trade_date": str(end_ymd),
                "latest_trade_date_iso": _to_iso_date(str(end_ymd)),
                "prepared_start_date": str(start_ymd),
                "prepared_end_date": str(end_ymd),
                "selected_trade_days": int(len(selected_days)),
                "lookback_trading_days": int(lookback_trading_days),
            }
        )
        task.metadata["stock_behavior_weekly_prepare"] = prep_meta
        if not bool(prep_meta.get("success")):
            task.error_message = (
                f"stock_behavior_weekly_prepare_failed:"
                f"status={prep_meta.get('status') or 'unknown'};"
                f"missing_days={prep_meta.get('missing_days') or 0}"
            )
            logger.error("[%s] %s", trace_id, task.error_message)
            return False
        # The refreshed stock-behavior writer already performs a targeted
        # asset-index upsert. A full unified-root reconcile is diagnostic-only
        # and can block the training DAG on slow mounted storage.
        task.metadata["trad_data_asset_index_reconcile"] = {
            "status": "skipped_not_required",
            "reason": "stock_behavior_ready_and_targeted_index_upsert_owned_by_writer",
            "source_of_truth": "stock_behavior_range_ready",
            "formal_consumer_changed": False,
        }
        logger.info(
            "[%s] stock_behavior_weekly_prepare 完成: %s~%s refreshed=%s missing=%s",
            trace_id,
            start_ymd,
            end_ymd,
            prep_meta.get("refreshed_days") or 0,
            prep_meta.get("missing_days") or 0,
        )
        return True
    except LGBM_WEEKLY_PREPARE_TASK_EXCEPTIONS as exc:  # pragma: no cover - defensive
        logger.error("[%s] stock_behavior_weekly_prepare 执行失败: %s", trace_id, exc, exc_info=True)
        task.error_message = str(exc)
        return False


def _execute_lgbm_weekly_training(self: object, task: DataUpdateTask, trace_id: str) -> bool:
    try:
        from zservices.trading.stock_selector_auto_promotion_service import (
            REQUIRED_TRADERS,
            auto_promote_stock_selector_manifest,
        )
        from zservices.trading.stock_selector_config_registry import get_stock_selector_config_registry
        from zservices.training.lgbm_training_runtime import (
            _build_lgbm_ranker_formal_context,
            _new_lgbm_job_id,
            _train_lgbm_ranker_models_from_ssot_daily_snapshots,
            build_prequential_weekly_oos_evidence,
        )
        from zservices.training.style_fit_shadow_training_service import (
            train_style_fit_shadow_supervised,
            update_selector_manifest_style_fit_shadow_metadata,
        )

        pm = get_path_manager()
        runtime_dir = pm.get_runtime_dir()
        model_dir = pm.get_model_dir()
        _start_ymd, end_ymd, _selected_days = _resolve_latest_snapshot_window(
            lookback_trading_days=_int_metadata_or_default(
                task.metadata.get("lookback_trading_days"), 1
            )
        )
        requested_as_of_date = str(task.metadata.get("as_of_date") or "").strip()
        as_of_date = _to_iso_date(str(end_ymd))
        job_id = str(task.metadata.get("job_id") or "").strip() or (
            f"weekly_lgbm__{task.task_id}__{_new_lgbm_job_id()}"
        )
        trader_types = task.metadata.get("trader_types")
        trader_list = (
            [str(x).strip().lower() for x in trader_types if str(x).strip()]
            if isinstance(trader_types, list)
            else None
        )
        requested_trader_scope = sorted(trader_list) if trader_list else list(REQUIRED_TRADERS)
        is_full_formal_scope = sorted(requested_trader_scope) == sorted(REQUIRED_TRADERS)
        prequential_oos_evidence: JsonDict | None = None
        candidate_recipe: JsonDict = {
            "risk_adjusted_label": bool(task.metadata.get("risk_adjusted_label", True)),
            "industry_neutral_label": bool(task.metadata.get("industry_neutral_label", True)),
            "train_window_months": 6,
            "val_window_months": 1,
            "test_window_months": 1,
            "sample_time_decay_half_life_days": 42,
            "deployment_refit_all_mature_splits": True,
        }
        explicit_recipe = task.metadata.get("lgbm_recipe")
        if isinstance(explicit_recipe, dict):
            candidate_recipe.update(dict(explicit_recipe))
        if is_full_formal_scope:
            registry = get_stock_selector_config_registry(bootstrap=True)
            current_registry = registry.get_current("global") or {}
            incumbent_recipe = _load_incumbent_training_recipe(
                runtime_dir=runtime_dir,
                registry_current=_as_dict(current_registry),
            )
            formal_context = _build_lgbm_ranker_formal_context()
            trader_horizons = _as_dict(formal_context.get("trader_horizon_days"))
            label_lookahead = int(formal_context.get("entry_delay_days") or 1) + max(
                [_int_metadata_or_default(trader_horizons.get(trader), 1) for trader in requested_trader_scope],
                default=1,
            )
            daily_dir = pm.get_trad_data_root() / "unified" / "raw" / "stock" / "stock_daily" / "daily"
            prequential_oos_evidence = build_prequential_weekly_oos_evidence(
                runtime_dir=runtime_dir,
                model_dir=model_dir,
                evidence_id=f"{job_id}__prequential_oos",
                trading_days=_list_stock_daily_snapshot_days(daily_dir=daily_dir),
                label_lookahead_trading_days=int(label_lookahead),
                candidate_recipe=candidate_recipe,
                incumbent_recipe=incumbent_recipe,
                trader_types=requested_trader_scope,
                max_date_yyyymmdd=str(end_ymd),
            )
            if str(prequential_oos_evidence.get("status") or "") != "passed":
                task.metadata["lgbm_weekly_training"] = {
                    "success": False,
                    "job_id": str(job_id),
                    "as_of_date": str(as_of_date),
                    "prequential_oos_evidence": dict(prequential_oos_evidence),
                    "status": "blocked_before_deployment_training",
                }
                task.error_message = str(prequential_oos_evidence.get("reason") or "prequential_oos_evidence_not_passed")
                task.max_retries = 0
                task.metadata["retry_policy"] = {
                    "status": "disabled",
                    "reason": "prequential_oos_evidence_not_passed",
                }
                logger.error("[%s] LGBM 周训未通过预序 OOS: %s", trace_id, task.error_message)
                return False
        result = _train_lgbm_ranker_models_from_ssot_daily_snapshots(
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            as_of_date=as_of_date,
            job_id=job_id,
            trader_types=trader_list,
            **candidate_recipe,
        )
        models = _as_list(result.get("models"))
        success_trader_count = sum(1 for model in models if isinstance(model, dict) and bool(model.get("success")))
        train_meta: JsonDict = {
            "success": bool(result.get("success")),
            "error": str(result.get("error") or ""),
            "job_id": str(job_id),
            "version_id": str(result.get("version_id") or ""),
            "as_of_date": str(as_of_date),
            "requested_as_of_date": str(requested_as_of_date),
            "latest_trade_date": str(end_ymd),
            "design_version": str(result.get("design_version") or ""),
            "feature_set_version": str(result.get("feature_set_version") or ""),
            "label_family_version": str(result.get("label_family_version") or ""),
            "manifest_path": str(result.get("manifest_path") or ""),
            "style_fit_source_mode": str(result.get("style_fit_source_mode") or ""),
            "style_fit_shadow_version_id": str(result.get("style_fit_shadow_version_id") or ""),
            "style_fit_shadow_label_version": str(result.get("style_fit_shadow_label_version") or ""),
            "style_fit_shadow_artifact_path": str(result.get("style_fit_shadow_artifact_path") or ""),
            "style_fit_shadow_trained_at": str(result.get("style_fit_shadow_trained_at") or ""),
            "style_fit_shadow_status": str(result.get("style_fit_shadow_status") or ""),
            "trader_count": int(len(models)),
            "success_trader_count": int(success_trader_count),
            "stock_behavior_preflight": _as_dict(result.get("stock_behavior_preflight")),
        }
        auto_promotion_meta: JsonDict | None = None
        style_fit_shadow_maintenance: JsonDict | None = None
        full_successful_traders_ready = int(success_trader_count) >= int(len(REQUIRED_TRADERS))
        if (
            is_full_formal_scope
            and full_successful_traders_ready
            and bool(result.get("success"))
            and str(train_meta.get("manifest_path") or "").strip()
        ):
            registry = get_stock_selector_config_registry(bootstrap=True)
            current_registry = registry.get_current("global") or {}
            current_meta = _as_dict(current_registry.get("metadata"))
            shadow_result = train_style_fit_shadow_supervised(
                runtime_dir=runtime_dir,
                model_dir=model_dir,
                selector_manifest=dict(result),
                selector_version_id=str(train_meta.get("version_id") or ""),
                job_id=str(job_id),
                previous_registry_metadata=dict(current_meta or {}),
            )
            style_fit_shadow_maintenance = _as_dict(shadow_result.get("maintenance"))
            resolved_shadow_metadata = _as_dict(shadow_result.get("resolved_shadow_metadata"))
            if isinstance(resolved_shadow_metadata, dict) and resolved_shadow_metadata:
                try:
                    update_selector_manifest_style_fit_shadow_metadata(
                        manifest_path=str(train_meta.get("manifest_path") or ""),
                        shadow_metadata=resolved_shadow_metadata,
                    )
                    result.update(dict(resolved_shadow_metadata))
                    train_meta.update(dict(resolved_shadow_metadata))
                except LGBM_WEEKLY_SHADOW_MANIFEST_UPDATE_EXCEPTIONS as exc:  # pragma: no cover - defensive
                    style_fit_shadow_maintenance = {
                        **dict(style_fit_shadow_maintenance or {}),
                        "status": "supervised_shadow_manifest_update_failed",
                        "error": str(exc),
                        "formal_use_allowed": False,
                    }
        if bool(result.get("success")) and str(train_meta.get("manifest_path") or "").strip():
            if is_full_formal_scope:
                auto_promotion_meta = auto_promote_stock_selector_manifest(
                    manifest=dict(result),
                    manifest_path=str(train_meta.get("manifest_path") or ""),
                    runtime_dir=runtime_dir,
                    model_dir=model_dir,
                    env_tag="global",
                    recent_weeks=8,
                    prequential_oos_evidence=prequential_oos_evidence,
                )
            else:
                auto_promotion_meta = {
                    "status": "skipped",
                    "reason": "partial_trader_scope",
                    "requested_traders": requested_trader_scope,
                    "required_traders": list(REQUIRED_TRADERS),
                }
        if auto_promotion_meta is not None:
            train_meta["auto_promotion"] = auto_promotion_meta
        if prequential_oos_evidence is not None:
            train_meta["prequential_oos_evidence"] = prequential_oos_evidence
        style_fit_source_mode = str(train_meta.get("style_fit_source_mode") or "").strip()
        if is_full_formal_scope and bool(result.get("success")) and str(train_meta.get("manifest_path") or "").strip():
            if isinstance(style_fit_shadow_maintenance, dict) and style_fit_shadow_maintenance:
                style_fit_shadow_maintenance = {
                    **style_fit_shadow_maintenance,
                    "style_fit_source_mode": style_fit_source_mode or str(style_fit_shadow_maintenance.get("style_fit_source_mode") or ""),
                    "selector_version_id": str(train_meta.get("version_id") or ""),
                    "producer_task_type": "lgbm_weekly_training",
                    "producer_trace_id": str(trace_id or ""),
                    "formal_use_allowed": False,
                }
                train_meta["style_fit_shadow_maintenance"] = style_fit_shadow_maintenance
            else:
                train_meta["style_fit_shadow_maintenance"] = {
                    "status": "supervised_shadow_pending_refresh_wait_daily_stock_selection",
                    "trigger_reason": "weekly_lgbm_training_completed",
                    "style_fit_source_mode": style_fit_source_mode or "supervised",
                    "selector_version_id": str(train_meta.get("version_id") or ""),
                    "producer_task_type": "lgbm_weekly_training",
                    "producer_trace_id": str(trace_id or ""),
                    "next_expected_trigger": "stock_selection",
                    "formal_use_allowed": False,
                }
        task.metadata["lgbm_weekly_training"] = train_meta
        if not bool(result.get("success")):
            task.error_message = str(result.get("error") or "lgbm_weekly_training_failed")
            logger.error("[%s] LGBM 周训失败: %s", trace_id, task.error_message)
            return False
        if is_full_formal_scope and isinstance(auto_promotion_meta, dict):
            decision = _as_dict(auto_promotion_meta.get("decision"))
            if not bool(decision.get("auto_adopted")):
                task.error_message = str(decision.get("reason") or auto_promotion_meta.get("reason") or "lgbm_auto_promotion_failed")
                logger.error("[%s] LGBM 周训自动晋级失败: %s", trace_id, task.error_message)
                return False
        logger.info(
            "[%s] LGBM 周训完成: as_of=%s traders=%s/%s manifest=%s",
            trace_id,
            as_of_date,
            success_trader_count,
            len(models),
            train_meta["manifest_path"],
        )
        return True
    except LGBM_WEEKLY_TRAINING_TASK_EXCEPTIONS as exc:  # pragma: no cover - defensive
        logger.error("[%s] LGBM 周训执行失败: %s", trace_id, exc, exc_info=True)
        task.error_message = str(exc)
        return False
