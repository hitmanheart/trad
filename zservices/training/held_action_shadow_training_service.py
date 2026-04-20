"""
文件路径：zservices/training/held_action_shadow_training_service.py
文件名：held_action_shadow_training_service.py
文件职责：
- 从 official/replay/reset_archive 的正式语义 held 样本中训练监督式 `held_action_score shadow`；
- 统一维护 4 个 trader 的监督学习外壳，用于读板与 AI 解释，不进入正式持仓裁决；
- 当部分 trader 样本不足时，在同一份 artifact 中显式写出 `insufficient_samples`，避免长期分裂成两套实现；
- 训练失败时保留上一版成功 artifact，避免消费者读到空白状态。
"""

from __future__ import annotations

import json
import pickle
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION,
    HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
    HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
)
from zservices.preflight.held_action_score_report_service import generate_held_action_score_report
from zservices.training.held_action_shadow_shared import (
    DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED,
    HELD_ACTION_MODEL_READINESS_INSUFFICIENT,
    HELD_ACTION_MODEL_READINESS_TRAINED,
    build_held_action_feature_row,
    build_held_action_shadow_label,
    build_score_calibration,
    compute_held_action_sample_weight,
    default_feature_cols_for_trader,
    load_ohlcv_df_for_shadow,
    prune_history_dir,
    prune_successful_shadow_artifacts,
    runtime_relative,
    safe_write_json,
    summarise_sample_weights,
)


DEFAULT_SELECTED_TRADERS = ("stable", "trend", "opportunistic", "explorer")
DEFAULT_SAMPLE_WINDOW_MONTHS = 18
DEFAULT_MIN_TRAIN_ROWS_PER_TRADER = 24
DEFAULT_HISTORY_KEEP_SUCCESSFUL = 3
DEFAULT_HISTORY_KEEP_RUNS = 10


def _resolve_previous_shadow_metadata(previous_training_metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    meta = dict(previous_training_metadata or {})
    if not meta:
        return None
    version_id = str(meta.get("held_action_shadow_version_id") or "").strip()
    artifact_path = str(meta.get("held_action_shadow_artifact_path") or "").strip()
    trained_at = str(meta.get("held_action_shadow_trained_at") or "").strip()
    label_version = str(meta.get("held_action_shadow_label_version") or HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION).strip()
    if not version_id or not artifact_path:
        return None
    return {
        "held_action_source_mode": DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED,
        "held_action_shadow_version_id": version_id,
        "held_action_shadow_label_version": label_version,
        "held_action_shadow_artifact_path": artifact_path,
        "held_action_shadow_trained_at": trained_at,
        "held_action_shadow_status": "stale_previous_version_kept",
    }


def _build_success_shadow_metadata(*, job_id: str, artifact_path: str, trained_at: str) -> dict[str, Any]:
    return {
        "held_action_source_mode": DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED,
        "held_action_shadow_version_id": f"supervised_shadow::{job_id}",
        "held_action_shadow_label_version": HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
        "held_action_shadow_artifact_path": str(artifact_path),
        "held_action_shadow_trained_at": str(trained_at),
        "held_action_shadow_status": "supervised_shadow_trained",
    }


def load_previous_training_summary(runtime_dir: Path) -> dict[str, Any]:
    path = runtime_dir / "tmp" / "held_action_shadow_training_last.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def discover_default_reports_roots(*, repo_root: Path, runtime_dir: Path) -> list[Path]:
    roots: list[Path] = []
    official = repo_root / "reports" / "trader_plans"
    if official.exists():
        roots.append(official)
    reset_archives_root = runtime_dir / "reset_archives"
    if reset_archives_root.exists():
        for candidate in sorted(reset_archives_root.glob("trading_reset_*/reports__trader_plans")):
            if candidate.is_dir():
                roots.append(candidate)
    replay_candidates = [
        runtime_dir / "production_aligned_replay_last.json",
        *sorted((runtime_dir / "production_aligned_replay_history").glob("*.json"), reverse=True)[:20],
    ]
    for candidate in replay_candidates:
        if not candidate.exists():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except Exception:
            continue
        effective_plan_root = str(((payload.get("results") or {}).get("effective_plan_root")) or "").strip()
        if not effective_plan_root:
            continue
        plan_root = repo_root / effective_plan_root if not Path(effective_plan_root).is_absolute() else Path(effective_plan_root)
        if plan_root.exists() and plan_root.is_dir():
            roots.append(plan_root)
    deduped: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = root.as_posix()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(root)
    return deduped


def _collect_training_rows(
    *,
    runtime_dir: Path,
    reports_roots: list[Path],
    selected_traders: list[str],
    sample_window_months: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cutoff_ts = pd.Timestamp(datetime.now().date()) - pd.DateOffset(months=int(sample_window_months))
    rows: list[dict[str, Any]] = []
    by_trader_counts = {str(trader): 0 for trader in selected_traders}
    by_root_counts: dict[str, int] = {}
    scanned_dates = 0
    for reports_root in reports_roots:
        date_dirs = sorted([path for path in reports_root.glob("*") if path.is_dir()], key=lambda item: item.name)
        for date_dir in date_dirs:
            try:
                as_of_ts = pd.Timestamp(str(date_dir.name)).normalize()
            except Exception:
                continue
            if as_of_ts < cutoff_ts:
                continue
            scanned_dates += 1
            report = generate_held_action_score_report(
                input_root=runtime_dir,
                output_root=runtime_dir,
                reports_root=reports_root,
                as_of_date=str(date_dir.name),
                write=False,
                action_preview_limit=None,
                evidence_mode="diagnostic",
            )
            per_trader = report.get("per_trader") if isinstance(report.get("per_trader"), dict) else {}
            for trader_type in selected_traders:
                trader_payload = per_trader.get(trader_type) if isinstance(per_trader.get(trader_type), dict) else {}
                actions = trader_payload.get("actions") if isinstance(trader_payload.get("actions"), list) else []
                for action_row in actions:
                    if not isinstance(action_row, dict):
                        continue
                    rows.append(
                        {
                            "reports_root": reports_root.as_posix(),
                            "as_of_date": str(date_dir.name),
                            "trader_type": trader_type,
                            "action_row": dict(action_row),
                        }
                    )
                    by_trader_counts[trader_type] = int(by_trader_counts.get(trader_type) or 0) + 1
                    by_root_counts[reports_root.as_posix()] = int(by_root_counts.get(reports_root.as_posix()) or 0) + 1
    return rows, {
        "sample_window_months": int(sample_window_months),
        "reports_root_count": int(len(reports_roots)),
        "scanned_date_count": int(scanned_dates),
        "row_count": int(len(rows)),
        "by_trader_counts": by_trader_counts,
        "by_reports_root_counts": by_root_counts,
    }


def _safe_value(value: Any) -> float:
    try:
        out = float(value)
    except Exception:
        return 0.0
    return float(out) if np.isfinite(out) else 0.0


def _policy_name_for_trader(trader_type: str) -> str:
    _, diag = compute_held_action_sample_weight(trader_type=trader_type, action_hint="keep", label_score_0_1=0.5)
    return str(diag.get("policy") or "uniform_v1")


def _write_training_summary(*, runtime_dir: Path, payload: dict[str, Any], history_keep_runs: int) -> None:
    last_path = runtime_dir / "tmp" / "held_action_shadow_training_last.json"
    history_dir = runtime_dir / "tmp" / "held_action_shadow_training_history"
    safe_write_json(last_path, payload)
    history_name = f"{str(payload.get('generated_at') or datetime.now().isoformat()).replace(':', '').replace('+', '_')}_held_action_shadow_training.json"
    safe_write_json(history_dir / history_name, payload)
    prune_history_dir(history_dir, int(max(1, history_keep_runs)))


def _resolve_model_readiness(*, success: bool, row_count: int, min_rows: int, status: str) -> str:
    if bool(success):
        return HELD_ACTION_MODEL_READINESS_TRAINED
    if str(status or "").strip() == "stale_previous_version_kept":
        return "stale_previous_version_kept"
    if int(row_count) < int(min_rows):
        return HELD_ACTION_MODEL_READINESS_INSUFFICIENT
    return "pending_training"


def train_held_action_shadow_supervised(
    *,
    runtime_dir: Path,
    model_dir: Path,
    reports_roots: list[Path],
    job_id: str,
    selected_traders: list[str] | None = None,
    sample_window_months: int = DEFAULT_SAMPLE_WINDOW_MONTHS,
    min_train_rows_per_trader: int = DEFAULT_MIN_TRAIN_ROWS_PER_TRADER,
    history_keep_successful: int = DEFAULT_HISTORY_KEEP_SUCCESSFUL,
    history_keep_runs: int = DEFAULT_HISTORY_KEEP_RUNS,
    previous_training_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
    except Exception as exc:  # pragma: no cover
        previous_shadow = _resolve_previous_shadow_metadata(previous_training_metadata)
        return {
            "success": False,
            "status": "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current",
            "error": f"sklearn_unavailable:{exc}",
            "resolved_shadow_metadata": previous_shadow,
        }

    resolved_traders = [
        str(item).strip().lower()
        for item in list(selected_traders or DEFAULT_SELECTED_TRADERS)
        if str(item).strip()
    ]
    sample_rows, sample_stats = _collect_training_rows(
        runtime_dir=runtime_dir,
        reports_roots=list(reports_roots),
        selected_traders=resolved_traders,
        sample_window_months=int(sample_window_months),
    )
    by_trader_rows: dict[str, list[dict[str, Any]]] = {trader: [] for trader in resolved_traders}
    for row in sample_rows:
        by_trader_rows[str(row.get("trader_type") or "")].append(row)

    trained_at = datetime.now().isoformat()
    artifact_dir = runtime_dir / "held_action_shadow_supervised"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    models_out_dir = model_dir / "held_action_shadow_supervised"
    models_out_dir.mkdir(parents=True, exist_ok=True)
    trained_models: list[dict[str, Any]] = []
    successful_traders: list[str] = []
    model_readiness_by_trader: dict[str, str] = {}
    fallback_reason_by_trader: dict[str, str] = {}

    for trader_type in resolved_traders:
        trader_rows = list(by_trader_rows.get(trader_type) or [])
        feature_rows: list[dict[str, Any]] = []
        labels: list[float] = []
        weights: list[float] = []
        label_spec: dict[str, Any] | None = None
        action_distribution: dict[str, int] = {}
        for sample in trader_rows:
            action_row = dict(sample.get("action_row") or {})
            symbol = str(action_row.get("symbol") or "").strip()
            as_of_date = str(sample.get("as_of_date") or "").strip()
            if not symbol or not as_of_date:
                continue
            ohlcv_df = load_ohlcv_df_for_shadow(symbol=symbol, as_of_date=as_of_date)
            if ohlcv_df is None:
                continue
            feature_row = build_held_action_feature_row(
                action_row=action_row,
                trader_type=trader_type,
                as_of_date=as_of_date,
                ohlcv_df=ohlcv_df,
            )
            built_label = build_held_action_shadow_label(
                trader_type=trader_type,
                as_of_date=as_of_date,
                ohlcv_df=ohlcv_df,
            )
            if feature_row is None or built_label is None:
                continue
            label_score, label_meta = built_label
            action_hint = str(action_row.get("action_hint") or "unknown")
            sample_weight, _weight_diag = compute_held_action_sample_weight(
                trader_type=trader_type,
                action_hint=action_hint,
                label_score_0_1=label_score,
            )
            feature_rows.append({**dict(feature_row), "symbol": symbol, "as_of_date": as_of_date})
            labels.append(float(label_score))
            weights.append(float(sample_weight))
            action_distribution[action_hint] = int(action_distribution.get(action_hint) or 0) + 1
            label_spec = dict(label_meta)

        feature_cols = default_feature_cols_for_trader(trader_type, feature_rows)
        policy_name = _policy_name_for_trader(trader_type)
        if len(feature_rows) < int(min_train_rows_per_trader):
            model_readiness_by_trader[trader_type] = HELD_ACTION_MODEL_READINESS_INSUFFICIENT
            fallback_reason_by_trader[trader_type] = "insufficient_samples"
            trained_models.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "model_readiness": HELD_ACTION_MODEL_READINESS_INSUFFICIENT,
                    "error": "insufficient_rows",
                    "row_count": int(len(feature_rows)),
                    "required_min_rows": int(min_train_rows_per_trader),
                    "action_distribution": action_distribution,
                    "sample_weight_policy": policy_name,
                    "sample_weight_summary": summarise_sample_weights(weights),
                }
            )
            continue

        frame = pd.DataFrame(feature_rows).sort_values(["as_of_date", "symbol"], ascending=[True, True])
        X = np.asarray(
            [[_safe_value(frame.iloc[row_idx].get(col)) for col in feature_cols] for row_idx in range(len(frame))],
            dtype=float,
        )
        y = np.asarray(labels, dtype=float)
        sample_weights = np.asarray(weights, dtype=float)
        split = max(1, int(len(y) * 0.8))
        if split >= len(y):
            split = max(1, len(y) - 1)
        X_train, y_train = X[:split], y[:split]
        X_val, y_val = X[split:], y[split:]
        w_train = sample_weights[:split]

        pipe = Pipeline(
            steps=[
                ("scaler", StandardScaler(with_mean=True, with_std=True)),
                ("model", Ridge(alpha=1.0)),
            ]
        )
        pipe.fit(X_train, y_train, model__sample_weight=w_train)
        y_pred = pipe.predict(X_val) if len(y_val) > 0 else np.asarray([], dtype=float)
        all_pred = pipe.predict(X)
        corr = 0.0
        if len(y_val) >= 2:
            try:
                corr = float(np.corrcoef(y_val, y_pred)[0, 1])
            except Exception:
                corr = 0.0
        model_path = models_out_dir / f"{trader_type}__{job_id}.pkl"
        with model_path.open("wb") as f:
            pickle.dump(
                {
                    "pipeline": pipe,
                    "feature_cols": feature_cols,
                    "trader_type": trader_type,
                    "trained_at": trained_at,
                    "design_version": HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION,
                    "feature_set_version": HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
                    "label_version": HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
                    "label_spec": dict(label_spec or {}),
                    "score_calibration": build_score_calibration(all_pred),
                    "action_distribution": action_distribution,
                    "sample_weight_policy": policy_name,
                    "sample_weight_summary": summarise_sample_weights(weights),
                },
                f,
            )
        successful_traders.append(trader_type)
        model_readiness_by_trader[trader_type] = HELD_ACTION_MODEL_READINESS_TRAINED
        fallback_reason_by_trader[trader_type] = ""
        trained_models.append(
            {
                "trader_type": trader_type,
                "success": True,
                "model_readiness": HELD_ACTION_MODEL_READINESS_TRAINED,
                "row_count": int(len(y)),
                "train_count": int(len(y_train)),
                "val_count": int(len(y_val)),
                "validation_corr": float(corr),
                "label_mean": float(np.mean(y)) if len(y) else 0.0,
                "label_std": float(np.std(y)) if len(y) else 0.0,
                "feature_cols": list(feature_cols),
                "label_spec": dict(label_spec or {}),
                "label_version": HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
                "model_path": model_path.as_posix(),
                "action_distribution": action_distribution,
                "sample_weight_policy": policy_name,
                "sample_weight_summary": summarise_sample_weights(weights),
                "score_calibration": build_score_calibration(all_pred),
            }
        )

    previous_shadow = _resolve_previous_shadow_metadata(previous_training_metadata)
    if not successful_traders:
        out = {
            "success": False,
            "status": "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current",
            "error": "no_held_action_shadow_models_trained",
            "resolved_shadow_metadata": previous_shadow,
            "sample_stats": sample_stats,
            "models": trained_models,
            "model_readiness_by_trader": {
                trader: model_readiness_by_trader.get(trader, "pending_training")
                for trader in resolved_traders
            },
            "fallback_reason_by_trader": {
                trader: fallback_reason_by_trader.get(trader, "")
                for trader in resolved_traders
            },
        }
        _write_training_summary(
            runtime_dir=runtime_dir,
            payload={**out, "generated_at": trained_at, "job_id": str(job_id)},
            history_keep_runs=int(history_keep_runs),
        )
        return out

    artifact_path = artifact_dir / f"{datetime.now().date().isoformat()}_held_action_shadow_manifest__{job_id}.json"
    artifact_rel = runtime_relative(artifact_path, runtime_dir=runtime_dir)
    shadow_metadata = _build_success_shadow_metadata(job_id=job_id, artifact_path=artifact_rel, trained_at=trained_at)
    artifact_payload = {
        "timestamp": trained_at,
        "job_id": str(job_id),
        "source_mode": DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED,
        "design_version": HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION,
        "feature_set_version": HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
        "label_version": HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
        "sample_window_months": int(sample_window_months),
        "sample_sources": [path.as_posix() for path in reports_roots],
        "sample_count_by_trader": dict(sample_stats.get("by_trader_counts") or {}),
        "models": trained_models,
        "model_readiness_by_trader": {
            trader: model_readiness_by_trader.get(trader, "pending_training")
            for trader in resolved_traders
        },
        "fallback_reason_by_trader": {
            trader: fallback_reason_by_trader.get(trader, "")
            for trader in resolved_traders
        },
        "feature_cols_by_trader": {
            str(item.get("trader_type") or ""): list(item.get("feature_cols") or [])
            for item in trained_models
            if isinstance(item, dict) and bool(item.get("success"))
        },
        "label_spec_by_trader": {
            str(item.get("trader_type") or ""): dict(item.get("label_spec") or {})
            for item in trained_models
            if isinstance(item, dict) and bool(item.get("success"))
        },
        "sample_weight_policy_by_trader": {
            str(item.get("trader_type") or ""): str(item.get("sample_weight_policy") or "")
            for item in trained_models
            if isinstance(item, dict) and bool(item.get("success"))
        },
        "sample_weight_summary_by_trader": {
            str(item.get("trader_type") or ""): dict(item.get("sample_weight_summary") or {})
            for item in trained_models
            if isinstance(item, dict) and bool(item.get("success"))
        },
    }
    safe_write_json(artifact_path, artifact_payload)
    prune_successful_shadow_artifacts(artifact_dir=artifact_dir, keep_successful=int(max(1, history_keep_successful)))
    out = {
        "success": True,
        "status": "supervised_shadow_trained",
        "error": "",
        "artifact_manifest_path": str(artifact_rel),
        "resolved_shadow_metadata": shadow_metadata,
        "sample_stats": sample_stats,
        "models": trained_models,
        "model_readiness_by_trader": {
            trader: model_readiness_by_trader.get(trader, "pending_training")
            for trader in resolved_traders
        },
        "fallback_reason_by_trader": {
            trader: fallback_reason_by_trader.get(trader, "")
            for trader in resolved_traders
        },
    }
    _write_training_summary(
        runtime_dir=runtime_dir,
        payload={
            **out,
            "generated_at": trained_at,
            "job_id": str(job_id),
            "held_action_source_mode": shadow_metadata["held_action_source_mode"],
            "held_action_shadow_version_id": shadow_metadata["held_action_shadow_version_id"],
            "held_action_shadow_label_version": shadow_metadata["held_action_shadow_label_version"],
            "held_action_shadow_artifact_path": shadow_metadata["held_action_shadow_artifact_path"],
            "held_action_shadow_trained_at": shadow_metadata["held_action_shadow_trained_at"],
            "held_action_shadow_status": shadow_metadata["held_action_shadow_status"],
        },
        history_keep_runs=int(history_keep_runs),
    )
    return out


__all__ = [
    "DEFAULT_HISTORY_KEEP_RUNS",
    "DEFAULT_HISTORY_KEEP_SUCCESSFUL",
    "DEFAULT_MIN_TRAIN_ROWS_PER_TRADER",
    "DEFAULT_SAMPLE_WINDOW_MONTHS",
    "DEFAULT_SELECTED_TRADERS",
    "discover_default_reports_roots",
    "load_previous_training_summary",
    "train_held_action_shadow_supervised",
]
