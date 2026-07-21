"""
文件路径：zservices/preflight/structure_intent_phase1a_probe_service.py
文件名：structure_intent_phase1a_probe_service.py
文件职责：生成 fix-learn-1 Phase 1a 结构意图标签只读验证报告，不写正式 latest/history/manifest。
"""

from __future__ import annotations

import json
import math
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
JsonDictBySymbol = dict[str, JsonDict]

SCHEMA_VERSION = "structure_intent_phase1a_probe_v2"
LABEL_SPEC_VERSION = "structure_intent_rules_phase1a_v0"
SCORE_SPEC_VERSION = "structure_intent_scores_phase1b_v2"
TRADERS = ("stable", "trend", "opportunistic", "explorer")
LGBM_SELECTOR_FEATURE_CONTRACT_VERSION = "structure_intent_lgbm_selector_features_v1"
LGBM_SELECTOR_ALLOWED_FEATURES = (
    "structure_pullback_quality",
    "structure_distribution_risk_score",
)
LGBM_SELECTOR_ALLOWED_CONSUMERS = (
    "stock_selection_lgbm_ranker_ssot_dataset_service",
)
_RUNTIME_ROOT = Path("runtime_data")
_RUNTIME_TMP_DIR = "tmp"
_STRUCTURE_INTENT_FULLSCOPE_DIR = "structure_intent_fullscope"
_STOCK_SELECTION_HISTORY_RELATIVE_PATH = Path("stock_selection_history")
DEFAULT_OUTPUT_ROOT = _RUNTIME_ROOT / _RUNTIME_TMP_DIR / _STRUCTURE_INTENT_FULLSCOPE_DIR
OUT_LAST = DEFAULT_OUTPUT_ROOT / "structure_intent_report_last.json"
OUT_HIST_DIR = DEFAULT_OUTPUT_ROOT / "structure_intent_report_history"
OUT_MANIFEST_LAST = DEFAULT_OUTPUT_ROOT / "structure_intent_manifest_last.json"
LEGACY_OUTPUT_ROOT = _RUNTIME_ROOT / _RUNTIME_TMP_DIR
DEFAULT_PRODUCER_TASK_TYPE = "structure_intent_report_refresh"
SYMBOL_SCOPE_SNAPSHOT_CANDIDATES = "snapshot_candidates"
SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS = "stock_daily_symbols"
SYMBOL_SCOPES = (SYMBOL_SCOPE_SNAPSHOT_CANDIDATES, SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS)
FORBIDDEN_USES = [
    "orders",
    "positions",
    "trading_plan_generation",
    "position_sizing",
    "trading_policy",
    "rebalance_scheduler",
    "selector_registry",
    "formal_lgbm_training",
    "rl_reward_observation_action_label_serving",
]
BASELINE_FEATURES = (
    "gap_up_freq_20d",
    "return_skew_20d",
    "crash_tail_ratio_20d",
    "turnover_spike_freq_20d",
)


@dataclass(frozen=True)
class SymbolDayFeatures:
    trade_date: str
    symbol: str
    close: float
    open: float
    high: float
    low: float
    ma10: float
    ma20: float
    ma60: float
    prev_close: float
    prev_ma20: float
    return_3d: float
    return_5d: float
    return_20d: float
    volume_ratio_20d: float
    upper_shadow_ratio: float
    lower_shadow_ratio: float
    drawdown_3d: float
    drawdown_from_20d_high: float
    drawdown_from_60d_high: float
    pct_chg: float
    history_days: int


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _path_text(path: Path) -> str:
    return str(path).replace("\\", "/")


def _normalize_iso(value: str) -> str:
    s = str(value or "").strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return s
    raise ValueError(f"invalid_trade_date:{value!r}")


def _iso_to_ymd(value: str) -> str:
    return _normalize_iso(value).replace("-", "")


def _safe_float(value: object, default: float = float("nan")) -> float:
    try:
        if value is None:
            return default
        if isinstance(value, str) and value == "":
            return default
        if not isinstance(value, (str, bytes, int, float)):
            return default
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _safe_optional_float(value: object) -> float | None:
    out = _safe_float(value)
    return out if math.isfinite(out) else None


def _safe_dict(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, Mapping) else {}


def _safe_list(value: object) -> list[object]:
    if isinstance(value, list):
        return value
    return []


def _build_lgbm_selector_feature_contract() -> JsonDict:
    return {
        "schema_version": LGBM_SELECTOR_FEATURE_CONTRACT_VERSION,
        "status": "allowed",
        "allowed_features": list(LGBM_SELECTOR_ALLOWED_FEATURES),
        "allowed_consumers": list(LGBM_SELECTOR_ALLOWED_CONSUMERS),
        "forbidden_consumers": [
            "orders",
            "positions",
            "trading_plan_generation",
            "position_sizing",
            "trading_policy",
            "rebalance_scheduler",
            "selector_registry",
            "rl_reward_observation_action_label_serving",
        ],
    }


def _safe_int(value: object) -> int:
    if not value:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float, str, bytes, bytearray)):
        return int(value)
    return 0


def _mean(values: list[float]) -> float | None:
    good = [float(v) for v in values if math.isfinite(float(v))]
    if not good:
        return None
    return float(sum(good) / len(good))


def _pct(numerator: int, denominator: int) -> float:
    return float(numerator / denominator) if denominator > 0 else 0.0


def _days_between_iso(start: str | None, end: str | None) -> int | None:
    try:
        if not start or not end:
            return None
        s = datetime.fromisoformat(_normalize_iso(str(start)))
        e = datetime.fromisoformat(_normalize_iso(str(end)))
        return int((e - s).days)
    except ValueError:
        return None


def _bucket_for_ratio(value: float | None) -> str:
    if value is None:
        return "unknown"
    try:
        ratio = float(value)
    except (TypeError, ValueError):
        return "unknown"
    if not math.isfinite(ratio):
        return "unknown"
    if ratio >= 0.95:
        return "high"
    if ratio >= 0.75:
        return "medium"
    if ratio > 0:
        return "low"
    return "unknown"


def _bucket_for_confidence(value: float | None) -> str:
    if value is None:
        return "unknown"
    try:
        ratio = float(value)
    except (TypeError, ValueError):
        return "unknown"
    if not math.isfinite(ratio):
        return "unknown"
    if ratio >= 0.8:
        return "high"
    if ratio >= 0.5:
        return "medium"
    if ratio > 0:
        return "low"
    return "unknown"


def _path_stat_confidence(sample_count: int, stability_ratio: float | None) -> tuple[float, str]:
    stability = 0.0
    if stability_ratio is not None:
        try:
            stability = float(stability_ratio)
        except (TypeError, ValueError):
            stability = 0.0
    if not math.isfinite(stability):
        stability = 0.0
    stability = min(max(stability, 0.0), 1.0)
    sample_score = min(max(float(sample_count) / 60.0, 0.0), 1.0)
    confidence = float((sample_score * 0.6) + (stability * 0.4))
    return confidence, _bucket_for_confidence(confidence)


def _read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return _safe_dict(payload) if isinstance(payload, Mapping) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _is_same_path(left: Path, right: Path) -> bool:
    return left.as_posix().rstrip("/") == right.as_posix().rstrip("/")


def _list_snapshot_paths(snapshot_root: Path) -> list[Path]:
    if not snapshot_root.exists():
        return []
    return sorted(snapshot_root.glob("*_stock_selection_by_trader.json"))


def _snapshot_date(path: Path) -> str | None:
    name = path.name
    if len(name) < 10:
        return None
    raw = name[:10]
    try:
        return _normalize_iso(raw)
    except ValueError:
        return None


def _select_snapshot_paths(
    *,
    snapshot_root: Path,
    window_ends: list[str] | None,
    latest_n: int,
) -> list[Path]:
    all_paths = _list_snapshot_paths(snapshot_root)
    if window_ends:
        wanted = {_normalize_iso(x) for x in window_ends}
        by_date = {d: p for p in all_paths if (d := _snapshot_date(p))}
        return [by_date[d] for d in sorted(wanted) if d in by_date]
    return all_paths[-max(1, int(latest_n)) :]


def _available_stock_daily_days(stock_daily_root: Path) -> list[str]:
    if not stock_daily_root.exists():
        return []
    return sorted(
        {
            p.name[:8]
            for p in stock_daily_root.glob("*_stock_daily.csv")
            if len(p.name) >= 8 and p.name[:8].isdigit()
        }
    )


def _load_stock_daily_day(stock_daily_root: Path, ymd: str) -> pd.DataFrame:
    path = stock_daily_root / f"{ymd}_stock_daily.csv"
    if not path.exists():
        return pd.DataFrame()
    try:
        frame = pd.read_csv(
            path,
            usecols=["trade_date", "symbol", "open", "high", "low", "close", "pct_chg", "volume"],
        )
    except (OSError, UnicodeDecodeError, pd.errors.EmptyDataError, pd.errors.ParserError, ValueError):
        return pd.DataFrame()
    if frame.empty or "symbol" not in frame.columns:
        return pd.DataFrame()
    out = frame.copy()
    out["trade_date"] = out.get("trade_date", _normalize_iso(ymd))
    out["trade_date"] = out["trade_date"].astype(str)
    out["symbol"] = out["symbol"].astype(str)
    for col in ("open", "high", "low", "close", "pct_chg", "volume"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    return out.dropna(subset=["symbol", "close"]).reset_index(drop=True)


def _load_stock_panel(stock_daily_root: Path, days: list[str], symbols: set[str]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for ymd in days:
        frame = _load_stock_daily_day(stock_daily_root, ymd)
        if frame.empty:
            continue
        if symbols:
            frame = frame[frame["symbol"].astype(str).isin(symbols)]
        if not frame.empty:
            frames.append(frame)
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    out["trade_date"] = out["trade_date"].astype(str)
    out["symbol"] = out["symbol"].astype(str)
    return out.sort_values(["symbol", "trade_date"]).reset_index(drop=True)


def _rolling_mean(values: pd.Series, window: int) -> float:
    if len(values) < window:
        return float("nan")
    return _safe_float(pd.to_numeric(values.tail(window), errors="coerce").mean())


def _return_over_days(closes: pd.Series, days: int) -> float:
    if len(closes) <= days:
        return float("nan")
    now = _safe_float(closes.iloc[-1])
    prev = _safe_float(closes.iloc[-(days + 1)])
    if prev <= 0 or not math.isfinite(now):
        return float("nan")
    return float(now / prev - 1.0)


def _build_features_for_symbol(symbol_df: pd.DataFrame, *, trade_date: str) -> SymbolDayFeatures | None:
    work = symbol_df.sort_values("trade_date").drop_duplicates("trade_date", keep="last").reset_index(drop=True)
    anchor = work[work["trade_date"].astype(str) == trade_date]
    if anchor.empty:
        return None
    anchor_idx = int(anchor.index[-1])
    history = work.iloc[: anchor_idx + 1].copy()
    if len(history) < 60:
        return None

    row = history.iloc[-1]
    prev = history.iloc[-2] if len(history) >= 2 else row
    closes = pd.to_numeric(history["close"], errors="coerce")
    highs = pd.to_numeric(history["high"], errors="coerce")
    volumes = pd.to_numeric(history["volume"], errors="coerce")
    close = _safe_float(row["close"])
    open_ = _safe_float(row["open"])
    high = _safe_float(row["high"])
    low = _safe_float(row["low"])
    spread = high - low
    max_oc = max(open_, close)
    min_oc = min(open_, close)
    volume_ma20 = _rolling_mean(volumes, 20)
    ma10 = _rolling_mean(closes, 10)
    ma20 = _rolling_mean(closes, 20)
    ma60 = _rolling_mean(closes, 60)
    prev_ma20 = _rolling_mean(closes.iloc[:-1], 20)
    return SymbolDayFeatures(
        trade_date=trade_date,
        symbol=str(row["symbol"]),
        close=close,
        open=open_,
        high=high,
        low=low,
        ma10=ma10,
        ma20=ma20,
        ma60=ma60,
        prev_close=_safe_float(prev["close"]),
        prev_ma20=prev_ma20,
        return_3d=_return_over_days(closes, 3),
        return_5d=_return_over_days(closes, 5),
        return_20d=_return_over_days(closes, 20),
        volume_ratio_20d=float(_safe_float(row["volume"]) / volume_ma20) if volume_ma20 > 0 else float("nan"),
        upper_shadow_ratio=float((high - max_oc) / spread) if spread > 0 else float("nan"),
        lower_shadow_ratio=float((min_oc - low) / spread) if spread > 0 else float("nan"),
        drawdown_3d=float(1.0 - close / _safe_float(highs.tail(4).max())) if _safe_float(highs.tail(4).max()) > 0 else float("nan"),
        drawdown_from_20d_high=float(1.0 - close / _safe_float(highs.tail(20).max()))
        if _safe_float(highs.tail(20).max()) > 0
        else float("nan"),
        drawdown_from_60d_high=float(1.0 - close / _safe_float(highs.tail(60).max()))
        if _safe_float(highs.tail(60).max()) > 0
        else float("nan"),
        pct_chg=_safe_float(row.get("pct_chg", float("nan"))),
        history_days=int(len(history)),
    )


def _score_conditions(conditions: list[bool]) -> int:
    return int(sum(1 for x in conditions if bool(x)))


def _label_symbol(features: SymbolDayFeatures) -> JsonDict:
    startup_conditions = [
        features.close > features.ma20 and features.prev_close <= features.prev_ma20,
        features.volume_ratio_20d >= 1.5,
        features.drawdown_from_60d_high <= 0.18,
        features.return_5d > 0,
        features.close / features.ma20 <= 1.10 if features.ma20 > 0 else False,
    ]
    pullback_conditions = [
        (features.close > features.ma20 or features.close >= features.ma20 * 0.98) and features.ma20 > features.ma60,
        0.03 <= features.drawdown_3d <= 0.08,
        features.volume_ratio_20d <= 0.9,
        features.lower_shadow_ratio >= 0.30 or features.close >= features.low + (features.high - features.low) * 0.60,
        features.return_20d > 0,
    ]
    distribution_conditions = [
        features.drawdown_from_20d_high <= 0.04,
        features.upper_shadow_ratio >= 0.40,
        features.volume_ratio_20d >= 1.7,
        features.close < features.open and features.return_3d <= -0.01,
        features.close < features.ma10,
    ]
    breakdown_conditions = [
        features.close < features.ma20 * 0.985 and features.ma20 <= features.ma60,
        features.return_5d < -0.01 and features.return_20d <= -0.03,
        features.drawdown_from_20d_high >= 0.10 or features.drawdown_from_60d_high >= 0.20,
        features.volume_ratio_20d < 1.2,
    ]

    startup_support = _score_conditions(startup_conditions)
    pullback_support = _score_conditions(pullback_conditions)
    distribution_support = _score_conditions(distribution_conditions)
    breakdown_support = _score_conditions(breakdown_conditions)

    startup_breakout_signature = (
        features.close > features.ma20
        and features.prev_close <= features.prev_ma20
        and features.volume_ratio_20d >= 1.35
        and features.return_5d > 0
    )
    pullback_signature = (
        features.return_20d > 0
        and features.close >= features.ma20 * 0.97
        and features.volume_ratio_20d <= 1.00
        and features.drawdown_3d >= 0.02
    )

    structure_label = "unknown_or_mixed"
    if startup_support >= 4 and pullback_support < 4:
        structure_label = "startup_intent"
    elif pullback_support >= 4 and startup_support < 4:
        structure_label = "pullback_wash_intent"
    elif startup_support >= 4 and pullback_support >= 4:
        if startup_breakout_signature and not pullback_signature:
            structure_label = "startup_intent"
        elif pullback_signature and not startup_breakout_signature:
            structure_label = "pullback_wash_intent"
    elif startup_support >= 3 and startup_support >= pullback_support + 1 and startup_breakout_signature:
        structure_label = "startup_intent"
    elif pullback_support >= 3 and pullback_support >= startup_support and pullback_signature:
        structure_label = "pullback_wash_intent"
    elif startup_support >= 3 and pullback_support >= 3:
        if pullback_signature and features.volume_ratio_20d <= 0.95:
            structure_label = "pullback_wash_intent"
        elif startup_breakout_signature and features.volume_ratio_20d >= 1.5:
            structure_label = "startup_intent"

    risk_flags = []
    if distribution_support >= 4:
        risk_flags.append("distribution_risk")
    if breakdown_support >= 4:
        risk_flags.append("breakdown_or_decay_risk")

    no_risk_flags = not risk_flags
    pullback_soft_signature = (
        features.return_20d > 0
        and features.close >= features.ma20 * 0.95
        and features.volume_ratio_20d <= 1.10
    )
    startup_soft_signature = (
        features.return_5d > 0
        and features.close > features.ma20
        and features.volume_ratio_20d >= 1.20
    )

    if structure_label == "unknown_or_mixed" and no_risk_flags:
        if pullback_support >= 3 and pullback_soft_signature and pullback_support >= startup_support:
            structure_label = "pullback_wash_intent"
        elif startup_support >= 3 and startup_soft_signature and startup_support > pullback_support:
            structure_label = "startup_intent"
        elif pullback_support >= 2 and startup_support <= 1 and pullback_soft_signature:
            structure_label = "pullback_wash_intent"
        elif startup_support >= 2 and pullback_support <= 1 and startup_soft_signature:
            structure_label = "startup_intent"

    assigned_main_count = 0 if structure_label == "unknown_or_mixed" else 1
    support_count = max(startup_support, pullback_support, distribution_support, breakdown_support)
    conflict_count = max(0, assigned_main_count - 1) + int(bool(risk_flags) and structure_label != "unknown_or_mixed")
    confidence = max(0.0, min(1.0, (support_count - 1.0 - 0.5 * conflict_count) / 4.0))
    if confidence >= 0.75:
        bucket = "high"
    elif confidence >= 0.50:
        bucket = "medium"
    elif confidence > 0:
        bucket = "low"
    else:
        bucket = "unknown"

    return {
        "structure_label": structure_label,
        "risk_flags": risk_flags,
        "context_tags": [],
        "label_confidence": float(confidence),
        "label_confidence_bucket": bucket,
        "rule_support_count": int(support_count),
        "rule_conflict_count": int(conflict_count),
        "rule_support": {
            "startup_intent": int(startup_support),
            "pullback_wash_intent": int(pullback_support),
            "distribution_risk": int(distribution_support),
            "breakdown_or_decay_risk": int(breakdown_support),
        },
    }


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _centered_score(value: float, *, center: float, tolerance: float) -> float:
    if tolerance <= 0 or not math.isfinite(float(value)):
        return 0.0
    return _clamp01(1.0 - abs(float(value) - center) / tolerance)


def _score_bucket(value: float) -> str:
    if value >= 0.75:
        return "high"
    if value >= 0.50:
        return "medium"
    if value >= 0.25:
        return "low"
    return "very_low"


def _quantile_score_bucket(value: float, *, q25: float, q50: float, q75: float) -> str:
    if not math.isfinite(float(value)):
        return "very_low"
    if value <= q25:
        return "very_low"
    if value <= q50:
        return "low"
    if value <= q75:
        return "medium"
    return "high"


def _score_symbol(features: SymbolDayFeatures) -> JsonDict:
    startup_strength = _clamp01(
        0.18
        * _centered_score(features.close / features.ma20 if features.ma20 > 0 else float("nan"), center=1.03, tolerance=0.08)
        + 0.16 * _centered_score(features.return_3d, center=0.02, tolerance=0.06)
        + 0.16 * _centered_score(features.return_5d, center=0.04, tolerance=0.08)
        + 0.14 * _centered_score(features.volume_ratio_20d, center=1.25, tolerance=0.85)
        + 0.14 * _centered_score(features.drawdown_from_20d_high, center=0.05, tolerance=0.10)
        + 0.12 * _centered_score(features.drawdown_from_60d_high, center=0.16, tolerance=0.18)
        + 0.10 * _clamp01((features.return_20d + 0.03) / 0.18)
    )
    pullback_quality = _clamp01(
        0.22 * _clamp01((features.return_20d + 0.02) / 0.22)
        + 0.18 * _clamp01(((features.ma20 / features.ma60) - 0.97) / 0.10 if features.ma60 > 0 else 0.0)
        + 0.22 * _centered_score(features.close / features.ma20 if features.ma20 > 0 else float("nan"), center=1.00, tolerance=0.07)
        + 0.14 * _centered_score(features.drawdown_3d, center=0.045, tolerance=0.045)
        + 0.14 * _clamp01((1.05 - features.volume_ratio_20d) / 0.45)
        + 0.06 * _clamp01((0.40 - features.upper_shadow_ratio) / 0.40)
        + 0.04 * _centered_score(features.lower_shadow_ratio, center=0.28, tolerance=0.22)
    )
    distribution_risk_score = _clamp01(
        0.18 * _centered_score(features.drawdown_from_20d_high, center=0.03, tolerance=0.06)
        + 0.18 * _clamp01((features.upper_shadow_ratio - 0.22) / 0.33)
        + 0.16 * _clamp01((features.volume_ratio_20d - 1.10) / 1.00)
        + 0.14 * (1.0 if features.close < features.open else 0.0)
        + 0.14 * _clamp01((1.0 - (features.close / features.ma10 if features.ma10 > 0 else 1.0)) / 0.06)
        + 0.12 * _clamp01((-features.return_3d + 0.01) / 0.09)
        + 0.08 * _centered_score(features.close / features.ma20 if features.ma20 > 0 else float("nan"), center=1.01, tolerance=0.09)
    )
    breakdown_risk_score = _clamp01(
        0.20 * _clamp01((1.0 - (features.close / features.ma20 if features.ma20 > 0 else 1.0)) / 0.06)
        + 0.16 * _clamp01((1.0 - (features.ma20 / features.ma60 if features.ma60 > 0 else 1.0)) / 0.06)
        + 0.16 * _clamp01((-features.return_5d + 0.005) / 0.08)
        + 0.14 * _clamp01((-features.return_20d + 0.01) / 0.16)
        + 0.17 * _clamp01((features.drawdown_from_20d_high - 0.05) / 0.15)
        + 0.17 * _clamp01((features.drawdown_from_60d_high - 0.10) / 0.22)
    )
    top2 = sorted(
        [
            startup_strength,
            pullback_quality,
            distribution_risk_score,
            breakdown_risk_score,
        ],
        reverse=True,
    )[:2]
    score_confidence = _clamp01((top2[0] - top2[1]) / 0.35 + 0.5) if len(top2) == 2 else 0.0
    return {
        "structure_scores": {
            "startup_strength": float(startup_strength),
            "pullback_quality": float(pullback_quality),
            "distribution_risk_score": float(distribution_risk_score),
            "breakdown_risk_score": float(breakdown_risk_score),
        },
        "score_confidence": float(score_confidence),
        "score_confidence_bucket": _score_bucket(score_confidence),
    }


def build_structure_intent_row_from_ohlcv(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
) -> JsonDict:
    features = _build_features_for_symbol(ohlcv_df, trade_date=str(as_of_date))
    if features is None:
        return {}
    scored = _score_symbol(features)
    return _safe_dict(scored)


def _extract_snapshot_symbols(snapshot: Mapping[str, object]) -> JsonDict:
    by_trader = _safe_dict(snapshot.get("stock_selection_by_trader"))
    candidate_symbols = {str(x) for x in _safe_list(snapshot.get("candidate_universe_tradable")) if str(x).strip()}
    selected_by_trader: dict[str, list[str]] = {}
    scores_by_trader: dict[str, dict[str, float]] = {}
    for trader in TRADERS:
        payload = _safe_dict(by_trader.get(trader))
        symbols = [str(x) for x in _safe_list(payload.get("selected_symbols")) if str(x).strip()]
        scores = _safe_list(payload.get("scores"))
        selected_by_trader[trader] = symbols
        scores_by_trader[trader] = {
            sym: _safe_float(scores[idx], 0.0) if isinstance(scores, list) and idx < len(scores) else 0.0
            for idx, sym in enumerate(symbols)
        }
        candidate_symbols.update(str(x) for x in _safe_list(payload.get("candidate_universe_tradable")) if str(x).strip())
        candidate_symbols.update(symbols)
    selected_all = sorted({sym for values in selected_by_trader.values() for sym in values})
    return {
        "candidate_symbols": sorted(candidate_symbols),
        "selected_all": selected_all,
        "selected_by_trader": selected_by_trader,
        "scores_by_trader": scores_by_trader,
    }


def _anchor_stock_daily_symbols(stock_daily_root: Path, trade_ymd: str) -> list[str]:
    frame = _load_stock_daily_day(stock_daily_root, trade_ymd)
    if frame.empty or "symbol" not in frame.columns:
        return []
    return sorted({str(symbol) for symbol in frame["symbol"].astype(str).tolist() if str(symbol).strip()})


def _future_path_for_symbol(
    symbol_df: pd.DataFrame,
    *,
    trade_date: str,
    horizons: list[int],
) -> tuple[JsonDictBySymbol, JsonDict]:
    work = symbol_df.sort_values("trade_date").drop_duplicates("trade_date", keep="last").reset_index(drop=True)
    anchor = work[work["trade_date"].astype(str) == trade_date]
    if anchor.empty:
        return {}, {"status": "missing_anchor_price"}
    anchor_idx = int(anchor.index[-1])
    anchor_close = _safe_float(work.loc[anchor_idx, "close"])
    if anchor_close <= 0:
        return {}, {"status": "invalid_anchor_close"}
    future = work.iloc[anchor_idx + 1 :].copy()
    out: JsonDictBySymbol = {}
    for horizon in horizons:
        key = str(int(horizon))
        if len(future) < int(horizon):
            out[key] = {"status": "not_matured_yet", "available_future_days": int(len(future))}
            continue
        window = future.head(int(horizon))
        end_close = _safe_float(window.iloc[-1]["close"])
        min_low = _safe_float(pd.to_numeric(window["low"], errors="coerce").min())
        max_high = _safe_float(pd.to_numeric(window["high"], errors="coerce").max())
        out[key] = {
            "status": "ready",
            "future_return": float(end_close / anchor_close - 1.0) if end_close > 0 else None,
            "future_max_drawdown": float(min_low / anchor_close - 1.0) if min_low > 0 else None,
            "future_max_runup": float(max_high / anchor_close - 1.0) if max_high > 0 else None,
        }
    limit_locked = abs(_safe_float(work.loc[anchor_idx].get("pct_chg", 0.0))) >= 9.5
    return out, {"status": "ready", "limit_locked_sample": bool(limit_locked)}


def _load_stock_behavior(stock_behavior_root: Path, trade_date: str) -> pd.DataFrame:
    path = stock_behavior_root / f"{_iso_to_ymd(trade_date)}_stock_behavior.csv"
    if not path.exists():
        return pd.DataFrame()
    try:
        frame = pd.read_csv(path)
    except (OSError, UnicodeDecodeError, pd.errors.EmptyDataError, pd.errors.ParserError):
        return pd.DataFrame()
    if frame.empty or "symbol" not in frame.columns:
        return pd.DataFrame()
    out = frame.copy()
    out["symbol"] = out["symbol"].astype(str)
    return out


def _summarize_rows(rows: JsonRows, *, horizons: list[int]) -> JsonDict:
    summary: JsonDict = {}
    for horizon in horizons:
        hkey = str(int(horizon))
        ready = [r for r in rows if _safe_dict(_safe_dict(r.get("future")).get(hkey)).get("status") == "ready"]
        returns = [_safe_float(_safe_dict(_safe_dict(r.get("future")).get(hkey)).get("future_return")) for r in ready]
        drawdowns = [_safe_float(_safe_dict(_safe_dict(r.get("future")).get(hkey)).get("future_max_drawdown")) for r in ready]
        runups = [_safe_float(_safe_dict(_safe_dict(r.get("future")).get(hkey)).get("future_max_runup")) for r in ready]
        summary[hkey] = {
            "sample_count": int(len(ready)),
            "avg_return": _mean(returns),
            "win_rate": _pct(sum(1 for x in returns if math.isfinite(x) and x > 0), len(ready)),
            "avg_max_drawdown": _mean(drawdowns),
            "avg_max_runup": _mean(runups),
        }
    return summary


def _group_stats(rows: JsonRows, *, horizons: list[int]) -> JsonDict:
    by_label: dict[str, JsonRows] = {}
    for row in rows:
        by_label.setdefault(str(row.get("structure_label") or "unknown_or_mixed"), []).append(row)
        for risk in _safe_list(row.get("risk_flags")):
            by_label.setdefault(str(risk), []).append(row)
    return {
        label: {
            "row_count": int(len(items)),
            "forward": _summarize_rows(items, horizons=horizons),
        }
        for label, items in sorted(by_label.items())
    }


def _score_bucket_stats(rows: JsonRows, *, horizons: list[int]) -> JsonDict:
    score_names = (
        "startup_strength",
        "pullback_quality",
        "distribution_risk_score",
        "breakdown_risk_score",
    )
    out: JsonDict = {}
    for score_name in score_names:
        values = [
            _safe_float(_safe_dict(row.get("structure_scores")).get(score_name))
            for row in rows
            if math.isfinite(_safe_float(_safe_dict(row.get("structure_scores")).get(score_name)))
        ]
        bucket_mode = "fixed_threshold_v1"
        q25 = q50 = q75 = None
        if len(values) >= 8:
            series = pd.Series(values, dtype=float)
            q25 = _safe_float(series.quantile(0.25))
            q50 = _safe_float(series.quantile(0.50))
            q75 = _safe_float(series.quantile(0.75))
            if all(math.isfinite(x) for x in (q25, q50, q75)):
                bucket_mode = "adaptive_quantile_v1"
        grouped: dict[str, JsonRows] = {
            "high": [],
            "medium": [],
            "low": [],
            "very_low": [],
        }
        for row in rows:
            scores = _safe_dict(row.get("structure_scores"))
            value = _safe_float(scores.get(score_name), 0.0)
            if bucket_mode == "adaptive_quantile_v1" and q25 is not None and q50 is not None and q75 is not None:
                bucket = _quantile_score_bucket(value, q25=q25, q50=q50, q75=q75)
            else:
                bucket = _score_bucket(value)
            grouped[bucket].append(row)
        out[score_name] = {
            "bucket_mode": bucket_mode,
            "bucket_thresholds": {"q25": q25, "q50": q50, "q75": q75},
            **{
                bucket: {
                    "row_count": int(len(items)),
                    "forward": _summarize_rows(items, horizons=horizons),
                }
                for bucket, items in grouped.items()
            },
        }
    return out


def _bucket_name(value: float, q1: float, q2: float) -> str:
    if not math.isfinite(value):
        return "missing"
    if value <= q1:
        return "low"
    if value <= q2:
        return "mid"
    return "high"


def _baseline_bucket_stats(
    rows: JsonRows,
    *,
    stock_behavior: pd.DataFrame,
    horizons: list[int],
) -> JsonDict:
    if stock_behavior.empty:
        return {"status": "missing_stock_behavior", "features": {}}
    by_symbol = stock_behavior.set_index("symbol", drop=False)
    out: JsonDict = {}
    for feature in BASELINE_FEATURES:
        if feature not in stock_behavior.columns:
            out[feature] = {"status": "missing_feature"}
            continue
        values = pd.to_numeric(stock_behavior[feature], errors="coerce").dropna()
        if len(values) < 10:
            out[feature] = {"status": "too_few_values"}
            continue
        q1 = _safe_float(values.quantile(1 / 3))
        q2 = _safe_float(values.quantile(2 / 3))
        buckets: dict[str, JsonRows] = {"low": [], "mid": [], "high": [], "missing": []}
        for row in rows:
            sym = str(row.get("symbol") or "")
            value = float("nan")
            if sym in by_symbol.index:
                try:
                    value = _safe_float(by_symbol.loc[sym, feature])
                except (TypeError, ValueError, OverflowError, AttributeError):
                    value = float("nan")
            buckets[_bucket_name(value, q1, q2)].append(row)
        out[feature] = {
            "status": "ready",
            "quantiles": {"q33": q1, "q66": q2},
            "buckets": {
                bucket: {
                    "row_count": int(len(items)),
                    "forward": _summarize_rows(items, horizons=horizons),
                }
                for bucket, items in buckets.items()
            },
        }
    return {"status": "ready", "features": out}


def _label_counts(rows: JsonRows) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row.get("structure_label") or "unknown_or_mixed")] = (
            counts.get(str(row.get("structure_label") or "unknown_or_mixed"), 0) + 1
        )
        for risk in _safe_list(row.get("risk_flags")):
            counts[str(risk)] = counts.get(str(risk), 0) + 1
    return dict(sorted(counts.items()))


def _structure_symbol_readout_map(rows: JsonRows) -> JsonDictBySymbol:
    out: JsonDictBySymbol = {}
    for row in rows:
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        structure_scores = _safe_dict(row.get("structure_scores"))
        out[symbol] = {
            "trade_date": row.get("trade_date"),
            "sample_scope": row.get("sample_scope"),
            "trader_hits": _safe_list(row.get("trader_hits")),
            "structure_label": row.get("structure_label"),
            "risk_flags": _safe_list(row.get("risk_flags")),
            "context_tags": _safe_list(row.get("context_tags")),
            "label_confidence": row.get("label_confidence"),
            "score_confidence": row.get("score_confidence"),
            "structure_scores": dict(structure_scores),
            "rule_support_count": row.get("rule_support_count"),
            "rule_conflict_count": row.get("rule_conflict_count"),
            "row_status": row.get("row_status"),
            "coverage_ratio": row.get("coverage_ratio"),
            "coverage_ratio_bucket": row.get("coverage_ratio_bucket"),
            "missing_required_features": _safe_list(row.get("missing_required_features")),
            "freshness_days": row.get("freshness_days"),
        }
    return out


def _forward_horizon_stats(container: Mapping[str, object], label: str, horizon_key: str) -> JsonDict:
    label_payload = _safe_dict(container.get(label))
    forward = _safe_dict(label_payload.get("forward"))
    return _safe_dict(forward.get(horizon_key))


def _score_bucket_horizon_stats(window: Mapping[str, object], score_name: str, bucket: str, horizon_key: str) -> JsonDict:
    score_payload = _safe_dict(_safe_dict(window.get("score_bucket_stats_core")).get(score_name))
    bucket_payload = _safe_dict(score_payload.get(bucket))
    return _safe_dict(_safe_dict(bucket_payload.get("forward")).get(horizon_key))


def _build_phase1c_manifest(
    *,
    report: Mapping[str, object],
    snapshot_root: Path,
    stock_daily_root: Path,
    stock_behavior_root: Path,
    output_root: Path,
    symbol_scope: str,
    out_last: Path,
    out_hist_dir: Path,
    out_manifest_last: Path,
) -> JsonDict:
    results = _safe_dict(report.get("results"))
    windows = _safe_list(results.get("windows"))
    ready_windows = [w for w in windows if isinstance(w, dict) and w.get("status") == "ready"]
    trade_dates = sorted(str(w.get("trade_date") or "") for w in ready_windows if str(w.get("trade_date") or ""))
    score_acceptance = _safe_dict(results.get("score_acceptance_read"))
    acceptance = _safe_dict(results.get("acceptance_read"))
    missing_required_features: list[str] = []
    if not snapshot_root.exists():
        missing_required_features.append("snapshot_root_missing")
    if not stock_daily_root.exists():
        missing_required_features.append("stock_daily_root_missing")
    if not stock_behavior_root.exists():
        missing_required_features.append("stock_behavior_root_missing")
    window_count_requested = _safe_int(results.get("window_count_requested"))
    window_count_ready = _safe_int(results.get("window_count_ready"))
    return {
        "schema_version": "structure_intent_phase1c_manifest_v1",
        "report_schema_version": report.get("schema_version"),
        "label_spec_version": report.get("label_spec_version"),
        "score_spec_version": report.get("score_spec_version"),
        "mode": report.get("mode"),
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_consumers": _safe_list(report.get("formal_consumers")),
        "lgbm_selector_feature_contract": _safe_dict(report.get("lgbm_selector_feature_contract")),
        "sample_scope": "candidate_pool_and_trader_hits_with_core_acceptance_on_trader_hits",
        "symbol_scope": str(symbol_scope or SYMBOL_SCOPE_SNAPSHOT_CANDIDATES),
        "data_window_start": trade_dates[0] if trade_dates else None,
        "data_window_end": trade_dates[-1] if trade_dates else None,
        "latest_trade_date": trade_dates[-1] if trade_dates else None,
        "window_count_requested": window_count_requested,
        "window_count_ready": window_count_ready,
        "coverage_ratio": _pct(window_count_ready, window_count_requested),
        "feature_source_summary": {
            "snapshot_root": _path_text(snapshot_root),
            "stock_daily_root": _path_text(stock_daily_root),
            "stock_behavior_root": _path_text(stock_behavior_root),
        },
        "missing_required_features": missing_required_features,
        "status": "ready" if score_acceptance.get("phase1c_allowed") else "research_only_not_ready_for_promotion",
        "phase1c_allowed": bool(score_acceptance.get("phase1c_allowed")),
        "phase1b_allowed": bool(acceptance.get("phase1b_allowed")),
        "generated_at": report.get("generated_at"),
        "run_id": report.get("run_id"),
        "output_root": _path_text(output_root),
        "artifacts": {
            "report_last": _path_text(out_last),
            "report_history_dir": _path_text(out_hist_dir),
            "manifest_last": _path_text(out_manifest_last),
        },
        "must_not_read_as": _safe_list(report.get("must_not_read_as")),
        "forbidden_uses": _safe_list(report.get("forbidden_uses")),
    }


def _build_window_report(
    *,
    snapshot_path: Path,
    stock_daily_root: Path,
    stock_behavior_root: Path,
    daily_days: list[str],
    horizons: list[int],
    symbol_scope: str = SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS,
) -> JsonDict:
    snapshot = _read_json(snapshot_path)
    if not isinstance(snapshot, dict):
        return {
            "status": "snapshot_read_failed",
            "snapshot_path": _path_text(snapshot_path),
            "rows": [],
        }
    trade_date = _normalize_iso(str(snapshot.get("as_of_date") or _snapshot_date(snapshot_path) or ""))
    trade_ymd = _iso_to_ymd(trade_date)
    if trade_ymd not in daily_days:
        return {
            "status": "missing_anchor_stock_daily",
            "trade_date": trade_date,
            "snapshot_path": _path_text(snapshot_path),
            "rows": [],
        }

    symbols_payload = _extract_snapshot_symbols(snapshot)
    resolved_symbol_scope = str(symbol_scope or SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS).strip() or SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS
    if resolved_symbol_scope not in SYMBOL_SCOPES:
        resolved_symbol_scope = SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS
    symbols = {str(item) for item in _safe_list(symbols_payload.get("candidate_symbols")) if str(item).strip()}
    if resolved_symbol_scope == SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS:
        symbols.update(_anchor_stock_daily_symbols(stock_daily_root, trade_ymd))
    max_horizon = max(horizons) if horizons else 10
    day_idx = daily_days.index(trade_ymd)
    panel_days = daily_days[max(0, day_idx - 80) : min(len(daily_days), day_idx + max_horizon + 1)]
    panel = _load_stock_panel(stock_daily_root, panel_days, symbols)
    if panel.empty:
        return {
            "status": "empty_stock_daily_panel",
            "trade_date": trade_date,
            "snapshot_path": _path_text(snapshot_path),
            "rows": [],
        }

    selected_all = {str(item) for item in _safe_list(symbols_payload.get("selected_all")) if str(item).strip()}
    selected_by_trader = _safe_dict(symbols_payload.get("selected_by_trader"))
    scores_by_trader = _safe_dict(symbols_payload.get("scores_by_trader"))
    stock_behavior = _load_stock_behavior(stock_behavior_root, trade_date)
    stock_behavior_ready = (
        isinstance(stock_behavior, pd.DataFrame)
        and not stock_behavior.empty
        and "symbol" in stock_behavior.columns
    )
    expected_feature_sources = 2
    rows: JsonRows = []
    grouped = {sym: grp.copy() for sym, grp in panel.groupby("symbol", sort=False)}
    for symbol in sorted(symbols):
        grp = grouped.get(symbol)
        if grp is None or grp.empty:
            continue
        features = _build_features_for_symbol(grp, trade_date=trade_date)
        if features is None:
            continue
        label = _label_symbol(features)
        scores = _score_symbol(features)
        future, future_diag = _future_path_for_symbol(grp, trade_date=trade_date, horizons=horizons)
        trader_hits = [
            trader
            for trader in TRADERS
            if symbol in {str(item) for item in _safe_list(selected_by_trader.get(trader))}
        ]
        missing_required_features: list[str] = []
        available_feature_sources = 1
        if stock_behavior_ready:
            available_feature_sources += 1
        else:
            missing_required_features.append("stock_behavior_missing_for_trade_date")
        coverage_ratio = _pct(available_feature_sources, expected_feature_sources)
        freshness_days = _days_between_iso(trade_date, trade_date)
        row_status = "ready" if coverage_ratio >= 1.0 else "degraded"
        rows.append(
            {
                "trade_date": trade_date,
                "symbol": symbol,
                "sample_scope": "trader_hit" if symbol in selected_all else "candidate_pool_only",
                "trader_hits": trader_hits,
                "scores_by_trader": {
                    trader: _safe_dict(scores_by_trader.get(trader)).get(symbol)
                    for trader in trader_hits
                    if _safe_dict(scores_by_trader.get(trader)).get(symbol) is not None
                },
                **label,
                **scores,
                "row_status": row_status,
                "coverage_ratio": float(coverage_ratio),
                "coverage_ratio_bucket": _bucket_for_ratio(coverage_ratio),
                "missing_required_features": missing_required_features,
                "freshness_days": freshness_days,
                "future": future,
                "future_diagnostics": future_diag,
                "feature_preview": {
                    "close": features.close,
                    "ma20": features.ma20,
                    "ma60": features.ma60,
                    "return_5d": features.return_5d,
                    "return_20d": features.return_20d,
                    "volume_ratio_20d": features.volume_ratio_20d,
                    "drawdown_from_20d_high": features.drawdown_from_20d_high,
                    "drawdown_from_60d_high": features.drawdown_from_60d_high,
                },
            }
        )

    core_rows = [r for r in rows if r.get("sample_scope") == "trader_hit"]
    window_missing_required_features: list[str] = []
    if not stock_behavior_ready:
        window_missing_required_features.append("stock_behavior_missing_for_trade_date")
    return {
        "status": "ready" if rows else "empty_rows",
        "trade_date": trade_date,
        "symbol_scope": resolved_symbol_scope,
        "snapshot_path": _path_text(snapshot_path),
        "candidate_symbol_count": int(len(symbols)),
        "trader_hit_symbol_count": int(len(selected_all)),
        "coverage_ratio": float(_pct(len(rows), len(symbols))) if symbols else 0.0,
        "missing_required_features": window_missing_required_features,
        "rows_built": int(len(rows)),
        "core_rows_built": int(len(core_rows)),
        "label_distribution_all": _label_counts(rows),
        "label_distribution_core": _label_counts(core_rows),
        "forward_stats_all": _group_stats(rows, horizons=horizons),
        "forward_stats_core": _group_stats(core_rows, horizons=horizons),
        "score_bucket_stats_all": _score_bucket_stats(rows, horizons=horizons),
        "score_bucket_stats_core": _score_bucket_stats(core_rows, horizons=horizons),
        "baseline_stock_behavior_core": _baseline_bucket_stats(
            core_rows,
            stock_behavior=stock_behavior,
            horizons=horizons,
        ),
        "trader_label_distribution": {
            trader: _label_counts([r for r in rows if trader in _safe_list(r.get("trader_hits"))])
            for trader in TRADERS
        },
        "symbol_readout_map": _structure_symbol_readout_map(rows),
        "sample_rows_preview": rows[:20],
    }


def _merge_forward_stats(windows: JsonRows, *, horizons: list[int], scope_key: str) -> JsonDict:
    rows: JsonRows = []
    for window in windows:
        for row in _safe_list(window.get("sample_rows_preview")):
            if not isinstance(row, Mapping):
                continue
            row_dict = _safe_dict(row)
            if scope_key == "core" and row_dict.get("sample_scope") != "trader_hit":
                continue
            rows.append(row_dict)
    # The preview is capped, so use only for small examples; full aggregate is built
    # from per-window summaries below to avoid exposing thousands of sample rows.
    aggregate: JsonDict = {}
    labels = sorted(
        {
            label
            for window in windows
            for label in _safe_dict(window.get(f"forward_stats_{'core' if scope_key == 'core' else 'all'}")).keys()
        }
    )
    source_key = f"forward_stats_{'core' if scope_key == 'core' else 'all'}"
    for label in labels:
        per_horizon: JsonDict = {}
        for horizon in horizons:
            hkey = str(int(horizon))
            sample_count = 0
            return_weighted = 0.0
            drawdown_weighted = 0.0
            win_weighted = 0.0
            return_count = 0
            drawdown_count = 0
            for window in windows:
                stats = _forward_horizon_stats(_safe_dict(window.get(source_key)), str(label), hkey)
                n = _safe_int(stats.get("sample_count"))
                if n <= 0:
                    continue
                avg_ret = stats.get("avg_return")
                avg_dd = stats.get("avg_max_drawdown")
                win = stats.get("win_rate")
                sample_count += n
                if avg_ret is not None:
                    return_weighted += _safe_float(avg_ret, 0.0) * n
                    return_count += n
                if avg_dd is not None:
                    drawdown_weighted += _safe_float(avg_dd, 0.0) * n
                    drawdown_count += n
                if win is not None:
                    win_weighted += _safe_float(win, 0.0) * n
            per_horizon[hkey] = {
                "sample_count": int(sample_count),
                "avg_return": float(return_weighted / return_count) if return_count else None,
                "avg_max_drawdown": float(drawdown_weighted / drawdown_count) if drawdown_count else None,
                "win_rate": float(win_weighted / sample_count) if sample_count else 0.0,
            }
        aggregate[label] = {"forward": per_horizon}
    return aggregate


def _main_structure_label_sample_count(aggregate: Mapping[str, object], *, horizon_key: str) -> int:
    return int(
        sum(
            _safe_int(_safe_dict(_safe_dict(_safe_dict(payload).get("forward")).get(horizon_key)).get("sample_count"))
            for label, payload in aggregate.items()
            if label in {"startup_intent", "pullback_wash_intent", "unknown_or_mixed"}
        )
    )


def _acceptance_read(windows: JsonRows, *, horizons: list[int]) -> JsonDict:
    aggregate = _merge_forward_stats(windows, horizons=horizons, scope_key="core")
    hkey = "5" if 5 in horizons else str(int(horizons[0]))
    positive_labels = ["startup_intent", "pullback_wash_intent"]
    risk_labels = ["distribution_risk", "breakdown_or_decay_risk"]
    focus_counts = {
        label: _safe_int(_forward_horizon_stats(aggregate, label, hkey).get("sample_count"))
        for label in positive_labels + risk_labels
    }
    labels_with_30 = [label for label, count in focus_counts.items() if count >= 30]

    unknown = _safe_int(_forward_horizon_stats(aggregate, "unknown_or_mixed", hkey).get("sample_count"))
    total = _main_structure_label_sample_count(aggregate, horizon_key=hkey)
    unknown_ratio = _pct(unknown, total)

    pos_returns = [
        _forward_horizon_stats(aggregate, label, hkey).get("avg_return")
        for label in positive_labels
    ]
    risk_returns = [
        _forward_horizon_stats(aggregate, label, hkey).get("avg_return")
        for label in risk_labels
    ]
    pos_dd = [
        _forward_horizon_stats(aggregate, label, hkey).get("avg_max_drawdown")
        for label in positive_labels
    ]
    risk_dd = [
        _forward_horizon_stats(aggregate, label, hkey).get("avg_max_drawdown")
        for label in risk_labels
    ]
    pos_return_mean = _mean([_safe_float(x) for x in pos_returns if x is not None])
    risk_return_mean = _mean([_safe_float(x) for x in risk_returns if x is not None])
    pos_dd_mean = _mean([_safe_float(x) for x in pos_dd if x is not None])
    risk_dd_mean = _mean([_safe_float(x) for x in risk_dd if x is not None])
    return_diff = None if pos_return_mean is None or risk_return_mean is None else float(pos_return_mean - risk_return_mean)
    drawdown_diff = None if pos_dd_mean is None or risk_dd_mean is None else float(pos_dd_mean - risk_dd_mean)

    direction_ok_windows = 0
    direction_total_windows = 0
    for window in windows:
        stats = _safe_dict(window.get("forward_stats_core"))
        wr_pos = _mean(
            [
                _safe_float(_forward_horizon_stats(stats, label, hkey).get("avg_return"))
                for label in positive_labels
                if _forward_horizon_stats(stats, label, hkey).get("avg_return") is not None
            ]
        )
        wr_risk = _mean(
            [
                _safe_float(_forward_horizon_stats(stats, label, hkey).get("avg_return"))
                for label in risk_labels
                if _forward_horizon_stats(stats, label, hkey).get("avg_return") is not None
            ]
        )
        if wr_pos is None or wr_risk is None:
            continue
        direction_total_windows += 1
        if wr_pos >= wr_risk:
            direction_ok_windows += 1

    checks = {
        "min_two_focus_labels_sample_ge_30": len(labels_with_30) >= 2,
        "unknown_or_mixed_ratio_le_70pct": unknown_ratio <= 0.70,
        "positive_vs_risk_5d_return_diff_ge_0_5pct_or_drawdown_diff_ge_1pct": (
            (return_diff is not None and return_diff >= 0.005)
            or (drawdown_diff is not None and drawdown_diff >= 0.010)
        ),
        "direction_consistent_in_at_least_2_windows": direction_ok_windows >= 2,
    }
    passed = all(checks.values())
    return {
        "status": "passed" if passed else "not_passed",
        "phase1b_allowed": bool(passed),
        "horizon_used": hkey,
        "checks": checks,
        "focus_label_ready_counts": focus_counts,
        "labels_with_sample_count_ge_30": labels_with_30,
        "unknown_or_mixed_ratio": float(unknown_ratio),
        "positive_vs_risk": {
            "positive_avg_return": pos_return_mean,
            "risk_avg_return": risk_return_mean,
            "return_diff": return_diff,
            "positive_avg_max_drawdown": pos_dd_mean,
            "risk_avg_max_drawdown": risk_dd_mean,
            "drawdown_diff_positive_less_bad": drawdown_diff,
        },
        "window_direction_consistency": {
            "ok_windows": int(direction_ok_windows),
            "measured_windows": int(direction_total_windows),
        },
        "next_step": "enter_phase1b" if passed else "stop_or_revise_phase1a_rules_before_phase1b",
    }


def _score_acceptance_read(windows: JsonRows, *, horizons: list[int]) -> JsonDict:
    hkey = "5" if 5 in horizons else str(int(horizons[0]))
    score_names = (
        "startup_strength",
        "pullback_quality",
        "distribution_risk_score",
        "breakdown_risk_score",
    )
    score_rows: JsonDictBySymbol = {}
    passed_scores = 0
    for score_name in score_names:
        high_returns: list[float] = []
        low_returns: list[float] = []
        high_drawdowns: list[float] = []
        low_drawdowns: list[float] = []
        high_count = 0
        low_count = 0
        direction_ok_windows = 0
        measured_windows = 0
        score_core_for_readout: JsonDict = {}
        for window in windows:
            score_core_for_readout = _safe_dict(_safe_dict(window.get("score_bucket_stats_core")).get(score_name))
            high = _score_bucket_horizon_stats(window, score_name, "high", hkey)
            low = _score_bucket_horizon_stats(window, score_name, "very_low", hkey)
            hn = _safe_int(high.get("sample_count"))
            ln = _safe_int(low.get("sample_count"))
            high_return = _safe_optional_float(high.get("avg_return"))
            low_return = _safe_optional_float(low.get("avg_return"))
            high_drawdown = _safe_optional_float(high.get("avg_max_drawdown"))
            low_drawdown = _safe_optional_float(low.get("avg_max_drawdown"))
            if hn > 0 and high_return is not None:
                high_returns.extend([high_return] * hn)
                high_count += hn
            if ln > 0 and low_return is not None:
                low_returns.extend([low_return] * ln)
                low_count += ln
            if hn > 0 and high_drawdown is not None:
                high_drawdowns.extend([high_drawdown] * hn)
            if ln > 0 and low_drawdown is not None:
                low_drawdowns.extend([low_drawdown] * ln)
            if hn > 0 and ln > 0 and high_return is not None and low_return is not None:
                measured_windows += 1
                score_is_risk = score_name.endswith("_risk_score")
                if (score_is_risk and high_return <= low_return) or (
                    (not score_is_risk) and high_return >= low_return
                ):
                    direction_ok_windows += 1
        high_ret_mean = _mean(high_returns)
        low_ret_mean = _mean(low_returns)
        high_dd_mean = _mean(high_drawdowns)
        low_dd_mean = _mean(low_drawdowns)
        return_diff = None if high_ret_mean is None or low_ret_mean is None else float(high_ret_mean - low_ret_mean)
        drawdown_diff = None if high_dd_mean is None or low_dd_mean is None else float(high_dd_mean - low_dd_mean)
        score_is_risk = score_name.endswith("_risk_score")
        score_pass = False
        if high_count >= 20 and low_count >= 20 and return_diff is not None:
            if score_is_risk:
                score_pass = return_diff <= -0.005
            else:
                score_pass = return_diff >= 0.005
        if score_pass:
            passed_scores += 1
        forward_path_stability_score = _pct(direction_ok_windows, measured_windows) if measured_windows > 0 else 0.0
        path_stat_confidence, path_stat_confidence_bucket = _path_stat_confidence(
            min(high_count, low_count),
            forward_path_stability_score,
        )
        score_rows[score_name] = {
            "bucket_mode": score_core_for_readout.get("bucket_mode") or "unknown",
            "bucket_thresholds": _safe_dict(score_core_for_readout.get("bucket_thresholds")),
            "high_bucket_sample_count": int(high_count),
            "very_low_bucket_sample_count": int(low_count),
            "high_bucket_avg_return": high_ret_mean,
            "very_low_bucket_avg_return": low_ret_mean,
            "high_minus_low_return_diff": return_diff,
            "high_bucket_avg_max_drawdown": high_dd_mean,
            "very_low_bucket_avg_max_drawdown": low_dd_mean,
            "high_minus_low_drawdown_diff": drawdown_diff,
            "direction_ok_windows": int(direction_ok_windows),
            "measured_windows": int(measured_windows),
            "forward_path_stability_score": float(forward_path_stability_score),
            "path_stat_confidence": float(path_stat_confidence),
            "path_stat_confidence_bucket": str(path_stat_confidence_bucket),
            "passed": bool(score_pass),
        }
    checks = {
        "at_least_two_scores_have_high_vs_very_low_separation": passed_scores >= 2,
        "all_scores_have_some_bucket_coverage": all(
            _safe_int(v.get("high_bucket_sample_count")) > 0 and _safe_int(v.get("very_low_bucket_sample_count")) > 0
            for v in score_rows.values()
        ),
    }
    passed = all(checks.values())
    return {
        "status": "passed" if passed else "not_passed",
        "phase1c_allowed": bool(passed),
        "horizon_used": hkey,
        "checks": checks,
        "score_rows": score_rows,
        "next_step": "enter_phase1c" if passed else "stay_phase1b_research_only",
    }


def _build_report_quality_summary(
    *,
    windows: JsonRows,
    score_acceptance: Mapping[str, object],
    window_count_requested: int,
    window_count_ready: int,
) -> JsonDict:
    window_missing_features: list[str] = []
    degraded_window_count = 0
    row_total_count = 0
    row_degraded_count = 0
    row_coverage_values: list[float] = []
    for window in windows:
        if not isinstance(window, dict):
            continue
        missing_features = _safe_list(window.get("missing_required_features"))
        for item in missing_features:
            text = str(item or "").strip()
            if text and text not in window_missing_features:
                window_missing_features.append(text)
        if missing_features:
            degraded_window_count += 1
        for row in _safe_list(window.get("sample_rows_preview")):
            if not isinstance(row, dict):
                continue
            row_total_count += 1
            if str(row.get("row_status") or "") == "degraded":
                row_degraded_count += 1
            val = _safe_optional_float(row.get("coverage_ratio"))
            if val is not None:
                row_coverage_values.append(val)
    report_coverage_ratio = _pct(window_count_ready, window_count_requested)
    avg_row_coverage_ratio = _mean(row_coverage_values)
    row_degraded_ratio = _pct(row_degraded_count, row_total_count) if row_total_count > 0 else 0.0
    quality_status = "ready"
    if not bool(score_acceptance.get("phase1c_allowed", False)):
        quality_status = "degraded"
    if degraded_window_count > 0 or row_degraded_count > 0:
        quality_status = "degraded"
    return {
        "coverage_ratio": float(report_coverage_ratio),
        "avg_row_coverage_ratio": avg_row_coverage_ratio,
        "missing_required_features": window_missing_features,
        "quality_status": quality_status,
        "degraded_window_count": int(degraded_window_count),
        "row_total_count_preview": int(row_total_count),
        "row_degraded_count_preview": int(row_degraded_count),
        "row_degraded_ratio_preview": float(row_degraded_ratio),
    }


def build_structure_intent_refresh_summary(raw: object) -> JsonDict:
    if not isinstance(raw, dict):
        return {
            "status": "missing_structure_intent_report",
            "formal_use_allowed": False,
        }
    results = _safe_dict(raw.get("results"))
    score_acceptance = _safe_dict(results.get("score_acceptance_read"))
    artifacts = _safe_dict(raw.get("artifacts"))
    window_count_ready = _safe_int(results.get("window_count_ready"))
    window_count_requested = _safe_int(results.get("window_count_requested"))
    return {
        "status": str(raw.get("status") or ""),
        "mode": str(raw.get("mode") or ""),
        "research_only": bool(raw.get("research_only", True)),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "phase1c_allowed": bool(score_acceptance.get("phase1c_allowed", False)),
        "score_acceptance_status": str(score_acceptance.get("status") or ""),
        "window_count_ready": window_count_ready,
        "window_count_requested": window_count_requested,
        "coverage_ratio": _pct(window_count_ready, window_count_requested),
        "quality_status": "ready" if bool(score_acceptance.get("phase1c_allowed", False)) else "degraded",
        "missing_required_features": [],
        "producer_task_type": str(raw.get("producer_task_type") or ""),
        "producer_trace_id": str(raw.get("producer_trace_id") or ""),
        "report_last": str(artifacts.get("report_last") or ""),
        "manifest_last": str(artifacts.get("manifest_last") or ""),
    }


def generate_structure_intent_phase1a_probe_report(
    *,
    snapshot_root: str | Path = _RUNTIME_ROOT / _STOCK_SELECTION_HISTORY_RELATIVE_PATH,
    stock_daily_root: str | Path = "trad_data/unified/raw/stock/stock_daily/daily",
    stock_behavior_root: str | Path = "trad_data/unified/derived/stock_behavior/daily",
    window_ends: list[str] | None = None,
    latest_n: int = 3,
    horizons: list[int] | None = None,
    mode: str = "phase1a_labels",
    symbol_scope: str = SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS,
    output_root: str | Path | None = None,
    write: bool = False,
    producer_task_type: str | None = None,
    producer_trace_id: str | None = None,
) -> JsonDict:
    """
    Build a Phase 1a research-only probe for structure intent labels.

    This report is intentionally no-write: future returns are used only for
    historical validation after they have matured, never for same-day production
    labels or orders.
    """

    snapshot_root_path = Path(snapshot_root)
    stock_daily_root_path = Path(stock_daily_root)
    stock_behavior_root_path = Path(stock_behavior_root)
    output_root_path = Path(output_root) if output_root is not None else DEFAULT_OUTPUT_ROOT
    resolved_symbol_scope = str(symbol_scope or SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS).strip() or SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS
    if resolved_symbol_scope not in SYMBOL_SCOPES:
        resolved_symbol_scope = SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS
    if write and resolved_symbol_scope != SYMBOL_SCOPE_STOCK_DAILY_SYMBOLS:
        raise ValueError("legacy_structure_intent_write_retired:use_symbol_scope_stock_daily_symbols")
    if write and _is_same_path(output_root_path, LEGACY_OUTPUT_ROOT):
        raise ValueError("legacy_structure_intent_output_root_retired:use_runtime_data/tmp/structure_intent_fullscope")
    out_last = output_root_path / "structure_intent_report_last.json"
    out_hist_dir = output_root_path / "structure_intent_report_history"
    out_manifest_last = output_root_path / "structure_intent_manifest_last.json"
    horizons_list = sorted({int(x) for x in (horizons or [5, 10]) if int(x) > 0})
    snapshot_paths = _select_snapshot_paths(
        snapshot_root=snapshot_root_path,
        window_ends=window_ends,
        latest_n=int(latest_n),
    )
    daily_days = _available_stock_daily_days(stock_daily_root_path)
    windows = [
        _build_window_report(
            snapshot_path=path,
            stock_daily_root=stock_daily_root_path,
            stock_behavior_root=stock_behavior_root_path,
            daily_days=daily_days,
            horizons=horizons_list,
            symbol_scope=resolved_symbol_scope,
        )
        for path in snapshot_paths
    ]
    ready_windows = [w for w in windows if w.get("status") == "ready"]
    acceptance = _acceptance_read(ready_windows, horizons=horizons_list) if ready_windows else {
        "status": "not_passed",
        "phase1b_allowed": False,
        "reason": "no_ready_windows",
    }
    score_acceptance = _score_acceptance_read(ready_windows, horizons=horizons_list) if ready_windows else {
        "status": "not_passed",
        "phase1c_allowed": False,
        "reason": "no_ready_windows",
    }
    report_quality = _build_report_quality_summary(
        windows=ready_windows,
        score_acceptance=score_acceptance,
        window_count_requested=int(len(snapshot_paths)),
        window_count_ready=int(len(ready_windows)),
    )
    out = {
        "schema_version": SCHEMA_VERSION,
        "label_spec_version": LABEL_SPEC_VERSION,
        "score_spec_version": SCORE_SPEC_VERSION,
        "run_id": f"structure_intent_phase1a_probe_{uuid.uuid4().hex[:12]}",
        "generated_at": _utc_now_iso(),
        "status": "ready" if ready_windows else "no_data",
        "mode": str(mode or "phase1a_labels"),
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "lgbm_selector_feature_contract": _build_lgbm_selector_feature_contract(),
        "coverage_ratio": report_quality.get("coverage_ratio"),
        "avg_row_coverage_ratio": report_quality.get("avg_row_coverage_ratio"),
        "missing_required_features": _safe_list(report_quality.get("missing_required_features")),
        "quality_status": str(report_quality.get("quality_status") or "degraded"),
        "degraded_window_count": _safe_int(report_quality.get("degraded_window_count")),
        "row_total_count_preview": _safe_int(report_quality.get("row_total_count_preview")),
        "row_degraded_count_preview": _safe_int(report_quality.get("row_degraded_count_preview")),
        "row_degraded_ratio_preview": _safe_float(report_quality.get("row_degraded_ratio_preview"), 0.0),
        "producer_task_type": str(producer_task_type or DEFAULT_PRODUCER_TASK_TYPE).strip()
        or DEFAULT_PRODUCER_TASK_TYPE,
        "producer_trace_id": str(producer_trace_id or "").strip(),
        "formal_consumers": list(LGBM_SELECTOR_ALLOWED_CONSUMERS),
        "must_not_read_as": [
            "production_trading_signal",
            "position_sizing_input",
            "trading_policy_input",
            "rebalance_scheduler_input",
            "formal_lgbm_training_outside_authorized_structure_features",
            "rl_observation_reward_action_label",
            "selector_registry_evidence",
        ],
        "forbidden_uses": list(FORBIDDEN_USES),
        "write_scope": {
            "status": "tmp_only" if write else "no_write",
            "allowed_outputs": (
                [
                    _path_text(out_last),
                    _path_text(out_hist_dir / "*.json"),
                    _path_text(out_manifest_last),
                ]
                if write
                else []
            ),
            "forbidden_outputs": [
                "reports/trader_plans/**",
                "runtime_data/accounting/**",
                "selector_registry",
                "rl_serving_current",
            ],
        },
        "inputs": {
            "snapshot_root": _path_text(snapshot_root_path),
            "stock_daily_root": _path_text(stock_daily_root_path),
            "stock_behavior_root": _path_text(stock_behavior_root_path),
            "window_ends": list(window_ends or []),
            "latest_n": int(latest_n),
            "horizons": horizons_list,
            "symbol_scope": resolved_symbol_scope,
            "snapshot_paths": [_path_text(p) for p in snapshot_paths],
        },
        "results": {
            "window_count_requested": int(len(snapshot_paths)),
            "window_count_ready": int(len(ready_windows)),
            "aggregate_core_forward_stats": _merge_forward_stats(ready_windows, horizons=horizons_list, scope_key="core")
            if ready_windows
            else {},
            "acceptance_read": acceptance,
            "score_acceptance_read": score_acceptance,
            "windows": windows,
        },
        "next_step": (
            "phase1a_passed_consider_phase1b_scores"
            if str(mode or "phase1a_labels") == "phase1a_labels" and acceptance.get("phase1b_allowed")
            else (
                "phase1b_scores_passed_consider_phase1c_latest_history_manifest"
                if str(mode or "phase1a_labels") == "phase1b_scores" and score_acceptance.get("phase1c_allowed")
                else "research_only_continue_or_stop_without_formal_promotion"
            )
        ),
    }
    if write:
        hist_key = str(ready_windows[-1].get("trade_date") or "unknown") if ready_windows else "unknown"
        hist_path = out_hist_dir / f"{hist_key}_{str(out.get('run_id') or 'unknown')}_structure_intent_report.json"
        out["artifacts"] = {
            "report_last": _path_text(out_last),
            "report_history": _path_text(hist_path),
            "manifest_last": _path_text(out_manifest_last),
        }
        manifest = _build_phase1c_manifest(
            report=out,
            snapshot_root=snapshot_root_path,
            stock_daily_root=stock_daily_root_path,
            stock_behavior_root=stock_behavior_root_path,
            output_root=output_root_path,
            symbol_scope=resolved_symbol_scope,
            out_last=out_last,
            out_hist_dir=out_hist_dir,
            out_manifest_last=out_manifest_last,
        )
        _safe_write_json(out_last, out)
        _safe_write_json(hist_path, out)
        _safe_write_json(out_manifest_last, manifest)
    else:
        out["artifacts"] = {}
    return out


__all__ = [
    "BASELINE_FEATURES",
    "DEFAULT_OUTPUT_ROOT",
    "FORBIDDEN_USES",
    "LABEL_SPEC_VERSION",
    "OUT_HIST_DIR",
    "OUT_LAST",
    "OUT_MANIFEST_LAST",
    "SCHEMA_VERSION",
    "build_structure_intent_refresh_summary",
    "build_structure_intent_row_from_ohlcv",
    "generate_structure_intent_phase1a_probe_report",
]
