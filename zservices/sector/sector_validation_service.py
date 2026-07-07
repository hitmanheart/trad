"""
文件路径：zservices/sector/sector_validation_service.py
文件名：sector_validation_service.py
文件职责：
- 生成 SectorEnv 验证闭环报告（facts-only）；
- 回答板块 summary facts 是否存在基础分层价值、member 快照是否带历史近似边界、当前能否作为 governed reference；
- 输出 `runtime_data/sector_env_validation_last.json`（+ history），供周治理与人工复核复用。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    SECTOR_ENV_CALIBRATION_VERSION,
    SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION,
)
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from zservices.sector.sector_feature_provider import (
    SECTOR_SUMMARY_FEATURE_NAMES,
    SectorFeatureProvider,
    load_sector_env_calibration_snapshot,
)

RUNTIME_DIR = Path("runtime_data")
SECTOR_ENV_VALIDATION_LAST_PATH = RUNTIME_DIR / "sector_env_validation_last.json"
SECTOR_ENV_VALIDATION_HISTORY_DIR = RUNTIME_DIR / "sector_env_validation_history"
SECTOR_ENV_VALIDATION_SCHEMA_VERSION = "sector_env_validation_v1"
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _SectorMemberDataManager(Protocol):
    def load_sector_member(self, date: str | None = None) -> pd.DataFrame: ...


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _normalize_date(value: str | None) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        s = s.replace("-", "")
    if len(s) == 8 and s.isdigit():
        return s
    return None


def _safe_float(value: object) -> float | None:
    if not isinstance(value, (str, int, float)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if np.isfinite(out) else None


def _float_or_default(value: object, *, default: float) -> float:
    out = _safe_float(value)
    return float(default) if out is None else float(out)


def _dict_value(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _numeric_series_or_default(df: pd.DataFrame, column: str, *, default: float = 0.0) -> pd.Series:
    raw = df.get(column)
    if isinstance(raw, pd.Series):
        return pd.to_numeric(raw, errors="coerce")
    return pd.Series(default, index=df.index, dtype=float)


def _future_mean(series: pd.Series, horizon: int) -> pd.Series:
    if horizon <= 0:
        return pd.Series(index=series.index, dtype=float)
    stacked = [pd.to_numeric(series, errors="coerce").shift(-step) for step in range(1, int(horizon) + 1)]
    frame = pd.concat(stacked, axis=1) if stacked else pd.DataFrame(index=series.index)
    return frame.mean(axis=1)


def _threshold_state(series: pd.Series, *, high_thr: float, low_thr: float) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").fillna(0.0)
    out = pd.Series(0.0, index=values.index, dtype=float)
    out.loc[values >= float(high_thr)] = 1.0
    out.loc[values <= float(low_thr)] = -1.0
    return out


def _switch_count(series: pd.Series) -> int:
    values = pd.to_numeric(series, errors="coerce").dropna()
    if values.empty:
        return 0
    return int((values != values.shift(1)).sum() - 1)


def _build_member_history_audit(
    *,
    udm: _SectorMemberDataManager,
    snapshot_dates: list[str],
    data_start_compact: str,
    data_end_compact: str,
) -> JsonDict:
    normalized_dates = sorted({d for d in snapshot_dates if len(str(d)) == 8 and str(d).isdigit()})
    latest_member = pd.DataFrame()
    earliest_member = pd.DataFrame()
    try:
        latest_member = udm.load_sector_member(date=str(normalized_dates[-1])) if normalized_dates else pd.DataFrame()
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        latest_member = pd.DataFrame()
    try:
        loader = getattr(udm, "load_sector_member_earliest", None)
        earliest_member = loader() if callable(loader) else pd.DataFrame()
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        earliest_member = pd.DataFrame()

    columns = list(latest_member.columns) if isinstance(latest_member, pd.DataFrame) and not latest_member.empty else []
    date_like_columns = [
        str(col)
        for col in columns
        if "date" in str(col).lower() or str(col).lower() in {"in_date", "out_date", "start_date", "end_date"}
    ]
    membership_effective_date_columns = [
        col
        for col in date_like_columns
        if str(col).lower() in {"in_date", "out_date", "start_date", "end_date"}
    ]
    snapshot_coverage_start = str(normalized_dates[0]) if normalized_dates else ""
    snapshot_coverage_end = str(normalized_dates[-1]) if normalized_dates else ""
    window_start = str(data_start_compact or "")
    window_end = str(data_end_compact or "")
    snapshot_window_intersects = bool(
        snapshot_coverage_start
        and snapshot_coverage_end
        and window_end
        and snapshot_coverage_start <= window_end
        and (not window_start or snapshot_coverage_end >= window_start)
    )
    fully_governed_by_snapshot_archive = bool(
        snapshot_coverage_start
        and window_start
        and snapshot_coverage_start <= window_start
        and not membership_effective_date_columns
    )
    historical_member_backfill_feasible = bool(membership_effective_date_columns)
    partial_snapshot_replay_feasible = bool(len(normalized_dates) >= 2 and snapshot_window_intersects)
    pre_snapshot_history_governed_safe = bool(historical_member_backfill_feasible)
    if historical_member_backfill_feasible:
        backfill_reason = "membership_effective_date_columns_available"
    elif normalized_dates:
        backfill_reason = "membership_effective_dates_missing_snapshot_archive_only"
    else:
        backfill_reason = "member_snapshot_archive_missing"

    return {
        "schema_version": "sector_member_history_audit_v1",
        "snapshot_count": int(len(normalized_dates)),
        "snapshot_oldest_date": snapshot_coverage_start,
        "snapshot_latest_date": snapshot_coverage_end,
        "latest_member_rows": int(len(latest_member)) if isinstance(latest_member, pd.DataFrame) else 0,
        "earliest_member_rows": int(len(earliest_member)) if isinstance(earliest_member, pd.DataFrame) else 0,
        "latest_member_columns": columns,
        "date_like_columns": date_like_columns,
        "membership_effective_date_columns": membership_effective_date_columns,
        "historical_member_backfill_feasible": historical_member_backfill_feasible,
        "partial_snapshot_replay_feasible": partial_snapshot_replay_feasible,
        "pre_snapshot_history_governed_safe": pre_snapshot_history_governed_safe,
        "fully_governed_by_snapshot_archive": fully_governed_by_snapshot_archive,
        "snapshot_window_intersects": snapshot_window_intersects,
        "governed_safe_start_date": (
            f"{snapshot_coverage_start[:4]}-{snapshot_coverage_start[4:6]}-{snapshot_coverage_start[6:]}"
            if snapshot_coverage_start
            else ""
        ),
        "historical_member_backfill_reason": backfill_reason,
        "claim_boundary": (
            "historical_backfill_governed_safe"
            if historical_member_backfill_feasible
            else "snapshot_archive_partial_only"
            if partial_snapshot_replay_feasible
            else "research_only_member_snapshot_missing"
        ),
        "no_behavior_change": True,
        "must_not_read_as": [
            "retroactive_true_membership_before_oldest_snapshot",
            "sector_env_formal_reference_upgrade",
            "rl_observation_input",
            "trading_plan_cap_factor",
            "order_or_position_gate",
        ],
    }


def _build_resonance_shadow_summary(
    *,
    frame: pd.DataFrame,
    calibration_snapshot: JsonDict,
) -> JsonDict:
    if frame.empty or "sector_heat_resonance_level_code" not in frame.columns:
        return {
            "status": "missing_shadow_fields",
            "schema_version": "sector_heat_resonance_shadow_v1",
            "no_behavior_change": True,
        }
    raw_calibration = calibration_snapshot.get("calibration")
    calibration = _dict_value(raw_calibration)
    high_thr = _float_or_default(calibration.get("heat_strength_high"), default=0.2)
    low_thr = _float_or_default(calibration.get("heat_strength_low"), default=-0.2)
    persistence_state = _threshold_state(
        _numeric_series_or_default(frame, "sector_heat_persistence"),
        high_thr=high_thr,
        low_thr=low_thr,
    )
    resonance_state = _numeric_series_or_default(frame, "sector_heat_resonance_level_code").fillna(0.0)
    latest = frame.iloc[-1].to_dict() if len(frame) else {}
    return {
        "status": "ready",
        "schema_version": "sector_heat_resonance_shadow_v1",
        "sample_count": int(len(frame)),
        "thresholds": {
            "heat_strength_high": high_thr,
            "heat_strength_low": low_thr,
            "resonance_high": 0.40,
            "resonance_low": -0.40,
        },
        "switch_counts": {
            "sector_heat_persistence_state": _switch_count(persistence_state),
            "sector_heat_resonance_level_code": _switch_count(resonance_state),
        },
        "latest": {
            "sector_heat_persistence": _safe_float(latest.get("sector_heat_persistence")),
            "sector_heat_resonance_score": _safe_float(latest.get("sector_heat_resonance_score")),
            "sector_heat_resonance_level_code": _safe_float(latest.get("sector_heat_resonance_level_code")),
            "sector_heat_trend_phase_code": _safe_float(latest.get("sector_heat_trend_phase_code")),
        },
        "no_behavior_change": True,
        "formal_consumers_changed": False,
        "usage_boundary": "sector_env_validation_shadow_summary_only",
        "must_not_read_as": [
            "lgbm_formal_feature",
            "rl_observation_input",
            "market_env_active_pointer_change",
            "trading_plan_cap_factor",
            "order_or_position_gate",
        ],
    }


@dataclass(frozen=True)
class SectorValidationConfig:
    quantile_low: float = 0.2
    quantile_high: float = 0.8
    min_signal_rows: int = 60
    useful_spread_floor: float = 0.05
    min_rows_for_governed_reference: int = 120
    min_feature_non_null_rate: float = 0.9
    future_horizon_days: int = 5


def _build_feature_check(
    *,
    frame: pd.DataFrame,
    feature_name: str,
    cfg: SectorValidationConfig,
) -> JsonDict:
    if feature_name not in frame.columns:
        return {"status": "missing_feature", "feature_name": feature_name}
    series = pd.to_numeric(frame[feature_name], errors="coerce")
    valid = frame.loc[series.notna()].copy()
    if len(valid) < int(cfg.min_signal_rows):
        return {
            "status": "insufficient_samples",
            "feature_name": feature_name,
            "sample_count": int(len(valid)),
        }
    q_low = float(series.quantile(cfg.quantile_low))
    q_high = float(series.quantile(cfg.quantile_high))
    low_bucket = valid.loc[series <= q_low]
    high_bucket = valid.loc[series >= q_high]
    if low_bucket.empty or high_bucket.empty:
        return {
            "status": "insufficient_bucket_samples",
            "feature_name": feature_name,
            "sample_count": int(len(valid)),
        }
    heat_low = _safe_float(low_bucket["future_sector_heat_strength_mean"].mean())
    heat_high = _safe_float(high_bucket["future_sector_heat_strength_mean"].mean())
    breadth_low = _safe_float(low_bucket["future_sector_breadth_ratio_mean"].mean())
    breadth_high = _safe_float(high_bucket["future_sector_breadth_ratio_mean"].mean())
    spread_heat = None if heat_low is None or heat_high is None else float(heat_high - heat_low)
    spread_breadth = None if breadth_low is None or breadth_high is None else float(breadth_high - breadth_low)
    signal_strength = float(max(abs(spread_heat or 0.0), abs(spread_breadth or 0.0)))
    return {
        "status": "ok",
        "feature_name": feature_name,
        "sample_count": int(len(valid)),
        "quantile_low": q_low,
        "quantile_high": q_high,
        "low_bucket_count": int(len(low_bucket)),
        "high_bucket_count": int(len(high_bucket)),
        "future_sector_heat_strength_mean_low_bucket": heat_low,
        "future_sector_heat_strength_mean_high_bucket": heat_high,
        "future_sector_heat_strength_spread": spread_heat,
        "future_sector_breadth_ratio_mean_low_bucket": breadth_low,
        "future_sector_breadth_ratio_mean_high_bucket": breadth_high,
        "future_sector_breadth_ratio_spread": spread_breadth,
        "signal_strength": signal_strength,
        "observed_relation": bool(signal_strength >= float(cfg.useful_spread_floor)),
    }


def _build_recommendations(
    *,
    summary: JsonDict,
    feature_checks: dict[str, JsonDict],
) -> JsonRows:
    recommendations: JsonRows = []
    if not bool(summary.get("ready_for_governed_reference")):
        claim_boundary = str(summary.get("claim_boundary") or "")
        if claim_boundary == "research_only_member_snapshot_proxy":
            recommendations.append(
                {
                    "priority": "P0",
                    "title": "先持续归档未来板块快照",
                    "reason": "当前 provider 只提供当前板块成员快照，旧历史无法真实反补；当前应继续按周归档未来快照，并明确把现阶段验证口径保持为 research-only。",
                }
            )
        else:
            recommendations.append(
                {
                    "priority": "P0",
                    "title": "先持续周度观察",
                    "reason": "当前样本量或覆盖率还不足以支持 governed reference，先积累稳定周度验证，再决定是否提升板块环境权重。",
                }
            )

    observed = [
        payload
        for payload in feature_checks.values()
        if isinstance(payload, dict) and bool(payload.get("observed_relation"))
    ]
    if not observed:
        recommendations.append(
            {
                "priority": "P1",
                "title": "先别把板块环境说得太满",
                "reason": "当前板块 summary facts 尚未显示出稳定分层信号，更适合作为候选输入和持续监控，不适合夸大成强治理裁判。",
            }
        )
    else:
        recommendations.append(
            {
                "priority": "P1",
                "title": "保留板块 facts-only 输入并继续周度复核",
                "reason": "已有部分板块 summary 字段显示基础分层价值，但边界和样本仍需持续观察；当前最合适的是继续 facts-only 使用，不自动升级为强裁决层。",
            }
        )
    return recommendations[:3]


def generate_sector_env_validation_report(
    *,
    window_days: int = 365,
    as_of_date: str | None = None,
    write: bool = True,
    config: SectorValidationConfig | None = None,
) -> JsonDict:
    cfg = config or SectorValidationConfig()
    run_id = uuid.uuid4().hex[:12]
    end_ts = pd.to_datetime(as_of_date or datetime.now().date())
    start_ts = end_ts - pd.Timedelta(days=max(90, int(window_days)))
    start_s = start_ts.strftime("%Y%m%d")
    end_s = end_ts.strftime("%Y%m%d")

    calibration_snapshot = load_sector_env_calibration_snapshot()
    report: JsonDict = {
        "schema_version": SECTOR_ENV_VALIDATION_SCHEMA_VERSION,
        "run_id": run_id,
        "generated_at_utc": _utc_now_iso(),
        "facts_only": True,
        "status": "no_data",
        "inputs": {
            "window_days": int(window_days),
            "requested_as_of_date": end_s,
            "requested_start_date": start_s,
            "validation_config": asdict(cfg),
        },
        "model_context": {
            "sector_env_calibration_version": SECTOR_ENV_CALIBRATION_VERSION,
            "sector_summary_feature_set_version": SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION,
            "calibration_ready": bool(calibration_snapshot.get("ready")),
            "sector_env_model_version_id": str(calibration_snapshot.get("model_version_id") or ""),
            "sector_env_model_source": str(calibration_snapshot.get("source") or ""),
        },
        "summary": {},
        "feature_checks": {},
        "recommendations": [],
    }

    udm = get_local_unified_data_manager()
    provider = SectorFeatureProvider(udm)
    frame = provider.build_global_sector_summary_feature_frame(start_date=start_s, end_date=end_s, member_date=end_s)
    diagnostics = provider.diagnostics()
    snapshot_dates = []
    try:
        getter = getattr(udm, "get_sector_member_snapshot_dates", None)
        if callable(getter):
            snapshot_dates = [str(x).strip() for x in getter() if str(x).strip()]
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        snapshot_dates = []
    if frame.empty:
        member_history_audit = _build_member_history_audit(
            udm=udm,
            snapshot_dates=snapshot_dates,
            data_start_compact="",
            data_end_compact="",
        )
        report["summary"] = {
            "summary_rows": 0,
            "data_start_date": "",
            "data_end_date": "",
            "member_snapshot_date_count": int(len(snapshot_dates)),
            "member_snapshot_oldest_date": str(snapshot_dates[0]) if snapshot_dates else "",
            "member_snapshot_latest_date": str(snapshot_dates[-1]) if snapshot_dates else "",
            "member_snapshot_requested_date": str(diagnostics.get("member_snapshot_requested_date") or ""),
            "member_snapshot_effective_date": str(diagnostics.get("member_snapshot_effective_date") or ""),
            "member_history_audit": member_history_audit,
            "historical_member_backfill_feasible": bool(
                member_history_audit.get("historical_member_backfill_feasible")
            ),
            "historical_member_backfill_reason": str(
                member_history_audit.get("historical_member_backfill_reason") or ""
            ),
            "ready_for_governed_reference": False,
            "claim_boundary": "no_sector_summary_data",
        }
        if write:
            _safe_write_json(SECTOR_ENV_VALIDATION_LAST_PATH, report)
        return report

    working = frame.copy().sort_index()
    working["future_sector_heat_strength_mean"] = _future_mean(
        _numeric_series_or_default(working, "sector_heat_strength"),
        int(cfg.future_horizon_days),
    )
    working["future_sector_breadth_ratio_mean"] = _future_mean(
        _numeric_series_or_default(working, "sector_breadth_ratio"),
        int(cfg.future_horizon_days),
    )
    feature_non_null_rates = {
        feature_name: float(_numeric_series_or_default(working, feature_name).notna().mean())
        for feature_name in SECTOR_SUMMARY_FEATURE_NAMES
    }
    feature_non_null_rate_mean = float(np.mean(list(feature_non_null_rates.values()))) if feature_non_null_rates else 0.0
    effective_date = _normalize_date(str(diagnostics.get("member_snapshot_effective_date") or "")) or ""
    data_start_date = str(working.index.min().date()) if len(working.index) else ""
    data_end_date = str(working.index.max().date()) if len(working.index) else ""
    data_start_compact = data_start_date.replace("-", "") if data_start_date else ""
    member_snapshot_proxy_window_used = bool(effective_date and data_start_compact and effective_date > data_start_compact)
    governed_candidate_start_compact = max([x for x in [data_start_compact, effective_date] if x], default="")
    governed_candidate_rows = 0
    if governed_candidate_start_compact:
        try:
            governed_candidate_rows = int((working.index >= pd.to_datetime(governed_candidate_start_compact)).sum())
        except (TypeError, ValueError):
            governed_candidate_rows = 0
    data_end_compact = data_end_date.replace("-", "") if data_end_date else ""
    member_history_audit = _build_member_history_audit(
        udm=udm,
        snapshot_dates=snapshot_dates,
        data_start_compact=data_start_compact,
        data_end_compact=data_end_compact,
    )

    ready_for_governed_reference = bool(
        len(working) >= int(cfg.min_rows_for_governed_reference)
        and feature_non_null_rate_mean >= float(cfg.min_feature_non_null_rate)
        and not bool(diagnostics.get("member_snapshot_fallback_used"))
        and not bool(diagnostics.get("member_snapshot_earliest_anchor_used"))
        and not member_snapshot_proxy_window_used
    )
    claim_boundary = "governed_reference_ready" if ready_for_governed_reference else "partial_evidence_only"
    if member_snapshot_proxy_window_used:
        claim_boundary = "research_only_member_snapshot_proxy"
    elif bool(diagnostics.get("member_snapshot_fallback_used")):
        claim_boundary = "research_only_member_snapshot_fallback"
    elif bool(diagnostics.get("member_snapshot_earliest_anchor_used")):
        claim_boundary = "research_only_member_snapshot_earliest_anchor"
    elif str(diagnostics.get("member_snapshot_missing_reason") or "").strip():
        claim_boundary = "partial_evidence_member_snapshot_missing"

    feature_checks: dict[str, JsonDict] = {
        feature_name: _build_feature_check(frame=working, feature_name=feature_name, cfg=cfg)
        for feature_name in SECTOR_SUMMARY_FEATURE_NAMES
    }
    resonance_shadow_summary = _build_resonance_shadow_summary(
        frame=working,
        calibration_snapshot=calibration_snapshot,
    )
    observed_feature_count = int(
        sum(
            1
            for payload in feature_checks.values()
            if isinstance(payload, dict) and bool(payload.get("observed_relation"))
        )
    )
    summary: JsonDict = {
        "summary_rows": int(len(working)),
        "data_start_date": data_start_date,
        "data_end_date": data_end_date,
        "feature_count": int(len(SECTOR_SUMMARY_FEATURE_NAMES)),
        "feature_non_null_rates": feature_non_null_rates,
        "feature_non_null_rate_mean": feature_non_null_rate_mean,
        "future_horizon_days": int(cfg.future_horizon_days),
        "observed_feature_count": observed_feature_count,
        "member_snapshot_date_count": int(len(snapshot_dates)),
        "member_snapshot_oldest_date": str(snapshot_dates[0]) if snapshot_dates else "",
        "member_snapshot_latest_date": str(snapshot_dates[-1]) if snapshot_dates else "",
        "calibration_ready": bool(calibration_snapshot.get("ready")),
        "member_snapshot_requested_date": str(diagnostics.get("member_snapshot_requested_date") or ""),
        "member_snapshot_effective_date": str(diagnostics.get("member_snapshot_effective_date") or ""),
        "member_snapshot_fallback_used": bool(diagnostics.get("member_snapshot_fallback_used")),
        "member_snapshot_earliest_anchor_used": bool(diagnostics.get("member_snapshot_earliest_anchor_used")),
        "member_snapshot_missing_reason": str(diagnostics.get("member_snapshot_missing_reason") or ""),
        "member_snapshot_proxy_window_used": member_snapshot_proxy_window_used,
        "governed_reference_candidate_start_date": (
            f"{governed_candidate_start_compact[:4]}-{governed_candidate_start_compact[4:6]}-{governed_candidate_start_compact[6:]}"
            if governed_candidate_start_compact
            else ""
        ),
        "governed_reference_candidate_rows": int(governed_candidate_rows),
        "member_history_audit": member_history_audit,
        "historical_member_backfill_feasible": bool(
            member_history_audit.get("historical_member_backfill_feasible")
        ),
        "historical_member_backfill_reason": str(
            member_history_audit.get("historical_member_backfill_reason") or ""
        ),
        "ready_for_governed_reference": ready_for_governed_reference,
        "claim_boundary": claim_boundary,
    }
    report["summary"] = summary
    report["feature_checks"] = feature_checks
    report["resonance_shadow_summary"] = resonance_shadow_summary
    report["recommendations"] = _build_recommendations(summary=summary, feature_checks=feature_checks)
    report["status"] = "ok" if ready_for_governed_reference else "research_only"

    if write:
        SECTOR_ENV_VALIDATION_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        history_day = str(summary.get("data_end_date") or "unknown").replace("-", "")
        history_path = SECTOR_ENV_VALIDATION_HISTORY_DIR / f"{history_day}_{run_id}_sector_env_validation.json"
        report["artifacts"] = {
            "last": str(SECTOR_ENV_VALIDATION_LAST_PATH).replace("\\", "/"),
            "history": str(history_path).replace("\\", "/"),
        }
        _safe_write_json(SECTOR_ENV_VALIDATION_LAST_PATH, report)
        _safe_write_json(history_path, report)

    return report


__all__ = [
    "SECTOR_ENV_VALIDATION_HISTORY_DIR",
    "SECTOR_ENV_VALIDATION_LAST_PATH",
    "SECTOR_ENV_VALIDATION_SCHEMA_VERSION",
    "SectorValidationConfig",
    "generate_sector_env_validation_report",
]
