# 文件路径：zservices/market_env/sector_env_training_runtime.py
# 文件名：sector_env_training_runtime.py
# 文件职责：基于本地 sector SSOT 生成板块环境 summary 的轻量校准产物，供 trader / RL 的 facts-only summary 编码复用。

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from share.contracts.model_version_contracts import (
    SECTOR_ENV_CALIBRATION_VERSION,
    SECTOR_ENV_MANIFEST_SCHEMA_VERSION,
    SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION,
)
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from zservices.sector.sector_feature_provider import SectorFeatureProvider


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def run_scheduled_sector_env_training_job(
    *,
    window_days: int = 365,
    as_of_date: str | None = None,
    trigger_source: str = "manual",
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    meta = dict(extra_metadata or {})
    meta.setdefault("calibration_version", SECTOR_ENV_CALIBRATION_VERSION)
    meta.setdefault("summary_feature_set_version", SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION)
    meta.setdefault("manifest_schema_version", SECTOR_ENV_MANIFEST_SCHEMA_VERSION)
    udm = get_local_unified_data_manager()
    provider = SectorFeatureProvider(udm)
    end_ts = pd.to_datetime(as_of_date or datetime.now().date())
    start_ts = end_ts - pd.Timedelta(days=max(90, int(window_days)))
    start_s = start_ts.strftime("%Y%m%d")
    end_s = end_ts.strftime("%Y%m%d")
    frame = provider.build_global_sector_summary_feature_frame(
        start_date=start_s,
        end_date=end_s,
        member_date=end_s,
    )
    if frame.empty:
        raise ValueError("sector_env_summary_frame_empty")

    def _quantile(col: str, q: float, default: float = 0.0) -> float:
        if col not in frame.columns:
            return float(default)
        series = pd.to_numeric(frame[col], errors="coerce").dropna()
        if series.empty:
            return float(default)
        return float(series.quantile(q))

    calibration = {
        "heat_strength_low": _quantile("sector_heat_strength", 0.3, -0.2),
        "heat_strength_high": _quantile("sector_heat_strength", 0.7, 0.2),
        "breadth_baseline": _quantile("sector_breadth_ratio", 0.5, 0.5),
        "concentration_high": _quantile("sector_concentration_hhi", 0.7, 0.2),
        "industry_moneyflow_scale": max(abs(_quantile("industry_moneyflow_strength", 0.8, 0.1)), 0.1),
        "concept_moneyflow_scale": max(abs(_quantile("concept_moneyflow_strength", 0.8, 0.1)), 0.1),
    }

    model_version_id = f"sector_env_calibration_{datetime.utcnow().strftime('%Y%m%d_%H%M%S_%f')}_{os.getpid()}"
    payload = {
        "job_id": model_version_id,
        "status": "completed",
        "trigger_source": str(trigger_source),
        "created_at_utc": _utc_now_iso(),
        "data_start_date": str(frame.index.min().date()) if len(frame.index) else "",
        "data_end_date": str(frame.index.max().date()) if len(frame.index) else "",
        "window_days": int(window_days),
        "summary_rows": int(len(frame)),
        "calibration": calibration,
        "metadata": meta,
    }

    out_dir = Path("runtime_data") / "sector_env_training_runs" / model_version_id
    out_dir.mkdir(parents=True, exist_ok=True)
    payload_path = out_dir / "manifest.json"
    payload_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    last_path = Path("runtime_data") / "sector_env_model_last.json"
    last_path.write_text(
        json.dumps(
            {
                "model_version_id": model_version_id,
                "artifact_path": str(payload_path).replace("\\", "/"),
                "created_at_utc": payload["created_at_utc"],
                "ready": True,
                "status": "ready",
                "reason": "",
                "calibration": calibration,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    history_path = Path("runtime_data") / "sector_env_training_history.json"
    history: list[dict[str, Any]] = []
    if history_path.exists():
        try:
            history = json.loads(history_path.read_text(encoding="utf-8"))
        except Exception:
            history = []
    history = [x for x in history if isinstance(x, dict)]
    history.append(
        {
            "model_version_id": model_version_id,
            "created_at_utc": payload["created_at_utc"],
            "data_start_date": payload["data_start_date"],
            "data_end_date": payload["data_end_date"],
            "summary_rows": int(payload["summary_rows"]),
        }
    )
    history = history[-100:]
    history_path.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "success": True,
        "model_version_id": model_version_id,
        "artifact_path": str(payload_path).replace("\\", "/"),
        "summary_rows": int(len(frame)),
        "calibration": calibration,
    }
