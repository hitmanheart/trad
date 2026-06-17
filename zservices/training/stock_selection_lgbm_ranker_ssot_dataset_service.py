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

import json
import logging
import math
import time
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config.path_manager import PathManager
from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FEATURE_SET_VERSION
from share.contracts.sector_moneyflow_feature_contracts import (
    SECTOR_MONEYFLOW_HISTORY_ONLY_FEATURE_NAMES,
    SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES,
)
from share.utils.stock_basic_snapshot import load_latest_stock_basic_snapshot, normalize_industry_name
from share.utils.stock_selection_supervised_features import (
    build_ranker_label_from_multi_horizon_outcomes,
    build_ranker_label_from_window,
    calc_max_intraday_drawdown,
    is_multi_horizon_ranker_label_family,
    neutralize_labels_by_industry,
    requires_experimental_multi_horizon_label_gate,
)
from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot
from share.validation import (
    append_pandera_readonly_alert,
    get_pandera_readonly_alerts_path,
    validate_feature_matrix_contract,
)
from zservices.trading.stock_selection_service import filter_universe_tradable_as_of_snapshot

logger = logging.getLogger(__name__)

_R1_FUTURE_RETURN_HORIZONS = (5, 10, 20, 60)
_DAILY_SNAPSHOT_READ_RETRY_ATTEMPTS = 3
_DAILY_SNAPSHOT_READ_RETRY_SLEEP_SECONDS = 0.15
_DAILY_SNAPSHOT_READ_FAILURE_SAMPLE_LIMIT = 12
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


def _sector_feature_to_ranker_row(sector_feature: object, *, include_rates: bool = False) -> dict[str, Any]:
    row = {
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
    sector_row: dict[str, Any] | None,
    sector_summary_row: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if isinstance(sector_summary_row, dict) and sector_summary_row:
        out = dict(sector_row or {})
        out.update(sector_summary_row)
        return out
    return sector_row


def _yyyymmdd_to_iso(yyyymmdd: str) -> str:
    s = str(yyyymmdd).strip().replace("-", "")
    if len(s) < 8 or not s[:8].isdigit():
        raise ValueError(f"invalid yyyymmdd: {yyyymmdd!r}")
    y = s[:8]
    return f"{y[:4]}-{y[4:6]}-{y[6:8]}"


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


def _read_daily_snapshot_csv_with_retry(path: Path) -> tuple[pd.DataFrame | None, dict[str, Any] | None]:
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


def _record_snapshot_read_success(stats: dict[str, Any]) -> None:
    stats["snapshot_read_success_days"] = int(stats.get("snapshot_read_success_days") or 0) + 1


def _record_snapshot_read_failure(*, stats: dict[str, Any], failure: dict[str, Any]) -> None:
    stats["snapshot_read_failed_days"] = int(stats.get("snapshot_read_failed_days") or 0) + 1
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
                "attempts": int(failure.get("attempts") or 0),
            }
        )
    stats["snapshot_read_failure_samples"] = samples


def _resolve_stock_daily_daily_snapshot_dir() -> Path:
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return raw_root / "stock" / "stock_daily" / "daily"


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


def _resolve_structure_intent_tmp_dir() -> Path:
    pm = PathManager()
    try:
        runtime_root = pm.get_runtime_dir()
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        runtime_root = Path("runtime_data")
    return Path(runtime_root) / "tmp"


def _structure_intent_lgbm_roots(tmp_dir: Path | None = None) -> list[Path]:
    if tmp_dir is not None:
        return [Path(tmp_dir)]

    tmp_root = _resolve_structure_intent_tmp_dir()
    fullscope_root = tmp_root / "structure_intent_fullscope"
    roots = [tmp_root]
    if (fullscope_root / "structure_intent_report_last.json").exists() or (
        fullscope_root / "structure_intent_report_history"
    ).exists():
        roots.append(fullscope_root)
    return roots


def _resolve_stock_basic_dir() -> Path:
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return raw_root / "stock" / "basic"


def _load_latest_stock_basic_snapshot(*, as_of_yyyymmdd: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load the latest stock_basic snapshot <= as_of_yyyymmdd (global_versioned)."""
    d = _resolve_stock_basic_dir()
    diag: dict[str, Any] = {"dir": str(d).replace("\\", "/"), "path": "", "status": "missing"}
    if not d.exists():
        return pd.DataFrame(), diag

    best: Path | None = None
    best_ymd = ""
    for p in d.glob("stock_basic_*.csv"):
        name = p.name
        if not name.startswith("stock_basic_") or not name.endswith(".csv"):
            continue
        mid = name[len("stock_basic_") : -len(".csv")]
        if len(mid) < 8 or not mid[:8].isdigit():
            continue
        ymd = mid[:8]
        if ymd <= str(as_of_yyyymmdd) and ymd >= best_ymd:
            best_ymd = ymd
            best = p

    if best is None:
        return pd.DataFrame(), diag

    try:
        df = pd.read_csv(best, usecols=["ts_code", "industry"])
    except (OSError, ValueError, KeyError, pd.errors.ParserError):
        return pd.DataFrame(), diag

    if df is None or df.empty or "ts_code" not in df.columns:
        return pd.DataFrame(), diag

    df = df.copy()
    df["ts_code"] = df["ts_code"].astype(str)
    diag.update(
        {
            "path": str(best).replace("\\", "/"),
            "status": "ok",
            "as_of_yyyymmdd": str(as_of_yyyymmdd),
            "snapshot_yyyymmdd": str(best_ymd),
        }
    )
    return df, diag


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

    # Purge/embargo around split boundaries (derived from max forward horizon/holding period)
    embargo_trading_days: int = 6  # default = entry_delay_days + horizon_days

    # Snapshot day window (tight bounds are enforced by caller)
    start_yyyymmdd: str = "20221101"
    end_yyyymmdd: str = "20260209"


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


@dataclass
class _SymbolState:
    prev_close: float | None
    close_hist: deque[float]
    open_feature_hist: deque[float]
    vol_hist: deque[float]
    amt_hist: deque[float]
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


def _new_symbol_state(*, lookahead_days: int) -> _SymbolState:
    future_diag_lookahead = max(int(lookahead_days), 1 + max(_R1_FUTURE_RETURN_HORIZONS))
    return _SymbolState(
        prev_close=None,
        close_hist=deque(maxlen=61),
        open_feature_hist=deque(maxlen=61),
        vol_hist=deque(maxlen=60),
        amt_hist=deque(maxlen=60),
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
    )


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
        "atr_20d": float(st.tr_sum_20 / 20.0) if len(st.tr_hist) >= 20 else float("nan"),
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
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return float("nan")
    return float(x) if math.isfinite(x) else float("nan")


def _read_structure_intent_report(path: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _load_structure_intent_symbol_readout_by_date(tmp_dir: Path | None = None) -> dict[str, dict[str, dict[str, Any]]]:
    candidates: list[Path] = []
    for root in _structure_intent_lgbm_roots(tmp_dir=tmp_dir):
        history_dir = root / "structure_intent_report_history"
        if history_dir.exists():
            candidates.extend(sorted(history_dir.glob("*.json")))
        last_path = root / "structure_intent_report_last.json"
        if last_path.exists():
            candidates.append(last_path)

    out: dict[str, dict[str, dict[str, Any]]] = {}
    for path in candidates:
        payload = _read_structure_intent_report(path)
        if not isinstance(payload, dict):
            continue
        if not bool(payload.get("research_only", True)) or bool(payload.get("formal_use_allowed", False)):
            continue
        results = payload.get("results") if isinstance(payload.get("results"), dict) else {}
        windows = results.get("windows") if isinstance(results.get("windows"), list) else []
        for window in windows:
            if not isinstance(window, dict):
                continue
            trade_date = str(window.get("trade_date") or "").strip()
            symbol_map = window.get("symbol_readout_map") if isinstance(window.get("symbol_readout_map"), dict) else {}
            if not trade_date or not symbol_map:
                continue
            day_out = out.setdefault(trade_date, {})
            for symbol, row in symbol_map.items():
                if not isinstance(row, dict):
                    continue
                symbol_text = str(symbol or "").strip()
                if not symbol_text:
                    continue
                day_out[symbol_text] = dict(row)
    return out


def _calc_features_from_state_v3(
    *,
    st: _SymbolState,
    fund_row: dict[str, Any] | None,
    industry_code: float | None,
    margin_row: dict[str, Any] | None,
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
    fund_row: dict[str, Any] | None,
    industry_code: float | None,
    margin_row: dict[str, Any] | None,
    fina_row: dict[str, Any] | None,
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


def _resolve_market_env_feature_row(market_env_row: dict[str, Any] | None) -> dict[str, float]:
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
    if not isinstance(probability_distribution, dict):
        probability_distribution = payload.get("market_env_probability_distribution")
    if not isinstance(probability_distribution, dict):
        raw_json = payload.get("market_env_probability_distribution_json")
        if isinstance(raw_json, str):
            try:
                probability_distribution = json.loads(raw_json)
            except json.JSONDecodeError:
                probability_distribution = None
    values = build_market_env_probability_observation_features(
        probability_distribution=probability_distribution if isinstance(probability_distribution, dict) else None,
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
    fund_row: dict[str, Any] | None,
    industry_code: float | None,
    margin_row: dict[str, Any] | None,
    fina_row: dict[str, Any] | None,
    sector_row: dict[str, Any] | None,
    market_env_row: dict[str, Any] | None,
    stock_behavior_row: dict[str, Any] | None,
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
    fund_row: dict[str, Any] | None,
    industry_code: float | None,
    margin_row: dict[str, Any] | None,
    fina_row: dict[str, Any] | None,
    sector_row: dict[str, Any] | None,
    market_env_row: dict[str, Any] | None,
    stock_behavior_row: dict[str, Any] | None,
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
    fund_row: dict[str, Any] | None,
    industry_code: float | None,
    margin_row: dict[str, Any] | None,
    fina_row: dict[str, Any] | None,
    sector_row: dict[str, Any] | None,
    market_env_row: dict[str, Any] | None,
    stock_behavior_row: dict[str, Any] | None,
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


def _resolve_large_order_flow_features(fund_flow_row: dict[str, Any] | None) -> dict[str, float]:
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
    fund_row: dict[str, Any] | None,
    industry_code: float | None,
    margin_row: dict[str, Any] | None,
    fina_row: dict[str, Any] | None,
    sector_row: dict[str, Any] | None,
    market_env_row: dict[str, Any] | None,
    stock_behavior_row: dict[str, Any] | None,
    fund_flow_row: dict[str, Any] | None,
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


def _resolve_structure_intent_features(structure_intent_row: dict[str, Any] | None) -> dict[str, float]:
    row = dict(structure_intent_row or {})
    scores = row.get("structure_scores") if isinstance(row.get("structure_scores"), dict) else row
    return {
        "structure_pullback_quality": _safe_float(scores.get("pullback_quality")),
        "structure_distribution_risk_score": _safe_float(scores.get("distribution_risk_score")),
    }


def _calc_features_from_state_v9_structure_intent_candidate(
    *,
    st: _SymbolState,
    fund_row: dict[str, Any] | None,
    industry_code: float | None,
    margin_row: dict[str, Any] | None,
    fina_row: dict[str, Any] | None,
    sector_row: dict[str, Any] | None,
    market_env_row: dict[str, Any] | None,
    stock_behavior_row: dict[str, Any] | None,
    structure_intent_row: dict[str, Any] | None,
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
    fund_row: dict[str, Any] | None,
    industry_code: float | None,
    margin_row: dict[str, Any] | None,
    fina_row: dict[str, Any] | None,
    sector_row: dict[str, Any] | None,
    market_env_row: dict[str, Any] | None,
    stock_behavior_row: dict[str, Any] | None,
    structure_intent_row: dict[str, Any] | None,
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
    fund_row: dict[str, Any] | None,
    industry_code: float | None,
    margin_row: dict[str, Any] | None,
    fina_row: dict[str, Any] | None,
    sector_row: dict[str, Any] | None,
    market_env_row: dict[str, Any] | None,
    stock_behavior_row: dict[str, Any] | None,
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
    fund_row: dict[str, Any] | None,
    industry_code: float | None,
    margin_row: dict[str, Any] | None,
    fina_row: dict[str, Any] | None,
    sector_row: dict[str, Any] | None,
    market_env_row: dict[str, Any] | None,
    stock_behavior_row: dict[str, Any] | None,
    structure_intent_row: dict[str, Any] | None,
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
    fund_row: dict[str, Any] | None,
    industry_code: float | None,
    margin_row: dict[str, Any] | None,
    fina_row: dict[str, Any] | None,
    sector_row: dict[str, Any] | None,
    market_env_row: dict[str, Any] | None,
    stock_behavior_row: dict[str, Any] | None,
    structure_intent_row: dict[str, Any] | None,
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


def _split_of_as_of_date(cfg: SSOTRankerDatasetConfig, as_of_date: str) -> str | None:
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
    boundary_month: int,
    embargo_trading_days: int,
) -> set[str]:
    """Purge/embargo days around the first trading day whose YYYYMM >= boundary_month."""
    if not calendar_iso:
        return set()
    idx = None
    for i, d in enumerate(calendar_iso):
        if _month_yyyymm(d) >= int(boundary_month):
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
) -> dict[str, Any]:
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
            "entry_delay_days": int(cfg.entry_delay_days),
            "horizon_days": int(cfg.horizon_days),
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
            "feature_cols": list(cfg.feature_cols),
            "train_months": [int(cfg.train_month_start), int(cfg.train_month_end)],
            "val_months": [int(cfg.val_month_start), int(cfg.val_month_end)],
            "test_months": [int(cfg.test_month_start), int(cfg.test_month_end)],
            "train_window_months": int(cfg.train_window_months) if cfg.train_window_months is not None else None,
            "val_window_months": int(cfg.val_window_months) if cfg.val_window_months is not None else None,
            "test_window_months": int(cfg.test_window_months) if cfg.test_window_months is not None else None,
            "start_yyyymmdd": str(cfg.start_yyyymmdd),
            "end_yyyymmdd": str(cfg.end_yyyymmdd),
            "embargo_trading_days": int(cfg.embargo_trading_days),
        },
    }


def _validate_label_family_preflight(*, cfg: SSOTRankerDatasetConfig) -> str | None:
    label_family = str(getattr(cfg, "label_family", "") or "").strip().lower()
    if requires_experimental_multi_horizon_label_gate(label_family) and not bool(
        getattr(cfg, "allow_experimental_multi_horizon_label", False)
    ):
        return f"multi_horizon_label_family_requires_research_only_gate:{label_family}"
    return None


def _calc_r1_future_returns_from_open_hist(
    *,
    open_hist: deque[float] | list[float],
    entry_delay_days: int,
    commission: float,
    slippage: float,
) -> dict[int, float]:
    out: dict[int, float] = {}
    hist = list(open_hist or [])
    for horizon in _R1_FUTURE_RETURN_HORIZONS:
        lookahead = int(entry_delay_days) + int(horizon)
        if len(hist) < lookahead:
            out[int(horizon)] = float("nan")
            continue
        try:
            open_entry = float(hist[-lookahead])
            open_exit = float(hist[-1])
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
) -> dict[int, float]:
    out: dict[int, float] = {}
    highs = list(high_hist or [])
    lows = list(low_hist or [])
    for horizon in _R1_FUTURE_RETURN_HORIZONS:
        lookahead = int(entry_delay_days) + int(horizon)
        if len(highs) < lookahead or len(lows) < lookahead:
            out[int(horizon)] = float("nan")
            continue
        try:
            max_dd = calc_max_intraday_drawdown(
                highs=[float(x) for x in highs[-lookahead:]],
                lows=[float(x) for x in lows[-lookahead:]],
            )
        except (TypeError, ValueError, OverflowError):
            max_dd = None
        out[int(horizon)] = float(max_dd) if max_dd is not None and math.isfinite(float(max_dd)) else float("nan")
    return out


def _update_future_return_diag_acc(
    *,
    stats: dict[str, Any],
    split: str,
    future_returns_by_horizon: dict[int, list[float]],
) -> None:
    root = stats.get("_future_return_diag_acc") if isinstance(stats, dict) else None
    split_node = root.get(str(split)) if isinstance(root, dict) else None
    if not isinstance(split_node, dict):
        return
    for horizon in _R1_FUTURE_RETURN_HORIZONS:
        values = future_returns_by_horizon.get(int(horizon)) or []
        valid = [float(v) for v in values if math.isfinite(float(v))]
        if not valid:
            continue
        node = split_node.get(f"{int(horizon)}d")
        if not isinstance(node, dict):
            continue
        node["future_return_sum"] = float(node.get("future_return_sum") or 0.0) + float(sum(valid))
        node["future_return_count"] = int(node.get("future_return_count") or 0) + int(len(valid))


def _update_label_distribution_acc(
    *,
    stats: dict[str, Any],
    split: str,
    label_values: list[float],
    pre_neutral_values: list[float] | None = None,
) -> None:
    root = stats.get("_label_distribution_acc") if isinstance(stats, dict) else None
    split_node = root.get(str(split)) if isinstance(root, dict) else None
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
        split_node["pre_neutral_variance_sum"] = float(split_node.get("pre_neutral_variance_sum") or 0.0) + float(pre_var)
        split_node["post_neutral_variance_sum"] = float(split_node.get("post_neutral_variance_sum") or 0.0) + float(post_var)
        split_node["variance_group_count"] = int(split_node.get("variance_group_count") or 0) + 1


def _finalize_future_return_diag_stats(stats: dict[str, Any]) -> dict[str, Any]:
    root = stats.pop("_future_return_diag_acc", None) if isinstance(stats, dict) else None
    label_root = stats.pop("_label_distribution_acc", None) if isinstance(stats, dict) else None
    out: dict[str, Any] = {}
    if not isinstance(root, dict):
        stats["future_return_diagnostics"] = out
        stats["label_distribution_by_split"] = {}
        return stats
    for split, split_node in root.items():
        if not isinstance(split_node, dict):
            continue
        split_out: dict[str, Any] = {}
        for horizon_key, node in split_node.items():
            if not isinstance(node, dict):
                continue
            count = int(node.get("future_return_count") or 0)
            total = float(node.get("future_return_sum") or 0.0)
            split_out[str(horizon_key)] = {
                "future_return_mean": (float(total / count) if count > 0 else None),
                "future_return_count": int(count),
            }
        out[str(split)] = split_out
    stats["future_return_diagnostics"] = out
    label_out: dict[str, Any] = {}
    if isinstance(label_root, dict):
        for split, split_node in label_root.items():
            if not isinstance(split_node, dict):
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
            variance_group_count = int(split_node.get("variance_group_count") or 0)
            if variance_group_count > 0:
                pre_var_mean = float(float(split_node.get("pre_neutral_variance_sum") or 0.0) / float(variance_group_count))
                post_var_mean = float(float(split_node.get("post_neutral_variance_sum") or 0.0) / float(variance_group_count))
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
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return float("nan")
    return float(out) if math.isfinite(out) else float("nan")


def _build_feature_matrix_from_rows(group_rows: list[dict[str, Any]], feature_cols: tuple[str, ...] | list[str]) -> np.ndarray:
    cols = [str(col) for col in list(feature_cols or [])]
    if not cols:
        return np.empty((len(group_rows), 0), dtype=float)
    matrix = [
        [_coerce_feature_value_as_float((row if isinstance(row, dict) else {}).get(col)) for col in cols]
        for row in list(group_rows or [])
    ]
    return np.asarray(matrix, dtype=float)


def _add_build_profile_elapsed(profile: dict[str, dict[str, float]], phase: str, elapsed_seconds: float) -> None:
    if not phase:
        return
    node = profile.setdefault(str(phase), {"seconds": 0.0, "calls": 0.0})
    node["seconds"] = float(node.get("seconds") or 0.0) + float(max(0.0, elapsed_seconds))
    node["calls"] = float(node.get("calls") or 0.0) + 1.0


def _finalize_build_profile(profile: dict[str, dict[str, float]], *, total_seconds: float) -> dict[str, Any]:
    phase_rows: list[dict[str, Any]] = []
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
    phase_rows.sort(key=lambda item: float(item.get("seconds") or 0.0), reverse=True)
    return {
        "total_seconds": float(max(0.0, total_seconds)),
        "top_hotspots": phase_rows[:8],
        "phase_rows": phase_rows,
    }


def _frame_row_map_by_date(frame: pd.DataFrame) -> dict[str, dict[str, Any]]:
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return {}
    out: dict[str, dict[str, Any]] = {}
    try:
        normalized_index = pd.to_datetime(frame.index, errors="coerce").normalize()
        for idx_value, (_, row) in zip(normalized_index, frame.iterrows(), strict=False):
            if pd.isna(idx_value):
                continue
            out[pd.Timestamp(idx_value).strftime("%Y-%m-%d")] = dict(row.to_dict())
    except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        return {}
    return out


def build_ssot_ranker_datasets_shared_scan(
    *,
    requests: list[SharedTraderDatasetRequest],
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    progress_interval_days: int = 20,
    max_symbols_per_day: int | None = None,
    pandera_strictness: str = _PANDERA_WARNING_ONLY,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """单次扫描全历史，为多个 trader 同步构建 ranker 数据集。

    人话：共享一次最重的数据读取和滚动特征拼装，避免 4 个 trader 各自重扫整段历史。
    """
    reqs = [r for r in list(requests or []) if isinstance(r, SharedTraderDatasetRequest)]
    if not reqs:
        return {}, {}
    pandera_mode = _normalize_pandera_strictness(pandera_strictness)

    daily_dir = _resolve_stock_daily_daily_snapshot_dir()
    preflight_stats: dict[str, Any] = {}
    for req in reqs:
        preflight_error = _validate_label_family_preflight(cfg=req.cfg)
        if not preflight_error:
            continue
        stats = _init_ranker_dataset_stats(
            cfg=req.cfg,
            daily_dir=daily_dir,
            snapshot_days=0,
            lookahead=int(req.cfg.entry_delay_days) + int(req.cfg.horizon_days),
            purge_set_days=0,
            pandera_strictness=pandera_mode,
        )
        stats["success"] = False
        stats["error"] = str(preflight_error)
        preflight_stats[str(req.trader_type)] = stats
    if preflight_stats:
        return {}, preflight_stats

    first_cfg = reqs[0].cfg
    feature_cols_ref = tuple(first_cfg.feature_cols)
    feature_set_version_ref = str(first_cfg.feature_set_version)
    start_ref = str(first_cfg.start_yyyymmdd)
    end_ref = str(first_cfg.end_yyyymmdd)
    for req in reqs[1:]:
        cfg = req.cfg
        if tuple(cfg.feature_cols) != feature_cols_ref:
            raise ValueError("shared_scan_requires_same_feature_cols")
        if str(cfg.feature_set_version) != feature_set_version_ref:
            raise ValueError("shared_scan_requires_same_feature_set_version")
        if str(cfg.start_yyyymmdd) != start_ref or str(cfg.end_yyyymmdd) != end_ref:
            raise ValueError("shared_scan_requires_same_date_window")

    fundamental_dir = _resolve_fundamental_daily_snapshot_dir()
    margin_dir = _resolve_margin_daily_snapshot_dir()
    fund_flow_dir = _resolve_fund_flow_snapshot_dir()
    paths = _iter_stock_daily_snapshot_paths(
        daily_dir=daily_dir,
        start_yyyymmdd=start_ref,
        end_yyyymmdd=end_ref,
    )
    if not paths:
        out_stats: dict[str, Any] = {}
        for req in reqs:
            s = _init_ranker_dataset_stats(
                cfg=req.cfg,
                daily_dir=daily_dir,
                snapshot_days=0,
                lookahead=int(req.cfg.entry_delay_days) + int(req.cfg.horizon_days),
                purge_set_days=0,
            )
            s["success"] = False
            s["error"] = "no_stock_daily_daily_snapshots"
            out_stats[str(req.trader_type)] = s
        return {}, out_stats

    calendar_iso = [_yyyymmdd_to_iso(p.name[:8]) for p in paths]
    lookahead_by_trader = {
        str(req.trader_type): int(req.cfg.entry_delay_days) + int(req.cfg.horizon_days)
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
    stats_by_trader: dict[str, Any] = {}
    parts_by_trader: dict[str, Any] = {}
    for req in reqs:
        tt = str(req.trader_type)
        cfg = req.cfg
        purge1 = _build_purge_set(
            calendar_iso=calendar_iso,
            boundary_month=int(cfg.val_month_start),
            embargo_trading_days=int(cfg.embargo_trading_days),
        )
        purge2 = _build_purge_set(
            calendar_iso=calendar_iso,
            boundary_month=int(cfg.test_month_start),
            embargo_trading_days=int(cfg.embargo_trading_days),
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
        stats["industry_by_symbol"] = dict(industry_by_symbol)
        stats_by_trader[tt] = stats
        parts_by_trader[tt] = {
            "feature_cols": list(cfg.feature_cols),
            "parts_X": {"train": [], "val": [], "test": []},
            "parts_y": {"train": [], "val": [], "test": []},
            "group_symbols": {"train": [], "val": [], "test": []},
            "group_sizes": {"train": [], "val": [], "test": []},
            "group_as_of_dates": {"train": [], "val": [], "test": []},
            "future_return_parts": {
                "train": {f"{int(h)}d": [] for h in _R1_FUTURE_RETURN_HORIZONS},
                "val": {f"{int(h)}d": [] for h in _R1_FUTURE_RETURN_HORIZONS},
                "test": {f"{int(h)}d": [] for h in _R1_FUTURE_RETURN_HORIZONS},
            },
            "future_max_drawdown_parts": {
                "train": {f"{int(h)}d": [] for h in _R1_FUTURE_RETURN_HORIZONS},
                "val": {f"{int(h)}d": [] for h in _R1_FUTURE_RETURN_HORIZONS},
                "test": {f"{int(h)}d": [] for h in _R1_FUTURE_RETURN_HORIZONS},
            },
        }

    feat_ver = feature_set_version_ref
    want_v3 = feat_ver in {
        "stock_selection_features_v3",
        "stock_selection_features_v4",
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        _V7_SECTOR_RESONANCE_CANDIDATE,
        _V8_LARGE_ORDER_FLOW_CANDIDATE,
        _V9_STRUCTURE_INTENT_CANDIDATE,
        _V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        _V10_2A_MARKET_HEAT_CANDIDATE,
        _V10_2B_STRUCTURE_CANDIDATE,
        _V11_STRUCTURE_STABLE_HEAT,
        _V11_1_ENERGY_PROFILE_CANDIDATE,
        _V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    }
    want_v4 = feat_ver in {
        "stock_selection_features_v4",
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        _V7_SECTOR_RESONANCE_CANDIDATE,
        _V8_LARGE_ORDER_FLOW_CANDIDATE,
        _V9_STRUCTURE_INTENT_CANDIDATE,
        _V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        _V10_2A_MARKET_HEAT_CANDIDATE,
        _V10_2B_STRUCTURE_CANDIDATE,
        _V11_STRUCTURE_STABLE_HEAT,
        _V11_1_ENERGY_PROFILE_CANDIDATE,
        _V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    }
    want_v5 = feat_ver == "stock_selection_features_v5"
    want_v6 = feat_ver == "stock_selection_features_v6_sector_top3"
    want_v7 = feat_ver == _V7_SECTOR_RESONANCE_CANDIDATE
    want_v8 = feat_ver == _V8_LARGE_ORDER_FLOW_CANDIDATE
    want_v9 = feat_ver == _V9_STRUCTURE_INTENT_CANDIDATE
    want_v10_1 = feat_ver == _V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE
    want_v10_2a = feat_ver == _V10_2A_MARKET_HEAT_CANDIDATE
    want_v10_2b = feat_ver == _V10_2B_STRUCTURE_CANDIDATE
    want_v11 = feat_ver == _V11_STRUCTURE_STABLE_HEAT
    want_v11_1 = feat_ver in {_V11_1_ENERGY_PROFILE_CANDIDATE, _V11_1_ENERGY_PROFILE_TRADER_SPECIFIC}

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
            elapsed = max(0.0, float(time.time() - build_started_at))
            done = int(day_index + 1)
            phase_pct = float(done / max(1, total_snapshot_days) * 100.0)
            eta = float(elapsed / done * max(0, total_snapshot_days - done)) if done > 0 else None
            progress_callback(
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

    sector_provider = None
    stock_behavior_provider = None
    fina_provider = None
    market_env_frame = pd.DataFrame()
    market_env_row_by_date: dict[str, dict[str, Any]] = {}
    sector_summary_frame = pd.DataFrame()
    sector_summary_row_by_date: dict[str, dict[str, Any]] = {}
    structure_intent_by_date: dict[str, dict[str, dict[str, Any]]] = (
        _load_structure_intent_symbol_readout_by_date()
        if (want_v9 or want_v10_1 or want_v10_2b or want_v11 or want_v11_1)
        else {}
    )
    if want_v4:
        try:
            from share.utils.fina_indicator_pit import FinaIndicatorPitProvider

            fina_provider = FinaIndicatorPitProvider()
        except READONLY_DATASET_EXCEPTIONS:
            fina_provider = None
    if (
        want_v5
        or want_v6
        or want_v7
        or want_v8
        or want_v9
        or want_v10_1
        or want_v10_2a
        or want_v10_2b
        or want_v11
        or want_v11_1
    ):
        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
            from zservices.market_env.daily_facts_runtime import (
                load_market_env_daily_facts_frame,
                resolve_active_market_env_model_context,
            )
            from zservices.providers.stock_behavior_provider import StockBehaviorProvider
            from zservices.sector.sector_feature_provider import SectorFeatureProvider

            udm = get_local_unified_data_manager()
            sector_provider = SectorFeatureProvider(udm)
            try:
                sector_summary_frame = sector_provider.build_global_sector_summary_feature_frame(
                    start_date=start_ref,
                    end_date=end_ref,
                    member_date=end_ref,
                )
                sector_summary_row_by_date = _frame_row_map_by_date(sector_summary_frame)
            except READONLY_DATASET_EXCEPTIONS:
                sector_summary_frame = pd.DataFrame()
                sector_summary_row_by_date = {}

            market_ctx = resolve_active_market_env_model_context()
            if str(market_ctx.get("status") or "") == "ready":
                market_env_frame, _diag = load_market_env_daily_facts_frame(
                    index_symbol="000001.SH",
                    model_version_id=str(market_ctx.get("model_version_id") or ""),
                    lookback_days=120,
                    required_start_date=str(_yyyymmdd_to_iso(start_ref)),
                    required_end_date=str(_yyyymmdd_to_iso(end_ref)),
                )
                market_env_row_by_date = _frame_row_map_by_date(market_env_frame)
            stock_behavior_provider = StockBehaviorProvider()
        except READONLY_DATASET_EXCEPTIONS:
            sector_provider = None
            stock_behavior_provider = None
            market_env_frame = pd.DataFrame()
            market_env_row_by_date = {}
            sector_summary_frame = pd.DataFrame()
            sector_summary_row_by_date = {}

    for day_idx, p in enumerate(paths):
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

        fund_map: dict[str, dict[str, Any]] = {}
        if want_v3:
            stage_started_at = time.perf_counter()
            try:
                fp = fundamental_dir / f"{as_of_yyyymmdd}_fundamental.csv"
                if fp.exists():
                    df_f = pd.read_csv(
                        fp,
                        usecols=[
                            "ts_code",
                            "pe_ttm",
                            "pb",
                            "ps_ttm",
                            "dv_ttm",
                            "total_mv",
                            "circ_mv",
                            "turnover_rate_f",
                        ],
                    )
                    if df_f is not None and not df_f.empty:
                        df_f = df_f.copy()
                        df_f["ts_code"] = df_f["ts_code"].astype(str)
                        fund_map = df_f.set_index("ts_code", drop=True).to_dict(orient="index")
            except READONLY_DATASET_EXCEPTIONS:
                fund_map = {}
            _add_build_profile_elapsed(build_profile, "fundamental_snapshot_load", time.perf_counter() - stage_started_at)

        margin_map: dict[str, dict[str, Any]] = {}
        if want_v3:
            stage_started_at = time.perf_counter()
            try:
                mp = margin_dir / f"{as_of_yyyymmdd}_margin.csv"
                if mp.exists():
                    df_m = pd.read_csv(mp, usecols=["symbol", "margin_balance", "margin_buy"])
                    if df_m is not None and not df_m.empty:
                        df_m = df_m.copy()
                        df_m["symbol"] = df_m["symbol"].astype(str)
                        margin_map = df_m.set_index("symbol", drop=True).to_dict(orient="index")
            except READONLY_DATASET_EXCEPTIONS:
                margin_map = {}
            _add_build_profile_elapsed(build_profile, "margin_snapshot_load", time.perf_counter() - stage_started_at)

        fund_flow_map: dict[str, dict[str, Any]] = {}
        if want_v8:
            stage_started_at = time.perf_counter()
            try:
                ffp = fund_flow_dir / f"fund_flow_{as_of_yyyymmdd}.csv"
                if ffp.exists():
                    df_ff = pd.read_csv(ffp)
                    if df_ff is not None and not df_ff.empty and "ts_code" in df_ff.columns:
                        df_ff = df_ff.copy()
                        df_ff["ts_code"] = df_ff["ts_code"].astype(str)
                        fund_flow_map = df_ff.set_index("ts_code", drop=True).to_dict(orient="index")
            except READONLY_DATASET_EXCEPTIONS:
                fund_flow_map = {}
            _add_build_profile_elapsed(build_profile, "fund_flow_snapshot_load", time.perf_counter() - stage_started_at)

        fina_map: dict[str, dict[str, Any]] = {}
        if want_v4:
            stage_started_at = time.perf_counter()
            try:
                if fina_provider is not None:
                    pit_df = fina_provider.build_snapshot_frame(as_of_date=str(as_of_date))
                else:
                    from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot

                    pit_df = build_fina_indicator_pit_snapshot(as_of_date=str(as_of_date))
                if pit_df is not None and not pit_df.empty and "symbol" in pit_df.columns:
                    pit_df = pit_df.copy()
                    pit_df["symbol"] = pit_df["symbol"].astype(str)
                    fina_map = pit_df.set_index("symbol", drop=True).to_dict(orient="index")
            except READONLY_DATASET_EXCEPTIONS:
                fina_map = {}
            _add_build_profile_elapsed(build_profile, "fina_snapshot_load", time.perf_counter() - stage_started_at)

        stock_behavior_map: dict[str, dict[str, Any]] = {}
        sector_summary_row: dict[str, Any] | None = sector_summary_row_by_date.get(str(as_of_date))
        sector_feature_map: dict[str, Any] = {}
        if (
            want_v5
            or want_v6
            or want_v7
            or want_v8
            or want_v9
            or want_v10_1
            or want_v10_2a
            or want_v10_2b
            or want_v11
            or want_v11_1
        ):
            stage_started_at = time.perf_counter()
            try:
                if sector_provider is not None:
                    sector_provider.warmup_day(as_of_yyyymmdd)
                if stock_behavior_provider is not None:
                    stock_behavior_frame = stock_behavior_provider._load_day(as_of_yyyymmdd)  # noqa: SLF001
                else:
                    stock_behavior_frame = pd.DataFrame()
                if isinstance(stock_behavior_frame, pd.DataFrame) and not stock_behavior_frame.empty and "symbol" in stock_behavior_frame.columns:
                    stock_behavior_map = stock_behavior_frame.set_index("symbol", drop=True).to_dict(orient="index")
            except READONLY_DATASET_EXCEPTIONS:
                stock_behavior_map = {}
                sector_summary_row = None
            _add_build_profile_elapsed(build_profile, "stock_behavior_and_sector_warmup", time.perf_counter() - stage_started_at)

        snap = df_day.copy()
        snap["symbol"] = snap["symbol"].astype(str)
        snap["bar_date"] = str(as_of_date)
        market_snapshot = snap.set_index("symbol", drop=True)
        universe = [str(s) for s in market_snapshot.index.tolist() if str(s).strip()]
        if max_symbols_per_day is not None and int(max_symbols_per_day) > 0:
            universe = universe[: int(max_symbols_per_day)]
            market_snapshot = market_snapshot.loc[universe]

        if (
            want_v5
            or want_v6
            or want_v7
            or want_v8
            or want_v9
            or want_v10_1
            or want_v10_2a
            or want_v10_2b
            or want_v11
            or want_v11_1
        ) and sector_provider is not None and universe:
            stage_started_at = time.perf_counter()
            try:
                batch_getter = getattr(sector_provider, "get_stock_sector_features_map", None)
                if callable(batch_getter):
                    sector_feature_map = batch_getter(con_codes=list(universe), trade_date=as_of_yyyymmdd) or {}
            except READONLY_DATASET_EXCEPTIONS:
                sector_feature_map = {}
            _add_build_profile_elapsed(build_profile, "sector_feature_batch_lookup", time.perf_counter() - stage_started_at)

        suspended = load_suspend_snapshot(as_of_yyyymmdd)
        stk_limit = load_stk_limit_snapshot(as_of_yyyymmdd)
        stage_started_at = time.perf_counter()
        kept, _diag = filter_universe_tradable_as_of_snapshot(
            as_of_date=str(as_of_date),
            universe=list(universe),
            market_snapshot=market_snapshot,
            suspended=suspended,
            stk_limit=stk_limit,
            side="buy",
            price_field="open",
        )
        _add_build_profile_elapsed(build_profile, "tradability_filter", time.perf_counter() - stage_started_at)
        kept_set = set(str(x) for x in kept if str(x).strip())
        market_env_row: dict[str, Any] | None = market_env_row_by_date.get(str(as_of_date))
        structure_intent_map_for_date = structure_intent_by_date.get(str(as_of_date)) or {}
        fund_map_get = fund_map.get
        margin_map_get = margin_map.get
        fina_map_get = fina_map.get
        fund_flow_map_get = fund_flow_map.get
        stock_behavior_map_get = stock_behavior_map.get
        industry_by_symbol_get = industry_by_symbol.get
        industry_code_map_get = industry_code_map.get
        sector_feature_map_get = sector_feature_map.get if isinstance(sector_feature_map, dict) else (lambda _sym: None)

        group_rows_by_trader = {tt: [] for tt in req_by_trader}
        group_y_float_by_trader = {tt: [] for tt in req_by_trader}
        group_symbols_by_trader = {tt: [] for tt in req_by_trader}
        group_future_returns_by_trader = {
            tt: {int(h): [] for h in _R1_FUTURE_RETURN_HORIZONS}
            for tt in req_by_trader
        }
        group_future_max_drawdowns_by_trader = {
            tt: {int(h): [] for h in _R1_FUTURE_RETURN_HORIZONS}
            for tt in req_by_trader
        }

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

            try:
                o = float(row.open)
                h = float(row.high)
                lo = float(row.low)
                c = float(row.close)
                v = float(row.volume)
            except (AttributeError, TypeError, ValueError, OverflowError):
                o = float("nan")
                h = float("nan")
                lo = float("nan")
                c = float("nan")
                v = float("nan")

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
                    commission=float(cfg.commission),
                    slippage=float(cfg.slippage),
                )
                future_max_drawdowns = _calc_r1_future_max_drawdowns_from_window(
                    high_hist=st.high_hist,
                    low_hist=st.low_hist,
                    entry_delay_days=int(cfg.entry_delay_days),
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
                    y = build_ranker_label_from_multi_horizon_outcomes(
                        label_family=label_family,
                        future_returns_by_horizon=future_returns,
                        future_max_drawdowns_by_horizon=future_max_drawdowns,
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
                if y is None:
                    stats["dropped_rows"]["missing_label"] = int(stats["dropped_rows"]["missing_label"]) + 1
                elif not bool(pending.is_tradable):
                    stats["dropped_rows"]["not_tradable"] = int(stats["dropped_rows"]["not_tradable"]) + 1
                elif pending.feats is None:
                    stats["dropped_rows"]["missing_features"] = int(stats["dropped_rows"]["missing_features"]) + 1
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

            if math.isfinite(c) and c > 0.0:
                if st.prev_close is not None and float(st.prev_close) > 0.0:
                    r1 = float(c / float(st.prev_close) - 1.0)
                    st.ret_sum_20, st.ret_sq_sum_20 = _append_roll_sum_sq(
                        st.ret1_hist,
                        x=r1,
                        current_sum=st.ret_sum_20,
                        current_sq_sum=st.ret_sq_sum_20,
                    )
                    if math.isfinite(h) and math.isfinite(lo):
                        prev = float(st.prev_close)
                        tr = max(abs(float(h - lo)), abs(float(h - prev)), abs(float(lo - prev)))
                        if math.isfinite(tr):
                            st.tr_sum_20 = _append_roll_sum(st.tr_hist, x=float(tr), current_sum=st.tr_sum_20)
                st.prev_close = float(c)
                st.close_hist.append(float(c))
                if math.isfinite(o):
                    st.open_feature_hist.append(float(o))
                if math.isfinite(h):
                    st.high_feature_hist.append(float(h))
                if math.isfinite(lo):
                    st.low_feature_hist.append(float(lo))
            if math.isfinite(v):
                st.vol_sum_60 = _append_roll_sum(st.vol_hist, x=float(v), current_sum=st.vol_sum_60)
                if math.isfinite(c) and c > 0.0:
                    st.amt_sum_60 = _append_roll_sum(st.amt_hist, x=float(c * v), current_sum=st.amt_sum_60)

            if want_v9 or want_v10_1 or want_v10_2a or want_v10_2b or want_v11 or want_v11_1:
                fund_row = fund_map_get(sym)
                industry = normalize_industry_name(industry_by_symbol_get(sym))
                ind_code = float(industry_code_map_get(str(industry), industry_code_map_get("unknown", 0)))
                margin_row = margin_map_get(sym)
                fina_row = fina_map_get(sym)
                sf = sector_feature_map_get(sym)
                sector_row: dict[str, Any] | None = None
                if sf is not None:
                    sector_row = _sector_feature_to_ranker_row(sf)
                sector_row = _merge_sector_summary_row(sector_row, sector_summary_row)
                structure_intent_row = structure_intent_map_for_date.get(sym)
                if want_v11_1:
                    feats_today = _calc_features_from_state_v11_1_energy_profile_candidate(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=sector_row,
                        market_env_row=market_env_row,
                        stock_behavior_row=stock_behavior_map_get(sym),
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
                        stock_behavior_row=stock_behavior_map_get(sym),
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
                        stock_behavior_row=stock_behavior_map_get(sym),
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
                        stock_behavior_row=stock_behavior_map_get(sym),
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
                        stock_behavior_row=stock_behavior_map_get(sym),
                        structure_intent_row=structure_intent_row if isinstance(structure_intent_row, dict) else None,
                    )
            elif want_v8:
                fund_row = fund_map_get(sym)
                industry = normalize_industry_name(industry_by_symbol_get(sym))
                ind_code = float(industry_code_map_get(str(industry), industry_code_map_get("unknown", 0)))
                margin_row = margin_map_get(sym)
                fina_row = fina_map_get(sym)
                sector_row: dict[str, Any] | None = None
                sector_feature = sector_feature_map_get(sym)
                if sector_feature is not None:
                    sector_row = _sector_feature_to_ranker_row(sector_feature)
                    sector_row = _merge_sector_summary_row(sector_row, sector_summary_row)
                elif sector_provider is not None:
                    try:
                        sector_feature = sector_provider.get_stock_sector_features(con_code=str(sym), trade_date=as_of_yyyymmdd)
                        sector_row = _sector_feature_to_ranker_row(sector_feature)
                        sector_row = _merge_sector_summary_row(sector_row, sector_summary_row)
                    except READONLY_DATASET_EXCEPTIONS:
                        sector_row = None
                feats_today = _calc_features_from_state_v8_large_order_flow_candidate(
                    st=st,
                    fund_row=fund_row,
                    industry_code=ind_code,
                    margin_row=margin_row,
                    fina_row=fina_row,
                    sector_row=sector_row,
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
                sector_row: dict[str, Any] | None = None
                if sf is not None:
                    sector_row = _sector_feature_to_ranker_row(sf)
                sector_row = _merge_sector_summary_row(sector_row, sector_summary_row)
                feats_today = _calc_features_from_state_v7_sector_resonance_candidate(
                    st=st,
                    fund_row=fund_row,
                    industry_code=ind_code,
                    margin_row=margin_row,
                    fina_row=fina_row,
                    sector_row=sector_row,
                    market_env_row=market_env_row,
                    stock_behavior_row=stock_behavior_map_get(sym),
                )
            elif want_v6:
                fund_row = fund_map_get(sym)
                industry = normalize_industry_name(industry_by_symbol_get(sym))
                ind_code = float(industry_code_map_get(str(industry), industry_code_map_get("unknown", 0)))
                margin_row = margin_map_get(sym)
                fina_row = fina_map_get(sym)
                sector_row: dict[str, Any] | None = None
                sector_feature = sector_feature_map_get(sym)
                if sector_feature is None and sector_provider is not None:
                    try:
                        sector_feature = sector_provider.get_stock_sector_features(con_code=str(sym), trade_date=as_of_yyyymmdd)
                        sector_row = _sector_feature_to_ranker_row(sector_feature)
                        sector_row = _merge_sector_summary_row(sector_row, sector_summary_row)
                    except READONLY_DATASET_EXCEPTIONS:
                        sector_row = None
                elif sector_feature is not None:
                    sector_row = _sector_feature_to_ranker_row(sector_feature)
                    sector_row = _merge_sector_summary_row(sector_row, sector_summary_row)
                feats_today = _calc_features_from_state_v6(
                    st=st,
                    fund_row=fund_row,
                    industry_code=ind_code,
                    margin_row=margin_row,
                    fina_row=fina_row,
                    sector_row=sector_row,
                    market_env_row=market_env_row,
                    stock_behavior_row=stock_behavior_map_get(str(sym)),
                )
            elif want_v5:
                fund_row = fund_map_get(sym)
                industry = normalize_industry_name(industry_by_symbol_get(sym))
                ind_code = float(industry_code_map_get(str(industry), industry_code_map_get("unknown", 0)))
                margin_row = margin_map_get(sym)
                fina_row = fina_map_get(sym)
                sector_row: dict[str, Any] | None = None
                sector_feature = sector_feature_map_get(sym)
                if sector_feature is None and sector_provider is not None:
                    try:
                        sector_feature = sector_provider.get_stock_sector_features(con_code=str(sym), trade_date=as_of_yyyymmdd)
                        sector_row = _sector_feature_to_ranker_row(sector_feature, include_rates=True)
                        sector_row = _merge_sector_summary_row(sector_row, sector_summary_row)
                    except READONLY_DATASET_EXCEPTIONS:
                        sector_row = None
                elif sector_feature is not None:
                    sector_row = _sector_feature_to_ranker_row(sector_feature, include_rates=True)
                    sector_row = _merge_sector_summary_row(sector_row, sector_summary_row)
                feats_today = _calc_features_from_state_v5(
                    st=st,
                    fund_row=fund_row,
                    industry_code=ind_code,
                    margin_row=margin_row,
                    fina_row=fina_row,
                    sector_row=sector_row,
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
                stats["dropped_groups"]["purged"] = int(stats["dropped_groups"]["purged"]) + 1
                continue
            split = _split_of_as_of_date(req.cfg, emit_date)
            if split is None:
                stats["dropped_groups"]["unknown_split"] = int(stats["dropped_groups"]["unknown_split"]) + 1
                continue
            if split not in set(req.include_splits):
                continue
            group_rows = group_rows_by_trader[tt]
            group_y_float = group_y_float_by_trader[tt]
            group_symbols = group_symbols_by_trader[tt]
            group_future_returns = group_future_returns_by_trader[tt]
            group_future_max_drawdowns = group_future_max_drawdowns_by_trader[tt]
            if len(group_rows) < 2:
                stats["dropped_groups"]["too_small"] = int(stats["dropped_groups"]["too_small"]) + 1
                continue
            pre_neutral_group_y_float = [float(v) for v in list(group_y_float or []) if math.isfinite(float(v))]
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
                stats["dropped_groups"]["too_small"] = int(stats["dropped_groups"]["too_small"]) + 1
                continue
            X2 = _build_feature_matrix_from_rows(group_rows, req.cfg.feature_cols)
            y2 = np.asarray([int(x) for x in y_int], dtype=int)
            parts_by_trader[tt]["parts_X"][split].append(X2)
            parts_by_trader[tt]["parts_y"][split].append(y2)
            parts_by_trader[tt]["group_symbols"][split].append([str(item) for item in list(group_symbols)])
            parts_by_trader[tt]["group_sizes"][split].append(int(X2.shape[0]))
            parts_by_trader[tt]["group_as_of_dates"][split].append(str(emit_date))
            for horizon in _R1_FUTURE_RETURN_HORIZONS:
                vals = group_future_returns.get(int(horizon)) or []
                parts_by_trader[tt]["future_return_parts"][split][f"{int(horizon)}d"].append(
                    np.asarray([float(v) for v in vals], dtype=float)
                )
                dd_vals = group_future_max_drawdowns.get(int(horizon)) or []
                parts_by_trader[tt]["future_max_drawdown_parts"][split][f"{int(horizon)}d"].append(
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
            stats["splits"][split] = int(stats["splits"][split]) + 1
            groups_emitted_total += 1
        _add_build_profile_elapsed(build_profile, "group_finalize_numpy", time.perf_counter() - stage_started_at)

    shared_build_profile = _finalize_build_profile(build_profile, total_seconds=float(time.time() - build_started_at))
    for tt, stats in list(stats_by_trader.items()):
        if isinstance(stats, dict):
            stats["shared_dataset_build_profile"] = {
                "total_seconds": float(shared_build_profile.get("total_seconds") or 0.0),
                "top_hotspots": [dict(item) for item in list(shared_build_profile.get("top_hotspots") or [])],
                "phase_rows": [dict(item) for item in list(shared_build_profile.get("phase_rows") or [])],
            }
            stats_by_trader[tt] = _finalize_future_return_diag_stats(stats)
    return parts_by_trader, stats_by_trader


def iter_ssot_cross_section_ranker_groups(
    *,
    cfg: SSOTRankerDatasetConfig,
    encode_relevance: Callable[[list[float]], list[int]],
    include_splits: tuple[str, ...] = ("train", "val", "test"),
    max_groups: int | None = None,
    max_symbols_per_day: int | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    progress_interval_days: int = 20,
    pandera_strictness: str = _PANDERA_WARNING_ONLY,
) -> tuple[Iterator[dict[str, Any]], dict[str, Any]]:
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
    lookahead = int(cfg.entry_delay_days) + int(cfg.horizon_days)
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

    calendar_iso = [_yyyymmdd_to_iso(p.name[:8]) for p in paths]
    purge1 = _build_purge_set(calendar_iso=calendar_iso, boundary_month=int(cfg.val_month_start), embargo_trading_days=int(cfg.embargo_trading_days))
    purge2 = _build_purge_set(calendar_iso=calendar_iso, boundary_month=int(cfg.test_month_start), embargo_trading_days=int(cfg.embargo_trading_days))
    purge_set = set(purge1) | set(purge2)

    stats: dict[str, Any] = _init_ranker_dataset_stats(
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
    want_v3 = feat_ver in {
        "stock_selection_features_v3",
        "stock_selection_features_v4",
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        _V7_SECTOR_RESONANCE_CANDIDATE,
        _V8_LARGE_ORDER_FLOW_CANDIDATE,
        _V9_STRUCTURE_INTENT_CANDIDATE,
        _V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        _V10_2A_MARKET_HEAT_CANDIDATE,
        _V10_2B_STRUCTURE_CANDIDATE,
        _V11_STRUCTURE_STABLE_HEAT,
        _V11_1_ENERGY_PROFILE_CANDIDATE,
        _V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    }
    want_v4 = feat_ver in {
        "stock_selection_features_v4",
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        _V7_SECTOR_RESONANCE_CANDIDATE,
        _V8_LARGE_ORDER_FLOW_CANDIDATE,
        _V9_STRUCTURE_INTENT_CANDIDATE,
        _V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
        _V10_2A_MARKET_HEAT_CANDIDATE,
        _V10_2B_STRUCTURE_CANDIDATE,
        _V11_STRUCTURE_STABLE_HEAT,
        _V11_1_ENERGY_PROFILE_CANDIDATE,
        _V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    }
    want_v5 = feat_ver == "stock_selection_features_v5"
    want_v6 = feat_ver == "stock_selection_features_v6_sector_top3"
    want_v7 = feat_ver == _V7_SECTOR_RESONANCE_CANDIDATE
    want_v8 = feat_ver == _V8_LARGE_ORDER_FLOW_CANDIDATE
    want_v9 = feat_ver == _V9_STRUCTURE_INTENT_CANDIDATE
    want_v10_1 = feat_ver == _V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE
    want_v10_2a = feat_ver == _V10_2A_MARKET_HEAT_CANDIDATE
    want_v10_2b = feat_ver == _V10_2B_STRUCTURE_CANDIDATE
    want_v11 = feat_ver == _V11_STRUCTURE_STABLE_HEAT
    want_v11_1 = feat_ver in {_V11_1_ENERGY_PROFILE_CANDIDATE, _V11_1_ENERGY_PROFILE_TRADER_SPECIFIC}

    def _iter() -> Iterator[dict[str, Any]]:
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
                elapsed = max(0.0, float(time.time() - build_started_at))
                done = int(day_index + 1)
                phase_pct = float(done / max(1, total_snapshot_days) * 100.0)
                eta = float(elapsed / done * max(0, total_snapshot_days - done)) if done > 0 else None
                progress_callback(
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

        sector_provider = None
        stock_behavior_provider = None
        fina_provider = None
        market_env_frame = pd.DataFrame()
        sector_summary_frame = pd.DataFrame()
        structure_intent_by_date: dict[str, dict[str, dict[str, Any]]] = (
            _load_structure_intent_symbol_readout_by_date()
            if (want_v9 or want_v10_1 or want_v10_2b or want_v11 or want_v11_1)
            else {}
        )
        if want_v4:
            try:
                from share.utils.fina_indicator_pit import FinaIndicatorPitProvider

                fina_provider = FinaIndicatorPitProvider()
            except READONLY_DATASET_EXCEPTIONS:
                fina_provider = None
        if (
            want_v5
            or want_v6
            or want_v7
            or want_v8
            or want_v9
            or want_v10_1
            or want_v10_2a
            or want_v10_2b
            or want_v11
            or want_v11_1
        ):
            try:
                from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
                from zservices.market_env.daily_facts_runtime import (
                    load_market_env_daily_facts_frame,
                    resolve_active_market_env_model_context,
                )
                from zservices.providers.stock_behavior_provider import StockBehaviorProvider
                from zservices.sector.sector_feature_provider import SectorFeatureProvider

                udm = get_local_unified_data_manager()
                sector_provider = SectorFeatureProvider(udm)
                try:
                    sector_summary_frame = sector_provider.build_global_sector_summary_feature_frame(
                        start_date=str(cfg.start_yyyymmdd),
                        end_date=str(cfg.end_yyyymmdd),
                        member_date=str(cfg.end_yyyymmdd),
                    )
                except READONLY_DATASET_EXCEPTIONS:
                    sector_summary_frame = pd.DataFrame()

                market_ctx = resolve_active_market_env_model_context()
                if str(market_ctx.get("status") or "") == "ready":
                    market_env_frame, _market_diag = load_market_env_daily_facts_frame(
                        index_symbol="000001.SH",
                        model_version_id=str(market_ctx.get("model_version_id") or ""),
                        lookback_days=120,
                        required_start_date=str(_yyyymmdd_to_iso(str(cfg.start_yyyymmdd))),
                        required_end_date=str(_yyyymmdd_to_iso(str(cfg.end_yyyymmdd))),
                    )
                stock_behavior_provider = StockBehaviorProvider()
            except READONLY_DATASET_EXCEPTIONS:
                sector_provider = None
                stock_behavior_provider = None
                market_env_frame = pd.DataFrame()
                sector_summary_frame = pd.DataFrame()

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

            # Optional: load same-day fundamental/margin snapshots (facts-only; missing => empty).
            fund_map: dict[str, dict[str, Any]] = {}
            if want_v3:
                try:
                    fp = fundamental_dir / f"{as_of_yyyymmdd}_fundamental.csv"
                    if fp.exists():
                        df_f = pd.read_csv(
                            fp,
                            usecols=[
                                "ts_code",
                                "pe_ttm",
                                "pb",
                                "ps_ttm",
                                "dv_ttm",
                                "total_mv",
                                "circ_mv",
                                "turnover_rate_f",
                            ],
                        )
                        if df_f is not None and not df_f.empty:
                            df_f = df_f.copy()
                            df_f["ts_code"] = df_f["ts_code"].astype(str)
                            fund_map = df_f.set_index("ts_code", drop=True).to_dict(orient="index")
                except READONLY_DATASET_EXCEPTIONS:
                    fund_map = {}

            margin_map: dict[str, dict[str, Any]] = {}
            if want_v3:
                try:
                    mp = margin_dir / f"{as_of_yyyymmdd}_margin.csv"
                    if mp.exists():
                        df_m = pd.read_csv(mp, usecols=["symbol", "margin_balance", "margin_buy"])
                        if df_m is not None and not df_m.empty:
                            df_m = df_m.copy()
                            df_m["symbol"] = df_m["symbol"].astype(str)
                            margin_map = df_m.set_index("symbol", drop=True).to_dict(orient="index")
                except READONLY_DATASET_EXCEPTIONS:
                    margin_map = {}

            fund_flow_map: dict[str, dict[str, Any]] = {}
            if want_v8:
                try:
                    ffp = fund_flow_dir / f"fund_flow_{as_of_yyyymmdd}.csv"
                    if ffp.exists():
                        df_ff = pd.read_csv(ffp)
                        if df_ff is not None and not df_ff.empty and "ts_code" in df_ff.columns:
                            df_ff = df_ff.copy()
                            df_ff["ts_code"] = df_ff["ts_code"].astype(str)
                            fund_flow_map = df_ff.set_index("ts_code", drop=True).to_dict(orient="index")
                except READONLY_DATASET_EXCEPTIONS:
                    fund_flow_map = {}

            fina_map: dict[str, dict[str, Any]] = {}
            if want_v4:
                try:
                    if fina_provider is not None:
                        pit_df = fina_provider.build_snapshot_frame(as_of_date=str(as_of_date))
                    else:
                        from share.utils.fina_indicator_pit import build_fina_indicator_pit_snapshot

                        pit_df = build_fina_indicator_pit_snapshot(as_of_date=str(as_of_date))
                    if pit_df is not None and not pit_df.empty and "symbol" in pit_df.columns:
                        pit_df = pit_df.copy()
                        pit_df["symbol"] = pit_df["symbol"].astype(str)
                        fina_map = pit_df.set_index("symbol", drop=True).to_dict(orient="index")
                except READONLY_DATASET_EXCEPTIONS:
                    fina_map = {}

            stock_behavior_map: dict[str, dict[str, Any]] = {}
            sector_summary_row: dict[str, Any] | None = None
            if (
                want_v5
                or want_v6
                or want_v7
                or want_v8
                or want_v9
                or want_v10_1
                or want_v10_2a
                or want_v10_2b
                or want_v11
                or want_v11_1
            ):
                try:
                    if sector_provider is not None:
                        sector_provider.warmup_day(as_of_yyyymmdd)
                    if stock_behavior_provider is not None:
                        stock_behavior_frame = stock_behavior_provider._load_day(as_of_yyyymmdd)  # noqa: SLF001
                    else:
                        stock_behavior_frame = pd.DataFrame()
                    if isinstance(stock_behavior_frame, pd.DataFrame) and not stock_behavior_frame.empty and "symbol" in stock_behavior_frame.columns:
                        stock_behavior_map = stock_behavior_frame.set_index("symbol", drop=True).to_dict(orient="index")
                    if isinstance(sector_summary_frame, pd.DataFrame) and not sector_summary_frame.empty:
                        exact_summary = sector_summary_frame.loc[sector_summary_frame.index == pd.Timestamp(as_of_date).normalize()]
                        if not exact_summary.empty:
                            sector_summary_row = exact_summary.tail(1).iloc[0].to_dict()
                except READONLY_DATASET_EXCEPTIONS:
                    stock_behavior_map = {}
                    sector_summary_row = None

            # Market snapshot for tradability filtering (index=symbol, bar_date=as_of_date).
            snap = df_day.copy()
            snap["symbol"] = snap["symbol"].astype(str)
            snap["bar_date"] = str(as_of_date)
            market_snapshot = snap.set_index("symbol", drop=True)

            universe = [str(s) for s in market_snapshot.index.tolist() if str(s).strip()]
            if max_symbols_per_day is not None and int(max_symbols_per_day) > 0:
                universe = universe[: int(max_symbols_per_day)]
                market_snapshot = market_snapshot.loc[universe]

            sector_feature_map: dict[str, Any] = {}
            if (
                want_v5
                or want_v6
                or want_v7
                or want_v8
                or want_v9
                or want_v10_1
                or want_v10_2a
                or want_v10_2b
                or want_v11
                or want_v11_1
            ) and sector_provider is not None and universe:
                try:
                    batch_getter = getattr(sector_provider, "get_stock_sector_features_map", None)
                    if callable(batch_getter):
                        sector_feature_map = batch_getter(con_codes=list(universe), trade_date=as_of_yyyymmdd) or {}
                except READONLY_DATASET_EXCEPTIONS:
                    sector_feature_map = {}

            suspended = load_suspend_snapshot(as_of_yyyymmdd)
            stk_limit = load_stk_limit_snapshot(as_of_yyyymmdd)
            kept, _diag = filter_universe_tradable_as_of_snapshot(
                as_of_date=str(as_of_date),
                universe=list(universe),
                market_snapshot=market_snapshot,
                suspended=suspended,
                stk_limit=stk_limit,
                side="buy",
                price_field="open",
            )
            kept_set = set(str(x) for x in kept if str(x).strip())

            # Emit group for day_idx - lookahead (label becomes available today).
            emit_date = calendar_iso[day_idx - lookahead] if day_idx >= lookahead else None
            group_rows: list[dict[str, Any]] = []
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
                try:
                    o = float(row.open)
                    h = float(row.high)
                    lo = float(row.low)
                    c = float(row.close)
                    v = float(row.volume)
                except (AttributeError, TypeError, ValueError, OverflowError):
                    o = float("nan")
                    h = float("nan")
                    lo = float("nan")
                    c = float("nan")
                    v = float("nan")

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
                    pending = st.pending.popleft()
                    # entry open is the oldest open in the last `lookahead` days (t+1 for the emitted as_of day).
                    try:
                        open_entry = float(st.open_hist[0])
                        open_exit = float(st.open_hist[-1])
                    except (TypeError, ValueError, OverflowError, IndexError):
                        open_entry = 0.0
                        open_exit = 0.0
                    label_family = str(getattr(cfg, "label_family", "raw_return_v1") or "raw_return_v1")
                    highs = [float(x) for x in list(st.high_hist)]
                    lows = [float(x) for x in list(st.low_hist)]
                    future_returns = _calc_r1_future_returns_from_open_hist(
                        open_hist=st.open_hist,
                        entry_delay_days=int(cfg.entry_delay_days),
                        commission=float(cfg.commission),
                        slippage=float(cfg.slippage),
                    )
                    future_max_drawdowns = _calc_r1_future_max_drawdowns_from_window(
                        high_hist=st.high_hist,
                        low_hist=st.low_hist,
                        entry_delay_days=int(cfg.entry_delay_days),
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
                        y = build_ranker_label_from_multi_horizon_outcomes(
                            label_family=label_family,
                            future_returns_by_horizon=future_returns,
                            future_max_drawdowns_by_horizon=future_max_drawdowns,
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
                    if y is None:
                        stats["dropped_rows"]["missing_label"] = int(stats["dropped_rows"]["missing_label"]) + 1
                    elif not bool(pending.is_tradable):
                        stats["dropped_rows"]["not_tradable"] = int(stats["dropped_rows"]["not_tradable"]) + 1
                    elif pending.feats is None:
                        stats["dropped_rows"]["missing_features"] = int(stats["dropped_rows"]["missing_features"]) + 1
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

                # --- update rolling state for features (uses info up to today) ---
                if math.isfinite(c) and c > 0.0:
                    if st.prev_close is not None and float(st.prev_close) > 0.0:
                        r1 = float(c / float(st.prev_close) - 1.0)
                        st.ret_sum_20, st.ret_sq_sum_20 = _append_roll_sum_sq(
                            st.ret1_hist,
                            x=r1,
                            current_sum=st.ret_sum_20,
                            current_sq_sum=st.ret_sq_sum_20,
                        )
                        if math.isfinite(h) and math.isfinite(lo):
                            prev = float(st.prev_close)
                            tr = max(abs(float(h - lo)), abs(float(h - prev)), abs(float(lo - prev)))
                            if math.isfinite(tr):
                                st.tr_sum_20 = _append_roll_sum(st.tr_hist, x=float(tr), current_sum=st.tr_sum_20)
                    st.prev_close = float(c)
                    st.close_hist.append(float(c))
                    if math.isfinite(o):
                        st.open_feature_hist.append(float(o))
                    if math.isfinite(h):
                        st.high_feature_hist.append(float(h))
                    if math.isfinite(lo):
                        st.low_feature_hist.append(float(lo))
                # volume can be 0 for suspended; keep it (features require 60d average, and we prefer facts-only).
                if math.isfinite(v):
                    st.vol_sum_60 = _append_roll_sum(st.vol_hist, x=float(v), current_sum=st.vol_sum_60)
                    if math.isfinite(c) and c > 0.0:
                        st.amt_sum_60 = _append_roll_sum(st.amt_hist, x=float(c * v), current_sum=st.amt_sum_60)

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
                    market_env_row: dict[str, Any] | None = None
                    if isinstance(market_env_frame, pd.DataFrame) and not market_env_frame.empty:
                        try:
                            exact = market_env_frame.loc[market_env_frame.index == pd.Timestamp(as_of_date).normalize()]
                            if not exact.empty:
                                market_env_row = exact.tail(1).iloc[0].to_dict()
                        except READONLY_DATASET_EXCEPTIONS:
                            market_env_row = None
                    structure_intent_row = dict(structure_intent_by_date.get(str(as_of_date)) or {}).get(sym)
                    if want_v11_1:
                        feats_today = _calc_features_from_state_v11_1_energy_profile_candidate(
                            st=st,
                            fund_row=fund_row,
                            industry_code=ind_code,
                            margin_row=margin_row,
                            fina_row=fina_row,
                            sector_row=sector_row,
                            market_env_row=market_env_row,
                            stock_behavior_row=stock_behavior_map.get(sym),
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
                            stock_behavior_row=stock_behavior_map.get(sym),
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
                            stock_behavior_row=stock_behavior_map.get(sym),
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
                            stock_behavior_row=stock_behavior_map.get(sym),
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
                        market_env_row=market_env_row,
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
                        market_env_row=market_env_row,
                        stock_behavior_row=stock_behavior_map.get(sym),
                    )
                elif want_v6:
                    fund_row = fund_map.get(sym)
                    industry = normalize_industry_name(industry_by_symbol.get(sym))
                    ind_code = float(industry_code_map.get(str(industry), industry_code_map.get("unknown", 0)))
                    margin_row = margin_map.get(sym)
                    fina_row = fina_map.get(sym)
                    sector_row: dict[str, Any] | None = None
                    if sector_provider is not None:
                        try:
                            sector_feature = sector_provider.get_stock_sector_features(con_code=str(sym), trade_date=as_of_yyyymmdd)
                            sector_row = {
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
                                sector_row.update(sector_summary_row)
                        except READONLY_DATASET_EXCEPTIONS:
                            sector_row = None
                    market_env_row: dict[str, Any] | None = None
                    if isinstance(market_env_frame, pd.DataFrame) and not market_env_frame.empty:
                        try:
                            exact = market_env_frame.loc[market_env_frame.index == pd.Timestamp(as_of_date).normalize()]
                            if not exact.empty:
                                market_env_row = exact.tail(1).iloc[0].to_dict()
                        except READONLY_DATASET_EXCEPTIONS:
                            market_env_row = None
                    feats_today = _calc_features_from_state_v6(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=sector_row,
                        market_env_row=market_env_row,
                        stock_behavior_row=stock_behavior_map.get(str(sym)),
                    )
                elif want_v5:
                    fund_row = fund_map.get(sym)
                    industry = normalize_industry_name(industry_by_symbol.get(sym))
                    ind_code = float(industry_code_map.get(str(industry), industry_code_map.get("unknown", 0)))
                    margin_row = margin_map.get(sym)
                    fina_row = fina_map.get(sym)
                    sector_row: dict[str, Any] | None = None
                    if sector_provider is not None:
                        try:
                            sector_feature = sector_provider.get_stock_sector_features(con_code=str(sym), trade_date=as_of_yyyymmdd)
                            sector_row = {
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
                                sector_row.update(sector_summary_row)
                        except READONLY_DATASET_EXCEPTIONS:
                            sector_row = None
                    market_env_row: dict[str, Any] | None = None
                    if isinstance(market_env_frame, pd.DataFrame) and not market_env_frame.empty:
                        try:
                            exact = market_env_frame.loc[market_env_frame.index == pd.Timestamp(as_of_date).normalize()]
                            if not exact.empty:
                                market_env_row = exact.tail(1).iloc[0].to_dict()
                        except READONLY_DATASET_EXCEPTIONS:
                            market_env_row = None
                    feats_today = _calc_features_from_state_v5(
                        st=st,
                        fund_row=fund_row,
                        industry_code=ind_code,
                        margin_row=margin_row,
                        fina_row=fina_row,
                        sector_row=sector_row,
                        market_env_row=market_env_row,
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
                stats["dropped_groups"]["purged"] = int(stats["dropped_groups"]["purged"]) + 1
                continue

            split = _split_of_as_of_date(cfg, emit_date)
            if split is None:
                stats["dropped_groups"]["unknown_split"] = int(stats["dropped_groups"]["unknown_split"]) + 1
                continue
            if split not in set(include_splits):
                continue

            if len(group_rows) < 2:
                stats["dropped_groups"]["too_small"] = int(stats["dropped_groups"]["too_small"]) + 1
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
                stats["dropped_groups"]["too_small"] = int(stats["dropped_groups"]["too_small"]) + 1
                continue

            X = pd.DataFrame(group_rows)
            # Ensure stable feature column order; missing cols -> NaN (LGBM can handle NaN).
            for c in cfg.feature_cols:
                if c not in X.columns:
                    X[c] = np.nan
            feature_frame = X[list(cfg.feature_cols)].copy()
            _emit_pandera_feature_matrix_readonly_alert(
                feature_frame=feature_frame,
                feature_cols=tuple(str(c) for c in cfg.feature_cols),
                as_of_date=str(emit_date),
                split=str(split),
                strictness=pandera_mode,
            )
            X2 = feature_frame.to_numpy(dtype=float)
            y2 = np.asarray([int(x) for x in y_int], dtype=int)

            stats["splits"][split] = int(stats["splits"][split]) + 1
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
                stats["dropped_groups"]["max_groups"] = int(stats["dropped_groups"]["max_groups"]) + 1
                break

            yield {
                "as_of_date": str(emit_date),
                "split": str(split),
                "X": X2,
                "y": y2,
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
    feature_supply_registry: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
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
    skipped_new_features: list[dict[str, Any]] = []
    unregistered_new_features: list[str] = []
    if isinstance(feature_supply_registry, dict) and feature_supply_registry:
        for c in new_cols:
            spec = feature_supply_registry.get(str(c))
            if not isinstance(spec, dict):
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

    failing: list[dict[str, Any]] = []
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
    "iter_ssot_cross_section_ranker_groups",
    "calc_feature_non_nan_ratio_by_col",
    "evaluate_new_feature_coverage_gate",
]
