"""
文件路径：zservices/training/sector_moneyflow_feature_research_service.py
文件名：sector_moneyflow_feature_research_service.py
文件职责：
- 基于 SSOT 截面数据与 ICIR 同口径统计，评估板块资金流候选字段是否值得继续研究；
- 显式对比“已退役旧字段”与“新候选字段”的数据质量、IC/IR、分层收益与冗余度；
- 只生成 research-only 证据，不直接改正式 LGBM / RL 主链。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import SupportsFloat, SupportsIndex

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
)
from share.contracts.sector_moneyflow_feature_contracts import (
    SECTOR_MONEYFLOW_RESEARCH_ONLY_FEATURE_NAMES,
    SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES,
    SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES,
)
from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
    SharedTraderDatasetRequest,
    SSOTRankerDatasetConfig,
    build_ssot_ranker_datasets_shared_scan,
)
from zservices.training.stock_selection_quality_service import (
    _calc_decile_daily,
    _calc_spearman_rank_ic,
    _calc_topk_returns,
)

READONLY_SECTOR_RESEARCH_EXCEPTIONS = (TypeError, ValueError, OverflowError)

_QUALITY_RUN_PREFIX = "sector_moneyflow_feature_research"
_CANONICAL_HORIZONS = (5, 10, 20, 60)
_RESEARCH_TRADER = "sector_moneyflow_research"
_CANDIDATE_FEATURES: tuple[str, ...] = (
    *SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES,
    *SECTOR_MONEYFLOW_RESEARCH_ONLY_FEATURE_NAMES,
)
_DEPRECATED_FEATURES: tuple[str, ...] = SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES
_BASELINE_FEATURES: tuple[str, ...] = (
    "industry_net_amount",
    "concept_net_amount",
    "sector_heat_strength",
    "sector_heat_persistence",
    "sector_breadth_ratio",
    "sector_concentration_hhi",
)
_COMPARE_FEATURES: tuple[str, ...] = _CANDIDATE_FEATURES + _DEPRECATED_FEATURES + _BASELINE_FEATURES

JsonDict = dict[str, object]


def _utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _resolve_as_of_date(raw: str | None = None) -> str:
    text = str(raw or "").strip()
    if text:
        if len(text) == 8 and text.isdigit():
            return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
        if len(text) == 10 and text[4] == "-" and text[7] == "-":
            return text
        raise ValueError(f"invalid_as_of_date:{raw!r}")
    return datetime.utcnow().strftime("%Y-%m-%d")


def _month_bounds_from_as_of(
    *,
    as_of_date: str,
    train_months: int,
    val_months: int,
    test_months: int,
) -> dict[str, int | str]:
    as_of_period = pd.Period(str(as_of_date)[:7], freq="M")
    test_end = as_of_period
    test_start = test_end - max(0, int(test_months) - 1)
    val_end = test_start - 1
    val_start = val_end - max(0, int(val_months) - 1)
    train_end = val_start - 1
    train_start = train_end - max(0, int(train_months) - 1)
    start_ymd = train_start.start_time.strftime("%Y%m%d")
    end_ymd = test_end.end_time.strftime("%Y%m%d")
    return {
        "train_month_start": int(train_start.strftime("%Y%m")),
        "train_month_end": int(train_end.strftime("%Y%m")),
        "val_month_start": int(val_start.strftime("%Y%m")),
        "val_month_end": int(val_end.strftime("%Y%m")),
        "test_month_start": int(test_start.strftime("%Y%m")),
        "test_month_end": int(test_end.strftime("%Y%m")),
        "start_yyyymmdd": str(start_ymd),
        "end_yyyymmdd": str(end_ymd),
    }


def _build_research_dataset_config(*, as_of_date: str) -> SSOTRankerDatasetConfig:
    bounds = _month_bounds_from_as_of(
        as_of_date=str(as_of_date),
        train_months=int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS),
        val_months=int(STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS),
        test_months=int(STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS),
    )
    return SSOTRankerDatasetConfig(
        feature_set_version=STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
        feature_cols=tuple(_COMPARE_FEATURES),
        train_month_start=int(bounds["train_month_start"]),
        train_month_end=int(bounds["train_month_end"]),
        val_month_start=int(bounds["val_month_start"]),
        val_month_end=int(bounds["val_month_end"]),
        test_month_start=int(bounds["test_month_start"]),
        test_month_end=int(bounds["test_month_end"]),
        start_yyyymmdd=str(bounds["start_yyyymmdd"]),
        end_yyyymmdd=str(bounds["end_yyyymmdd"]),
        embargo_trading_days=6,
    )


def _calc_pairwise_corr(frame: pd.DataFrame) -> dict[str, dict[str, float | None]]:
    out: dict[str, dict[str, float | None]] = {}
    cols = [str(c) for c in list(frame.columns)]
    for left in cols:
        out[left] = {}
        for right in cols:
            if left == right:
                out[left][right] = 1.0
                continue
            pair = frame[[left, right]].dropna()
            if len(pair) < 10:
                out[left][right] = None
                continue
            corr = pair.iloc[:, 0].corr(pair.iloc[:, 1], method="spearman")
            out[left][right] = float(corr) if corr is not None and np.isfinite(float(corr)) else None
    return out


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _float_or_default(value: object, default: float = 0.0) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(default)
        return float(value)
    except READONLY_SECTOR_RESEARCH_EXCEPTIONS:
        return float(default)


def _int_or_default(value: object, default: int = 0) -> int:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return int(default)
        return int(float(value))
    except READONLY_SECTOR_RESEARCH_EXCEPTIONS:
        return int(default)


def _array_parts_by_split(value: object) -> dict[str, list[np.ndarray]]:
    if not isinstance(value, dict):
        return {}
    out: dict[str, list[np.ndarray]] = {}
    for split, arrays in value.items():
        if isinstance(arrays, list):
            out[str(split)] = [np.asarray(item) for item in arrays]
    return out


def _future_return_parts_by_split(value: object) -> dict[str, dict[str, list[np.ndarray]]]:
    if not isinstance(value, dict):
        return {}
    out: dict[str, dict[str, list[np.ndarray]]] = {}
    for split, horizons in value.items():
        if not isinstance(horizons, dict):
            continue
        out[str(split)] = _array_parts_by_split(horizons)
    return out


def _string_parts_by_split(value: object) -> dict[str, list[str]]:
    if not isinstance(value, dict):
        return {}
    out: dict[str, list[str]] = {}
    for split, items in value.items():
        if isinstance(items, list):
            out[str(split)] = [str(item) for item in items]
    return out


def _screen_feature(
    *,
    feature_name: str,
    quality: JsonDict,
    redundancy: dict[str, dict[str, float | None]],
) -> JsonDict:
    horizons = _dict_or_empty(quality.get("horizons"))
    horizon_payloads = [_dict_or_empty(item) for item in horizons.values()]
    non_nan_ratio = _float_or_default(quality.get("non_nan_ratio"), 0.0)
    distinct_days = _int_or_default(quality.get("distinct_days"), 0)
    sample_days_max = max((_int_or_default(item.get("sample_days"), 0) for item in horizon_payloads), default=0)
    best_abs_ic = max((abs(_float_or_default(item.get("rank_ic_mean"), 0.0)) for item in horizon_payloads), default=0.0)
    best_abs_ir = max((abs(_float_or_default(item.get("ic_ir"), 0.0)) for item in horizon_payloads), default=0.0)
    best_abs_spread = max(
        (abs(_float_or_default(item.get("decile_spread"), 0.0)) for item in horizon_payloads), default=0.0
    )
    worst_topk_q10 = min((_float_or_default(item.get("topk_q10_return"), 0.0) for item in horizon_payloads), default=0.0)
    worst_topk_max_loss = min(
        (_float_or_default(item.get("topk_max_loss"), 0.0) for item in horizon_payloads), default=0.0
    )
    redundant_pairs = {
        str(k): float(v)
        for k, v in dict(redundancy.get(feature_name) or {}).items()
        if str(k) != str(feature_name) and v is not None and abs(float(v)) >= 0.95
    }
    data_ready = bool(non_nan_ratio >= 0.95 and distinct_days >= 20 and sample_days_max >= 20)
    signal_ready = bool(best_abs_ic >= 0.02 and best_abs_ir >= 0.10 and best_abs_spread >= 0.005)
    if not data_ready:
        status = "invalid_data"
    elif signal_ready and not redundant_pairs:
        status = "promising"
    elif signal_ready:
        status = "possibly_redundant"
    else:
        status = "weak"
    return {
        "status": status,
        "data_ready": bool(data_ready),
        "signal_ready": bool(signal_ready),
        "best_abs_rank_ic_mean": float(best_abs_ic),
        "best_abs_ic_ir": float(best_abs_ir),
        "best_abs_decile_spread": float(best_abs_spread),
        "worst_topk_q10_return": float(worst_topk_q10),
        "worst_topk_max_loss": float(worst_topk_max_loss),
        "tail_risk_warning": bool(worst_topk_q10 < 0.0 or worst_topk_max_loss < -0.10),
        "redundant_pairs": redundant_pairs,
    }


def build_sector_moneyflow_feature_research_snapshot_from_parts(
    *,
    as_of_date: str,
    feature_cols: list[str],
    parts_X: dict[str, list[np.ndarray]],
    future_return_parts: dict[str, dict[str, list[np.ndarray]]],
    group_as_of_dates: dict[str, list[str]],
    include_splits: tuple[str, ...] = ("val", "test"),
    topk: int = 10,
    metadata: JsonDict | None = None,
) -> JsonDict:
    feature_names = [str(x) for x in list(feature_cols or [])]
    feature_index = {name: idx for idx, name in enumerate(feature_names)}
    total_days = 0
    pooled_rows: list[pd.DataFrame] = []
    per_feature_day_values: dict[str, list[float]] = {name: [] for name in feature_names}
    per_feature_non_nan: dict[str, int] = {name: 0 for name in feature_names}
    per_feature_total: dict[str, int] = {name: 0 for name in feature_names}
    per_horizon_ic: dict[str, dict[str, list[float]]] = {
        name: {f"{int(h)}d": [] for h in _CANONICAL_HORIZONS} for name in feature_names
    }
    per_horizon_decile_top: dict[str, dict[str, list[float]]] = {
        name: {f"{int(h)}d": [] for h in _CANONICAL_HORIZONS} for name in feature_names
    }
    per_horizon_decile_bottom: dict[str, dict[str, list[float]]] = {
        name: {f"{int(h)}d": [] for h in _CANONICAL_HORIZONS} for name in feature_names
    }
    per_horizon_decile_mono: dict[str, dict[str, list[float]]] = {
        name: {f"{int(h)}d": [] for h in _CANONICAL_HORIZONS} for name in feature_names
    }
    per_horizon_topk: dict[str, dict[str, list[float]]] = {
        name: {f"{int(h)}d": [] for h in _CANONICAL_HORIZONS} for name in feature_names
    }

    for split in include_splits:
        split_key = str(split)
        groups = list(parts_X.get(split_key) or [])
        dates = [str(x) for x in list(group_as_of_dates.get(split_key) or [])]
        future_parts = dict(future_return_parts.get(split_key) or {})
        group_count = min(len(groups), len(dates))
        for group_index in range(group_count):
            X = np.asarray(groups[group_index], dtype=float)
            if X.ndim != 2 or X.shape[1] != len(feature_names) or X.shape[0] < 2:
                continue
            total_days += 1
            pooled_rows.append(pd.DataFrame(X, columns=feature_names))
            for name, idx in feature_index.items():
                col = np.asarray(X[:, idx], dtype=float)
                per_feature_total[name] += int(col.size)
                per_feature_non_nan[name] += int(np.isfinite(col).sum())
                finite_col = col[np.isfinite(col)]
                if finite_col.size > 0:
                    try:
                        per_feature_day_values[name].append(float(np.nanmean(finite_col)))
                    except READONLY_SECTOR_RESEARCH_EXCEPTIONS:
                        pass
            for horizon in _CANONICAL_HORIZONS:
                horizon_key = f"{int(horizon)}d"
                split_future_groups = list(future_parts.get(horizon_key) or [])
                if group_index >= len(split_future_groups):
                    continue
                future_group = np.asarray(split_future_groups[group_index], dtype=float)
                if future_group.size != X.shape[0]:
                    continue
                for name, idx in feature_index.items():
                    col = np.asarray(X[:, idx], dtype=float)
                    ic = _calc_spearman_rank_ic(col, future_group)
                    if ic is not None:
                        per_horizon_ic[name][horizon_key].append(float(ic))
                    decile = _calc_decile_daily(scores=col, future_returns=future_group)
                    if decile is not None:
                        top_ret, bottom_ret, monotonicity = decile
                        per_horizon_decile_top[name][horizon_key].append(float(top_ret))
                        per_horizon_decile_bottom[name][horizon_key].append(float(bottom_ret))
                        per_horizon_decile_mono[name][horizon_key].append(float(monotonicity))
                    topk_values = _calc_topk_returns(scores=col, future_returns=future_group, topk=int(topk))
                    if topk_values.size > 0:
                        per_horizon_topk[name][horizon_key].extend(float(x) for x in topk_values.tolist())

    pooled = pd.concat(pooled_rows, ignore_index=True) if pooled_rows else pd.DataFrame(columns=feature_names)
    redundancy = _calc_pairwise_corr(pooled[list(feature_names)]) if not pooled.empty else {}
    features_payload: JsonDict = {}
    for name in feature_names:
        horizons_payload: JsonDict = {}
        for horizon in _CANONICAL_HORIZONS:
            horizon_key = f"{int(horizon)}d"
            ic_values = np.asarray(per_horizon_ic[name][horizon_key], dtype=float)
            top_values = np.asarray(per_horizon_decile_top[name][horizon_key], dtype=float)
            bottom_values = np.asarray(per_horizon_decile_bottom[name][horizon_key], dtype=float)
            mono_values = np.asarray(per_horizon_decile_mono[name][horizon_key], dtype=float)
            topk_values = np.asarray(per_horizon_topk[name][horizon_key], dtype=float)
            ic_mean = float(np.mean(ic_values)) if ic_values.size > 0 else 0.0
            ic_std = float(np.std(ic_values)) if ic_values.size > 0 else 0.0
            horizons_payload[horizon_key] = {
                "sample_days": int(ic_values.size),
                "rank_ic_mean": float(ic_mean),
                "rank_ic_std": float(ic_std),
                "ic_ir": float(ic_mean / ic_std) if ic_std > 1e-12 else 0.0,
                "positive_rate": float(np.mean(ic_values > 0.0)) if ic_values.size > 0 else 0.0,
                "coverage": float(ic_values.size / max(1, total_days)),
                "decile_spread": float(np.mean(top_values - bottom_values))
                if top_values.size > 0 and bottom_values.size > 0
                else 0.0,
                "decile_monotonicity": float(np.mean(mono_values)) if mono_values.size > 0 else 0.0,
                "topk_avg_return": float(np.mean(topk_values)) if topk_values.size > 0 else 0.0,
                "topk_q10_return": float(np.quantile(topk_values, 0.1)) if topk_values.size > 0 else 0.0,
                "topk_max_loss": float(np.min(topk_values)) if topk_values.size > 0 else 0.0,
            }
        quality = {
            "non_nan_ratio": float(per_feature_non_nan[name] / max(1, per_feature_total[name])),
            "distinct_days": int(len({round(float(x), 8) for x in per_feature_day_values[name]})),
            "horizons": horizons_payload,
        }
        features_payload[name] = {
            "quality": quality,
            "screening": _screen_feature(feature_name=name, quality=quality, redundancy=redundancy),
        }

    return {
        "research_run_id": f"{_QUALITY_RUN_PREFIX}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}",
        "generated_at_utc": _utc_now_iso(),
        "as_of_date": str(as_of_date),
        "methodology": {
            "scope": "research_only",
            "dataset_builder": "build_ssot_ranker_datasets_shared_scan",
            "feature_set_version": STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
            "include_splits": [str(x) for x in include_splits],
            "canonical_horizons_days": [int(x) for x in _CANONICAL_HORIZONS],
            "screening_rules": {
                "data_ready": "non_nan_ratio>=0.95 and distinct_days>=20 and max(sample_days)>=20",
                "signal_ready": "max_abs(rank_ic_mean)>=0.02 and max_abs(ic_ir)>=0.10 and max_abs(decile_spread)>=0.005",
                "redundancy_warn": "abs(spearman_corr)>=0.95",
            },
            "notes": [
                "ICIR 只做第一层研究筛选，不替代 offline_eval / RL 对照。",
                "筛选时同时看数据质量、Rank IC/IR、decile spread 与冗余相关性，避免只看单一指标。",
            ],
        },
        "feature_catalog": {
            "candidate_features": list(_CANDIDATE_FEATURES),
            "deprecated_reference_features": list(_DEPRECATED_FEATURES),
            "baseline_compare_features": list(_BASELINE_FEATURES),
        },
        "window_summary": {
            "group_days_total": int(total_days),
            "feature_count": int(len(feature_names)),
        },
        "features": features_payload,
        "redundancy_spearman": redundancy,
        "metadata": dict(metadata or {}),
    }


def build_sector_moneyflow_feature_research_snapshot(
    *,
    as_of_date: str | None = None,
    include_splits: tuple[str, ...] = ("val", "test"),
    topk: int = 10,
) -> JsonDict:
    resolved_as_of = _resolve_as_of_date(as_of_date)
    cfg = _build_research_dataset_config(as_of_date=resolved_as_of)
    request = SharedTraderDatasetRequest(
        trader_type=_RESEARCH_TRADER,
        cfg=cfg,
        encode_relevance=lambda ys: [0 for _ in ys],
        include_splits=tuple(str(x) for x in include_splits if str(x)),
    )
    parts_by_trader, stats_by_trader = build_ssot_ranker_datasets_shared_scan(requests=[request], progress_callback=None)
    parts = _dict_or_empty(parts_by_trader.get(_RESEARCH_TRADER))
    if not parts:
        raise ValueError("sector_moneyflow_research_empty_parts")
    return build_sector_moneyflow_feature_research_snapshot_from_parts(
        as_of_date=resolved_as_of,
        feature_cols=list(cfg.feature_cols),
        parts_X=_array_parts_by_split(parts.get("parts_X")),
        future_return_parts=_future_return_parts_by_split(parts.get("future_return_parts")),
        group_as_of_dates=_string_parts_by_split(parts.get("group_as_of_dates")),
        include_splits=tuple(str(x) for x in include_splits if str(x)),
        topk=int(topk),
        metadata={
            "dataset_stats": _dict_or_empty(stats_by_trader.get(_RESEARCH_TRADER)),
            "window_bounds": {
                "train_month_start": int(cfg.train_month_start),
                "train_month_end": int(cfg.train_month_end),
                "val_month_start": int(cfg.val_month_start),
                "val_month_end": int(cfg.val_month_end),
                "test_month_start": int(cfg.test_month_start),
                "test_month_end": int(cfg.test_month_end),
                "start_yyyymmdd": str(cfg.start_yyyymmdd),
                "end_yyyymmdd": str(cfg.end_yyyymmdd),
            },
        },
    )


def persist_sector_moneyflow_feature_research_snapshot(
    *,
    runtime_dir: Path | str,
    snapshot: JsonDict,
    history_only: bool = False,
) -> dict[str, str]:
    base_dir = Path(runtime_dir)
    base_dir.mkdir(parents=True, exist_ok=True)
    history_dir = base_dir / "sector_moneyflow_feature_research_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    run_id = str(snapshot.get("research_run_id") or f"{_QUALITY_RUN_PREFIX}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}")
    history_path = history_dir / f"{run_id}.json"
    history_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    last_path = base_dir / "sector_moneyflow_feature_research_last.json"
    if not history_only:
        last_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "last_path": str(last_path.as_posix()),
        "history_path": str(history_path.as_posix()),
    }


__all__ = [
    "build_sector_moneyflow_feature_research_snapshot",
    "build_sector_moneyflow_feature_research_snapshot_from_parts",
    "persist_sector_moneyflow_feature_research_snapshot",
]
