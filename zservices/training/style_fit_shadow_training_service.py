"""
文件路径：zservices/training/style_fit_shadow_training_service.py
文件名：style_fit_shadow_training_service.py
文件职责：
- 在正式 LGBM full-scope 周训成功后，复用现有选股历史与统一特征工具重训监督式 `style_fit shadow`；
- 只产出影子模型与版本留痕，不改变正式排序、真钱裁决或 RL 真值标签；
- 当本次重训失败时，优先保留上一版成功 shadow 元数据，避免消费者读到空白状态。
"""

from __future__ import annotations

import json
import pickle
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config.unified_config_v2 import get_backtest_config
from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
    STYLE_FIT_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
    STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
)
from zservices.training.lgbm_training_runtime import (
    _STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH,
    _STYLE_FIT_SHADOW_HEURISTIC_LABEL_VERSION,
    _STYLE_FIT_SHADOW_HEURISTIC_STATUS,
    _build_features_and_label,
    _load_selection_samples,
)


DEFAULT_WINDOW_DAYS = 365
DEFAULT_MIN_TRAIN_ROWS_PER_TRADER = 12


def _runtime_relative(path: Path, *, runtime_dir: Path) -> str:
    try:
        return (Path("runtime_data") / path.relative_to(runtime_dir)).as_posix()
    except Exception:
        return path.as_posix()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _read_json_dict(path: Path | None) -> dict[str, Any]:
    candidate = Path(path) if path is not None else None
    if candidate is None or not candidate.exists():
        return {}
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _resolve_previous_shadow_metadata(previous_registry_metadata: dict[str, Any] | None) -> dict[str, str] | None:
    meta = dict(previous_registry_metadata or {})
    version_id = str(meta.get("style_fit_shadow_version_id") or "").strip()
    if not version_id:
        return None
    source_mode = str(meta.get("style_fit_source_mode") or "").strip() or "heuristic"
    return {
        "style_fit_source_mode": str(source_mode),
        "style_fit_shadow_version_id": version_id,
        "style_fit_shadow_label_version": str(
            meta.get("style_fit_shadow_label_version")
            or (
                STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION
                if source_mode == "supervised"
                else _STYLE_FIT_SHADOW_HEURISTIC_LABEL_VERSION
            )
        ),
        "style_fit_shadow_artifact_path": str(
            meta.get("style_fit_shadow_artifact_path") or _STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH
        ),
        "style_fit_shadow_trained_at": str(meta.get("style_fit_shadow_trained_at") or ""),
        "style_fit_shadow_status": "stale_previous_version_kept",
    }


def _build_success_shadow_metadata(*, selector_version_id: str, artifact_path: str, trained_at: str) -> dict[str, str]:
    return {
        "style_fit_source_mode": "supervised",
        "style_fit_shadow_version_id": f"supervised_shadow::{selector_version_id}",
        "style_fit_shadow_label_version": STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
        "style_fit_shadow_artifact_path": str(artifact_path),
        "style_fit_shadow_trained_at": str(trained_at),
        "style_fit_shadow_status": "supervised_shadow_trained",
    }


def update_selector_manifest_style_fit_shadow_metadata(
    *,
    manifest_path: str | Path,
    shadow_metadata: dict[str, Any],
) -> dict[str, Any]:
    path = Path(manifest_path)
    payload = _read_json_dict(path)
    if not payload:
        raise FileNotFoundError(f"selector_manifest_missing:{path.as_posix()}")
    payload.update(
        {
            "style_fit_source_mode": str(shadow_metadata.get("style_fit_source_mode") or payload.get("style_fit_source_mode") or ""),
            "style_fit_shadow_version_id": str(
                shadow_metadata.get("style_fit_shadow_version_id") or payload.get("style_fit_shadow_version_id") or ""
            ),
            "style_fit_shadow_label_version": str(
                shadow_metadata.get("style_fit_shadow_label_version") or payload.get("style_fit_shadow_label_version") or ""
            ),
            "style_fit_shadow_artifact_path": str(
                shadow_metadata.get("style_fit_shadow_artifact_path") or payload.get("style_fit_shadow_artifact_path") or ""
            ),
            "style_fit_shadow_trained_at": str(
                shadow_metadata.get("style_fit_shadow_trained_at") or payload.get("style_fit_shadow_trained_at") or ""
            ),
            "style_fit_shadow_status": str(
                shadow_metadata.get("style_fit_shadow_status") or payload.get("style_fit_shadow_status") or ""
            ),
        }
    )
    _safe_write_json(path, payload)
    return payload


def train_style_fit_shadow_supervised(
    *,
    runtime_dir: Path,
    model_dir: Path,
    selector_manifest: dict[str, Any],
    selector_version_id: str,
    job_id: str,
    previous_registry_metadata: dict[str, Any] | None = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    min_train_rows_per_trader: int = DEFAULT_MIN_TRAIN_ROWS_PER_TRADER,
) -> dict[str, Any]:
    try:
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
    except Exception as exc:  # pragma: no cover
        previous_shadow = _resolve_previous_shadow_metadata(previous_registry_metadata)
        return {
            "success": False,
            "status": "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current",
            "error": f"sklearn_unavailable:{exc}",
            "resolved_shadow_metadata": previous_shadow,
            "maintenance": {
                "status": "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current",
                "trigger_reason": "weekly_lgbm_training_completed",
                "formal_use_allowed": False,
                "error": f"sklearn_unavailable:{exc}",
            },
        }

    samples, sample_stats = _load_selection_samples(runtime_dir=runtime_dir, window_days=int(window_days))
    selected_traders = [
        str(item).strip().lower()
        for item in list(selector_manifest.get("trader_types") or STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
        if str(item).strip()
    ]
    horizon_days_by_trader = (
        selector_manifest.get("horizon_days_by_trader")
        if isinstance(selector_manifest.get("horizon_days_by_trader"), dict)
        else {}
    )

    per_trader_rows: dict[str, list[Any]] = {trader: [] for trader in selected_traders}
    for sample in samples:
        if sample.trader_type in per_trader_rows:
            per_trader_rows[sample.trader_type].append(sample)

    trained_models: list[dict[str, Any]] = []
    successful_traders: list[str] = []
    total_rows = 0
    trained_at = datetime.now().isoformat()
    out_dir = model_dir / "style_fit_shadow_supervised"
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        backtest_cfg = get_backtest_config()
        commission = float(backtest_cfg.commission)
        slippage = float(backtest_cfg.slippage)
    except Exception:
        commission = 0.0
        slippage = 0.0

    for trader_type in selected_traders:
        trader_samples = list(per_trader_rows.get(trader_type) or [])
        horizon_days = int(horizon_days_by_trader.get(trader_type) or 5)
        rows: list[dict[str, Any]] = []
        labels: list[float] = []
        drop_reasons: dict[str, int] = {}

        for sample in trader_samples:
            built = _build_features_and_label(
                symbol=sample.symbol,
                as_of_date=sample.as_of_date,
                horizon_days=horizon_days,
                lookback_days=90,
                commission=commission,
                slippage=slippage,
            )
            if built is None:
                drop_reasons["missing_data"] = int(drop_reasons.get("missing_data") or 0) + 1
                continue
            feats, label_value = built
            rows.append(
                {
                    **dict(feats),
                    "as_of_date": str(sample.as_of_date),
                    "symbol": str(sample.symbol),
                }
            )
            labels.append(float(label_value))

        if len(rows) < int(min_train_rows_per_trader):
            trained_models.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": "insufficient_rows",
                    "row_count": int(len(rows)),
                    "required_min_rows": int(min_train_rows_per_trader),
                    "horizon_days": int(horizon_days),
                    "drop_reasons": drop_reasons,
                }
            )
            continue

        df = pd.DataFrame(rows).sort_values(["as_of_date", "symbol"], ascending=[True, True])
        feature_cols = ["avg_amount_60d", "avg_volume_60d", "volatility_20d", "return_20d"]
        X = df[feature_cols].to_numpy(dtype=float)
        y = np.asarray(labels, dtype=float)
        if X.shape[0] != y.shape[0]:
            trained_models.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": "shape_mismatch",
                    "row_count": int(X.shape[0]),
                    "label_count": int(y.shape[0]),
                    "horizon_days": int(horizon_days),
                }
            )
            continue

        split = max(1, int(len(y) * 0.8))
        if split >= len(y):
            split = max(1, len(y) - 1)
        X_train, y_train = X[:split], y[:split]
        X_val, y_val = X[split:], y[split:]

        pipe = Pipeline(
            steps=[
                ("scaler", StandardScaler(with_mean=True, with_std=True)),
                ("model", Ridge(alpha=1.0)),
            ]
        )
        pipe.fit(X_train, y_train)
        y_pred = pipe.predict(X_val) if len(y_val) > 0 else np.asarray([], dtype=float)
        corr = 0.0
        if len(y_val) >= 2:
            try:
                corr = float(np.corrcoef(y_val, y_pred)[0, 1])
            except Exception:
                corr = 0.0
        model_path = out_dir / f"{trader_type}__{job_id}.pkl"
        with model_path.open("wb") as f:
            pickle.dump(
                {
                    "pipeline": pipe,
                    "feature_cols": feature_cols,
                    "trader_type": trader_type,
                    "selector_version_id": selector_version_id,
                    "trained_at": trained_at,
                    "design_version": STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
                    "feature_set_version": STYLE_FIT_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
                    "label_version": STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
                    "horizon_days": int(horizon_days),
                },
                f,
            )

        total_rows += int(len(y))
        successful_traders.append(trader_type)
        trained_models.append(
            {
                "trader_type": trader_type,
                "success": True,
                "row_count": int(len(y)),
                "train_count": int(len(y_train)),
                "val_count": int(len(y_val)),
                "validation_corr": float(corr),
                "label_mean": float(np.mean(y)) if len(y) else 0.0,
                "label_positive_rate": float(np.mean(y > 0.0)) if len(y) else 0.0,
                "feature_cols": list(feature_cols),
                "horizon_days": int(horizon_days),
                "model_path": model_path.as_posix(),
                "drop_reasons": drop_reasons,
            }
        )

    if not successful_traders:
        previous_shadow = _resolve_previous_shadow_metadata(previous_registry_metadata)
        return {
            "success": False,
            "status": "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current",
            "error": "no_style_fit_shadow_models_trained",
            "resolved_shadow_metadata": previous_shadow,
            "sample_stats": sample_stats,
            "models": trained_models,
            "maintenance": {
                "status": "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current",
                "trigger_reason": "weekly_lgbm_training_completed",
                "formal_use_allowed": False,
                "error": "no_style_fit_shadow_models_trained",
                "window_days": int(window_days),
                "selection_record_count": int(sample_stats.get("selection_record_count") or 0),
                "successful_traders": [],
                "failed_traders": [
                    str(item.get("trader_type") or "")
                    for item in trained_models
                    if isinstance(item, dict) and not bool(item.get("success"))
                ],
            },
        }

    artifact_dir = runtime_dir / "style_fit_shadow_supervised"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = artifact_dir / f"{str(selector_manifest.get('as_of_date') or 'unknown')}_style_fit_shadow_manifest__{job_id}.json"
    artifact_rel = _runtime_relative(artifact_path, runtime_dir=runtime_dir)
    shadow_metadata = _build_success_shadow_metadata(
        selector_version_id=selector_version_id,
        artifact_path=artifact_rel,
        trained_at=trained_at,
    )
    artifact_payload = {
        "timestamp": trained_at,
        "selector_version_id": str(selector_version_id),
        "selector_manifest_path": str(selector_manifest.get("manifest_path") or ""),
        "as_of_date": str(selector_manifest.get("as_of_date") or ""),
        "job_id": str(job_id),
        "source_mode": "supervised",
        "design_version": STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
        "feature_set_version": STYLE_FIT_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
        "label_version": STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
        "commission": float(commission),
        "slippage": float(slippage),
        "window_days": int(window_days),
        "total_rows": int(total_rows),
        "selection_sample_stats": dict(sample_stats),
        "successful_traders": list(successful_traders),
        "models": trained_models,
    }
    _safe_write_json(artifact_path, artifact_payload)

    return {
        "success": True,
        "status": "supervised_shadow_trained",
        "error": "",
        "artifact_manifest_path": artifact_rel,
        "resolved_shadow_metadata": shadow_metadata,
        "sample_stats": sample_stats,
        "models": trained_models,
        "maintenance": {
            "status": "supervised_shadow_trained",
            "trigger_reason": "weekly_lgbm_training_completed",
            "formal_use_allowed": False,
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": str(shadow_metadata["style_fit_shadow_version_id"]),
            "style_fit_shadow_label_version": str(shadow_metadata["style_fit_shadow_label_version"]),
            "style_fit_shadow_artifact_path": str(artifact_rel),
            "style_fit_shadow_trained_at": str(trained_at),
            "window_days": int(window_days),
            "selection_record_count": int(sample_stats.get("selection_record_count") or 0),
            "successful_traders": list(successful_traders),
            "failed_traders": [
                str(item.get("trader_type") or "")
                for item in trained_models
                if isinstance(item, dict) and not bool(item.get("success"))
            ],
        },
    }


__all__ = [
    "DEFAULT_MIN_TRAIN_ROWS_PER_TRADER",
    "DEFAULT_WINDOW_DAYS",
    "train_style_fit_shadow_supervised",
    "update_selector_manifest_style_fit_shadow_metadata",
]
