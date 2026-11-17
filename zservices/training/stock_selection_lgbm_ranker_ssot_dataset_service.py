"""
文件路径：zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py
文件名：stock_selection_lgbm_ranker_ssot_dataset_service.py
文件职责：
- 从本地 SSOT（trad_data/unified/raw/stock/stock_daily/daily 的“按日快照”）重建历史截面训练样本；
- 严格对齐阶段一标签口径（K1：open(t+1) -> open(t+1+5)，成本后）与可交易性过滤（filter_universe_tradable_as_of_snapshot）；
- 输出为“按交易日分组”的 ranker 训练输入（每组一个交易日的截面样本），供 LGBMRanker 训练/验证/测试使用。

设计约束（反脑裂）：
- 不引入新数据源；只读本地 SSOT；
- 训练 split 规则由上游传入（遵守 `docs/architecture/STOCK_SELECTION_TRAINING_GOVERNANCE.md` 的 K7 时间切分规则）；
- relevance 编码策略由上游传入（避免在此处复制/分叉训练语义）。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import pickle
import time
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from types import FunctionType
from typing import SupportsFloat, SupportsIndex, TypedDict, cast

import numpy as np
import pandas as pd

from config.path_manager import PathManager
from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
    STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR,
    STOCK_SELECTION_PRICE_ADJUSTMENT_RAW,
)
from share.contracts.sector_moneyflow_feature_contracts import (
    SECTOR_MONEYFLOW_HISTORY_ONLY_FEATURE_NAMES,
    SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES,
)
from share.utils.stock_basic_snapshot import load_latest_stock_basic_snapshot, normalize_industry_name
from share.utils.stock_selection_feature_builders import (
    build_stock_selection_adjusted_price_stock_behavior_features_from_arrays,
)
from share.utils.stock_selection_supervised_features import (
    build_ranker_label_from_multi_horizon_outcomes,
    build_ranker_label_from_window,
    calc_max_intraday_drawdown,
    is_multi_horizon_ranker_label_family,
    neutralize_labels_by_industry,
    requires_experimental_multi_horizon_label_gate,
    resolve_ranker_label_maturity_horizon_days,
)
from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot
from share.validation import (
    append_pandera_readonly_alert,
    get_pandera_readonly_alerts_path,
    validate_feature_matrix_contract,
)
from zinfra.logging import get_logger
from zservices.data.trad_data_snapshot_runtime import read_snapshot_generation_marker
from zservices.trading.stock_selection_service import filter_universe_tradable_as_of_snapshot
from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers as _scan_helpers

logger = get_logger(__name__)


def _bind_service_export(function: FunctionType) -> FunctionType:
    rebound = FunctionType(
        function.__code__,
        globals(),
        function.__name__,
        function.__defaults__,
        function.__closure__,
    )
    rebound.__kwdefaults__ = function.__kwdefaults__
    rebound.__annotations__ = dict(function.__annotations__)
    rebound.__doc__ = function.__doc__
    rebound.__module__ = __name__
    return rebound


for _name in _scan_helpers.SERVICE_EXPORT_NAMES:
    _value = getattr(_scan_helpers, _name)
    globals()[_name] = _bind_service_export(_value) if isinstance(_value, FunctionType) else _value

_resolve_feature_version_flags = _scan_helpers._resolve_feature_version_flags
_load_dataset_support_context = _scan_helpers._load_dataset_support_context
_load_daily_auxiliary_context = _scan_helpers._load_daily_auxiliary_context
_yyyymmdd_to_iso = _scan_helpers._yyyymmdd_to_iso
_add_build_profile_elapsed = _scan_helpers._add_build_profile_elapsed
_frame_row_map_by_date = _scan_helpers._frame_row_map_by_date
_resolve_structure_intent_tmp_dir = _bind_service_export(cast(FunctionType, _scan_helpers._resolve_structure_intent_tmp_dir))
_structure_intent_lgbm_roots = _bind_service_export(cast(FunctionType, _scan_helpers._structure_intent_lgbm_roots))
_read_structure_intent_report = _bind_service_export(cast(FunctionType, _scan_helpers._read_structure_intent_report))
_STRUCTURE_INTENT_LGBM_CONTRACT_VERSION = _scan_helpers._STRUCTURE_INTENT_LGBM_CONTRACT_VERSION
_STRUCTURE_INTENT_LGBM_ALLOWED_FEATURES = _scan_helpers._STRUCTURE_INTENT_LGBM_ALLOWED_FEATURES
_STRUCTURE_INTENT_LGBM_CONSUMER = _scan_helpers._STRUCTURE_INTENT_LGBM_CONSUMER
_LEGACY_FULLSCOPE_STRUCTURE_INTENT_SCHEMA_VERSION = _scan_helpers._LEGACY_FULLSCOPE_STRUCTURE_INTENT_SCHEMA_VERSION
select_latest_structure_intent_report_per_snapshot_date = (
    _scan_helpers.select_latest_structure_intent_report_per_snapshot_date
)
_is_lgbm_selector_structure_report_allowed = _bind_service_export(
    cast(FunctionType, _scan_helpers._is_lgbm_selector_structure_report_allowed)
)
_load_structure_intent_symbol_readout_by_date = _bind_service_export(
    cast(FunctionType, _scan_helpers._load_structure_intent_symbol_readout_by_date)
)

# Raw selector diagnostics must include every formal trader label horizon. The
# stable label is 12d, while the quality board keeps its coarser 5/10/20/60d view.
_R1_FUTURE_RETURN_HORIZONS = (5, 10, 12, 20, 60)
_DAILY_SNAPSHOT_READ_RETRY_ATTEMPTS = 3
_DAILY_SNAPSHOT_READ_RETRY_SLEEP_SECONDS = 0.15
_DAILY_SNAPSHOT_READ_FAILURE_SAMPLE_LIMIT = 12
_SHARED_SCAN_CHECKPOINT_SCHEMA_VERSION = "shared_dataset_scan_checkpoint_v2_fina_pit_identity"
_PANDERA_WARNING_ONLY = "warning-only"
_PANDERA_FAIL_FAST = "fail-fast"
_V7_SECTOR_RESONANCE_CANDIDATE = "stock_selection_features_v7_sector_resonance_candidate"
_V8_LARGE_ORDER_FLOW_CANDIDATE = "stock_selection_features_v8_large_order_flow_candidate"
_V9_STRUCTURE_INTENT_CANDIDATE = "stock_selection_features_v9_structure_intent_candidate"
_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE = "stock_selection_features_v10_1_market_heat_plus_structure_candidate"
_V10_2A_MARKET_HEAT_CANDIDATE = "stock_selection_features_v10_2a_market_heat_candidate"
_V10_2B_STRUCTURE_CANDIDATE = "stock_selection_features_v10_2b_structure_candidate"
_V11_STRUCTURE_STABLE_HEAT = "stock_selection_features_v11_structure_stable_heat"
_V11_1_ENERGY_PROFILE_CANDIDATE = "stock_selection_features_v11_1_energy_profile_candidate"
_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC = "stock_selection_features_v11_1_energy_profile_trader_specific"
_UNIVERSE_POLICY_ALL_TRADABLE_V1 = "all_tradable_v1"
_UNIVERSE_POLICY_HISTORICAL_STOCK_POOL_V1 = "historical_stock_pool_v1"
_HISTORICAL_POOL_RAW_AMOUNT_WINDOW_DAYS = 60
READONLY_DATASET_EXCEPTIONS = (
    RuntimeError,
    OSError,
    UnicodeDecodeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    pd.errors.ParserError,
    pd.errors.EmptyDataError,
)

_FloatLike = str | bytes | bytearray | SupportsFloat | SupportsIndex
JsonDict = dict[str, object]


class SkippedNewFeaturePayload(TypedDict):
    feature: str
    status: str
    readiness_status: str
    coverage_gate_required: bool


class FailingNewFeaturePayload(TypedDict):
    feature: str
    non_nan_ratio: float
    min_non_nan_ratio: float


class FeatureCoverageGateResult(TypedDict):
    passed: bool
    min_non_nan_ratio: float
    base_feature_cols: list[str]
    new_feature_cols: list[str]
    gated_new_feature_cols: list[str]
    skipped_new_features: list[SkippedNewFeaturePayload]
    unregistered_new_features: list[str]
    non_nan_ratio_by_feature: dict[str, float]
    failing_new_features: list[FailingNewFeaturePayload]


def _dict_str_any(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(k): v for k, v in value.items()}


def _mutable_json_child(payload: JsonDict, key: str) -> JsonDict:
    raw = payload.get(str(key))
    if isinstance(raw, dict):
        return raw
    child: JsonDict = {}
    payload[str(key)] = child
    return child


def _increment_stats_counter(stats: JsonDict, section: str, key: str, amount: int = 1) -> None:
    node = _mutable_json_child(stats, str(section))
    node[str(key)] = _int_or_zero(node.get(str(key))) + int(amount)


def _append_split_payload(parts: JsonDict, section: str, split: str, value: object) -> None:
    section_node = _mutable_json_child(parts, str(section))
    raw_items = section_node.get(str(split))
    items = raw_items if isinstance(raw_items, list) else []
    items.append(value)
    section_node[str(split)] = items


def _append_nested_split_payload(parts: JsonDict, section: str, split: str, key: str, value: object) -> None:
    section_node = _mutable_json_child(parts, str(section))
    split_node = _mutable_json_child(section_node, str(split))
    raw_items = split_node.get(str(key))
    items = raw_items if isinstance(raw_items, list) else []
    items.append(value)
    split_node[str(key)] = items


def _list_any(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []
FACTS_ONLY_LABEL_NEUTRALIZATION_EXCEPTIONS = (
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    OverflowError,
)
_SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "sector_heat_persistence_3d",
    "sector_heat_persistence_7d",
    "sector_heat_persistence_10d",
    "sector_heat_persistence_20d",
    "sector_heat_3d_signal",
    "sector_heat_5d_signal",
    "sector_heat_7d_signal",
    "sector_heat_10d_signal",
    "sector_heat_20d_signal",
    "sector_heat_resonance_score",
)
_LARGE_ORDER_FLOW_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "large_order_buy_ratio",
    "large_order_net_buy_ratio",
    "large_order_net_buy_amount",
)
_STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "structure_pullback_quality",
    "structure_distribution_risk_score",
)
_MARKET_HEAT_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "relative_strength_20d",
    "volume_ratio_10d",
)
_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "relative_strength_20d",
    "volume_ratio_10d",
    "structure_pullback_quality",
    "structure_distribution_risk_score",
)
_ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "amount_ratio_10v10",
    "volume_ratio_10v10",
    "energy_confirm_uptrend",
    "energy_stall_risk",
    "quiet_pullback_quality",
)


def _emit_pandera_feature_matrix_readonly_alert(
    *,
    feature_frame: pd.DataFrame,
    feature_cols: tuple[str, ...],
    as_of_date: str,
    split: str,
    enabled: bool | None = None,
    strictness: str = _PANDERA_WARNING_ONLY,
) -> str | None:
    report = validate_feature_matrix_contract(
        feature_frame,
        feature_cols,
        enabled=enabled,
    )
    if report is None or report.is_valid:
        return None
    report_path = append_pandera_readonly_alert(
        source="zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service",
        data_type="stock_selection_feature_matrix",
        contract_name="stock_selection_feature_matrix",
        report=report,
        extra={
            "module": "stock_selection_lgbm_ranker_ssot_dataset_service",
            "as_of_date": str(as_of_date),
            "split": str(split),
            "feature_count": int(len(feature_cols)),
            "strictness": str(strictness),
        },
    )
    messages = [str(getattr(issue, "message", "")).strip() for issue in report.issues[:5]]
    preview = "; ".join(msg for msg in messages if msg) or "unknown validation error"
    if strictness == _PANDERA_FAIL_FAST:
        raise ValueError(
            "stock_selection feature matrix Pandera 契约校验失败并按 fail-fast 中止 "
            f"[as_of_date={as_of_date}, split={split}, errors={int(report.error_files)}, preview={preview}, report_path={report_path or ''}]"
        )
    logger.warning(
        "stock_selection feature matrix Pandera 契约校验发现问题，但当前保持只读告警 [as_of_date=%s, split=%s, errors=%s, preview=%s, report_path=%s]",
        str(as_of_date),
        str(split),
        int(report.error_files),
        preview,
        str(report_path or ""),
    )
    return report_path


def _normalize_pandera_strictness(strictness: str | None) -> str:
    raw = str(strictness or _PANDERA_WARNING_ONLY).strip().lower()
    if raw in {"fail-fast", "fail_fast", "error", "raise"}:
        return _PANDERA_FAIL_FAST
    return _PANDERA_WARNING_ONLY


def _sector_feature_to_ranker_row(sector_feature: object, *, include_rates: bool = False) -> JsonDict:
    row: JsonDict = {
        "sector_pct_change": getattr(sector_feature, "sector_pct_change", None),
        "sector_turnover_rate": getattr(sector_feature, "sector_turnover_rate", None),
        "sector_count": getattr(sector_feature, "sector_count", 0),
        "industry_net_amount": getattr(sector_feature, "industry_net_amount", None),
        "industry_flow_balance_ratio": getattr(sector_feature, "industry_flow_balance_ratio", None),
        "industry_net_amount_per_company": getattr(sector_feature, "industry_net_amount_per_company", None),
        "concept_net_amount": getattr(sector_feature, "concept_net_amount", None),
        "concept_flow_balance_ratio": getattr(sector_feature, "concept_flow_balance_ratio", None),
    }
    if include_rates:
        row.update(
            {
                "industry_net_amount_rate": getattr(sector_feature, "industry_net_amount_rate", None),
                "concept_net_amount_rate": getattr(sector_feature, "concept_net_amount_rate", None),
                "concept_net_amount_per_company": getattr(sector_feature, "concept_net_amount_per_company", None),
            }
        )
    return row


def _merge_sector_summary_row(
    sector_row: Mapping[str, object] | None,
    sector_summary_row: Mapping[str, object] | None,
) -> JsonDict | None:
    if isinstance(sector_summary_row, Mapping) and sector_summary_row:
        out = dict(sector_row or {})
        out.update(sector_summary_row)
        return out
    return dict(sector_row) if isinstance(sector_row, Mapping) else None


def _iso_to_yyyymmdd(iso: str) -> str:
    s = str(iso).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s.replace("-", "")[:8]
    if len(s) >= 8 and s[:8].isdigit():
        return s[:8]
    raise ValueError(f"invalid iso date: {iso!r}")


def _month_yyyymm(iso_date: str) -> int:
    # e.g. 2024-11-05 -> 202411
    ymd = _iso_to_yyyymmdd(iso_date)
    return int(ymd[:6])


def _iter_stock_daily_snapshot_paths(
    *,
    daily_dir: Path,
    start_yyyymmdd: str,
    end_yyyymmdd: str,
) -> list[Path]:
    """Return sorted daily snapshot paths within [start,end] by filename prefix YYYYMMDD."""
    if not daily_dir.exists():
        return []
    s0 = str(start_yyyymmdd).replace("-", "")[:8]
    s1 = str(end_yyyymmdd).replace("-", "")[:8]
    out: list[Path] = []
    for p in daily_dir.glob("*_stock_daily.csv"):
        name = p.name
        if len(name) < 8 or not name[:8].isdigit():
            continue
        td = name[:8]
        if td < s0 or td > s1:
            continue
        out.append(p)
    out.sort(key=lambda x: x.name)
    return out


def _prepend_feature_warmup_paths(*, daily_dir: Path, paths: list[Path], warmup_trading_days: int) -> list[Path]:
    requested = max(0, int(warmup_trading_days))
    if requested == 0 or not paths or not daily_dir.exists():
        return list(paths)
    first_name = paths[0].name[:8]
    prior = sorted(
        [
            path
            for path in daily_dir.glob("*_stock_daily.csv")
            if len(path.name) >= 8 and path.name[:8].isdigit() and path.name[:8] < first_name
        ],
        key=lambda path: path.name,
    )
    return [*prior[-requested:], *paths]


def _read_daily_snapshot_csv_with_retry(path: Path) -> tuple[pd.DataFrame | None, JsonDict | None]:
    last_error: Exception | None = None
    for attempt in range(1, int(_DAILY_SNAPSHOT_READ_RETRY_ATTEMPTS) + 1):
        try:
            frame = pd.read_csv(
                path,
                usecols=["trade_date", "symbol", "open", "high", "low", "close", "volume", "amount"],
            )
            return frame, None
        except READONLY_DATASET_EXCEPTIONS as exc:  # pragma: no cover
            last_error = exc
            if attempt >= int(_DAILY_SNAPSHOT_READ_RETRY_ATTEMPTS):
                break
            time.sleep(float(_DAILY_SNAPSHOT_READ_RETRY_SLEEP_SECONDS))
    error = last_error if isinstance(last_error, Exception) else RuntimeError("daily_snapshot_read_failed")
    return None, {
        "snapshot_file": str(path).replace("\\", "/"),
        "snapshot_date": str(path.name[:8]),
        "error_type": type(error).__name__,
        "error_message": str(error),
        "attempts": int(_DAILY_SNAPSHOT_READ_RETRY_ATTEMPTS),
    }


def _int_or_zero(value: object) -> int:
    if not isinstance(value, _FloatLike):
        return 0
    try:
        return int(float(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def _float_or_zero(value: object) -> float:
    if not isinstance(value, _FloatLike):
        return 0.0
    try:
        out = float(value or 0.0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return float(out) if math.isfinite(out) else 0.0


def _record_snapshot_read_success(stats: JsonDict) -> None:
    stats["snapshot_read_success_days"] = _int_or_zero(stats.get("snapshot_read_success_days")) + 1


def _record_snapshot_read_failure(*, stats: JsonDict, failure: Mapping[str, object]) -> None:
    stats["snapshot_read_failed_days"] = _int_or_zero(stats.get("snapshot_read_failed_days")) + 1
    samples = stats.get("snapshot_read_failure_samples")
    if not isinstance(samples, list):
        samples = []
    if len(samples) < int(_DAILY_SNAPSHOT_READ_FAILURE_SAMPLE_LIMIT):
        samples.append(
            {
                "snapshot_date": str(failure.get("snapshot_date") or ""),
                "snapshot_file": str(failure.get("snapshot_file") or ""),
                "error_type": str(failure.get("error_type") or ""),
                "error_message": str(failure.get("error_message") or ""),
                "attempts": _int_or_zero(failure.get("attempts")),
            }
        )
    stats["snapshot_read_failure_samples"] = samples


def _resolve_stock_daily_daily_snapshot_dir() -> Path:
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return raw_root / "stock" / "stock_daily" / "daily"


def _resolve_adj_factor_daily_snapshot_dir() -> Path:
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return raw_root / "stock" / "adj_factor" / "daily"


def _load_exact_adj_factor_map(as_of_yyyymmdd: str) -> tuple[dict[str, float], JsonDict]:
    day = str(as_of_yyyymmdd or "").strip().replace("-", "")[:8]
    path = _resolve_adj_factor_daily_snapshot_dir() / f"{day}_adj_factor.csv"
    if not path.exists():
        raise ValueError(f"adjusted_price_data_not_ready:missing_adj_factor_snapshot:{day}")
    try:
        frame = pd.read_csv(path, usecols=["symbol", "date", "adj_factor"])
    except (OSError, ValueError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise ValueError(f"adjusted_price_data_not_ready:invalid_adj_factor_snapshot:{day}:{exc}") from exc
    if frame.empty:
        raise ValueError(f"adjusted_price_data_not_ready:empty_adj_factor_snapshot:{day}")
    symbols = frame["symbol"].astype(str).str.strip()
    dates = frame["date"].astype(str).str.replace("-", "", regex=False).str[:8]
    factors = pd.to_numeric(frame["adj_factor"], errors="coerce")
    if bool(symbols.eq("").any()) or bool(dates.ne(day).any()):
        raise ValueError(f"adjusted_price_data_not_ready:adj_factor_identity_mismatch:{day}")
    if bool(symbols.duplicated(keep=False).any()):
        raise ValueError(f"adjusted_price_data_not_ready:duplicate_adj_factor_symbol:{day}")
    if bool((~factors.gt(0.0)).any()):
        raise ValueError(f"adjusted_price_data_not_ready:nonpositive_adj_factor:{day}")
    factor_map = {str(symbol): float(factor) for symbol, factor in zip(symbols, factors, strict=True)}
    return factor_map, {
        "status": "ready",
        "snapshot_date": day,
        "path": str(path).replace("\\", "/"),
        "symbol_count": int(len(factor_map)),
    }


def _adjusted_price_factor_gap(
    *,
    as_of_yyyymmdd: str,
    required_symbols: set[str],
    adj_factor_map: Mapping[str, float],
) -> JsonDict | None:
    missing_symbols = sorted(
        symbol
        for symbol in required_symbols
        if not (
            symbol in adj_factor_map
            and math.isfinite(float(adj_factor_map[symbol]))
            and float(adj_factor_map[symbol]) > 0.0
        )
    )
    if not missing_symbols:
        return None
    sample = missing_symbols[:12]
    return {
        "status": "data_not_ready",
        "reason": "missing_required_adj_factor_symbols",
        "snapshot_date": str(as_of_yyyymmdd),
        "required_symbol_count": int(len(required_symbols)),
        "missing_symbol_count": int(len(missing_symbols)),
        "missing_symbol_samples": sample,
        "error": (
            "adjusted_price_data_not_ready:missing_required_adj_factor_symbols:"
            f"{as_of_yyyymmdd}:count={len(missing_symbols)}:sample={','.join(sample)}"
        ),
    }


def _record_adjusted_price_factor_gap(*, stats: JsonDict, diagnostic: Mapping[str, object]) -> None:
    stats["success"] = False
    stats["error"] = str(diagnostic.get("error") or "adjusted_price_data_not_ready")
    stats["adjusted_price_data_not_ready"] = dict(diagnostic)
    coverage = stats.get("price_adjustment_coverage")
    if isinstance(coverage, dict):
        coverage["missing_factor_day_count"] = _int_or_zero(coverage.get("missing_factor_day_count")) + 1
        coverage["missing_factor_symbol_count"] = _int_or_zero(diagnostic.get("missing_symbol_count"))
        samples = diagnostic.get("missing_symbol_samples")
        coverage["missing_factor_symbol_samples"] = (
            [str(item) for item in samples] if isinstance(samples, list | tuple) else []
        )


def _adjusted_market_return_20d_for_universe(
    *,
    df_day: pd.DataFrame,
    states: Mapping[str, _SymbolState],
    adj_factor_map: Mapping[str, float],
    universe_symbols: set[str],
) -> float:
    market_returns: list[float] = []
    for market_row in df_day.itertuples(index=False):
        market_sym = str(getattr(market_row, "symbol", "") or "").strip()
        if market_sym not in universe_symbols:
            continue
        market_state = states.get(market_sym)
        factor = float(adj_factor_map.get(market_sym, float("nan")))
        raw_close = _safe_float(getattr(market_row, "close", None))
        if market_state is None or len(market_state.close_hist) < 20:
            continue
        base_close = float(market_state.close_hist[-20])
        if not (
            math.isfinite(factor)
            and factor > 0.0
            and math.isfinite(raw_close)
            and raw_close > 0.0
            and base_close > 0.0
        ):
            continue
        market_returns.append(float(raw_close * factor / base_close - 1.0))
    if not market_returns:
        return float("nan")
    return float(np.mean(np.asarray(market_returns, dtype=float)))


def _uses_exact_adjusted_price(cfg: SSOTRankerDatasetConfig) -> bool:
    return (
        str(cfg.feature_set_version) == STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION
        and str(cfg.price_adjustment_semantics) == STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR
    )


def _resolve_fundamental_daily_snapshot_dir() -> Path:
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return raw_root / "stock" / "fundamental" / "daily"


def _resolve_margin_daily_snapshot_dir() -> Path:
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return raw_root / "stock" / "margin" / "daily"


def _resolve_fund_flow_snapshot_dir() -> Path:
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return raw_root / "fund" / "flow"


def _resolve_stock_basic_dir() -> Path:
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return raw_root / "stock" / "basic"


def _resolve_share_capital_daily_snapshot_dir() -> Path:
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return raw_root / "stock" / "share_capital" / "daily"


def _resolve_stock_namechange_dir() -> Path:
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return raw_root / "stock" / "namechange"


def _normalize_yyyymmdd(value: object, *, default: str) -> str:
    text = str(value or "").strip().replace("-", "")
    return text[:8] if len(text) >= 8 and text[:8].isdigit() else str(default)


def _load_historical_st_intervals(
    *,
    namechange_dir: Path,
    as_of_yyyymmdd: str,
) -> tuple[dict[str, list[tuple[str, str, str]]], set[str], JsonDict]:
    """Load the latest namechange snapshot available at the replay date.

    ``ann_date`` gates the business event itself, but later snapshots can add
    or revise rows whose announcement predates the replay date. Selecting a
    newer snapshot would therefore leak future corrections into a point-in-time
    universe.
    """
    requested = str(as_of_yyyymmdd or "").strip().replace("-", "")[:8]
    diag: JsonDict = {
        "status": "missing",
        "path": "",
        "snapshot_yyyymmdd": "",
        "as_of_yyyymmdd": requested,
        "snapshot_relation": "missing",
    }
    if not namechange_dir.exists():
        return {}, set(), diag
    candidates = [
        path
        for path in namechange_dir.glob("stock_namechange_*.csv")
        if len(path.stem) >= len("stock_namechange_") + 8
        and path.stem[len("stock_namechange_") : len("stock_namechange_") + 8].isdigit()
    ]
    if not candidates:
        return {}, set(), diag
    historical = [
        path
        for path in candidates
        if path.stem[len("stock_namechange_") : len("stock_namechange_") + 8] <= requested
    ]
    if not historical:
        diag["reason"] = "no_namechange_snapshot_at_or_before_as_of"
        return {}, set(), diag
    path = max(historical, key=lambda item: item.name)
    snapshot_yyyymmdd = path.stem[len("stock_namechange_") : len("stock_namechange_") + 8]
    try:
        frame = pd.read_csv(path, usecols=["ts_code", "name", "start_date", "end_date", "ann_date"])
    except (OSError, ValueError, pd.errors.ParserError, pd.errors.EmptyDataError):
        return {}, set(), diag
    if frame.empty:
        return {}, set(), diag
    intervals: dict[str, list[tuple[str, str, str]]] = {}
    covered_symbols: set[str] = set()
    for row in frame.itertuples(index=False):
        symbol = str(getattr(row, "ts_code", "") or "").strip()
        name = str(getattr(row, "name", "") or "").upper()
        if not symbol:
            continue
        covered_symbols.add(symbol)
        if "ST" not in name:
            continue
        start = _normalize_yyyymmdd(getattr(row, "start_date", ""), default="00000000")
        end = _normalize_yyyymmdd(getattr(row, "end_date", ""), default="99991231")
        announced = _normalize_yyyymmdd(getattr(row, "ann_date", ""), default=start)
        intervals.setdefault(symbol, []).append((start, end, announced))
    for values in intervals.values():
        values.sort()
    diag.update(
        {
            "status": "ok",
            "path": str(path).replace("\\", "/"),
            "snapshot_yyyymmdd": str(snapshot_yyyymmdd),
            "as_of_yyyymmdd": requested,
            "snapshot_relation": "historical",
            "row_count": int(len(frame)),
            "covered_symbol_count": int(len(covered_symbols)),
            "st_symbol_count": int(len(intervals)),
        }
    )
    return intervals, covered_symbols, diag


@dataclass
class _HistoricalStockPoolEvaluator:
    """Rebuild only stock-pool membership. It never writes or transforms model features."""

    st_intervals_by_symbol: dict[str, list[tuple[str, str, str]]]
    namechange_covered_symbols: set[str]
    share_capital_dir: Path
    float_cap_threshold_billion: float
    avg_amount_threshold_wan: float
    price_threshold_yuan: float
    amount_history_by_symbol: dict[str, deque[float]]

    def prime_amount_history(self, paths: list[Path]) -> None:
        for path in paths[-_HISTORICAL_POOL_RAW_AMOUNT_WINDOW_DAYS:]:
            try:
                frame = pd.read_csv(path, usecols=["symbol", "amount"])
            except (OSError, ValueError, pd.errors.ParserError, pd.errors.EmptyDataError):
                continue
            self._append_raw_amounts(frame)

    def _append_raw_amounts(self, frame: pd.DataFrame) -> None:
        for row in frame.itertuples(index=False):
            symbol = str(getattr(row, "symbol", "") or "").strip()
            amount = _safe_float(getattr(row, "amount", None))
            if not symbol or not math.isfinite(amount):
                continue
            history = self.amount_history_by_symbol.setdefault(
                symbol,
                deque(maxlen=_HISTORICAL_POOL_RAW_AMOUNT_WINDOW_DAYS),
            )
            history.append(float(amount))

    def eligible_symbols(self, *, df_day: pd.DataFrame, as_of_yyyymmdd: str) -> tuple[set[str], JsonDict]:
        self._append_raw_amounts(df_day)
        try:
            share_path = self.share_capital_dir / f"{as_of_yyyymmdd}_share_capital.csv"
            share_frame = pd.read_csv(share_path, usecols=["symbol", "float_market_value"])
            float_mv_by_symbol = {
                str(row.symbol): _safe_float(getattr(row, "float_market_value", None))
                for row in share_frame.itertuples(index=False)
                if str(getattr(row, "symbol", "") or "").strip()
            }
            share_status = "ok"
        except (OSError, ValueError, pd.errors.ParserError, pd.errors.EmptyDataError):
            float_mv_by_symbol = {}
            share_status = "missing"

        eligible: set[str] = set()
        excluded: dict[str, int] = {
            "missing_namechange_coverage": 0,
            "st": 0,
            "float_cap": 0,
            "avg_amount": 0,
            "price": 0,
        }
        for row in df_day.itertuples(index=False):
            symbol = str(getattr(row, "symbol", "") or "").strip()
            if not symbol:
                continue
            if symbol not in self.namechange_covered_symbols:
                excluded["missing_namechange_coverage"] += 1
                continue
            if any(
                announced <= as_of_yyyymmdd and start <= as_of_yyyymmdd <= end
                for start, end, announced in self.st_intervals_by_symbol.get(symbol, [])
            ):
                excluded["st"] += 1
                continue
            raw_float_mv = float_mv_by_symbol.get(symbol, float("nan"))
            if math.isfinite(raw_float_mv) and raw_float_mv / 10000.0 < self.float_cap_threshold_billion:
                excluded["float_cap"] += 1
                continue
            amounts = self.amount_history_by_symbol.get(symbol)
            avg_amount = float(sum(amounts) / len(amounts)) if amounts else float("nan")
            if math.isfinite(avg_amount) and avg_amount < self.avg_amount_threshold_wan:
                excluded["avg_amount"] += 1
                continue
            close = _safe_float(getattr(row, "close", None))
            if math.isfinite(close) and close < self.price_threshold_yuan:
                excluded["price"] += 1
                continue
            eligible.add(symbol)
        return eligible, {
            "policy_id": _UNIVERSE_POLICY_HISTORICAL_STOCK_POOL_V1,
            "source": "historical_namechange_plus_raw_amount_plus_share_capital",
            "share_capital_snapshot_status": share_status,
            "input_count": int(len(df_day)),
            "eligible_count": int(len(eligible)),
            "excluded_by_reason": excluded,
            "thresholds": {
                "float_cap_threshold_billion": float(self.float_cap_threshold_billion),
                "avg_amount_threshold_wan": float(self.avg_amount_threshold_wan),
                "price_threshold_yuan": float(self.price_threshold_yuan),
                "raw_amount_window_days": int(_HISTORICAL_POOL_RAW_AMOUNT_WINDOW_DAYS),
            },
        }


@dataclass(frozen=True)
class SSOTRankerDatasetConfig:
    # Label semantics (K1)
    label_version: str = "label_v2_open_open_h5"
    label_family: str = "raw_return_v1"
    entry_delay_days: int = 1
    horizon_days: int = 5
    commission: float = 0.0
    slippage: float = 0.0
    risk_adjusted_label: bool = False
    risk_adjusted_epsilon: float = 0.005
    industry_neutral_label: bool = False
    tail_risk_threshold: float = 0.08
    allow_experimental_multi_horizon_label: bool = False

    # Features semantics（默认必须对齐当前正式 SSOT，而不是历史 v2）
    feature_set_version: str = STOCK_SELECTION_LGBM_FEATURE_SET_VERSION
    price_adjustment_semantics: str = STOCK_SELECTION_PRICE_ADJUSTMENT_RAW
    feature_cols: tuple[str, ...] = (
        "atr_20d",
        "avg_amount_60d",
        "avg_volume_60d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "volatility_20d",
    )

    # K7 time split windows (month-based, inclusive)
    train_month_start: int = 202211
    train_month_end: int = 202410
    val_month_start: int = 202411
    val_month_end: int = 202510
    test_month_start: int = 202511
    test_month_end: int = 202602  #实际 end 由外部传入（以本地数据 max_date 为准）
    train_window_months: int | None = None
    val_window_months: int | None = None
    test_window_months: int | None = None

    # Exact date ranges are reserved for rolling prequential OOS. When any
    # boundary is supplied, all six must be supplied; month splits must not
    # silently reinterpret a weekly examination window.
    train_date_start: str = ""
    train_date_end: str = ""
    val_date_start: str = ""
    val_date_end: str = ""
    test_date_start: str = ""
    test_date_end: str = ""
    # Only the shared fact-cache seed spans the union of fold ranges. Its
    # temporary labels are discarded; every formal fold rebuilds strict splits.
    allow_overlapping_exact_split_ranges_for_fact_cache_seed: bool = False
    feature_warmup_trading_days: int = 0

    # Purge/embargo around split boundaries (derived from max forward horizon/holding period)
    embargo_trading_days: int = 6  # default = entry_delay_days + horizon_days

    # Snapshot day window (tight bounds are enforced by caller)
    start_yyyymmdd: str = "20221101"
    end_yyyymmdd: str = "20260209"

    # Universe is independent from feature_set_version. Production continues
    # to use all_tradable_v1 until a pool-policy candidate has its own
    # prequential OOS evidence.
    universe_policy_id: str = _UNIVERSE_POLICY_ALL_TRADABLE_V1
    stock_pool_float_cap_threshold_billion: float = 12.0
    stock_pool_avg_amount_threshold_wan: float = 5000.0
    stock_pool_price_threshold_yuan: float = 1.0
    target_encoding: str = "per_group_quantile_0_4"


@dataclass(frozen=True)
class SharedTraderDatasetRequest:
    trader_type: str
    cfg: SSOTRankerDatasetConfig
    encode_relevance: Callable[[list[float]], list[int]]
    include_splits: tuple[str, ...] = ("train", "val", "test")


@dataclass
class _PendingRow:
    as_of_date: str
    is_tradable: bool
    feats: dict[str, float] | None


def _pending_row_matches_emit_date(*, pending: _PendingRow, emit_date: str) -> bool:
    """Reject labels whose per-symbol observations skipped global trading days."""
    return bool(str(emit_date or "")) and str(pending.as_of_date or "") == str(emit_date)


@dataclass
class _SymbolState:
    prev_close: float | None
    close_hist: deque[float]
    open_feature_hist: deque[float]
    vol_hist: deque[float]
    amt_hist: deque[float]
    raw_volume_feature_hist: deque[float]
    raw_amount_feature_hist: deque[float]
    ret1_hist: deque[float]
    tr_hist: deque[float]
    margin_buy_hist: deque[float]
    high_feature_hist: deque[float]
    low_feature_hist: deque[float]
    high_hist: deque[float]
    low_hist: deque[float]
    # Rolling aggregates (to keep dataset build tractable; avoid per-row list/np conversions)
    vol_sum_60: float
    amt_sum_60: float
    ret_sum_20: float
    ret_sq_sum_20: float
    tr_sum_20: float
    open_hist: deque[float]
    pending: deque[_PendingRow]
    feature_date_hist: deque[str]
    current_price_factor: float


def _new_symbol_state(*, lookahead_days: int) -> _SymbolState:
    future_diag_lookahead = max(int(lookahead_days), 1 + max(_R1_FUTURE_RETURN_HORIZONS))
    return _SymbolState(
        prev_close=None,
        close_hist=deque(maxlen=61),
        open_feature_hist=deque(maxlen=61),
        vol_hist=deque(maxlen=60),
        amt_hist=deque(maxlen=60),
        raw_volume_feature_hist=deque(maxlen=61),
        raw_amount_feature_hist=deque(maxlen=61),
        ret1_hist=deque(maxlen=20),
        tr_hist=deque(maxlen=20),
        margin_buy_hist=deque(maxlen=6),
        high_feature_hist=deque(maxlen=61),
        low_feature_hist=deque(maxlen=61),
        vol_sum_60=0.0,
        amt_sum_60=0.0,
        ret_sum_20=0.0,
        ret_sq_sum_20=0.0,
        tr_sum_20=0.0,
        open_hist=deque(maxlen=max(1, int(future_diag_lookahead))),
        high_hist=deque(maxlen=max(1, int(future_diag_lookahead))),
        low_hist=deque(maxlen=max(1, int(future_diag_lookahead))),
        pending=deque(maxlen=max(1, int(future_diag_lookahead))),
        feature_date_hist=deque(maxlen=61),
        current_price_factor=1.0,
    )


def _shared_scan_checkpoint_sha256(payload: object) -> str:
    raw = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _shared_scan_checkpoint_file_identity(paths: Sequence[Path]) -> list[JsonDict]:
    rows: list[JsonDict] = []
    for path in paths:
        try:
            stat = path.stat()
        except OSError:
            rows.append({"name": str(path.name), "missing": True})
            continue
        rows.append(
            {
                "name": str(path.name),
                "size": int(stat.st_size),
            }
        )
    return rows


def _shared_scan_snapshot_generation_identity() -> JsonDict:
    try:
        unified_root = PathManager().get_data_dir()
    except (OSError, RuntimeError, TypeError, ValueError):
        return {"status": "unavailable"}
    return read_snapshot_generation_marker(unified_root=unified_root)


def _write_shared_scan_checkpoint(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{time.monotonic_ns()}.tmp"
    )
    try:
        with temporary.open("wb") as handle:
            pickle.dump(payload, handle, protocol=pickle.HIGHEST_PROTOCOL)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(6):
            try:
                temporary.replace(path)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.1 * (2**attempt))
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _read_shared_scan_checkpoint(path: Path) -> JsonDict | None:
    if not path.is_file():
        return None
    try:
        with path.open("rb") as handle:
            payload = pickle.load(handle)
    except (OSError, EOFError, pickle.PickleError, TypeError, ValueError, AttributeError):
        return None
    return dict(payload) if isinstance(payload, Mapping) else None


def _append_roll_sum(q: deque[float], *, x: float, current_sum: float) -> float:
    """Append into a fixed-size deque and maintain rolling sum (assumes q.maxlen is set)."""
    if q.maxlen is not None and len(q) >= int(q.maxlen):
        try:
            current_sum -= float(q[0])
        except (IndexError, TypeError, ValueError, OverflowError):
            pass
    q.append(float(x))
    return float(current_sum + float(x))


def _append_roll_sum_sq(
    q: deque[float],
    *,
    x: float,
    current_sum: float,
    current_sq_sum: float,
) -> tuple[float, float]:
    """Append into a fixed-size deque and maintain rolling sum and sum of squares."""
    if q.maxlen is not None and len(q) >= int(q.maxlen):
        try:
            old = float(q[0])
            current_sum -= old
            current_sq_sum -= old * old
        except (IndexError, TypeError, ValueError, OverflowError):
            pass
    q.append(float(x))
    current_sum += float(x)
    current_sq_sum += float(x) * float(x)
    return float(current_sum), float(current_sq_sum)


def _calc_features_from_state(st: _SymbolState) -> dict[str, float] | None:
    # Require enough history to compute the full v2 feature set.
    if len(st.close_hist) < 61:
        return None
    if len(st.vol_hist) < 60 or len(st.amt_hist) < 60:
        return None
    if len(st.ret1_hist) < 20:
        return None

    close_now = float(st.close_hist[-1])
    # Required features
    avg_amount_60d = float(st.amt_sum_60 / 60.0)
    avg_volume_60d = float(st.vol_sum_60 / 60.0)
    # ddof=0 std from rolling sums
    n = 20.0
    mu = float(st.ret_sum_20 / n)
    var = float(st.ret_sq_sum_20 / n - mu * mu)
    if var < 0.0:
        var = 0.0
    volatility_20d = float(math.sqrt(var))

    def _ret(w: int) -> float:
        w2 = int(w)
        if w2 <= 0:
            return float("nan")
        base = float(st.close_hist[-1 - w2])
        if base <= 0.0:
            return float("nan")
        return float(close_now / base - 1.0)

    r5 = _ret(5)
    r10 = _ret(10)
    r20 = _ret(20)
    r60 = _ret(60)

    feats: dict[str, float] = {
        "avg_amount_60d": avg_amount_60d,
        "avg_volume_60d": avg_volume_60d,
        "volatility_20d": volatility_20d,
        "return_5d": r5,
        "return_10d": r10,
        "return_20d": r20,
        "return_60d": r60,
        # Optional in code, but we keep the column for stable training schema.
        "atr_20d": (
            float(st.tr_sum_20 / 20.0 / st.current_price_factor)
            if len(st.tr_hist) >= 20 and st.current_price_factor > 0.0
            else float("nan")
        ),
    }
    # Facts-only: if any required feature becomes non-finite, drop the row (do not impute).
    required = [
        feats["avg_amount_60d"],
        feats["avg_volume_60d"],
        feats["volatility_20d"],
        feats["return_5d"],
        feats["return_10d"],
        feats["return_20d"],
        feats["return_60d"],
    ]
    if not all(math.isfinite(float(x)) for x in required):
        return None
    return feats


def _safe_float(v: object) -> float:
    if not isinstance(v, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return float("nan")
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return float("nan")
    return float(x) if math.isfinite(x) else float("nan")


def _state_to_price_frame(st: _SymbolState, *, symbol: str) -> pd.DataFrame:
    size = min(
        len(st.close_hist),
        len(st.feature_date_hist),
        len(st.open_feature_hist),
        len(st.high_feature_hist),
        len(st.low_feature_hist),
        len(st.raw_volume_feature_hist),
        len(st.raw_amount_feature_hist),
        61,
    )
    if size <= 0:
        return pd.DataFrame()
    rows = {
        "trade_date": list(st.feature_date_hist)[-size:],
        "symbol": [str(symbol)] * size,
        "open": list(st.open_feature_hist)[-size:],
        "high": list(st.high_feature_hist)[-size:],
        "low": list(st.low_feature_hist)[-size:],
        "close": list(st.close_hist)[-size:],
        "volume": list(st.raw_volume_feature_hist)[-size:],
        "amount": list(st.raw_amount_feature_hist)[-size:],
    }
    return pd.DataFrame(rows)


def _record_price_feature_state(
    *,
    st: _SymbolState,
    as_of_date: str,
    price_factor: float,
    open_price: float,
    high_price: float,
    low_price: float,
    close_price: float,
    raw_volume: float,
    raw_amount: float,
) -> None:
    st.current_price_factor = float(price_factor)
    st.close_hist.append(float(close_price))
    st.feature_date_hist.append(str(as_of_date))
    if math.isfinite(open_price):
        st.open_feature_hist.append(float(open_price))
    if math.isfinite(high_price):
        st.high_feature_hist.append(float(high_price))
    if math.isfinite(low_price):
        st.low_feature_hist.append(float(low_price))
    st.raw_volume_feature_hist.append(float(raw_volume) if math.isfinite(raw_volume) else float("nan"))
    st.raw_amount_feature_hist.append(float(raw_amount))


def _update_symbol_rolling_state(
    *,
    st: _SymbolState,
    close: float,
    high: float,
    low: float,
    volume: float,
    raw_close: float,
    raw_amount: float,
    use_adjusted_price: bool,
    as_of_date: str,
    price_factor: float,
    open_price: float,
) -> None:
    """Update rolling OHLCV facts after today's row has been observed."""
    if math.isfinite(close) and close > 0.0:
        if st.prev_close is not None and float(st.prev_close) > 0.0:
            r1 = float(close / float(st.prev_close) - 1.0)
            st.ret_sum_20, st.ret_sq_sum_20 = _append_roll_sum_sq(
                st.ret1_hist,
                x=r1,
                current_sum=st.ret_sum_20,
                current_sq_sum=st.ret_sq_sum_20,
            )
            if math.isfinite(high) and math.isfinite(low):
                prev = float(st.prev_close)
                tr = max(abs(float(high - low)), abs(float(high - prev)), abs(float(low - prev)))
                if math.isfinite(tr):
                    st.tr_sum_20 = _append_roll_sum(st.tr_hist, x=float(tr), current_sum=st.tr_sum_20)
        st.prev_close = float(close)
        _record_price_feature_state(
            st=st,
            as_of_date=str(as_of_date),
            price_factor=float(price_factor),
            open_price=float(open_price),
            high_price=float(high),
            low_price=float(low),
            close_price=float(close),
            raw_volume=float(volume),
            raw_amount=float(raw_amount),
        )
    if math.isfinite(volume):
        st.vol_sum_60 = _append_roll_sum(st.vol_hist, x=float(volume), current_sum=st.vol_sum_60)
        amount_value = (
            raw_amount
            if use_adjusted_price and math.isfinite(raw_amount)
            else (float(raw_close * volume) if math.isfinite(raw_close) and raw_close > 0.0 else float("nan"))
        )
        if math.isfinite(amount_value):
            st.amt_sum_60 = _append_roll_sum(st.amt_hist, x=float(amount_value), current_sum=st.amt_sum_60)


def _build_adjusted_stock_behavior_row(
    *,
    st: _SymbolState,
    market_return_20d: float,
) -> dict[str, float] | None:
    return build_stock_selection_adjusted_price_stock_behavior_features_from_arrays(
        open_values=st.open_feature_hist,
        high_values=st.high_feature_hist,
        low_values=st.low_feature_hist,
        close_values=st.close_hist,
        volume_values=st.raw_volume_feature_hist,
        amount_values=st.raw_amount_feature_hist,
        market_return_20d=float(market_return_20d),
    )


def _build_adjusted_structure_intent_row(*, frame: pd.DataFrame) -> JsonDict:
    if frame.empty:
        return {}
    from zservices.preflight.structure_intent_phase1a_probe_service import (
        build_structure_intent_row_from_ohlcv,
    )

    return dict(
        build_structure_intent_row_from_ohlcv(
            ohlcv_df=frame,
            as_of_date=str(frame["trade_date"].iloc[-1]),
        )
        or {}
    )


def _calc_features_from_state_v3(
    *,
    st: _SymbolState,
    fund_row: Mapping[str, object] | None,
    industry_code: float | None,
    margin_row: Mapping[str, object] | None,
) -> dict[str, float] | None:
    """v3 = v2 + (fundamental + industry + margin).

    Facts-only: missing optional sources produce NaN columns, not row drop.
    """
    base = _calc_features_from_state(st)
    if base is None:
        return None
    feats: dict[str, float] = dict(base)

    fr = dict(fund_row or {})
    feats["pe_ttm"] = _safe_float(fr.get("pe_ttm"))
    feats["pb"] = _safe_float(fr.get("pb"))
    feats["ps_ttm"] = _safe_float(fr.get("ps_ttm"))
    feats["dv_ttm"] = _safe_float(fr.get("dv_ttm"))
    feats["turnover_rate_f"] = _safe_float(fr.get("turnover_rate_f"))

    total_mv = _safe_float(fr.get("total_mv"))
    circ_mv = _safe_float(fr.get("circ_mv"))
    feats["total_mv_log"] = float("nan") if not (math.isfinite(total_mv) and total_mv > 0.0) else float(math.log(total_mv))
    feats["circ_mv_log"] = float("nan") if not (math.isfinite(circ_mv) and circ_mv > 0.0) else float(math.log(circ_mv))

    ind = _safe_float(industry_code)
    feats["industry_code"] = float(ind) if math.isfinite(ind) else float("nan")

    mr = dict(margin_row or {})
    mb = _safe_float(mr.get("margin_balance"))
    feats["margin_balance_ratio"] = (
        float(mb / circ_mv)
        if (math.isfinite(mb) and math.isfinite(circ_mv) and circ_mv > 0.0 and mb >= 0.0)
        else float("nan")
    )

    chg = float("nan")
    if st.margin_buy_hist and len(st.margin_buy_hist) >= 6:
        b0 = _safe_float(st.margin_buy_hist[0])
        b1 = _safe_float(st.margin_buy_hist[-1])
        if math.isfinite(b0) and math.isfinite(b1) and b0 > 0.0:
            chg = float(b1 / b0 - 1.0)
    feats["margin_buy_chg_5d"] = float(chg) if math.isfinite(chg) else float("nan")

    return feats


def _calc_features_from_state_v4(
    *,
    st: _SymbolState,
    fund_row: Mapping[str, object] | None,
    industry_code: float | None,
    margin_row: Mapping[str, object] | None,
    fina_row: Mapping[str, object] | None,
) -> dict[str, float] | None:
    """v4 = v3 + fina_indicator(PIT). Missing optional sources produce NaN columns."""
    feats = _calc_features_from_state_v3(
        st=st,
        fund_row=fund_row,
        industry_code=industry_code,
        margin_row=margin_row,
    )
    if feats is None:
        return None
    fr = dict(fina_row or {})
    feats["roe"] = _safe_float(fr.get("roe"))
    feats["gross_margin"] = _safe_float(fr.get("gross_margin"))
    feats["debt_to_assets"] = _safe_float(fr.get("debt_to_assets"))
    feats["ocf_to_or"] = _safe_float(fr.get("ocf_to_or"))
    feats["current_ratio"] = _safe_float(fr.get("current_ratio"))
    return feats


def _resolve_market_env_feature_row(market_env_row: Mapping[str, object] | None) -> dict[str, float]:
    from share.contracts.market_env_contracts import (
        D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
        build_market_env_probability_observation_features,
    )

    payload = dict(market_env_row or {})
    direct = [_safe_float(payload.get(col)) for col in D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES]
    if any(math.isfinite(v) for v in direct):
        return {
            str(name): float(value) if math.isfinite(value) else float("nan")
            for name, value in zip(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES, direct, strict=True)
        }
    probability_distribution = payload.get("probability_distribution")
    if not isinstance(probability_distribution, Mapping):
        probability_distribution = payload.get("market_env_probability_distribution")
    if not isinstance(probability_distribution, Mapping):
        raw_json = payload.get("market_env_probability_distribution_json")
        if isinstance(raw_json, str):
            try:
                probability_distribution = json.loads(raw_json)
            except json.JSONDecodeError:
                probability_distribution = None
    values = build_market_env_probability_observation_features(
        probability_distribution=dict(probability_distribution) if isinstance(probability_distribution, Mapping) else None,
        market_env_confidence=_safe_float(payload.get("market_env_confidence")),
        market_trend_direction=str(payload.get("market_trend_direction") or ""),
        market_volatility_state=str(payload.get("market_volatility_state") or ""),
        drawdown_from_60d_high=_safe_float(payload.get("drawdown_from_60d_high")),
        rally_from_60d_low=_safe_float(payload.get("rally_from_60d_low")),
    )
    return {
        str(name): float(values[idx])
        for idx, name in enumerate(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES)
    }


def _calc_features_from_state_v5(
    *,
    st: _SymbolState,
    fund_row: Mapping[str, object] | None,
    industry_code: float | None,
    margin_row: Mapping[str, object] | None,
    fina_row: Mapping[str, object] | None,
    sector_row: Mapping[str, object] | None,
    market_env_row: Mapping[str, object] | None,
    stock_behavior_row: Mapping[str, object] | None,
) -> dict[str, float] | None:
    feats = _calc_features_from_state_v4(
        st=st,
        fund_row=fund_row,
        industry_code=industry_code,
        margin_row=margin_row,
        fina_row=fina_row,
    )
    if feats is None:
        return None
    if len(st.close_hist) < 61 or len(st.open_feature_hist) < 60 or len(st.high_feature_hist) < 60 or len(st.low_feature_hist) < 60:
        return None

    close_series = pd.Series(list(st.close_hist), dtype=float)
    high_series = pd.Series(list(st.high_feature_hist), dtype=float)
    ret_series = pd.Series(list(st.ret1_hist), dtype=float)

    ma5 = close_series.tail(5).mean()
    ma20 = close_series.tail(20).mean()
    ma60 = close_series.tail(60).mean()
    feats["ma_spread_5_20"] = float(ma5 / ma20 - 1.0) if math.isfinite(ma5) and math.isfinite(ma20) and ma20 != 0.0 else float("nan")
    feats["ma_spread_20_60"] = float(ma20 / ma60 - 1.0) if math.isfinite(ma20) and math.isfinite(ma60) and ma60 != 0.0 else float("nan")
    tail10 = ret_series.tail(10)
    feats["trend_persistence_10d"] = float((tail10 > 0.0).mean()) if len(tail10) >= 10 else float("nan")
    high20 = float(high_series.tail(20).max()) if len(high_series) >= 20 else float("nan")
    close_now = float(close_series.iloc[-1])
    feats["pullback_from_20d_high"] = (
        float(close_now / high20 - 1.0)
        if math.isfinite(high20) and high20 > 0.0
        else float("nan")
    )

    tail5 = ret_series.tail(5)
    feats["upside_capture_5d"] = float(tail5.clip(lower=0.0).mean()) if len(tail5) >= 5 else float("nan")
    feats["downside_capture_5d"] = float((-tail5.clip(upper=0.0)).mean()) if len(tail5) >= 5 else float("nan")
    close_tail6 = close_series.tail(6)
    if len(close_tail6) >= 6 and float(close_tail6.iloc[0]) > 0.0:
        path_ret = close_tail6 / float(close_tail6.iloc[0]) - 1.0
        mfe = float(path_ret.iloc[1:].max())
        mae = abs(float(path_ret.iloc[1:].min()))
    else:
        mfe = float("nan")
        mae = float("nan")
    feats["mfe_5d"] = float(mfe) if math.isfinite(mfe) else float("nan")
    feats["mae_5d"] = float(mae) if math.isfinite(mae) else float("nan")
    feats["profit_loss_asymmetry_5d"] = (
        float(mfe / (mae + 1e-6))
        if math.isfinite(mfe) and math.isfinite(mae)
        else float("nan")
    )

    sr = dict(sector_row or {})
    feats["sector_pct_change"] = _safe_float(sr.get("sector_pct_change", feats.get("sector_pct_change")))
    feats["sector_turnover_rate"] = _safe_float(sr.get("sector_turnover_rate", feats.get("sector_turnover_rate")))
    feats["sector_count"] = _safe_float(sr.get("sector_count", feats.get("sector_count")))
    feats["industry_net_amount"] = _safe_float(sr.get("industry_net_amount"))
    feats["industry_flow_balance_ratio"] = _safe_float(sr.get("industry_flow_balance_ratio"))
    feats["industry_net_amount_per_company"] = _safe_float(sr.get("industry_net_amount_per_company"))
    feats["concept_net_amount"] = _safe_float(sr.get("concept_net_amount"))
    feats["concept_flow_balance_ratio"] = _safe_float(sr.get("concept_flow_balance_ratio"))
    feats["concept_net_amount_per_company"] = _safe_float(sr.get("concept_net_amount_per_company"))
    feats["sector_heat_level_code"] = _safe_float(sr.get("sector_heat_level_code"))
    feats["sector_heat_strength"] = _safe_float(sr.get("sector_heat_strength"))
    feats["sector_heat_persistence"] = _safe_float(sr.get("sector_heat_persistence"))
    feats["sector_breadth_ratio"] = _safe_float(sr.get("sector_breadth_ratio"))
    feats["sector_concentration_hhi"] = _safe_float(sr.get("sector_concentration_hhi"))
    for name in SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES:
        feats[name] = _safe_float(sr.get(name))

    for key, value in _resolve_market_env_feature_row(market_env_row).items():
        feats[str(key)] = float(value) if math.isfinite(value) else float("nan")

    sbr = dict(stock_behavior_row or {})
    for col in (
        "amplitude_mean_20d",
        "gap_up_freq_20d",
        "limit_up_like_freq_60d",
        "long_upper_shadow_freq_20d",
        "long_lower_shadow_freq_20d",
        "turnover_spike_freq_20d",
        "return_skew_20d",
        "crash_tail_ratio_20d",
    ):
        feats[col] = _safe_float(sbr.get(col))
    return feats


def _calc_features_from_state_v6(
    *,
    st: _SymbolState,
    fund_row: Mapping[str, object] | None,
    industry_code: float | None,
    margin_row: Mapping[str, object] | None,
    fina_row: Mapping[str, object] | None,
    sector_row: Mapping[str, object] | None,
    market_env_row: Mapping[str, object] | None,
    stock_behavior_row: Mapping[str, object] | None,
) -> dict[str, float] | None:
    feats = _calc_features_from_state_v5(
        st=st,
        fund_row=fund_row,
        industry_code=industry_code,
        margin_row=margin_row,
        fina_row=fina_row,
        sector_row=sector_row,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    for key in SECTOR_MONEYFLOW_HISTORY_ONLY_FEATURE_NAMES:
        feats.pop(key, None)
    return feats


def _calc_features_from_state_v7_sector_resonance_candidate(
    *,
    st: _SymbolState,
    fund_row: Mapping[str, object] | None,
    industry_code: float | None,
    margin_row: Mapping[str, object] | None,
    fina_row: Mapping[str, object] | None,
    sector_row: Mapping[str, object] | None,
    market_env_row: Mapping[str, object] | None,
    stock_behavior_row: Mapping[str, object] | None,
) -> dict[str, float] | None:
    feats = _calc_features_from_state_v6(
        st=st,
        fund_row=fund_row,
        industry_code=industry_code,
        margin_row=margin_row,
        fina_row=fina_row,
        sector_row=sector_row,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    feats.pop("sector_heat_level_code", None)
    sr = dict(sector_row or {})
    for key in _SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES:
        feats[key] = _safe_float(sr.get(key))
    return feats


def _resolve_large_order_flow_features(fund_flow_row: Mapping[str, object] | None) -> dict[str, float]:
    row = dict(fund_flow_row or {})
    buy_lg = _safe_float(row.get("buy_lg_amount"))
    buy_elg = _safe_float(row.get("buy_elg_amount"))
    sell_lg = _safe_float(row.get("sell_lg_amount"))
    sell_elg = _safe_float(row.get("sell_elg_amount"))
    total_amount = 0.0
    for col in (
        "buy_sm_amount",
        "sell_sm_amount",
        "buy_md_amount",
        "sell_md_amount",
        "buy_lg_amount",
        "sell_lg_amount",
        "buy_elg_amount",
        "sell_elg_amount",
    ):
        value = _safe_float(row.get(col))
        if math.isfinite(value) and value > 0.0:
            total_amount += float(value)
    large_buy = sum(float(v) for v in (buy_lg, buy_elg) if math.isfinite(v) and v > 0.0)
    large_sell = sum(float(v) for v in (sell_lg, sell_elg) if math.isfinite(v) and v > 0.0)
    net_buy = float(large_buy - large_sell)
    return {
        "large_order_buy_ratio": float(large_buy / total_amount) if total_amount > 0.0 else float("nan"),
        "large_order_net_buy_ratio": float(net_buy / total_amount) if total_amount > 0.0 else float("nan"),
        "large_order_net_buy_amount": float(net_buy) if math.isfinite(net_buy) else float("nan"),
    }


def _calc_features_from_state_v8_large_order_flow_candidate(
    *,
    st: _SymbolState,
    fund_row: Mapping[str, object] | None,
    industry_code: float | None,
    margin_row: Mapping[str, object] | None,
    fina_row: Mapping[str, object] | None,
    sector_row: Mapping[str, object] | None,
    market_env_row: Mapping[str, object] | None,
    stock_behavior_row: Mapping[str, object] | None,
    fund_flow_row: Mapping[str, object] | None,
) -> dict[str, float] | None:
    feats = _calc_features_from_state_v6(
        st=st,
        fund_row=fund_row,
        industry_code=industry_code,
        margin_row=margin_row,
        fina_row=fina_row,
        sector_row=sector_row,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    feats.update(_resolve_large_order_flow_features(fund_flow_row))
    return feats


def _resolve_structure_intent_features(structure_intent_row: Mapping[str, object] | None) -> dict[str, float]:
    row = dict(structure_intent_row or {})
    raw_scores = row.get("structure_scores")
    scores = _dict_str_any(raw_scores) if isinstance(raw_scores, Mapping) else row
    return {
        "structure_pullback_quality": _safe_float(scores.get("pullback_quality")),
        "structure_distribution_risk_score": _safe_float(scores.get("distribution_risk_score")),
    }


def _calc_features_from_state_v9_structure_intent_candidate(
    *,
    st: _SymbolState,
    fund_row: Mapping[str, object] | None,
    industry_code: float | None,
    margin_row: Mapping[str, object] | None,
    fina_row: Mapping[str, object] | None,
    sector_row: Mapping[str, object] | None,
    market_env_row: Mapping[str, object] | None,
    stock_behavior_row: Mapping[str, object] | None,
    structure_intent_row: Mapping[str, object] | None,
) -> dict[str, float] | None:
    feats = _calc_features_from_state_v6(
        st=st,
        fund_row=fund_row,
        industry_code=industry_code,
        margin_row=margin_row,
        fina_row=fina_row,
        sector_row=sector_row,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    feats.update(_resolve_structure_intent_features(structure_intent_row))
    return feats


def _calc_features_from_state_v10_1_market_heat_plus_structure_candidate(
    *,
    st: _SymbolState,
    fund_row: Mapping[str, object] | None,
    industry_code: float | None,
    margin_row: Mapping[str, object] | None,
    fina_row: Mapping[str, object] | None,
    sector_row: Mapping[str, object] | None,
    market_env_row: Mapping[str, object] | None,
    stock_behavior_row: Mapping[str, object] | None,
    structure_intent_row: Mapping[str, object] | None,
) -> dict[str, float] | None:
    feats = _calc_features_from_state_v6(
        st=st,
        fund_row=fund_row,
        industry_code=industry_code,
        margin_row=margin_row,
        fina_row=fina_row,
        sector_row=sector_row,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    sbr = dict(stock_behavior_row or {})
    feats["relative_strength_20d"] = _safe_float(sbr.get("relative_strength_20d"))
    feats["volume_ratio_10d"] = _safe_float(sbr.get("volume_ratio_10d"))
    feats.update(_resolve_structure_intent_features(structure_intent_row))
    return feats


def _calc_features_from_state_v10_2a_market_heat_candidate(
    *,
    st: _SymbolState,
    fund_row: Mapping[str, object] | None,
    industry_code: float | None,
    margin_row: Mapping[str, object] | None,
    fina_row: Mapping[str, object] | None,
    sector_row: Mapping[str, object] | None,
    market_env_row: Mapping[str, object] | None,
    stock_behavior_row: Mapping[str, object] | None,
) -> dict[str, float] | None:
    feats = _calc_features_from_state_v6(
        st=st,
        fund_row=fund_row,
        industry_code=industry_code,
        margin_row=margin_row,
        fina_row=fina_row,
        sector_row=sector_row,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    sbr = dict(stock_behavior_row or {})
    feats["relative_strength_20d"] = _safe_float(sbr.get("relative_strength_20d"))
    feats["volume_ratio_10d"] = _safe_float(sbr.get("volume_ratio_10d"))
    return feats


def _calc_features_from_state_v10_2b_structure_candidate(
    *,
    st: _SymbolState,
    fund_row: Mapping[str, object] | None,
    industry_code: float | None,
    margin_row: Mapping[str, object] | None,
    fina_row: Mapping[str, object] | None,
    sector_row: Mapping[str, object] | None,
    market_env_row: Mapping[str, object] | None,
    stock_behavior_row: Mapping[str, object] | None,
    structure_intent_row: Mapping[str, object] | None,
) -> dict[str, float] | None:
    return _calc_features_from_state_v9_structure_intent_candidate(
        st=st,
        fund_row=fund_row,
        industry_code=industry_code,
        margin_row=margin_row,
        fina_row=fina_row,
        sector_row=sector_row,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
        structure_intent_row=structure_intent_row,
    )


def _calc_features_from_state_v11_1_energy_profile_candidate(
    *,
    st: _SymbolState,
    fund_row: Mapping[str, object] | None,
    industry_code: float | None,
    margin_row: Mapping[str, object] | None,
    fina_row: Mapping[str, object] | None,
    sector_row: Mapping[str, object] | None,
    market_env_row: Mapping[str, object] | None,
    stock_behavior_row: Mapping[str, object] | None,
    structure_intent_row: Mapping[str, object] | None,
) -> dict[str, float] | None:
    feats = _calc_features_from_state_v10_1_market_heat_plus_structure_candidate(
        st=st,
        fund_row=fund_row,
        industry_code=industry_code,
        margin_row=margin_row,
        fina_row=fina_row,
        sector_row=sector_row,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
        structure_intent_row=structure_intent_row,
    )
    if feats is None:
        return None
    sbr = dict(stock_behavior_row or {})
    for feature_name in _ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES:
        feats[str(feature_name)] = _safe_float(sbr.get(str(feature_name)))
    return feats


def _calc_open_to_open_label(
    *,
    open_entry: float,
    open_exit: float,
    commission: float,
    slippage: float,
) -> float | None:
    if open_entry <= 0.0:
        return None
    gross = float(open_exit / open_entry - 1.0)
    y = float(gross - 2.0 * float(commission + slippage))
    return y if math.isfinite(y) else None


def _explicit_split_date_ranges(cfg: SSOTRankerDatasetConfig) -> dict[str, tuple[str, str]] | None:
    ranges = {
        "train": (str(cfg.train_date_start or ""), str(cfg.train_date_end or "")),
        "val": (str(cfg.val_date_start or ""), str(cfg.val_date_end or "")),
        "test": (str(cfg.test_date_start or ""), str(cfg.test_date_end or "")),
    }
    populated = [bool(start or end) for start, end in ranges.values()]
    if not any(populated):
        return None
    if not all(start and end and start <= end for start, end in ranges.values()):
        raise ValueError("explicit_split_dates_require_complete_non_overlapping_ranges")
    ordered = ("train", "val", "test")
    if not bool(cfg.allow_overlapping_exact_split_ranges_for_fact_cache_seed):
        for left, right in zip(ordered[:-1], ordered[1:], strict=True):
            if ranges[left][1] >= ranges[right][0]:
                raise ValueError("explicit_split_dates_must_be_strictly_ordered")
    return ranges


def _split_of_as_of_date(cfg: SSOTRankerDatasetConfig, as_of_date: str) -> str | None:
    exact_ranges = _explicit_split_date_ranges(cfg)
    if exact_ranges is not None:
        value = str(as_of_date or "")
        for split, (start, end) in exact_ranges.items():
            if start <= value <= end:
                return split
        return None
    m = _month_yyyymm(as_of_date)
    if cfg.train_month_start <= m <= cfg.train_month_end:
        return "train"
    if cfg.val_month_start <= m <= cfg.val_month_end:
        return "val"
    if cfg.test_month_start <= m <= cfg.test_month_end:
        return "test"
    return None


def _build_purge_set(
    *,
    calendar_iso: list[str],
    boundary_month: int | None,
    boundary_date: str | None = None,
    embargo_trading_days: int,
) -> set[str]:
    """Purge/embargo days around an exact split boundary, or its legacy month equivalent."""
    if not calendar_iso:
        return set()
    idx = None
    for i, d in enumerate(calendar_iso):
        is_on_or_after_boundary = (
            str(d) >= str(boundary_date)
            if str(boundary_date or "")
            else (boundary_month is not None and _month_yyyymm(d) >= int(boundary_month))
        )
        if is_on_or_after_boundary:
            idx = i
            break
    if idx is None:
        return set()
    k = int(max(0, embargo_trading_days))
    lo = max(0, idx - k)
    hi = min(len(calendar_iso), idx + k)  # exclusive
    return set(calendar_iso[lo:hi])


def _init_ranker_dataset_stats(
    *,
    cfg: SSOTRankerDatasetConfig,
    daily_dir: Path,
    snapshot_days: int,
    lookahead: int,
    purge_set_days: int,
    pandera_strictness: str = _PANDERA_WARNING_ONLY,
) -> JsonDict:
    return {
        "success": True,
        "error": "",
        "daily_snapshot_dir": str(daily_dir).replace("\\", "/"),
        "pandera_readonly_alerts_path": str(get_pandera_readonly_alerts_path()).replace("\\", "/"),
        "pandera_validation_strictness": str(_normalize_pandera_strictness(pandera_strictness)),
        "snapshot_days": int(snapshot_days),
        "snapshot_read_success_days": 0,
        "snapshot_read_failed_days": 0,
        "snapshot_read_failure_samples": [],
        "snapshot_read_retry_attempts": int(_DAILY_SNAPSHOT_READ_RETRY_ATTEMPTS),
        "price_adjustment_semantics": str(
            getattr(cfg, "price_adjustment_semantics", STOCK_SELECTION_PRICE_ADJUSTMENT_RAW)
        ),
        "price_adjustment_coverage": {
            "factor_snapshot_dates": [],
            "factor_snapshot_count": 0,
            "missing_factor_day_count": 0,
        },
        "feature_warmup_trading_days_requested": int(cfg.feature_warmup_trading_days),
        "lookahead_trading_days": int(lookahead),
        "purge_set_days": int(purge_set_days),
        "splits": {"train": 0, "val": 0, "test": 0},
        "dropped_groups": {"purged": 0, "unknown_split": 0, "too_small": 0, "max_groups": 0},
        "dropped_rows": {"not_tradable": 0, "missing_features": 0, "missing_label": 0},
        "_future_return_diag_acc": {
            split: {
                f"{int(h)}d": {"future_return_sum": 0.0, "future_return_count": 0}
                for h in _R1_FUTURE_RETURN_HORIZONS
            }
            for split in ("train", "val", "test")
        },
        "_label_distribution_acc": {
            split: {
                "values": [],
                "pre_neutral_variance_sum": 0.0,
                "post_neutral_variance_sum": 0.0,
                "variance_group_count": 0,
            }
            for split in ("train", "val", "test")
        },
        "config": {
            "label_version": str(cfg.label_version),
            "label_family": str(getattr(cfg, "label_family", "raw_return_v1")),
            "target_encoding": str(
                getattr(cfg, "target_encoding", "per_group_quantile_0_4")
                or "per_group_quantile_0_4"
            ),
            "entry_delay_days": int(cfg.entry_delay_days),
            "horizon_days": int(cfg.horizon_days),
            "label_maturity_horizon_days": int(
                resolve_ranker_label_maturity_horizon_days(
                    label_family=str(getattr(cfg, "label_family", "raw_return_v1")),
                    fallback_horizon_days=int(cfg.horizon_days),
                )
            ),
            "effective_label_lookahead_trading_days": int(lookahead),
            "commission": float(cfg.commission),
            "slippage": float(cfg.slippage),
            "risk_adjusted_label": bool(getattr(cfg, "risk_adjusted_label", False)),
            "risk_adjusted_epsilon": float(getattr(cfg, "risk_adjusted_epsilon", 0.005) or 0.005),
            "industry_neutral_label": bool(getattr(cfg, "industry_neutral_label", False)),
            "tail_risk_threshold": float(getattr(cfg, "tail_risk_threshold", 0.08) or 0.08),
            "allow_experimental_multi_horizon_label": bool(
                getattr(cfg, "allow_experimental_multi_horizon_label", False)
            ),
            "feature_set_version": str(getattr(cfg, "feature_set_version", STOCK_SELECTION_LGBM_FEATURE_SET_VERSION)),
            "price_adjustment_semantics": str(
                getattr(cfg, "price_adjustment_semantics", STOCK_SELECTION_PRICE_ADJUSTMENT_RAW)
            ),
            "feature_cols": list(cfg.feature_cols),
            "train_months": [int(cfg.train_month_start), int(cfg.train_month_end)],
            "val_months": [int(cfg.val_month_start), int(cfg.val_month_end)],
            "test_months": [int(cfg.test_month_start), int(cfg.test_month_end)],
            "train_window_months": int(cfg.train_window_months) if cfg.train_window_months is not None else None,
            "val_window_months": int(cfg.val_window_months) if cfg.val_window_months is not None else None,
            "test_window_months": int(cfg.test_window_months) if cfg.test_window_months is not None else None,
            "feature_warmup_trading_days": int(cfg.feature_warmup_trading_days),
            "split_date_ranges": {
                split: {"start": start, "end": end}
                for split, (start, end) in (_explicit_split_date_ranges(cfg) or {}).items()
            },
            "start_yyyymmdd": str(cfg.start_yyyymmdd),
            "end_yyyymmdd": str(cfg.end_yyyymmdd),
            "embargo_trading_days": int(cfg.embargo_trading_days),
            "universe_policy_id": str(getattr(cfg, "universe_policy_id", _UNIVERSE_POLICY_ALL_TRADABLE_V1)),
            "stock_pool_thresholds": {
                "float_cap_threshold_billion": float(getattr(cfg, "stock_pool_float_cap_threshold_billion", 12.0)),
                "avg_amount_threshold_wan": float(getattr(cfg, "stock_pool_avg_amount_threshold_wan", 5000.0)),
                "price_threshold_yuan": float(getattr(cfg, "stock_pool_price_threshold_yuan", 1.0)),
            },
        },
    }


def _new_ranker_dataset_parts(
    *,
    feature_cols: Sequence[str],
    include_future_horizon_keys: bool = True,
) -> JsonDict:
    """Create the mutable per-trader dataset buffers used by the shared scan.

    Keeping this shape in one place prevents the scan and cache-slice paths from
    drifting while leaving the serialized dataset contract unchanged.
    """
    future_parts: dict[str, dict[str, list[object]]] = (
        {
            split: {f"{int(h)}d": [] for h in _R1_FUTURE_RETURN_HORIZONS}
            for split in ("train", "val", "test")
        }
        if include_future_horizon_keys
        else {split: {} for split in ("train", "val", "test")}
    )
    drawdown_parts: dict[str, dict[str, list[object]]] = (
        {
            split: {f"{int(h)}d": [] for h in _R1_FUTURE_RETURN_HORIZONS}
            for split in ("train", "val", "test")
        }
        if include_future_horizon_keys
        else {split: {} for split in ("train", "val", "test")}
    )
    return {
        "feature_cols": [str(value) for value in feature_cols],
        "parts_X": {"train": [], "val": [], "test": []},
        "parts_y": {"train": [], "val": [], "test": []},
        # Keep pre-neutral labels only for rebuildable exact-split cache slices.
        # They are never a model artifact or promotion evidence.
        "raw_label_parts": {"train": [], "val": [], "test": []},
        "group_symbols": {"train": [], "val": [], "test": []},
        "group_sizes": {"train": [], "val": [], "test": []},
        "group_as_of_dates": {"train": [], "val": [], "test": []},
        "future_return_parts": future_parts,
        "future_max_drawdown_parts": drawdown_parts,
    }


def _build_historical_stock_pool_evaluator(
    *,
    cfg: SSOTRankerDatasetConfig,
    daily_paths_before_window: list[Path],
    daily_paths_in_window: list[Path],
) -> tuple[_HistoricalStockPoolEvaluator | None, JsonDict]:
    policy_id = str(getattr(cfg, "universe_policy_id", _UNIVERSE_POLICY_ALL_TRADABLE_V1) or "").strip()
    if policy_id == _UNIVERSE_POLICY_ALL_TRADABLE_V1:
        return None, {"status": "disabled", "policy_id": _UNIVERSE_POLICY_ALL_TRADABLE_V1}
    if policy_id != _UNIVERSE_POLICY_HISTORICAL_STOCK_POOL_V1:
        return None, {"status": "invalid", "policy_id": policy_id}
    intervals, covered_symbols, namechange_diag = _load_historical_st_intervals(
        namechange_dir=_resolve_stock_namechange_dir(),
        as_of_yyyymmdd=str(cfg.end_yyyymmdd),
    )
    if str(namechange_diag.get("status") or "") != "ok":
        return None, {
            "status": "not_ready",
            "policy_id": _UNIVERSE_POLICY_HISTORICAL_STOCK_POOL_V1,
            "reason": "historical_namechange_snapshot_missing",
            "namechange_snapshot": namechange_diag,
        }
    share_capital_dir = _resolve_share_capital_daily_snapshot_dir()
    missing_share_capital_dates = [
        path.name[:8]
        for path in daily_paths_in_window
        if not (share_capital_dir / f"{path.name[:8]}_share_capital.csv").is_file()
    ]
    if missing_share_capital_dates:
        return None, {
            "status": "not_ready",
            "policy_id": _UNIVERSE_POLICY_HISTORICAL_STOCK_POOL_V1,
            "reason": "historical_share_capital_snapshot_missing",
            "missing_snapshot_count": int(len(missing_share_capital_dates)),
            "missing_snapshot_dates": missing_share_capital_dates[:20],
            "namechange_snapshot": namechange_diag,
        }
    evaluator = _HistoricalStockPoolEvaluator(
        st_intervals_by_symbol=intervals,
        namechange_covered_symbols=covered_symbols,
        share_capital_dir=share_capital_dir,
        float_cap_threshold_billion=float(getattr(cfg, "stock_pool_float_cap_threshold_billion", 12.0)),
        avg_amount_threshold_wan=float(getattr(cfg, "stock_pool_avg_amount_threshold_wan", 5000.0)),
        price_threshold_yuan=float(getattr(cfg, "stock_pool_price_threshold_yuan", 1.0)),
        amount_history_by_symbol={},
    )
    evaluator.prime_amount_history(daily_paths_before_window)
    return evaluator, {
        "status": "ready",
        "policy_id": _UNIVERSE_POLICY_HISTORICAL_STOCK_POOL_V1,
        "namechange_snapshot": namechange_diag,
        "raw_amount_prewarm_days": int(min(len(daily_paths_before_window), _HISTORICAL_POOL_RAW_AMOUNT_WINDOW_DAYS)),
    }


def _validate_label_family_preflight(*, cfg: SSOTRankerDatasetConfig) -> str | None:
    label_family = str(getattr(cfg, "label_family", "") or "").strip().lower()
    if requires_experimental_multi_horizon_label_gate(label_family) and not bool(
        getattr(cfg, "allow_experimental_multi_horizon_label", False)
    ):
        return f"multi_horizon_label_family_requires_research_only_gate:{label_family}"
    return None


def _effective_label_lookahead_trading_days(*, cfg: SSOTRankerDatasetConfig) -> int:
    return int(cfg.entry_delay_days) + int(
        resolve_ranker_label_maturity_horizon_days(
            label_family=str(getattr(cfg, "label_family", "raw_return_v1")),
            fallback_horizon_days=int(cfg.horizon_days),
        )
    )


def _effective_dataset_embargo_trading_days(*, cfg: SSOTRankerDatasetConfig) -> int:
    if _explicit_split_date_ranges(cfg) is not None:
        return max(0, int(cfg.embargo_trading_days))
    return max(int(cfg.embargo_trading_days), _effective_label_lookahead_trading_days(cfg=cfg))


def _calc_r1_future_returns_from_open_hist(
    *,
    open_hist: deque[float] | list[float],
    entry_delay_days: int,
    label_lookahead_days: int,
    commission: float,
    slippage: float,
) -> dict[int, float]:
    out: dict[int, float] = {}
    hist = list(open_hist or [])
    label_lookahead = max(1, int(label_lookahead_days))
    for horizon in _R1_FUTURE_RETURN_HORIZONS:
        outcome_lookahead = int(entry_delay_days) + int(horizon)
        if outcome_lookahead > label_lookahead or len(hist) < label_lookahead:
            out[int(horizon)] = float("nan")
            continue
        try:
            entry_index = int(len(hist) - label_lookahead)
            open_entry = float(hist[entry_index])
            open_exit = float(hist[entry_index + int(horizon)])
        except (IndexError, TypeError, ValueError, OverflowError):
            out[int(horizon)] = float("nan")
            continue
        y = _calc_open_to_open_label(
            open_entry=open_entry,
            open_exit=open_exit,
            commission=float(commission),
            slippage=float(slippage),
        )
        out[int(horizon)] = float(y) if y is not None and math.isfinite(float(y)) else float("nan")
    return out


def _calc_r1_future_max_drawdowns_from_window(
    *,
    high_hist: deque[float] | list[float],
    low_hist: deque[float] | list[float],
    entry_delay_days: int,
    label_lookahead_days: int,
) -> dict[int, float]:
    out: dict[int, float] = {}
    highs = list(high_hist or [])
    lows = list(low_hist or [])
    label_lookahead = max(1, int(label_lookahead_days))
    for horizon in _R1_FUTURE_RETURN_HORIZONS:
        outcome_lookahead = int(entry_delay_days) + int(horizon)
        if outcome_lookahead > label_lookahead or len(highs) < label_lookahead or len(lows) < label_lookahead:
            out[int(horizon)] = float("nan")
            continue
        try:
            entry_index = int(len(highs) - label_lookahead)
            exit_index = entry_index + int(horizon) + 1
            max_dd = calc_max_intraday_drawdown(
                highs=[float(x) for x in highs[entry_index:exit_index]],
                lows=[float(x) for x in lows[entry_index:exit_index]],
            )
        except (TypeError, ValueError, OverflowError):
            max_dd = None
        out[int(horizon)] = float(max_dd) if max_dd is not None and math.isfinite(float(max_dd)) else float("nan")
    return out


def _update_future_return_diag_acc(
    *,
    stats: JsonDict,
    split: str,
    future_returns_by_horizon: dict[int, list[float]],
) -> None:
    root = stats.get("_future_return_diag_acc")
    split_node = root.get(str(split)) if isinstance(root, Mapping) else None
    if not isinstance(split_node, Mapping):
        return
    for horizon in _R1_FUTURE_RETURN_HORIZONS:
        values = future_returns_by_horizon.get(int(horizon)) or []
        valid = [float(v) for v in values if math.isfinite(float(v))]
        if not valid:
            continue
        node = split_node.get(f"{int(horizon)}d")
        if not isinstance(node, dict):
            continue
        node["future_return_sum"] = _float_or_zero(node.get("future_return_sum")) + float(sum(valid))
        node["future_return_count"] = _int_or_zero(node.get("future_return_count")) + int(len(valid))


def _update_label_distribution_acc(
    *,
    stats: JsonDict,
    split: str,
    label_values: list[float],
    pre_neutral_values: list[float] | None = None,
) -> None:
    root = stats.get("_label_distribution_acc")
    split_node = root.get(str(split)) if isinstance(root, Mapping) else None
    if not isinstance(split_node, dict):
        return
    valid = [float(v) for v in list(label_values or []) if math.isfinite(float(v))]
    if not valid:
        return
    split_node["values"].extend(valid)
    pre_vals = [float(v) for v in list(pre_neutral_values or []) if math.isfinite(float(v))]
    if pre_vals:
        pre_var = float(np.var(np.asarray(pre_vals, dtype=float)))
        post_var = float(np.var(np.asarray(valid, dtype=float)))
        split_node["pre_neutral_variance_sum"] = _float_or_zero(split_node.get("pre_neutral_variance_sum")) + float(pre_var)
        split_node["post_neutral_variance_sum"] = _float_or_zero(split_node.get("post_neutral_variance_sum")) + float(post_var)
        split_node["variance_group_count"] = _int_or_zero(split_node.get("variance_group_count")) + 1


def _finalize_future_return_diag_stats(stats: JsonDict) -> JsonDict:
    root = stats.pop("_future_return_diag_acc", None)
    label_root = stats.pop("_label_distribution_acc", None)
    out: JsonDict = {}
    if not isinstance(root, Mapping):
        stats["future_return_diagnostics"] = out
        stats["label_distribution_by_split"] = {}
        return stats
    for split, split_node in root.items():
        if not isinstance(split_node, Mapping):
            continue
        split_out: JsonDict = {}
        for horizon_key, node in split_node.items():
            if not isinstance(node, Mapping):
                continue
            count = _int_or_zero(node.get("future_return_count"))
            total = _float_or_zero(node.get("future_return_sum"))
            split_out[str(horizon_key)] = {
                "future_return_mean": (float(total / count) if count > 0 else None),
                "future_return_count": int(count),
            }
        out[str(split)] = split_out
    stats["future_return_diagnostics"] = out
    label_out: JsonDict = {}
    if isinstance(label_root, Mapping):
        for split, split_node in label_root.items():
            if not isinstance(split_node, Mapping):
                continue
            values = np.asarray(split_node.get("values") or [], dtype=float)
            values = values[np.isfinite(values)]
            if values.size <= 0:
                label_out[str(split)] = {
                    "count": 0,
                    "p01": None,
                    "p50": None,
                    "p99": None,
                    "positive_rate": None,
                    "extreme_tail_share_p01_p99": None,
                    "pre_neutral_variance_mean": None,
                    "post_neutral_variance_mean": None,
                    "variance_ratio_post_vs_pre": None,
                }
                continue
            p01 = float(np.quantile(values, 0.01))
            p50 = float(np.quantile(values, 0.50))
            p99 = float(np.quantile(values, 0.99))
            pre_var_mean = None
            post_var_mean = None
            var_ratio = None
            variance_group_count = _int_or_zero(split_node.get("variance_group_count"))
            if variance_group_count > 0:
                pre_var_mean = float(_float_or_zero(split_node.get("pre_neutral_variance_sum")) / float(variance_group_count))
                post_var_mean = float(_float_or_zero(split_node.get("post_neutral_variance_sum")) / float(variance_group_count))
                if pre_var_mean > 1e-12:
                    var_ratio = float(post_var_mean / pre_var_mean)
            label_out[str(split)] = {
                "count": int(values.size),
                "p01": float(p01),
                "p50": float(p50),
                "p99": float(p99),
                "positive_rate": float(np.mean(values > 0.0)),
                "extreme_tail_share_p01_p99": float(np.mean((values <= p01) | (values >= p99))),
                "pre_neutral_variance_mean": pre_var_mean,
                "post_neutral_variance_mean": post_var_mean,
                "variance_ratio_post_vs_pre": var_ratio,
            }
    stats["label_distribution_by_split"] = label_out
    return stats


def _coerce_feature_value_as_float(value: object) -> float:
    if value is None:
        return float("nan")
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return float("nan")
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return float("nan")
    return float(out) if math.isfinite(out) else float("nan")


def _build_feature_matrix_from_rows(group_rows: list[JsonDict], feature_cols: tuple[str, ...] | list[str]) -> np.ndarray:
    cols = [str(col) for col in list(feature_cols or [])]
    if not cols:
        return np.empty((len(group_rows), 0), dtype=float)
    matrix = [
        [_coerce_feature_value_as_float((row if isinstance(row, dict) else {}).get(col)) for col in cols]
        for row in list(group_rows or [])
    ]
    return np.asarray(matrix, dtype=float)


def _finalize_build_profile(profile: dict[str, dict[str, float]], *, total_seconds: float) -> JsonDict:
    phase_rows: list[JsonDict] = []
    for phase, node in profile.items():
        if not isinstance(node, dict):
            continue
        seconds = float(node.get("seconds") or 0.0)
        calls = int(node.get("calls") or 0)
        phase_rows.append(
            {
                "phase": str(phase),
                "seconds": seconds,
                "calls": calls,
                "avg_seconds": (float(seconds / calls) if calls > 0 else None),
            }
        )
    phase_rows.sort(key=lambda item: _float_or_zero(item.get("seconds")), reverse=True)
    return {
        "total_seconds": float(max(0.0, total_seconds)),
        "top_hotspots": phase_rows[:8],
        "phase_rows": phase_rows,
    }


def build_ssot_ranker_datasets_shared_scan(
    *,
    requests: list[SharedTraderDatasetRequest],
    progress_callback: Callable[[JsonDict], None] | None = None,
    progress_interval_days: int = 20,
    max_symbols_per_day: int | None = None,
    pandera_strictness: str = _PANDERA_WARNING_ONLY,
    market_env_model_version_id: str = "",
    checkpoint_path: Path | None = None,
) -> tuple[dict[str, JsonDict], dict[str, JsonDict]]:
    """单次扫描全历史，为多个 trader 同步构建 ranker 数据集。

    人话：共享一次最重的数据读取和滚动特征拼装，避免 4 个 trader 各自重扫整段历史。
    每个 trader 仍可在同一完整特征行上选择自己的列、标签和时间切分。
    """
    reqs = [r for r in list(requests or []) if isinstance(r, SharedTraderDatasetRequest)]
    if not reqs:
        return {}, {}
    pandera_mode = _normalize_pandera_strictness(pandera_strictness)

    daily_dir = _resolve_stock_daily_daily_snapshot_dir()
    preflight_stats: dict[str, JsonDict] = {}
    for req in reqs:
        preflight_error = _validate_label_family_preflight(cfg=req.cfg)
        if not preflight_error:
            continue
        stats = _init_ranker_dataset_stats(
            cfg=req.cfg,
            daily_dir=daily_dir,
            snapshot_days=0,
            lookahead=_effective_label_lookahead_trading_days(cfg=req.cfg),
            purge_set_days=0,
            pandera_strictness=pandera_mode,
        )
        stats["success"] = False
        stats["error"] = str(preflight_error)
        preflight_stats[str(req.trader_type)] = stats
    if preflight_stats:
        return {}, preflight_stats

    first_cfg = reqs[0].cfg
    feature_set_version_ref = str(first_cfg.feature_set_version)
    start_ref = str(first_cfg.start_yyyymmdd)
    end_ref = str(first_cfg.end_yyyymmdd)
    for req in reqs[1:]:
        cfg = req.cfg
        if str(cfg.feature_set_version) != feature_set_version_ref:
            raise ValueError("shared_scan_requires_same_feature_set_version")
        if str(cfg.start_yyyymmdd) != start_ref or str(cfg.end_yyyymmdd) != end_ref:
            raise ValueError("shared_scan_requires_same_date_window")
        if str(cfg.universe_policy_id) != str(first_cfg.universe_policy_id):
            raise ValueError("shared_scan_requires_same_universe_policy_id")

    fundamental_dir = _resolve_fundamental_daily_snapshot_dir()
    margin_dir = _resolve_margin_daily_snapshot_dir()
    fund_flow_dir = _resolve_fund_flow_snapshot_dir()
    paths = _iter_stock_daily_snapshot_paths(
        daily_dir=daily_dir,
        start_yyyymmdd=start_ref,
        end_yyyymmdd=end_ref,
    )
    paths = _prepend_feature_warmup_paths(
        daily_dir=daily_dir,
        paths=paths,
        warmup_trading_days=max(int(req.cfg.feature_warmup_trading_days) for req in reqs),
    )
    if not paths:
        out_stats: dict[str, JsonDict] = {}
        for req in reqs:
            s = _init_ranker_dataset_stats(
                cfg=req.cfg,
                daily_dir=daily_dir,
                snapshot_days=0,
                lookahead=_effective_label_lookahead_trading_days(cfg=req.cfg),
                purge_set_days=0,
            )
            s["success"] = False
            s["error"] = "no_stock_daily_daily_snapshots"
            out_stats[str(req.trader_type)] = s
        return {}, out_stats

    historical_pool_history_paths = sorted(
        [
            path
            for path in daily_dir.glob("*_stock_daily.csv")
            if len(path.name) >= 8 and path.name[:8].isdigit() and path.name[:8] < paths[0].name[:8]
        ],
        key=lambda path: path.name,
    )
    historical_pool, historical_pool_diag = _build_historical_stock_pool_evaluator(
        cfg=first_cfg,
        daily_paths_before_window=historical_pool_history_paths,
        daily_paths_in_window=paths,
    )
    if str(historical_pool_diag.get("status") or "") in {"invalid", "not_ready"}:
        out_stats = {}
        for req in reqs:
            stats = _init_ranker_dataset_stats(
                cfg=req.cfg,
                daily_dir=daily_dir,
                snapshot_days=len(paths),
                lookahead=_effective_label_lookahead_trading_days(cfg=req.cfg),
                purge_set_days=0,
            )
            stats["success"] = False
            stats["error"] = str(historical_pool_diag.get("reason") or "historical_stock_pool_not_ready")
            stats["historical_stock_pool"] = dict(historical_pool_diag)
            out_stats[str(req.trader_type)] = stats
        return {}, out_stats

    calendar_iso = [_yyyymmdd_to_iso(p.name[:8]) for p in paths]
    lookahead_by_trader = {
        str(req.trader_type): _effective_label_lookahead_trading_days(cfg=req.cfg)
        for req in reqs
    }
    max_lookahead = max(int(v) for v in lookahead_by_trader.values())

    stock_basic_df, stock_basic_diag = load_latest_stock_basic_snapshot(
        as_of_yyyymmdd=end_ref,
        basic_dir=_resolve_stock_basic_dir(),
    )
    industry_by_symbol: dict[str, str] = {}
    if stock_basic_df is not None and not stock_basic_df.empty:
        try:
            industry_by_symbol = {
                str(r.ts_code): normalize_industry_name(getattr(r, "industry", ""))
                for r in stock_basic_df.itertuples(index=False)
                if str(getattr(r, "ts_code", "") or "").strip()
            }
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
            industry_by_symbol = {}
    industries = sorted({normalize_industry_name(v) for v in industry_by_symbol.values()})
    if "unknown" not in industries:
        industries = ["unknown", *industries]
    industry_code_map = {name: int(i) for i, name in enumerate(industries)}

    req_by_trader = {str(req.trader_type): req for req in reqs}
    purge_set_by_trader: dict[str, set[str]] = {}
    stats_by_trader: dict[str, JsonDict] = {}
    parts_by_trader: dict[str, JsonDict] = {}
    for req in reqs:
        tt = str(req.trader_type)
        cfg = req.cfg
        purge1 = _build_purge_set(
            calendar_iso=calendar_iso,
            boundary_month=int(cfg.val_month_start),
            boundary_date=str(cfg.val_date_start or "") or None,
            embargo_trading_days=_effective_dataset_embargo_trading_days(cfg=cfg),
        )
        purge2 = _build_purge_set(
            calendar_iso=calendar_iso,
            boundary_month=int(cfg.test_month_start),
            boundary_date=str(cfg.test_date_start or "") or None,
            embargo_trading_days=_effective_dataset_embargo_trading_days(cfg=cfg),
        )
        purge_set = set(purge1) | set(purge2)
        purge_set_by_trader[tt] = purge_set
        stats = _init_ranker_dataset_stats(
            cfg=cfg,
            daily_dir=daily_dir,
            snapshot_days=len(paths),
            lookahead=lookahead_by_trader[tt],
            purge_set_days=len(purge_set),
        )
        stats["stock_basic_snapshot"] = dict(stock_basic_diag)
        stats["industry_code_map"] = dict(industry_code_map)
        stats["historical_stock_pool"] = dict(historical_pool_diag)
        stats["industry_by_symbol"] = dict(industry_by_symbol)
        stats_by_trader[tt] = stats
        parts_by_trader[tt] = _new_ranker_dataset_parts(feature_cols=cfg.feature_cols)

    feat_ver = feature_set_version_ref
    feature_flags = _resolve_feature_version_flags(feat_ver)
    want_v3 = bool(feature_flags["want_v3"])
    want_v4 = bool(feature_flags["want_v4"])
    want_v5 = bool(feature_flags["want_v5"])
    want_v6 = bool(feature_flags["want_v6"])
    want_v7 = bool(feature_flags["want_v7"])
    want_v8 = bool(feature_flags["want_v8"])
    want_v9 = bool(feature_flags["want_v9"])
    want_v10_1 = bool(feature_flags["want_v10_1"])
    want_v10_2a = bool(feature_flags["want_v10_2a"])
    want_v10_2b = bool(feature_flags["want_v10_2b"])
    want_v11 = bool(feature_flags["want_v11"])
    want_v11_1 = bool(feature_flags["want_v11_1"])
    use_adjusted_price = any(_uses_exact_adjusted_price(req.cfg) for req in req_by_trader.values())

    states: dict[str, _SymbolState] = {}
    groups_emitted_total = 0
    build_started_at = time.time()
    build_profile: dict[str, dict[str, float]] = {}
    total_snapshot_days = int(len(paths))
    progress_every = max(1, int(progress_interval_days))

    def _maybe_report_progress(*, day_index: int, snapshot_date: str) -> None:
        try:
            should_report = (
                progress_callback is not None
                and (
                    day_index == 0
                    or (day_index + 1) % progress_every == 0
                    or (day_index + 1) >= total_snapshot_days
                )
            )
            if not should_report:
                return
            callback = progress_callback
            if callback is None:
                return
            elapsed = max(0.0, float(time.time() - build_started_at))
            done = int(day_index + 1)
            phase_pct = float(done / max(1, total_snapshot_days) * 100.0)
            eta = float(elapsed / done * max(0, total_snapshot_days - done)) if done > 0 else None
            callback(
                {
                    "phase": "shared_dataset_build",
                    "snapshot_day_index": int(done),
                    "snapshot_day_total": int(total_snapshot_days),
                    "snapshot_date": str(snapshot_date),
                    "groups_emitted": int(groups_emitted_total),
                    "phase_progress_pct": float(phase_pct),
                    "elapsed_seconds": float(elapsed),
                    "eta_seconds": float(eta) if eta is not None else None,
                }
            )
        except READONLY_DATASET_EXCEPTIONS:
            pass

    support_context = _load_dataset_support_context(
        start_yyyymmdd=start_ref,
        end_yyyymmdd=end_ref,
        want_v4=want_v4,
        want_v5=want_v5,
        want_v6=want_v6,
        want_v7=want_v7,
        want_v8=want_v8,
        want_v9=want_v9,
        want_v10_1=want_v10_1,
        want_v10_2a=want_v10_2a,
        want_v10_2b=want_v10_2b,
        want_v11=want_v11,
        want_v11_1=want_v11_1,
        load_row_maps=True,
        market_env_model_version_id=str(market_env_model_version_id or ""),
        use_adjusted_price=use_adjusted_price,
    )
    sector_provider = support_context["sector_provider"]
    stock_behavior_provider = support_context["stock_behavior_provider"]
    fina_provider = support_context["fina_provider"]
    market_env_row_by_date = support_context["market_env_row_by_date"]
    market_env_daily_facts_binding = dict(
        support_context["market_env_daily_facts_binding"]
    )
    for stats in stats_by_trader.values():
        if isinstance(stats, dict):
            stats["market_env_daily_facts_binding"] = dict(
                market_env_daily_facts_binding
            )
            source_identity = getattr(fina_provider, "source_identity", None)
            stats["fina_indicator_pit_source_identity"] = (
                dict(source_identity)
                if want_v4 and isinstance(source_identity, Mapping)
                else {"status": "unavailable" if want_v4 else "not_used"}
            )
    sector_summary_frame = support_context["sector_summary_frame"]
    sector_summary_row_by_date = support_context["sector_summary_row_by_date"]
    structure_intent_by_date = support_context["structure_intent_by_date"]

    checkpoint_file = Path(checkpoint_path) if checkpoint_path is not None else None
    checkpoint_identity: JsonDict = {
        "schema_version": _SHARED_SCAN_CHECKPOINT_SCHEMA_VERSION,
        "trader_types": sorted(req_by_trader),
        "requests": {
            str(tt): {
                "config": dict(_dict_str_any(stats_by_trader[tt].get("config"))),
                "include_splits": list(req_by_trader[tt].include_splits),
            }
            for tt in sorted(req_by_trader)
        },
        "calendar_dates": list(calendar_iso),
        "snapshot_generation": _shared_scan_snapshot_generation_identity(),
        "stock_daily_files": _shared_scan_checkpoint_file_identity(paths),
        "market_env_model_version_id": str(market_env_model_version_id or ""),
        "market_env_daily_facts_binding": dict(market_env_daily_facts_binding),
        "fina_indicator_pit_source_identity": dict(
            _dict_str_any(
                stats_by_trader[sorted(req_by_trader)[0]].get("fina_indicator_pit_source_identity")
            )
        ),
        "industry_code_map": dict(industry_code_map),
        "feature_flags": dict(feature_flags),
    }
    checkpoint_digest = _shared_scan_checkpoint_sha256(checkpoint_identity)
    resume_day_index = 0
    if checkpoint_file is not None and checkpoint_file.exists():
        existing_checkpoint = _read_shared_scan_checkpoint(checkpoint_file)
        if existing_checkpoint is None:
            raise ValueError("shared_dataset_checkpoint_corrupt")
        if (
            existing_checkpoint.get("schema_version") != _SHARED_SCAN_CHECKPOINT_SCHEMA_VERSION
            or str(existing_checkpoint.get("identity_digest") or "") != checkpoint_digest
        ):
            raise ValueError("shared_dataset_checkpoint_identity_mismatch")
        resume_day_index = _int_or_zero(existing_checkpoint.get("next_day_index"))
        if resume_day_index < 0 or resume_day_index > len(paths):
            raise ValueError("shared_dataset_checkpoint_index_invalid")
        expected_last_date = paths[resume_day_index - 1].name[:8] if resume_day_index else ""
        if str(existing_checkpoint.get("last_snapshot_yyyymmdd") or "") != expected_last_date:
            raise ValueError("shared_dataset_checkpoint_date_continuity_invalid")
        saved_paths = existing_checkpoint.get("path_names")
        if (list(saved_paths) if isinstance(saved_paths, list) else []) != [p.name for p in paths]:
            raise ValueError("shared_dataset_checkpoint_paths_mismatch")
        saved_states = existing_checkpoint.get("states")
        saved_parts = existing_checkpoint.get("parts_by_trader")
        saved_stats = existing_checkpoint.get("stats_by_trader")
        if not all(isinstance(value, dict) for value in (saved_states, saved_parts, saved_stats)):
            raise ValueError("shared_dataset_checkpoint_payload_invalid")
        saved_parts_map = cast(dict[str, object], saved_parts)
        saved_stats_map = cast(dict[str, object], saved_stats)
        if set(saved_parts_map) != set(req_by_trader) or set(saved_stats_map) != set(req_by_trader):
            raise ValueError("shared_dataset_checkpoint_trader_scope_invalid")
        states = cast(dict[str, _SymbolState], saved_states)
        parts_by_trader = cast(dict[str, JsonDict], saved_parts)
        stats_by_trader = cast(dict[str, JsonDict], saved_stats)
        groups_emitted_total = _int_or_zero(existing_checkpoint.get("groups_emitted_total"))
        build_profile = cast(dict[str, dict[str, float]], existing_checkpoint.get("build_profile") or {})

    def _persist_scan_checkpoint(*, next_day_index: int, last_snapshot_yyyymmdd: str) -> None:
        if checkpoint_file is None:
            return
        _write_shared_scan_checkpoint(
            checkpoint_file,
            {
                "schema_version": _SHARED_SCAN_CHECKPOINT_SCHEMA_VERSION,
                "identity_digest": checkpoint_digest,
                "identity": checkpoint_identity,
                "status": "running",
                "next_day_index": int(next_day_index),
                "last_snapshot_yyyymmdd": str(last_snapshot_yyyymmdd),
                "path_names": [p.name for p in paths],
                "states": states,
                "parts_by_trader": parts_by_trader,
                "stats_by_trader": stats_by_trader,
                "groups_emitted_total": int(groups_emitted_total),
                "build_profile": build_profile,
            },
        )

    if resume_day_index:
        _maybe_report_progress(day_index=resume_day_index - 1, snapshot_date=paths[resume_day_index - 1].name[:8])

    for day_idx, p in enumerate(paths[resume_day_index:], start=resume_day_index):
        as_of_date = _yyyymmdd_to_iso(p.name[:8])
        as_of_yyyymmdd = p.name[:8]
        stage_started_at = time.perf_counter()
        df_day, snapshot_failure = _read_daily_snapshot_csv_with_retry(p)
        if snapshot_failure is not None:
            for stats in stats_by_trader.values():
                if isinstance(stats, dict):
                    _record_snapshot_read_failure(stats=stats, failure=snapshot_failure)
            continue
        _add_build_profile_elapsed(build_profile, "daily_snapshot_read", time.perf_counter() - stage_started_at)
        for stats in stats_by_trader.values():
            if isinstance(stats, dict):
                _record_snapshot_read_success(stats)
        if df_day is None or df_day.empty or "symbol" not in df_day.columns:
            continue

        adj_factor_map: dict[str, float] = {}
        if use_adjusted_price:
            adj_factor_map, adj_factor_diag = _load_exact_adj_factor_map(as_of_yyyymmdd)
            for stats in stats_by_trader.values():
                if isinstance(stats, dict):
                    stats["price_adjustment_semantics"] = STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR
                    stats["adj_factor_last_snapshot"] = dict(adj_factor_diag)
                    coverage = stats.get("price_adjustment_coverage")
                    if isinstance(coverage, dict):
                        dates = coverage.setdefault("factor_snapshot_dates", [])
                        if isinstance(dates, list) and as_of_yyyymmdd not in dates:
                            dates.append(as_of_yyyymmdd)
                        coverage["factor_snapshot_count"] = int(len(dates)) if isinstance(dates, list) else 0

        daily_aux = _load_daily_auxiliary_context(
            df_day=df_day,
            as_of_date=str(as_of_date),
            as_of_yyyymmdd=as_of_yyyymmdd,
            want_v3=want_v3,
            want_v4=want_v4,
            want_v5=want_v5,
            want_v6=want_v6,
            want_v7=want_v7,
            want_v8=want_v8,
            want_v9=want_v9,
            want_v10_1=want_v10_1,
            want_v10_2a=want_v10_2a,
            want_v10_2b=want_v10_2b,
            want_v11=want_v11,
            want_v11_1=want_v11_1,
            fundamental_dir=fundamental_dir,
            margin_dir=margin_dir,
            fund_flow_dir=fund_flow_dir,
            fina_provider=fina_provider,
            sector_provider=sector_provider,
            stock_behavior_provider=stock_behavior_provider,
            sector_summary_frame=sector_summary_frame,
            sector_summary_row_by_date=sector_summary_row_by_date,
            max_symbols_per_day=max_symbols_per_day,
            build_profile=build_profile,
            use_adjusted_price=use_adjusted_price,
        )
        fund_map = daily_aux["fund_map"]
        margin_map = daily_aux["margin_map"]
        fund_flow_map = daily_aux["fund_flow_map"]
        fina_map = daily_aux["fina_map"]
        stock_behavior_map = daily_aux["stock_behavior_map"]
        sector_summary_row = daily_aux["sector_summary_row"]
        sector_feature_map = daily_aux["sector_feature_map"]
        kept_set = daily_aux["kept_set"]
        if historical_pool is not None:
            pool_eligible, pool_day_diag = historical_pool.eligible_symbols(
                df_day=df_day,
                as_of_yyyymmdd=as_of_yyyymmdd,
            )
            kept_set = set(kept_set) & set(pool_eligible)
            for stats in stats_by_trader.values():
                if isinstance(stats, dict):
                    stats["historical_stock_pool_last_day"] = dict(pool_day_diag)
        market_env_row: Mapping[str, object] | None = market_env_row_by_date.get(str(as_of_date))
        structure_intent_map_for_date = structure_intent_by_date.get(str(as_of_date)) or {}
        fund_map_get = fund_map.get
        margin_map_get = margin_map.get
        fina_map_get = fina_map.get
        fund_flow_map_get = fund_flow_map.get
        stock_behavior_map_get = stock_behavior_map.get
        industry_by_symbol_get = industry_by_symbol.get
        industry_code_map_get = industry_code_map.get
        sector_feature_map_get = sector_feature_map.get if isinstance(sector_feature_map, dict) else (lambda _sym: None)

        group_rows_by_trader: dict[str, list[JsonDict]] = {tt: [] for tt in req_by_trader}
        group_y_float_by_trader: dict[str, list[float]] = {tt: [] for tt in req_by_trader}
        group_symbols_by_trader: dict[str, list[str]] = {tt: [] for tt in req_by_trader}
        group_future_returns_by_trader: dict[str, dict[int, list[float]]] = {
            tt: {int(h): [] for h in _R1_FUTURE_RETURN_HORIZONS}
            for tt in req_by_trader
        }
        group_future_max_drawdowns_by_trader: dict[str, dict[int, list[float]]] = {
            tt: {int(h): [] for h in _R1_FUTURE_RETURN_HORIZONS}
            for tt in req_by_trader
        }
        adjusted_market_return_20d = float("nan")
        if use_adjusted_price:
            required_factor_symbols = {
                str(symbol).strip()
                for symbol in df_day["symbol"].astype(str).tolist()
                if str(symbol).strip()
            }
            factor_gap = _adjusted_price_factor_gap(
                as_of_yyyymmdd=as_of_yyyymmdd,
                required_symbols=required_factor_symbols,
                adj_factor_map=adj_factor_map,
            )
            if factor_gap is not None:
                for stats in stats_by_trader.values():
                    if isinstance(stats, dict):
                        _record_adjusted_price_factor_gap(stats=stats, diagnostic=factor_gap)
                return {}, stats_by_trader
            adjusted_market_return_20d = _adjusted_market_return_20d_for_universe(
                df_day=df_day,
                states=states,
                adj_factor_map=adj_factor_map,
                universe_symbols=set(kept_set),
            )

        stage_started_at = time.perf_counter()
        for row in df_day.itertuples(index=False):
            try:
                sym = str(row.symbol)
            except (AttributeError, TypeError, ValueError):
                continue
            if not sym:
                continue

            st = states.get(sym)
            if st is None:
                st = _new_symbol_state(lookahead_days=max_lookahead)
                states[sym] = st

            if want_v3:
                mr = margin_map_get(sym) or {}
                mbuy = _safe_float(mr.get("margin_buy"))
                st.margin_buy_hist.append(float(mbuy) if math.isfinite(mbuy) else float("nan"))

            raw_o = _safe_float(getattr(row, "open", None))
            raw_h = _safe_float(getattr(row, "high", None))
            raw_lo = _safe_float(getattr(row, "low", None))
            raw_c = _safe_float(getattr(row, "close", None))
            v = _safe_float(getattr(row, "volume", None))
            factor = float(adj_factor_map.get(sym, float("nan"))) if use_adjusted_price else 1.0
            o = float(raw_o * factor) if math.isfinite(raw_o) else float("nan")
            h = float(raw_h * factor) if math.isfinite(raw_h) else float("nan")
            lo = float(raw_lo * factor) if math.isfinite(raw_lo) else float("nan")
            c = float(raw_c * factor) if math.isfinite(raw_c) else float("nan")
            raw_amount = _safe_float(getattr(row, "amount", None))
            raw_amount_value = (
                raw_amount
                if math.isfinite(raw_amount)
                else (float(raw_c * v) if math.isfinite(raw_c) and raw_c > 0.0 and math.isfinite(v) else float("nan"))
            )

            try:
                st.open_hist.append(float(o))
            except (TypeError, ValueError, OverflowError):
                pass
            try:
                st.high_hist.append(float(h))
            except (TypeError, ValueError, OverflowError):
                st.high_hist.append(float("nan"))
            try:
                st.low_hist.append(float(lo))
            except (TypeError, ValueError, OverflowError):
                st.low_hist.append(float("nan"))

            for tt, req in req_by_trader.items():
                cfg = req.cfg
                lookahead = lookahead_by_trader[tt]
                if day_idx < lookahead or len(st.open_hist) < lookahead or len(st.pending) < lookahead:
                    continue
                pending = st.pending[-lookahead]
                expected_emit_date = calendar_iso[day_idx - lookahead]
                label_window_aligned = _pending_row_matches_emit_date(
                    pending=pending,
                    emit_date=expected_emit_date,
                )
                try:
                    open_entry = float(st.open_hist[-lookahead])
                    open_exit = float(st.open_hist[-1])
                except (IndexError, TypeError, ValueError, OverflowError):
                    open_entry = 0.0
                    open_exit = 0.0
                highs = [float(x) for x in list(st.high_hist)[-lookahead:]]
                lows = [float(x) for x in list(st.low_hist)[-lookahead:]]
                label_family = str(getattr(cfg, "label_family", "raw_return_v1") or "raw_return_v1")
                future_returns = _calc_r1_future_returns_from_open_hist(
                    open_hist=st.open_hist,
                    entry_delay_days=int(cfg.entry_delay_days),
                    label_lookahead_days=int(lookahead),
                    commission=float(cfg.commission),
                    slippage=float(cfg.slippage),
                )
                future_max_drawdowns = _calc_r1_future_max_drawdowns_from_window(
                    high_hist=st.high_hist,
                    low_hist=st.low_hist,
                    entry_delay_days=int(cfg.entry_delay_days),
                    label_lookahead_days=int(lookahead),
                )
                if label_family in {"raw_return_v1", "open_open_return_v1"} and bool(getattr(cfg, "risk_adjusted_label", False)):
                    y = _calc_open_to_open_label(
                        open_entry=open_entry,
                        open_exit=open_exit,
                        commission=float(cfg.commission),
                        slippage=float(cfg.slippage),
                    )
                    if y is not None:
                        eps = float(getattr(cfg, "risk_adjusted_epsilon", 0.005) or 0.005)
                        try:
                            max_dd = calc_max_intraday_drawdown(highs=highs, lows=lows)
                        except (TypeError, ValueError, OverflowError):
                            max_dd = None
                        if max_dd is not None and math.isfinite(float(max_dd)):
                            denom = max(float(max_dd), float(eps))
                            if denom > 0.0:
                                try:
                                    y2 = float(float(y) / float(denom))
                                except (TypeError, ValueError, OverflowError):
                                    y2 = None
                                y = y2 if (y2 is not None and math.isfinite(float(y2))) else None
                elif is_multi_horizon_ranker_label_family(label_family):
                    future_returns_for_label: dict[str | int, float] = {horizon: value for horizon, value in future_returns.items()}
                    future_max_drawdowns_for_label: dict[str | int, float] = {
                        horizon: value for horizon, value in future_max_drawdowns.items()
                    }
                    y = build_ranker_label_from_multi_horizon_outcomes(
                        label_family=label_family,
                        future_returns_by_horizon=future_returns_for_label,
                        future_max_drawdowns_by_horizon=future_max_drawdowns_for_label,
                    )
                else:
                    y = build_ranker_label_from_window(
                        label_family=label_family,
                        open_entry=open_entry,
                        open_exit=open_exit,
                        highs=highs,
                        lows=lows,
                        commission=float(cfg.commission),
                        slippage=float(cfg.slippage),
                        epsilon=float(getattr(cfg, "risk_adjusted_epsilon", 0.005) or 0.005),
                        tail_risk_threshold=float(getattr(cfg, "tail_risk_threshold", 0.08) or 0.08),
                    )
                stats = stats_by_trader[tt]
                if not label_window_aligned or y is None:
                    _increment_stats_counter(stats, "dropped_rows", "missing_label")
                elif not bool(pending.is_tradable):
                    _increment_stats_counter(stats, "dropped_rows", "not_tradable")
                elif pending.feats is None:
                    _increment_stats_counter(stats, "dropped_rows", "missing_features")
                else:
                    group_rows_by_trader[tt].append(dict(pending.feats))
                    group_y_float_by_trader[tt].append(float(y))
                    group_symbols_by_trader[tt].append(str(sym))
                    for horizon in _R1_FUTURE_RETURN_HORIZONS:
                        group_future_returns_by_trader[tt][int(horizon)].append(
                            float(future_returns.get(int(horizon), float("nan")))
                        )
                        group_future_max_drawdowns_by_trader[tt][int(horizon)].append(
                            float(future_max_drawdowns.get(int(horizon), float("nan")))
                        )

            _update_symbol_rolling_state(
                st=st,
                close=float(c),
                high=float(h),
                low=float(lo),
                volume=float(v),
                raw_close=float(raw_c),
                raw_amount=float(raw_amount_value),
                use_adjusted_price=bool(use_adjusted_price),
                as_of_date=str(as_of_date),
                price_factor=float(factor),
                open_price=float(o),
            )

            if want_v9 or want_v10_1 or want_v10_2a or want_v10_2b or want_v11 or want_v11_1:
                fund_row = fund_map_get(sym)
                industry = normalize_industry_name(industry_by_symbol_get(sym))
                ind_code = float(industry_code_map_get(str(industry), industry_code_map_get("unknown", 0)))
                margin_row = margin_map_get(sym)
                fina_row = fina_map_get(sym)
                sf = sector_feature_map_get(sym)
                sector_row: Mapping[str, object] | None = None
                if sf is not None:
                    sector_row = _sector_feature_to_ranker_row(sf)
                sector_row = _merge_sector_summary_row(sector_row, sector_summary_row)
                structure_intent_row = structure_intent_map_for_date.get(sym)
                stock_behavior_row_for_features: Mapping[str, object] | None = stock_behavior_map_get(sym)
                if use_adjusted_price:
                    stock_behavior_row_for_features = _build_adjusted_stock_behavior_row(
                        st=st,
                        market_return_20d=adjusted_market_return_20d,
                    )
                    adjusted_price_frame = _state_to_price_frame(st, symbol=sym)
                    structure_intent_row = _build_adjusted_structure_intent_row(
                        frame=adjusted_price_frame,
                    )
                if want_v11_1:
                    feats_today = _calc_features_from_state_v11_1_energy_profile_candidate(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=sector_row,
                        market_env_row=market_env_row,
                        stock_behavior_row=stock_behavior_row_for_features,
                        structure_intent_row=structure_intent_row if isinstance(structure_intent_row, dict) else None,
                    )
                elif want_v10_1 or want_v11:
                    feats_today = _calc_features_from_state_v10_1_market_heat_plus_structure_candidate(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=sector_row,
                        market_env_row=market_env_row,
                        stock_behavior_row=stock_behavior_row_for_features,
                        structure_intent_row=structure_intent_row if isinstance(structure_intent_row, dict) else None,
                    )
                elif want_v10_2a:
                    feats_today = _calc_features_from_state_v10_2a_market_heat_candidate(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=sector_row,
                        market_env_row=market_env_row,
                        stock_behavior_row=stock_behavior_row_for_features,
                    )
                elif want_v10_2b:
                    feats_today = _calc_features_from_state_v10_2b_structure_candidate(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=sector_row,
                        market_env_row=market_env_row,
                        stock_behavior_row=stock_behavior_row_for_features,
                        structure_intent_row=structure_intent_row if isinstance(structure_intent_row, dict) else None,
                    )
                else:
                    feats_today = _calc_features_from_state_v9_structure_intent_candidate(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=sector_row,
                        market_env_row=market_env_row,
                        stock_behavior_row=stock_behavior_row_for_features,
                        structure_intent_row=structure_intent_row if isinstance(structure_intent_row, dict) else None,
                    )
            elif want_v8:
                fund_row = fund_map_get(sym)
                industry = normalize_industry_name(industry_by_symbol_get(sym))
                ind_code = float(industry_code_map_get(str(industry), industry_code_map_get("unknown", 0)))
                margin_row = margin_map_get(sym)
                fina_row = fina_map_get(sym)
                branch_sector_row: Mapping[str, object] | None = None
                sector_feature = sector_feature_map_get(sym)
                if sector_feature is not None:
                    branch_sector_row = _sector_feature_to_ranker_row(sector_feature)
                    branch_sector_row = _merge_sector_summary_row(branch_sector_row, sector_summary_row)
                elif sector_provider is not None:
                    try:
                        sector_feature = sector_provider.get_stock_sector_features(con_code=str(sym), trade_date=as_of_yyyymmdd)
                        branch_sector_row = _sector_feature_to_ranker_row(sector_feature)
                        branch_sector_row = _merge_sector_summary_row(branch_sector_row, sector_summary_row)
                    except READONLY_DATASET_EXCEPTIONS:
                        branch_sector_row = None
                feats_today = _calc_features_from_state_v8_large_order_flow_candidate(
                    st=st,
                    fund_row=fund_row,
                    industry_code=ind_code,
                    margin_row=margin_row,
                    fina_row=fina_row,
                    sector_row=branch_sector_row,
                    market_env_row=market_env_row,
                    stock_behavior_row=stock_behavior_map_get(sym),
                    fund_flow_row=fund_flow_map_get(sym),
                )
            elif want_v7:
                fund_row = fund_map_get(sym)
                industry = normalize_industry_name(industry_by_symbol_get(sym))
                ind_code = float(industry_code_map_get(str(industry), industry_code_map_get("unknown", 0)))
                margin_row = margin_map_get(sym)
                fina_row = fina_map_get(sym)
                sf = sector_feature_map_get(sym)
                branch_sector_row = None
                if sf is not None:
                    branch_sector_row = _sector_feature_to_ranker_row(sf)
                branch_sector_row = _merge_sector_summary_row(branch_sector_row, sector_summary_row)
                feats_today = _calc_features_from_state_v7_sector_resonance_candidate(
                    st=st,
                    fund_row=fund_row,
                    industry_code=ind_code,
                    margin_row=margin_row,
                    fina_row=fina_row,
                    sector_row=branch_sector_row,
                    market_env_row=market_env_row,
                    stock_behavior_row=stock_behavior_map_get(sym),
                )
            elif want_v6:
                fund_row = fund_map_get(sym)
                industry = normalize_industry_name(industry_by_symbol_get(sym))
                ind_code = float(industry_code_map_get(str(industry), industry_code_map_get("unknown", 0)))
                margin_row = margin_map_get(sym)
                fina_row = fina_map_get(sym)
                branch_sector_row = None
                sector_feature = sector_feature_map_get(sym)
                if sector_feature is None and sector_provider is not None:
                    try:
                        sector_feature = sector_provider.get_stock_sector_features(con_code=str(sym), trade_date=as_of_yyyymmdd)
                        branch_sector_row = _sector_feature_to_ranker_row(sector_feature)
                        branch_sector_row = _merge_sector_summary_row(branch_sector_row, sector_summary_row)
                    except READONLY_DATASET_EXCEPTIONS:
                        branch_sector_row = None
                elif sector_feature is not None:
                    branch_sector_row = _sector_feature_to_ranker_row(sector_feature)
                    branch_sector_row = _merge_sector_summary_row(branch_sector_row, sector_summary_row)
                feats_today = _calc_features_from_state_v6(
                    st=st,
                    fund_row=fund_row,
                    industry_code=ind_code,
                    margin_row=margin_row,
                    fina_row=fina_row,
                    sector_row=branch_sector_row,
                    market_env_row=market_env_row,
                    stock_behavior_row=stock_behavior_map_get(str(sym)),
                )
            elif want_v5:
                fund_row = fund_map_get(sym)
                industry = normalize_industry_name(industry_by_symbol_get(sym))
                ind_code = float(industry_code_map_get(str(industry), industry_code_map_get("unknown", 0)))
                margin_row = margin_map_get(sym)
                fina_row = fina_map_get(sym)
                branch_sector_row = None
                sector_feature = sector_feature_map_get(sym)
                if sector_feature is None and sector_provider is not None:
                    try:
                        sector_feature = sector_provider.get_stock_sector_features(con_code=str(sym), trade_date=as_of_yyyymmdd)
                        branch_sector_row = _sector_feature_to_ranker_row(sector_feature, include_rates=True)
                        branch_sector_row = _merge_sector_summary_row(branch_sector_row, sector_summary_row)
                    except READONLY_DATASET_EXCEPTIONS:
                        branch_sector_row = None
                elif sector_feature is not None:
                    branch_sector_row = _sector_feature_to_ranker_row(sector_feature, include_rates=True)
                    branch_sector_row = _merge_sector_summary_row(branch_sector_row, sector_summary_row)
                feats_today = _calc_features_from_state_v5(
                    st=st,
                    fund_row=fund_row,
                    industry_code=ind_code,
                    margin_row=margin_row,
                    fina_row=fina_row,
                    sector_row=branch_sector_row,
                    market_env_row=market_env_row,
                    stock_behavior_row=stock_behavior_map_get(str(sym)),
                )
            elif want_v4:
                fund_row = fund_map_get(sym)
                industry = normalize_industry_name(industry_by_symbol_get(sym))
                ind_code = float(industry_code_map_get(str(industry), industry_code_map_get("unknown", 0)))
                margin_row = margin_map_get(sym)
                fina_row = fina_map_get(sym)
                feats_today = _calc_features_from_state_v4(
                    st=st,
                    fund_row=fund_row,
                    industry_code=ind_code,
                    margin_row=margin_row,
                    fina_row=fina_row,
                )
            elif want_v3:
                fund_row = fund_map_get(sym)
                industry = normalize_industry_name(industry_by_symbol_get(sym))
                ind_code = float(industry_code_map_get(str(industry), industry_code_map_get("unknown", 0)))
                margin_row = margin_map_get(sym)
                feats_today = _calc_features_from_state_v3(
                    st=st,
                    fund_row=fund_row,
                    industry_code=ind_code,
                    margin_row=margin_row,
                )
            else:
                feats_today = _calc_features_from_state(st)
            st.pending.append(
                _PendingRow(
                    as_of_date=str(as_of_date),
                    is_tradable=bool(sym in kept_set),
                    feats=feats_today,
                )
            )
        _add_build_profile_elapsed(build_profile, "per_symbol_feature_build", time.perf_counter() - stage_started_at)

        _maybe_report_progress(day_index=day_idx, snapshot_date=as_of_date)

        stage_started_at = time.perf_counter()
        for tt, req in req_by_trader.items():
            lookahead = lookahead_by_trader[tt]
            emit_date = calendar_iso[day_idx - lookahead] if day_idx >= lookahead else None
            if emit_date is None:
                continue
            stats = stats_by_trader[tt]
            if emit_date in purge_set_by_trader[tt]:
                _increment_stats_counter(stats, "dropped_groups", "purged")
                continue
            split = _split_of_as_of_date(req.cfg, emit_date)
            if split is None:
                _increment_stats_counter(stats, "dropped_groups", "unknown_split")
                continue
            if split not in set(req.include_splits):
                continue
            group_rows = group_rows_by_trader[tt]
            group_y_float = group_y_float_by_trader[tt]
            group_symbols = group_symbols_by_trader[tt]
            group_future_returns = group_future_returns_by_trader[tt]
            group_future_max_drawdowns = group_future_max_drawdowns_by_trader[tt]
            if len(group_rows) < 2:
                _increment_stats_counter(stats, "dropped_groups", "too_small")
                continue
            raw_group_y_float = [float(v) for v in list(group_y_float or [])]
            pre_neutral_group_y_float = [float(v) for v in raw_group_y_float if math.isfinite(float(v))]
            if bool(getattr(req.cfg, "industry_neutral_label", False)):
                try:
                    labels_by_sym = {str(s): float(y) for s, y in zip(group_symbols, group_y_float, strict=True)}
                    neutral = neutralize_labels_by_industry(labels=labels_by_sym, industry_map=industry_by_symbol)
                    if neutral:
                        group_y_float = [float(neutral.get(str(s), float(y))) for s, y in zip(group_symbols, group_y_float, strict=True)]
                except (TypeError, ValueError, OverflowError):
                    pass
            y_int = req.encode_relevance(list(group_y_float))
            if len(y_int) != len(group_rows):
                _increment_stats_counter(stats, "dropped_groups", "too_small")
                continue
            X2 = _build_feature_matrix_from_rows(group_rows, req.cfg.feature_cols)
            y_array = np.asarray([int(x) for x in y_int], dtype=int)
            trader_parts = _dict_str_any(parts_by_trader.get(tt))
            _append_split_payload(trader_parts, "parts_X", str(split), X2)
            _append_split_payload(trader_parts, "parts_y", str(split), y_array)
            _append_split_payload(
                trader_parts,
                "raw_label_parts",
                str(split),
                np.asarray(raw_group_y_float, dtype=float),
            )
            _append_split_payload(trader_parts, "group_symbols", str(split), [str(item) for item in list(group_symbols)])
            _append_split_payload(trader_parts, "group_sizes", str(split), int(X2.shape[0]))
            _append_split_payload(trader_parts, "group_as_of_dates", str(split), str(emit_date))
            parts_by_trader[tt] = trader_parts
            for horizon in _R1_FUTURE_RETURN_HORIZONS:
                vals = group_future_returns.get(int(horizon)) or []
                _append_nested_split_payload(
                    trader_parts,
                    "future_return_parts",
                    str(split),
                    f"{int(horizon)}d",
                    np.asarray([float(v) for v in vals], dtype=float)
                )
                dd_vals = group_future_max_drawdowns.get(int(horizon)) or []
                _append_nested_split_payload(
                    trader_parts,
                    "future_max_drawdown_parts",
                    str(split),
                    f"{int(horizon)}d",
                    np.asarray([float(v) for v in dd_vals], dtype=float)
                )
            _update_label_distribution_acc(
                stats=stats,
                split=str(split),
                label_values=list(group_y_float),
                pre_neutral_values=list(pre_neutral_group_y_float),
            )
            _update_future_return_diag_acc(
                stats=stats,
                split=str(split),
                future_returns_by_horizon=group_future_returns,
            )
            _increment_stats_counter(stats, "splits", str(split))
            groups_emitted_total += 1
        _add_build_profile_elapsed(build_profile, "group_finalize_numpy", time.perf_counter() - stage_started_at)
        _persist_scan_checkpoint(next_day_index=day_idx + 1, last_snapshot_yyyymmdd=as_of_yyyymmdd)

    shared_build_profile = _finalize_build_profile(build_profile, total_seconds=float(time.time() - build_started_at))
    for tt, stats in list(stats_by_trader.items()):
        if isinstance(stats, dict):
            stats["shared_dataset_build_profile"] = {
                "total_seconds": _float_or_zero(shared_build_profile.get("total_seconds")),
                "top_hotspots": [dict(item) for item in _list_any(shared_build_profile.get("top_hotspots")) if isinstance(item, Mapping)],
                "phase_rows": [dict(item) for item in _list_any(shared_build_profile.get("phase_rows")) if isinstance(item, Mapping)],
            }
            stats_by_trader[tt] = _finalize_future_return_diag_stats(stats)
    if checkpoint_file is not None:
        _write_shared_scan_checkpoint(
            checkpoint_file,
            {
                "schema_version": _SHARED_SCAN_CHECKPOINT_SCHEMA_VERSION,
                "identity_digest": checkpoint_digest,
                "identity": checkpoint_identity,
                "status": "completed",
                "next_day_index": int(len(paths)),
                "last_snapshot_yyyymmdd": str(paths[-1].name[:8]) if paths else "",
                "path_names": [p.name for p in paths],
                "states": states,
                "parts_by_trader": parts_by_trader,
                "stats_by_trader": stats_by_trader,
                "groups_emitted_total": int(groups_emitted_total),
                "build_profile": build_profile,
            },
        )
    return parts_by_trader, stats_by_trader


def slice_shared_ranker_dataset_parts_to_exact_request(
    *,
    source_parts: Mapping[str, object],
    source_stats: Mapping[str, object],
    request: SharedTraderDatasetRequest,
) -> tuple[JsonDict, JsonDict] | None:
    """Rebuild one exact OOS split from cached point-in-time facts.

    The source must be a broader same-semantic scan. This deliberately
    re-applies label neutralization and relevance encoding instead of carrying
    a source fold's rank labels into a different fold.
    """
    cfg = request.cfg
    exact_ranges = _explicit_split_date_ranges(cfg)
    if exact_ranges is None:
        return None
    source = _dict_str_any(source_parts)
    raw_source_stats = _dict_str_any(source_stats)
    source_config = _dict_str_any(raw_source_stats.get("config"))
    semantic_fields = (
        "label_version",
        "label_family",
        "entry_delay_days",
        "horizon_days",
        "label_maturity_horizon_days",
        "effective_label_lookahead_trading_days",
        "commission",
        "slippage",
        "risk_adjusted_label",
        "risk_adjusted_epsilon",
        "industry_neutral_label",
        "tail_risk_threshold",
        "allow_experimental_multi_horizon_label",
        "feature_set_version",
        "feature_warmup_trading_days",
        "embargo_trading_days",
        "universe_policy_id",
    )
    expected = _init_ranker_dataset_stats(
        cfg=cfg,
        daily_dir=Path(str(raw_source_stats.get("daily_snapshot_dir") or ".")),
        snapshot_days=_int_or_zero(raw_source_stats.get("snapshot_days")),
        lookahead=_effective_label_lookahead_trading_days(cfg=cfg),
        purge_set_days=_int_or_zero(raw_source_stats.get("purge_set_days")),
        pandera_strictness=str(raw_source_stats.get("pandera_validation_strictness") or _PANDERA_WARNING_ONLY),
    )
    expected_config = _dict_str_any(expected.get("config"))
    if any(source_config.get(field) != expected_config.get(field) for field in semantic_fields):
        return None
    source_feature_cols = [str(value) for value in _list_any(source.get("feature_cols")) if str(value).strip()]
    if source_feature_cols != [str(value) for value in list(cfg.feature_cols)]:
        return None

    parts_x = _dict_str_any(source.get("parts_X"))
    raw_labels = _dict_str_any(source.get("raw_label_parts"))
    group_symbols = _dict_str_any(source.get("group_symbols"))
    group_dates = _dict_str_any(source.get("group_as_of_dates"))
    future_returns = _dict_str_any(source.get("future_return_parts"))
    future_drawdowns = _dict_str_any(source.get("future_max_drawdown_parts"))
    if not all((parts_x, raw_labels, group_symbols, group_dates, future_returns, future_drawdowns)):
        return None

    stats = deepcopy(raw_source_stats)
    stats["config"] = expected_config
    stats["splits"] = {"train": 0, "val": 0, "test": 0}
    stats["cache_exact_split_fact_slice"] = True
    stats["cache_exact_split_source_ranges"] = deepcopy(source_config.get("split_date_ranges") or {})
    stats["_future_return_diag_acc"] = expected["_future_return_diag_acc"]
    stats["_label_distribution_acc"] = expected["_label_distribution_acc"]
    stats.pop("future_return_diagnostics", None)
    stats.pop("label_distribution_by_split", None)
    output = _new_ranker_dataset_parts(
        feature_cols=cfg.feature_cols,
        include_future_horizon_keys=False,
    )
    industry_by_symbol = {str(key): str(value) for key, value in _dict_str_any(stats.get("industry_by_symbol")).items()}
    # Missing industry facts are a deterministic no-op in
    # neutralize_labels_by_industry, matching the source fact scan.

    for source_split in ("train", "val", "test"):
        x_groups = _list_any(parts_x.get(source_split))
        label_groups = _list_any(raw_labels.get(source_split))
        symbol_groups = _list_any(group_symbols.get(source_split))
        date_groups = _list_any(group_dates.get(source_split))
        if not (len(x_groups) == len(label_groups) == len(symbol_groups) == len(date_groups)):
            return None
        source_return_parts = _dict_str_any(future_returns.get(source_split))
        source_drawdown_parts = _dict_str_any(future_drawdowns.get(source_split))
        for index, raw_date in enumerate(date_groups):
            as_of_date = str(raw_date or "")
            target_split = next(
                (
                    split
                    for split, (start, end) in exact_ranges.items()
                    if str(start) <= as_of_date <= str(end)
                ),
                None,
            )
            if target_split is None:
                continue
            try:
                x_group = np.asarray(x_groups[index], dtype=float)
                labels_before_neutral = np.asarray(label_groups[index], dtype=float)
            except (IndexError, TypeError, ValueError, OverflowError):
                return None
            symbols = [str(value) for value in _list_any(symbol_groups[index])]
            if x_group.ndim != 2 or len(symbols) != x_group.shape[0] or labels_before_neutral.shape != (x_group.shape[0],):
                return None
            label_values = [float(value) for value in labels_before_neutral.tolist()]
            if bool(cfg.industry_neutral_label):
                labels_by_symbol = {symbol: value for symbol, value in zip(symbols, label_values, strict=True)}
                neutral = neutralize_labels_by_industry(labels=labels_by_symbol, industry_map=industry_by_symbol)
                if neutral:
                    label_values = [float(neutral.get(symbol, value)) for symbol, value in zip(symbols, label_values, strict=True)]
            y_int = request.encode_relevance(list(label_values))
            if len(y_int) != len(symbols):
                return None
            _append_split_payload(output, "parts_X", str(target_split), x_group)
            _append_split_payload(
                output,
                "parts_y",
                str(target_split),
                np.asarray([int(value) for value in y_int], dtype=int),
            )
            _append_split_payload(output, "raw_label_parts", str(target_split), labels_before_neutral)
            _append_split_payload(output, "group_symbols", str(target_split), symbols)
            _append_split_payload(output, "group_sizes", str(target_split), int(x_group.shape[0]))
            _append_split_payload(output, "group_as_of_dates", str(target_split), as_of_date)
            for horizon_key, horizon_groups in source_return_parts.items():
                groups = _list_any(horizon_groups)
                if index >= len(groups):
                    return None
                _append_nested_split_payload(
                    output,
                    "future_return_parts",
                    str(target_split),
                    str(horizon_key),
                    np.asarray(groups[index], dtype=float),
                )
            for horizon_key, horizon_groups in source_drawdown_parts.items():
                groups = _list_any(horizon_groups)
                if index >= len(groups):
                    return None
                _append_nested_split_payload(
                    output,
                    "future_max_drawdown_parts",
                    str(target_split),
                    str(horizon_key),
                    np.asarray(groups[index], dtype=float),
                )
            _increment_stats_counter(stats, "splits", str(target_split))
            _update_label_distribution_acc(
                stats=stats,
                split=str(target_split),
                label_values=list(label_values),
                pre_neutral_values=[float(value) for value in labels_before_neutral.tolist()],
            )
            group_returns: dict[int, list[float]] = {}
            for horizon in _R1_FUTURE_RETURN_HORIZONS:
                source_groups = _list_any(source_return_parts.get(f"{int(horizon)}d"))
                if index >= len(source_groups):
                    return None
                group_returns[int(horizon)] = [float(value) for value in np.asarray(source_groups[index], dtype=float).tolist()]
            _update_future_return_diag_acc(
                stats=stats,
                split=str(target_split),
                future_returns_by_horizon=group_returns,
            )
    if not any(_list_any(_dict_str_any(output["parts_X"]).get(split)) for split in ("train", "val", "test")):
        return None
    return output, _finalize_future_return_diag_stats(stats)


def iter_ssot_cross_section_ranker_groups(
    *,
    cfg: SSOTRankerDatasetConfig,
    encode_relevance: Callable[[list[float]], list[int]],
    include_splits: tuple[str, ...] = ("train", "val", "test"),
    max_groups: int | None = None,
    max_symbols_per_day: int | None = None,
    progress_callback: Callable[[JsonDict], None] | None = None,
    progress_interval_days: int = 20,
    pandera_strictness: str = _PANDERA_WARNING_ONLY,
) -> tuple[Iterator[JsonDict], JsonDict]:
    """Yield per-day cross-section groups with features and encoded relevance labels.

    Returns (iterator, stats). The iterator yields dicts:
    - as_of_date: YYYY-MM-DD
    - split: train|val|test
    - X: np.ndarray shape (n, n_features)
    - y: np.ndarray shape (n,) int relevance labels
    - symbols: list[str]
    - future_returns_by_horizon: dict[str, np.ndarray]
    - future_max_drawdowns_by_horizon: dict[str, np.ndarray]
    """
    lookahead = _effective_label_lookahead_trading_days(cfg=cfg)
    if lookahead <= 0:
        raise ValueError("invalid lookahead (entry_delay_days + horizon_days must be > 0)")
    pandera_mode = _normalize_pandera_strictness(pandera_strictness)

    daily_dir = _resolve_stock_daily_daily_snapshot_dir()
    fundamental_dir = _resolve_fundamental_daily_snapshot_dir()
    margin_dir = _resolve_margin_daily_snapshot_dir()
    fund_flow_dir = _resolve_fund_flow_snapshot_dir()
    paths = _iter_stock_daily_snapshot_paths(
        daily_dir=daily_dir,
        start_yyyymmdd=str(cfg.start_yyyymmdd),
        end_yyyymmdd=str(cfg.end_yyyymmdd),
    )
    paths = _prepend_feature_warmup_paths(
        daily_dir=daily_dir,
        paths=paths,
        warmup_trading_days=int(cfg.feature_warmup_trading_days),
    )

    calendar_iso = [_yyyymmdd_to_iso(p.name[:8]) for p in paths]
    purge1 = _build_purge_set(
        calendar_iso=calendar_iso,
        boundary_month=int(cfg.val_month_start),
        boundary_date=str(cfg.val_date_start or "") or None,
        embargo_trading_days=_effective_dataset_embargo_trading_days(cfg=cfg),
    )
    purge2 = _build_purge_set(
        calendar_iso=calendar_iso,
        boundary_month=int(cfg.test_month_start),
        boundary_date=str(cfg.test_date_start or "") or None,
        embargo_trading_days=_effective_dataset_embargo_trading_days(cfg=cfg),
    )
    purge_set = set(purge1) | set(purge2)

    stats: JsonDict = _init_ranker_dataset_stats(
        cfg=cfg,
        daily_dir=daily_dir,
        snapshot_days=len(paths),
        lookahead=lookahead,
        purge_set_days=len(purge_set),
        pandera_strictness=pandera_mode,
    )
    preflight_error = _validate_label_family_preflight(cfg=cfg)
    if preflight_error:
        stats["success"] = False
        stats["error"] = str(preflight_error)
        return iter(()), stats

    if not paths:
        stats["success"] = False
        stats["error"] = "no_stock_daily_daily_snapshots"
        return iter(()), stats

    historical_pool_history_paths = sorted(
        [
            path
            for path in daily_dir.glob("*_stock_daily.csv")
            if len(path.name) >= 8 and path.name[:8].isdigit() and path.name[:8] < paths[0].name[:8]
        ],
        key=lambda path: path.name,
    )
    historical_pool, historical_pool_diag = _build_historical_stock_pool_evaluator(
        cfg=cfg,
        daily_paths_before_window=historical_pool_history_paths,
        daily_paths_in_window=paths,
    )
    stats["historical_stock_pool"] = dict(historical_pool_diag)
    if str(historical_pool_diag.get("status") or "") in {"invalid", "not_ready"}:
        stats["success"] = False
        stats["error"] = str(historical_pool_diag.get("reason") or "historical_stock_pool_not_ready")
        return iter(()), stats

    # Industry snapshot (global_versioned): use latest <= end_yyyymmdd for a stable mapping in this build.
    stock_basic_df, stock_basic_diag = load_latest_stock_basic_snapshot(
        as_of_yyyymmdd=str(cfg.end_yyyymmdd),
        basic_dir=_resolve_stock_basic_dir(),
    )
    stats["stock_basic_snapshot"] = dict(stock_basic_diag)
    industry_by_symbol: dict[str, str] = {}
    if stock_basic_df is not None and not stock_basic_df.empty:
        try:
            industry_by_symbol = {
                str(r.ts_code): normalize_industry_name(getattr(r, "industry", ""))
                for r in stock_basic_df.itertuples(index=False)
                if str(getattr(r, "ts_code", "") or "").strip()
            }
        except READONLY_DATASET_EXCEPTIONS:
            industry_by_symbol = {}
    industries = sorted({normalize_industry_name(v) for v in industry_by_symbol.values()})
    if "unknown" not in industries:
        industries = ["unknown", *industries]
    industry_code_map = {name: int(i) for i, name in enumerate(industries)}
    stats["industry_code_map"] = dict(industry_code_map)

    feat_ver = str(getattr(cfg, "feature_set_version", STOCK_SELECTION_LGBM_FEATURE_SET_VERSION))
    feature_flags = _resolve_feature_version_flags(feat_ver)
    want_v3 = bool(feature_flags["want_v3"])
    want_v4 = bool(feature_flags["want_v4"])
    want_v5 = bool(feature_flags["want_v5"])
    want_v6 = bool(feature_flags["want_v6"])
    want_v7 = bool(feature_flags["want_v7"])
    want_v8 = bool(feature_flags["want_v8"])
    want_v9 = bool(feature_flags["want_v9"])
    want_v10_1 = bool(feature_flags["want_v10_1"])
    want_v10_2a = bool(feature_flags["want_v10_2a"])
    want_v10_2b = bool(feature_flags["want_v10_2b"])
    want_v11 = bool(feature_flags["want_v11"])
    want_v11_1 = bool(feature_flags["want_v11_1"])
    use_adjusted_price = _uses_exact_adjusted_price(cfg)

    def _iter() -> Iterator[JsonDict]:
        states: dict[str, _SymbolState] = {}
        groups_emitted = 0
        build_started_at = time.time()
        total_snapshot_days = int(len(paths))
        progress_every = max(1, int(progress_interval_days))

        def _maybe_report_progress(*, day_index: int, snapshot_date: str) -> None:
            try:
                should_report = (
                    progress_callback is not None
                    and (
                        day_index == 0
                        or (day_index + 1) % progress_every == 0
                        or (day_index + 1) >= total_snapshot_days
                    )
                )
                if not should_report:
                    return
                callback = progress_callback
                if callback is None:
                    return
                elapsed = max(0.0, float(time.time() - build_started_at))
                done = int(day_index + 1)
                phase_pct = float(done / max(1, total_snapshot_days) * 100.0)
                eta = float(elapsed / done * max(0, total_snapshot_days - done)) if done > 0 else None
                callback(
                    {
                        "phase": "dataset_build",
                        "snapshot_day_index": int(done),
                        "snapshot_day_total": int(total_snapshot_days),
                        "snapshot_date": str(snapshot_date),
                        "groups_emitted": int(groups_emitted),
                        "phase_progress_pct": float(phase_pct),
                        "elapsed_seconds": float(elapsed),
                        "eta_seconds": float(eta) if eta is not None else None,
                    }
                )
            except READONLY_DATASET_EXCEPTIONS:
                pass

        support_context = _load_dataset_support_context(
            start_yyyymmdd=str(cfg.start_yyyymmdd),
            end_yyyymmdd=str(cfg.end_yyyymmdd),
            want_v4=want_v4,
            want_v5=want_v5,
            want_v6=want_v6,
            want_v7=want_v7,
            want_v8=want_v8,
            want_v9=want_v9,
            want_v10_1=want_v10_1,
            want_v10_2a=want_v10_2a,
            want_v10_2b=want_v10_2b,
            want_v11=want_v11,
            want_v11_1=want_v11_1,
            load_row_maps=False,
            use_adjusted_price=use_adjusted_price,
        )
        sector_provider = support_context["sector_provider"]
        stock_behavior_provider = support_context["stock_behavior_provider"]
        fina_provider = support_context["fina_provider"]
        market_env_frame = support_context["market_env_frame"]
        stats["market_env_daily_facts_binding"] = dict(
            support_context["market_env_daily_facts_binding"]
        )
        source_identity = getattr(fina_provider, "source_identity", None)
        stats["fina_indicator_pit_source_identity"] = (
            dict(source_identity)
            if want_v4 and isinstance(source_identity, Mapping)
            else {"status": "unavailable" if want_v4 else "not_used"}
        )
        sector_summary_frame = support_context["sector_summary_frame"]
        structure_intent_by_date = support_context["structure_intent_by_date"]

        for day_idx, p in enumerate(paths):
            as_of_date = _yyyymmdd_to_iso(p.name[:8])
            as_of_yyyymmdd = p.name[:8]

            # Load daily cross-section snapshot (facts-only; local SSOT).
            df_day, snapshot_failure = _read_daily_snapshot_csv_with_retry(p)
            if snapshot_failure is not None:
                _record_snapshot_read_failure(stats=stats, failure=snapshot_failure)
                continue
            _record_snapshot_read_success(stats)

            if df_day is None or df_day.empty or "symbol" not in df_day.columns:
                continue

            adj_factor_map: dict[str, float] = {}
            if use_adjusted_price:
                adj_factor_map, adj_factor_diag = _load_exact_adj_factor_map(as_of_yyyymmdd)
                stats["price_adjustment_semantics"] = STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR
                stats["adj_factor_last_snapshot"] = dict(adj_factor_diag)
                coverage = stats.get("price_adjustment_coverage")
                if isinstance(coverage, dict):
                    dates = coverage.setdefault("factor_snapshot_dates", [])
                    if isinstance(dates, list) and as_of_yyyymmdd not in dates:
                        dates.append(as_of_yyyymmdd)
                    coverage["factor_snapshot_count"] = int(len(dates)) if isinstance(dates, list) else 0

            # Optional: load same-day fundamental/margin snapshots (facts-only; missing => empty).
            daily_aux = _load_daily_auxiliary_context(
                df_day=df_day,
                as_of_date=str(as_of_date),
                as_of_yyyymmdd=as_of_yyyymmdd,
                want_v3=want_v3,
                want_v4=want_v4,
                want_v5=want_v5,
                want_v6=want_v6,
                want_v7=want_v7,
                want_v8=want_v8,
                want_v9=want_v9,
                want_v10_1=want_v10_1,
                want_v10_2a=want_v10_2a,
                want_v10_2b=want_v10_2b,
                want_v11=want_v11,
                want_v11_1=want_v11_1,
                fundamental_dir=fundamental_dir,
                margin_dir=margin_dir,
                fund_flow_dir=fund_flow_dir,
                fina_provider=fina_provider,
                sector_provider=sector_provider,
                stock_behavior_provider=stock_behavior_provider,
                sector_summary_frame=sector_summary_frame,
                max_symbols_per_day=max_symbols_per_day,
                use_adjusted_price=use_adjusted_price,
            )
            fund_map = daily_aux["fund_map"]
            margin_map = daily_aux["margin_map"]
            fund_flow_map = daily_aux["fund_flow_map"]
            fina_map = daily_aux["fina_map"]
            stock_behavior_map = daily_aux["stock_behavior_map"]
            sector_summary_row = daily_aux["sector_summary_row"]
            sector_feature_map = daily_aux["sector_feature_map"]
            kept_set = daily_aux["kept_set"]
            if historical_pool is not None:
                pool_eligible, pool_day_diag = historical_pool.eligible_symbols(
                    df_day=df_day,
                    as_of_yyyymmdd=as_of_yyyymmdd,
                )
                kept_set = set(kept_set) & set(pool_eligible)
                stats["historical_stock_pool_last_day"] = dict(pool_day_diag)

            adjusted_market_return_20d = float("nan")
            if use_adjusted_price:
                required_factor_symbols = {
                    str(symbol).strip()
                    for symbol in df_day["symbol"].astype(str).tolist()
                    if str(symbol).strip()
                }
                factor_gap = _adjusted_price_factor_gap(
                    as_of_yyyymmdd=as_of_yyyymmdd,
                    required_symbols=required_factor_symbols,
                    adj_factor_map=adj_factor_map,
                )
                if factor_gap is not None:
                    _record_adjusted_price_factor_gap(stats=stats, diagnostic=factor_gap)
                    return
                adjusted_market_return_20d = _adjusted_market_return_20d_for_universe(
                    df_day=df_day,
                    states=states,
                    adj_factor_map=adj_factor_map,
                    universe_symbols=set(kept_set),
                )

            # Emit group for day_idx - lookahead (label becomes available today).
            emit_date = calendar_iso[day_idx - lookahead] if day_idx >= lookahead else None
            group_rows: list[JsonDict] = []
            group_y_float: list[float] = []
            group_symbols: list[str] = []
            group_future_returns: dict[int, list[float]] = {int(h): [] for h in _R1_FUTURE_RETURN_HORIZONS}
            group_future_max_drawdowns: dict[int, list[float]] = {int(h): [] for h in _R1_FUTURE_RETURN_HORIZONS}

            # Iterate symbols in this day snapshot (facts-only; no external calls).
            for row in df_day.itertuples(index=False):
                try:
                    sym = str(row.symbol)
                except (AttributeError, TypeError, ValueError):
                    continue
                if not sym:
                    continue

                st = states.get(sym)
                if st is None:
                    st = _new_symbol_state(lookahead_days=lookahead)
                    states[sym] = st

                if want_v3:
                    mr = margin_map.get(sym) or {}
                    mbuy = _safe_float(mr.get("margin_buy"))
                    st.margin_buy_hist.append(float(mbuy) if math.isfinite(mbuy) else float("nan"))

                # Extract OHLCV. If schema drifts, treat as missing (facts-only).
                raw_o = _safe_float(getattr(row, "open", None))
                raw_h = _safe_float(getattr(row, "high", None))
                raw_lo = _safe_float(getattr(row, "low", None))
                raw_c = _safe_float(getattr(row, "close", None))
                v = _safe_float(getattr(row, "volume", None))
                raw_amount = _safe_float(getattr(row, "amount", None))
                factor = float(adj_factor_map.get(sym, float("nan"))) if use_adjusted_price else 1.0
                o = float(raw_o * factor) if math.isfinite(raw_o) else float("nan")
                h = float(raw_h * factor) if math.isfinite(raw_h) else float("nan")
                lo = float(raw_lo * factor) if math.isfinite(raw_lo) else float("nan")
                c = float(raw_c * factor) if math.isfinite(raw_c) else float("nan")
                raw_amount_value = (
                    raw_amount
                    if math.isfinite(raw_amount)
                    else (float(raw_c * v) if math.isfinite(raw_c) and raw_c > 0.0 and math.isfinite(v) else float("nan"))
                )

                # --- label emission (uses open at t+1 and t+1+H; when at exit day, emit as_of day) ---
                try:
                    st.open_hist.append(float(o))
                except (TypeError, ValueError, OverflowError):
                    # keep moving; label will be treated as missing
                    pass
                # Keep high/low windows aligned with open_hist for risk-adjusted labels (facts-only).
                try:
                    st.high_hist.append(float(h))
                except (TypeError, ValueError, OverflowError):
                    st.high_hist.append(float("nan"))
                try:
                    st.low_hist.append(float(lo))
                except (TypeError, ValueError, OverflowError):
                    st.low_hist.append(float("nan"))

                if emit_date is not None and len(st.open_hist) >= lookahead and len(st.pending) >= lookahead:
                    pending = st.pending[-lookahead]
                    label_window_aligned = _pending_row_matches_emit_date(
                        pending=pending,
                        emit_date=emit_date,
                    )
                    # entry open is the oldest open in the last `lookahead` days (t+1 for the emitted as_of day).
                    try:
                        open_entry = float(st.open_hist[-lookahead])
                        open_exit = float(st.open_hist[-1])
                    except (TypeError, ValueError, OverflowError, IndexError):
                        open_entry = 0.0
                        open_exit = 0.0
                    label_family = str(getattr(cfg, "label_family", "raw_return_v1") or "raw_return_v1")
                    highs = [float(x) for x in list(st.high_hist)[-lookahead:]]
                    lows = [float(x) for x in list(st.low_hist)[-lookahead:]]
                    future_returns = _calc_r1_future_returns_from_open_hist(
                        open_hist=st.open_hist,
                        entry_delay_days=int(cfg.entry_delay_days),
                        label_lookahead_days=int(lookahead),
                        commission=float(cfg.commission),
                        slippage=float(cfg.slippage),
                    )
                    future_max_drawdowns = _calc_r1_future_max_drawdowns_from_window(
                        high_hist=st.high_hist,
                        low_hist=st.low_hist,
                        entry_delay_days=int(cfg.entry_delay_days),
                        label_lookahead_days=int(lookahead),
                    )
                    if label_family in {"raw_return_v1", "open_open_return_v1"} and bool(
                        getattr(cfg, "risk_adjusted_label", False)
                    ):
                        y = _calc_open_to_open_label(
                            open_entry=open_entry,
                            open_exit=open_exit,
                            commission=float(cfg.commission),
                            slippage=float(cfg.slippage),
                        )
                        if y is not None:
                            eps = float(getattr(cfg, "risk_adjusted_epsilon", 0.005) or 0.005)
                            try:
                                max_dd = calc_max_intraday_drawdown(highs=highs, lows=lows)
                            except READONLY_DATASET_EXCEPTIONS:
                                max_dd = None
                            if max_dd is not None and math.isfinite(float(max_dd)):
                                denom = max(float(max_dd), float(eps))
                                if denom > 0.0:
                                    try:
                                        y2 = float(float(y) / float(denom))
                                    except (TypeError, ValueError, OverflowError, ZeroDivisionError):
                                        y2 = None
                                    y = y2 if (y2 is not None and math.isfinite(float(y2))) else None
                    elif is_multi_horizon_ranker_label_family(label_family):
                        future_returns_for_label: dict[str | int, float] = {
                            horizon: value for horizon, value in future_returns.items()
                        }
                        future_max_drawdowns_for_label: dict[str | int, float] = {
                            horizon: value for horizon, value in future_max_drawdowns.items()
                        }
                        y = build_ranker_label_from_multi_horizon_outcomes(
                            label_family=label_family,
                            future_returns_by_horizon=future_returns_for_label,
                            future_max_drawdowns_by_horizon=future_max_drawdowns_for_label,
                        )
                    else:
                        y = build_ranker_label_from_window(
                            label_family=label_family,
                            open_entry=open_entry,
                            open_exit=open_exit,
                            highs=highs,
                            lows=lows,
                            commission=float(cfg.commission),
                            slippage=float(cfg.slippage),
                            epsilon=float(getattr(cfg, "risk_adjusted_epsilon", 0.005) or 0.005),
                            tail_risk_threshold=float(getattr(cfg, "tail_risk_threshold", 0.08) or 0.08),
                    )
                    if not label_window_aligned or y is None:
                        _increment_stats_counter(stats, "dropped_rows", "missing_label")
                    elif not bool(pending.is_tradable):
                        _increment_stats_counter(stats, "dropped_rows", "not_tradable")
                    elif pending.feats is None:
                        _increment_stats_counter(stats, "dropped_rows", "missing_features")
                    else:
                        group_rows.append(dict(pending.feats))
                        group_y_float.append(float(y))
                        group_symbols.append(str(sym))
                        for horizon in _R1_FUTURE_RETURN_HORIZONS:
                            group_future_returns[int(horizon)].append(
                                float(future_returns.get(int(horizon), float("nan")))
                            )
                            group_future_max_drawdowns[int(horizon)].append(
                                float(future_max_drawdowns.get(int(horizon), float("nan")))
                            )

                # Update rolling facts after today's row; feature dispatch below
                # then observes the same state in the iterator path.
                _update_symbol_rolling_state(
                    st=st,
                    close=float(c),
                    high=float(h),
                    low=float(lo),
                    volume=float(v),
                    raw_close=float(raw_c),
                    raw_amount=float(raw_amount_value),
                    use_adjusted_price=bool(use_adjusted_price),
                    as_of_date=str(as_of_date),
                    price_factor=float(factor),
                    open_price=float(o),
                )

                if want_v9 or want_v10_1 or want_v10_2a or want_v10_2b or want_v11 or want_v11_1:
                    fund_row = fund_map.get(sym)
                    industry = normalize_industry_name(industry_by_symbol.get(sym))
                    ind_code = float(industry_code_map.get(str(industry), industry_code_map.get("unknown", 0)))
                    margin_row = margin_map.get(sym)
                    fina_row = fina_map.get(sym)
                    sf = sector_feature_map.get(sym)
                    sector_row = {}
                    if sf is not None:
                        sector_row.update(
                            {
                                "sector_pct_change": sf.sector_pct_change,
                                "sector_turnover_rate": sf.sector_turnover_rate,
                                "sector_count": sf.sector_count,
                                "industry_net_amount": sf.industry_net_amount,
                                "industry_flow_balance_ratio": sf.industry_flow_balance_ratio,
                                "industry_net_amount_per_company": sf.industry_net_amount_per_company,
                                "concept_net_amount": sf.concept_net_amount,
                                "concept_flow_balance_ratio": sf.concept_flow_balance_ratio,
                            }
                        )
                    if isinstance(sector_summary_row, dict) and sector_summary_row:
                        sector_row.update(sector_summary_row)
                    branch_market_env_row: Mapping[str, object] | None = None
                    if isinstance(market_env_frame, pd.DataFrame) and not market_env_frame.empty:
                        try:
                            exact = market_env_frame.loc[market_env_frame.index == pd.Timestamp(as_of_date).normalize()]
                            if not exact.empty:
                                branch_market_env_row = _dict_str_any(exact.tail(1).iloc[0].to_dict())
                        except READONLY_DATASET_EXCEPTIONS:
                            branch_market_env_row = None
                    structure_intent_row = dict(structure_intent_by_date.get(str(as_of_date)) or {}).get(sym)
                    stock_behavior_row_for_features: Mapping[str, object] | None = stock_behavior_map.get(sym)
                    if use_adjusted_price:
                        stock_behavior_row_for_features = _build_adjusted_stock_behavior_row(
                            st=st,
                            market_return_20d=adjusted_market_return_20d,
                        )
                        adjusted_price_frame = _state_to_price_frame(st, symbol=sym)
                        structure_intent_row = _build_adjusted_structure_intent_row(
                            frame=adjusted_price_frame,
                        )
                    if want_v11_1:
                        feats_today = _calc_features_from_state_v11_1_energy_profile_candidate(
                            st=st,
                            fund_row=fund_row,
                            industry_code=ind_code,
                            margin_row=margin_row,
                            fina_row=fina_row,
                            sector_row=sector_row,
                            market_env_row=branch_market_env_row,
                            stock_behavior_row=stock_behavior_row_for_features,
                            structure_intent_row=structure_intent_row if isinstance(structure_intent_row, dict) else None,
                        )
                    elif want_v10_1 or want_v11:
                        feats_today = _calc_features_from_state_v10_1_market_heat_plus_structure_candidate(
                            st=st,
                            fund_row=fund_row,
                            industry_code=ind_code,
                            margin_row=margin_row,
                            fina_row=fina_row,
                            sector_row=sector_row,
                            market_env_row=branch_market_env_row,
                            stock_behavior_row=stock_behavior_row_for_features,
                            structure_intent_row=structure_intent_row if isinstance(structure_intent_row, dict) else None,
                        )
                    elif want_v10_2a:
                        feats_today = _calc_features_from_state_v10_2a_market_heat_candidate(
                            st=st,
                            fund_row=fund_row,
                            industry_code=ind_code,
                            margin_row=margin_row,
                            fina_row=fina_row,
                            sector_row=sector_row,
                            market_env_row=branch_market_env_row,
                            stock_behavior_row=stock_behavior_row_for_features,
                        )
                    elif want_v10_2b:
                        feats_today = _calc_features_from_state_v10_2b_structure_candidate(
                            st=st,
                            fund_row=fund_row,
                            industry_code=ind_code,
                            margin_row=margin_row,
                            fina_row=fina_row,
                            sector_row=sector_row,
                            market_env_row=branch_market_env_row,
                            stock_behavior_row=stock_behavior_row_for_features,
                            structure_intent_row=structure_intent_row if isinstance(structure_intent_row, dict) else None,
                        )
                    else:
                        feats_today = _calc_features_from_state_v9_structure_intent_candidate(
                            st=st,
                            fund_row=fund_row,
                            industry_code=ind_code,
                            margin_row=margin_row,
                            fina_row=fina_row,
                            sector_row=sector_row,
                            market_env_row=branch_market_env_row,
                            stock_behavior_row=stock_behavior_map.get(sym),
                            structure_intent_row=structure_intent_row if isinstance(structure_intent_row, dict) else None,
                        )
                elif want_v8:
                    fund_row = fund_map.get(sym)
                    industry = normalize_industry_name(industry_by_symbol.get(sym))
                    ind_code = float(industry_code_map.get(str(industry), industry_code_map.get("unknown", 0)))
                    margin_row = margin_map.get(sym)
                    fina_row = fina_map.get(sym)
                    sf = sector_feature_map.get(sym)
                    sector_row = {}
                    if sf is not None:
                        sector_row.update(
                            {
                                "sector_pct_change": sf.sector_pct_change,
                                "sector_turnover_rate": sf.sector_turnover_rate,
                                "sector_count": sf.sector_count,
                                "industry_net_amount": sf.industry_net_amount,
                                "industry_flow_balance_ratio": sf.industry_flow_balance_ratio,
                                "industry_net_amount_per_company": sf.industry_net_amount_per_company,
                                "concept_net_amount": sf.concept_net_amount,
                                "concept_flow_balance_ratio": sf.concept_flow_balance_ratio,
                            }
                        )
                    if isinstance(sector_summary_row, dict) and sector_summary_row:
                        sector_row.update(sector_summary_row)
                    feats_today = _calc_features_from_state_v8_large_order_flow_candidate(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=sector_row,
                        market_env_row=branch_market_env_row,
                        stock_behavior_row=stock_behavior_map.get(sym),
                        fund_flow_row=fund_flow_map.get(sym),
                    )
                elif want_v7:
                    fund_row = fund_map.get(sym)
                    industry = normalize_industry_name(industry_by_symbol.get(sym))
                    ind_code = float(industry_code_map.get(str(industry), industry_code_map.get("unknown", 0)))
                    margin_row = margin_map.get(sym)
                    fina_row = fina_map.get(sym)
                    sf = sector_feature_map.get(sym)
                    sector_row = {}
                    if sf is not None:
                        sector_row.update(
                            {
                                "sector_pct_change": sf.sector_pct_change,
                                "sector_turnover_rate": sf.sector_turnover_rate,
                                "sector_count": sf.sector_count,
                                "industry_net_amount": sf.industry_net_amount,
                                "industry_flow_balance_ratio": sf.industry_flow_balance_ratio,
                                "industry_net_amount_per_company": sf.industry_net_amount_per_company,
                                "concept_net_amount": sf.concept_net_amount,
                                "concept_flow_balance_ratio": sf.concept_flow_balance_ratio,
                            }
                        )
                    if isinstance(sector_summary_row, dict) and sector_summary_row:
                        sector_row.update(sector_summary_row)
                    feats_today = _calc_features_from_state_v7_sector_resonance_candidate(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=sector_row,
                        market_env_row=branch_market_env_row,
                        stock_behavior_row=stock_behavior_map.get(sym),
                    )
                elif want_v6:
                    fund_row = fund_map.get(sym)
                    industry = normalize_industry_name(industry_by_symbol.get(sym))
                    ind_code = float(industry_code_map.get(str(industry), industry_code_map.get("unknown", 0)))
                    margin_row = margin_map.get(sym)
                    fina_row = fina_map.get(sym)
                    branch_sector_row: Mapping[str, object] | None = None
                    if sector_provider is not None:
                        try:
                            sector_feature = sector_provider.get_stock_sector_features(con_code=str(sym), trade_date=as_of_yyyymmdd)
                            branch_sector_row = {
                                "sector_pct_change": sector_feature.sector_pct_change,
                                "sector_turnover_rate": sector_feature.sector_turnover_rate,
                                "sector_count": sector_feature.sector_count,
                                "industry_net_amount": sector_feature.industry_net_amount,
                                "industry_flow_balance_ratio": sector_feature.industry_flow_balance_ratio,
                                "industry_net_amount_per_company": sector_feature.industry_net_amount_per_company,
                                "concept_net_amount": sector_feature.concept_net_amount,
                                "concept_flow_balance_ratio": sector_feature.concept_flow_balance_ratio,
                            }
                            if isinstance(sector_summary_row, dict) and sector_summary_row:
                                branch_sector_row.update(sector_summary_row)
                        except READONLY_DATASET_EXCEPTIONS:
                            branch_sector_row = None
                    branch_market_env_row = None
                    if isinstance(market_env_frame, pd.DataFrame) and not market_env_frame.empty:
                        try:
                            exact = market_env_frame.loc[market_env_frame.index == pd.Timestamp(as_of_date).normalize()]
                            if not exact.empty:
                                branch_market_env_row = _dict_str_any(exact.tail(1).iloc[0].to_dict())
                        except READONLY_DATASET_EXCEPTIONS:
                            branch_market_env_row = None
                    feats_today = _calc_features_from_state_v6(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=branch_sector_row,
                        market_env_row=branch_market_env_row,
                        stock_behavior_row=stock_behavior_map.get(str(sym)),
                    )
                elif want_v5:
                    fund_row = fund_map.get(sym)
                    industry = normalize_industry_name(industry_by_symbol.get(sym))
                    ind_code = float(industry_code_map.get(str(industry), industry_code_map.get("unknown", 0)))
                    margin_row = margin_map.get(sym)
                    fina_row = fina_map.get(sym)
                    branch_sector_row = None
                    if sector_provider is not None:
                        try:
                            sector_feature = sector_provider.get_stock_sector_features(con_code=str(sym), trade_date=as_of_yyyymmdd)
                            branch_sector_row = {
                                "sector_pct_change": sector_feature.sector_pct_change,
                                "sector_turnover_rate": sector_feature.sector_turnover_rate,
                                "sector_count": sector_feature.sector_count,
                                "industry_net_amount": sector_feature.industry_net_amount,
                                "industry_net_amount_rate": sector_feature.industry_net_amount_rate,
                                "industry_flow_balance_ratio": sector_feature.industry_flow_balance_ratio,
                                "industry_net_amount_per_company": sector_feature.industry_net_amount_per_company,
                                "concept_net_amount": sector_feature.concept_net_amount,
                                "concept_net_amount_rate": sector_feature.concept_net_amount_rate,
                                "concept_flow_balance_ratio": sector_feature.concept_flow_balance_ratio,
                                "concept_net_amount_per_company": sector_feature.concept_net_amount_per_company,
                            }
                            if isinstance(sector_summary_row, dict) and sector_summary_row:
                                branch_sector_row.update(sector_summary_row)
                        except READONLY_DATASET_EXCEPTIONS:
                            branch_sector_row = None
                    branch_market_env_row = None
                    if isinstance(market_env_frame, pd.DataFrame) and not market_env_frame.empty:
                        try:
                            exact = market_env_frame.loc[market_env_frame.index == pd.Timestamp(as_of_date).normalize()]
                            if not exact.empty:
                                branch_market_env_row = _dict_str_any(exact.tail(1).iloc[0].to_dict())
                        except READONLY_DATASET_EXCEPTIONS:
                            branch_market_env_row = None
                    feats_today = _calc_features_from_state_v5(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=branch_sector_row,
                        market_env_row=branch_market_env_row,
                        stock_behavior_row=stock_behavior_map.get(str(sym)),
                    )
                elif want_v4:
                    fund_row = fund_map.get(sym)
                    industry = normalize_industry_name(industry_by_symbol.get(sym))
                    ind_code = float(industry_code_map.get(str(industry), industry_code_map.get("unknown", 0)))
                    margin_row = margin_map.get(sym)
                    fina_row = fina_map.get(sym)
                    feats_today = _calc_features_from_state_v4(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                    )
                elif want_v3:
                    fund_row = fund_map.get(sym)
                    industry = normalize_industry_name(industry_by_symbol.get(sym))
                    ind_code = float(industry_code_map.get(str(industry), industry_code_map.get("unknown", 0)))
                    margin_row = margin_map.get(sym)
                    feats_today = _calc_features_from_state_v3(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                    )
                else:
                    feats_today = _calc_features_from_state(st)
                st.pending.append(
                    _PendingRow(
                        as_of_date=str(as_of_date),
                        is_tradable=bool(sym in kept_set),
                        feats=feats_today,
                    )
                )

            # Flush the group if applicable.
            _maybe_report_progress(day_index=day_idx, snapshot_date=as_of_date)
            if emit_date is None:
                continue

            # Purge/embargo around split boundaries (Gate TS1).
            if emit_date in purge_set:
                _increment_stats_counter(stats, "dropped_groups", "purged")
                continue

            split = _split_of_as_of_date(cfg, emit_date)
            if split is None:
                _increment_stats_counter(stats, "dropped_groups", "unknown_split")
                continue
            if split not in set(include_splits):
                continue

            if len(group_rows) < 2:
                _increment_stats_counter(stats, "dropped_groups", "too_small")
                continue

            # C1: industry-neutral label (best-effort; facts-only). Apply before relevance encoding.
            pre_neutral_group_y_float = [float(v) for v in list(group_y_float or []) if math.isfinite(float(v))]
            if bool(getattr(cfg, "industry_neutral_label", False)):
                try:
                    # labels by symbol for this cross-section group
                    labels_by_sym = {str(s): float(y) for s, y in zip(group_symbols, group_y_float, strict=True)}
                    neutral = neutralize_labels_by_industry(labels=labels_by_sym, industry_map=industry_by_symbol)
                    if neutral:
                        group_y_float = [float(neutral.get(str(s), float(y))) for s, y in zip(group_symbols, group_y_float, strict=True)]
                except FACTS_ONLY_LABEL_NEUTRALIZATION_EXCEPTIONS:
                    # keep original labels if anything goes wrong (facts-only degradation)
                    pass

            # Encode relevance labels per-group (facts-only encoding supplied by caller).
            y_int = encode_relevance(list(group_y_float))
            if len(y_int) != len(group_rows):
                # Defensive: treat as group drop (avoid silent mismatch).
                _increment_stats_counter(stats, "dropped_groups", "too_small")
                continue

            X = pd.DataFrame(group_rows)
            # Ensure stable feature column order; missing cols -> NaN (LGBM can handle NaN).
            for feature_col in cfg.feature_cols:
                if feature_col not in X.columns:
                    X[feature_col] = np.nan
            feature_frame = X[list(cfg.feature_cols)].copy()
            _emit_pandera_feature_matrix_readonly_alert(
                feature_frame=feature_frame,
                feature_cols=tuple(str(c) for c in cfg.feature_cols),
                as_of_date=str(emit_date),
                split=str(split),
                strictness=pandera_mode,
            )
            X2 = feature_frame.to_numpy(dtype=float)
            y_array = np.asarray([int(x) for x in y_int], dtype=int)

            _increment_stats_counter(stats, "splits", str(split))
            _update_label_distribution_acc(
                stats=stats,
                split=str(split),
                label_values=list(group_y_float),
                pre_neutral_values=list(pre_neutral_group_y_float),
            )
            _update_future_return_diag_acc(
                stats=stats,
                split=str(split),
                future_returns_by_horizon=group_future_returns,
            )
            groups_emitted += 1
            if max_groups is not None and int(max_groups) > 0 and groups_emitted > int(max_groups):
                _increment_stats_counter(stats, "dropped_groups", "max_groups")
                break

            yield {
                "as_of_date": str(emit_date),
                "split": str(split),
                "X": X2,
                "y": y_array,
                "symbols": list(group_symbols),
                "future_returns_by_horizon": {
                    f"{int(horizon)}d": np.asarray(
                        [float(v) for v in list(group_future_returns.get(int(horizon)) or [])],
                        dtype=float,
                    )
                    for horizon in _R1_FUTURE_RETURN_HORIZONS
                },
                "future_max_drawdowns_by_horizon": {
                    f"{int(horizon)}d": np.asarray(
                        [float(v) for v in list(group_future_max_drawdowns.get(int(horizon)) or [])],
                        dtype=float,
                    )
                    for horizon in _R1_FUTURE_RETURN_HORIZONS
                },
            }

    return _iter(), _finalize_future_return_diag_stats(stats)


def calc_feature_non_nan_ratio_by_col(*, X: np.ndarray, feature_cols: tuple[str, ...]) -> dict[str, float]:
    """Compute per-feature non-NaN ratio for a dense numeric feature matrix.

    Notes:
    - We treat non-finite (NaN/Inf) as missing.
    - This function is used for *data quality gates* (fix-xuangu-2 DoD) and for manifest/debug visibility.
    """
    if not isinstance(X, np.ndarray):
        raise TypeError("X must be a numpy array")
    if X.ndim != 2:
        raise ValueError("X must be a 2D array")
    if X.shape[1] != len(feature_cols):
        raise ValueError("X.shape[1] must match feature_cols length")

    n = int(X.shape[0])
    if n <= 0:
        return {str(c): 0.0 for c in feature_cols}

    # np.isfinite handles NaN/Inf together.
    ok = np.isfinite(X)
    ratios = ok.sum(axis=0) / float(n)
    out: dict[str, float] = {}
    for c, r in zip(feature_cols, ratios.tolist(), strict=True):
        try:
            out[str(c)] = float(r)
        except (TypeError, ValueError, OverflowError):
            out[str(c)] = 0.0
    return out


def evaluate_new_feature_coverage_gate(
    *,
    X: np.ndarray,
    feature_cols: tuple[str, ...],
    base_feature_cols: tuple[str, ...],
    min_non_nan_ratio: float = 0.5,
    feature_supply_registry: Mapping[str, Mapping[str, object]] | None = None,
) -> FeatureCoverageGateResult:
    """Data quality gate: newly introduced features must be sufficiently non-missing.

    This is a *facts-only* gate: it does not impute or fabricate. It only measures coverage.

    Returns a dict suitable for writing into training manifest.
    """
    min_ratio = float(min_non_nan_ratio)
    if not (0.0 <= min_ratio <= 1.0):
        raise ValueError("min_non_nan_ratio must be in [0, 1]")

    ratios = calc_feature_non_nan_ratio_by_col(X=X, feature_cols=feature_cols)
    base = {str(c) for c in base_feature_cols}
    new_cols = [str(c) for c in feature_cols if str(c) not in base]
    gated_new_cols: list[str] = []
    skipped_new_features: list[SkippedNewFeaturePayload] = []
    unregistered_new_features: list[str] = []
    if isinstance(feature_supply_registry, Mapping) and feature_supply_registry:
        for c in new_cols:
            spec = feature_supply_registry.get(str(c))
            if not isinstance(spec, Mapping):
                gated_new_cols.append(str(c))
                unregistered_new_features.append(str(c))
                continue
            if bool(spec.get("coverage_gate_required")) and str(spec.get("status") or "") == "active":
                gated_new_cols.append(str(c))
                continue
            skipped_new_features.append(
                {
                    "feature": str(c),
                    "status": str(spec.get("status") or ""),
                    "readiness_status": str(spec.get("readiness_status") or ""),
                    "coverage_gate_required": bool(spec.get("coverage_gate_required")),
                }
            )
    else:
        gated_new_cols = list(new_cols)

    failing: list[FailingNewFeaturePayload] = []
    for c in gated_new_cols:
        r = float(ratios.get(str(c), 0.0))
        if not (r >= min_ratio):
            failing.append({"feature": str(c), "non_nan_ratio": float(r), "min_non_nan_ratio": float(min_ratio)})

    return {
        "passed": (len(failing) == 0),
        "min_non_nan_ratio": float(min_ratio),
        "base_feature_cols": list(base_feature_cols),
        "new_feature_cols": list(new_cols),
        "gated_new_feature_cols": list(gated_new_cols),
        "skipped_new_features": list(skipped_new_features),
        "unregistered_new_features": list(unregistered_new_features),
        "non_nan_ratio_by_feature": dict(ratios),
        "failing_new_features": list(failing),
    }


__all__ = [
    "SSOTRankerDatasetConfig",
    "SharedTraderDatasetRequest",
    "build_ssot_ranker_datasets_shared_scan",
    "slice_shared_ranker_dataset_parts_to_exact_request",
    "iter_ssot_cross_section_ranker_groups",
    "calc_feature_non_nan_ratio_by_col",
    "evaluate_new_feature_coverage_gate",
    "load_stk_limit_snapshot",
    "load_suspend_snapshot",
    "filter_universe_tradable_as_of_snapshot",
]
